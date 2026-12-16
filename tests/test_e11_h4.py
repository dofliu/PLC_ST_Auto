"""E11 H4:類比模組換算(S7-1200)。

- 機架組態 `ranges`(通道 id 或 S7 位址 → 量程名稱 / {range, eng, unit, note}):量程名稱寬鬆比對(4–20 mA、+-10V)、
  沒寫用模組預設(型錄第一個)、range_group 同組只寫一個時另一個跟著用、同組不同量程 / 未知通道 / 數位通道 / 不支援的量程 /
  eng / unit / 未知欄位 / 重複 → 組態錯誤(該模組 DIAG 紅);沒裝上的模組(插槽錯誤)不重複報錯
- 換算:原始值 ⇄ 工程值 / 訊號值(額定範圍線性、上衝下衝照比例延伸、四捨五入、限制在 INT)與 H1 型錄的上衝 / 下衝工程值一致;
  狀態 ok / over / under / overflow / underflow / wire_break / clamp / invalid
- 情境 / 批次事件的工程值寫法(Scaler):"50%"、"12mA"、{"eng"} / {"sig"}(+ tol),結果附 actual_text;沒有機架、變數沒有
  接到類比通道、單位不符 → 可修正的說明;工程值情境與換算後的原始值情境結果相同;故意改錯的程式被抓到
- CLI `hw check` 列出量程、`test --rack`;Web `/api/hw/rack`(channels[].range、states)、`/api/test`、`/api/run` 帶 rack
- 瀏覽器端換算(index.html 的 rgEng / rgRaw / rgState / rgNum)與 Python 逐值相同(有 node 時)
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st import rack as R  # noqa: E402
from plc_st.cli import main  # noqa: E402
from plc_st.hwcatalog import load  # noqa: E402
from plc_st.lexer import STError  # noqa: E402
from plc_st.scenario import failures, run_scenario_full  # noqa: E402
from plc_st.web import handle  # noqa: E402

RACK_DIR = os.path.join(ROOT, "examples", "rack")
DEMO = os.path.join(RACK_DIR, "s7_1200_demo.json")
TANK_ST = os.path.join(RACK_DIR, "tank_s7_1200.st")
TANK_SCN = os.path.join(RACK_DIR, "tank_s7_1200.scenario.json")


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def _demo(**kw):
    d = json.loads(_read(DEMO))
    d.update(kw)
    return d


def _cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


def _errs(rack):
    return [i["msg"] for i in rack.issues if i["severity"] == "error"]


class RangeConfig(unittest.TestCase):
    def test_demo_ranges(self):
        r = R.build(_demo())
        self.assertEqual(r.issues, [])
        g = r.ranges
        self.assertEqual(len(g), 8)  # CPU AI 2 + SM 1231 AI4 + SM 1232 AQ2
        self.assertEqual((g["4:AI.0"]["name"], g["4:AI.0"]["source"], g["4:AI.0"]["eng"], g["4:AI.0"]["unit"]), ("4-20mA", "組態", [0, 100], "%"))
        self.assertEqual((g["4:AI.1"]["name"], g["4:AI.1"]["source"], g["4:AI.1"]["eng"], g["4:AI.1"]["unit"]), ("4-20mA", "同組", [4, 20], "mA"))
        self.assertEqual((g["4:AI.2"]["name"], g["4:AI.2"]["source"]), ("±10V", "預設"))
        self.assertEqual((g["5:AQ.1"]["name"], g["5:AQ.1"]["source"], g["5:AQ.1"]["dir"]), ("±10V", "預設", "out"))
        self.assertEqual((g["cpu:AI.0"]["name"], g["cpu:AI.0"]["source"], g["cpu:AI.0"]["eng"], g["cpu:AI.0"]["unit"]), ("0-10V", "預設", [0, 150], "°C"))
        self.assertEqual(g["4:AI.0"]["choices"], ["±10V", "±5V", "±2.5V", "0-20mA", "4-20mA"])
        self.assertEqual(g["4:AI.0"]["wire_break"], -4864)
        self.assertIsNone(g["5:AQ.0"]["wire_break"])  # 斷線判斷只用於輸入
        for c in r.channels:  # 只有類比通道有 range
            self.assertEqual("range" in c, c["kind"] in ("AI", "AQ"), c["id"])

    def test_no_ranges_keeps_h2_output(self):
        d = _demo()
        del d["ranges"]
        r = R.build(d)
        self.assertEqual(r.issues, [])
        self.assertTrue(all(v["source"] == "預設" for v in r.ranges.values()))
        rep = R.report(r)
        self.assertEqual(set(rep), {"rack", "channels", "addressing"})  # report() 的鍵不變(H2 / H3 相容)

    def test_name_and_key_spellings(self):
        for spelled in ("4–20 mA", "4..20mA", "4~20MA", " 4-20 ma "):
            r = R.build(_demo(ranges={"4:AI.0": spelled}))
            self.assertEqual((r.issues, r.ranges["4:AI.0"]["name"]), ([], "4-20mA"), spelled)
        for spelled in ("+-10V", "+/-10 V", "±10v"):
            r = R.build(_demo(ranges={"5:AQ.0": spelled}))
            self.assertEqual(r.ranges["5:AQ.0"]["name"], "±10V", spelled)
        r = R.build(_demo(ranges={"%IW130": "0-20mA", "CPU:AI1": {"eng": [0, 5], "unit": "bar"}, "5 : aq . 1": "0-20mA"}))
        self.assertEqual(r.issues, [])
        self.assertEqual((r.ranges["4:AI.1"]["name"], r.ranges["4:AI.0"]["name"], r.ranges["4:AI.0"]["source"]), ("0-20mA", "0-20mA", "同組"))
        self.assertEqual((r.ranges["cpu:AI.1"]["unit"], r.ranges["5:AQ.1"]["name"]), ("bar", "0-20mA"))

    def test_config_errors(self):
        cases = {
            "4:AI.9": ("4-20mA", "機架上沒有這個通道"),
            "%IW200": ("4-20mA", "機架上沒有這個通道"),
            "2:DI.0": ("4-20mA", "是數位通道"),
            "cpu:AI.0": ("4-20mA", "不支援量程 '4-20mA'(可選:0-10V)"),
            "4:AI.2": ({"eng": [1, 1]}, "eng 必須是 [下限, 上限] 兩個不同的數字"),
            "4:AI.3": ({"eng": [0, "100"]}, "eng 必須是"),
            "5:AQ.0": ({"unit": "3bar"}, "unit 必須是 12 字以內的單位文字"),
            "5:AQ.1": ({"range": "±10V", "min": 0}, "未知欄位 'min'"),
            "cpu:AI.1": (12, "必須是量程名稱或物件"),
        }
        for key, (val, want) in cases.items():
            r = R.build(_demo(ranges={key: val}))
            errs = _errs(r)
            self.assertEqual(len(errs), 1, (key, errs))
            self.assertIn(want, errs[0], key)
            self.assertIn(f"ranges「{key}」", errs[0])
        r = R.build(_demo(ranges={"4:AI.0": "4-20mA", "%IW128": "±10V"}))
        self.assertTrue(any("重複設定" in m for m in _errs(r)), _errs(r))
        with self.assertRaises(STError):
            R.build(_demo(ranges=["4:AI.0"]))

    def test_range_group(self):
        r = R.build(_demo(ranges={"4:AI.0": "4-20mA", "4:AI.1": "±5V", "4:AI.2": "0-20mA", "4:AI.3": "0-20mA"}))
        errs = r.issues
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("以 2 個通道為一組設定量程(通道 0–1):AI.0 = 4-20mA、AI.1 = ±5V 不能不同", errs[0]["msg"])
        self.assertEqual(errs[0]["places"], [4])  # H3 把該模組 DIAG 標紅
        r = R.build(_demo(ranges={"4:AI.3": "0-20mA"}))  # 只寫一個:同組另一個跟著用
        self.assertEqual((r.issues, r.ranges["4:AI.2"]["name"], r.ranges["4:AI.2"]["source"]), ([], "0-20mA", "同組"))
        # SM 1232 AQ 沒有 range_group:兩個通道可以不同
        r = R.build(_demo(ranges={"5:AQ.0": "4-20mA", "5:AQ.1": "±10V"}))
        self.assertEqual(r.issues, [])
        # SM 1234 的 range_group 只用於類比輸入
        r = R.build({"cpu": "CPU 1214C DC/DC/DC", "slots": {"2": "SM 1234 AI4/AQ2"}, "ranges": {"2:AQ.0": "0-20mA", "2:AQ.1": "±10V"}})
        self.assertEqual(r.issues, [])

    def test_rejected_module_not_reported_twice(self):
        d = _demo(cpu="CPU 1212C DC/DC/DC")  # 最多 2 個擴充模組:插槽 4、5 裝不上
        r = R.build(d)
        errs = _errs(r)
        self.assertEqual(len(errs), 2, errs)
        self.assertTrue(all(m.startswith("插槽") for m in errs))


class Conversion(unittest.TestCase):
    def setUp(self):
        self.r = R.build(_demo())
        self.ai = self.r.ranges["4:AI.0"]   # 4–20 mA = 0–100 %
        self.aq = self.r.ranges["5:AQ.0"]   # 4–20 mA 輸出
        self.v = self.r.ranges["4:AI.2"]    # ±10 V
        self.t = self.r.ranges["cpu:AI.0"]  # 0–10 V = 0–150 °C

    def test_linear(self):
        g = self.ai
        self.assertEqual([R.to_eng(g, x) for x in (0, 13824, 27648)], [0, 50, 100])
        self.assertEqual([R.to_eng(g, x, sig=True) for x in (0, 13824, 27648)], [4, 12, 20])
        self.assertEqual((R.to_raw(g, 50), R.to_raw(g, 12, sig=True), R.to_raw(g, 0, sig=True), R.to_raw(g, 110)), (13824, 13824, -6912, 30413))
        self.assertEqual((R.to_raw(g, 1000), R.to_raw(g, -1000)), (32767, -32768))  # 限制在 INT
        self.assertEqual((R.to_raw(self.t, 25), R.to_raw(self.t, 5, sig=True)), (4608, 13824))
        self.assertEqual((R.to_raw(self.v, -10, sig=True), R.to_raw(self.v, 2.5, sig=True)), (-27648, 6912))
        # 四捨五入與瀏覽器 Math.round 相同(.5 一律往上)
        g2 = dict(g, eng=[0, 27648])
        self.assertEqual((R.to_raw(g2, 2.5), R.to_raw(g2, -2.5), R.to_raw(g2, 3.5)), (3, -2, 4))

    def test_states(self):
        ai, aq, v, t = self.ai, self.aq, self.v, self.t
        want = [(ai, 0, "ok"), (ai, 27648, "ok"), (ai, 27649, "over"), (ai, 32511, "over"), (ai, 32512, "overflow"), (ai, 32767, "overflow"),
                (ai, -1, "under"), (ai, -4864, "under"), (ai, -4865, "wire_break"), (ai, -32768, "wire_break"),
                (aq, -6912, "under"), (aq, -6913, "clamp"), (aq, -32512, "clamp"), (aq, -32513, "underflow"), (aq, 32512, "overflow"),
                (v, -27648, "ok"), (v, -32512, "under"), (v, -32513, "underflow"), (t, -1, "invalid"), (t, 32511, "over")]
        for g, raw, st in want:
            self.assertEqual(R.raw_state(g, raw), st, (g["name"], g["dir"], raw))
        self.assertEqual(set(R.STATES), {"ok", "over", "under", "overflow", "underflow", "wire_break", "clamp", "invalid"})

    def test_matches_catalog_table(self):
        """每個模組的每種量程:上衝 / 下衝上限換算的訊號值 = H1 型錄表(手冊數字,誤差 ≤ 0.005)。"""
        cat = load()
        n = 0
        mods = [m for m in cat.data["modules"] if m["type"] == "sm" and ("AI" in m["io"] or "AQ" in m["io"])]
        for m in mods:
            for kind in ("AI", "AQ"):
                for name in m.get("ranges", {}).get(kind, []):
                    r = R.build({"cpu": "CPU 1214C DC/DC/DC", "slots": {"2": m["id"]}, "ranges": {f"2:{kind}.0": name}})
                    self.assertEqual(r.issues, [], (m["id"], name))
                    g = r.ranges[f"2:{kind}.0"]
                    src = cat.ranges["in" if kind == "AI" else "out"][name]
                    self.assertAlmostEqual(R.to_eng(g, src["over"]["max"], sig=True), src["over"]["eng"], delta=0.005)
                    if src["under"]:
                        self.assertAlmostEqual(R.to_eng(g, src["under"]["min"], sig=True), src["under"]["eng"], delta=0.005)
                    self.assertEqual(R.raw_state(g, src["over"]["max"]), "over")
                    self.assertEqual(R.raw_state(g, src["overflow"][0]), "overflow")
                    n += 1
        self.assertGreaterEqual(n, 20)

    def test_text(self):
        self.assertEqual(R.eng_text(self.ai, 13824), "50 %(12 mA)")
        self.assertEqual(R.eng_text(self.r.ranges["4:AI.1"], 13824), "12 mA")  # 工程值 = 訊號值:只寫一次
        self.assertEqual(R.range_line(self.ai), "4-20mA:0…27648 = 0…100 %(4…20 mA)")
        self.assertEqual((R.fmt_num(49.99638), R.fmt_num(-0.0001), R.fmt_num(117.5926)), ("49.996", "0", "117.593"))


class ScalerAndScenario(unittest.TestCase):
    SRC = _read(TANK_ST)

    def setUp(self):
        self.sc = R.Scaler(_demo(), self.SRC, "siemens-s7-1200")

    def test_scaler(self):
        sc = self.sc
        self.assertEqual(set(sc.by), {"ai_level", "ai_temp", "aq_valvepos"})
        self.assertEqual([sc.raw("AI_Level", v) for v in ("50%", "12mA", "12 mA", "0 mA", {"eng": 50}, {"sig": 12}, 13824, True)],
                         [13824, 13824, 13824, -6912, 13824, 13824, 13824, True])
        self.assertEqual(sc.raw("ai_temp", "75°C"), 13824)
        self.assertEqual(sc.raw("run", "5 pcs"), "5 pcs")  # 沒有接到類比通道的字串照原樣交給虛擬 PLC
        with self.assertRaisesRegex(STError, r"unit 'bar' does not match 4:AI.0 %IW128 .*write % or mA"):
            sc.raw("AI_Level", "50bar")
        with self.assertRaisesRegex(STError, "not wired to an analog channel"):
            sc.raw("level_pct", {"eng": 50})
        with self.assertRaisesRegex(STError, 'or set the engineering range in the rack config ranges'):
            R.Scaler(_demo(ranges={}), self.SRC, "siemens-s7-1200").raw("AI_Level", "50%")
        with self.assertRaisesRegex(STError, "need a rack config"):
            R.Scaler().raw("AI_Level", {"eng": 1})
        bad = R.Scaler(_demo(ranges={"4:AI.0": "1-5V"}), self.SRC, "siemens-s7-1200")
        self.assertEqual(bad.raw("AI_Level", 5), 5)  # 組態有錯:沒用到工程值就不報錯
        with self.assertRaisesRegex(STError, "rack configuration has 1 error"):
            bad.raw("AI_Level", "50%")
        f = sc.want("AQ_ValvePos", "50%")
        self.assertEqual([f(x) for x in (13823, 13824, 13825, 13826, 13822)], [True, True, True, False, False])
        f = sc.want("AQ_ValvePos", {"eng": 50, "tol": 0.1})  # 0.1 % = 27.648 個原始值
        self.assertEqual([f(13824 + 27), f(13824 - 28), f("x")], [True, False, False])
        self.assertIsNone(sc.want("AQ_ValvePos", 13824))
        self.assertEqual(sc.text("AQ_ValvePos", 6912), "6912 = 25 %(8 mA)")

    def test_example_scenario(self):
        res = run_scenario_full(self.SRC, _read(TANK_SCN), rack=_read(DEMO))
        self.assertEqual(failures(res["steps"]), [])
        texts = [c.get("actual_text") for s in res["steps"] for c in s["checks"] if c["var"] == "AQ_ValvePos"]
        self.assertEqual(texts, ["0 = 0 %(4 mA)", "13824 = 50 %(12 mA)", "6912 = 25 %(8 mA)", "27648 = 100 %(20 mA)",
                                 "0 = 0 %(4 mA)", "0 = 0 %(4 mA)"])
        # 情境本身帶 rack(Web 貼上整份情境)= 參數
        spec = json.loads(_read(TANK_SCN))
        spec["rack"] = _demo()
        self.assertEqual(failures(run_scenario_full(self.SRC, spec)["steps"]), [])

    def test_equivalent_to_raw_scenario(self):
        """工程值寫法換算成原始值後,逐步結果(實際值、通過與否)完全相同。"""
        spec = json.loads(_read(TANK_SCN))
        eng = run_scenario_full(self.SRC, spec, rack=_demo())["steps"]
        raw = json.loads(json.dumps(spec))
        for st in raw["steps"]:
            for k in ("set",):
                st[k] = {n: self.sc.raw(n, v) for n, v in st.get(k, {}).items()}
            st["expect"] = {n: (self.sc.raw(n, v) if not isinstance(v, dict) else self.sc.raw(n, {"eng": v["eng"]})) for n, v in st["expect"].items()}
            st.pop("observe", None)
        rr = run_scenario_full(self.SRC, raw)["steps"]
        self.assertEqual([[(c["var"], c["actual"], c["pass"]) for c in s["checks"] if "(observe)" not in c["var"]] for s in eng],
                         [[(c["var"], c["actual"], c["pass"]) for c in s["checks"]] for s in rr])

    def test_mutations_caught(self):
        muts = {"閥開度少乘 100": ("/ 100.0 * 27648.0", "* 27648.0 / 1000.0"),
                "液位換算用 32767": ("/ 27648.0 * 100.0", "/ 32767.0 * 100.0"),
                "閥門門檻 30 %": ("level_pct > 20.0", "level_pct > 30.0")}
        for name, (a, b) in muts.items():
            self.assertIn(a, self.SRC, name)
            res = run_scenario_full(self.SRC.replace(a, b), _read(TANK_SCN), rack=_demo())
            self.assertTrue(failures(res["steps"]), name)

    def test_failure_messages(self):
        spec = {"profile": "siemens-s7-1200", "steps": [
            {"name": "s1", "set": {"AI_Level": "50%"}, "expect": {"AQ_ValvePos": "60%"}, "observe": {"AI_Level": ["10%"]}}]}
        res = run_scenario_full(self.SRC, spec, rack=_demo())
        f = {x["var"]: x for x in failures(res["steps"])}
        self.assertEqual((f["AQ_ValvePos"]["expected"], f["AQ_ValvePos"]["actual"], f["AQ_ValvePos"]["actual_text"]), ("60%", 0, "0 = 0 %(4 mA)"))
        self.assertEqual(f["AI_Level(observe)"]["actual_text"], ["13824 = 50 %(12 mA)"])
        # 沒有機架:set / expect / observe 都改用可修正的說明
        for st in ({"set": {"AI_Level": "50%"}}, {"expect": {"AI_Level": "50%"}}, {"observe": {"AI_Level": ["50%"]}}):
            with self.assertRaisesRegex(STError, "need a rack config with analog ranges"):
                run_scenario_full(self.SRC, {"profile": "siemens-s7-1200", "steps": [dict(name="x", **st)]})
        with self.assertRaisesRegex(STError, "level_pct is not wired"):
            run_scenario_full(self.SRC, {"profile": "siemens-s7-1200", "steps": [{"set": {"level_pct": {"eng": 5}}}]}, rack=_demo())
        # TIME / STRING 變數的「數字 + 單位」不是工程值:維持原本的錯誤 / 比對(不顯示機架說明)
        tsrc = "PROGRAM p\nVAR t : TIME; s : STRING; n : INT; END_VAR\nn := n;\nEND_PROGRAM\n"
        with self.assertRaisesRegex(STError, "not a time/date literal"):
            run_scenario_full(tsrc, {"steps": [{"set": {"t": "5s"}}]})
        res = run_scenario_full(tsrc, {"steps": [{"set": {"s": "5 pcs"}, "expect": {"s": "5 pcs", "t": "5s"}}]})
        self.assertEqual([(c["var"], c["pass"]) for c in res["steps"][0]["checks"]], [("s", True), ("t", False)])
        with self.assertRaisesRegex(STError, "need a rack config"):
            run_scenario_full(tsrc, {"steps": [{"set": {"n": "5 bar"}}]})
        # IEC 定址(Profile iec):%IW128 是 word 128 = 位元組 256,不在機架上 → 不換算、說明原因
        with self.assertRaisesRegex(STError, "need a rack config|not wired"):
            run_scenario_full(self.SRC, {"profile": "iec", "steps": [{"set": {"AI_Level": {"eng": 5}}}]}, rack=_demo())


class CliAndWeb(unittest.TestCase):
    def test_hw_check_lists_ranges(self):
        code, out, _ = _cli("hw", "check", DEMO)
        self.assertEqual(code, 0)
        self.assertIn("類比量程(組態 ranges;預設 = 模組預設量程、同組 = 與同一組通道相同):", out)
        self.assertRegex(out, r"插槽 4 AI\.0\s+%IW128\s+4-20mA\s+組態\s+" + re.escape("0…27648 = 0…100 %(4…20 mA)"))
        self.assertRegex(out, r"插槽 4 AI\.1\s+%IW130\s+4-20mA\s+同組")
        self.assertIn("4–20 mA 輸入原始值低於 -4864 視為斷線(插槽 4 AI.0、插槽 4 AI.1)", out)
        code, out, _ = _cli("hw", "check", DEMO, "--json")
        j = json.loads(out)
        self.assertEqual(next(c for c in j["channels"] if c["id"] == "4:AI.0")["range"]["eng"], [0, 100])

    def test_cli_test_rack(self):
        code, out, _ = _cli("test", TANK_ST, TANK_SCN, "--rack", DEMO)
        self.assertEqual((code, out.strip()), (0, "PASS"))
        code, out, err = _cli("test", TANK_ST, TANK_SCN)
        self.assertEqual(code, 1)
        self.assertIn("need a rack config", out + err)
        with tempfile.TemporaryDirectory() as d:
            bad = os.path.join(d, "s.json")
            spec = json.loads(_read(TANK_SCN))
            spec["steps"][1]["expect"]["AQ_ValvePos"] = "60%"
            with open(bad, "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False)
            code, out, _ = _cli("test", TANK_ST, bad, "--rack", DEMO)
            self.assertEqual(code, 1)
            self.assertIn("AQ_ValvePos expected '60%' got '13824 = 50 %(12 mA)'", out)

    def test_web(self):
        src = _read(TANK_ST)
        code, out = handle("POST", "/api/hw/rack", {"rack": _demo(), "code": src, "profile": "siemens-s7-1200"}, None)
        self.assertEqual(code, 200)
        ch = {c["id"]: c for c in out["channels"]}
        self.assertEqual((ch["4:AI.0"]["range"]["name"], ch["5:AQ.0"]["range"]["unit"]), ("4-20mA", "%"))
        self.assertNotIn("range", ch["2:DI.0"])
        self.assertEqual(set(out["states"]), set(R.STATES))
        code, out = handle("POST", "/api/test", {"code": src, "scenario": _read(TANK_SCN), "profile": "siemens-s7-1200", "rack": _demo()}, None)
        self.assertEqual((code, out["passed"]), (200, True))
        code, out = handle("POST", "/api/test", {"code": src, "scenario": _read(TANK_SCN), "profile": "siemens-s7-1200"}, None)
        self.assertEqual((code, out["step"]), (400, 0))
        self.assertIn("need a rack config", out["error"])
        ev = [{"cycle": 0, "name": "I_StopOk", "value": True}, {"cycle": 0, "name": "I_EStopOk", "value": True},
              {"cycle": 1, "name": "I_StartPB", "value": True}, {"cycle": 2, "name": "AI_Level", "value": "50%"},
              {"cycle": 4, "name": "AI_Level", "value": "8mA"}]
        for long in (False, True):
            code, out = handle("POST", "/api/run", {"code": src, "profile": "siemens-s7-1200", "cycles": 6, "events": ev, "rack": _demo(), "long": long}, None)
            self.assertEqual(code, 200, out)
            cols = out["columns"]
            last = out["rows"][-1]
            self.assertEqual((last[cols.index("AI_Level")], last[cols.index("AQ_ValvePos")]), (6912, 6912), long)
        code, out = handle("POST", "/api/run", {"code": src, "profile": "siemens-s7-1200", "cycles": 3, "events": ev}, None)
        self.assertEqual(code, 400)
        self.assertIn("event 2: AI_Level", out["error"])
        self.assertIn("need a rack config", out["error"])
        # TIME 變數寫 5s:原本的錯誤(不是機架說明)
        tsrc = "PROGRAM p\nVAR t : TIME; n : INT; END_VAR\nn := n;\nEND_PROGRAM\n"
        code, out = handle("POST", "/api/run", {"code": tsrc, "cycles": 2, "events": [{"cycle": 0, "name": "t", "value": "5s"}]}, None)
        self.assertEqual(code, 400)
        self.assertIn("not a time/date literal", out["error"])


class Browser(unittest.TestCase):
    def test_ui_static(self):
        html = _read(os.path.join(ROOT, "plc_st", "web", "index.html"))
        for s in ('id="rkrgbox"', 'id="rkrg"', "function rkRgTable", "function rkEngOpen", "rack:rk.cfg||undefined", "RG_ENG.test(x)?x:"):
            self.assertIn(s, html)
        self.assertEqual(html.count("rack:rk.cfg||undefined"), 2)  # /api/test 與 /api/run
        ci = _read(os.path.join(ROOT, ".github", "workflows", "ci.yml"))
        self.assertIn("node tests/ui_e11_h4.js", ci)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_js_matches_python(self):
        """index.html 的 rgEng / rgRaw / rgState / rgNum 與 rack.py 逐值相同。"""
        html = _read(os.path.join(ROOT, "plc_st", "web", "index.html"))
        start = html.index("const rgEng=")
        js = html[start:html.index("const rgSame=", start)]
        r = R.build(_demo(ranges={"4:AI.0": {"range": "4-20mA", "eng": [0, 100], "unit": "%"}, "5:AQ.0": "4-20mA", "5:AQ.1": "0-20mA"}))
        gs = [r.ranges[k] for k in ("4:AI.0", "4:AI.2", "5:AQ.0", "5:AQ.1", "cpu:AI.0")]
        raws = [-32768, -32513, -32512, -27648, -7000, -6913, -6912, -4865, -4864, -1, 0, 1, 13824, 27648, 27649, 32511, 32512, 32767]
        engs = [-200, -25, -0.5, 0, 0.0001, 2.5, 33.333, 50, 99.99, 100, 117.6, 500]
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "t.js")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(js + "\nconst gs=" + json.dumps(gs) + ",raws=" + json.dumps(raws) + ",engs=" + json.dumps(engs) + ";\n"
                         "console.log(JSON.stringify(gs.map(g=>({st:raws.map(x=>rgState(g,x)),e:raws.map(x=>rgNum(rgEng(g,x))),"
                         "s:raws.map(x=>rgNum(rgEng(g,x,true))),r:engs.map(x=>rgRaw(g,x)),rs:engs.map(x=>rgRaw(g,x,true))}))));\n")
            out = subprocess.run(["node", f], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        want = [{"st": [R.raw_state(g, x) for x in raws], "e": [R.fmt_num(R.to_eng(g, x)) for x in raws],
                 "s": [R.fmt_num(R.to_eng(g, x, sig=True)) for x in raws], "r": [R.to_raw(g, x) for x in engs],
                 "rs": [R.to_raw(g, x, sig=True) for x in engs]} for g in gs]
        self.assertEqual(got, want)


if __name__ == "__main__":
    unittest.main()
