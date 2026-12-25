"""E8a(U17):多 POU 工作區(後端)。

- parser:END_PROGRAM 之後可再定義 FUNCTION_BLOCK / FUNCTION / TYPE(語意與寫在前面相同),兩個 PROGRAM 明確報錯。
- `plc_st.workspace`:split / normalize(順序已正確時原文不變:既有範例與 30 題參考解全部不變)/ merge(重複定義、
  多個 PROGRAM、POU 外的敘述明確報錯)/ interface(只有介面)/ harness(FB / FUNCTION 單元測試外殼,行號不變)。
- 匯出前依相依順序重排(PROGRAM 在前的原始碼 SCL 也是 FB 在前)。
- LLM 逐一產生:system prompt 允許 FB + PROGRAM、單一 POU 輸出規則、已驗證 POU 只給介面、重寫已驗證 FB 會被丟掉、
  缺少目標 POU / 單元情境不符回饋修正、驗證失敗即停止;CLI `workspace` / `merge` / `test --pou`、Web API。"""
import io
import json
import os
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from plc_st import workspace as ws
from plc_st.benchmark import load_tasks
from plc_st.checker import check
from plc_st.cli import main
from plc_st.export import export
from plc_st.interpreter import STError, VirtualPLC
from plc_st.llm import OUTPUT_RULE, SYSTEM_PROMPT, Mock, Provider, extract_st, generate_checked, system_prompt
from plc_st.scenario import failures, run_scenario_full
from plc_st.web import State, handle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.path.join(ROOT, "examples", "workspace")


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


TYPES = _read("examples", "workspace", "types.st")
VALVE = _read("examples", "workspace", "fb_valve.st")
MAIN = _read("examples", "workspace", "main.st")
VALVE_SC = _read("examples", "workspace", "fb_valve.unit.json")
MAIN_SC = _read("examples", "workspace", "main.scenario.json")

LATCH = """(* set / reset latch *)
FUNCTION_BLOCK FB_Latch
VAR_INPUT s : BOOL; r : BOOL; END_VAR
VAR_OUTPUT q : BOOL; END_VAR
VAR n : INT; END_VAR
q := (s OR q) AND NOT r;
END_FUNCTION_BLOCK
"""
USE = """PROGRAM Main
VAR_INPUT a : BOOL; b : BOOL; END_VAR
VAR_OUTPUT m : BOOL; END_VAR
VAR l : FB_Latch; END_VAR
l(s := a, r := b);
m := l.q;
END_PROGRAM
"""
LATCH_SC = {"steps": [{"set": {"s": True}, "expect": {"q": True}},
                      {"set": {"s": False}, "expect": {"q": True}},
                      {"set": {"r": True}, "expect": {"q": False}}]}


class Scripted(Provider):
    """依序回傳預先寫好的回覆,並記錄每次的 (system, user)。"""
    name = "scripted"

    def __init__(self, replies):
        super().__init__(model="scripted")
        self.replies, self.calls = list(replies), []

    def complete(self, system, user):
        self.calls.append((system, user))
        return "```st\n" + self.replies.pop(0) + "\n```"


def _st(code):
    return [str(i) for i in check(code)]


class ParserOrder(unittest.TestCase):
    def test_program_first_then_fb_and_type(self):
        """PROGRAM 在前、FB / TYPE 在後:check 乾淨,情境結果與 FB 在前完全相同。"""
        a = TYPES + VALVE + MAIN
        b = MAIN + VALVE + TYPES
        self.assertEqual(_st(b), _st(a))
        self.assertFalse([i for i in check(b) if i.severity == "error"])
        ra, rb = run_scenario_full(a, MAIN_SC), run_scenario_full(b, MAIN_SC)
        self.assertEqual(failures(ra["steps"]), [])
        self.assertEqual([s["checks"] for s in ra["steps"]], [s["checks"] for s in rb["steps"]])
        self.assertEqual(ra["coverage"]["percent"], rb["coverage"]["percent"])

    def test_two_programs_rejected(self):
        issues = _st(USE + LATCH + USE.replace("PROGRAM Main", "PROGRAM Other"))
        self.assertTrue(any("only one PROGRAM" in i for i in issues), issues)

    def test_trailing_var_global(self):
        src = USE + LATCH + "VAR_GLOBAL g : INT := 5; END_VAR\n"
        plc = VirtualPLC(src)
        plc.scan()
        self.assertEqual(plc.vars["g"], 5)


