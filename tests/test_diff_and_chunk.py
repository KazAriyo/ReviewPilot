from reviewpilot.chunker import make_units
from reviewpilot.diff import parse_unified_diff


def test_parses_files_and_new_side_line_numbers(simple_diff):
    patches = parse_unified_diff(simple_diff)
    assert [p.path for p in patches] == ["app/calc.py", "app/new.py"]
    calc, new = patches[0], patches[1]
    assert calc.commentable_lines == {1, 2, 3, 4, 5, 6, 7}
    assert calc.hunks[0].added_code_lines == [4, 5]
    assert new.commentable_lines == {1, 2}


def test_deleted_and_binary_files_are_skipped():
    diff = (
        "diff --git a/old.py b/old.py\n--- a/old.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x = 1\n"
        "diff --git a/img.png b/img.png\nBinary files a/img.png and b/img.png differ\n"
    )
    assert not parse_unified_diff(diff)


def test_no_newline_marker_and_removed_lines():
    diff = (
        "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n x = 1\n-y = 2\n+y = 3\n"
        "\\ No newline at end of file\n"
    )
    patches = parse_unified_diff(diff)
    assert len(patches) == 1
    p = patches[0]
    assert p.commentable_lines == {1, 2}
    assert p.hunks[0].added_code_lines == [2]
    rendered = p.hunks[0].render()
    assert "    2 +y = 3" in rendered
    assert "      -y = 2" in rendered


def test_large_file_is_split_by_hunk():
    hunks = []
    for i in range(5):
        start = 1 + i * 100
        body = "".join(f"+line_{i}_{j} = {'x' * 60}\n" for j in range(30))
        hunks.append(f"@@ -{start},0 +{start},30 @@\n{body}")
    diff = "diff --git a/big.py b/big.py\n--- a/big.py\n+++ b/big.py\n" + "".join(hunks)
    patches = parse_unified_diff(diff)
    units = make_units(patches, max_tokens=1200)
    assert len(units) > 1
    assert sum(len(u.hunks) for u in units) == 5
    assert all(u.path == "big.py" for u in units)
