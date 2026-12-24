"""E3b(U16):功能塊實例陣列匯出 —— PLCopen、SCL(PROGRAM → FB + 背景 DB + OB、多重背景陣列、TON → TON_TIME)、
L5X(自訂 FB 實例陣列 → AOI 標籤陣列;標準 FB 陣列明確拒絕)、GX Works3 / Sysmac 明確拒絕、方言提示、實機探測程式。"""
import glob
import os
import re
import unittest
import xml.etree.ElementTree as ET

from plc_st.checker import check
from plc_st.dialect import dialect_issues
from plc_st.export import export, to_l5x, to_plcopen, to_scl
from plc_st.interpreter import VirtualPLC
from plc_st.lexer import STError

from l5x_lines import without_reset

ROOT = os.path.join(os.path.dirname(__file__), "..")


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


AXES = read("examples", "fb_array_axes.st")
PROBE = read("examples", "hw_validation", "e3b_fb_array0.st")
TARR = """PROGRAM TArr
VAR_INPUT
  go : ARRAY[0..3] OF BOOL;
END_VAR
VAR_OUTPUT
  done : ARRAY[0..3] OF BOOL;
END_VAR
VAR
  tm : ARRAY[0..3] OF TON;   (* TON 註解不改 *)
  i : INT;
  s : STRING := 'TON';
END_VAR
FOR i := 0 TO 3 DO
  tm[i](IN := go[i], PT := T#200ms);
  done[i] := tm[i].Q;
END_FOR;
END_PROGRAM
"""


def block(text, head, end):
    i = text.index(head)
    return text[i:text.index(end, i) + len(end)]


def all_sources():
    """examples/(含 hw_validation)與 30 題參考解中可匯出的程式。"""
    files = sorted(glob.glob(os.path.join(ROOT, "examples", "**", "*.st"), recursive=True))
    files += sorted(glob.glob(os.path.join(ROOT, "plc_st", "benchmark_tasks", "*", "reference.st")))
    return files


