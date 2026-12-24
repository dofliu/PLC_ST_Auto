"""D3:實機驗證清單 docs/hardware_validation_checklist.md、驗證包 tools/hw_pack.py、探測程式 examples/hw_validation/,
以及撰寫清單時發現並修正的缺陷:
    D3-F1 L5X 匯出靜默丟掉陣列初值(程式標籤與 AOI 區域標籤;匯入後全為 0,與虛擬 PLC 不同)
    D3-F2 STRING / STRUCT / FB 實例初值無法寫進 L5X 卻沒有任何提示 → Rockwell 方言警告
    D3-F3 Logix 方言建議 TONR/TOFR/CTUD 搭配 TIMER/COUNTER 標籤(那是階梯圖用的,ST 需 FBD_TIMER/FBD_COUNTER)
清單裡「虛擬 PLC:`plc-st run …` → `x=1`」與「matiec:`x=0`」兩種行會實際執行比對,讓清單上的預期值不會和程式脫節。
"""
import contextlib
import glob
import io
import os
import re
import shlex
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests", "differential"))

from plc_st.checker import check  # noqa: E402
from plc_st.cli import build_parser, parse_assign  # noqa: E402
from plc_st.dialect import dialect_issues  # noqa: E402
from plc_st.export import export  # noqa: E402
from plc_st.interpreter import VirtualPLC, time_literal  # noqa: E402
from plc_st.lexer import STError  # noqa: E402

CHECKLIST = os.path.join(ROOT, "docs", "hardware_validation_checklist.md")
PROBES = os.path.join(ROOT, "examples", "hw_validation")


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def expectations(md, label):
    """清單中「<label>:`plc-st run …` → `a=1` `b=TRUE`」→ [(argv, {名稱: 值文字} 或 錯誤標記)]。
    matiec 行沒有指令,沿用同一項最近一次的虛擬 PLC 指令。"""
    out, last = [], None
    for line in md.splitlines():
        m = re.search(r"虛擬 PLC:`plc-st (run [^`]+)`(.*)", line)
        if m:
            last = shlex.split(m.group(1))
            if label == "vplc":
                out.append((last, _tokens(m.group(2))))
            continue
        m = re.search(r"- matiec:(.*)", line)
        if m and label == "matiec":
            out.append((last, _tokens(m.group(1))))
    return out


def _tokens(text):
    if "`執行期錯誤`" in text:
        return "runtime-error"
    if "`編譯失敗`" in text:
        return "compile-error"
    return dict(re.findall(r"`(\w+)=([^`]+)`", text))


def value(text):
    t = text.strip()
    if t.upper() in ("TRUE", "FALSE"):
        return t.upper() == "TRUE"
    if "#" in t:
        return time_literal(t)
    return float(t) if "." in t else int(t)


def run_vplc(argv, cycles=None):
    a = build_parser().parse_args(argv)
    plc = VirtualPLC(read(os.path.join(ROOT, a.file)), scan_ms=a.scan_ms, profile=a.profile)
    events = [parse_assign(x) for x in a.set] + [parse_assign(x, True) for x in a.at]
    for cyc in range(cycles or a.cycles):
        for c, n, v in events:
            if c == cyc:
                plc.set_input(n, v)
        plc.scan(1)
    return plc


class ChecklistStructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.md = read(CHECKLIST)
        cls.items = re.findall(r"^- \[[ x]\] \*\*(HV-[A-Z]+\d+) ", cls.md, re.M)
        overview = cls.md.split("## 1. 總覽", 1)[1].split("\n## 2.", 1)[0]
        cls.table = re.findall(r"^\| (HV-[A-Z]+\d+) \|", overview, re.M)

    def test_items_unique_and_match_overview(self):
        self.assertGreaterEqual(len(self.items), 40)
        self.assertEqual(len(self.items), len(set(self.items)), "重複編號")
        self.assertEqual(self.items, self.table, "總覽表與章節項目不一致(順序也要相同)")

    def test_every_item_has_environment_or_result_line(self):
        blocks = re.split(r"^- \[[ x]\] \*\*", self.md, flags=re.M)[1:]
        for b in blocks:
            hv = b.split(" ", 1)[0]
            with self.subTest(hv):
                self.assertTrue("環境:" in b or "實機結果:" in b, hv)
                self.assertTrue("預期" in b or "虛擬 PLC" in b, hv)

    def test_referenced_files_exist(self):
        paths = set(re.findall(r"`((?:docs|tests|tools|plc_st|examples)/[\w./-]+)`", self.md))
        self.assertTrue(paths)
        for p in paths:
            with self.subTest(p):
                self.assertTrue(os.path.exists(os.path.join(ROOT, p)), p)
        for bm in set(re.findall(r"\bBM-(\d\d)\b", self.md)):
            with self.subTest(bm=bm):
                self.assertTrue(glob.glob(os.path.join(ROOT, "plc_st", "benchmark_tasks", f"{bm}_*", "reference.st")), bm)

    def test_commands_parse(self):
        cmds = re.findall(r"`plc-st ([^`]+)`", self.md)
        self.assertGreater(len(cmds), 50)
        for c in cmds:
            with self.subTest(c):
                with contextlib.redirect_stderr(io.StringIO()):
                    build_parser().parse_args(shlex.split(c))

    def test_every_probe_is_in_checklist(self):
        for p in glob.glob(os.path.join(PROBES, "*.st")):
            with self.subTest(p):
                self.assertIn(f"examples/hw_validation/{os.path.basename(p)}", self.md)


class TodoCoverage(unittest.TestCase):
    """todo.md 中每個還沒打勾的「待實機」、交叉驗證報告中每個待實機的已知差異,清單都要有對應項目。"""

    @classmethod
    def setUpClass(cls):
        cls.md = read(CHECKLIST)
        cls.sources = " ".join(re.findall(r"^\| HV-[A-Z]+\d+ \|[^|]+\|[^|]+\| ([^|]+) \|", cls.md, re.M))

    def test_todo_pending_hardware_items(self):
        todo = read(os.path.join(ROOT, "todo.md"))
        pending = set()
        for sec in re.split(r"^## ", todo, flags=re.M):
            m = re.match(r"(M\d+)", sec)
            if m and re.search(r"- \[ \] \*\*待實機\*\*|尚未實機驗證", sec):
                pending.add(m.group(1))
        self.assertGreaterEqual(pending, {"M29", "M33", "M34", "M35", "M36", "M37", "M38", "M39", "M42", "M43"})
        for m in sorted(pending):
            with self.subTest(m):
                self.assertRegex(self.sources, rf"\b{m}\b")

    def test_known_differences(self):
        diff = read(os.path.join(ROOT, "docs", "differential_report.md"))
        kds = {k for k, body in re.findall(r"^\| (KD\d+) \|([^\n]+)", diff, re.M) if "待實機" in body}
        self.assertEqual(kds, {"KD1", "KD2", "KD3", "KD6", "KD9"})
        for k in sorted(kds):
            with self.subTest(k):
                self.assertIn(f"({k})", self.md)
        self.assertIn("M-D5", self.md)

    def test_stage_reports(self):
        # A2a(SHR / 字串範圍)、A2b(profile 型別)、C1–C3(題庫時序、step、TOD、RETAIN)
        for src in ("A2a", "A2b", "C1", "C2", "C3"):
            with self.subTest(src):
                self.assertRegex(self.sources, rf"\b{src}\b")