class SplitNormalizeMerge(unittest.TestCase):
    def test_split(self):
        src = USE + "\n" + LATCH + "TYPE A : STRUCT x : INT; END_STRUCT; E : (P, Q); END_TYPE;\n(* tail *)\n"
        cs = ws.split(src)
        self.assertEqual([(c["kind"], c["name"], c["names"]) for c in cs],
                         [("program", "Main", ["Main"]), ("fb", "FB_Latch", ["FB_Latch"]), ("type", None, ["A", "E"])])
        self.assertEqual("".join(c["text"] for c in cs), src)  # 切分不遺失任何文字(含註解、`END_TYPE;`、檔尾註解)
        self.assertEqual(cs[1]["line"], 10)
        self.assertTrue(cs[1]["text"].lstrip().startswith("(* set / reset latch *)"))
        with self.assertRaisesRegex(STError, "outside any POU"):
            ws.split("x := 1;\n")
        with self.assertRaisesRegex(STError, "without END_FUNCTION_BLOCK"):
            ws.split("FUNCTION_BLOCK F\nVAR_INPUT a : BOOL; END_VAR\n")

    def test_normalize_keeps_existing_sources(self):
        """既有範例、30 題參考解、hw_validation 探測程式:順序已正確 → normalize 原文不變(匯出結果與之前相同)。"""
        n = 0
        paths = []
        for d in ("examples", os.path.join("examples", "hw_validation")):
            paths += [os.path.join(ROOT, d, f) for f in sorted(os.listdir(os.path.join(ROOT, d))) if f.endswith(".st")]
        srcs = [open(p, encoding="utf-8").read() for p in paths] + [t.reference for t in load_tasks()]
        for src in srcs:
            self.assertIs(ws.normalize(src), src)
            n += 1
        self.assertGreater(n, 60)

    def test_normalize_reorders(self):
        b2 = LATCH.replace("FB_Latch", "FB_Two").replace("q := (s OR q) AND NOT r;", "inner(s := s, r := r);\nq := inner.q;") \
            .replace("VAR n : INT; END_VAR", "VAR inner : FB_Latch; END_VAR")
        src = USE.replace("FB_Latch", "FB_Two") + b2 + LATCH
        out = ws.normalize(src)
        self.assertEqual([c["name"] for c in ws.split(out)], ["FB_Latch", "FB_Two", "Main"])
        self.assertEqual(ws.normalize(out), out)  # 冪等
        self.assertEqual(_st(out), [])
        self.assertIs(ws.normalize("x := 1;\n"), "x := 1;\n")  # 沒有 POU 的舊寫法不動

    def test_merge(self):
        code = ws.merge([("main.st", MAIN), ("fb_valve.st", VALVE), ("types.st", TYPES)])
        self.assertEqual([c["kind"] for c in ws.split(code)], ["type", "fb", "program"])
        self.assertFalse([i for i in check(code) if i.severity == "error"])
        self.assertEqual(code, ws.merge([TYPES, VALVE, MAIN]))  # 輸入順序不影響結果
        with self.assertRaisesRegex(STError, "FB_Valve is defined in both fb_valve.st and copy.st"):
            ws.merge([("fb_valve.st", VALVE), ("copy.st", VALVE)])
        with self.assertRaisesRegex(STError, "only one PROGRAM"):
            ws.merge([("a", USE), ("b", USE.replace("Main", "Other"))])
        with self.assertRaisesRegex(STError, "bad.st: line 1"):
            ws.merge([("bad.st", "x := 1;")])
        with self.assertRaisesRegex(STError, "E_Tank is defined in both"):
            ws.merge([("t1", TYPES), ("t2", TYPES)])

    def test_export_reorders_program_first(self):
        src = MAIN + VALVE + TYPES
        scl = export(src, "scl")
        self.assertLess(scl.index('FUNCTION_BLOCK "FB_Valve"'), scl.index('FUNCTION_BLOCK "Main_FB"'))
        self.assertEqual(scl, export(TYPES + VALVE + MAIN, "scl"))
        stamp = lambda x: re.sub(r'(DateTime=)"[^"]*"', r"\1", x)  # noqa: E731  # 匯出時間:兩次匯出剛好跨秒時不同,不屬於比對內容
        self.assertEqual(stamp(export(src, "plcopen")), stamp(export(TYPES + VALVE + MAIN, "plcopen")))


