"""C4:實務題庫併入 `eval`(14 → 44 題)、API 失敗記為 ERROR 而非 FAIL。不呼叫真實 LLM。"""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

from plc_st import llm, llm_eval
from plc_st.benchmark import load_tasks
from plc_st.cli import main
from plc_st.lexer import STError
from plc_st.llm import LLMError, get_provider, http_post_json
from plc_st.llm_eval import main_eval, report_md, run_case, run_eval, select_cases, summarize

sys.path.insert(0, os.path.dirname(__file__))
from _env import no_api_keys  # noqa: E402

REF = {t.id: t for t in load_tasks()}
try:
    import lxml  # noqa: F401
    HAVE_LXML = True
except ImportError:
    HAVE_LXML = False


def by_id(cid):
    return next(c for c in select_cases("all") if c.id == cid)


class Fixed:
    """每次都回傳同一段程式的假 provider,並記錄收到的 prompt。"""
    name = "openai"

    def __init__(self, code, model="fake"):
        self.code, self.model, self.prompts = code, model, []

    def complete(self, system, user):
        self.prompts.append(user)
        return f"```st\n{self.code}\n```"


class Sequence(Fixed):
    def __init__(self, codes):
        super().__init__(codes[0])
        self.codes = list(codes)

    def complete(self, system, user):
        self.prompts.append(user)
        return f"```st\n{self.codes.pop(0) if len(self.codes) > 1 else self.codes[0]}\n```"


class Reference(Fixed):
    """依目前案例回傳題庫參考解。"""

    def __init__(self):
        super().__init__("", "reference")
        self.current = None

    def complete(self, system, user):
        self.prompts.append(user)
        return f"```st\n{REF[self.current].reference}\n```"


class SuiteSelection(unittest.TestCase):
    def test_44_cases_in_two_suites(self):
        self.assertEqual(len(select_cases("all")), 44)
        self.assertEqual([c.id for c in select_cases("tc")], [f"TC-{i:02d}" for i in range(1, 15)])
        self.assertEqual([c.id for c in select_cases("bench")], [f"BM-{i:02d}" for i in range(1, 31)])
        self.assertEqual({c.suite for c in select_cases("bench")}, {"bench"})

    def test_filter_by_ids_and_unknown_suite(self):
        self.assertEqual([c.id for c in select_cases("all", ["bm-03", "TC-01"])], ["TC-01", "BM-03"])
        self.assertEqual(select_cases("tc", ["BM-03"]), [])
        with self.assertRaises(STError):
            select_cases("nope")

    def test_bench_titles_come_from_task_json(self):
        self.assertEqual(by_id("BM-03").title, REF["BM-03"].title)


class BenchCasesWithReference(unittest.TestCase):
    def test_all_30_reference_solutions_pass_first_try(self):
        for c in select_cases("bench"):
            with self.subTest(case=c.id):
                p = Reference()
                p.current = c.id
                r = run_case(c, p)
                self.assertEqual(r["status"], "PASS", (r.get("checks"), r.get("error"), r.get("info")))
                self.assertTrue(r["first_try"])
                self.assertEqual(len(p.prompts), 1)
                self.assertEqual(set(r["checks"]), {"points_match", "check_clean", "scenario_pass",
                                                    "safety_invariants", "plcopen_xsd", "exports_ge_3"})

    def test_prompt_has_requirement_and_tag_table_but_not_scenario(self):
        t = REF["BM-02"]
        p = Fixed(t.reference)
        run_case(by_id("BM-02"), p)
        user = p.prompts[0]
        self.assertIn("Tag table (declare these exactly):", user)
        self.assertIn("fwd_btn : BOOL; (* 正轉按鈕 *)", user)
        self.assertIn(t.requirement.splitlines()[0], user)
        # 情境(含不變式)是盲測:步驟名稱與不變式運算式都不能出現在 prompt
        spec = json.loads(t.scenario)
        for inv in spec["invariants"]:
            self.assertNotIn(inv["expr"], user)
        self.assertNotIn("持續按住,2 秒後才啟動逆轉", user)


