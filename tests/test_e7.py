"""E7(U19):設備回授模型(plant feedback)。

情境 / Web 批次 / 互動模擬 / CLI run 共用的延遲跟隨規則(`plc_st.feedback`):
when(ST 布林運算式)成立後經過 delay、不成立後經過 off_delay,target 跟著改變;步驟可停用規則模擬故障。
驗證:時序(到期週期、延遲 0、短脈衝重新計時、非掃描週期倍數)、初始穩態、非 BOOL 目標、驗證錯誤、
停用 / 啟用 / set 衝突、斷電重啟、規則鏈同時求值;**與 E6 快轉相容**(範例、soak_oven 加回授、
30 題題庫隨機回授規則 + 隨機輸入,快轉與逐週期結果完全相同;讀取 ET 的條件不快轉);
範例 examples/brake_lift(4 條規則、2 種故障注入、2 h 待機)與故意改錯的變異;CLI / Web API。"""
import io
import json
import os
import random
import re
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout

from plc_st.benchmark import load_tasks
from plc_st.checker import check
from plc_st.cli import feedback_line, main
from plc_st.feedback import FeedbackModel, duration_ms
from plc_st.interpreter import STError, VirtualPLC
from plc_st.scenario import failures, run_scenario_full
from plc_st.web import State, handle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


LIFT = _read("examples", "brake_lift.st")
LIFT_SC = json.loads(_read("examples", "brake_lift.scenario.json"))
OVEN = _read("examples", "soak_oven.st")

BRAKE = """PROGRAM brake
VAR_INPUT I_Run : BOOL; I_BrakeReleased : BOOL; I_Retracted : BOOL; I_Temp : REAL; END_VAR
VAR_OUTPUT Q_BrakeRelease : BOOL; Q_Motor : BOOL; Q_Extend : BOOL; Q_Heat : BOOL; END_VAR
VAR t : TON; END_VAR
Q_BrakeRelease := I_Run;
Q_Motor := I_Run AND I_BrakeReleased;
Q_Extend := I_Run;
Q_Heat := I_Run;
t(IN := I_Run, PT := T#10s);
END_PROGRAM"""
RULE = {"name": "brake", "when": "Q_BrakeRelease", "target": "I_BrakeReleased", "delay": "500ms"}


def _trace(rules, steps, src=BRAKE, scan_ms=100, names=("I_BrakeReleased", "Q_Motor")):
    """[(cycle, {name: 值})]:每個週期結束後(含回授寫入)的值。steps: [(週期數, {輸入: 值})]。"""
    plc = VirtualPLC(src, scan_ms=scan_ms)
    m = FeedbackModel(plc, rules).start()
    out = [(0, {n: plc.get(n) for n in names})]
    for n, sets in steps:
        for k, v in sets.items():
            plc.set_input(k, v)
        for _ in range(n):
            plc.scan(1)
            m.after_scan()
            out.append((plc.cycles, {k: plc.get(k) for k in names}))
    return out


def _first(trace, name, value):
    return next(c for c, v in trace if v[name] == value)


def _both(src, spec):
    out = []
    for fast in (False, True):
        try:
            r = run_scenario_full(src, spec, fast=fast)
            r.pop("fast_forward")
        except STError as e:
            r = ("ERR", str(e), getattr(e, "step_index", None))
        out.append(json.loads(json.dumps(r, default=str)))
    return out


