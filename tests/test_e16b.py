"""E16b 規格表格編輯與「用規格產生」的後端。

1. `spec_answers`:回答文字 → 規格欄位。看得懂、只有一種解讀才寫;有歧義 / 還沒定案 → 不寫並說明原因(F2 功能測試發現舊規則會寫錯)。
2. `refine`:只寫這次新增或改變的回答;人確認過的內容不被舊回答或 LLM 覆蓋,LLM 漏掉的項目保留並告知。
3. `spec_edit`:待確認問題自動結案、單元改名 / 合併 / 刪除 / 新增、重新規劃機架、依單元建立多 POU 工作區(自動接線主程式)。
4. 規格檢查補強:名稱 / 位址 / 型別矛盾、雙線圈、FB 的點位走參數、hardwired 輸出、TBD 常數不可自行填值。
5. Web API / CLI:/api/spec/edit、/workspace、check settle、工作區驗證 / 合併帶規格;規格 JSON 文字不可讀伺服器檔案。
"""
import copy
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from plc_st import spec_draft as sd
from plc_st import spec_edit as se
from plc_st.checker import check
from plc_st.cli import main
from plc_st.lexer import STError
from plc_st.llm import get_provider
from plc_st.scenario import failures
from plc_st.spec import check_program, check_wiring, load_spec, sign, signoff_state, spec_check, spec_hash
from plc_st.spec_answers import parse_interlock, parse_io, parse_responsibility, parse_seconds, parse_setpoint
from plc_st.spec_assets import inline_constants, invariants, pou_check
from plc_st.web import State, handle
from plc_st.workspace import generate_workspace, load_workspace, merge, unit_test, verify_pou

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
EX = os.path.join(ROOT, "examples", "spec")
ANS = {"Q1": "不需要,只有自動", "Q2": "85 %", "Q3": "20 %,回差 5", "Q4": "30 秒", "Q5": "NO,TRUE=按下,none", "Q6": "NC,TRUE=未按下,斷線 FALSE,none",
       "Q7": "NC,TRUE=急停未按下,斷線 FALSE,hardwired", "Q8": "確認", "Q9": "safety_relay"}


def post(path, body):
    return handle("POST", path, body, State())


def example(name):
    return load_spec(os.path.join(EX, name + ".spec.json"))


def mock_draft():
    return sd.draft(get_provider("mock"), "示範需求")[0]


def mock_final():
    return sd.refine(mock_draft(), ANS)[0]


def two_units():
    """兩個單元 + 單元間訊號(cw_ok:Pumps → Valve)+ 共用輸入(estop_ok)+ 常數互鎖。"""
    io = lambda n, d, **k: dict({"name": n, "type": "BOOL", "direction": d}, **k)  # noqa: E731
    estop = dict(contact="NC", active="急停未按下", fail_state="FALSE", safety="hardwired")
    return load_spec({"spec_version": 1, "project": "兩單元", "units": [
        {"name": "Valve", "description": "主汽閥允許與開關", "functions": ["建壓後才可開閥"],
         "io": [io("open_pb", "IN", contact="NO", active="按下", address="%I0.0"), io("estop_ok", "IN", address="%I0.7", **estop),
                io("cw_ok", "IN", contact="NO", active="已建壓"), io("valve", "OUT", address="%Q0.0")],
         "setpoints": [], "timeouts": [], "sequences": [{"name": "開閥", "steps": ["確認建壓", "開閥"]}],
         "interlocks": [{"name": "未建壓不得開閥", "expr": "cw_ok OR NOT valve", "source": "user"},
                        {"name": "急停關閥", "expr": "estop_ok OR NOT valve", "source": "user"}],
         "safety_functions": [{"name": "急停", "responsibility": "safety_relay", "io": ["estop_ok"]}], "open_questions": []},
        {"name": "Pumps", "description": "循環泵", "io": [io("start_pb", "IN", contact="NO", active="按下", address="%I0.1"), io("estop_ok", "IN", address="%I0.7", **estop),
                                                      {"name": "level", "type": "INT", "direction": "IN", "address": "%IW96"}, io("pump", "OUT", address="%Q0.1"),
                                                      io("cw_ok", "OUT", kind="internal")],
         "setpoints": [{"name": "LEVEL_LOW", "value": 300, "unit": "raw", "source": "user"}], "timeouts": [{"name": "T_PRESS", "seconds": 3, "source": "user"}],
         "interlocks": [{"name": "低液位不得運轉", "expr": "NOT (pump AND level < LEVEL_LOW)", "source": "user"},
                        {"name": "急停停泵", "expr": "estop_ok OR NOT pump", "source": "user"}], "safety_functions": [], "open_questions": []}]})


FB_VALVE = """FUNCTION_BLOCK FB_Valve
VAR_INPUT open_pb : BOOL; estop_ok : BOOL; cw_ok : BOOL; END_VAR
VAR_OUTPUT valve : BOOL; END_VAR
valve := (open_pb OR valve) AND estop_ok AND cw_ok;
END_FUNCTION_BLOCK
"""
FB_PUMPS = """FUNCTION_BLOCK FB_Pumps
VAR CONSTANT LEVEL_LOW : INT := 300; T_PRESS : TIME := T#3s; END_VAR
VAR_INPUT start_pb : BOOL; estop_ok : BOOL; level : INT; END_VAR
VAR_OUTPUT pump : BOOL; cw_ok : BOOL; END_VAR
VAR t : TON; END_VAR
pump := (start_pb OR pump) AND estop_ok AND level >= LEVEL_LOW;
t(IN := pump, PT := T_PRESS);
cw_ok := t.Q;
END_FUNCTION_BLOCK
"""