class SclProgramFb(unittest.TestCase):
    def setUp(self):
        self.out = to_scl(AXES)

    def test_structure_fb_db_ob(self):
        o = self.out
        for h in ('FUNCTION_BLOCK "FB_Axis"', 'FUNCTION_BLOCK "MultiAxis_FB"', 'DATA_BLOCK "MultiAxis_DB"',
                  'ORGANIZATION_BLOCK "MultiAxis"'):
            self.assertEqual(o.count(h + "\n"), 1, h)
        idx = [o.index(h) for h in ('FUNCTION_BLOCK "FB_Axis"', 'FUNCTION_BLOCK "MultiAxis_FB"',
                                    'DATA_BLOCK "MultiAxis_DB"', 'ORGANIZATION_BLOCK "MultiAxis"')]
        self.assertEqual(idx, sorted(idx))  # 被呼叫者在前、背景 DB 在 FB 之後
        db = block(o, 'DATA_BLOCK "MultiAxis_DB"', "END_DATA_BLOCK")
        self.assertIn('\n"MultiAxis_FB"\nBEGIN\nEND_DATA_BLOCK', db)
        ob = block(o, 'ORGANIZATION_BLOCK "MultiAxis"', "END_ORGANIZATION_BLOCK")
        self.assertNotIn("VAR", ob)  # OB 沒有靜態區:只呼叫背景 DB
        self.assertIn('BEGIN\n"MultiAxis_DB"();\nEND_ORGANIZATION_BLOCK', ob)
        self.assertIn('監看表用 "MultiAxis_DB".<變數>', o)

    def test_multi_instance_array_and_timer_types(self):
        fb = block(self.out, 'FUNCTION_BLOCK "MultiAxis_FB"', "END_FUNCTION_BLOCK")
        self.assertIn('ax : ARRAY[1..4] OF "FB_Axis";', fb)
        for sec in ("VAR_INPUT", "VAR_OUTPUT", "VAR\n"):
            self.assertIn(sec, fb)
        axis = block(self.out, 'FUNCTION_BLOCK "FB_Axis"', "END_FUNCTION_BLOCK")
        self.assertIn("tMove : TON_TIME;", axis)
        self.assertIn("tWatch : TON_TIME;", axis)
        self.assertIn("tMove(IN := Enable AND MoveReq AND NOT Fault, PT := MoveTime);", axis)  # 呼叫語法不變

    def test_body_unchanged(self):
        """一致性:FB 本體與原 PROGRAM 本體逐字相同(只是換了容器),虛擬 PLC 的情境結果直接適用。"""
        fb = block(self.out, 'FUNCTION_BLOCK "MultiAxis_FB"', "END_FUNCTION_BLOCK")
        body = fb.split("\nBEGIN\n", 1)[1].rsplit("\nEND_FUNCTION_BLOCK", 1)[0]
        src_body = AXES.split("END_VAR\n")[-1].rsplit("END_PROGRAM", 1)[0].strip()
        self.assertEqual(body.strip(), src_body)

    def test_standard_fb_type_names(self):
        o = to_scl(TARR)
        self.assertIn("tm : ARRAY[0..3] OF TON_TIME;   (* TON 註解不改 *)", o)
        self.assertIn("s : STRING := 'TON';", o)
        self.assertIn("tm[i](IN := go[i], PT := T#200ms);", o)
        src = ("PROGRAM P\nVAR\n a : TON; b : TOF; c : TP; d : LTON; e : CTU; f : CTD; g : CTUD;\n"
               " h : CTU_DINT; k : TON_LTIME; r : R_TRIG; m : ARRAY[1..2, 0..1] OF CTU;\nEND_VAR\nEND_PROGRAM")
        o = to_scl(src)
        for want in ("a : TON_TIME;", "b : TOF_TIME;", "c : TP_TIME;", "d : TON_LTIME;", "e : CTU_INT;", "f : CTD_INT;",
                     "g : CTUD_INT;", "h : CTU_DINT;", "k : TON_LTIME;", "r : R_TRIG;", "m : ARRAY[1..2, 0..1] OF CTU_INT;"):
            self.assertIn(want, o)

    def test_when_ob_stays(self):
        for src in ("PROGRAM P\nVAR_TEMP x : INT; END_VAR\nx := 1;\nEND_PROGRAM",
                    "PROGRAM P\nVAR CONSTANT N : INT := 3; END_VAR\nVAR_TEMP x : INT; END_VAR\nx := N;\nEND_PROGRAM",
                    "PROGRAM P\nVAR\n  lamp AT %QX0.0 : BOOL;\nEND_VAR\nlamp := TRUE;\nEND_PROGRAM"):
            with self.subTest(src=src.split("\n")[1]):
                o = to_scl(src)
                self.assertNotIn("_FB", o)
                self.assertNotIn("DATA_BLOCK", o)
                self.assertIn('ORGANIZATION_BLOCK "P"', o)

    def test_tags_header_and_quoting_in_fb(self):
        src = ("PROGRAM P\nVAR\n  start AT %IX0.0 : BOOL;\n  lamp AT %QX0.0 : BOOL;\n  t : TON;\nEND_VAR\n"
               "t(IN := start, PT := T#1s);\nlamp := t.Q;\nEND_PROGRAM")
        o = to_scl(src)
        self.assertTrue(o.startswith("// === PLC 變數表"))
        fb = block(o, 'FUNCTION_BLOCK "P_FB"', "END_FUNCTION_BLOCK")
        self.assertIn('t(IN := "start", PT := T#1s);', fb)
        self.assertIn('"lamp" := t.Q;', fb)
        self.assertIn("t : TON_TIME;", fb)
        self.assertNotIn("AT %", fb)

    def test_errors(self):
        with self.assertRaisesRegex(STError, "VAR_IN_OUT"):
            to_scl("PROGRAM P\nVAR_IN_OUT x : INT; END_VAR\nx := 1;\nEND_PROGRAM")
        with self.assertRaisesRegex(STError, "P_FB 已被使用"):
            to_scl("FUNCTION_BLOCK P_FB\nVAR_INPUT a : BOOL; END_VAR\nEND_FUNCTION_BLOCK\n"
                   "PROGRAM P\nVAR f : P_FB; END_VAR\nf(a := TRUE);\nEND_PROGRAM")

    def test_audit_all_programs(self):
        """稽核:所有範例與 30 題參考解的 SCL 輸出 —— OB 內沒有任何 VAR 區段(TIA 的 OB 只有 Temp / Constant)、
        有靜態變數的 PROGRAM 一律 FB + 背景 DB + OB、宣告中不再出現 IEC 名稱 TON / CTU。"""
        n_fb = n = 0
        for f in all_sources():
            src = read(f)
            try:
                o = export(src, "scl")
            except STError:
                continue
            n += 1
            with self.subTest(f=os.path.relpath(f, ROOT)):
                for ob in re.findall(r"ORGANIZATION_BLOCK \"\w+\".*?END_ORGANIZATION_BLOCK", o, re.S):
                    self.assertNotRegex(ob, r"\b(VAR|VAR_INPUT|VAR_OUTPUT|VAR_IN_OUT|VAR RETAIN)\b(?!_TEMP)(?! CONSTANT)")
                self.assertNotRegex(o, r"(:\s*|\bOF\s+)(TON|TOF|TP|CTU|CTD|CTUD)\s*;")
                m = re.search(r'FUNCTION_BLOCK "(\w+)_FB"', o)
                if m and f'DATA_BLOCK "{m.group(1)}_DB"' in o:
                    n_fb += 1
                    self.assertIn(f'"{m.group(1)}_DB"();', o)
        self.assertGreaterEqual(n, 66)
        self.assertEqual(n_fb, n - 1)  # 只有 shared_memory.st(全部是 AT 位址變數)維持直接輸出 OB


