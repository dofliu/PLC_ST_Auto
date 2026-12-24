"""A3:CI 設定與範例批次檢查腳本(tools/ci_examples.py)。"""
import glob
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import ci_examples  # noqa: E402

try:
    import lxml  # noqa: F401
    HAVE_LXML = True
except ImportError:
    HAVE_LXML = False


class CiWorkflow(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, ".github", "workflows", "ci.yml"), encoding="utf-8") as f:
            self.yml = f.read()

    def test_runs_unittest_xsd_and_examples(self):
        self.assertIn("python -m unittest discover -s tests", self.yml)
        self.assertIn("lxml", self.yml)  # 沒有 lxml 時 XSD 測試會被略過
        self.assertIn("python tools/ci_examples.py", self.yml)

    def test_ui_scripts_referenced_exist(self):
        for line in self.yml.splitlines():
            line = line.strip()
            if line.startswith("node tests/"):
                self.assertTrue(os.path.exists(os.path.join(ROOT, line.split()[1])), line)

    def test_every_ui_script_runs_in_ci(self):
        for f in sorted(glob.glob(os.path.join(ROOT, "tests", "ui_*.js"))):      # F2:ui_e2e、M34–M43、ui_ui8 原本只在本機跑
            self.assertIn(f"node tests/{os.path.basename(f)} ", self.yml)

    def test_no_tabs(self):  # YAML 不允許 tab 縮排
        self.assertNotIn("\t", self.yml)


class CiExamples(unittest.TestCase):
    def test_every_scenario_has_program(self):
        pairs = list(ci_examples.scenario_pairs())
        # E11 H4 / H6:機架範例(含子資料夾)的情境;E12:所有範例子資料夾(examples/multiaxis/),工作區 POU 片段檔的情境除外
        every = glob.glob(os.path.join(ROOT, "examples", "**", "*scenario.json"), recursive=True)
        parts = [sc for sc in every if os.path.normpath(sc.replace("_scenario.json", ".st").replace(".scenario.json", ".st"))
                 in ci_examples.ws_parts(os.path.dirname(sc))]
        self.assertEqual([os.path.relpath(x, ROOT).replace(os.sep, "/") for x in parts], ["examples/workspace/main.scenario.json"])
        self.assertEqual(len(pairs), len(every) - len(parts))
        self.assertGreaterEqual(len(pairs), 3)
        rel = [os.path.relpath(sc, ROOT).replace(os.sep, "/") for _, sc in pairs]
        self.assertIn("examples/multiaxis/lift4.scenario.json", rel)
        self.assertIn("examples/rack/mixer_1215c/mixer.scenario.json", rel)
        for st, sc in pairs:
            self.assertTrue(os.path.exists(st), sc)

    def test_script_passes_without_xsd(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "ci_examples.py"), "--no-xsd"],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("失敗 0", r.stdout)

    @unittest.skipUnless(HAVE_LXML, "lxml not installed")
    def test_script_passes_with_xsd(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "ci_examples.py")],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