class InterfaceHarness(unittest.TestCase):
    def test_interface(self):
        it = ws.interface(VALVE, "fb_valve")
        self.assertTrue(it.startswith("(* 電動閥"))
        self.assertIn("travelTime : TIME := T#5s;  (* 允許的動作時間 *)", it)
        self.assertIn("VAR_OUTPUT", it)
        self.assertNotIn("tTravel", it)  # 內部變數與本體不給
        self.assertNotIn("alarm := TRUE", it)
        self.assertTrue(it.rstrip().endswith("END_FUNCTION_BLOCK"))
        fn = "FUNCTION F_Add : INT\nVAR_INPUT a : INT; b : INT; END_VAR\nVAR t : INT; END_VAR\nF_Add := a + b;\nEND_FUNCTION\n"
        self.assertEqual(ws.interface(fn, "F_Add"),
                         "FUNCTION F_Add : INT\nVAR_INPUT a : INT; b : INT; END_VAR\nEND_FUNCTION\n")
        with self.assertRaisesRegex(STError, "no FUNCTION_BLOCK / FUNCTION named Nope"):
            ws.interface(VALVE, "Nope")
        lib = ws.library_view(TYPES + VALVE)
        self.assertIn("E_Tank : (IDLE := 0", lib)
        self.assertNotIn("tTravel", lib)

    def test_harness_keeps_line_numbers(self):
        """FB 本體的錯誤在外殼中的行號與原始檔相同(PROGRAM 換成同行數的空行)。"""
        bad = USE + LATCH.replace("q := (s OR q) AND NOT r;", "q := (s OR q) AND NOT zz;")
        orig = [i for i in check(bad) if "zz" in i.msg]
        h = [i for i in check(ws.harness(bad, "FB_Latch")) if "zz" in i.msg]
        self.assertTrue(orig)
        self.assertEqual([i.line for i in orig], [i.line for i in h])

    def test_harness_fb(self):
        h = ws.harness(USE + LATCH, "FB_Latch")
        self.assertNotIn("PROGRAM Main", h)
        self.assertIn("PROGRAM Test_FB_Latch", h)
        self.assertIn("uut(s := s, r := r, q => q);", h)
        res = ws.unit_test(LATCH, "FB_Latch", LATCH_SC)
        self.assertEqual(failures(res["steps"]), [])

    def test_harness_conflicts_and_inout(self):
        fb = ("FUNCTION_BLOCK FB_Cnt\nVAR_INPUT uut : BOOL; END_VAR\nVAR_IN_OUT total : INT; END_VAR\n"
              "VAR_OUTPUT busy : BOOL; END_VAR\nIF uut THEN total := total + 1; END_IF;\nbusy := uut;\nEND_FUNCTION_BLOCK\n")
        h = ws.harness(fb, "FB_Cnt")
        self.assertIn("uut1 : FB_Cnt;", h)
        self.assertIn("uut1(uut := uut, total := total, busy => busy);", h)
        sc = {"steps": [{"set": {"total": 5, "uut": True}, "cycles": 3, "expect": {"total": 8, "busy": True}}]}
        self.assertEqual(failures(ws.unit_test(fb, "FB_Cnt", sc)["steps"]), [])
        fn = ("FUNCTION F_Lim : INT\nVAR_INPUT result : INT; hi : INT := 100; END_VAR\n"
              "IF result > hi THEN F_Lim := hi; ELSE F_Lim := result; END_IF;\nEND_FUNCTION\n")
        h = ws.harness(fn, "F_Lim")
        self.assertIn("result1 : INT;", h)
        self.assertIn("result1 := F_Lim(result := result, hi := hi);", h)
        sc = {"steps": [{"set": {"result": 250}, "expect": {"result1": 100}},
                        {"set": {"result": 42}, "expect": {"result1": 42}}]}
        self.assertEqual(failures(ws.unit_test(fn, "F_Lim", sc)["steps"]), [])

    def test_example_valve_unit_and_mutant(self):
        res = ws.unit_test(VALVE, "FB_Valve", VALVE_SC)
        self.assertEqual(failures(res["steps"]), [])
        self.assertEqual(len(res["steps"]), 8)
        for a, b in (("alarm := TRUE;", "alarm := FALSE;"),           # 逾時不警報
                     ("qOpen := cmdOpen AND NOT alarm;", "qOpen := cmdOpen;"),  # 警報不切斷線圈
                     ("ELSIF reset THEN", "ELSIF reset OR TRUE THEN")):  # 卡住時復歸也有效
            self.assertIn(a, VALVE)
            res = ws.unit_test(VALVE.replace(a, b), "FB_Valve", VALVE_SC)
            self.assertTrue(failures(res["steps"]), b)


