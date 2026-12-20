"""E14 規格 → 驗證資產與 prompt(使用者決定 U21)。

- `plc_st/spec_assets.py`:互鎖 → 逐週期不變式、情境骨架(`plc-st spec scenario`)、prompt「CONTROL SPECIFICATION」區段
  (`generate --spec`、工作區 `"spec"`)、點位極性 / 安全責任 → 檔頭假設(假設檢核卡、`export --spec` 匯出檔);
- 離線驗證:題庫 BM-02 / BM-03 與水塔範例寫成規格,**只用規格產生的不變式**(情境的 expect 與原本的不變式拿掉)
  就能抓到參考解的故意寫錯版本,參考解本身 0 違反。
"""
import copy
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from plc_st.assumptions import extract
from plc_st.cli import main
from plc_st.export import export
from plc_st.lexer import STError
from plc_st.llm import build_prompt, generate_checked
from plc_st.scenario import run_scenario
from plc_st.spec import check_program, load_spec, sign
from plc_st.spec_assets import (apply_header, assumption_lines, find_unit, header_block, invariants,
                                merge_invariants, normal_inputs, pick_unit, prompt_section, scenario_skeleton)
from plc_st.workspace import generate_workspace, load_workspace

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
EX = os.path.join(ROOT, "examples", "spec")
BENCH = os.path.join(ROOT, "plc_st", "benchmark_tasks")


def read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


def spec_of(name):
    return load_spec(os.path.join(EX, f"{name}.spec.json"))


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = main(list(argv))
    return rc, out.getvalue(), err.getvalue()


def only_invariants(scenario, spec):
    """情境去掉 expect / observe 與原本的不變式,只留輸入時序 + 規格產生的不變式。"""
    sc = json.loads(scenario) if isinstance(scenario, str) else copy.deepcopy(scenario)
    sc.pop("invariants", None)
    for st in sc["steps"]:
        st.pop("expect", None)
        st.pop("observe", None)
    return merge_invariants(sc, spec)


# (名稱, 參考解, 情境, 規格, [(故意寫錯的說明, 舊字串, 新字串), ...])
CASES = [
    ("BM-02 正逆轉", (BENCH, "02_fwd_rev_interlock", "reference.st"), (BENCH, "02_fwd_rev_interlock", "scenario.json"),
     "fwd_rev", [
         ("運轉中可直接換向(拿掉靜止條件)", "ELSIF NOT fwd AND NOT rev AND NOT wait_lamp THEN", "ELSE"),
         ("停止不優先(同時按正轉時不停)", "IF stop THEN", "IF stop AND NOT fwd_btn THEN"),
     ]),
    ("BM-03 星三角", (BENCH, "03_star_delta", "reference.st"), (BENCH, "03_star_delta", "scenario.json"),
     "star_delta", [
         ("過載不停機", "IF stop OR overload THEN", "IF stop THEN"),
         ("拿掉切換空檔與星形互鎖", "km_delta := km_main AND t_gap.Q AND NOT km_star;",
          "km_delta := km_main AND t_star.Q;\nkm_star := km_main AND NOT t_gap.Q;"),
     ]),
    ("水塔(E13 範例)", (EX, "water_tank.st"), (EX, "water_tank.scenario.json"), "water_tank", [
        ("溢流不停泵", "NOT overflow_ok OR ", ""),
        ("急停不停泵", "IF NOT estop_ok OR ", "IF "),
    ]),
]


def mutation_table():
    """→ [(案例, 寫錯說明, 違反的規格不變式名稱清單)];參考解的說明為「參考解」。"""
    rows = []
    for name, ref, scen, spec_name, muts in CASES:
        spec = spec_of(spec_name)
        sc = only_invariants(read(*scen), spec)
        src = read(*ref)
        for what, old, new in [("參考解", None, None)] + muts:
            code = src if old is None else src.replace(old, new, 1)
            assert old is None or code != src, (name, what)
            fails = run_scenario(code, sc)
            rows.append((name, what, sorted({f["var"][2:] for f in fails if f["var"].startswith("⚠ ")}),
                         [f for f in fails if not f["var"].startswith("⚠ ")]))
    return rows


