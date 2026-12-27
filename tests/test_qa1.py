"""F2h QA1:安全檢查補兩條 —— ① 內部 BOOL 被讀取但從未寫入(永遠是 FALSE);② IF / ELSIF 的條件永遠不成立,而且因此少掉功能。
產生 ST 時兩者都回饋 LLM 修正一輪。起因與最小重現見 docs/qa_triage_20261227.md(程式都是自行撰寫的)。"""
import glob
import json
import os
import random
import unittest
from unittest import mock

from plc_st.checker import check
from plc_st.interpreter import VirtualPLC
from plc_st.lexer import STError
from plc_st.llm import LLMError, Provider, generate_checked, to_fix
from plc_st.reach import Usage, _Walk
from plc_st.web import State, handle
from plc_st.workspace import generate_workspace

ROOT = os.path.join(os.path.dirname(__file__), "..")
UNWRITTEN, DEAD = "ever writes it, so it is always FALSE", "branch never runs"


def prog(body, vin="ok, reset, a, b : BOOL; n : INT; level : REAL;", vout="alarm, q1, q2 : BOOL;", var="fault, x, y : BOOL;", pre=""):
    return f"{pre}PROGRAM P\nVAR_INPUT {vin} END_VAR\nVAR_OUTPUT {vout} END_VAR\nVAR {var} END_VAR\n{body}\nEND_PROGRAM\n"


def found(src, kind=None):
    return [(i.line, i.msg) for i in check(src) if i.feedback and (kind is None or kind in i.msg)]


def dead(body, **kw):
    """永遠不成立的條件(只取條件文字)。"""
    return [m.split("'")[1] for _, m in found(prog(body, **kw), DEAD)]


# 評估文件的最小重現 A、B
A = """PROGRAM P
VAR_INPUT fault : BOOL; END_VAR
VAR_OUTPUT alarm : BOOL; END_VAR
VAR reset_pb : BOOL; r : R_TRIG; END_VAR
r(CLK := reset_pb);
IF fault THEN alarm := TRUE; ELSIF r.Q THEN alarm := FALSE; END_IF;
END_PROGRAM
"""
B = """PROGRAM P
VAR_INPUT ok, reset : BOOL; END_VAR
VAR_OUTPUT alarm : BOOL; END_VAR
VAR fault : BOOL; END_VAR
fault := NOT ok;
IF fault THEN alarm := TRUE; ELSIF reset AND NOT ok THEN alarm := FALSE; END_IF;
END_PROGRAM
"""

# 自行撰寫的泵站程式:兩個同類缺陷(復歸鈕是內部變數、復歸條件的極性相反)→ 警報永遠無法復歸,而且運轉命令沒有鎖定
PUMP = """PROGRAM PumpStation
VAR_INPUT
  start_pb : BOOL;
  estop_ok : BOOL;
  level : REAL;
END_VAR
VAR_OUTPUT
  pump : BOOL;
  alarm : BOOL;
END_VAR
VAR
  reset_pb : BOOL;
  run_req : BOOL;
  estop_active : BOOL;
  rt_reset : R_TRIG;
END_VAR
rt_reset(CLK := reset_pb);
estop_active := NOT estop_ok;
IF start_pb THEN run_req := TRUE; END_IF;
IF estop_active THEN
  alarm := TRUE;
ELSIF rt_reset.Q AND NOT estop_ok THEN
  alarm := FALSE;
END_IF;
pump := run_req AND estop_ok AND level > 20.0;
END_PROGRAM
"""
PUMP_FIXED = (PUMP.replace("  level : REAL;\n", "  level : REAL;\n  reset_pb : BOOL;\n").replace("VAR\n  reset_pb : BOOL;\n", "VAR\n")
              .replace("rt_reset.Q AND NOT estop_ok", "rt_reset.Q").replace("  alarm := TRUE;", "  alarm := TRUE;\n  run_req := FALSE;"))


