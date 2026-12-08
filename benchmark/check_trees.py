from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from reviewpilot.chunker import estimate_tokens, make_units
from reviewpilot.context import RepoIndex, build_context
from reviewpilot.diff import parse_unified_diff
from reviewpilot.eval.benchmark import load_case


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the review context for each case from its full checkout")
    ap.add_argument("repo_map", type=Path)
    ap.add_argument("cases", nargs="+", type=Path)
    ap.add_argument("--budget", type=int, default=2500)
    args = ap.parse_args()
    trees = json.loads(args.repo_map.read_text(encoding="utf-8"))
    for case_dir in args.cases:
        case = load_case(case_dir)
        tree = trees.get(case.id)
        if tree is None:
            print(json.dumps({"case": case.id, "tree": False}), flush=True)
            continue
        started = time.perf_counter()
        index = RepoIndex(Path(tree))
        built = time.perf_counter() - started
        units = make_units(parse_unified_diff(case.diff), 6000)
        plain = "\n\n".join(build_context(u, index, args.budget) for u in units)
        rich = "\n\n".join(build_context(u, index, args.budget, rich=True) for u in units)
        print(json.dumps({"case": case.id, "tree": True, "files": index.files, "index_s": round(built, 1),
                          "seconds": round(time.perf_counter() - started, 1), "plain_tokens": estimate_tokens(plain),
                          "rich_tokens": estimate_tokens(rich), "call_sites": rich.count("# call site of")}),
              flush=True)


if __name__ == "__main__":
    main()
