"""F2 完整功能測試發現的缺陷 → 回歸測試:ST 語意、靜態檢查、情境測試。

執行結果與獨立編譯器 matiec 的逐週期對照在 tests/differential/cases_f2.py;說明見 docs/test_report_v1.0.md「發現並修正的缺陷」。
"""
import json
import os
import sys
import time
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plc_st import web  # noqa: E402
from plc_st.checker import check  # noqa: E402
from plc_st.interpreter import VirtualPLC  # noqa: E402
from plc_st.lexer import STError, tokenize  # noqa: E402
from plc_st.scenario import STEP_KEYS, TOP_KEYS, check_shape, run_scenario_full  # noqa: E402
from test_f2 import cli, post, prog  # noqa: E402
from test_f2_export import tmp  # noqa: E402

LIM = ("FUNCTION_BLOCK FB_L\nVAR_INPUT v : INT; hi : INT := 10; END_VAR\nVAR_OUTPUT o : INT; END_VAR\n"
       "IF v > hi THEN o := hi; ELSE o := v; END_IF;\nEND_FUNCTION_BLOCK\n")
AX = "TYPE S_Ax : STRUCT p : INT; go : BOOL; buf : ARRAY[0..1] OF INT; END_STRUCT; END_TYPE\n"


def issues(src, profile="iec"):
    return [f"{i.severity[0].upper()}{i.line} {i.msg}" for i in check(src, profile)]


def after(src, name, n=1, scan_ms=100):
    p = VirtualPLC(src, scan_ms)
    p.scan(n)
    return p.get(name)


class Timers(unittest.TestCase):
    """計時器的經過時間 = PLC 時鐘差,不是呼叫次數 × 掃描週期。原本同一週期呼叫兩次就走兩倍快,會讓錯誤的程式通過測試。"""

    def test_two_calls_in_one_scan(self):
        src = prog("t : TON; q : BOOL;", "t(IN := TRUE, PT := T#1s);\nt(IN := TRUE, PT := T#1s);\nq := t.Q;")
        self.assertEqual([after(src, "t.ET", n) for n in (1, 2, 6)], [0, 100, 500])
        self.assertEqual([after(src, "q", n) for n in (10, 11)], [False, True])

    def test_resumed_after_a_pause(self):
        src = prog("n : INT; t : TON;", "n := n + 1;\nIF n <= 3 OR n >= 15 THEN t(IN := TRUE, PT := T#1s); END_IF;")
        self.assertEqual((after(src, "t.ET", 14), after(src, "t.ET", 15), after(src, "t.Q", 15)), (200, 1000, True))

    def test_fast_forward_gives_the_same_result(self):
        """計時器每週期呼叫兩次、或停一段時間再呼叫:快轉與逐週期執行一致。"""
        src = prog("go : BOOL; a : TON; b : TOF; c : TP; n : INT; q : BOOL;",
                   "a(IN := go, PT := T#7s);\na(IN := go, PT := T#7s);\nIF a.Q THEN b(IN := NOT b.Q, PT := T#90s); c(IN := go, PT := T#3s); END_IF;\n"
                   "IF c.Q THEN n := n + 1; END_IF;\nq := b.Q;")
        spec = {"scan_ms": 100, "steps": [{"set": {"go": True}, "ms": 5000}, {"ms": 200000}, {"set": {"go": False}, "ms": 60000},
                                          {"set": {"go": True}, "ms": 400000}]}
        spec["steps"][-1]["expect"] = {"n": 0}
        a, b = (run_scenario_full(src, spec, fast=f) for f in (True, False))
        self.assertEqual(a["steps"][-1]["checks"][0]["actual"], b["steps"][-1]["checks"][0]["actual"])
        self.assertGreater(a["fast_forward"]["skipped"], 1000)


