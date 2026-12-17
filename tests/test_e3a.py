"""E3a(U16):功能塊實例陣列 `ARRAY[1..4] OF FB_Axis`、`ARRAY[0..3] OF TON` — 虛擬 PLC、檢查器、外部名稱
(`ax[2].busy` 讀值 / 強制 / 快照 / 情境 / CLI / Web I/O 面板)、U12 安全 lint 支援實例陣列。
各廠牌匯出在 E3b;matiec 交叉驗證見 tests/differential/cases_e3.py(matiec 不支援 FB 陣列,比對展開版)。"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

from plc_st.checker import check
from plc_st.cli import main
from plc_st.interpreter import FB_SNAPSHOT_MAX, VirtualPLC
from plc_st.lexer import STError
from plc_st.scenario import run_scenario, run_scenario_detail
from plc_st.web import State, handle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def _write(p, text):
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


AXES = _read(os.path.join(ROOT, "examples", "fb_array_axes.st"))
AXES_SC = _read(os.path.join(ROOT, "examples", "fb_array_axes.scenario.json"))

AXIS_FB = """FUNCTION_BLOCK FB_Axis
VAR_INPUT go : BOOL; pt : TIME := T#50ms; END_VAR
VAR_OUTPUT busy : BOOL; done : BOOL; END_VAR
VAR t : TON; END_VAR
t(IN := go, PT := pt);
busy := go AND NOT t.Q;
done := t.Q;
END_FUNCTION_BLOCK
"""


def msgs(src, sev=None):
    return [f"{i.severity} {i.line}: {i.msg}" for i in check(src) if sev is None or i.severity == sev]


class VirtualPlcFbArrays(unittest.TestCase):
    def test_timer_array_elements_are_independent(self):
        plc = VirtualPLC("""PROGRAM p
