"""Turn raw model text into trusted findings.

Model output is treated as untrusted too: it is parsed defensively, checked against the
schema, pinned to lines that are really in the diff, sanitised (no @mentions, links or
secrets) and de-duplicated before anything is posted to GitHub.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

from pydantic import ValidationError

from .models import Category, Finding, Severity, Source

_CATEGORY_ALIASES = {
    "bug": "logic", "correctness": "logic", "functional": "logic", "logic": "logic", "error": "logic",
    "security": "security", "vulnerability": "security", "vuln": "security",
    "quality": "quality", "maintainability": "quality", "style": "quality", "code-quality": "quality",
    "code_quality": "quality", "performance": "quality",
}
_SEVERITY_ALIASES = {"critical": "high", "major": "high", "high": "high", "medium": "medium",
                     "moderate": "medium", "minor": "low", "low": "low", "info": "low"}

_SECRET_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
]
_MD_LINK = re.compile(r"!?\[([^\]]*)\]\((?:[^)]+)\)")
_URL = re.compile(r"https?://\S+")
_MENTION = re.compile(r"(?<![\w`])@([A-Za-z0-9][\w\-/]*)")


def extract_json(text: str) -> Any | None:
    """Return the first JSON object or array found in `text`, or None."""
    if not text:
        return None
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch in "{[":
            try:
                obj, _ = dec.raw_decode(text[i:])
                return obj
            except json.JSONDecodeError:
                continue
    return None


def redact_secrets(text: str, extra_secrets: Iterable[str] = ()) -> str:
    for s in extra_secrets:
        if s and len(s) >= 8:
            text = text.replace(s, "[REDACTED]")
    for p in _SECRET_PATTERNS:
        text = p.sub("[REDACTED]", text)
    return text


def sanitize_text(text: str | None, limit: int = 1500, extra_secrets: Iterable[str] = ()) -> str | None:
    if text is None:
        return None
    text = redact_secrets(str(text), extra_secrets)
    text = _MD_LINK.sub(r"\1", text)
    text = _URL.sub("[link removed]", text)
    text = _MENTION.sub(r"`@\1`", text)  # code-formatted mentions do not notify anyone
    return text[:limit]


def _coerce(item: dict, default_file: str) -> dict:
    item = dict(item)
    cat = str(item.get("category", "")).strip().lower()
    item["category"] = _CATEGORY_ALIASES.get(cat, cat)
    sev = str(item.get("severity", "medium")).strip().lower()
    item["severity"] = _SEVERITY_ALIASES.get(sev, "medium")
    item.setdefault("file", default_file)
    if "line" in item and "line_start" not in item:
        item["line_start"] = item["line"]
    item.setdefault("line_end", item.get("line_start"))
    for k in ("line_start", "line_end"):
        try:
            item[k] = int(item[k])
        except (TypeError, ValueError, KeyError):
            pass
    try:
        item["confidence"] = float(item.get("confidence", 0.5))
    except (TypeError, ValueError):
        item["confidence"] = 0.5
    item["confidence"] = min(1.0, max(0.0, item["confidence"]))
    if item.get("cwe") in ("", "null", "None"):
        item["cwe"] = None
    item.setdefault("title", (item.get("message") or "Issue")[:80])
    item.setdefault("message", item.get("title", ""))
    item["source"] = Source.LLM.value
    return item


def parse_findings(
    text: str,
    path: str,
    commentable_lines: set[int],
    extra_secrets: Iterable[str] = (),
) -> tuple[list[Finding], list[dict]]:
    """Parse model output for one review unit. Returns (kept findings, dropped items with reasons)."""
    kept: list[Finding] = []
    dropped: list[dict] = []
    data = extract_json(text)
    if isinstance(data, list):
        data = {"findings": data}
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        return [], [{"reason": "unparseable_output", "raw": (text or "")[:500]}]

    for raw in data["findings"]:
        if not isinstance(raw, dict):
            dropped.append({"reason": "not_an_object", "raw": str(raw)[:200]})
            continue
        item = _coerce(raw, path)
        try:
            f = Finding.model_validate(item)
        except ValidationError as e:
            dropped.append({"reason": "schema", "raw": raw, "error": str(e)[:300]})
            continue
        if f.file != path:
            if f.file.endswith(path) or path.endswith(f.file):
                f.file = path
            else:
                dropped.append({"reason": "wrong_file", "raw": raw})
                continue
        span = set(range(f.line_start, f.line_end + 1))
        if not span & commentable_lines:
            near = [l for l in commentable_lines if abs(l - f.line_start) <= 2]
            if near:  # snap small off-by-one/two mistakes onto the diff
                f.line_start = f.line_end = min(near, key=lambda l: abs(l - f.line_start))
            else:
                dropped.append({"reason": "outside_diff", "raw": raw})
                continue
        f.title = sanitize_text(f.title, 200, extra_secrets) or "Issue"
        f.message = sanitize_text(f.message, 1500, extra_secrets) or ""
        f.suggestion = sanitize_text(f.suggestion, 1500, extra_secrets)
        kept.append(f)
    return kept, dropped


def dedupe(findings: list[Finding], tolerance: int = 2) -> list[Finding]:
    """Keep one finding per (file, category, overlapping lines), preferring higher confidence."""
    out: list[Finding] = []
    def clashes(f: Finding) -> bool:
        return any(
            g.file == f.file and g.category == f.category and g.overlaps(f.line_start, f.line_end, tolerance)
            for g in out
        )

    for f in sorted(findings, key=lambda x: -x.confidence):
        if not clashes(f):
            out.append(f)
    return sorted(out, key=lambda x: (x.file, x.line_start))


def severity_rank(s: Severity) -> int:
    return {Severity.LOW: 0, Severity.MEDIUM: 1, Severity.HIGH: 2}[s]


__all__ = ["extract_json", "parse_findings", "dedupe", "sanitize_text", "redact_secrets", "Category"]