class Declarations(unittest.TestCase):
    def test_fb_initial_values(self):
        self.assertEqual(after(prog("f : FB_L := (hi := 50); y : INT;", "f(v := 30);\ny := f.o;", LIM), "y"), 30)
        self.assertEqual(issues(prog("t : TON := (FOO := 1);", "t(IN := TRUE, PT := T#1s);")), ["E2 TON has no input FOO"])
        self.assertIn("E2 t: function block instance needs an initialiser like (PT := T#1s)",
                      issues(prog("t : TON := 5;", "t(IN := TRUE, PT := T#1s);")))

    def test_every_bad_declaration_is_reported_on_its_line(self):
        for decl, want in (("x : INT := 'abc';", "type mismatch: STRING assigned to INT"), ("x : TIME := 5000;", "type mismatch: INT assigned to TIME"),
                           ("x : BOOL := 5;", "type mismatch: INT assigned to BOOL"), ("x : INT := T#5s;", "type mismatch: TIME assigned to INT"),
                           ("x : ARRAY[0..1] OF INT := [1, 2, 3];", "too many initial values (3 for 2 elements)"),
                           ("x : ARRAY[0..1] OF INT := 5;", "needs an initialiser like [1, 2, 3]"),
                           ("x : ARRAY[5..1] OF INT;", "upper bound 1 < lower bound 5"), ("x : ARRAY[0..n] OF INT; n : INT;", "must be integer constants")):
            with self.subTest(decl=decl):
                got = [i for i in issues(prog(decl, ";")) if i[0] == "E"]
                self.assertEqual([g[:3] for g in got], ["E2 "], got)
                self.assertIn(want, got[0])
        self.assertEqual(issues(prog("x : INT := 3.7;", "x := x;")), ["W2 initial value of x: REAL assigned to INT needs explicit conversion"])
        self.assertEqual(issues(prog("a : BOOL := 1; b : LREAL := 3; c : WORD := 16#FFFF; d : REAL := 2; e : TIME := T#1s;", "a := a;")), [])

    def test_constant_declared_after_its_use(self):
        src = "PROGRAM P\nVAR a : ARRAY[0..N] OF INT; END_VAR\nVAR CONSTANT N : INT := 9; END_VAR\na[9] := N;\nEND_PROGRAM\n"
        self.assertEqual(issues(src), [])
        p = VirtualPLC(src)
        p.scan(1)
        self.assertEqual((p.get("a[9]"), list(p.snapshot())[0]), (9, "a[0]"))     # 變數順序維持宣告順序

    def test_run_time_errors_carry_the_line(self):
        with self.assertRaisesRegex(STError, "^line 3: x: unknown type FOO"):
            VirtualPLC("PROGRAM P\nVAR a : INT;\nx : FOO; END_VAR\nEND_PROGRAM")
        with self.assertRaisesRegex(STError, "contains an instance of itself"):
            VirtualPLC(prog("f : FB_R;", "f();", "FUNCTION_BLOCK FB_R\nVAR x : FB_R; END_VAR\nx();\nEND_FUNCTION_BLOCK\n"))
        self.assertTrue(any("contains an instance of itself" in i for i in issues(
            prog("f : FB_R;", "f();", "FUNCTION_BLOCK FB_R\nVAR x : FB_R; END_VAR\nx();\nEND_FUNCTION_BLOCK\n"))))

    def test_string_limit_everywhere(self):
        fb = "TYPE S : STRUCT txt : STRING(3); END_STRUCT; END_TYPE\nFUNCTION_BLOCK FB_T\nVAR_INPUT s : STRING(3); END_VAR\nVAR_OUTPUT n : INT; END_VAR\nn := LEN(s);\nEND_FUNCTION_BLOCK\n" \
             "FUNCTION FC : INT\nVAR_INPUT s : STRING(3); END_VAR\nFC := LEN(s);\nEND_FUNCTION\n"
        p = VirtualPLC(prog("x : S; xs : ARRAY[0..1] OF S; f : FB_T; a : INT; b : INT; c : INT; d : INT; s : STRING(3);",
                            "x.txt := 'abcdef';\nxs[1].txt := 'abcdef';\nf(s := 'abcdef');\na := LEN(x.txt);\nb := LEN(xs[1].txt);\nc := f.n;\nd := FC('abcdef');", fb))
        p.set_input("s", "abcdef")
        p.scan(1)
        self.assertEqual([p.get(k) for k in ("a", "b", "c", "d")] + [p.get("s")], [3, 3, 3, 3, "abc"])