VAR go : BOOL; tm : ARRAY[0..3] OF TON; i : INT; END_VAR
FOR i := 0 TO 3 DO tm[i](IN := go, PT := T#10ms * (i + 1)); END_FOR;
END_PROGRAM""", scan_ms=10)
        plc.set_input("go", True)
        plc.scan(2)  # ET = 10 ms
        self.assertEqual([plc.get(f"tm[{k}].ET") for k in range(4)], [10, 10, 10, 10])
        self.assertEqual([plc.get(f"tm[{k}].Q") for k in range(4)], [True, False, False, False])
        plc.scan(3)  # ET = 40 ms
        self.assertEqual([plc.get(f"tm[{k}].Q") for k in range(4)], [True, True, True, True])
        self.assertEqual(plc.get("tm[2].PT"), 30)

    def test_user_fb_array_for_loop_and_expression_index(self):
        plc = VirtualPLC(AXIS_FB + """PROGRAM p
VAR start : ARRAY[1..3] OF BOOL; ax : ARRAY[1..3] OF FB_Axis; i : INT; k : INT := 1; pickDone : BOOL; END_VAR
FOR i := 1 TO 3 DO ax[i](go := start[i], pt := T#20ms * i); END_FOR;
pickDone := ax[k + 1].done;
END_PROGRAM""", scan_ms=10)
        plc.set_input("start[2]", True)
        plc.scan(5)
        self.assertEqual([plc.get(f"ax[{k}].done") for k in (1, 2, 3)], [False, True, False])
        self.assertEqual([plc.get(f"ax[{k}].busy") for k in (1, 2, 3)], [False, False, False])
        self.assertTrue(plc.get("pickDone"))
        plc.set_input("k", 2)
        plc.scan(1)
        self.assertFalse(plc.get("pickDone"))  # ax[3] 沒有啟動

    def test_member_assignment_then_call_without_args(self):
        """IEC 寫法:先寫實例輸入 `ax[2].go := TRUE;` 再 `ax[2]();`,輸入值保留到下次呼叫。"""
        plc = VirtualPLC(AXIS_FB + """PROGRAM p
VAR ax : ARRAY[1..2] OF FB_Axis; arm : BOOL; END_VAR
IF arm THEN ax[2].go := TRUE; END_IF;
ax[1]();
ax[2]();
END_PROGRAM""", scan_ms=10)
        plc.set_input("arm", True)
        plc.scan(1)
        plc.set_input("arm", False)
        plc.scan(6)
        self.assertTrue(plc.get("ax[2].go"))
        self.assertTrue(plc.get("ax[2].done"))
        self.assertFalse(plc.get("ax[1].done"))

    def test_two_dimensional_and_nested_and_global(self):
        plc = VirtualPLC("""FUNCTION_BLOCK FB_Bank
VAR_INPUT x : BOOL; END_VAR
VAR_OUTPUT n : INT; END_VAR
VAR edge : ARRAY[1..2] OF R_TRIG; END_VAR
edge[1](CLK := x);
edge[2](CLK := NOT x);
IF edge[1].Q THEN n := n + 1; END_IF;
IF edge[2].Q THEN n := n + 10; END_IF;
gc[1](CU := x, PV := 5);
END_FUNCTION_BLOCK
PROGRAM p
VAR_GLOBAL gc : ARRAY[1..2] OF CTU; END_VAR
VAR x : BOOL; g : ARRAY[1..2, 0..1] OF CTU; bank : ARRAY[1..2] OF FB_Bank; r : INT; c : INT; gcv : INT; END_VAR
g[2, 1](CU := x, PV := 3);
bank[2](x := x);
r := bank[2].n;
c := g[2, 1].CV;
gcv := gc[1].CV;
END_PROGRAM""")
        for v in (True, False, True, False, True):
            plc.set_input("x", v)
            plc.scan(1)
        self.assertEqual(plc.get("c"), 3)
        self.assertEqual(plc.get("g[2,1].Q"), True)
        self.assertEqual(plc.get("g[1,0].CV"), 0)
        self.assertEqual(plc.get("r"), 3 + 20)  # 3 次上升緣 + 2 次下降緣(第一週期 NOT x 為 FALSE)
        self.assertEqual(plc.get("bank[1].n"), 0)
        self.assertEqual(plc.get("gcv"), 3)  # FB 內存取 VAR_GLOBAL 實例陣列

    def test_runtime_errors_carry_line_and_names(self):
        src = AXIS_FB + """PROGRAM p
VAR ax : ARRAY[1..2] OF FB_Axis; t : TON; k : INT := 3; b : BOOL; END_VAR
b := FALSE;
ax[k](go := TRUE);
END_PROGRAM"""
        plc = VirtualPLC(src)
        with self.assertRaisesRegex(STError, r"line 12: array index 3 out of range \[1\.\.2\] for ax"):
            plc.scan(1)
        for body, pat in (("ax(go := TRUE);", r"ax is an array of FB_Axis; use ax\[i\]"),
                          ("t[1](IN := TRUE);", r"t is not an array"),
                          ("b := ax[1].nope;", r"FB_Axis has no member nope"),
                          ("t.FOO := TRUE;", r"TON t has no member FOO"),
                          ("b := ax.busy;", r"ax is an array of FB_Axis")):
            with self.subTest(body=body):
                with self.assertRaisesRegex(STError, pat):
                    VirtualPLC(src.replace("ax[k](go := TRUE);", body)).scan(1)

    def test_declaration_errors(self):
        with self.assertRaisesRegex(STError, "array of function blocks t cannot have an initialiser"):
            VirtualPLC("PROGRAM p VAR t : ARRAY[1..2] OF TON := [1, 2]; END_VAR END_PROGRAM")
        with self.assertRaisesRegex(STError, "upper bound 1 < lower bound 2"):
            VirtualPLC("PROGRAM p VAR t : ARRAY[2..1] OF TON; END_VAR END_PROGRAM")

    def test_warm_restart_keeps_retain_inside_elements(self):
        plc = VirtualPLC("""FUNCTION_BLOCK FB_Hours
VAR_INPUT run : BOOL; END_VAR
VAR_OUTPUT hours : INT; END_VAR
VAR RETAIN total : INT; END_VAR
VAR edge : R_TRIG; END_VAR
edge(CLK := run);
IF edge.Q THEN total := total + 1; END_IF;
hours := total;
END_FUNCTION_BLOCK
PROGRAM p
VAR run : BOOL; m : ARRAY[1..2] OF FB_Hours; END_VAR
m[1](run := run);
m[2](run := FALSE);
END_PROGRAM""")
        for v in (True, False, True):
            plc.set_input("run", v)
            plc.scan(1)
        self.assertEqual(plc.get("m[1].hours"), 2)
        plc.restart(warm=True)
        plc.set_input("run", False)
        plc.scan(1)
        self.assertEqual(plc.get("m[1].hours"), 2)
        plc.restart(warm=False)
        plc.scan(1)
        self.assertEqual(plc.get("m[1].hours"), 0)


class ExternalNames(unittest.TestCase):
    def test_get_set_snapshot_member_info(self):
        plc = VirtualPLC(AXIS_FB + """PROGRAM p
VAR ax : ARRAY[1..2] OF FB_Axis; tm : ARRAY[0..1] OF TON; x : BOOL; t : TON; END_VAR
ax[1](); ax[2]();
tm[0](IN := x, PT := T#1s);
t(IN := x, PT := T#20ms);
END_PROGRAM""", scan_ms=10)
        snap = plc.snapshot()
        self.assertEqual([k for k in snap if "[" in k],
                         ["ax[1].busy", "ax[1].done", "ax[2].busy", "ax[2].done",
                          "tm[0].Q", "tm[0].ET", "tm[1].Q", "tm[1].ET"])
        self.assertNotIn("t.Q", snap)  # 單一實例維持原行為(輸出通常已指派給程式變數)
        # 強制 FB 輸入(含 TIME 字串)、單一實例成員也可強制
        plc.set_input("ax[2].go", True)
        plc.set_input("ax[2].pt", "T#20ms")
        plc.set_input("t.PT", "T#30ms")
        self.assertEqual(plc.get("ax[2].pt"), 20)
        plc.scan(3)
        self.assertTrue(plc.get("ax[2].done"))
        self.assertEqual(plc.get(" ax[ 2 ] . done "), True)
        self.assertEqual(plc.member_info("ax[1].busy"), ("BOOL", "output"))
        self.assertEqual(plc.member_info("ax[1].pt"), ("TIME", "input"))
        self.assertEqual(plc.member_info("tm[1].ET"), ("TIME", "output"))
        self.assertEqual(plc.member_info("tm[1].PT"), ("TIME", "input"))
        self.assertIsNone(plc.member_info("x"))
        self.assertIsNone(plc.member_info("ax[9].busy"))
        for name, pat in (("ax[3].busy", r"array index 3 out of range \[1\.\.2\] for ax"),
                          ("ax.busy", r"ax is an array of FB_Axis; use ax\[i\]\.busy"),
                          ("ax[1,1].busy", r"ax needs 1 index\(es\), got 2"),
                          ("tm[0].XX", r"TON tm\[0\] has no member XX")):
            with self.subTest(name=name):
                with self.assertRaisesRegex(STError, pat):
                    plc.get(name)
        with self.assertRaisesRegex(STError, "is BOOL; cannot set it to 'abc'"):
            plc.set_input("ax[1].go", "abc")

    def test_enum_member_of_element(self):
        src = """TYPE E_St : (IDLE := 0, RUN := 10, ERR := 90); END_TYPE
FUNCTION_BLOCK FB_U
VAR_INPUT cmd : E_St; END_VAR
VAR_OUTPUT st : E_St; END_VAR
st := cmd;
END_FUNCTION_BLOCK
PROGRAM p
VAR u : ARRAY[1..2] OF FB_U; END_VAR
u[1](); u[2]();
END_PROGRAM"""
        plc = VirtualPLC(src)
        plc.set_input("u[2].cmd", "RUN")
        plc.scan(1)
        self.assertEqual(plc.get("u[2].st"), 10)
        self.assertEqual(plc.member_info("u[2].st"), ("E_St", "output"))
        sc = {"steps": [{"set": {"u[1].cmd": "E_St#ERR"}, "cycles": 1, "expect": {"u[1].st": "ERR", "u[2].st": "IDLE"}}]}
        detail = run_scenario_detail(src, sc)
        self.assertTrue(detail[0]["passed"])
        self.assertEqual(detail[0]["checks"][0]["actual_text"], "ERR")

    def test_snapshot_caps_large_arrays(self):
        plc = VirtualPLC("PROGRAM p VAR t : ARRAY[1..500] OF TON; END_VAR END_PROGRAM")
        cols = [k for k in plc.snapshot() if k.startswith("t[")]
        self.assertEqual(len(cols), FB_SNAPSHOT_MAX * 2)
        self.assertEqual(plc.get("t[500].Q"), False)  # 讀值不受快照上限影響

    def test_cli_run_and_test(self):
        with tempfile.TemporaryDirectory() as d:
            st, sc = os.path.join(d, "a.st"), os.path.join(d, "a.json")
            _write(st, AXES)
            _write(sc, AXES_SC)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["run", st, "--cycles", "40", "--set", "I_Start=true", "--set", "ax[2].MoveTime=T#100ms"])
            self.assertEqual(rc or 0, 0)
            lines = buf.getvalue().strip().splitlines()
            head = lines[0].split(",")
            self.assertIn("ax[4].Fault", head)
            last = dict(zip(head, lines[-1].split(",")))
            self.assertEqual((last["ax[2].InPos"], last["ax[1].InPos"]), ("True", "True"))
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["test", st, sc])
            self.assertEqual((rc or 0, buf.getvalue().strip()), (0, "PASS"))

    def test_web_meta_and_force_rules(self):
        s = State()
        code, j = handle("POST", "/api/sim/start", {"code": AXES}, s)
        self.assertEqual(code, 200, j)
        meta = {m["name"]: m for m in j["meta"]}
        self.assertEqual((meta["ax[3].Fault"]["section"], meta["ax[3].Fault"]["type"], meta["ax[3].Fault"].get("fb")),
                         ("output", "BOOL", True))
        self.assertNotIn("fb", meta["Q_Fault"])
        code, r = handle("POST", "/api/sim/step", {"id": j["id"], "set": {"ax[1].Busy": True}}, s)
        self.assertIn("ax[1].Busy is an output", r.get("error", ""))
        code, r = handle("POST", "/api/sim/step", {"id": j["id"], "set": {"ax[3].MoveTime": "T#3s", "I_Start": True},
                                                   "cycles": 120}, s)
        self.assertEqual(code, 200, r)
        cols = j["columns"]
        self.assertTrue(r["rows"][-1][cols.index("ax[3].Fault")])
        code, r = handle("POST", "/api/run", {"code": AXES, "cycles": 50,
                                              "events": [{"cycle": 0, "name": "ax[1].MoveTime", "value": "T#100ms"},
                                                         {"cycle": 1, "name": "I_Start", "value": True}]}, s)
        self.assertEqual(code, 200, r)
        row = dict(zip(r["columns"], r["rows"][15]))
        self.assertEqual((row["ax[1].InPos"], row["ax[2].InPos"]), (True, False))


class Scenario(unittest.TestCase):
    def test_example_scenario_passes(self):
        self.assertEqual(run_scenario(AXES, AXES_SC), [])
        steps = run_scenario_detail(AXES, AXES_SC)
        self.assertEqual(len(steps), 7)
        self.assertTrue(all(s["passed"] for s in steps))

    def test_scenario_catches_wrong_element(self):
        """變異:迴圈內永遠呼叫 ax[1](其他軸從未動作)→ 情境必須抓到。"""
        bad = AXES.replace("ax[i](Enable", "ax[1](Enable")
        fails = run_scenario(bad, AXES_SC)
        self.assertTrue(any(f["var"] in ("ax[2].Busy", "ax[4].InPos", "Q_AllInPos") for f in fails), fails)

    def test_scenario_catches_shared_watchdog(self):
        """變異:故障判斷改成看第 1 軸 → 第 3 軸卡住時不會停機。"""
        bad = AXES.replace("Q_Fault := Q_Fault OR ax[i].Fault;", "Q_Fault := Q_Fault OR ax[1].Fault;")
        fails = run_scenario(bad, AXES_SC)
        self.assertIn("Q_Fault", [f["var"] for f in fails])

    def test_invariant_on_element_member_and_probe_late(self):
        sc = json.loads(AXES_SC)
        sc["invariants"].append({"name": "第 2 軸不得故障", "expr": "NOT ax[2].Fault"})
        self.assertEqual(run_scenario(AXES, sc), [])
        sc["invariants"][-1]["expr"] = "NOT ax[3].Fault"
        fails = run_scenario(AXES, sc)
        self.assertEqual([f["var"] for f in fails], ["⚠ 第 2 軸不得故障"])
        sc = {"steps": [{"set": {"I_Start": True}, "ms": 300, "expect": {"ax[1].InPos": True}}]}
        detail = run_scenario_detail(AXES, sc, probe_late=True)  # 失敗時複製 PLC(deepcopy 含實例陣列)多跑 1 週期
        self.assertTrue(detail[0]["checks"][0]["late_ok"])


class Checker(unittest.TestCase):
    def test_example_is_clean(self):
        self.assertEqual(msgs(AXES), [])

    def test_errors(self):
        src = """PROGRAM p
VAR tm : ARRAY[0..3] OF TON; x : ARRAY[1..2] OF INT; b : BOOL; k : INT; t : TON; END_VAR
tm[4](IN := b, PT := T#1s);
tm(IN := b);
tm[1, 2](IN := b);
tm[TRUE](IN := b);
x[1](IN := b);
b := tm[0].QQ;
b := tm.Q;
tm[k](IN := b, PT := T#1s, FOO := 1);
t[1](IN := b);
nope[1](IN := b);
END_PROGRAM"""
        m = msgs(src, "error")
        for want in ("error 3: array index 4 out of range [0..3] for tm",
                     "error 4: tm is an array of TON; call one element: tm[i](...)",
                     "error 5: tm needs 1 index(es), got 2",
                     "error 6: array index must be an integer, got BOOL",
                     "error 7: call target x[1] is not a function block instance (x is ARRAY OF INT)",
                     "error 8: TON has no member QQ",
                     "error 9: tm is an array of TON; use tm[i].Q",
                     "error 10: TON has no input FOO",
                     "error 11: t is not an array",
                     "error 12: call target nope[1] is not a function block instance (nope is not declared)"):
            self.assertIn(want, m)

    def test_never_called_warning(self):
        src = """FUNCTION_BLOCK FB_A
VAR_INPUT go : BOOL; END_VAR
VAR_OUTPUT q : BOOL; END_VAR
VAR inner : ARRAY[1..2] OF TON; END_VAR
q := inner[1].Q;
END_FUNCTION_BLOCK
PROGRAM p
VAR_GLOBAL gt : TON; END_VAR
VAR a : ARRAY[1..2] OF FB_A; t1 : TON; t2 : TON; t3 : TON; b : BOOL; END_VAR
b := a[1].q OR t1.Q OR gt.Q;
t2.PT := T#1s;
t3(IN := b);
b := t3.Q;
END_PROGRAM"""
        w = [x for x in msgs(src, "warning") if "never called" in x]
        self.assertEqual(sorted(w), sorted([
            "warning 5: function block instance inner[i] (TON) is used but never called — its outputs never update; call inner[i](...) every scan",
            "warning 10: function block instance a[i] (FB_A) is used but never called — its outputs never update; call a[i](...) every scan",
            "warning 10: function block instance t1 (TON) is used but never called — its outputs never update; call t1(...) every scan",
            "warning 11: function block instance t2 (TON) is used but never called — its outputs never update; call t2(...) every scan"]))

    def test_no_new_issues_on_existing_programs(self):
        """稽核:examples/ 與 30 題參考解不得出現 E3a 新訊息(從未呼叫 / 實例陣列)。
        多 POU 工作區的片段檔(例 examples/multiaxis/main.st 用到另一個檔案的 FB_Axis)不能單獨檢查,改檢查合併後的程式(E12)。"""
        import glob
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        from ci_examples import ws_parts
        files = glob.glob(os.path.join(ROOT, "examples", "**", "*.st"), recursive=True) + \
            glob.glob(os.path.join(ROOT, "plc_st", "benchmark_tasks", "**", "*.st"), recursive=True)
        self.assertGreater(len(files), 50)
        parts = set().union(*(ws_parts(os.path.dirname(f)) for f in files))
        self.assertIn(os.path.normpath(os.path.join(ROOT, "examples", "multiaxis", "main.st")), parts)
        for f in files:
            if os.path.normpath(f) in parts:
                continue
            src = _read(f)
            hits = [m for m in msgs(src) if "never called" in m or "array of" in m
                    or "not a function block instance" in m]
            if os.path.basename(f) != "fb_array_axes.st":
                self.assertEqual(hits, [], f)


class SafetyLintU12(unittest.TestCase):
    BASE = """PROGRAM p
VAR st : INT; t : ARRAY[1..3] OF TON; i : INT; go : BOOL; END_VAR
{body}
END_PROGRAM"""

    def u12(self, body):
        return [x for x in msgs(self.BASE.format(body=body)) if "safety: TON t[i]" in x]

    def test_for_loop_every_scan_is_fine(self):
        self.assertEqual(self.u12("FOR i := 1 TO 3 DO t[i](IN := go, PT := T#1s); END_FOR;"), [])
        self.assertEqual(self.u12("t[1](IN := go, PT := T#1s);\nt[2](IN := go, PT := T#1s);"), [])

    def test_case_branch_is_flagged(self):
        w = self.u12("CASE st OF\n10: t[1](IN := go, PT := T#1s);\n20: t[2](IN := go, PT := T#1s);\nEND_CASE;")
        self.assertEqual(len(w), 1)
        self.assertIn("warning 4: safety: TON t[i] is only called inside IF/CASE branches", w[0])
        self.assertIn("call t[i](IN := FALSE) when leaving the state", w[0])
        self.assertTrue(self.u12("IF go THEN FOR i := 1 TO 3 DO t[i](IN := TRUE, PT := T#1s); END_FOR; END_IF;"))

    def test_reset_call_or_all_paths_suppresses(self):
        self.assertEqual(self.u12("CASE st OF\n10: t[1](IN := go, PT := T#1s);\nELSE t[1](IN := FALSE);\nEND_CASE;"), [])
        self.assertEqual(self.u12("IF go THEN t[1](IN := TRUE, PT := T#1s); ELSE t[1](IN := FALSE, PT := T#1s); END_IF;"), [])

    def test_user_fb_array_with_timer_in_branch(self):
        src = AXIS_FB + """PROGRAM p
VAR ax : ARRAY[1..2] OF FB_Axis; go : BOOL; END_VAR
IF go THEN ax[1](go := TRUE); END_IF;
END_PROGRAM"""
        self.assertTrue(any("safety: FB_Axis instance ax[i] contains TON" in x for x in msgs(src)))


@unittest.skipUnless(shutil.which("gcc"), "需要 gcc")
class MatiecRejectsFbArrays(unittest.TestCase):
    """記錄:matiec(IEC 第 2 版)不接受 ARRAY OF <FB>,所以交叉驗證比對展開版(cases_e3.py)。"""

    def test_iec2c_rejects(self):
        sys.path.insert(0, os.path.join(ROOT, "tests", "differential"))
        import runner
        home = runner.matiec_home()
        if home is None:
            self.skipTest("matiec 未建置(tools/build_matiec.sh)")
        with tempfile.TemporaryDirectory() as d:
            _write(os.path.join(d, "p.st"),
                   "PROGRAM p VAR t : ARRAY[1..2] OF TON; END_VAR t[1](IN := TRUE, PT := T#1s); END_PROGRAM\n")
            r = subprocess.run([os.path.join(home, "iec2c"), "-I", os.path.join(home, "lib"), "p.st"],
                               cwd=d, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("invalid item data type in array specification", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
