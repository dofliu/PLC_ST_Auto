"""C2:實務工控題庫第 11–20 題;每題一個「故意寫錯的解答必須被抓到」的變異測試。"""
import json
import unittest

from plc_st.checker import check
from plc_st.interpreter import VirtualPLC
from plc_st.benchmark import load_tasks, validate_source, validate_task

try:
    import lxml  # noqa: F401
    HAVE_LXML = True
except ImportError:
    HAVE_LXML = False

C2_IDS = [f"BM-{n}" for n in range(11, 21)]


def task(tid):
    return load_tasks(ids=[tid])[0]


class TestC2Tasks(unittest.TestCase):
    def test_twenty_tasks(self):
        ids = [t.id for t in load_tasks()]
        self.assertGreaterEqual(len(ids), 20)
        for tid in C2_IDS:
            self.assertIn(tid, ids)

    def test_references_pass_with_invariants(self):
        for t in load_tasks(ids=C2_IDS):
            with self.subTest(t.id):
                spec = json.loads(t.scenario)
                self.assertGreaterEqual(len(spec["invariants"]), 2, f"{t.id} 每題至少 2 條逐週期不變式")
                r = validate_task(t, xsd=HAVE_LXML)
                self.assertTrue(r["passed"], r)
                self.assertEqual(r["export_ok"], 5)


class TestPortableNames(unittest.TestCase):
    """C2 交叉驗證發現:`step`(SFC 關鍵字)、`dt`(DATE_AND_TIME)、`integral`(OpenPLC 標準庫 FB)
    在虛擬 PLC 可用,但 matiec 拒絕編譯 → 檢查器發出可攜性警告;題庫參考解不得有任何警告。"""

    def test_references_have_no_warnings(self):
        for t in load_tasks():
            with self.subTest(t.id):
                self.assertEqual([str(i) for i in check(t.reference, "iec")], [])

    def test_keyword_and_annex_fb_warnings(self):
        src = ("PROGRAM p VAR step : INT; Transition : BOOL; integral : REAL; pid : REAL; dt : REAL; "
               "step_no : INT; END_VAR step := 1; END_PROGRAM")
        msgs = [i.msg for i in check(src, "iec")]
        self.assertTrue(all(i.severity == "warning" for i in check(src, "iec")))
        self.assertTrue(any("step is an IEC 61131-3 keyword" in m for m in msgs), msgs)
        self.assertTrue(any("Transition is an IEC 61131-3 keyword" in m for m in msgs), msgs)
        self.assertTrue(any("INTEGRAL function block" in m for m in msgs), msgs)
        self.assertTrue(any("PID function block" in m for m in msgs), msgs)
        self.assertTrue(any("dt shadows" in m for m in msgs), msgs)
        self.assertFalse(any("variable step_no" in m for m in msgs), msgs)

    def test_program_still_runs(self):  # 只是警告,虛擬 PLC 照常執行
        p = VirtualPLC("PROGRAM p VAR step : INT; END_VAR step := step + 1; END_PROGRAM")
        p.scan(3)
        self.assertEqual(p.get("step"), 3)


class TestC2Mutants(unittest.TestCase):
    def fails(self, tid, old, new, where):
        t = task(tid)
        self.assertIn(old, t.reference)
        r = validate_source(t, t.reference.replace(old, new), xsd=False)
        msgs = r["scenario"] + r["points"] + r["check"]
        self.assertFalse(r["passed"], f"{tid} 變異未被抓到")
        self.assertTrue(any(where in m for m in msgs), f"{tid}: 期望含 {where!r},實際 {msgs}")

    def test_bm11_level_start(self):  # 用準位而非上升緣:放開停止後自行啟動
        self.fails("BM-11", "IF start_edge.Q AND weight", "IF start AND weight", "不得自行啟動")

    def test_bm11_b_valve_when_target_already_reached(self):  # PR #69 審查:重量跳過 B 目標時 B 閥多開一週期
        self.fails("BM-11", "valve_a := seq_step = 1 AND weight < target_a;\nvalve_b := seq_step = 2 AND weight < target_b;",
                   "valve_a := seq_step = 1;\nvalve_b := seq_step = 2;", "B 料不超量")

    def test_bm20_reset_during_push_recounts_box(self):  # PR #69 審查:推箱中 reset,脈衝結束後箱數又變 1
        self.fails("BM-20", "  IF box_pending THEN\n    boxes := boxes + 1;\n  END_IF;", "  boxes := boxes + 1;",
                   "重置後不再計入")

    def test_bm20_product_during_push_not_counted_after_reset(self):  # 重置清掉 count 後推箱期間的產品不得計數
        self.fails("BM-20", "ELSIF p_edge.Q AND count < per_box AND NOT pusher THEN",
                   "ELSIF p_edge.Q AND count < per_box THEN", "推箱中有產品通過不計")

    def test_bm12_heater_without_level(self):  # 加熱器未檢查低液位
        self.fails("BM-12", "heater := seq_step = 2 AND temp < 600 AND ls_low;", "heater := seq_step = 2 AND temp < 600;", "加熱器須浸液")

    def test_bm13_no_stop_at_top(self):  # 上行未在 3 樓停止
        self.fails("BM-13", "IF at3 OR (at2 AND req2) THEN", "IF at2 AND req2 THEN", "3 樓不得上行")

    def test_bm14_no_latch(self):  # 超溫未栓鎖
        self.fails("BM-14", "ELSIF reset AND temp < sp THEN\n  over_temp := FALSE;",
                   "ELSE\n  over_temp := FALSE;", "降溫後仍栓鎖")

    def test_bm15_integral_windup(self):  # 拿掉抗積分飽和
        self.fails("BM-15", "    i_term := out - kp * err;   (* 回算抗飽和 *)", "    ;", "已離開 100%")

    def test_bm16_b_without_a(self):  # A 缸縮回時 B 仍伸出
        self.fails("BM-16", "yb := seq_step = 2;", "yb := seq_step = 2 OR seq_step = 4;", "B 伸出時 A 必須動作")

    def test_bm17_no_abort_on_car_leave(self):  # 車輛離開不中止
        self.fails("BM-17", "IF estop OR (stage <> 0 AND NOT car_present) THEN", "IF estop THEN", "中止")

    def test_bm18_no_anti_pinch(self):  # 關門中有人只停止、不反向開門
        self.fails("BM-18", "    IF sensor THEN\n      state := 1;\n    ELSIF closed_lim THEN",
                   "    IF closed_lim THEN", "反向")

    def test_bm19_no_rotation(self):  # 主機不輪替
        self.fails("BM-19", "    IF lead = 1 AND NOT fault2 THEN\n      lead := 2;",
                   "    IF FALSE THEN\n      lead := 2;", "新主機 2 啟動")

    def test_bm20_level_count(self):  # 遮光期間每週期都計數
        self.fails("BM-20", "ELSIF p_edge.Q AND count < per_box AND NOT pusher THEN", "ELSIF product AND count < per_box AND NOT pusher THEN",
                   "只算 1 件")


if __name__ == "__main__":
    unittest.main()
