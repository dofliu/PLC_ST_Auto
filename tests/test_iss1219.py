"""2026-12-19 使用者實測回報:LLM 漏寫 `PROGRAM <名稱>` 標頭卻靜默通過檢查。

gpt-5.4-mini 題庫有 6 題(BM-02、03、07、09、24、28)輸出 `(* ASSUMPTIONS … *)` → VAR 區 → 本體 → END_PROGRAM,
就是沒有 `PROGRAM <名稱>`。parse / check 都通過(0 error),修正迴圈沒有回饋,最後匯出 PLCopen 才失敗
(評測歸在「PLCopen 未通過」)。修正:
- 解析器:有 END_PROGRAM 沒有 PROGRAM 標頭、或有標頭沒有 END_PROGRAM → 語法錯誤(行號、怎麼改)→ check 與修正迴圈都看得到;
- 產生流程:回答完全沒有 PROGRAM(只有 VAR + 敘述的片段)→ error 回饋 LLM(片段仍可在虛擬 PLC 模擬,但無法匯出);
- 誤報稽核:repo 內 106 支 .st 與 203 段既有真實 LLM 輸出 0 次命中(稽核方式見 docs/test_report_ISS1219.md)。
另外把使用者撰寫並實測的多軸工作區 `examples/multiaxis/lift4_llm.json` 收進 repo(以腳本回覆做流程測試,非 LLM 評測)。
"""
import os
import sys
import unittest

from plc_st.benchmark import load_tasks, validate_source
from plc_st.checker import check
from plc_st.export import export
from plc_st.llm import Provider, generate_checked
from plc_st import VirtualPLC
import plc_st.workspace as ws

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MA = os.path.join(ROOT, "examples", "multiaxis")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_e8a import Scripted  # noqa: E402

GOOD = """(* ASSUMPTIONS:
   - stop is wired NC: stop = FALSE while pressed or when the wire is broken.
*)
PROGRAM Motor
VAR_INPUT
  start : BOOL;
  stop : BOOL;   (* the program stops when stop is FALSE *)
END_VAR
VAR_OUTPUT
  motor : BOOL;
END_VAR
IF start AND stop THEN motor := TRUE; END_IF;
IF NOT stop THEN motor := FALSE; END_IF;
END_PROGRAM
"""
# 使用者回報的寫法:註解裡出現 program 一字,但沒有 PROGRAM <名稱> 標頭
NO_HEADER = GOOD.replace("PROGRAM Motor\n", "").replace("(* ASSUMPTIONS:", "(* motor program\n   ASSUMPTIONS:")
NO_END = GOOD.replace("END_PROGRAM\n", "")


def errors(src):
    return [i for i in check(src) if i.severity == "error"]


class HeaderRules(unittest.TestCase):
    def test_end_program_without_header_is_error(self):
        errs = errors(NO_HEADER)
        self.assertEqual(len(errs), 1)
        end_line = NO_HEADER.splitlines().index("END_PROGRAM") + 1
        self.assertEqual(errs[0].line, end_line)
        self.assertIn("END_PROGRAM without a PROGRAM header", errs[0].msg)
        self.assertIn("'PROGRAM <name>' before its first VAR block", errs[0].msg)
        for vendor in ("iec", "siemens-s7-1200", "rockwell"):
            self.assertTrue(errors(NO_HEADER) and [i for i in check(NO_HEADER, vendor) if i.severity == "error"], vendor)

    def test_header_without_end_program_is_error(self):
        errs = errors(NO_END)
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0].line, NO_END.splitlines().index("PROGRAM Motor") + 1)
        self.assertIn("PROGRAM Motor has no END_PROGRAM", errs[0].msg)

    def test_complete_program_and_bare_snippet_unchanged(self):
        self.assertEqual(errors(GOOD), [])
        export(GOOD, "plcopen")
        snippet = "VAR x : INT; END_VAR\nx := x + 1;\n"      # 片段:虛擬 PLC 照常可模擬
        self.assertEqual(errors(snippet), [])
        plc = VirtualPLC(snippet)
        plc.scan(3)
        self.assertEqual(plc.get("x"), 3)

    def test_benchmark_now_fails_at_check(self):
        """題庫驗證:原本只在 PLCopen 匯出失敗,現在 check 就有 error(評測歸類變成 check error)。"""
        task = [t for t in load_tasks() if t.id == "BM-02"][0]
        ref = task.reference
        bad = "\n".join(ln for ln in ref.splitlines() if not ln.startswith("PROGRAM "))
        self.assertNotEqual(bad, ref)
        r = validate_source(task, bad, xsd=False)
        self.assertFalse(r["passed"])
        self.assertTrue(any("without a PROGRAM header" in c for c in r["check"]), r["check"])
        self.assertTrue(validate_source(task, ref, xsd=False)["passed"])


