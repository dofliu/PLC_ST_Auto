"""D2b:使用者實測 P0 修正。
U1 LLM 回應被截斷 —— Claude max_tokens 原本寫死 4096;各家截斷訊號轉成明確的 LLMTruncated,
   --max-tokens / UI / eval 可調;extract_st 對「有 PROGRAM 沒有 END_PROGRAM」提示可能截斷。
U2 點位表有錯誤時不產生 —— validate_tags 把關(CLI gen、/api/generate),多欄錯誤指出是哪一欄並示範加引號。
U5 測試環境隔離 —— 已設金鑰、已裝 pypdf 的環境也要通過;read_pdf 在 pypdf 回傳空字串時改用 stdlib。"""
import contextlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
import zlib
from unittest import mock

from plc_st import llm, llm_eval, web
from plc_st.cli import main
from plc_st.docreader import read_pdf
from plc_st.lexer import STError
from plc_st.llm import (DEFAULT_MAX_TOKENS, Claude, Gemini, LLMError, LLMTruncated, Ollama, OpenAI, extract_st,
                        generate_checked, get_provider)
from plc_st.tags import parse_tags, preview_tags, validate_tags

sys.path.insert(0, os.path.dirname(__file__))
from _env import KEY_VARS, no_api_keys  # noqa: E402

GOOD = "PROGRAM Main\nVAR_INPUT\n  start : BOOL;\nEND_VAR\nVAR_OUTPUT\n  motor : BOOL;\nEND_VAR\nmotor := start;\nEND_PROGRAM"
CUT = "```st\nPROGRAM Main\nVAR_INPUT\n  start : BOOL;\nEND_VAR\nVAR_OUTPUT\n  motor : BOOL;\nEND_VAR\nmotor := st"


def recorder(resp):
    """假 transport:記錄每次送出的 payload,回傳固定回應(可為函式)。"""
    calls = []

    def t(url, headers, payload):
        calls.append({"url": url, "payload": payload})
        return resp(len(calls)) if callable(resp) else resp
    t.calls = calls
    return t


# 各家「正常結束」與「截斷」的回應格式(依各家 API 文件)
OK_RESP = {
    "claude": {"content": [{"type": "text", "text": f"```st\n{GOOD}\n```"}], "stop_reason": "end_turn"},
    "openai": {"choices": [{"message": {"content": f"```st\n{GOOD}\n```"}, "finish_reason": "stop"}]},
    "gemini": {"candidates": [{"content": {"parts": [{"text": f"```st\n{GOOD}\n```"}]}, "finishReason": "STOP"}]},
    "ollama": {"message": {"content": f"```st\n{GOOD}\n```"}, "done": True, "done_reason": "stop"},
}
CUT_RESP = {
    "claude": {"content": [{"type": "text", "text": CUT}], "stop_reason": "max_tokens",
               "usage": {"input_tokens": 900, "output_tokens": 4096}},
    "openai": {"choices": [{"message": {"content": CUT}, "finish_reason": "length"}]},
    "gemini": {"candidates": [{"content": {"parts": [{"text": CUT}]}, "finishReason": "MAX_TOKENS"}]},
    "ollama": {"message": {"content": CUT}, "done": True, "done_reason": "length"},
}
CLS = {"claude": Claude, "openai": OpenAI, "gemini": Gemini, "ollama": Ollama}