class TestInvariantsAndSkeleton(unittest.TestCase):
    def test_invariants_from_interlocks(self):
        inv = invariants(pick_unit(spec_of("water_tank")))
        self.assertEqual([x["expr"] for x in inv],
                         ["NOT (pump AND alarm_high)", "estop_ok OR NOT pump", "overflow_ok OR NOT pump"])

    def test_tbd_and_bad_interlocks_skipped(self):
        sp = spec_of("water_tank")
        u = pick_unit(sp)
        u["interlocks"] += [{"name": "a", "expr": "TBD"}, {"name": "b", "expr": "pump AND ("}, {"name": "c", "expr": ""}]
        self.assertEqual(len(invariants(u)), 3)

    def test_normal_inputs(self):
        self.assertEqual(normal_inputs(pick_unit(spec_of("water_tank"))),
                         {"auto_on": False, "estop_ok": True, "stop_pb": False, "overflow_ok": True})

    def test_skeleton_structure(self):
        sk = scenario_skeleton(spec_of("water_tank"), None)
        names = [s["name"] for s in sk["steps"]]
        self.assertTrue(names[0].startswith("初始"))
        self.assertEqual(len(sk["invariants"]), 3)
        self.assertTrue(any(n.startswith("逾時 FILL_TIMEOUT") for n in names))
        to = next(s for s in sk["steps"] if s["name"].startswith("逾時"))
        self.assertEqual(to["ms"], 600 * 1000 + 200)
        self.assertIn({"estop_ok": False}, [s["set"] for s in sk["steps"]])  # NC 急停的跳脫值
        self.assertIn({"stop_pb": True}, [s["set"] for s in sk["steps"]])    # NO 停止鈕
        self.assertTrue(names[-1].startswith("斷線 level"))                  # 類比斷線放最後
        self.assertEqual(sk["steps"][-1]["set"], {"level": -32768})
        self.assertTrue(all("todo" in s for s in sk["steps"]))
        self.assertEqual(sk["spec"]["unit"], "WaterTank")

    def test_skeleton_runs_on_reference(self):
        for name, ref, _, spec_name, _ in CASES:
            sk = scenario_skeleton(spec_of(spec_name), None)
            self.assertEqual(run_scenario(read(*ref), sk), [], name)

    def test_skeleton_scan_ms(self):
        self.assertEqual(scenario_skeleton(spec_of("star_delta"), None, scan_ms=10)["scan_ms"], 10)
        with self.assertRaises(STError):
            scenario_skeleton(spec_of("star_delta"), None, scan_ms=0)

    def test_merge_invariants_no_duplicates(self):
        sp = spec_of("fwd_rev")
        sc = merge_invariants(read(BENCH, "02_fwd_rev_interlock", "scenario.json"), sp)
        # 題庫情境已有同樣的運算式 → 不重複加入
        self.assertEqual(len(sc["invariants"]), 2)
        sc2 = merge_invariants({"steps": []}, sp)
        self.assertEqual([x["name"] for x in sc2["invariants"]], ["規格:正逆轉互鎖", "規格:停止優先"])

    def test_pick_and_find_unit(self):
        sp = spec_of("water_tank")
        self.assertEqual(pick_unit(sp, "watertank")["name"], "WaterTank")
        with self.assertRaises(STError):
            pick_unit(sp, "Nope")
        multi = {"spec_version": 1, "units": [{"name": "A"}, {"name": "B", "pou": "FB_B"}]}
        multi = load_spec(multi)
        with self.assertRaises(STError):
            pick_unit(multi)
        self.assertEqual(find_unit(multi, "fb_b")["name"], "B")
        self.assertIsNone(find_unit(multi, "C"))


class TestMutationsCaughtBySpecInvariants(unittest.TestCase):
    """離線驗證:只用規格產生的不變式(沒有 expect)→ 參考解 0 違反、每個故意寫錯版本至少違反一條。"""

    def test_reference_clean_and_mutants_caught(self):
        rows = mutation_table()
        self.assertEqual(len(rows), 9)
        for case, what, violated, other in rows:
            self.assertEqual(other, [], (case, what))  # 沒有 expect,只可能是不變式違反
            if what == "參考解":
                self.assertEqual(violated, [], case)
            else:
                self.assertTrue(violated, f"{case} {what}: 規格不變式沒有抓到")
        got = {(c, w): v for c, w, v, _ in rows}
        self.assertIn("規格:正逆轉互鎖", got[("BM-02 正逆轉", "運轉中可直接換向(拿掉靜止條件)")])
        self.assertIn("規格:星形三角形互鎖", got[("BM-03 星三角", "拿掉切換空檔與星形互鎖")])
        self.assertIn("規格:溢流時泵浦停止", got[("水塔(E13 範例)", "溢流不停泵")])
        self.assertIn("規格:急停時泵浦停止", got[("水塔(E13 範例)", "急停不停泵")])

    def test_full_scenarios_pass_with_spec(self):
        for name, ref, scen, spec_name, _ in CASES:
            sc = merge_invariants(read(*scen), spec_of(spec_name))
            self.assertEqual(run_scenario(read(*ref), sc), [], name)

    def test_specs_complete_and_reference_consistent(self):
        from plc_st.spec import spec_check
        for name, ref, _, spec_name, _ in CASES:
            sp = spec_of(spec_name)
            res = spec_check(sp)
            self.assertEqual(res["percent"], 100.0, name)
            self.assertFalse([i for i in res["issues"] if i["severity"] == "error"], name)
            self.assertFalse([i for i in check_program(sp, read(*ref)) if i.severity == "error"], name)