class NeverWritten(unittest.TestCase):
    def test_minimal_case(self):
        got = found(A)
        self.assertEqual([ln for ln, _ in got], [4])
        self.assertIn("BOOL variable reset_pb is read but nothing in the program ever writes it, so it is always FALSE", got[0][1])
        self.assertIn("VAR_INPUT", got[0][1])
        self.assertTrue(all(i.severity == "warning" for i in check(A)))

    def names(self, body, var, **kw):
        return [m.split("BOOL variable ")[1].split(" ")[0] for _, m in found(prog(body, var=var, **kw), UNWRITTEN)]

    def test_what_counts_as_read_and_written(self):
        self.assertEqual(self.names("q1 := x OR y;", "x, y : BOOL;"), ["x", "y"])
        self.assertEqual(self.names("q1 := x; x := a;", "x : BOOL;"), [])            # 在讀取之後才寫入也算有寫
        self.assertEqual(self.names("x := a;", "x, y : BOOL;"), [])                  # 沒有讀取就沒有影響
        self.assertEqual(self.names("t(IN := x, PT := T#1s); q1 := t.Q;", "x : BOOL; t : TON;"), ["x"])
        self.assertEqual(self.names("t(IN := a, PT := T#1s, Q => x); q1 := x;", "x : BOOL; t : TON;"), [])
        self.assertEqual(self.names("IF n > 3 THEN CASE n OF 4: x := TRUE; END_CASE; END_IF; q1 := x;", "x : BOOL;"), [])
        self.assertEqual(self.names("WHILE x DO n := 0; END_WHILE;", "x : BOOL;", vin="a : BOOL;", vout="q1 : BOOL; n : INT;"), ["x"])

    def test_initial_value_and_constants(self):
        self.assertEqual(self.names("q1 := x AND y;", "x : BOOL := TRUE; y : BOOL := FALSE;"), ["y"])   # 初值 TRUE:刻意的常態
        self.assertEqual(self.names("q1 := K AND a;", "x : BOOL; END_VAR VAR CONSTANT K : BOOL := FALSE;"), [])

    def test_located_and_global_variables_may_be_written_outside(self):
        """%M 位址與全域變數可由 HMI / 其他程式寫入 → 不警告。"""
        self.assertEqual(self.names("q1 := x AND y;", "x AT %MX0.0 : BOOL; y AT %IX0.0 : BOOL;"), [])
        self.assertEqual(self.names("q1 := g;", "x : BOOL;", pre="VAR_GLOBAL g : BOOL; END_VAR\n"), [])

    def test_arrays(self):
        self.assertEqual(self.names("q1 := f[1];", "f : ARRAY[0..3] OF BOOL;"), ["f[i]"])
        self.assertEqual(self.names("q1 := f[1]; f[n] := a;", "f : ARRAY[0..3] OF BOOL;"), [])
        self.assertEqual(self.names("q1 := f[1];", "f : ARRAY[0..1] OF BOOL := [FALSE, TRUE];"), [])

    def test_in_out_and_function_side_effects(self):
        pre = ("FUNCTION_BLOCK FB_S\nVAR_IN_OUT io : BOOL; END_VAR\nVAR_INPUT i : BOOL; END_VAR\nio := i;\nEND_FUNCTION_BLOCK\n"
               "FUNCTION F_T : BOOL\nVAR_IN_OUT p : BOOL; END_VAR\nVAR_INPUT v : BOOL; END_VAR\np := v; F_T := v;\nEND_FUNCTION\n")
        self.assertEqual(self.names("s(io := x, i := a); q1 := x;", "x : BOOL; s : FB_S;", pre=pre), [])
        self.assertEqual(self.names("q2 := F_T(p := x, v := a); q1 := x;", "x : BOOL;", pre=pre), [])
        self.assertEqual(self.names("s(io := y, i := x); q1 := y;", "x, y : BOOL; s : FB_S;", pre=pre), ["x"])  # 只當輸入傳入

    def test_inside_function_block(self):
        fb = "FUNCTION_BLOCK FB_V\nVAR_INPUT cmd : BOOL; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\nVAR ack : BOOL; END_VAR\nq := cmd AND NOT ack;\nEND_FUNCTION_BLOCK\n"
        self.assertEqual(self.names("v(cmd := a); q1 := v.q;", "v : FB_V;", pre=fb), ["ack"])