class PlcopenFbArray(unittest.TestCase):
    def test_types_and_schema(self):
        from plc_st.export import validate_plcopen
        try:
            import lxml  # noqa: F401
        except ImportError:
            self.skipTest("lxml not installed")
        grid = ("PROGRAM G\nVAR g : ARRAY[0..1, 1..3] OF CTU; r : INT; c : INT; END_VAR\n"
                "FOR r := 0 TO 1 DO FOR c := 1 TO 3 DO g[r, c](CU := TRUE, PV := 5); END_FOR; END_FOR;\nEND_PROGRAM")
        for src in (AXES, TARR, PROBE, grid):
            with self.subTest(src=src[:30]):
                self.assertEqual(validate_plcopen(to_plcopen(src)), [])
        x = to_plcopen(AXES)
        self.assertIn('<variable name="ax"><type><array><dimension lower="1" upper="4"/><baseType>'
                      '<derived name="FB_Axis"/></baseType></array></type></variable>', x)
        self.assertIn('<dimension lower="0" upper="1"/><dimension lower="1" upper="3"/><baseType><derived name="CTU"/>',
                      to_plcopen(grid))
        root = ET.fromstring(x)
        body = "".join(root.findall(".//{http://www.plcopen.org/xml/tc6_0201}pou")[1]
                       .find(".//{http://www.w3.org/1999/xhtml}xhtml").itertext())
        self.assertIn("ax[i](Enable := TRUE, MoveReq := run, Reset := I_Reset);", body)


def l5x_back_to_iec(src, l5x, fbname):
    """一致性:把 L5X MainRoutine 的 AOI 呼叫 `FB(ax[i]);` 改回 IEC 無參數呼叫 `ax[i]();`,與原宣告組回 IEC 程式。"""
    root = ET.fromstring(l5x)
    lines = without_reset([ln.text for ln in root.find(".//Routine[@Name='MainRoutine']").findall("STContent/Line")])
    body = "\n".join(re.sub(rf"\b{fbname}\((\w+\[[^\]]+\])\);", r"\1();", ln) for ln in lines)
    head = src[:src.rindex("END_VAR\n") + len("END_VAR\n")]
    return head + body + "\nEND_PROGRAM\n"