class Answers(unittest.TestCase):
    def test_setpoint(self):
        ok = {"80%": 80, "80 %": 80, "八十": 80, "百分之八十": 80, "1,500 rpm": 1500, "−5": -5, "零下 5 度": -5, ".5": 0.5, "1.2e3": 1200,
              "不是 70,改成 80": 80, "原本 70%,改為 80%": 80, "第 2 段設 80%": 80, "LEVEL2 = 80": 80, "約 80%": 80, "80.5 %": 80.5}
        for a, v in ok.items():
            with self.subTest(a):
                self.assertEqual(parse_setpoint(a)[0].get("value"), v)
        for a in ("70~80%", "70-80%", "70 到 80", "0.8 (即 80%)", "IO 表第 3 頁", "不確定", "待現場確認", "80?", "請問業主", "TBD", "還沒決定"):
            with self.subTest(a):
                got, notes = parse_setpoint(a)
                self.assertNotIn("value", got)
                self.assertTrue(notes)                       # 一定說明為什麼沒有採用

    def test_hysteresis_and_unit(self):
        for a, h in {"20 %,回差 5": 5, "20,回差為 5": 5, "20,遲滯 5": 5, "回差 5,設定 20": 5, "20 ± 5": 5, "20,沒有回差": 0, "低於20%啟動,回差是5%": 5}.items():
            with self.subTest(a):
                got, _ = parse_setpoint(a, "%", True)
                self.assertEqual((got["value"], got["hysteresis"]), (20, h))
        self.assertIn("沒有回答回差", parse_setpoint("20", "%", True)[1][0])
        got, notes = parse_setpoint("1,500 rpm", "%")            # 數值與單位成對:以人寫的為準並提醒
        self.assertEqual((got["value"], got["unit"]), (1500, "rpm"))
        self.assertIn("單位由 % 改為 rpm", notes[0])
        self.assertNotIn("unit", parse_setpoint("32 度", "°C")[0])       # 同一種單位的不同寫法不算改變

    def test_seconds(self):
        ok = {"30 秒": 30, "30": 30, "1 分 30 秒": 90, "1分30秒": 90, "2 小時 30 分": 9000, "1 min 30 s": 90, "T#1m30s": 90, "T#10m": 600, "10m": 600, "500 ms": 0.5,
              "500 毫秒": 0.5, "半分鐘": 30, "三十秒": 30, "一分半": 90, "1.5 分鐘": 90, "00:01:30": 90, "1 天": 86400}
        for a, v in ok.items():
            with self.subTest(a):
                self.assertEqual(parse_seconds(a)[0].get("seconds"), v)
        for a in ("5~10 秒", "3 次掃描", "1:30", "不需要", "5 秒或 10 秒", "確認後再回覆"):
            with self.subTest(a):
                got, notes = parse_seconds(a)
                self.assertEqual(got, {})
                self.assertTrue(notes)

    def test_io_polarity(self):
        full = {"contact": "NC", "active": "未按下", "fail_state": "FALSE", "safety": "hardwired"}
        for a in ("NC,TRUE=未按下,斷線 FALSE,hardwired", "NC;TRUE 代表未按下;斷線時為 FALSE;安全繼電器", "NC,TRUE=未按下、斷線=FALSE、hardwired",
                  "NC,TRUE=未按下,FALSE=按下或斷線,hardwired", "常閉接點,未按下為 TRUE,斷線為 0,硬線"):
            with self.subTest(a):
                self.assertEqual(parse_io(a)[0], full)
        for a, c in {"NC接點": "NC", "N.C.": "NC", "normally closed": "NC", "常闭": "NC", "不是 NC,是 NO": "NO", "不是常閉,是常開": "NO", "原本 NC,改為 NO": "NO",
                     "No, it is normally closed": "NC"}.items():
            with self.subTest(a):
                self.assertEqual(parse_io(a)[0].get("contact"), c)
        for a in ("no idea", "NO 或 NC 都可以,待確認", "NC 或 NO", "no"):       # 急停極性寧可再問一次
            with self.subTest(a):
                got, notes = parse_io(a)
                self.assertNotIn("contact", got)
                self.assertTrue(notes)
        self.assertEqual(parse_io("NC 常閉,斷線時一般讀到 FALSE")[0], {"contact": "NC", "fail_state": "FALSE"})     # 「一般」不是安全等級 none
        self.assertEqual(parse_io("NC,不是 hardwired,由 PLC 備援")[0]["safety"], "backup")
        self.assertEqual(parse_io("NC,斷線不是 TRUE 而是 FALSE")[0], {"contact": "NC", "fail_state": "FALSE"})

    def test_interlock_confirmation(self):
        p = lambda a: parse_interlock(a, {"pump", "estop_ok", "low"}, {"pump"}, sd._expr_names)  # noqa: E731
        for a in ("確認", "是", "正確", "OK", "Y", "沒問題", "同意。"):
            with self.subTest(a):
                self.assertEqual(p(a)[0], {"confirm": True})
        for a in ("是錯的", "確認後再回覆", "確認中", "對不起,這條不對", "正確性待查", "是,但低液位時也要停泵", "ok 但要加過載", "是否要加延遲?"):
            with self.subTest(a):
                got, notes = p(a)
                self.assertEqual(got, {})
                self.assertTrue(notes)
        self.assertEqual(p("expr: NOT (pump AND NOT estop_ok)。")[0], {"expr": "NOT (pump AND NOT estop_ok)"})
        self.assertEqual(p("NOT (pump AND low)")[0], {"expr": "NOT (pump AND low)"})
        for a, frag in {"expr: estop_ok": "沒有引用任何輸出", "expr: TRUE": "沒有引用任何輸出", "expr: NOT (pump AND nope)": "nope", "expr: NOT (pump AND": "看不懂"}.items():
            with self.subTest(a):
                got, notes = p(a)
                self.assertEqual(got, {})
                self.assertIn(frag, notes[0])

    def test_responsibility(self):
        for a, v in {"安全繼電器": "safety_relay", "安全電驛": "safety_relay", "安全PLC": "safety_plc", "F-CPU": "safety_plc", "主控 PLC 只做備援": "plc_backup",
                     "由安全繼電器實作,主控 PLC 只做備援": "safety_relay", "不是安全繼電器,是安全 PLC": "safety_plc", "沒有安全繼電器,主控 PLC 備援": "plc_backup"}.items():
            with self.subTest(a):
                self.assertEqual(parse_responsibility(a)[0].get("responsibility"), v)
        self.assertEqual(parse_responsibility("安全繼電器或安全 PLC 都可以")[0], {})

    def test_not_applied_is_reported(self):
        new, _, done = sd.refine(mock_draft(), {"Q2": "70~80%", "Q8": "是錯的", "Q4": "30 秒"})
        self.assertEqual([i for i, _ in done], ["Q4"])
        self.assertEqual([x["id"] for x in new["draft"]["not_applied"]], ["Q2", "Q8"])
        u = new["units"][0]
        self.assertEqual(u["setpoints"][0]["value"], "TBD")
        self.assertEqual(u["interlocks"][0]["source"], "tbd")
        self.assertEqual(next(q for q in u["open_questions"] if q["id"] == "Q2")["answer"], "70~80%")       # 回答仍保存


