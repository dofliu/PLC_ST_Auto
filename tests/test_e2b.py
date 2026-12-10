"""E2b(U15):列舉型別的方言提示與全格式匯出。

- PLCopen:原生 `<dataType><enum>`(TC6 XSD)、程式本體不改
- SCL / L5X / GX Works3(沒有使用者列舉型別):基底整數 + 數值字面量(名稱留在註解)、未給初值補預設成員
- Sysmac:列舉表 + 成員名稱
- 降轉前後在虛擬 PLC 上逐週期一致(matiec 交叉驗證見 tests/differential/cases_e2.py)
- 順手修正:一個 TYPE 區塊含多個 STRUCT 時匯出失敗、CASE 標籤裸名稱範圍 `MOVE..DWELL:` 解析失敗"""
import os
import re
import unittest

from plc_st.checker import check
from plc_st.enumlower import enum_defs, enum_notes, lower_enums
from plc_st.export import export, to_plcopen, validate_plcopen
from plc_st.interpreter import VirtualPLC
from plc_st.lexer import STError, scan
from plc_st.parser import parse
from plc_st.scenario import run_scenario

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATION = open(os.path.join(ROOT, "examples", "enum_station.st"), encoding="utf-8").read()
STATION_SC = open(os.path.join(ROOT, "examples", "enum_station.scenario.json"), encoding="utf-8").read()
FORMATS = ("plcopen", "scl", "l5x", "gxworks", "sysmac")

try:
    import lxml  # noqa: F401
    HAVE_LXML = True
except ImportError:
    HAVE_LXML = False

# 涵蓋各種寫法的綜合程式(自行撰寫):具名值 / 負值 / 非 0 第一個成員 / 型別預設值 / DINT 基底、
# STRUCT 欄位、陣列、FUNCTION 回傳與參數、FB 輸入輸出、VAR_TEMP、VAR_GLOBAL / EXTERNAL、CASE 範圍、`E.X`
RICH = """TYPE
  E_Mode : (MAN, AUTO, SERVICE := 5) DINT;
  E_Step : (IDLE := 10, MOVE := 20, DWELL := 30, BACK := 40, ERR := -1);
  S_Axis : STRUCT
    stp : E_Step;
    mode : E_Mode := AUTO;
    cnt : INT;
  END_STRUCT;
  S_Pair : STRUCT a : INT; b : BOOL; END_STRUCT;
END_TYPE
TYPE E_Lamp : (OFF, GREEN, RED) := GREEN; END_TYPE
VAR_GLOBAL
  g_mode : E_Mode := E_Mode.SERVICE;
END_VAR
FUNCTION NextStep : E_Step
VAR_INPUT s : E_Step; END_VAR
CASE s OF
  IDLE: NextStep := MOVE;
  E_Step#MOVE..E_Step#DWELL: NextStep := E_Step.BACK;
ELSE
  NextStep := IDLE;
END_CASE;
END_FUNCTION
FUNCTION_BLOCK FB_Axis
VAR_INPUT go : BOOL; mode : E_Mode; END_VAR
VAR_OUTPUT stp : E_Step; lamp : E_Lamp; END_VAR
VAR_EXTERNAL g_mode : E_Mode; END_VAR
VAR t : INT; hist : ARRAY[0..2] OF E_Step; END_VAR
VAR_TEMP tmp : E_Step; END_VAR
IF tmp <> IDLE THEN t := 100; END_IF;  (* VAR_TEMP: IDLE on every call *)
tmp := stp;
IF go AND mode <> MAN THEN
  stp := NextStep(stp);
  t := t + 1;
END_IF;
IF t > 5 THEN stp := E_Step#ERR; END_IF;
hist[t MOD 3] := stp;
IF stp = ERR THEN lamp := RED; ELSIF g_mode = SERVICE THEN lamp := OFF; END_IF;
END_FUNCTION_BLOCK
PROGRAM Main
VAR CONSTANT N : INT := 3; END_VAR
VAR
  ax : FB_Axis;
  go : BOOL;
  a : S_Axis;
  arr : ARRAY[1..N] OF E_Step;
  lamps : ARRAY[0..1] OF E_Lamp;
  st : E_Step;
  neg : INT;
  d : DINT;
  cmp : BOOL;
  p : S_Pair := (a := 1);
  k : INT;
END_VAR
ax(go := go, mode := a.mode);
st := ax.stp;
arr[1] := st;
neg := 0 - ERR;
d := g_mode;
cmp := st > E_Step#MOVE;
a.stp := NextStep(a.stp);
lamps[0] := ax.lamp;
FOR k := 1 TO N DO
  IF arr[k] = E_Step#IDLE THEN p.a := p.a + 1; END_IF;
END_FOR;
END_PROGRAM
"""

