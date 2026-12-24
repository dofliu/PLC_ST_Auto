"""F2 完整功能測試發現的缺陷(第三批)→ 回歸:控制規格(極性誤報、互鎖型別、有錯誤就停止、題號與回答檔)、點位表分隔符號、工作區順序提示。"""
import copy
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_f2 import cli, post, read  # noqa: E402

from plc_st.lexer import STError  # noqa: E402
from plc_st.spec import check_program, load_spec, spec_check  # noqa: E402
from plc_st.spec_draft import read_answers  # noqa: E402
from plc_st.tags import parse_tags, preview_tags, tags_to_var_blocks  # noqa: E402
from plc_st.workspace import generate_workspace  # noqa: E402

TANK = os.path.join(ROOT, "examples", "spec", "water_tank.spec.json")


def tank(fn=None):
    s = json.loads(read("examples", "spec", "water_tank.spec.json"))
    if fn:
        fn(s["units"][0])
    return s


class Files(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = d.name

    def put(self, name, obj):
        p = os.path.join(self.d, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False))
        return p


class Polarity(unittest.TestCase):
    """停止類輸入的極性:正確的程式不可報錯 —— 誤報會讓修正迴圈要求 LLM 把對的程式改成錯的。"""
    IO = [("start", "NO", "none"), ("stop", "NO", "none"), ("estop_ok", "NC", "hardwired"), ("reset", "NO", "none")]
    HEAD = ("PROGRAM M\nVAR_INPUT start, stop, estop_ok, reset : BOOL; END_VAR\nVAR_OUTPUT motor, lamp : BOOL; END_VAR\nVAR state : INT; run, fault : BOOL; END_VAR\n"
            "VAR CONSTANT S_IDLE : INT := 0; S_RUN : INT := 10; END_VAR\n")
    RUN = "motor := (start OR motor) AND NOT stop AND estop_ok;\n"

    def polarity(self, body):
        spec = load_spec({"units": [{"name": "M", "io": [{"name": n, "type": "BOOL", "direction": "IN", "contact": c, "safety": s} for n, c, s in self.IO]
                                     + [{"name": n, "type": "BOOL", "direction": "OUT"} for n in ("motor", "lamp")]}]})
        got = check_program(spec, self.HEAD + body + "\nEND_PROGRAM")
        self.assertFalse([i for i in got if i.severity == "error" and "極性" not in i.msg], got)
        return [i.msg for i in got if "極性" in i.msg]

    def test_correct_programs_are_not_reported(self):
        for name, body in (
                ("警示燈 IF / ELSE", self.RUN + "IF estop_ok THEN lamp := FALSE; ELSE lamp := TRUE; END_IF;"),
                ("警示燈直接指派", self.RUN + "lamp := NOT estop_ok;"),
                ("失電煞車:停止鈕放開才鬆煞車", self.RUN + "IF NOT stop THEN lamp := FALSE; ELSE lamp := TRUE; END_IF;"),
                ("警報閂鎖,恢復正常自動清除", self.RUN + "IF NOT estop_ok THEN fault := TRUE; ELSIF estop_ok THEN fault := FALSE; END_IF;\nlamp := fault;"),
                ("急停中保持亮燈", self.RUN + "lamp := (NOT estop_ok OR lamp) AND NOT estop_ok;"),
                ("故障狀態等急停恢復才回待機", "IF NOT estop_ok THEN state := 99; ELSIF stop THEN state := 0; END_IF;\nCASE state OF\n 0: IF start THEN state := 10; END_IF;\n"
                                     " 10: ;\n 99: IF estop_ok THEN state := 0; END_IF;\nEND_CASE;\nmotor := state = 10;"),
                ("等停止鈕放開才回待機(具名常數)", "IF stop OR NOT estop_ok THEN state := 20; END_IF;\nCASE state OF\n S_IDLE: IF start THEN state := S_RUN; END_IF;\n S_RUN: ;\n"
                                      " 20: IF NOT stop THEN state := S_IDLE; END_IF;\nEND_CASE;\nmotor := state = S_RUN;"),
                ("停止條件整組反相", "motor := (start OR motor) AND NOT (stop OR NOT estop_ok);")):
            with self.subTest(name):
                self.assertEqual(self.polarity(body), [])

    def test_inverted_programs_are_reported(self):
        for name, body in (
                ("自保持", "motor := (start OR motor) AND stop AND NOT estop_ok;"),
                ("停止條件整組反相", "motor := (start OR motor) AND NOT (NOT stop OR estop_ok);"),
                ("同一個 IF 的閂鎖", "IF NOT stop OR estop_ok THEN motor := FALSE; ELSIF start THEN motor := TRUE; END_IF;"),
                ("ELSE 就運轉的馬達(不是警示燈)", "IF NOT stop OR estop_ok THEN motor := FALSE; ELSE motor := TRUE; END_IF;"),
                ("狀態機回到具名的初始狀態", "IF NOT stop OR estop_ok THEN state := S_IDLE; END_IF;\nCASE state OF S_IDLE: IF start THEN state := S_RUN; END_IF; S_RUN: ; END_CASE;\nmotor := state = S_RUN;")):
            with self.subTest(name):
                got = self.polarity(body)
                self.assertEqual({n for n in ("stop", "estop_ok") if any(f"{n} 為" in m for m in got)}, {"stop", "estop_ok"}, got)