class MaxTokensPayload(unittest.TestCase):
    """U1:輸出上限確實送到各家 API 的正確欄位。"""

    def sent(self, name, **kw):
        t = recorder(OK_RESP[name])
        CLS[name](api_key="k", transport=t, **kw).complete("s", "u")
        return t.calls[0]["payload"]

    def test_claude_default_is_32000_not_4096(self):  # U1:原本 4096;ISS-20261218-03:8192 → 16384;U8(2026-12-27):→ 32000(思考 tokens 也算在內)
        self.assertEqual(DEFAULT_MAX_TOKENS, 32000)
        self.assertEqual(self.sent("claude")["max_tokens"], 32000)
        self.assertEqual(self.sent("claude", max_tokens=16000)["max_tokens"], 16000)

    def test_openai_official_uses_max_completion_tokens(self):
        self.assertNotIn("max_completion_tokens", self.sent("openai"))  # 不指定 → 服務端預設(推理模型不被 8192 截斷)
        self.assertNotIn("max_tokens", self.sent("openai"))
        self.assertEqual(self.sent("openai", max_tokens=12000)["max_completion_tokens"], 12000)

    def test_openai_compatible_base_url_uses_max_tokens(self):
        p = self.sent("openai", max_tokens=3000, base_url="http://127.0.0.1:1234/v1")
        self.assertEqual(p["max_tokens"], 3000)
        self.assertNotIn("max_completion_tokens", p)

    def test_gemini_and_ollama(self):
        self.assertNotIn("generationConfig", self.sent("gemini"))
        self.assertEqual(self.sent("gemini", max_tokens=9000)["generationConfig"], {"maxOutputTokens": 9000})
        self.assertNotIn("options", self.sent("ollama"))
        self.assertEqual(self.sent("ollama", max_tokens=5000)["options"], {"num_predict": 5000})

    def test_invalid_values_rejected(self):
        for bad in ("abc", 0, -5, "1.5"):
            with self.assertRaises(STError, msg=bad):
                Claude(api_key="k", transport=recorder({}), max_tokens=bad)
        self.assertEqual(Claude(api_key="k", transport=recorder({}), max_tokens="2048").max_tokens, 2048)  # UI 送字串
        self.assertIsNone(Claude(api_key="k", transport=recorder({}), max_tokens="").max_tokens)

    def test_get_provider_and_mock_accept_max_tokens(self):
        self.assertEqual(get_provider("mock", max_tokens=777).effective_max_tokens, 777)
        self.assertEqual(get_provider("claude", api_key="k").effective_max_tokens, 32000)
        self.assertIsNone(get_provider("openai", api_key="k").effective_max_tokens)


class TruncationDetected(unittest.TestCase):
    """U1:每家的截斷訊號都轉成 LLMTruncated,訊息說明原因與調整方式(原本只報 no ST code found)。"""

    def test_each_provider(self):
        reasons = {"claude": "stop_reason=max_tokens", "openai": "finish_reason=length",
                   "gemini": "finishReason=MAX_TOKENS", "ollama": "done_reason=length"}
        for name, cls in CLS.items():
            with self.subTest(name):
                p = cls(api_key="k", transport=recorder(CUT_RESP[name]))
                with self.assertRaises(LLMTruncated) as cm:
                    p.complete("s", "u")
                msg = str(cm.exception)
                self.assertIsInstance(cm.exception, LLMError)  # eval 記為 ERROR、web 回 400
                self.assertIn(reasons[name], msg)
                self.assertIn("被截斷", msg)
                self.assertIn("--max-tokens", msg)
                self.assertIn("最大輸出 tokens", msg)
                self.assertNotIn("no ST code found", msg)

    def test_message_shows_limit(self):
        with self.assertRaises(LLMTruncated) as cm:
            Claude(api_key="k", transport=recorder(CUT_RESP["claude"])).complete("s", "u")
        self.assertIn("max_tokens=32000", str(cm.exception))
        with self.assertRaises(LLMTruncated) as cm:
            OpenAI(api_key="k", transport=recorder(CUT_RESP["openai"])).complete("s", "u")
        self.assertIn("max_tokens=service default", str(cm.exception))

    def test_normal_responses_unchanged(self):
        for name, cls in CLS.items():
            with self.subTest(name):
                self.assertIn("END_PROGRAM", cls(api_key="k", transport=recorder(OK_RESP[name])).complete("s", "u"))

    def test_gemini_truncated_without_parts(self):
        # 推理 token 用完上限時 Gemini 可能只回 finishReason、沒有 content.parts:仍應報截斷而不是「回應格式不符」
        p = Gemini(api_key="k", transport=recorder({"candidates": [{"finishReason": "MAX_TOKENS", "index": 0}]}))
        with self.assertRaises(LLMTruncated):
            p.complete("s", "u")

    def test_openai_truncated_with_null_content(self):
        # gpt-5 等推理模型把上限全用在推理時 content 為 null
        p = OpenAI(api_key="k", transport=recorder({"choices": [{"message": {"content": None}, "finish_reason": "length"}]}))
        with self.assertRaises(LLMTruncated):
            p.complete("s", "u")

    def test_truncated_repair_round_is_reported(self):
        # 初稿有錯 → 修正輪回應被截斷:要明確報截斷,不可把半截程式當成最後結果
        bad = {"content": [{"type": "text", "text": f"```st\n{GOOD.replace('END_PROGRAM', 'ghost := TRUE;' + chr(10) + 'END_PROGRAM')}\n```"}],
               "stop_reason": "end_turn"}
        t = recorder(lambda n: bad if n == 1 else CUT_RESP["claude"])
        with self.assertRaises(LLMTruncated):
            generate_checked(Claude(api_key="k", transport=t), "start 啟動 motor", max_rounds=2)
        self.assertEqual(len(t.calls), 2)