class TestHeaderAndExport(unittest.TestCase):
    def test_assumption_lines(self):
        lines = assumption_lines(spec_of("water_tank"), None)
        self.assertTrue(any(x.startswith("estop_ok(%I0.1):NC 接點") and "斷線時讀到 FALSE" in x for x in lines))
        self.assertTrue(any("安全責任「急停」:認證安全繼電器" in x for x in lines))
        self.assertTrue(any("安全責任「溢流保護」:本程式功能層備援" in x for x in lines))
        self.assertTrue(any(x.startswith("level(%IW64):斷線時讀到 -32768") for x in lines))

    def test_header_is_extracted_by_assumption_card(self):
        sp = spec_of("water_tank")
        src = apply_header(read(EX, "water_tank.st"), sp, None)
        items = [x["text"] for x in extract(src)]
        self.assertEqual(len(items), len(assumption_lines(sp, None)) + 1)
        self.assertTrue(items[-1].startswith("控制規格 WaterTank 雜湊"))
        self.assertIn("尚未簽核", items[-1])

    def test_header_idempotent_and_replaced(self):
        sp = spec_of("water_tank")
        once = apply_header(read(EX, "water_tank.st"), sp, None)
        self.assertEqual(apply_header(once, sp, None), once)
        signed = sign(sp, "王工程師", "2026-12-21")
        again = apply_header(once, signed, None)
        self.assertEqual(again.count("control spec WaterTank"), 1)
        self.assertIn("王工程師 2026-12-21 簽核", again)

    def test_header_keeps_program_valid(self):
        from plc_st.checker import check
        for name, ref, _, spec_name, _ in CASES:
            src = apply_header(read(*ref), spec_of(spec_name), None)
            self.assertFalse([i for i in check(src) if i.severity == "error"], name)

    def test_export_carries_safety_list(self):
        sp = spec_of("water_tank")
        src = apply_header(read(EX, "water_tank.st"), sp, None)
        for fmt in ("scl", "plcopen", "l5x", "st"):
            out = export(src, fmt)
            self.assertIn("安全責任「急停」", out, fmt)
        self.assertNotIn("安全責任", export(read(EX, "water_tank.st"), "scl"))  # 沒有 --spec 時輸出不變

    def test_no_items_no_header(self):
        sp = load_spec({"spec_version": 1, "units": [{"name": "X", "io": [{"name": "a", "type": "INT", "direction": "VAR"}]}]})
        self.assertEqual(header_block(sp, None), "")
        self.assertEqual(apply_header("PROGRAM X\nEND_PROGRAM\n", sp, None), "PROGRAM X\nEND_PROGRAM\n")


class TestPrompt(unittest.TestCase):
    def test_prompt_section_content(self):
        t = prompt_section(spec_of("water_tank"), None)
        self.assertTrue(t.startswith("CONTROL SPECIFICATION"))
        self.assertIn("- LEVEL_ON = 300 [0.1 %]", t)
        self.assertIn("FILL_TIMEOUT : TIME := T#600s", t)
        self.assertIn("estop_ok OR NOT pump", t)
        self.assertIn("write `NOT estop_ok` in the stop condition", t)
        self.assertIn("write `stop_pb` in the stop condition", t)
        self.assertIn("certified safety relay", t)
        self.assertIn("level: reads -32768 on wire break", t)

    def test_prompt_tbd_values_not_invented(self):
        sp = spec_of("star_delta")
        u = pick_unit(sp)
        u["timeouts"][0] = {"name": "STAR_TIME", "seconds": "TBD", "source": "tbd"}
        u["open_questions"] = [{"id": "Q1", "question": "過載復歸方式?"}]
        t = prompt_section(sp, u)
        self.assertIn("- STAR_TIME = TBD", t)
        self.assertIn("do NOT guess", t)
        self.assertIn("Open questions", t)
        self.assertIn("過載復歸方式?", t)
        self.assertIn("GAP_TIME : TIME := T#300ms", t)

    def test_build_prompt_places_spec_before_requirement(self):
        _, user = build_prompt("REQ", "VAR_INPUT\n  a : BOOL;\nEND_VAR", spec_text="CONTROL SPECIFICATION x")
        self.assertLess(user.index("Tag table"), user.index("CONTROL SPECIFICATION"))
        self.assertLess(user.index("CONTROL SPECIFICATION"), user.index("Requirement:"))
        _, plain = build_prompt("REQ")
        self.assertNotIn("CONTROL SPECIFICATION", plain)