class Refine(unittest.TestCase):
    def test_table_edit_not_reverted_by_old_answers(self):
        s = mock_final()
        s["units"][0]["setpoints"][0]["value"] = 90              # 之後在表格把 85 改成 90
        new, _, done = sd.refine(s, dict(ANS, Q1="需要手動模式"))    # 畫面會把全部回答一起送出;只有 Q1 改變
        self.assertEqual(new["units"][0]["setpoints"][0]["value"], 90)
        self.assertEqual(done, [])
        new, _, done = sd.refine(s, dict(ANS, Q2="95 %"))            # 真的改了回答 → 寫回
        self.assertEqual(new["units"][0]["setpoints"][0]["value"], 95)

    def test_old_answer_retried_when_field_still_open(self):
        s = mock_draft()
        next(q for q in s["units"][0]["open_questions"] if q["id"] == "Q4")["answer"] = "30 秒"      # 手寫在 JSON 裡、還沒寫回
        new, _, done = sd.refine(s, {"Q1": "不需要"})
        self.assertEqual(new["units"][0]["timeouts"][0]["seconds"], 30)

    def test_llm_cannot_change_or_drop_confirmed_content(self):
        s = mock_final()
        s["units"].append({"name": "Dosing", "description": "加藥", "io": [{"name": "dose", "type": "BOOL", "direction": "OUT", "kind": "DQ"}], "setpoints": [
            {"name": "DOSE_SP", "value": 12, "unit": "ppm", "source": "user"}], "interlocks": [], "open_questions": []})
        s = load_spec(s)

        class LLM:
            name, model = "x", "y"

            def complete(self, system, user):               # 漏掉 Dosing、急停點位與互鎖,把 85 改成 70(引用回答裡不存在的內容或舊回答)
                u = copy.deepcopy(s["units"][0])
                u["io"] = [r for r in u["io"] if r["name"] != "estop_ok"] + [{"name": "hand_mode", "type": "BOOL", "direction": "IN", "kind": "DI"}]
                u["interlocks"], u["safety_functions"] = [], []
                u["setpoints"][0].update(value=70, quote="70 %")
                u["description"] = "LLM 改寫的說明"
                return json.dumps({"units": [u]}, ensure_ascii=False)
        new, _, _ = sd.refine(s, {"Q1": "需要手動模式,切換後以 70 % 運轉"}, LLM())
        a, b = new["units"][0], s["units"][0]
        self.assertEqual([u["name"] for u in new["units"]], ["TransferPump", "Dosing"])
        self.assertEqual(new["units"][1]["setpoints"][0]["value"], 12)
        self.assertEqual({r["name"] for r in a["io"]}, {r["name"] for r in b["io"]} | {"hand_mode"})        # 新增可以,移除不行
        self.assertEqual(a["interlocks"], b["interlocks"])
        self.assertEqual(a["safety_functions"], b["safety_functions"])
        self.assertEqual(a["setpoints"][0]["value"], 85)
        self.assertEqual(a["description"], b["description"])
        kept = "\n".join(new["draft"]["kept"])
        for frag in ("Dosing", "estop_ok", "急停時泵浦停止", "由 85 改成 70"):
            self.assertIn(frag, kept)

    def test_duplicate_or_missing_question_ids(self):
        s = mock_draft()
        q = s["units"][0]["open_questions"]
        q[1]["id"] = "Q1"
        q[2].pop("id")
        sd.ensure_ids(s)
        ids = [x["id"] for x in q]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[0], "Q1")

    def test_guard_numbers(self):
        # 條列編號不是數值來源、`10s` / 中文數字也算、單位要換算
        req = "4. 泵浦出口有壓力開關,啟動後 10s 內要建立壓力。補水超過 10 分鐘要警報,轉速低於 1,500 rpm 警報"
        u = {"name": "A", "io": [{"name": "m", "type": "BOOL", "direction": "OUT"}], "setpoints": [
            {"name": "P_MIN", "value": 4, "unit": "bar", "quote": "4. 泵浦出口有壓力開關"}, {"name": "RPM_LOW", "value": 1500, "unit": "rpm", "quote": "轉速低於 1,500 rpm"}],
            "timeouts": [{"name": "T1", "seconds": 10, "quote": "啟動後 10s 內"}, {"name": "T2", "seconds": 600, "quote": "超過 10 分鐘"}, {"name": "T3", "seconds": 10, "quote": "超過 10 分鐘"}],
            "sequences": [{"name": "啟動", "steps": ["延遲 5s 啟動", "延遲五秒啟動", "等待 10s", "CPU 1214C 送電"]}]}
        spec, _ = sd.sanitize({"units": [u]}, req)
        v = spec["units"][0]
        self.assertEqual([s["value"] for s in v["setpoints"]], ["TBD", 1500])
        self.assertEqual([t["seconds"] for t in v["timeouts"]], [10, 600, "TBD"])
        self.assertEqual(v["sequences"][0]["steps"], ["延遲 TBD s 啟動", "延遲TBD秒啟動", "等待 10s", "CPU 1214C 送電"])


