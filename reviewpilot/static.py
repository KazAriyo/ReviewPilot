"""Static analysis: Semgrep (fed to the model in C3, and part of the C0 baseline) and
Pylint (C0 baseline only). Both run on files on disk; neither executes the code.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from importlib import resources
from pathlib import Path

from .models import Category, Finding, Severity, Source

_SEMGREP_SEV = {"ERROR": Severity.HIGH, "WARNING": Severity.MEDIUM, "INFO": Severity.LOW}

# Pylint checks used for the baseline: all errors (likely bugs) plus warnings that map to
# the project's defect categories. Pure style checks are excluded so the baseline is not
# penalised for noise it would never be configured to produce in practice.
PYLINT_ENABLE = [
    "E",  # errors: undefined names, wrong call signatures, etc.
    "W0101", "W0102", "W0104", "W0106", "W0107", "W0108", "W0120", "W0123", "W0125", "W0143",
    "W0150", "W0199", "W0201", "W0212", "W0221", "W0222", "W0231", "W0404", "W0612", "W0613",
    "W0621", "W0631", "W0640", "W0702", "W0703", "W0706", "W0707", "W0718", "W0719", "W1113",
    "W1114", "W1503", "W1508", "W1510", "W1514", "W3101",
    "R1704", "R1710", "R1714", "R1716", "R1718", "R1721", "R1732",
]
_PYLINT_SECURITY = {"W0123", "W1510"}  # eval-used, subprocess-run-check
_PYLINT_LOGIC_WARNINGS = {
    "W0104", "W0106", "W0120", "W0125", "W0143", "W0199", "W0221", "W0222", "W0631", "W0640",
    "W1113", "W1114", "W1503", "W1508", "R1710", "R1714",
}


def bundled_rules_path() -> str:
    return str(resources.files("reviewpilot") / "rules" / "reviewpilot-python.yml")


def semgrep_available() -> bool:
    return shutil.which("semgrep") is not None


def run_semgrep(paths: list[str], root: str | Path, config: str | None = None, timeout: int = 120) -> list[Finding]:
    if not paths or not semgrep_available():
        return []
    root = Path(root)
    existing = [p for p in paths if (root / p).is_file()]
    if not existing:
        return []
    cmd = ["semgrep", "scan", "--config", config or bundled_rules_path(), "--json", "--metrics=off",
           "--quiet", "--disable-version-check", *existing]
    proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout, check=False)
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return []
    out: list[Finding] = []
    for r in data.get("results", []):
        extra = r.get("extra", {})
        meta = extra.get("metadata", {}) or {}
        cat = meta.get("category", "security")
        cwe = meta.get("cwe")
        if isinstance(cwe, list):
            cwe = cwe[0] if cwe else None
        if isinstance(cwe, str) and ":" in cwe:
            cwe = cwe.split(":")[0]
        out.append(Finding(
            file=Path(r["path"]).as_posix(),
            line_start=r["start"]["line"],
            line_end=r["end"]["line"],
            category=Category(cat) if cat in {c.value for c in Category} else Category.SECURITY,
            severity=_SEMGREP_SEV.get(extra.get("severity", "WARNING"), Severity.MEDIUM),
            title=r.get("check_id", "semgrep").split(".")[-1],
            message=extra.get("message", ""),
            confidence=0.8,
            cwe=cwe,
            source=Source.SEMGREP,
            rule_id=r.get("check_id", "").split(".")[-1],
        ))
    return out


def run_pylint(paths: list[str], root: str | Path, timeout: int = 180) -> list[Finding]:
    if not paths or shutil.which("pylint") is None:
        return []
    root = Path(root)
    existing = [p for p in paths if (root / p).is_file()]
    if not existing:
        return []
    cmd = ["pylint", "--output-format=json", "--disable=all", f"--enable={','.join(PYLINT_ENABLE)}",
           "--score=n", "--persistent=n", *existing]
    proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout, check=False)
    try:
        data = json.loads(proc.stdout or "[]")
    except json.JSONDecodeError:
        return []
    out: list[Finding] = []
    for m in data:
        mid = m.get("message-id", "")
        if mid in _PYLINT_SECURITY:
            cat = Category.SECURITY
        elif mid.startswith("E") or mid in _PYLINT_LOGIC_WARNINGS:
            cat = Category.LOGIC
        else:
            cat = Category.QUALITY
        line = max(1, int(m.get("line") or 1))
        end = m.get("endLine") or line
        out.append(Finding(
            file=Path(m["path"]).as_posix(),
            line_start=line,
            line_end=max(line, int(end)),
            category=cat,
            severity=Severity.HIGH if mid.startswith("E") else Severity.MEDIUM,
            title=m.get("symbol", mid),
            message=m.get("message", ""),
            confidence=0.8,
            source=Source.PYLINT,
            rule_id=mid,
        ))
    return out