class Prompts(unittest.TestCase):
    def test_system_prompt_allows_fb(self):
        self.assertIn("{output}", SYSTEM_PROMPT)
        sp = system_prompt("iec")
        self.assertIn(OUTPUT_RULE, sp)
        self.assertIn("you may define FUNCTION_BLOCKs", sp)
        self.assertNotIn("exactly one complete PROGRAM", sp)
        self.assertIn("the PROGRAM comes last", sp)

    def test_pou_prompts(self):
        sysp, user = ws.pou_prompt("fb", "FB_Pump", "pump with dry-run guard", verified=TYPES + VALVE,
                                   tags_text="VAR_INPUT\n  x AT %IX0.0 : BOOL;\nEND_VAR", vendor="siemens-s7-1200")
        self.assertIn("Output exactly one complete FUNCTION_BLOCK FB_Pump ... END_FUNCTION_BLOCK", sysp)
        self.assertIn("no PROGRAM", sysp)
        self.assertIn("S7-1200", sysp)  # 平台規則照常注入
        self.assertIn("FUNCTION_BLOCK FB_Valve", user)
        self.assertNotIn("tTravel", user)  # 已驗證 FB 只給介面
        self.assertNotIn("Tag table", user)  # FB 不使用點位表
        self.assertIn("Requirement for FUNCTION_BLOCK FB_Pump:", user)
        sysp, user = ws.pou_prompt("program", "Main", "tank", verified=VALVE, tags_text="VAR_INPUT\n x : BOOL;\nEND_VAR")
        self.assertIn("Output exactly one complete PROGRAM Main", sysp)
        self.assertIn("never redefine, copy or rewrite them", sysp)
        self.assertIn("Tag table (declare these exactly)", user)

    def test_extract_st_unfenced(self):
        txt = "Here you go:\n" + LATCH + USE + "\nHope it helps."
        out = extract_st(txt)
        self.assertIn("FUNCTION_BLOCK FB_Latch", out)
        self.assertTrue(out.rstrip().endswith("END_PROGRAM"))
        self.assertIn("END_FUNCTION_BLOCK", extract_st("Sure:\n" + LATCH, "fb"))
        with self.assertRaisesRegex(STError, "truncated"):
            extract_st("FUNCTION_BLOCK FB_X\nVAR_INPUT a : BOOL;", "fb")
        with self.assertRaisesRegex(STError, "no ST code"):
            extract_st("I cannot help with that.")

    def test_extract_multiple_fences(self):
        txt = f"FB:\n```st\n{LATCH}```\nMain:\n```st\n{USE}```\n"
        out = extract_st(txt)
        self.assertIn("FUNCTION_BLOCK FB_Latch", out)
        self.assertIn("END_PROGRAM", out)
        self.assertEqual(_st(out), [])
        one = f"```st\n{USE}```\nor shorter:\n```st\nm := l.q;\n```"
        self.assertEqual(extract_st(one), USE)  # 第一個區塊已完整 → 照舊只取第一個

    def test_single_shot_without_program_is_error(self):
        prov = Scripted([LATCH, LATCH + USE])
        code, issues, rounds = generate_checked(prov, "latch motor")
        self.assertEqual(rounds, 1)
        self.assertIn("has no PROGRAM ... END_PROGRAM (it only defined: FB FB_Latch)", prov.calls[1][1])
        self.assertEqual([i for i in issues if i.severity == "error"], [])
        # 沒有 PROGRAM 的片段:虛擬 PLC 可以模擬,但無法匯出 → 產生時是 error(2026-12-19 起;原本交給 check、不回饋)
        prov = Scripted(["x := TRUE;"])
        _, issues, _ = generate_checked(prov, "x", max_rounds=0)
        self.assertTrue(any("has no PROGRAM <name> ... END_PROGRAM wrapper" in i.msg and i.severity == "error" for i in issues))
        self.assertFalse(any("it only defined" in i.msg for i in issues))

    def test_mock_single_shot_unchanged(self):
        out = Mock().complete(system_prompt("iec"), "Requirement:\nstart stop")
        self.assertIn("PROGRAM Main", out)
        self.assertNotIn("FUNCTION_BLOCK", out)
        code, issues, rounds = generate_checked(Mock(), "start stop motor")
        self.assertEqual(rounds, 1)
        self.assertFalse([i for i in issues if i.severity == "error"])