class Settle(unittest.TestCase):
    def test_fill_in_table_closes_question(self):
        s = mock_draft()
        u = s["units"][0]
        u["setpoints"][0].update(value=85, source="user")
        u["io"][2].update(contact="NC", active="急停未按下", fail_state="FALSE", safety="hardwired")
        u["safety_functions"][0]["responsibility"] = "safety_relay"
        u["interlocks"][0]["source"] = "user"
        before = copy.deepcopy(s)
        new, notes = se.settle_questions(s)
        self.assertEqual(s, before)                              # 不改動傳入物件
        q = {x["id"]: x for x in new["units"][0]["open_questions"]}
        self.assertEqual(q["Q2"]["answer"], "(規格表格填寫)85 %")
        self.assertEqual({k for k, x in q.items() if x.get("settled")}, {"Q2", "Q7", "Q8", "Q9"})
        self.assertEqual(len(notes), 4)
        self.assertNotIn("answer", q["Q3"])
        self.assertEqual(se.settle_questions(new)[1], [])           # 再跑一次沒有變化
        self.assertGreater(spec_check(new)["percent"], spec_check(s)["percent"])

    def test_reopen_and_remove(self):
        s, _ = se.settle_questions(mock_final())
        u = s["units"][0]
        u["setpoints"][0].update(value="TBD", source="tbd")
        new, _ = se.settle_questions(s)
        q = next(x for x in new["units"][0]["open_questions"] if x["id"] == "Q2")
        self.assertEqual(q["answer"], "85 %")                       # 人親自回答的不清除
        s2 = mock_draft()
        s2["units"][0]["setpoints"][0].update(value=85, source="user")
        s2, _ = se.settle_questions(s2)
        s2["units"][0]["setpoints"][0].update(value="TBD", source="tbd")
        s2, notes = se.settle_questions(s2)
        q = next(x for x in s2["units"][0]["open_questions"] if x["id"] == "Q2")
        self.assertNotIn("answer", q)
        self.assertIn("重新打開", notes[0])
        del s2["units"][0]["timeouts"][0]
        s2, notes = se.settle_questions(s2)
        self.assertNotIn("Q4", [x["id"] for x in s2["units"][0]["open_questions"]])
        self.assertIn("已從規格移除", notes[0])


class UnitOps(unittest.TestCase):
    def test_rename_add_delete(self):
        s = two_units()
        n, notes = se.rename_unit(s, "Pumps", "CircPumps")
        self.assertEqual([u["name"] for u in n["units"]], ["Valve", "CircPumps"])
        self.assertEqual([u["name"] for u in s["units"]], ["Valve", "Pumps"])
        for bad, frag in (("valve", "不可重複"), ("2x", "識別字"), ("泵浦", "識別字"), ("", "空白"), ("IF", "保留字")):
            with self.subTest(bad), self.assertRaises(STError) as e:
                se.rename_unit(s, "Pumps", bad)
            self.assertIn(frag, str(e.exception))
        n, _ = se.add_unit(s, "Tower")
        self.assertEqual(n["units"][2]["io"], [])
        n, _ = se.delete_unit(n, "Valve")
        self.assertEqual([u["name"] for u in n["units"]], ["Pumps", "Tower"])
        with self.assertRaises(STError):
            se.delete_unit(mock_draft(), "TransferPump")

    def test_merge(self):
        s = two_units()
        n, notes = se.merge_units(s, "Valve", "Pumps")
        self.assertEqual(len(n["units"]), 1)
        u = n["units"][0]
        names = [r["name"] for r in u["io"]]
        self.assertEqual(sorted(names), sorted({"open_pb", "estop_ok", "cw_ok", "valve", "start_pb", "level", "pump"}))      # 同名併成一筆
        self.assertEqual(next(r for r in u["io"] if r["name"] == "cw_ok")["direction"], "OUT")          # 單元間訊號 → 輸出
        self.assertEqual(len(u["interlocks"]), 4)
        self.assertIn("單元間訊號", " ".join(notes))
        self.assertEqual(spec_check(n)["issues"] and [i for i in spec_check(n)["issues"] if i["severity"] == "error"], [])
        n2, _ = se.merge_units(s, "Pumps", "Valve")                  # 反方向:Valve 的 cw_ok 原本是輸入
        self.assertEqual(next(r for r in n2["units"][0]["io"] if r["name"] == "cw_ok")["direction"], "OUT")

    def test_merge_conflicts_listed(self):
        s = two_units()
        s["units"][0]["io"][1].update(contact="NO", address="%I1.0")
        s["units"][0]["setpoints"] = [{"name": "LEVEL_LOW", "value": 250, "source": "user"}]
        before = copy.deepcopy(s)
        with self.assertRaises(STError) as e:
            se.merge_units(s, "Valve", "Pumps")
        for frag in ("3 處衝突", "estop_ok 的接點型式", "estop_ok 的位址", "LEVEL_LOW 的數值:Valve 為 250,Pumps 為 300"):
            self.assertIn(frag, str(e.exception))
        self.assertEqual(s, before)

    def test_replan(self):
        s = example("water_tank")
        self.assertFalse(se.plan_stale(s))                    # 沒有規劃過
        n, notes = se.replan(s)
        self.assertEqual(n["plan"]["io_estimate"], {"DI": 4, "DQ": 4, "AI": 1, "AQ": 0})
        self.assertEqual([r["address"] for r in n["units"][0]["io"]], [r["address"] for r in s["units"][0]["io"]])     # 既有位址保留
        n["units"][0]["io"].append({"name": "mode_sw", "type": "BOOL", "direction": "IN", "contact": "NO", "active": "手動"})
        self.assertTrue(se.plan_stale(n))
        n, _ = se.replan(n)
        self.assertFalse(se.plan_stale(n))
        self.assertTrue(n["units"][0]["io"][-1]["address"].startswith("%I"))
        t, _ = se.replan(two_units())                        # 共用輸入算一點、單元間訊號不佔通道
        self.assertEqual(t["plan"]["io_estimate"], {"DI": 3, "DQ": 2, "AI": 1, "AQ": 0})
        self.assertTrue(all(not r.get("address") for u in t["units"] for r in u["io"] if r["name"] == "cw_ok"))