# 可匯出 SCL / L5X 的版本(沒有 VAR_GLOBAL;L5X 另需去掉 FUNCTION)
FB_ONLY = """TYPE E_Step : (IDLE := 10, MOVE := 20, ERR := -1); E_Mode : (MAN, AUTO) DINT; END_TYPE
FUNCTION_BLOCK FB_Axis
VAR_INPUT go : BOOL; mode : E_Mode; END_VAR
VAR_OUTPUT stp : E_Step; END_VAR
VAR hist : ARRAY[0..2] OF E_Step; n : INT; END_VAR
IF go AND mode = AUTO THEN
  CASE stp OF
    IDLE: stp := MOVE;
    MOVE: stp := E_Step#ERR;
  END_CASE;
END_IF;
hist[n] := stp;
END_FUNCTION_BLOCK
PROGRAM Main
VAR ax : FB_Axis; go : BOOL; m : E_Mode := AUTO; st : E_Step; END_VAR
ax(go := go, mode := m);
st := ax.stp;
END_PROGRAM
"""


def run_same(test, sources, cycles=12, inputs=lambda c: {"go": c > 2}, extra=()):
    """多份原文在虛擬 PLC 上逐週期執行,所有變數(含 FB 內部)必須一致。"""
    plcs = [VirtualPLC(s) for s in sources]
    for c in range(cycles):
        for p in plcs:
            for k, v in inputs(c).items():
                p.set_input(k, v)
            p.scan()
        snaps = [p.snapshot() for p in plcs]
        for i, s in enumerate(snaps[1:], 1):
            test.assertEqual(s, snaps[0], f"cycle {c}, source {i}")
        for name in extra:
            test.assertEqual({p.get(name) for p in plcs}.__len__(), 1, f"cycle {c}, {name}")
    return plcs[0]


class TestTypeBlocks(unittest.TestCase):
    def test_several_structs_in_one_type_block_export(self):
        # 既有缺陷:E2a 起一個 TYPE 區塊可含多個定義,但匯出以單一正規式比對,第二個 STRUCT 的
        # END_STRUCT 被當成欄位 → 「無法解析 STRUCT 欄位 'END_STRUCT'」
        src = ("TYPE A : STRUCT x : INT; END_STRUCT; B : STRUCT y : BOOL; z : REAL; END_STRUCT; END_TYPE\n"
               "PROGRAM M\nVAR a : A; b : B; END_VAR\na.x := 1; b.y := TRUE;\nEND_PROGRAM")
        xml = export(src, "plcopen")
        self.assertIn('<dataType name="A"><baseType><struct><variable name="x">', xml)
        self.assertIn('<dataType name="B"><baseType><struct><variable name="y">', xml)
        self.assertIn('TYPE "B"', export(src, "scl"))
        self.assertIn('<DataType Name="B"', export(src, "l5x"))
        self.assertIn("B\tz\tFLOAT (Single Precision)", export(src, "gxworks"))
        self.assertIn("B\tz\tREAL", export(src, "sysmac"))
        if HAVE_LXML:
            self.assertEqual(validate_plcopen(xml), [])

    def test_struct_and_enum_mixed_in_one_block(self):
        src = ("TYPE S : STRUCT st : E; END_STRUCT; E : (A := 3, B := 7); END_TYPE\n"
               "PROGRAM M\nVAR s : S; END_VAR\ns.st := B;\nEND_PROGRAM")
        scl = export(src, "scl")
        self.assertIn('TYPE "S"', scl)
        self.assertIn("st : INT := 3;", scl)  # 欄位補上第一個成員(3,不是 0);UDT 欄位初值取去註解後的文字
        self.assertIn("s.st := 7 (*E#B*);", scl)
        self.assertNotIn(": (A", scl)


