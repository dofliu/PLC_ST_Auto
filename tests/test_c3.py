"""C3:實務工控題庫第 21–30 題;每題至少一個「故意寫錯的解答必須被抓到」的變異測試。"""
import json
import os
import sys
import unittest

from plc_st.benchmark import load_tasks, validate_source, validate_task
from plc_st.checker import check
from plc_st.export import export
from plc_st.lexer import STError

try:
    import lxml  # noqa: F401
    HAVE_LXML = True
except ImportError:
    HAVE_LXML = False

C3_IDS = [f"BM-{n}" for n in range(21, 31)]


def task(tid):
    return load_tasks(ids=[tid])[0]


class TestC3Tasks(unittest.TestCase):
    def test_thirty_tasks(self):
        ids = [t.id for t in load_tasks()]
        self.assertEqual(ids, [f"BM-{n:02d}" for n in range(1, 31)])

    def test_references_pass_with_invariants(self):
        for t in load_tasks(ids=C3_IDS):
            with self.subTest(t.id):
                spec = json.loads(t.scenario)
                self.assertGreaterEqual(len(spec["invariants"]), 2, f"{t.id} 每題至少 2 條逐週期不變式")
                r = validate_task(t, xsd=HAVE_LXML)
                self.assertTrue(r["passed"], r)
                self.assertEqual(r["export_ok"], len(t.exports))
                self.assertGreaterEqual(r["export_ok"], 3)
                self.assertEqual([str(i) for i in check(t.reference, "iec")], [])

    def test_tod_task_rejects_logix_and_gx_with_reason(self):
        """BM-29 用 TOD:Logix / GX Works3 沒有對應型別 → 明確拒絕並說明原因(不是當機),其他 3 種格式可匯出。"""
        t = task("BM-29")
        self.assertEqual(t.exports, ["plcopen", "scl", "sysmac"])
        for fmt in ("l5x", "gxworks"):
            with self.subTest(fmt):
                with self.assertRaises(STError) as cm:
                    export(t.reference, fmt)
                self.assertIn("TOD", str(cm.exception))

    def test_all_thirty_export_three_vendors(self):  # C4 完成目標的前置:30 題都 ≥3 種廠牌匯出
        for t in load_tasks():
            with self.subTest(t.id):
                r = validate_task(t, xsd=False)
                self.assertTrue(r["passed"], r)
                self.assertGreaterEqual(r["export_ok"], 3)


class TestEdgeKeywordWarning(unittest.TestCase):
    """C3 交叉驗證:LLM 常把邊緣偵測實例取名 f_edge / r_edge,但 R_EDGE/F_EDGE 是 IEC 關鍵字,matiec 編譯失敗。"""

    def test_message(self):
        msgs = [str(i) for i in check("PROGRAM p VAR f_edge : R_TRIG; step : INT; END_VAR END_PROGRAM", "iec")]
        self.assertTrue(any("f_edge is an IEC 61131-3 keyword (edge-detection qualifier)" in m
                            and "f_edge_trig" in m for m in msgs), msgs)
        self.assertTrue(any("step is an IEC 61131-3 keyword (SFC/configuration)" in m for m in msgs), msgs)