class Workspace(unittest.TestCase):
    def test_two_units_end_to_end(self):
        s = two_units()
        w = se.workspace_from_spec(s)
        self.assertEqual([(p["kind"], p["name"], p.get("unit")) for p in w["pous"]],
                         [("fb", "FB_Pumps", "Pumps"), ("fb", "FB_Valve", "Valve"), ("program", "Main", None)])       # 產生訊號的單元先呼叫
        code = w["pous"][2]["code"]
        self.assertLess(code.index("u_Pumps("), code.index("u_Valve("))
        for frag in ("estop_ok AT %I0.7 : BOOL;", "cw_ok : BOOL; (* 單元間訊號:Pumps → Valve *)", "u_Pumps : FB_Pumps;", "pump => pump", "cw_ok := cw_ok"):
            self.assertIn(frag, code)
        self.assertEqual(code.count("estop_ok AT"), 1)
        self.assertNotIn("cw_ok", w["tags_csv"])                # 單元間訊號不是實體點位
        for frag in ("open_pb : BOOL;", "valve : BOOL;", "不要使用 AT 位址", "1. 確認建壓"):
            self.assertIn(frag, w["pous"][1]["requirement"])
        for p, src in ((w["pous"][0], FB_PUMPS), (w["pous"][1], FB_VALVE)):
            p["code"] = src
            p.pop("requirement")
        res = generate_workspace(None, w["pous"], vendor="siemens-s7-1200", spec=s)
        self.assertTrue(res["ok"], res["issues"])
        self.assertEqual([i for i in res["issues"] if i.severity == "error"], [])
        main_res = res["pous"][2]["scenario"]
        self.assertEqual(failures(main_res["steps"]), [])
        names = [i["name"] for i in w["pous"][2]["scenario"]["invariants"]]
        self.assertIn("Pumps:低液位不得運轉", names)
        self.assertIn("NOT (pump AND level < 300)", [i["expr"] for i in w["pous"][2]["scenario"]["invariants"]])       # 常數換成數值
        # 主程式的整合情境真的會抓到錯:把急停條件拿掉
        bad = res["code"].replace("AND estop_ok AND level >= LEVEL_LOW", "AND level >= LEVEL_LOW")
        from plc_st.scenario import run_scenario_full
        sc = copy.deepcopy(w["pous"][2]["scenario"])
        sc["steps"].insert(1, {"name": "啟動", "set": {"start_pb": True, "level": 5000}, "ms": 300})
        self.assertFalse(failures(run_scenario_full(res["code"], sc)["steps"]))
        self.assertTrue(failures(run_scenario_full(bad, sc)["steps"]))

    def test_examples_and_mock_provider(self):
        for name in ("water_tank", "fwd_rev", "star_delta", None):
            s = example(name) if name else mock_final()
            with self.subTest(name):
                w = se.workspace_from_spec(s)
                res = generate_workspace(get_provider("mock"), w["pous"], vendor="siemens-s7-1200", spec=s)
                self.assertTrue(res["ok"], [str(i) for i in res["issues"]])
                self.assertEqual([i for i in check(res["code"], "siemens-s7-1200") if i.severity == "error"], [])

    def test_double_coil_and_bad_interface_rejected(self):
        s = two_units()
        s["units"][0]["io"].append({"name": "pump", "type": "BOOL", "direction": "OUT", "address": "%Q0.1"})
        s["units"][0]["io"][0]["type"] = "INT"
        s["units"][1]["io"].append({"name": "open_pb", "type": "BOOL", "direction": "IN"})
        with self.assertRaises(STError) as e:
            se.workspace_from_spec(s)
        msg = str(e.exception)
        for frag in ("雙線圈", "pump", "open_pb 的型別不一致", "2 個問題"):
            self.assertIn(frag, msg)

    def test_hardwired_output_never_written(self):
        s = two_units()
        s["units"][0]["io"].append({"name": "trip_valve", "type": "BOOL", "direction": "OUT", "safety": "hardwired", "address": "%Q0.5"})
        w = se.workspace_from_spec(s)
        code = w["pous"][2]["code"]
        self.assertNotIn("trip_valve =>", code)
        self.assertNotIn("trip_valve AT", code)
        self.assertIn("由安全迴路(硬線)驅動,程式不寫入:trip_valve", code)
        self.assertNotIn("trip_valve : BOOL", w["pous"][1]["requirement"])
        chk = pou_check(s, "FB_Valve")
        self.assertEqual([i.msg for i in chk(FB_VALVE) if i.severity == "error"], [])           # 不宣告是對的(要求宣告又禁止寫入會無解)
        bad = FB_VALVE.replace("valve : BOOL; END_VAR\nvalve", "valve : BOOL; trip_valve : BOOL; END_VAR\nvalve")
        self.assertTrue(any("hardwired" in i.msg for i in chk(bad) if i.severity == "error"))
        wired = code.replace("END_PROGRAM", "trip_valve := FALSE;\nEND_PROGRAM").replace("VAR\n  u_", "VAR\n  trip_valve AT %Q0.5 : BOOL;\n  u_", 1)
        self.assertTrue(any("hardwired" in i.msg for i in check_wiring(s, wired)))

    def test_signal_loop_noted(self):
        s = two_units()
        s["units"][1]["io"].append({"name": "valve", "type": "BOOL", "direction": "IN"})
        code = se.workspace_from_spec(s)["pous"][-1]["code"]
        self.assertIn("會晚一個掃描週期", code)

    def test_tbd_constant_in_invariant_is_skipped_with_warning(self):
        s = two_units()
        s["units"][1]["setpoints"][0].update(value="TBD", source="tbd")
        w = se.workspace_from_spec(s)
        self.assertIn("還是 TBD", " ".join(w["warnings"]))
        self.assertNotIn("低液位", json.dumps(w["pous"][0]["scenario"]["invariants"], ensure_ascii=False))

    def test_inline_constants_is_token_based(self):
        u = {"setpoints": [{"name": "HI", "value": -5, "source": "user"}, {"name": "A", "value": 1.5, "source": "doc"}], "timeouts": [{"name": "T", "seconds": 1.5, "source": "user"}]}
        self.assertEqual(inline_constants(u, "x.HI > HI AND HIGH < A AND t.ET < T"), "x.HI > (-5) AND HIGH < 1.5 AND t.ET < T#1500ms")

    def test_single_program_keeps_constant_names(self):
        self.assertIn("level < LEVEL_LOW", " ".join(x["expr"] for x in invariants(two_units()["units"][1])))


