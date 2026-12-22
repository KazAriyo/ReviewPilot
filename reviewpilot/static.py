from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from importlib import resources
from pathlib import Path

from .models import Category, Finding, Severity, Source

_SEMGREP_SEVERITY = {"ERROR": Severity.HIGH, "WARNING": Severity.MEDIUM, "INFO": Severity.LOW}

PYLINT_CHECKS = {
    Category.SECURITY: ["eval-used", "exec-used", "subprocess-run-check"],
    Category.LOGIC: [
        "E", "unreachable", "pointless-statement", "expression-not-assigned", "unnecessary-lambda",
        "comparison-with-itself", "comparison-with-callable", "undefined-loop-variable", "cell-var-from-loop",
        "arguments-differ", "signature-differs", "redundant-unittest-assert", "bad-open-mode",
        "inconsistent-return-statements", "consider-using-in", "lost-exception", "return-in-finally",
    ],
    Category.QUALITY: [
        "dangerous-default-value", "bare-except", "broad-exception-caught", "broad-exception-raised",
        "try-except-raise", "raise-missing-from", "unused-variable", "unused-argument", "redefined-outer-name",
        "reimported", "protected-access", "attribute-defined-outside-init", "unspecified-encoding",
        "consider-using-with", "unnecessary-pass",
    ],
}
_PYLINT_CATEGORY = {name: cat for cat, names in PYLINT_CHECKS.items() for name in names}


def bundled_rules_path() -> str:
    return str(resources.files("reviewpilot") / "rules" / "reviewpilot-python.yml")


def _run_json(cmd: list[str], root: Path, timeout: int):
    try:
        proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout, check=False)
        return json.loads(proc.stdout or "null")
    except (subprocess.TimeoutExpired, OSError, json.JSONDecodeError) as e:
        print(f"[reviewpilot] {cmd[0]} gave no result ({type(e).__name__}); reviewing without it", file=sys.stderr)
        return None


def _existing(paths: list[str], root: Path) -> list[str]:
    return [p for p in paths if not p.startswith("-") and (root / p).is_file()]


def _cwe(meta: dict) -> str | None:
    cwe = meta.get("cwe")
    if isinstance(cwe, list):
        cwe = cwe[0] if cwe else None
    return cwe.split(":")[0] if isinstance(cwe, str) else None


def run_semgrep(paths: list[str], root: str | Path, config: str | None = None, timeout: int = 120) -> list[Finding]:
    root = Path(root)
    files = _existing(paths, root)
    if not files or shutil.which("semgrep") is None:
        return []
    cmd = ["semgrep", "scan", "--config", config or bundled_rules_path(), "--json", "--metrics=off",
           "--quiet", "--disable-version-check", "--", *files]
    data = _run_json(cmd, root, timeout) or {}
    findings = []
    for r in data.get("results", []):
        extra = r.get("extra", {})
        meta = extra.get("metadata") or {}
        rule = r.get("check_id", "semgrep").split(".")[-1]
        category = meta.get("category", "security")
        findings.append(Finding(
            file=Path(r["path"]).as_posix(),
            line_start=r["start"]["line"],
            line_end=r["end"]["line"],
            category=category if category in {c.value for c in Category} else Category.SECURITY,
            severity=_SEMGREP_SEVERITY.get(extra.get("severity"), Severity.MEDIUM),
            title=rule[:200],
            message=extra.get("message", "")[:2000],
            confidence=0.8,
            cwe=_cwe(meta),
            source=Source.SEMGREP,
            rule_id=rule,
        ))
    return findings


def _empty_rcfile() -> Path:
    path = Path(tempfile.gettempdir()) / "reviewpilot-empty-pylintrc"
    if not path.is_file():
        path.write_text("", encoding="utf-8")
    return path


def run_pylint(paths: list[str], root: str | Path, timeout: int = 180) -> list[Finding]:
    root = Path(root)
    files = _existing(paths, root)
    if not files or shutil.which("pylint") is None:
        return []
    enable = ",".join(_PYLINT_CATEGORY)
    cmd = ["pylint", f"--rcfile={_empty_rcfile()}", "--output-format=json", "--disable=all", f"--enable={enable}",
           "--score=n", "--persistent=n", "--", *files]
    findings = []
    for m in _run_json(cmd, root, timeout) or []:
        symbol, msg_id = m.get("symbol", ""), m.get("message-id", "")
        category = _PYLINT_CATEGORY.get(symbol) or (Category.LOGIC if msg_id.startswith("E") else Category.QUALITY)
        line = max(1, int(m.get("line") or 1))
        findings.append(Finding(
            file=Path(m["path"]).as_posix(),
            line_start=line,
            line_end=max(line, int(m.get("endLine") or line)),
            category=category,
            severity=Severity.HIGH if msg_id.startswith("E") else Severity.MEDIUM,
            title=symbol or msg_id,
            message=m.get("message", "")[:2000],
            confidence=0.8,
            source=Source.PYLINT,
            rule_id=msg_id,
        ))
    return findings
