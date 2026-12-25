"""F2f:發布前修正 PR #121 / #123 / #124 審查的 11 項意見(`docs/test_report_F2f.md`);每項都先在修正前的 main 重現過。"""
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from plc_st.checker import check  # noqa: E402
from plc_st.export import export  # noqa: E402
from plc_st.interpreter import STError, VirtualPLC  # noqa: E402
from plc_st.scenario import failures, run_scenario_full  # noqa: E402
from plc_st.spec import check_program, load_spec  # noqa: E402
from plc_st.spec_assets import inlined_invariants, uut_name  # noqa: E402
from plc_st.workspace import fit_scenario, unit_test  # noqa: E402

CASES = os.path.join(ROOT, "examples", "cases")


def read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


def errors(src, profile="iec"):
    return [i.msg for i in check(src, profile) if i.severity == "error"]


class FastForward(unittest.TestCase):
    """#123:只在分支內呼叫的計時器,停止呼叫後重新呼叫的那一週期會補上整段時間,快轉不可拿它外推。"""
    SRC = "PROGRAM P\nVAR_INPUT en : BOOL; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\nVAR t : TON; END_VAR\nIF en THEN t(IN := TRUE, PT := T#1s); END_IF;\nq := t.Q;\nEND_PROGRAM"

    def test_resumed_timer(self):
        for fast in (False, True):
            plc = VirtualPLC(self.SRC, scan_ms=10)
            for v, n in ((True, 1), (False, 10), (True, 10)):
                plc.vars["en"] = v
                plc.scan(n, fast=fast)
            t = plc.fbs["t"].v
            self.assertEqual((t["ET"], t["Q"]), (200, False), f"fast={fast}")

    def test_scenario_verdict(self):
        sc = {"scan_ms": 10, "steps": [{"set": {"en": True}, "cycles": 1}, {"set": {"en": False}, "cycles": 10}, {"set": {"en": True}, "cycles": 10, "expect": {"q": False}}]}
        for fast in (False, True):
            self.assertEqual(failures(run_scenario_full(self.SRC, sc, fast=fast)["steps"]), [])

    def test_still_fast(self):
        """修正不能讓快轉失效:一直呼叫的 1 小時計時器仍然跳過 99 % 以上。"""
        plc = VirtualPLC("PROGRAM P\nVAR t : TON; q : BOOL; END_VAR\nt(IN := TRUE, PT := T#1h);\nq := t.Q;\nEND_PROGRAM", scan_ms=10)
        plc.scan(400000, fast=True)
        self.assertTrue(plc.vars["q"])
        self.assertGreater(plc.ff_stats["skipped"], 396000)

    def test_random_programs_equal_scan_by_scan(self):
        """隨機程式(TON / TOF / TP 放在隨機的分支、共用的 FB 內,啟用時間隨機):快轉與逐週期的完整狀態相同。"""
        rng, resumed = random.Random(20261225), 0
        for _ in range(150):
            n, scan = rng.randint(1, 3), rng.choice((10, 20, 100))
            body = [f"IF {rng.choice(('a', 'b', 'a AND b', 'a OR b', 'NOT a'))} THEN t{k}(IN := {rng.choice(('TRUE', 'c', 'NOT c', 'b'))}, "
                    f"PT := T#{rng.choice((50, 200, 1000, 5000))}ms); END_IF;\nq{k} := t{k}.Q;" for k in range(n)]
            src = ("FUNCTION_BLOCK F\nVAR_INPUT go : BOOL; END_VAR\nVAR_OUTPUT o : BOOL; END_VAR\nVAR t : TON; END_VAR\nt(IN := go, PT := T#700ms); o := t.Q;\nEND_FUNCTION_BLOCK\n"
                   "PROGRAM P\nVAR_INPUT a, b, c : BOOL; END_VAR\nVAR " + " ".join(f"t{k} : {rng.choice(('TON', 'TOF', 'TP'))}; q{k} : BOOL;" for k in range(n))
                   + " f : F; END_VAR\nIF b THEN f(go := c); END_IF;\n" + "\n".join(body) + "\nEND_PROGRAM")
            one, two = VirtualPLC(src, scan_ms=scan), VirtualPLC(src, scan_ms=scan)
            for _ in range(12):
                for v in "abc":
                    if rng.random() < .5:
                        one.vars[v] = two.vars[v] = not one.vars[v]
                k = rng.choice((1, 2, 7, 40, 200))
                one.scan(k)
                two.scan(k, fast=True)
                self.assertEqual((one._ff_capture()[0], [e for _, e in one._ff_capture()[1]], one.time_ms),
                                 (two._ff_capture()[0], [e for _, e in two._ff_capture()[1]], two.time_ms), src)
            resumed += two.ff_stats["jumps"] > 0
        self.assertGreater(resumed, 100)                                        # 真的有快轉,不是全部退回逐週期