class NeverTrueBranch(unittest.TestCase):
    def test_minimal_case(self):
        got = found(B)
        self.assertEqual([ln for ln, _ in got], [6])
        for s in ("condition 'reset AND NOT ok' is always FALSE here", "already taken by the earlier branch 'fault'", "fault := NOT ok",
                  "this ELSIF branch never runs", "nothing else does 'alarm := FALSE'"):
            self.assertIn(s, got[0][1])

    def test_direct_forms(self):
        self.assertEqual(dead("IF a AND NOT a THEN q1 := TRUE; END_IF;"), ["a AND NOT a"])
        self.assertEqual(dead("IF a THEN q1 := TRUE; ELSIF a THEN q2 := TRUE; END_IF;"), ["a"])
        self.assertEqual(dead("IF a THEN IF b AND NOT a THEN q1 := TRUE; END_IF; END_IF;"), ["b AND NOT a"])
        self.assertEqual(dead("IF a THEN RETURN; END_IF; IF a AND b THEN q1 := TRUE; END_IF;"), ["a AND b"])
        self.assertEqual(dead("IF a THEN q1 := FALSE; ELSIF NOT a THEN q1 := FALSE; ELSIF b THEN q1 := TRUE; ELSIF ok THEN q2 := TRUE; END_IF;"), ["b"])
        self.assertEqual(dead("x := a; IF a AND NOT x THEN q1 := TRUE; END_IF;"), ["a AND NOT x"])   # 上升緣的前次值先更新了
        self.assertEqual(dead("IF a AND NOT x THEN q1 := TRUE; END_IF; x := a;"), [])                 # 正確寫法
        self.assertEqual(dead("IF AND(a, NOT a) THEN q1 := TRUE; END_IF;"), ["AND(a, NOT a)"])
        self.assertEqual(dead("IF a = b THEN q1 := TRUE; ELSIF a XOR b THEN q2 := FALSE; ELSIF ok THEN q2 := TRUE; END_IF;"), ["ok"])

    def test_threshold_order(self):
        """門檻順序寫反:高高警報永遠不會動作。"""
        self.assertEqual(dead("IF level > 50.0 THEN q1 := TRUE; ELSIF level > 80.0 THEN q2 := TRUE; END_IF;"), ["level > 80.0"])
        self.assertEqual(dead("IF level > 80.0 THEN q2 := TRUE; ELSIF level > 50.0 THEN q1 := TRUE; END_IF;"), [])
        self.assertEqual(dead("IF n = 1 THEN q1 := TRUE; ELSIF n = 2 THEN q2 := TRUE; ELSIF n = 1 THEN alarm := TRUE; END_IF;"), ["n = 1"])
        self.assertEqual(dead("IF n < 3 THEN q1 := TRUE; ELSIF n >= 3 AND n < 6 THEN q2 := TRUE; ELSIF n > 5 THEN alarm := TRUE; END_IF;"), [])
        self.assertEqual(dead("IF level >= HI THEN q1 := TRUE; ELSIF level > HH THEN q2 := TRUE; END_IF;",
                              var="x : BOOL; END_VAR VAR CONSTANT HI : REAL := 70.0; HH : REAL := 90.0;"), ["level > HH"])

    def test_values_that_may_have_changed_are_unknown(self):
        """只要條件用到的值可能已經改變,就不能說永遠不成立。"""
        for body in (
                "IF fault THEN alarm := TRUE; ELSIF reset AND NOT ok THEN alarm := FALSE; END_IF; fault := NOT ok;",   # 讀到上一個週期的值
                "IF n = 1 THEN x := a; ELSE x := b; END_IF; IF x AND NOT a THEN q1 := TRUE; END_IF;",
                "CASE n OF 1: x := a; 2: x := b; END_CASE; IF x AND NOT a THEN q1 := TRUE; END_IF;",
                "x := a; FOR n := 0 TO 3 DO IF b THEN x := FALSE; END_IF; IF a AND NOT x THEN q1 := TRUE; END_IF; END_FOR;",
                "IF fault THEN fault := NOT reset; IF NOT fault THEN q1 := TRUE; END_IF; END_IF;",
                "IF t.Q THEN t(IN := FALSE, PT := T#1s); IF NOT t.Q THEN q1 := TRUE; END_IF; END_IF; t(IN := a, PT := T#1s);"):
            with self.subTest(body=body):
                self.assertEqual(dead(body, var="fault, x : BOOL; t : TON;" + (" END_VAR VAR n : INT;" if "FOR" in body else ""),
                                      vin="ok, reset, a, b : BOOL;" + ("" if "FOR" in body else " n : INT;")), [])

    def test_aliases(self):
        """位址重疊與呼叫自訂 POU 會改變別的變數。"""
        self.assertEqual(dead("IF NOT m THEN w := 1; IF m THEN q1 := TRUE; END_IF; END_IF;", var="w AT %MW0 : WORD; m AT %MX0.0 : BOOL;"), [])
        pre = "FUNCTION_BLOCK FB_G\nVAR_IN_OUT io : BOOL; END_VAR\ng := NOT g; io := g;\nEND_FUNCTION_BLOCK\nVAR_GLOBAL g : BOOL; END_VAR\n"
        self.assertEqual(dead("IF g THEN f(io := x); IF NOT g THEN q1 := TRUE; END_IF; END_IF;", var="x : BOOL; f : FB_G;", pre=pre), [])
        self.assertEqual(dead("IF x THEN f(io := x); IF NOT x THEN q1 := TRUE; END_IF; END_IF;", var="x : BOOL; f : FB_G;", pre=pre), [])

    def runs(self, src, **inputs):
        """→ (虛擬 PLC 是否執行到 alarm := TRUE, 檢查是否說它永遠不會執行)。"""
        p = VirtualPLC(src)
        for k, v in inputs.items():
            p.set_input(k, v)
        p.scan(1)
        return p.get("alarm"), bool(found(src, DEAD))

    def test_values_are_rounded_like_the_plc(self):
        """PR #129 審查:REAL 是單精度,16777217 存成 16777216 → 分支會執行,不可說永遠不成立。"""
        var = "r : REAL; l : LREAL; END_VAR VAR CONSTANT C : REAL := 16777217.0;"
        self.assertEqual(self.runs(prog("r := 16777217; IF r = 16777216 THEN alarm := TRUE; END_IF;", var=var)), (True, False))
        self.assertEqual(self.runs(prog("r := 0.1; IF r = 0.1 THEN alarm := TRUE; END_IF;", var=var)), (True, False))
        self.assertEqual(self.runs(prog("IF level > 16777216.5 THEN q1 := FALSE; ELSIF level >= C THEN alarm := TRUE; END_IF;", var=var), level=16777216.0), (True, False))
        self.assertEqual(self.runs(prog("l := 0.1; IF l = 0.1 THEN alarm := TRUE; END_IF;", var=var)), (True, False))
        self.assertEqual(self.runs(prog("r := 0.1; IF r > 0.2 THEN alarm := TRUE; END_IF;", var=var)), (False, True))

    def test_function_in_the_index_of_a_called_instance(self):
        """PR #129 審查:`t[Idx(x)](…)` 的索引函式也會改寫變數。"""
        pre = "FUNCTION Idx : INT\nVAR_IN_OUT p : BOOL; END_VAR\np := TRUE; Idx := 0;\nEND_FUNCTION\n"
        src = prog("x := FALSE; t[Idx(x)](CLK := FALSE); IF x THEN alarm := TRUE; END_IF;", var="x : BOOL; t : ARRAY[0..1] OF R_TRIG;", pre=pre)
        self.assertEqual(self.runs(src), (True, False))
        self.assertEqual(found(prog("t[Idx(x)](CLK := a); q1 := x;", var="x : BOOL; t : ARRAY[0..1] OF R_TRIG;", pre=pre)), [])

    def test_user_function_with_a_standard_name(self):
        """PR #129 審查:自訂的 EQ 優先於標準函式。"""
        pre = "FUNCTION EQ : BOOL\nVAR_INPUT p1, p2 : BOOL; END_VAR\nEQ := p1 OR p2;\nEND_FUNCTION\n"
        self.assertEqual(self.runs(prog("IF EQ(a, NOT a) THEN alarm := TRUE; END_IF;", pre=pre)), (True, False))
        self.assertEqual(self.runs(prog("IF EQ(a, NOT a) THEN alarm := TRUE; END_IF;")), (False, True))   # 標準 EQ:真的永遠不成立

    def test_harmless_redundancy_is_not_reported(self):
        """走不到的分支裡的動作別處也有做:只是多寫一次,不影響功能。"""
        self.assertEqual(dead("fault := NOT ok; IF x THEN q1 := FALSE; ELSIF fault THEN x := TRUE; q1 := FALSE; ELSIF NOT ok THEN q1 := FALSE; ELSE q1 := a; END_IF;"), [])
        self.assertEqual(dead("IF a THEN alarm := TRUE; ELSIF a AND b THEN alarm := FALSE; END_IF; alarm := alarm AND NOT reset;"), [])  # 別處以運算式復歸

    def test_deliberate_checks_are_not_reported(self):
        """對自己輸出命令的防呆檢查:互鎖寫對了本來就不會成立(803 支真實 LLM 輸出中有 61 支含走不到但無害的分支)。"""
        for body in ("q1 := a AND NOT b; q2 := b AND NOT a; IF q1 AND q2 THEN q1 := FALSE; q2 := FALSE; alarm := TRUE; END_IF;",
                     "q1 := a AND ok; IF q1 AND NOT ok THEN alarm := TRUE; END_IF;",
                     "x := a AND ok; q1 := x; IF x AND NOT ok THEN alarm := TRUE; END_IF;",
                     "q1 := a AND ok; y := NOT q1 OR ok; IF NOT y THEN alarm := TRUE; END_IF;"):
            with self.subTest(body=body):
                self.assertEqual(dead(body), [])

    def test_switched_off_code_is_not_reported(self):
        self.assertEqual(dead("IF FALSE THEN q1 := TRUE; END_IF; IF SIM THEN q2 := TRUE; END_IF; IF N_AX > 4 THEN alarm := TRUE; END_IF;",
                              var="x : BOOL; END_VAR VAR CONSTANT SIM : BOOL := FALSE; N_AX : INT := 2;"), [])

    def test_function_block_body_and_no_duplicates(self):
        fb = "FUNCTION_BLOCK FB_A\nVAR_INPUT ok, rst : BOOL; END_VAR\nVAR_OUTPUT alm : BOOL; END_VAR\nIF NOT ok THEN alm := TRUE;\nELSIF rst AND NOT ok THEN alm := FALSE; END_IF;\nEND_FUNCTION_BLOCK\n"
        src = prog("f(ok := ok, rst := reset); g(ok := a, rst := b); q1 := f.alm OR g.alm;", var="f, g : FB_A;", pre=fb)
        self.assertEqual([ln for ln, _ in found(src)], [5])

    def test_large_programs_stay_fast_and_silent(self):
        """條件太複雜就放棄判斷,不拖慢檢查。"""
        r = random.Random(3)
        xs, vs = [f"x{i}" for i in range(40)], [f"v{i}" for i in range(80)]
        body = "\n".join(f"{r.choice(xs)} := {r.choice(xs)} XOR ({r.choice(vs)} AND {r.choice(xs)});" for _ in range(500))
        src = prog(body + "\nIF x1 THEN q1 := x2; END_IF;", vin=", ".join(vs) + " : BOOL;", var=", ".join(xs) + " : BOOL;")
        self.assertEqual(found(src, DEAD), [])