class TestLowering(unittest.TestCase):
    def test_scan_matches_tokenize_rules(self):
        toks = scan("x := E_Step#RUN + T#5s; (* E#X *) s := 'E#Y'; y := 16#FF;")
        kinds = [(k, t) for k, t, _, _ in toks]
        self.assertIn(("enumlit", "E_Step#RUN"), kinds)
        self.assertIn(("time", "T#5s"), kinds)
        self.assertIn(("based", "16#FF"), kinds)
        self.assertNotIn(("enumlit", "E#X"), kinds)  # 註解與字串內不算
        self.assertIn(("str", "'E#Y'"), kinds)

    def test_num_mode_rewrites(self):
        out = lower_enums(RICH, "num")
        for want in ("E_Mode", "E_Step", "E_Lamp"):  # 型別名稱只剩註解內
            self.assertEqual(re.findall(rf"(?<![#*(]){want}\b(?!#)", re.sub(r"\(\*.*?\*\)", "", out)), [], want)
        for want in (
            "g_mode : DINT := 5 (*E_Mode#SERVICE*);",            # E.X 寫法、DINT 基底
            "mode : DINT := 1 (*E_Mode#AUTO*);",                 # STRUCT 欄位初值
            "stp : INT := 10 (*E_Step#IDLE*);",                  # 第一個成員非 0 → 補初值
            "FUNCTION NextStep : INT",                           # 回傳型別
            "VAR_INPUT s : INT; END_VAR",                        # FUNCTION 參數不補預設值
            "20 (*E_Step#MOVE*)..30 (*E_Step#DWELL*): NextStep := 40 (*E_Step#BACK*);",
            "VAR_OUTPUT stp : INT := 10 (*E_Step#IDLE*); lamp : INT := 1 (*E_Lamp#GREEN*); END_VAR",  # 型別預設值
            "VAR_EXTERNAL g_mode : DINT; END_VAR",               # EXTERNAL 不補初值
            "hist : ARRAY[0..2] OF INT := [3(10 (*E_Step#IDLE*))];",
            "VAR_TEMP tmp : INT := 10 (*E_Step#IDLE*); END_VAR",
            "arr : ARRAY[1..N] OF INT := [3(10 (*E_Step#IDLE*))];",  # 陣列大小用 VAR CONSTANT 算
            "neg := 0 - (-1) (*E_Step#ERR*);",                   # 二元運算子後的負值加括號
            "IF t > 5 THEN stp := -1 (*E_Step#ERR*); END_IF;",
            "IF stp = (-1) (*E_Step#ERR*) THEN lamp := 2 (*E_Lamp#RED*);",
            "mode : DINT;",                                      # FB_Axis.mode:第一個成員 MAN = 0,不必補
            "p : S_Pair := (a := 1);",
            "(* VAR_TEMP: IDLE on every call *)",                # 原有註解保留
        ):
            self.assertIn(want, out)
        self.assertNotIn("TYPE E_Lamp", out)
        self.assertIn("S_Axis : STRUCT", out)

    def test_lowered_sources_behave_identically(self):
        num = lower_enums(RICH, "num")
        name = lower_enums(RICH, "name", drop_defs=False)
        plc = run_same(self, [RICH, num, name], cycles=14, extra=("ax.stp", "ax.lamp", "ax.t"))
        self.assertEqual(plc.get("st"), -1)   # 跑到 ERR
        self.assertEqual(plc.get("neg"), 1)
        self.assertEqual(plc.get("d"), 5)
        self.assertEqual(plc.get("lamps[1]"), 1)  # 型別預設值 GREEN
        for src in (num, name):
            self.assertEqual([i.msg for i in check(src) if i.severity == "error"], [])

    def test_station_example_lowered_runs_same_scenario_inputs(self):
        steps = [{"I_EStopOk": True, "I_PressUp": True}, {"I_Mode": 2, "I_Start": True}, {"I_InPos": True}] \
            + [{}] * 25 + [{"I_PressUp": False, "I_PressDown": True}, {"I_PressDown": False, "I_PressUp": True}]
        run_same(self, [STATION, lower_enums(STATION, "num"), lower_enums(STATION, "name", drop_defs=False)],
                 cycles=len(steps), inputs=lambda c: steps[c])

    def test_name_mode(self):
        out = lower_enums(RICH, "name")
        self.assertNotIn("E_Mode : (", out)  # 定義移除(另列在 Sysmac 表)
        self.assertNotIn("E_Lamp : (", out)
        for want in ("g_mode : E_Mode := SERVICE;", "MOVE..DWELL: NextStep := BACK;", "stp := ERR;",
                     "lamp : E_Lamp := GREEN;", "hist : ARRAY[0..2] OF E_Step := [3(IDLE)];",
                     "mode : E_Mode := MAN;", "VAR_EXTERNAL g_mode : E_Mode; END_VAR"):
            self.assertIn(want, out)

    def test_not_rewritten(self):
        src = """TYPE E : (RUN := 1, STOP := 2); END_TYPE
TYPE S : STRUCT RUN : BOOL; END_STRUCT; END_TYPE
FUNCTION_BLOCK FB
VAR_INPUT STOP : BOOL; END_VAR
VAR_OUTPUT q : BOOL; END_VAR
q := STOP;
END_FUNCTION_BLOCK
PROGRAM M
VAR s : S; f : FB; x : E; msg : STRING := 'E#RUN STOP'; END_VAR
s.RUN := TRUE;            (* member access, not E#RUN *)
f(STOP := x = STOP);      (* named parameter STOP stays; value STOP is E#STOP *)
// comment E#RUN stays
x := RUN;
END_PROGRAM
"""
        out = lower_enums(src, "num")
        self.assertIn("s.RUN := TRUE;", out)
        self.assertIn("f(STOP := x = 2 (*E#STOP*));", out)
        self.assertIn("q := STOP;", out)            # FB 內 STOP 是自己的輸入變數(遮蔽成員)
        self.assertIn("'E#RUN STOP'", out)
        self.assertIn("// comment E#RUN stays", out)
        self.assertIn("x := 1 (*E#RUN*);", out)
        self.assertIn("RUN : BOOL;", out)           # STRUCT 欄位名稱
        run_same(self, [src, out], cycles=2, inputs=lambda c: {})

    def test_errors(self):
        amb = ("TYPE A1 : (STOP, GO); END_TYPE\nTYPE A2 : (STOP, HALT); END_TYPE\n"
               "PROGRAM M\nVAR a : A1; b : A2; END_VAR\na := A1#STOP; b := A2#STOP;\nEND_PROGRAM")
        self.assertIn("a := 0 (*A1#STOP*); b := 0 (*A2#STOP*);", lower_enums(amb, "num"))  # 限定寫法沒問題
        with self.assertRaisesRegex(STError, "Sysmac Studio references enumerators by bare name"):
            export(amb, "sysmac")                    # 裸名稱無法區分 → 明確拒絕
        hidden = ("TYPE E_Mode : (MAN, AUTO); END_TYPE\nPROGRAM M\nVAR auto : BOOL; m : E_Mode; END_VAR\n"
                  "m := E_Mode#AUTO;\nEND_PROGRAM")
        self.assertIn("m := 1 (*E_Mode#AUTO*);", lower_enums(hidden, "num"))
        with self.assertRaisesRegex(STError, "same name"):
            export(hidden, "sysmac")                 # 變數 auto 會遮蔽裸名稱 AUTO
        with self.assertRaisesRegex(STError, "has no value"):
            lower_enums("TYPE E : (A, B); END_TYPE\nPROGRAM M\nVAR x : E; END_VAR\nx := E#C;\nEND_PROGRAM")
        with self.assertRaises(STError):          # 語法錯誤照常回報(不輸出半成品)
            export("TYPE E : (A, B); END_TYPE\nPROGRAM M\nVAR x : E END_VAR\nEND_PROGRAM", "scl")

    def test_notes(self):
        notes = enum_notes(enum_defs(RICH))
        self.assertEqual(notes[0], "E_Mode (DINT): MAN=0, AUTO=1, SERVICE=5")
        self.assertEqual(notes[2], "E_Lamp (INT): OFF=0, GREEN=1, RED=2; default GREEN")


