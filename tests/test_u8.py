"""U8(2026-12-27):Claude 評測(`--repeat 3`)用到的工具與評測找到的缺陷。

- tools/eval_merge.py:平行執行的多份 results 合併成一份,次數重新編號,設定不同時拒絕,ERROR 不會不見。
- Claude 預設 max_tokens 32000;被截斷時訊息寫出思考用掉多少 tokens(claude-haiku-5-5 會先思考,思考也算在上限內)。
- BM-24 情境與需求一致:「全停後須再按 start 才重新起動」,原本的情境卻要求放開停止時仍按著 start 就自己起動;準位與上升緣兩種寫法都要能通過。
- BM-05 需求文字與情境一致:警報解除的邊界寫成「高於 150」「低於 900」(原本「150 以上才解除」與情境「150 警報保持」相反)。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import eval_merge  # noqa: E402
import run_cases  # noqa: E402

from plc_st.benchmark import load_tasks, validate_source  # noqa: E402
from plc_st.interpreter import VirtualPLC  # noqa: E402
from plc_st.lexer import STError  # noqa: E402
from plc_st.llm import Claude, LLMTruncated  # noqa: E402


def run(cid, status="PASS", suite="bench", **kw):
    return {"id": cid, "title": cid, "suite": suite, "run": 1, "status": status, "seconds": 1.0, "rounds": 0, "first_try": status == "PASS",
            "api_calls": 1, "input_tokens": 10, "output_tokens": 20, "checks": {"scenario_pass": status == "PASS"}, "warnings": [], "rounds_log": [], **kw}


def result(model, runs, suite="bench", **kw):
    return {"provider": "claude", "model": model, "repeat": 1, "max_rounds": 2, "max_tokens": 16384, "suite": suite, "profile": "iec",
            "timestamp": "2026-12-27 05:00:00", "runs": runs, **kw}


class Merge(unittest.TestCase):
    def test_renumbers_runs_and_joins_suites(self):
        parts = [result("m", [run("BM-01"), run("BM-02", "FAIL")]), result("m", [run("TC-01", suite="tc")], "tc"),
                 result("m", [run("BM-01"), run("BM-02")]), result("m", [run("TC-01", "FAIL", "tc")], "tc")]
        (m,) = eval_merge.merge(parts)
        self.assertEqual((m["repeat"], m["suite"], m["uneven"]), (2, "all", []))
        self.assertEqual([(x["run"], x["id"]) for x in m["runs"]],
                         [(1, "TC-01"), (1, "BM-01"), (1, "BM-02"), (2, "TC-01"), (2, "BM-01"), (2, "BM-02")])
        self.assertEqual([x["run"] for p in parts for x in p["runs"]], [1] * 6)      # 不改動輸入
        md = eval_merge.stability_md([m])
        self.assertIn("| `m` | 1 | 2/3 | 1/1 | 1/2 | 0 |", md)
        self.assertIn("| `m` | 2 | 2/3 | 0/1 | 2/2 | 0 |", md)
        self.assertIn("| `m` | 1 | 2:BM-02, TC-01 | 0:— |", md)                      # 每次都過 BM-01;有時過 BM-02、TC-01

    def test_missing_runs_are_visible(self):
        (m,) = eval_merge.merge([result("m", [run("BM-01"), run("BM-02")]), result("m", [run("BM-01")])])
        self.assertEqual(m["uneven"], ["BM-02"])
        self.assertIn("次數不足:BM-02", eval_merge.stability_md([m]))

    def test_different_settings_rejected(self):
        for k, v in (("max_rounds", 3), ("max_tokens", 32000), ("profile", "rockwell"), ("provider", "openai")):
            with self.subTest(k), self.assertRaisesRegex(STError, k):
                eval_merge.merge([result("m", [run("BM-01")]), result("m", [run("BM-01")], **{k: v})])
        self.assertEqual(len(eval_merge.merge([result("a", [run("BM-01")]), result("b", [run("BM-01")], max_tokens=1)])), 2)  # 不同模型可以

    def test_reason_order(self):
        r = eval_merge.reason
        self.assertIsNone(r(run("BM-01")))
        self.assertEqual(r(run("BM-01", "ERROR", error="LLMError: HTTP 529")), "API 失敗")
        self.assertIn("改了變數名稱", r(run("TC-08", "FAIL", error="STError: unknown variable stop")))
        self.assertEqual(r(run("BM-01", "FAIL", checks={"scenario_pass": False, "safety_invariants": False})), "違反安全不變式")
        self.assertIn("只晚 1 個掃描週期", r(run("BM-01", "FAIL", info={"late_only": True})))
        self.assertEqual(r(run("BM-01", "FAIL")), "情境不符")
        self.assertEqual(r(run("TC-01", "FAIL", checks={"idle_off": True, "stop_off": False})), "行為檢查不符:stop_off")

    def test_slim_keeps_every_distinct_version(self):
        x = run("BM-01", code="B", rounds_log=[{"round": 0, "code": "A", "errors": ["e"]}, {"round": 1, "code": "B", "errors": []}])
        m = eval_merge.slim(result("m", [x]))["runs"][0]
        self.assertEqual(m["code"], "B")
        self.assertEqual(m["rounds_log"], [{"round": 0, "code": "A", "errors": ["e"]}, {"round": 1, "errors": [], "same_as_final": True}])
        self.assertIn("code", x["rounds_log"][1])                                    # 不改動輸入

    def test_cli_writes_report_and_json(self):
        with tempfile.TemporaryDirectory() as d:
            ps = []
            for i, rs in enumerate(([run("BM-01"), run("BM-03", "ERROR", error="LLMError: HTTP 529", checks={})], [run("BM-01"), run("BM-03")])):
                ps.append(os.path.join(d, f"r{i}.json"))
                with open(ps[-1], "w", encoding="utf-8") as f:
                    json.dump(result("claude-x", rs), f)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(eval_merge.main([*ps, "-o", os.path.join(d, "o"), "--price", "claude-x=1,5"]), 0)
            self.assertIn("claude-x: 3/4 PASS(2 次)", out.getvalue())
            with open(os.path.join(d, "o", "report.md"), encoding="utf-8") as f:
                md = f.read()
            for t in ("每案重複:2 次", "## 各次執行", "## 題目穩定度", "| `claude-x` | API 失敗 | 1 | BM-03 |", "$0.0004", "## 方言警告", "## 各案例"):
                self.assertIn(t, md)
            with open(os.path.join(d, "o", "results_claude-x.json"), encoding="utf-8") as f:
                self.assertEqual(len(json.load(f)["runs"]), 4)


class Truncation(unittest.TestCase):
    def cut(self, usage):
        t = lambda url, headers, payload, *a, **k: {"content": [{"type": "text", "text": "PROGRAM"}], "stop_reason": "max_tokens", "usage": usage}  # noqa: E731
        with self.assertRaises(LLMTruncated) as cm:
            Claude(api_key="k", transport=t).complete("s", "u")
        return str(cm.exception)

    def test_message_tells_thinking_tokens(self):
        self.assertIn("stop_reason=max_tokens, 其中思考 14000 tokens; claude", self.cut({"output_tokens": 32000, "output_tokens_details": {"thinking_tokens": 14000}}))

    def test_without_thinking_unchanged(self):
        for u in ({"output_tokens": 32000}, {"output_tokens_details": {"thinking_tokens": 0}}, {"output_tokens_details": None}, None):
            self.assertIn("(stop_reason=max_tokens; claude", self.cut(u))

    def test_run_cases_passes_limit(self):
        seen = []

        def cli(*a, **k):
            seen.append(a)
            return 1, "error: x"
        with mock.patch.object(run_cases, "cli", cli):
            for case in ("tunnel", "wastewater"):
                self.assertEqual(run_cases.run(case, "claude", "m", ".", 3, "sop", 32000)["max_tokens"], 32000)
                self.assertEqual(seen[-1][seen[-1].index("--max-tokens") + 1], "32000")
                run_cases.run(case, "claude", "m", ".", 3, "sop")
                self.assertNotIn("--max-tokens", seen[-1])


class Bm05Boundary(unittest.TestCase):
    def test_requirement_matches_scenario(self):
        d = os.path.join(ROOT, "plc_st", "benchmark_tasks", "05_water_tank")
        with open(os.path.join(d, "requirement.md"), encoding="utf-8") as f:
            req = f.read()
        with open(os.path.join(d, "scenario.json"), encoding="utf-8") as f:
            steps = {s["name"]: s["expect"] for s in json.load(f)["steps"]}
        self.assertTrue(steps["回升到 150 警報保持"]["alarm_low"] and steps["降到 900 警報保持"]["alarm_high"])
        self.assertIn("液位高於 150 才解除", req)
        self.assertIn("液位低於 900 才解除", req)
        self.assertNotIn("150 以上", req)          # 「以上 / 以下」包含本數,和情境相反
        self.assertNotIn("900 以下", req)


class Bm24Restart(unittest.TestCase):
    def setUp(self):
        self.t = load_tasks(ids=["BM-24"])[0]

    def test_edge_and_level_solutions_pass(self):
        ref = self.t.reference
        self.assertIn("IF start_e.Q THEN", ref)
        for src in (ref, ref.replace("IF start_e.Q THEN", "IF start THEN")):
            r = validate_source(self.t, src, xsd=False)
            self.assertEqual((r["scenario"], r["points"], r["check"]), ([], [], []))

    def test_self_restart_after_stop_is_caught(self):   # 停止後記住起動要求、放開停止就自己起動 → 違反「須再按 start」
        bad = self.t.reference.replace("start_e : R_TRIG;", "start_e : R_TRIG; req : BOOL;").replace(
            "start_e(CLK := start);", "start_e(CLK := start);\nIF start_e.Q THEN req := TRUE; END_IF;").replace("IF start_e.Q THEN\n        state", "IF req THEN\n        state")
        self.assertIn("放開停止與起動 → 不自行起動", " ".join(validate_source(self.t, bad, xsd=False)["scenario"]))

    def test_reference_does_not_restart_while_start_is_held(self):
        plc = VirtualPLC(self.t.reference, scan_ms=100)
        for stop, start, want in ((False, True, True), (True, True, False), (False, True, False), (False, False, False), (False, True, True)):
            plc.set_input("stop", stop)
            plc.set_input("start", start)
            plc.scan(3)
            self.assertIs(plc.get("running"), want, (stop, start))


class Report(unittest.TestCase):
    """報告、README、手冊(中英)引用的數字都由 docs/eval_20261227_claude/ 的原始結果重新計算。"""
    @classmethod
    def setUpClass(cls):
        rd = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8")  # noqa: E731
        cls.data, cls.doc = {}, {}
        for m in ("claude-sonnet-5-5", "claude-haiku-5-5"):
            with rd("docs", "eval_20261227_claude", f"results_{m}.json") as f, rd("docs", "eval_20261227_claude", "spec", f"results_{m}.json") as g:
                cls.data[m] = (json.load(f), json.load(g))
        with rd("docs", "eval_20261227_claude", "cases", "results.json") as f:
            cls.cases = json.load(f)["runs"]
        for k, p in (("rep", "docs/eval_report_20261227_claude.md"), ("zh", "docs/user_manual.md"), ("en", "docs/user_manual_en.md"), ("readme", "README.md")):
            with rd(*p.split("/")) as f:
                cls.doc[k] = f.read()

    @staticmethod
    def rate(rs):
        return f"{sum(x['status'] == 'PASS' for x in rs)}/{len(rs)}"

    def test_44_tasks_three_runs(self):
        for m, (d, _) in self.data.items():
            self.assertEqual((len(d["runs"]), d["repeat"], d["uneven"], {x["status"] for x in d["runs"]}), (132, 3, [], {"PASS", "FAIL"}))
            tc, bm = [[x for x in d["runs"] if x["suite"] == s] for s in ("tc", "bench")]
            inv = sum(bool(x["info"]["invariants"]) for x in bm)
            by_run = "、".join(self.rate([x for x in d["runs"] if x["run"] == n]).split("/")[0] for n in (1, 2, 3))
            self.assertRegex(self.doc["rep"], rf"\| `{m}` \| \*\*{self.rate(d['runs'])}\(\d+%\)\*\* \| {by_run} \|.*\| {inv} \|")
            for k in ("zh", "en"):
                row = next(ln for ln in self.doc[k].split("### 14.2")[1].split("### 14.3")[0].splitlines() if ln.startswith(f"| `{m}` |"))
                for v in (self.rate(d["runs"]), self.rate(tc), self.rate(bm), f"| {inv} |"):
                    self.assertIn(v, row, (k, m))
            self.assertIn(self.rate(d["runs"]), self.doc["readme"])

    def test_spec_conditions(self):
        tot = {}
        for m, (_, d) in self.data.items():
            for c in "ABC":
                rs = [r for r in d["runs"] if r["cond"] == c]
                self.assertEqual(len(rs), 21)
                self.assertFalse([r for r in rs if "error" in r])
                n = sum(r["final"]["ok"] for r in rs)
                tot[c] = tot.get(c, 0) + n
                self.assertIn(f"{n}/21", next(ln for ln in self.doc["rep"].split("## 2.")[1].splitlines() if ln.startswith(f"| `{m}`")))
        self.assertEqual(tot, {"A": 19, "B": 24, "C": 40})
        for k in ("rep", "zh", "en", "readme"):
            for n in tot.values():
                self.assertIn(f"{n}/42", self.doc[k])

    def test_cases(self):
        ok = {m: sum(r["generated"] and r["scenario"]["passed"] and r.get("holdout", {"passed": True})["passed"] for r in self.cases if r["model"] == m) for m in self.data}
        self.assertEqual(ok, {"claude-sonnet-5-5": 5, "claude-haiku-5-5": 4})
        self.assertEqual([r["repair_rounds"] for r in self.cases if r["model"] == "claude-sonnet-5-5"], [0] * 5)


if __name__ == "__main__":
    unittest.main()
