"""E10:U7 現場電氣 / 接線假設檢核卡(後端;前端由 tests/ui_e10.js 驗證)。

- `plc_st/assumptions.py` 從註解抽出假設:`(* ASSUMPTIONS: - … *)`(system prompt 要求 LLM 列在檔頭的固定格式)、
  單行 `(* Assumption: … *)` / `// ASSUME …`、中文 `假設:` / `現場假設:`(須接冒號或單獨一行,「假設溫度過高則停機」
  是「如果」的意思不算)、連續單行註解、檔頭說明區塊中的小節;重複只列一次;每項附行號。
- 勾選記憶:`logic` = 去掉註解與空白、識別字轉大寫後的 token 雜湊;`key` = 雜湊(logic + 項目文字)。
- 匯出:plcopen / l5x / gxworks / sysmac / scl 會遺失位置上的假設(檔頭、POU 之間,前四者另含宣告區)整理成註解
  放在 PROGRAM 本體開頭,每項恰好出現一次;沒有假設的程式匯出輸出不變。
- 真實 LLM 輸出稽核:repo 內 12 支 Claude 輸出(tests/llm_eval_golden,TC-09 / TC-14 為手寫)與 203 段
  gpt-5-mini / gpt-4.1-mini 輸出(舊 prompt)的假設區塊。
- `/api/assumptions`、CLI `plc-st assumptions`、`plc-st export` 提醒、system prompt 規則、mock 示範、`extract_st`。"""
import contextlib
import glob
import io
import json
import os
import re
import unittest

from plc_st import assumptions as asm
from plc_st.assumptions import comment_block, extract, logic_hash, summary
from plc_st.checker import check
from plc_st.cli import main
from plc_st.export import FORMATS, _carry_assumptions, export, validate_plcopen
from plc_st.llm import Mock, build_prompt, extract_st, generate_checked, system_prompt
from plc_st.web import INDEX_HTML, State, handle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def texts(src):
    return [(x["line"], x["text"]) for x in extract(src)]


def prog(header, body=""):
    return f"{header}\nPROGRAM P\nVAR x : BOOL; END_VAR\n{body}x := TRUE;\nEND_PROGRAM\n"


CANON = """(* ASSUMPTIONS:
   - Stop push button is wired NC: stop = FALSE while pressed
     or when the wire is broken.
   - E-stop is cut by a safety relay; estopOk = TRUE when healthy.
*)
PROGRAM Motor
VAR_INPUT start : BOOL; stop : BOOL; estopOk : BOOL; END_VAR
VAR_OUTPUT motor : BOOL; END_VAR
(* Assumption: the motor contactor has no feedback contact *)
motor := (start OR motor) AND stop AND estopOk;
END_PROGRAM
"""