class BenchCasesCatchBadPrograms(unittest.TestCase):
    def run_bad(self, cid, code, max_rounds=0):
        p = Fixed(code)
        return run_case(by_id(cid), p, max_rounds=max_rounds), p

    def test_interlock_violation_is_flagged_as_safety(self):
        bad = REF["BM-02"].reference.replace("ELSIF NOT fwd AND NOT rev AND NOT wait_lamp THEN",
                                             "ELSE").replace("ELSIF rev_btn AND NOT fwd_btn THEN", "END_IF;\n  IF rev_btn THEN")
        r, _ = self.run_bad("BM-02", bad)
        self.assertEqual(r["status"], "FAIL")
        self.assertFalse(r["checks"]["safety_invariants"])
        self.assertFalse(r["checks"]["scenario_pass"])
        self.assertTrue(r["info"]["invariants"])
        self.assertIn("正逆轉互鎖", r["info"]["invariants"][0])

    def test_renamed_point_fails_points_match(self):
        bad = REF["BM-02"].reference.replace("wait_lamp", "wait_led")
        r, _ = self.run_bad("BM-02", bad)
        self.assertEqual(r["status"], "FAIL")
        self.assertFalse(r["checks"]["points_match"])
        self.assertIn("wait_lamp: 未宣告", r["info"]["points"])

    def test_wrong_point_type_fails_points_match(self):
        src = REF["BM-30"].reference
        self.assertIn("run_h : DINT", src)
        r, _ = self.run_bad("BM-30", src.replace("run_h : DINT", "run_h : LINT"))
        self.assertFalse(r["checks"]["points_match"])

    def test_checker_error_fails_and_is_repaired_with_check_feedback_only(self):
        good = REF["BM-01"].reference
        broken = good.replace("END_PROGRAM", "ghost := TRUE;\nEND_PROGRAM")
        r, _ = self.run_bad("BM-01", broken)
        self.assertEqual(r["status"], "FAIL")
        self.assertFalse(r["checks"]["check_clean"])
        self.assertTrue(r["final_errors"])
        p = Sequence([broken, good])
        r = run_case(by_id("BM-01"), p, max_rounds=2)
        self.assertEqual((r["status"], r["rounds"], r["first_try"]), ("PASS", 1, False))
        self.assertIn("ghost", p.prompts[1])

    def test_scenario_failure_is_not_fed_back(self):
        # 只有情境不符(無 check error)→ 不會觸發修正輪,只呼叫 1 次 API
        bad = REF["BM-02"].reference.replace("PT := T#2s", "PT := T#5s")
        r, p = self.run_bad("BM-02", bad, max_rounds=2)
        self.assertEqual(r["status"], "FAIL")
        self.assertFalse(r["checks"]["scenario_pass"])
        self.assertTrue(r["checks"]["check_clean"])
        self.assertEqual(len(p.prompts), 1)

    def test_one_scan_late_is_fail_but_diagnosed(self):
        # 啟動延後 1 個掃描週期才輸出:判定仍是 FAIL(判定條件不因產出放寬),但標記「僅晚 1 週期」
        late = REF["BM-01"].reference.replace(
            "END_VAR\n\n(* 故障栓鎖", "END_VAR\nVAR\n  want_run : BOOL;\nEND_VAR\n\n(* 故障栓鎖").replace(
            "ELSIF start THEN\n  motor := TRUE;\nEND_IF;",
            "ELSIF want_run THEN\n  motor := TRUE;\nEND_IF;\nIF start AND NOT stop AND NOT fault_lamp THEN\n"
            "  want_run := TRUE;\nEND_IF;").replace("  motor := FALSE;\nELSIF want_run", "  motor := FALSE;\n  want_run := FALSE;\nELSIF want_run")
        self.assertIn("want_run := FALSE", late)
        r, _ = self.run_bad("BM-01", late)
        self.assertEqual(r["status"], "FAIL")
        self.assertFalse(r["checks"]["scenario_pass"])
        self.assertTrue(r["info"]["late_only"])
        self.assertTrue(all(m.endswith("[晚 1 週期即符合]") for m in r["info"]["scenario"]))
        md = report_md([{"model": "fake", "provider": "x", "repeat": 1, "max_rounds": 0,
                         "runs": [dict(r, suite="bench", run=1)]}])
        self.assertIn("| `fake` | 0 | 0 | 1 | 1 | 0 | 0 | 0 | 0 |", md)

    def test_logic_error_is_not_late_only(self):
        r, _ = self.run_bad("BM-01", REF["BM-01"].reference.replace("IF stop OR fault_lamp THEN", "IF fault_lamp THEN"))
        self.assertFalse(r["checks"]["safety_invariants"])
        self.assertFalse(r["info"]["late_only"])

    def test_plcopen_xsd_failure_counts(self):
        # 未裝 lxml 的環境(例:CI 以外的 Python 3.11)評測會略過 XSD;這裡要測的是「XSD 失敗會判 FAIL」,所以固定為可驗證
        with mock.patch("plc_st.benchmark.validate_plcopen", return_value=["line 1: bad"]), \
                mock.patch.object(llm_eval, "_xsd_available", return_value=True):
            r, _ = self.run_bad("BM-01", REF["BM-01"].reference)
        self.assertEqual(r["status"], "FAIL")
        self.assertFalse(r["checks"]["plcopen_xsd"])

    def test_no_st_in_answer_is_fail(self):
        class Talk(Fixed):
            def complete(self, system, user):
                return "抱歉,我無法回答。"
        r = run_case(by_id("BM-01"), Talk(""), max_rounds=0)
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("no ST code", r["error"])