class PumpStation(unittest.TestCase):
    """評估文件的泵站情況:原本檢查 0 error / 0 warning,實際上警報永遠無法復歸、急停一解除泵就自己啟動。"""

    def test_both_defects_are_reported(self):
        got = found(PUMP)
        self.assertEqual([(ln, UNWRITTEN in m, DEAD in m) for ln, m in got], [(12, True, False), (22, False, True)])
        self.assertEqual([i for i in check(PUMP) if not i.feedback], [])

    def alarm_after_reset(self, src, reset=None):
        p = VirtualPLC(src, scan_ms=100)
        for k, v in (("estop_ok", True), ("level", 50.0), ("start_pb", True)):
            p.set_input(k, v)
        p.scan(2)
        p.set_input("start_pb", False)
        p.scan(2)
        self.assertTrue(p.get("pump"))
        p.set_input("estop_ok", False)
        p.scan(2)
        self.assertEqual((p.get("pump"), p.get("alarm")), (False, True))
        p.set_input("estop_ok", True)
        p.scan(2)
        restarted = p.get("pump")
        if reset:
            p.set_input(reset, True)
        p.scan(5)
        return restarted, p.get("alarm")

    def test_behaviour_on_the_virtual_plc(self):
        self.assertEqual(self.alarm_after_reset(PUMP), (True, True))                       # 沒有復歸就重新啟動、警報一直亮
        self.assertEqual(self.alarm_after_reset(PUMP_FIXED, "reset_pb"), (False, False))
        self.assertEqual(check(PUMP_FIXED), [])


