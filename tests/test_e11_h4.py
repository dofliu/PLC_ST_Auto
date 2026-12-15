"""E11 H4:類比模組換算(S7-1200)— 原始值 ⇄ 訊號(mA / V)⇄ 工程值、上衝 / 下衝 / 上溢 / 下溢、4–20 mA 斷線。

1. `plc_st.analog`:型錄每一種量程的額定端點、上衝 / 下衝上限、上溢 / 下溢、斷線(表 A-138「低於 -4864 表示斷線」)、
   CPU 內建 0–10 V 不支援負值、輸出的替代值 / 4–20 mA 夾到 0 mA、四捨五入遠離 0、量程名稱寫法
2. 機架組態 `analog`:預設量程(型錄第一個)、指定量程 / 工程值、量程不在模組清單 → 錯誤並用預設、通道不存在 → 錯誤、
   結構錯誤 → 插槽拒絕、同組電壓 / 電流不同 → 警告;`channels[].analog` 給 UI;`hw check` 列出類比通道
3. 情境:`set` 可寫 {"eng"} / {"mA"} / {"raw"} / "wire_break" / "overflow" / "underflow",`expect` 工程值容差與狀態;
   沒有量程時明確報錯;`plc-st test --rack` 由機架組態取得量程;液位槽範例情境(examples/rack/tank_s7_1200.scenario.json)
4. Web:`/api/hw/rack` 的通道量程、`/api/test` 帶 rack;UI 的 JS 換算(rkAna / rkAiConv)與 Python 一致(有 node 時)
"""
import copy
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st import analog as A  # noqa: E402
from plc_st import rack as R  # noqa: E402
from plc_st.cli import main as cli_main  # noqa: E402
from plc_st.hwcatalog import load  # noqa: E402
from plc_st.lexer import STError  # noqa: E402
from plc_st.parser import parse  # noqa: E402
from plc_st.scenario import failures, run_scenario_full  # noqa: E402
from plc_st.web import handle  # noqa: E402

RACK_DIR = os.path.join(ROOT, "examples", "rack")
TANK_ST = os.path.join(RACK_DIR, "tank_s7_1200.st")
TANK_SCN = os.path.join(RACK_DIR, "tank_s7_1200.scenario.json")
DEMO = os.path.join(RACK_DIR, "s7_1200_demo.json")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _demo():
    return json.loads(_read(DEMO))


def _cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli_main(list(args))
    return code, out.getvalue(), err.getvalue()


