"""D2:使用者操作手冊 docs/user_manual.md 的文件測試,以及撰寫手冊時發現並修正的缺陷。

- 手冊引用的截圖都存在、D2 截圖都有被引用。
- 手冊程式碼區塊裡每一行 `plc-st …` 指令都能被 CLI parser 解析(旗標寫錯就失敗)。
- 手冊第 12 節的指令列流程(BM-02)實際執行,輸出與手冊摘錄一致。
- D2-F1:產生頁情境與點位表/需求不相干時略過情境驗證(UI 規則存在;行為由 tests/ui_d2.js 驗證)。
- D2-F2:`END_IF` 等複合敘述結尾缺 ';' → 可攜性警告(matiec/OpenPLC 拒絕)。
"""
import contextlib
import glob
import io
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from plc_st.checker import check
from plc_st.cli import build_parser, main
from plc_st.dialect import dialect_issues

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DOCS = os.path.join(ROOT, "docs")
MANUAL = os.path.join(DOCS, "user_manual.md")
BM02 = os.path.join(ROOT, "plc_st", "benchmark_tasks", "02_fwd_rev_interlock")
sys.path.insert(0, os.path.join(ROOT, "tests", "differential"))
from runner import matiec_home  # noqa: E402

try:
    import lxml  # noqa: F401
    HAVE_LXML = True
except ImportError:
    HAVE_LXML = False


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def code_blocks(md):
    return re.findall(r"```[^\n]*\n(.*?)```", md, re.S)


def manual_commands(md):
    """程式碼區塊中以 plc-st 開頭的指令行(去掉行尾註解)。"""
    out = []
    for blk in code_blocks(md):
        for line in blk.splitlines():
            line = line.strip()
            if line.startswith("plc-st "):
                out.append(re.sub(r"\s+#.*$", "", line))
    return out


def run_cli(args, cwd):
    out, err = io.StringIO(), io.StringIO()
    old = os.getcwd()
    os.chdir(cwd)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(args)
    finally:
        os.chdir(old)
    return code, out.getvalue(), err.getvalue()


