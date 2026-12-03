"""B3 交叉驗證(虛擬 PLC vs matiec)發現並修正的虛擬 PLC 缺陷之回歸測試(不需要 matiec)。"""
import unittest

from plc_st.checker import check
from plc_st.interpreter import VirtualPLC


def plc(body, decl):
    return VirtualPLC(f"PROGRAM p\nVAR {decl} END_VAR\n{body}\nEND_PROGRAM")


class SrRsNames(unittest.TestCase):
    """B-F3:SR / RS 只接受 CODESYS 參數名(SET1/RESET、SET/RESET1),IEC 名稱 S1/R、S/R1 執行期被拒絕。"""

    def test_iec_names(self):
        p = plc("f1(S1 := s, R := r); q1 := f1.Q1; f2(S := s, R1 := r); q2 := f2.Q1;",
                "f1 : SR; f2 : RS; s : BOOL; r : BOOL; q1 : BOOL; q2 : BOOL;")
        seq = [((1, 0), (1, 1)), ((0, 0), (1, 1)), ((0, 1), (0, 0)), ((1, 1), (1, 0))]
        for (s, r), (q1, q2) in seq:
            p.set_input("s", bool(s))
            p.set_input("r", bool(r))
            p.scan(1)
            self.assertEqual((p.get("q1"), p.get("q2")), (bool(q1), bool(q2)), (s, r))

    def test_codesys_names_still_work(self):
        p = plc("f1(SET1 := TRUE, RESET := FALSE); f2(SET := TRUE, RESET1 := TRUE); a := f1.Q1; b := f2.Q1;",
                "f1 : SR; f2 : RS; a : BOOL; b : BOOL;")
        p.scan(1)
        self.assertEqual((p.get("a"), p.get("b")), (True, False))  # SR 置位優先、RS 復位優先

    def test_checker_accepts_both(self):
        src = ("PROGRAM p VAR f1 : SR; f2 : RS; x : BOOL; END_VAR\n"
               "f1(S1 := x, R := x); f2(S := x, R1 := x); f1(SET1 := x, RESET := x); f2(SET := x, RESET1 := x);\n"
               "END_PROGRAM")
        self.assertEqual([d for d in check(src) if d.severity == "error"], [])


class TonLatch(unittest.TestCase):
    """B-F4:TON 的 Q 成立後在 IN 仍為 TRUE 時把 PT 調大,Q 不應掉回 FALSE(matiec / CODESYS 標準庫)。"""

    def test_pt_increase_keeps_q(self):
        p = plc("t(IN := TRUE, PT := pt); q := t.Q; et := t.ET;", "t : TON; pt : TIME := T#20ms; q : BOOL; et : TIME;")
        for _ in range(3):
            p.scan(1)
        self.assertEqual((p.get("q"), p.get("et")), (True, 20))
        p.set_input("pt", 100)
        p.scan(3)
        self.assertEqual((p.get("q"), p.get("et")), (True, 20))  # 修正前:Q FALSE、ET 從 20 繼續累加

    def test_pt_decrease_before_done(self):
        p = plc("t(IN := TRUE, PT := pt); q := t.Q; et := t.ET;", "t : TON; pt : TIME := T#50ms; q : BOOL; et : TIME;")
        p.scan(3)  # ET = 20
        p.set_input("pt", 20)
        p.scan(1)
        self.assertEqual((p.get("q"), p.get("et")), (True, 20))

    def test_restart_after_in_false(self):
        p = plc("t(IN := x, PT := T#20ms); q := t.Q;", "t : TON; x : BOOL; q : BOOL;")
        p.set_input("x", True)
        p.scan(3)
        self.assertTrue(p.get("q"))
        p.set_input("x", False)
        p.scan(1)
        p.set_input("x", True)
        p.scan(1)
        self.assertFalse(p.get("q"))


class RealSinglePrecision(unittest.TestCase):
    """B-F5:REAL 以 Python 雙精度儲存,與 PLC / matiec 的 IEEE 單精度不同。"""

    def test_stored_as_float32(self):
        p = plc("r := 0.1; l := 0.1;", "r : REAL; l : LREAL;")
        p.scan(1)
        self.assertEqual(p.get("r"), 0.10000000149011612)
        self.assertEqual(p.get("l"), 0.1)

    def test_sin_near_pi_matches_float32(self):
        p = plc("y := SIN(x);", "x : REAL := -3.14159; y : REAL;")
        p.scan(1)
        self.assertAlmostEqual(p.get("y"), -2.5351817e-06, delta=1e-12)  # matiec;修正前 -2.6536e-06

    def test_accumulate_drift(self):
        p = plc("FOR i := 1 TO 1000 DO r := r + 0.1; END_FOR;", "r : REAL; i : INT;")
        p.scan(1)
        self.assertNotEqual(p.get("r"), 100.0)
        self.assertAlmostEqual(p.get("r"), 99.99905, places=3)  # 單精度累加誤差,同實機

    def test_literal_compare_in_real_precision(self):
        p = plc("a := r = 0.1; b := r <> 0.1; c := l = 0.1; d := r = l;",
                "r : REAL := 0.1; l : LREAL := 0.1; a : BOOL; b : BOOL; c : BOOL; d : BOOL;")
        p.scan(1)
        self.assertEqual([p.get(x) for x in "abcd"], [True, False, True, False])

    def test_overflow_to_inf(self):
        p = plc("r := l;", "r : REAL; l : LREAL := 1.0E300;")
        p.scan(1)
        self.assertEqual(p.get("r"), float("inf"))


if __name__ == "__main__":
    unittest.main()