class Conversions(unittest.TestCase):
    def test_every_catalog_range(self):
        """每一種量程:額定端點互換、上衝 / 下衝上限讀得到表中的工程值、再多 1 個原始值就是上溢 / 下溢。"""
        cat = load()
        n = 0
        for d in ("in", "out"):
            for name, rng in cat.ranges[d].items():
                with self.subTest(range=name, dir=d):
                    ch = A.channel(name, d)
                    (r0, r1), (e0, e1) = rng["raw"], rng["eng"]
                    self.assertEqual(ch.read(r0)["state"], "rated")
                    self.assertAlmostEqual(ch.read(r1)["signal"], e1)
                    self.assertAlmostEqual(ch.read(r0)["signal"], e0)
                    o = rng["over"]
                    self.assertEqual(ch.read(o["max"])["state"], "over")
                    self.assertAlmostEqual(ch.read(o["max"])["signal"], o["eng"], delta=0.005)
                    self.assertEqual(ch.read(o["max"] + 1)["state"], "overflow")
                    self.assertEqual(ch.read(32767)["state"], "overflow")
                    self.assertIsNone(ch.read(32767)["signal"])
                    if d == "in":
                        self.assertEqual(ch.raw_of(signal=e0), r0)
                        self.assertEqual(ch.raw_of(signal=e1), r1)
                        self.assertEqual(ch.raw_of(signal=o["eng"] + 0.1), A.OVERFLOW_RAW)
                        u = rng["under"]
                        if u:
                            self.assertEqual(ch.read(u["min"])["state"], "under")
                            self.assertAlmostEqual(ch.read(u["min"])["signal"], u["eng"], delta=0.005)
                            low = ch.read(u["min"] - 1)["state"]
                            self.assertEqual(low, "wire_break" if rng.get("wire_break_below") is not None else "underflow")
                            self.assertEqual(ch.raw_of(signal=u["eng"] - 0.1), A.UNDERFLOW_RAW)
                        else:  # CPU 內建 0–10 V:不支援負值 → 讀為 0
                            self.assertEqual(ch.raw_of(signal=-1), 0)
                    n += 1
        self.assertEqual(n, 10)  # 輸入 7 種 + 輸出 3 種

    def test_four_to_twenty(self):
        ch = A.channel("4-20mA", "in", [0, 100], "%")
        self.assertEqual(ch.raw_of(eng=50), 13824)
        self.assertEqual(ch.raw_of(signal=12), 13824)
        self.assertEqual(ch.raw_of(signal=16), 20736)
        self.assertEqual(ch.raw_of(signal=3.5), -864)  # 下衝仍在量測範圍(不是斷線)
        self.assertEqual(ch.raw_of(eng=110), 30413)    # 21.6 mA 上衝
        self.assertEqual(ch.raw_of(eng=120), 32767)    # 23.2 mA > 22.81 mA → 上溢
        self.assertEqual(ch.raw_of(signal=0.8), -32768)  # < 1.185 mA → 斷線
        for sp in ("wire_break", "斷線", "open_wire", "underflow", "下溢"):
            self.assertEqual(ch.raw_of(special=sp), -32768, sp)
        self.assertEqual(ch.raw_of(special="overflow"), 32767)
        r = ch.read(13824)
        self.assertEqual((r["state"], r["signal"], r["eng"], r["text"]), ("rated", 12.0, 50.0, "12 mA · 50 %"))
        r = ch.read(-32768)
        self.assertEqual((r["state"], r["fault"], r["eng"]), ("wire_break", True, None))
        self.assertIn("斷線", r["text"])
        self.assertEqual(ch.read(-4864)["state"], "under")
        self.assertEqual(ch.read(-4865)["state"], "wire_break")
        self.assertIn("下衝", ch.read(-864)["text"])

    def test_rounding_and_inputs(self):
        ch = A.channel("±10V", "in")
        self.assertEqual(ch.raw_of(signal=-5), -13824)
        self.assertEqual(ch.raw_of(signal=0.00018), 0)
        self.assertEqual(ch.raw_of(signal=0.00027), 1)    # 0.746 → 1(四捨五入)
        self.assertEqual(ch.raw_of(signal=-0.00027), -1)  # 遠離 0
        self.assertEqual(ch.raw_of(special="wire_break"), 0)  # 電壓量程斷線讀到約 0 V(無法與 0 區分)
        v = A.channel("0-10V", "in", [0, 150], "°C")
        self.assertEqual(v.raw_of(eng=75), 13824)
        with self.assertRaisesRegex(STError, "沒有下溢"):
            v.raw_of(special="underflow")
        with self.assertRaisesRegex(STError, "未知的類比狀態"):
            v.raw_of(special="short")
        with self.assertRaisesRegex(STError, "沒有設定工程值"):
            A.channel("4-20mA").raw_of(eng=50)
        with self.assertRaisesRegex(STError, "-32768…32767"):
            v.raw_of(raw=40000)

    def test_outputs(self):
        q = A.channel("4-20mA", "out", [0, 100], "%")
        self.assertEqual(q.read(-6912)["signal"], 0.0)
        self.assertEqual(q.read(-6913)["state"], "clamped")
        self.assertEqual(q.read(-6913)["signal"], 0.0)
        self.assertEqual(q.read(-32513)["state"], "underflow")
        self.assertIn("替代值", q.read(32600)["text"])
        self.assertTrue(q.read(32600)["fault"])
        z = A.channel("0-20mA", "out")
        self.assertEqual((z.read(-5)["state"], z.read(-5)["signal"]), ("clamped", 0.0))

    def test_range_names(self):
        cat = load()
        for s in ("4-20mA", "4–20 mA", "4..20MA", "4~20mA", "4 to 20 mA"):
            self.assertEqual(A.find_range(cat, s, "in")[0], "4-20mA", s)
        for s in ("±10V", "+-10V", "+/-10 V", "±10 v"):
            self.assertEqual(A.find_range(cat, s, "in")[0], "±10V", s)
        with self.assertRaisesRegex(STError, "不在可選量程"):
            A.find_range(cat, "0-10V", "out")
        with self.assertRaisesRegex(STError, "不在可選量程.*±10V、0-20mA"):
            A.find_range(cat, "4-20mA", "out", ["±10V", "0-20mA"])

    def test_value_and_expect_forms(self):
        ch = A.channel("4-20mA", "in", [0, 100], "%")
        self.assertEqual(A.value_raw(ch, 1000, "x"), 1000)
        self.assertEqual(A.value_raw(ch, {"eng": 25}, "x"), 6912)
        self.assertEqual(A.value_raw(ch, {"mA": 8}, "x"), 6912)
        self.assertEqual(A.value_raw(ch, {"signal": 8}, "x"), 6912)
        self.assertEqual(A.value_raw(ch, {"raw": -864}, "x"), -864)
        for bad, msg in (({"V": 5}, "訊號單位是 mA"), ({"eng": 1, "mA": 2}, "剛好一個"), (12.5, "必須是整數"),
                         (True, "TRUE / FALSE"), ({"pct": 1}, "未知的類比值寫法")):
            with self.assertRaisesRegex(STError, msg):
                A.value_raw(ch, bad, "x")
        self.assertEqual(A.expect_check(ch, {"eng": 50}, 13900)[0], True)   # 容差預設 0.5 % 額定範圍
        self.assertEqual(A.expect_check(ch, {"eng": 50}, 15000)[0], False)
        self.assertEqual(A.expect_check(ch, {"eng": 50, "tol": 0.1}, 13900)[0], False)
        self.assertEqual(A.expect_check(ch, {"mA": 12, "tol": 0.01}, 13824), (True, "13824(12 mA · 50 %)"))
        self.assertEqual(A.expect_check(ch, "wire_break", -32768)[0], True)
        self.assertEqual(A.expect_check(ch, "overflow", 32767)[0], True)
        self.assertEqual(A.expect_check(ch, "overflow", 30000)[0], False)
        self.assertFalse(A.expect_check(ch, {"eng": 50}, -32768)[0])  # 斷線時工程值不存在 → 不符