class ExtractHint(unittest.TestCase):
    """U1 備援:服務端沒回報截斷原因時,extract_st 對「有 PROGRAM、沒有 END_PROGRAM」提示可能截斷。"""

    def test_unclosed_program_hints_truncation(self):
        for text in (CUT, CUT.replace("```st\n", ""), "以下是程式:\n\n" + CUT):
            with self.subTest(text[:20]):
                with self.assertRaises(STError) as cm:
                    extract_st(text)
                self.assertIn("END_PROGRAM", str(cm.exception))
                self.assertIn("被截斷", str(cm.exception))

    def test_no_program_keeps_original_message(self):
        with self.assertRaises(STError) as cm:
            extract_st("Sorry, I cannot help with that. The PROGRAM requires more details.")
        self.assertEqual(str(cm.exception), "no ST code found in LLM response")

    def test_complete_code_still_extracted(self):
        self.assertTrue(extract_st(f"```st\n{GOOD}\n```").startswith("PROGRAM Main"))
        self.assertTrue(extract_st(GOOD).rstrip().endswith("END_PROGRAM"))


@contextlib.contextmanager
def fake_http(resp):
    """取代 llm.http_post_json(provider 未注入 transport 時使用的預設),並提供假金鑰。"""
    t = recorder(resp)
    with mock.patch.object(llm, "http_post_json", t), mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-fake"}):
        yield t