class Calls(unittest.TestCase):
    def test_named_arguments_follow_the_names(self):
        import itertools
        for call, args, want in (("LIMIT", {"MN": "0", "IN": "50", "MX": "10"}, 10), ("SEL", {"G": "TRUE", "IN0": "1", "IN1": "2"}, 2),
                                 ("MUX", {"K": "2", "IN0": "7", "IN1": "8", "IN2": "9"}, 9), ("MAX", {"IN1": "3", "IN2": "4"}, 4)):
            for order in itertools.permutations(args):
                src = prog("y : INT;", f"y := {call}(" + ", ".join(f"{k} := {args[k]}" for k in order) + ");")
                self.assertEqual((after(src, "y"), issues(src)), (want, []), order)
        for bad, msg in (("LIMIT(FOO := 0, IN := 5, MX := 9)", "LIMIT has no input FOO"), ("LIMIT(0, IN := 5, MX := 9)", "do not mix"),
                         ("LIMIT(MN := 0, MN := 5, MX := 9)", "given twice")):
            src = prog("y : INT;", f"y := {bad};")
            self.assertIn(msg, issues(src)[0])
            with self.assertRaisesRegex(STError, msg):
                after(src, "y")

    def test_positional_fb_arguments(self):
        self.assertEqual(after(prog("f : FB_L; y : INT;", "f(30, 50);\ny := f.o;", LIM), "y"), 30)
        src = prog("f : FB_L;", "f(30, 50, 60);", LIM)
        self.assertEqual(issues(src), ["E9 too many arguments for FB_L"])
        with self.assertRaisesRegex(STError, "line 9: too many arguments"):
            after(src, "f.o")

    def test_argument_types(self):
        fb = LIM + "FUNCTION FC : REAL\nVAR_INPUT x : REAL; END_VAR\nFC := x;\nEND_FUNCTION\n"
        for call, want in (("t(IN := 5, PT := T#1s);", "TON.IN: type mismatch: INT assigned to BOOL"),
                           ("t(IN := TRUE, PT := 5000);", "TON.PT: type mismatch: INT assigned to TIME"),
                           ("t(IN := TRUE, PT := T#1s, ET => i);", "TON.ET => type mismatch: TIME assigned to INT"),
                           ("f(v := T#1s);", "FB_L.v: type mismatch: TIME assigned to INT"), ("r := FC(T#5s);", "FC.x: type mismatch: TIME assigned to REAL")):
            with self.subTest(call=call):
                got = [i for i in issues(prog("t : TON; i : INT; r : REAL; f : FB_L;", call, fb)) if i[0] == "E"]
                self.assertEqual(len(got), 1, got)
                self.assertIn(want, got[0])
        ms = prog("t : TON; ms : DINT := 500;", "t(IN := TRUE, PT := ms);")
        self.assertTrue(any(i[0] == "E" for i in issues(ms)))
        self.assertFalse(any(i[0] == "E" for i in issues(ms, "rockwell")))    # Logix 的時間就是 DINT 毫秒
        ok = prog("t : TON; r : REAL; f : FB_L; i : INT;", "t(IN := 1, PT := T#1s);\nf(v := i);\nr := FC(i);", fb)
        self.assertEqual(issues(ok), [])

    FBS = AX + ("FUNCTION_BLOCK FB_S\nVAR_INPUT cmd : S_Ax; END_VAR\nVAR_IN_OUT io : S_Ax; END_VAR\nVAR_OUTPUT o : S_Ax; END_VAR\n"
                "o := cmd;\nio.p := io.p + cmd.p;\nio.buf[1] := 5;\ncmd.p := 0;\nEND_FUNCTION_BLOCK\n")

    def test_whole_struct_arguments(self):
        src = prog("a : S_Ax; b : S_Ax; c : S_Ax; f : FB_S;", "a.p := 7;\na.buf[0] := 3;\nf(cmd := a, io := b, o => c);", self.FBS)
        self.assertEqual(issues(src), [])
        p = VirtualPLC(src)
        p.scan(2)
        self.assertEqual([p.get(k) for k in ("a.p", "b.p", "b.buf[1]", "c.p", "c.buf[0]", "c.buf[1]")], [7, 14, 5, 7, 3, 0])
        bad = prog("a : INT; b : S_Ax; f : FB_S;", "f(cmd := a, io := b);", self.FBS)
        self.assertIn("E14 parameter cmd of FB_S is a STRUCT; pass a variable of type S_Ax", issues(bad))
        with self.assertRaisesRegex(STError, "line 14: parameter cmd of FB_S is a STRUCT"):
            after(bad, "a")


