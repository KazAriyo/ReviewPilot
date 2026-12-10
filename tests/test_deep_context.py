from reviewpilot.chunker import make_units
from reviewpilot.context import RepoIndex, attribute_names, build_context, is_class, outline
from reviewpilot.diff import parse_unified_diff

PRIORITY = '''import enum


class Priority(enum.IntEnum):
    LOW = 1
    HIGH = 2
'''

ACCOUNT = '''class Account:
    def __init__(self, owner):
        self.owner = owner

    @property
    def display_label(self):
        return self.owner.title()
'''

BIG = "class Upload:\n    LIMIT = 10\n\n" + "".join(
    f"    def step_{i}(self, value):\n        value += {i}\n        return value\n\n" for i in range(15))

CHANGE = '''from shop.priority import Priority
from shop.upload import Upload


def rank(account, upload):
    level = Priority.HIGH
    name = account.display_label
    kept = Upload()
    return level, name, kept
'''


def project(root):
    (root / "shop").mkdir(parents=True)
    (root / "shop" / "__init__.py").write_text("", encoding="utf-8")
    (root / "shop" / "priority.py").write_text(PRIORITY, encoding="utf-8")
    (root / "shop" / "account.py").write_text(ACCOUNT, encoding="utf-8")
    (root / "shop" / "upload.py").write_text(BIG, encoding="utf-8")
    (root / "shop" / "rank.py").write_text(CHANGE, encoding="utf-8")
    lines = CHANGE.splitlines()
    return ("--- a/shop/rank.py\n+++ b/shop/rank.py\n"
            f"@@ -0,0 +1,{len(lines)} @@\n" + "".join(f"+{l}\n" for l in lines))


def test_attribute_names_skip_calls_builtins_and_short_names():
    unit = make_units(parse_unified_diff(
        "--- a/m.py\n+++ b/m.py\n@@ -1,0 +1,2 @@\n+x = a.display_label + b.go()\n+y = c.id + d.items()\n"),
        6000)[0]
    assert attribute_names(unit) == ["display_label"]


def test_large_classes_are_outlined(tmp_path):
    project(tmp_path)
    index = RepoIndex(tmp_path)
    big = index.lookup("Upload")[0]
    assert is_class(big) and not is_class(index.lookup("display_label")[0])
    text = outline(big)
    assert "class Upload:" in text and "LIMIT = 10" in text and "def step_14" in text
    assert "value +=" not in text


def test_deep_context_adds_used_names_attributes_and_outlines(tmp_path):
    unit = make_units(parse_unified_diff(project(tmp_path)), 6000)[0]
    index = RepoIndex(tmp_path)
    rich = build_context(unit, index, 2500, rich=True)
    deep = build_context(unit, index, 2500, rich=True, deep=True)
    assert "definition of `Priority`" not in rich and "definition of `.display_label`" not in rich
    assert "value += 3" in rich
    assert "definition of `Priority`" in deep and "HIGH = 2" in deep
    assert "definition of `.display_label`" in deep and "return self.owner.title()" in deep
    assert "definition of `Upload` (outline)" in deep and "value += 3" not in deep
    assert build_context(unit, index, 2500, deep=True) == deep