class L5xAoiArray(unittest.TestCase):
    def setUp(self):
        self.x = to_l5x(PROBE)
        self.root = ET.fromstring(self.x)
        self.lines = [ln.text for ln in self.root.find(".//Routine[@Name='MainRoutine']").findall("STContent/Line")]

    def test_tag_and_calls(self):
        tag = self.root.find(".//Program/Tags/Tag[@Name='ax']")
        self.assertEqual((tag.get("DataType"), tag.get("Dimensions")), ("FB_Cnt", "4"))
        self.assertIsNotNone(self.root.find(".//AddOnInstructionDefinition[@Name='FB_Cnt']"))
        code = "\n".join(self.lines)
        self.assertIn("    ax[i].Go := run AND scans > i;\n    FB_Cnt(ax[i]);", code)
        self.assertIn("q_first := ax[0].Cnt;", code)
        self.assertNotIn("ax[i](", code)

    def test_cycle_equivalence(self):
        """AOI 改寫(先寫輸入成員、再以實例呼叫、輸出用成員讀)與原程式在虛擬 PLC 上逐週期一致。"""
        back = l5x_back_to_iec(PROBE, self.x, "FB_Cnt")
        self.assertIn("ax[i]();", back)
        a, b = VirtualPLC(PROBE), VirtualPLC(back)
        for _ in range(14):
            a.scan(1); b.scan(1)
            self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual((a.get("q_sum"), a.get("q_first"), a.get("q_last"), a.get("q_done")), (34, 10, 7, True))

    def test_outputs_index_expression_and_nested(self):
        fb = PROBE[:PROBE.index("PROGRAM")]
        src = fb + ("PROGRAM P\nVAR\n  ax : ARRAY[0..3] OF FB_Cnt;\n  k : INT;\n  c : INT;\n  d : BOOL;\nEND_VAR\n"
                    "ax[ k MOD 4 ](Go := TRUE, Cnt => c, Done => d);\nk := k + 1;\nEND_PROGRAM\n")
        lines = without_reset([ln.text for ln in ET.fromstring(to_l5x(src)).find(".//Routine[@Name='MainRoutine']").findall("STContent/Line")])
        self.assertEqual(lines[:4], ["ax[ k MOD 4 ].Go := TRUE;", "FB_Cnt(ax[ k MOD 4 ]);", "c := ax[ k MOD 4 ].Cnt;",
                                     "d := ax[ k MOD 4 ].Done;"])
        a, b = VirtualPLC(src), VirtualPLC(l5x_back_to_iec(src, to_l5x(src), "FB_Cnt"))
        for _ in range(9):
            a.scan(1); b.scan(1)
            self.assertEqual(a.snapshot(), b.snapshot())
        outer = fb + ("FUNCTION_BLOCK FB_Outer\nVAR_OUTPUT n : INT; END_VAR\nVAR inner : ARRAY[0..1] OF FB_Cnt; j : INT; END_VAR\n"
                      "n := 0;\nFOR j := 0 TO 1 DO\n  inner[j](Go := TRUE);\n  n := n + inner[j].Cnt;\nEND_FOR;\n"
                      "END_FUNCTION_BLOCK\nPROGRAM P\nVAR o : FB_Outer; END_VAR\no();\nEND_PROGRAM\n")
        root = ET.fromstring(to_l5x(outer))
        aoi = root.find(".//AddOnInstructionDefinition[@Name='FB_Outer']")
        self.assertEqual(aoi.find("LocalTags/LocalTag[@Name='inner']").get("Dimensions"), "2")
        self.assertIn("  FB_Cnt(inner[j]);", [ln.text for ln in aoi.findall(".//Line")])

    def test_errors(self):
        with self.assertRaises(STError) as c:
            to_l5x(TARR)
        self.assertIn("TON 實例陣列", str(c.exception))
        self.assertIn("TONR(tm[i])", str(c.exception))
        with self.assertRaises(STError) as c:
            to_l5x("PROGRAM P\nVAR c : ARRAY[0..1] OF CTU; END_VAR\nc[0](CU := TRUE, PV := 3);\nEND_PROGRAM")
        self.assertIn("CTU 實例陣列", str(c.exception))
        self.assertNotIn("TONR", str(c.exception))
        with self.assertRaisesRegex(STError, "下界為 0"):
            to_l5x(AXES)  # ARRAY[1..4]:Logix 陣列從 0 起算
        fb = PROBE[:PROBE.index("PROGRAM")]
        with self.assertRaisesRegex(STError, r"是實例陣列,請呼叫單一元素 ax\[i\]"):
            to_l5x(fb + "PROGRAM P\nVAR ax : ARRAY[0..1] OF FB_Cnt; END_VAR\nax(Go := TRUE);\nEND_PROGRAM")
        with self.assertRaisesRegex(STError, "不是實例陣列,不可加索引"):
            to_l5x(fb + "PROGRAM P\nVAR one : FB_Cnt; END_VAR\none[0](Go := TRUE);\nEND_PROGRAM")