class GeneratePou(unittest.TestCase):
    def test_repair_round_for_fb(self):
        bad = LATCH.replace("NOT r;", "NOT rr;")
        prov = Scripted([bad, LATCH])
        code, issues, rounds, res = ws.generate_pou(prov, "fb", "FB_Latch", "latch", scenario=LATCH_SC)
        self.assertEqual(rounds, 1)
        self.assertEqual(code, LATCH)
        self.assertEqual(failures(res["steps"]), [])
        self.assertIn("rr", prov.calls[1][1])
        self.assertIn("output the complete corrected FUNCTION_BLOCK", prov.calls[1][1])

    def test_unit_scenario_failure_is_fed_back(self):
        wrong = LATCH.replace("q := (s OR q) AND NOT r;", "q := s AND NOT r;")  # 沒有自保持
        prov = Scripted([wrong, LATCH])
        code, issues, rounds, res = ws.generate_pou(prov, "fb", "FB_Latch", "latch", scenario=LATCH_SC)
        self.assertEqual(rounds, 1)
        self.assertIn("scenario step #2: q expected True", prov.calls[1][1])

    def test_missing_target_and_extra_program(self):
        prov = Scripted([USE, LATCH + USE])
        code, issues, rounds, _ = ws.generate_pou(prov, "fb", "FB_Latch", "latch")
        self.assertIn("must define FUNCTION_BLOCK FB_Latch", prov.calls[1][1])
        self.assertEqual(rounds, 1)
        self.assertNotIn("PROGRAM", code)  # 多寫的 PROGRAM 被丟掉
        self.assertTrue(any("the PROGRAM was discarded" in i.msg for i in issues))

    def test_program_keeps_verified_fb(self):
        """組裝主程式時 LLM 重寫已驗證的 FB → 保留已驗證版本(警告),回傳程式碼只有 PROGRAM。"""
        rewritten = LATCH.replace("q := (s OR q) AND NOT r;", "q := s;")
        prov = Scripted([rewritten + USE])
        code, issues, rounds, res = ws.generate_pou(prov, "program", "Main", "motor", verified=LATCH,
                                                    scenario={"steps": [{"set": {"a": True}, "expect": {"m": True}},
                                                                        {"set": {"a": False}, "expect": {"m": True}}]})
        self.assertEqual(code, USE)
        self.assertEqual(rounds, 0)
        self.assertTrue(any("redefined verified FUNCTION_BLOCK FB_Latch" in i.msg for i in issues))
        self.assertEqual(failures(res["steps"]), [])  # 情境用的是已驗證(有自保持)的版本
        self.assertIn("FUNCTION_BLOCK FB_Latch", prov.calls[0][1])
        self.assertNotIn("VAR n : INT", prov.calls[0][1])

    def test_helper_fb_from_llm_is_kept(self):
        helper = LATCH.replace("FB_Latch", "FB_Helper")
        prov = Scripted([helper + USE.replace("FB_Latch", "FB_Helper")])
        code, issues, _, _ = ws.generate_pou(prov, "program", "Main", "motor")
        self.assertIn("FUNCTION_BLOCK FB_Helper", code)
        self.assertEqual([i for i in issues if i.severity == "error"], [])

    def test_errors_in_verified_part_are_labelled(self):
        prov = Scripted([USE])
        bad_lib = LATCH.replace("NOT r;", "NOT rr;")
        _, issues, _, _ = ws.generate_pou(prov, "program", "Main", "m", verified=bad_lib, max_rounds=0)
        self.assertTrue(any(i.msg.startswith("(in the verified POUs, line 6)") for i in issues), issues)


