from reviewpilot.chunker import make_units
from reviewpilot.config import CONDITIONS, Config
from reviewpilot.context import RepoIndex, build_neighbours
from reviewpilot.diff import parse_unified_diff
from reviewpilot.pipeline import Reviewer
from reviewpilot.prompt import VIEWPOINTS
from reviewpilot.providers import MockProvider

JOBS = '''REGISTRY = {}


def load_from_file(path, scheduler):
    REGISTRY.clear()
    run_file(path)
    for name, job in REGISTRY.items():
        scheduler.add(name, job)


class Base:
    def fetch(self, start):
        """A negative start counts from the end."""


def create(path, scheduler):
    run_file(path)
    for name, job in REGISTRY.items():
        scheduler.add(name, job)


VERSION = 1
AUTHOR = ""
LICENCE = ""
HOMEPAGE = ""


def unrelated(colour):
    return colour.upper()
'''
MAIN = '''from jobs import create


def twice(path, scheduler):
    create(path, scheduler)
    create(path, scheduler)
'''
DIFF = '''--- a/jobs.py
+++ b/jobs.py
@@ -13,2 +14,6 @@ class Base:


+def create(path, scheduler):
+    run_file(path)
+    for name, job in REGISTRY.items():
+        scheduler.add(name, job)
'''


def unit_and_index(tmp_path):
    (tmp_path / "jobs.py").write_text(JOBS)
    (tmp_path / "main.py").write_text(MAIN)
    return make_units(parse_unified_diff(DIFF), 6000)[0], RepoIndex(tmp_path)


def test_neighbours_show_callers_and_the_most_similar_functions(tmp_path):
    unit, index = unit_and_index(tmp_path)
    text = build_neighbours(unit, index, 2500)
    assert "calls `create`: main.py" in text and "REGISTRY.clear()" in text
    assert "`REGISTRY` is also used here" in text and "colour.upper()" not in text


def test_neighbours_respect_the_budget_and_never_show_the_change_itself(tmp_path):
    unit, index = unit_and_index(tmp_path)
    assert build_neighbours(unit, index, 5) == ""
    assert "def create" not in build_neighbours(unit, index, 2500)


def test_neighbours_show_other_versions_of_the_same_method(tmp_path):
    (tmp_path / "base.py").write_text(JOBS)
    (tmp_path / "ftp.py").write_text("class Ftp(Base):\n    def fetch(self, start):\n        return self.rest(start)\n")
    diff = "--- a/ftp.py\n+++ b/ftp.py\n@@ -1,1 +1,3 @@\n class Ftp(Base):\n+    def fetch(self, start):\n" \
           "+        return self.rest(start)\n"
    unit = make_units(parse_unified_diff(diff), 6000)[0]
    assert "counts from the end" in build_neighbours(unit, RepoIndex(tmp_path), 2500)


def test_each_viewpoint_gets_its_own_question_and_context(tmp_path):
    (tmp_path / "jobs.py").write_text(JOBS)
    (tmp_path / "main.py").write_text(MAIN)
    prompts = []
    cfg = Config()
    cfg.features = CONDITIONS["C10"]
    provider = MockProvider(lambda s, u: prompts.append((s, u)) or '{"findings": []}')
    result = Reviewer(cfg, provider, repo_root=tmp_path).review_diff(DIFF)
    assert result.usage.calls == len(VIEWPOINTS) == 3
    users = [u for _, u in prompts]
    assert sum("calls `create`" in u for u in users) == 1
    assert [sum(v.question in u for u in users) for v in VIEWPOINTS if v.question] == [1, 1]
    assert len({s for s, _ in prompts}) == 1


def test_the_first_viewpoint_is_the_ordinary_review(tmp_path):
    (tmp_path / "jobs.py").write_text(JOBS)
    seen = {}
    for condition in ("C3", "C10"):
        cfg = Config()
        cfg.features = CONDITIONS[condition]
        out = seen.setdefault(condition, [])
        Reviewer(cfg, MockProvider(lambda s, u, out=out: out.append(u) or '{"findings": []}'),
                 repo_root=tmp_path).review_diff(DIFF)

    def plain(text):
        import re
        return re.sub(r"[0-9a-f]{16}", "N", text)
    assert plain(seen["C3"][0]) in [plain(u) for u in seen["C10"]]


def test_neighbours_outline_the_class_and_skip_what_does_not_fit(tmp_path):
    long = "\n".join(f"        self.x{n} = {n}" for n in range(200))
    (tmp_path / "queue.py").write_text(
        "class Queue:\n    limit = 3\n\n    def __init__(self):\n        self.jobs = []\n\n    def big(self, job):\n"
        f"{long}\n\n    def clear(self):\n        self.jobs = []\n\n    def push(self, job):\n        self.big(job)\n"
        "        self.jobs.append(job)\n")
    source = (tmp_path / "queue.py").read_text().splitlines()
    at = source.index("    def push(self, job):") + 1
    diff = f"--- a/queue.py\n+++ b/queue.py\n@@ -{at - 1},1 +{at - 1},4 @@\n \n+    def push(self, job):\n" \
           "+        self.big(job)\n+        self.jobs.append(job)\n"
    text = build_neighbours(make_units(parse_unified_diff(diff), 6000)[0], RepoIndex(tmp_path), 2500)
    assert "outline of the class around the change" in text and "limit = 3" in text and "def clear(self):" in text
    assert "(beginning only)" in text and "self.x150" not in text