class RackAnalog(unittest.TestCase):
    def test_defaults_and_demo(self):
        rk = R.build(_demo())
        self.assertEqual(rk.issues, [])
        an = {c["id"]: c["analog"] for c in rk.channels if c.get("analog")}
        self.assertEqual(sorted(an), ["4:AI.0", "4:AI.1", "4:AI.2", "4:AI.3", "5:AQ.0", "5:AQ.1", "cpu:AI.0", "cpu:AI.1"])
        self.assertEqual((an["cpu:AI.0"]["range"], an["cpu:AI.0"]["configured"]), ("0-10V", False))
        self.assertEqual((an["4:AI.0"]["range"], an["4:AI.0"]["scale"], an["4:AI.0"]["scale_unit"]), ("4-20mA", [0, 100], "%"))
        self.assertEqual((an["4:AI.2"]["range"], an["4:AI.2"]["configured"]), ("±10V", False))  # 型錄第一個 = 預設
        self.assertEqual(an["4:AI.0"]["options"], ["±10V", "±5V", "±2.5V", "0-20mA", "4-20mA"])
        self.assertEqual(an["5:AQ.0"]["dir"], "out")
        self.assertEqual(an["4:AI.0"]["wire_break_below"], -4864)
        self.assertNotIn("analog", next(c for c in rk.channels if c["kind"] == "DI"))

    def test_config_problems(self):
        cfg = {"cpu": {"model": "CPU 1215C DC/DC/DC", "analog": {"AQ.1": {"range": "0-20mA", "scale": [0, 50], "unit": "bar"}}},
               "sb": {"model": "SB 1231 AI1", "analog": {"AI0": "0-20mA"}},
               "slots": {"2": {"model": "SM 1231 AI4", "analog": {"AI.0": "4-20mA", "AI.1": "±5V", "AI.2": "0-10V", "AI.7": "±10V"}},
                         "3": {"model": "SM 1234 AI4/AQ2", "analog": {"AQ.0": "4-20mA"}}}}
        rk = R.build(cfg)
        msgs = [(i["severity"], i["msg"], i["places"]) for i in rk.issues]
        self.assertIn(("error", "插槽 2 SM 1231 AI4:analog 的 AI.7 不存在(類比通道:AI.0–AI.3)", [2]), msgs)
        self.assertTrue(any(m.startswith("插槽 2 SM 1231 AI4 AI.2:類比輸入量程 '0-10V' 不在可選量程") and m.endswith("(先用預設量程 ±10V)")
                            for _, m, _ in msgs), msgs)
        self.assertTrue(any(s == "warning" and "AI.0 4-20mA、AI.1 ±5V 同一組" in m for s, m, _ in msgs), msgs)
        self.assertTrue(any("插槽 3 SM 1234 AI4/AQ2 AQ.0:類比輸出量程 '4-20mA' 不在可選量程(±10V、0-20mA)" in m for _, m, _ in msgs), msgs)
        self.assertEqual(rk.achan["2:AI.2"].range, "±10V")
        self.assertEqual(rk.achan["cpu:AQ.1"].describe(), "0-20mA(0…27648 = 0…20 mA)→ 0…50 bar".replace(")→", ") →"))
        self.assertEqual(rk.achan["sb:AI.0"].range, "0-20mA")
        # 結構錯誤:插槽拒絕(紅框),CPU 的結構錯誤丟 STError
        rk = R.build({"cpu": "CPU 1214C DC/DC/DC", "slots": {"2": {"model": "SM 1231 AI4", "analog": ["4-20mA"]}}})
        self.assertEqual([r["place"] for r in rk.rejected], [2])
        self.assertIn("analog 必須是物件", rk.issues[0]["msg"])
        rk = R.build({"cpu": "CPU 1214C DC/DC/DC", "slots": {"2": {"model": "SM 1231 AI4", "analog": {"AI.0": {"range": "4-20mA", "scale": [1, 1]}}}}})
        self.assertIn("scale 必須是 [下限, 上限]", rk.issues[0]["msg"])
        rk = R.build({"cpu": "CPU 1214C DC/DC/DC", "slots": {"2": {"model": "SM 1231 AI4", "analog": {"X.0": "4-20mA"}}}})
        self.assertIn("寫法不對", rk.issues[0]["msg"])
        with self.assertRaisesRegex(STError, "未知欄位 'gain'"):
            R.build({"cpu": {"model": "CPU 1214C DC/DC/DC", "analog": {"AI.0": {"gain": 2}}}})

    def test_analog_map_and_cli(self):
        rk = R.build(_demo())
        m = R.analog_map(rk, parse(_read(TANK_ST)))
        self.assertEqual({k: v.range for k, v in m.items()}, {"ai_level": "4-20mA", "ai_temp": "0-10V", "aq_valvepos": "4-20mA"})
        src = "PROGRAM P\nVAR\n  ai AT %IW128 : ARRAY[0..1] OF INT;\n  aq AT %QW146 : INT;\nEND_VAR\naq := ai[1];\nEND_PROGRAM\n"
        m = R.analog_map(rk, parse(src))
        self.assertEqual({k: v.range for k, v in m.items()}, {"ai[0]": "4-20mA", "ai[1]": "4-20mA", "aq": "±10V"})
        code, out, err = _cli("hw", "check", DEMO)
        self.assertEqual(code, 0, err)
        self.assertIn("類比通道(量程 = 組態 analog", out)
        self.assertRegex(out, r"插槽 4 SM 1231 AI4 AI\.0\s+%IW128\s+4-20mA\(0…27648 = 4…20 mA\) → 0…100 %")
        self.assertRegex(out, r"CPU 1214C DC/DC/DC 內建 AI\.0\s+%IW64\s+0-10V\(0…27648 = 0…10 V\)\s+預設")
        self.assertIn("組態檢查:沒有問題", out)


