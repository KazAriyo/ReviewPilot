from __future__ import annotations

import json
import re
from typing import Any, Iterable

from pydantic import ValidationError

from .models import Finding, Source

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
_URL = re.compile(r"https?://\S+|(?<![\w)\]])//[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\S*|\bwww\.\S+")
_MENTION = re.compile(r"(?<![\w])@(?=[A-Za-z0-9])")
_HTML_COMMENT = re.compile(r"<!--.*?(?:-->|$)", re.S)
_TAG_OPEN = re.compile(r"<(?=[A-Za-z/!?])")
_AT_ENTITY = re.compile(r"&(?:#0*64|#[xX]0*40|commat);")
ZWSP = "\u200b"
MAX_REPLACEMENT_LINES = 30


def extract_json(text: str) -> Any | None:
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
    text = _AT_ENTITY.sub("@", text)
    text = _HTML_COMMENT.sub("", text)
    text = _MD_LINK.sub(r"\1", text)
    text = _URL.sub("[link removed]", text)
    text = _TAG_OPEN.sub("<" + ZWSP, text)
    text = _MENTION.sub("@" + ZWSP, text)
    return text[:limit]


def one_line(text: str | None, limit: int = 400) -> str:
    return " ".join(str(text or "").split())[:limit]


def safe_path(path: str) -> str:
    cleaned = "".join(ch for ch in str(path) if ch not in "`<>\n\r")
    return cleaned.replace("@", "@" + ZWSP)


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
    item.setdefault("title", str(item.get("message") or "Issue")[:80])
    item.setdefault("message", item.get("title", ""))
    item["source"] = Source.LLM.value
    item.pop("witness", None)
    item.pop("witness_test", None)
    if item.get("replacement") in ("", "null", "None"):
        item["replacement"] = None
    return item


def clean_replacement(code: str | None, extra_secrets: Iterable[str] = ()) -> str | None:
    if code is None:
        return None
    code = str(code).rstrip("\n")
    if not code.strip() or "`" * 3 in code or code.count("\n") >= MAX_REPLACEMENT_LINES:
        return None
    return redact_secrets(code, extra_secrets)


def _clamp(f: Finding, span: set[int], commentable_lines: set[int]) -> None:
    f.replacement = None
    inside = sorted(span & commentable_lines)
    if inside:
        end = start = inside[-1]
        while start - 1 in commentable_lines and start - 1 >= f.line_start:
            start -= 1
        f.line_start, f.line_end = start, end


def parse_findings(
    text: str,
    path: str,
    commentable_lines: set[int],
    extra_secrets: Iterable[str] = (),
) -> tuple[list[Finding], list[dict]]:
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
        if not span <= commentable_lines:
            _clamp(f, span, commentable_lines)
        if not span & commentable_lines:
            near = [l for l in commentable_lines if abs(l - f.line_start) <= 2]
            if near:
                f.line_start = f.line_end = min((abs(l - f.line_start), l) for l in near)[1]
            else:
                dropped.append({"reason": "outside_diff", "raw": raw})
                continue
        f.title = sanitize_text(f.title, 200, extra_secrets) or "Issue"
        f.message = sanitize_text(f.message, 1500, extra_secrets) or ""
        f.suggestion = sanitize_text(f.suggestion, 1500, extra_secrets)
        f.replacement = clean_replacement(f.replacement, extra_secrets)
        kept.append(f)
    return kept, dropped


def same_issue(a: Finding, b: Finding, tolerance: int = 2) -> bool:
    if a.file != b.file or a.category != b.category:
        return False
    if a.overlaps(b.line_start, b.line_end):
        return True
    return a.cwe is not None and a.cwe == b.cwe and a.overlaps(b.line_start, b.line_end, tolerance)


def dedupe(findings: list[Finding]) -> list[Finding]:
    out: list[Finding] = []

    def clashes(f: Finding) -> bool:
        return any(same_issue(g, f) for g in out)

    for f in sorted(findings, key=lambda x: -x.confidence):
        if not clashes(f):
            out.append(f)
    return sorted(out, key=lambda x: (x.file, x.line_start))
