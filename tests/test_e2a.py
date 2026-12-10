"""E2a(U15):列舉型別 — 解析、虛擬 PLC、檢查器、情境/CLI/Web 以名稱給值與顯示、U11 安全 lint 支援列舉常數。
各廠牌匯出(PLCopen <enum>、SCL/L5X/GX 轉常數…)在 E2b(tests/test_e2b.py)。"""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from plc_st.checker import check
from plc_st.cli import main, parse_value
from plc_st.export import export
from plc_st.interpreter import VirtualPLC
from plc_st.lexer import STError, tokenize
from plc_st.parser import parse
from plc_st.profiles import PROFILES
from plc_st.scenario import run_scenario, run_scenario_detail
from plc_st.web import State, handle

# 匿名示範:夾爪工站狀態機(自行撰寫)
DEMO = """TYPE E_Step : (IDLE := 0, CLAMP := 10, WORK := 20, UNCLAMP := 30, FAULT := 99); END_TYPE
PROGRAM Station
VAR_INPUT
  I_Start : BOOL;
  I_Clamped : BOOL;
  I_Done : BOOL;
  I_Fault : BOOL;
  I_Reset : BOOL;
END_VAR
VAR_OUTPUT
  Q_Clamp : BOOL;
  Q_Work : BOOL;
END_VAR
VAR
  seq : E_Step;
  last : E_Step := E_Step#IDLE;
END_VAR
IF I_Fault THEN
  seq := E_Step#FAULT;
END_IF;
CASE seq OF
  IDLE:
    IF I_Start THEN seq := CLAMP; END_IF;
  E_Step.CLAMP:
    Q_Clamp := TRUE;
    IF I_Clamped THEN seq := WORK; END_IF;
  E_Step#WORK:
    Q_Work := TRUE;
    IF I_Done THEN Q_Work := FALSE; seq := UNCLAMP; END_IF;
  UNCLAMP:
    Q_Clamp := FALSE;
    IF NOT I_Clamped THEN seq := IDLE; END_IF;
  FAULT:
    Q_Clamp := FALSE;
    Q_Work := FALSE;
    IF I_Reset AND NOT I_Fault THEN seq := IDLE; END_IF;
END_CASE;
last := seq;
END_PROGRAM
"""

SCENARIO = {"steps": [
    {"name": "idle", "cycles": 1, "expect": {"seq": "IDLE", "Q_Clamp": False}},
    {"name": "start", "set": {"I_Start": True}, "cycles": 2, "expect": {"seq": "E_Step#CLAMP", "Q_Clamp": True}},
    {"name": "clamped", "set": {"I_Start": False, "I_Clamped": True}, "cycles": 1, "expect": {"seq": "E_Step.WORK"}},
    {"name": "done", "set": {"I_Done": True}, "cycles": 1, "expect": {"seq": 30, "Q_Work": False}},
    {"name": "fault", "set": {"I_Fault": True}, "cycles": 1, "expect": {"seq": "FAULT", "Q_Clamp": False}},
    {"name": "reset", "set": {"I_Fault": False, "I_Reset": True}, "cycles": 1, "expect": {"seq": "IDLE"}},
    {"name": "cycle", "set": {"I_Reset": False, "I_Start": True}, "cycles": 3,
     "observe": {"seq": ["CLAMP", "E_Step#WORK"]}, "expect": {"seq": "UNCLAMP"}},
], "invariants": [{"name": "no work while unclamped", "expr": "NOT Q_Work OR seq = WORK"}]}


def prog(decls, body, pre="TYPE E_State : (IDLE := 0, RUN := 10, FAULT := 99); END_TYPE\n"):
    return f"{pre}PROGRAM Main\nVAR\n{decls}\nEND_VAR\n{body}\nEND_PROGRAM\n"


def msgs(src, sev=None, profile="iec"):
    return [i.msg for i in check(src, profile) if not i.msg.startswith("dialect:") and (sev is None or i.severity == sev)]


