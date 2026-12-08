from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from reviewpilot.config import ModelConfig
from reviewpilot.providers import ProviderError, make_provider

ROOT = Path(__file__).resolve().parents[1]
LABELS = {"judge": {"correct", "wrong_reason", "unsure"}, "witness": {"real_defect", "not_defect", "unsure"},
          "seeded": {"describes", "different_issue", "unsure"}}
SYSTEM = """You are a model annotator in a research labelling study. Follow the labelling guide below exactly.
Answer with one JSON object and nothing else: {"id": ..., "label": ..., "confidence": ..., "reason": ...}.

"""
_OBJECT = re.compile(r"\{[^{}]*\"label\"[^{}]*\}", re.S)


def excerpt(case: str, file: str, start: int, end: int, radius: int) -> str:
    path = ROOT / "benchmark" / "cases" / case / "repo" / file
    if not path.is_file():
        return "(file not available)"
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    lo, hi = max(1, start - radius), min(len(lines), end + radius)
    return "\n".join(f"{n:5d}  {lines[n - 1]}" for n in range(lo, hi + 1))


def span(text: str) -> tuple[int, int]:
    nums = [int(x) for x in re.findall(r"\d+", text)]
    return (nums[0], nums[-1]) if nums else (1, 1)


def prompt(item: dict) -> str:
    kind = item["kind"]
    if kind == "judge":
        file, lines = item["lines"].rsplit(":", 1)
        a, b = span(lines)
        parts = [f"Item {item['id']} (kind: judge), case {item['case']}, {item['lines']}",
                 f"Developer's fix:\n{item['fix']}", f"Review comment:\n{item['comment']}",
                 f"Code around the comment ({file}):\n{excerpt(item['case'], file, a, b, 25)}"]
    elif kind == "witness":
        line = int(item["line"])
        parts = [f"Item {item['id']} (kind: witness), case {item['case']}, {item['file']}:{line}, "
                 f"category {item['category']}", f"Review comment:\n{item['comment']}",
                 f"Test written by the reviewer (it fails on this code):\n{item['test']}",
                 f"Code ({item['file']}):\n{excerpt(item['case'], item['file'], line, line, 40)}"]
    else:
        a, b = span(item["comment_lines"])
        parts = [f"Item {item['id']} (kind: seeded), case {item['case']}, {item['file']}",
                 f"Planted defect at lines {item['defect_lines']} ({item['defect_category']}): {item['defect']}",
                 f"Review comment at lines {item['comment_lines']}:\n{item['comment']}",
                 f"Code ({item['file']}):\n{excerpt(item['case'], item['file'], a, b, 20)}"]
    return "\n\n".join(parts)


def parse(text: str, item: dict) -> dict | None:
    for match in reversed(_OBJECT.findall(text or "")):
        try:
            obj = json.loads(match)
        except json.JSONDecodeError:
            continue
        if obj.get("label") in LABELS[item["kind"]]:
            return {"id": item["id"], "label": obj["label"],
                    "confidence": obj.get("confidence") if obj.get("confidence") in ("high", "medium", "low")
                    else "low", "reason": str(obj.get("reason", ""))[:400]}
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description="Label items with one model annotator")
    ap.add_argument("--model", default="gpt-oss:20b")
    ap.add_argument("--provider", default="ollama")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--shard", default="")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    guide = (ROOT / "docs" / "labelling-guide.md").read_text(encoding="utf-8")
    items = [json.loads(line) for name in ("judge", "witness", "seeded")
             for line in (ROOT / "analysis" / "labelling" / f"items-{name}.jsonl").read_text().splitlines()]
    if args.shard:
        k, n = (int(x) for x in args.shard.split("/"))
        items = items[k - 1::n]
    provider = make_provider(ModelConfig(provider=args.provider, name=args.model, max_output_tokens=6000,
                                         timeout_s=900, reasoning_effort=args.effort or None))
    with args.out.open("w", encoding="utf-8") as out:
        for item in items:
            label = None
            for _ in range(2):
                try:
                    label = parse(provider.complete(SYSTEM + guide, prompt(item)).text, item)
                except ProviderError as e:
                    label = {"id": item["id"], "label": "unsure", "confidence": "low", "reason": f"error: {e}"[:400]}
                if label:
                    break
            label = label or {"id": item["id"], "label": "unsure", "confidence": "low", "reason": "unparsable reply"}
            out.write(json.dumps(label) + "\n")
            out.flush()
            print(item["id"], label["label"], flush=True)


if __name__ == "__main__":
    main()
