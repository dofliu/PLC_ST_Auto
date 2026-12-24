"""最終驗收的實際案例(examples/cases/):參考解通過情境與保留情境、匯出、機架、規格與重建一致,以及跑這些案例時發現的工具缺陷。"""
import argparse
import http.server
import json
import os
import sys
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st.checker import check  # noqa: E402
from plc_st.export import export  # noqa: E402
from plc_st.llm import LLMError, http_post_json, llm_timeout  # noqa: E402
from plc_st.scenario import failures, run_scenario_full  # noqa: E402
from plc_st.tags import check_tags, tags_to_var_blocks  # noqa: E402

DIR = os.path.join(ROOT, "examples", "cases")
CASES = {"tunnel": ("siemens-s7-1200", "scl"), "retort": ("rockwell", "l5x"), "coldroom": ("codesys", "plcopen"), "takeout": ("mitsubishi", "gxworks")}


def read(*p):
    with open(os.path.join(DIR, *p), encoding="utf-8") as f:
        return f.read()


class References(unittest.TestCase):
    def test_scenarios_and_holdouts(self):
        for name, (profile, _) in CASES.items():
            src = read(name, name + ".st")
            self.assertEqual([str(i) for i in check(src, profile) if i.severity == "error"], [])
            self.assertEqual([i.msg for i in check_tags(tags_to_var_blocks(read(name, name + ".csv")), src) if i.severity == "error"], [])
            for kind in ("scenario", "holdout"):
                with self.subTest(name, kind=kind):
                    res = run_scenario_full(src, read(name, f"{name}.{kind}.json"), profile=profile)
                    self.assertEqual(failures(res["steps"]), [])
                    if kind == "scenario" and res["coverage"]["total"]:
                        self.assertEqual(res["coverage"]["percent"], 100)

    def test_export_to_target_platform(self):
        for name, (_, fmt) in CASES.items():
            with self.subTest(name):
                self.assertGreater(len(export(read(name, name + ".st"), fmt)), 1000)

    def test_wastewater_is_reproducible(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import build_wastewater
        with mock.patch("sys.stdout"):
            self.assertEqual(build_wastewater.main(["--check"]), 0)
            import build_geothermal
            self.assertEqual(build_geothermal.main(["--check"]), 0)                # 共用流程,設定有還原

    def test_wastewater_plant(self):
        from plc_st.spec import load_spec, spec_check
        spec = load_spec(os.path.join(DIR, "wastewater", "03_final.spec.json"))
        rep = spec_check(spec)
        self.assertEqual((rep["percent"], [i for i in rep["issues"] if i["severity"] == "error"], rep["signoff"][0]), (100, [], "valid"))
        res = run_scenario_full(read("wastewater", "wastewater.st"), read("wastewater", "wastewater.scenario.json"), profile="siemens-s7-1200")
        self.assertEqual(failures(res["steps"]), [])


class ToolDefects(unittest.TestCase):
    def test_help_of_every_command(self):
        """`plc-st spec --help` 曾因說明文字的 % 沒有跳脫而當掉。"""
        from plc_st.cli import build_parser

        def walk(p, path):
            with self.subTest(path):
                self.assertIn("usage", p.format_help())
            n = 1
            for a in p._actions:
                if isinstance(a, argparse._SubParsersAction):
                    n += sum(walk(s, f"{path} {k}") for k, s in a.choices.items())
            return n
        self.assertGreater(walk(build_parser(), "plc-st"), 30)

    def test_two_points_at_the_same_made_up_address(self):
        """點位表沒有位址,LLM 把兩個點位都放在 %ID0:寫一個蓋掉另一個,原本沒有任何提示。"""
        tags = tags_to_var_blocks("name,type,direction\ntemp,REAL,IN\npress,REAL,IN\nok,BOOL,OUT\n")
        prog = "PROGRAM P\nVAR\n  temp AT %ID{} : REAL;\n  press AT %ID{} : REAL;\nEND_VAR\nVAR_OUTPUT ok : BOOL; END_VAR\nok := temp > press;\nEND_PROGRAM\n"
        errs = [i for i in check_tags(tags, prog.format(0, 0)) if i.severity == "error"]
        self.assertEqual(len(errs), 1)
        self.assertIn("`temp` and `press`", errs[0].msg)
        self.assertEqual(errs[0].line, 4)
        self.assertEqual([i for i in check_tags(tags, prog.format(0, 4)) if i.severity == "error"], [])
        given = tags_to_var_blocks("name,type,direction,address\ntemp,REAL,IN,%ID0\npress,REAL,IN,%ID0\nok,BOOL,OUT,\n")         # 點位表自己就共用位址
        self.assertEqual([i for i in check_tags(given, prog.format(0, 0)) if i.severity == "error"], [])

    def test_llm_timeout_message_and_setting(self):
        stop = threading.Event()

        class Slow(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                stop.wait(5)

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with mock.patch.dict(os.environ, {"PLC_ST_LLM_TIMEOUT": "0.3", "no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}), self.assertRaises(LLMError) as e:
                http_post_json(f"http://127.0.0.1:{srv.server_port}/", {}, {})
        finally:
            stop.set()
            srv.shutdown()
            srv.server_close()
        self.assertIn("0.3 秒內沒有回應完", str(e.exception))
        self.assertIn("PLC_ST_LLM_TIMEOUT", str(e.exception))
        for v, want in (("", 300), ("600", 600), ("abc", 300), ("-1", 300)):
            with mock.patch.dict(os.environ, {"PLC_ST_LLM_TIMEOUT": v}):
                self.assertEqual(llm_timeout(), want)


class StandbyChangeover(unittest.TestCase):
    """極性誤報:「1 號不行、2 號正常 → 停 1 號、開 2 號」是正確的備援換泵,原本把 2 號的保護接點當成 1 號的停止條件,要求 LLM 改成相反。"""

    def polarity(self, names, body):
        from plc_st.spec import check_program, load_spec
        oks, runs = names
        spec = load_spec({"units": [{"name": "M", "io": [{"name": n, "type": "BOOL", "direction": "IN", "contact": "NC", "safety": "backup"} for n in (*oks, "stop_ok")]
                                     + [{"name": n, "type": "BOOL", "direction": "OUT"} for n in runs]}]})
        src = (f"PROGRAM M\nVAR_INPUT go, stop_ok, {', '.join(oks)} : BOOL; END_VAR\nVAR_OUTPUT {', '.join(runs)} : BOOL; END_VAR\nVAR lamp : BOOL; END_VAR\n{body}\nEND_PROGRAM\n")
        return [i.msg for i in check_program(spec, src) if "極性" in i.msg]

    N = (("pump1_ok", "pump2_ok"), ("pump1_run", "pump2_run"))
    W = (("main_ok", "standby_ok"), ("main_pump", "standby_pump"))

    def test_correct_changeover_is_not_reported(self):
        for names, body in (
                (self.N, "IF pump1_ok THEN pump1_run := TRUE; pump2_run := FALSE;\nELSIF pump2_ok THEN pump1_run := FALSE; pump2_run := TRUE;\nELSE pump1_run := FALSE; pump2_run := FALSE; END_IF;"),
                (self.N, "pump1_run := (go OR pump1_run) AND stop_ok AND pump1_ok;\npump2_run := (go OR pump2_run) AND stop_ok AND pump2_ok AND NOT pump1_ok;"),
                (self.W, "IF main_ok THEN main_pump := TRUE; standby_pump := FALSE;\nELSIF standby_ok THEN main_pump := FALSE; standby_pump := TRUE; END_IF;")):
            with self.subTest(body[:60]):
                self.assertEqual(self.polarity(names, body), [])

    def test_inverted_logic_is_still_reported(self):
        for names, body in (
                (self.N, "IF pump1_ok THEN pump1_run := FALSE;\nELSIF go THEN pump1_run := TRUE; END_IF;\npump2_run := go AND pump2_ok;"),               # 自己的保護接點寫反
                (self.N, "pump1_run := (go OR pump1_run) AND stop_ok AND NOT pump1_ok;\npump2_run := go AND pump2_ok;"),
                (self.W, "IF stop_ok THEN main_pump := FALSE; standby_pump := TRUE;\nELSIF go THEN main_pump := TRUE; END_IF;"),                          # 停止鈕不適用換泵的例外
                (self.W, "IF main_ok THEN main_pump := FALSE; lamp := TRUE;\nELSIF go THEN main_pump := TRUE; END_IF;\nstandby_pump := go AND standby_ok;")):   # 同時亮燈不算換泵
            with self.subTest(body[:60]):
                self.assertTrue(self.polarity(names, body))


class Holdout(unittest.TestCase):
    def test_holdout_catches_what_the_given_scenario_misses(self):
        """真實 LLM 的錯誤(gemini-2.5-flash):急停時沒有撤銷允許合模。給 LLM 的情境沒有急停步驟,只有保留情境抓得到。"""
        src = read("takeout", "takeout.st")
        old = "mold_close_ok := estop_ok AND ls_up AND NOT sv_down;"
        self.assertEqual(src.count(old), 1)
        bad = src.replace(old, "mold_close_ok := ls_up AND NOT sv_down;")
        got = {k: failures(run_scenario_full(bad, json.loads(read("takeout", f"takeout.{k}.json")), profile="mitsubishi")["steps"]) for k in ("scenario", "holdout")}
        self.assertEqual(got["scenario"], [])
        self.assertTrue(got["holdout"])


if __name__ == "__main__":
    unittest.main()