class ExtractRules(unittest.TestCase):
    def test_canonical_block_with_continuation(self):
        self.assertEqual(texts(CANON), [
            (2, "Stop push button is wired NC: stop = FALSE while pressed or when the wire is broken."),
            (4, "E-stop is cut by a safety relay; estopOk = TRUE when healthy."),
            (9, "the motor contactor has no feedback contact")])

    def test_single_line_forms(self):
        self.assertEqual(texts(prog("(* Assumption: sensor is PNP *)")), [(1, "sensor is PNP")])
        self.assertEqual(texts(prog("// ASSUME conveyor speed sensor is PNP")), [(1, "ASSUME conveyor speed sensor is PNP")])
        self.assertEqual(texts(prog("(* Assumed the valve is closed at power-up *)")),
                         [(1, "Assumed the valve is closed at power-up")])  # 動詞開頭:保留整句
        self.assertEqual(texts(prog("(* Assumptions — level switch is NO *)")), [(1, "level switch is NO")])
        self.assertEqual(texts(prog("(* ASSUMPTIONS (confirm on site): heater contactor has no feedback *)")),
                         [(1, "heater contactor has no feedback")])

    def test_inline_comment_after_code(self):
        src = "PROGRAM P\nVAR\n  pv AT %MD0 : REAL;  (* 假設:PV 已在模組完成比例換算 *)\nEND_VAR\nEND_PROGRAM"
        self.assertEqual(texts(src), [(3, "PV 已在模組完成比例換算")])

    def test_chinese_needs_colon_or_own_line(self):
        self.assertEqual(texts(prog("(* 現場假設:\n   - 停止按鈕為常閉(NC)接線\n   - 急停由安全繼電器切斷 *)")),
                         [(2, "停止按鈕為常閉(NC)接線"), (3, "急停由安全繼電器切斷")])
        self.assertEqual(texts(prog("(* 假設:停止鈕常閉 *)")), [(1, "停止鈕常閉")])
        self.assertEqual(texts(prog("(* 假定: 感測器為 NPN *)")), [(1, "感測器為 NPN")])
        self.assertEqual(texts(prog("(* 前提條件\n   1. 氣壓 ≥ 0.5 MPa *)")), [(2, "氣壓 ≥ 0.5 MPa")])
        # 「假設」也當「如果」用:沒有冒號、後面直接接文字 → 不算
        self.assertEqual(texts(prog("(* 假設溫度過高則停機 *)")), [])

    def test_consecutive_line_comments_and_banner(self):
        self.assertEqual(texts(prog("// Assumptions:\n// - start is NO\n// - stop is NC\n// Main sequence")),
                         [(2, "start is NO"), (3, "stop is NC")])  # 清單之後的一般註解不列入
        banner = "(* ===== ASSUMPTIONS ===== *)\n(*  - stop NC          *)\n(*    when pressed     *)\n(*  - estop relay      *)"
        self.assertEqual(texts(prog(banner)), [(2, "stop NC when pressed"), (4, "estop relay")])
        self.assertEqual(texts(prog("// Assumption: the stop button is wired NC,\n//   so stop = FALSE while pressed.\n// Main")),
                         [(1, "the stop button is wired NC, so stop = FALSE while pressed.")])

    def test_separate_block_comments_are_not_continued(self):
        """真實 gpt-5-mini 輸出:VAR 區內 (* 假設:… *) 下一行是另一個 (* 物理 I/O … *) 標題,不是同一句。"""
        src = ("PROGRAM P\nVAR\n    (* 假設:sensor 上升緣為一次工件通過之事件。 *)\n    (* 物理 I/O(直接對應 tag table 地址) *)\n"
               "    sensor AT %IX0.0 : BOOL;\nEND_VAR\nEND_PROGRAM")
        self.assertEqual(texts(src), [(3, "sensor 上升緣為一次工件通過之事件。")])

    def test_section_inside_doc_header(self):
        src = prog("(*\n  Program: Motor\n  Assumptions:\n   - stop NC\n   - estop relay\n  Author: X\n*)")
        self.assertEqual(texts(src), [(4, "stop NC"), (5, "estop relay")])
        src = prog("(* 說明\n   現場假設:\n   - 停止鈕常閉\n   版本:1.0  日期:2026-12-13\n   注意:非安全等級 *)")
        self.assertEqual(texts(src), [(3, "停止鈕常閉")])
        src = prog("(* Assumptions:\n   stop NC\n   estop relay\n\n   unrelated paragraph\n*)")  # 沒有項目符號:每行一項,空行結束
        self.assertEqual(texts(src), [(2, "stop NC"), (3, "estop relay")])
        src = prog("(* Assumptions:\n - A\n - B\n Inputs:\n - not an assumption *)")  # 另一個小節標題結束
        self.assertEqual(texts(src), [(2, "A"), (3, "B")])

    def test_bullets_and_gutter(self):
        src = prog("(* ASSUMPTIONS:\n   1. stop NC\n   2) estop relay\n   (3) sensor PNP\n   - [ ] dead time 500 ms\n   • fan NO *)")
        self.assertEqual([t for _, t in texts(src)], ["stop NC", "estop relay", "sensor PNP", "dead time 500 ms", "fan NO"])
        src = prog("(*\n * Assumptions:\n *  - A one\n *    continued\n *  - B two\n *)")
        self.assertEqual(texts(src), [(3, "A one continued"), (5, "B two")])

    def test_not_assumptions(self):
        for src in (prog("(* see assumptions above *)"), prog("(* Main sequence *)\n// motor latch"),
                    "PROGRAM P\nVAR s : STRING := '(* Assumption: fake *)'; t : STRING := '// ASSUME x'; END_VAR\nEND_PROGRAM",
                    prog("(* Assumptionless design *)")):
            with self.subTest(src=src[:40]):
                self.assertEqual(texts(src), [])

    def test_dedupe_cjk_join_and_truncation(self):
        self.assertEqual(texts(prog("(* Assumption: stop NC *)\n(* assumption:  STOP nc *)")), [(1, "stop NC")])
        self.assertEqual(texts(prog("(* 假設: 程式以週期執行。open_lim 為極限開關,\n   在抵達極限時停止。 *)")),
                         [(1, "程式以週期執行。open_lim 為極限開關,在抵達極限時停止。")])
        long = "x" * 1000
        t = texts(prog(f"(* Assumption: {long} *)"))[0][1]
        self.assertEqual(len(t), asm.MAX_TEXT)
        self.assertTrue(t.endswith("…"))

    def test_robust_to_syntax_errors(self):
        self.assertEqual(texts("(* Assumption: stop NC *)\nPROGRAM P @@@ ??? \nEND_PROGRAM"), [(1, "stop NC")])
        self.assertEqual(texts("(* Assumption: unterminated"), [])
        self.assertEqual(texts(""), [])


