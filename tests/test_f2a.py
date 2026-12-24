"""F2a:v1.0 回歸前逐條核對 PR #116–#120 審查意見,核實成立者的修正(每一項先重現再修)。"""
import copy
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from plc_st.rack import build
from plc_st.scenario import failures, run_scenario_full
from plc_st.spec import address_conflicts, load_spec, spec_check
from plc_st.spec_answers import _numbers, parse_setpoint
from plc_st.spec_assets import add_invariants, merge_invariants, qualify_locals, uut_name
from plc_st.spec_draft import _states, auto_questions, ensure_ids, plan_rack, refine, sanitize
from plc_st.spec_edit import merge_plant_invariants, workspace_from_spec
from plc_st.lexer import STError
from plc_st.web import _generate, _ws_merge, _ws_verify, State
from plc_st.workspace import merge, unit_test

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "examples", "geothermal")


def read(name):
    with open(os.path.join(GEO, name), encoding="utf-8") as f:
        return f.read()


def din(name, **kw):
    return dict({"name": name, "type": "BOOL", "direction": "IN", "kind": "DI", "contact": "NC", "active": "正常", "fail_state": "FALSE", "safety": "backup"}, **kw)


def dout(name, **kw):
    return dict({"name": name, "type": "BOOL", "direction": "OUT", "kind": "DQ"}, **kw)


def spec(*units):
    return load_spec({"spec_version": 1, "units": [dict({"name": f"U{k}"}, **u) for k, u in enumerate(units, 1)]})


class FakeLLM:
    name = model = "fake"

    def __init__(self, reply):
        self.reply, self.seen = reply, ""

    def complete(self, system, user):
        self.seen = user
        return json.dumps(self.reply, ensure_ascii=False)


class PlantMasterRestart(unittest.TestCase):
    """#120:急停解除、主汽閥還沒關到位時,泵與風扇不可自己恢復。"""
    BASE = {"StopPB": True, "EStopOK": True, "HighPressureRelayOK": True, "SteamValveClosed": True, "PumpsPressurized": True}
    RUN = [{"set": BASE, "ms": 200}, {"set": {"StartPB": True}, "ms": 300},
           {"set": {"StartPB": False, "SteamValveClosed": False, "SteamValveOpened": True}, "ms": 300, "expect": {"RunLamp": True}}]
    OFF = {"CoolingWaterPumpSetRunEnable": False, "CoolingTowerRunEnable": False, "MainSteamValveCmd": False}

    def run_steps(self, *steps):
        return failures(unit_test(read("fb_plant_master.st"), "FB_PlantMaster", {"scan_ms": 100, "steps": self.RUN + list(steps)})["steps"])

    def test_estop_released_before_valve_closed(self):
        self.assertEqual(self.run_steps(
            {"set": {"EStopOK": False}, "ms": 100, "expect": self.OFF},
            {"set": {"EStopOK": True, "SteamValveOpened": False}, "ms": 100, "expect": self.OFF},      # 解除的那一個週期
            {"set": {"AlarmResetPB": True, "StartPB": True}, "ms": 1000, "expect": self.OFF},          # 閥沒關到位:復歸、啟動都無效
            {"set": {"SteamValveClosed": True, "AlarmResetPB": False}, "ms": 500, "expect": self.OFF},
            {"set": {"AlarmResetPB": True}, "ms": 300, "expect": dict(self.OFF, AlarmLamp=False)},     # 復歸後啟動鈕仍按著也不啟動
            {"set": {"AlarmResetPB": False, "StartPB": False}, "ms": 200},
            {"set": {"StartPB": True}, "ms": 200, "expect": {"CoolingWaterPumpSetRunEnable": True}}), [])

    def test_shutdown_request_cleared_before_valve_closed(self):
        self.assertEqual(self.run_steps(
            {"set": {"PlantShutdownRequest": True}, "ms": 100, "expect": self.OFF},
            {"set": {"PlantShutdownRequest": False, "SteamValveOpened": False}, "ms": 500, "expect": self.OFF}), [])

    def test_other_trips_still_run_pumps_until_valve_closed(self):
        self.assertEqual(self.run_steps(
            {"set": {"SeparatorTrip": True}, "ms": 300, "expect": {"MainSteamValveCmd": False, "CoolingWaterPumpSetRunEnable": True}},
            {"set": {"SteamValveOpened": False, "SteamValveClosed": True}, "ms": 100, "expect": self.OFF}), [])