class TestLexParse(unittest.TestCase):
    def test_enum_literal_token_does_not_steal_typed_literals(self):
        kinds = [(k, v) for k, v, _ in tokenize("E_State#RUN T#5s BOOL#TRUE INT#5 16#FF TOD#08:00:00")][:-1]
        self.assertEqual(kinds[0], ("enum", ("E_State", "RUN")))
        self.assertEqual([k for k, _ in kinds[1:]], ["time", "kw", "num", "num", "dtlit"])

    def test_values_numbering_base_and_default(self):
        ast = parse("TYPE E1 : (A, B := 5, C, D := -2); END_TYPE\n"
                    "TYPE E2 : (X := 16#10, Y) USINT := Y; END_TYPE\n"
                    "TYPE E3 : DINT (P := 100, Q := 200) := E3#Q; END_TYPE\n"
                    "PROGRAM M VAR v : E1; END_VAR END_PROGRAM")
        e = ast["enums"]
        self.assertEqual(e["e1"]["values"], [("A", 0), ("B", 5), ("C", 6), ("D", -2)])
        self.assertEqual((e["e1"]["base"], e["e1"]["default"]), ("INT", "A"))
        self.assertEqual((e["e2"]["values"], e["e2"]["base"], e["e2"]["default"]), ([("X", 16), ("Y", 17)], "USINT", "Y"))
        self.assertEqual((e["e3"]["base"], e["e3"]["default"]), ("DINT", "Q"))

    def test_several_types_in_one_block(self):
        ast = parse("TYPE\n  E_Mode : (MAN, AUTO);\n  S_Axis : STRUCT mode : E_Mode := AUTO; pos : REAL; END_STRUCT;\nEND_TYPE\n"
                    "PROGRAM M VAR a : S_Axis; END_VAR END_PROGRAM")
        self.assertIn("e_mode", ast["enums"])
        self.assertEqual(ast["types"]["s_axis"]["fields"][0]["init"], ("enum", "E_Mode", "AUTO", 1))

    def test_definition_errors(self):
        bad = {
            "TYPE E : (A, A); END_TYPE PROGRAM M END_PROGRAM": "duplicate enumeration value A",
            "TYPE E : (A, B) REAL; END_TYPE PROGRAM M END_PROGRAM": "must be an integer type",
            "TYPE E : (A := 300) USINT; END_TYPE PROGRAM M END_PROGRAM": "out of range for USINT",
            "TYPE E : (A, B) := C; END_TYPE PROGRAM M END_PROGRAM": "must be one of its values",
            "TYPE E : (A := 1.5); END_TYPE PROGRAM M END_PROGRAM": "must be an integer constant",
            "TYPE E : INT; END_TYPE PROGRAM M END_PROGRAM": "expected STRUCT or an enumeration",
            "TYPE E : (A); END_TYPE FUNCTION_BLOCK E END_FUNCTION_BLOCK PROGRAM M END_PROGRAM": "duplicate definition of E",
        }
        for src, want in bad.items():
            with self.subTest(src=src), self.assertRaisesRegex(STError, want):
                parse(src)

    def test_references_resolved_to_enum_nodes(self):
        ast = parse(DEMO)
        arms = ast["body"][1][2]
        labels = [lb[0][0] for lb, _ in arms]
        self.assertEqual(labels, [("enum", "E_Step", n, v) for n, v in
                                  (("IDLE", 0), ("CLAMP", 10), ("WORK", 20), ("UNCLAMP", 30), ("FAULT", 99))])
        self.assertEqual([d["init"] for d in ast["decls"] if d["name"] == "last"], [("enum", "E_Step", "IDLE", 0)])

    def test_variable_shadows_and_ambiguous_names_stay_variables(self):
        src = ("TYPE A1 : (RUN, STOP); END_TYPE\nTYPE A2 : (STOP, HOLD); END_TYPE\n"
               "PROGRAM M\nVAR RUN : BOOL; x : A1; END_VAR\nRUN := TRUE; x := STOP;\nEND_PROGRAM")
        body = parse(src)["body"]
        self.assertEqual(body[0][1], ("var", "RUN"))  # 同名變數優先
        self.assertEqual(body[1][2], ("var", "STOP"))  # 兩個列舉都有 STOP:不明確,交給檢查器報錯


