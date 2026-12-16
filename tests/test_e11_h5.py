"""E11 H5:匯出整合 — 位址依機架(Siemens S7-1200)。

1. TIA 標籤表帶機架組態(`export_tags(..., rack=)`、`plc-st tags --format tia --rack`、`/api/tags/export` 的 rack):
   沒有位址的 BOOL 輸入 / 輸出依序配置到機架空的 DI / DQ 通道(與 `plc-st hw assign` 相同)、通道不足或數值點改放 %M
   並說明、類比點註解附通道與量程、點位與機架交叉檢查(hw: 警告)、組態有錯誤時拒絕;IEC / S7 兩種點位表定址
2. 其他格式(Logix / GX Works3 / Sysmac / CODESYS)帶機架:內容不變,只在警告第一筆說明沒有套用(沒有型錄)
3. `plc-st hw sheet`:HV-S11 預期位址表、HV-S12 每種量程的測試點,預期值與 `analog.Channel` 一致
4. Web:`/api/export/status` 的 rack 摘要(程式 AT 位址交叉檢查、類比通道);UI 元件與 CI
5. 實機驗證包:rack/、index.md 機架摘要、對照表與位址依機架的 TIA 標籤表
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from plc_st import analog as A  # noqa: E402
from plc_st import rack as R  # noqa: E402
from plc_st.cli import main as cli_main  # noqa: E402
from plc_st.hwcatalog import load  # noqa: E402
from plc_st.lexer import STError  # noqa: E402
from plc_st.tagexport import TAG_FORMATS, export_tags  # noqa: E402
from plc_st.web import handle  # noqa: E402

RACK_DIR = os.path.join(ROOT, "examples", "rack")
DEMO = os.path.join(RACK_DIR, "s7_1200_demo.json")
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _demo():
    return json.loads(_read(DEMO))


def _csv(name):
    return _read(os.path.join(RACK_DIR, name))


def tags_sheet(data):
    """TIA xlsx → {名稱: (型別, 位址, 註解)}(PLC Tags 工作表)。"""
    z = zipfile.ZipFile(io.BytesIO(data))
    root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    out = {}
    for r in list(root.iter(f"{{{NS['m']}}}row"))[1:]:
        cells = {}
        for c in r:
            col = "".join(ch for ch in c.get("r") if ch.isalpha())
            cells[ord(col) - 65] = "".join(t.text or "" for t in c.iter(f"{{{NS['m']}}}t"))
        out[cells[0]] = (cells.get(2, ""), cells.get(3, ""), cells.get(4, ""))
    return out


def _tia(csv_text, addressing="s7", rack=None):
    info = {}
    data, ext, warn = export_tags(csv_text, "tia", addressing, rack=rack, info=info)
    return tags_sheet(data), warn, info.get("rack")


def _cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_main(list(args))
    return code, out.getvalue(), err.getvalue()


class TiaRack(unittest.TestCase):
    def test_unassigned_same_as_hw_assign(self):
        """沒有位址的 BOOL 輸入 / 輸出:位址與 `plc-st hw assign` 相同(CPU 內建通道優先)。"""
        csv_text = _csv("tank_unassigned.csv")
        sh, warn, info = _tia(csv_text, rack=_demo())
        _, done, skipped = R.assign(R.build(_demo()), csv_text, "s7")
        self.assertEqual({n: a for _, n, a, _ in done}, {n: sh[n][1] for _, n, _, _ in done})
        self.assertEqual([sh[n][1] for n in ("I_StartPB", "I_StopOk", "I_EStopOk", "I_LevelHigh", "I_LevelLow")],
                         ["%I0.0", "%I0.1", "%I0.2", "%I0.3", "%I0.4"])
        self.assertEqual((sh["Q_Pump"][1], sh["Q_Valve"][1]), ("%Q0.0", "%Q0.1"))
        self.assertTrue(info["applied"])
        self.assertEqual(len(info["assigned"]), 7)
        self.assertEqual(info["assigned"][0], {"line": 2, "name": "I_StartPB", "address": "%I0.0",
                                               "where": "CPU 1214C DC/DC/DC 內建 DI 通道 0"})
        self.assertIn("I_StartPB: 點位表未指定位址,依機架配置 %I0.0(CPU 1214C DC/DC/DC 內建 DI 通道 0)", warn)
        # INT 輸入:不自動配置類比通道 → %M,列出機架空的 AI 通道
        self.assertEqual(sh["level"][1], "%MW0")
        self.assertEqual([m["name"] for m in info["memory"]], ["level"])
        lv = next(w for w in warn if w.startswith("level:"))
        self.assertIn("INT 輸入未指定位址,暫放 %MW0", lv)
        self.assertIn("機架空的 AI 通道:%IW64、%IW66、%IW128、%IW130…", lv)
        self.assertEqual(sh["sp_level"][1], "%MW2")  # VAR 照舊放 %M

    def test_without_rack_puts_int_input_on_a_missing_module(self):
        """沒有機架時(原本行為)INT 輸入自動配置到 %IW2(CPU 1214C 沒有這個位元組);依機架改放 %M。"""
        sh, _, info = _tia(_csv("tank_unassigned.csv"))
        self.assertEqual(sh["level"][1], "%IW2")
        self.assertIsNone(info)
        sh2, _, _ = _tia(_csv("tank_unassigned.csv"), rack=_demo())
        self.assertEqual(sh2["level"][1], "%MW0")

    def test_existing_addresses_kept_then_modules_then_memory(self):
        """已有位址的通道不再配置;CPU 內建 14 點 → 插槽 2 SM 1221 DI16 → 不足改放 %M,另有點數警告。"""
        lines = ["name,type,direction,init,comment,address", "I_First,BOOL,IN,,已接 DI.0,%I0.0"]
        lines += [f"I_{k:02d},BOOL,IN,,," for k in range(30)]
        sh, warn, info = _tia("\n".join(lines) + "\n", rack=_demo())
        got = [sh[f"I_{k:02d}"][1] for k in range(30)]
        self.assertEqual(got[0], "%I0.1")
        self.assertEqual(got[12], "%I1.5")             # CPU 內建最後一點(14 點 = %I0.0–%I1.5)
        self.assertEqual(got[13], "%I8.0")             # 插槽 2 SM 1221 DI16
        self.assertEqual(got[28], "%I9.7")
        self.assertTrue(got[29].startswith("%M"))      # 30 個 DI 通道用完
        self.assertEqual(len(info["assigned"]), 29)
        self.assertEqual(info["memory"][0]["name"], "I_29")
        self.assertTrue(any(w.startswith("I_29: 機架 DI 通道不足(共 30 點),輸入暫放 %M") for w in warn), warn)
        self.assertIn("hw: 點位表有 31 個數位輸入點(BOOL),機架只有 30 個 DI 通道"
                      "(CPU 1214C DC/DC/DC 內建 14、插槽 2 SM 1221 DI16 16)", warn)

    def test_analog_comments(self):
        sh, warn, info = _tia(_csv("tank_s7_1200.csv"), rack=_demo())
        self.assertEqual(sh["AI_Level"][2], "液位傳送器 4–20 mA 原始值(0…27648) "
                                            "[插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %]")
        self.assertTrue(sh["AI_Temp"][2].endswith("[CPU 1214C DC/DC/DC 內建 AI.0 · 0-10V(0…27648 = 0…10 V)]"))
        self.assertTrue(sh["AQ_ValvePos"][2].endswith("[插槽 5 SM 1232 AQ2 AQ.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %]"))
        self.assertEqual(sh["I_LevelHigh"][2], "高液位開關")  # 數位點註解不變
        self.assertEqual(sh["level_pct"], ("Real", "%MD0", "液位 %(換算後)"))
        self.assertEqual([a["name"] for a in info["analog"]], ["AI_Level", "AI_Temp", "AQ_ValvePos"])
        self.assertEqual(info["issues"], [])
        self.assertFalse([w for w in warn if w.startswith("hw:")])
        # 量程改了(組態 analog)→ 註解跟著變
        cfg = _demo()
        cfg["slots"]["4"]["analog"]["AI.0"] = {"range": "0-20mA", "scale": [0, 500], "unit": "kPa"}
        sh2, _, _ = _tia(_csv("tank_s7_1200.csv"), rack=cfg)
        self.assertIn("[插槽 4 SM 1231 AI4 AI.0 · 0-20mA(0…27648 = 0…20 mA) → 0…500 kPa]", sh2["AI_Level"][2])

    def test_iec_addressing(self):
        """點位表用 IEC word 編號:%IW64 = 位元組 128 = 插槽 4 AI.0;配置寫 %IX 再換成 TIA 寫法。"""
        csv_text = ("name,type,direction,init,comment,address\nstart,BOOL,IN,,,\n"
                    "AI_Level,INT,IN,,液位,%IW64\nAQ_Pos,INT,OUT,,,%QW72\n")
        sh, warn, info = _tia(csv_text, "iec", rack=_demo())
        self.assertEqual(sh["start"][1], "%I0.0")
        self.assertEqual(sh["AI_Level"][1], "%IW128")
        self.assertIn("[插槽 4 SM 1231 AI4 AI.0 · 4-20mA", sh["AI_Level"][2])
        self.assertEqual(sh["AQ_Pos"][1], "%QW144")
        self.assertIn("插槽 5 SM 1232 AQ2 AQ.0", sh["AQ_Pos"][2])
        self.assertEqual(info["assigned"][0]["address"], "%I0.0")
        self.assertFalse([w for w in warn if w.startswith("hw:")], warn)

    def test_cross_check_warnings_match_check_points(self):
        csv_text = _csv("tank_mistakes.csv")
        _, warn, info = _tia(csv_text, rack=_demo())
        want = [i["msg"] for i in R.check_points(R.build(_demo()), R.points_from_tags(csv_text), "s7", lang="zh")]
        self.assertEqual([w[4:] for w in warn if w.startswith("hw: ")], want)
        self.assertEqual(info["issues"], want)
        self.assertGreaterEqual(len(want), 8)

    def test_rack_with_errors_is_refused(self):
        cfg = _demo()
        cfg["slots"]["3"] = {"model": "SM 1222 DQ16", "start": {"DQ": 0}}
        with self.assertRaisesRegex(STError, r"機架組態有 1 個錯誤,請先修正\(plc-st hw check\)再依機架匯出:位址重疊"):
            export_tags(_csv("tank_unassigned.csv"), "tia", "s7", rack=cfg)
        with self.assertRaisesRegex(STError, "型錄中沒有硬體型號"):
            export_tags(_csv("tank_unassigned.csv"), "tia", "s7", rack={"cpu": "CPU 9999"})

    def test_rack_accepts_json_text_and_rack_object(self):
        a = _tia(_csv("tank_s7_1200.csv"), rack=_read(DEMO))[0]
        b = _tia(_csv("tank_s7_1200.csv"), rack=R.build(_demo()))[0]
        self.assertEqual(a, b)
        data, ext, warn = export_tags(_csv("tank_s7_1200.csv"), "tia", "s7", rack=_demo())  # info 省略
        self.assertEqual(ext, "xlsx")

    def test_other_formats_unchanged_with_note(self):
        csv_text = _csv("tank_s7_1200.csv")
        for fmt in TAG_FORMATS:
            if fmt == "tia":
                continue
            with self.subTest(fmt):
                info = {}
                d0, _, w0 = export_tags(csv_text, fmt, "s7")
                d1, _, w1 = export_tags(csv_text, fmt, "s7", rack=_demo(), info=info)
                strip = lambda s: re.sub(r'remark,"Date = [^"]*"', "", s)  # noqa: E731(Logix 檔頭有匯出時間)
                self.assertEqual(strip(d0), strip(d1))
                self.assertEqual(w1[1:], w0)
                self.assertIn("只套用 TIA Portal 標籤表", w1[0])
                self.assertIn(TAG_FORMATS[fmt][1], w1[0])
                self.assertEqual("Alias 槽號" in w1[0], fmt == "logix")
                self.assertFalse(info["rack"]["applied"])
                self.assertEqual(info["rack"]["note"], w1[0])


class Cli(unittest.TestCase):
    def test_tags_rack_defaults_to_s7_addressing(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "t.xlsx")
            code, _, err = _cli("tags", os.path.join(RACK_DIR, "tank_s7_1200.csv"), "--format", "tia", "--rack", DEMO, "-o", out)
            self.assertEqual(code, 0, err)
            with open(out, "rb") as f:
                sh = tags_sheet(f.read())
            self.assertIn("[插槽 4 SM 1231 AI4 AI.0 · 4-20mA", sh["AI_Level"][2])
            # 明確指定 iec 時 %IW128 = 位元組 256,不在機架上
            code, _, err = _cli("tags", os.path.join(RACK_DIR, "tank_s7_1200.csv"), "--format", "tia", "--rack", DEMO,
                                "--addressing", "iec", "-o", out)
            self.assertEqual(code, 0)
            self.assertIn("warning: hw: AI_Level 的 %IW128 不在機架任何模組上", err)

    def test_tags_without_rack_keeps_iec_default(self):
        code, out, err = _cli("tags", os.path.join(RACK_DIR, "tank_s7_1200.csv"), "--format", "codesys")
        self.assertEqual(code, 0, err)
        self.assertIn("AI_Level AT %IW128 : INT", out)  # iec 預設:位址照原文

    def test_rack_needs_format(self):
        code, _, err = _cli("tags", os.path.join(RACK_DIR, "tank_unassigned.csv"), "--rack", DEMO)
        self.assertEqual(code, 1)
        self.assertIn("--rack 用於 --format 匯出標籤表", err)
        self.assertIn("plc-st hw assign", err)

    def test_hw_sheet(self):
        code, out, err = _cli("hw", "sheet", DEMO)
        self.assertEqual(code, 0, err)
        self.assertTrue(out.startswith("# 實機對照表:示範機架(原型組合)"))
        self.assertIn("## HV-S11 位址對照(TIA Portal 裝置總覽)", out)
        self.assertIn("| 插槽 4 | SM 1231 AI4 | 6ES7 231-4HD32-0XB0 | AI 4 | %IW128–%IW134 | 推定 |  | ☐ |", out)
        self.assertIn("## HV-S12 類比換算", out)
        self.assertIn("### 插槽 4 SM 1231 AI4 AI.0 · %IW128 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %", out)
        self.assertIn("| 中點 | 12 mA | 13824 | 額定 | 50 % |  |  |", out)
        self.assertIn("| 斷線(拔掉接線) | 0 mA(開路) | -32768 | 斷線 | — |  |  |", out)
        self.assertIn("| 13824 | 12 mA · 50 % | 額定 |  |", out)
        self.assertIn("AI.2、AI.3 · %IW132、%IW134 · ±10V(-27648…27648 = -10…10 V)(預設量程)", out)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.md")
            code, _, err = _cli("hw", "sheet", DEMO, "-o", p)
            self.assertEqual(code, 0)
            self.assertEqual(_read(p), out)


class Sheet(unittest.TestCase):
    def test_input_points_match_channel_states(self):
        cat = load()
        for name, rng in cat.ranges["in"].items():
            with self.subTest(name):
                ch = A.channel(name, "in")
                pts = {label: (sig, sp) for label, sig, sp in R._ai_points(ch)}
                raw = {k: (ch.raw_of(special=sp) if sp else ch.raw_of(signal=sig)) for k, (sig, sp) in pts.items()}
                self.assertEqual(raw["額定下限"], rng["raw"][0])
                self.assertEqual(raw["額定上限"], rng["raw"][1])
                self.assertEqual(ch.state(raw["中點"]), "rated")
                self.assertEqual(ch.state(raw["上衝"]), "over")
                self.assertEqual(raw["上溢"], A.OVERFLOW_RAW)
                if rng["under"]:
                    self.assertEqual(ch.state(raw["下衝"]), "under")
                if rng.get("wire_break_below") is not None:
                    self.assertEqual(ch.state(raw["斷線(拔掉接線)"]), "wire_break")
                elif rng["under"]:
                    self.assertEqual(raw["下溢"], A.UNDERFLOW_RAW)
                else:
                    self.assertEqual(raw["負值(不支援)"], 0)  # CPU 內建 0–10 V:負值讀為 0

    def test_output_points_match_channel_states(self):
        cat = load()
        for name, rng in cat.ranges["out"].items():
            with self.subTest(name):
                ch = A.channel(name, "out")
                pts = R._aq_points(ch)
                self.assertEqual(pts[:3], [rng["raw"][0], (rng["raw"][0] + rng["raw"][1]) // 2, rng["raw"][1]])
                self.assertEqual(ch.state(rng["over"]["max"]), "over")
                self.assertEqual(ch.state(32767), "overflow")
                self.assertEqual(len(pts), len(set(pts)))

    def test_every_module_row_and_signal_board(self):
        cfg = {"cpu": "CPU 1215C DC/DC/DC", "sb": "SB 1232 AQ1",
               "slots": {"2": "SM 1223 DI16/DQ16 DC", "3": "SM 1234 AI4/AQ2"}}
        rk = R.build(cfg)
        md = R.sheet(rk)
        table = md.split("## HV-S11", 1)[1].split("## HV-S12", 1)[0]
        rows = [ln for ln in table.splitlines() if ln.startswith("| ") and "☐" in ln]
        self.assertEqual(len(rows), len(rk.rows))
        for r in rk.rows:
            self.assertIn(f"| {r['kind']} {r['count']} | {R.span(r)} | {r['basis']} |", table)
        self.assertIn("訊號板 SB 1232 AQ1 AQ.0", md)
        self.assertIn("插槽 3 SM 1234 AI4/AQ2 AQ.0、AQ.1", md)
        self.assertIn("- 機架組態:(未命名)", md)

    def test_issues_listed(self):
        cfg = _demo()
        cfg["slots"] = {"2": "SM 1221 DI16", "4": "SM 1222 DQ16"}
        md = R.sheet(R.build(cfg), "x.json")
        self.assertIn("> 組態檢查:0 個錯誤、1 個警告", md)
        self.assertIn("插槽 3 空著", md)


class Api(unittest.TestCase):
    def test_tags_export_rack(self):
        p = {"csv": _csv("tank_unassigned.csv"), "format": "tia", "addressing": "s7"}
        code, out = handle("POST", "/api/tags/export", dict(p, rack=_demo()), None)
        self.assertEqual(code, 200)
        self.assertTrue(out["rack"]["applied"])
        self.assertEqual(len(out["rack"]["assigned"]), 7)
        self.assertTrue(out["b64"])
        code, out = handle("POST", "/api/tags/export", p, None)
        self.assertEqual(code, 200)
        self.assertIsNone(out["rack"])
        code, out = handle("POST", "/api/tags/export", dict(p, format="gxworks", rack=_demo()), None)
        self.assertFalse(out["rack"]["applied"])
        self.assertIn("只套用 TIA Portal 標籤表", out["warnings"][0])

    def test_export_status_rack(self):
        code_text = _read(os.path.join(RACK_DIR, "tank_s7_1200.st"))
        code, out = handle("POST", "/api/export/status", {"code": code_text, "rack": _demo(), "profile": "siemens-s7-1200"}, None)
        self.assertEqual(code, 200)
        r = out["rack"]
        self.assertEqual((r["cpu"], r["modules"], r["points"], r["bound"], r["issues"], r["errors"]),
                         ("CPU 1214C DC/DC/DC", 4, 12, 12, [], 0))
        self.assertEqual([a["name"] for a in r["analog"]], ["AI_Level", "AI_Temp", "AQ_ValvePos"])
        self.assertEqual(r["analog"][0]["where"], "插槽 4 SM 1231 AI4 AI.0")
        self.assertIsNone(r["profile_note"])
        self.assertEqual(len(out["formats"]), 6)
        # 位址改錯 → 交叉檢查(與 checker 的 hw: 警告同一套規則)
        bad = code_text.replace("%IW128", "%IW200")
        r = handle("POST", "/api/export/status", {"code": bad, "rack": _demo(), "profile": "siemens-s7-1200"}, None)[1]["rack"]
        self.assertEqual(len(r["issues"]), 1)
        self.assertEqual(r["issues"][0]["name"], "AI_Level")
        self.assertIn("不在機架任何模組上", r["issues"][0]["msg"])
        # Profile 不是 Siemens → 提醒
        r = handle("POST", "/api/export/status", {"code": code_text, "rack": _demo(), "profile": "iec"}, None)[1]["rack"]
        self.assertIn("建議把 Profile 切換為 siemens-s7-1200", r["profile_note"])
        # 語法錯誤 / 組態無法解析 / 沒有機架
        r = handle("POST", "/api/export/status", {"code": "PROGRAM x\nVAR a : INT; END_VAR\na := ;\nEND_PROGRAM",
                                                  "rack": _demo()}, None)[1]["rack"]
        self.assertIn("unexpected token", r["error"])
        r = handle("POST", "/api/export/status", {"code": code_text, "rack": {"cpu": "X"}}, None)[1]["rack"]
        self.assertTrue(r["config"])
        self.assertNotIn("rack", handle("POST", "/api/export/status", {"code": code_text}, None)[1])


class HwPack(unittest.TestCase):
    def test_pack_has_rack_sheet_and_tables(self):
        import hw_pack
        with tempfile.TemporaryDirectory() as d:
            with contextlib.redirect_stdout(io.StringIO()):
                rows, failures = hw_pack.build(d)
            self.assertEqual(failures, [])
            names = [os.path.relpath(os.path.join(dp, f), RACK_DIR) for dp, _, fs in os.walk(RACK_DIR) for f in fs]  # E11 H6:含子資料夾
            self.assertIn(os.path.join("mixer_1215c", "rack.json"), names)
            for name in names:
                with self.subTest(name):
                    self.assertEqual(_read(os.path.join(d, "rack", name)), _read(os.path.join(RACK_DIR, name)))
            index = _read(os.path.join(d, "index.md"))
            self.assertIn("## 機架組態(E11 H5:HV-S11 / HV-S12)", index)
            self.assertIn("插槽 4    SM 1231 AI4         AI 4   %IW128 – %IW134  推定", index)
            self.assertIn("插槽 4 SM 1231 AI4 AI.0       %IW128  4-20mA(0…27648 = 4…20 mA) → 0…100 %", index)
            sheet = _read(os.path.join(d, "hv_s11_s12_sheet.md"))
            self.assertEqual(sheet, R.sheet(R.build(_demo()), "examples/rack/s7_1200_demo.json"))
            with open(os.path.join(d, "hv_s12_tags_rack.xlsx"), "rb") as f:
                sh = tags_sheet(f.read())
            self.assertIn("[插槽 4 SM 1231 AI4 AI.0 · 4-20mA", sh["AI_Level"][2])
            with open(os.path.join(d, "hv_s11_tags_rack.xlsx"), "rb") as f:
                sh = tags_sheet(f.read())
            self.assertEqual(sh["I_StartPB"][1], "%I0.0")
            self.assertEqual(sh["level"][1], "%MW0")
            self.assertTrue(any(r[1] == "rack/s7_1200_demo.json" for r in rows))

    def test_checklist_items(self):
        md = _read(os.path.join(ROOT, "docs", "hardware_validation_checklist.md"))
        s11 = md.split("**HV-S11 ", 1)[1].split("**HV-S12 ", 1)[0]
        s12 = md.split("**HV-S12 ", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`plc-st hw sheet examples/rack/s7_1200_demo.json -o hv_s11_s12_sheet.md`", s11)
        self.assertIn("--rack examples/rack/s7_1200_demo.json -o hv_s11_tags_rack.xlsx`", s11)
        self.assertIn("--rack examples/rack/s7_1200_demo.json -o hv_s12_tags_rack.xlsx`", s12)


class Ui(unittest.TestCase):
    def test_page_and_ci(self):
        html = _read(os.path.join(ROOT, "plc_st", "web", "index.html"))
        for s in ('id="tagrackw"', 'id="tagrack"', 'id="exprack"', "function tagRackUI", "function expRackRender",
                  "rack:tagRackOn()?rk.cfg:undefined", "rack:rk.cfg||undefined"):
            with self.subTest(s):
                self.assertIn(s, html)
        ci = _read(os.path.join(ROOT, ".github", "workflows", "ci.yml"))
        self.assertIn("node tests/ui_e11_h5.js", ci)


if __name__ == "__main__":
    unittest.main()
