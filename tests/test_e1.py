"""E1(= D2d):工控安全 lint(U11 CASE 永假分支、U12 分支內計時器、U13 危險側預設值)、
U10 Gemini 預設模型、U20 非安全等級提示。"""
import glob
import os
import unittest

from plc_st.checker import check
from plc_st.llm import DEFAULT_MODELS, SYSTEM_PROMPT, Provider, build_prompt, generate_checked, get_provider
from plc_st.parser import parse
from plc_st.safety_lint import is_safety_name
from plc_st.tags import preview_tags
from plc_st.web import handle

ROOT = os.path.join(os.path.dirname(__file__), "..")


def prog(decls, body, pre=""):
    return f"{pre}PROGRAM Main\nVAR\n{decls}\nEND_VAR\n{body}\nEND_PROGRAM\n"


def safety(src, sev=None):
    return [i for i in check(src) if i.msg.startswith("safety:") and (sev is None or i.severity == sev)]


# 使用者實測(大型多軸設備)最小重現:從 110 狀態啟動時要先解除機構鎖定,判斷卻寫在 40 的分支內
FIELD = """PROGRAM Main
VAR_INPUT
  I_EStop : BOOL := TRUE;
  I_DumpOk : BOOL := TRUE;
  I_Start : BOOL;
END_VAR
VAR_OUTPUT
  Q_Unlock : BOOL;
  Q_Move : BOOL;
END_VAR
VAR
  st : INT := 110;
  tMove : TON;
END_VAR
CASE st OF
  110:
    IF I_Start THEN st := 40; END_IF;
  40:
    IF st = 110 THEN
      Q_Unlock := TRUE;
    END_IF;
    Q_Move := TRUE;
    tMove(IN := TRUE, PT := T#5s);
    IF tMove.Q THEN st := 50; END_IF;
END_CASE;
END_PROGRAM
"""

CASE_DECL = "st : INT; x : BOOL; a : BOOL; y : INT;"


def case_body(arms, els=""):
    return f"CASE st OF\n{arms}\n{('ELSE ' + els) if els else ''}\nEND_CASE;"


class ParserLineTests(unittest.TestCase):
    def test_if_and_case_carry_lines(self):
        p = parse(prog("st : INT; x : BOOL;", "IF x THEN\n  st := 1;\nELSIF st = 2 THEN\n  st := 3;\nEND_IF;\n"
                                               "CASE st OF\n  1: x := TRUE;\n  2, 3:\n    x := FALSE;\nEND_CASE;"))
        i, c = p["body"]
        self.assertEqual(i[0], "if")
        self.assertEqual(i[3], [5, 7])  # IF 第 5 行、ELSIF 第 7 行
        self.assertEqual(c[0], "case")
        self.assertEqual((c[4], c[5]), (10, [11, 12]))


class FieldReproTests(unittest.TestCase):
    def test_field_case_reports_error_and_warnings(self):
        iss = safety(FIELD)
        err = [i for i in iss if i.severity == "error"]
        self.assertEqual(len(err), 1)
        self.assertEqual(err[0].line, 19)
        self.assertIn("'st = 110' is always FALSE", err[0].msg)
        self.assertIn("branch 40", err[0].msg)
        warns = sorted((i.line, i.msg.split(" — ")[0]) for i in iss if i.severity == "warning")
        self.assertEqual(warns, [(3, "safety: safety-related input I_EStop defaults to TRUE"),
                                 (4, "safety: safety-related input I_DumpOk defaults to TRUE"),
                                 (23, "safety: TON tMove is only called inside IF/CASE branches")])

    def test_fixed_version_is_clean(self):
        fixed = (FIELD.replace(":= TRUE;\n  I_DumpOk", ";\n  I_DumpOk").replace("I_DumpOk : BOOL := TRUE", "I_DumpOk : BOOL")
                 .replace("  110:\n    IF I_Start THEN st := 40; END_IF;",
                          "  110:\n    Q_Unlock := TRUE;\n    IF I_Start THEN st := 40; END_IF;")
                 .replace("    IF st = 110 THEN\n      Q_Unlock := TRUE;\n    END_IF;\n", "")
                 .replace("    tMove(IN := TRUE, PT := T#5s);\n", "")
                 .replace("CASE st OF", "tMove(IN := st = 40, PT := T#5s);\nCASE st OF"))
        self.assertEqual(safety(fixed), [], fixed)