class Invariants(unittest.TestCase):
    def test_changed_expression_with_same_name_is_checked(self):
        """#116:情境裡是規格修改前的舊條件 → 目前規格的條件仍要檢查。"""
        old = {"scan_ms": 100, "steps": [{"set": {}, "ms": 100}], "invariants": [{"name": "il", "expr": "estop_ok OR NOT pump"}]}
        s = spec({"io": [din("estop_ok"), dout("pump")], "interlocks": [{"name": "il", "expr": "NOT pump", "source": "user"}]})
        sc = merge_invariants(old, s)
        self.assertEqual([x["expr"] for x in sc["invariants"]], ["estop_ok OR NOT pump", "NOT pump"])
        code = "PROGRAM p\nVAR estop_ok : BOOL := TRUE; pump : BOOL; END_VAR\npump := estop_ok;\nEND_PROGRAM\n"
        self.assertTrue(failures(run_scenario_full(code, sc)["steps"]))

    def test_same_expression_not_duplicated(self):
        sc = add_invariants({"steps": [], "invariants": [{"name": "a", "expr": "x  OR NOT(y)"}, "z"]},
                            [{"name": "規格:b", "expr": "X or not (y)"}, {"name": "規格:c", "expr": "z"}, {"name": "a", "expr": "x"}, {"name": "d", "expr": "x"}])
        self.assertEqual([x if isinstance(x, str) else x["name"] for x in sc["invariants"]], ["a", "z", "a(目前規格)"])

    def test_unit_name_with_colon(self):
        """#120:單元名稱含冒號(以 pou 指定 POU 名稱)時不可遺失互鎖。"""
        a = load_spec(read("03_final.spec.json"))
        b = copy.deepcopy(a)
        for u in b["units"]:
            if u["name"] == "PlantMaster":
                u.update(name="Plant:Master", pou="FB_PlantMaster")
        got = [merge_plant_invariants({"steps": []}, x, read("geothermal.st"))[0]["invariants"] for x in (a, b)]
        self.assertEqual([x["expr"] for x in got[0]], [x["expr"] for x in got[1]])
        self.assertTrue(any(x["name"] == "規格:Plant:Master:EStopStopsEverything" for x in got[1]))


class LocalReferences(unittest.TestCase):
    """#119:互鎖引用 FB 內部點位(方向 VAR)。"""
    SPEC = {"name": "Pumping", "io": [din("go", contact="NO", safety="none"), dout("pump"), {"name": "ready", "type": "BOOL", "direction": "VAR"}],
            "interlocks": [{"name": "permit", "expr": "ready OR NOT pump", "source": "user"}]}
    FB = "FUNCTION_BLOCK FB_Pumping\nVAR_INPUT go : BOOL; END_VAR\nVAR_OUTPUT pump : BOOL; END_VAR\nVAR ready : BOOL; END_VAR\nready := go;\npump := {};\nEND_FUNCTION_BLOCK\n"

    def check(self, body):
        ws = workspace_from_spec(spec(self.SPEC))
        fb, main = ws["pous"]
        src = merge([("fb", self.FB.format(body)), ("main", main["code"])])
        step = [{"set": {"go": False}, "ms": 200}, {"set": {"go": True}, "ms": 200}]
        return (failures(unit_test(src, "FB_Pumping", dict(fb["scenario"], steps=step))["steps"]),
                failures(run_scenario_full(src, dict(main["scenario"], steps=step))["steps"]),
                failures(run_scenario_full(src, merge_plant_invariants({"scan_ms": 100, "steps": step}, spec(self.SPEC), src)[0])["steps"]))

    def test_generated_workspace_is_verifiable(self):
        self.assertEqual(self.check("ready"), ([], [], []))

    def test_violation_is_still_caught(self):
        self.assertTrue(all(self.check("NOT ready")))

    def test_rewrite(self):
        s = spec(dict(self.SPEC, io=self.SPEC["io"] + [din("uut")]))["units"][0]
        self.assertEqual(uut_name(s), "uut1")
        self.assertEqual(qualify_locals(s, "Ready AND x.ready OR NOT pump", "uut"), "uut.Ready AND x.ready OR NOT pump")

    def test_unit_that_is_the_program_itself(self):
        u = dict(self.SPEC, pou="Solo")
        code = "PROGRAM Solo\nVAR_INPUT go : BOOL; END_VAR\nVAR_OUTPUT pump : BOOL; END_VAR\nVAR ready : BOOL; END_VAR\nready := go; pump := ready;\nEND_PROGRAM\n"
        inv = merge_plant_invariants({"steps": []}, spec(u), code)[0]["invariants"]
        self.assertEqual([x["expr"] for x in inv], ["ready OR NOT pump"])


