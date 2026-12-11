"""E6(U18):長時程模擬 — 計時器快轉。

虛擬 PLC 在「一個掃描週期除了計時器經過時間以外狀態完全不變、也沒有讀取前進中計時器 ET」時,
直接跳到下一個計時器到期前(`VirtualPLC.scan(n, fast=True)`、`ff_begin` / `ff_end`)。
驗證重點是**結果與逐週期執行完全相同**:30 題題庫參考解與 examples/ 情境(含拉長 20 倍)逐步結果與 CASE 覆蓋率、
隨機輸入下每段之後的完整內部狀態(變數、FB 內部、計時器經過時間、命中次數、週期數)、
讀取 ET 的程式 / 不變式 / observe、TOF / TP / LTON / 計時器陣列 / FB 內計時器 / 一週期呼叫兩次、執行期錯誤發生的週期;
7200 s 等級情境(examples/soak_oven)數秒內跑完;CLI `plc-st test --no-fast`、Web `/api/run` 長時程模式(變化點)。"""
import io
import json
import os
import random
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from plc_st import web
from plc_st.benchmark import load_tasks
from plc_st.cli import main
from plc_st.interpreter import STError, VirtualPLC
from plc_st.scenario import fmt_duration, long_run_line, run_scenario_full
from plc_st.web import State, handle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


OVEN = _read("examples", "soak_oven.st")
OVEN_SC = json.loads(_read("examples", "soak_oven.scenario.json"))
EXAMPLE_SCENARIOS = {
    "clamp_resume.happy.json": "clamp_resume.st", "clamp_resume.scenario.json": "clamp_resume.st",
    "datetime_demo.scenario.json": "datetime_demo.st", "enum_station.scenario.json": "enum_station.st",
    "fb_array_axes.scenario.json": "fb_array_axes.st", "motor_scenario.json": "motor.st",
    "qualifiers_m34_scenario.json": "qualifiers_m34.st",
}  # soak_oven(約 4 h)另在 LongScenarioTest 比對,不放進拉長 20 倍的迴圈


def _pairs():
    out = [(t.id, t.reference, t.scenario) for t in load_tasks()]
    for j, s in EXAMPLE_SCENARIOS.items():
        out.append((j, _read("examples", s), _read("examples", j)))
    return out


def _stretch(spec, f):
    spec = json.loads(spec) if isinstance(spec, str) else json.loads(json.dumps(spec))
    for st in spec["steps"]:
        if "ms" in st:
            st["ms"] *= f
        elif "cycles" in st:
            st["cycles"] *= f
    return spec


_SLOW = {}


def _oven_slow():
    """soak_oven 情境逐週期執行一次(約 5 s),多個測試共用。"""
    if not _SLOW:
        _SLOW["r"] = run_scenario_full(OVEN, OVEN_SC, fast=False)
    return json.loads(json.dumps(_SLOW["r"]))


def _both(src, spec, **kw):
    """(逐週期, 快轉) 的 run_scenario_full 結果;執行期錯誤時為 ("ERR", 訊息, 步驟)。"""
    out = []
    for fast in (False, True):
        try:
            r = run_scenario_full(src, spec, fast=fast, **kw)
        except STError as e:
            r = ("ERR", str(e), getattr(e, "step_index", None))
        out.append(r)
    return out


def _state(plc):
    """完整內部狀態(與實例身分無關,可跨兩個 VirtualPLC 比較)。"""
    s, timers = plc._ff_capture()
    cov = sorted(str((sorted(r["hits"].items(), key=str), r["unmatched"])) for r in (plc.coverage or {}).values())
    return s, [(e, t.v["ET"], t.v["Q"]) for t, e in timers], plc.cycles, plc.time_ms, cov


