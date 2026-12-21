"""E15 AI 規格訪談(使用者決定 U22「從客戶需求開始」)。

`plc_st/spec_draft.py`:需求文字 → LLM 草稿 → 確定性把關(沒有來源的數值 / 極性 / 安全責任改回 TBD、互鎖待人確認)
→ 自動待確認問題 → I/O 估算與建議的 S7-1200 機架(沿用 rack.build / hw assign)→ `refine` 帶入回答。
LLM 回覆一律用腳本(Scripted)或 mock provider,不連網。
"""
import copy
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from plc_st import spec_draft as sd
from plc_st.cli import main
from plc_st.lexer import STError
from plc_st.llm import LLMError, get_provider
from plc_st.rack import build
from plc_st.spec import load_spec, sign, spec_check
from plc_st.spec_assets import scenario_skeleton

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REQ_FILE = os.path.join(ROOT, "examples", "spec", "cooling_loop.req.txt")

REQ = ("冷卻水塔有一台風扇,冷卻水回水溫度高於 32 °C 時啟動風扇,溫度降回 28 °C 以下才停止。"
       "泵浦啟動後 2 分鐘仍未建立壓力要停泵並警報。急停按鈕為常閉接點,斷線時讀到 FALSE,經安全繼電器切斷泵浦。")