class Interlocks(Files):
    BAD = {"level": "結果是 INT", "level + 1": "結果是 INT", "'abc'": "結果是 STRING", "T#5s": "結果是 TIME", "1": "不能只寫數字", "NOT (pump AND FOO(level))": "unknown function FOO",
           "NOT (pump AND ALARM_HIGH_SP)": "mixes BOOL and", "NOT (pump AND level = 'x')": "compares INT with STRING", "pump := TRUE": "語法錯誤", "NOT (pump AND nothing)": "不存在的點位"}
    GOOD = ("NOT (pump AND alarm_high)", "NOT (pump AND level >= LEVEL_OFF)", "NOT (pump AND ABS(level) > 5000)", "NOT pump & alarm_high (* 註解 *)", "TRUE")

    def errors(self, ex):
        s = load_spec(tank(lambda u: u.update(interlocks=[{"name": "i1", "expr": ex, "source": "user"}])))
        return [i["msg"] for i in spec_check(s)["issues"] if i["severity"] == "error"]

    def test_result_must_be_a_condition(self):
        for ex, want in self.BAD.items():
            with self.subTest(ex):
                got = self.errors(ex)
                self.assertTrue(len(got) == 1 and want in got[0], got)
        for ex in self.GOOD:
            with self.subTest(ex):
                self.assertEqual(self.errors(ex), [])

    def test_scenario_test_does_not_skip_a_broken_interlock(self):
        """原本看不懂的互鎖直接略過,`test --spec` 照樣顯示 PASS。"""
        run = ("test", os.path.join(ROOT, "examples", "spec", "water_tank.st"), os.path.join(ROOT, "examples", "spec", "water_tank.scenario.json"), "--spec")
        for ex in ("NOT (pump AND alarm_high", "level", "NOT (pump AND nothing)"):
            with self.subTest(ex):
                rc, out, err = cli(*run, self.put("s.json", tank(lambda u: u["interlocks"].append({"name": "壞的", "expr": ex, "source": "user"}))))
                self.assertEqual((rc, "PASS" in out), (1, False))
                self.assertIn("interlock 壞的", err)
        rc, out, err = cli(*run, self.put("s.json", tank(lambda u: u["interlocks"].append({"name": "還沒寫", "expr": "TBD"}))))
        self.assertEqual(rc, 0, err)
        self.assertIn("互鎖「還沒寫」還沒寫成條件(TBD),這次沒有檢查", err)


class RefuseErrors(Files):
    def test_generation_stops_before_the_llm(self):
        """規格有錯誤(逾時 -5 秒)時,原本 CLI 照樣把 `T#-5s` 寫進 prompt 送給 LLM。"""
        bad = tank(lambda u: u["timeouts"][0].update(seconds=-5))
        f = self.put("s.json", bad)
        with mock.patch("plc_st.llm.Mock.complete", side_effect=AssertionError("LLM 不應該被呼叫")):
            for cmd in (("generate", "--provider", "mock", "--spec", f), ("spec", "prompt", f), ("spec", "scenario", f)):
                with self.subTest(cmd=cmd[:2]):
                    rc, _, err = cli(*cmd)
                    self.assertEqual(rc, 1)
                    self.assertIn("控制規格有 1 處錯誤", err)
            st, j = post("/api/generate", provider="mock", requirement="x", spec=bad)
            self.assertEqual((st, "控制規格有 1 處錯誤" in j["error"]), (400, True))
            st, j = post("/api/workspace/generate", provider="mock", spec=bad, pous=[{"kind": "program", "name": "WaterTank", "requirement": "x"}])
            self.assertEqual((st, "控制規格有 1 處錯誤" in j["error"]), (400, True))

    def test_no_traceback(self):
        for name, fn in (("逾時 1e308", lambda u: u["timeouts"][0].update(seconds=1e308)), ("tags 是數字", lambda u: u.update(tags=5, io=[])), ("tags 是清單", lambda u: u.update(tags=["a"], io=[]))):
            f = self.put("s.json", tank(fn))
            for cmd in ("check", "prompt", "scenario", "header"):
                with self.subTest(name, cmd=cmd):
                    self.assertIn(cli("spec", cmd, f)[0], (0, 1))


