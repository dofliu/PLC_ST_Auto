"""2026-12-18 使用者每日 QA 回報的三個問題(ISSUE_TRACKER ISS-20261218-01 ~ 03)。

01 Windows:`rack.sheet()` 的標題路徑用 `\\`,CLI `hw sheet` 用 `/` → tests/test_e11_h6.py test_hw_sheet 字串比對失敗
   → sheet() 自己把 os.sep 換成 `/`(CLI 不再各自處理),兩者在任何平台都相同。
02 位址重疊:`Q_Pump2 AT %QX0.1` 與 `Q_State AT %QW0` 都被寫入,`Q_State := 90` 把 Q_Pump2 的實際輸出改成 TRUE(急停中泵浦誤動),
   check / safety lint 原本 0 錯 0 警告(完全包含的重疊被當成刻意別名)→ 兩個位址重疊的 %Q 變數都被寫入時 error
   (會回饋 LLM 修正);只寫其中一個(讀回整個輸出位元組)、%M 共用記憶體(M37)、%I 維持原行為。
03 Claude 預設 max_tokens 8192 在多狀態機程式被截斷(claude-haiku-5-5)→ 預設 16384,2026-12-27 再調為 32000(--max-tokens / 設定頁照舊可改)。
"""
import contextlib
import io
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st import rack as R  # noqa: E402
from plc_st.checker import _written, check  # noqa: E402
from plc_st.cli import main as cli_main  # noqa: E402
from plc_st.llm import DEFAULT_MAX_TOKENS, Provider, generate_checked, get_provider  # noqa: E402

RACK = os.path.join(ROOT, "examples", "rack", "mixer_1215c", "rack.json")

# 使用者回報的寫法(最小重現):狀態字放在輸出字組 %QW0,與三個輸出位元同一個位元組
ARCH = """PROGRAM Arch01
VAR
  I_EStopOk AT %IX0.0 : BOOL;
  Q_Pump1 AT %QX0.0 : BOOL;
  Q_Pump2 AT %QX0.1 : BOOL;
  Q_Alarm AT %QX0.2 : BOOL;
  Q_State AT %QW0 : INT;
END_VAR
IF NOT I_EStopOk THEN
  Q_Pump1 := FALSE;
  Q_Pump2 := FALSE;
  Q_Alarm := TRUE;
  Q_State := 90;
END_IF;
END_PROGRAM
"""


def conflicts(src, profile="iec"):
    return [i for i in check(src, profile=profile) if "overlaps output" in i.msg]


class Iss01SheetPath(unittest.TestCase):
    def test_title_uses_forward_slashes_on_windows(self):
        rk = R.build(open(RACK, encoding="utf-8").read())
        orig = R.os.sep
        R.os.sep = "\\"  # 模擬 Windows
        try:
            win = R.sheet(rk, "examples\\rack\\mixer_1215c\\rack.json")
        finally:
            R.os.sep = orig
        self.assertIn("- 機架組態:`examples/rack/mixer_1215c/rack.json`", win)
        self.assertEqual(win, R.sheet(rk, "examples/rack/mixer_1215c/rack.json"))

    def test_cli_equals_function(self):
        so = io.StringIO()
        with contextlib.redirect_stdout(so), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli_main(["hw", "sheet", RACK]) or 0, 0)
        self.assertEqual(so.getvalue().strip(), R.sheet(R.build(open(RACK, encoding="utf-8").read()), RACK).strip())