class CaseAlwaysFalseTests(unittest.TestCase):
    def errs(self, arms, els="", decls=CASE_DECL, pre=""):
        return safety(prog(decls, case_body(arms, els), pre), "error")

    def test_eq_other_label_is_error(self):
        e = self.errs("10: y := 1;\n40: IF st = 110 THEN x := TRUE; END_IF;\n110: y := 2;")
        self.assertEqual(len(e), 1)
        self.assertIn("always FALSE", e[0].msg)

    def test_reversed_and_function_forms(self):
        self.assertEqual(len(self.errs("40: IF 110 = st THEN x := TRUE; END_IF;")), 1)
        self.assertEqual(len(self.errs("40: x := EQ(st, 110);")), 1)
        self.assertEqual(len(self.errs("40: x := a AND (st = 7);")), 1)  # 指派右側、AND 內

    def test_ne_other_label_is_always_true(self):
        e = self.errs("40: IF st <> 110 THEN x := TRUE; END_IF;")
        self.assertEqual(len(e), 1)
        self.assertIn("always TRUE", e[0].msg)

    def test_ne_own_single_label_is_always_false(self):
        e = self.errs("40: IF st <> 40 THEN x := TRUE; END_IF;")
        self.assertEqual(len(e), 1)
        self.assertIn("always FALSE", e[0].msg)

    def test_own_label_or_range_ok(self):
        self.assertEqual(self.errs("40, 110: IF st = 110 THEN x := TRUE; END_IF;"), [])
        self.assertEqual(self.errs("10..50: IF st = 30 THEN x := TRUE; END_IF;"), [])
        self.assertEqual(self.errs("10..50: IF st <> 30 THEN x := TRUE; END_IF;"), [])
        self.assertEqual(self.errs("40: IF st = 40 AND a THEN x := TRUE; END_IF;"), [])  # 多餘但無害

    def test_range_label_out_of_range(self):
        self.assertEqual(len(self.errs("10..50: IF st = 60 THEN x := TRUE; END_IF;")), 1)

    def test_reassigned_before_is_ok(self):
        self.assertEqual(self.errs("40: st := 110;\n    IF st = 110 THEN x := TRUE; END_IF;"), [])
        self.assertEqual(self.errs("40: IF a THEN st := 110; END_IF;\n    IF st = 110 THEN x := TRUE; END_IF;"), [])

    def test_elsif_after_assigning_branch_still_error(self):
        # ELSIF 只在前一個條件不成立(該分支沒執行)時才判斷,st 仍是 40
        e = self.errs("40: IF a THEN st := 110; ELSIF st = 110 THEN x := TRUE; END_IF;")
        self.assertEqual(len(e), 1)

    def test_comparison_after_check_in_same_branch_body(self):
        e = self.errs("40: IF st = 110 THEN st := 1; END_IF;\n    IF st = 1 THEN x := TRUE; END_IF;")
        self.assertEqual(len(e), 1)  # 第一個比對報錯;之後 st 可能已改寫,第二個不判斷

    def test_loop_with_assignment_not_reported(self):
        self.assertEqual(self.errs("40: WHILE st = 110 DO st := st + 1; END_WHILE;"), [])
        self.assertEqual(self.errs("40: FOR y := 1 TO 3 DO IF st = 110 THEN x := TRUE; END_IF; st := 110; END_FOR;"), [])

    def test_loop_without_assignment_reported(self):
        self.assertEqual(len(self.errs("40: FOR y := 1 TO 3 DO IF st = 110 THEN x := TRUE; END_IF; END_FOR;")), 1)

    def test_non_constant_comparand_not_reported(self):
        self.assertEqual(self.errs("40: IF st = y THEN x := TRUE; END_IF;"), [])

    def test_constants_resolved(self):
        decls = CASE_DECL + "\nEND_VAR\nVAR CONSTANT S_RUN : INT := 40; S_HOME : INT := 110;"
        e = self.errs("S_RUN: IF st = S_HOME THEN x := TRUE; END_IF;", decls=decls)
        self.assertEqual(len(e), 1)
        self.assertIn("'st = S_HOME'", e[0].msg)
        self.assertEqual(self.errs("S_RUN, S_HOME: IF st = S_HOME THEN x := TRUE; END_IF;", decls=decls), [])

    def test_else_branch_compares_other_label(self):
        e = self.errs("10: y := 1;\n40: y := 2;", els="IF st = 40 THEN x := TRUE; END_IF;")
        self.assertEqual(len(e), 1)
        self.assertIn("ELSE branch", e[0].msg)
        self.assertEqual(self.errs("10: y := 1;\n40: y := 2;", els="IF st = 99 THEN x := TRUE; END_IF;"), [])

    def test_fb_output_and_inout_modifications(self):
        pre = ("FUNCTION_BLOCK Fx\nVAR_IN_OUT io : INT; END_VAR\nio := 110;\nEND_FUNCTION_BLOCK\n"
               "FUNCTION_BLOCK Fo\nVAR_OUTPUT o : INT; END_VAR\no := 110;\nEND_FUNCTION_BLOCK\n")
        decls = CASE_DECL + " fx : Fx; fo : Fo;"
        self.assertEqual(self.errs("40: fx(io := st);\n    IF st = 110 THEN x := TRUE; END_IF;", decls=decls, pre=pre), [])
        self.assertEqual(self.errs("40: fo(o => st);\n    IF st = 110 THEN x := TRUE; END_IF;", decls=decls, pre=pre), [])
        self.assertEqual(len(self.errs("40: fx(io := y);\n    IF st = 110 THEN x := TRUE; END_IF;", decls=decls, pre=pre)), 1)

    def test_selector_is_fb_member(self):
        pre = "FUNCTION_BLOCK Ax\nVAR_OUTPUT State : INT; END_VAR\nState := 110;\nEND_FUNCTION_BLOCK\n"
        src = prog("ax : Ax; x : BOOL;", "CASE ax.State OF\n 40: IF ax.State = 110 THEN x := TRUE; END_IF;\nEND_CASE;", pre)
        self.assertEqual(len(safety(src, "error")), 1)
        src2 = prog("ax : Ax; x : BOOL;", "CASE ax.State OF\n 40: ax();\n IF ax.State = 110 THEN x := TRUE; END_IF;\nEND_CASE;", pre)
        self.assertEqual(safety(src2, "error"), [])

    def test_global_selector_and_user_call(self):
        src = ("VAR_GLOBAL gst : INT; END_VAR\nFUNCTION_BLOCK Fb\nVAR_EXTERNAL gst : INT; END_VAR\ngst := 110;\n"
               "END_FUNCTION_BLOCK\nPROGRAM Main\nVAR f : Fb; x : BOOL; END_VAR\n"
               "CASE gst OF\n 40: f();\n IF gst = 110 THEN x := TRUE; END_IF;\nEND_CASE;\nEND_PROGRAM\n")
        self.assertEqual(safety(src, "error"), [])

    def test_case_inside_function_block_and_nested(self):
        src = ("FUNCTION_BLOCK Seq\nVAR_INPUT go : BOOL; END_VAR\nVAR st : INT; k : INT; q : BOOL; END_VAR\n"
               "CASE st OF\n 0: IF go THEN st := 10; END_IF;\n 10:\n  CASE k OF\n   1: IF st = 0 THEN q := TRUE; END_IF;\n"
               "  END_CASE;\nEND_CASE;\nEND_FUNCTION_BLOCK\n"
               "PROGRAM Main\nVAR s : Seq; END_VAR\ns(go := TRUE);\nEND_PROGRAM\n")
        e = safety(src, "error")
        self.assertEqual([i.line for i in e], [8])

    def test_return_stops_scan(self):
        src = ("FUNCTION_BLOCK F\nVAR st : INT; x : BOOL; END_VAR\nCASE st OF\n 40: RETURN;\n IF st = 1 THEN x := TRUE; END_IF;\n"
               "END_CASE;\nEND_FUNCTION_BLOCK\nPROGRAM Main\nVAR f : F; END_VAR\nf();\nEND_PROGRAM\n")
        self.assertEqual(safety(src, "error"), [])

    def test_feeds_repair_prompt(self):
        class Seq(Provider):
            name = "mock"

            def __init__(self, replies):
                super().__init__(model="t")
                self.replies, self.users = list(replies), []

            def complete(self, system, user):
                self.users.append(user)
                return "```st\n" + self.replies.pop(0) + "\n```"

        fixed = FIELD.replace("    IF st = 110 THEN\n      Q_Unlock := TRUE;\n    END_IF;\n", "")
        p = Seq([FIELD, fixed])
        code, issues, rounds = generate_checked(p, "req", max_rounds=2)
        self.assertEqual(rounds, 1)
        self.assertIn("safety: condition 'st = 110' is always FALSE", p.users[1])
        self.assertNotIn("TON tMove is only called", p.users[1])  # warning 不回饋 LLM
        self.assertTrue(any("TON tMove" in i.msg for i in issues))  # 但列在結果