class MaxTokensPlumbing(unittest.TestCase):
    """U1:CLI gen/eval、/api/generate 與串流都能設定上限並顯示截斷訊息。"""

    def test_cli_gen_max_tokens_and_truncation_message(self):
        err = io.StringIO()
        with fake_http(CUT_RESP["claude"]) as t, mock.patch("sys.stderr", err), mock.patch("sys.stdout", io.StringIO()):
            rc = main(["generate", "馬達啟停", "--provider", "claude", "--max-tokens", "12000"])
        self.assertEqual(rc, 1)
        self.assertEqual(t.calls[0]["payload"]["max_tokens"], 12000)
        self.assertIn("被截斷", err.getvalue())
        self.assertIn("max_tokens=12000", err.getvalue())

    def test_cli_gen_default_and_success(self):
        out = io.StringIO()
        with fake_http(OK_RESP["claude"]) as t, mock.patch("sys.stdout", out), mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(main(["generate", "馬達啟停", "--provider", "claude"]), 0)
        self.assertEqual(t.calls[0]["payload"]["max_tokens"], 32000)
        self.assertIn("END_PROGRAM", out.getvalue())

    def test_api_generate_passes_max_tokens(self):
        with fake_http(OK_RESP["claude"]) as t:
            st, out = web.handle("POST", "/api/generate", {"provider": "claude", "requirement": "start 啟動 motor",
                                                          "max_tokens": "16000", "max_rounds": 0}, web.State())
        self.assertEqual(st, 200, out)
        self.assertEqual(t.calls[0]["payload"]["max_tokens"], 16000)

    def test_api_generate_truncated_is_clear_400(self):
        with fake_http(CUT_RESP["claude"]):
            st, out = web.handle("POST", "/api/generate", {"provider": "claude", "requirement": "x"}, web.State())
        self.assertEqual(st, 400)
        self.assertIn("LLMTruncated", out["error"])
        self.assertIn("被截斷", out["error"])

    def test_stream_error_event(self):
        lines = []
        with fake_http(CUT_RESP["claude"]):
            web.generate_stream({"provider": "claude", "requirement": "x", "max_tokens": 4096}, web.State(), lines.append)
        evs = [json.loads(x) for x in b"".join(lines).decode().splitlines()]
        self.assertEqual(evs[0]["type"], "start")
        self.assertEqual(evs[-1]["type"], "error")
        self.assertIn("max_tokens=4096", evs[-1]["error"])
        self.assertIn("請調高上限", evs[-1]["error"])

    def test_eval_max_tokens_in_results_and_report(self):
        out = tempfile.mkdtemp()
        results, path = main_eval_quiet("mock", None, case_ids=["TC-01"], out=out, max_tokens=12345)
        self.assertEqual(results[0]["max_tokens"], 12345)
        with open(path, encoding="utf-8") as f:
            self.assertIn("輸出上限:12345 tokens", f.read())

    def test_cli_eval_flag_reaches_provider(self):
        seen = {}
        real = llm.get_provider

        def spy(name, **kw):
            seen.update(kw)
            return real(name, **kw)
        with mock.patch.object(llm, "get_provider", spy), mock.patch("sys.stdout", io.StringIO()), \
                mock.patch("sys.stderr", io.StringIO()):
            main(["eval", "--provider", "mock", "--cases", "TC-01", "--max-tokens", "2222", "--out", tempfile.mkdtemp()])
        self.assertEqual(seen.get("max_tokens"), 2222)

    def test_eval_records_truncation_as_error_with_message(self):
        class Cut:
            name, model, transport = "claude", "cut", None

            def complete(self, system, user):
                raise Claude(api_key="k", transport=recorder({})).truncated("stop_reason=max_tokens")
        res = llm_eval.run_case(llm_eval.select_cases("tc", ["TC-01"])[0], Cut(), 0)
        self.assertEqual(res["status"], "ERROR")
        self.assertIn("被截斷", res["error"])


def main_eval_quiet(*a, **kw):
    return llm_eval.main_eval(*a, log=lambda s: None, **kw)


BAD_COMMENT = "name,type,direction,init,comment\nweight,INT,IN,0,重量(公克,450~550g)\nok,BOOL,OUT,,良品\n"


