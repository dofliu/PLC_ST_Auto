"""E5(= D2c):U4 依 Profile 把方言規則注入 system prompt、U3a 產生流程每輪與總計 tokens / 費用。

U4 的規則由 dialect.py(_RESERVED、_LOGIX_EQUIV、_DEVICE、_ENUM_HINT…)與 profiles.py 型別表產生;
這裡除了驗證 prompt 內容,也驗證「規則說的是真的」:規則禁止的寫法確實會讓檢查器報錯 / 出方言警告 / 讓匯出中止,
依規則改寫的程式則不再出現那些警告(沒有 LLM 金鑰時以這種方式離線驗證 U4 的效果,不以 mock 結果代替評測)。"""
import contextlib
import io
import json
import os
import re
import sys
import unittest
from unittest import mock

from plc_st import dialect, llm, llm_eval, web
from plc_st.checker import check
from plc_st.cli import main, usage_line
from plc_st.dialect import platform_prompt, portability_rules, prompt_rules
from plc_st.export import export
from plc_st.lexer import STError
from plc_st.llm import (SYSTEM_PROMPT, Claude, Gemini, LLMTruncated, Mock, Ollama, OpenAI, UsageMeter, build_prompt,
                        generate_checked, system_prompt, usage_of)
from plc_st.profiles import PROFILES

sys.path.insert(0, os.path.dirname(__file__))
from _env import no_api_keys  # noqa: E402

ALL_TYPES = set(dialect._TYPE_ORDER)
GOOD = "PROGRAM Main\nVAR_INPUT\n  start : BOOL;\nEND_VAR\nVAR_OUTPUT\n  motor : BOOL;\nEND_VAR\nmotor := start;\nEND_PROGRAM"
BAD = GOOD.replace("motor := start;", "motor := start AND ghost;")


def warnings_of(src, profile):
    return [i.msg for i in check(src, profile) if i.severity == "warning"]


def errors_of(src, profile):
    return [i.msg for i in check(src, profile) if i.severity == "error"]


class PromptContentTests(unittest.TestCase):
    """U4:build_prompt() 的 system prompt 依 Profile 帶入平台規則。"""

    def test_every_profile_builds_a_prompt(self):
        for name, prof in PROFILES.items():
            with self.subTest(name):
                system, user = build_prompt("馬達啟停", vendor=name)
                self.assertIn(f"Target platform: {name} ({prof.note}).", system)
                self.assertNotIn("{", system.replace("{ ", ""), "格式化後不應殘留佔位符")
                self.assertEqual(system, system_prompt(name))
                self.assertIn("Requirement:", user)
                self.assertLess(len(system), 7000, "平台規則要精簡(每次呼叫都會送出,影響 token 費用)")

    def test_generic_profile_has_no_platform_block(self):
        system = build_prompt("r")[0]
        self.assertIn("Target platform: iec", system)
        self.assertNotIn("Platform rules", system)
        self.assertEqual(prompt_rules("iec"), [])
        for r in portability_rules():  # 可攜性規則所有 profile 都有
            self.assertIn(r, system)

    def test_s7_1200_rules(self):
        system = build_prompt("r", vendor="siemens-s7-1200")[0]
        self.assertIn("Platform rules for siemens-s7-1200", system)
        never = re.search(r"Never declare ([A-Z, ]+) \(", system).group(1).split(", ")
        self.assertEqual(set(never), {"LINT", "ULINT", "LWORD", "LTIME", "DT"})
        for frag in ('FUNCTION_BLOCK "P_FB"', '"P_DB"', "VAR_IN_OUT", "TON_TIME", "not TIA Portal SCL source",
                     "%IX0.0", "VAR_GLOBAL", "integer literal"):
            self.assertIn(frag, system)

    def test_s7_1500_has_structure_rules_but_all_types(self):
        system = build_prompt("r", vendor="siemens-s7-1500")[0]
        self.assertIn('"P_FB"', system)
        self.assertNotIn("Never declare", system)

    def test_rockwell_rules(self):
        system = build_prompt("r", vendor="rockwell")[0]
        for frag in ("DINT milliseconds", "no T# literal", "R_TRIG / F_TRIG", "OSRI", "RS / SR", "TONR", "FBD_TIMER",
                     "CTUD", "never use TP", "ARRAY[0..9]", "No VAR_TEMP", "no user FUNCTION", "Add-On Instruction",
                     "** operator"):
            self.assertIn(frag, system)
        self.assertIn("take precedence over the general rules", system)

    def test_mitsubishi_and_omron_rules(self):
        m = build_prompt("r", vendor="mitsubishi")[0]
        self.assertIn("MELSEC devices", m)
        self.assertIn("GX Works3 export does not support user FUNCTION / FUNCTION_BLOCK", m)
        o = build_prompt("r", vendor="omron")[0]
        self.assertIn("never LTIME", o)
        self.assertIn("unique across all enumeration types", o)
        self.assertIn("Sysmac export does not support user FUNCTION / FUNCTION_BLOCK", o)

    def test_overflow_profiles(self):
        self.assertIn("faults the PLC", build_prompt("r", vendor="strict")[0])
        self.assertIn("clamps", build_prompt("r", vendor="saturate")[0])
        self.assertNotIn("exported for this platform", platform_prompt("strict"))
        self.assertIn("exported for this platform", platform_prompt("rockwell"))

    def test_unknown_vendor_and_case(self):
        self.assertEqual(platform_prompt("siemens"), "Target vendor: siemens.")  # 舊呼叫方式相容(非 profile 名稱)
        self.assertEqual(prompt_rules("ROCKWELL"), prompt_rules("rockwell"))
        self.assertEqual(prompt_rules(None), [])

    def test_system_prompt_template(self):
        self.assertIn("{platform}", SYSTEM_PROMPT)
        self.assertIn("{portability}", SYSTEM_PROMPT)