class Corpus(unittest.TestCase):
    def test_examples_and_references_have_no_reports(self):
        files = [f for d in ("examples", "plc_st") for f in glob.glob(os.path.join(ROOT, d, "**", "*.st"), recursive=True)]
        self.assertGreater(len(files), 90)
        for f in files:
            with open(f, encoding="utf-8") as fh:
                self.assertEqual(found(fh.read()), [], f)

    def test_real_llm_programs_that_passed_have_no_reports(self):
        """已存檔的真實 LLM 評測:最終通過的程式 0 誤報;有命中的都是沒通過的程式。"""
        ok, hits = 0, []
        for f in ("eval_20261206/results_gpt-5-mini", "eval_20261206/results_gpt-4.1-mini", "eval_20261223_spec/results_gpt-5.4-mini",
                  "eval_20261223_spec/results_gemini-2.5-flash", "eval_20261227_claude/results_claude-haiku-5-5"):
            with open(os.path.join(ROOT, "docs", f + ".json"), encoding="utf-8") as fh:
                runs = json.load(fh)["runs"]
            for r in runs:
                passed = r.get("status") == "PASS" or (r.get("final") or {}).get("ok") is True
                got = found(r["code"]) if r.get("code") else []
                if passed:
                    self.assertEqual(got, [], (f, r.get("id") or r.get("case")))
                    ok += 1
                elif got:
                    hits.append(f)
        self.assertGreater(ok, 150)
        self.assertGreaterEqual(len(hits), 9)