class ApiFailureIsError(unittest.TestCase):
    def test_http_error_detail_and_llmerror(self):
        body = json.dumps({"error": {"code": 402, "message": "Your prepayment credits are depleted. Please top up."}})
        err = urllib.error.HTTPError("https://x", 402, "Payment Required", {}, io.BytesIO(body.encode()))
        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(LLMError) as cm:
                http_post_json("https://x", {}, {})
        msg = str(cm.exception)
        self.assertIn("HTTP 402 Payment Required", msg)
        self.assertIn("prepayment credits are depleted", msg)
        self.assertIsInstance(cm.exception, STError)  # 既有呼叫端(Web/CLI)照常處理

    def test_non_json_error_body_and_network_error(self):
        err = urllib.error.HTTPError("https://x", 503, "Service Unavailable", {}, io.BytesIO(b"<html>busy</html>"))
        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=err):
            with self.assertRaisesRegex(LLMError, "HTTP 503 .*busy"):
                http_post_json("https://x", {}, {})
        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=urllib.error.URLError("no route")):
            with self.assertRaisesRegex(LLMError, "no route"):
                http_post_json("https://x", {}, {})

    def test_unexpected_response_shape_is_llmerror(self):
        p = get_provider("gemini", transport=lambda u, h, pl: {"promptFeedback": {"blockReason": "OTHER"}})
        with self.assertRaises(LLMError):
            p.complete("s", "u")

    def test_api_failure_counts_as_error_not_fail(self):
        def transport(url, headers, payload):
            raise LLMError("LLM request failed: HTTP 402 Payment Required — credits depleted")
        prov = get_provider("openai", model="m", transport=transport)
        res = run_eval(prov, case_ids=["TC-01", "BM-01"], log=lambda s: None)
        self.assertEqual([r["status"] for r in res["runs"]], ["ERROR", "ERROR"])
        self.assertIn("credits depleted", res["runs"][1]["error"])
        s = summarize(res)
        self.assertEqual((s["pass"], s["errors"]), (0, 2))
        md = report_md([res])
        self.assertIn("| ERROR |", md)
        self.assertIn("| 2 |", md.split("## 分組")[0])