class Scripted:
    """依序回覆的假 provider,記錄每次 prompt。"""
    name = "scripted"

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def complete(self, system, user):
        self.calls.append((system, user))
        return "```st\n" + self.answers.pop(0) + "\n```"


class TestGenerateWithSpec(unittest.TestCase):
    def test_spec_errors_are_fed_back(self):
        sp = spec_of("water_tank")
        good = read(EX, "water_tank.st")
        wrong = good.replace("LEVEL_ON : INT := 300;", "LEVEL_ON : INT := 350;")
        prov = Scripted(wrong, good)
        code, issues, rounds = generate_checked(
            prov, "水塔", spec_text=prompt_section(sp, None),
            extra_check=lambda c: check_program(sp, c, unit="WaterTank"), max_rounds=2)
        self.assertEqual(rounds, 1)
        self.assertIn("CONTROL SPECIFICATION", prov.calls[0][1])
        self.assertIn("LEVEL_ON 程式為 350,規格為 300", prov.calls[1][1])
        self.assertFalse([i for i in issues if i.severity == "error"])

    def test_invariant_violation_fed_back(self):
        sp = spec_of("water_tank")
        good = read(EX, "water_tank.st")
        bad = good.replace("NOT overflow_ok OR ", "")
        sc = merge_invariants(read(EX, "water_tank.scenario.json"), sp)
        prov = Scripted(bad, good)
        code, issues, rounds = generate_checked(prov, "水塔", scenario=sc, max_rounds=1)
        self.assertEqual(rounds, 1)
        self.assertIn("規格:溢流時泵浦停止", prov.calls[1][1])

    def test_cli_generate_with_spec(self):
        good = read(EX, "water_tank.st")
        from plc_st import llm
        prov = Scripted(good)
        orig = llm.PROVIDERS.get("mock")
        llm.PROVIDERS["mock"] = lambda **kw: prov
        try:
            with tempfile.TemporaryDirectory() as d:
                out = os.path.join(d, "out.st")
                rc, _, err = run_cli("generate", "--provider", "mock", "--spec", os.path.join(EX, "water_tank.spec.json"),
                                     "--max-rounds", "0", "-o", out)
                code = read(out)
        finally:
            llm.PROVIDERS["mock"] = orig
        self.assertEqual(rc, 0, err)
        user = prov.calls[0][1]
        self.assertIn("Tag table", user)                 # 規格的點位 → 點位表
        self.assertIn("estop_ok AT %I0.1 : BOOL", user)
        self.assertIn("CONTROL SPECIFICATION", user)
        self.assertIn("Requirement:\n液位傳送器", user)   # 省略需求 → 單元 description
        self.assertTrue(code.startswith("(* ASSUMPTIONS (control spec WaterTank"))

    def test_cli_unit_requires_spec(self):
        rc, _, err = run_cli("generate", "x", "--provider", "mock", "--unit", "A")
        self.assertEqual(rc, 1)
        self.assertIn("--unit 要與 --spec 一起使用", err)


