"""E17 從客戶需求到 PLC 的完整匿名範例(examples/geothermal/)。

1. 重現性:真實 LLM 草稿 + 工程師回答 + 人工整理 → 定稿規格、點位表、機架、接線主程式、合併程式(tools/build_geothermal.py,不經 LLM)。
2. 品質:定稿 100% / 0 錯誤 / 已簽核;四個 FB 的單元情境與整合情境通過、CASE 100%;程式與規格一致;S7-1200 機架與匯出沒有問題。
3. 故意寫錯的 16 個版本:規格檢查、規格不變式、單元情境、整合情境至少一種抓到。
4. 本項修正:單元情境的 CASE 覆蓋率只算受測 FB、合併檔 `test --spec` 套用全部單元的互鎖、晚一個掃描週期的訊號不誤報、答案後面括號說明。
5. 真實 LLM 評測(docs/eval_report_20261223_spec.md)發現的檢查缺口:類比原始值直接和工程值設定值比較 → error。
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import unittest

from plc_st.checker import check
from plc_st.cli import main
from plc_st.coverage import only
from plc_st.export import export
from plc_st.lexer import STError
from plc_st.rack import build, report
from plc_st.scenario import failures, run_scenario_full
from plc_st.spec import analog_scales, check_program, load_spec, signoff_state, spec_check, spec_hash
from plc_st.spec_answers import parse_seconds, parse_setpoint
from plc_st.spec_assets import prompt_section
from plc_st.spec_draft import parse_answers, refine
from plc_st.spec_edit import merge_plant_invariants, plant_interlocks, workspace_from_spec
from plc_st.workspace import generate_workspace, load_workspace, unit_test

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DIR = os.path.join(ROOT, "examples", "geothermal")
PROFILE = "siemens-s7-1200"


def read(name):
    with open(os.path.join(DIR, name), encoding="utf-8") as f:
        return f.read()


def tool():
    sp = importlib.util.spec_from_file_location("build_geothermal", os.path.join(ROOT, "tools", "build_geothermal.py"))
    mod = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(mod)
    return mod


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = main(list(args))
    return rc, out.getvalue(), err.getvalue()


def ex(name):
    return os.path.join(DIR, name)


SPEC = load_spec(ex("03_final.spec.json"))
SRC = read("geothermal.st")


class Reproducible(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = tool()

    def test_outputs_match_files(self):
        for name, text in self.tool.outputs().items():
            with self.subTest(name):
                self.assertEqual(read(name), text, "請執行 python tools/build_geothermal.py")

    def test_anonymous_and_own_material(self):
        for f in ("request.txt", "02_answers.txt", "03_edits.json"):
            with self.subTest(f):
                self.assertIn("自行撰寫的匿名範例", read(f)[:600])
        self.assertIn("匿名示範", read("fb_separator.st")[:200])

    def test_every_edit_has_a_reason(self):
        edits = json.loads(read("03_edits.json"))["edits"]
        self.assertGreater(len(edits), 40)
        self.assertTrue(all(len(e["why"]) >= 2 for e in edits))

    def test_edit_that_misses_its_target_is_reported(self):
        d = refine(load_spec(ex("01_draft.spec.json")), parse_answers(read("02_answers.txt")))[0]
        with self.assertRaisesRegex(KeyError, "沒有 Nope"):
            self.tool.apply_edits(d, [{"why": "x", "op": "set", "unit": "Separator", "list": "io", "name": "Nope", "fields": {}}])


class DraftToFinal(unittest.TestCase):
    def test_draft_is_a_real_llm_answer_with_open_questions(self):
        d = json.loads(read("01_draft.spec.json"))
        self.assertEqual(d["draft"]["provider"], "openai")
        self.assertEqual(len(d["units"]), 4)
        self.assertEqual(sum(len(u["open_questions"]) for u in d["units"]), 37)
        self.assertGreater(len(d["draft"]["reverted"]), 10)                  # 沒有來源的數值 / 極性改回 TBD
        self.assertLess(spec_check(load_spec(ex("01_draft.spec.json")))["percent"], 60)

    def test_answers_are_written_back(self):
        """37 題全部作答;只有 Q36(「不自動再啟動」不能寫成互鎖)沒有寫回,並說明原因。"""
        ans = parse_answers(read("02_answers.txt"))
        self.assertEqual(len(ans), 37)
        new, _, done = refine(load_spec(ex("01_draft.spec.json")), ans)
        self.assertEqual([x["id"] for x in new["draft"]["not_applied"]], ["Q36"])
        got = {s["name"]: (s["value"], s.get("hysteresis")) for u in new["units"] for s in u["setpoints"]}
        self.assertEqual(got["SEP_LEVEL_HIGH"], (60, 20))
        self.assertEqual(got["SEP_PRESSURE_HIGH"], (8, 0.5))
        self.assertGreater(len(done), 50)

    def test_double_coil_in_draft_is_refused(self):
        """草稿讓兩個單元都驅動主汽閥:依單元建立工作區必須拒絕並說明(人工整理的原因之一)。"""
        new = refine(load_spec(ex("01_draft.spec.json")), parse_answers(read("02_answers.txt")))[0]
        with self.assertRaisesRegex(STError, "MainSteamValveCmd 同時由單元 Separator、PlantMaster 驅動"):
            workspace_from_spec(new)

    def test_final_spec(self):
        r = spec_check(SPEC)
        self.assertEqual(r["percent"], 100)
        self.assertEqual([i for i in r["issues"] if i["severity"] in ("error", "todo", "warning")], [])
        self.assertEqual(signoff_state(SPEC)[0], "valid")
        self.assertEqual(SPEC["signoff"]["hash"], spec_hash(SPEC))
        self.assertEqual([u["name"] for u in SPEC["units"]], ["Separator", "PlantMaster", "CoolingWaterPumpSet", "CoolingTower"])
        self.assertEqual(SPEC["plan"]["io_estimate"], {"DI": 13, "DQ": 8, "AI": 3, "AQ": 0})


class Program(unittest.TestCase):
    def test_check_and_spec(self):
        issues = check(SRC, PROFILE)
        self.assertEqual([i.msg for i in issues if i.severity == "error"], [])
        self.assertTrue(all("dialect:" in i.msg for i in issues), [i.msg for i in issues])           # 只有 TIA 方言提示,沒有安全 / 可攜性警告
        for u in SPEC["units"]:
            with self.subTest(u["name"]):
                self.assertEqual([i.msg for i in check_program(SPEC, SRC, unit=u["name"])], [])

    def test_workspace(self):
        cfg, pous = load_workspace(ex("geothermal_ws.json"))
        res = generate_workspace(None, pous, cfg["tags_text"], cfg["profile"], spec=cfg["spec_data"])
        self.assertTrue(res["ok"], res["issues"])
        self.assertEqual(res["code"], SRC)                                   # plc-st workspace 的結果 = 倉庫中的合併檔(含規格檔頭)
        steps = {p["name"]: len(p["scenario"]["steps"]) for p in res["pous"]}
        self.assertEqual(steps, {"FB_Separator": 20, "FB_PlantMaster": 48, "FB_CoolingWaterPumpSet": 23, "FB_CoolingTower": 16, "GeoAux": 67})
        cov = {p["name"]: p["scenario"]["coverage"]["percent"] for p in res["pous"]}
        self.assertEqual(cov, {"FB_Separator": None, "FB_PlantMaster": 100.0, "FB_CoolingWaterPumpSet": 100.0, "FB_CoolingTower": None, "GeoAux": 100.0})

    def test_cli_test_with_whole_spec(self):
        rc, out, err = cli("test", ex("geothermal.st"), ex("geothermal.scenario.json"), "--spec", ex("03_final.spec.json"), "--require-coverage")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("CASE 覆蓋率 10/10 個標籤(100%)", out + err)
        self.assertIn("引用晚一個掃描週期的單元間訊號", err)                    # 說明為什麼有一條只在單元情境檢查

    def test_rack_and_exports(self):
        rack = build(read("rack.json"))
        self.assertEqual(rack.issues, [])
        self.assertEqual(report(rack, read("geothermal.csv"))["tags"]["issues"], [])
        scl = export(SRC, "scl")
        for t in ('FUNCTION_BLOCK "FB_Separator"', 'ORGANIZATION_BLOCK', "MainSteamValveCmd\tBool\t%Q0.1", "安全責任「EmergencyStop」:認證安全繼電器"):
            self.assertIn(t, scl)
        self.assertIn("<pou name=\"FB_PlantMaster\"", export(SRC, "plcopen"))


FILES = {"FB_Separator": "fb_separator", "FB_PlantMaster": "fb_plant_master", "FB_CoolingWaterPumpSet": "fb_pump_set", "FB_CoolingTower": "fb_cooling_tower"}
# (說明, FB, 原文, 改成, 抓到它的方法):S = check --spec、I = 規格不變式、U = 單元情境、P = 整合情境
MUTANTS = [
    ("急停極性寫反", "FB_PlantMaster", "tripNow := NOT EStopOK OR", "tripNow := EStopOK OR", "UP"),
    ("停止鈕(NC)當成 NO", "FB_PlantMaster", "IF startEdge.Q AND StopPB THEN", "IF startEdge.Q AND NOT StopPB THEN", "UP"),
    ("漏接急停", "FB_PlantMaster", "tripNow := NOT EStopOK OR NOT HighPressureRelayOK", "tripNow := NOT HighPressureRelayOK", "IUP"),
    ("高高液位不跳脫", "FB_Separator", "levelBad OR pressBad OR levelPct >= SEP_LEVEL_HIGH_HIGH OR", "levelBad OR pressBad OR", "IUP"),
    ("跳脫沒有鎖定", "FB_Separator", "ELSIF AlarmResetPB AND levelPct < SEP_LEVEL_HIGH_HIGH", "ELSIF levelPct < SEP_LEVEL_HIGH_HIGH", "U"),
    ("分離器跳脫不關主汽閥", "FB_PlantMaster", "OR NOT HighPressureRelayOK OR SeparatorTrip OR", "OR NOT HighPressureRelayOK OR", "IUP"),
    ("液位計斷線沒有處理", "FB_Separator", "levelBad := SeparatorLevel < RAW_BROKEN OR SeparatorLevel > RAW_OVER;", "levelBad := FALSE;", "IUP"),
    ("換泵時兩台同時運轉", "FB_CoolingWaterPumpSet", "Pump1RunCmd := Active = E_Pump#PUMP1;",
     "Pump1RunCmd := Active = E_Pump#PUMP1 OR (Active = E_Pump#PUMP2 AND NOT Pump2PressureOK);", "IUP"),
    ("運轉中水位過低不停泵", "FB_CoolingWaterPumpSet", "    ELSIF NOT TankPumpLevelOK THEN\n      tankLow := TRUE;\n      Active := E_Pump#FAILED;\n    ELSIF NOT Pump1OverloadOK",
     "    ELSIF NOT Pump1OverloadOK", "IUP"),
    ("沒有建壓就開主汽閥", "FB_PlantMaster", "ELSIF PumpsPressurized THEN", "ELSIF TRUE THEN", "UP"),
    ("先停泵才關主汽閥", "FB_PlantMaster", "\n  OR ((State = E_Plant#CLOSE_VALVE OR State = E_Plant#LOCKOUT)\n    AND CoolingWaterPumpSetRunEnable AND NOT SteamValveClosed AND EStopOK AND NOT PlantShutdownRequest);", ";", "UP"),
    ("停過的泵自己恢復運轉", "FB_PlantMaster", "AND CoolingWaterPumpSetRunEnable AND NOT SteamValveClosed", "AND NOT SteamValveClosed", "UP"),
    ("風扇啟停寫反", "FB_CoolingTower", "tempC > COOLING_FAN_START_TEMP THEN", "tempC < COOLING_FAN_STOP_TEMP THEN", "UP"),
    ("設定值寫錯(85 → 95 %)", "FB_Separator", "SEP_LEVEL_HIGH_HIGH : REAL := 85.0;", "SEP_LEVEL_HIGH_HIGH : REAL := 95.0;", "SIUP"),
    ("補水逾時寫成 10 秒", "FB_CoolingTower", "MAKEUP_TIMEOUT : TIME := T#10m;", "MAKEUP_TIMEOUT : TIME := T#10s;", "SUP"),
    ("復歸後自動啟動(啟動鈕用準位)", "FB_PlantMaster", "IF startEdge.Q AND StopPB THEN", "IF StartPB AND StopPB THEN", "UP"),
    ("主汽閥沒有逾時保護", "FB_PlantMaster", "    ELSIF tValve.Q THEN\n      valveFault := TRUE;\n      State := E_Plant#LOCKOUT;\n", "", "UP"),
]


def caught_by(fb, old, new):
    """寫錯的版本被哪些方法抓到。"""
    assert SRC.count(old) == 1, old
    bad, unit_src = SRC.replace(old, new), read(FILES[fb] + ".st").replace(old, new)
    hit = ""
    if any(i.severity == "error" for u in SPEC["units"] for i in check_program(SPEC, bad, unit=u["name"])):
        hit += "S"
    sc = json.loads(read("geothermal.scenario.json"))
    blind = dict(sc, invariants=[], steps=[{k: v for k, v in s.items() if k != "expect"} | {"expect": {}} for s in sc["steps"]])     # 只留規格的互鎖
    if failures(run_scenario_full(bad, merge_plant_invariants(blind, SPEC, bad)[0], profile=PROFILE)["steps"]):
        hit += "I"
    if failures(unit_test(unit_src, fb, read(FILES[fb] + ".unit.json"), profile=PROFILE)["steps"]):
        hit += "U"
    if failures(run_scenario_full(bad, sc, profile=PROFILE)["steps"]):
        hit += "P"
    return hit


class Mutants(unittest.TestCase):
    def test_each_wrong_version_is_caught(self):
        for name, fb, old, new, want in MUTANTS:
            with self.subTest(name):
                self.assertEqual(caught_by(fb, old, new), want)

    def test_reference_is_clean(self):
        self.assertEqual(caught_by("FB_Separator", "levelBad := SeparatorLevel < RAW_BROKEN", "levelBad := SeparatorLevel < RAW_BROKEN"), "")

    def test_readme_table_matches(self):
        """README 的對照表 = 這裡的實測結果。"""
        rows = dict(re.findall(r"^\| ([^|]+?) \| ([✔— |]+?) \|$", read("README.md"), re.M))
        for name, _, _, _, want in MUTANTS:
            with self.subTest(name):
                self.assertEqual([c.strip() for c in rows[name].split("|")], ["✔" if k in want else "—" for k in "SIUP"])


class Fixes(unittest.TestCase):
    def test_unit_coverage_counts_only_the_tested_fb(self):
        res = unit_test(SRC, "FB_CoolingWaterPumpSet", read("fb_pump_set.unit.json"))["coverage"]
        self.assertEqual((res["covered"], res["total"]), (4, 4))                # 原本連 FB_PlantMaster 的 6 個狀態也算進分母
        self.assertEqual({c["pou"] for c in res["cases"]}, {"FB_CoolingWaterPumpSet"})
        self.assertEqual(only({"cases": [], "total": 0, "covered": 0, "percent": None}, "X")["percent"], None)

    def test_late_signals_are_not_checked_plant_wide(self):
        inv, skipped = plant_interlocks(SPEC)
        names = {x["name"] for x in inv}
        self.assertNotIn("PlantMaster:AlarmLampOnAnyAlarm", names)
        self.assertIn("PlantMaster:NoSteamOnSeparatorTrip", names)              # Separator 先呼叫 → 同一個週期,可以檢查
        self.assertEqual(len(skipped), 1)
        self.assertIn("CoolingTowerAlarm、CoolingWaterPumpAlarm", skipped[0])
        ws = workspace_from_spec(SPEC, "GeoAux")
        self.assertTrue(any("晚一個掃描週期" in w for w in ws["warnings"]))
        self.assertNotIn("PlantMaster:AlarmLampOnAnyAlarm", {x["name"] for x in ws["pous"][-1]["scenario"]["invariants"]})

    def test_plant_invariants_need_the_same_names(self):
        """主程式用別的名稱接線 → 略過並說明,不會讓情境因為找不到變數而無法執行。"""
        src = SRC.replace("SeparatorTrip : BOOL; (* 單元間訊號", "sepTrip : BOOL; (* 單元間訊號").replace("SeparatorTrip => SeparatorTrip", "SeparatorTrip => sepTrip") \
            .replace("SeparatorTrip := SeparatorTrip,", "SeparatorTrip := sepTrip,")
        sc, notes = merge_plant_invariants(read("geothermal.scenario.json"), SPEC, src)
        self.assertTrue(any("separatortrip 不是主程式的變數" in t for t in notes), notes)
        self.assertEqual(failures(run_scenario_full(src, sc, profile=PROFILE)["steps"]), [])

    def test_remarks_in_answers(self):
        """括號裡的補充說明:數字與答案一致才忽略,不一致仍視為有歧義。"""
        ok = {"60 %,回差 20(降到 40 % 關排水閥)": {"value": 60, "hysteresis": 20}, "8 bar,回差 0.5(7.5 bar 以下才可以復歸)": {"value": 8, "hysteresis": 0.5}}
        for t, want in ok.items():
            with self.subTest(t):
                got, notes = parse_setpoint(t, "%" if "%" in t else "bar", True)
                self.assertEqual({k: got.get(k) for k in want}, want)
                self.assertEqual(notes, [])
        for t in ("80 %(或 85 %)", "0.8 (即 80%)", "80 %(待確認)", "80(80~85)"):
            with self.subTest(t):
                self.assertNotIn("value", parse_setpoint(t, "%")[0])
        self.assertEqual(parse_setpoint("85 %(現場改成 90 %)", "%")[0]["value"], 90)
        self.assertEqual(parse_seconds("5 秒(運轉中連續 5 秒沒有壓力也算失敗)"), ({"seconds": 5}, []))
        self.assertEqual(parse_seconds("30 秒(原本 60 秒)")[0], {})


class RawVersusEngineering(unittest.TestCase):
    FAN = read("fb_cooling_tower.st")
    COND = "tempBad OR tempC > COOLING_FAN_START_TEMP"

    def hits(self, src, unit="CoolingTower"):
        return [i for i in check_program(SPEC, src, unit=unit, pou="FB_" + unit) if "原始值" in i.msg]

    def test_scales_come_from_the_rack(self):
        self.assertEqual(analog_scales(SPEC), {"%IW112": (0, 27648, 0, 100, "%"), "%IW114": (0, 27648, 0, 10, "bar"), "%IW116": (0, 27648, 0, 100, "°C")})
        self.assertEqual(analog_scales(load_spec(os.path.join(ROOT, "examples", "spec", "water_tank.spec.json"))), {})        # 沒有機架量程 → 不檢查

    def test_direct_comparison_is_an_error(self):
        for cond in ("ReturnWaterTemperature > COOLING_FAN_START_TEMP", "INT_TO_REAL(ReturnWaterTemperature) >= COOLING_FAN_START_TEMP",
                     "COOLING_FAN_START_TEMP < ReturnWaterTemperature", "ReturnWaterTemperature > COOLING_FAN_START_TEMP - 1.0"):
            with self.subTest(cond):
                h = self.hits(self.FAN.replace(self.COND, "tempBad OR " + cond))
                self.assertEqual([i.severity for i in h], ["error"])
                self.assertIn("INT_TO_REAL(ReturnWaterTemperature) * 100.0 / 27648.0", h[0].msg)        # 附換算式,LLM 可直接照改
                self.assertGreater(h[0].line, 0)

    def test_copied_raw_value_is_followed(self):
        src = self.FAN.replace("tempC := INT_TO_REAL(ReturnWaterTemperature) * 100.0 / RAW_FULL;", "tempC := INT_TO_REAL(ReturnWaterTemperature);")
        self.assertEqual(len(self.hits(src)), 2)                                      # 啟動與停止溫度各一個

    def test_converted_values_are_fine(self):
        self.assertEqual(self.hits(self.FAN), [])
        for cond in ("INT_TO_REAL(ReturnWaterTemperature) * 100.0 / 27648.0 > COOLING_FAN_START_TEMP", "INT_TO_REAL(ReturnWaterTemperature) > COOLING_FAN_START_TEMP * 276.48",
                     "ReturnWaterTemperature > 8847"):
            with self.subTest(cond):
                self.assertEqual(self.hits(self.FAN.replace(self.COND, "tempBad OR " + cond)), [])

    def test_prompt_states_the_conversion(self):
        p = prompt_section(SPEC, "Separator")
        self.assertIn("- SeparatorPressure: raw 0..27648 = 0..10 bar → INT_TO_REAL(SeparatorPressure) * 10.0 / 27648.0", p)
        self.assertNotIn("Analog inputs are RAW", prompt_section(SPEC, "PlantMaster"))


class EvalTool(unittest.TestCase):
    """評測工具本身(不呼叫 LLM):參考解以同一套驗收通過;條件 A 的文字帶有規格的全部資訊。"""

    @classmethod
    def setUpClass(cls):
        sp = importlib.util.spec_from_file_location("spec_eval", os.path.join(ROOT, "tools", "spec_eval.py"))
        cls.tool = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(cls.tool)

    def test_references_pass_acceptance(self):
        ref = {"water_tank": "examples/spec/water_tank.st", "fwd_rev": "plc_st/benchmark_tasks/02_fwd_rev_interlock/reference.st",
               "star_delta": "plc_st/benchmark_tasks/03_star_delta/reference.st", **{k[3:]: f"examples/geothermal/{v}.st" for k, v in FILES.items()}}
        for c in self.tool.cases():
            with self.subTest(c["id"]), open(os.path.join(ROOT, ref[c["id"]]), encoding="utf-8") as f:
                r = self.tool.accept(c, f.read())
                self.assertTrue(r["ok"], r)

    def test_condition_a_has_the_same_facts(self):
        for c in self.tool.cases():
            text = c["req"] + self.tool.facts(c["unit"], c["spec"])
            for row in c["unit"]["setpoints"] + c["unit"]["timeouts"]:
                self.assertIn(row["name"], text)
            for row in c["unit"]["interlocks"]:
                self.assertIn(row["expr"], text)

    def test_fisher(self):
        self.assertAlmostEqual(self.tool.fisher(3, 18, 12, 9), 0.00884, places=5)
        self.assertEqual(self.tool.fisher(5, 5, 5, 5), 1.0)


if __name__ == "__main__":
    unittest.main()
