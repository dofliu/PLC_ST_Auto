"""B2/B3/C2 交叉驗證:虛擬 PLC vs matiec(獨立參考實作)逐掃描週期比對。
matiec 未建置時略過(建置:tools/build_matiec.sh)。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "differential"))
import runner  # noqa: E402
from cases_basic import CASES as BASIC  # noqa: E402
from cases_more import CASES as MORE  # noqa: E402
from cases_bench import CASES as BENCH  # noqa: E402  C2:題庫參考解 + 情境輸入

CASES = BASIC + MORE + BENCH

from plc_st.interpreter import VirtualPLC, STError  # noqa: E402


@unittest.skipUnless(runner.available(), "matiec 未建置(tools/build_matiec.sh)")
class Differential(unittest.TestCase):
    def test_cases(self):
        for case in CASES:
            with self.subTest(case=case["name"]):
                diffs = runner.compare(case)
                known = case.get("expect_diff", {})
                unexpected = [d for d in diffs if d[1] not in known]
                self.assertEqual(unexpected, [], f"{case['name']}: (週期, 變數, 虛擬PLC, matiec)")
                if known:  # 已知差異必須仍然存在,否則表示有一方行為改變,要更新報告
                    self.assertTrue({d[1] for d in diffs} & set(known), f"{case['name']}: 已知差異消失")


class RunnerOffline(unittest.TestCase):
    """不需要 matiec 的部分:案例本身能在虛擬 PLC 執行、C 存取式產生正確。"""

    def test_cases_run_on_vplc(self):
        for case in CASES:
            with self.subTest(case=case["name"]):
                out = runner.run_vplc(case)
                self.assertEqual(len(out), len(case["cycles"]))

    def test_c_path(self):
        plc = VirtualPLC("PROGRAM p VAR t : TON; a : ARRAY[2..5] OF INT; x : INT; END_VAR END_PROGRAM")
        self.assertEqual(runner._c_path(plc, "t.Q"), "INST0.T.Q.value")
        self.assertEqual(runner._c_path(plc, "a[3]"), "INST0.A.value.table[1].value")
        self.assertEqual(runner._c_path(plc, "x"), "INST0.X.value")

    def test_count_cases(self):
        self.assertGreaterEqual(len(CASES), 40)  # B3 完成目標
        self.assertEqual(len({c["name"] for c in CASES}), len(CASES))


class StdFbParams(unittest.TestCase):
    """matiec 交叉驗證發現:標準 FB 未知參數(CODESYS 的 CTU RESET)原本被靜默接受且沒有作用。"""

    def test_unknown_input_rejected(self):
        p = VirtualPLC("PROGRAM p VAR c : CTU; r : BOOL; END_VAR c(CU := TRUE, RESET := r, PV := 3); END_PROGRAM")
        with self.assertRaisesRegex(STError, "CTU has no input RESET"):
            p.scan(1)

    def test_unknown_output_rejected(self):
        p = VirtualPLC("PROGRAM p VAR t : TON; x : BOOL; END_VAR t(IN := TRUE, PT := T#1s, DONE => x); END_PROGRAM")
        with self.assertRaisesRegex(STError, "TON has no output DONE"):
            p.scan(1)

    def test_input_wrapped_to_type(self):
        p = VirtualPLC("PROGRAM p VAR c : CTU; END_VAR c(CU := FALSE, PV := 70000); END_PROGRAM")
        p.scan(1)
        self.assertEqual(p.get("c.PV"), 70000 - 65536)

    def test_r_still_works(self):
        p = VirtualPLC("PROGRAM p VAR c : CTU; x : BOOL; END_VAR c(CU := x, R := NOT x, PV := 3); END_PROGRAM")
        p.set_input("x", True)
        p.scan(1)
        self.assertEqual(p.get("c.CV"), 1)


    def test_ctud_simultaneous_edges_cancel(self):
        p = VirtualPLC("PROGRAM p VAR c : CTUD; u : BOOL; d : BOOL; END_VAR "
                       "c(CU := u, CD := d, PV := 5); END_PROGRAM")
        p.set_input("u", True)
        p.scan(1)
        self.assertEqual(p.get("c.CV"), 1)
        p.set_input("u", False)
        p.scan(1)
        p.set_input("u", True)
        p.set_input("d", True)
        p.scan(1)  # 同時上升緣:不變(修正前 +1)
        self.assertEqual(p.get("c.CV"), 1)


if __name__ == "__main__":
    unittest.main()