class NamedOperands(unittest.TestCase):
    """#123:SCL 把運算函式改成運算子時,具名引數要先依 IEC 順序排好。"""

    def test_order(self):
        for call, want, value in (("SUB(IN2 := 2, IN1 := 10)", "(10 - 2)", 8), ("DIV(IN2 := 2, IN1 := 10)", "(10 / 2)", 5), ("MOD(IN2 := 7, IN1 := 100)", "(100 MOD 7)", 2),
                                  ("SUB(IN2 := SUB(IN2 := 1, IN1 := 4), IN1 := 10)", "(10 - ((4 - 1)))", 7), ("SUB(10, 2)", "(10 - 2)", 8), ("ADD(IN3 := 3, IN1 := 1, IN2 := 2)", "(1 + 2 + 3)", 6),
                                  ("MOVE(IN := 4)", "4", 4)):
            src = f"PROGRAM P\nVAR x : INT; END_VAR\nx := {call};\nEND_PROGRAM"
            with self.subTest(call):
                self.assertEqual(errors(src), [])
                plc = VirtualPLC(src)
                plc.scan()
                self.assertEqual(plc.vars["x"], value)
                self.assertIn(f"x := {want};", export(src, "scl"))

    def test_comparison_and_concat(self):
        src = ("PROGRAM P\nVAR b, c : BOOL; s : STRING; END_VAR\nb := GT(IN2 := 3, IN1 := 5);\nc := LT(IN3 := 9, IN1 := 5, IN2 := 7);\n"
               "s := CONCAT(IN3 := 'c', IN1 := 'a', IN2 := 'b');\nEND_PROGRAM")
        out = export(src, "scl")
        for want in ("b := (5 > 3);", "c := ((5 < 7) AND (7 < 9));", "s := CONCAT(IN1 := CONCAT(IN1 := 'a', IN2 := 'b'), IN2 := 'c');"):
            self.assertIn(want, out)

    def test_ambiguous_is_refused(self):
        with self.assertRaisesRegex(STError, "mix named and positional"):
            export("PROGRAM P\nVAR x : INT; END_VAR\nx := SUB(IN2 := 2, 10);\nEND_PROGRAM", "scl")


class ConstantOrder(unittest.TestCase):
    """#123:分段宣告的常數互相引用。"""

    def run_y(self, decls, body="y := B;"):
        src = f"PROGRAM P\n{decls}\n{body}\nEND_PROGRAM"
        self.assertEqual(errors(src), [])
        plc = VirtualPLC(src)
        plc.scan()
        return plc.vars["y"]

    def test_late_constant_uses_an_earlier_one(self):
        self.assertEqual(self.run_y("VAR CONSTANT A : INT := 2; END_VAR\nVAR y : INT; END_VAR\nVAR CONSTANT B : INT := A * 2; END_VAR"), 4)

    def test_chain_and_array_bound(self):
        self.assertEqual(self.run_y("VAR CONSTANT A : INT := 2; END_VAR\nVAR y : INT; z : ARRAY[1..C] OF INT; END_VAR\nVAR CONSTANT C : INT := B + 1; B : INT := A * 2; END_VAR", "z[C] := 9; y := z[5];"), 9)

    def test_late_only(self):                       # F2d 的行為(TIA 習慣把 VAR CONSTANT 放最後)不變
        self.assertEqual(self.run_y("VAR y : INT; z : ARRAY[0..B] OF INT; END_VAR\nVAR CONSTANT B : INT := 3; END_VAR", "z[B] := 7; y := z[3];"), 7)

    def test_circular_reference_is_an_error(self):
        with self.assertRaises(STError):
            VirtualPLC("PROGRAM P\nVAR y : INT; END_VAR\nVAR CONSTANT A : INT := B; B : INT := A; END_VAR\ny := A;\nEND_PROGRAM")

    def test_inside_function_block_and_function(self):
        src = ("FUNCTION F : INT\nVAR_INPUT i : INT; END_VAR\nVAR CONSTANT K : INT := 3; END_VAR\nVAR t : INT; END_VAR\nVAR CONSTANT M : INT := K * K; END_VAR\nt := i + M; F := t;\nEND_FUNCTION\n"
               "FUNCTION_BLOCK G\nVAR CONSTANT K : INT := 5; END_VAR\nVAR_OUTPUT o : INT; END_VAR\nVAR CONSTANT M : INT := K + 1; END_VAR\no := M;\nEND_FUNCTION_BLOCK\n"
               "PROGRAM P\nVAR g1 : G; y : INT; END_VAR\ng1(); y := F(1) * 100 + g1.o;\nEND_PROGRAM")
        plc = VirtualPLC(src)
        plc.scan(2)
        self.assertEqual(plc.vars["y"], 1006)


