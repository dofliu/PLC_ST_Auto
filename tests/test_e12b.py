"""E12b:大型多軸範例(四柱同步升降平台)在 Web UI「產生」頁多 POU 工作區可一鍵載入、逐一驗證、合併。

- 範例檔 `plc_st/samples/workspace_lift4.json` 由 `tools/build_samples.py` 從 `examples/multiaxis/` 組成(lift4_ws.json 的三個 POU
  與情境 + 機架組態 rack.json + 點位表 lift4.csv),隨套件安裝,兩者必須一致。
- `GET /api/workspace/examples`(「載入範例」選單)、`GET /api/workspace/example/<id>`;`GET /api/workspace/example` 仍是儲槽轉送站。
- `/api/workspace/verify` 的情境摘要多了模擬時間 `t_ms`、快轉統計 `fast_forward`、設備回授 `feedback = {rules, fires}`
  (UI 的 POU 結果列顯示「🔌 回授 21 條」「⏩ 模擬 5 h 1 min 49 s」)。
- 依 UI 的順序(已驗證 POU 的程式碼 trim 後以空白行相接)逐一驗證三個 POU,合併結果與 `examples/multiaxis/lift4.st` 逐字相同;
  範例附的機架與點位表 + 合併程式 → 52 個 I/O 全部綁定。瀏覽器完整走查見 `tests/ui_e12b.js`。
- 手冊第 15 節「綜合演練:大型多軸範例」、README、CI、安裝檢查。"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

from plc_st.web import INDEX_HTML, WS_EXAMPLE, WS_EXAMPLES, handle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_samples  # noqa: E402

EX = os.path.join(ROOT, "examples", "multiaxis")


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def _ex(name):
    return _read("examples", "multiaxis", name)


def _cli(args, cwd):
    from plc_st.cli import main
    out, err, old = io.StringIO(), io.StringIO(), os.getcwd()
    os.chdir(cwd)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(args)
    finally:
        os.chdir(old)
    return code, out.getvalue(), err.getvalue()


def get(path):
    return handle("GET", path, {}, None)


def post(path, body):
    return handle("POST", path, body, None)


def errors(issues):
    return [i for i in issues if i["severity"] == "error"]


class Sample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(WS_EXAMPLES["lift4"], encoding="utf-8") as f:
            cls.text = f.read()
        cls.ex = json.loads(cls.text)

    def test_in_sync_with_examples(self):
        self.assertEqual(self.text, build_samples.render(build_samples.build_lift4()),
                         "plc_st/samples/workspace_lift4.json 與 examples/multiaxis/ 不一致:執行 python tools/build_samples.py")
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_samples.py"), "--check"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("workspace_lift4.json 一致", out.stdout)

    def test_content(self):
        ex = self.ex
        self.assertEqual((ex["id"], ex["name"], ex["profile"], ex["max_rounds"]), ("lift4", "四柱同步升降平台", "siemens-s7-1200", 3))
        self.assertEqual([(p["kind"], p["name"]) for p in ex["pous"]],
                         [("type", "E_AxisState"), ("fb", "FB_Axis"), ("program", "Lift4")])
        for p, f in zip(ex["pous"], ("types.st", "fb_axis.st", "main.st")):
            self.assertEqual(p["code"], _ex(f), f)  # 既有程式碼原樣(只驗證,不需 LLM)
            self.assertNotIn("requirement", p)      # 多軸範例沒有 LLM 需求版(待金鑰時另行撰寫)
        self.assertNotIn("scenario", ex["pous"][0])
        self.assertEqual(ex["pous"][1]["scenario"], _ex("fb_axis.unit.json"))
        self.assertEqual(ex["pous"][2]["scenario"], _ex("lift4.scenario.json"))
        self.assertEqual(ex["rack"], json.loads(_ex("rack.json")))
        self.assertEqual(ex["tags_csv"], _ex("lift4.csv"))
        self.assertEqual(len(ex["tags_csv"].strip().split("\n")) - 1, 52)
        for f in ex["files"]:
            self.assertTrue(os.path.exists(os.path.join(ROOT, f)), f)
        self.assertIn("自行撰寫的匿名設備", ex["description"])

    def test_tank_sample_has_id(self):
        with open(WS_EXAMPLE, encoding="utf-8") as f:
            tank = json.load(f)
        self.assertEqual((tank["id"], tank["name"]), ("tank", "儲槽轉送站"))
        self.assertEqual(list(WS_EXAMPLES), ["tank", "lift4", "geothermal"])
        self.assertEqual(WS_EXAMPLES["tank"], WS_EXAMPLE)


class ExampleApi(unittest.TestCase):
    def test_list(self):
        st, lst = get("/api/workspace/examples")
        self.assertEqual(st, 200)
        self.assertEqual([(e["id"], e["name"], e["rack"], e["tags"], e["spec"]) for e in lst],
                         [("tank", "儲槽轉送站", False, False, False), ("lift4", "四柱同步升降平台", True, True, False),
                          ("geothermal", "小型地熱輔機(依控制規格)", True, True, True)])
        self.assertEqual([p["name"] for p in lst[1]["pous"]], ["E_AxisState", "FB_Axis", "Lift4"])
        self.assertTrue(all(e["description"] and e["profile"] == "siemens-s7-1200" for e in lst))
        self.assertNotIn("code", json.dumps(lst))  # 清單只有摘要,不帶程式碼

    def test_get_by_id(self):
        st, tank = get("/api/workspace/example")
        self.assertEqual(st, 200)
        self.assertEqual(get("/api/workspace/example/tank"), (200, tank))  # 預設仍是儲槽轉送站(E8b 相容)
        st, lift = get("/api/workspace/example/lift4")
        self.assertEqual(st, 200)
        with open(WS_EXAMPLES["lift4"], encoding="utf-8") as f:
            self.assertEqual(lift, json.load(f))

    def test_unknown_id(self):
        for bad in ("nope", "..", "../../etc/passwd", "lift4.json", "", "LIFT4"):
            st, r = get("/api/workspace/example/" + bad)
            self.assertEqual(st, 404, bad)
            self.assertIn("available: tank, lift4", r["error"])


class VerifyChain(unittest.TestCase):
    """依 UI 的順序逐一驗證三個 POU(/api/workspace/verify),再合併(/api/workspace/merge)。"""

    @classmethod
    def setUpClass(cls):
        cls.ex = get("/api/workspace/example/lift4")[1]
        cls.res, verified = [], []
        for p in cls.ex["pous"]:
            st, r = post("/api/workspace/verify", {"kind": p["kind"], "name": p["name"], "code": p["code"],
                                                   "verified": "\n\n".join(verified), "scenario": p.get("scenario", ""),
                                                   "profile": cls.ex["profile"]})
            assert st == 200, r
            cls.res.append(r)
            verified.append(r["code"].strip())
        cls.merge = post("/api/workspace/merge", {"pous": [{"name": p["name"], "code": r["code"]} for p, r in zip(cls.ex["pous"], cls.res)],
                                                  "profile": cls.ex["profile"]})

    def test_all_verified(self):
        for p, r in zip(self.ex["pous"], self.res):
            self.assertEqual(errors(r["issues"]), [], p["name"])
            self.assertFalse([i for i in r["issues"] if i["msg"].startswith(("safety:", "hw:"))], p["name"])
        self.assertIsNone(self.res[0]["scenario"])  # TYPE 沒有情境

    def test_fb_unit_summary(self):
        sc = self.res[1]["scenario"]
        self.assertTrue(sc["passed"], sc["failures"])
        self.assertEqual((sc["steps"], sc["coverage"]["covered"], sc["coverage"]["total"]), (14, 9, 9))
        self.assertEqual(sc["feedback"]["rules"], 5)
        self.assertGreater(sc["feedback"]["fires"], 10)
        self.assertEqual(sc["t_ms"], 31800)
        self.assertLess(sc["fast_forward"]["cycles"], 10000)  # 短情境:UI 不顯示 ⏩
        self.assertIn("MoveTimeout : TIME := T#10s", self.res[1]["interface"])

    def test_program_integration_summary(self):
        sc = self.res[2]["scenario"]
        self.assertTrue(sc["passed"], sc["failures"])
        self.assertEqual((sc["steps"], sc["coverage"]["covered"], sc["coverage"]["total"]), (38, 14, 14))
        self.assertEqual(sc["feedback"]["rules"], 21)
        self.assertGreater(sc["feedback"]["fires"], 100)
        ff = sc["fast_forward"]
        self.assertTrue(ff["enabled"])
        self.assertEqual(ff["cycles"], 181091)
        self.assertEqual(sc["t_ms"], ff["cycles"] * 100)  # 掃描週期 100 ms
        self.assertEqual(sc["t_ms"], (5 * 3600 + 60 + 49) * 1000 + 100)  # UI 顯示「⏩ 模擬 5 h 1 min 49 s」
        self.assertGreater(ff["skipped"] / ff["cycles"], 0.99)

    def test_merge_equals_lift4(self):
        st, m = self.merge
        self.assertEqual(st, 200, m)
        self.assertEqual(m["code"], _ex("lift4.st"))  # UI 合併 = CLI plc-st workspace 的輸出
        self.assertEqual(errors(m["issues"]), [])
        self.assertEqual([(p["kind"], p["name"] or ", ".join(p["names"]), p["line"]) for p in m["pous"]],  # UI 位置晶片
                         [("type", "E_AxisState, E_Seq", 3), ("fb", "FB_Axis", 17), ("program", "Lift4", 152)])
        self.assertEqual(len(m["code"].rstrip("\n").split("\n")), 360)  # UI「合併 360 行」

    def test_rack_and_tags_bind_merged_program(self):
        """範例附的機架與點位表 + 合併後程式 → 機架卡片「已綁定 52 / 62」、沒有問題。"""
        st, j = post("/api/hw/rack", {"rack": self.ex["rack"], "csv": self.ex["tags_csv"], "code": self.merge[1]["code"],
                                      "profile": self.ex["profile"]})
        self.assertEqual(st, 200, j)
        self.assertEqual(j["bound"], 52)
        self.assertEqual(len(j["channels"]), 62)
        self.assertEqual(j["rack"]["issues"], [])
        self.assertFalse(j["mismatch"])

    def test_manual_exercise_unit_scenario_catches_broken_fb(self):
        """手冊 15.1 的練習:FB_Axis 的看門狗逾時失效 → 單元情境在「煞車放不開」步驟失敗(FB 分頁 ✘),Lift4 不會被處理。"""
        p = self.ex["pous"][1]
        old = "  IF tWd.Q OR swFault"
        self.assertEqual(p["code"].count(old), 1, "fb_axis.st 改了,請同步這個測試")
        st, r = post("/api/workspace/verify", {"kind": "fb", "name": "FB_Axis", "code": p["code"].replace(old, "  IF FALSE AND tWd.Q OR swFault"),
                                               "verified": self.res[0]["code"].strip(), "scenario": p["scenario"],
                                               "profile": self.ex["profile"]})
        self.assertEqual(st, 200, r)
        self.assertFalse(r["scenario"]["passed"])
        msgs = [i["msg"] for i in errors(r["issues"])]
        self.assertTrue(msgs and all(m.startswith("scenario step 故障:煞車放不開") for m in msgs[:3]), msgs[:3])

    def test_scenario_summary_without_feedback(self):
        """沒有設備回授規則的情境:摘要沒有 feedback 欄位(UI 不顯示 🔌),仍有 t_ms / fast_forward。"""
        st, r = post("/api/workspace/verify", {"kind": "fb", "name": "FB_L", "profile": "iec",
                                               "code": "FUNCTION_BLOCK FB_L\nVAR_INPUT s : BOOL; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\n"
                                                       "q := s;\nEND_FUNCTION_BLOCK\n",
                                               "scenario": '{"steps": [{"set": {"s": true}, "ms": 200, "expect": {"q": true}}]}'})
        self.assertEqual(st, 200, r)
        sc = r["scenario"]
        self.assertTrue(sc["passed"])
        self.assertNotIn("feedback", sc)
        self.assertEqual(sc["t_ms"], 200)
        self.assertIn("cycles", sc["fast_forward"])


class Page(unittest.TestCase):
    """index.html:範例選單(選項 = WS_EXAMPLES,順序相同)、載入 API、結果列徽章(行為由 tests/ui_e12b.js 驗證)。"""

    @classmethod
    def setUpClass(cls):
        with open(INDEX_HTML, encoding="utf-8") as f:
            cls.html = f.read()

    def test_selector_matches_examples(self):
        sel = re.search(r'<select id="wsexsel".*?</select>', self.html, re.S)
        self.assertTrue(sel, "index.html 缺少範例選單 #wsexsel")
        self.assertEqual(re.findall(r'<option value="(\w+)"', sel.group(0)), list(WS_EXAMPLES))
        self.assertIn('id="wsexbtn"', self.html)
        self.assertIn("/api/workspace/example/", self.html)

    def test_result_badges_and_apply(self):
        for needle in ('id="wsfbres"', 'id="wsffres"', "rkSetCfg(rkClone(ex.rack))", "ex.tags_csv", "「模擬」頁機架組態"):
            self.assertIn(needle, self.html)


class DocsAndTooling(unittest.TestCase):
    def test_ci_and_install_check(self):
        self.assertIn("node tests/ui_e12b.js", _read(".github", "workflows", "ci.yml"))
        self.assertIn("/api/workspace/example/lift4", _read("tools", "check_install.py"))
        self.assertIn("workspace_lift4.json", _read("tools", "build_samples.py"))

    def test_manual_chapter(self):
        man = _read("docs", "user_manual.md")
        m = re.search(r"\n## 15\. 綜合演練:大型多軸範例(.*?)\n## 16\. ", man, re.S)
        self.assertTrue(m, "手冊缺少「## 15. 綜合演練:大型多軸範例」")
        ch = m.group(1)
        # 目錄連結(F1b 起目錄由 tools/manual_toc.py 依完整標題產生)
        self.assertIn("[綜合演練:大型多軸範例(四柱同步升降平台)](#15-綜合演練大型多軸範例四柱同步升降平台)", man)
        self.assertIn("## 18. 附錄:檔案格式與快捷鍵", man)
        self.assertIn("[18.2](#182-情境-json)", man)
        for img in re.findall(r"\]\((screenshots/[\w./-]+\.png)\)", ch):
            self.assertTrue(os.path.exists(os.path.join(ROOT, "docs", img)), img)
        self.assertGreaterEqual(len(re.findall(r"\]\((screenshots/e12b/[\w./-]+\.png)\)", ch)), 4)
        for word in ("四柱同步升降平台", "載入範例", "逐一產生 / 驗證", "CASE 14/14", "⏩", "已綁定 52 / 62", "SCL", "現場假設"):
            self.assertIn(word, ch)
        # 章節「指令列對照」的 plc-st 指令依序實際執行(在暫存資料夾;examples/ 路徑換成 repo 內的檔案),全部 exit 0
        cmds = re.findall(r"^plc-st (.+)$", ch, re.M)
        self.assertEqual(len(cmds), 5, cmds)
        with tempfile.TemporaryDirectory() as d:
            for line in cmds:
                args = [os.path.join(ROOT, a) if a.startswith("examples/") else a for a in line.split()]
                with self.subTest(line):
                    code, out, err = _cli(args, d)
                    self.assertEqual(code, 0, out[-500:] + err[-500:])
                    if line.startswith("workspace"):
                        self.assertIn("[2/3] ✔ FUNCTION_BLOCK FB_Axis(既有程式)· check 0 error / 0 warning · 單元情境 PASS 14/14 · CASE 9/9(100%)", out + err)
                        self.assertIn("工作區完成:3 個 POU 已驗證,合併 360 行 → lift4.st", out + err)
                        self.assertIn("工作區完成:3 個 POU 已驗證,合併 360 行 → lift4.st", ch)
                    if line.startswith("test"):
                        self.assertIn("CASE 覆蓋率 14/14 個標籤(100%)", out)
                    if line.startswith("hw check"):
                        self.assertIn("交叉檢查:沒有問題", out)
            with open(os.path.join(d, "lift4.st"), encoding="utf-8") as f:
                self.assertEqual(f.read(), _ex("lift4.st"))
            self.assertTrue(os.path.getsize(os.path.join(d, "lift4.scl")) > 10000)
            self.assertTrue(os.path.getsize(os.path.join(d, "lift4_tags.xlsx")) > 1000)

    def test_readme(self):
        readme = _read("README.md")
        self.assertIn("E12b", readme)
        self.assertIn("四柱同步升降平台", readme)


if __name__ == "__main__":
    unittest.main()