class Operators(unittest.TestCase):
    def test_wrong_operands(self):
        for decl, body, want in (("s : STRING; b : BOOL;", "b := s = 1;", "compares STRING with INT"), ("w : WORD; r : REAL;", "w := w AND r;", "operator AND applied to REAL"),
                                 ("s : STRING;", "s := s + 1;", "arithmetic + on STRING"), ("s : STRING; n : INT;", "CASE s OF 1: n := 1; END_CASE;", "CASE selector must be"),
                                 ("r : REAL; n : INT;", "CASE r OF 1: n := 1; END_CASE;", "CASE selector must be")):
            with self.subTest(body=body):
                got = [i for i in issues(prog(decl, body)) if i[0] == "E"]
                self.assertTrue(got and want in got[0], got)
        for ex in ("b AND n", "n AND b", "NOT (b AND d)", "b XOR w", "b OR 5"):      # 少寫比較(`start AND level`):matiec 也拒絕;原本通過檢查,執行時只看 n 的第 0 位元
            got = issues(prog("b AT %IX0.0 : BOOL; q : BOOL; n : INT; d : DINT; w : WORD;", f"q := {ex};"))
            self.assertTrue(len(got) == 1 and "mixes BOOL and" in got[0], (ex, got))
        self.assertEqual(issues(prog("b AT %IX0.0 : BOOL; q : BOOL; n : INT;", "q := b AND 1;\nq := b AND (n > 0);\nq := b OR 0;")), [])
        self.assertIn("type FB_VALVE of v is not defined", issues(prog("v : FB_Valve;", ";"))[0])
        self.assertIn("type LTOD of v not supported by profile", issues(prog("v : LTOD;", ";"))[0])
        t = prog("t : TON; b : BOOL;", "t(IN := TRUE, PT := T#1s);\nb := t.ET > 500;")
        self.assertIn("compares TIME with INT", issues(t)[0])
        self.assertEqual(issues(t)[0][0], "W")
        self.assertFalse([i for i in issues(t, "rockwell") if "compares TIME" in i])

    def test_no_python_exception_ever_leaves_the_interpreter(self):
        for decl, body in (("s : STRING := '1'; b : BOOL;", "b := s = 1;"), ("w : WORD; r : REAL;", "w := w AND r;"), ("s : STRING; n : INT;", "CASE s OF 1..3: n := 1; END_CASE;"),
                           ("k : INT;", "FOR i := 1 TO 3 DO k := k + 1; END_FOR;"), ("t : TON;", "t(IN := TRUE, PT := 'abc');"), ("s : STRING;", "s := s - s;")):
            with self.subTest(body=body), self.assertRaisesRegex(STError, "^line 4: "):
                after(prog(decl, body), decl.split(" ")[0])

    def test_valid_code_is_accepted(self):
        src = prog("t1 : TIME; t2 : TIME; f : REAL := 1.5; b : BOOL; c : BOOL; n : INT; k : INT; i : INT;",
                   "t1 := T#10s * f;\nt2 := T#12s / f;\nb := 1;\nc := b & (n = 0);\nn := int#5;\nFOR i := 1 TO 5 DO IF i = 3 THEN CONTINUE; END_IF; k := k + 1; END_FOR;")
        self.assertEqual(issues(src), [])
        p = VirtualPLC(src)
        p.scan(1)
        self.assertEqual([p.get(x) for x in ("t1", "t2", "b", "c", "n", "k")], [15000, 8000, True, True, 5, 4])
        self.assertTrue(any(i[0] == "E" for i in issues(prog("b : BOOL;", "b := 2;"))))
        self.assertTrue(any(i[0] == "E" for i in issues(prog("t : TIME;", "t := T#10s + 1.5;"))))
        self.assertEqual([t[:2] for t in tokenize("16#FF E_Step#RUN T#5s")][:3], [("num", 255), ("enum", ("E_Step", "RUN")), ("time", 5000)])
        self.assertIn("CONTINUE", issues("PROGRAM P\nVAR i : INT; END_VAR\nWHILE TRUE DO CONTINUE; END_WHILE;\nCONTINUE;\nEND_PROGRAM")[0])

    def test_mistakes_matiec_rejects(self):
        src = "PROGRAM P\nVAR CONSTANT K : INT := 10; END_VAR\nVAR a : ARRAY[0..9] OF INT; END_VAR\na[-1] := 1;\na[K] := 1;\nEND_PROGRAM\n"
        self.assertEqual(issues(src), ["E4 array index -1 out of range [0..9] for a", "E5 array index 10 out of range [0..9] for a"])
        got = issues(prog("i : INT; j : INT; d : DINT := 70000; u : UINT;", "i := d;\nj := 70000;\nu := -1;\ni := DINT_TO_INT(d);"))
        self.assertEqual([g[:3] for g in got], ["W4 ", "W5 ", "W6 "])
        self.assertIn("E5 output Q of function block t is read-only outside the block",
                      issues(prog("t : TON; q : BOOL;", "t(IN := FALSE, PT := T#1s);\nt.Q := TRUE;\nq := t.Q;")))
        self.assertIn("FOR control variable i must not be changed", issues(prog("i : INT;", "FOR i := 1 TO 6 DO IF i = 3 THEN i := 6; END_IF; END_FOR;"))[0])

    def test_emergency_stop_default_written_as_1(self):
        for v in ("TRUE", "1"):
            src = f"PROGRAM P\nVAR_INPUT I_EStop : BOOL := {v}; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\nq := I_EStop;\nEND_PROGRAM"
            self.assertTrue(any("defaults to TRUE" in i for i in issues(src)), v)