class RetainedInstances(unittest.TestCase):
    """#123:`VAR RETAIN c : Counter` 整個實例保持;L5X 的 AOI Prescan 不可把它清掉。以 test_f2_export 的 Logix 上電模型執行匯出結果比對。"""
    FB = "FUNCTION_BLOCK Counter\nVAR_OUTPUT n : INT; END_VAR\nVAR old : INT := 1; END_VAR\nn := n + old;\nEND_FUNCTION_BLOCK\n"
    MAIN = "PROGRAM P\nVAR{} c : Counter; END_VAR\n{}VAR_OUTPUT o : INT; END_VAR\nc(n => o);\n{}END_PROGRAM\n"

    def test_all_instances_retained(self):
        src = self.FB + self.MAIN.format(" RETAIN", "", "")
        plc = VirtualPLC(src)
        plc.scan(5)
        plc.restart(warm=True)
        plc.scan()
        self.assertEqual(plc.vars["o"], 6)
        x = export(src, "l5x")
        self.assertIn('ExecutePrescan="false"', x)
        self.assertNotIn('Name="Prescan"', x)

    def test_not_retained_still_resets(self):
        x = export(self.FB + self.MAIN.format("", "", ""), "l5x")
        self.assertIn('ExecutePrescan="true"', x)
        self.assertIn("n := 0;", x)

    def test_mixed_use_is_refused(self):
        src = self.FB + self.MAIN.format(" RETAIN", "VAR d : Counter; END_VAR\n", "d();\n")
        with self.assertRaisesRegex(STError, "Counter 的實例有的宣告為 RETAIN"):
            export(src, "l5x")
        export(src, "plcopen")                                                    # 其他格式照實例輸出 retain,不受影響
        ok = self.FB.replace("VAR_OUTPUT n", "VAR_OUTPUT RETAIN n").replace("VAR old", "VAR RETAIN old") + self.MAIN.format("", "VAR d : Counter; END_VAR\n", "d();\n")
        self.assertNotIn("n := 0;", export(ok, "l5x"))                            # 訊息建議的改法可行

    def test_nested_and_array_instances(self):
        outer = "FUNCTION_BLOCK Outer\nVAR_OUTPUT t : INT; END_VAR\nVAR c : Counter; END_VAR\nc(n => t);\nEND_FUNCTION_BLOCK\n"
        for ty in ("Outer", "ARRAY[0..1] OF Outer"):
            call = "c();" if ty == "Outer" else "c[0]();"
            x = export(self.FB + outer + f"PROGRAM P\nVAR RETAIN c : {ty}; END_VAR\n{call}\nEND_PROGRAM", "l5x")
            self.assertNotIn('Name="Prescan"', x, ty)                             # 裡層的實例也保持
        x = export(self.FB + outer.replace("VAR c", "VAR RETAIN c") + "PROGRAM P\nVAR c : Outer; END_VAR\nc();\nEND_PROGRAM", "l5x")
        self.assertEqual(re.findall(r'Name="(\w+)" Revision="1.0" ExecutePrescan="(\w+)"', x), [("Counter", "false"), ("Outer", "true")])


