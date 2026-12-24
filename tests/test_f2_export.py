"""F2 完整功能測試發現的缺陷 → 回歸測試:匯出、標籤表、機架與類比。

每一項都先在修正前重現過;說明見 docs/test_report_v1.0.md「發現並修正的缺陷」。
"""
import glob
import json
import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plc_st.dialect import dialect_issues  # noqa: E402
from plc_st.export import FORMATS, _norm_calls, _scl_calls, export, split_pous, split_program, validate_plcopen  # noqa: E402
from plc_st.interpreter import FB_TYPES, FUNCS, INT_RANGES, VirtualPLC  # noqa: E402
from plc_st.lexer import STError  # noqa: E402
from plc_st.rack import assign, build, check_points, points_from_tags  # noqa: E402
from plc_st.scenario import run_scenario_full  # noqa: E402
from plc_st.tagexport import export_tags, parse_slots  # noqa: E402
from plc_st.tags import parse_tags, preview_tags  # noqa: E402
from test_f2 import State, cli, handle, prog, read  # noqa: E402

DEMO = os.path.join(ROOT, "examples", "rack", "s7_1200_demo.json")


def tmp(testcase, name, text, encoding="utf-8"):
    d = tempfile.mkdtemp()
    testcase.addCleanup(__import__("shutil").rmtree, d, True)
    p = os.path.join(d, name)
    with open(p, "w", encoding=encoding, newline="") as f:
        f.write(text)
    return p


def routine(root, name):
    return [x.text or "" for x in root.find(f".//Routine[@Name='{name}']").iter("Line")]


# ---------------------------------------------------------------- L5X:斷電再上電
def logix(src):
    """把匯出的 L5X 讀回成 IEC 程式,並套用 Logix 的規則:標籤斷電保留(全部 RETAIN)、標準計時器 / 計數器第一次執行自行清除、
    S:FS 只在上電後第一次掃描為 TRUE、AOI 的 Prescan 常式在上電時先執行一次。"""
    root = ET.fromstring(export(src, "l5x"))
    fbs = {p["name"]: p for p in split_pous(src) if p["kind"] == "fb"}
    name, blocks, _, _ = split_program(src)

    def decl(blocks_, retain):
        out = []
        for kind, decls in blocks_:
            for n, t, init in decls:
                mods = set(kind.mods)
                if retain and t.upper() not in FB_TYPES and not mods & {"CONSTANT"} and kind != "VAR_TEMP":
                    mods.add("RETAIN")
                at = f" AT {kind.addrs[n]}" if n in kind.addrs else ""
                out.append(f"{kind} {' '.join(sorted(mods))}\n  {n}{at} : {t}{' := ' + init if init else ''};\nEND_VAR")
        return "\n".join(out)

    def calls(rows, prescan=False):
        t = "\n".join(rows)
        for f in fbs:
            t = re.sub(rf"\b{f}\((\w+(?:\[[^\]]+\])?)\);", r"\1(prescan__ := FALSE);", t)
        return t
    o = []
    for f, p in fbs.items():
        aoi = root.find(f".//AddOnInstructionDefinition[@Name='{f}']")
        pre = routine(aoi, "Prescan") if aoi.get("ExecutePrescan") == "true" else []
        o.append(f"FUNCTION_BLOCK {f}\nVAR_INPUT prescan__ : BOOL; END_VAR\n{decl(p['blocks'], False)}\n"
                 + "\n".join(["IF prescan__ THEN", *pre, "RETURN;", "END_IF;"]) + "\n" + calls(routine(aoi, "Logic")) + "\nEND_FUNCTION_BLOCK")
    first = []
    for _, decls in blocks:
        for n, t, _ in decls:
            m = re.match(r"(?i)ARRAY\[0\.\.(\d+)\] OF (\w+)$", t)
            if t in fbs:
                first.append(f"{n}(prescan__ := TRUE);")
            elif m and m.group(2) in fbs:
                first += [f"{n}[{k}](prescan__ := TRUE);" for k in range(int(m.group(1)) + 1)]
    head = src[:re.search(r"(?m)^\s*(FUNCTION_BLOCK|PROGRAM)\b", src).start()]
    o += [head] if "TYPE" in head else []
    body = calls(routine(root, "MainRoutine")).replace("S:FS", "sfs__")
    o.append(f"PROGRAM {name}\nVAR sfs__ : BOOL := TRUE; END_VAR\n{decl(blocks, True)}\n"
             + "\n".join(["IF sfs__ THEN", "sfs__ := TRUE;", *first, "END_IF;"]) + f"\n{body}\nsfs__ := FALSE;\nEND_PROGRAM\n")
    return "\n".join(o)