class TagTableGuard(unittest.TestCase):
    """U2:點位表錯誤訊息指出是哪一欄多了逗號,並在產生前攔下。"""

    def test_parse_message_names_column_and_shows_fix(self):
        with self.assertRaisesRegex(STError, "too many columns") as cm:
            parse_tags(BAD_COMMENT)
        msg = str(cm.exception)
        self.assertIn("line 2", msg)
        self.assertIn("field 'comment'", msg)
        self.assertIn('weight,INT,IN,0,"重量(公克,450~550g)"', msg)

    def test_suggested_line_actually_parses(self):
        fixed = parse_tags('name,type,direction,init,comment\nweight,INT,IN,0,"重量(公克,450~550g)"\n')
        self.assertEqual(fixed[0]["comment"], "重量(公克,450~550g)")

    def test_preview_message_in_chinese(self):
        err = preview_tags(BAD_COMMENT)["rows"][0]["error"]
        self.assertIn("「comment」欄", err)
        self.assertIn("請用雙引號包住該欄", err)
        self.assertIn('"重量(公克,450~550g)"', err)

    def test_guesses_other_columns(self):
        # 陣列初值的逗號 → init 欄;全形括號註解 → comment;有 address 欄時示範列保留位址
        cases = [("name,type,direction,init,comment\narr,ARRAY[1..3] OF INT,VAR,[1,2,3],陣列\n", "init", '"[1,2,3]"'),
                 ("name,type,direction,init,comment\nw,INT,IN,0,重量（公克,450~550g）\n", "comment", '"重量（公克,450~550g）"'),
                 ("name,type,direction,init,comment,address\nw,INT,IN,0,秤重(g,kg),%IW0\n", "comment", '"秤重(g,kg)",%IW0')]
        for text, col, frag in cases:
            with self.subTest(col=col, frag=frag):
                with self.assertRaises(STError) as cm:
                    parse_tags(text)
                self.assertIn(f"field '{col}'", str(cm.exception))
                self.assertIn(frag, str(cm.exception))

    def test_validate_lists_every_error(self):
        text = BAD_COMMENT + "ok,BOOL,OUT,,重複\n2bad,BOOL,IN,,非法名稱\n"
        with self.assertRaises(STError) as cm:
            validate_tags(text)
        msg = str(cm.exception)
        self.assertIn("3 error(s)", msg)
        self.assertIn("line 2:", msg)
        self.assertIn("line 4: 與第 3 行名稱重複", msg)
        self.assertIn("line 5:", msg)
        validate_tags("name,type,direction\nstart,BOOL,IN\nmotor,BOOL,OUT\n")  # 正確的表不丟例外

    def test_api_generate_blocks_before_calling_llm(self):
        calls = []

        class Spy:
            name, model = "mock", "spy"

            def complete(self, system, user):
                calls.append(user)
                return f"```st\n{GOOD}\n```"
        with mock.patch.object(web, "get_provider", lambda *a, **k: Spy()):
            st, out = web.handle("POST", "/api/generate", {"provider": "mock", "requirement": "x",
                                                          "tags_csv": BAD_COMMENT}, web.State())
            self.assertEqual(st, 400)
            self.assertIn("點位表有錯誤", out["error"])
            self.assertIn("「comment」欄", out["error"])
            self.assertEqual(calls, [])  # LLM 一次都沒被呼叫
            st, out = web.handle("POST", "/api/generate", {"provider": "mock", "requirement": "x", "max_rounds": 0,
                                                          "tags_csv": BAD_COMMENT.replace("重量(公克,450~550g)", '"重量(公克,450~550g)"')},
                                 web.State())
            self.assertEqual(st, 200, out)
            self.assertEqual(len(calls), 1)

    def test_cli_gen_blocks_bad_tags(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "tags.csv")
            with open(p, "w", encoding="utf-8") as f:
                f.write(BAD_COMMENT)
            err = io.StringIO()
            with mock.patch.object(llm, "http_post_json", recorder(OK_RESP["claude"])) as t, \
                    mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-fake"}), mock.patch("sys.stderr", err):
                self.assertEqual(main(["generate", "x", "--provider", "claude", "--tags", p]), 1)
            self.assertEqual(t.calls, [])
            self.assertIn("點位表有錯誤", err.getvalue())

    def test_cli_gen_tags_with_bom(self):
        # Excel 另存的 CSV 帶 BOM:第一欄名稱不可變成 '﻿name'
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "tags.csv")
            with open(p, "w", encoding="utf-8-sig") as f:
                f.write("name,type,direction\nstart,BOOL,IN\nmotor,BOOL,OUT\n")
            with mock.patch("sys.stdout", io.StringIO()) as out, mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(main(["generate", "x", "--provider", "mock", "--tags", p, "--max-rounds", "1"]), 0)  # mock 初稿故意有錯,第 1 輪修正
            self.assertIn("start : BOOL", out.getvalue())