class ProgramChecks(unittest.TestCase):
    def test_fb_interface(self):
        s = two_units()
        chk = pou_check(s, "FB_Pumps")
        self.assertEqual([i.msg for i in chk(FB_PUMPS)], [])                     # FB 不宣告 AT 位址是正常的
        for a, b, frag in (("level : INT; END_VAR\nVAR_OUTPUT", "END_VAR\nVAR level : INT; END_VAR\nVAR_OUTPUT", "必須是 VAR_INPUT"),
                           ("level : INT;", "", "沒有在 FB_Pumps 中宣告,請宣告在 VAR_INPUT"), ("LEVEL_LOW : INT := 300", "LEVEL_LOW : INT := 200", "程式為 200,規格為 300"),
                           ("AND estop_ok AND", "AND NOT estop_ok AND", "極性")):
            with self.subTest(frag):
                self.assertTrue(any(frag in i.msg and i.severity == "error" for i in chk(FB_PUMPS.replace(a, b))), [i.msg for i in chk(FB_PUMPS.replace(a, b))])

    def test_tbd_must_not_be_invented(self):
        s = two_units()
        s["units"][1]["setpoints"][0].update(value="TBD", source="tbd")
        chk = pou_check(s, "FB_Pumps")
        self.assertTrue(any("仍是 TBD,程式卻填了 300" in i.msg for i in chk(FB_PUMPS)))
        self.assertFalse([i for i in chk(FB_PUMPS.replace(":= 300", ":= 0")) if "TBD" in i.msg])

    def test_wiring_double_drive(self):
        s = two_units()
        src = merge([("a", FB_PUMPS), ("b", FB_VALVE), ("m", se.workspace_from_spec(s)["pous"][2]["code"])])
        self.assertEqual([i for i in check_program(s, src) if i.severity == "error"], [])
        bad = src.replace("valve => valve", "valve => pump")
        self.assertTrue(any("雙線圈" in i.msg for i in check_program(s, bad)), [str(i) for i in check_program(s, bad)])

    def test_verify_pou_runs_spec_check_before_scenario(self):
        s = two_units()
        code, issues, res = verify_pou(FB_PUMPS.replace(":= 300", ":= 200"), "fb", "FB_Pumps", extra_check=pou_check(s, "FB_Pumps"),
                                       scenario={"steps": [{"ms": 100}]})
        self.assertTrue(any("規格為 300" in i.msg for i in issues))
        self.assertIsNone(res)

    def test_unit_scenario_catches_violation(self):
        s = two_units()
        sc = se.workspace_from_spec(s)["pous"][0]["scenario"]
        sc["steps"].insert(1, {"name": "啟動", "set": {"start_pb": True, "level": 5000}, "ms": 200})
        sc["steps"].insert(2, {"name": "低液位", "set": {"level": 100}, "ms": 200})
        self.assertFalse(failures(unit_test(FB_PUMPS, "FB_Pumps", sc)["steps"]))
        bad = FB_PUMPS.replace(" AND level >= LEVEL_LOW", "")
        self.assertTrue(any("低液位不得運轉" in f["var"] for f in failures(unit_test(bad, "FB_Pumps", sc)["steps"])))


class SpecChecks(unittest.TestCase):
    def errs(self, s, sev="error"):
        return " | ".join(i["item"] + ":" + i["msg"] for i in spec_check(load_spec(s))["issues"] if i["severity"] == sev)

    def test_free_form_table_input(self):
        s = two_units()
        u = s["units"][1]
        u["io"][0]["name"] = "2start"
        u["io"][2]["type"] = "REAL"
        u["io"][3]["address"] = "%Q0.0"
        u["setpoints"][0]["name"] = "pump"
        u["timeouts"][0]["seconds"] = "abc"
        e = self.errs(s)
        for frag in ("識別字", "放不進位址 %IW96", "兩個輸出會互相覆蓋", "點位重複", "應為數字"):
            self.assertIn(frag, e)
        s = two_units()
        s["units"][0]["io"][0]["address"] = "%Q0.3"
        self.assertIn("方向", self.errs(s).replace("direction", "方向"))
        s = two_units()
        s["units"][0]["io"].append({"name": "pump", "type": "BOOL", "direction": "OUT"})
        self.assertIn("雙線圈", self.errs(s, "warning"))

    def test_examples_still_clean(self):
        for n in ("water_tank", "fwd_rev", "star_delta"):
            r = spec_check(example(n))
            self.assertEqual([i for i in r["issues"] if i["severity"] in ("error", "warning")], [], n)
            self.assertEqual(r["percent"], 100.0, n)