class Soundness(unittest.TestCase):
    """分析說「永遠不會執行」的分支,虛擬 PLC 以隨機輸入 / 隨機狀態執行隨機程式時一次都不能走到。"""
    HEAD = ("FUNCTION_BLOCK FB_U\nVAR_INPUT i1 : BOOL; END_VAR\nVAR_IN_OUT io : BOOL; END_VAR\nVAR_OUTPUT o1 : BOOL; END_VAR\nVAR s1 : BOOL; w : INT; END_VAR\n%s\n"
            "END_FUNCTION_BLOCK\nFUNCTION F_S : BOOL\nVAR_INPUT p : BOOL; END_VAR\nVAR_IN_OUT pio : BOOL; END_VAR\npio := NOT pio; F_S := p; g1 := NOT g1;\nEND_FUNCTION\n"
            "VAR_GLOBAL g1 : BOOL; END_VAR\nPROGRAM P\nVAR_INPUT a, b : BOOL; n : INT; r : REAL; END_VAR\nVAR_OUTPUT q1 : BOOL; END_VAR\n"
            "VAR x, y : BOOL; k, m : INT; h : REAL; t1 : TON; u1 : FB_U; arr : ARRAY[0..2] OF BOOL;\n  w0 AT %%MW0 : WORD; m0 AT %%MX0.0 : BOOL; m1 AT %%MX0.1 : BOOL; END_VAR\n"
            "VAR CONSTANT LIM : INT := 3; END_VAR\n%s\nEND_PROGRAM\n")

    class Gen:
        def __init__(self, r, fb):
            self.r, self.fb, self.loop = r, fb, False
            self.bools = ["i1", "io", "g1", "s1"] if fb else r.sample(["a", "b", "q1", "x", "y", "m0", "m1", "g1"], 4) + ["a"]
            self.out = ["io", "g1", "s1", "o1"] if fb else [v for v in self.bools if v not in "ab"] + ["x"]
            self.ints = ["w"] if fb else r.sample(["n", "k", "m"], 2)

        def cond(self, d=1):
            r, c = self.r, self.r.random()
            if d == 0 or c < .3:
                return r.choice(self.bools if self.fb or c < .24 else ["t1.Q", "u1.o1", "arr[1]", "TRUE", "FALSE"])
            if c < .5:
                return f"NOT ({self.cond(d - 1)})"
            if c < .78:
                return f"({self.cond(d - 1)} {r.choice(['AND', 'AND', 'OR', 'XOR', '='])} {self.cond(d - 1)})"
            op = r.choice(["<", ">", "<=", ">=", "=", "<>"])
            if self.fb or c < .92:
                return f"({r.choice(self.ints)} {op} {r.choice(self.ints + [str(v) for v in range(-1, 5)])})"
            return f"({r.choice('rh')} {op} {r.choice(['1.0', '2.5', 'r', 'h', '3'])})" if c < .97 else f"F_S({self.cond(0)}, x)"

        def block(self, d, n=0):
            return "\n".join(self.stmt(d) for _ in range(n or self.r.randint(1, 3)))

        def stmt(self, d):
            r, c = self.r, self.r.random()
            if d and c < .42:
                return (f"IF {self.cond()} THEN\n{self.block(d - 1)}\n" + "".join(f"ELSIF {self.cond()} THEN\n{self.block(d - 1)}\n" for _ in range(r.randint(0, 2)))
                        + (f"ELSE\n{self.block(d - 1)}\n" if c < .2 else "") + "END_IF;")
            if d and c < .5:
                return f"CASE {r.choice(self.ints)} OF\n0: {self.block(d - 1)}\n1, 2: {self.block(d - 1)}\nELSE {self.block(d - 1)}\nEND_CASE;"
            if d and c < .55 and not (self.fb or self.loop):
                self.loop = True
                s = f"FOR {r.choice('km')} := 0 TO {r.randint(0, 3)} DO\n{self.block(d - 1, 2)}\nEND_FOR;"
                self.loop = False
                return s
            if c < .57:
                return f"IF {self.cond()} THEN {'EXIT' if self.loop else 'RETURN'}; END_IF;"
            if c < .68 and not self.fb:
                return r.choice([f"t1(IN := {self.cond()}, PT := T#20ms);", f"u1(i1 := {self.cond()}, io := {r.choice(['x', 'g1'])});", "u1(i1 := a, io := y, o1 => x);",
                                 f"arr[{r.randint(0, 2)}] := {self.cond()};", "w0 := 16#0;", "w0 := 16#3;", "w0 := 16#1;"])
            if c < .78:
                return f"w := {r.choice(['0', '1', 'w + 1'])};" if self.fb else r.choice(["k := n;", "k := 1;", "m := k;", "m := k + 1;", "k := LIM;", "h := r;", "h := 2.5;"])
            return f"{r.choice(self.out)} := {self.cond()};"

    class Rec(VirtualPLC):
        hit = set()

        def run(self, stmts):
            self.hit.add(id(stmts))
            super().run(stmts)

    def wrong(self, seeds):
        """→ (判定走不到的分支數, 其中實際執行到的數目)。"""
        claimed = bad = 0
        for seed in seeds:
            r = random.Random(seed)
            src = self.HEAD % (self.Gen(r, True).block(2, 2), self.Gen(r, False).block(2, r.randint(3, 7)))
            p = self.Rec(src, scan_ms=10)
            p.hit = set()
            pous = [(p.ast["decls"], p.ast["body"], {})] + [(f["decls"], f["body"], {"g1": d for d in p.ast["decls"] if d["name"] == "g1"}) for f in p.ast["fbs"].values()]
            gone = [x for d, b, g in pous for x in _Walk(Usage(d, g, p.ast["fbs"], p.ast["functions"])).run(b)]
            for i in range(120):
                for k, v in (("a", r.random() < .5), ("b", r.random() < .5), ("n", r.randint(-1, 5)), ("r", r.choice([0.0, 1.0, 2.0, 2.5, 3.0, 9.0]))):
                    p.set_input(k, v)
                if i % 8 == 0:
                    p.vars.update(x=r.random() < .5, y=r.random() < .5, q1=r.random() < .5, g1=r.random() < .5, k=r.randint(-1, 5), m=r.randint(-1, 5))
                p.scan(1)
            claimed += len(gone)
            bad += sum(id(x.body) in p.hit for x in gone)
        return claimed, bad

    # 分析少處理位址重疊 / 呼叫副作用 / 迴圈時會判錯的種子(以故意弄壞的版本在 0–4000 找出)
    TRICKY = {"aliases": (121, 385, 899, 1665, 2263), "loop": (453, 641, 916, 1298, 3073)}

    def test_the_fuzzer_catches_a_broken_analysis(self):
        with mock.patch.object(Usage, "aliases", lambda self, names: set(names)):
            self.assertGreaterEqual(self.wrong(self.TRICKY["aliases"])[1], 5)
        with mock.patch.object(_Walk, "loop", lambda self, s, st, pc, parts: self.block(s[5], st, pc, parts)):
            self.assertGreaterEqual(self.wrong(self.TRICKY["loop"])[1], 5)
        with mock.patch.object(Usage, "call_writes", lambda self, target, args: set()):
            self.assertGreaterEqual(self.wrong(range(120))[1], 1)

    def test_dead_branches_are_never_executed(self):
        claimed, bad = self.wrong([*range(120), *self.TRICKY["aliases"], *self.TRICKY["loop"]])
        self.assertGreater(claimed, 300)
        self.assertEqual(bad, 0)