class Workspace(unittest.TestCase):
    def test_given_codes(self):
        pous = [{"kind": "type", "name": "E_Tank", "code": TYPES},
                {"kind": "fb", "name": "FB_Valve", "code": VALVE, "scenario": VALVE_SC},
                {"kind": "program", "name": "Main", "code": MAIN, "scenario": MAIN_SC}]
        events = []
        res = ws.generate_workspace(None, pous, vendor="siemens-s7-1200", on_event=events.append)
        self.assertTrue(res["ok"])
        self.assertEqual(res["code"], ws.merge([TYPES, VALVE, MAIN]))
        self.assertEqual([e["type"] for e in events], ["pou_start", "pou_done"] * 3)
        self.assertEqual(res["pous"][2]["scenario"]["coverage"]["percent"], 100.0)
        self.assertFalse([i for i in res["issues"] if i.severity == "error"])

    def test_llm_flow_and_stop_on_failure(self):
        prov = Scripted([LATCH, USE])
        res = ws.generate_workspace(prov, [{"kind": "fb", "name": "FB_Latch", "requirement": "latch", "scenario": LATCH_SC},
                                           {"kind": "program", "name": "Main", "requirement": "motor"}])
        self.assertTrue(res["ok"])
        self.assertEqual(res["code"], LATCH + "\n" + USE)
        self.assertIn("FUNCTION_BLOCK FB_Latch", prov.calls[1][1])  # 主程式 prompt 有已驗證 FB 介面
        wrong = LATCH.replace("q := (s OR q) AND NOT r;", "q := s;")
        prov = Scripted([wrong, wrong, USE])
        res = ws.generate_workspace(prov, [{"kind": "fb", "name": "FB_Latch", "requirement": "latch", "scenario": LATCH_SC},
                                           {"kind": "program", "name": "Main", "requirement": "motor"}], max_rounds=1)
        self.assertFalse(res["ok"])
        self.assertEqual(res["failed"], "FB_Latch")
        self.assertIsNone(res["code"])
        self.assertEqual(len(prov.calls), 2)  # 主程式沒有產生
        with self.assertRaisesRegex(STError, "needs an LLM provider"):
            ws.generate_workspace(None, [{"kind": "fb", "name": "F", "requirement": "x"}])

    def test_llm_example_file(self):
        """tank_llm.json:TYPE 給檔案、FB / 主程式給需求;流程測試(腳本回覆 = 範例程式,非 LLM 評測)。"""
        spec, pous = ws.load_workspace(os.path.join(WS, "tank_llm.json"))
        self.assertEqual([p["kind"] for p in ws.plan_check(pous)], ["type", "fb", "program"])
        with self.assertRaisesRegex(STError, "FB_Valve needs an LLM provider"):
            ws.generate_workspace(None, pous)
        prov = Scripted([VALVE, MAIN])
        res = ws.generate_workspace(prov, pous, vendor=spec["profile"])
        self.assertTrue(res["ok"], res["issues"])
        self.assertIn("E_Tank : (IDLE := 0", prov.calls[0][1])  # FB 的 prompt 也看得到已驗證 TYPE
        self.assertIn("travelTime : TIME := T#5s;", prov.calls[1][1])  # 主程式 prompt 有 FB_Valve 介面
        self.assertNotIn("tTravel", prov.calls[1][1])
        self.assertEqual(res["code"], ws.merge([TYPES, VALVE, MAIN]))

    def test_mock_workspace(self):
        res = ws.generate_workspace(Mock(), [
            {"kind": "fb", "name": "FB_Motor", "requirement": "latch", "scenario": {"steps": [{"set": {"start": True}, "expect": {"q": True}}]}},
            {"kind": "function", "name": "F_Pass", "requirement": "pass"},
            {"kind": "program", "name": "Cell", "requirement": "motor"}])
        self.assertTrue(res["ok"], res["issues"])
        self.assertEqual([c["name"] for c in ws.split(res["code"])], ["FB_Motor", "F_Pass", "Cell"])
        self.assertIn("fb_motor_1 : FB_Motor;", res["code"])
        self.assertEqual(res["pous"][2]["rounds"], 1)  # mock 主程式初稿故意缺宣告 → 修正 1 輪

    def test_plan_check(self):
        ok = {"kind": "fb", "name": "A", "requirement": "x"}
        cases = [([], "non-empty"),
                 ([{"kind": "program", "name": "M", "requirement": "x"}, ok], "must be the last"),
                 ([{"kind": "program", "name": "M", "requirement": "x"}, {"kind": "program", "name": "N", "requirement": "x"}],
                  "only one PROGRAM"),
                 ([ok, dict(ok)], "duplicate POU name A"),
                 ([{"kind": "fb", "name": "1bad", "requirement": "x"}], "not a valid identifier"),
                 ([{"kind": "fb", "name": "A"}], "give \"code\""),
                 ([{"kind": "type", "name": "T", "requirement": "x"}], "TYPE must be given as"),
                 ([{"kind": "class", "name": "A", "requirement": "x"}], "unknown POU kind"),
                 ([{"kind": "fb", "name": "A", "requirement": "x", "inputs": 1}], "unknown field")]
        for pous, msg in cases:
            with self.assertRaisesRegex(STError, msg):
                ws.plan_check(pous)
        self.assertEqual(ws.plan_check([{"kind": "program", "requirement": "x"}])[0]["name"], "Main")


