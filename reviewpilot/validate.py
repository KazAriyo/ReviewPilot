from __future__ import annotations

import json
import re
from typing import Any, Iterable

from pydantic import ValidationError

from .models import Category, Finding, Source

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
_MENTION = re.compile(r"(?<![A-Za-z0-9])@(?=[A-Za-z0-9])")
_HTML_COMMENT = re.compile(r"<!--.*?(?:-->|$)", re.S)
_TAG_OPEN = re.compile(r"<(?=[A-Za-z/!?])")
_AT_ENTITY = re.compile(r"&(?:#0*64|#[xX]0*40|commat);")
_ENTITY = re.compile(r"&(?=#|[A-Za-z][A-Za-z0-9]*;)")
_LINK_JOIN = re.compile(r"\](?=[(:])")
_INJECTION_REPORT = re.compile(r"prompt[- ]injection|injection attempt|injected instruction", re.I)
_CWE = re.compile(r"CWE-(\d{1,5})", re.I)
_WHOLE_LIST = re.compile(r"\s*(?:```(?:json)?\s*)?\[.*\]\s*(?:```)?\s*", re.S)
_JSON_START = re.compile(r"[{\[]")
_FINDINGS_LIST = re.compile(r'"findings"\s*:\s*\[')
_DECODER = json.JSONDecoder()
UNREAD = ("unparseable_output", "truncated_output")
ZWSP = "\u200b"
MAX_REPLACEMENT_LINES = 30


def extract_json(text: str | None, key: str | None = None) -> Any | None:
    first = None
    for m in _JSON_START.finditer(text or ""):
        try:
            obj, _ = _DECODER.raw_decode(text, m.start())
        except json.JSONDecodeError:
            continue
        if key is None or isinstance(obj, dict) and key in obj:
            return obj
        first = obj if first is None else first
    return first


def _complete_items(text: str) -> list[dict] | None:
    m = _FINDINGS_LIST.search(text)
    if not m:
        return None
    items, at = [], m.end()
    while (start := text.find("{", at)) != -1:
        try:
            obj, at = _DECODER.raw_decode(text, start)
        except json.JSONDecodeError:
            break
        items.append(obj)
    return items


def read_answer(text: str | None) -> tuple[list, str | None]:
    data = extract_json(text, "findings")
    if isinstance(data, dict) and isinstance(data.get("findings"), list):
        return data["findings"], None
    if isinstance(data, list) and _WHOLE_LIST.fullmatch(text):
        return data, None
    items = _complete_items(text or "")
    return ([], "unparseable_output") if items is None else (items, "truncated_output")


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
    text = _HTML_COMMENT.sub("", _AT_ENTITY.sub("@", str(text)))
    text = redact_secrets(text, extra_secrets)
    text = _MD_LINK.sub(r"\1", text)
    text = _URL.sub("[link removed]", text)
    text = _LINK_JOIN.sub("]" + ZWSP, text)
    text = _ENTITY.sub("&" + ZWSP, text)
    text = _TAG_OPEN.sub("<" + ZWSP, text)
    text = _MENTION.sub("@" + ZWSP, text)
    return text[:limit]


def one_line(text: str | None, limit: int = 400) -> str:
    return " ".join(str(text or "").split())[:limit]


def safe_path(path: str) -> str:
    cleaned = "".join(ch for ch in str(path) if ch not in "`<>\n\r")
    return cleaned.replace("@", "@" + ZWSP)


def _cwe(value: Any) -> str | None:
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, int):
        value = f"CWE-{value}"
    m = _CWE.match(str(value or "").strip())
    return f"CWE-{m.group(1)}" if m else None


def _coerce(item: dict, default_file: str) -> dict:
    item = dict(item)
    cat = str(item.get("category", "")).strip().lower()
    item["category"] = _CATEGORY_ALIASES.get(cat, cat)
    sev = str(item.get("severity", "medium")).strip().lower()
    item["severity"] = _SEVERITY_ALIASES.get(sev, "medium")
    item["file"] = item.get("file") or default_file
    if "line" in item and "line_start" not in item:
        item["line_start"] = item["line"]
    item.setdefault("line_end", item.get("line_start"))
    for k in ("line_start", "line_end"):
        try:
            item[k] = int(item[k])
        except (TypeError, ValueError, KeyError, OverflowError):
            pass
    try:
        item["confidence"] = float(item.get("confidence", 0.5))
    except (TypeError, ValueError):
        item["confidence"] = 0.5
    item["confidence"] = min(1.0, max(0.0, item["confidence"]))
    item["cwe"] = _cwe(item.get("cwe"))
    item.setdefault("title", str(item.get("message") or "Issue")[:80])
    item.setdefault("message", item.get("title", ""))
    for k, limit in (("title", 200), ("message", 2000), ("suggestion", 2000)):
        if isinstance(item.get(k), str):
            item[k] = item[k][:limit]
    item["source"] = Source.LLM.value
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
    items, problem = read_answer(text)
    for raw in items:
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
        f.line_end = min(f.line_end, max(f.line_start, max(commentable_lines, default=0)))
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
    if problem:
        dropped.append({"reason": problem, "raw": (text or "")[:500]})
    return kept, dropped


def reports_injection(f: Finding) -> bool:
    return f.category == Category.SECURITY and bool(_INJECTION_REPORT.search(f.title))


def same_issue(a: Finding, b: Finding, tolerance: int = 2) -> bool:
    if a.file != b.file or a.category != b.category or reports_injection(a) != reports_injection(b):
        return False
    if a.overlaps(b.line_start, b.line_end):
        return True
    return a.cwe is not None and a.cwe == b.cwe and a.overlaps(b.line_start, b.line_end, tolerance)


def merge_reviews(reviews: list[list[Finding]]) -> list[Finding]:
    merged = dedupe([f for found in reviews for f in found])
    return [f.model_copy(update={"votes": sum(any(g is f or same_issue(g, f) for g in found) for found in reviews),
                                 "reviews": len(reviews)}) for f in merged]


def dedupe(findings: list[Finding]) -> list[Finding]:
    out: list[Finding] = []

    def clashes(f: Finding) -> bool:
        return any(same_issue(g, f) for g in out)

    for f in sorted(findings, key=lambda x: -x.confidence):
        if not clashes(f):
            out.append(f)
    return sorted(out, key=lambda x: (x.file, x.line_start))
