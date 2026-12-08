from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from common import BENCH, load_reviews
from reviewpilot.eval.scoring import score_case
from reviewpilot.models import Finding

HERE = Path(__file__).parent / "labelling"
SEED = 2027


def comment(title: str, message: str) -> str:
    return f"{title}\n{message}".strip()


def judge_items(spot: Path) -> tuple[list[dict], dict]:
    items, hidden = [], {}
    for row in json.loads(spot.read_text(encoding="utf-8")):
        items.append({"id": row["id"], "kind": "judge", "case": row["case"], "lines": row["lines"],
                      "fix": row["fix"], "comment": row["comment"]})
        hidden[row["id"]] = row["judge"]
    return items, hidden


def witness_items(sample: Path) -> tuple[list[dict], dict]:
    items, hidden = [], {}
    for n, line in enumerate(sample.read_text(encoding="utf-8").splitlines(), 1):
        row = json.loads(line)
        iid = f"W{n:03d}"
        items.append({"id": iid, "kind": "witness", "case": row["case"], "file": row["file"], "line": row["line"],
                      "category": row["category"], "comment": comment(row["title"], row["message"]),
                      "test": row["test"]})
        hidden[iid] = {"status": row["status"], "on_fixed": row["on_fixed"]}
    return items, hidden


def seeded_items(args: argparse.Namespace, n: int) -> list[dict]:
    cases, records, adjudications = load_reviews(args, "C3")
    pool = []
    for rec in records:
        case = cases.get(rec["case_id"])
        if case is None or case.set != "D1-test":
            continue
        findings = [Finding.model_validate(f) for f in rec.get("findings", [])]
        score = score_case(case, findings, adjudications=adjudications.get(case.id, {}))
        for f in score.tp_findings:
            defect = next(d for d in case.defects if d.file == f.file and f.overlaps(d.line_start, d.line_end, 5))
            pool.append((case.id, rec.get("run", 1), f, defect))
    rng = random.Random(SEED)
    chosen = rng.sample(pool, n)
    items = []
    for k, (cid, _, f, d) in enumerate(chosen, 1):
        items.append({"id": f"S{k:03d}", "kind": "seeded", "case": cid, "file": f.file,
                      "comment_lines": f"{f.line_start}-{f.line_end}", "defect_lines": f"{d.line_start}-{d.line_end}",
                      "defect": d.description, "defect_category": d.category.value,
                      "comment": comment(f.title, f.message)})
    return items


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the blind labelling packs")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--spot", type=Path, required=True)
    ap.add_argument("--sample", type=Path, required=True)
    ap.add_argument("--bench", type=Path, default=BENCH)
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--exclude", type=Path, default=None)
    ap.add_argument("--seeded", type=int, default=30)
    ap.add_argument("--hidden", type=Path, required=True)
    args = ap.parse_args()
    j, hidden_j = judge_items(args.spot)
    w, hidden_w = witness_items(args.sample)
    s = seeded_items(args, args.seeded)
    for name, rows in (("items-judge", j), ("items-witness", w), ("items-seeded", s)):
        (HERE / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (Path(args.hidden)).write_text(json.dumps({"judge": hidden_j, "witness": hidden_w}, indent=1),
                                      encoding="utf-8")
    print(len(j), len(w), len(s))


if __name__ == "__main__":
    main()