class ProgramMatchesSpec(unittest.TestCase):
    def issues(self, spec, src, **kw):
        return [f"{i.severity}: {i.msg}" for i in check_program(load_spec(spec), src, **kw)]

    def test_constant_expressions(self):
        spec = {"units": [{"name": "M", "io": [], "setpoints": [{"name": "SP", "value": 30, "unit": "%", "source": "user"}], "timeouts": [{"name": "TMO", "seconds": 90, "source": "user"}]}]}
        prog = "PROGRAM M\nVAR CONSTANT BASE : INT := 15; SP : REAL := {}; TMO : TIME := {}; END_VAR\n;\nEND_PROGRAM"
        for sp, tmo in (("30.0", "T#90s"), ("60.0 / 2.0", "T#1m + T#30s"), ("BASE * 2", "T#1m30s"), ("-(0.0 - 30.0)", "LTIME#90s")):
            with self.subTest(sp):
                self.assertEqual(self.issues(spec, prog.format(sp, tmo)), [])      # 原本說「沒有初值」
        self.assertIn("設定值 SP 程式為 40.0,規格為 30", self.issues(spec, prog.format("80.0 / 2.0", "T#90s"))[0])
        spec["units"][0]["setpoints"][0].update(value="TBD", source="tbd")
        self.assertIn("在規格仍是 TBD,程式卻填了 30.0", self.issues(spec, prog.format("60.0 / 2.0", "T#90s"))[0])

    def test_units(self):
        two = tank()
        two["units"].append({**copy.deepcopy(two["units"][0]), "name": "第二槽", "pou": "Tank2"})
        src = read("examples", "spec", "water_tank.st")
        self.assertEqual(self.issues(two, src), ["warning: spec: 規格單元 第二槽 在程式中沒有對應的 PROGRAM / FUNCTION_BLOCK,這次沒有檢查(只想檢查其中一個單元請用 --unit)"])
        self.assertEqual(self.issues(two, src, unit="WaterTank"), [])
        self.assertEqual(self.issues(two, src.replace("PROGRAM WaterTank", "PROGRAM Tank2"), unit="tank2"), [])      # --unit 也可以寫 POU 名稱(同 test --spec)


class Answers(Files):
    IDS = ("Q1", "Q2", "Q3", "Q4", "A-1")

    def test_line_formats(self):
        for text in ("Q2: 85 %", "Q2\uff1a85 %", "q2: 85 %", "Q2 85 %", "Q2. 85 %", "Q2\u300185 %", "- Q2: 85 %", "**Q2**: 85 %", "1. Q2: 85 %", "Q2 = 85 %"):
            with self.subTest(text):
                self.assertEqual(read_answers(text, self.IDS), ({"Q2": "85 %"}, []))
        self.assertEqual(read_answers("a-1: 不自動", self.IDS)[0], {"A-1": "不自動"})
        self.assertEqual(read_answers("Q2: 85 % Q4: 30 秒", self.IDS)[0], {"Q2": "85 %", "Q4": "30 秒"})
        self.assertEqual(read_answers("# 註解\nQ3: 20 %\n  回差 5\n說明文字\n", self.IDS), ({"Q3": "20 %,回差 5"}, ["說明文字"]))      # 縮排的行接在上一題;其他行要列出來,不可默默丟掉

    def test_json(self):
        self.assertEqual(read_answers('{"Q2": null, "Q4": 30, "Q1": " "}')[0], {"Q4": "30"})      # 原本 null 存成文字 "None"
        for bad in ('{"Q1": true}', '{"Q1": {"value": 1}}', '["Q1"]', '{"Q1": '):
            with self.subTest(bad), self.assertRaises(STError):
                read_answers(bad)
        self.assertEqual(post("/api/spec/refine", spec=tank(), answers={"Q1": {"a": 1}})[0], 400)

    def test_cli(self):
        f, a = self.put("s.json", tank()), self.put("a.txt", "沒有題號的內容")
        rc, _, err = cli("spec", "refine", f, "--answers", a, "-o", f + ".out")
        self.assertEqual((rc, "沒有可辨識的回答" in err), (1, True), err)                          # 原本說「需要 --answers」
        rc, _, err = cli("spec", "refine", f, "--answers", self.put("a.txt", "說明\nq1: 32767"), "-o", f + ".out")
        self.assertEqual((rc, "略過(不是「題號: 回答」):說明" in err), (0, True), err)

    def test_question_numbers(self):
        """手寫規格沒有題號、或兩個單元都有 Q1:原本網頁顯示 undefined,回答寫到別題。"""
        s = tank(lambda u: u.update(open_questions=[{"question": "甲?"}, {"question": "乙?"}]))
        s["units"].append({"name": "B", "io": [], "open_questions": [{"id": "Q1", "question": "丙?"}]})
        j = post("/api/spec/check", spec=s)[1]
        ids = [q["id"] for q in j["questions"]]
        self.assertEqual(len(set(ids)), 3)
        self.assertFalse([i for i in j["check"]["issues"] if "問題編號重複" in i["msg"]])
        r = post("/api/spec/refine", spec=j["spec"], answers=dict(zip(ids, ("一", "二", "三"))))[1]
        self.assertEqual([q["answer"] for q in r["questions"]], ["一", "二", "三"])
        signed = post("/api/spec/sign", spec=tank(lambda u: u.update(open_questions=[{"question": "甲?", "answer": "是"}])), by="QA")[1]
        again = post("/api/spec/check", spec=signed["spec"])[1]
        self.assertEqual((again["check"]["signoff"]["state"], again["hash"], again["questions"][0]["id"]), ("valid", signed["hash"], "Q1"))      # 已簽核的內容不因編號而改變