class TimingTest(unittest.TestCase):
    def test_delay_exact_cycle(self):
        """Q 在第 1 週期 ON、延遲 500 ms(掃描 100 ms):第 6 週期結束時(t = 600 ms)目標 TRUE,程式第 7 週期讀到。"""
        tr = _trace([RULE], [(10, {"I_Run": True})])
        self.assertEqual(_first(tr, "I_BrakeReleased", True), 6)
        self.assertEqual(_first(tr, "Q_Motor", True), 7)

    def test_zero_delay_next_scan(self):
        tr = _trace([dict(RULE, delay=0)], [(4, {"I_Run": True})])
        self.assertEqual(_first(tr, "I_BrakeReleased", True), 1)
        self.assertEqual(_first(tr, "Q_Motor", True), 2)

    def test_delay_not_multiple_of_scan(self):
        """延遲 250 ms、掃描 100 ms:第一個 t - 開始 >= 250 的週期(第 4 週期,t = 400)。"""
        tr = _trace([dict(RULE, delay="250ms")], [(8, {"I_Run": True})])
        self.assertEqual(_first(tr, "I_BrakeReleased", True), 4)

    def test_off_delay(self):
        tr = _trace([dict(RULE, off_delay="0.3s")], [(10, {"I_Run": True}), (10, {"I_Run": False})])
        self.assertEqual(_first(tr[11:], "I_BrakeReleased", False), 14)  # 第 11 週期 OFF,+300 ms

    def test_short_pulse_retimes(self):
        """條件只成立 300 ms(< 延遲 500 ms):目標不動;再次成立時重新計時。"""
        tr = _trace([RULE], [(3, {"I_Run": True}), (5, {"I_Run": False}), (10, {"I_Run": True})])
        self.assertTrue(all(not v["I_BrakeReleased"] for c, v in tr if c <= 8))
        self.assertEqual(_first(tr, "I_BrakeReleased", True), 9 + 5)  # 第 9 週期再次成立,+500 ms

    def test_initial_settle_and_override(self):
        r = {"when": "NOT Q_Extend", "target": "I_Retracted", "delay": "1s"}
        plc = VirtualPLC(BRAKE)
        FeedbackModel(plc, [r]).start()
        self.assertIs(plc.get("I_Retracted"), True)  # 一開始就在後退到位(穩態)
        plc = VirtualPLC(BRAKE)
        FeedbackModel(plc, [dict(r, initial=False)]).start()
        self.assertIs(plc.get("I_Retracted"), False)
        tr = _trace([dict(r, initial=False)], [(12, {})], names=("I_Retracted",))
        self.assertEqual(_first(tr, "I_Retracted", True), 10)  # initial 與條件不同:從時間 0 開始計 1 s

    def test_numeric_target(self):
        r = {"name": "temp", "when": "Q_Heat", "target": "I_Temp", "delay": "2s", "value": 80.5, "off_value": 20.0}
        tr = _trace([r], [(25, {"I_Run": True})], names=("I_Temp",))
        self.assertEqual(tr[0][1]["I_Temp"], 20.0)
        self.assertEqual(_first(tr, "I_Temp", 80.5), 21)

    def test_chain_simultaneous(self):
        """規則 B 讀規則 A 的目標:同一週期到期的規則同時寫入,B 下一週期才看到 A 的新值。"""
        rules = [dict(RULE, delay=0), {"name": "b", "when": "I_BrakeReleased", "target": "I_Retracted", "initial": False}]
        tr = _trace(rules, [(4, {"I_Run": True})], names=("I_BrakeReleased", "I_Retracted"))
        self.assertEqual((_first(tr, "I_BrakeReleased", True), _first(tr, "I_Retracted", True)), (1, 2))

    def test_durations(self):
        self.assertEqual([duration_ms(x, "d") for x in (500, 0, "500ms", "0.5s", "2min", "1.5h", "T#1s500ms", "1 d", 12.4)],
                         [500, 0, 500, 500, 120000, 5400000, 1500, 86400000, 12])
        for bad in ("abc", "-1s", -5, True, None, [1], "5 parsecs"):
            with self.assertRaises(STError):
                duration_ms(bad, "delay")


class ValidationTest(unittest.TestCase):
    def err(self, rules, pat):
        with self.assertRaises(STError) as cm:
            FeedbackModel(VirtualPLC(BRAKE), rules).start()
        self.assertRegex(str(cm.exception), pat)

    def test_errors(self):
        self.err([{"when": "Q_Motor"}], "needs a 'target'")
        self.err([dict(RULE, target="I_Nope")], "unknown target variable I_Nope")
        self.err([dict(RULE, target="Q_Motor")], "Q_Motor is an output of the program")
        self.err([RULE, dict(RULE, name="b")], "driven by two rules")
        self.err([RULE, dict(RULE, target="I_Retracted")], "duplicate rule name")
        self.err([dict(RULE, when="Q_Motor AND")], r"rule 'brake': when:")
        self.err([dict(RULE, delay="soon")], "is not a duration")
        self.err([dict(RULE, dealy="1s")], r"unknown field\(s\) dealy")
        self.err([{"when": "Q_Heat", "target": "I_Temp"}], "not BOOL; give both 'value' and 'off_value'")
        self.err([dict(RULE, when="t.ET")], "when is not BOOL")
        self.err([dict(RULE, when="Q_Missing")], r"rule 'brake': when: .*Q_Missing")
        self.err([dict(RULE, initial="yes")], "initial must be true or false")
        self.err({"x": 1}, "must be a list")

    def test_empty_is_noop(self):
        m = FeedbackModel(VirtualPLC(BRAKE), None).start()
        self.assertFalse(m)
        self.assertIsNone(m.quiet())
        self.assertEqual(m.summary(), [])