class Scenarios(unittest.TestCase):
    MOTOR = "PROGRAM P\nVAR_INPUT start : BOOL; END_VAR\nVAR_OUTPUT motor : BOOL; END_VAR\nmotor := start;\nEND_PROGRAM\n"

    def test_misspelled_fields(self):
        """欄位拼錯時檢查會整個消失卻顯示 PASS:逐一把每個欄位少打一個字母,都要報錯並提示正確名稱。"""
        base = {"scan_ms": 100, "steps": [{"name": "a", "set": {"start": True}, "expect": {"motor": True}}]}
        for k in TOP_KEYS:
            if k != "steps":
                with self.assertRaisesRegex(STError, f"unknown field '{k[:-1]}'.*did you mean '{k}'"):
                    check_shape({**base, k[:-1]: 1})
        for k in STEP_KEYS:
            if len(k) > 2:
                with self.assertRaisesRegex(STError, f"step a: unknown field '{k[:-1]}'"):
                    check_shape({"steps": [{"name": "a", k[:-1]: 1}]})
        check_shape({**base, "_comment": "x", "steps": [{"_note": 1, "todo": ["x"]}]})
        j = post("/api/test", code=self.MOTOR, scenario=json.dumps({"invariant": [{"expr": "NOT motor"}], "steps": [{"set": {"start": True}}]}))
        self.assertEqual(j[0], 400)
        self.assertIn("did you mean 'invariants'", j[1]["error"])

    def test_shipped_scenarios_load(self):
        import glob
        n = 0
        for f in glob.glob(os.path.join(ROOT, "examples", "**", "*scenario*.json"), recursive=True) + \
                glob.glob(os.path.join(ROOT, "plc_st", "**", "*scenario*.json"), recursive=True):
            with open(f, encoding="utf-8") as h:
                check_shape(h.read())
            n += 1
        self.assertGreater(n, 40)

    def test_text_expected_for_a_real(self):
        res = run_scenario_full(prog("r : REAL := 1.0;", "r := r;"), {"steps": [{"expect": {"r": "HIGH"}}]})
        self.assertFalse(res["steps"][0]["passed"])

    def test_coverage_of_the_tested_block_only(self):
        fb = "".join(f"FUNCTION_BLOCK FB_{n}\nVAR_INPUT s : INT; END_VAR\nVAR_OUTPUT y : INT; END_VAR\nCASE s OF\n 0: y := 1;\n 1: y := 2;\nEND_CASE;\nEND_FUNCTION_BLOCK\n" for n in "AB")
        scn = {"scan_ms": 100, "steps": [{"set": {"s": 0}, "expect": {"y": 1}}, {"set": {"s": 1}, "expect": {"y": 2}}]}
        cov = post("/api/test", code=fb, scenario=json.dumps(scn), pou="FB_A")[1]["coverage"]
        self.assertEqual((cov["covered"], cov["total"]), (2, 2))
        rc, out, _ = cli("test", tmp(self, "a.st", fb), tmp(self, "a.json", json.dumps(scn)), "--pou", "FB_A", "--require-coverage")
        self.assertEqual(rc, 0, out)

    def test_empty_else_counts_as_else(self):
        src = "PROGRAM C\nVAR_INPUT st : INT; END_VAR\nVAR_OUTPUT q : INT; END_VAR\nCASE st OF\n  0: q := 1;\nELSE\n  ;\nEND_CASE;\nEND_PROGRAM\n"
        cov = run_scenario_full(src, {"steps": [{"set": {"st": 0}}, {"set": {"st": 7}}]})["coverage"]
        self.assertEqual((cov["covered"], cov["total"], cov["cases"][0]["unmatched"]), (2, 2, []))

    def test_time_budget(self):
        src = prog("total : LINT;", "total := total + 1;")
        old, web.LONG_BUDGET_S = web.LONG_BUDGET_S, 0.3
        try:
            t = time.monotonic()
            st, j = post("/api/test", code=src, scenario='{"steps": [{"name": "a"}, {"name": "b", "cycles": 50000000}]}')
        finally:
            web.LONG_BUDGET_S = old
        self.assertLess(time.monotonic() - t, 5)
        self.assertEqual((st, j["step"]), (400, 1))
        self.assertIn("time limit", j["error"])

    def test_json_output_is_valid_when_a_value_diverges(self):
        src = prog("y : REAL := 1.0;", "y := y * 1.0E30;")
        scn = {"scan_ms": 100, "steps": [{"name": "a", "cycles": 3, "expect": {"y": 0.0}}]}
        rc, out, _ = cli("test", tmp(self, "d.st", src), tmp(self, "d.json", json.dumps(scn)), "--json")

        def bad(x):
            raise ValueError(x)
        self.assertEqual(json.loads(out, parse_constant=bad)["failures"][0]["actual"], "Infinity")
        self.assertEqual(rc, 1)

    def test_unknown_benchmark_task(self):
        rc, _, err = cli("bench", "--tasks", "BM-02,BM-99")
        self.assertEqual(rc, 1)
        self.assertIn("unknown task BM-99", err)


if __name__ == "__main__":
    unittest.main()