class PromptRulesAreTrueTests(unittest.TestCase):
    """規則與檢查器 / 方言 / 匯出同一來源:規則禁止的寫法確實會被報出來或讓匯出中止。"""

    def test_type_rules_match_checker(self):
        for name, prof in PROFILES.items():
            rules = " ".join(prompt_rules(name))
            m = re.search(r"Never declare ([A-Z, ]+) \(", rules)
            never = set(m.group(1).split(", ")) if m else set()
            with self.subTest(name):
                self.assertEqual(never, ALL_TYPES - prof.types)
                for t in never:
                    src = f"PROGRAM Main\nVAR\n  v : {t};\nEND_VAR\nEND_PROGRAM"
                    self.assertTrue(any("not supported by profile" in e for e in errors_of(src, name)), t)

    def test_reserved_names_match_dialect(self):
        for name in PROFILES:
            fam = dialect._family(name)
            for word in dialect._RESERVED.get(fam, ()):
                with self.subTest(name=name, word=word):
                    self.assertIn(word, platform_prompt(name))
                    src = f"PROGRAM Main\nVAR\n  {word} : INT;\nEND_VAR\nEND_PROGRAM"
                    self.assertTrue(any(word.upper() in w or word.lower() in w.lower() for w in warnings_of(src, name)))

    def test_melsec_device_examples(self):
        rule = next(r for r in prompt_rules("mitsubishi") if "MELSEC devices" in r)
        bad = re.search(r"\(([^)]*) \.\.\.\)", rule).group(1).split(", ")
        good = re.search(r"such as ([\w, ]+)\.", rule).group(1).split(", ")
        self.assertGreaterEqual(len(bad), 6)
        for n in bad:
            self.assertTrue(dialect._DEVICE.match(n), n)
        for n in good:
            self.assertFalse(dialect._DEVICE.match(n), n)

    def test_portability_rules_match_dialect(self):
        rule = portability_rules()[0]
        for kw in dialect._END_STMT:
            self.assertIn(kw + ";", rule)
        src = "PROGRAM Main\nVAR x : BOOL; END_VAR\nIF x THEN x := FALSE; END_IF\nEND_PROGRAM"
        self.assertTrue(any("END_IF without ';'" in w for w in warnings_of(src, "iec")))
        for kw in dialect._PORTABLE_KEYWORDS:
            self.assertIn(kw, dialect._IEC_KEYWORDS)

    def test_siemens_structure_rules_match_scl_export(self):
        inout = "PROGRAM P\nVAR_IN_OUT x : INT; END_VAR\nVAR c : INT; END_VAR\nc := x;\nEND_PROGRAM"
        with self.assertRaisesRegex(STError, "VAR_IN_OUT"):
            export(inout, "scl")
        clash = ("FUNCTION_BLOCK P_FB\nVAR_INPUT a : BOOL; END_VAR\nEND_FUNCTION_BLOCK\n"
                 "PROGRAM P\nVAR f : P_FB; END_VAR\nf(a := TRUE);\nEND_PROGRAM")
        with self.assertRaisesRegex(STError, "P_FB"):
            export(clash, "scl")
        ok = "PROGRAM P\nVAR t : TON; go AT %IX0.0 : BOOL; END_VAR\nt(IN := go, PT := T#1s);\nEND_PROGRAM"
        scl = export(ok, "scl")
        self.assertIn('FUNCTION_BLOCK "P_FB"', scl)
        self.assertIn("TON_TIME", scl)

    def test_rockwell_rules_match_l5x_export(self):
        one_based = "PROGRAM Main\nVAR a : ARRAY[1..4] OF INT; END_VAR\na[1] := 1;\nEND_PROGRAM"
        with self.assertRaisesRegex(STError, "下界"):
            export(one_based, "l5x")
        export(one_based.replace("1..4", "0..3"), "l5x")
        func = ("FUNCTION Twice : INT\nVAR_INPUT v : INT; END_VAR\nTwice := v * 2;\nEND_FUNCTION\n"
                "PROGRAM Main\nVAR a : INT; END_VAR\na := Twice(3);\nEND_PROGRAM")
        with self.assertRaisesRegex(STError, "FUNCTION"):
            export(func, "l5x")

    def test_mitsubishi_omron_rules_match_export(self):
        fb = ("FUNCTION_BLOCK FB_A\nVAR_INPUT a : BOOL; END_VAR\nEND_FUNCTION_BLOCK\n"
              "PROGRAM Main\nVAR f : FB_A; END_VAR\nf(a := TRUE);\nEND_PROGRAM")
        for fmt in ("gxworks", "sysmac"):
            with self.subTest(fmt), self.assertRaisesRegex(STError, "FUNCTION"):
                export(fb, fmt)

    def test_rockwell_rule_examples_avoid_warnings(self):
        """依 Rockwell 規則的範例改寫(DINT 毫秒、手寫 one-shot、布林自保持、0 起算陣列)→ 只剩 TON 的轉換提示。"""
        iec_style = """PROGRAM Main
VAR_INPUT start : BOOL; stop : BOOL; part : BOOL; END_VAR
VAR_OUTPUT motor : BOOL; done : BOOL; END_VAR
VAR
  rStart : R_TRIG;
  latch : RS;
  pulse : TP;
  tRun : TON;
  counts : ARRAY[1..4] OF INT;
END_VAR
rStart(CLK := start);
latch(S := rStart.Q, R1 := stop);
motor := latch.Q1;
pulse(IN := part, PT := T#200ms);
tRun(IN := motor, PT := T#5s);
done := tRun.Q OR pulse.Q;
IF part THEN counts[1] := counts[1] + 1; END_IF;
END_PROGRAM"""
        ruled = """PROGRAM Main
VAR_INPUT start : BOOL; stop : BOOL; part : BOOL; END_VAR
VAR_OUTPUT motor : BOOL; done : BOOL; END_VAR
VAR
  start_prev : BOOL;
  start_pulse : BOOL;
  tRun : TON;
  RunTime_ms : DINT := 5000;
  counts : ARRAY[0..3] OF INT;
END_VAR
start_pulse := start AND NOT start_prev;
start_prev := start;
motor := (start_pulse OR motor) AND NOT stop;
tRun(IN := motor, PT := RunTime_ms);
done := tRun.Q;
IF part THEN counts[0] := counts[0] + 1; END_IF;
END_PROGRAM"""
        before, after = warnings_of(iec_style, "rockwell"), warnings_of(ruled, "rockwell")
        self.assertEqual(errors_of(ruled, "rockwell"), [])
        for frag in ("T# literal", "R_TRIG", "IEC RS", "IEC TP"):
            self.assertTrue(any(frag in w for w in before), frag)
            self.assertFalse(any(frag in w for w in after), frag)
        self.assertEqual(len(after), 1, after)
        self.assertIn("IEC TON", after[0])
        self.assertLess(len(after), len(before))
        with self.assertRaises(STError):
            export(iec_style, "l5x")  # 1 起算陣列 → L5X 匯出中止
        self.assertIn("<Controller", export(ruled, "l5x"))
        # DINT 毫秒的計時器在虛擬 PLC 上與 T#5s 行為一致
        from plc_st.interpreter import VirtualPLC
        plc = VirtualPLC(ruled, scan_ms=100, profile="rockwell")
        plc.set_input("start", True)
        plc.scan(1)
        plc.set_input("start", False)
        plc.scan(49)
        self.assertTrue(plc.get("motor"))
        self.assertFalse(plc.get("done"))
        plc.scan(2)
        self.assertTrue(plc.get("done"))

    def test_mitsubishi_device_label_rule(self):
        before = "PROGRAM Main\nVAR T1 : TON; C5 : CTU; go : BOOL; END_VAR\nT1(IN := go, PT := T#1s);\nC5(CU := T1.Q, PV := 3);\nEND_PROGRAM"
        after = before.replace("T1", "tDelay").replace("C5", "cntParts")
        self.assertEqual(sum("MELSEC device" in w for w in warnings_of(before, "mitsubishi")), 2)
        self.assertFalse(any("MELSEC device" in w for w in warnings_of(after, "mitsubishi")))