class TestC3Mutants(unittest.TestCase):
    def fails(self, tid, old, new, where):
        t = task(tid)
        self.assertIn(old, t.reference)
        r = validate_source(t, t.reference.replace(old, new), xsd=False)
        msgs = r["scenario"] + r["points"] + r["check"]
        self.assertFalse(r["passed"], f"{tid} 變異未被抓到")
        self.assertTrue(any(where in m for m in msgs), f"{tid}: 期望含 {where!r},實際 {msgs}")

    def test_bm21_no_takeover(self):  # 主泵過載時另一台不接手
        self.fails("BM-21", "want2 := cycle_on AND (next_pump = 2 OR both OR (next_pump = 1 AND ol1));",
                   "want2 := cycle_on AND (next_pump = 2 OR both);", "2 號立即接手")

    def test_bm22_boundary(self):  # 下限 480 誤判為過輕
        self.fails("BM-22", "IF weight < lo_limit THEN", "IF weight <= lo_limit THEN", "下限 480")

    def test_bm22_no_settle(self):  # 沒有穩定延時:以到秤瞬間的衝擊值判定
        self.fails("BM-22", "PT := T#300ms", "PT := T#0ms", "第 1 件")

    def test_bm23_no_auto_silence(self):  # 蜂鳴器不會 10 秒自動靜音
        self.fails("BM-23", "IF silence_t.Q THEN\n  buzz := FALSE;\nEND_IF;", "", "自動靜音")

    def test_bm24_no_dead_time(self):  # 低速直接切高速,沒有空檔
        self.fails("BM-24", "      IF high_sel AND low_t.Q THEN\n        state := 2;",
                   "      IF high_sel AND low_t.Q THEN\n        state := 3;", "換速空檔")

    def test_bm25_instant_break(self):  # 張力一低就報斷線(沒有 1 秒延時)
        self.fails("BM-25", "IF brk_t.Q THEN", "IF run AND tension < 50 THEN", "未滿 1 秒不報警")

    def test_bm26_level_count(self):  # 流量脈衝以準位計數
        self.fails("BM-26", "IF pulse_trig.Q THEN", "IF flow_pulse THEN", "脈衝 1")

    def test_bm27_timer_restarts(self):  # 鹼洗溫度不足時計時歸零(應暫停)
        self.fails("BM-27", "IF c_in THEN\n  c_total := c_acc + c_t.ET;\nELSE\n  c_acc := c_total;\nEND_IF;",
                   "c_total := c_t.ET;", "累計滿 5 秒")

    def test_bm28_drill_without_clamp(self):  # 不等夾緊到位就加工
        self.fails("BM-28", "    IF clamped THEN\n      state := 4;", "    IF TRUE THEN\n      state := 4;", "鑽頭須夾緊到位")

    def test_bm29_tp_not_retriggerable(self):  # 手動延長用 TP:再按不會重新計時
        self.fails("BM-29", "man_t : TOF;", "man_t : TP;", "手動延長期間恆亮")

    def test_bm29_no_midnight_wrap(self):  # 夜間時段沒處理跨午夜
        self.fails("BM-29", "light_night := rtc_tod >= TOD#18:00:00 OR rtc_tod < TOD#06:00:00;",
                   "light_night := rtc_tod >= TOD#18:00:00 AND rtc_tod < TOD#06:00:00;", "夜間燈由時段決定")

    def test_bm30_fraction_lost(self):  # 停機時丟掉未滿 1 秒的部分
        self.fails("BM-30", "  last_et := T#0s;   (* frac 保留,下次運轉接續 *)", "  last_et := T#0s;\n  frac := T#0s;",
                   "短運轉 5 停")

    def test_bm30_timer_stuck_at_pt(self):  # 計時器 ET 停在 PT 沒重新起算 → 長時間運轉漏算
        self.fails("BM-30", "  IF run_t.Q THEN\n", "  IF FALSE THEN\n", "連續運轉 70 秒")


class TestC3BenchCases(unittest.TestCase):
    """題庫參考解自動進入 matiec 交叉驗證;BM-27/30 以 M-D5 標記,RETAIN 點位一併比對。"""

    def test_cases(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "differential"))
        import cases_bench
        names = [c["name"] for c in cases_bench.CASES]
        for tid in C3_IDS:
            self.assertIn(f"bench_{tid}", names)
        by = {c["name"]: c for c in cases_bench.CASES}
        self.assertEqual(by["bench_BM-27"]["matiec_fix"], "M-D5")
        self.assertEqual(by["bench_BM-30"]["matiec_fix"], "M-D5")
        self.assertIn("total_s", by["bench_BM-30"]["observe"])
        self.assertIn("boxes", by["bench_BM-20"]["observe"])
        self.assertNotIn("matiec_fix", by["bench_BM-21"])


if __name__ == "__main__":
    unittest.main()