class TestCli(unittest.TestCase):
    def test_spec_scenario_then_test(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "sk.json")
            rc, _, _ = run_cli("spec", "scenario", os.path.join(EX, "star_delta.spec.json"), "-o", p)
            self.assertEqual(rc, 0)
            self.assertEqual(len(json.loads(read(p))["invariants"]), 4)
            rc, out, _ = run_cli("test", os.path.join(BENCH, "03_star_delta", "reference.st"), p)
            self.assertEqual((rc, out.strip().splitlines()[0]), (0, "PASS"))

    def test_test_with_spec_catches_mutant(self):
        bad = read(EX, "water_tank.st").replace("NOT overflow_ok OR ", "")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bad.st")
            with open(p, "w", encoding="utf-8") as f:
                f.write(bad)
            sc = only_invariants(read(EX, "water_tank.scenario.json"), spec_of("water_tank"))
            sc.pop("invariants")
            sp = os.path.join(d, "s.json")
            with open(sp, "w", encoding="utf-8") as f:
                json.dump(sc, f, ensure_ascii=False)
            rc, out, _ = run_cli("test", p, sp)
            self.assertEqual(rc, 0)  # 沒有 expect、沒有不變式 → 抓不到
            rc, out, _ = run_cli("test", p, sp, "--spec", os.path.join(EX, "water_tank.spec.json"))
            self.assertEqual(rc, 1)
            self.assertIn("規格:溢流時泵浦停止 violated at cycle", out)

    def test_spec_prompt_and_header(self):
        rc, out, _ = run_cli("spec", "prompt", os.path.join(EX, "fwd_rev.spec.json"))
        self.assertEqual(rc, 0)
        self.assertIn("COAST_TIME : TIME := T#2s", out)
        rc, out, _ = run_cli("spec", "header", os.path.join(EX, "fwd_rev.spec.json"))
        self.assertTrue(out.startswith("(* ASSUMPTIONS (control spec FwdRevInterlock"))
        rc, out, _ = run_cli("spec", "header", os.path.join(EX, "water_tank.spec.json"),
                             "--st", os.path.join(EX, "water_tank.st"))
        self.assertIn("PROGRAM WaterTank", out)
        self.assertIn("安全責任「急停」", out)

    def test_export_with_spec(self):
        rc, out, _ = run_cli("export", os.path.join(EX, "water_tank.st"), "--format", "scl",
                             "--spec", os.path.join(EX, "water_tank.spec.json"))
        self.assertEqual(rc, 0)
        self.assertIn("安全責任「溢流保護」", out)
        rc, _, err = run_cli("export", os.path.join(EX, "water_tank.st"), "--unit", "X")
        self.assertEqual(rc, 1)

    def test_multi_unit_needs_match(self):
        with tempfile.TemporaryDirectory() as d:
            a = json.loads(read(EX, "water_tank.spec.json"))
            b = json.loads(read(EX, "fwd_rev.spec.json"))
            a["units"] += b["units"]
            p = os.path.join(d, "m.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(a, f, ensure_ascii=False)
            rc, out, _ = run_cli("export", os.path.join(EX, "water_tank.st"), "--format", "st", "--spec", p)
            self.assertEqual(rc, 0)
            self.assertIn("control spec WaterTank", out)
            self.assertNotIn("control spec FwdRev", out)
            rc, _, err = run_cli("spec", "prompt", p)
            self.assertEqual(rc, 1)
            self.assertIn("--unit", err)


class TestWorkspaceSpec(unittest.TestCase):
    def test_workspace_spec_prompt_and_invariants(self):
        good = read(EX, "water_tank.st")
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "ws.json"), "w", encoding="utf-8") as f:
                json.dump({"spec": os.path.join(EX, "water_tank.spec.json"),
                           "pous": [{"kind": "program", "name": "WaterTank", "requirement": "水塔",
                                     "scenario": "sc.json"}]}, f)
            sc = only_invariants(read(EX, "water_tank.scenario.json"), spec_of("water_tank"))
            sc.pop("invariants")
            with open(os.path.join(d, "sc.json"), "w", encoding="utf-8") as f:
                json.dump(sc, f, ensure_ascii=False)
            cfg, pous = load_workspace(os.path.join(d, "ws.json"))
        self.assertEqual(cfg["spec_data"]["units"][0]["name"], "WaterTank")
        bad = good.replace("NOT overflow_ok OR ", "")
        prov = Scripted(bad, good)
        res = generate_workspace(prov, pous, max_rounds=1, spec=cfg["spec_data"])
        self.assertTrue(res["ok"])
        self.assertIn("CONTROL SPECIFICATION", prov.calls[0][1])
        self.assertIn("規格:溢流時泵浦停止", prov.calls[1][1])  # 單元情境加上規格不變式 → 回饋修正

    def test_workspace_unit_field(self):
        from plc_st.workspace import plan_check
        self.assertEqual(plan_check([{"kind": "fb", "name": "FB_A", "requirement": "x", "unit": "A"}])[0]["unit"], "A")
        sp = load_spec({"spec_version": 1, "units": [{"name": "A", "interlocks": [{"name": "i", "expr": "TRUE"}]}]})
        prov = Scripted("FUNCTION_BLOCK FB_A\nVAR_INPUT x : BOOL; END_VAR\nEND_FUNCTION_BLOCK")
        res = generate_workspace(prov, [{"kind": "fb", "name": "FB_A", "requirement": "x", "unit": "A"}], spec=sp)
        self.assertTrue(res["ok"])
        self.assertIn("Unit: A", prov.calls[0][1])


if __name__ == "__main__":
    unittest.main()
