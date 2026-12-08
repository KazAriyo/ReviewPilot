import json

from reviewpilot.chunker import make_units
from reviewpilot.config import Config
from reviewpilot.context import RepoIndex, build_context
from reviewpilot.diff import parse_unified_diff
from reviewpilot.eval.benchmark import Case
from reviewpilot.eval.runner import run_llm_condition
from reviewpilot.pipeline import Reviewer
from reviewpilot.providers import MockProvider

STORE = '''"""Order storage."""

LIMIT = 10
OTHER = 3


class Store:
    """Keeps orders in memory."""

    def __init__(self):
        self.items = {}

    def total(self, key):
        found = lookup(self.items, key)
        return min(found, LIMIT)
'''

HELPERS = '''def lookup(items, key):
    return items.get(key, 0)
'''

DECOY = '''def lookup(items, key):
    raise RuntimeError("other package")
'''

CALLER = '''from shop.store import Store


def report(store: Store) -> int:
    first = store.total("a")
    return first + 1
'''


def project(root):
    (root / "shop").mkdir(parents=True)
    (root / "shop" / "__init__.py").write_text("", encoding="utf-8")
    (root / "shop" / "store.py").write_text(STORE.replace('"""Order storage."""',
                                                         '"""Order storage."""\nfrom shop.helpers import lookup'),
                                            encoding="utf-8")
    (root / "shop" / "helpers.py").write_text(HELPERS, encoding="utf-8")
    (root / "vendor" / "deep" / "pkg").mkdir(parents=True)
    (root / "vendor" / "deep" / "pkg" / "a.py").write_text(DECOY, encoding="utf-8")
    (root / "vendor" / "deep" / "pkg" / "b.py").write_text(DECOY, encoding="utf-8")
    (root / "shop" / "report.py").write_text(CALLER, encoding="utf-8")
    return root


def change_to_total(root) -> str:
    lines = (root / "shop" / "store.py").read_text(encoding="utf-8").splitlines()
    start = next(i for i, l in enumerate(lines) if "def total" in l) + 1
    body = lines[start - 1:]
    return ("diff --git a/shop/store.py b/shop/store.py\n--- a/shop/store.py\n+++ b/shop/store.py\n"
            f"@@ -{start - 1},0 +{start},{len(body)} @@\n" + "".join(f"+{l}\n" for l in body))


def test_imports_resolve_the_definition_the_file_uses(tmp_path):
    index = RepoIndex(project(tmp_path))
    assert index.files == 6
    assert [d.path for d in index.resolve("lookup", "shop/store.py")] == ["shop/helpers.py"]
    assert index.imports("shop/report.py")["Store"] == "shop.store.Store"
    assert index.module_file("shop.helpers") == "shop/helpers.py" and index.module_file("nope") is None
    assert [d.path for d in index.resolve("lookup", "vendor/deep/pkg/a.py")][0] == "vendor/deep/pkg/a.py"
    assert {r for r, _ in index.callers("total")} == {"shop/report.py"}
    outline = index.class_outline("shop/store.py", 16)
    assert outline[0].name == "Store" and "Keeps orders" in outline[0].source and outline[1].name == "__init__"
    assert [d.name for d in index.constants("shop/store.py", {"LIMIT", "x"})] == ["LIMIT"]
    assert index.window("shop/report.py", 5, 1).start == 4


def test_rich_context_adds_callers_constants_and_the_class(tmp_path):
    root = project(tmp_path)
    unit = make_units(parse_unified_diff(change_to_total(root)), 6000)[0]
    index = RepoIndex(root)
    plain, rich = build_context(unit, index, 2500), build_context(unit, index, 2500, rich=True)
    assert "call site of `total`" in rich and "call site" not in plain
    assert "module constant `LIMIT`" in rich and "OTHER" not in rich
    assert "constructor of the enclosing class" in rich and "class `Store`" in rich
    assert "shop/helpers.py" in rich and "vendor/deep" not in rich
    assert build_context(unit, index, 10, rich=True) == ""


def test_runner_reviews_against_the_full_checkout(tmp_path):
    root = project(tmp_path / "tree")
    case_dir = tmp_path / "case"
    (case_dir / "repo" / "shop").mkdir(parents=True)
    (case_dir / "repo" / "shop" / "store.py").write_text((root / "shop" / "store.py").read_text(encoding="utf-8"),
                                                         encoding="utf-8")
    (case_dir / "change.diff").write_text(change_to_total(root), encoding="utf-8")
    prompts = []
    provider = MockProvider(lambda s, u: prompts.append(u) or json.dumps({"findings": []}))
    cfg = Config()
    cfg.features.semgrep = False
    case = Case(id="r1", set="D6", path=case_dir)
    run_llm_condition([case], cfg, provider, "C7c", 1, tmp_path / "a.jsonl", progress=lambda m: None,
                      repo_map={"r1": str(root)})
    run_llm_condition([case], cfg, provider, "C7c", 1, tmp_path / "b.jsonl", progress=lambda m: None)
    assert "shop/helpers.py" in prompts[0] and "shop/helpers.py" not in prompts[1]
    first = Reviewer(cfg, provider, repo_root=root).index
    assert Reviewer(cfg, provider, repo_root=root).index is first


def test_index_survives_null_bytes_and_bad_escapes(tmp_path, recwarn):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "blob.py").write_bytes(b"x = 1\x00\n")
    (tmp_path / "pkg" / "rx.py").write_text('import re\n\ndef digits(s):\n    return re.findall("\\d+", s)\n')
    (tmp_path / "pkg" / "use.py").write_text("from pkg.rx import digits\n\ndef total(s):\n    return sum(digits(s))\n")
    index = RepoIndex(tmp_path)
    assert index.files == 3
    assert [d.path for d in index.lookup("digits")] == ["pkg/rx.py"]
    assert index.callers("digits") == [("pkg/use.py", 4)]
    assert index.enclosing("pkg/blob.py", 1) is None
    assert index.enclosing("pkg/rx.py", 4).name == "digits"
    assert not [w for w in recwarn if issubclass(w.category, SyntaxWarning)]


def test_parsed_trees_are_bounded(tmp_path):
    for i in range(40):
        (tmp_path / f"m{i}.py").write_text(f"def f{i}():\n    return {i}\n")
    index = RepoIndex(tmp_path)
    for i in range(40):
        assert index.enclosing(f"m{i}.py", 2).name == f"f{i}"
    assert index.enclosing("m0.py", 1).name == "f0"
