"""E4(U14):CASE 狀態覆蓋率 — 情境測試結束後列出未涵蓋的 CASE 標籤 / ELSE(含列舉名稱、範圍、巢狀 CASE、
FUNCTION_BLOCK(實例 / 實例陣列合併)與 FUNCTION 內的 CASE)、沒有 ELSE 時未對應任何標籤的選擇子值;
CLI `plc-st test`(`--require-coverage`、`--json`)、Web `/api/test` 的 `coverage` 欄位;
啟用覆蓋率不改變執行結果;30 題題庫參考解與 examples/ 情境覆蓋率皆為 100%。"""
import copy
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from plc_st import coverage
from plc_st.benchmark import load_tasks
from plc_st.cli import main
from plc_st.interpreter import VirtualPLC
from plc_st.parser import parse
from plc_st.scenario import run_scenario, run_scenario_detail, run_scenario_full
from plc_st.web import State, handle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


CLAMP = _read(os.path.join(ROOT, "examples", "clamp_resume.st"))
CLAMP_SC = json.loads(_read(os.path.join(ROOT, "examples", "clamp_resume.scenario.json")))
# 只走正常流程(從 IDLE 出發、沒有斷電再上電、沒有逾時):6/6 PASS 卻走不到 RESUME 與 ALARM(U14 實測情形)
CLAMP_HAPPY = json.loads(_read(os.path.join(ROOT, "examples", "clamp_resume.happy.json")))

BASIC = """PROGRAM p
VAR_INPUT x : INT; END_VAR
VAR_OUTPUT y : INT; END_VAR
CASE x OF
  1, 2: y := 10;
  5..9: y := 20;
  100:
    y := 30;
ELSE
  y := -1;
END_CASE;
END_PROGRAM"""


def _cov(src, steps, scan_ms=10):
    return run_scenario_full(src, {"scan_ms": scan_ms, "steps": steps})["coverage"]


def _items(case):
    return {it["label"]: it["covered"] for it in case["items"]}