class Cli(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_workspace_example(self):
        code, out, err = self.run_cli("workspace", os.path.join(WS, "tank_ws.json"))
        self.assertEqual(code, 0, err)
        self.assertEqual(out, ws.merge([TYPES, VALVE, MAIN]))
        self.assertIn("[2/3] ✔ FUNCTION_BLOCK FB_Valve(既有程式)· check 0 error / 0 warning · 單元情境 PASS 8/8", err)
        self.assertIn("[3/3] ✔ PROGRAM Main(既有程式)· check 0 error / 0 warning · 整合情境 PASS 6/6 · CASE 4/4(100%)", err)
        self.assertIn("工作區完成:3 個 POU 已驗證", err)

    def test_workspace_json_outdir_and_failure(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = self.run_cli("workspace", os.path.join(WS, "tank_ws.json"), "--json", "--out-dir", d)
            self.assertEqual(code, 0)
            j = json.loads(out)
            self.assertTrue(j["ok"])
            self.assertEqual([p["name"] for p in j["pous"]], ["E_Tank", "FB_Valve", "Main"])
            self.assertTrue(j["pous"][1]["scenario"]["passed"])
            self.assertEqual(sorted(os.listdir(d)), ["E_Tank.st", "FB_Valve.st", "Main.st"])
            # FB 單元情境不符 → 中止,主程式不驗證
            with open(os.path.join(d, "bad.st"), "w", encoding="utf-8") as f:
                f.write(VALVE.replace("alarm := TRUE;", "alarm := FALSE;"))
            spec = {"pous": [{"kind": "type", "name": "E_Tank", "file": os.path.join(WS, "types.st")},
                             {"kind": "fb", "name": "FB_Valve", "file": "bad.st",
                              "scenario": os.path.join(WS, "fb_valve.unit.json")},
                             {"kind": "program", "name": "Main", "file": os.path.join(WS, "main.st")}]}
            with open(os.path.join(d, "ws.json"), "w", encoding="utf-8") as f:
                json.dump(spec, f)
            code, out, err = self.run_cli("workspace", os.path.join(d, "ws.json"))
            self.assertEqual(code, 1)
            self.assertIn("✘ FUNCTION_BLOCK FB_Valve", err)
            self.assertIn("工作區中止:FB_Valve 驗證未通過", err)
            self.assertEqual(out, "")

    def test_merge_and_test_pou(self):
        code, out, err = self.run_cli("merge", os.path.join(WS, "main.st"), os.path.join(WS, "fb_valve.st"),
                                      os.path.join(WS, "types.st"))
        self.assertEqual(code, 0, err)
        self.assertEqual(out, ws.merge([TYPES, VALVE, MAIN]))
        code, _, err = self.run_cli("merge", os.path.join(WS, "fb_valve.st"), os.path.join(WS, "fb_valve.st"))
        self.assertEqual(code, 1)
        self.assertIn("defined in both", err)
        code, out, _ = self.run_cli("test", os.path.join(WS, "fb_valve.st"), os.path.join(WS, "fb_valve.unit.json"),
                                    "--pou", "FB_Valve")
        self.assertEqual((code, out.strip()), (0, "PASS"))
        code, _, err = self.run_cli("test", os.path.join(WS, "fb_valve.st"), os.path.join(WS, "fb_valve.unit.json"),
                                    "--pou", "FB_Nope")
        self.assertEqual(code, 1)
        self.assertIn("no FUNCTION_BLOCK / FUNCTION named FB_Nope", err)

    def test_mock_workspace_cli(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ws.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"pous": [{"kind": "fb", "name": "FB_A", "requirement": "latch"},
                                    {"kind": "program", "requirement": "motor"}]}, f)
            code, out, err = self.run_cli("workspace", p, "--provider", "mock")
            self.assertEqual(code, 0, err)
            self.assertIn("(LLM 產生)", err)
            self.assertIn("fb_a_1();", out)


class Web(unittest.TestCase):
    def setUp(self):
        self.state = State()

    def post(self, path, payload):
        return handle("POST", path, payload, self.state)

    def test_merge_and_unit_test(self):
        st, r = self.post("/api/workspace/merge", {"pous": [{"name": "main", "code": MAIN}, {"name": "valve", "code": VALVE},
                                                            {"name": "types", "code": TYPES}], "profile": "iec"})
        self.assertEqual(st, 200, r)
        self.assertEqual([p["kind"] for p in r["pous"]], ["type", "fb", "program"])
        self.assertIn("travelTime", r["pous"][1]["interface"])
        self.assertEqual([i for i in r["issues"] if i["severity"] == "error"], [])
        st, r = self.post("/api/workspace/merge", {"pous": [{"name": "a", "code": VALVE}, {"name": "b", "code": VALVE}]})
        self.assertEqual(st, 400)
        self.assertIn("defined in both a and b", r["error"])
        st, r = self.post("/api/test", {"code": VALVE, "scenario": VALVE_SC, "pou": "FB_Valve"})
        self.assertEqual(st, 200, r)
        self.assertTrue(r["passed"])

    def test_generate_single_pou(self):
        st, r = self.post("/api/generate", {"provider": "mock", "requirement": "latch", "pou_kind": "fb",
                                            "pou_name": "FB_Motor"})
        self.assertEqual(st, 200, r)
        self.assertEqual((r["pou_kind"], r["pou_name"], r["rounds"]), ("fb", "FB_Motor", 0))
        self.assertIn("FUNCTION_BLOCK FB_Motor", r["code"])
        st, r2 = self.post("/api/generate", {"provider": "mock", "requirement": "motor", "pou_kind": "program",
                                             "verified": r["code"]})
        self.assertEqual(st, 200, r2)
        self.assertIn("fb_motor_1 : FB_Motor;", r2["code"])
        self.assertNotIn("FUNCTION_BLOCK", r2["code"])
        st, r3 = self.post("/api/generate", {"provider": "mock", "requirement": "x", "pou_kind": "fb", "pou_name": "1x"})
        self.assertEqual(st, 400)

    def test_workspace_generate(self):
        st, r = self.post("/api/workspace/generate", {
            "provider": "mock", "profile": "siemens-s7-1200",
            "pous": [{"kind": "type", "name": "E_Tank", "code": TYPES},
                     {"kind": "fb", "name": "FB_Valve", "code": VALVE, "scenario": VALVE_SC},
                     {"kind": "fb", "name": "FB_Aux", "requirement": "latch"},
                     {"kind": "program", "name": "Main", "code": MAIN, "scenario": MAIN_SC}]})
        self.assertEqual(st, 200, r)
        self.assertTrue(r["ok"])
        self.assertEqual([p["source"] for p in r["pous"]], ["given", "given", "llm", "given"])
        self.assertTrue(r["pous"][1]["scenario"]["passed"])
        self.assertIn("FUNCTION_BLOCK FB_Aux", r["code"])
        st, r = self.post("/api/workspace/generate", {"pous": [{"kind": "program", "name": "Main", "code": MAIN}]})
        self.assertEqual(st, 200)
        self.assertFalse(r["ok"])  # 缺 E_Tank / FB_Valve → 主程式 check 有 error
        self.assertEqual(r["failed"], "Main")


if __name__ == "__main__":
    unittest.main()
