"""C1:實務工控題庫架構 + 前 10 題;情境逐週期不變式(invariants)與 observe;點位表多欄位錯誤。"""
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout

from plc_st.benchmark import TASK_DIR, Task, load_tasks, points_mismatch, validate_source, validate_task
from plc_st.cli import main
from plc_st.lexer import STError
from plc_st.scenario import run_scenario, run_scenario_detail
from plc_st.tags import parse_tags, preview_tags

try:
    import lxml  # noqa: F401
    HAVE_LXML = True
except ImportError:
    HAVE_LXML = False


def task(tid):
    return load_tasks(ids=[tid])[0]


class TestBenchmarkTasks(unittest.TestCase):
    def test_at_least_ten_tasks_with_unique_ids(self):
        tasks = load_tasks()
        self.assertGreaterEqual(len(tasks), 10)
        self.assertEqual(len({t.id for t in tasks}), len(tasks))
        for t in tasks:
            self.assertTrue(t.requirement and t.title, t.slug)
            spec = json.loads(t.scenario)
            self.assertTrue(spec.get("invariants"), f"{t.id} 缺少逐週期安全/互鎖條件")

    def test_every_reference_passes(self):
        for t in load_tasks():
            with self.subTest(t.id):
                r = validate_task(t, xsd=HAVE_LXML)
                self.assertEqual(r["points"], [])
                self.assertEqual(r["check"], [])
                self.assertEqual(r["scenario"], [])
                self.assertEqual(r["export"].get("plcopen"), "ok")
                self.assertGreaterEqual(r["export_ok"], 3)
                self.assertTrue(r["passed"])

    def test_prompt_includes_points_table(self):
        t = task("BM-02")
        p = t.prompt()
        self.assertIn("互鎖", p)
        self.assertIn("fwd_btn,BOOL,IN", p)

    def test_filter_by_slug_and_missing_file(self):
        self.assertEqual([t.id for t in load_tasks(ids=["03_star_delta"])], ["BM-03"])
        d = tempfile.mkdtemp()
        try:
            shutil.copytree(os.path.join(TASK_DIR, "01_motor_start_stop"), os.path.join(d, "x"))
            os.remove(os.path.join(d, "x", "points.csv"))
            with self.assertRaisesRegex(STError, "points.csv"):
                load_tasks(d)
        finally:
            shutil.rmtree(d)

    def test_duplicate_id_rejected(self):
        d = tempfile.mkdtemp()
        try:
            for n in ("a", "b"):
                shutil.copytree(os.path.join(TASK_DIR, "01_motor_start_stop"), os.path.join(d, n))
            with self.assertRaisesRegex(STError, "重複"):
                load_tasks(d)
        finally:
            shutil.rmtree(d)


class TestMutantsAreCaught(unittest.TestCase):
    """故意寫錯的解答必須被題庫抓出(避免情境寫得太鬆)。"""

    def fails(self, tid, old, new, where):
        t = task(tid)
        self.assertIn(old, t.reference)
        r = validate_source(t, t.reference.replace(old, new), xsd=False)
        self.assertFalse(r["passed"], f"{tid} 變異未被抓到")
        self.assertTrue(any(where in m for m in r["scenario"] + r["points"] + r["check"]),
                        f"{tid}: 期望含 {where!r},實際 {r['scenario'] + r['points']}")
        return r

    def test_start_priority_instead_of_stop(self):
        self.fails("BM-01", "IF stop OR fault_lamp THEN", "IF start THEN motor := TRUE; ELSIF stop OR fault_lamp THEN",
                   "停止按下時馬達不得運轉")

    def test_missing_interlock(self):
        self.fails("BM-02", "  ELSIF rev_btn AND NOT fwd_btn THEN\n    rev := TRUE;\n  END_IF;\nEND_IF;",
                   "  END_IF;\nEND_IF;\nIF rev_btn AND NOT stop THEN rev := TRUE; END_IF;", "正逆轉互鎖")

    def test_star_delta_overlap(self):
        self.fails("BM-03", "km_star := km_main AND NOT t_star.Q;\nkm_delta := km_main AND t_gap.Q AND NOT km_star;",
                   "km_star := km_main AND NOT t_gap.Q;\nkm_delta := km_main AND t_star.Q;", "星形三角形互鎖")

    def test_no_retain_loses_count(self):
        t = task("BM-07")
        src = t.reference.replace("VAR RETAIN", "VAR")
        r = validate_source(t, src, xsd=False)
        self.assertFalse(r["passed"])
        self.assertTrue(any("RETAIN" in m for m in r["points"]))

    def test_level_reset_instead_of_edge(self):
        self.fails("BM-10", "ELSIF reset_edge.Q THEN", "ELSIF reset THEN", "不得自動復歸")

    def test_lamp_not_flashing(self):
        self.fails("BM-08", "  lamp := flash;", "  lamp := TRUE;", "lamp(observe)")

    def test_wrong_point_type(self):
        t = task("BM-05")
        r = validate_source(t, t.reference.replace("level : INT;", "level : REAL;"), xsd=False)
        self.assertTrue(any("型別 REAL" in m for m in r["points"]))


