"""F2h QA3:錯誤訊息直接寫出改法(`docs/test_report_QA2_QA3.md`)。

① 找不到函式(ISS-20261227-03:`INT_TO_INT` 只顯示 unknown function,LLM 連修 2 輪都沒改對)
② 列舉指派給整數:寫出每個編譯器都接受的寫法
③ 輸入位址重疊(QA1 發現:`level AT %ID0 : REAL` 與按鈕 `%IX0.0` 共用位元,情境只顯示「輸出不符」):寫出兩邊的位址與沒用到的位址"""
import glob
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st import rack as R  # noqa: E402
from plc_st.checker import check  # noqa: E402
from plc_st.interpreter import FUNCS, STError, VirtualPLC, unknown_func  # noqa: E402
from plc_st.llm import Provider, generate_checked  # noqa: E402
from plc_st.scenario import failures, run_scenario_full  # noqa: E402

HEAD = """TYPE E_State : (Idle, Run := 5, Done); END_TYPE
FUNCTION_BLOCK FB_A
VAR_INPUT n : INT; END_VAR
VAR_OUTPUT busy : BOOL; END_VAR
busy := n > 0;
END_FUNCTION_BLOCK
FUNCTION ScaleRaw : REAL
VAR_INPUT x : REAL; END_VAR
ScaleRaw := x;
END_FUNCTION
PROGRAM P
VAR_INPUT st : E_State; a, b : INT; r : REAL; x : BOOL; END_VAR
VAR d : DINT; t1 : TON; ts : ARRAY[0..1] OF TON; f : FB_A; w : ARRAY[0..2] OF INT; n : INT; y : REAL; END_VAR
VAR_OUTPUT q : INT; o : BOOL; END_VAR
"""


def msgs(stmt, profile="iec"):
    return [i.msg for i in check(HEAD + stmt + "\nEND_PROGRAM", profile)]


class UnknownFunction(unittest.TestCase):
    def one(self, stmt, *parts):
        m = [x for x in msgs(stmt) if x.startswith("unknown function")]
        self.assertEqual(len(m), 1, (stmt, m))
        for p in parts:
            self.assertIn(p, m[0], stmt)
        return m[0]

    def test_same_type_conversion(self):
        self.assertEqual(self.one("q := INT_TO_INT(a);"),
                         "unknown function INT_TO_INT: a is already INT, so no conversion is needed; write a instead of INT_TO_INT(a)")
        self.one("q := INT_TO_INT(a + b) * 2;", "write (a + b) instead of INT_TO_INT(a + b)")               # 保留括號,代換後運算順序不變
        self.one("y := REAL_TO_REAL(r);", "r is already REAL")
        self.one("o := BOOL_TO_BOOL(x);", "x is already BOOL")
        self.one("q := INT_TO_INT(r);", "write REAL_TO_INT(r)")                                              # 引數其實是別的型別:要轉換,不是直接拿掉

    def test_type_used_as_function(self):
        self.one("d := DINT(a);", "DINT is a type, not a function", "write INT_TO_DINT(a)")
        self.one("q := INT(a);", "a is already INT")

    def test_other_names(self):
        self.one("y := INT_TO_FLOAT(a);", "write INT_TO_REAL(a)")
        self.one("q := REAL_TO_INTEGER(r);", "write REAL_TO_INT(r)")
        self.one("q := ANY_TO_INT(r);", "write REAL_TO_INT(r)")
        self.one("o := TOD_TO_DATE(TOD#01:00:00) = D#2020-01-01;", "there is no conversion from TOD to DATE")
        self.one("q := MODULO(a, 2);", "a MOD b")
        self.one("y := NORM_X(a, 0, 5);", "Siemens instruction", "(x - min) / (max - min)")
        self.one("y := ScaleRow(r);", "did you mean ScaleRaw?")                                              # 使用者自訂函式,保留原本大小寫
        self.assertTrue(self.one("q := FOO(a);").endswith("unknown function FOO"))                           # 沒有把握就不亂建議

    def test_declared_names_called_like_a_function(self):
        self.one("o := t1(IN := x, PT := T#1s);", "t1 is a function block instance (TON)", "t1(...);", "t1.Q")
        self.one("o := ts(1);", "ts[i](...);", "ts[i].Q")
        self.one("o := f(n := 1);", "(FB_A)", "f.busy")
        self.one("o := TON(IN := x, PT := T#1s);", "TON is a function block type", "VAR fb1 : TON; END_VAR")
        self.one("o := FB_A(1);", "FB_A is a function block type", "fb1.busy")
        self.one("q := w(1);", "w is an array", "w[i]")
        self.one("q := a(1);", "a is a variable (INT), not a function")

    def test_every_suggested_function_exists(self):
        """建議的寫法一定要存在,而且照改之後檢查通過。"""
        types = ("SINT", "INT", "DINT", "LINT", "UINT", "WORD", "REAL", "LREAL", "BOOL", "TIME", "LTIME", "TOD", "DATE", "DT", "STRING", "FLOAT", "DOUBLE", "INTEGER")
        seen = 0
        for s in types:
            for d in types:
                for argt in (None, "INT", "REAL", "BOOL", "TIME", "STRING"):
                    if f"{s}_TO_{d}" in FUNCS:
                        continue
                    m = unknown_func(f"{s}_TO_{d}", "v", argt)
                    self.assertNotIn("None", m)
                    for f in re.findall(r"write (\w+)\(v\)", m):
                        seen += 1
                        self.assertIn(f, FUNCS, m)
        self.assertGreater(seen, 50)
        self.assertEqual(msgs("q := (a + b) * 2;\nd := INT_TO_DINT(a);\ny := INT_TO_REAL(a);\nq := REAL_TO_INT(r);"), [])

    def test_virtual_plc_says_the_same(self):
        with self.assertRaises(STError) as c:
            VirtualPLC("PROGRAM P\nVAR a, b : INT; END_VAR\nb := INT_TO_INT(a);\nEND_PROGRAM").scan(1)
        self.assertIn("a value that is already INT needs no conversion", str(c.exception))