class Api(unittest.TestCase):
    def test_check_settle(self):
        s = mock_draft()
        s["units"][0]["timeouts"][0].update(seconds=30, source="user")
        c, j = post("/api/spec/check", {"spec": s, "settle": True})
        self.assertEqual(c, 200, j)
        self.assertEqual(len(j["notes"]), 1)
        self.assertTrue(next(q for q in j["questions"] if q["id"] == "Q4")["settled"])
        self.assertFalse(j["plan_stale"])
        c, j = post("/api/spec/check", {"spec": s})
        self.assertEqual(j["notes"], [])

    def test_edit_ops(self):
        s = two_units()
        c, j = post("/api/spec/edit", {"spec": s, "op": "rename_unit", "unit": "Valve", "name": "MainValve"})
        self.assertEqual((c, j["units"][0]["name"]), (200, "MainValve"))
        c, j = post("/api/spec/edit", {"spec": s, "op": "merge_units", "unit": "Valve", "into": "Pumps"})
        self.assertEqual((c, len(j["units"])), (200, 1))
        c, j = post("/api/spec/edit", {"spec": s, "op": "add_unit", "name": "Tower"})
        self.assertEqual((c, len(j["units"])), (200, 3))
        c, j = post("/api/spec/edit", {"spec": s, "op": "delete_unit", "unit": "Valve"})
        self.assertEqual((c, len(j["units"])), (200, 1))
        c, j = post("/api/spec/edit", {"spec": s, "op": "replan"})
        self.assertEqual((c, j["spec"]["plan"]["io_estimate"]["DI"]), (200, 3))
        for body in ({"op": "x"}, {"op": "merge_units", "unit": "Valve"}, {"op": "rename_unit", "unit": "Valve", "name": "1"}, {"op": "delete_unit", "unit": "nope"},
                     {"op": "replan", "spare": "many"}, {}):
            with self.subTest(body):
                self.assertEqual(post("/api/spec/edit", dict(body, spec=s))[0], 400)

    def test_edit_makes_signoff_stale(self):
        s = sign(two_units(), "王工程師", "2026-12-23")
        c, j = post("/api/spec/edit", {"spec": s, "op": "rename_unit", "unit": "Valve", "name": "V2"})
        self.assertEqual(j["check"]["signoff"]["state"], "stale")

    def test_workspace_flow(self):
        s = two_units()
        c, w = post("/api/spec/workspace", {"spec": s})
        self.assertEqual(c, 200, w)
        verified, pous = "", []
        for p, src in zip(w["pous"], (FB_PUMPS, FB_VALVE, None)):
            body = {"kind": p["kind"], "name": p["name"], "code": src or p["code"], "verified": verified, "scenario": json.dumps(p["scenario"]),
                    "profile": "siemens-s7-1200", "spec": s, **({"unit": p["unit"]} if p.get("unit") else {})}
            c, v = post("/api/workspace/verify", body)
            self.assertEqual(c, 200, v)
            self.assertEqual([i for i in v["issues"] if i["severity"] == "error"], [], p["name"])
            self.assertTrue(v["scenario"]["passed"])
            verified += v["code"] + "\n"
            pous.append({"name": p["name"], "code": v["code"], "unit": p.get("unit")})
        c, m = post("/api/workspace/merge", {"pous": pous, "profile": "siemens-s7-1200", "spec": s})
        self.assertEqual(c, 200, m)
        self.assertEqual([i for i in m["issues"] if i["severity"] == "error"], [])
        self.assertEqual(m["spec"], {"units": ["Valve", "Pumps"], "hash": spec_hash(s)})
        self.assertLess(m["code"].index("control spec Valve"), m["code"].index("control spec Pumps"))
        lines = m["code"].splitlines()
        for p in m["pous"]:                                   # 加上檔頭後的行號仍正確
            self.assertIn(p["name"], lines[p["line"] - 1])
        c, a = post("/api/assumptions", {"code": m["code"]})
        self.assertTrue(any("安全責任「急停」" in x["text"] for x in a["items"]))
        c, bad = post("/api/workspace/verify", {"kind": "fb", "name": "FB_Pumps", "unit": "Pumps", "code": FB_PUMPS.replace(":= 300", ":= 100"), "spec": s})
        self.assertTrue(any("規格為 300" in i["msg"] for i in bad["issues"]))

    def test_generate_pou_with_spec(self):
        s = two_units()
        w = se.workspace_from_spec(s)
        c, g = post("/api/generate", {"spec": s, "unit": "Pumps", "pou_kind": "fb", "pou_name": "FB_Pumps", "provider": "mock",
                                      "requirement": w["pous"][0]["requirement"], "scenario": json.dumps(w["pous"][0]["scenario"])})
        self.assertEqual(c, 200, g)
        self.assertIn("LEVEL_LOW : INT := 300;", g["code"])
        # mock 只做自保持,沒有低液位保護 → 不變式(常數已換成數值)會抓到;不會是 unknown variable LEVEL_LOW
        self.assertFalse(any("unknown variable" in i["msg"] for i in g["issues"]), g["issues"])

    def test_spec_text_cannot_read_server_files(self):
        with tempfile.TemporaryDirectory() as d:
            secret = os.path.join(d, "secret.txt")
            with open(secret, "w") as f:
                f.write("name,type\nCANARY-123,BOOL\n")
            for spec in (json.dumps({"units": [{"name": "A", "tags": secret}]}), {"units": [{"name": "A", "tags": secret}]},
                         json.dumps({"units": [{"name": "A", "tags": secret, "io": []}]}), secret, secret + ".nope"):
                for path in ("/api/spec/check", "/api/spec/assets", "/api/spec/sign", "/api/spec/workspace", "/api/spec/edit"):
                    with self.subTest(path=path, spec=str(spec)[:40]):
                        c, j = post(path, {"spec": spec, "by": "x", "op": "replan"})
                        self.assertEqual(c, 400)
                        self.assertNotIn("CANARY", json.dumps(j))
                        self.assertNotIn("No such file", json.dumps(j))

    def test_assets_requirement(self):
        c, a = post("/api/spec/assets", {"spec": two_units(), "unit": "Valve"})
        self.assertIn("主汽閥允許與開關", a["requirement"])
        self.assertIn("1. 確認建壓", a["requirement"])