class Recorder:
    """假 transport:依序回傳 responses(最後一個重複),記錄每次的 url / payload。"""

    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def __call__(self, url, headers, payload):
        self.calls.append({"url": url, "payload": payload})
        return self.responses[min(len(self.calls), len(self.responses)) - 1]


def openai_resp(code, tin, tout, finish="stop", usage=True):
    d = {"choices": [{"message": {"content": f"```st\n{code}\n```"}, "finish_reason": finish}]}
    if usage:
        d["usage"] = {"prompt_tokens": tin, "completion_tokens": tout}
    return d


class PromptDeliveryTests(unittest.TestCase):
    """平台規則實際送到各家 API 的 system 欄位,修正輪也帶著同一份 system prompt。"""

    def test_each_provider_sends_platform_rules(self):
        cases = [
            (OpenAI, {"choices": [{"message": {"content": GOOD}}]}, lambda p: p["messages"][0]["content"]),
            (Claude, {"content": [{"type": "text", "text": GOOD}]}, lambda p: p["system"]),
            (Gemini, {"candidates": [{"content": {"parts": [{"text": GOOD}]}}]},
             lambda p: p["systemInstruction"]["parts"][0]["text"]),
            (Ollama, {"message": {"content": GOOD}}, lambda p: p["messages"][0]["content"]),
        ]
        for cls, resp, sys_of in cases:
            with self.subTest(cls.name):
                t = Recorder(resp)
                generate_checked(cls(transport=t), "r", vendor="siemens-s7-1200", max_rounds=0)
                self.assertIn("Platform rules for siemens-s7-1200", sys_of(t.calls[0]["payload"]))

    def test_repair_rounds_keep_platform_rules(self):
        t = Recorder(openai_resp(BAD, 10, 5), openai_resp(GOOD, 20, 6))
        code, issues, rounds = generate_checked(OpenAI(transport=t), "r", vendor="rockwell", max_rounds=2)
        self.assertEqual(rounds, 1)
        systems = [c["payload"]["messages"][0]["content"] for c in t.calls]
        self.assertEqual(len(systems), 2)
        self.assertEqual(systems[0], systems[1])
        self.assertIn("DINT milliseconds", systems[1])
        self.assertIn("Your previous answer", t.calls[1]["payload"]["messages"][1]["content"])


