from __future__ import annotations

from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
from typing import Iterator

from . import __version__
from .models import Finding, ReviewResult
from .providers import PRICE_SNAPSHOT_DATE


def make_record(result: ReviewResult | None, findings: list[Finding] | None = None, **meta) -> dict:
    rec: dict = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "reviewpilot_version": __version__,
        "price_snapshot": PRICE_SNAPSHOT_DATE,
        **meta,
    }
    if result is not None:
        rec.update({
            "model": result.model,
            "condition": result.condition or meta.get("condition", ""),
            "findings": [f.model_dump(mode="json") for f in result.findings],
            "dropped": len(result.dropped),
            "usage": result.usage.model_dump(),
            "wall_time_s": round(result.wall_time_s, 3),
            "units_reviewed": result.units_reviewed,
        })
        if result.dropped:
            rec["dropped_items"] = result.dropped
        if result.units_escalated:
            rec["units_escalated"] = result.units_escalated
        if result.units_not_escalated:
            rec["units_not_escalated"] = result.units_not_escalated
        if result.unread:
            rec["unread"] = len(result.unread)
        if result.errors:
            rec["error"] = "; ".join(result.errors)[:300]
    else:
        rec["findings"] = [f.model_dump(mode="json") for f in (findings or [])]
    return rec


def append(path: str | Path, record: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def read(path: str | Path) -> Iterator[dict]:
    p = Path(path)
    if not p.exists():
        return
    with (gzip.open(p, "rt", encoding="utf-8") if p.suffix == ".gz" else p.open(encoding="utf-8")) as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)