class TagTable(unittest.TestCase):
    ROWS = [["name", "type", "direction", "init", "comment", "address"], ["start", "BOOL", "IN", "", "啟動,A 盤", "%IX0.0"], ["motor", "BOOL", "OUT", "", "馬達", "%QX0.0"]]

    def test_separators(self):
        want = "VAR\n  start AT %IX0.0 : BOOL; (* 啟動,A 盤 *)\n  motor AT %QX0.0 : BOOL; (* 馬達 *)\nEND_VAR\n"
        for sep in ("\t", ";"):
            with self.subTest(sep):
                self.assertEqual(tags_to_var_blocks("\ufeff" + "\r\n".join(sep.join(r) for r in self.ROWS)), want)
        self.assertEqual(preview_tags("\n".join("\t".join(r) for r in self.ROWS))["errors"], 0)

    def test_missing_header(self):
        pv = preview_tags("start,BOOL,IN\nstop,BOOL,IN\n")
        self.assertEqual((pv["errors"], pv["rows"]), (1, []))                               # 原本每一列都是「缺少 name」
        self.assertIn("第一列必須是表頭", pv["fatal"])
        with self.assertRaisesRegex(STError, "第一列必須是表頭"):
            parse_tags("start,BOOL,IN\n")

    def test_rack_addresses_keep_the_table(self):
        from plc_st.rack import assign, build
        text = "name\ttype\tdirection\ncomment\tBOOL\tIN\nq1\tBOOL\tOUT\n"
        out, done, skipped = assign(build(json.loads('{"cpu": "CPU 1214C DC/DC/DC"}')), text)
        self.assertEqual((out.splitlines(), skipped), (["name,type,direction,address", "comment,BOOL,IN,%I0.0", "q1,BOOL,OUT,%Q0.0"], []))
        self.assertEqual(len(done), 2)


class WorkspaceOrder(unittest.TestCase):
    def test_a_block_used_before_it_is_verified(self):
        fb = "FUNCTION_BLOCK {0}\nVAR {1} END_VAR\n{2}\nEND_FUNCTION_BLOCK"
        pump, valve = fb.format("FB_Pump", "v : FB_Valve;", "v();"), fb.format("FB_Valve", "a : BOOL;", "a := TRUE; (* 給 FB_Pump 用 *)")
        main = {"kind": "program", "name": "Main", "code": "PROGRAM Main\nVAR p : FB_Pump; END_VAR\np();\nEND_PROGRAM"}
        a, b = {"kind": "fb", "name": "FB_Pump", "code": pump}, {"kind": "fb", "name": "FB_Valve", "code": valve}
        r = generate_workspace(None, [a, b, main])
        self.assertEqual((r["ok"], r["failed"]), (False, "FB_Pump"))
        self.assertIn("FB_Pump uses FB_Valve, listed after it", r["issues"][0].msg)
        self.assertTrue(generate_workspace(None, [b, a, main])["ok"])


if __name__ == "__main__":
    unittest.main()