class BranchTimerTests(unittest.TestCase):
    def warns(self, decls, body, pre=""):
        return [i for i in safety(prog(decls, body, pre), "warning") if "only called inside" in i.msg]

    def test_timer_edge_counter_only_in_branch(self):
        w = self.warns("st : INT; t : TON; r : R_TRIG; c : CTU; f : F_TRIG; x : BOOL;",
                       "CASE st OF\n 1: t(IN := TRUE, PT := T#1s);\n 2: r(CLK := x);\n f(CLK := x);\nEND_CASE;\n"
                       "IF x THEN c(CU := x, PV := 3); END_IF;")
        self.assertEqual(sorted(i.msg.split(" is only")[0] for i in w),
                         ["safety: CTU c", "safety: F_TRIG f", "safety: R_TRIG r", "safety: TON t"])
        self.assertEqual(sorted(i.line for i in w), [6, 7, 8, 10])

    def test_called_outside_is_ok(self):
        self.assertEqual(self.warns("st : INT; t : TON;",
                                    "t(IN := st = 1, PT := T#1s);\nCASE st OF\n 1: IF t.Q THEN st := 2; END_IF;\nEND_CASE;"), [])
        # 分支外與分支內都有呼叫
        self.assertEqual(self.warns("st : INT; t : TON; x : BOOL;",
                                    "t(IN := x, PT := T#1s);\nIF x THEN t(IN := TRUE, PT := T#1s); END_IF;"), [])

    def test_every_path_calls_is_ok(self):
        self.assertEqual(self.warns("t : TON; x : BOOL;",
                                    "IF x THEN t(IN := TRUE, PT := T#1s); ELSE t(IN := x, PT := T#1s); END_IF;"), [])
        self.assertEqual(self.warns("st : INT; t : TON;",
                                    "CASE st OF\n 1: t(IN := TRUE, PT := T#1s);\nELSE t(IN := st = 2, PT := T#2s);\nEND_CASE;"), [])
        # 少了 ELSE → 仍是分支內
        self.assertEqual(len(self.warns("t : TON; x : BOOL; y : BOOL;",
                                        "IF x THEN t(IN := TRUE, PT := T#1s); ELSIF y THEN t(IN := y, PT := T#1s); END_IF;")), 1)

    def test_reset_call_suppresses(self):
        self.assertEqual(self.warns("st : INT; t : TON;",
                                    "CASE st OF\n 1: t(IN := TRUE, PT := T#1s);\n"
                                    "    IF t.Q THEN t(IN := FALSE); st := 2; END_IF;\nEND_CASE;"), [])

    def test_bistable_and_plain_fb_ignored(self):
        pre = "FUNCTION_BLOCK P\nVAR_INPUT a : BOOL; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\nq := a;\nEND_FUNCTION_BLOCK\n"
        self.assertEqual(self.warns("x : BOOL; s : SR; p : P;", "IF x THEN s(S1 := x); p(a := x); END_IF;", pre), [])

    def test_user_fb_with_timer_only_in_branch(self):
        pre = ("FUNCTION_BLOCK Inner\nVAR_INPUT go : BOOL; END_VAR\nVAR t : TON; END_VAR\n"
               "t(IN := go, PT := T#1s);\nEND_FUNCTION_BLOCK\n"
               "FUNCTION_BLOCK Axis\nVAR_INPUT go : BOOL; END_VAR\nVAR i : Inner; END_VAR\ni(go := go);\nEND_FUNCTION_BLOCK\n")
        w = self.warns("st : INT; ax : Axis;", "CASE st OF\n 1: ax(go := TRUE);\nEND_CASE;", pre)
        self.assertEqual(len(w), 1)
        self.assertIn("Axis instance ax contains Inner", w[0].msg)

    def test_timer_inside_fb_body(self):
        src = ("FUNCTION_BLOCK F\nVAR_INPUT go : BOOL; END_VAR\nVAR t : TON; END_VAR\n"
               "IF go THEN t(IN := TRUE, PT := T#1s); END_IF;\nEND_FUNCTION_BLOCK\n"
               "PROGRAM Main\nVAR f : F; END_VAR\nf(go := TRUE);\nEND_PROGRAM\n")
        w = [i for i in safety(src, "warning") if "TON t" in i.msg]
        self.assertEqual([i.line for i in w], [4])