class UsageTests(unittest.TestCase):
    """U3a:各家回應的 token 用量解析與計量(評測與 Web 共用)。"""

    def test_usage_of_each_provider(self):
        self.assertEqual(usage_of({"usage": {"input_tokens": 12, "output_tokens": 3}}), (12, 3))
        self.assertEqual(usage_of({"usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9}}), (7, 2))
        self.assertEqual(usage_of({"usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 4}}), (5, 4))
        # Gemini 2.5 的思考 token 依官方計價算輸出(原本 _Usage 漏算)
        self.assertEqual(usage_of({"usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 4,
                                                     "thoughtsTokenCount": 30}}), (5, 34))
        self.assertEqual(usage_of({"prompt_eval_count": 11, "eval_count": 6, "message": {}}), (11, 6))
        self.assertIsNone(usage_of({"choices": []}))
        self.assertIsNone(usage_of({"usage": {}}))
        self.assertIsNone(usage_of(None))

    def test_meter_counts_and_alias(self):
        self.assertIs(llm_eval._Usage, UsageMeter)
        p = OpenAI(transport=Recorder(openai_resp(GOOD, 100, 20), openai_resp(GOOD, 0, 0, usage=False)))
        m = UsageMeter(p)
        p.complete("s", "u")
        self.assertEqual(m.totals(), {"calls": 1, "input_tokens": 100, "output_tokens": 20, "reported": 1})
        p.complete("s", "u")
        self.assertEqual(m.totals(), {"calls": 2, "input_tokens": 100, "output_tokens": 20, "reported": 1})
        self.assertEqual(m.snap(), (2, 100, 20))

    def test_truncated_response_still_counted(self):
        t = Recorder({"content": [{"type": "text", "text": "PROGRAM x"}], "stop_reason": "max_tokens",
                      "usage": {"input_tokens": 900, "output_tokens": 8192}})
        p = Claude(transport=t)
        m = UsageMeter(p)
        with self.assertRaises(LLMTruncated):
            p.complete("s", "u")
        self.assertEqual(m.totals()["output_tokens"], 8192)

    def test_mock_provider_has_no_transport_calls(self):
        p = Mock()
        m = UsageMeter(p)
        generate_checked(p, "r", max_rounds=1)
        self.assertEqual(m.totals()["calls"], 0)

    def test_usage_line(self):
        u = {"calls": 2, "input_tokens": 3000, "output_tokens": 300, "reported": 2}
        self.assertEqual(usage_line(u), "info: tokens 輸入 3,000 / 輸出 300(2 次呼叫)")
        self.assertEqual(usage_line(u, (3, 15)), "info: tokens 輸入 3,000 / 輸出 300(2 次呼叫) · 估算 $0.0135")
        self.assertIn("1 次未回報", usage_line({**u, "reported": 1}))
        self.assertIn("未回報", usage_line({**u, "reported": 0}))


@contextlib.contextmanager
def fake_http(*responses):
    t = Recorder(*responses)
    with mock.patch.object(llm, "http_post_json", t), mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-fake"}):
        yield t


class WebUsageTests(unittest.TestCase):
    """/api/generate 與串流:每輪 usage、總計、失敗時已消耗的 token、平台規則。"""

    def stream(self, payload):
        evs = []
        web.generate_stream(payload, web.State(), lambda b: evs.append(json.loads(b)))
        return evs

    def test_stream_round_and_total_usage(self):
        with fake_http(openai_resp(BAD, 1000, 100), openai_resp(GOOD, 2000, 200)):
            evs = self.stream({"requirement": "r", "provider": "openai", "profile": "rockwell"})
        start, r0, r1, done = evs
        self.assertEqual(start["type"], "start")
        self.assertEqual(start["profile"], "rockwell")
        self.assertEqual(start["platform_rules"], prompt_rules("rockwell"))
        self.assertEqual(r0["usage"], {"calls": 1, "input_tokens": 1000, "output_tokens": 100, "reported": True})
        self.assertEqual(r1["usage"], {"calls": 1, "input_tokens": 2000, "output_tokens": 200, "reported": True})
        self.assertEqual(done["usage"], {"calls": 2, "input_tokens": 3000, "output_tokens": 300, "reported": 2})
        self.assertEqual([t["usage"]["input_tokens"] for t in done["timeline"]], [1000, 2000])
        self.assertEqual(done["platform_rules"], prompt_rules("rockwell"))

    def test_non_stream_usage_and_iec_rules(self):
        with fake_http(openai_resp(GOOD, 50, 9)):
            st, j = web.handle("POST", "/api/generate", {"requirement": "r", "provider": "openai"}, web.State())
        self.assertEqual(st, 200)
        self.assertEqual(j["usage"]["input_tokens"], 50)
        self.assertEqual(j["timeline"][0]["usage"]["output_tokens"], 9)
        self.assertEqual(j["platform_rules"], [])
        self.assertEqual(j["profile"], "iec")

    def test_service_without_usage(self):
        with fake_http(openai_resp(GOOD, 0, 0, usage=False)):
            evs = self.stream({"requirement": "r", "provider": "openai"})
        self.assertEqual(evs[1]["usage"], {"calls": 1, "input_tokens": 0, "output_tokens": 0, "reported": False})
        self.assertEqual(evs[-1]["usage"]["reported"], 0)

    def test_truncated_error_carries_usage(self):
        cut = {"choices": [{"message": {"content": "```st\nPROGRAM Main\n"}, "finish_reason": "length"}],
               "usage": {"prompt_tokens": 1500, "completion_tokens": 4096}}
        with fake_http(openai_resp(BAD, 1000, 100), cut):
            evs = self.stream({"requirement": "r", "provider": "openai"})
        self.assertEqual(evs[-1]["type"], "error")
        self.assertIn("truncated", evs[-1]["error"])
        self.assertEqual(evs[-1]["usage"], {"calls": 2, "input_tokens": 2500, "output_tokens": 4196, "reported": 2})
        with fake_http(cut):
            st, j = web.handle("POST", "/api/generate", {"requirement": "r", "provider": "openai"}, web.State())
        self.assertEqual(st, 400)  # LLMTruncated 屬 STError(環境 / 設定問題)
        self.assertEqual(j["usage"]["output_tokens"], 4096)

    def test_errors_before_any_call_have_no_usage(self):
        with no_api_keys():
            st, j = web.handle("POST", "/api/generate", {"requirement": "r", "provider": "openai"}, web.State())
        self.assertEqual(st, 400)
        self.assertNotIn("usage", j)
        evs = self.stream({"requirement": "r", "provider": "mock", "tags_csv": "name,type\nx,BOOL\nx,BOOL"})
        self.assertEqual(evs[-1]["type"], "error")
        self.assertNotIn("usage", evs[-1])

    def test_mock_rounds_report_no_usage(self):
        evs = self.stream({"requirement": "r", "provider": "mock", "max_rounds": 1})
        rounds = [e for e in evs if e["type"] == "round"]
        self.assertTrue(rounds)
        for e in rounds:
            self.assertEqual(e["usage"]["calls"], 0)
            self.assertFalse(e["usage"]["reported"])


class EvalProfileTests(unittest.TestCase):
    """`eval --profile`:題庫以目標 Profile 產生(prompt 帶平台規則)與檢查,報告列出方言警告(有金鑰時比較注入前後)。"""

    def test_run_eval_passes_profile_to_prompt(self):
        t = Recorder({"choices": [{"message": {"content": GOOD}}], "usage": {"prompt_tokens": 5, "completion_tokens": 1}})
        res = llm_eval.run_eval(OpenAI(transport=t), case_ids=["TC-01", "TC-07"], max_rounds=0, log=lambda *_: None,
                                profile="rockwell")
        self.assertEqual(res["profile"], "rockwell")
        systems = [c["payload"]["messages"][0]["content"] for c in t.calls]
        self.assertIn("Platform rules for rockwell", systems[0])         # TC-01 用 --profile
        self.assertIn("Platform rules for siemens-s7-1200", systems[1])  # TC-07 固定 S7-1200
        default = llm_eval.run_eval(OpenAI(transport=Recorder({"choices": [{"message": {"content": GOOD}}]})),
                                    case_ids=["TC-01"], max_rounds=0, log=lambda *_: None)
        self.assertEqual(default["profile"], "iec")

    def test_dialect_kind_and_report_section(self):
        self.assertEqual(llm_eval.dialect_kind("warning: line 9: dialect: END_IF without ';': IEC 61131-3 ends ..."),
                         "END_IF without ';'")
        self.assertEqual(llm_eval.dialect_kind("warning: line 3: dialect: direct address %IX0.0: Logix has no ..."),
                         "direct address %…")
        self.assertEqual(llm_eval.dialect_kind("warning: line 4: dialect: Logix has no IEC TON block; use an ..."),
                         "Logix has no IEC TON block")
        runs = [{"id": "TC-01", "status": "PASS", "seconds": 1, "run": 1, "warnings": [
            "warning: line 4: dialect: Logix has no T# literal; use DINT milliseconds",
            "warning: line 6: dialect: Logix has no T# literal; use DINT milliseconds",
            "warning: line 7: safety: something"]}]
        result = {"model": "m", "repeat": 1, "max_rounds": 0, "profile": "rockwell", "runs": runs}
        self.assertEqual(llm_eval.summarize(result)["dialect_warnings"], 2)
        md = llm_eval.report_md([result])
        self.assertIn("## 方言警告", md)
        self.assertIn("| `m` | 2 | 2.00 | Logix has no T# literal(2) |", md)
        self.assertIn("目標 Profile:`rockwell`", md)
        self.assertNotIn("目標 Profile", llm_eval.report_md([{**result, "profile": "iec"}]))

    def test_cli_eval_profile_validated_before_calls(self):
        err = io.StringIO()
        with mock.patch("sys.stderr", err), mock.patch("sys.stdout", io.StringIO()), \
                mock.patch.object(llm_eval, "main_eval") as me:
            self.assertEqual(main(["eval", "--provider", "mock", "--cases", "TC-01", "--profile", "nope"]), 1)
            me.assert_not_called()
        self.assertIn("unknown profile", err.getvalue())

    def test_dialect_stats_tool_on_stored_outputs(self):
        """既有真實 LLM 輸出(2026-12-06,注入平台規則前、iec prompt)的基準:END_IF 沒有分號占大多數。"""
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
        import dialect_stats
        root = os.path.join(os.path.dirname(__file__), "..", "docs", "eval_20261206")
        paths = [os.path.join(root, f) for f in sorted(os.listdir(root)) if f.startswith("results_")]
        s = dialect_stats.stats(paths, "rockwell")
        self.assertGreater(s["programs"], 50)
        self.assertGreater(s["kinds"]["END_IF without ';'"], 300)
        self.assertGreater(s["kinds"]["Logix has no T# literal"], 100)
        self.assertGreater(s["type_errors"], 0)


class CliUsageTests(unittest.TestCase):
    def test_generate_prints_usage_and_cost(self):
        err = io.StringIO()
        with fake_http(openai_resp(BAD, 1000, 100), openai_resp(GOOD, 2000, 200)), mock.patch("sys.stderr", err), \
                mock.patch("sys.stdout", io.StringIO()):
            rc = main(["generate", "馬達", "--provider", "openai", "--profile", "rockwell", "--price", "3,15"])
        self.assertEqual(rc, 0)
        self.assertIn("info: tokens 輸入 3,000 / 輸出 300(2 次呼叫) · 估算 $0.0135", err.getvalue())

    def test_generate_without_price(self):
        err = io.StringIO()
        with fake_http(openai_resp(GOOD, 10, 2)), mock.patch("sys.stderr", err), mock.patch("sys.stdout", io.StringIO()):
            main(["generate", "馬達", "--provider", "openai"])
        self.assertIn("info: tokens 輸入 10 / 輸出 2(1 次呼叫)", err.getvalue())
        self.assertNotIn("估算", err.getvalue())

    def test_truncated_still_prints_usage(self):
        cut = {"choices": [{"message": {"content": "PROGRAM x"}, "finish_reason": "length"}],
               "usage": {"prompt_tokens": 1500, "completion_tokens": 4096}}
        err = io.StringIO()
        with fake_http(cut), mock.patch("sys.stderr", err), mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(main(["generate", "馬達", "--provider", "openai"]), 1)
        self.assertIn("輸出 4,096", err.getvalue())
        self.assertIn("truncated", err.getvalue())

    def test_bad_price_fails_before_llm_call(self):
        for bad in ("3", "a,b", "-1,2", "3,"):
            err = io.StringIO()
            with self.subTest(bad), fake_http(openai_resp(GOOD, 1, 1)) as t, mock.patch("sys.stderr", err), \
                    mock.patch("sys.stdout", io.StringIO()):
                self.assertEqual(main(["generate", "馬達", "--provider", "openai", f"--price={bad}"]), 1)
                self.assertEqual(t.calls, [])
                self.assertIn("--price", err.getvalue())

    def test_mock_prints_no_usage_line(self):
        err = io.StringIO()
        with mock.patch("sys.stderr", err), mock.patch("sys.stdout", io.StringIO()):
            main(["generate", "馬達", "--provider", "mock"])
        self.assertNotIn("tokens", err.getvalue())


if __name__ == "__main__":
    unittest.main()