class ScenarioTest(unittest.TestCase):
    def spec(self, steps, **kw):
        return dict({"scan_ms": 100, "feedback": [RULE]}, steps=steps, **kw)

    def test_expect_sees_feedback_at_step_end(self):
        r = run_scenario_full(BRAKE, self.spec([
            {"set": {"I_Run": True}, "ms": 500, "expect": {"I_BrakeReleased": False}},
            {"ms": 100, "expect": {"I_BrakeReleased": True, "Q_Motor": False}},
            {"ms": 100, "expect": {"Q_Motor": True}}]))
        self.assertTrue(all(s["passed"] for s in r["steps"]), r["steps"])
        self.assertEqual(r["feedback"][0]["fires"], 1)
        self.assertIs(r["feedback"][0]["state"], True)

    def test_set_on_driven_target_is_error(self):
        with self.assertRaises(STError) as cm:
            run_scenario_full(BRAKE, self.spec([{"ms": 100}, {"name": "x", "set": {"i_brakereleased": True}}]))
        self.assertIn("i_brakereleased is driven by feedback rule 'brake'", str(cm.exception))
        self.assertIn('"feedback": {"brake": false}', str(cm.exception))
        self.assertEqual(cm.exception.step_index, 1)

    def test_disable_enable(self):
        """停用:目標維持原值、可被 set;重新啟用:以目前值為起點再跟隨。"""
        r = run_scenario_full(BRAKE, self.spec([
            {"set": {"I_Run": True}, "ms": 1000, "expect": {"I_BrakeReleased": True}},
            {"feedback": {"brake": False}, "set": {"I_Run": False}, "ms": 1000, "expect": {"I_BrakeReleased": True}},
            {"set": {"I_BrakeReleased": False}, "ms": 100, "expect": {"I_BrakeReleased": False}},
            {"feedback": {"brake": True}, "set": {"I_Run": True}, "ms": 400, "expect": {"I_BrakeReleased": False}},
            {"ms": 200, "expect": {"I_BrakeReleased": True}}]))
        self.assertEqual(failures(r["steps"]), [])
        self.assertEqual(r["feedback"][0]["fires"], 2)

    def test_initially_disabled_rule(self):
        r = run_scenario_full(BRAKE, self.spec([
            {"set": {"I_Run": True}, "ms": 1000, "expect": {"I_BrakeReleased": False}},
            {"feedback": {"brake": True}, "ms": 600, "expect": {"I_BrakeReleased": True}}],
            feedback=[dict(RULE, enabled=False)]))
        self.assertEqual(failures(r["steps"]), [])

    def test_unknown_rule_toggle(self):
        with self.assertRaises(STError) as cm:
            run_scenario_full(BRAKE, self.spec([{"feedback": {"brak": False}}]))
        self.assertIn("unknown feedback rule 'brak' (rules: brake)", str(cm.exception))
        with self.assertRaises(STError):
            run_scenario_full(BRAKE, self.spec([{"feedback": {"brake": "off"}}]))

    def test_restart_keeps_device_state(self):
        """PLC 斷電再上電(輸入回初值),設備狀態不變:啟用中的規則立即寫回目前回授值。"""
        r = run_scenario_full(BRAKE, self.spec([
            {"set": {"I_Run": True}, "ms": 1000},
            {"restart": "cold", "cycles": 0, "expect": {"I_BrakeReleased": True, "I_Run": False}},
            {"ms": 100, "expect": {"I_BrakeReleased": True}},
            {"ms": 300, "expect": {"I_BrakeReleased": False}}],  # 重啟後輸出 OFF,off_delay 300 ms 後跟著放掉
            feedback=[dict(RULE, off_delay=300)]))
        self.assertEqual(failures(r["steps"]), [])

    def test_invariant_sees_scan_view(self):
        """不變式在回授寫入前求值(該週期程式讀到的輸入 + 產生的輸出),不會因 1 週期延遲誤報。"""
        r = run_scenario_full(BRAKE, self.spec([{"set": {"I_Run": True}, "ms": 2000}],
                                               invariants=[{"name": "motor needs brake", "expr": "I_BrakeReleased OR NOT Q_Motor"}]))
        self.assertEqual(failures(r["steps"]), [])

    def test_no_feedback_result_unchanged(self):
        r = run_scenario_full(BRAKE, {"steps": [{"set": {"I_Run": True}, "ms": 100}]})
        self.assertEqual(r["feedback"], [])