class SafeDefaultTests(unittest.TestCase):
    def test_names(self):
        for n in ("EStop", "I_EStop", "estop", "Estop_OK", "I_DumpOk", "SafetyDoorClosed", "bClamped", "estopok",
                  "GuardLocked", "xInterlock", "PermitRun", "SAFE_TO_MOVE", "EmergencyStopOK"):
            self.assertTrue(is_safety_name(n), n)
        for n in ("start", "book", "token", "lookup", "EStopPressed", "SafetyFault", "Unlocked", "GuardOpen",
                  "NotSafe", "EStopActive", "motor_run", "okay_count_x"):
            self.assertFalse(is_safety_name(n), n)

    def warns(self, src):
        return [i for i in safety(src, "warning") if "defaults to TRUE" in i.msg]

    def test_var_input_and_address(self):
        src = ("PROGRAM Main\nVAR_INPUT EStop : BOOL := TRUE; start : BOOL := TRUE; SafetyFault : BOOL := TRUE;"
               " Permit : BOOL := FALSE; Clamped : BOOL; END_VAR\n"
               "VAR GuardLocked AT %IX0.1 : BOOL := TRUE; SafeOk : BOOL := TRUE; END_VAR\n"
               "VAR_OUTPUT InterlockOk : BOOL := TRUE; END_VAR\nEND_PROGRAM\n")
        w = self.warns(src)
        self.assertEqual(sorted(i.msg.split(" defaults")[0] for i in w),
                         ["safety: safety-related input EStop", "safety: safety-related input GuardLocked"])

    def test_fb_input(self):
        src = ("FUNCTION_BLOCK Axis\nVAR_INPUT SafetyOk : BOOL := TRUE; END_VAR\nEND_FUNCTION_BLOCK\n"
               "PROGRAM Main\nVAR a : Axis; END_VAR\na();\nEND_PROGRAM\n")
        w = self.warns(src)
        self.assertEqual(len(w), 1)
        self.assertIn("SafetyOk of Axis", w[0].msg)
        self.assertEqual(w[0].line, 2)

    def test_tag_preview_warns(self):
        pv = preview_tags("name,type,direction,init,comment,address\nI_EStop,BOOL,IN,TRUE,急停\nstart,BOOL,IN,TRUE,\n"
                          "GuardLocked,BOOL,VAR,TRUE,,%IX0.1\nEStop2,BOOL,IN,FALSE,\nLampOk,BOOL,OUT,TRUE,\n")
        self.assertEqual(pv["warnings"], 2)
        self.assertEqual([r["name"] for r in pv["rows"] if r["warn"]], ["I_EStop", "GuardLocked"])
        self.assertIn("斷線", pv["rows"][0]["warn"])
        self.assertEqual(pv["errors"], 0)