class Keys(unittest.TestCase):
    def test_logic_hash_ignores_comments_whitespace_case(self):
        a = "PROGRAM P\nVAR x : INT; END_VAR\nx := 1;\nEND_PROGRAM"
        b = "program p (* c *)\nvar X : int; end_var\n  // note\n  x := 1;   \nEND_PROGRAM\n"
        self.assertEqual(logic_hash(a), logic_hash(b))
        self.assertNotEqual(logic_hash(a), logic_hash(a.replace("x := 1", "x := 2")))
        self.assertNotEqual(logic_hash("PROGRAM P\nVAR s : STRING := 'a'; END_VAR\nEND_PROGRAM"),
                            logic_hash("PROGRAM P\nVAR s : STRING := 'A'; END_VAR\nEND_PROGRAM"))  # 字串內容大小寫有差
        self.assertRegex(logic_hash("PROGRAM P @@@"), r"^[0-9a-f]{16}$")  # tokenize 失敗也有雜湊

    def test_keys_follow_logic_and_text(self):
        s0 = summary(CANON)
        self.assertEqual(s0["count"], 3)
        self.assertEqual(set(s0["items"][0]), {"text", "line", "key"})
        same = summary(CANON.replace("PROGRAM Motor", "PROGRAM   Motor (* rename? no *)").replace("estopOk;\nEND", "estopOk; // ok\nEND"))
        self.assertEqual([x["key"] for x in same["items"]], [x["key"] for x in s0["items"]])  # 只改註解 / 排版
        txt = summary(CANON.replace("no feedback contact", "a feedback contact on I_Fb"))
        self.assertEqual([x["key"] == y["key"] for x, y in zip(txt["items"], s0["items"])], [True, True, False])
        logic = summary(CANON.replace("AND stop AND", "AND NOT stop AND"))
        self.assertNotEqual(logic["logic"], s0["logic"])
        self.assertFalse(set(x["key"] for x in logic["items"]) & set(x["key"] for x in s0["items"]))  # 全部重新確認

    def test_comment_block_escapes(self):
        blk = comment_block(["a (*legacy*) b", "c"])
        self.assertEqual(blk.count("(*"), 1)
        self.assertEqual(blk.count("*)"), 1)
        self.assertEqual([t for _, t in texts(prog(blk))], ["a ( *legacy* ) b", "c"])


