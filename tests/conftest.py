import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "benchmark" / "cases"

SIMPLE_DIFF = """diff --git a/app/calc.py b/app/calc.py
--- a/app/calc.py
+++ b/app/calc.py
@@ -1,4 +1,6 @@
 def add(a, b):
     return a + b
+
+def div(a, b):
+    return a / b

 x = 1
diff --git a/app/new.py b/app/new.py
--- /dev/null
+++ b/app/new.py
@@ -0,0 +1,2 @@
+import os
+os.system(cmd)
"""


@pytest.fixture
def simple_diff():
    return SIMPLE_DIFF


@pytest.fixture
def cases_dir():
    if not CASES.exists():
        import subprocess, sys
        subprocess.run([sys.executable, str(ROOT / "benchmark" / "build_examples.py")], check=True)
    return CASES


def findings_json(*items):
    return json.dumps({"findings": list(items)})