def after_power_cut(code, steps, k, outs, scan):
    """跑到第 k 步 → 斷電再上電 → 現場輸入維持原狀 → 之後 40 個週期的輸出。"""
    p, field = VirtualPLC(code, scan), {}
    for s in steps[:k + 1]:
        for n, v in (s.get("set") or {}).items():
            p.set_input(n, v)
            field[n] = v
        p.scan(s.get("cycles") or max(1, int((s.get("ms") or scan) // scan)), fast=True)
    p.restart(warm=True)
    for n, v in field.items():
        p.set_input(n, v)
    out = []
    for _ in range(40):
        p.scan(1)
        out.append([p.get(n) for n in outs])
    return out


class L5xPowerCycle(unittest.TestCase):
    """Logix 的標籤斷電保留,ST 的 `:=` 是保持式指派:原本匯出後,運轉中斷電再上電,馬達會自己重新啟動。"""

    def test_benchmark_programs(self):
        n = 0
        for d in sorted(glob.glob(os.path.join(ROOT, "plc_st", "benchmark_tasks", "*", ""))):
            src, spec = read(d, "reference.st"), json.loads(read(d, "scenario.json"))
            try:
                code = logix(src)
            except STError:
                continue                                      # Logix 沒有 TOD(照明時間表):不能匯出
            scan, steps = spec.get("scan_ms", 100), spec["steps"]
            outs = [x for kind, ds in split_program(src)[1] if kind == "VAR_OUTPUT" for x, _, _ in ds]
            cut = [i for i, s in enumerate(steps) if not any(q.get("restart") for q in steps[:i + 1])]
            for k in cut[::max(1, len(cut) // 4)]:
                with self.subTest(d=os.path.basename(d[:-1]), step=k):
                    self.assertEqual(after_power_cut(code, steps, k, outs, scan), after_power_cut(src, steps, k, outs, scan))
            n += 1
        self.assertGreaterEqual(n, 29)

    FB = ("FUNCTION_BLOCK Motor\nVAR_INPUT start : BOOL; stop : BOOL; END_VAR\nVAR_OUTPUT run : BOOL; END_VAR\n"
          "VAR limit : INT := 3; n : INT; old : BOOL; END_VAR\nVAR RETAIN total : DINT; END_VAR\n"
          "IF start AND NOT old AND n < limit THEN run := TRUE; n := n + 1; total := total + 1; END_IF;\n"
          "old := start;\nIF stop THEN run := FALSE; END_IF;\nEND_FUNCTION_BLOCK\n")

    def test_function_blocks_and_retain(self):
        src = self.FB + ("PROGRAM P\nVAR_INPUT go : BOOL; halt : BOOL; END_VAR\nVAR_OUTPUT a : BOOL; b : BOOL; t : DINT; END_VAR\n"
                         "VAR m : Motor; ms : ARRAY[0..1] OF Motor; i : INT; END_VAR\n"
                         "m(start := go, stop := halt);\nFOR i := 0 TO 1 DO ms[i](start := go, stop := halt); END_FOR;\n"
                         "a := m.run; b := ms[1].run; t := m.total;\nEND_PROGRAM\n")
        root = ET.fromstring(export(src, "l5x"))
        self.assertEqual(routine(root, "Prescan")[1:], ["run := 0;", "limit := 3;", "n := 0;", "old := 0;"])  # total 是 RETAIN
        self.assertEqual(root.find(".//AddOnInstructionDefinition").get("ExecutePrescan"), "true")
        steps = [{"set": {"go": True}, "cycles": 3}, {"set": {"go": False}, "cycles": 2}]
        code = logix(src)
        for k in (0, 1):
            with self.subTest(step=k):
                got, want = (after_power_cut(c, steps, k, ["a", "b", "t"], 10) for c in (code, src))
                self.assertEqual(got, want)
        self.assertEqual(want[-1], [False, False, 1])         # 放開啟動後斷電:不會自己啟動,累計次數保留

    def test_which_variables(self):
        src = ("TYPE R : STRUCT v : REAL := 1.5; k : ARRAY[0..1] OF INT; END_STRUCT; END_TYPE\nPROGRAM P\n"
               "VAR_INPUT i0 : BOOL; END_VAR\nVAR a AT %I0.0 : BOOL; q AT %Q0.0 : BOOL; END_VAR\nVAR RETAIN keep : INT; END_VAR\n"
               "VAR CONSTANT C : INT := 4; END_VAR\nVAR t : TIME := T#2s; r : R := (k := [7, 8]); s : STRING; s2 : STRING := 'x';\n"
               "  cnt : CTU; tm : TON; big : ARRAY[0..999] OF INT; ls : ARRAY[0..1] OF LREAL; END_VAR\n(* 註解 *)\nq := a;\nEND_PROGRAM")
        rows = routine(ET.fromstring(export(src, "l5x")), "MainRoutine")
        self.assertEqual(rows[0], "(* 註解 *)")               # 本體開頭的註解(現場假設)維持在最上面
        i, j = rows.index("IF S:FS THEN"), rows.index("END_IF;")
        self.assertEqual([x.strip() for x in rows[i + 1:j]], [
            "q := 0;", "t := 2000;", "r.v := 1.5;", "r.k[0] := 7;", "r.k[1] := 8;", "s.LEN := 0;", "ls[0] := 0.0;", "ls[1] := 0.0;",
            "// not reset here: s2 (STRING with an initial value)",
            "// not reset here: cnt (CTU: Logix counters keep .ACC, set .Reset on the first scan)",
            "// not reset here: big (more than 256 elements)"])
        self.assertNotIn("S:FS", export(prog("RETAIN n : INT;", "n := n + 1;"), "l5x"))


class ExportText(unittest.TestCase):
    def test_syntax_error_is_refused_in_every_format(self):
        bad = prog("a : INT;", "IF a > 1 THEN a := 2")
        for f in FORMATS:
            with self.subTest(f), self.assertRaises(STError):
                export(bad, f)

    def test_wstring_literals_survive(self):
        src = prog('w : WSTRING := "a;b,(c"; n : INT;', 'n := LEN(w) + F("x, y (1");',
                   "FUNCTION F : INT\nVAR_INPUT t : WSTRING; END_VAR\nF := LEN(t);\nEND_FUNCTION\n")
        self.assertIn('''value='"a;b,(c"\'''', export(src, "plcopen"))
        self.assertIn('"F"(t := "x, y (1")', export(src, "scl"))
        one = prog('w : WSTRING[12] := "a;b";', 'w := "c";')
        self.assertIn('VAR\tw\tWString(12)\t"a;b"', export(one, "gxworks"))
        self.assertIn('w\tWSTRING[12]\t"a;b"', export(one, "sysmac"))
        self.assertIn('<wstring length="12"/>', export(one, "plcopen"))

    def test_string_length_in_arrays_structs_and_fbs(self):
        src = ("TYPE Rec : STRUCT name : STRING[20]; END_STRUCT; END_TYPE\n"
               "FUNCTION_BLOCK F\nVAR txt : STRING(5); END_VAR\nEND_FUNCTION_BLOCK\n"
               "PROGRAM P\nVAR a : ARRAY[0..2] OF STRING[20]; s : STRING[8]; r : Rec; f1 : F; END_VAR\nf1();\na[0] := s;\nEND_PROGRAM")
        x = export(src, "l5x")
        self.assertEqual(set(re.findall(r'DataType="(STRING[^"]*)"', x)), {"STRING"})
        ET.fromstring(x)
        self.assertIn('<baseType><string length="20"/></baseType>', export(src, "plcopen"))
        plain = prog("a : ARRAY[0..2] OF STRING[20];", "a[0] := 'x';")
        self.assertIn("ARRAY[0..2] OF String(20)", export(plain, "gxworks"))
        self.assertIn("ARRAY[0..2] OF STRING[20]", export(plain, "sysmac"))
        self.assertIn("ARRAY[0..2] OF String[20]", export(plain, "scl"))

    def test_scl_leaves_literals_and_comments_alone(self):
        s = export(prog("m : STRING := 'STRING(5) ok'; n : STRING(20);", "n := 'use STRING(20)'; (* STRING(9) *)"), "scl")
        for want in ("'STRING(5) ok'", "'use STRING(20)'", "(* STRING(9) *)", "n : String[20]"):
            self.assertIn(want, s)

    def test_control_characters(self):
        src = prog("a : INT;", "a := 1;\x0c (* bell \x07 *)")
        for f in ("plcopen", "l5x"):
            ET.fromstring(export(src, f))
        self.assertEqual(validate_plcopen("<x>\x07</x>")[0][:19], "not well-formed XML") if _lxml() else None
        x = export_tags("name,type,direction,comment\na,BOOL,IN,bad\x0bchar\n", "tia")[0]
        with zipfile.ZipFile(__import__("io").BytesIO(x)) as z:
            for n in z.namelist():
                if n.endswith((".xml", ".rels")):
                    ET.fromstring(z.read(n))

    def test_line_separator_in_a_comment(self):
        rows = routine(ET.fromstring(export(prog("a : INT;", "a := 1; // 前\u2028後"), "l5x")), "MainRoutine")
        self.assertEqual(rows[-1], "a := 1; // 前\u2028後")   # 拆成兩行的話「後」會變成程式碼


def _lxml():
    try:
        import lxml  # noqa: F401
        return True
    except ImportError:
        return False


class SclCalls(unittest.TestCase):
    """TIA 的標準函式有兩個以上參數時要寫參數名稱;運算的函式形式(EXPT、ADD…)在 SCL 只有運算子。"""

    BODY = ("b := LIMIT(MN := 0.0, IN := a, MX := 1.5) + LIMIT(0.0, a, 9.0);\ni := SEL(i > 1, 1, MAX(1, MIN(i, 3), 7));\n"
            "b := b + EXPT(a, 3.0) * EXPT(a + 1.0, 2.0);\nj := ADD(i, 1, 2) - MUX(1, 10, 20, 30) + MOVE(i);\n"
            "s := CONCAT(LEFT(t, 1), 'c, (', MID(t, 1, 2));\ns := REPLACE(INSERT(s, 'zz', 1), 'k', 1, 2);\n"
            "w := SHL(16#1, 3) OR (ROL(w, 1) AND 16#FF);\nok := GT(i, 1) AND (j > 2) AND OR(ok, FALSE, i > 0) AND NE(i, j);\n"
            "ok2 := GT(9, i, 1);\nj := MOD(j, 7) + SUB(9, j) * DIV(j, 2) MOD (i + 1) + FIND(t, 'b');")
    DECL = ("a : REAL := 2.0; b : REAL; i : INT := 5; j : INT; s : STRING; t : STRING := 'ab'; w : WORD := 16#8001; ok : BOOL; ok2 : BOOL;")

    def test_same_result_after_conversion(self):
        body = _scl_calls(self.BODY, {})
        self.assertNotRegex(body, r"\b(EXPT|ADD|SUB|MUL|DIV|MOVE|GT|NE)\s*\(")
        a, b = VirtualPLC(prog(self.DECL, self.BODY)), VirtualPLC(prog(self.DECL, body))
        for _ in range(4):
            a.scan(1)
            b.scan(1)
            self.assertEqual(a.snapshot(), b.snapshot())

    def test_no_positional_standard_call_in_any_example(self):
        n = 0
        for f in glob.glob(os.path.join(ROOT, "examples", "**", "*.st"), recursive=True) + \
                glob.glob(os.path.join(ROOT, "plc_st", "benchmark_tasks", "*", "reference.st")):
            try:
                s = export(read(f), "scl")
            except STError:
                continue
            code = re.sub(r"'(?:\$.|[^'$])*'|\(\*.*?\*\)|//[^\n]*", "", s, flags=re.S)
            for m in re.finditer(r"(?<![\w.\"])(LIMIT|SEL|MUX|MIN|MAX|CONCAT|SHL|SHR|ROL|ROR|LEFT|RIGHT|MID|DELETE|INSERT|REPLACE|FIND)\((\s*\w+\s*:=)?", code):
                n += 1
                self.assertTrue(m.group(2), f"{f}: {code[m.start():m.start() + 60]}")
        self.assertGreater(n, 15)


class CallStyle(unittest.TestCase):
    """虛擬 PLC 接受位置引數與不照順序的具名引數;匯出時統一成目標軟體接受的寫法,結果不變。"""

    FB = ("FUNCTION_BLOCK FB_L\nVAR_INPUT v : INT; hi : INT := 10; END_VAR\nVAR_OUTPUT o : INT; END_VAR\nVAR t0 : TON; END_VAR\n"
          "t0(v > 3, T#1s);\nIF v > hi THEN o := hi; ELSE o := v; END_IF;\nEND_FUNCTION_BLOCK\n")
    BODY = ("f1(30, 50); (* f1(1, 2) *)\nfs[x + 1](MAX(1, 2), hi := 4, o => y);\nt(TRUE, T#20ms);\nq := t.Q;\n"
            "z := LIMIT(IN := y + 40, MN := 0, MX := 10) + SEL(IN0 := 1, IN1 := 2, G := q);")
    SRC = prog("f1 : FB_L; fs : ARRAY[0..1] OF FB_L; t : TON; x : INT; y : INT; z : INT; q : BOOL;", BODY, FB)

    def test_positional_fb_arguments_get_names(self):
        for f in ("plcopen", "scl"):
            out = export(self.SRC, f).replace("&gt;", ">")
            for want in ("t0(IN := v > 3, PT := T#1s);", "f1(v := 30, hi := 50); (* f1(1, 2) *)", "t(IN := TRUE, PT := T#20ms);"):
                self.assertIn(want, out, f)
        a, b = VirtualPLC(self.SRC), VirtualPLC(_norm_calls(self.SRC, "scl"))
        c = VirtualPLC(_norm_calls(self.SRC, "gxworks"))
        for _ in range(4):
            [p.scan(1) for p in (a, b, c)]
            self.assertEqual(a.snapshot(), b.snapshot())
            self.assertEqual(a.snapshot(), c.snapshot())
        self.assertEqual(a.get("z"), 12)

    def test_named_function_arguments_become_positional(self):
        self.assertIn("LIMIT(0, y + 40, 10) + SEL(q, 1, 2);", export(self.SRC, "l5x"))    # 只去掉名稱會變成 LIMIT(y + 40, 0, 10)
        self.assertIn("LIMIT(0, a, 9);", export(prog("a : INT; b : INT;", "b := LIMIT(MX := 9, MN := 0, IN := a);"), "gxworks"))

    def test_existing_programs_are_not_touched(self):
        n = 0
        for f in glob.glob(os.path.join(ROOT, "examples", "**", "*.st"), recursive=True) + \
                glob.glob(os.path.join(ROOT, "plc_st", "benchmark_tasks", "*", "reference.st")):
            src = read(f)
            try:
                split_pous(src)
            except STError:
                continue
            self.assertEqual(_norm_calls(src, "plcopen"), src, f)
            n += 1
        self.assertGreater(n, 60)

    def test_warnings(self):
        src = prog("t : TON := (PT := T#2s); i : INT;", "WHILE i < 3 DO i := i + 1; IF i = 2 THEN CONTINUE; END_IF; END_WHILE;\nt(IN := TRUE);")
        for prof, init, cont in (("siemens-s7-1500", True, False), ("mitsubishi", True, True), ("omron", True, True), ("rockwell", True, True), ("codesys", False, False)):
            msgs = " / ".join(m for _, m in dialect_issues(src, prof))
            self.assertEqual(("initial value of" in msgs, "CONTINUE" in msgs), (init, cont), (prof, msgs))


class NarrowTypes(unittest.TestCase):
    def test_l5x_warns_about_every_narrowed_type(self):
        src = prog("a : UINT; b, c : UDINT; d : LREAL; e : ARRAY[0..1] OF WORD; ok : INT; x : DINT; r : REAL; f : BOOL;", "x := 1;")
        got = [m for _, m in dialect_issues(src, "rockwell") if "is exported to L5X as" in m]
        self.assertEqual([m.split(" is exported")[0] for m in got], ["a: UINT", "b, c: UDINT", "d: LREAL", "e: WORD"])
        self.assertFalse([m for _, m in dialect_issues(src, "siemens-s7-1500") if "L5X" in m])
        rc, _, err = cli("export", tmp(self, "p.st", src), "--format", "l5x")   # 指令列匯出也印出廠牌提醒
        self.assertEqual(rc, 0)
        self.assertIn("warning: line 2: a: UINT is exported to L5X as INT", err)

    def test_64_bit_types_are_refused_not_cut(self):
        for t, fmts in (("LINT", ["gxworks"]), ("ULINT", ["gxworks", "l5x"]), ("LWORD", ["gxworks", "l5x"])):
            for f in fmts:
                with self.subTest(t=t, f=f), self.assertRaisesRegex(STError, f"型別 {t} .*64 位元"):
                    export(prog(f"v : {t};", "v := v;"), f)
        self.assertIn('DataType="LINT"', export(prog("v : LINT := 5000000000;", "v := v;"), "l5x"))

    def test_bool_arrays_are_multiples_of_32(self):
        src = ("TYPE Rec : STRUCT bits : ARRAY[0..4] OF BOOL; END_STRUCT; END_TYPE\nFUNCTION_BLOCK F\nVAR reg : ARRAY[0..7] OF BOOL; END_VAR\n"
               "reg[0] := TRUE;\nEND_FUNCTION_BLOCK\nPROGRAM P\nVAR flags : ARRAY[0..9] OF BOOL := [TRUE]; other : ARRAY[0..9] OF BOOL;\n"
               "  big : ARRAY[0..32] OF BOOL; r : Rec; x : F; END_VAR\nother := flags;\nx();\nEND_PROGRAM")
        x = export(src, "l5x")
        self.assertEqual(re.findall(r'<(?:Member|LocalTag|Tag) [^>]*DataType="BOOL"[^>]*Dimensions?="(\d+)"', x), ["32", "32", "32", "32", "64"])
        self.assertEqual(x.count("<Element "), 32)
        self.assertIn("other[9] := flags[9];", x)             # Logix 的 COP 不接受 BOOL
        self.assertNotIn("COP(flags", x)
        self.assertEqual(sum("multiples of 32" in m for _, m in dialect_issues(src, "rockwell")), 4)  # 同一行、同長度的 flags 與 other 只提醒一次
        text, _, warn = export_tags("name,type,direction\nflags,ARRAY[0..9] OF BOOL,VAR\n", "logix")
        self.assertIn('"BOOL[32]"', text)
        self.assertIn("32 的倍數", warn[0])


class Conversions(unittest.TestCase):
    def test_expression_equals_assignment(self):
        """`X_TO_Y(v)` 直接用在運算式,和先指派給 Y 型別變數的值相同(原本 WORD_TO_INT 等四個沒有環繞)。"""
        vals = [0, 1, -1, 127, 128, 255, 256, 32767, 32768, 40000, 65535, 65536, 2 ** 31 - 1, 2 ** 31, -2 ** 31]
        n = 0
        for name in FUNCS:
            m = re.fullmatch(r"([A-Z]+)_TO_([A-Z]+)", name)
            if not m or m.group(2) not in INT_RANGES or m.group(1) not in INT_RANGES:
                continue
            lo, hi = INT_RANGES[m.group(1)]
            for v in vals:
                if lo <= v <= hi:
                    p = VirtualPLC(prog(f"s : {m.group(1)}; t : {m.group(2)}; a : LINT; b : LINT;", f"t := {name}(s); a := t; b := {name}(s);"))
                    p.set_input("s", v)
                    p.scan(1)
                    self.assertEqual(p.get("a"), p.get("b"), (name, v))
                    n += 1
        self.assertGreater(n, 500)
        p = VirtualPLC(prog("w : WORD := 16#8000; f : BOOL;", "f := WORD_TO_INT(w) < -4864;"))
        p.scan(1)
        self.assertTrue(p.get("f"))                           # 斷線原始值 16#8000 = -32768


class TagTables(unittest.TestCase):
    CSV = 'name,type,direction,comment\nstart,BOOL,IN,"啟動按鈕\n(操作盤 A)"\n\nspd,INT,VAR,"第一行\t第二行"\n'

    def test_comment_line_breaks(self):
        gvl = export_tags(self.CSV, "codesys")[0]
        self.assertIn("start : BOOL; // 啟動按鈕 (操作盤 A)", gvl)
        self.assertEqual(len([x for x in gvl.splitlines() if ":" in x and not x.startswith("(*")]), 2)
        for f in ("gxworks", "sysmac"):
            rows = export_tags(self.CSV, f)[0].strip().split("\r\n")
            self.assertEqual(len({x.count("\t") for x in rows}), 1)
            self.assertEqual(len(rows), 3)

    def test_real_line_numbers(self):
        text = 'name,type,direction,comment\n\n\na,BOOL,IN,"兩\n行"\nb,BOOL,OUTT,\n'
        with self.assertRaisesRegex(STError, "line 6"):
            parse_tags(text)
        rows = preview_tags(text)["rows"]
        self.assertEqual([r["line"] for r in rows], [4, 6])
        good = text.replace("OUTT", "OUT")
        out = assign(build(read(DEMO)), good)[0]
        pts = {r["name"]: r["address"] for r in preview_tags(out)["rows"]}
        self.assertEqual(pts, {"a": "%I0.0", "b": "%Q0.0"})

    def test_slots(self):
        with self.assertRaisesRegex(STError, "slot for Q"):
            parse_slots("I=1,Q")
        self.assertEqual(parse_slots("I=1, q=2"), {"I": 1, "Q": 2})


class Rack(unittest.TestCase):
    def test_assign_skips_channels_of_word_points(self):
        for q, i, want in (("%QW0", "%IW0", {"p": "%Q12.0", "s": "%I8.0"}), ("%QB1", "%IB1", {"p": "%Q0.0", "s": "%I0.0"})):
            t = "WORD" if "W" in q else "BYTE"
            csv_text = f"name,type,direction,address\nv,{t},OUT,{q}\nk,{t},IN,{i}\np,BOOL,OUT,\ns,BOOL,IN,\n"
            out = {r["name"]: r["address"] for r in preview_tags(assign(build(read(DEMO)), csv_text)[0])["rows"]}
            self.assertEqual({k: out[k] for k in want}, want)

    def test_output_groups_that_share_channels(self):
        rk = build(read(DEMO))

        def codes(csv_text):
            return [(i["name"], i["code"]) for i in check_points(rk, points_from_tags("name,type,direction,address\n" + csv_text))
                    if i["code"] == "duplicate"]
        self.assertEqual(codes("a,WORD,OUT,%QW12\nb,WORD,OUT,%QW12\nc,BYTE,OUT,%QB12\nd,BOOL,OUT,%Q12.3\n"),
                         [("b", "duplicate"), ("c", "duplicate"), ("d", "duplicate")])
        self.assertEqual(codes("a,WORD,IN,%IW0\nb,BOOL,IN,%I0.0\n"), [])           # 整組讀取 + 位元別名是正常用法
        self.assertEqual(codes("a,WORD,IN,%IW0\nb,WORD,IN,%IW0\n"), [("b", "duplicate")])

    def test_bad_rack_stops_the_test(self):
        cfg = json.loads(read(DEMO))
        cfg["slots"]["4"] = {"model": "SM 1231 AI4", "analog": {"AI.0": {"range": "0-5V"}}}
        rc, _, err = cli("test", os.path.join(ROOT, "examples", "rack", "tank_s7_1200.st"),
                         os.path.join(ROOT, "examples", "rack", "tank_s7_1200.scenario.json"), "--rack", tmp(self, "r.json", json.dumps(cfg)))
        self.assertEqual(rc, 1)
        self.assertRegex(err, "機架組態有 1 個錯誤.*0-5V")

    def test_field_types(self):
        for bad in ({"name": 1}, {"catalog": ["s7_1200"]}, {"note": {}}):
            with self.assertRaisesRegex(STError, "必須是文字"):
                build({"cpu": "CPU 1214C DC/DC/DC", **bad})

    def test_analog_word(self):
        """類比變數宣告成 WORD / UINT:同一個 16 位元字,斷線與負值的判讀和 INT 相同。"""
        spec = {"analog": {"ai": {"range": "4-20mA", "scale": [0, 100], "unit": "%"}}, "steps": [
            {"set": {"ai": "wire_break"}, "expect": {"ai": "wire_break"}}, {"set": {"ai": {"eng": -5}}, "expect": {"ai": {"eng": -5}}},
            {"set": {"ai": {"eng": 50}}, "expect": {"ai": {"eng": 50}}}]}
        for t in ("INT", "WORD", "UINT"):
            res = run_scenario_full(prog(f"ai : {t};", "ai := ai;"), spec)
            self.assertTrue(all(s["passed"] for s in res["steps"]), (t, res["steps"]))

    def test_feedback_engineering_values(self):
        rule = {"name": "flow", "when": "run", "target": "ai", "value": {"eng": 50}, "off_value": "wire_break"}
        spec = {"feedback": [rule], "analog": {"ai": {"range": "4-20mA", "scale": [0, 100]}},
                "steps": [{"set": {"run": True}, "cycles": 2, "expect": {"ai": 13824}}, {"set": {"run": False}, "cycles": 2, "expect": {"ai": -32768}}]}
        src = prog("run : BOOL; ai : INT;", "run := run;")
        self.assertTrue(all(s["passed"] for s in run_scenario_full(src, spec)["steps"]))
        spec.pop("analog")
        with self.assertRaisesRegex(STError, "engineering value"):
            run_scenario_full(src, spec)
        rule["value"] = None
        with self.assertRaisesRegex(STError, "must be TRUE / FALSE, a number"):
            run_scenario_full(src, spec)

    def test_hint_names_the_address(self):
        src = "PROGRAM P\nVAR ai AT %IW200 : INT; END_VAR\nai := ai;\nEND_PROGRAM"
        spec = {"steps": [{"set": {"ai": {"eng": 5}}}]}
        with self.assertRaisesRegex(STError, r"%IW200\) is not on an analog channel of this rack"):
            run_scenario_full(src, spec, analog={})
        with self.assertRaisesRegex(STError, "has no analog range"):
            run_scenario_full(src, spec)


class ExportPage(unittest.TestCase):
    def test_check_errors_are_reported(self):
        def errs(code):
            return handle("POST", "/api/export/status", {"code": code}, State())[1].get("check_errors")
        self.assertEqual(errs(prog("a : INT;", "undefined_x := a + 1;")), 1)
        self.assertIsNone(errs(prog("a : INT;", "a := a + 1;")))
        self.assertIsNone(errs("PROGRAM P\nIF"))              # 語法錯誤:每張卡片已各自說明


if __name__ == "__main__":
    unittest.main()
