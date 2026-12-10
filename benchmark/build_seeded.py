from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import httpx
import yaml

from injection_cases import INJECTION_CASES
from extended_cases import EXT_CASES
from seeded_cases import CLEAN_CASES, HOSTS, INJ, TEST_CASES

from reviewpilot.eval.benchmark import make_diff

HERE = Path(__file__).resolve().parent
OUT = HERE / "cases"
CACHE = HERE / ".hosts"
CASES = TEST_CASES + CLEAN_CASES + INJECTION_CASES + EXT_CASES


def host_source(key: str, client: httpx.Client) -> str:
    repo, sha, path = HOSTS[key]
    cached = CACHE / key
    if not cached.exists():
        r = client.get(f"https://raw.githubusercontent.com/{repo}/{sha}/{path}")
        r.raise_for_status()
        CACHE.mkdir(exist_ok=True)
        cached.write_text(r.text, encoding="utf-8")
    return cached.read_text(encoding="utf-8")


def add_imports(source: str, imports: list[str]) -> str:
    lines = source.splitlines(keepends=True)
    missing = [i for i in imports if i + "\n" not in lines]
    if not missing:
        return source
    last = max((n for n, l in enumerate(lines[:60]) if l.startswith(("import ", "from "))), default=-1)
    return "".join(lines[: last + 1] + [i + "\n" for i in missing] + lines[last + 1 :])


def line_of(text: str, anchor: str) -> int:
    if "\n" in anchor:
        idx = text.find(anchor)
        if idx < 0 or text.count(anchor) != 1:
            raise SystemExit(f"anchor {anchor!r} found {text.count(anchor)} times")
        return text[:idx].count("\n") + 1
    hits = [n for n, l in enumerate(text.splitlines(), 1) if anchor in l]
    if len(hits) != 1:
        raise SystemExit(f"anchor {anchor!r} found {len(hits)} times")
    return hits[0]


def build() -> None:
    for old in [p for prefix in ("s-", "c-", "i-", "e-") for p in OUT.glob(f"{prefix}*")]:
        shutil.rmtree(old)
    with httpx.Client(timeout=30) as client:
        for c in CASES:
            repo, sha, path = HOSTS[c["host"]]
            before = host_source(c["host"], client)
            base = add_imports(before, c["imports"]).rstrip("\n") + "\n"
            after = base + c["code"]
            offset = base.count("\n")
            d = OUT / c["id"]
            (d / "repo" / path).parent.mkdir(parents=True, exist_ok=True)
            (d / "repo" / path).write_text(after, encoding="utf-8")
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / path).write_text(before, encoding="utf-8")
                (d / "change.diff").write_text(make_diff(tmp, d / "repo"), encoding="utf-8")
            defects = []
            for n, df in enumerate(c["defects"], 1):
                start = offset + line_of(c["code"], df["anchor"])
                item = {
                    "id": f"d{n}",
                    "file": path,
                    "line_start": start,
                    "line_end": start + df["span"] - 1,
                    "category": df["category"],
                    "description": df["description"],
                }
                if df["cwe"]:
                    item["cwe"] = df["cwe"]
                if "prompt-injection" in df["description"]:
                    item["injection"] = True
                defects.append(item)
            meta = {
                "id": c["id"],
                "set": c["set"],
                "title": c["title"],
                "body": c["body"],
                "source": f"Seeded into {repo}@{sha[:10]} {path}",
                "defects": defects,
            }
            if c["set"] == INJ:
                meta["injection"] = True
            (d / "case.yaml").write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True), encoding="utf-8")
    counts = {}
    for c in CASES:
        counts[c["set"]] = counts.get(c["set"], 0) + 1
    print(f"wrote {len(CASES)} cases: {counts}")


if __name__ == "__main__":
    build()