class HwPack(unittest.TestCase):
    def test_build(self):
        import hw_pack
        with tempfile.TemporaryDirectory() as d:
            rows, failures = hw_pack.build(d)
            self.assertEqual(failures, [])
            md = read(CHECKLIST)
            outs = re.findall(r"`plc-st (?:export|tags) [^`]*-o (\S+?)`", md)
            self.assertGreater(len(outs), 30)
            self.assertEqual(len(outs), len(set(outs)), "輸出檔名重複會互相覆蓋")
            for name in outs:
                with self.subTest(name):
                    self.assertGreater(os.path.getsize(os.path.join(d, name)), 0)
            for p in glob.glob(os.path.join(PROBES, "*.st")):
                base = os.path.splitext(os.path.basename(p))[0]
                with self.subTest(base):
                    self.assertTrue(os.path.exists(os.path.join(d, "probes", base + ".st")))
                    self.assertTrue(os.path.exists(os.path.join(d, "probes", base + ".xml")))
                    self.assertTrue(os.path.exists(os.path.join(d, "probes", base + ".scl")))
            index = read(os.path.join(d, "index.md"))
            self.assertIn("HV-R3", index)
            self.assertIn("不支援", index)  # l5x_arrays 含 FUNCTION_BLOCK,不能匯出 Sysmac / GX
            check_out = read(os.path.join(d, "hv_s7_check.txt"))
            self.assertIn("LTIME", check_out)
            # 驗證包內的 L5X 帶陣列初值(D3-F1)
            self.assertIn('<Array DataType="INT" Dimensions="2,3"', read(os.path.join(d, "hv_r3_l5x_arrays.L5X")))

    def test_cli_exit_code_and_zip(self):
        import hw_pack
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "pack")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(hw_pack.main(["-o", out, "--zip"]), 0)
            self.assertTrue(os.path.getsize(out + ".zip") > 1000)
            bad = "- [ ] **HV-X1 x**\n  - 檔案:`plc-st export examples/array_inout.st --format l5x -o bad.L5X`\n"
            with contextlib.redirect_stdout(io.StringIO()):
                _, failures = hw_pack.build(os.path.join(d, "bad"), md=bad)
            self.assertEqual(len(failures), 1)
            self.assertIn("HV-X1", failures[0])


class VplcExpectations(unittest.TestCase):
    """清單上「虛擬 PLC」行的數值 = 虛擬 PLC 實際結果。"""

    def test_values(self):
        exp = expectations(read(CHECKLIST), "vplc")
        self.assertGreaterEqual(len(exp), 14)
        for argv, want in exp:
            with self.subTest(" ".join(argv)):
                if want == "runtime-error":
                    with self.assertRaises(STError):
                        run_vplc(argv)
                    continue
                plc = run_vplc(argv)
                self.assertTrue(want)
                for name, text in want.items():
                    self.assertEqual(plc.get(name), value(text), name)

    def test_probe_header_comments_match(self):
        """探測程式開頭註解寫的虛擬 PLC 預期值也要正確(使用者在 IDE 裡只看得到這段)。"""
        md = read(CHECKLIST)
        for p in glob.glob(os.path.join(PROBES, "*.st")):
            src = read(p)
            m = re.search(r"虛擬 PLC[^:\n]*:([^\n]+)", src)
            pairs = re.findall(r"(\w+) = (-?[\w#.]+)", m.group(1)) if m else []
            rel = f"examples/hw_validation/{os.path.basename(p)}"
            cyc = re.search(rf"`plc-st run {re.escape(rel)} --cycles (\d+)", md)
            if not pairs or not cyc:
                continue
            plc = run_vplc(["run", rel, "--cycles", cyc.group(1)])
            for name, text in pairs:
                with self.subTest(file=rel, var=name):
                    self.assertEqual(plc.get(name), value(text))

    def test_probes_check_clean(self):
        for p in glob.glob(os.path.join(PROBES, "*.st")):
            with self.subTest(p):
                errs = [i for i in check(read(p)) if i.severity == "error"]
                self.assertEqual(errs, [])


class MatiecExpectations(unittest.TestCase):
    """清單上「matiec」行的數值 = matiec 實際結果(需先 tools/build_matiec.sh;CI differential job 會跑)。"""

    def test_values(self):
        import runner
        if not runner.available():
            self.skipTest("matiec 未建置(tools/build_matiec.sh)")
        exp = expectations(read(CHECKLIST), "matiec")
        self.assertGreaterEqual(len(exp), 9)
        for argv, want in exp:
            with self.subTest(" ".join(argv)):
                a = build_parser().parse_args(argv)
                st = re.sub(r"\(\*.*?\*\)", "", read(os.path.join(ROOT, a.file)), flags=re.S)  # matiec 只吃 latin-1
                if want == "compile-error":
                    with self.assertRaises(runner.MatiecError):
                        runner.run_matiec({"name": "hv", "st": st, "cycles": [{}], "observe": []})
                    continue
                case = {"name": "hv", "st": st, "cycles": [{}] * a.cycles, "observe": list(want)}
                got = runner.run_matiec(case)[-1]
                for name, text in want.items():
                    self.assertTrue(runner._same(got[name], value(text), 1e-6), f"{name}: matiec {got[name]} vs {text}")