class RepairLoop(unittest.TestCase):
    def test_missing_header_is_fed_back_and_fixed(self):
        prov = Scripted([NO_HEADER, GOOD])
        code, issues, rounds = generate_checked(prov, "motor start / stop")
        self.assertEqual(rounds, 1)
        self.assertIn("END_PROGRAM without a PROGRAM header", prov.calls[1][1])
        self.assertEqual([i for i in issues if i.severity == "error"], [])
        self.assertIn("PROGRAM Motor", code)
        export(code, "plcopen")

    def test_bare_answer_is_fed_back(self):
        body = GOOD.split("PROGRAM Motor\n")[1].replace("END_PROGRAM\n", "")
        prov = Scripted([body, GOOD])
        code, issues, rounds = generate_checked(prov, "motor start / stop")
        self.assertEqual(rounds, 1)
        self.assertIn("has no PROGRAM <name> ... END_PROGRAM wrapper", prov.calls[1][1])
        self.assertEqual([i for i in issues if i.severity == "error"], [])

    def test_workspace_program_pou(self):
        fb = "FUNCTION_BLOCK FB_L\nVAR_INPUT s : BOOL; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\nq := s;\nEND_FUNCTION_BLOCK\n"
        main_ok = "PROGRAM Cell\nVAR_INPUT a : BOOL; END_VAR\nVAR l : FB_L; b : BOOL; END_VAR\nl(s := a);\nb := l.q;\nEND_PROGRAM\n"
        main_bad = main_ok.replace("PROGRAM Cell\n", "")
        prov = Scripted([fb, main_bad, main_ok])
        res = ws.generate_workspace(prov, [{"kind": "fb", "name": "FB_L", "requirement": "x"},
                                           {"kind": "program", "name": "Cell", "requirement": "y"}])
        self.assertTrue(res["ok"], res["issues"])
        self.assertEqual(res["pous"][1]["rounds"], 1)
        # 工作區的 PROGRAM 分頁原本就檢查 POU 標頭(訊息不同),不受這個缺陷影響;修正迴圈照樣補上
        self.assertIn("the answer must define PROGRAM Cell ... END_PROGRAM", prov.calls[2][1])


class Lift4LlmWorkspace(unittest.TestCase):
    """使用者撰寫的 lift4_llm.json:TYPE 用檔案,FB_Axis / Lift4 由 LLM 依需求產生(這裡以範例程式當腳本回覆做流程測試)。"""

    def test_load_and_flow(self):
        spec, pous = ws.load_workspace(os.path.join(MA, "lift4_llm.json"))
        self.assertEqual([(p["kind"], p["name"]) for p in ws.plan_check(pous)],
                         [("type", "E_AxisState"), ("fb", "FB_Axis"), ("program", "Lift4")])
        self.assertEqual(spec["profile"], "siemens-s7-1200")
        self.assertTrue(spec.get("tags"))
        fb = pous[1]["requirement"]
        for s in ("E_AxisState", "StepTimeout : TIME := T#2s", "Watchdog TON called EVERY scan OUTSIDE CASE/IF"):
            self.assertIn(s, fb)
        self.assertIn("Declare ALL 52 I/O points", pous[2]["requirement"])
        self.assertIn("ASSUMPTIONS", pous[2]["requirement"])

        def read(n):
            with open(os.path.join(MA, n), encoding="utf-8") as f:
                return f.read()
        prov = Scripted([read("fb_axis.st"), read("main.st")])
        res = ws.generate_workspace(prov, pous, tags_text=spec["tags"], vendor=spec["profile"])
        self.assertTrue(res["ok"], res["issues"])
        self.assertEqual(len(prov.calls), 2)
        self.assertIn("E_AxisState", prov.calls[0][1])                 # FB 的 prompt 看得到已驗證的 TYPE
        self.assertIn("FB_Axis", prov.calls[1][1])                     # 主程式 prompt 有 FB_Axis 介面
        self.assertIn("AI_Load", prov.calls[1][1])                     # 主程式 prompt 有點位表
        self.assertEqual(res["code"], read("lift4.st"))                # 合併結果 = 既有程式版工作區


if __name__ == "__main__":
    unittest.main()
