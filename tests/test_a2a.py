"""A2a:依型別寬度的位移/旋轉/NOT、常用缺漏標準函式、STRING(n)、BCD、TO_xxx(每個函式至少一個邊界值)。"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from plc_st.checker import check  # noqa: E402
from plc_st.dialect import dialect_issues  # noqa: E402
from plc_st.export import export, to_plcopen, validate_plcopen  # noqa: E402
from plc_st.interpreter import VirtualPLC  # noqa: E402
from plc_st.lexer import STError  # noqa: E402

try:
    import lxml  # noqa: F401
    HAVE_LXML = True
except ImportError:
    HAVE_LXML = False


def prog(decl, body):
    return f"PROGRAM P\nVAR\n{decl}\nEND_VAR\n{body}\nEND_PROGRAM\n"


def run(decl, body, profile="iec"):
    p = VirtualPLC(prog(decl, body), profile=profile)
    p.scan()
    return p.vars


def errors(decl, body):
    return [i.msg for i in check(prog(decl, body)) if i.severity == "error"]


class TestWidthBitOps(unittest.TestCase):
    def test_rol_ror_each_width(self):
        v = run("b:BYTE:=16#81; w:WORD:=16#8001; d:DWORD:=16#80000001; l:LWORD:=16#8000000000000001;"
                "b2,b3:BYTE; w2:WORD; d2,d3:DWORD; l2:LWORD;",
                "b2 := ROL(b, 1); b3 := ROR(b, 1); w2 := ROL(w, 1); d2 := ROL(d, 1); d3 := ROR(d, 1); l2 := ROL(l, 1);")
        self.assertEqual((v["b2"], v["b3"], v["w2"], v["d2"], v["d3"], v["l2"]), (3, 0xC0, 3, 3, 0xC0000000, 3))

    def test_rotate_count_mod_width_and_zero(self):
        v = run("b:BYTE:=16#81; x,y,z:BYTE;", "x := ROL(b, 9); y := ROR(b, 8); z := ROL(b, 0);")
        self.assertEqual((v["x"], v["y"], v["z"]), (3, 0x81, 0x81))

    def test_negative_count_is_error(self):
        with self.assertRaisesRegex(STError, "must not be negative"):
            run("b:BYTE; n:INT:=-1;", "b := SHL(b, n);")

    def test_shl_intermediate_truncated(self):
        v = run("b:BYTE:=16#80; w:WORD:=16#8000; x,y,z:BOOL;",
                "x := SHL(b, 1) = 0; y := SHL(w, 1) = 0; z := SHL(w, 16) = 0;")
        self.assertEqual((v["x"], v["y"], v["z"]), (True, True, True))

    def test_signed_shift(self):
        v = run("i:INT:=16#4000; j:INT:=-8; a,b:INT;", "a := SHL(i, 1); b := SHR(j, 1);")
        self.assertEqual((v["a"], v["b"]), (-32768, -4))

    def test_not_intermediate_unsigned(self):
        v = run("b:BYTE:=16#0F; d:DWORD:=0; i:INT:=0; x,y:BOOL; k:INT;",
                "x := (NOT b) = 16#F0; y := (NOT d) = 16#FFFFFFFF; k := NOT i;")
        self.assertEqual((v["x"], v["y"], v["k"]), (True, True, -1))

    def test_width_from_array_struct_and_conversion(self):
        src = ("TYPE S : STRUCT f : BYTE; END_STRUCT END_TYPE\n"
               + prog("a:ARRAY[0..1] OF BYTE := [16#81, 0]; s:S; r1,r2,r3:BYTE;",
                      "s.f := 16#81; r1 := ROL(a[0], 1); r2 := ROL(s.f, 1); r3 := ROL(INT_TO_BYTE(129), 1);"))
        p = VirtualPLC(src)
        p.scan()
        self.assertEqual((p.vars["r1"], p.vars["r2"], p.vars["r3"]), (3, 3, 3))

    def test_untyped_literal_keeps_16bit_default(self):
        self.assertEqual(run("w:WORD;", "w := ROL(16#8001, 1);")["w"], 3)

    def test_lword_type_and_profile(self):
        self.assertEqual(run("l:LWORD := 16#FFFFFFFFFFFFFFFF; x:BOOL;", "x := (NOT l) = 0;")["x"], True)
        with self.assertRaisesRegex(STError, "not supported on profile"):
            run("l:LWORD;", "", profile="siemens-s7-1200")


class TestFunctions(unittest.TestCase):
    def test_selection_and_arith_forms(self):
        v = run("a,b,c,d,e,f,g:DINT; r,t:REAL; x,y,z,q:BOOL;",
                "a := MUX(2, 10, 20, 30); b := MOVE(7); c := ADD(1, 2, 3, 4); d := MUL(2, 3, 4); e := SUB(1, 5);"
                "f := DIV(-7, 2); g := MOD(-7, 3); r := EXPT(2.0, 10); t := ATAN2(1.0, -1.0);"
                "x := GT(3, 2, 1); y := GT(3, 3, 1); z := NE(1, 2); q := AND(TRUE, TRUE, FALSE) OR XOR(TRUE, FALSE);")
        self.assertEqual([v[k] for k in "abcdefg"], [30, 7, 10, 24, -4, -3, -1])
        self.assertAlmostEqual(v["r"], 1024.0)
        self.assertAlmostEqual(v["t"], math.atan2(1, -1), places=5)
        self.assertEqual((v["x"], v["y"], v["z"], v["q"]), (True, False, True, True))

    def test_word_and_function_form(self):
        self.assertEqual(run("w:WORD;", "w := OR(16#F000, 16#000F, 16#0F00);")["w"], 0xFF0F)

    def test_mux_out_of_range(self):
        with self.assertRaisesRegex(STError, "MUX selector K=3 out of range 0..2"):
            run("i:INT;", "i := MUX(3, 1, 2, 3);")

    def test_div_by_zero_function_form(self):
        with self.assertRaisesRegex(STError, "division by zero"):
            run("i:INT; z:INT;", "i := DIV(1, z);")

    def test_wrong_arg_count(self):
        with self.assertRaisesRegex(STError, "wrong number"):
            run("s:STRING;", "s := MID('ABC', 1);")
        with self.assertRaisesRegex(STError, "SHL needs 2 arguments"):
            run("w:WORD;", "w := SHL(w);")

    def test_strings(self):
        v = run("a,b,c,d,e,f,g:STRING; i,j,k:INT;",
                "a := CONCAT('A', 'B', 'C', 'D', 'E'); b := MID('ABCDE', 2, 4); c := INSERT('ABC', 'X', 0);"
                "d := INSERT('ABC', 'X', 3); e := DELETE('ABCDE', 10, 4); f := REPLACE('ABCDE', 'Z', 1, 5);"
                "g := MID('ABCDE', 9, 3); i := FIND('ABCABC', 'CA'); j := FIND('ABC', 'Z'); k := FIND('ABC', '');")
        self.assertEqual([v[x] for x in "abcdefg"], ["ABCDE", "DE", "XABC", "ABCX", "ABC", "ABCDZ", "CDE"])
        self.assertEqual((v["i"], v["j"], v["k"]), (3, 0, 0))

    def test_string_position_out_of_range(self):
        for body in ("s := MID('ABC', 1, 4);", "s := MID('ABC', 1, 0);", "s := INSERT('ABC', 'X', 4);",
                     "s := DELETE('ABC', 1, 0);", "s := REPLACE('ABC', 'X', 1, 5);"):
            with self.assertRaisesRegex(STError, "out of range", msg=body):
                run("s:STRING;", body)

    def test_string_conversions(self):
        v = run("s,t,u:STRING; i,h:INT; r:REAL; b:BOOL;",
                "s := BOOL_TO_STRING(FALSE); t := TO_STRING(TRUE); u := CONCAT('x=', TRUE);"
                "i := STRING_TO_INT(' -42 '); h := STRING_TO_INT('16#FF'); r := STRING_TO_REAL('2.5E1');"
                "b := STRING_TO_BOOL('true');")
        self.assertEqual((v["s"], v["t"], v["u"], v["i"], v["h"], v["r"], v["b"]),
                         ("FALSE", "TRUE", "x=TRUE", -42, 255, 25.0, True))
        with self.assertRaisesRegex(STError, "cannot convert string 'AB'"):
            run("i:INT;", "i := STRING_TO_INT('AB');")

    def test_bcd(self):
        v = run("w:WORD; i,j:INT; b:BYTE;",
                "w := INT_TO_BCD(9999); i := BCD_TO_INT(16#0105); j := WORD_BCD_TO_INT(16#42); b := INT_TO_BCD_BYTE(99);")
        self.assertEqual((v["w"], v["i"], v["j"], v["b"]), (0x9999, 105, 42, 0x99))
        with self.assertRaisesRegex(STError, "invalid BCD"):
            run("i:INT;", "i := BCD_TO_INT(16#1A);")
        with self.assertRaisesRegex(STError, "non-negative"):
            run("w:WORD;", "w := INT_TO_BCD(-1);")

    def test_trunc_and_generic_to(self):
        v = run("a:INT; b:SINT; c:INT; d:UINT; e:REAL; f:DINT;",
                "a := TRUNC_INT(-2.7); b := TRUNC_SINT(200.5); c := TO_INT(3.5); d := TO_UINT(-1);"
                "e := TO_REAL(7); f := REAL_TRUNC_DINT(9.99);")
        self.assertEqual([v[k] for k in "abcdef"], [-2, -56, 4, 65535, 7.0, 9])

    def test_time_functions(self):
        v = run("a,b,c,d:TIME;", "a := ADD_TIME(T#1s, T#1ms); b := SUB_TIME(T#1s, T#2s); "
                "c := MUL_TIME(T#1s, 1.5); d := DIV_TIME(T#1s, 3);")
        self.assertEqual((v["a"], v["b"], v["c"], v["d"]), (1001, -1000, 1500, 333))


class TestStringLength(unittest.TestCase):
    def test_truncate_on_assign_and_init(self):
        v = run("s:STRING(3) := 'ABCDE'; t:STRING[4]; a:ARRAY[0..1] OF STRING(2) := ['XYZ'];",
                "t := CONCAT('1234', '56'); a[1] := 'PQR';")
        self.assertEqual((v["s"], v["t"], v["a"]), ("ABC", "1234", ["XY", "PQ"]))

    def test_function_and_struct_field_declarations(self):
        src = ("TYPE S : STRUCT name : STRING(8); END_STRUCT END_TYPE\n"
               "FUNCTION F : STRING(10)\nVAR_INPUT x : STRING(5); END_VAR\nF := CONCAT(x, '!');\nEND_FUNCTION\n"
               + prog("r:STRING; s:S;", "r := F('abc'); s.name := 'n';"))
        p = VirtualPLC(src)
        p.scan()
        self.assertEqual(p.vars["r"], "abc!")
        self.assertEqual([i.msg for i in check(src) if i.severity == "error"], [])

    def test_bad_length(self):
        for decl in ("s:STRING(0);", "s:STRING(n);"):
            with self.assertRaisesRegex(STError, "STRING length"):
                run(decl, "")

    def test_checker_warns_on_long_literal(self):
        issues = check(prog("s:STRING(3);", "s := 'ABCDE';"))
        self.assertTrue(any("longer than s : STRING(3)" in i.msg and i.severity == "warning" for i in issues))


class TestCheckerAndDialect(unittest.TestCase):
    def test_no_false_errors(self):
        self.assertEqual(errors("i:INT; w:WORD; s:STRING; b:BOOL; r:REAL;",
                                "i := FIND(s, 'x') + LEN(s); w := ROL(w, 3) AND NOT w; s := MID(s, 1, 1);"
                                "b := GT(i, 0) AND EQ(w, 0); r := EXPT(2.0, 3); i := MUX(1, 2, 3); i := MOD(i, 2);"
                                "i := TO_INT(r); w := INT_TO_BCD(i); s := CONCAT(s, s, s);"), [])

    def test_string_function_to_int_is_type_error(self):
        self.assertTrue(any("type mismatch: STRING assigned to INT" in m
                            for m in errors("i:INT;", "i := MID('ABC', 1, 1);")))

    def test_shadowing_new_standard_names(self):
        msgs = [m for _, m in dialect_issues(prog("mux:INT; find:INT;", ""), "codesys")]
        self.assertEqual(sum("shadows a standard function" in m for m in msgs), 2)


class TestExportStringLength(unittest.TestCase):
    SRC = prog("s : STRING(20) := 'HI'; w : WORD;", "s := CONCAT(s, '!'); w := ROL(w, 1);")

    def test_vendor_spellings(self):
        self.assertIn("s : String[20] := 'HI';", export(self.SRC, "scl"))
        self.assertIn("\ts\tString(20)\t", export(self.SRC, "gxworks"))
        self.assertIn("s\tSTRING[20]\t", export(self.SRC, "sysmac"))
        self.assertIn('DataType="STRING"', export(self.SRC, "l5x"))
        self.assertIn('<string length="20"/>', to_plcopen(self.SRC))

    @unittest.skipUnless(HAVE_LXML, "lxml not installed")
    def test_plcopen_xsd(self):
        self.assertEqual(validate_plcopen(to_plcopen(self.SRC)), [])


class TestExample(unittest.TestCase):
    SRC = open(os.path.join(os.path.dirname(__file__), "..", "examples", "stdlib_a2a.st"), encoding="utf-8").read()

    def test_runs_and_wraps_8_bits(self):
        p = VirtualPLC(self.SRC)
        p.vars["run"] = True
        seen = []
        for _ in range(48):
            p.scan()
            if not seen or seen[-1] != p.vars["lamps"]:
                seen.append(p.vars["lamps"])
        self.assertEqual(seen[:10], [1, 2, 4, 8, 16, 32, 64, 128, 1, 2])  # 16#80 旋轉回 16#01(舊版寫死 16 位元會變 256→0)
        self.assertEqual((p.vars["seg"], p.vars["speed"], p.vars["lot"]), (0x246, 900, "26112900"))
        self.assertEqual(p.vars["label"], "LOT 26112900 / 900")

    def test_check_and_exports(self):
        self.assertEqual([i.msg for i in check(self.SRC) if i.severity == "error"], [])
        for fmt in ("plcopen", "scl", "l5x", "gxworks", "sysmac", "st"):
            self.assertTrue(export(self.SRC, fmt), fmt)
        if HAVE_LXML:
            self.assertEqual(validate_plcopen(to_plcopen(self.SRC)), [])


if __name__ == "__main__":
    unittest.main()