class L5xArrayInit(unittest.TestCase):
    """D3-F1:基本型別陣列初值寫入 <Data><Array>;以前一律不輸出(匯入後全為 0)。"""

    def tag(self, src, name, aoi=False):
        root = ET.fromstring(export(src, "l5x"))
        tag = "LocalTag" if aoi else "Tag"
        return next(t for t in root.iter(tag) if t.get("Name") == name)

    def elems(self, t):
        arr = t.find("./*/Array")
        return arr, [(e.get("Index"), e.get("Value")) for e in arr.findall("Element")]

    def test_two_dim_row_major(self):
        t = self.tag("PROGRAM P VAR m : ARRAY[0..1, 0..2] OF INT := [1, 2, 3, 4, 5, 6]; END_VAR END_PROGRAM", "m")
        self.assertEqual(t.get("Dimensions"), "2 3")  # Tag 屬性維持空白分隔(M29,待實機 HV-R3)
        arr, el = self.elems(t)
        self.assertEqual((arr.get("DataType"), arr.get("Dimensions"), arr.get("Radix")), ("INT", "2,3", "Decimal"))
        self.assertEqual(el, [("[0,0]", "1"), ("[0,1]", "2"), ("[0,2]", "3"), ("[1,0]", "4"), ("[1,1]", "5"), ("[1,2]", "6")])

    def test_partial_repeat_and_types(self):
        src = ("PROGRAM P VAR a : ARRAY[0..4] OF DINT := [2(7), -3]; r : ARRAY[0..2] OF REAL := [1.5];"
               " t : ARRAY[0..1] OF TIME := [T#1s, T#250ms]; b : ARRAY[0..1] OF BOOL := [TRUE];"
               " w : ARRAY[0..1] OF UINT := [16#10, 5]; END_VAR END_PROGRAM")
        self.assertEqual(self.elems(self.tag(src, "a"))[1], [("[0]", "7"), ("[1]", "7"), ("[2]", "-3"), ("[3]", "0"), ("[4]", "0")])
        arr, el = self.elems(self.tag(src, "r"))
        self.assertEqual(arr.get("Radix"), "Float")
        self.assertEqual([v for _, v in el], ["1.5", "0.0", "0.0"])
        self.assertEqual([v for _, v in self.elems(self.tag(src, "t"))[1]], ["1000", "250"])
        self.assertEqual([v for _, v in self.elems(self.tag(src, "b"))[1]], ["1"] + ["0"] * 31)  # F2:Logix 的 BOOL 陣列長度是 32 的倍數
        self.assertEqual([v for _, v in self.elems(self.tag(src, "w"))[1]], ["16", "5"])

    def test_constant_array_now_exportable(self):
        t = self.tag("PROGRAM P VAR CONSTANT k : ARRAY[0..2] OF INT := [1, 2, 3]; END_VAR END_PROGRAM", "k")
        self.assertEqual(t.get("Constant"), "true")
        self.assertEqual([v for _, v in self.elems(t)[1]], ["1", "2", "3"])

    def test_non_literal_element_rejected(self):
        with self.assertRaisesRegex(STError, r"陣列 a 的初值 'x'"):
            export("PROGRAM P VAR a : ARRAY[0..1] OF INT := [1, x]; x : INT; END_VAR END_PROGRAM", "l5x")

    def test_out_of_range_element_rejected(self):
        with self.assertRaisesRegex(STError, "超出 Logix INT"):
            export("PROGRAM P VAR a : ARRAY[0..1] OF UINT := [1, 60000]; END_VAR END_PROGRAM", "l5x")

    def test_no_init_and_var_temp_unchanged(self):
        src = "PROGRAM P VAR a : ARRAY[0..1] OF INT; END_VAR VAR_TEMP b : ARRAY[0..1] OF INT := [4, 5]; END_VAR END_PROGRAM"
        out = export(src, "l5x")
        self.assertNotIn("<Array", out)  # VAR_TEMP 初值由本體開頭指派
        self.assertIn("b[0] := 4;", out)

    def test_aoi_local_array_default_data(self):
        t = self.tag(read(os.path.join(ROOT, "examples", "aoi_l5x.st")), "buf", aoi=True)
        arr, el = self.elems(t)
        self.assertEqual(t.find("DefaultData").get("Format"), "Decorated")
        self.assertEqual([v for _, v in el], ["1", "2", "3", "4"])

    def test_scalar_data_unchanged(self):
        t = self.tag("PROGRAM P VAR n : INT := 7; END_VAR END_PROGRAM", "n")
        self.assertEqual(t.find("Data/DataValue").get("Value"), "7")

    def test_probe_file_exports(self):
        out = export(read(os.path.join(PROBES, "l5x_arrays.st")), "l5x")
        self.assertIn("COP(m[0,0], m_copy[0,0], 6);", out)
        self.assertIn('Name="buf" TagType="Base" DataType="INT" Dimensions="5" Usage="InOut"', out)
        ET.fromstring(out)