def _lockstep(src, events, scan_ms=10, coverage=True):
    """events: [(週期數, {輸入: 值})]。逐週期與快轉兩個 PLC 同步執行,每段之後比較完整內部狀態。"""
    a, b = VirtualPLC(src, scan_ms=scan_ms), VirtualPLC(src, scan_ms=scan_ms)
    if coverage:
        a.coverage, b.coverage = {}, {}
    for n, sets in events:
        for k, v in sets.items():
            a.set_input(k, v)
            b.set_input(k, v)
        a.scan(n)
        b.scan(n, fast=True)
        if _state(a) != _state(b):
            return a, b, False
    return a, b, True


class EquivalenceTest(unittest.TestCase):
    def test_bench_and_examples_identical(self):
        """30 題題庫參考解 + examples/ 7 個情境,原長度與拉長 20 倍:逐步結果、不變式違反週期、覆蓋率完全相同。"""
        skipped = total = 0
        for name, src, scn in _pairs():
            for f in (1, 20):
                a, b = _both(src, _stretch(scn, f))
                if isinstance(b, dict):
                    ffa, ffb = a.pop("fast_forward"), b.pop("fast_forward")
                    self.assertFalse(ffa["enabled"])
                    self.assertEqual(ffa["skipped"], 0)
                    self.assertEqual(ffa["cycles"], ffb["cycles"])
                    skipped += ffb["skipped"]
                    total += ffb["cycles"]
                self.assertEqual(a, b, f"{name} ×{f}")
        self.assertGreater(skipped, total * 0.5)  # 拉長後大部分週期被快轉

    def test_random_inputs_full_state(self):
        """隨機輸入 / 隨機段長:每段之後完整內部狀態相同(含計時器經過時間、CASE 命中次數)。"""
        rng = random.Random(20261211)
        progs = [(t.id, t.reference) for t in load_tasks() if "TON" in t.reference or "TOF" in t.reference
                 or "TP" in t.reference][:14]
        progs += [(f, _read("examples", f)) for f in ("soak_oven.st", "clamp_resume.st", "fb_array_axes.st",
                                                    "enum_station.st", "motor.st")]
        for name, src in progs:
            plc = VirtualPLC(src)
            ins = [(n, plc.types[n]) for n, s in plc.section.items()
                   if s == "input" and n in plc.types and n not in plc.arrays]
            for trial in range(2):
                ev = []
                for _ in range(12):
                    sets = {}
                    for n, t in ins:
                        if rng.random() < 0.3:
                            if t == "BOOL":
                                sets[n] = rng.random() < 0.5
                            elif t in ("INT", "DINT", "UINT", "UDINT", "SINT", "USINT"):
                                sets[n] = rng.randint(0, 100)
                            elif t in ("REAL", "LREAL"):
                                sets[n] = rng.uniform(0, 150)
                    ev.append((rng.choice([1, 3, 40, 700, 4000]), sets))
                _, _, ok = _lockstep(src, ev, scan_ms=rng.choice([10, 100]))
                self.assertTrue(ok, f"{name} trial {trial}")


TIMERS = """PROGRAM p
VAR_INPUT go : BOOL; pt : TIME := T#5s; END_VAR
VAR_OUTPUT q1, q2, q3, q4 : BOOL; et : TIME; n : INT; END_VAR
VAR t1 : TON; t2 : TOF; t3 : TP; t4 : LTON; t5 : TON_LTIME; ta : ARRAY[0..2] OF TON; i : INT; END_VAR
t1(IN := go, PT := pt);
t2(IN := go, PT := T#3s);
t3(IN := go, PT := T#7s);
t4(IN := go, PT := LT#9s);
t5(IN := go, PT := LT#2s);
FOR i := 0 TO 2 DO
  ta[i](IN := go, PT := T#1s * (i + 1));
END_FOR;
q1 := t1.Q; q2 := t2.Q; q3 := t3.Q; q4 := t4.Q AND t5.Q AND ta[2].Q;
IF t1.Q AND NOT q1 THEN n := n + 1; END_IF;
END_PROGRAM"""

