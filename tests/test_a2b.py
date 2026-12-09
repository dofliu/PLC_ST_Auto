"""A2b:TIME/LTIME/TOD/DATE/DT 常數、型別與運算函式、型別化計數器、LTON、WSTRING/CHAR(每項至少一個邊界值)。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from plc_st.checker import check  # noqa: E402
from plc_st.dialect import dialect_issues  # noqa: E402
from plc_st.export import export, to_plcopen, validate_plcopen  # noqa: E402
from plc_st.interpreter import VirtualPLC, fmt_time  # noqa: E402
from plc_st.lexer import STError  # noqa: E402

try:
    import lxml  # noqa: F401
    HAVE_LXML = True
except ImportError:
    HAVE_LXML = False

DAY = 86400000


def prog(decl, body):
    return f"PROGRAM P\nVAR\n{decl}\nEND_VAR\n{body}\nEND_PROGRAM\n"


def run(decl, body, scans=1, profile="iec"):
    p = VirtualPLC(prog(decl, body), profile=profile)
    for _ in range(scans):
        p.scan()
    return p.vars


def issues(decl, body, profile="iec", sev="error"):
    return [i.msg for i in check(prog(decl, body), profile) if i.severity == sev]


class TestLiterals(unittest.TestCase):
    def test_all_prefixes_and_aliases(self):
        v = run("a:TOD; b:TIME_OF_DAY; c:DATE; d:DT; e:DATE_AND_TIME; f:LTIME; g:TIME; h:LTIME;",
                "a := TOD#12:00:00; b := time_of_day#23:59:59.999; c := DATE#1970-01-02; "
                "d := DT#1970-01-01-00:00:01; e := date_and_time#1970-01-02-00:00:00.5; "
                "f := LT#1s; g := T#1h_30m; h := LTIME#1500us;")
        self.assertEqual((v["a"], v["b"], v["c"], v["d"], v["e"], v["f"], v["g"]),
                         (43200000, DAY - 1, DAY, 1000, DAY + 500, 1000, 5400000))
        self.assertEqual(v["h"], 2)  # LTIME 模擬解析度 1 ms(1.5 ms 四捨五入)

    def test_leap_day_and_modern_date(self):
        v = run("d:DATE; x:TIME;", "d := D#2024-02-29; x := SUB_DATE_DATE(D#2024-03-01, D#2024-02-28);")
        self.assertEqual(v["x"], 2 * DAY)
        self.assertEqual(fmt_time("DATE", v["d"]), "D#2024-02-29")

    def test_invalid_literals_rejected(self):
        for bad in ("TOD#24:00:00", "TOD#12:60:00", "D#2023-02-29", "DT#2026-13-01-00:00:00"):
            with self.assertRaises(STError, msg=bad):
                VirtualPLC(prog("x:DT;", f"x := {bad};"))


class TestExternalValues(unittest.TestCase):
    def test_negative_multi_part_time(self):
        v = run("a,b:TIME;", "a := T#-22h30m; b := T#-1s500ms;")
        self.assertEqual((v["a"], v["b"]), (-81000000, -1500))

    def test_force_with_literal_text(self):
        p = VirtualPLC(prog("t:TOD; d:DATE; x:TIME;", ""))
        p.set_input("t", "TOD#08:00:00")
        p.set_input("d", "D#1970-01-03")
        p.set_input("x", "T#2s")
        self.assertEqual((p.get("t"), p.get("d"), p.get("x")), (28800000, 2 * DAY, 2000))
        p.set_input("x", "1500")  # 純數字視為毫秒
        self.assertEqual(p.get("x"), 1500)
        with self.assertRaises(STError):
            p.set_input("t", "D#2026-01-01 junk")

    def test_cli_parse_value_passes_literals(self):
        from plc_st.cli import parse_value
        self.assertEqual(parse_value("TOD#08:00:00"), "TOD#08:00:00")
        # E2a:識別字(列舉名稱 RUN / E_State.RUN)交給虛擬 PLC 依變數型別解析;非列舉變數由 set_input 報錯
        self.assertEqual(parse_value("abc"), "abc")
        with self.assertRaises(ValueError):
            parse_value("1 2")

    def test_scenario_example(self):
        from plc_st.scenario import run_scenario
        root = os.path.join(os.path.dirname(__file__), "..", "examples")
        with open(os.path.join(root, "datetime_demo.st"), encoding="utf-8") as f:
            src = f.read()
        with open(os.path.join(root, "datetime_demo.scenario.json"), encoding="utf-8") as f:
            spec = f.read()
        self.assertEqual(run_scenario(src, spec), [])
        bad = spec.replace('"now_tod": "TOD#09:30:00"', '"now_tod": "TOD#09:31:00"')
        self.assertEqual([f["var"] for f in run_scenario(src, bad)], ["now_tod"])


class TestArithmetic(unittest.TestCase):
    def test_tod_wraps_past_midnight(self):
        v = run("t:TOD := TOD#23:00:00; u:TOD := TOD#00:30:00; w:TOD;",
                "t := ADD_TOD_TIME(t, T#2h); u := SUB_TOD_TIME(u, T#1h); w := TOD#22:00:00 + T#3h;")
        self.assertEqual((v["t"], v["u"], v["w"]), (3600000, DAY - 1800000, 3600000))

    def test_differences_can_be_negative(self):
        v = run("a,b,c:TIME;", "a := SUB_TOD_TOD(TOD#01:00:00, TOD#02:00:00); "
                               "b := SUB_DT_DT(DT#2026-01-01-00:00:00, DT#2026-01-02-00:00:00); "
                               "c := TOD#10:00:00 - TOD#09:59:59.5;")
        self.assertEqual((v["a"], v["b"], v["c"]), (-3600000, -DAY, 500))

    def test_dt_functions(self):
        v = run("d:DT; e:DT; t:TOD; dd:DATE; t2:TOD; d2:DATE;",
                "d := ADD_DT_TIME(DT#2026-11-30-23:59:59, T#1s); e := SUB_DT_TIME(d, T#1d); "
                "t := DT_TO_TOD(d); dd := DT_TO_DATE(DT#2026-11-30-12:34:56); "
                "t2 := DATE_AND_TIME_TO_TIME_OF_DAY(DT#2026-11-30-12:34:56); "
                "d2 := DATE_AND_TIME_TO_DATE(DT#2026-11-30-12:34:56);")
        self.assertEqual(fmt_time("DT", v["d"]), "DT#2026-12-01-00:00:00")
        self.assertEqual(fmt_time("DT", v["e"]), "DT#2026-11-30-00:00:00")
        self.assertEqual((v["t"], v["t2"]), (0, 45296000))
        self.assertEqual(fmt_time("DATE", v["dd"]), "D#2026-11-30")
        self.assertEqual(v["d2"], v["dd"])

    def test_concat_date_tod(self):
        v = run("d:DT;", "d := CONCAT_DATE_TOD(D#2026-11-30, TOD#08:15:00);")
        self.assertEqual(fmt_time("DT", v["d"]), "DT#2026-11-30-08:15:00")

    def test_date_assignment_keeps_whole_days(self):
        v = run("d:DATE;", "d := DT_TO_DATE(DT#2026-11-30-23:59:59.999);")
        self.assertEqual(v["d"] % DAY, 0)

    def test_ltime_ops_and_conversions(self):
        v = run("l:LTIME; t:TIME; i:DINT; u:TIME;",
                "l := ADD_LTIME(LTIME#1s, LTIME#250ms); t := LTIME_TO_TIME(l); i := TOD_TO_DINT(TOD#00:00:01); "
                "u := DINT_TO_TIME(-5); l := TIME_TO_LTIME(T#2s) + l;")
        self.assertEqual((v["l"], v["t"], v["i"], v["u"]), (3250, 1250, 1000, -5))

    def test_comparison(self):
        v = run("a,b,c:BOOL;", "a := TOD#08:00:00 < TOD#08:00:00.001; b := D#2026-01-01 > D#2025-12-31; "
                               "c := DT#2026-01-01-00:00:00 = CONCAT_DATE_TOD(D#2026-01-01, TOD#00:00:00);")
        self.assertEqual((v["a"], v["b"], v["c"]), (True, True, True))


class TestToString(unittest.TestCase):
    def test_typed_to_string(self):
        v = run("a,b,c,d,e,f,g:STRING;",
                "a := TIME_TO_STRING(T#1h2m3s4ms); b := TIME_TO_STRING(T#0s); c := TIME_TO_STRING(T#-1500ms); "
                "d := TOD_TO_STRING(TOD#07:05:09.050); e := DATE_TO_STRING(D#2026-11-30); "
                "f := DT_TO_STRING(DT#2026-11-30-08:00:00); g := LTIME_TO_STRING(LTIME#1d);")
        self.assertEqual([v[k] for k in "abcdefg"],
                         ["T#1h2m3s4ms", "T#0ms", "T#-1s500ms", "TOD#07:05:09.050", "D#2026-11-30",
                          "DT#2026-11-30-08:00:00", "LTIME#1d"])

    def test_generic_to_string_uses_argument_type(self):
        v = run("t:TOD := TOD#12:00:00; x:TIME := T#90s; a,b,c:STRING;",
                "a := TO_STRING(t); b := TO_STRING(x); c := TO_STRING(TOD#00:00:00);")
        self.assertEqual((v["a"], v["b"], v["c"]), ("TOD#12:00:00", "T#1m30s", "TOD#00:00:00"))


class TestTypedFBs(unittest.TestCase):
    def test_ctd_dint_beyond_int_range(self):
        v = run("c:CTD_DINT; n:DINT; s:BOOL;", "c(CD := s, LD := NOT s, PV := 100000); n := c.CV; s := NOT s;", 4)
        self.assertEqual(v["n"], 99999)

    def test_ctd_udint_stops_at_zero(self):
        v = run("c:CTD_UDINT; n:UDINT; s:BOOL; first:BOOL := TRUE;",
                "c(CD := s, LD := first, PV := 1); first := FALSE; n := c.CV; s := NOT s;", 8)
        self.assertEqual(v["n"], 0)

    def test_ctu_lint_and_ctud_ulint_types(self):
        p = VirtualPLC(prog("a:CTU_LINT; b:CTUD_ULINT; x:BOOL;", "a(CU := x, PV := 3000000000); b(CU := x, PV := 2); x := NOT x;"))
        for _ in range(4):
            p.scan()
        self.assertEqual((p.fbs["a"].v["CV"], p.fbs["b"].v["CV"], p.fbs["b"].v["QU"]), (2, 2, True))

    def test_plain_ctu_still_saturates_at_int_max(self):
        p = VirtualPLC(prog("c:CTU; x:BOOL;", "c(CU := x, PV := 1); x := NOT x;"))
        p.fbs["c"].v["CV"] = 32767
        for _ in range(4):
            p.scan()
        self.assertEqual(p.fbs["c"].v["CV"], 32767)

    def test_lton_and_iec3_alias(self):
        v = run("t:LTON; u:TON_LTIME; q1,q2:BOOL; e:LTIME;",
                "t(IN := TRUE, PT := LTIME#20ms); u(IN := TRUE, PT := T#20ms); q1 := t.Q; q2 := u.Q; e := t.ET;", 3)
        self.assertEqual((v["q1"], v["q2"], v["e"]), (True, True, 20))
        v = run("t:LTOF; p:LTP; q:BOOL; r:BOOL;", "t(IN := FALSE, PT := LTIME#10ms); p(IN := TRUE, PT := LTIME#10ms); "
                                                   "q := t.Q; r := p.Q;", 1)
        self.assertEqual((v["q"], v["r"]), (False, True))


class TestStringTypes(unittest.TestCase):
    def test_wstring_and_char(self):
        v = run("w:WSTRING; c:CHAR; w2:WSTRING(3);", 'w := "a;b$"c"; c := \'xyz\'; w2 := "abcdef";')
        self.assertEqual((v["w"], v["c"], v["w2"]), ('a;b"c', "x", "abc"))


class TestChecker(unittest.TestCase):
    def test_valid_program_is_clean(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "examples", "datetime_demo.st"), encoding="utf-8") as f:
            src = f.read()
        self.assertEqual([i.msg for i in check(src) if i.severity == "error"], [])

    def test_mismatches(self):
        self.assertIn("type mismatch: TIME assigned to TOD", issues("t:TOD;", "t := T#1s;"))
        self.assertIn("type mismatch: TOD assigned to TIME", issues("t:TIME;", "t := ADD_TOD_TIME(TOD#01:00:00, T#1s);"))
        self.assertIn("type mismatch: DATE assigned to DT", issues("d:DT;", "d := D#2026-01-01;"))
        self.assertTrue(any("not allowed between DATE and TIME" in m for m in issues("d:DATE;", "d := D#2026-01-01 + T#1d;")))
        self.assertTrue(any("not allowed between TOD and TOD" in m for m in issues("t:TOD;", "t := TOD#01:00:00 + TOD#01:00:00;")))

    def test_allowed_mixes(self):
        self.assertEqual(issues("t:TOD; x:TIME; l:LTIME; d:DT;",
                                "t := t + T#1s; x := t - TOD#00:00:01; l := x; x := l; d := d - T#1h; "
                                "x := SUB_DATE_DATE(D#2026-01-02, D#2026-01-01); t := DT_TO_TOD(d);"), [])

    def test_counter_pv_type(self):
        self.assertEqual(issues("c:CTU_DINT; n:DINT;", "c(CU := TRUE, PV := 100000); n := c.CV;"), [])

    def test_profiles(self):
        self.assertTrue(any("TOD" in m and "rockwell" in m for m in issues("t:TOD;", "", "rockwell")))
        self.assertTrue(any("LTIME" in m for m in issues("t:LTIME;", "", "siemens-s7-1200")))
        self.assertTrue(any("DT" in m for m in issues("t:DT;", "", "siemens-s7-1200")))
        self.assertEqual(issues("t:LTIME; d:DT; o:TOD;", "", "siemens-s7-1500"), [])
        self.assertTrue(any("DATE" in m for m in issues("d:DATE;", "", "mitsubishi")))
        self.assertEqual(issues("d:DATE; t:TOD; z:DT;", "", "omron"), [])

    def test_dialect_warnings(self):
        msgs = " ".join(m for _, m in dialect_issues(prog("t:LTON; c:CTU_DINT; x:TOD;", "x := TOD#01:00:00;"), "rockwell"))
        self.assertIn("no IEC LTON block; use an FBD_TIMER tag with the TONR", msgs)
        self.assertIn("no IEC CTU_DINT block; use an FBD_COUNTER tag", msgs)
        self.assertIn("Logix has no TOD type or literal", msgs)


class TestExport(unittest.TestCase):
    SRC = prog("a:TOD := TOD#08:00:00; b:TIME_OF_DAY; c:DATE := D#2026-11-30; d:DATE_AND_TIME; l:LTIME;"
               " w:WSTRING := \"x;y\"; s:STRING;", "b := ADD_TOD_TIME(a, T#1h); s := TOD_TO_STRING(b);")

    def test_plcopen_types(self):
        xml = to_plcopen(self.SRC)
        for t in ("<TOD/>", "<DATE/>", "<DT/>", '<derived name="LTIME"/>', "<wstring/>"):
            self.assertIn(t, xml)
        self.assertNotIn("TIME_OF_DAY/", xml)
        if HAVE_LXML:
            self.assertEqual(validate_plcopen(xml), [])

    def test_unsupported_platforms_reject(self):
        for fmt, typ in (("l5x", "TOD"), ("gxworks", "TOD")):
            with self.assertRaisesRegex(STError, f"export {fmt}: 型別 {typ}"):
                export(self.SRC, fmt)
        with self.assertRaisesRegex(STError, "export sysmac: 型別 LTIME"):
            export(self.SRC, "sysmac")

    def test_sysmac_type_names(self):
        out = export(self.SRC.replace(" l:LTIME;", ""), "sysmac")
        self.assertIn("a\tTIME_OF_DAY\tTOD#08:00:00", out)
        self.assertIn("d\tDATE_AND_TIME", out)

    def test_double_quoted_string_with_semicolon_survives_export(self):
        out = export(self.SRC, "st")
        self.assertIn('w:WSTRING := "x;y"', out)


if __name__ == "__main__":
    unittest.main()