class Audit(unittest.TestCase):
    """誤報稽核與真實 LLM 輸出:範例與題庫參考解只有 sop_conveyor.st、rack/tank_s7_1200.st(E11 H2,刻意寫了
    3 項 ASSUMPTIONS)、rack/mixer_1215c/mixer.st(E11 H6,4 項)與 multiaxis/main.st、合併後的 multiaxis/lift4.st
    (E12,6 項)、geothermal/geothermal.st(E17,由控制規格帶入的極性與安全責任 23 項)有假設;真實輸出的假設區塊都抽得出來。"""

    def test_examples_and_benchmark_no_false_positive(self):
        files = sorted(glob.glob(os.path.join(ROOT, "examples", "**", "*.st"), recursive=True)
                       + glob.glob(os.path.join(ROOT, "plc_st", "benchmark_tasks", "*", "reference.st")))
        self.assertGreater(len(files), 60)
        hits = {os.path.relpath(f, ROOT).replace(os.sep, "/"): len(extract(read(f))) for f in files if extract(read(f))}
        self.assertEqual(hits, {"examples/sop_conveyor.st": 6, "examples/rack/tank_s7_1200.st": 3,
                                "examples/rack/mixer_1215c/mixer.st": 4,
                                "examples/multiaxis/main.st": 6, "examples/multiaxis/lift4.st": 6,
                                "examples/geothermal/geothermal.st": 23,
                                # F2e 實際案例:每支 2 項接線假設;廢水站由控制規格帶入
                                "examples/cases/tunnel/tunnel.st": 2, "examples/cases/retort/retort.st": 2, "examples/cases/coldroom/coldroom.st": 2,
                                "examples/cases/takeout/takeout.st": 2, "examples/cases/wastewater/wastewater.st": 19})

    def test_sop_conveyor_sample(self):
        s = summary(read("examples", "sop_conveyor.st"))
        self.assertEqual([x["line"] for x in s["items"]], list(range(10, 16)))
        self.assertTrue(s["items"][1]["text"].startswith("停止按鈕為常閉(NC)接線:未按 = TRUE"))
        self.assertFalse(any("版本" in x["text"] or "注意" in x["text"] for x in s["items"]))
        self.assertFalse([i for i in check(read("examples", "sop_conveyor.st")) if i.severity == "error"])

    def test_real_claude_outputs(self):
        gold = sorted(glob.glob(os.path.join(ROOT, "tests", "llm_eval_golden", "TC-*.st")))
        counts = {os.path.basename(f)[:5]: len(extract(read(f))) for f in gold}
        self.assertEqual(counts["TC-02"], 4)
        self.assertEqual(counts["TC-13"], 4)
        claude = {k: v for k, v in counts.items() if k not in ("TC-09", "TC-14")}  # TC-09 / TC-14 為手寫參考解
        self.assertEqual(len(claude), 12)
        self.assertTrue(all(claude.values()))  # 12 支 Claude 輸出都自行寫了 Assumptions 區塊
        self.assertEqual(sum(claude.values()), 34)
        tc02 = [t for _, t in texts(read("tests", "llm_eval_golden", "TC-02.st"))]
        self.assertEqual(tc02[1], "stop is TRUE when a stop is requested. If a normally closed stop button is used, "
                                  "invert it at the input mapping.")

    def test_real_openai_outputs(self):
        codes = []

        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k == "code" and isinstance(v, str) and "PROGRAM" in v.upper():
                        codes.append(v)
                    else:
                        walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        for f in sorted(glob.glob(os.path.join(ROOT, "docs", "eval_20261206", "*.json"))):
            with open(f, encoding="utf-8") as fh:
                walk(json.load(fh))
        found = [extract(c) for c in codes]
        self.assertEqual(len(codes), 203)
        self.assertEqual(sum(1 for x in found if x), 81)
        self.assertEqual(sum(len(x) for x in found), 166)
        self.assertEqual(len({i["text"] for x in found for i in x}), 94)