class EnumToInteger(unittest.TestCase):
    CASE = "CASE st OF E_State#Idle: {0} := 0; E_State#Run: {0} := 5; E_State#Done: {0} := 6; END_CASE;"

    def test_variable(self):
        m = msgs("q := st;")
        self.assertEqual(len(m), 1)
        self.assertIn("implicit enum-to-integer conversion (CODESYS allows it, strict IEC compilers do not)", m[0])
        self.assertIn("map it with CASE: " + self.CASE.format("q"), m[0])
        self.assertIn(self.CASE.format("w[0]"), msgs("w[0] := st;")[0])
        self.assertIn("to an INT variable n first: " + self.CASE.format("n"), msgs("f(n := st);")[0])

    def test_literal(self):
        self.assertIn("write the number instead: q := 5; (* E_State#Run *)", msgs("q := Run;")[0])
        self.assertIn("write the number instead: 5 (* E_State#Run *)", msgs("f(n := E_State#Run);")[0])

    def test_function_block_output(self):
        """`out => n` 沒有運算式(PR #130 審查意見:原本讓檢查器當掉);訊息要寫出改在呼叫之後讀取。"""
        fb = "TYPE E_S : (Idle, Run := 5); END_TYPE\nFUNCTION_BLOCK FB_S\nVAR_INPUT go : BOOL; END_VAR\nVAR_OUTPUT state : E_S; END_VAR\nIF go THEN state := E_S#Run; ELSE state := E_S#Idle; END_IF;\nEND_FUNCTION_BLOCK\n"
        src = fb + "PROGRAM P\nVAR_INPUT x : BOOL; END_VAR\nVAR f : FB_S; g : ARRAY[0..1] OF FB_S; END_VAR\nVAR_OUTPUT n : INT; END_VAR\n%s\nEND_PROGRAM"
        for call, inst in (("f(go := x, state => n);", "f"), ("g[1](go := x, state => n);", "g[1]")):
            m = [i.msg for i in check(src % call)]
            self.assertEqual(len(m), 1, m)
            self.assertIn("remove `state => n` from the call; after the call, map it with CASE: ", m[0])
            fix = call.replace(", state => n", "") + "\n" + m[0].split("map it with CASE: ")[1]
            self.assertIn(f"CASE {inst}.state OF", fix)
            self.assertEqual(check(src % fix), [])
            for v in (False, True):
                p = VirtualPLC(src % fix)
                p.set_input("x", v)
                p.scan(1)
                self.assertEqual(p.get("n"), 5 if v else 0)

    def test_function_returning_an_enumeration(self):
        src = "TYPE E_S : (Idle, Run := 5); END_TYPE\nFUNCTION F_S : E_S\nVAR_INPUT go : BOOL; END_VAR\nF_S := E_S#Run;\nEND_FUNCTION\nPROGRAM P\nVAR_INPUT x : BOOL; END_VAR\nVAR_OUTPUT n : INT; END_VAR\n%s\nEND_PROGRAM"
        m = check(src % "n := F_S(x);")[0].msg
        self.assertIn("CASE F_S(x) OF E_S#Idle: n := 0;", m)
        self.assertEqual(check(src % m.split("map it with CASE: ")[1]), [])

    def test_conversion_function(self):
        for f in ("E_State_TO_INT", "ENUM_TO_INT", "INT_TO_INT"):
            m = msgs(f"q := {f}(st);")[0]
            self.assertIn("there is no standard conversion for enumerations", m)
            self.assertIn(self.CASE.format("n"), m)

    def test_suggested_code_is_clean_and_equivalent(self):
        """訊息裡的程式碼直接貼上:0 警告,而且結果和隱含轉換相同。"""
        for stmt in ("q := st;", "q := Run;"):
            m = msgs(stmt)[0]
            fix = m.split("map it with CASE: ")[-1].split("write the number instead: ")[-1]
            self.assertEqual(msgs(fix), [], fix)
            for v in (0, 5, 6):
                got = []
                for body in (stmt, fix):
                    p = VirtualPLC(HEAD + body + "\nEND_PROGRAM")
                    p.set_input("st", v)
                    p.scan(1)
                    got.append(p.get("q"))
                self.assertEqual(got[0], got[1])

    def test_long_enumeration_is_shortened(self):
        vals = ", ".join(f"S{i}" for i in range(30))
        m = [i.msg for i in check(f"TYPE E : ({vals}); END_TYPE\nPROGRAM P\nVAR_INPUT s : E; END_VAR\nVAR_OUTPUT q : INT; END_VAR\nq := s;\nEND_PROGRAM")]
        self.assertIn("E#S3: q := 3; … (30 values) END_CASE;", m[0])
        self.assertNotIn("S4", m[0])