class SharedAddresses(unittest.TestCase):
    """#119:兩個單元的同名輸入寫了不同位址,原本悄悄只接第一個。"""
    def two(self, a, b, **kw):
        return spec({"io": [din("estop_ok", address=a), dout("m1")]}, {"io": [din("estop_ok", address=b), dout("m2", **kw)]})

    def test_conflict_rejected(self):
        s = self.two("%I0.7", "%I1.0")
        errs = [i["msg"] for i in spec_check(s)["issues"] if i["severity"] == "error"]
        self.assertEqual(len(errs), 1)
        self.assertIn("U1 %I0.7、U2 %I1.0", errs[0])
        with self.assertRaisesRegex(STError, "estop_ok 在各單元的位址不一致"):
            workspace_from_spec(s)

    def test_same_or_missing_address_ok(self):
        for a, b in (("%I0.7", "%I0.7"), ("%I0.7", "%IX0.7"), ("%I0.7", ""), ("", "")):
            with self.subTest(a=a, b=b):
                self.assertEqual(address_conflicts(self.two(a, b)), [])
                workspace_from_spec(self.two(a, b))

    def test_all_example_specs_clean(self):
        for d, _, fs in os.walk(os.path.join(ROOT, "examples")):
            for f in fs:
                if f.endswith(".spec.json"):
                    with self.subTest(f):
                        self.assertEqual(address_conflicts(load_spec(os.path.join(d, f))), [])