class Prompt(unittest.TestCase):
    def test_rule_in_every_profile_and_workspace(self):
        from plc_st.profiles import PROFILES
        from plc_st.workspace import _output_rule
        for name in PROFILES:
            with self.subTest(profile=name):
                sp = system_prompt(name)
                self.assertIn("(* ASSUMPTIONS:\n     - <assumption>\n  *)", sp)
                self.assertIn("never change the logic because of it", sp)
                self.assertIn("NO/NC wiring of push buttons", sp)
        self.assertIn("(* ASSUMPTIONS:", system_prompt("iec", output=_output_rule("fb", "FB_Valve")))
        self.assertNotIn("state the assumption in a (* comment *)", build_prompt("r")[0])  # 舊的零散寫法改為固定格式

    def test_mock_lists_assumptions_consistent_with_logic(self):
        code, issues, rounds = generate_checked(Mock(), "start stop motor")
        self.assertEqual(rounds, 1)
        self.assertFalse([i for i in issues if i.severity == "error"])
        items = [t for _, t in texts(code)]
        self.assertEqual(len(items), 3)
        self.assertIn("stop is a normally open (NO) stop push button: TRUE while pressed", items[1])
        self.assertIn("motor := (start OR motor) AND NOT stop;", code)  # 停止鈕常開 → AND NOT stop,與假設一致
        draft = Mock().complete(system_prompt("iec"), "Requirement:\nx")
        self.assertEqual(texts(extract_st(draft)), texts(code))  # 初稿與修正輪的假設相同(差異只有 alarm_lamp 宣告)

    def test_extract_st_keeps_assumptions_without_fence(self):
        t = "Here is the program:\n(* ASSUMPTIONS:\n   - stop is NC\n*)\nPROGRAM P\nVAR x : BOOL; END_VAR\nx := TRUE;\nEND_PROGRAM\nThanks"
        self.assertTrue(extract_st(t).startswith("(* ASSUMPTIONS:"))
        t2 = "Intro (* not an assumption *)\nPROGRAM P\nVAR x : BOOL; END_VAR\nx := TRUE;\nEND_PROGRAM"
        self.assertTrue(extract_st(t2).startswith("PROGRAM P"))  # 一般註解維持原行為
        fenced = "```st\n(* ASSUMPTIONS:\n - a\n*)\nPROGRAM P\nEND_PROGRAM\n```"
        self.assertEqual(extract_st(fenced), "(* ASSUMPTIONS:\n - a\n*)\nPROGRAM P\nEND_PROGRAM\n")


class ExportCarry(unittest.TestCase):
    def count(self, out, phrase):
        return out.count(phrase)

    def test_header_assumptions_in_every_format_once(self):
        for fmt in FORMATS:
            with self.subTest(fmt=fmt):
                out = export(CANON, fmt)
                self.assertEqual(out.count("Stop push button is wired NC"), 1)
                self.assertEqual(out.count("E-stop is cut by a safety relay"), 1)
                self.assertEqual(out.count("the motor contactor has no feedback contact"), 1)  # 本體內的不重複
        self.assertEqual(validate_plcopen(export(CANON, "plcopen")), [])

    def test_declaration_assumptions(self):
        src = ("PROGRAM P\nVAR_INPUT\n  stop : BOOL; (* Assumption: stop is wired NC *)\nEND_VAR\nVAR_OUTPUT q : BOOL; END_VAR\n"
               "q := stop;\nEND_PROGRAM")
        for fmt in FORMATS:
            with self.subTest(fmt=fmt):
                self.assertEqual(export(src, fmt).count("stop is wired NC"), 1)  # scl / st 保留宣告區;其他格式帶進本體
        self.assertEqual(_carry_assumptions(src, "scl"), src)

    def test_fb_header_goes_to_program_body(self):
        src = ("(* ASSUMPTIONS:\n - valve limit switches are NO *)\nFUNCTION_BLOCK FB_V\nVAR_INPUT a : BOOL; END_VAR\n"
               "VAR_OUTPUT q : BOOL; END_VAR\nq := a;\nEND_FUNCTION_BLOCK\n"
               "PROGRAM Main\nVAR v : FB_V; s : BOOL; END_VAR\nv(a := s);\nEND_PROGRAM\n")
        for fmt in ("plcopen", "scl", "l5x"):
            with self.subTest(fmt=fmt):
                out = export(src, fmt)
                self.assertEqual(out.count("valve limit switches are NO"), 1)
        body = _carry_assumptions(src)
        self.assertLess(body.index("PROGRAM Main"), body.index("confirm on site"))

    def test_without_assumptions_unchanged(self):
        files = sorted(glob.glob(os.path.join(ROOT, "examples", "**", "*.st"), recursive=True)
                       + glob.glob(os.path.join(ROOT, "plc_st", "benchmark_tasks", "*", "reference.st")))
        for f in files:
            src = read(f)
            if extract(src):
                continue
            for fmt in ("plcopen", "scl"):
                with self.subTest(f=os.path.basename(f), fmt=fmt):
                    self.assertIs(_carry_assumptions(src, fmt), src)

    def test_sop_conveyor_exports(self):
        src = read("examples", "sop_conveyor.st")
        for fmt in FORMATS:
            with self.subTest(fmt=fmt):
                out = export(src, fmt)
                self.assertEqual(out.count("停止按鈕為常閉(NC)接線"), 1)
                self.assertEqual(out.count("馬達接觸器沒有回授接點"), 1)
        self.assertEqual(validate_plcopen(export(src, "plcopen")), [])