class TestVirtualPLC(unittest.TestCase):
    def test_default_is_first_member_not_zero(self):
        p = VirtualPLC("TYPE E : (A := 5, B := 7); END_TYPE\nTYPE F : (X, Y, Z) := Z; END_TYPE\n"
                       "TYPE S : STRUCT e : E; END_STRUCT END_TYPE\n"
                       "PROGRAM M\nVAR a : E; f : F; arr : ARRAY[1..2] OF E; s : S; b : E := B; END_VAR\nEND_PROGRAM")
        self.assertEqual(p.snapshot(), {"a": 5, "f": 2, "arr[1]": 5, "arr[2]": 5, "s.e": 5, "b": 7})

    def test_state_machine_runs(self):
        p = VirtualPLC(DEMO)
        p.set_input("I_Start", True)
        p.scan(1)
        self.assertEqual(p.get("seq"), 10)
        p.set_input("I_Clamped", True)
        p.scan(1)
        self.assertEqual((p.get("seq"), p.get("last")), (20, 20))
        p.set_input("I_Fault", True)
        p.scan(1)
        self.assertEqual(p.get("seq"), 99)

    def test_case_range_and_comparisons(self):
        p = VirtualPLC(prog("st : E_State := RUN; a : BOOL; b : BOOL; n : INT;",
                            "CASE st OF IDLE..RUN: a := TRUE; ELSE a := FALSE; END_CASE;\n"
                            "b := st > E_State#IDLE AND st <> FAULT; n := st;"))
        p.scan(1)
        self.assertEqual((p.get("a"), p.get("b"), p.get("n")), (True, True, 10))

    def test_set_input_by_name(self):
        p = VirtualPLC(DEMO)
        for text, want in (("CLAMP", 10), ("e_step#work", 20), ("E_Step.UNCLAMP", 30), ("99", 99), (0, 0)):
            p.set_input("seq", text)
            self.assertEqual(p.get("seq"), want, text)
        with self.assertRaisesRegex(STError, "not a value of E_Step"):
            p.set_input("seq", "RUNNING")
        with self.assertRaisesRegex(STError, "is E_Step, cannot take"):
            p.set_input("seq", "E_Other#IDLE")
        with self.assertRaisesRegex(STError, "cannot set it to 'CLAMP'"):
            p.set_input("I_Start", "CLAMP")

    def test_enum_in_fb_function_global_and_address(self):
        src = """TYPE E_State : (IDLE := 0, RUN := 10, FAULT := 99); END_TYPE
TYPE E_Cmd : (NONE, START, STOP) USINT; END_TYPE
VAR_GLOBAL g_st : E_State; END_VAR
FUNCTION Next : E_State
VAR_INPUT s : E_State; END_VAR
CASE s OF IDLE: Next := RUN; RUN: Next := FAULT; ELSE Next := IDLE; END_CASE;
END_FUNCTION
FUNCTION_BLOCK FB_Axis
VAR_INPUT cmd : E_Cmd; END_VAR
VAR_OUTPUT state : E_State; END_VAR
VAR_EXTERNAL g_st : E_State; END_VAR
IF cmd = START THEN state := RUN; ELSIF cmd = E_Cmd#STOP THEN state := E_State#IDLE; END_IF;
g_st := state;
END_FUNCTION_BLOCK
PROGRAM P
VAR mw AT %MW10 : E_State; w AT %MW10 : INT; ax : FB_Axis; c : E_Cmd; s2 : E_State; END_VAR
ax(cmd := c);
s2 := ax.state;
mw := Next(s2);
END_PROGRAM"""
        self.assertEqual(msgs(src), [])
        p = VirtualPLC(src)
        p.set_input("c", "START")
        p.scan(1)
        self.assertEqual((p.get("g_st"), p.get("s2"), p.get("mw"), p.get("w")), (10, 10, 99, 99))
        p.set_input("c", "E_Cmd#STOP")
        p.scan(1)
        self.assertEqual((p.get("g_st"), p.get("mw")), (0, 10))

    def test_runtime_errors(self):
        with self.assertRaisesRegex(STError, "cannot assign to enumeration value"):
            VirtualPLC(prog("x : INT;", "RUN := 1;")).scan(1)
        with self.assertRaisesRegex(STError, "has no value BOGUS"):
            VirtualPLC(prog("x : E_State;", "x := E_State#BOGUS;")).scan(1)
        with self.assertRaisesRegex(STError, "unknown enumeration type"):
            VirtualPLC(prog("x : E_State;", "x := Nope#RUN;")).scan(1)
        amb = "TYPE A1 : (RUN, STOP); END_TYPE\nTYPE A2 : (STOP, HOLD); END_TYPE\n"
        with self.assertRaisesRegex(STError, "STOP is ambiguous"):
            VirtualPLC(prog("x : A1;", "x := STOP;", pre=amb)).scan(1)
        VirtualPLC(prog("x : A1;", "x := A1#STOP;", pre=amb)).scan(1)  # 限定寫法沒問題