class Scenarios(unittest.TestCase):
    def test_tank_example(self):
        res = run_scenario_full(_read(TANK_ST), _read(TANK_SCN))
        self.assertEqual(failures(res["steps"]), [])
        self.assertEqual(len(res["steps"]), 12)
        self.assertEqual(res["analog"], {"AI_Level": "4-20mA(0…27648 = 4…20 mA) → 0…100 %",
                                         "AQ_ValvePos": "4-20mA(0…27648 = 4…20 mA) → 0…100 %"})
        raw = {s["step"]: s.get("set_raw") for s in res["steps"]}
        self.assertEqual(raw["液位 50 % → 出料閥開、閥開度 50 %(12 mA)"], {"AI_Level": 13824})
        self.assertEqual(raw["傳送器斷線(4–20 mA 低於 1.185 mA → -32768)→ 停機、警報"], {"AI_Level": -32768})
        self.assertIsNone(raw["放開啟動鈕"])
        chk = res["steps"][3]["checks"]
        self.assertEqual([c for c in chk if c["var"] == "AQ_ValvePos"][0]["actual_text"], "13824(12 mA · 50 %)")

    def test_failure_text_and_errors(self):
        spec = json.loads(_read(TANK_SCN))
        spec["steps"][3]["expect"]["AQ_ValvePos"] = {"eng": 40}
        fails = failures(run_scenario_full(_read(TANK_ST), spec)["steps"])
        self.assertEqual(len(fails), 1)
        self.assertEqual((fails[0]["var"], fails[0]["expected"], fails[0]["actual_text"]),
                         ("AQ_ValvePos", {"eng": 40}, "13824(12 mA · 50 %)"))
        bare = copy.deepcopy(spec)
        del bare["analog"]
        with self.assertRaisesRegex(STError, r'AI_Level: \{"eng": 10\} is an analog value .* "analog": \{"AI_Level"') as cm:
            run_scenario_full(_read(TANK_ST), bare)
        self.assertEqual(cm.exception.step_index, 0)
        bad = copy.deepcopy(spec)
        bad["analog"]["AI_Level"] = {"range": "0-10V"}  # AT %IW128 + 0-10V:輸入量程,方向對但沒有 scale
        with self.assertRaisesRegex(STError, "沒有設定工程值 scale"):
            run_scenario_full(_read(TANK_ST), bad)
        bad["analog"] = {"AQ_ValvePos": "0-10V"}  # AT %QW → 輸出,0-10V 只有輸入
        with self.assertRaisesRegex(STError, "analog AQ_ValvePos:類比輸出量程 '0-10V' 不在可選量程"):
            run_scenario_full(_read(TANK_ST), bad)
        bad["analog"] = {"AQ_ValvePos": {"range": "0-10V", "kind": "AI"}}  # kind 指定方向
        run_scenario_full(_read(TANK_ST), {"profile": "siemens-s7-1200", "analog": bad["analog"], "steps": [{"cycles": 1}]})
        with self.assertRaisesRegex(STError, "scenario analog must be an object"):
            run_scenario_full(_read(TANK_ST), {"analog": [], "steps": []})

    def test_enum_and_string_values_untouched(self):
        """列舉成員叫 OVERFLOW、字串變數寫 "overflow" 時照舊(不是類比寫法);INT 沒有量程才報錯。"""
        src = ("TYPE E_Alm : (NONE, OVERFLOW, UNDERFLOW); END_TYPE\nPROGRAM P\nVAR_INPUT st : E_Alm; s : STRING; n : INT; END_VAR\n"
               "VAR_OUTPUT q : BOOL; END_VAR\nq := st = E_Alm#OVERFLOW;\nEND_PROGRAM\n")
        res = run_scenario_full(src, {"steps": [{"set": {"st": "OVERFLOW", "s": "overflow"}, "cycles": 1,
                                                 "expect": {"q": True, "st": "OVERFLOW", "s": "overflow"}}]})
        self.assertEqual(failures(res["steps"]), [])
        with self.assertRaisesRegex(STError, "n has no analog range"):
            run_scenario_full(src, {"steps": [{"set": {"n": "overflow"}, "cycles": 1}]})

    def test_rack_defaults_and_override(self):
        spec = json.loads(_read(TANK_SCN))
        del spec["analog"]
        rk = R.build(_demo())
        res = run_scenario_full(_read(TANK_ST), spec, analog=R.analog_map(rk, parse(_read(TANK_ST))))
        self.assertEqual(failures(res["steps"]), [])
        self.assertEqual(sorted(res["analog"]), ["AI_Level", "AI_Temp", "AQ_ValvePos"])
        # 情境的 analog 覆蓋機架(只寫 scale 時沿用機架的量程)
        spec["analog"] = {"AI_Level": {"scale": [0, 200], "unit": "cm"}}
        spec["steps"] = [{"set": {"AI_Level": {"eng": 100}, "I_StopOk": True, "I_EStopOk": True}, "cycles": 1,
                          "expect": {"AI_Level": 13824}}]
        res = run_scenario_full(_read(TANK_ST), spec, analog=R.analog_map(rk, parse(_read(TANK_ST))))
        self.assertEqual(failures(res["steps"]), [])
        self.assertEqual(res["analog"]["AI_Level"], "4-20mA(0…27648 = 4…20 mA) → 0…200 cm")

    def test_cli(self):
        code, out, err = _cli("test", TANK_ST, TANK_SCN)
        self.assertEqual(code, 0, err)
        self.assertIn("類比通道:AI_Level 4-20mA(0…27648 = 4…20 mA) → 0…100 %", out)
        self.assertIn("PASS", out)
        spec = json.loads(_read(TANK_SCN))
        del spec["analog"]
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False)
            code, _, err = _cli("test", TANK_ST, p)
            self.assertEqual(code, 1)
            self.assertIn("has no analog range", err)
            code, out, err = _cli("test", TANK_ST, p, "--rack", DEMO, "--json")
            self.assertEqual(code, 0, err)
            self.assertEqual(sorted(json.loads(out)["analog"]), ["AI_Level", "AI_Temp", "AQ_ValvePos"])