class SourceGuard(unittest.TestCase):
    def test_model_numbers_are_not_evidence(self):
        """#119:「CPU 1214C」不可當成 1214 mm 的來源。"""
        for t in ("使用 CPU 1214C 控制泵浦", "S7-1200 控制", "SM 1231 AI4", "依 IEC 61131-3", "1756-L83E 控制器", "ISO 13849-1", "ET 200SP", "型號:5069", "VLT-5000 變頻器", "2in1", "ISA-18.2 警報", "gpt-5.4-mini", "claude-haiku-5-5", "依 SOP-PLC-01 與 SOP-CV-02"):
            with self.subTest(t):
                self.assertEqual(_numbers(t), [])

    def test_real_values_still_found(self):
        for t, want in (("延遲 10s", [10]), ("32C 以上", [32]), ("1500rpm", [1500]), ("4-20mA", [4, 20]), ("0 V-10 V", [0, 10]), ("0V-10V", [0, 10]), ("低於 -5 °C", [-5]),
                        ("300mmH2O", [300]), ("30mins", [30]), ("3HP 馬達", [3]), ("低於20%停止", [20]), ("1,500 L/min", [1500]), ("CPU 1214C,低液位 300 mm", [300]), ("50 m3", [50]), ("1200 °C", [1200]), ("0 V-10.5 V", [0, 10.5]),
                        ("標準 80 mm", [80]), ("CP 3 bar", [3]), ("PS 500 kPa", [500]), ("50Kg", [50]), ("20BAR", [20]), ("380VAC", [380]), ("5kg/cm2", [5])):
            with self.subTest(t):
                self.assertEqual([n[0] for n in _numbers(t)], want)

    def sane(self, req, **unit):
        s, rv = sanitize({"units": [dict({"name": "U"}, **unit)]}, req)
        return s["units"][0], rv

    def test_sanitize_reverts_model_number(self):
        req = "使用 CPU 1214C 控制泵浦,最低液位由業主確認。"
        u, rv = self.sane(req, setpoints=[{"name": "LEVEL_LOW", "value": 1214, "unit": "mm", "quote": "CPU 1214C"}])
        self.assertEqual((u["setpoints"][0]["value"], u["setpoints"][0]["source"], len(rv)), ("TBD", "tbd", 1))

    def test_model_number_in_text_is_kept(self):
        u, rv = self.sane("使用 CPU 1214C 與 SM 1231 控制泵浦。", description="CPU 1214C 加 SM 1231 讀取液位,延遲 7 秒")
        self.assertEqual(u["description"], "CPU 1214C 加 SM 1231 讀取液位,延遲 TBD 秒")

    def test_wire_break_value_must_match_quote(self):
        """#117:引文寫斷線讀到 FALSE、LLM 填 TRUE → 改回 TBD。"""
        for quote, value, ok in (("wire-break reads FALSE", "TRUE", False), ("wire-break reads FALSE", "FALSE", True), ("斷線時讀到 FALSE", "FALSE", True), ("斷線時,讀到 FALSE", "FALSE", True),
                                 ("斷線時讀到 FALSE", "TRUE", False), ("斷線時設備要停機", "FALSE", False), ("斷線可能是 TRUE 或 FALSE", "FALSE", False)):
            with self.subTest(quote=quote, value=value):
                self.assertEqual(_states("fail_state", value, quote), ok)
        u, rv = self.sane("急停為 NC 接點,斷線時讀到 FALSE。", io=[{"name": "estop_ok", "type": "BOOL", "direction": "IN", "contact": "NC", "fail_state": "TRUE", "quote": "急停為 NC 接點,斷線時讀到 FALSE"}])
        self.assertEqual((u["io"][0]["contact"], u["io"][0].get("fail_state")), ("NC", None))
        self.assertIn("fail_state=TRUE", rv[0]["llm_value"])

    def test_answer_with_model_number(self):
        self.assertEqual(parse_setpoint("300 mm(液位計接 SM 1231)", "mm")[0], {"value": 300})