class TestCoverageCore(unittest.TestCase):
    def test_labels_ranges_else(self):
        c = _cov(BASIC, [{"set": {"x": 1}}, {"set": {"x": 7}}, {"set": {"x": 8}}])
        self.assertEqual((c["total"], c["covered"], c["percent"]), (5, 2, 40.0))
        case = c["cases"][0]
        self.assertEqual(_items(case), {"1": True, "2": False, "5..9": True, "100": False, "ELSE": False})
        self.assertEqual(case["uncovered"], ["2", "100", "ELSE"])
        self.assertEqual((case["pou"], case["kind"], case["line"], case["selector"]), ("p", "program", 4, "x"))
        hits = {it["label"]: it["hits"] for it in case["items"]}
        self.assertEqual(hits["5..9"], 2)  # 範圍內任一值都算同一個標籤
        lines = {it["label"]: it["line"] for it in case["items"]}
        self.assertEqual((lines["1"], lines["2"], lines["5..9"], lines["100"], lines["ELSE"]), (5, 5, 6, 7, 9))

    def test_full_coverage(self):
        c = _cov(BASIC, [{"set": {"x": v}} for v in (1, 2, 5, 100, 42)])
        self.assertEqual((c["covered"], c["total"], c["percent"]), (5, 5, 100.0))
        self.assertEqual(c["cases"][0]["uncovered"], [])

    def test_no_case_program(self):
        c = _cov("PROGRAM p VAR x : INT; END_VAR x := x + 1; END_PROGRAM", [{"cycles": 3}])
        self.assertEqual((c["total"], c["covered"], c["percent"], c["cases"]), (0, 0, None, []))
        self.assertEqual(coverage.summary_lines(c), ["CASE 覆蓋率:程式沒有 CASE 敘述"])

    def test_unmatched_without_else(self):
        src = """PROGRAM p VAR_INPUT x : INT; END_VAR VAR y : INT; END_VAR
CASE x OF 1: y := 1; 2: y := 2; END_CASE; END_PROGRAM"""
        c = _cov(src, [{"set": {"x": v}} for v in (1, 7, 7, -3, *range(20, 40))])
        case = c["cases"][0]
        self.assertEqual(case["uncovered"], ["2"])
        self.assertEqual(case["unmatched"][:2], [7, -3])  # 去重、依出現順序
        self.assertEqual(len(case["unmatched"]), coverage.MAX_UNMATCHED)  # 最多記 8 個
        text = "\n".join(coverage.summary_lines(c))
        self.assertIn("沒有符合的標籤(無 ELSE", text)
        # 有 ELSE 時落入 ELSE,不記 unmatched
        c2 = _cov(BASIC, [{"set": {"x": 7777}}])
        self.assertEqual(c2["cases"][0]["unmatched"], [])
        self.assertTrue(_items(c2["cases"][0])["ELSE"])

    def test_nested_case_in_unexecuted_arm(self):
        src = """PROGRAM p
VAR_INPUT a : INT; b : INT; END_VAR
VAR y : INT; END_VAR
CASE a OF
  1: y := 1;
  2:
    CASE b OF
      10: y := 10;
      20: y := 20;
    END_CASE;
END_CASE;
END_PROGRAM"""
        c = _cov(src, [{"set": {"a": 1}}])
        self.assertEqual(len(c["cases"]), 2)
        outer, inner = c["cases"]
        self.assertEqual((outer["line"], inner["line"]), (4, 7))
        self.assertEqual(outer["uncovered"], ["2"])
        self.assertEqual(inner["uncovered"], ["10", "20"])  # 從未執行的分支內的 CASE 也列出
        c = _cov(src, [{"set": {"a": 2, "b": 20}}, {"set": {"a": 1}}])
        self.assertEqual(c["cases"][1]["uncovered"], ["10"])
        self.assertEqual((c["covered"], c["total"]), (3, 4))

    def test_case_inside_loops_and_if(self):
        src = """PROGRAM p
VAR i : INT; k : INT; y : INT; go : BOOL; END_VAR
FOR i := 0 TO 2 DO
  CASE i OF 0: y := y + 1; 1: y := y + 2; 3: y := 0; END_CASE;
END_FOR;
WHILE k < 1 DO k := k + 1; CASE k OF 1: y := y + 1; END_CASE; END_WHILE;
REPEAT CASE k OF 1: y := 0; ELSE y := 1; END_CASE; UNTIL TRUE END_REPEAT;
IF go THEN CASE y OF 0: y := 1; END_CASE; END_IF;
END_PROGRAM"""
        c = _cov(src, [{"cycles": 1}])
        self.assertEqual([x["line"] for x in c["cases"]], [4, 6, 7, 8])
        self.assertEqual([x["uncovered"] for x in c["cases"]], [["3"], [], ["ELSE"], ["0"]])

    def test_enum_labels_and_unmatched_names(self):
        src = """TYPE E_S : (IDLE, RUN := 10, HOLD := 20, ALARM := 99); END_TYPE
PROGRAM p
VAR_INPUT s : E_S; END_VAR
VAR y : INT; END_VAR
CASE s OF
  IDLE: y := 0;
  E_S#RUN: y := 1;
  E_S#ALARM: y := 9;
END_CASE;
END_PROGRAM"""
        c = _cov(src, [{"set": {"s": "RUN"}}, {"set": {"s": "HOLD"}}, {"set": {"s": 7}}])
        case = c["cases"][0]
        self.assertEqual(case["uncovered"], ["E_S#IDLE", "E_S#ALARM"])  # 裸名稱也顯示成 型別#成員
        self.assertEqual(case["unmatched"], ["E_S#HOLD", "7(不是 E_S 的成員)"])
        self.assertIn("⚠ 未覆蓋狀態:p 第 5 行 CASE s:E_S#IDLE, E_S#ALARM", coverage.summary_lines(c))

    def test_constant_and_negative_labels(self):
        src = """PROGRAM p
VAR CONSTANT K_A : INT := 5; K_B : INT := 6; K_C : INT := 8; END_VAR
VAR_INPUT x : INT; END_VAR
VAR y : INT; END_VAR
CASE x OF -1: y := 1; K_A: y := 2; K_B..K_C: y := 3; 2 * K_A: y := 4; END_CASE;
END_PROGRAM"""
        c = _cov(src, [{"set": {"x": 5}}, {"set": {"x": 8}}, {"set": {"x": 10}}])
        self.assertEqual(_items(c["cases"][0]), {"-1": False, "K_A": True, "K_B..K_C": True, "2 * K_A": True})

    def test_fb_case_merged_across_instances_and_array(self):
        src = """FUNCTION_BLOCK FB_Step
VAR_INPUT go : BOOL; END_VAR
VAR st : INT; END_VAR
CASE st OF
  0: IF go THEN st := 1; END_IF;
  1: st := 2;
  2: st := 0;
  3: st := 0;
END_CASE;
END_FUNCTION_BLOCK
FUNCTION_BLOCK FB_Unused
VAR m : INT; END_VAR
CASE m OF 0: m := 1; END_CASE;
END_FUNCTION_BLOCK
PROGRAM p
VAR ax : ARRAY[1..3] OF FB_Step; one : FB_Step; never : FB_Unused; END_VAR
ax[1](go := TRUE);
ax[2](go := FALSE);
END_PROGRAM"""
        c = _cov(src, [{"cycles": 1}])
        fb = [x for x in c["cases"] if x["pou"] == "FB_Step"][0]
        self.assertEqual(fb["kind"], "fb")
        self.assertEqual(fb["uncovered"], ["1", "2", "3"])
        hits = {it["label"]: it["hits"] for it in fb["items"]}
        self.assertEqual(hits["0"], 2)  # ax[1]、ax[2] 兩個實例合併計算
        c = _cov(src, [{"cycles": 3}])
        fb = [x for x in c["cases"] if x["pou"] == "FB_Step"][0]
        self.assertEqual(fb["uncovered"], ["3"])
        unused = [x for x in c["cases"] if x["pou"] == "FB_Unused"][0]
        self.assertEqual(unused["uncovered"], ["0"])  # 宣告但從未呼叫的 FB 實例:全部未覆蓋

    def test_function_case(self):
        src = """FUNCTION F_Code : INT
VAR_INPUT k : INT; END_VAR
CASE k OF 1: F_Code := 10; 2: F_Code := 20; ELSE F_Code := 0; END_CASE;
END_FUNCTION
PROGRAM p
VAR_INPUT x : INT; END_VAR
VAR y : INT; END_VAR
y := F_Code(x);
END_PROGRAM"""
        c = _cov(src, [{"set": {"x": 2}}, {"set": {"x": 9}}])
        f = c["cases"][0]
        self.assertEqual((f["pou"], f["kind"], f["uncovered"]), ("F_Code", "function", ["1"]))

    def test_else_line_in_ast(self):
        ast = parse(BASIC)
        s = ast["body"][0]
        self.assertEqual((s[0], s[4], s[5], s[6]), ("case", 4, [5, 6, 7], 9))
        no_else = parse("PROGRAM p VAR x : INT; END_VAR CASE x OF 1: x := 2; END_CASE; END_PROGRAM")["body"][0]
        self.assertEqual(no_else[6], 0)


