"""The review pipeline: diff -> units -> (context, Semgrep) -> model -> validate -> findings.

The same `Reviewer` is used by the GitHub Action and by the evaluation harness, so the
system that is evaluated is exactly the system that ships.
"""

from __future__ import annotations

import time
from pathlib import Path

from .agent import ToolBox, run_agent
from .chunker import ReviewUnit, make_units
from .config import Config
from .context import RepoIndex, build_context
from .diff import parse_unified_diff
from .models import Finding, ReviewResult, Source, Usage
from .prompt import build_review_prompt, build_verify_prompt
from .providers import Provider
from .static import run_semgrep
from .validate import dedupe, extract_json, parse_findings, severity_rank


class Reviewer:
    def __init__(
        self,
        config: Config,
        provider: Provider,
        repo_root: str | Path | None = None,
        verify_provider: Provider | None = None,
        known_secrets: tuple[str, ...] = (),
        condition: str = "",
    ):
        self.cfg = config
        self.provider = provider
        self.verify_provider = verify_provider or provider
        self.root = Path(repo_root) if repo_root else None
        self.known_secrets = known_secrets
        self.condition = condition
        self._index: RepoIndex | None = None

    @property
    def index(self) -> RepoIndex | None:
        if self._index is None and self.root is not None:
            self._index = RepoIndex(self.root)
        return self._index

    # ------------------------------------------------------------------ public API
    def review_diff(self, diff_text: str, pr_title: str = "", pr_body: str = "") -> ReviewResult:
        t0 = time.perf_counter()
        result = ReviewResult(model=getattr(self.provider, "name", ""), condition=self.condition)
        patches = [p for p in parse_unified_diff(diff_text) if self.cfg.wants_file(p.path)]
        units = make_units(patches, self.cfg.max_unit_tokens)

        static: list[Finding] = []
        if self.cfg.features.semgrep and self.root is not None:
            static = run_semgrep(sorted({p.path for p in patches}), self.root, self.cfg.semgrep_config)

        all_findings: list[Finding] = []
        for unit in units:
            fs, dropped, usage = self._review_unit(unit, pr_title, pr_body, static)
            all_findings.extend(fs)
            result.dropped.extend(dropped)
            result.usage.add(usage)
            result.units_reviewed += 1

        kept = [f for f in all_findings if self.cfg.passes_threshold(f.severity, f.confidence)]
        kept = dedupe(kept)
        kept.sort(key=lambda f: (-severity_rank(f.severity), -f.confidence))
        result.findings = sorted(kept[: self.cfg.max_comments], key=lambda f: (f.file, f.line_start))
        result.wall_time_s = time.perf_counter() - t0
        return result

    # ------------------------------------------------------------------ internals
    def _review_unit(
        self, unit: ReviewUnit, title: str, body: str, static: list[Finding]
    ) -> tuple[list[Finding], list[dict], Usage]:
        usage = Usage()
        context = ""
        if self.cfg.features.context and self.index is not None:
            context = build_context(unit, self.index, self.cfg.context_tokens)
        lines = unit.commentable_lines
        unit_static = [f for f in static if f.file == unit.path and any(l in lines for l in range(f.line_start, f.line_end + 1))]

        parts = build_review_prompt(unit, title, body, context, unit_static, self.cfg.custom_rules)
        if self.cfg.features.agent and self.root is not None:
            text, u, _trace = run_agent(
                self.provider, parts.system, parts.user,
                ToolBox(self.root, self.index, self.cfg.semgrep_config),
                self.cfg.agent_max_steps, parts.nonce,
            )
            usage.add(u)
        else:
            c = self.provider.complete(parts.system, parts.user)
            text = c.text
            usage.add(c.usage)

        findings, dropped = parse_findings(text, unit.path, lines, self.known_secrets)
        if findings and self.cfg.features.verify:
            findings, more_dropped, u = self._verify(unit, findings)
            dropped.extend(more_dropped)
            usage.add(u)
        for d in dropped:
            d.setdefault("file", unit.path)
        return findings, dropped, usage

    def _verify(self, unit: ReviewUnit, findings: list[Finding]) -> tuple[list[Finding], list[dict], Usage]:
        parts = build_verify_prompt(unit, findings)
        c = self.verify_provider.complete(parts.system, parts.user)
        data = extract_json(c.text)
        if not isinstance(data, dict) or not isinstance(data.get("verdicts"), list):
            return findings, [], c.usage  # fail open: keep findings if the verifier misbehaves
        reject: dict[int, str] = {}
        for v in data["verdicts"]:
            if isinstance(v, dict) and v.get("keep") is False and isinstance(v.get("index"), int):
                reject[v["index"]] = str(v.get("reason", ""))[:200]
        kept = [f for i, f in enumerate(findings) if i not in reject]
        dropped = [{"reason": "verifier_rejected", "title": findings[i].title, "why": r}
                   for i, r in reject.items() if i < len(findings)]
        return kept, dropped, c.usage


def static_baseline(diff_text: str, root: str | Path, cfg: Config, use_pylint: bool = True) -> list[Finding]:
    """Condition C0: Semgrep + Pylint, restricted to lines that appear in the diff."""
    from .static import run_pylint

    patches = [p for p in parse_unified_diff(diff_text) if cfg.wants_file(p.path)]
    paths = sorted({p.path for p in patches})
    findings = run_semgrep(paths, root, cfg.semgrep_config)
    if use_pylint:
        findings += run_pylint(paths, root)
    by_file = {p.path: p.commentable_lines for p in patches}
    out = [
        f for f in findings
        if f.file in by_file and any(l in by_file[f.file] for l in range(f.line_start, f.line_end + 1))
    ]
    return dedupe(out)


__all__ = ["Reviewer", "static_baseline", "Source"]