class Manual(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.md = read(MANUAL)

    def test_images_exist_and_all_d2_shots_used(self):
        refs = re.findall(r"\]\((screenshots/[^)]+)\)", self.md) + re.findall(r'src="(screenshots/[^"]+)"', self.md)
        self.assertGreaterEqual(len(refs), 13)
        for r in refs:
            self.assertTrue(os.path.isfile(os.path.join(DOCS, r)), r)
        shots = {os.path.relpath(p, DOCS).replace(os.sep, "/") for p in glob.glob(os.path.join(DOCS, "screenshots", "D2", "*.png"))}
        self.assertEqual(shots - set(refs), set(), "D2 截圖沒有被手冊引用")

    def test_sections_cover_full_flow(self):
        for h in ("安裝與啟動", "需求與點位表", "設定 LLM", "產生 ST", "靜態檢查", "模擬", "情境測試", "匯出", "疑難排解"):
            self.assertRegex(self.md, rf"\n## \d+\. [^\n]*{h}", h)
        # 安全提醒與截圖來源說明不能被刪掉
        self.assertIn("尚未在任何實體 PLC 上驗證", self.md)
        self.assertIn("demo-fixed-reply", self.md)

    def test_every_manual_command_parses(self):
        cmds = manual_commands(self.md)
        self.assertGreaterEqual(len(cmds), 20)
        subs = set()
        for c in cmds:
            args = shlex.split(c)[1:]
            if args == ["--version"]:
                continue
            with self.subTest(cmd=c):
                with contextlib.redirect_stderr(io.StringIO()):
                    a = build_parser().parse_args(args)
                subs.add(a.cmd)
        # 手冊涵蓋主要子指令
        self.assertLessEqual({"tags", "generate", "check", "run", "test", "export", "index", "search",
                              "bench", "eval", "serve"}, subs)

    def test_manual_links_to_existing_files(self):
        for p in re.findall(r"`((?:docs|tests|tools|plc_st|examples)/[\w./-]+)`", self.md):
            if p.endswith("hardware_validation_checklist.md"):  # D3 產出,手冊已註明「發布前整理」
                continue
            if "*" in p:
                self.assertTrue(glob.glob(os.path.join(ROOT, p)), p)
            else:
                self.assertTrue(os.path.exists(os.path.join(ROOT, p.rstrip("/"))), p)


class CliWalkthrough(unittest.TestCase):
    """手冊第 12 節:以 BM-02 檔案實際執行指令列流程。"""

    @classmethod
    def setUpClass(cls):
        cls.md = read(MANUAL)
        cls.tmp = tempfile.mkdtemp()
        shutil.copy(os.path.join(BM02, "requirement.md"), os.path.join(cls.tmp, "req.md"))
        for f in ("points.csv", "scenario.json"):
            shutil.copy(os.path.join(BM02, f), cls.tmp)
        shutil.copy(os.path.join(BM02, "reference.st"), os.path.join(cls.tmp, "main.st"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def cli(self, line):
        return run_cli(shlex.split(line)[1:], self.tmp)

    def test_tags_to_var(self):
        code, out, _ = self.cli("plc-st tags points.csv")
        self.assertEqual(code, 0)
        self.assertIn("  fwd_btn : BOOL; (* 正轉按鈕 *)", out)
        self.assertIn("  fwd_btn : BOOL; (* 正轉按鈕 *)", self.md)

    def test_generate_mock_offline(self):
        code, _, err = self.cli("plc-st generate @req.md --tags points.csv --provider mock -o mock.st")
        self.assertEqual(code, 0, err)
        self.assertIn("auto-repair used 1 round(s)", err)
        self.assertEqual(run_cli(["check", "mock.st"], self.tmp)[0], 0)

    def test_check_and_rockwell_warnings(self):
        self.assertEqual(self.cli("plc-st check main.st")[0], 0)
        code, out, err = self.cli("plc-st check main.st --profile rockwell")
        self.assertEqual(code, 0)
        txt = out + err
        for line in ("warning: line 13: dialect: Logix has no IEC TOF block; use a TIMER tag with the TOFR instruction",
                     "warning: line 16: dialect: Logix has no T# literal; use DINT milliseconds"):
            self.assertIn(line, txt)
            self.assertIn(line, self.md)

    def test_run_trace(self):
        code, out, _ = self.cli("plc-st run main.st --cycles 6 --scan-ms 100 --at 1:fwd_btn=true --at 3:fwd_btn=false")
        self.assertEqual(code, 0)
        rows = out.strip().splitlines()
        self.assertEqual(rows[0], "cycle,time_ms,fwd_btn,rev_btn,stop,fwd,rev,wait_lamp")
        for r in rows[:5]:
            self.assertIn(r, self.md)
        self.assertTrue(rows[-1].endswith(",True,False,False"))  # 放開後自保持

    def test_scenario_pass(self):
        code, out, _ = self.cli("plc-st test main.st scenario.json")
        self.assertEqual((code, out.strip()), (0, "PASS"))

    def test_exports(self):
        line = "plc-st export main.st --format plcopen --validate -o main.xml"
        if not HAVE_LXML:
            line = line.replace(" --validate", "")
        code, out, err = self.cli(line)
        self.assertEqual(code, 0, err)
        if HAVE_LXML:
            self.assertIn("schema: OK (PLCopen TC6 v2.01)", out + err)
        self.assertIn('pou name="FwdRevInterlock"', read(os.path.join(self.tmp, "main.xml")))
        self.assertEqual(self.cli("plc-st export main.st --format scl -o main.scl")[0], 0)
        self.assertIn("ORGANIZATION_BLOCK", read(os.path.join(self.tmp, "main.scl")))
        self.assertEqual(self.cli("plc-st export main.st --format l5x -o main.L5X")[0], 0)
        self.assertIn('TargetType="Program"', read(os.path.join(self.tmp, "main.L5X")))

    def test_tag_exports(self):
        code, out, err = self.cli("plc-st tags points.csv --format tia -o tags.xlsx")
        self.assertEqual(code, 0, err)
        self.assertIn("wrote tags.xlsx (2042 bytes, 6 warnings)", out + err)
        with open(os.path.join(self.tmp, "tags.xlsx"), "rb") as f:
            self.assertEqual(f.read(2), b"PK")
        code, _, err = self.cli("plc-st tags points.csv --format logix --logix-slots I=1,Q=2 -o tags.csv")
        self.assertEqual(code, 0, err)

    def test_rag_index_and_search(self):
        idx = os.path.join(self.tmp, "docs.idx.json")
        code, out, _ = run_cli(["index", os.path.join(ROOT, "examples", "docs"), "-o", idx], self.tmp)
        self.assertEqual(code, 0)
        code, out, _ = run_cli(["search", idx, "TON 計時器", "--top-k", "1"], self.tmp)
        self.assertIn("ton_usage.md", out)

    def test_bench_bm02(self):
        code, out, _ = run_cli(["bench", "--tasks", "BM-02"] + ([] if HAVE_LXML else ["--no-xsd"]), self.tmp)
        self.assertEqual(code, 0)
        self.assertIn("PASS  BM-02  馬達正逆轉互鎖 + 換向停頓時間", out)


class UiScenarioGuard(unittest.TestCase):
    """D2-F1:規則在 index.html,行為由 tests/ui_d2.js(D2-04~D2-08、D2-17~D2-19)驗證。"""

    def test_rule_present_and_used(self):
        html = read(os.path.join(ROOT, "plc_st", "web", "index.html"))
        self.assertIn("function scnMismatch()", html)
        self.assertRegex(html, r"const mm=scnMismatch\(\)")
        self.assertIn("if(mm)body.scenario=''", html)


GPT5MINI_STYLE = """PROGRAM P
VAR_INPUT a : BOOL; END_VAR
VAR_OUTPUT q : BOOL; n : INT; END_VAR
VAR i : INT; END_VAR
IF a THEN
  q := TRUE;
END_IF
CASE n OF
  1: n := 2;
END_CASE
FOR i := 1 TO 2 DO
  n := n + 1;
END_FOR
WHILE n > 10 DO
  n := n - 1;
END_WHILE
REPEAT
  n := n + 1;
UNTIL n > 0
END_REPEAT
END_PROGRAM
"""


class MissingSemicolon(unittest.TestCase):
    """D2-F2:複合敘述結尾缺 ';'。"""

    def warns(self, src, profile="iec"):
        return [(ln, m) for ln, m in dialect_issues(src, profile) if "without ';'" in m]

    def test_each_compound_statement_warns_with_line(self):
        w = self.warns(GPT5MINI_STYLE)
        self.assertEqual([(ln, m.split()[0]) for ln, m in w],
                         [(7, "END_IF"), (10, "END_CASE"), (13, "END_FOR"), (16, "END_WHILE"), (20, "END_REPEAT")])
        self.assertIn("matiec/OpenPLC rejects it", w[0][1])
        self.assertIn("write END_IF;", w[0][1])

    def test_terminated_statements_do_not_warn(self):
        src = re.sub(r"(END_IF|END_CASE|END_FOR|END_WHILE|END_REPEAT)\n", r"\1;\n", GPT5MINI_STYLE)
        self.assertEqual(self.warns(src), [])
        # 註解夾在中間、同一行、巢狀
        self.assertEqual(self.warns("PROGRAM P\nVAR a : BOOL; END_VAR\nIF a THEN IF a THEN a := FALSE; END_IF; END_IF (* x *) ;\nEND_PROGRAM\n"), [])

    def test_nested_inner_missing(self):
        src = "PROGRAM P\nVAR a : BOOL; END_VAR\nIF a THEN\n  IF a THEN a := FALSE; END_IF\nEND_IF;\nEND_PROGRAM\n"
        self.assertEqual([ln for ln, _ in self.warns(src)], [4])

    def test_keyword_in_string_or_comment_ignored(self):
        src = "PROGRAM P\nVAR s : STRING; END_VAR\ns := 'END_IF';\n(* END_FOR *)\nEND_PROGRAM\n"
        self.assertEqual(self.warns(src), [])

    def test_check_reports_warning_on_all_profiles_but_no_error(self):
        for prof in ("iec", "codesys", "siemens-s7-1200", "rockwell", "mitsubishi", "omron"):
            iss = check(GPT5MINI_STYLE, prof)
            self.assertFalse([i for i in iss if i.severity == "error"], prof)
            self.assertEqual(sum("without ';'" in i.msg for i in iss), 5, prof)

    def test_examples_and_benchmark_have_no_warning(self):
        files = glob.glob(os.path.join(ROOT, "examples", "*.st")) + \
            glob.glob(os.path.join(ROOT, "plc_st", "benchmark_tasks", "*", "reference.st"))
        self.assertGreaterEqual(len(files), 50)
        for f in files:
            self.assertEqual(self.warns(read(f)), [], os.path.relpath(f, ROOT))

    @unittest.skipUnless(matiec_home(), "matiec 未建置(tools/build_matiec.sh)")
    def test_matiec_agrees(self):
        """有警告的寫法 matiec 編譯失敗;補上分號後成功。"""
        home = matiec_home()
        cfg = ("\nCONFIGURATION C RESOURCE R ON PLC TASK t(INTERVAL := T#100ms, PRIORITY := 0); "
               "PROGRAM i WITH t : P; END_RESOURCE END_CONFIGURATION\n")
        fixed = re.sub(r"(END_IF|END_CASE|END_FOR|END_WHILE|END_REPEAT)\n", r"\1;\n", GPT5MINI_STYLE)
        for src, want_ok in ((GPT5MINI_STYLE, False), (fixed, True)):
            with tempfile.TemporaryDirectory() as tmp:
                with open(os.path.join(tmp, "p.st"), "w") as f:
                    f.write(src + cfg)
                r = subprocess.run([os.path.join(home, "iec2c"), "-I", os.path.join(home, "lib"), "p.st"],
                                   cwd=tmp, capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode == 0, want_ok, r.stderr[-400:])
                if not want_ok:
                    self.assertIn("';' missing at the end of statement", r.stderr + r.stdout)


if __name__ == "__main__":
    unittest.main()