class NestedFbCheck(unittest.TestCase):
    """#123:FB 相依檢查的時間不可隨層數倍增。"""

    @staticmethod
    def library(n):
        return ("FUNCTION_BLOCK F0\nVAR_OUTPUT q : BOOL; END_VAR\nq := TRUE;\nEND_FUNCTION_BLOCK\n"
                + "".join(f"FUNCTION_BLOCK F{i}\nVAR a, b : F{i - 1}; END_VAR\na(); b();\nEND_FUNCTION_BLOCK\n" for i in range(1, n)) + "PROGRAM P\nVAR x : BOOL; END_VAR\nx := TRUE;\nEND_PROGRAM")

    def test_forty_levels(self):
        t = time.perf_counter()
        self.assertEqual(errors(self.library(40)), [])                             # 修正前 22 層就要 10 秒,每多一層加倍
        self.assertLess(time.perf_counter() - t, 5)

    def test_recursion_is_still_reported(self):
        fb = "FUNCTION_BLOCK {}\nVAR x : {}; END_VAR\nx();\nEND_FUNCTION_BLOCK\n"
        main = "PROGRAM P\nVAR y : BOOL; END_VAR\ny := TRUE;\nEND_PROGRAM"
        got = [m for m in errors(fb.format("A", "B") + fb.format("B", "A") + fb.format("C", "D") + "FUNCTION_BLOCK D\nVAR y : BOOL; END_VAR\ny := TRUE;\nEND_FUNCTION_BLOCK\n" + main) if "itself" in m]
        self.assertEqual([re.search(r"FUNCTION_BLOCK (\w+)", m).group(1) for m in got], ["A", "B"])
        self.assertTrue([m for m in errors(fb.format("S", "S") + main) if "itself" in m])


class Polarity(unittest.TestCase):
    """#124:編號不同 / 同時設定別的變數,都不足以證明是「另一台」。"""

    def polarity(self, ins, outs, body, role=None):
        sp = load_spec({"units": [{"name": "M", "io": [dict({"name": n, "type": "BOOL", "direction": "IN", "contact": "NC", "safety": "backup"}, **({"role": role} if role else {})) for n in ins]
                                   + [{"name": n, "type": "BOOL", "direction": "OUT"} for n in outs]}]})
        src = f"PROGRAM M\nVAR_INPUT go, {', '.join(ins)} : BOOL; END_VAR\nVAR_OUTPUT {', '.join(outs)} : BOOL; END_VAR\nVAR status, guard_flag, p1_req, p2_req : BOOL; END_VAR\n{body}\nEND_PROGRAM\n"
        self.assertEqual(errors(src), [])
        return [i.msg for i in check_program(sp, src) if "極性" in i.msg]

    def test_inverted_is_reported(self):
        for ins, outs, body, role in (
                (["stop1_ok"], ["pump2_run"], "pump2_run := (go OR pump2_run) AND NOT stop1_ok;", "stop"),
                (["estop1_ok"], ["pump2_run"], "pump2_run := (go OR pump2_run) AND NOT estop1_ok;", None),
                (["pump1_estop_ok"], ["pump2_run"], "pump2_run := (go OR pump2_run) AND NOT pump1_estop_ok;", None),
                (["pump1_trip_ok"], ["pump1_run"], "pump1_run := (go OR pump1_run) AND NOT pump1_trip_ok;", None),
                (["stop_ok"], ["main_pump", "standby_pump"], "IF stop_ok THEN main_pump := FALSE; standby_pump := TRUE;\nELSIF go THEN main_pump := TRUE; END_IF;", None),
                (["zone2_ok"], ["pump1_run"], "pump1_run := (go OR pump1_run) AND NOT zone2_ok;", None),                    # 不知道屬於哪一台
                (["main_ok"], ["main_pump"], "IF main_ok THEN main_pump := FALSE; status := TRUE;\nELSIF go THEN main_pump := TRUE; END_IF;", None),
                (["pump1_ok", "pump2_ok"], ["pump1_run", "pump2_run"], "IF pump1_ok THEN p1_req := FALSE; p2_req := TRUE;\nELSIF go THEN p1_req := TRUE; END_IF;", None),
                (["guard_ok"], ["main_pump"], "IF guard_ok THEN main_pump := FALSE; guard_flag := TRUE;\nELSIF go THEN main_pump := TRUE; END_IF;", None),
                (["main_ok"], ["main_pump", "standby_pump"], "IF main_ok THEN main_pump := FALSE; standby_pump := TRUE;\nELSIF go THEN main_pump := TRUE; END_IF;", None)):
            with self.subTest(body):
                self.assertTrue(self.polarity(ins, outs, body, role))

    def test_correct_changeover_is_not_reported(self):
        for ins, outs, body in (
                (["pump1_ok", "pump2_ok"], ["pump1_run", "pump2_run"], "pump1_run := (go OR pump1_run) AND pump1_ok;\npump2_run := (go OR pump2_run) AND pump2_ok AND NOT pump1_ok;"),
                (["ok1", "ok2"], ["run1", "run2"], "IF ok1 THEN run1 := TRUE; run2 := FALSE;\nELSIF ok2 THEN run1 := FALSE; run2 := TRUE; END_IF;"),
                (["main_ok", "standby_ok"], ["main_pump", "standby_pump"], "IF main_ok THEN main_pump := TRUE; standby_pump := FALSE;\nELSIF standby_ok THEN main_pump := FALSE; standby_pump := TRUE; END_IF;"),
                (["main_ok", "backup_ready"], ["main_pump", "spare_pump"], "IF main_ok THEN main_pump := TRUE; spare_pump := FALSE;\nELSIF backup_ready THEN main_pump := FALSE; spare_pump := TRUE; END_IF;"),
                (["pump1_ok", "pump2_ok"], ["pump1_run", "pump2_run"],                                                     # 真實 LLM(gemini-2.5-pro)的寫法:縮寫的內部請求
                 "IF go THEN\nIF pump1_ok THEN p1_req := TRUE; p2_req := FALSE;\nELSIF pump2_ok THEN p1_req := FALSE; p2_req := TRUE; END_IF;\nEND_IF;\npump1_run := p1_req;\npump2_run := p2_req;"),
                (["pump1_ok", "pump2_ok"], ["pump1_run", "pump2_run"], "p1_req := (go OR p1_req) AND pump1_ok AND NOT pump2_ok;\npump1_run := p1_req;"),
                (["pump1_trip_ok", "pump2_trip_ok"], ["pump1_run", "pump2_run"],                                           # 各台自己的跳脫接點,不是共用的停止
                 "pump1_run := (go OR pump1_run) AND pump1_trip_ok;\npump2_run := (go OR pump2_run) AND pump2_trip_ok AND NOT pump1_trip_ok;"),
                (["pump1_trip_ok", "pump2_trip_ok"], ["pump1_run", "pump2_run"],
                 "IF pump1_trip_ok THEN pump1_run := TRUE; pump2_run := FALSE;\nELSIF pump2_trip_ok THEN pump1_run := FALSE; pump2_run := TRUE; END_IF;"),
                (["pumpA_ok", "pumpB_ok"], ["pumpA_run", "pumpB_run"], "IF pumpA_ok THEN pumpA_run := TRUE; pumpB_run := FALSE;\nELSIF pumpB_ok THEN pumpA_run := FALSE; pumpB_run := TRUE; END_IF;")):
            with self.subTest(body):
                self.assertEqual(self.polarity(ins, outs, body), [])