class PolarityNeeds(unittest.TestCase):
    """單元間訊號與 HMI / 內部訊號沒有現場接線:不可要求接點型式與斷線讀值(E16b UI 測試發現會卡住完整度)。"""

    @staticmethod
    def issues(spec, item):
        return [i["msg"] for i in spec_check(spec)["issues"] if i["item"] == item and i["severity"] == "todo"]

    def test_inter_unit_signal(self):
        s = two_units()
        cw = next(r for r in s["units"][0]["io"] if r["name"] == "cw_ok")
        del cw["contact"], cw["active"]
        self.assertEqual(self.issues(s, "io cw_ok"), [])                    # 由 Pumps 輸出 → 不需要極性
        s["units"].pop(1)
        self.assertEqual(len(self.issues(s, "io cw_ok")), 2)                # 沒有單元驅動 → 是現場輸入,要寫接點與 TRUE 代表
        s = two_units()
        cw = next(r for r in s["units"][0]["io"] if r["name"] == "cw_ok")
        del cw["contact"], cw["active"]
        cw["address"] = "%I1.0"
        self.assertEqual(len(self.issues(s, "io cw_ok")), 2)                # 有 %I 位址 = 真的有接線

    def test_internal_point(self):
        s = two_units()
        s["units"][1]["io"].append({"name": "hmi_start", "type": "BOOL", "direction": "IN", "kind": "internal"})
        self.assertEqual(self.issues(s, "io hmi_start"), ["沒有寫 TRUE 代表什麼(active)"])
        q = [q for q in sd.auto_questions(copy.deepcopy(s))["units"][1]["open_questions"] if q["target"]["name"] == "hmi_start"]
        self.assertEqual(len(q), 1)
        self.assertNotIn("NC", q[0]["question"])
        s["units"][1]["open_questions"] = q
        r = sd.refine(s, {q[0]["id"]: "TRUE=按下"})[0]
        self.assertEqual(r["units"][1]["io"][-1]["active"], "按下")
        self.assertEqual(self.issues(r, "io hmi_start"), [])

    def test_no_question_for_inter_unit_signal(self):
        s = two_units()
        cw = next(r for r in s["units"][0]["io"] if r["name"] == "cw_ok")
        del cw["contact"], cw["active"]
        self.assertFalse([q for u in sd.auto_questions(s)["units"] for q in u["open_questions"] if (q.get("target") or {}).get("name") == "cw_ok"])


class Preview(unittest.TestCase):
    def test_polarity_note_in_preview(self):
        r = post("/api/tags/preview", {"csv": "name,type,direction,comment,contact,active,fail_state,safety\n"
                                              "estop_ok,BOOL,IN,急停,NC,未按下,false,hardwired\nlamp,BOOL,OUT,燈,,,,\n"})[1]["rows"]
        self.assertEqual([x["note"] for x in r], ["[NC; TRUE=未按下; 斷線=FALSE; 安全=hardwired]", ""])

    def test_mock_assumptions_do_not_contradict_spec(self):
        s = mock_final()
        r = post("/api/generate", {"provider": "mock", "requirement": "x", "spec": s, "unit": "TransferPump"})[1]
        self.assertNotIn("normally open", r["code"])                        # 規格是 NC 停止鈕,示範程式的假設不可寫成 NO
        self.assertIn("stop_pb(%I0.1):NC 接點", r["code"])


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(list(args))
        return rc, out.getvalue(), err.getvalue()

    def test_commands(self):
        with tempfile.TemporaryDirectory() as d:
            f, w, st = (os.path.join(d, x) for x in ("s.json", "ws.json", "out.st"))
            with open(f, "w", encoding="utf-8") as fh:
                json.dump(sign(two_units(), "A", "2026-12-23"), fh, ensure_ascii=False)
            rc, _, err = self.run_cli("spec", "rename-unit", f, "--unit", "Valve", "--name", "SteamValve")
            self.assertEqual(rc, 0, err)
            self.assertIn("簽核已失效", err)
            self.assertEqual(signoff_state(load_spec(f))[0], "stale")
            rc, _, err = self.run_cli("spec", "replan", f, "--rack-out", os.path.join(d, "rack.json"))
            self.assertEqual(rc, 0, err)
            self.assertTrue(os.path.exists(os.path.join(d, "rack.json")))
            rc, _, err = self.run_cli("spec", "workspace", f, "-o", w)
            self.assertEqual(rc, 0, err)
            spec, pous = load_workspace(w)
            self.assertEqual(len(pous), 3)
            self.assertIn("estop_ok", spec["tags_text"])
            with open(w, encoding="utf-8") as fh:
                ws = json.load(fh)
            ws["pous"][0].update(code=FB_PUMPS), ws["pous"][1].update(code=FB_VALVE.replace("FB_Valve", "FB_SteamValve"))
            with open(w, "w", encoding="utf-8") as fh:
                json.dump(ws, fh, ensure_ascii=False)
            rc, _, err = self.run_cli("workspace", w, "-o", st)
            self.assertEqual(rc, 0, err)
            self.assertEqual(self.run_cli("spec", "merge-units", f, "--unit", "SteamValve", "--into", "Pumps")[0], 0)
            self.assertEqual(len(load_spec(f)["units"]), 1)


if __name__ == "__main__":
    unittest.main()
