from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .chunker import ReviewUnit, estimate_tokens, make_units
from .config import Config
from .context import RepoIndex, build_context, build_neighbours
from .diff import parse_unified_diff
from .models import Finding, ReviewResult, Usage
from .prompt import VIEWPOINTS, PromptParts, build_review_prompt
from .providers import AccountError, Provider, ProviderError, make_provider
from .static import run_pylint, run_semgrep
from .validate import UNREAD, dedupe, merge_reviews, parse_findings


def _touches(f: Finding, lines: set[int]) -> bool:
    return any(l in lines for l in range(f.line_start, f.line_end + 1))


_INDEXES: dict[tuple[str, tuple[str, ...]], RepoIndex] = {}
OVERSIZED = 4
MAX_UNITS = 60
SILENT_MIN_LINES = 4
DOUBTFUL_BELOW = 0.6


class Reviewer:
    def __init__(
        self,
        config: Config,
        provider: Provider,
        repo_root: str | Path | None = None,
        known_secrets: tuple[str, ...] = (),
        condition: str = "",
        escalation: Provider | None = None,
        strict: bool = False,
    ):
        self.cfg = config
        self.provider = provider
        if escalation is None and config.features.escalate:
            escalation = make_provider(config.escalation_model)
        self.escalation = escalation
        self.root = Path(repo_root) if repo_root else None
        self.known_secrets = known_secrets
        self.condition = condition
        self.strict = strict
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

    def review_diff(self, diff_text: str, pr_title: str = "", pr_body: str = "",
                    only_files: set[str] | None = None) -> ReviewResult:
        t0 = time.perf_counter()
        result = ReviewResult(model=getattr(self.provider, "name", ""), condition=self.condition)
        patches = [p for p in parse_unified_diff(diff_text)
                   if self.cfg.wants_file(p.path) and (only_files is None or p.path in only_files)]

        static: list[Finding] = []
        if self.cfg.features.semgrep and self.root is not None:
            static = run_semgrep(sorted({p.path for p in patches}), self.root, self.cfg.semgrep_config)

        units = make_units(patches, self.cfg.max_unit_tokens)
        oversized = [u for u in units if estimate_tokens(u.render()) > OVERSIZED * self.cfg.max_unit_tokens]
        units = [u for u in units if u not in oversized]
        result.skipped = [u.path for u in oversized + units[MAX_UNITS:]]
        units = units[:MAX_UNITS]

        found: list[Finding] = []
        for unit in units:
            unit_static = [f for f in static if f.file == unit.path and _touches(f, unit.commentable_lines)]
            dropped: list[dict] = []
            try:
                findings, usage, escalated = self._review_unit(unit, pr_title, pr_body, unit_static, dropped)
            except AccountError:
                raise
            except ProviderError as e:
                result.errors.append(f"{unit.path}: {str(e)[:200]}")
                continue
            except Exception as e:
                result.errors.append(f"{unit.path}: the model's answer could not be used ({type(e).__name__})")
                continue
            found += findings
            result.dropped += dropped
            asked = len(VIEWPOINTS) if self.cfg.features.viewpoints else self.cfg.features.repeat
            answers = asked + escalated - sum(d["reason"] == "repeat_failed" for d in dropped)
            if sum(d["reason"] in UNREAD for d in dropped) == answers:
                result.unread.append(unit.path)
            result.units_not_escalated += any(d["reason"] == "escalation_failed" for d in dropped)
            result.usage.add(usage)
            result.units_reviewed += 1
            result.units_escalated += escalated

        if self.strict and units and len(result.errors) == len(units):
            raise ProviderError(f"every review unit failed; first error: {result.errors[0]}")
        passed = [f for f in found if self.cfg.passes_threshold(f.severity, f.confidence)]
        kept = dedupe(passed)
        result.dropped += [{"file": f.file, "line": f.line_start, "title": f.title, "reason": "duplicate"}
                           for f in passed if not any(f is k for k in kept)]
        kept.sort(key=lambda f: (-f.severity.rank, -f.confidence))
        result.over_limit = max(0, len(kept) - self.cfg.max_comments)
        result.findings = sorted(kept[: self.cfg.max_comments], key=lambda f: (f.file, f.line_start))
        result.wall_time_s = time.perf_counter() - t0
        return result

    def _review_unit(self, unit: ReviewUnit, title: str, body: str, static: list[Finding],
                     dropped: list[dict]) -> tuple[list[Finding], Usage, bool]:
        context = ""
        if self.cfg.features.context and self.index is not None:
            context = build_context(unit, self.index, self.cfg.context_tokens)
        def prompt_for(background: str, question: str = "") -> PromptParts:
            return build_review_prompt(unit, title, body, background, static, self.cfg.custom_rules,
                                       suggest=self.cfg.suggest_changes, question=question)
        prompt = prompt_for(context)
        prompts = [prompt] * self.cfg.features.repeat
        if self.cfg.features.viewpoints:
            near = build_neighbours(unit, self.index, self.cfg.context_tokens) if self.index is not None else ""
            prompts = [prompt_for(near or context if v.neighbours else context, v.question) for v in VIEWPOINTS]
        usage = Usage()
        findings = self._ask_all(unit, prompts, usage, dropped)
        if self.escalation is None or not self.should_escalate(unit, findings):
            return findings, usage, False
        try:
            strong = self._ask(self.escalation, unit, prompt, usage, dropped)
        except ProviderError as e:
            if self.strict:
                raise
            dropped.append({"file": unit.path, "reason": "escalation_failed", "error": str(e)[:200]})
            return findings, usage, False
        return dedupe(findings + strong), usage, True

    def _ask_all(self, unit: ReviewUnit, prompts: list[PromptParts], usage: Usage,
                 dropped: list[dict]) -> list[Finding]:
        if len(prompts) == 1:
            return self._ask(self.provider, unit, prompts[0], usage, dropped)

        def once(prompt: PromptParts) -> tuple[list[Finding], Usage, list[dict], ProviderError | None]:
            used, lost = Usage(), []
            try:
                return self._ask(self.provider, unit, prompt, used, lost), used, lost, None
            except ProviderError as e:
                return [], used, lost, e

        with ThreadPoolExecutor(max_workers=len(prompts)) as pool:
            answers = list(pool.map(once, prompts))
        failures = [error for *_, error in answers if error]
        for error in failures:
            if self.strict or isinstance(error, AccountError) or len(failures) == len(prompts):
                raise error
            dropped.append({"file": unit.path, "reason": "repeat_failed", "error": str(error)[:200]})
        reviews = []
        for found, used, lost, error in answers:
            usage.add(used)
            dropped += lost
            if error is None:
                reviews.append([f for f in found if self.cfg.passes_threshold(f.severity, f.confidence)])
        return merge_reviews(reviews)

    def should_escalate(self, unit: ReviewUnit, findings: list[Finding]) -> bool:
        if any(f.confidence < DOUBTFUL_BELOW for f in findings):
            return True
        added = sum(len(h.added_code_lines) for h in unit.hunks)
        return not findings and added >= SILENT_MIN_LINES

    def _ask(self, provider: Provider, unit: ReviewUnit, prompt: PromptParts, usage: Usage,
             dropped: list[dict]) -> list[Finding]:
        c = provider.complete(prompt.system, prompt.user)
        usage.add(c.usage)
        findings, rejected = parse_findings(c.text, unit.path, unit.commentable_lines, self.known_secrets)
        dropped += [{**d, "file": d.get("file", unit.path)} for d in rejected]
        if not self.cfg.suggest_changes:
            for f in findings:
                f.replacement = None
        return findings


def static_baseline(diff_text: str, root: str | Path, cfg: Config) -> list[Finding]:
    patches = [p for p in parse_unified_diff(diff_text) if cfg.wants_file(p.path)]
    paths = sorted({p.path for p in patches})
    lines = {p.path: p.commentable_lines for p in patches}
    findings = run_semgrep(paths, root, cfg.semgrep_config) + run_pylint(paths, root)
    return dedupe([f for f in findings if f.file in lines and _touches(f, lines[f.file])])