class FastForwardTest(unittest.TestCase):
    def test_example_identical(self):
        a, b = _both(LIFT, LIFT_SC)
        self.assertEqual(a, b)
        t0 = time.monotonic()
        r = run_scenario_full(LIFT, LIFT_SC)
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertGreater(r["fast_forward"]["skipped"], r["fast_forward"]["cycles"] * 0.99)

    def test_soak_oven_with_feedback(self):
        """soak_oven:爐溫到達改由回授規則產生(加熱 30 min 後到溫、關加熱 20 min 後降溫)— 約 4 h,快轉與逐週期相同。"""
        spec = {"scan_ms": 100, "feedback": [{"name": "爐溫", "when": "Q_Heater", "target": "I_TempReached",
                                              "delay": "30min", "off_delay": "20min"}],
                "steps": [{"set": {"I_EStopOk": True}, "ms": 100},
                          {"set": {"I_Start": True}, "ms": 200, "expect": {"st": "HEAT"}},
                          # 第 2 週期(t = 200 ms)開始加熱 → 1800.2 s 到溫 → 下一週期進入保溫
                          {"set": {"I_Start": False}, "ms": 1800000, "expect": {"st": "SOAK", "I_TempReached": True}},
                          {"ms": 7200200, "expect": {"st": "COOL"}},
                          {"ms": 1800000, "expect": {"st": "DONE", "I_TempReached": False}},
                          {"set": {"I_Start": True}, "ms": 200, "expect": {"st": "HEAT"}},
                          {"feedback": {"爐溫": False}, "set": {"I_Start": False, "I_TempReached": False},
                           "ms": 2700100, "expect": {"st": "ALARM"}}]}
        a, b = _both(OVEN, spec)
        self.assertEqual(a, b)
        self.assertEqual(failures(b["steps"]), [])
        r = run_scenario_full(OVEN, spec)
        self.assertGreater(r["fast_forward"]["skipped"], 130000)

    def test_condition_reading_et(self):
        """條件讀取前進中計時器的 ET(`t.ET >= T#3s`):不快轉越過,結果相同。"""
        spec = {"scan_ms": 100, "feedback": [{"name": "et", "when": "t.ET >= T#3s", "target": "I_BrakeReleased"}],
                "steps": [{"set": {"I_Run": True}, "ms": 3000, "expect": {"I_BrakeReleased": False}},
                          {"ms": 100, "expect": {"I_BrakeReleased": True}}, {"ms": 600000}]}  # ET 第 31 週期到 3 s
        a, b = _both(BRAKE, spec)
        self.assertEqual(a, b)
        self.assertEqual(failures(b["steps"]), [])

    def test_random_bench_feedback(self):
        """30 題題庫中有計時器的參考解:隨機回授規則(輸出 / NOT 輸出 → 未被情境設定的 BOOL 輸入、隨機延遲)
        + 隨機輸入段落,快轉與逐週期的逐步結果(期望全部輸出與目標)、回授觸發次數完全相同。"""
        rng = random.Random(20261211)
        n = 0
        for task in load_tasks():
            src = task.reference
            if not re.search(r"\bTO[NF]\b|\bTP\b", src):
                continue
            plc = VirtualPLC(src)
            ins = [d["name"] for d in plc.ast["decls"] if d["section"] == "input" and str(d["type"]).upper() == "BOOL"
                   and d["name"].lower() not in plc.arrays]
            outs = [d["name"] for d in plc.ast["decls"] if d["section"] == "output" and str(d["type"]).upper() == "BOOL"
                    and d["name"].lower() not in plc.arrays]
            if len(ins) < 2 or not outs:
                continue
            for trial in range(2):
                tg = rng.sample(ins, min(2, len(ins) - 1))
                free = [x for x in ins if x not in tg]
                rules = [{"name": f"r{k}", "target": t,
                          "when": ("NOT " if rng.random() < 0.3 else "") + rng.choice(outs),
                          "delay": rng.choice([0, 100, 250, 1000, 3000, 45000]),
                          "off_delay": rng.choice([0, 300, 2000, 60000])} for k, t in enumerate(tg)]
                steps = []
                for i in range(10):
                    st = {"set": {x: rng.random() < 0.5 for x in free if rng.random() < 0.4},
                          "ms": rng.choice([100, 300, 500, 3000, 20000, 90000]),
                          "expect": {o: False for o in outs + tg}}
                    if rng.random() < 0.15:
                        st["feedback"] = {rng.choice(rules)["name"]: rng.random() < 0.5}
                    steps.append(st)
                spec = {"scan_ms": 100, "feedback": rules, "steps": steps}
                a, b = _both(src, spec)
                self.assertEqual(a, b, f"{task.id} trial {trial}")
                n += 1
        self.assertGreaterEqual(n, 16)