FB_TIMER = """FUNCTION_BLOCK FB_Delay
VAR_INPUT x : BOOL; d : TIME; END_VAR
VAR_OUTPUT y : BOOL; END_VAR
VAR t : TON; END_VAR
t(IN := x, PT := d);
t(IN := x, PT := d);  (* 同一週期呼叫兩次:經過時間每週期加兩倍 *)
y := t.Q;
END_FUNCTION_BLOCK
PROGRAM p
VAR_INPUT go : BOOL; END_VAR
VAR_OUTPUT y1, y2 : BOOL; END_VAR
VAR a : FB_Delay; b : ARRAY[1..2] OF FB_Delay; END_VAR
a(x := go, d := T#4s);
b[1](x := go, d := T#10s);
b[2](x := NOT go, d := T#6s);
y1 := a.y;
y2 := b[1].y AND b[2].y;
END_PROGRAM"""

ET_READ = """PROGRAM p
VAR_INPUT go : BOOL; END_VAR
VAR_OUTPUT warn, warn2, done : BOOL; et2 : TIME; END_VAR
VAR t : TON; u : TON; END_VAR
t(IN := go, PT := T#10s);
IF t.ET >= T#3s THEN warn := TRUE; END_IF;   (* 以 ET 判斷的門檻:不可快轉跳過 *)
u(IN := go, PT := T#10s, ET => et2);
warn2 := et2 > T#7s;
done := t.Q;
END_PROGRAM"""