class TestInvariants(unittest.TestCase):
    SRC = """PROGRAM P
VAR_INPUT a : BOOL; END_VAR
VAR_OUTPUT x : BOOL; y : BOOL; n : INT; END_VAR
n := n + 1;
x := a;
y := a AND n > 3;
END_PROGRAM"""

    def test_violation_reports_first_cycle_once(self):
        spec = {"invariants": [{"name": "xy", "expr": "NOT (x AND y)"}],
                "steps": [{"set": {"a": True}, "cycles": 6}]}
        fails = run_scenario(self.SRC, spec)
        self.assertEqual(len(fails), 1)
        self.assertEqual(fails[0]["var"], "⚠ xy")
        self.assertEqual(fails[0]["cycle"], 4)

    def test_step_invariant_only_in_its_step(self):
        spec = {"steps": [{"cycles": 2, "invariants": ["NOT x"]}, {"set": {"a": True}, "cycles": 2}]}
        self.assertEqual(run_scenario(self.SRC, spec), [])
        spec["steps"][1]["invariants"] = ["NOT x"]
        self.assertEqual(len(run_scenario(self.SRC, spec)), 1)

    def test_bad_expression_and_non_bool(self):
        with self.assertRaisesRegex(STError, "invariant"):
            run_scenario(self.SRC, {"invariants": ["x AND"], "steps": [{}]})
        with self.assertRaisesRegex(STError, "unexpected"):
            run_scenario(self.SRC, {"invariants": ["x y"], "steps": [{}]})
        with self.assertRaisesRegex(STError, "not BOOL"):
            run_scenario(self.SRC, {"invariants": ["n + 1"], "steps": [{}]})
        with self.assertRaisesRegex(STError, "unknown|nope"):
            run_scenario(self.SRC, {"invariants": ["nope"], "steps": [{}]})

    def test_detail_includes_cycle_and_expr(self):
        d = run_scenario_detail(self.SRC, {"invariants": [{"name": "noy", "expr": "NOT y"}],
                                           "steps": [{"set": {"a": True}, "cycles": 5}]})
        c = d[0]["checks"][0]
        self.assertFalse(d[0]["passed"])
        self.assertEqual((c["cycle"], c["expr"]), (4, "NOT y"))

    def test_observe(self):
        src = """PROGRAM P
VAR_OUTPUT b : BOOL; END_VAR
b := NOT b;
END_PROGRAM"""
        self.assertEqual(run_scenario(src, {"steps": [{"cycles": 3, "observe": {"b": [True, False]}}]}), [])
        fails = run_scenario(src, {"steps": [{"cycles": 1, "observe": {"b": [True, False]}}]})
        self.assertEqual(fails[0]["var"], "b(observe)")
        self.assertIs(fails[0]["expected"], False)
        with self.assertRaisesRegex(STError, "observe"):
            run_scenario(src, {"steps": [{"observe": {"b": []}}]})


class TestPointsAndTags(unittest.TestCase):
    def test_points_mismatch_messages(self):
        pts = "name,type,direction,init,comment\na,BOOL,IN,,\nb,INT,OUT,,\nk,INT,CONST,3,\nc,BOOL,IN,,\n"
        src = """PROGRAM P
VAR_INPUT a : BOOL; END_VAR
VAR b : INT; k : INT := 3; END_VAR
END_PROGRAM"""
        m = points_mismatch(src, pts)
        self.assertTrue(any(x.startswith("b: 區段") for x in m))
        self.assertTrue(any("CONSTANT" in x for x in m))
        self.assertTrue(any(x == "c: 未宣告" for x in m))

    def test_extra_columns_are_an_error(self):
        bad = "name,type,direction,init,comment\nrun,BOOL,IN,,a,b\n"
        with self.assertRaisesRegex(STError, "too many columns"):
            parse_tags(bad)
        p = preview_tags(bad)
        self.assertEqual(p["errors"], 1)
        self.assertIn("雙引號", p["rows"][0]["error"])
        self.assertEqual(parse_tags('name,type,direction,init,comment\nrun,BOOL,IN,,"a,b"\n')[0]["comment"], "a,b")


class TestCli(unittest.TestCase):
    def test_bench_command(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["bench", "--tasks", "BM-01,BM-07", "--no-xsd"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("PASS  BM-01", out)
        self.assertIn("2 題;通過 2", out)


if __name__ == "__main__":
    unittest.main()