class Scripted(Provider):
    name = "scripted"

    def __init__(self, *replies):
        super().__init__(model="scripted")
        self.replies, self.prompts = list(replies), []

    def complete(self, system, user):
        self.prompts.append(user)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if "```" in r or not r.strip() else f"```st\n{r}\n```"


SC = {"steps": [{"set": {"estop_ok": True, "level": 50.0, "start_pb": True}, "expect": {"pump": True}},
                {"set": {"start_pb": False, "estop_ok": False}, "expect": {"pump": False, "alarm": True}}]}
BROKEN = PUMP_FIXED.replace("level > 20.0", "level > 90.0")                                  # 改寫時弄壞:情境第 1 步不符


class RepairLoop(unittest.TestCase):
    def test_warnings_are_fed_back_once(self):
        prov, log = Scripted(PUMP, PUMP_FIXED), []
        code, issues, rounds = generate_checked(prov, "pump", scenario=SC, on_round=lambda n, c, i: log.append((n, len(i))))
        self.assertEqual((rounds, issues, log), (1, [], [(0, 2), (1, 0)]))
        self.assertIn("reset_pb is read but nothing in the program ever writes it", prov.prompts[1])
        self.assertIn("condition 'rt_reset.Q AND NOT estop_ok' is always FALSE", prov.prompts[1])
        self.assertIn("reset_pb : BOOL;\nEND_VAR", code)

    def test_only_one_extra_round_when_the_model_keeps_it(self):
        prov = Scripted(PUMP, PUMP, PUMP)
        code, issues, rounds = generate_checked(prov, "pump", scenario=SC)
        self.assertEqual((rounds, len(prov.prompts), len(issues)), (1, 2, 2))
        self.assertFalse(any("repair:" in i.msg for i in issues))

    def test_other_warnings_do_not_trigger_a_round(self):
        src = PUMP_FIXED.replace("  estop_ok : BOOL;", "  estop_ok : BOOL := TRUE;")            # U13:只列出
        prov = Scripted(src)
        _, issues, rounds = generate_checked(prov, "pump")
        self.assertEqual((rounds, len(issues)), (0, 1))
        self.assertEqual(to_fix(issues), [])

    def test_errors_and_warnings_go_together(self):
        prov = Scripted(PUMP.replace("alarm := FALSE;", "alrm := FALSE;"), PUMP, PUMP_FIXED)
        _, issues, rounds = generate_checked(prov, "pump")
        self.assertEqual((rounds, issues), (2, []))
        self.assertIn("undeclared variable alrm", prov.prompts[1])
        self.assertIn("reset_pb is read but nothing", prov.prompts[1])                          # 有 error 時一併回饋,之後仍可為警告多修一輪

    def test_broken_rewrite_keeps_the_verified_version(self):
        prov = Scripted(PUMP, BROKEN, BROKEN)
        code, issues, rounds = generate_checked(prov, "pump", scenario=SC, max_rounds=2)
        self.assertEqual(code.strip(), PUMP.strip())
        self.assertEqual((rounds, [i.severity for i in issues]), (2, ["warning"] * 3))
        self.assertIn("still fails the check or the scenario; the first draft is kept", issues[-1].msg)

    def test_broken_rewrite_can_still_be_repaired(self):
        code, issues, rounds = generate_checked(Scripted(PUMP, BROKEN, PUMP_FIXED), "pump", scenario=SC)
        self.assertEqual((rounds, issues), (2, []))

    def test_failed_call_keeps_the_verified_version(self):
        for reply in (LLMError("HTTP 529: overloaded"), ""):
            with self.subTest(reply=str(reply)):
                code, issues, rounds = generate_checked(Scripted(PUMP, reply), "pump", scenario=SC)
                self.assertEqual((code.strip(), rounds), (PUMP.strip(), 1))
                self.assertIn("the rewrite failed (", issues[-1].msg)
        with self.assertRaises(LLMError):                                                       # 初稿就失敗、或還有 error 時失敗:照舊丟出
            generate_checked(Scripted(LLMError("HTTP 401")), "pump")
        with self.assertRaises(LLMError):
            generate_checked(Scripted(PUMP.replace("alarm := FALSE;", "alrm := FALSE;"), LLMError("HTTP 500")), "pump")

    def test_zero_rounds(self):
        _, issues, rounds = generate_checked(Scripted(PUMP), "pump", max_rounds=0)
        self.assertEqual((rounds, len(issues)), (0, 2))

    def test_workspace_pou(self):
        fb = "FUNCTION_BLOCK FB_A\nVAR_INPUT ok : BOOL; END_VAR\nVAR_OUTPUT alm : BOOL; END_VAR\nVAR rst : BOOL; END_VAR\nIF NOT ok THEN alm := TRUE; ELSIF rst THEN alm := FALSE; END_IF;\nEND_FUNCTION_BLOCK\n"
        good = fb.replace("ok : BOOL;", "ok, rst : BOOL;").replace("VAR rst : BOOL; END_VAR\n", "")
        prov = Scripted(fb, good)
        res = generate_workspace(prov, [{"kind": "fb", "name": "FB_A", "requirement": "alarm"}])
        self.assertEqual((res["ok"], res["pous"][0]["rounds"], res["pous"][0]["issues"]), (True, 1, []))
        self.assertIn("output the complete corrected FUNCTION_BLOCK", prov.prompts[1])


