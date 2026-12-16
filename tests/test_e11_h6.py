"""E11 H6:S7-1200 機型與模組的整合驗收(H1–H5 串起來)與使用手冊「選擇機型與模組」章節。

手冊範例 `examples/rack/mixer_1215c/`(加熱攪拌槽,自行撰寫):**非示範機架** CPU 1215C DC/DC/DC + 訊號板 SB 1231 AI1 +
插槽 2 SM 1223 DI8/DQ8,補 H 系列尚未涵蓋的組合 ——
1. 型錄 / 組態(H1 / H2):45 個通道、CPU 內建 AQ(%QW64)、訊號板類比(%IW80)、SM 1223 數位混合模組,位址依據都是手冊
2. 點位表交叉檢查:正確的 0 個問題;`mixer_mistakes.csv` 四種錯誤(通道不存在、同一通道、類比對不齊、不在模組上)
3. 程式:0 個 hw: / safety: 警告、4 項現場假設;綁定 11 個通道(H3)
4. 類比(H4):情境以工程值 / 訊號值 / 下溢 / 上溢寫入,量程寫在情境或由機架組態取得(SB 類比與 CPU 內建 AQ)
5. **IEC 定址的點位表與程式**(`%IW40` = 位元組 80):交叉檢查、綁定、類比量程、TIA 標籤表依機架與 S7 定址的結果完全相同
6. 匯出(H5):TIA 標籤表依機架(類比註解、沒有位址的 BOOL 依序配置到 CPU 內建通道)、`hw sheet`(訊號板 0–20 mA 下溢、
   CPU 內建 AQ 限制為 0)、匯出頁摘要;Web API 同一套結果
7. 範例工具支援子資料夾(`tools/ci_examples.py`、`tools/hw_pack.py`)
8. 手冊第 10 節(原第 10–15 節順延為 11–16):流程五個步驟、截圖與範例檔都存在、目錄連結、章節裡的指令都能執行
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from plc_st import rack as R  # noqa: E402
from plc_st.assumptions import extract  # noqa: E402
from plc_st.checker import check  # noqa: E402
from plc_st.cli import main as cli_main  # noqa: E402
from plc_st.parser import parse  # noqa: E402
from plc_st.scenario import run_scenario  # noqa: E402
from plc_st.tagexport import export_tags  # noqa: E402
from plc_st.web import handle  # noqa: E402
from test_e11_h5 import tags_sheet  # noqa: E402

EX = os.path.join(ROOT, "examples", "rack", "mixer_1215c")
RACK = os.path.join(EX, "rack.json")
MANUAL = os.path.join(ROOT, "docs", "user_manual.md")
SHOTS = os.path.join(ROOT, "docs", "screenshots", "e11_h6")


def _read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


def _ex(name):
    return _read(EX, name)


def _cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_main(list(args))
    return code, out.getvalue(), err.getvalue()


def to_iec(text):
    """S7 位元組定址 → IEC 定址(位元 %I0.0 → %IX0.0、字 %IW80 → %IW40),給「IEC 定址的點位表 / 程式」用。"""
    text = re.sub(r"%([IQ])(\d+)\.(\d+)", r"%\1X\2.\3", text)
    return re.sub(r"%([IQ])W(\d+)", lambda m: f"%{m[1]}W{int(m[2]) // 2}", text)


def _strip_bool_addresses(csv_text):
    """點位表裡 BOOL 點位的位址清空(類比點保留),模擬「先列點位、位址交給機架配置」。"""
    out = []
    for i, line in enumerate(csv_text.splitlines()):
        cells = line.split(",")
        if i and cells[1] == "BOOL":
            cells[-1] = ""
        out.append(",".join(cells))
    return "\n".join(out) + "\n"


class Example(unittest.TestCase):
    """非示範機架:CPU 1215C + SB 1231 AI1 + SM 1223 DI8/DQ8。"""

    @classmethod
    def setUpClass(cls):
        cls.rack = R.build(_read(RACK))

    def test_config_clean_and_channels(self):
        s = self.rack.summary()
        self.assertEqual(s["issues"], [])
        self.assertEqual(s["totals"], {"DI": 22, "DQ": 18, "AI": 3, "AQ": 2})
        self.assertEqual(s["bus"], {"used_ma": 200, "available_ma": 1600})  # SB 1231 AI1 55 mA + SM 1223 DI8/DQ8 145 mA
        self.assertEqual(len(self.rack.channels), 45)
        rows = {(r["place"], r["kind"]): (r["first"], r["last"], r["basis"]) for p in s["places"] for r in p["rows"]}
        self.assertEqual(rows[("cpu", "AQ")], ("%QW64", "%QW66", "手冊"))  # CPU 內建 AQ(1215C / 1217C 才有)
        self.assertEqual(rows[("sb", "AI")], ("%IW80", "%IW80", "手冊"))  # 訊號板類比
        self.assertEqual(rows[(2, "DI")], ("%I8.0", "%I8.7", "手冊"))
        self.assertEqual(rows[(2, "DQ")], ("%Q8.0", "%Q8.7", "手冊"))
        self.assertEqual({b for b in (v[2] for v in rows.values())}, {"手冊"}, "這個組合的位址全部是手冊數字(沒有推定)")

    def test_analog_config(self):
        an = {c["id"]: c["analog"] for c in self.rack.channels if c.get("analog")}
        self.assertEqual(sorted(an), ["cpu:AI.0", "cpu:AI.1", "cpu:AQ.0", "cpu:AQ.1", "sb:AI.0"])
        self.assertEqual((an["cpu:AI.0"]["range"], an["cpu:AI.0"]["scale"], an["cpu:AI.0"]["scale_unit"]), ("0-10V", [0, 150], "°C"))
        self.assertEqual((an["sb:AI.0"]["range"], an["sb:AI.0"]["scale"], an["sb:AI.0"]["scale_unit"]), ("0-20mA", [0, 20], "m³/h"))
        self.assertEqual((an["cpu:AQ.0"]["range"], an["cpu:AQ.0"]["scale"]), ("0-20mA", [0, 1500]))
        self.assertIsNone(an["sb:AI.0"].get("wire_break_below"), "0–20 mA 沒有斷線偵測")
        self.assertTrue(an["cpu:AI.0"]["configured"])
        self.assertFalse(an["cpu:AI.1"]["configured"], "沒寫在組態的通道 = 型錄預設量程")

    def test_point_tables(self):
        self.assertEqual(R.check_points(self.rack, R.points_from_tags(_ex("mixer.csv"))), [])
        iss = R.check_points(self.rack, R.points_from_tags(_ex("mixer_mistakes.csv")))
        got = [(i["line"], i["msg"]) for i in iss]
        self.assertEqual([x[0] for x in got], [6, 8, 10, 11], got)
        self.assertIn("I_LidClosed 的 %I1.6 通道不存在:CPU 1215C DC/DC/DC 內建的 DI 只有 14 點(%I0.0–%I1.5)", got[0][1])
        self.assertIn("Q_Heater 的 %Q0.0 與 Q_Agitator(第 7 行)接在同一個通道", got[1][1])
        self.assertIn("AI_Temp 的 %IW65 與 CPU 1215C DC/DC/DC 內建的類比通道對不齊", got[2][1])
        self.assertIn("AI_Flow 的 %IW82 不在機架任何模組上", got[3][1])

    def test_program_clean_and_bound(self):
        src = _ex("mixer.st")
        iss = check(src, "siemens-s7-1200", rack=self.rack)
        self.assertFalse([i for i in iss if i.severity == "error"], iss)
        self.assertFalse([i for i in iss if i.msg.startswith(("hw:", "safety:"))], iss)
        self.assertEqual(len(extract(src)), 4)
        v = R.view(self.rack, _ex("mixer.csv"), src, "siemens-s7-1200")
        self.assertEqual(v["bound"], 11)
        self.assertEqual((v["mismatch"], v["tags"]["issues"], v["code"]["issues"], v["profile_note"]), ([], [], [], None))
        self.assertEqual({k: [x["name"] for x in b] for k, b in v["bindings"].items()}, {
            "cpu:DI.0": ["I_StartPB"], "cpu:DI.1": ["I_StopOk"], "cpu:DI.2": ["I_EStopOk"], "cpu:DI.3": ["I_AgitatorFb"],
            "2:DI.0": ["I_LidClosed"], "cpu:DQ.0": ["Q_Agitator"], "2:DQ.0": ["Q_Heater"], "2:DQ.1": ["Q_AlarmLamp"],
            "cpu:AI.0": ["AI_Temp"], "sb:AI.0": ["AI_Flow"], "cpu:AQ.0": ["AQ_Speed"]})

    def test_scenario_in_file_and_from_rack(self):
        src, scn = _ex("mixer.st"), json.loads(_ex("mixer.scenario.json"))
        self.assertEqual(len(scn["steps"]), 17)
        self.assertEqual(run_scenario(src, json.dumps(scn)), [])
        steps = json.dumps(scn["steps"], ensure_ascii=False)
        for w in ('{"eng": 25}', '{"V": 3.8}', '{"mA": 1}', '"underflow"', '"overflow"', '{"mA": 12, "tol": 0.01}'):
            self.assertIn(w, steps)
        del scn["analog"]  # 量程改由機架組態取得(訊號板類比、CPU 內建 AI / AQ)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(scn, f, ensure_ascii=False)
            code, out, err = _cli("test", os.path.join(EX, "mixer.st"), p, "--rack", RACK)
            self.assertEqual(code, 0, out + err)
            self.assertIn("AI_Flow 0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h", out)
            self.assertIn("AQ_Speed 0-20mA(0…27648 = 0…20 mA) → 0…1500 rpm", out)
            code, out, err = _cli("test", os.path.join(EX, "mixer.st"), p)
            self.assertNotEqual(code, 0)
            self.assertIn("has no analog range", out + err)

    def test_quantization_note(self):
        """60 °C 換算成原始值 11059 再換回來是 59.9989 °C(< 60):情境用 61 °C 測「≥ 60 °C 停止加熱」(手冊有說明)。"""
        steps = json.loads(_ex("mixer.scenario.json"))["steps"]
        self.assertEqual(steps[3]["set"], {"AI_Temp": {"eng": 61}})
        self.assertLess(round(60 / 150 * 27648) / 27648 * 150, 60)
        self.assertIn("59.9989", _read(MANUAL))


class IecAddressing(unittest.TestCase):
    """IEC 定址(依型別大小編號,%IW40 = 位元組 80)的點位表 / 程式:結果與 S7 定址相同。"""

    @classmethod
    def setUpClass(cls):
        cls.rack = R.build(_read(RACK))
        cls.csv_iec, cls.st_iec = to_iec(_ex("mixer.csv")), to_iec(_ex("mixer.st"))

    def test_converted_text(self):
        self.assertIn("AI_Flow AT %IW40 : INT;", self.st_iec)
        self.assertIn("AQ_Speed AT %QW32 : INT;", self.st_iec)
        self.assertIn("I_LidClosed AT %IX8.0 : BOOL;", self.st_iec)
        self.assertTrue(self.csv_iec.splitlines()[10].endswith(",%IW40"))

    def test_point_table_and_program(self):
        self.assertEqual(R.check_points(self.rack, R.points_from_tags(self.csv_iec), "iec"), [])
        self.assertNotEqual(R.check_points(self.rack, R.points_from_tags(self.csv_iec), "s7"), [], "S7 定址讀 IEC 點位表一定不對")
        iss = check(self.st_iec, "iec", rack=self.rack)
        hw = [i.msg for i in iss if i.msg.startswith("hw:")]
        self.assertEqual(len(hw), 1, hw)  # 只有 Profile 提醒
        self.assertIn("profile iec uses IEC word addressing", hw[0])
        a = R.view(self.rack, self.csv_iec, self.st_iec, "iec")
        b = R.view(self.rack, _ex("mixer.csv"), _ex("mixer.st"), "siemens-s7-1200")
        self.assertEqual(a["addressing"], "iec")
        names = lambda v: {k: [x["name"] for x in s] for k, s in v["bindings"].items()}  # noqa: E731
        self.assertEqual(names(a), names(b))
        self.assertEqual((a["mismatch"], a["tags"]["issues"], a["code"]["issues"]), ([], [], []))
        self.assertIn("siemens-s7-1200", a["profile_note"])
        self.assertEqual(a["spans"]["sb"], ["AI %IW40"])

    def test_analog_map_and_scenario(self):
        am = R.analog_map(self.rack, parse(self.st_iec), "iec")
        self.assertEqual(sorted(am), ["ai_flow", "ai_temp", "aq_speed"])  # 名稱不分大小寫(小寫鍵)
        self.assertEqual(am["ai_flow"].range, "0-20mA")
        scn = json.loads(_ex("mixer.scenario.json"))
        del scn["analog"]
        scn["profile"] = "iec"
        j = handle("POST", "/api/test", {"code": self.st_iec, "scenario": json.dumps(scn), "profile": "iec",
                                         "rack": json.loads(_read(RACK))}, None)[1]
        self.assertTrue(j["passed"], j["failures"])
        self.assertEqual(len(j["steps"]), 17)
        self.assertEqual(j["steps"][0]["set_raw"], {"AI_Temp": 4608, "AI_Flow": 6912})  # 25 °C、5 m³/h

    def test_tia_export_same_as_s7(self):
        info_a, info_b = {}, {}
        a = export_tags(self.csv_iec, "tia", "iec", rack=_read(RACK), info=info_a)
        b = export_tags(_ex("mixer.csv"), "tia", "s7", rack=_read(RACK), info=info_b)
        self.assertEqual(tags_sheet(a[0]), tags_sheet(b[0]))
        self.assertEqual([w for w in a[2] if "IEC 定址" in w], [
            "AI_Temp: %IW32 依 IEC 定址(依型別大小編號)為位元組 64 起,TIA 依位元組定址 → %IW64",
            "AI_Flow: %IW40 依 IEC 定址(依型別大小編號)為位元組 80 起,TIA 依位元組定址 → %IW80",
            "AQ_Speed: %QW32 依 IEC 定址(依型別大小編號)為位元組 64 起,TIA 依位元組定址 → %QW64"])
        self.assertEqual([x["text"] for x in info_a["rack"]["analog"]], [x["text"] for x in info_b["rack"]["analog"]])


class Export(unittest.TestCase):
    def test_tia_rack_analog_comments(self):
        info = {}
        data, ext, warn = export_tags(_ex("mixer.csv"), "tia", "s7", rack=_read(RACK), info=info)
        sh = tags_sheet(data)
        self.assertEqual(warn, [])
        self.assertEqual(sh["AI_Flow"], ("Int", "%IW80", "循環流量 0–20 mA 原始值(訊號板 SB 1231 AI1) "
                                         "[訊號板 SB 1231 AI1 AI.0 · 0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h]"))
        self.assertTrue(sh["AQ_Speed"][2].endswith("[CPU 1215C DC/DC/DC 內建 AQ.0 · 0-20mA(0…27648 = 0…20 mA) → 0…1500 rpm]"))
        self.assertTrue(sh["AI_Temp"][2].endswith("[CPU 1215C DC/DC/DC 內建 AI.0 · 0-10V(0…27648 = 0…10 V) → 0…150 °C]"))
        r = info["rack"]
        self.assertEqual((len(r["assigned"]), len(r["analog"]), len(r["memory"]), r["issues"]), (0, 3, 0, []))

    def test_tia_rack_assigns_bools_to_cpu_first(self):
        info = {}
        data, _, _ = export_tags(_strip_bool_addresses(_ex("mixer.csv")), "tia", "s7", rack=_read(RACK), info=info)
        sh = tags_sheet(data)
        self.assertEqual([sh[n][1] for n in ("I_StartPB", "I_StopOk", "I_EStopOk", "I_AgitatorFb", "I_LidClosed")],
                         ["%I0.0", "%I0.1", "%I0.2", "%I0.3", "%I0.4"])
        self.assertEqual([sh[n][1] for n in ("Q_Agitator", "Q_Heater", "Q_AlarmLamp")], ["%Q0.0", "%Q0.1", "%Q0.2"])
        self.assertEqual(len(info["rack"]["assigned"]), 8)
        _, done, skipped = R.assign(R.build(_read(RACK)), _strip_bool_addresses(_ex("mixer.csv")), "s7")
        self.assertEqual({n: a for _, n, a, _ in done}, {n: sh[n][1] for _, n, _, _ in done})
        self.assertEqual(skipped, [])

    def test_hw_sheet(self):
        code, out, err = _cli("hw", "sheet", RACK)
        self.assertEqual(code, 0, err)
        self.assertIn("| 訊號板 SB | SB 1231 AI1 | 6ES7 231-4HA30-0XB0 | AI 1 | %IW80 | 手冊 |  | ☐ |", out)
        sb = out.split("### 訊號板 SB 1231 AI1 AI.0 · %IW80 · 0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h")[1]
        self.assertIn("| 中點 | 10 mA | 13824 | 額定 | 10 m³/h |", sb)
        self.assertIn("| 下溢 | -4.5 mA | -32768 | 下溢 | — |", sb)
        self.assertNotIn("斷線", sb)  # 0–20 mA 沒有斷線測試點
        aq = out.split("### CPU 1215C DC/DC/DC 內建 AQ.0 · %QW64")[1].split("###")[0]
        self.assertIn("| 13824 | 10 mA · 750 rpm | 額定 |", aq)
        self.assertIn("| -1000 | 0 mA(限制為 0) | 限制為 0 |", aq)
        self.assertIn(R.sheet(R.build(_read(RACK)), RACK).strip(), out)  # CLI = rack.sheet()

    def test_web_api(self):
        cfg = json.loads(_read(RACK))
        v = handle("POST", "/api/hw/rack", {"rack": cfg, "csv": _ex("mixer.csv"), "code": _ex("mixer.st"),
                                             "profile": "siemens-s7-1200"}, None)[1]
        self.assertEqual((v["bound"], len(v["channels"]), v["rack"]["errors"]), (11, 45, 0))
        es = handle("POST", "/api/export/status", {"code": _ex("mixer.st"), "rack": cfg, "profile": "siemens-s7-1200"}, None)[1]["rack"]
        self.assertEqual((es["points"], es["bound"], es["issues"], es["modules"]), (11, 11, [], 2))
        self.assertEqual([a["where"] for a in es["analog"]], ["CPU 1215C DC/DC/DC 內建 AI.0", "訊號板 SB 1231 AI1 AI.0", "CPU 1215C DC/DC/DC 內建 AQ.0"])
        st, j = handle("POST", "/api/tags/export", {"csv": _ex("mixer.csv"), "format": "tia", "addressing": "s7", "rack": cfg}, None)
        self.assertEqual(st, 200)
        self.assertEqual(len(j["rack"]["analog"]), 3)


class Tooling(unittest.TestCase):
    def test_ci_examples_include_subfolder(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "ci_examples.py"), "--no-xsd"], capture_output=True,
                           text=True, encoding="utf-8", timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        for name in ("examples/rack/mixer_1215c/rack.json", "examples/rack/mixer_1215c/mixer.scenario.json"):
            self.assertIn("ok   " + name.replace("/", os.sep), r.stdout)

    def test_hw_pack_copies_subfolder(self):
        import hw_pack
        with tempfile.TemporaryDirectory() as d:
            with contextlib.redirect_stdout(io.StringIO()):
                rows, failures = hw_pack.build(d)
            self.assertEqual(failures, [])
            for name in sorted(os.listdir(EX)):
                with self.subTest(name):
                    self.assertEqual(_read(d, "rack", "mixer_1215c", name), _ex(name))
            self.assertIn(("機架組態", "rack/mixer_1215c/rack.json", "OK", []), rows)


class UiAndCi(unittest.TestCase):
    def test_ci_runs_h6_e2e(self):
        ci = _read(ROOT, ".github", "workflows", "ci.yml")
        self.assertIn('node tests/ui_e11_h6.js "$RUNNER_TEMP/shots/e11_h6"', ci)
        ui = _read(ROOT, "tests", "ui_e11_h6.js")
        self.assertIn("examples', 'rack', 'mixer_1215c'", ui)  # E2E 用手冊範例(不是示範機架)

    def test_badge_counts_cross_check_warnings(self):
        """E2E 走查發現:點位表 / 程式 AT 位址有交叉檢查警告時,機架卡片徽章仍是綠色「已綁定 7 / 45」→ 附「· ⚠ n」並改黃色。"""
        html = _read(ROOT, "plc_st", "web", "index.html")
        self.assertIn("function rkXw(res)", html)
        self.assertIn("+(xw?` · ⚠ ${xw}`:'')", html)
        self.assertIn("nw||xw?'wn':'ok'", html)


class Manual(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.man = _read(MANUAL)
        m = re.search(r"\n## 10\. 選擇機型與模組(.*?)\n## 11\. ", cls.man, re.S)
        cls.ch = m[1] if m else ""

    def test_chapter_exists_and_in_toc(self):
        self.assertTrue(self.ch, "手冊缺少「## 10. 選擇機型與模組」章節")
        self.assertIn("[選擇機型與模組(S7-1200)](#10-選擇機型與模組s7-1200)", self.man)
        for n, title in enumerate(("選擇 CPU 與模組", "位址配置與交叉檢查", "機架燈號跟著模擬", "類比換算與情境", "位址依機架匯出與實機對照表"), 1):
            self.assertIn(f"### 10.{n} {title}", self.ch)

    def test_screenshots_and_files_exist(self):
        imgs = re.findall(r"\]\((screenshots/e11_h6/[^)]+\.png)\)", self.ch)
        self.assertGreaterEqual(len(imgs), 6)
        for p in imgs:
            with self.subTest(p):
                self.assertTrue(os.path.exists(os.path.join(ROOT, "docs", p)), p)
        for f in ("rack.json", "mixer.csv", "mixer_mistakes.csv", "mixer.st", "mixer.scenario.json"):
            self.assertIn(f"mixer_1215c/{f}", self.ch)
            self.assertTrue(os.path.exists(os.path.join(EX, f)))

    def test_cli_commands_in_chapter_run(self):
        """章節裡的 plc-st 指令(範例檔路徑)都能執行、exit 0(hw check 故意寫錯的點位表也是 0:只有警告)。"""
        cmds = re.findall(r"^plc-st (hw (?:show|check|sheet)|check|test|tags) (.+)$", self.ch, re.M)
        self.assertGreaterEqual(len(cmds), 6)
        with tempfile.TemporaryDirectory() as d:
            for sub, rest in cmds:
                args = sub.split() + [a.strip('"') for a in re.findall(r'"[^"]*"|\S+', rest)]
                args = [os.path.join(ROOT, a) if a.startswith("examples/") else a for a in args]
                args = [os.path.join(d, os.path.basename(a)) if i and args[i - 1] == "-o" else a for i, a in enumerate(args)]
                with self.subTest(" ".join([sub, rest])):
                    code, out, err = _cli(*args)
                    self.assertEqual(code, 0, out[-500:] + err[-500:])


if __name__ == "__main__":
    unittest.main()