def addr(decl, profile="iec", rack=None):
    src = "PROGRAM P\nVAR\n" + decl.replace("; ", ";\n") + "\nEND_VAR\nEND_PROGRAM"
    return [i for i in check(src, profile, rack=rack) if i.msg.startswith("safety:")]


class InputOverlap(unittest.TestCase):
    def test_reported_case(self):
        for order in ("level AT %ID0 : REAL; start AT %IX0.0 : BOOL; stop AT %IX0.1 : BOOL;", "start AT %IX0.0 : BOOL; stop AT %IX0.1 : BOOL; level AT %ID0 : REAL;"):
            for prof, free in (("iec", "%ID1"), ("codesys", "%ID1"), ("siemens-s7-1200", "%ID4")):
                with self.subTest(order=order, prof=prof):
                    i, = addr(order, prof)                                     # 兩個按鈕合併成一則,記在較寬的變數那一行
                    self.assertEqual((i.severity, i.feedback, i.line), ("warning", True, 3 if order.startswith("level") else 5))
                    self.assertIn("input level at %ID0 (REAL, bytes 0-3 in this profile) overlaps start at %IX0.0 and stop at %IX0.1", i.msg)
                    self.assertIn(f"({free} is free in this program)", i.msg)

    def test_suggested_address_is_free(self):
        for prof in ("iec", "siemens-s7-1200"):
            for decl in ("a AT %ID0 : REAL; b AT %IX0.0 : BOOL; c AT %IX9.3 : BOOL;", "a AT %IW0 : INT; b AT %IX1.7 : BOOL; c AT %IW3 : WORD;",
                         "a AT %IX0.0 : BOOL; b AT %IX0.0 : BOOL; c AT %IX0.7 : BOOL;", "a AT %IW2 : INT; b AT %IW2 : INT; c AT %IW8 : ARRAY[0..3] OF INT;"):
                with self.subTest(prof=prof, decl=decl):
                    m, = addr(decl, prof)
                    name = re.search(r"input (\w+) at", m.msg)[1]
                    free = re.search(r"\((%\S+) is (?:free|not used) in this program\)", m.msg)[1]
                    self.assertEqual(addr(re.sub(rf"\b{name} AT %\S+", f"{name} AT {free}", decl), prof), [])

    def test_same_address(self):
        i, = addr("start AT %I0.0 : BOOL; stop AT %I0.0 : BOOL;", "siemens-s7-1200")
        self.assertIn("input stop at %I0.0 has the same address as start at %I0.0", i.msg)
        self.assertIn("(%I0.1 is not used in this program)", i.msg)
        i, = addr("t1 AT %IW4 : INT; t2 AT %IW4 : INT;")
        self.assertIn("same address", i.msg)

    def test_rack_reports_the_same_channel_once(self):
        with open(os.path.join(ROOT, "examples", "rack", "mixer_1215c", "rack.json"), encoding="utf-8") as f:
            rk = R.build(f.read())
        src = "PROGRAM P\nVAR\nstart AT %I0.0 : BOOL;\nstop AT %I0.0 : BOOL;\nEND_VAR\nEND_PROGRAM"
        got = [i.msg for i in check(src, "siemens-s7-1200", rack=rk) if "same channel" in i.msg or "same address" in i.msg]
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].startswith("hw:"))

    def test_memory(self):
        i, = addr("lv AT %MD0 : REAL; run AT %MX0.0 : BOOL;")
        self.assertIn("memory variable lv at %MD0", i.msg)
        self.assertEqual(len(addr("t AT %MD1 : TIME; n AT %MW2 : INT;")), 1)

    def test_partial_overlap_of_inputs(self):
        """S7 以位元組編號:%IW0 與 %IW1 共用一個位元組。"""
        i, = addr("a AT %IW0 : INT; b AT %IW1 : INT;", "siemens-s7-1200")
        self.assertIn("input b at %IW1 (INT, bytes 1-2 in this profile) overlaps a at %IW0", i.msg)
        self.assertEqual(addr("a AT %IW0 : INT; b AT %IW1 : INT;"), [])

    def test_deliberate_aliases_are_not_reported(self):
        for decl in ("w AT %IW0 : WORD; a AT %IX0.0 : BOOL; b AT %IX1.3 : BOOL;", "b AT %IB0 : BYTE; a AT %IX0.0 : BOOL;",
                     "r AT %ID0 : REAL; hi AT %IW0 : WORD; lo AT %IW1 : WORD;", "r AT %ID0 : REAL; raw AT %ID0 : DWORD;",   # 通訊暫存器組成 REAL
                     "n AT %MW0 : INT; blink AT %MX0.5 : BOOL;", "a AT %MX0.0 : BOOL; a2 AT %MX0.0 : BOOL;", "r AT %MD0 : REAL; w AT %MW0 : WORD;",
                     "a AT %IX0.0 : BOOL; b AT %QX0.0 : BOOL; c AT %MX0.0 : BOOL;", "aq AT %QW0 : INT; q AT %QX0.0 : BOOL;"):
            with self.subTest(decl):
                self.assertEqual([i.msg for i in addr(decl)], [])

    def test_no_reports_on_examples(self):
        n = 0
        for f in glob.glob(os.path.join(ROOT, "examples", "**", "*.st"), recursive=True):
            with open(f, encoding="utf-8") as fh:
                src = fh.read()
            for prof in ("iec", "siemens-s7-1200"):
                n += 1
                self.assertEqual([i.msg for i in check(src, prof) if "overlaps" in i.msg or "same address" in i.msg], [], f)
        self.assertGreater(n, 60)