class Interlocks(unittest.TestCase):
    """#117:「確認」只對人當時看到的條件有效。"""
    IO = [din("estop_ok"), dout("pump")]

    def base(self, expr="estop_ok OR NOT pump"):
        s = spec({"io": copy.deepcopy(self.IO), "interlocks": [{"name": "il", "expr": expr, "source": "tbd"}]})
        ensure_ids(s)
        auto_questions(s)
        return s

    def llm(self, expr):
        return FakeLLM({"units": [{"name": "U1", "io": self.IO, "interlocks": [{"name": "il", "expr": expr}]}]})

    def il(self, s):
        q = next(q for q in s["units"][0]["open_questions"] if q["target"]["kind"] == "interlock")
        return s["units"][0]["interlocks"][0], q

    def test_confirm_does_not_apply_to_llm_rewrite(self):
        s = self.base()
        llm = self.llm("estop_ok AND pump")
        new, _, done = refine(s, {self.il(s)[1]["id"]: "確認"}, llm)
        it, _ = self.il(new)
        self.assertEqual((it["expr"], it["source"]), ("estop_ok OR NOT pump", "user"))
        self.assertTrue(any("未採用" in k and "estop_ok AND pump" in k for k in new["draft"]["kept"]))
        self.assertIn('"source": "user"', llm.seen)                                 # LLM 看到的是已寫回回答的規格

    def test_rewrite_updates_question_and_drops_old_answer(self):
        s = self.base()
        qid = self.il(s)[1]["id"]
        s, _, _ = refine(s, {qid: "條件太寬,請重新整理"})                           # 不是確認也不是條件式
        new, _, _ = refine(s, {}, self.llm("NOT (pump AND NOT estop_ok)"))
        it, q = self.il(new)
        self.assertEqual((it["expr"], it["source"]), ("NOT (pump AND NOT estop_ok)", "tbd"))
        self.assertIn("NOT (pump AND NOT estop_ok)", q["question"])
        self.assertNotIn("answer", q)

    def test_old_confirm_is_not_reapplied(self):
        """條件還是 TBD 時回答「確認」→ 之後 LLM 補上條件,不可自動變成已確認。"""
        s = self.base("TBD")
        qid = self.il(s)[1]["id"]
        s, _, _ = refine(s, {qid: "確認"}, self.llm("estop_ok AND pump"))
        self.assertEqual(self.il(s)[0]["source"], "tbd")
        s, _, _ = refine(s, {})
        self.assertEqual(self.il(s)[0]["source"], "tbd")

    def test_llm_fill_clears_not_applied(self):
        s = spec({"io": self.IO, "setpoints": [{"name": "LIMIT", "value": "TBD", "unit": "mm", "source": "tbd"}]})
        ensure_ids(s)
        auto_questions(s)
        qid = next(q["id"] for q in s["units"][0]["open_questions"] if q["target"]["kind"] == "setpoint")
        ans = "高報 900 mm,低報 300 mm,這裡用低報"
        new, _, _ = refine(s, {qid: ans}, FakeLLM({"units": [{"name": "U1", "io": self.IO, "setpoints": [{"name": "LIMIT", "value": 300, "unit": "mm", "quote": "低報 300 mm"}]}]}))
        self.assertEqual((new["units"][0]["setpoints"][0]["value"], new["draft"]["not_applied"]), (300, []))


class PolarityQuestions(unittest.TestCase):
    """#117:只寫了接點型式的輸入也要問剩下的欄位。"""
    def test_partial_polarity_is_asked(self):
        s = spec({"io": [{"name": "estop_ok", "type": "BOOL", "direction": "IN", "kind": "DI", "contact": "NC"}, dout("pump")]})
        ensure_ids(s)
        auto_questions(s)
        q, = s["units"][0]["open_questions"]
        for t in ("estop_ok", "NC", "TRUE 代表什麼", "斷線", "安全等級"):
            self.assertIn(t, q["question"])
        new, _, _ = refine(s, {q["id"]: "TRUE=未按下,斷線 FALSE,hardwired"})
        r = new["units"][0]["io"][0]
        self.assertEqual((r["contact"], r["active"], r["fail_state"], r["safety"]), ("NC", "未按下", "FALSE", "hardwired"))
        self.assertEqual([i for i in spec_check(new)["issues"] if i["severity"] == "todo"], [])

    def test_complete_input_is_not_asked(self):
        s = spec({"io": [din("estop_ok"), dout("pump")]})
        auto_questions(s)
        self.assertEqual(s["units"][0]["open_questions"], [])