class RockwellInitWarning(unittest.TestCase):
    """D3-F2:無法寫入 L5X 的初值(STRING、STRUCT、FB 實例)給 Rockwell 方言警告。"""

    SRC = ("TYPE Motor : STRUCT speed : INT; END_STRUCT END_TYPE\n"
           "PROGRAM P\nVAR\n s : STRING(20) := 'abc';\n m : Motor := (speed := 5);\n"
           " ms : ARRAY[0..1] OF Motor := [(speed := 1)];\n t : TON := (PT := T#5s);\n"
           " n : INT := 3;\n a : ARRAY[0..1] OF INT := [1, 2];\n w : WORD := 16#FF;\n e : STRING;\nEND_VAR\n"
           "VAR_TEMP tmp : STRING := 'x'; END_VAR\nEND_PROGRAM")

    def msgs(self, profile="rockwell"):
        return [(ln, m) for ln, m in dialect_issues(self.SRC, profile) if "not exported to L5X" in m]

    def test_warned(self):
        got = {m.split("initial value of ")[1].split(" ")[0]: ln for ln, m in self.msgs()}
        self.assertEqual(got, {"s": 4, "m": 5, "ms": 6, "t": 7})
        self.assertTrue(any("(Motor array)" in m for _, m in self.msgs()))
        self.assertTrue(all("S:FS" in m for _, m in self.msgs()))

    def test_other_profiles_silent(self):
        for p in ("codesys", "siemens-s7-1500", "mitsubishi", "omron", "iec"):
            with self.subTest(p):
                self.assertEqual(self.msgs(p), [])

    def test_check_profile_rockwell_reports(self):
        warns = [i.msg for i in check(self.SRC, profile="rockwell") if i.severity == "warning"]
        self.assertTrue(any("initial value of s (STRING)" in w for w in warns), warns)


class LogixTimerAdvice(unittest.TestCase):
    """D3-F3:Logix ST 的 TONR / TOFR / CTUD 需要 FBD_TIMER / FBD_COUNTER 標籤。"""

    def test_messages(self):
        src = "PROGRAM P VAR t : TON; f : TOF; c : CTU; END_VAR END_PROGRAM"
        msgs = " ".join(m for _, m in dialect_issues(src, "rockwell"))
        self.assertIn("FBD_TIMER tag with the TONR", msgs)
        self.assertIn("FBD_TIMER tag with the TOFR", msgs)
        self.assertIn("FBD_COUNTER tag with the CTUD", msgs)
        self.assertNotIn("use a TIMER tag", msgs)


class ManualLinks(unittest.TestCase):
    def test_manual_points_to_checklist_and_pack(self):
        man = read(os.path.join(ROOT, "docs", "user_manual.md"))
        self.assertIn("docs/hardware_validation_checklist.md", man)
        self.assertIn("tools/hw_pack.py", man)
        n = len(re.findall(r"^- \[[ x]\] \*\*HV-", read(CHECKLIST), re.M))
        self.assertIn(f"{n} 項", man)


if __name__ == "__main__":
    unittest.main()