class SemanticsTest(unittest.TestCase):
    def assertLockstep(self, src, events, scan_ms=10):
        a, b, ok = _lockstep(src, events, scan_ms)
        self.assertTrue(ok, (a.snapshot(), b.snapshot()))
        return a, b

    def test_all_timer_kinds(self):
        """TON / TOF / TP / LTON / TON_LTIME / 計時器陣列;執行中改 PT。"""
        ev = [(1, {"go": True}), (250, {}), (3000, {}), (1, {"go": False}), (5000, {}),
              (1, {"go": True, "pt": "T#20s"}), (900, {"pt": "T#2s"}), (3000, {}), (1, {"go": False}), (100000, {})]
        _, b = self.assertLockstep(TIMERS, ev)
        self.assertGreater(b.ff_stats["skipped"], 100000)

    def test_timer_in_fb_and_fb_array_called_twice(self):
        ev = [(1, {"go": True}), (10000, {}), (1, {"go": False}), (10000, {}), (1, {"go": True}), (777, {})]
        _, b = self.assertLockstep(FB_TIMER, ev, scan_ms=7)
        self.assertGreater(b.ff_stats["skipped"], 10000)

    def test_et_read_is_not_skipped(self):
        """程式讀取前進中計時器的 ET(成員讀取與 `ET =>`)時不快轉;門檻成立的週期與逐週期相同。"""
        a, b = self.assertLockstep(ET_READ, [(1, {"go": True}), (2000, {})])
        self.assertTrue(b.get("warn") and b.get("warn2") and b.get("done"))
        self.assertLess(b.ff_stats["skipped"], 1000)  # 只在兩個計時器都到期後(狀態完全靜止)才跳
        a, b = self.assertLockstep(ET_READ, [(1, {"go": True}), (299, {}), (1, {}), (400, {})])
        self.assertTrue(b.get("warn"))
        a, b = self.assertLockstep(ET_READ, [(1, {"go": True}), (298, {})])
        self.assertFalse(b.get("warn"))

    def test_invariant_and_observe_reading_et(self):
        src = "PROGRAM p\nVAR_INPUT go : BOOL; END_VAR\nVAR t : TON; END_VAR\nt(IN := go, PT := T#1h);\nEND_PROGRAM"
        spec = {"scan_ms": 100, "invariants": [{"name": "ET 小於 30 min", "expr": "t.ET < T#30m"}],
                "steps": [{"set": {"go": True}, "ms": 3600200, "expect": {"t.Q": True},
                           "observe": {"t.Q": [False, True]}}]}
        a, b = _both(src, spec)
        a.pop("fast_forward"), b.pop("fast_forward")
        self.assertEqual(a, b)
        bad = [c for c in b["steps"][0]["checks"] if not c["pass"]]
        self.assertEqual([(c["var"], c["cycle"]) for c in bad], [("⚠ ET 小於 30 min", 18001)])

    def test_observe_et_values(self):
        src = "PROGRAM p\nVAR_INPUT go : BOOL; END_VAR\nVAR t : TON; END_VAR\nt(IN := go, PT := T#1s);\nEND_PROGRAM"
        spec = {"scan_ms": 100, "steps": [{"set": {"go": True}, "ms": 60000,
                                           "observe": {"t.ET": ["T#300ms", "T#1s"]}}]}
        a, b = _both(src, spec)
        a.pop("fast_forward"), b.pop("fast_forward")
        self.assertEqual(a, b)

    def test_program_writing_et(self):
        """程式直接改寫計時器 ET(怪異但合法):ET 與經過時間不一致時不快轉。"""
        src = """PROGRAM p
VAR_INPUT go : BOOL; END_VAR
VAR_OUTPUT q : BOOL; END_VAR
VAR t : TON; END_VAR
t(IN := go, PT := T#2s);
t.ET := T#0s;
q := t.Q;
END_PROGRAM"""
        self.assertLockstep(src, [(1, {"go": True}), (5000, {})])

    def test_static_program_skips_everything(self):
        """沒有計時器在走、狀態完全不變:一次跳過全部剩餘週期(100 萬週期 < 1 s)。"""
        plc = VirtualPLC(_read("examples", "motor.st"))
        t0 = time.monotonic()
        plc.scan(1_000_000, fast=True)
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertEqual((plc.cycles, plc.time_ms), (1_000_000, 10_000_000))
        self.assertGreaterEqual(plc.ff_stats["skipped"], 999_990)

    def test_runtime_error_same_cycle(self):
        """快轉後到期那一週期發生執行期錯誤:錯誤訊息與發生時的週期數相同。"""
        src = """PROGRAM p
VAR_INPUT go : BOOL; END_VAR
VAR t : TON; a : ARRAY[1..3] OF INT; i : INT := 1; END_VAR
t(IN := go, PT := T#1h);
IF t.Q THEN i := 9; END_IF;
a[i] := 1;
END_PROGRAM"""
        res = []
        for fast in (False, True):
            plc = VirtualPLC(src, scan_ms=100)
            plc.set_input("go", True)
            with self.assertRaises(STError) as cm:
                plc.scan(50000, fast=fast)
            res.append((str(cm.exception), plc.cycles))
        self.assertEqual(res[0], res[1])
        self.assertEqual(res[0][1], 36000)  # 第 36001 個週期(ET 到 1 h)出錯,出錯的週期不計入

    def test_warm_restart_in_scenario(self):
        spec = {"scan_ms": 100, "steps": [
            {"set": {"I_EStopOk": True, "I_Start": True}, "ms": 300},
            {"set": {"I_Start": False}, "ms": 1200000},
            {"restart": "warm", "set": {"I_EStopOk": True}, "ms": 3000000, "expect": {"st": "IDLE"}}]}
        a, b = _both(OVEN, spec)
        a.pop("fast_forward"), b.pop("fast_forward")
        self.assertEqual(a, b)

    def test_coverage_hit_counts(self):
        a, b = _oven_slow(), run_scenario_full(OVEN, OVEN_SC)
        self.assertEqual(a["coverage"], json.loads(json.dumps(b["coverage"])))
        hits = {it["label"]: it["hits"] for c in b["coverage"]["cases"] for it in c["items"]}
        self.assertGreater(hits["E_Oven#SOAK"], 70000)  # 跳過的週期也計入命中次數