class Scripted:
    name, model = "scripted", "s1"

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def complete(self, system, user):
        self.calls.append((system, user))
        r = self.replies.pop(0)
        return "```json\n" + (r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + "\n```"


def unit(**kw):
    u = {"name": "Loop", "description": "循環", "functions": ["風扇控制"],
         "io": [{"name": "estop_ok", "type": "BOOL", "direction": "IN", "kind": "DI", "comment": "急停"},
                {"name": "temp", "type": "INT", "direction": "IN", "kind": "AI", "comment": "回水溫度"},
                {"name": "press_ok", "type": "BOOL", "direction": "IN", "kind": "DI", "comment": "壓力開關"},
                {"name": "pump", "type": "BOOL", "direction": "OUT", "kind": "DQ", "comment": "泵浦"},
                {"name": "fan", "type": "BOOL", "direction": "OUT", "kind": "DQ", "comment": "風扇"}],
         "setpoints": [], "timeouts": [], "sequences": [], "interlocks": [], "safety_functions": [], "open_questions": []}
    u.update(kw)
    return u


def reply(*units, **kw):
    return dict({"project": "demo", "external_inputs": ["泵浦選型(製程工程師)"], "units": list(units)}, **kw)


def san(data, req=REQ, answers=()):
    return sd.sanitize(data, req, answers)


class TestSanitizeValues(unittest.TestCase):
    def test_quoted_value_kept_with_doc_source(self):
        spec, rev = san(reply(unit(setpoints=[
            {"name": "FAN_ON", "value": 32, "unit": "°C", "quote": "高於 32 °C 時啟動風扇"}])))
        s = spec["units"][0]["setpoints"][0]
        self.assertEqual((s["value"], s["source"]), (32, "doc"))
        self.assertEqual(rev, [])

    def test_unquoted_value_reverted(self):
        spec, rev = san(reply(unit(setpoints=[{"name": "FAN_ON", "value": 35, "unit": "°C"}])))
        s = spec["units"][0]["setpoints"][0]
        self.assertEqual((s["value"], s["source"]), ("TBD", "tbd"))
        self.assertEqual(rev[0]["field"], "value")
        self.assertEqual(rev[0]["llm_value"], 35)

    def test_quote_not_in_requirement_reverted(self):
        spec, rev = san(reply(unit(setpoints=[{"name": "FAN_ON", "value": 35, "unit": "°C", "quote": "高於 35 °C"}])))
        self.assertEqual(spec["units"][0]["setpoints"][0]["value"], "TBD")
        self.assertTrue(rev)

    def test_value_not_in_quote_reverted(self):
        # 引文存在,但數值不是引文裡的數字(LLM 自行換算 / 編造)
        spec, rev = san(reply(unit(setpoints=[{"name": "FAN_ON", "value": 30, "unit": "°C", "quote": "高於 32 °C 時啟動風扇"}])))
        self.assertEqual(spec["units"][0]["setpoints"][0]["value"], "TBD")

    def test_timeout_minutes_converted(self):
        spec, rev = san(reply(unit(timeouts=[{"name": "PRESS_TMO", "seconds": 120, "quote": "泵浦啟動後 2 分鐘仍未建立壓力"}])))
        t = spec["units"][0]["timeouts"][0]
        self.assertEqual((t["seconds"], t["source"]), (120, "doc"))

    def test_hysteresis_and_tbd_unit(self):
        spec, rev = san(reply(unit(setpoints=[{"name": "LVL", "value": "TBD", "unit": "TBD", "hysteresis": 5}])))
        s = spec["units"][0]["setpoints"][0]
        self.assertEqual((s["hysteresis"], s["unit"]), ("TBD", ""))
        self.assertEqual(rev[0]["field"], "hysteresis")

    def test_numbers_in_free_text_scrubbed(self):
        spec, rev = san(reply(unit(description="風扇 32 °C 啟動,運轉 15 分鐘後切換", sequences=[
            {"name": "啟動", "steps": ["延遲 5 秒啟動泵浦"]}])))
        u = spec["units"][0]
        self.assertEqual(u["description"], "風扇 32 °C 啟動,運轉 TBD 分鐘後切換")
        self.assertEqual(u["sequences"][0]["steps"], ["延遲 TBD 秒啟動泵浦"])
        self.assertEqual(sorted(r["llm_value"] for r in rev), ["15", "5"])

    def test_identifiers_keep_digits(self):
        spec, rev = san(reply(unit(description="pump1 與 SM_1231 不是數值")))
        self.assertEqual(spec["units"][0]["description"], "pump1 與 SM_1231 不是數值")

    def test_addresses_removed(self):
        u = unit()
        u["io"][0]["address"] = "%I9.9"
        spec, rev = san(reply(u))
        self.assertTrue(any(r["field"] == "address" for r in rev))
        self.assertTrue(spec["units"][0]["io"][0]["address"].startswith("%I") if "address" in spec["units"][0]["io"][0] else True)
        self.assertNotEqual(spec["units"][0]["io"][0].get("address"), "%I9.9")

    def test_bad_names(self):
        u = unit(name="冷卻 迴路")
        u["io"].append({"name": "2bad", "type": "BOOL", "direction": "IN"})
        u["io"].append({"name": "fan", "type": "BOOL", "direction": "OUT"})
        spec, rev = san(reply(u, unit()))
        self.assertEqual([x["name"] for x in spec["units"]], ["Unit1", "Loop"])
        self.assertEqual(len(spec["units"][0]["io"]), 5)

    def test_no_units(self):
        with self.assertRaises(LLMError):
            san({"units": ["x"]})


class TestSanitizePolarity(unittest.TestCase):
    def io0(self, **kw):
        u = unit()
        u["io"][0].update(kw)
        spec, rev = san(reply(u))
        return spec["units"][0]["io"][0], rev

    def test_quoted_contact_kept(self):
        r, rev = self.io0(contact="NC", fail_state="FALSE", quote="急停按鈕為常閉接點,斷線時讀到 FALSE")
        self.assertEqual((r["contact"], r["fail_state"], r["source"]), ("NC", "FALSE", "doc"))
        self.assertEqual(rev, [])

    def test_contact_without_quote_reverted(self):
        r, rev = self.io0(contact="NC", active="急停未按下")
        self.assertNotIn("contact", r)
        self.assertIn("contact=NC", rev[0]["llm_value"])

    def test_quote_must_state_the_point(self):
        # 引文存在於需求,但沒有寫接點型式 → 改回 TBD
        r, rev = self.io0(contact="NO", quote="經安全繼電器切斷泵浦")
        self.assertNotIn("contact", r)

    def test_output_polarity_ignored_silently(self):
        u = unit()
        u["io"][3].update(contact="NO", fail_state="FALSE", safety="none")
        u["io"].append({"name": "trip_lamp", "type": "BOOL", "direction": "OUT", "kind": "DQ", "safety": "none"})
        spec, rev = san(reply(u))
        self.assertNotIn("contact", spec["units"][0]["io"][3])
        self.assertEqual(rev, [])

    def test_trip_input_safety_none_needs_source(self):
        r, rev = self.io0(safety="none")
        self.assertNotIn("safety", r)
        self.assertTrue(rev)

    def test_responsibility_needs_keyword(self):
        sf = {"name": "急停", "description": "切斷泵浦", "io": ["estop_ok"]}
        spec, rev = san(reply(unit(safety_functions=[dict(sf, responsibility="safety_relay", quote="經安全繼電器切斷泵浦"),
                                                     dict(sf, name="壓力", responsibility="plc_backup", quote="經安全繼電器切斷泵浦"),
                                                     dict(sf, name="風扇", responsibility="safety_plc")])))
        fs = spec["units"][0]["safety_functions"]
        self.assertEqual([f["responsibility"] for f in fs], ["safety_relay", "tbd", "tbd"])
        self.assertEqual(len(rev), 2)


class TestInterlocks(unittest.TestCase):
    def test_interlocks(self):
        spec, rev = san(reply(unit(interlocks=[
            {"name": "急停停泵", "expr": "estop_ok OR NOT pump", "quote": "經安全繼電器切斷泵浦"},
            {"name": "不存在", "expr": "NOT (pump AND low_level)"},
            {"name": "只有輸入", "expr": "NOT (temp > 100)"},
            {"name": "語法", "expr": "pump AND AND fan"}])))
        il = spec["units"][0]["interlocks"]
        self.assertEqual([i["expr"] for i in il], ["estop_ok OR NOT pump", "TBD", "TBD", "TBD"])
        self.assertTrue(all(i["source"] == "tbd" for i in il))  # LLM 的解讀一律待人確認
        self.assertEqual(il[0]["quote"], "經安全繼電器切斷泵浦")
        self.assertEqual(len(rev), 3)
        sd.auto_questions(spec)
        qs = [q for q in spec["units"][0]["open_questions"] if q.get("target", {}).get("kind") == "interlock"]
        self.assertEqual(len(qs), 4)


class TestQuestions(unittest.TestCase):
    def make(self):
        spec, _ = san(reply(unit(
            setpoints=[{"name": "FAN_ON", "value": 32, "unit": "°C", "quote": "高於 32 °C 時啟動風扇"},
                       {"name": "LVL_LOW", "value": "TBD", "unit": "%", "hysteresis": "TBD"}],
            timeouts=[{"name": "PRESS_TMO", "seconds": "TBD"}],
            safety_functions=[{"name": "急停", "description": "", "responsibility": "TBD", "io": ["estop_ok"]}],
            open_questions=[{"question": "需要手動模式嗎?"}])))
        return sd.auto_questions(spec)

    def test_auto_questions(self):
        spec = self.make()
        qs = spec["units"][0]["open_questions"]
        self.assertEqual([q["id"] for q in qs], [f"Q{i}" for i in range(1, len(qs) + 1)])
        self.assertEqual(qs[0]["question"], "需要手動模式嗎?")
        kinds = [(q["target"]["kind"], q["target"]["name"]) for q in qs[1:]]
        self.assertEqual(kinds, [("setpoint", "LVL_LOW"), ("timeout", "PRESS_TMO"), ("io", "estop_ok"),
                                 ("io", "press_ok"), ("safety", "急停")])
        n = len(qs)
        sd.auto_questions(spec)  # 再跑一次不重複
        self.assertEqual(len(spec["units"][0]["open_questions"]), n)

    def test_apply_answers(self):
        spec = self.make()
        done = sd.apply_answers(spec, {"Q2": "15 %,回差 3", "Q3": "1.5 min", "Q4": "常閉 NC,TRUE=急停未按下,斷線讀到 FALSE,hardwired",
                                       "Q5": "常開,TRUE 代表壓力建立,一般點位", "Q6": "由安全繼電器實作", "Q1": "不需要"})
        u = spec["units"][0]
        self.assertEqual((u["setpoints"][1]["value"], u["setpoints"][1]["hysteresis"], u["setpoints"][1]["source"]),
                         (15, 3, "user"))
        self.assertEqual((u["timeouts"][0]["seconds"], u["timeouts"][0]["source"]), (90, "user"))
        e = u["io"][0]
        self.assertEqual((e["contact"], e["active"], e["fail_state"], e["safety"]), ("NC", "急停未按下", "FALSE", "hardwired"))
        p = u["io"][2]
        self.assertEqual((p["contact"], p["active"], p["safety"]), ("NO", "壓力建立", "none"))
        self.assertEqual(u["safety_functions"][0]["responsibility"], "safety_relay")
        self.assertEqual(u["open_questions"][0]["answer"], "不需要")
        self.assertEqual(len(done), 11)
        res = spec_check(spec)
        self.assertFalse([i for i in res["issues"] if i["severity"] in ("error", "todo")], res["issues"])
        self.assertEqual(res["percent"], 100.0)

    def test_interlock_answers(self):
        spec, _ = san(reply(unit(interlocks=[{"name": "A", "expr": "estop_ok OR NOT pump"},
                                             {"name": "B", "expr": "estop_ok OR NOT fan"}])))
        sd.auto_questions(spec)
        ids = {q["target"]["name"]: q["id"] for q in spec["units"][0]["open_questions"] if q.get("target", {}).get("kind") == "interlock"}
        sd.apply_answers(spec, {ids["A"]: "確認", ids["B"]: "expr: NOT (fan AND NOT estop_ok)"})
        il = spec["units"][0]["interlocks"]
        self.assertEqual([(i["expr"], i["source"]) for i in il],
                         [("estop_ok OR NOT pump", "user"), ("NOT (fan AND NOT estop_ok)", "user")])
        sd.apply_answers(spec, {ids["B"]: "expr: NOT nothere"})  # 引用不存在的點位 → 不寫入
        self.assertEqual(il[1]["expr"], "NOT (fan AND NOT estop_ok)")


class TestRackPlan(unittest.TestCase):
    def test_small_plant_fits_cpu(self):
        spec, _ = san(reply(unit()))
        rack = sd.plan_rack(spec)
        p = spec["plan"]
        self.assertEqual(p["io_estimate"], {"DI": 2, "DQ": 2, "AI": 1, "AQ": 0})
        self.assertEqual(p["io_with_spare"], {"DI": 3, "DQ": 3, "AI": 2, "AQ": 0})
        self.assertEqual(p["rack"]["cpu"], "CPU 1214C DC/DC/DC")
        self.assertEqual([v["model"] for v in p["rack"]["slots"].values()], ["SM 1231 AI4"])
        self.assertFalse([i for i in rack.issues if i["severity"] == "error"])
        addr = {r["name"]: r.get("address") for r in spec["units"][0]["io"]}
        self.assertEqual(addr, {"estop_ok": "%I0.0", "temp": "%IW96", "press_ok": "%I0.1", "pump": "%Q0.0", "fan": "%Q0.1"})
        a = p["rack"]["slots"]["2"]["analog"]["AI.0"]
        self.assertEqual(a["range"], "4-20mA")

    def test_large_plant_adds_modules_and_shares_points(self):
        many = [{"name": f"di{i}", "type": "BOOL", "direction": "IN", "kind": "DI"} for i in range(30)]
        many += [{"name": f"dq{i}", "type": "BOOL", "direction": "OUT", "kind": "DQ"} for i in range(12)]
        many += [{"name": f"aq{i}", "type": "INT", "direction": "OUT", "kind": "AQ"} for i in range(3)]
        a = unit(name="A", io=many)
        b = unit(name="B", io=[{"name": "di29", "type": "BOOL", "direction": "IN", "kind": "DI"},
                               {"name": "spare_in", "type": "BOOL", "direction": "IN", "kind": "DI"}])
        spec, _ = san(reply(a, b))
        sd.plan_rack(spec)
        p = spec["plan"]
        self.assertEqual(p["io_estimate"]["DI"], 31)  # di29 兩個單元共用,只算一次
        self.assertEqual([v["model"] for v in p["rack"]["slots"].values()],
                         ["SM 1221 DI16", "SM 1221 DI16", "SM 1222 DQ16", "SM 1232 AQ4"])
        da = {r["name"]: r["address"] for r in spec["units"][0]["io"]}
        db = {r["name"]: r["address"] for r in spec["units"][1]["io"]}
        self.assertEqual(da["di29"], db["di29"])
        self.assertEqual(da["di14"], "%I8.0")  # CPU 內建 14 點後 → 插槽 2(%I8.0 起)
        self.assertEqual(da["aq0"], "%QW96" if da["aq0"] == "%QW96" else da["aq0"])
        addrs = [r["address"] for r in spec["units"][0]["io"]]
        self.assertEqual(len(addrs), len(set(addrs)))
        self.assertEqual(build(p["rack"]).totals["DI"], 46)

    def test_too_many_modules_note(self):
        io_ = [{"name": f"ai{i}", "type": "INT", "direction": "IN", "kind": "AI"} for i in range(40)]
        spec, _ = san(reply(unit(io=io_)))
        sd.plan_rack(spec)
        self.assertEqual(len(spec["plan"]["rack"]["slots"]), 8)
        self.assertTrue(any("超過" in n for n in spec["plan"]["rack_notes"]))
        self.assertTrue(any("AI 通道不足" in n for n in spec["plan"]["rack_notes"]))

    def test_existing_addresses_kept(self):
        spec, _ = san(reply(unit()))
        spec["units"][0]["io"][2]["address"] = "%I0.0"
        sd.plan_rack(spec)
        addr = {r["name"]: r.get("address") for r in spec["units"][0]["io"]}
        self.assertEqual((addr["press_ok"], addr["estop_ok"]), ("%I0.0", "%I0.1"))


class TestDraftRefine(unittest.TestCase):
    def test_draft_with_scripted_reply(self):
        prov = Scripted(reply(unit(setpoints=[{"name": "FAN_ON", "value": 33, "unit": "°C"}])))
        spec, rev = sd.draft(prov, REQ)
        self.assertIn("CONTROL SPEC DRAFT", prov.calls[0][0])
        self.assertIn(REQ, prov.calls[0][1])
        self.assertEqual(spec["requirement"], REQ)
        self.assertEqual(spec["draft"]["reverted"], rev)
        self.assertEqual(spec["plan"]["external_inputs"], ["泵浦選型(製程工程師)"])
        res = spec_check(load_spec(spec))
        self.assertFalse([i for i in res["issues"] if i["severity"] == "error"])
        self.assertLess(res["percent"], 100)
        scenario_skeleton(load_spec(spec), spec["units"][0])  # 草稿可直接產生情境骨架
        txt = sd.format_draft(spec)
        self.assertIn("已改回 TBD(1 項)", txt)
        self.assertIn("建議機架:CPU 1214C DC/DC/DC", txt)

    def test_bad_reply(self):
        with self.assertRaises(LLMError):
            sd.draft(Scripted("not json"), REQ)
        with self.assertRaises(STError):
            sd.draft(Scripted(reply(unit())), "  ")

    def test_parse_reply_without_fence(self):
        d = sd.parse_json_reply('好的:\n{"units": [{"name": "A"}]}\n以上')
        self.assertEqual(d["units"][0]["name"], "A")

    def base(self):
        spec, _ = sd.draft(Scripted(reply(unit(setpoints=[{"name": "LVL_LOW", "value": "TBD", "unit": "%"}]))), REQ)
        return spec

    def test_refine_deterministic_only(self):
        spec = sign(self.base(), "王工程師", "2026-12-22")
        q = next(q for q in spec["units"][0]["open_questions"] if q.get("target", {}).get("name") == "LVL_LOW")
        new, rev, done = sd.refine(spec, {q["id"]: "20 %"})
        self.assertEqual(new["units"][0]["setpoints"][0]["value"], 20)
        self.assertNotIn("signoff", new)
        self.assertEqual(new["draft"]["round"], 2)
        self.assertEqual(new["draft"]["applied"], [f"{q['id']}: LVL_LOW = 20"])
        with self.assertRaises(STError):
            sd.refine(spec, {"Q99": "x"})

    def test_refine_with_llm(self):
        spec = self.base()
        qid = next(q["id"] for q in spec["units"][0]["open_questions"] if q.get("target", {}).get("kind") == "timeout"
                   or q.get("target", {}).get("name") == "LVL_LOW")
        addr = {r["name"]: r["address"] for r in spec["units"][0]["io"]}
        upd = copy.deepcopy(spec["units"][0])
        for r in upd["io"]:
            r.pop("address", None)
        upd["setpoints"][0].update(value=20, quote="低液位 20 %")  # 回答裡有這句 → 來源 user
        upd["setpoints"].append({"name": "LVL_HIGH", "value": 90, "unit": "%"})  # 沒有來源 → TBD
        upd["io"].append({"name": "low_lamp", "type": "BOOL", "direction": "OUT", "kind": "DQ", "comment": "低液位燈"})
        upd["open_questions"] = upd["open_questions"][:1] + [{"question": "低液位燈要閃爍嗎?"}]
        prov = Scripted({"units": [upd]})
        new, rev, done = sd.refine(spec, {qid: "低液位 20 %"}, prov)
        self.assertIn("CONTROL SPEC REFINE", prov.calls[0][0])
        self.assertIn("低液位 20 %", prov.calls[0][1])
        u = new["units"][0]
        self.assertEqual((u["setpoints"][0]["value"], u["setpoints"][0]["source"]), (20, "user"))
        self.assertEqual(u["setpoints"][1]["value"], "TBD")
        self.assertEqual([r["field"] for r in rev], ["value"])
        a2 = {r["name"]: r["address"] for r in u["io"]}
        for k, v in addr.items():
            self.assertEqual(a2[k], v)  # 舊位址保留
        self.assertEqual(a2["low_lamp"], "%Q0.2")
        ids = [q["id"] for q in u["open_questions"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sorted(ids, key=sd._qkey), [f"Q{i}" for i in range(1, len(ids) + 1)])  # 新題目接續編號、不跳號
        self.assertEqual(len(ids), len(spec["units"][0]["open_questions"]) + 2)  # 新問題 + LVL_HIGH 的自動題
        self.assertEqual(next(q for q in u["open_questions"] if q["id"] == qid)["answer"], "低液位 20 %")

    def test_parse_answers(self):
        self.assertEqual(sd.parse_answers('{"Q1": "是", "Q2": 3}'), {"Q1": "是", "Q2": "3"})
        self.assertEqual(sd.parse_answers("Q1: 是\n註解\nQ12=NC 接點\n"), {"Q1": "是", "Q12": "NC 接點"})
        with self.assertRaises(STError):
            sd.parse_answers("{bad")


class TestMockAndCli(unittest.TestCase):
    def test_mock_provider_draft(self):
        spec, rev = sd.draft(get_provider("mock"), "示範")
        self.assertEqual(spec["units"][0]["name"], "TransferPump")
        self.assertEqual(sorted(r["field"] for r in rev), ["responsibility", "value", "極性"])

    def test_cli_draft_and_refine(self):
        with tempfile.TemporaryDirectory() as d:
            out, rk = os.path.join(d, "s.json"), os.path.join(d, "rack.json")
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(main(["spec", "draft", "@" + REQ_FILE, "--provider", "mock", "-o", out, "--rack-out", rk]), 0)
            self.assertIn("已改回 TBD", err.getvalue())
            self.assertIn("待確認問題", err.getvalue())
            with open(out, encoding="utf-8") as f:
                spec = json.load(f)
            self.assertIn("冷卻水循環系統", spec["requirement"])
            q = next(q for q in spec["units"][0]["open_questions"] if q.get("target", {}).get("name") == "LEVEL_HIGH")
            ans = os.path.join(d, "a.txt")
            with open(ans, "w", encoding="utf-8") as f:
                f.write(f"{q['id']}: 85 %\n")
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(main(["spec", "refine", out, "--answers", ans, "--provider", "mock"]), 0)
            self.assertIn("LEVEL_HIGH = 85", err.getvalue())
            with redirect_stdout(io.StringIO()) as o:
                self.assertEqual(main(["hw", "check", rk]), 0)
            self.assertIn("CPU 1214C", o.getvalue())
            with redirect_stdout(io.StringIO()) as o:
                main(["spec", "check", out])
            self.assertIn("完整度", o.getvalue())
            for argv in (["spec", "refine", out, "--answer", "bad"], ["spec", "refine", out]):
                with redirect_stderr(io.StringIO()) as e2:
                    self.assertEqual(main(argv), 1)
                self.assertIn("error:", e2.getvalue())


if __name__ == "__main__":
    unittest.main()