class TestFormats(unittest.TestCase):
    def test_plcopen_enum_datatypes(self):
        xml = to_plcopen(RICH)
        self.assertIn('<dataType name="E_Step"><baseType><enum><values><value name="IDLE" value="10"/>'
                      '<value name="MOVE" value="20"/>', xml)
        self.assertIn('<value name="ERR" value="-1"/></values><baseType><INT/></baseType></enum></baseType></dataType>',
                      xml)
        self.assertIn('<baseType><DINT/></baseType>', xml)
        self.assertIn('<dataType name="E_Lamp"><baseType><enum>', xml)
        self.assertIn('</enum></baseType><initialValue><simpleValue value="GREEN"/></initialValue></dataType>', xml)
        self.assertIn('<variable name="stp"><type><derived name="E_Step"/></type></variable>', xml)
        self.assertIn("E_Step#MOVE..E_Step#DWELL", xml)  # 本體原樣
        self.assertIn('<variable name="g_mode"><type><derived name="E_Mode"/></type><initialValue>'
                      '<simpleValue value="E_Mode.SERVICE"/>', xml)
        if HAVE_LXML:
            self.assertEqual(validate_plcopen(xml), [])
            self.assertEqual(validate_plcopen(to_plcopen(STATION)), [])

    def test_scl(self):
        scl = export(FB_ONLY, "scl")
        self.assertTrue(scl.startswith("// Enumerations converted for TIA Portal SCL"))
        self.assertIn("//   E_Step (INT): IDLE=10, MOVE=20, ERR=-1", scl)
        self.assertIn("//   E_Mode (DINT): MAN=0, AUTO=1", scl)
        self.assertIn('FUNCTION_BLOCK "FB_Axis"', scl)
        self.assertIn("stp : INT := 10 (*E_Step#IDLE*);", scl)
        self.assertIn("10 (*E_Step#IDLE*): stp := 20 (*E_Step#MOVE*);", scl)
        self.assertIn("m : DINT := 1 (*E_Mode#AUTO*);", scl)
        self.assertNotRegex(scl, r"(?m)^TYPE ")
        func = export("TYPE E : (A := 4, B := 8); END_TYPE\nFUNCTION F : E\nVAR_INPUT x : BOOL; END_VAR\n"
                      "VAR_TEMP t : E; END_VAR\nIF x THEN F := B; ELSE F := t; END_IF;\nEND_FUNCTION\n"
                      "PROGRAM M\nVAR v : E; END_VAR\nv := F(TRUE);\nEND_PROGRAM", "scl")
        self.assertIn('FUNCTION "F" : INT', func)
        self.assertIn("t := 4;", func)  # FC 的暫存變數初值移到本體開頭(TIA 不清零)
        self.assertNotIn("t : INT :=", func)

    def test_l5x(self):
        src = FB_ONLY.replace("E_Mode : (MAN, AUTO) DINT;", "E_Mode : (MAN, AUTO) USINT;")
        l5x = export(src, "l5x")
        self.assertIn("<![CDATA[//   E_Step (INT): IDLE=10, MOVE=20, ERR=-1]]>", l5x)
        self.assertIn("<![CDATA[//   E_Mode (DINT): MAN=0, AUTO=1]]>", l5x)  # 無號基底 → Logix DINT
        self.assertIn('<Tag Name="m" TagType="Base" DataType="DINT"', l5x)
        self.assertIn('<DataValue DataType="DINT" Radix="Decimal" Value="1"/>', l5x)
        self.assertIn('<Parameter Name="stp" TagType="Base" DataType="INT" Usage="Output"', l5x)
        self.assertIn('<DefaultData Format="Decorated"><DataValue DataType="INT" Radix="Decimal" Value="10"/>', l5x)
        self.assertIn('<LocalTag Name="hist" DataType="INT" Dimensions="3"', l5x)  # AOI 區域陣列 + 初值
        self.assertIn('<Element Index="[2]" Value="10"/>', l5x)
        self.assertIn("10 (*E_Step#IDLE*): stp := 20 (*E_Step#MOVE*);", l5x)
        with self.assertRaisesRegex(STError, "beyond Logix LINT"):
            export("TYPE E : (A, B := 16#FFFFFFFFFFFFFFFF) ULINT; END_TYPE\nPROGRAM M\nVAR x : E; END_VAR\n"
                   "x := B;\nEND_PROGRAM", "l5x")

    def test_gxworks_and_sysmac(self):
        gx = export(STATION, "gxworks")
        self.assertIn("(*   E_Seq (INT): IDLE=0, INDEX=10, SETTLE=20, PRESS=30, LIFT=40, ALARM=90 *)", gx)
        self.assertIn("VAR_GLOBAL\tI_Mode\tWord [Signed]\t1", gx)  # 第一個成員 MANUAL = 1
        self.assertIn("VAR\tseq\tWord [Signed]\t", gx)
        self.assertIn("seq := 90 (*E_Seq#ALARM*);", gx)
        self.assertNotIn("(* (*", gx)  # 檔頭不可巢狀註解
        sm = export(STATION, "sysmac")
        self.assertIn("Enumeration\tEnumerator\tValue\nE_Mode\tMANUAL\t1\nE_Mode\tAUTO\t2\nE_Seq\tIDLE\t0", sm)
        self.assertIn("I_Mode\tE_Mode\tMANUAL\tInput", sm)
        self.assertIn("seq\tE_Seq\tIDLE\tInternal", sm)
        self.assertIn("IF I_Mode = AUTO AND I_Start AND I_PressUp THEN", sm)
        self.assertNotIn("#", sm.split("ST Program Body")[1].replace("T#", ""))
        st_struct = ("TYPE E : (A := 2, B := 5); S : STRUCT e : E; END_STRUCT; END_TYPE\n"
                     "PROGRAM M\nVAR s : S; END_VAR\ns.e := E#B;\nEND_PROGRAM")
        self.assertIn("S\te\tWord [Signed]\t2", export(st_struct, "gxworks"))
        self.assertIn("S\te\tE\tA", export(st_struct, "sysmac"))

    def test_station_example_all_formats(self):
        self.assertEqual(run_scenario(STATION, STATION_SC), [])
        for fmt in FORMATS:
            with self.subTest(fmt=fmt):
                self.assertTrue(export(STATION, fmt))
        self.assertEqual([i.msg for i in check(STATION)], [])


