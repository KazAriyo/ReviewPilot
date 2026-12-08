from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .agent import ToolBox, run_agent
from .chunker import ReviewUnit, make_units
from .config import Config
from .context import RepoIndex, build_context
from .diff import parse_unified_diff
from .ensemble import merge_samples
from .models import Finding, ReviewResult, Usage
from .prompt import build_review_prompt, build_verify_prompt
from .providers import AccountError, Provider, ProviderError
from .static import run_pylint, run_semgrep
from .validate import dedupe, extract_json, parse_findings


def _touches(f: Finding, lines: set[int]) -> bool:
    return any(l in lines for l in range(f.line_start, f.line_end + 1))


_INDEXES: dict[tuple[str, tuple[str, ...]], RepoIndex] = {}


class Reviewer:
    def __init__(
        self,
        config: Config,
        provider: Provider,
        repo_root: str | Path | None = None,
        known_secrets: tuple[str, ...] = (),
        condition: str = "",
    ):
        self.cfg = config
        self.provider = provider
        self.root = Path(repo_root) if repo_root else None
        self.known_secrets = known_secrets
        self.condition = condition
        self._index: RepoIndex | None = None

    @property
    def index(self) -> RepoIndex | None:
        if self._index is None and self.root is not None:
            key = (str(self.root.resolve()), tuple(self.cfg.ignore_paths))
            if key not in _INDEXES:
                if len(_INDEXES) >= 4:
                    _INDEXES.pop(next(iter(_INDEXES)))
                _INDEXES[key] = RepoIndex(self.root, self.cfg.ignore_paths)
            self._index = _INDEXES[key]
        return self._index

    def review_diff(self, diff_text: str, pr_title: str = "", pr_body: str = "") -> ReviewResult:
        t0 = time.perf_counter()
        result = ReviewResult(model=getattr(self.provider, "name", ""), condition=self.condition)
        patches = [p for p in parse_unified_diff(diff_text) if self.cfg.wants_file(p.path)]

        static: list[Finding] = []
        if self.cfg.features.semgrep and self.root is not None:
            static = run_semgrep(sorted({p.path for p in patches}), self.root, self.cfg.semgrep_config)

        found: list[Finding] = []
        units = make_units(patches, self.cfg.max_unit_tokens)
        for unit in units:
            unit_static = [f for f in static if f.file == unit.path and _touches(f, unit.commentable_lines)]
            try:
                findings, dropped, usage, tool_calls = self._review_unit(unit, pr_title, pr_body, unit_static)
            except AccountError:
                raise
            except ProviderError as e:
                result.errors.append(f"{unit.path}: {str(e)[:200]}")
                continue
            found += findings
            result.dropped += dropped
            result.usage.add(usage)
            result.tool_calls += tool_calls
            result.units_reviewed += 1

        if units and len(result.errors) == len(units):
            raise ProviderError(f"every review unit failed; first error: {result.errors[0]}")
        kept = [f for f in found if self.cfg.passes_threshold(f.severity, f.confidence)]
        if self.cfg.samples == 1:
            kept = dedupe(kept)
        kept.sort(key=lambda f: (-f.severity.rank, -f.confidence))
        result.findings = sorted(kept[: self.cfg.max_comments], key=lambda f: (f.file, f.line_start))
        result.wall_time_s = time.perf_counter() - t0
        return result

    def _review_unit(
        self, unit: ReviewUnit, title: str, body: str, static: list[Finding]
    ) -> tuple[list[Finding], list[dict], Usage, int]:
        usage = Usage()
        context = ""
        if self.cfg.features.context and self.index is not None:
            context = build_context(unit, self.index, self.cfg.context_tokens, rich=self.cfg.features.rich_context)

        prompt = build_review_prompt(unit, title, body, context, static, self.cfg.custom_rules,
                                     deliberate=self.cfg.features.deliberate,
                                     written=self.cfg.features.deliberate and not self.cfg.model.reasoning_effort)
        if self.cfg.samples == 1:
            findings, dropped, u, tool_calls = self._sample(unit, prompt)
            usage.add(u)
        else:
            findings, dropped, tool_calls = self._ensemble(unit, prompt, usage)
        for d in dropped:
            d.setdefault("file", unit.path)
        return findings, dropped, usage, tool_calls

    def _ensemble(self, unit: ReviewUnit, prompt, usage: Usage) -> tuple[list[Finding], list[dict], int]:
        with ThreadPoolExecutor(max_workers=self.cfg.samples) as pool:
            futures = [pool.submit(self._sample, unit, prompt) for _ in range(self.cfg.samples)]
        done, failures = [], []
        for future in futures:
            try:
                done.append(future.result())
            except AccountError:
                raise
            except ProviderError as e:
                failures.append(e)
        if not done:
            raise failures[0]
        samples, dropped, tool_calls = [], [], 0
        for findings, rejected, u, calls in done:
            samples.append(dedupe([f for f in findings if self.cfg.passes_threshold(f.severity, f.confidence)]))
            dropped += rejected
            usage.add(u)
            tool_calls += calls
        merged = [a.finding.model_copy(update={"votes": a.votes, "support": round(a.support, 3)})
                  for a in merge_samples(samples)]
        return merged, dropped, tool_calls

    def _sample(self, unit: ReviewUnit, prompt) -> tuple[list[Finding], list[dict], Usage, int]:
        usage = Usage()
        tool_calls = 0
        if self.cfg.features.agent and self.root is not None:
            toolbox = ToolBox(self.root, self.index, self.cfg.semgrep_config)
            text, u, tool_calls = run_agent(self.provider, prompt.system, prompt.user, toolbox,
                                            self.cfg.agent_max_steps, prompt.nonce)
        else:
            c = self.provider.complete(prompt.system, prompt.user)
            text, u = c.text, c.usage
        usage.add(u)
        findings, dropped = parse_findings(text, unit.path, unit.commentable_lines, self.known_secrets)
        if findings and self.cfg.features.verify:
            findings, rejected, u = self._verify(unit, findings)
            dropped += rejected
            usage.add(u)
        return findings, dropped, usage, tool_calls

    def _verify(self, unit: ReviewUnit, findings: list[Finding]) -> tuple[list[Finding], list[dict], Usage]:
        prompt = build_verify_prompt(unit, findings)
        c = self.provider.complete(prompt.system, prompt.user)
        data = extract_json(c.text)
        if not isinstance(data, dict) or not isinstance(data.get("verdicts"), list):
            return findings, [], c.usage
        reject = {
            v["index"]: str(v.get("reason", ""))[:200]
            for v in data["verdicts"]
            if isinstance(v, dict) and v.get("keep") is False and isinstance(v.get("index"), int)
            and 0 <= v["index"] < len(findings)
        }
        kept = [f for i, f in enumerate(findings) if i not in reject]
        dropped = [{"reason": "verifier_rejected", "title": findings[i].title, "why": why} for i, why in reject.items()]
        return kept, dropped, c.usage


def static_baseline(diff_text: str, root: str | Path, cfg: Config) -> list[Finding]:
    patches = [p for p in parse_unified_diff(diff_text) if cfg.wants_file(p.path)]
    paths = sorted({p.path for p in patches})
    lines = {p.path: p.commentable_lines for p in patches}
    findings = run_semgrep(paths, root, cfg.semgrep_config) + run_pylint(paths, root)
    return dedupe([f for f in findings if f.file in lines and _touches(f, lines[f.file])])