class TestChecker(unittest.TestCase):
    def test_demo_is_clean_on_every_profile(self):
        for prof in PROFILES:
            with self.subTest(profile=prof):
                self.assertEqual(msgs(DEMO, profile=prof), [])

    def test_assignment_rules(self):
        cases = {
            "x := 10;": ("warning", "integer 10 used for E_State; write E_State#RUN"),
            "x := 7;": ("error", "7 is not a value of E_State (IDLE=0, RUN=10, FAULT=99); the variable would hold"),
            "x := n;": ("warning", "implicit INT / E_State conversion"),
            "x := m;": ("error", "type mismatch: E_Mode value assigned to E_State"),
            "x := b;": ("error", "type mismatch: BOOL assigned to enumeration E_State"),
            "n := x;": ("warning", "E_State assigned to INT relies on implicit enum-to-integer conversion"),
            "b := x;": ("error", "type mismatch: E_State assigned to BOOL"),
            "n := x + 1;": ("warning", "arithmetic + on enumeration E_State"),
            "RUN := x;": ("error", "cannot assign to enumeration value E_State#RUN"),
            "x := E_State#BOGUS;": ("error", "E_State has no value BOGUS"),
            "x := Foo#BAR;": ("error", "unknown enumeration type Foo"),
        }
        pre = "TYPE E_State : (IDLE := 0, RUN := 10, FAULT := 99); END_TYPE\nTYPE E_Mode : (MAN, AUTO); END_TYPE\n"
        for body, (sev, want) in cases.items():
            with self.subTest(body=body):
                got = [i for i in check(prog("x : E_State; m : E_Mode; n : INT; b : BOOL;", body, pre))
                       if not i.msg.startswith("dialect:")]
                self.assertTrue(any(i.severity == sev and want in i.msg for i in got), [str(i) for i in got])

    def test_comparison_rules(self):
        pre = "TYPE E_State : (IDLE := 0, RUN := 10, FAULT := 99); END_TYPE\nTYPE E_Mode : (MAN, AUTO); END_TYPE\n"
        d = "x : E_State; m : E_Mode; n : INT; q : BOOL;"
        self.assertEqual(msgs(prog(d, "q := x = RUN OR x <> E_State#FAULT OR x > IDLE;", pre)), [])
        self.assertIn("11 is not a value of E_State (IDLE=0, RUN=10, FAULT=99); the comparison never matches",
                      msgs(prog(d, "q := x = 11;", pre), "error"))
        self.assertIn("type mismatch: E_Mode value compared with E_State", msgs(prog(d, "q := x = m;", pre), "error"))
        self.assertTrue(msgs(prog(d, "q := x = 10;", pre), "warning"))
        self.assertTrue(msgs(prog(d, "q := n < x;", pre), "warning"))

    def test_case_label_rules(self):
        pre = "TYPE E_State : (IDLE := 0, RUN := 10, FAULT := 99); END_TYPE\nTYPE E_Mode : (MAN, AUTO); END_TYPE\n"
        src = prog("x : E_State; n : INT; q : BOOL;",
                   "CASE x OF\n0: q := TRUE;\n42: q := FALSE;\nE_Mode#AUTO: ;\nRUN: ;\nEND_CASE;\n"
                   "CASE n OF\nE_State#RUN: ;\nEND_CASE;", pre)
        got = [i for i in check(src) if not i.msg.startswith("dialect:")]
        by_line = {(i.line, i.severity): i.msg for i in got}
        self.assertIn("write E_State#IDLE", by_line[(8, "warning")])
        self.assertIn("42 is not a value of E_State", by_line[(9, "error")])
        self.assertIn("this branch can never run", by_line[(9, "error")])
        self.assertIn("E_Mode value used as a CASE label for E_State", by_line[(10, "error")])
        self.assertIn("declare the selector as E_State", by_line[(14, "warning")])
        self.assertEqual(len(got), 4)

    def test_ambiguous_and_hidden_names(self):
        amb = "TYPE A1 : (RUN, STOP); END_TYPE\nTYPE A2 : (STOP, HOLD); END_TYPE\n"
        self.assertIn("STOP is ambiguous: a value of A1 and A2; write A1#STOP",
                      msgs(prog("x : A1;", "x := STOP;", amb), "error"))
        self.assertEqual(msgs(prog("x : A1;", "x := A1#STOP; x := A2#STOP;", amb), "error"),
                         ["type mismatch: A2 value assigned to A1"])
        hid = msgs(prog("RUN : BOOL; x : E_State;", "RUN := x = E_State#RUN;"), "warning")
        self.assertTrue(any("variable RUN hides enumeration value E_State#RUN" in m for m in hid), hid)

    def test_initial_values_checked(self):
        e = msgs(prog("a : E_State := 5; b : E_State := 10; c : E_State := FAULT;", ""))
        self.assertTrue(any("5 is not a value of E_State" in m for m in e), e)
        self.assertTrue(any("integer 10 used for E_State" in m for m in e), e)
        self.assertEqual(len(e), 2)

    def test_located_enum_variable(self):
        self.assertEqual(msgs(prog("st AT %MW10 : E_State;", "st := RUN;")), [])

    def test_safety_lint_u11_understands_enum_constants(self):
        src = prog("st : E_State := RUN; lock : BOOL; q : BOOL;",
                   "CASE st OF\n"
                   "  RUN: IF st = E_State#FAULT THEN lock := FALSE; END_IF;\n"
                   "  IDLE, FAULT: IF st = FAULT THEN q := TRUE; END_IF;\n"
                   "ELSE\n  IF st = RUN THEN q := FALSE; END_IF;\nEND_CASE;")
        s = [i for i in check(src) if i.msg.startswith("safety:")]
        self.assertEqual([i.line for i in s], [7, 10])
        self.assertIn("'st = E_State#FAULT' is always FALSE inside CASE st branch E_State#RUN", s[0].msg)
        self.assertIn("never E_State#FAULT", s[0].msg)
        self.assertIn("in the ELSE branch of CASE st (st is never E_State#RUN there", s[1].msg)