class EvalFoundCheckerDefects(unittest.TestCase):
    """C4 真實評測(gpt-4.1-mini)發現:合法 IEC 寫法被誤判、語法錯誤訊息讓修正迴圈改不對。"""

    def test_duration_units_are_case_insensitive_and_allow_underscores(self):
        from plc_st.checker import check
        from plc_st.interpreter import VirtualPLC
        cases = {"T#5S": 5000, "TIME#5S": 5000, "T#1H2M": 3720000, "T#5s500MS": 5500, "T#1D": 86400000,
                 "T#1.5S": 1500, "T#5_000MS": 5000, "T#-1H30M": -5400000, "t#2m30s": 150000, "T#1h_30m": 5400000}
        for lit, ms in cases.items():
            with self.subTest(lit=lit):
                src = f"PROGRAM P VAR x : TIME; END_VAR x := {lit}; END_PROGRAM"
                self.assertEqual([str(i) for i in check(src) if i.severity == "error"], [])
                plc = VirtualPLC(src)
                plc.scan(1)
                self.assertEqual(plc.get("x"), ms)
        plc = VirtualPLC("PROGRAM P VAR x : LTIME; END_VAR x := LT#5S; END_PROGRAM")
        plc.scan(1)
        self.assertEqual(plc.get("x"), 5000)

    def test_uppercase_units_in_timer_and_exports(self):
        from plc_st.export import export, validate_plcopen
        from plc_st.interpreter import VirtualPLC
        src = ("PROGRAM P VAR_INPUT go : BOOL; END_VAR VAR_OUTPUT q : BOOL; END_VAR VAR t : TON; END_VAR\n"
               "t(IN := go, PT := T#5S); q := t.Q; END_PROGRAM")
        plc = VirtualPLC(src, scan_ms=100)
        plc.set_input("go", True)
        plc.scan(50)  # 第 1 個週期開始計時,與 T#5s 相同在第 51 週期到時
        self.assertFalse(plc.get("q"))
        plc.scan(1)
        self.assertTrue(plc.get("q"))
        xml = export(src, "plcopen")
        if HAVE_LXML:
            self.assertEqual(validate_plcopen(xml), [])
        for fmt in ("scl", "l5x", "gxworks", "sysmac"):
            with self.subTest(fmt=fmt):
                self.assertTrue(export(src, fmt))

    def test_end_constant_message_points_to_end_var(self):
        from plc_st.checker import check
        src = ("PROGRAM P\nVAR CONSTANT\n  t1 : TIME := T#5s;\nEND_CONSTANT\nVAR\n  x : INT;\nEND_VAR\n"
               "IF x > 0 THEN x := 0; END_IF;\nEND_PROGRAM\n")
        errs = [i for i in check(src) if i.severity == "error"]
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0].line, 4)
        self.assertIn("END_CONSTANT is not valid", errs[0].msg)
        self.assertIn("END_VAR", errs[0].msg)

    def test_var_block_inside_body_message(self):
        from plc_st.checker import check
        src = "PROGRAM P\nVAR\n  x : INT;\nEND_VAR\nx := 1;\nVAR\n  y : INT;\nEND_VAR\ny := x;\nEND_PROGRAM\n"
        errs = [i for i in check(src) if i.severity == "error"]
        self.assertEqual(errs[0].line, 6)
        self.assertIn("unexpected keyword VAR", errs[0].msg)  # 保留原本的關鍵字
        self.assertIn("before the first statement", errs[0].msg)

    def test_var_constant_with_underscore_message(self):
        from plc_st.checker import check
        for q in ("CONSTANT", "RETAIN"):
            with self.subTest(q=q):
                src = f"PROGRAM P\nVAR\n  a : INT;\nEND_VAR\nVAR_{q}\n  k : INT := 3;\nEND_VAR\na := k;\nEND_PROGRAM\n"
                errs = [i for i in check(src) if i.severity == "error"]
                self.assertEqual(errs[0].line, 5)
                self.assertIn(f"VAR_{q} is not a valid section; write VAR {q}", errs[0].msg)
        ok = "PROGRAM P\nVAR\n  var_retain_x : INT;\nEND_VAR\nvar_retain_x := 1;\nEND_PROGRAM\n"
        self.assertEqual([i for i in check(ok) if i.severity == "error"], [])  # 變數名稱剛好以 var_ 開頭不受影響

    def test_scl_begin_message(self):
        from plc_st.checker import check
        src = "PROGRAM P\nVAR\n  a : INT;\nEND_VAR\nBEGIN\na := 1;\nEND_PROGRAM\n"
        errs = [i for i in check(src) if i.severity == "error"]
        self.assertEqual(errs[0].line, 5)
        self.assertIn("BEGIN is Siemens SCL source syntax", errs[0].msg)
        ok = "PROGRAM P\nVAR\n  begin : BOOL;\nEND_VAR\nbegin := TRUE;\nEND_PROGRAM\n"
        self.assertEqual([i for i in check(ok) if i.severity == "error"], [])  # 變數名稱 begin 仍合法
        bad = "PROGRAM P\nVAR\n  a : INT;\nEND_VAR\na\nEND_PROGRAM\n"
        self.assertIn("expected := or ( after a", [i for i in check(bad) if i.severity == "error"][0].msg)

    def test_identifiers_starting_with_end_are_still_legal(self):
        from plc_st.checker import check
        from plc_st.interpreter import VirtualPLC
        src = ("PROGRAM P\nVAR\n  end_pos : INT;\n  end_a, end_b : BOOL;\n  end_x AT %MW10 : INT;\nEND_VAR\n"
               "end_pos := 1; end_a := TRUE;\nEND_PROGRAM\n")
        self.assertEqual([str(i) for i in check(src) if i.severity == "error"], [])
        plc = VirtualPLC(src)
        plc.scan(1)
        self.assertEqual(plc.get("end_pos"), 1)

    def test_missing_end_var_message(self):
        from plc_st.checker import check
        for nxt in ("IF x > 1 THEN x := 0; END_IF;", "VAR_OUTPUT\n  y : INT;\nEND_VAR"):
            with self.subTest(nxt=nxt.split()[0]):
                src = f"PROGRAM P\nVAR_INPUT\n  x : INT;\n{nxt}\nEND_PROGRAM\n"
                errs = [i for i in check(src) if i.severity == "error"]
                self.assertIn("missing END_VAR?", errs[0].msg)
                self.assertEqual(errs[0].line, 4)


