"""F2h QA5:LLM 服務忙碌(HTTP 429 / 5xx)自動重試。用本機假伺服器實際走一次 HTTP(不連外、不需金鑰);等待時間以記錄代替,不真的等。"""
import contextlib
import email.utils
import http.server
import importlib.util
import io
import json
import os
import re
import sys
import threading
import time
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st import cli, llm, web  # noqa: E402
from plc_st.embed import make_embedder  # noqa: E402
from plc_st.llm import LLMError, UsageMeter, get_provider, http_post_json, llm_retries  # noqa: E402
from plc_st.llm_eval import report_md, run_eval  # noqa: E402

KEY = "sk-test-0123456789abcdef"
ST = "PROGRAM Main\nVAR_INPUT start, stop : BOOL; END_VAR\nVAR_OUTPUT motor : BOOL; END_VAR\nmotor := (start OR motor) AND NOT stop;\nEND_PROGRAM"
BAD = ST.replace("motor := (", "motr := (")
SCN = {"steps": [{"set": {"start": True}, "cycles": 1, "expect": {"motor": True}}]}


def reply(name, code=ST):
    text = f"```st\n{code}\n```"
    return {"openai": {"choices": [{"message": {"content": text}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
            "claude": {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "usage": {"input_tokens": 10, "output_tokens": 5}},
            "gemini": {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
                       "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}},
            "ollama": {"message": {"content": text}, "done_reason": "stop", "prompt_eval_count": 10, "eval_count": 5}}[name]


def err(status, message="busy", headers=None, **extra):
    return status, headers or {}, {"error": {"message": message, **extra}}


class Server:
    """依序回覆 script 的 (狀態碼, 標頭, 內容);最後一筆重複使用。hits = 收到的請求數。"""

    def __init__(self, *script):
        self.script, self.hits = [x if isinstance(x, tuple) else (200, {}, x) for x in script], 0
        me = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                code, headers, body = me.script[min(me.hits, len(me.script) - 1)]
                me.hits += 1
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"

    def __enter__(self):
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.srv.shutdown()
        self.srv.server_close()


class Base(unittest.TestCase):
    def setUp(self):
        self.waits = []
        for p in (mock.patch.object(llm, "time", types.SimpleNamespace(sleep=self.waits.append, time=time.time)),
                  mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"})):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("PLC_ST_LLM_RETRIES", None)

    def ask(self, *script, name="openai", **attrs):
        """→ (結果或 LLMError, 收到的請求數, provider)"""
        with Server(*script) as s:
            p = get_provider(name, api_key=KEY, base_url=s.url)
            for k, v in attrs.items():
                setattr(p, k, v)
            try:
                out = p.complete("s", "u")
            except LLMError as e:
                out = e
            return out, s.hits, p


class RetryRules(Base):
    def test_every_provider_recovers(self):
        for name in ("openai", "claude", "gemini", "ollama"):
            for code in (429, 500, 502, 503, 504, 529):
                with self.subTest(name, code=code):
                    out, hits, p = self.ask(err(code), reply(name), name=name)
                    self.assertIn("END_PROGRAM", out)
                    self.assertEqual((hits, [r["status"] for r in p.retry_log]), (2, [code]))

    def test_intervals_grow_and_give_up(self):
        out, hits, p = self.ask(err(503, "overloaded"))
        self.assertEqual(hits, 4)                                   # 1 次 + 重試 3 次
        self.assertEqual([int(w) for w in self.waits], [2, 4, 8])   # 加上最多 0.5 秒的隨機差
        self.assertEqual([r["wait_s"] for r in p.retry_log], self.waits)
        self.assertRegex(str(out), r"HTTP 503 .*overloaded.*已自動重試 3 次仍然失敗")
        self.assertEqual(out.status, 503)

    def test_server_tells_how_long_to_wait(self):
        date = email.utils.formatdate(time.time() + 20, usegmt=True)
        gem = {"details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"}]}
        for resp, lo, hi in ((err(429, headers={"Retry-After": "7"}), 7, 7.6), (err(429, headers={"retry-after-ms": "5500"}), 5.5, 6.1),
                             (err(503, headers={"Retry-After": date}), 17, 20.6), (err(429, **gem), 37, 37.6),
                             (err(429, headers={"Retry-After": "0.2"}), 2, 2.6), (err(429, headers={"Retry-After": "soon"}), 2, 2.6)):
            with self.subTest(resp):
                self.waits.clear()
                _, hits, _ = self.ask(resp, reply("openai"))
                self.assertEqual(hits, 2)
                self.assertTrue(lo <= self.waits[0] <= hi, self.waits)

    def test_long_wait_is_reported_not_slept(self):
        out, hits, _ = self.ask(err(429, "slow down", {"Retry-After": "432"}))
        self.assertEqual((hits, self.waits), (1, []))
        self.assertRegex(str(out), "服務要求等 432 秒後再送")
        out, hits, _ = self.ask(err(503), err(429, "slow down", {"Retry-After": "90"}))
        self.assertEqual((hits, len(self.waits)), (2, 1))
        self.assertRegex(str(out), "已自動重試 1 次;服務要求等 90 秒")

    def test_hopeless_errors_are_not_resent(self):
        """重送也不會成功的:立刻回報,不讓使用者白等。"""
        day = {"details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}, {"retryDelay": "20s"}]}
        for resp in (err(429, "You exceeded your current quota, please check your plan and billing details.", code="insufficient_quota"),
                     err(429, "Your prepayment credits are depleted. Please top up."), err(429, "You exceeded your current quota", **day),
                     err(429, "Quota exceeded for metric: free_tier_requests, limit: 0, model: x"),
                     err(429, "Rate limit reached on requests per day (RPD): Limit 200, Used 200", {"Retry-After": "20"}),
                     err(429, "Request too large for gpt-x on tokens per min (TPM): Limit 30000, Requested 45000"),
                     err(500, "model requires more system memory (9.9 GiB) than is available (3.1 GiB)"),
                     err(503, "no", {"x-should-retry": "false"}),
                     err(400, "Your credit balance is too low"), err(401), err(402), err(403), err(404), err(501)):
            with self.subTest(resp):
                out, hits, p = self.ask(resp)
                self.assertIsInstance(out, LLMError)
                self.assertEqual((hits, self.waits, p.retry_log), (1, [], []))
                self.assertNotIn("自動重試", str(out))

    def test_per_minute_quota_is_temporary(self):
        """Gemini 免費方案每分鐘上限:訊息和額度用完很像(也叫你檢查帳單),但等一下就好。"""
        out, hits, _ = self.ask(err(429, "You exceeded your current quota, please check your plan and billing details. Quota exceeded for metric: x, limit: 10",
                                    details=[{"violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]}, {"retryDelay": "12s"}]),
                                reply("gemini"), name="gemini")
        self.assertIn("END_PROGRAM", out)
        self.assertEqual(hits, 2)

    def test_timeout_and_network_errors_are_not_resent(self):
        """逾時的請求可能已經處理並計費:不重送。"""
        hits = []

        class Slow(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                hits.append(1)
                time.sleep(0.6)

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with mock.patch.dict(os.environ, {"PLC_ST_LLM_TIMEOUT": "0.2"}), self.assertRaisesRegex(LLMError, "沒有回應完"):
                get_provider("ollama", base_url=f"http://127.0.0.1:{srv.server_port}").complete("s", "u")
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual((len(hits), self.waits), (1, []))
        with self.assertRaises(LLMError):                           # 沒有人在聽的連接埠(剛關掉的伺服器)
            get_provider("ollama", base_url=f"http://127.0.0.1:{srv.server_port}").complete("s", "u")
        self.assertEqual(self.waits, [])

    def test_setting(self):
        for v, n in (("0", 0), ("5", 5), ("", 3), ("abc", 3), ("-1", 3), ("99", 3)):
            with self.subTest(v), mock.patch.dict(os.environ, {"PLC_ST_LLM_RETRIES": v}):
                self.assertEqual(llm_retries(), n)
        with mock.patch.dict(os.environ, {"PLC_ST_LLM_RETRIES": "0"}):
            out, hits, _ = self.ask(err(503, "busy"))
        self.assertEqual((hits, str(out)), (1, "LLM request failed: HTTP 503 Service Unavailable — busy"))
        _, hits, p = self.ask(err(503), max_retries=8)
        self.assertEqual((hits, max(self.waits) < 61), (9, True))   # 間隔不會一直加倍下去

    def test_key_is_not_leaked(self):
        seen = []
        out, _, _ = self.ask(err(503, f"bad token {KEY}"), on_retry=seen.append)
        self.assertNotIn(KEY, str(out) + json.dumps(seen))

    def test_only_successful_calls_are_counted(self):
        with Server(err(429), err(503), reply("claude")) as s:
            p = get_provider("claude", api_key=KEY, base_url=s.url)
            m = UsageMeter(p)
            p.complete("s", "u")
        self.assertEqual(m.totals(), {"calls": 1, "input_tokens": 10, "output_tokens": 5, "reported": 1})

    def test_direct_call_does_not_retry(self):
        with Server(err(503)) as s, self.assertRaises(LLMError) as cm:
            http_post_json(s.url, {}, {})
        self.assertEqual((s.hits, cm.exception.temporary), (1, True))

    def test_embeddings_recover(self):
        with Server(err(429), {"data": [{"index": 0, "embedding": [1.0, 0.0]}]}) as s:
            self.assertEqual(make_embedder("openai", api_key=KEY, base_url=s.url).embed(["a"]), [[1.0, 0.0]])
        self.assertEqual(s.hits, 2)


class Where(Base):
    """畫面、指令列、評測都看得到重試。"""

    def body(self, s, **kw):
        return {"provider": "openai", "api_key": KEY, "base_url": s.url, "requirement": "自保持", "max_rounds": 2, **kw}

    def stream(self, s, stop_at=None, **kw):
        evs = []

        def write(b):
            ev = json.loads(b)
            if stop_at and stop_at(ev):
                raise BrokenPipeError
            evs.append(ev)
        web.generate_stream(self.body(s, **kw), web.State(), write)
        return evs

    def test_stream_events_and_rounds(self):
        with Server(err(429), reply("openai", BAD), err(503), err(503), reply("openai")) as s:
            evs = self.stream(s, scenario=SCN)
        self.assertEqual([e["type"] for e in evs], ["start", "retry", "retry", "round", "retry", "retry", "retry", "retry", "round", "done"])
        r = [e for e in evs if e["type"] == "retry"]
        self.assertEqual([(e["round"], e["attempt"], e["max"], e["status"], e["wait_s"] > 0) for e in r],
                         [(0, 1, 3, 429, True), (0, 1, 3, 429, False), (1, 1, 3, 503, True), (1, 1, 3, 503, False), (1, 2, 3, 503, True), (1, 2, 3, 503, False)])
        self.assertEqual([[x["status"] for x in e["retries"]] for e in evs if e["type"] == "round"], [[429], [503, 503]])
        self.assertEqual([len(t["retries"]) for t in evs[-1]["timeline"]], [1, 2])
        self.assertEqual(evs[-1]["usage"]["calls"], 2)

    def test_stop_while_waiting_sends_nothing_more(self):
        """按「停止」:等待開始時或等完後發現用戶端已離開,都不再呼叫 LLM。"""
        for phase in (lambda e: e["type"] == "retry" and e["wait_s"], lambda e: e["type"] == "retry" and not e["wait_s"]):
            with Server(err(503), reply("openai")) as s:
                evs = self.stream(s, stop_at=phase)
            self.assertEqual(s.hits, 1)
            self.assertNotIn("done", [e["type"] for e in evs])

    def test_failure_after_retries(self):
        with Server(err(429, "rate limited")) as s:
            evs = self.stream(s)
        self.assertEqual(evs[-1]["type"], "error")
        self.assertRegex(evs[-1]["error"], "HTTP 429 .*rate limited.*已自動重試 3 次仍然失敗")

    def test_no_retry_is_empty(self):
        out = web._generate({"provider": "mock", "requirement": "自保持"}, web.State())
        self.assertEqual([t["retries"] for t in out["timeline"]], [[]] * len(out["timeline"]))

    def test_workspace_and_spec_draft(self):
        with Server(err(503), reply("openai", ST)) as s:
            st, out = web.handle("POST", "/api/workspace/generate", {**self.body(s), "pous": [{"kind": "program", "name": "Main", "requirement": "自保持"}]}, web.State())
        self.assertEqual((st, out["ok"], [r["status"] for r in out["retries"]]), (200, True, [503]))
        from plc_st.spec_draft import mock_draft_reply
        draft = {"choices": [{"message": {"content": json.dumps(mock_draft_reply(), ensure_ascii=False)}, "finish_reason": "stop"}]}
        with Server(err(429), draft) as s:
            st, out = web.handle("POST", "/api/spec/draft", self.body(s), web.State())
        self.assertEqual((st, [r["status"] for r in out["retries"]]), (200, [429]))

    def test_cli_says_what_it_is_waiting_for(self):
        out, er = io.StringIO(), io.StringIO()
        with Server(err(429), reply("ollama")) as s, contextlib.redirect_stdout(out), contextlib.redirect_stderr(er):
            rc = cli.main(["generate", "自保持", "--provider", "ollama", "--base-url", s.url])
        self.assertEqual(rc, 0, er.getvalue())
        line = next(x for x in er.getvalue().splitlines() if "自動重試" in x)
        self.assertTrue(line.startswith("info: HTTP 429") and "請求太頻繁" in line and "1/3" in line, line)
        self.assertEqual(er.getvalue().count("自動重試"), 1)
        self.assertTrue(out.getvalue().startswith("PROGRAM"))

    def test_eval_counts_retries(self):
        log = []
        with Server(err(529), err(529), reply("claude")) as s:
            res = run_eval(get_provider("claude", api_key=KEY, base_url=s.url), case_ids=["TC-01"], max_rounds=0, log=log.append)
        self.assertEqual([r["retries"] for r in res["runs"]], [2])
        self.assertEqual(sum("自動重試" in x for x in log), 2)
        self.assertIn("自動重試:`claude-sonnet-5-5` 2 次", report_md([res]))
        for r in res["runs"]:
            r["retries"] = 0
        self.assertNotIn("自動重試", report_md([res]))

    def test_spec_eval_uses_the_same_code(self):
        sp = importlib.util.spec_from_file_location("spec_eval", os.path.join(ROOT, "tools", "spec_eval.py"))
        tool = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(tool)
        self.assertFalse(hasattr(tool, "Retry"))
        a = types.SimpleNamespace(provider="ollama", model=None, max_tokens=None, max_rounds=0)
        for script, retries, ok in (((*[err(503)] * 5, reply("ollama")), 5, True), ((err(503),), 5, False)):
            with Server(*script) as s, mock.patch.object(tool, "get_provider", lambda *_, **k: get_provider("ollama", base_url=s.url)):
                row = tool.run_one(tool.cases()[0], "A", a, 1)
            self.assertEqual((row["retries"], "error" not in row), (retries, ok), row)


class Docs(unittest.TestCase):
    def test_manual_names_the_setting(self):
        for f in ("user_manual.md", "user_manual_en.md"):
            with self.subTest(f), open(os.path.join(ROOT, "docs", f), encoding="utf-8") as fh:
                t = fh.read()
                self.assertTrue("PLC_ST_LLM_RETRIES" in t and re.search(r"\b429\b", t))


if __name__ == "__main__":
    unittest.main()