class TestScenarioCoverage(unittest.TestCase):
    def test_u14_happy_path_misses_resume_and_alarm(self):
        """實測情形:情境從初始狀態出發全部 PASS,卻沒有走過「斷電再上電 → RESUME」這條最危險的路徑。"""
        res = run_scenario_full(CLAMP, CLAMP_HAPPY)
        self.assertTrue(all(s["passed"] for s in res["steps"]))
        cov = res["coverage"]
        self.assertEqual((cov["covered"], cov["total"]), (5, 7))
        self.assertEqual(cov["cases"][0]["uncovered"], ["E_Clamp#RESUME", "E_Clamp#ALARM"])
        self.assertIn("⚠ 未覆蓋狀態:clamp_resume 第 46 行 CASE st:E_Clamp#RESUME, E_Clamp#ALARM",
                      coverage.summary_lines(cov))

    def test_full_example_scenario_with_warm_restart(self):
        res = run_scenario_full(CLAMP, CLAMP_SC)
        self.assertEqual(run_scenario(CLAMP, CLAMP_SC), [])
        cov = res["coverage"]
        self.assertEqual((cov["covered"], cov["total"], cov["percent"]), (7, 7, 100.0))
        # 覆蓋率在 restart 之後持續累計(RESUME 只在 warm restart 之後出現)
        resume = [it for it in cov["cases"][0]["items"] if it["label"] == "E_Clamp#RESUME"][0]
        self.assertGreaterEqual(resume["hits"], 2)

    def test_happy_file_is_subset_of_full(self):
        """clamp_resume.happy.json = 完整情境的正常流程步驟(手冊 8.4 的對照組)。"""
        idx = [CLAMP_SC["steps"].index(s) for s in CLAMP_HAPPY["steps"]]
        self.assertEqual(idx, [0, 1, 2, 3, 9, 10])
        self.assertEqual(CLAMP_HAPPY["invariants"], CLAMP_SC["invariants"])

    def test_manual_section_matches_cli(self):
        """手冊 8.4 的指令列輸出與實際執行結果相同。"""
        man = _read(os.path.join(ROOT, "docs", "user_manual.md"))
        i = man.index("### 8.4 CASE 狀態覆蓋率")
        sec = man[i:man.index("\n#", i + 1)]  # 到下一個標題(E7 起 8.4 後面接 8.5)
        blocks = sec.split("```")[1::2]
        cmds = [b.strip() for b in blocks if b.strip().startswith("plc-st test")]
        self.assertEqual(len(cmds), 1)
        outs = blocks[blocks.index(next(b for b in blocks if b.strip().startswith("plc-st test"))) + 1]
        runs = [ln for ln in cmds[0].splitlines() if ln.startswith("plc-st test")]
        got = []
        for ln in runs:
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(io.StringIO()):
                rc = main(ln.split()[1:])
            got.append(buf.getvalue().rstrip("\n"))
            got.append(f"exit {rc}")
        self.assertEqual(outs.strip(), "\n".join(got))

    def test_detail_api_unchanged(self):
        steps = run_scenario_detail(CLAMP, CLAMP_SC)
        self.assertIsInstance(steps, list)
        self.assertEqual(steps, run_scenario_full(CLAMP, CLAMP_SC)["steps"])
        # 評測診斷 probe_late(複製 PLC 多掃 1 週期)與覆蓋率記錄並存
        bad = copy.deepcopy(CLAMP_SC)
        bad["steps"][1]["expect"]["st"] = "LIFT"
        steps = run_scenario_detail(CLAMP, bad, probe_late=True)
        chk = [c for c in steps[1]["checks"] if not c["pass"]][0]
        self.assertIn("late_ok", chk)

    def test_coverage_does_not_change_execution(self):
        """啟用覆蓋率記錄前後,每個掃描週期的快照完全相同(題庫參考解 + 範例)。"""
        progs = [(t.reference, 40) for t in load_tasks()]
        progs += [(CLAMP, 40), (BASIC, 5)]
        for src, n in progs:
            a, b = VirtualPLC(src, scan_ms=100), VirtualPLC(src, scan_ms=100)
            b.coverage = {}
            for _ in range(n):
                a.scan(1)
                b.scan(1)
                self.assertEqual(a.snapshot(), b.snapshot())

    def test_benchmark_and_examples_full_coverage(self):
        """30 題題庫參考解的情境、examples/ 的情境:有 CASE 的都必須 100% 覆蓋(之後改情境不能退步)。"""
        n_case = 0
        for t in load_tasks():
            cov = run_scenario_full(t.reference, t.scenario)["coverage"]
            if cov["total"]:
                n_case += 1
                self.assertEqual(cov["covered"], cov["total"], f"{t.id}: {coverage.summary_lines(cov)}")
        self.assertGreaterEqual(n_case, 10)
        ex = os.path.join(ROOT, "examples")
        pairs = [("enum_station.st", "enum_station.scenario.json"), ("clamp_resume.st", "clamp_resume.scenario.json")]
        for st, sc in pairs:
            cov = run_scenario_full(_read(os.path.join(ex, st)), _read(os.path.join(ex, sc)))["coverage"]
            self.assertEqual(cov["percent"], 100.0, st)