class CorpusNoFalsePositiveTests(unittest.TestCase):
    """30 題題庫參考解與 examples/ 不得誤報;唯一命中(aoi_l5x.st)已判定為真問題。"""

    def test_benchmark_references_clean(self):
        refs = sorted(glob.glob(os.path.join(ROOT, "plc_st", "benchmark_tasks", "*", "reference.st")))
        self.assertEqual(len(refs), 30)
        for f in refs:
            with open(f, encoding="utf-8") as fh:
                self.assertEqual(safety(fh.read()), [], f)

    def test_examples_clean_except_documented(self):
        files = sorted(glob.glob(os.path.join(ROOT, "examples", "**", "*.st"), recursive=True))
        self.assertGreater(len(files), 30)
        hits = {}
        for f in files:
            with open(f, encoding="utf-8") as fh:
                iss = safety(fh.read())
            if iss:
                hits[os.path.basename(f)] = [(i.severity, i.line) for i in iss]
        self.assertEqual(hits, {"aoi_l5x.st": [("warning", 36)]})


class ConfigTests(unittest.TestCase):
    def test_gemini_default_model(self):
        self.assertEqual(DEFAULT_MODELS["gemini"], "gemini-2.5-flash")
        sent = {}
        p = get_provider("gemini", transport=lambda u, h, pl: sent.update(url=u) or
                         {"candidates": [{"content": {"parts": [{"text": "x"}]}, "finishReason": "STOP"}]})
        p.complete("s", "u")
        self.assertIn("/models/gemini-2.5-flash:generateContent", sent["url"])

    def test_version_api_lists_default_models(self):
        st, j = handle("GET", "/api/version", {}, {})
        self.assertEqual(st, 200)
        self.assertEqual(j["default_models"]["gemini"], "gemini-2.5-flash")
        self.assertNotIn("mock", j["default_models"])

    def test_system_prompt_safety_rules(self):
        system = build_prompt("r")[0]
        self.assertIn("OUTSIDE IF/CASE branches", system)
        self.assertIn("always FALSE", system)
        self.assertIn("default to FALSE (fail-safe)", system)
        self.assertIn("{platform}", SYSTEM_PROMPT)  # E5:原 {vendor},改為依 Profile 產生的平台規則段落


class NonSafetyNoticeTests(unittest.TestCase):
    """U20:產生頁、匯出頁、手冊、README 都有非安全等級提示。"""

    def read(self, *p):
        with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
            return f.read()

    def test_ui_generate_and_export(self):
        html = self.read("plc_st", "web", "index.html")
        for nid in ("gensafe", "expsafe"):
            self.assertIn(f'id="{nid}"', html)
        self.assertEqual(html.count("非安全等級(Non-Safety-Rated)控制邏輯"), 2)
        self.assertIn("ISO 13849 / IEC 61508", html)

    def test_manual_and_readme(self):
        for doc in (("docs", "user_manual.md"), ("README.md",)):
            t = self.read(*doc)
            self.assertIn("Non-Safety-Rated", t, doc)
            self.assertIn("ISO 13849", t, doc)
        self.assertIn("### 6.1 工控安全檢查", self.read("docs", "user_manual.md"))


if __name__ == "__main__":
    unittest.main()