class ReportAndCli(unittest.TestCase):
    def test_report_has_suite_breakdown_and_bench_failure_table(self):
        p = Reference()
        orig = p.complete

        def complete(system, user):  # BM-02 故意回傳違反互鎖的版本,其他回傳參考解
            if "fwd_btn" in user:
                p.prompts.append(user)
                return "```st\n" + REF["BM-02"].reference.replace(
                    "ELSIF NOT fwd AND NOT rev AND NOT wait_lamp THEN", "ELSE").replace(
                    "ELSIF rev_btn AND NOT fwd_btn THEN", "END_IF;\n  IF rev_btn THEN") + "\n```"
            return orig(system, user)
        p.complete = complete
        runs = []
        for cid in ("TC-01", "BM-01", "BM-02"):
            c = by_id(cid)
            p.current = cid if cid.startswith("BM") else "BM-01"
            if cid == "TC-01":
                with open(os.path.join(os.path.dirname(__file__), "llm_eval_golden", "TC-01.st"), encoding="utf-8") as f:
                    r = run_case(c, Fixed(f.read()))
            else:
                r = run_case(c, p)
            r.update(suite=c.suite, run=1)
            runs.append(r)
        res = {"model": "fake", "provider": "openai", "repeat": 1, "max_rounds": 2, "runs": runs}
        md = report_md([res])
        self.assertIn("## 分組", md)
        self.assertIn("| `fake` | 1/1 (100%) | 1/2 (50%) |", md)
        self.assertIn("### 實務題庫未通過項目(次數)", md)
        self.assertIn("| `fake` | 0 | 0 | 1 | 0 | 1 | 0 | 0 | 0 |", md)
        self.assertIn("- 安全不變式:", md)
        self.assertIn("| BM-02 " + REF["BM-02"].title + " | ❌ 0/1 |", md)

    def test_tc_only_report_has_no_bench_table(self):
        with open(os.path.join(os.path.dirname(__file__), "llm_eval_golden", "TC-01.st"), encoding="utf-8") as f:
            res = run_eval(Fixed(f.read()), case_ids=["TC-01"], log=lambda s: None, suite="tc")
        md = report_md([res])
        self.assertNotIn("## 分組", md)
        self.assertNotIn("實務題庫未通過", md)

    def test_main_eval_bench_suite_writes_files(self):
        with tempfile.TemporaryDirectory() as d:
            results, path = main_eval("openai", ["m1"], 1, ["BM-03", "BM-29"], 2, d, log=lambda s: None,
                                      provider_factory=lambda m: _RefByPrompt(m), suite="bench")
            out = os.path.dirname(path)
            with open(os.path.join(out, "results_m1.json"), encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["suite"], "bench")
            self.assertEqual([(r["id"], r["suite"], r["status"]) for r in data["runs"]],
                             [("BM-03", "bench", "PASS"), ("BM-29", "bench", "PASS")])
            self.assertTrue(os.path.exists(os.path.join(out, "m1", "run1", "bm03.st")))

    def test_cli_suite_and_case_validation(self):
        with mock.patch("sys.stderr"), mock.patch("sys.stdout"):
            self.assertEqual(main(["eval", "--suite", "bench", "--cases", "TC-01"]), 1)  # 不在該組
            self.assertEqual(main(["eval", "--cases", "BM-31"]), 1)
            with no_api_keys():
                self.assertEqual(main(["eval", "--provider", "openai", "--cases", "BM-01",
                                       "--out", tempfile.mkdtemp()]), 1)  # 無金鑰:明確錯誤

    def test_cli_mock_provider_runs_bench_case_offline(self):
        d = tempfile.mkdtemp()
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            rc = main(["eval", "--provider", "mock", "--suite", "bench", "--cases", "BM-01", "--out", d])
        self.assertEqual(rc, 1)  # mock 不是真的 LLM,題庫一定過不了
        self.assertIn("demo: 0/1 PASS", out.getvalue())
        self.assertIn("BM-01 FAIL", err.getvalue())


class _RefByPrompt(Fixed):
    """依 prompt 中的點位表判斷是哪一題,回傳參考解。"""

    def __init__(self, model):
        super().__init__("", model)

    def complete(self, system, user):
        for t in REF.values():
            if t.requirement.splitlines()[0] in user:
                return f"```st\n{t.reference}\n```"
        raise AssertionError("unknown task prompt")


if __name__ == "__main__":
    unittest.main()