class WebAndUi(unittest.TestCase):
    def test_api(self):
        code, out = handle("POST", "/api/hw/rack", {"rack": _demo(), "code": _read(TANK_ST), "profile": "siemens-s7-1200"}, None)
        self.assertEqual(code, 200)
        ch = {c["id"]: c for c in out["channels"]}
        self.assertEqual(ch["4:AI.0"]["analog"]["text"], "4-20mA(0…27648 = 4…20 mA) → 0…100 %")
        self.assertEqual(ch["4:AI.0"]["analog"]["note"], "液位傳送器")
        spec = json.loads(_read(TANK_SCN))
        del spec["analog"]
        p = {"code": _read(TANK_ST), "scenario": json.dumps(spec), "profile": "siemens-s7-1200"}
        code, out = handle("POST", "/api/test", p, None)
        self.assertEqual(code, 400)
        self.assertIn("has no analog range", out["error"])
        self.assertEqual(out["step"], 0)
        code, out = handle("POST", "/api/test", dict(p, rack=_demo()), None)
        self.assertEqual(code, 200, out)
        self.assertTrue(out["passed"])
        self.assertEqual(out["analog"]["AI_Level"], "4-20mA(0…27648 = 4…20 mA) → 0…100 %")
        code, out = handle("POST", "/api/test", dict(p, rack={"cpu": "nope"}), None)  # 機架組態錯誤:只用情境自己的 analog
        self.assertEqual(code, 400)

    def test_ui_static(self):
        html = _read(os.path.join(ROOT, "plc_st", "web", "index.html"))
        for frag in ('id="rkais"', "function rkAna(", "function rkAiConv(", "function rkSetRange(", "data-rg=",
                     "rack:rk.cfg||undefined", ".rkled.alt::after{background:radial-gradient(closest-side,rgba(var(--ga)",
                     "類比輸入模擬", "rkFaults(L)"):
            self.assertIn(frag, html)
        ci = _read(os.path.join(ROOT, ".github", "workflows", "ci.yml"))
        self.assertIn("tests/ui_e11_h4.js", ci)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_js_matches_python(self):
        """UI 的 rkAna(原始值 → 狀態 / 訊號 / 工程值)與 rkAiConv(工程值 → 原始值)與 plc_st.analog 一致。"""
        html = _read(os.path.join(ROOT, "plc_st", "web", "index.html"))
        grab = {}
        for name in ("rkNum", "rkLim", "RK_AST"):
            m = re.search(rf"^const {name}=[^\n]*", html, re.M)
            grab[name] = m.group(0).split("  //")[0]  # 去掉行尾註解
        for name in ("rkAna", "rkAiConv"):
            m = re.search(rf"^function {name}\(.*?(?=^\S)", html, re.M | re.S)
            grab[name] = m.group(0)
        cat = load()
        cases = []
        raws = [-32768, -32513, -32512, -20000, -6913, -6912, -4865, -4864, -864, -1, 0, 1, 13824, 27648, 27649, 32511, 32512, 32767]
        for d in ("in", "out"):
            for name in cat.ranges[d]:
                ch = A.channel(name, d, [0, 100], "%")
                for raw in raws:
                    r = ch.read(raw)
                    cases.append({"a": ch.as_dict(), "raw": raw, "st": r["state"], "sig": r["signal"], "eng": r["eng"],
                                  "fault": r["fault"]})
                if d == "in":
                    for eng in (-30, -17.6, -5, 0, 0.004, 33.3, 50, 100, 117.5, 117.7, 150):
                        cases.append({"a": ch.as_dict(), "toraw": eng, "want": ch.raw_of(eng=eng)})
        js = "\n".join(grab.values()) + """
const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const bad = [];
for (const c of cases) {
  if (c.toraw !== undefined) { const g = rkAiConv(c.a).toRaw(c.toraw); if (g !== c.want) bad.push([c.a.range, c.toraw, g, c.want]); continue; }
  const z = rkAna(c.a, c.raw), near = (x, y) => (x === null && y === null) || (x !== null && y !== null && Math.abs(x - y) < 1e-9);
  if (z.st !== c.st || !near(z.sig, c.sig) || !near(z.eng, c.eng) || z.fault !== c.fault) bad.push([c.a.range, c.a.dir, c.raw, z, c]);
}
console.log(JSON.stringify({n: cases.length, bad: bad.slice(0, 5)}));
"""
        p = subprocess.run(["node", "-e", js], input=json.dumps(cases), capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        res = json.loads(p.stdout)
        self.assertEqual(res["bad"], [])
        self.assertGreater(res["n"], 200)


if __name__ == "__main__":
    unittest.main()