class RackReplan(unittest.TestCase):
    """#117:增加點位後重新規劃,不可讓既有位址指到不存在的通道。"""
    def channels(self, s):
        return {c["address"] for c in build(s["plan"]["rack"]).channels}

    def addresses(self, s):
        return {r["name"]: r.get("address") for u in s["units"] for r in u["io"]}

    def test_new_module_goes_behind_used_ones(self):
        s = spec({"io": [{"name": "temp", "type": "INT", "direction": "IN", "kind": "AI"}, dout("fan")]})
        plan_rack(s)
        s["plan"]["rack"]["slots"]["2"]["analog"]["AI.0"] = {"range": "4-20mA", "scale": [0, 100], "unit": "°C"}
        old = self.addresses(s)
        s["units"][0]["io"] += [din(f"d{k}") for k in range(15)]
        plan_rack(s)
        self.assertEqual([v["model"] for _, v in sorted(s["plan"]["rack"]["slots"].items())], ["SM 1231 AI4", "SM 1221 DI16"])
        self.assertEqual(s["plan"]["rack"]["slots"]["2"]["analog"]["AI.0"]["scale"], [0, 100])      # 已設定的量程保留
        now = self.addresses(s)
        self.assertEqual({k: now[k] for k in old}, old)
        self.assertLessEqual(set(now.values()), self.channels(s))
        self.assertEqual((len(set(now.values())), s["plan"]["rack_notes"]), (len(now), []))

    def test_unused_modules_are_replanned(self):
        s = spec({"io": [{"name": "temp", "type": "INT", "direction": "IN", "kind": "AI"}, dout("fan")]})
        plan_rack(s)
        for r in s["units"][0]["io"]:
            r.pop("address")
        s["units"][0]["io"] += [din(f"d{k}") for k in range(15)]
        plan_rack(s)
        self.assertEqual([v["model"] for _, v in sorted(s["plan"]["rack"]["slots"].items())], ["SM 1221 DI16", "SM 1231 AI4"])

    def test_address_off_the_rack_is_reported(self):
        s = spec({"io": [din("far", address="%I30.0"), dout("fan")]})
        plan_rack(s)
        self.assertEqual(self.addresses(s)["far"], "%I30.0")
        self.assertTrue(any("%I30.0" in n and "不在建議機架" in n for n in s["plan"]["rack_notes"]))

    def test_growth_stays_consistent(self):
        s = spec({"io": [dout("q0")]})
        for n in range(1, 60):
            kind = n % 4
            s["units"][0]["io"].append(din(f"i{n}") if kind < 2 else dout(f"q{n}") if kind == 2 else {"name": f"a{n}", "type": "INT", "direction": "IN" if n % 8 == 3 else "OUT", "kind": "AI" if n % 8 == 3 else "AQ"})
            before = self.addresses(s)
            plan_rack(s)
            now = self.addresses(s)
            self.assertEqual({k: v for k, v in now.items() if before[k]}, {k: v for k, v in before.items() if v})
            used = [v for v in now.values() if v]
            self.assertLessEqual(set(used), self.channels(s), n)
            self.assertEqual(len(used), len(set(used)))


class WebApi(unittest.TestCase):
    def test_issue_lines_match_code_with_header(self):
        """#118:附檔頭後,問題的行號要指到回傳程式碼的同一行。"""
        with open(os.path.join(ROOT, "examples", "spec", "water_tank.spec.json"), encoding="utf-8") as f:
            s = json.load(f)
        out = _generate({"provider": "mock", "spec": s, "max_rounds": 0}, State())
        lines, named = out["code"].split("\n"), 0
        self.assertTrue(out["code"].startswith("(* ASSUMPTIONS"))
        for i in out["issues"]:
            m = re.search(r"undeclared variable '?(\w+)|(\w+) (?:is not declared|未宣告)", i["msg"])
            if m and i["line"]:
                named += 1
                self.assertIn((m.group(1) or m.group(2)).lower(), lines[i["line"] - 1].lower())
        self.assertGreater(named, 0, out["issues"])

    def test_stale_unit_mapping_is_rejected(self):
        """#119:POU 指定的規格單元已改名 → 報錯,不可悄悄略過規格檢查。"""
        s = json.loads(read("03_final.spec.json"))
        code = read("fb_separator.st")
        body = {"kind": "fb", "name": "FB_Separator", "code": code, "spec": s, "unit": "OldName"}
        with self.assertRaisesRegex(STError, "找不到單元 OldName"):
            _ws_verify(body)
        with self.assertRaisesRegex(STError, "(?i)找不到單元 OldName"):
            _ws_merge({"pous": [{"name": "FB_Separator", "code": code, "unit": "OldName"}], "spec": s})
        self.assertEqual([i for i in _ws_verify(dict(body, unit="Separator"))["issues"] if i["severity"] == "error"], [])


if __name__ == "__main__":
    unittest.main()