class ExampleTest(unittest.TestCase):
    def test_clean_and_passing(self):
        self.assertEqual([str(i) for i in check(LIFT)], [])
        r = run_scenario_full(LIFT, LIFT_SC)
        self.assertEqual(failures(r["steps"]), [])
        self.assertEqual(r["coverage"]["percent"], 100.0)
        self.assertEqual({x["name"]: x["fires"] for x in r["feedback"]},
                         {"煞車放開": 13, "下降到底": 6, "上升到頂": 8, "夾爪夾緊": 4})
        self.assertGreaterEqual(r["steps"][-1]["t_ms"], 7200 * 1000)

    def test_mutants_caught(self):
        """故意改錯的程式都會被情境抓到(回授規則讓「等回授 / 逾時 / 保持夾緊」可以被測)。"""
        mutants = {
            "不等煞車確認就驅動馬達": ("Q_MotorDown := st = E_Lift#DOWN AND I_BrakeReleased;", "Q_MotorDown := st = E_Lift#DOWN;"),
            "沒有回授逾時": ("(NOT I_EStopOk OR tWd.Q)", "(NOT I_EStopOk)"),
            "警報時放開工件": ("Q_Grip := st = E_Lift#GRIP OR carrying;", "Q_Grip := st = E_Lift#GRIP OR st = E_Lift#UP;"),
            "不等夾緊確認就上升": ("    IF I_Gripped THEN\n      carrying := TRUE;", "    IF TRUE THEN\n      carrying := TRUE;"),
            "回原點也計數": ("      IF carrying THEN\n        nDone := nDone + 1;\n      END_IF;", "      nDone := nDone + 1;"),
        }
        for name, (a, b) in mutants.items():
            self.assertEqual(LIFT.count(a), 1, name)
            r = run_scenario_full(LIFT.replace(a, b), LIFT_SC)
            self.assertTrue(failures(r["steps"]), name)

    def test_without_feedback_needs_events(self):
        """同一情境拿掉回授規則:第一個循環就無法完成(需要手寫數十個輸入事件才能跑完)。"""
        spec = {k: v for k, v in LIFT_SC.items() if k != "feedback"}
        spec["steps"] = [{k: v for k, v in s.items() if k != "feedback"} for s in LIFT_SC["steps"][:3]]
        r = run_scenario_full(LIFT, spec)
        self.assertTrue(failures(r["steps"]))  # 沒有上極限回授:連啟動都不行(IDLE 需要 I_AtTop)


class CliWebTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(list(args))
        return rc, out.getvalue(), err.getvalue()

    def test_cli_test(self):
        f, s = os.path.join(ROOT, "examples", "brake_lift.st"), os.path.join(ROOT, "examples", "brake_lift.scenario.json")
        rc, out, _ = self.cli("test", f, s)
        lines = out.splitlines()
        self.assertEqual(rc, 0)
        self.assertRegex(lines[0], r"^模擬 2 h 0 min 48 s\(72,478 個掃描週期;快轉跳過 ")
        self.assertEqual(lines[1:], ["設備回授 4 條規則 · 觸發 31 次(煞車放開 13、下降到底 6、上升到頂 8、夾爪夾緊 4)",
                                     "PASS", "CASE 覆蓋率 8/8 個標籤(100%)"])
        rc, out, _ = self.cli("test", f, s, "--json")
        self.assertEqual(len(json.loads(out)["feedback"]), 4)
        rc, out, _ = self.cli("test", os.path.join(ROOT, "examples", "motor.st"),
                              os.path.join(ROOT, "examples", "motor_scenario.json"))
        self.assertEqual(out, "PASS\n")  # 沒有回授規則時輸出不變

    def test_manual_section(self):
        """手冊 8.5 的指令列輸出與實際執行結果相同(耗時除外);run 指令可執行。"""
        man = _read("docs", "user_manual.md")
        i = man.index("### 8.5 設備回授模型")
        blocks = man[i:man.index("\n#", i + 1)].split("```")[1::2]
        cmd = next(b for b in blocks if b.strip().startswith("plc-st test")).strip().splitlines()
        want = blocks[blocks.index(next(b for b in blocks if b.strip().startswith("plc-st test"))) + 1].strip().splitlines()
        rc, out, _ = self.cli(*cmd[0].split()[1:])
        got = out.rstrip("\n").splitlines()
        self.assertEqual(rc, 0)
        self.assertEqual(re.sub(r"耗時 [\d.]+ s", "", got[0]), re.sub(r"耗時 [\d.]+ s", "", want[0]))
        self.assertEqual(got[1:], want[1:])
        rc, out, _ = self.cli(*cmd[1].split()[1:])
        self.assertEqual((rc, len(out.splitlines())), (0, 41))

    def test_feedback_line(self):
        self.assertEqual(feedback_line([{"name": "a", "fires": 2, "enabled": True}, {"name": "b", "fires": 0, "enabled": False}]),
                         "設備回授 2 條規則 · 觸發 2 次(a 2、b 0)· 結束時停用:b")

    def test_cli_run_feedback(self):
        st = os.path.join(self.tmp, "b.st")
        with open(st, "w", encoding="utf-8") as fh:
            fh.write(BRAKE)
        fb = os.path.join(self.tmp, "fb.json")
        with open(fb, "w", encoding="utf-8") as fh:
            json.dump([RULE], fh)
        rc, out, _ = self.cli("run", st, "--cycles", "8", "--scan-ms", "100", "--set", "I_Run=true", "--feedback", fb)
        rows = list(csv_rows(out))
        col = rows[0].index("I_BrakeReleased")
        # 第 1 週期輸出 ON,t = 600 ms(第 6 週期結束)回授寫入;波形取樣在寫入前 → 第 7 列起為 TRUE
        self.assertEqual([r[col] for r in rows[1:]], ["False"] * 6 + ["True"] * 2)
        sc = os.path.join(ROOT, "examples", "brake_lift.scenario.json")  # 情境檔也可以(取其 feedback)
        rc, out, _ = self.cli("run", os.path.join(ROOT, "examples", "brake_lift.st"), "--cycles", "3", "--feedback", sc)
        rows = list(csv_rows(out))
        self.assertEqual(rows[1][rows[0].index("I_AtTop")], "True")
        rc, out, err = self.cli("run", st, "--set", "I_BrakeReleased=true", "--feedback", fb)
        self.assertEqual(rc, 1)
        self.assertIn("I_BrakeReleased is driven by feedback rule 'brake'", err)

    def test_web_test_and_run(self):
        sc = json.dumps(LIFT_SC)
        code, j = handle("POST", "/api/test", {"code": LIFT, "scenario": sc}, State())
        self.assertEqual(code, 200)
        self.assertTrue(j["passed"])
        self.assertEqual(sum(x["fires"] for x in j["feedback"]), 31)
        ev = [{"cycle": 1, "name": "I_EStopOk", "value": True}, {"cycle": 3, "name": "I_Start", "value": True},
              {"cycle": 5, "name": "I_Start", "value": False}]
        p = {"code": LIFT, "scan_ms": 100, "cycles": 160, "events": ev, "feedback": LIFT_SC}
        code, short = handle("POST", "/api/run", p, State())
        self.assertEqual(code, 200)
        self.assertEqual(sorted(short["feedback"]["driven"]), ["I_AtBottom", "I_AtTop", "I_BrakeReleased", "I_Gripped"])
        cols = short["columns"]
        st = [r[cols.index("st")] for r in short["rows"]]
        self.assertIn(30, st)  # 走到 GRIP
        self.assertEqual(st[-1], 0)  # 完成回到 IDLE
        code, long = handle("POST", "/api/run", dict(p, long=True), State())
        # 長時程模式的變化點 = 逐週期批次中數值有變化的列
        changes, last = [], None
        for r in short["rows"]:
            if r[2:] != last:
                changes.append(r)
                last = r[2:]
        if changes[-1] is not short["rows"][-1]:
            changes.append(short["rows"][-1])
        self.assertEqual(long["rows"], changes)
        code, j = handle("POST", "/api/run", dict(p, events=ev + [{"cycle": 9, "name": "I_AtTop", "value": False}]), State())
        self.assertEqual(code, 400)
        self.assertIn("I_AtTop is driven by feedback rule '上升到頂'", j["error"])

    def test_web_long_brake(self):
        """長時程批次 + 回授:2 h,快轉,結束狀態與情境一致。"""
        ev = [{"cycle": 1, "name": "I_EStopOk", "value": True}, {"cycle": 3, "name": "I_Start", "value": True},
              {"cycle": 5, "name": "I_Start", "value": False}]
        code, j = handle("POST", "/api/run", {"code": LIFT, "scan_ms": 100, "cycles": 72000, "events": ev,
                                              "feedback": LIFT_SC["feedback"], "long": True}, State())
        self.assertEqual(code, 200)
        last = dict(zip(j["columns"], j["rows"][-1]))
        self.assertEqual((last["st"], last["nDone"]), (0, 1))
        self.assertGreater(j["long"]["skipped"], 70000)

    def test_web_sim(self):
        s = State()
        code, j = handle("POST", "/api/sim/start", {"code": LIFT, "scan_ms": 100, "feedback": LIFT_SC["feedback"]}, s)
        self.assertEqual(code, 200)
        self.assertEqual(len(j["feedback"]["driven"]), 4)
        row = dict(zip(j["columns"], j["row"]))
        self.assertIs(row["I_AtTop"], True)  # 初始穩態(initial: true)
        sid = j["id"]
        code, j = handle("POST", "/api/sim/step", {"id": sid, "cycles": 2, "set": {"I_EStopOk": True, "I_Start": True}}, s)
        code, j = handle("POST", "/api/sim/step", {"id": sid, "cycles": 60, "set": {"I_Start": False}}, s)
        cols = ["cycle", "time_ms"] + list(dict(zip(handle("POST", "/api/sim/start", {"code": LIFT}, State())[1]["columns"][2:], [0] * 99)))
        rows = [dict(zip(cols, r)) for r in j["rows"]]
        self.assertTrue(any(r["I_AtBottom"] for r in rows))
        code, j = handle("POST", "/api/sim/step", {"id": sid, "set": {"I_Gripped": True}}, s)
        self.assertEqual(code, 400)
        self.assertIn("driven by feedback rule '夾爪夾緊'", j["error"])
        code, j = handle("POST", "/api/sim/step", {"id": sid, "restart": "warm"}, s)
        self.assertEqual(code, 200)
        code, j = handle("POST", "/api/sim/start", {"code": LIFT, "feedback": [{"when": "x"}]}, State())
        self.assertEqual(code, 400)
        code, j = handle("POST", "/api/sim/start", {"code": LIFT}, State())
        self.assertIsNone(j["feedback"])  # 沒有規則:與 E6 前相同


def csv_rows(text):
    import csv
    return csv.reader(io.StringIO(text))


if __name__ == "__main__":
    unittest.main()