class TestDialect(unittest.TestCase):
    @staticmethod
    def d(src, prof):
        return [(i.line, i.msg) for i in check(src, prof) if i.msg.startswith("dialect:")]

    def test_enum_hints_per_family(self):
        for prof, word in (("siemens-s7-1200", "TIA Portal"), ("siemens-s7-1500", "TIA Portal"),
                           ("rockwell", "Logix"), ("mitsubishi", "GX Works3")):
            got = [m for ln, m in self.d(STATION, prof) if "enumeration" in m]
            self.assertEqual(len(got), 2, prof)
            self.assertIn(f"enumeration E_Seq: {word}", got[1])
            self.assertIn("integer literal", got[1])
        for prof in ("iec", "codesys", "omron"):
            self.assertEqual([m for ln, m in self.d(STATION, prof) if "enumeration" in m], [], prof)

    def test_omron_duplicate_member(self):
        src = ("TYPE A1 : (STOP, GO); END_TYPE\nTYPE A2 : (STOP, HALT); END_TYPE\n"
               "PROGRAM M\nVAR a : A1; END_VAR\na := A1#GO;\nEND_PROGRAM")
        got = self.d(src, "omron")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0][0], 2)
        self.assertIn("STOP exists in both A1 and A2", got[0][1])

    def test_rockwell_init_rules(self):
        # E2a 時列舉初值被誤報「不會匯出到 L5X」;E2b 起列舉匯出為整數字面量,不再提示
        src = ("TYPE E : (A := 1, B := 2); S : STRUCT e : E;\nf : INT := 3;\ng : E := B; END_STRUCT; END_TYPE\n"
               "PROGRAM M\nVAR x : E := B; y : ARRAY[0..1] OF E := [A, B]; s : S; END_VAR\nx := A;\nEND_PROGRAM")
        msgs = self.d(src, "rockwell")
        self.assertFalse([m for _, m in msgs if "is not exported to L5X: Logix STRING" in m], msgs)
        self.assertEqual(sum("STRUCT member initial value is not exported" in m for _, m in msgs), 2)  # f、g
        self.assertTrue([m for _, m in msgs if "STRUCT member of enumeration type E starts at A (1)" in m])


class TestParserFix(unittest.TestCase):
    def test_bare_range_case_label(self):
        # 既有缺陷:CASE 標籤裸名稱範圍 `MOVE..DWELL:` 被當成敘述(expected := or ( after MOVE)
        src = ("TYPE E : (A, B, C, D); END_TYPE\nPROGRAM M\nVAR x : E; n : INT; END_VAR\n"
               "CASE x OF\n  A: n := 1;\n  B..C: n := 2;\nELSE n := 3;\nEND_CASE;\nx := C;\nEND_PROGRAM")
        p = VirtualPLC(src)
        p.scan(2)
        self.assertEqual(p.get("n"), 2)
        self.assertEqual(len(parse(src)["body"][0][2]), 2)


if __name__ == "__main__":
    unittest.main()