class Scripted(Provider):
    name = "mock"

    def __init__(self, replies):
        super().__init__(model="t")
        self.replies, self.users = list(replies), []

    def complete(self, system, user):
        self.users.append(user)
        return "```st\n" + self.replies.pop(0) + "\n```"


ADDR = """PROGRAM PumpStation
VAR
  start_pb AT %IX0.0 : BOOL;
  stop_ok AT %IX0.1 : BOOL;
  level AT %ID0 : REAL;
  pump AT %QX0.0 : BOOL;
  run_req : BOOL;
END_VAR
IF NOT stop_ok OR level < 20.0 THEN
  run_req := FALSE;
ELSIF start_pb THEN
  run_req := TRUE;
END_IF;
pump := run_req;
END_PROGRAM
"""
SCN = {"steps": [{"set": {"stop_ok": True, "level": 50.0}, "cycles": 1, "expect": {"pump": False}}, {"set": {"start_pb": True}, "cycles": 1, "expect": {"pump": True}},
                 {"set": {"start_pb": False, "level": 10.0}, "cycles": 1, "expect": {"pump": False}}, {"set": {"level": 60.0, "start_pb": True}, "cycles": 1, "expect": {"pump": True}}]}


class RepairLoop(unittest.TestCase):
    """訊息會送進修正 prompt;照著訊息改就通過。"""
    def test_same_type_conversion(self):
        bad = "PROGRAM P\nVAR_INPUT a : INT; END_VAR\nVAR_OUTPUT q : INT; END_VAR\nq := INT_TO_INT(a) + 1;\nEND_PROGRAM"
        p = Scripted([bad, bad.replace("INT_TO_INT(a)", "a")])
        _, issues, rounds = generate_checked(p, "req", max_rounds=2)
        self.assertEqual((rounds, issues), (1, []))
        self.assertIn("write a instead of INT_TO_INT(a)", p.users[1])

    def test_input_overlap(self):
        self.assertTrue(failures(run_scenario_full(ADDR, SCN)["steps"]))        # 邏輯沒錯,只是 level 和按鈕共用位元
        fixed = ADDR.replace("%ID0", "%ID1")
        p = Scripted([ADDR, fixed])
        code, issues, rounds = generate_checked(p, "req", scenario=SCN, max_rounds=3)
        self.assertEqual((rounds, [i for i in issues if i.severity == "error" or i.feedback]), (1, []))
        self.assertEqual(code.strip(), fixed.strip())
        for want in ("level at %ID0", "start_pb at %IX0.0 and stop_ok at %IX0.1", "%ID1 is free in this program", "scenario step"):
            self.assertIn(want, p.users[1])


if __name__ == "__main__":
    unittest.main()