class Iss02OutputOverlap(unittest.TestCase):
    def test_reported_case_every_profile(self):
        for prof in ("iec", "codesys", "siemens-s7-1200", "siemens-s7-1500"):
            with self.subTest(prof):
                e = conflicts(ARCH, prof)
                self.assertEqual(len(e), 3)
                self.assertTrue(all(i.severity == "error" and i.line == 7 for i in e))
                self.assertTrue(any("Q_Pump2 at %QX0.1" in i.msg and "(lines 11 and 13)" in i.msg for i in e), [i.msg for i in e])

    def test_virtual_plc_shows_the_hazard(self):
        """虛擬 PLC 依 M37 同步重疊位址:急停中寫 Q_State := 90 之後 Q_Pump2 = TRUE、Q_Alarm = FALSE(回報的現象)。"""
        from plc_st.interpreter import VirtualPLC
        plc = VirtualPLC(ARCH, profile="iec")
        plc.scan(1)
        self.assertEqual((plc.get("Q_Pump2"), plc.get("Q_Alarm")), (True, False))

    def test_fixed_versions_are_clean(self):
        for fixed in (ARCH.replace("Q_State AT %QW0 : INT;", "Q_State AT %MW0 : INT;"),   # 狀態字放 %M
                      ARCH.replace("Q_State AT %QW0 : INT;", "Q_State : INT;"),          # 一般變數
                      ARCH.replace("Q_State AT %QW0 : INT;", "Q_State AT %QW2 : INT;")):  # 不重疊的輸出字組
            with self.subTest(fixed.splitlines()[6]):
                self.assertEqual([i for i in check(fixed) if i.severity == "error"], [])

    def test_only_one_written_is_not_reported(self):
        """讀回整個輸出位元組(只寫其中的位元)是合理用法 —— examples/shared_memory.st 的 outByte 就是這樣。"""
        src = ARCH.replace("  Q_State := 90;\n", "  IF Q_State <> 0 THEN Q_Alarm := TRUE; END_IF;\n")
        self.assertEqual(conflicts(src), [])
        sm = open(os.path.join(ROOT, "examples", "shared_memory.st"), encoding="utf-8").read()
        for prof in ("iec", "siemens-s7-1500"):
            self.assertEqual([i for i in check(sm, profile=prof) if "overlaps" in i.msg and i.severity == "error"], [])

    def test_memory_and_input_aliases_unchanged(self):
        """%M 的刻意別名(M37,虛擬 PLC 同步模擬)與 %I 不受影響。"""
        m = ARCH.replace("%QX", "%MX").replace("%QW", "%MW")
        self.assertEqual(conflicts(m), [])
        self.assertEqual([i for i in check(m) if i.severity == "error"], [])

    def test_partial_overlap_array_and_fb_output_writes(self):
        part = ("PROGRAM P\nVAR a AT %QW0 : INT; b AT %QB1 : BYTE; x : BOOL; END_VAR\na := 1;\nb := 2;\nEND_PROGRAM\n")
        self.assertEqual(len(conflicts(part)), 1)
        arr = ("PROGRAM P\nVAR q AT %QX0.0 : ARRAY[0..7] OF BOOL; w AT %QB0 : BYTE; i : INT; END_VAR\n"
               "FOR i := 0 TO 7 DO\n  q[i] := FALSE;\nEND_FOR;\nw := 16#FF;\nEND_PROGRAM\n")
        self.assertEqual(len(conflicts(arr)), 1)
        fb = ("PROGRAM P\nVAR t : TON; x AT %QX0.3 : BOOL; w AT %QW0 : WORD; END_VAR\n"
              "CASE 1 OF\n 1: t(IN := TRUE, PT := T#1s, Q => x);\nEND_CASE;\nw := 0;\nEND_PROGRAM\n")
        e = conflicts(fb)
        self.assertEqual(len(e), 1)
        self.assertIn("(lines 4 and 6)", e[0].msg)

    def test_written_collector(self):
        from plc_st.parser import parse
        w = _written(parse(ARCH)["body"])
        self.assertEqual(w, {"q_pump1": 10, "q_pump2": 11, "q_alarm": 12, "q_state": 13})

    def test_feeds_repair_prompt(self):
        class Seq(Provider):
            name = "mock"

            def __init__(self, replies):
                super().__init__(model="t")
                self.replies, self.users = list(replies), []

            def complete(self, system, user):
                self.users.append(user)
                return "```st\n" + self.replies.pop(0) + "\n```"

        p = Seq([ARCH, ARCH.replace("Q_State AT %QW0 : INT;", "Q_State AT %MW0 : INT;")])
        code, issues, rounds = generate_checked(p, "req", max_rounds=2)
        self.assertEqual(rounds, 1)
        self.assertIn("overlaps output Q_Pump2 at %QX0.1", p.users[1])
        self.assertIn("%MW0", code)


class Iss03ClaudeMaxTokens(unittest.TestCase):
    def test_default_and_override(self):
        self.assertEqual(DEFAULT_MAX_TOKENS, 32000)
        sent = []

        def transport(url, headers, payload, *a, **k):
            sent.append(payload)
            return {"content": [{"type": "text", "text": "```st\nPROGRAM P\nEND_PROGRAM\n```"}], "stop_reason": "end_turn",
                    "usage": {"input_tokens": 1, "output_tokens": 1}}

        for mt, want in ((None, 32000), (64000, 64000)):
            p = get_provider("claude", model="claude-haiku-5-5", api_key="k", transport=transport, max_tokens=mt)
            p.complete("s", "u")
            self.assertEqual(sent[-1]["max_tokens"], want)


if __name__ == "__main__":
    unittest.main()