class HarnessInstanceName(unittest.TestCase):
    """#121:規格不變式引用 FB 內部點位時,實例名稱以實際的測試外殼為準。"""
    FB = "FUNCTION_BLOCK {}\nVAR_INPUT go{} : BOOL; END_VAR\nVAR_OUTPUT run : BOOL; END_VAR\nVAR ready : BOOL; END_VAR\nready := go;\nrun := {};\nEND_FUNCTION_BLOCK\n"
    SPEC = {"units": [{"name": "uut", "io": [{"name": "go", "type": "BOOL", "direction": "IN"}, {"name": "run", "type": "BOOL", "direction": "OUT"}, {"name": "ready", "type": "BOOL", "direction": "VAR"}],
                       "interlocks": [{"name": "permit", "expr": "ready OR NOT run"}]}]}
    STEPS = [{"set": {"go": False}, "cycles": 2}, {"set": {"go": True}, "cycles": 2}]

    def test_names(self):
        for name, extra in (("FB_uut", ""), ("uut", ""), ("FB_uut", ", uut"), ("FB_uut", ", uut, uut1")):
            for body, bad in (("ready", False), ("NOT ready", True)):
                with self.subTest(name=name, extra=extra, body=body):
                    unit = load_spec(self.SPEC)["units"][0]
                    self.assertEqual(uut_name(unit), "uut1")                      # 規格端只能預測
                    sc = {"scan_ms": 10, "invariants": inlined_invariants(unit)[0], "steps": self.STEPS}
                    self.assertEqual(bool(failures(unit_test(self.FB.format(name, extra, body), name, sc)["steps"])), bad)

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as d:
            paths = [os.path.join(d, n) for n in ("a.st", "s.json", "c.json")]
            for p, text in zip(paths, (self.FB.format("FB_uut", "", "ready"), json.dumps(self.SPEC), json.dumps({"scan_ms": 10, "steps": self.STEPS}))):
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
            r = subprocess.run([sys.executable, "-m", "plc_st", "test", paths[0], paths[2], "--pou", "FB_uut", "--spec", paths[1]], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS", r.stdout)

    def test_struct_parameter_is_not_touched(self):
        src = ("TYPE T : STRUCT ready : BOOL; END_STRUCT; END_TYPE\nFUNCTION_BLOCK FB_A\nVAR_INPUT uut : T; END_VAR\nVAR_OUTPUT o : BOOL; END_VAR\nVAR ready : BOOL; END_VAR\nready := TRUE; o := uut.ready;\nEND_FUNCTION_BLOCK\n")
        got = fit_scenario({"steps": [], "invariants": ["uut.ready = o", {"name": "n", "expr": "uut7.ready OR x.uut7.y"}]}, src, "FB_A")["invariants"]
        self.assertEqual(got, ["uut.ready = o", {"name": "n", "expr": "uut1.ready OR x.uut7.y"}])


class CaseExamples(unittest.TestCase):
    """#124:兩個範例程式與自己的需求不符。"""

    def test_takeout_takes_the_part_of_an_already_open_mould(self):
        src = read(CASES, "takeout", "takeout.st")
        fb = json.loads(read(CASES, "takeout", "takeout.holdout.json"))["feedback"]
        steps = [{"name": "上電時模具已經開著,手動", "set": {"auto_on": False, "mold_open": True, "estop_ok": True, "reset_pb": False}, "ms": 3000, "expect": {"sv_down": False}},
                 {"name": "切到自動 → 取這一次", "set": {"auto_on": True}, "ms": 500, "expect": {"sv_down": True}},
                 {"name": "取完一件,同一次開模不再取", "ms": 12000, "expect": {"part_count": 1, "sv_down": False}},
                 {"name": "下一次開模,下降途中急停", "set": {"mold_open": False}, "ms": 500},
                 {"name": "下降", "set": {"mold_open": True}, "ms": 300, "expect": {"sv_down": True}},
                 {"name": "急停", "set": {"estop_ok": False}, "ms": 300, "expect": {"alarm_lamp": True}},
                 {"name": "復歸後這次開模不再取", "set": {"estop_ok": True, "reset_pb": True}, "ms": 6000, "expect": {"alarm_lamp": False, "sv_down": False, "part_count": 1}},
                 {"name": "斷電再上電,模具還開著 → 回待機後要取", "restart": "warm", "set": {"auto_on": True, "mold_open": True, "estop_ok": True, "reset_pb": False}, "ms": 500, "expect": {"sv_down": True}}]
        self.assertEqual(failures(run_scenario_full(src, {"scan_ms": 50, "feedback": fb, "steps": steps}, profile="mitsubishi")["steps"]), [])

    def test_retort_hold_time_error_below_one_percent(self):
        """需求 12:hold_s 累計誤差不可超過 1 %。達標時間由測試逐週期自行累計(修正前 55 s 只算 50 s)。"""
        src, rng = read(CASES, "retort", "retort.st"), random.Random(7)
        for on, off, n in ((55, 5, 100), (12, 1, 700), (None, None, 400)):
            plc = VirtualPLC(src, profile="rockwell", scan_ms=100)
            v = plc.vars
            v.update(stop_ok=True, estop_ok=True, door_closed=True, temp=25.0, press=0.0)
            plc.scan(3)
            v["start_pb"] = True
            plc.scan(2)
            v["start_pb"], v["press"] = False, 2.0
            real = 0
            for _ in range(n):
                for temp, k in ((121.3, on or rng.randint(1, 60)), (120.9, off or rng.randint(1, 60))):
                    v["temp"] = temp
                    for _ in range(k):
                        if v["water_valve"]:
                            break
                        plc.scan()
                        real += 100 * (temp >= 121.0)
                if v["water_valve"]:
                    break
            self.assertGreater(real, 500_000)
            self.assertLessEqual(abs(v["hold_s"] * 1000 - real), real * 0.01, (on, off, v["hold_s"], real))


if __name__ == "__main__":
    unittest.main()