class TestScenarioCliWeb(unittest.TestCase):
    def test_scenario_names_pass(self):
        self.assertEqual(run_scenario(DEMO, json.dumps(SCENARIO)), [])

    def test_failures_show_member_names(self):
        bad = {"steps": [{"cycles": 1, "expect": {"seq": "WORK"}},
                         {"set": {"I_Start": True}, "cycles": 1, "observe": {"seq": ["FAULT"]}}]}
        res = run_scenario_detail(DEMO, bad)
        self.assertEqual(res[0]["checks"][0]["actual"], 0)
        self.assertEqual(res[0]["checks"][0]["actual_text"], "IDLE")
        self.assertEqual(res[1]["checks"][0]["actual_text"], ["CLAMP"])
        fails = run_scenario(DEMO, bad)
        self.assertEqual(fails[0]["actual_text"], "IDLE")

    def test_fb_member_expect_by_name(self):
        src = ("TYPE E_Ax : (READY, MOVING, DONE); END_TYPE\n"
               "FUNCTION_BLOCK FB_Ax\nVAR_INPUT go : BOOL; END_VAR\nVAR_OUTPUT state : E_Ax; END_VAR\n"
               "IF go THEN state := MOVING; END_IF;\nEND_FUNCTION_BLOCK\n"
               "PROGRAM M\nVAR_INPUT go : BOOL; END_VAR\nVAR ax : FB_Ax; END_VAR\nax(go := go);\nEND_PROGRAM")
        spec = {"steps": [{"cycles": 1, "expect": {"ax.state": "READY"}},
                          {"set": {"go": True}, "cycles": 1, "expect": {"ax.state": "E_Ax#MOVING"}}]}
        self.assertEqual(run_scenario(src, spec), [])
        bad = run_scenario(src, {"steps": [{"cycles": 1, "expect": {"ax.state": "DONE"}}]})
        self.assertEqual(bad[0]["actual_text"], "READY")

    def test_unknown_name_in_expect_reports_step(self):
        with self.assertRaisesRegex(STError, "RUNNING is not a value of E_Step") as cm:
            run_scenario_detail(DEMO, {"steps": [{"cycles": 1}, {"cycles": 1, "expect": {"seq": "RUNNING"}}]})
        self.assertEqual(cm.exception.step_index, 1)

    def test_cli_set_and_test(self):
        self.assertEqual(parse_value("E_Step#WORK"), "E_Step#WORK")
        with tempfile.TemporaryDirectory() as d:
            st, sc = os.path.join(d, "s.st"), os.path.join(d, "s.json")
            with open(st, "w", encoding="utf-8") as f:
                f.write(DEMO)
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(main(["run", st, "--cycles", "1", "--set", "seq=WORK"]), 0)
            hdr, row = buf.getvalue().strip().splitlines()
            self.assertEqual(row.split(",")[hdr.split(",").index("seq")], "20")
            with open(sc, "w", encoding="utf-8") as f:
                json.dump({"steps": [{"cycles": 1, "expect": {"seq": "WORK"}}]}, f)
            buf = io.StringIO()
            with redirect_stdout(buf):
                main(["test", st, sc])
            self.assertIn("expected 'WORK' got 'IDLE'", buf.getvalue())

    def test_web_meta_force_and_test(self):
        s = State()
        code, j = handle("POST", "/api/sim/start", {"code": DEMO}, s)
        self.assertEqual(code, 200, j)
        m = {x["name"]: x for x in j["meta"]}
        self.assertEqual(m["seq"]["type"], "E_Step")
        self.assertEqual(m["seq"]["enum"], [["IDLE", 0], ["CLAMP", 10], ["WORK", 20], ["UNCLAMP", 30], ["FAULT", 99]])
        self.assertNotIn("enum", m["I_Start"])
        code, r = handle("POST", "/api/sim/step", {"id": j["id"], "set": {"seq": "WORK"}, "cycles": 1}, s)
        self.assertEqual(code, 200, r)
        self.assertEqual(r["rows"][-1][j["columns"].index("seq")], 20)
        code, t = handle("POST", "/api/test", {"code": DEMO, "scenario": json.dumps(SCENARIO)}, s)
        self.assertEqual((code, t["passed"]), (200, True), t)
        code, t = handle("POST", "/api/test", {"code": DEMO, "scenario": json.dumps(
            {"steps": [{"cycles": 1, "expect": {"seq": "WORK"}}]})}, s)
        self.assertEqual(t["failures"][0]["actual_text"], "IDLE")


class TestExportInterim(unittest.TestCase):
    def test_all_formats_export_since_e2b(self):
        # E2a 期間非 st 格式明確拒絕;E2b 起全部可匯出(細節見 tests/test_e2b.py)
        for fmt in ("plcopen", "scl", "l5x", "gxworks", "sysmac"):
            with self.subTest(fmt=fmt):
                self.assertTrue(export(DEMO, fmt))
        self.assertIn("E_Step#WORK", export(DEMO, "st"))

    def test_struct_with_string_length_is_not_mistaken_for_enum(self):
        src = ("TYPE S : STRUCT name : STRING(20); n : INT; END_STRUCT END_TYPE\n"
               "PROGRAM M\nVAR s : S; END_VAR\ns.n := 1;\nEND_PROGRAM")
        self.assertIn("<pou", export(src, "plcopen"))


if __name__ == "__main__":
    unittest.main()