class LongScenarioTest(unittest.TestCase):
    def test_soak_oven_fast(self):
        """約 4 h(14.7 萬個 100 ms 週期)的情境:快轉 < 2 s、跳過 > 99%,與逐週期結果完全相同、全部 PASS、覆蓋率 100%。"""
        t0 = time.monotonic()
        b = run_scenario_full(OVEN, OVEN_SC)
        secs = time.monotonic() - t0
        self.assertLess(secs, 2.0)
        ff = b.pop("fast_forward")
        self.assertTrue(ff["enabled"])
        self.assertGreater(ff["cycles"], 72000)
        self.assertGreater(ff["skipped"], ff["cycles"] * 0.99)
        self.assertTrue(all(s["passed"] for s in b["steps"]))
        self.assertEqual(b["coverage"]["percent"], 100.0)
        self.assertGreaterEqual(b["steps"][-1]["t_ms"], 7200 * 1000)
        a = _oven_slow()
        a.pop("fast_forward")
        self.assertEqual(a, json.loads(json.dumps(b)))

    def test_spec_switch(self):
        spec = dict(OVEN_SC, fast_forward=False, steps=OVEN_SC["steps"][:3])
        r = run_scenario_full(OVEN, spec)
        self.assertEqual((r["fast_forward"]["enabled"], r["fast_forward"]["skipped"]), (False, 0))
        with self.assertRaises(STError):
            run_scenario_full(OVEN, dict(OVEN_SC, fast_forward="yes"))

    def test_mutant_failure_identical(self):
        """故意改錯(保溫只要 1 h):兩種模式抓到相同的失敗。"""
        bad = OVEN.replace("T_SOAK : TIME := T#2h", "T_SOAK : TIME := T#1h")
        a, b = _both(bad, dict(OVEN_SC, steps=OVEN_SC["steps"][:6]))
        a.pop("fast_forward"), b.pop("fast_forward")
        self.assertEqual(a, b)
        self.assertFalse(all(s["passed"] for s in b["steps"]))

    def test_format(self):
        self.assertEqual([fmt_duration(x) for x in (300, 8500, 60000, 7215000)],
                         ["300 ms", "8.5 s", "1 min 0 s", "2 h 0 min 15 s"])
        line = long_run_line({"enabled": True, "cycles": 72150, "skipped": 72141, "jumps": 3}, 7215000, 0.031)
        self.assertEqual(line, "模擬 2 h 0 min 15 s(72,150 個掃描週期;快轉跳過 72,141 個 = 99.99%)· 耗時 0.03 s")


class CliWebTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            rc = main(list(args))
        return rc, out.getvalue()

    def test_cli_test_long(self):
        f, s = os.path.join(ROOT, "examples", "soak_oven.st"), os.path.join(ROOT, "examples", "soak_oven.scenario.json")
        rc, out = self.cli("test", f, s, "--require-coverage")
        lines = out.splitlines()
        self.assertEqual(rc, 0)
        self.assertRegex(lines[0], r"^模擬 4 h 5 min 1 s\(147,011 個掃描週期;快轉跳過 [\d,]+ 個 = 99\.\d+%\)· 耗時 ")
        self.assertEqual(lines[1:], ["PASS", "CASE 覆蓋率 6/6 個標籤(100%)"])
        short = os.path.join(self.tmp, "short.json")  # 前 4 步(約 40 min = 24,004 週期)逐週期也只要約 1 s
        with open(short, "w", encoding="utf-8") as fh:
            json.dump(dict(OVEN_SC, steps=OVEN_SC["steps"][:4]), fh)
        rc, out = self.cli("test", f, short, "--no-fast")
        self.assertEqual(rc, 0)
        self.assertRegex(out.splitlines()[0], r"^模擬 40 min 0 s\(24,004 個掃描週期;逐週期執行\(未快轉\)\)· 耗時 ")
        rc2, out2 = self.cli("test", f, short)
        self.assertIn("快轉跳過", out2.splitlines()[0])
        self.assertEqual(out.splitlines()[1:], out2.splitlines()[1:])
        rc, out = self.cli("test", f, s, "--json")
        j = json.loads(out)
        self.assertTrue(j["passed"])
        self.assertGreater(j["fast_forward"]["skipped"], 140000)

    def test_cli_short_unchanged(self):
        """短情境(< 10000 週期)輸出與 E6 前相同。"""
        rc, out = self.cli("test", os.path.join(ROOT, "examples", "motor.st"),
                           os.path.join(ROOT, "examples", "motor_scenario.json"))
        self.assertEqual((rc, out), (0, "PASS\n"))

    def test_api_test_fast_forward(self):
        code, j = handle("POST", "/api/test", {"code": OVEN, "scenario": json.dumps(OVEN_SC)}, State())
        self.assertEqual(code, 200)
        self.assertTrue(j["passed"])
        self.assertTrue(j["fast_forward"]["enabled"])
        self.assertGreater(j["fast_forward"]["skipped"], 140000)

    def _run(self, **p):
        code, j = handle("POST", "/api/run", dict({"code": OVEN, "scan_ms": 100}, **p), State())
        self.assertEqual(code, 200, j)
        return j

    EVENTS = [{"cycle": 0, "name": "I_EStopOk", "value": True}, {"cycle": 1, "name": "I_Start", "value": True},
              {"cycle": 3, "name": "I_Start", "value": False}, {"cycle": 600, "name": "I_TempReached", "value": True}]

    def test_api_run_long_matches_per_cycle(self):
        """長時程批次:變化點列與逐週期批次的同一週期完全相同,兩個變化點之間的週期數值都等於前一列。"""
        a = self._run(cycles=5000, events=self.EVENTS)
        b = self._run(cycles=5000, events=self.EVENTS, long=True)
        self.assertNotIn("long", a)
        self.assertEqual(a["columns"], b["columns"])
        rows = {r[0]: r for r in a["rows"]}
        for i, r in enumerate(b["rows"]):
            self.assertEqual(rows[r[0]], r)
            nxt = b["rows"][i + 1][0] if i + 1 < len(b["rows"]) else 5001
            for c in range(r[0] + 1, nxt):
                self.assertEqual(rows[c][2:], r[2:])
        self.assertEqual(b["rows"][-1], a["rows"][-1])
        self.assertLess(len(b["rows"]), 20)

    def test_api_run_long_2h(self):
        """4 h(144,000 週期)長時程批次:數秒內完成,最終狀態為冷卻完成(DONE)。"""
        cols = None
        t0 = time.monotonic()
        j = self._run(cycles=144000, events=self.EVENTS, long=True)
        self.assertLess(time.monotonic() - t0, 5.0)
        cols = j["columns"]
        last = dict(zip(cols, j["rows"][-1]))
        self.assertEqual((last["cycle"], last["time_ms"], last["Q_Done"], last["st"]), (144000, 14400000, True, 40))
        L = j["long"]
        self.assertEqual((L["cycles"], L["truncated"], L["stopped_at"]), (144000, False, None))
        self.assertGreater(L["skipped"], 143000)
        self.assertEqual(L["rows"], len(j["rows"]))

    def test_api_run_limits(self):
        code, j = handle("POST", "/api/run", {"code": OVEN, "cycles": 5001}, State())
        self.assertEqual(code, 400)
        self.assertIn("long mode", j["error"])
        code, j = handle("POST", "/api/run", {"code": OVEN, "cycles": 10_000_001, "long": True}, State())
        self.assertEqual(code, 400)
        with mock.patch.object(web, "LONG_MAX_ROWS", 3):
            j = self._run(cycles=5000, events=self.EVENTS, long=True)
        self.assertTrue(j["long"]["truncated"])
        self.assertEqual(len(j["rows"]), 4)  # 3 列 + 最終狀態
        self.assertEqual(j["rows"][-1][0], 5000)
        with mock.patch.object(web, "LONG_BUDGET_S", -1):
            j = self._run(cycles=5000, events=self.EVENTS, long=True)
        self.assertEqual(j["long"]["stopped_at"], 1)
        self.assertEqual(j["rows"][-1][0], 1)


if __name__ == "__main__":
    unittest.main()