class WebApi(unittest.TestCase):
    def test_endpoint(self):
        st, j = handle("POST", "/api/assumptions", {"code": CANON}, State())
        self.assertEqual(st, 200)
        self.assertEqual(j["count"], 3)
        self.assertEqual(j["items"][0]["line"], 2)
        self.assertEqual(j["logic"], logic_hash(CANON))
        st, j = handle("POST", "/api/assumptions", {"code": ""}, State())
        self.assertEqual((st, j["count"], j["items"]), (200, 0, []))
        st, j = handle("POST", "/api/assumptions", {"code": 123}, State())
        self.assertEqual(st, 400)

    def test_ui_wiring(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        for s in ('id="genasm"', 'id="expasm"', "/api/assumptions", "現場電氣 / 接線假設確認", "plcst.asm",
                  "asmXcards()", "建議全部確認後再匯出(不阻擋匯出)"):
            self.assertIn(s, html)


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_assumptions_command(self):
        f = os.path.join(ROOT, "examples", "sop_conveyor.st")
        code, out, _ = self.run_cli("assumptions", f)
        self.assertEqual(code, 0)
        self.assertIn("現場電氣 / 接線假設 6 項", out)
        self.assertIn("  [ ] 第 11 行  停止按鈕為常閉(NC)接線", out)
        code, out, _ = self.run_cli("assumptions", f, "--json")
        j = json.loads(out)
        self.assertEqual((j["count"], len(j["items"]), j["items"][0]["line"]), (6, 6, 10))
        code, out, _ = self.run_cli("assumptions", os.path.join(ROOT, "examples", "motor.st"))
        self.assertEqual(code, 0)
        self.assertIn("程式中沒有假設註解", out)

    def test_export_reminder(self):
        _, out, err = self.run_cli("export", os.path.join(ROOT, "examples", "sop_conveyor.st"), "--format", "scl")
        self.assertIn("info: 程式列出 6 項現場電氣 / 接線假設", err)
        self.assertIn("停止按鈕為常閉(NC)接線", out)
        _, _, err = self.run_cli("export", os.path.join(ROOT, "examples", "motor.st"), "--format", "scl")
        self.assertNotIn("假設", err)


class Docs(unittest.TestCase):
    def test_manual_and_readme(self):
        man = read("docs", "user_manual.md")
        self.assertIn("現場電氣 / 接線假設", man)
        self.assertIn("plc-st assumptions", man)
        self.assertIn("(* ASSUMPTIONS:", man)
        self.assertIn("現場假設檢核卡", read("README.md"))
        self.assertTrue(re.search(r"\]\(screenshots/e10/[^)]+\.png\)", man))


if __name__ == "__main__":
    unittest.main()