def make_pdf(path, text):
    content = f"BT /F1 12 Tf ({text}) Tj ET".encode()
    with open(path, "wb") as f:
        f.write(b"%PDF-1.4\n1 0 obj\n<< /Filter /FlateDecode >>\nstream\n" + zlib.compress(content) + b"\nendstream\nendobj\n%%EOF")


def fake_pypdf(texts=None, error=None):
    """假 pypdf 模組:PdfReader(path).pages 每頁 extract_text() 回傳 texts 中的字串,或建構時丟 error。"""
    mod = types.ModuleType("pypdf")

    class Page:
        def __init__(self, t):
            self.t = t

        def extract_text(self):
            return self.t

    class PdfReader:
        def __init__(self, path):
            if error:
                raise error
            self.pages = [Page(t) for t in texts]
    mod.PdfReader = PdfReader
    return mod


class PdfFallback(unittest.TestCase):
    """U5:read_pdf 在 pypdf 回傳空字串時也改用 stdlib(原本只有 pypdf 丟例外才回退)。"""

    def read_with(self, mod):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.pdf")
            make_pdf(p, "TON on-delay timer")
            with mock.patch.dict(sys.modules, {"pypdf": mod}):
                return read_pdf(p)

    def test_empty_text_falls_back(self):
        self.assertIn("TON on-delay timer", self.read_with(fake_pypdf(["", None, "  \n"])))
        self.assertIn("TON on-delay timer", self.read_with(fake_pypdf([])))  # 0 頁

    def test_exception_falls_back(self):
        self.assertIn("TON on-delay timer", self.read_with(fake_pypdf(error=ValueError("startxref not found"))))

    def test_not_installed_falls_back(self):
        self.assertIn("TON on-delay timer", self.read_with(None))  # sys.modules[x]=None → ImportError

    def test_pypdf_text_preferred(self):
        self.assertEqual(self.read_with(fake_pypdf(["第一頁", "第二頁"])), "第一頁\n\n第二頁")


class UserEnvironmentSimulation(unittest.TestCase):
    """U5:模擬使用者 Windows 環境(已設所有金鑰、已裝會回傳空字串的 pypdf),重跑原本會受影響的測試。"""

    TESTS = ["test_embed.TestEmbed.test_errors", "test_llm.TestLLM.test_factory_and_missing_key",
             "test_docreader.TestDocReader.test_pdf_fallback", "test_docreader.TestDocReader.test_rag_indexes_docs",
             "test_c4.ReportAndCli.test_cli_suite_and_case_validation",
             "test_llm_eval.UsageAndReport.test_cli_validates_arguments"]

    def test_key_and_pdf_sensitive_tests_pass(self):
        env = {k: "sk-user-real-looking-key" for k in KEY_VARS}
        suite = unittest.defaultTestLoader.loadTestsFromNames(self.TESTS)
        with mock.patch.dict(os.environ, env), mock.patch.dict(sys.modules, {"pypdf": fake_pypdf([""])}):
            res = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
            self.assertEqual(res.testsRun, len(self.TESTS))
            self.assertEqual(res.failures + res.errors, [], [str(x[1])[-300:] for x in res.failures + res.errors])
            for k in KEY_VARS:  # 測試結束後使用者的環境變數原樣保留
                self.assertEqual(os.environ.get(k), "sk-user-real-looking-key")

    def test_no_api_keys_restores(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "x"}):
            with no_api_keys():
                self.assertNotIn("OPENAI_API_KEY", os.environ)
            self.assertEqual(os.environ["OPENAI_API_KEY"], "x")


if __name__ == "__main__":
    unittest.main()