class TestCliAndWeb(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.st = os.path.join(self.tmp, "c.st")
        with open(self.st, "w", encoding="utf-8") as f:
            f.write(CLAMP)
        self.full = os.path.join(self.tmp, "full.json")
        self.happy = os.path.join(self.tmp, "happy.json")
        for p, sc in ((self.full, CLAMP_SC), (self.happy, CLAMP_HAPPY)):
            with open(p, "w", encoding="utf-8") as f:
                json.dump(sc, f, ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def _run(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(["test", *args])
        return rc, out.getvalue(), err.getvalue()

    def test_cli_prints_coverage(self):
        rc, out, _ = self._run(self.st, self.happy)
        self.assertEqual(rc, 0)  # 沒有 --require-coverage 時覆蓋率不影響 exit code
        self.assertEqual(out.splitlines()[0], "PASS")
        self.assertIn("CASE 覆蓋率 5/7 個標籤(71.4%)", out)
        self.assertIn("⚠ 未覆蓋狀態:clamp_resume 第 46 行 CASE st:E_Clamp#RESUME, E_Clamp#ALARM", out)

    def test_cli_require_coverage(self):
        rc, out, _ = self._run(self.st, self.happy, "--require-coverage")
        self.assertEqual(rc, 1)
        self.assertIn("FAIL coverage: 71.4% < 100%", out)
        rc, out, _ = self._run(self.st, self.happy, "--require-coverage", "70")
        self.assertEqual(rc, 0)
        rc, out, _ = self._run(self.st, self.full, "--require-coverage")
        self.assertEqual((rc, out.splitlines()), (0, ["PASS", "CASE 覆蓋率 7/7 個標籤(100%)"]))
        rc, _, err = self._run(self.st, self.full, "--require-coverage", "150")
        self.assertEqual(rc, 1)
        self.assertIn("--require-coverage must be between 0 and 100", err)

    def test_cli_failures_still_reported(self):
        bad = copy.deepcopy(CLAMP_SC)
        bad["steps"][1]["expect"]["st"] = "LIFT"
        p = os.path.join(self.tmp, "bad.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(bad, f, ensure_ascii=False)
        rc, out, _ = self._run(self.st, p)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL step 啟動 → 夾緊: st expected 'LIFT' got 'CLAMP'", out)
        self.assertIn("CASE 覆蓋率", out)

    def test_cli_no_case_output_unchanged(self):
        motor = os.path.join(ROOT, "examples", "motor.st")
        sc = os.path.join(ROOT, "examples", "motor_scenario.json")
        rc, out, _ = self._run(motor, sc)
        self.assertEqual((rc, out), (0, "PASS\n"))  # 沒有 CASE 的程式輸出與 E4 前相同
        rc, out, _ = self._run(motor, sc, "--require-coverage")
        self.assertEqual((rc, out), (0, "PASS\nCASE 覆蓋率:程式沒有 CASE 敘述\n"))

    def test_cli_json(self):
        rc, out, _ = self._run(self.st, self.happy, "--json", "--require-coverage")
        j = json.loads(out)
        self.assertEqual(rc, 1)
        self.assertTrue(j["passed"])
        self.assertEqual(j["failures"], [])
        self.assertEqual(j["coverage"]["cases"][0]["uncovered"], ["E_Clamp#RESUME", "E_Clamp#ALARM"])
        self.assertEqual(len(j["steps"]), 6)

    def test_web_api_coverage(self):
        code, j = handle("POST", "/api/test", {"code": CLAMP, "scenario": json.dumps(CLAMP_HAPPY)}, State())
        self.assertEqual(code, 200)
        self.assertTrue(j["passed"])
        self.assertEqual((j["coverage"]["covered"], j["coverage"]["total"]), (5, 7))
        it = {x["label"]: x for x in j["coverage"]["cases"][0]["items"]}
        self.assertEqual(it["E_Clamp#RESUME"]["line"], 75)
        self.assertFalse(it["E_Clamp#RESUME"]["covered"])
        json.dumps(j)  # 可序列化
        code, j = handle("POST", "/api/test", {"code": CLAMP, "scenario": "{\"steps\": [{\"set\": {\"nope\": 1}}]}"},
                         State())
        self.assertEqual(code, 400)
        self.assertNotIn("coverage", j)


if __name__ == "__main__":
    unittest.main()