class GxSysmac(unittest.TestCase):
    def test_rejected_explicitly(self):
        for fmt, tool in (("gxworks", "GX Works3"), ("sysmac", "Sysmac Studio")):
            with self.subTest(fmt):
                with self.assertRaises(STError) as c:
                    export(TARR, fmt)
                msg = str(c.exception)
                self.assertIn("tm 為 TON 實例陣列", msg)
                self.assertIn(f"{tool} 的對應寫法未經實機確認", msg)
                self.assertIn("tm_0", msg)
                single = "PROGRAM P\nVAR t : TON; q : BOOL; END_VAR\nt(IN := TRUE, PT := T#1s);\nq := t.Q;\nEND_PROGRAM"
                self.assertIn("t(IN := TRUE", export(single, fmt))  # 單一實例照常匯出
                with self.assertRaisesRegex(STError, "FUNCTION_BLOCK"):
                    export(AXES, fmt)  # 自訂 FB:既有的明確拒絕


class DialectHints(unittest.TestCase):
    def msgs(self, src, profile):
        return [m for _, m in dialect_issues(src, profile) if "function block instance array" in m]

    def test_per_family(self):
        self.assertIn("FB + instance DB + OB", self.msgs(AXES, "siemens-s7-1200")[0])
        self.assertIn("TON → TON_TIME", self.msgs(TARR, "siemens-s7-1500")[0])
        r = self.msgs(AXES, "rockwell")[0]
        self.assertIn("FB_Axis(ax[i])", r)
        self.assertIn("ARRAY[0..n-1]", r)
        self.assertIn("FBD_TIMER", self.msgs(TARR, "rockwell")[0])
        self.assertIn("GX Works3 export does not support", self.msgs(TARR, "mitsubishi")[0])
        self.assertIn("Sysmac export does not support", self.msgs(AXES, "omron")[0])
        for p in ("iec", "codesys", "strict"):
            self.assertEqual(self.msgs(AXES, p), [])
        self.assertEqual(len(self.msgs(AXES, "siemens-s7-1200")), 1)  # 只在宣告行報一次

    def test_no_false_positive(self):
        plain = "PROGRAM P\nVAR a : ARRAY[0..3] OF INT; t : TON; END_VAR\nt(IN := a[0] > 0, PT := T#1s);\nEND_PROGRAM"
        for p in ("siemens-s7-1200", "rockwell", "mitsubishi", "omron"):
            self.assertEqual(self.msgs(plain, p), [])
        hits = [f for f in all_sources() if self.msgs(read(f), "siemens-s7-1200")]
        self.assertEqual(sorted(os.path.basename(f) for f in hits), ["e3b_fb_array0.st", "fb_array_axes.st", "lift4.st"])  # E12 多軸範例


class MelsecDeviceLabel(unittest.TestCase):
    def test_decimal_devices_not_hex(self):
        """順手修正:X / Y / B / W 以 16 進位編號,M / D / T / C… 為 10 進位;`tDeb` 原本被誤判為 T 裝置。"""
        def hit(name):
            src = f"PROGRAM P\nVAR {name} : BOOL; END_VAR\n{name} := TRUE;\nEND_PROGRAM"
            return any("MELSEC device" in m for _, m in dialect_issues(src, "mitsubishi"))
        for n in ("X0", "Y1F", "B1A", "W10", "D100", "M0", "T5", "C12"):
            self.assertTrue(hit(n), n)
        for n in ("tDeb", "cAdd", "Dead", "M1A", "Bed_1", "start"):
            self.assertFalse(hit(n), n)


class Probe(unittest.TestCase):
    def test_probe_runs_and_exports(self):
        self.assertEqual([m for m in check(PROBE)], [])
        p = VirtualPLC(PROBE)
        p.scan(12)
        self.assertEqual((p.get("q_sum"), p.get("q_first"), p.get("q_last"), p.get("q_done")), (34, 10, 7, True))
        for fmt in ("plcopen", "scl", "l5x"):
            self.assertTrue(export(PROBE, fmt))


if __name__ == "__main__":
    unittest.main()