class WebApi(unittest.TestCase):
    def generate(self, *replies, **kw):
        from plc_st import web
        prov, orig = Scripted(*replies), web.get_provider
        web.get_provider = lambda *a, **k: prov
        try:
            status, r = handle("POST", "/api/generate", {"provider": "openai", "requirement": "pump", "scenario": json.dumps(SC), **kw}, State())
        finally:
            web.get_provider = orig
        self.assertEqual(status, 200, r)
        return r

    def test_check_marks_the_warnings(self):
        _, r = handle("POST", "/api/check", {"code": PUMP}, State())
        self.assertEqual([i.get("feedback") for i in r["issues"]], [True, True])

    def test_timeline(self):
        r = self.generate(PUMP, PUMP_FIXED)
        self.assertEqual([(t["round"], t["errors"], t["warnings"], t["more"]) for t in r["timeline"]], [(0, 0, 2, True), (1, 0, 0, False)])
        self.assertNotIn("kept", r)
        r = self.generate(PUMP, PUMP)
        self.assertEqual([t["more"] for t in r["timeline"]], [True, False])
        self.assertNotIn("kept", r)
        self.assertEqual([t["more"] for t in self.generate(PUMP, max_rounds=0)["timeline"]], [False])

    def test_kept_round_is_reported(self):
        r = self.generate(PUMP, BROKEN, max_rounds=1)
        self.assertEqual((r["kept"], r["rounds"], r["code"].strip()), (0, 1, PUMP.strip()))
        r = self.generate(PUMP.replace("alarm := FALSE;", "alrm := FALSE;"), PUMP, LLMError("HTTP 529"))
        self.assertEqual((r["kept"], len(r["timeline"])), (1, 2))


if __name__ == "__main__":
    unittest.main()
