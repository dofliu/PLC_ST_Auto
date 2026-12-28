"""F2 完整功能測試(探索性)發現的缺陷 → 回歸測試。

每一類都先在修正前重現過;說明見 docs/test_report_v1.0.md「發現並修正的缺陷」。
"""
import base64
import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from plc_st import web  # noqa: E402
from plc_st.cli import main  # noqa: E402
from plc_st.interpreter import VirtualPLC  # noqa: E402
from plc_st.lexer import STError  # noqa: E402
from plc_st.llm import Provider, clean_base_url, clean_key, extract_st, generate_checked  # noqa: E402
from plc_st.rag import VectorStore  # noqa: E402
from plc_st.spec import load_spec, spec_check  # noqa: E402
from plc_st.textio import decode_text, read_text  # noqa: E402
from plc_st.web import State, handle, make_server, refuse_reason  # noqa: E402


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def prog(decl, body, head=""):
    return f"{head}PROGRAM P\nVAR {decl} END_VAR\n\n{body}\nEND_PROGRAM\n"      # 敘述從第 4 行開始


def post(path, state=None, **p):
    return handle("POST", path, p, state or State())


def cli(*argv):
    """在行程內執行 CLI:(exit code, stdout, stderr);未處理的例外會直接讓測試失敗。"""
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        try:
            rc = main(list(argv))
        except SystemExit as x:
            rc = x.code
    return rc, o.getvalue(), e.getvalue()


class RuntimeErrors(unittest.TestCase):
    """執行期錯誤一律附行號(原本只有指派與 FB 呼叫有,IF / CASE / 迴圈條件出錯時編輯器標不到行)。"""

    def err(self, code):
        with self.assertRaises(STError) as c:
            VirtualPLC(code).scan(1)
        return str(c.exception)

    def test_conditions_carry_the_line(self):
        a = "a : ARRAY[1..3] OF INT; i : INT := 5; n, d : INT; b : BOOL;"
        for body, line, text in (
                ("IF a[i] > 0 THEN\n  b := TRUE;\nEND_IF;", 4, "array index 5 out of range"),
                ("IF n > 0 THEN\n  b := TRUE;\nELSIF n / d > 0 THEN\n  b := FALSE;\nEND_IF;", 6, "division by zero"),
                ("CASE n / d OF\n  1: n := 2;\nEND_CASE;", 4, "division by zero"),
                ("FOR n := 1 TO a[i] DO\n  d := 1;\nEND_FOR;", 4, "array index 5 out of range"),
                ("WHILE TRUE DO\n  n := 0;\nEND_WHILE;", 4, "WHILE exceeded iteration limit"),
                ("n := 0;\nREPEAT\n  n := 1;\nUNTIL FALSE END_REPEAT;", 5, "REPEAT exceeded iteration limit"),
                ("REPEAT\n  n := 1;\nUNTIL n / d > 1 END_REPEAT;", 6, "division by zero")):
            with self.subTest(body):
                self.assertTrue(self.err(prog(a, body)).startswith(f"line {line}: {text}"), self.err(prog(a, body)))

    def test_innermost_line_wins(self):
        self.assertIn("line 5: division by zero", self.err(prog("n, d : INT; b : BOOL := TRUE;", "IF b THEN\n  n := n / d;\nEND_IF;")))
        fb = "FUNCTION_BLOCK F\nVAR a, b : INT; END_VAR\nIF a / b > 1 THEN\n  a := 1;\nEND_IF;\nEND_FUNCTION_BLOCK\n"
        self.assertEqual(self.err(fb + "PROGRAM P\nVAR f : F; END_VAR\nf();\nEND_PROGRAM"), "line 3: division by zero")

    def test_power_operator(self):
        for expr, text in (("x ** 0.5", "a negative base needs an integer exponent"), ("EXPT(x, 0.5)", "a negative base needs an integer exponent"),
                           ("10.0 ** 400.0", "is out of range"), ("0.0 ** (-1.0)", "zero cannot be raised to a negative power")):
            with self.subTest(expr):
                m = self.err(prog("x : REAL := -8.0; y : REAL;", f"y := {expr};"))
                self.assertTrue(m.startswith("line 4: ") and text in m, m)

    def test_64_bit_division_is_exact(self):
        p = VirtualPLC(prog("x : LINT := 9007199254740993; u : ULINT := 18446744073709551615; q, r, n : LINT; uq : ULINT;",
                            "q := x / 1;\nr := x MOD 10;\nn := (0 - x) / 2;\nuq := u / 5;"))
        p.scan(1)
        self.assertEqual([p.get(k) for k in ("q", "r", "n", "uq")], [9007199254740993, 3, -4503599627370496, 3689348814741910323])


class OutsideValues(unittest.TestCase):
    """使用者給的值(CLI --set / --at、情境、Web 事件與 I/O 面板)依變數型別解析;看不懂或放不下就報錯,不猜、不截斷。"""
    SRC = ("TYPE E_M : (OFF_M := 0, MAN := 1); END_TYPE\nPROGRAM T\nVAR_INPUT b : BOOL; n : INT; r : REAL; t : TIME; s : STRING; m : E_M; "
           "byt : BYTE; ul : ULINT; tt : TON; END_VAR\nEND_PROGRAM")

    def test_accepted(self):
        p = VirtualPLC(self.SRC)
        for name, given, want in (("b", "TRUE", True), ("b", "0", False), ("b", 1, True), ("n", "12", 12), ("n", "1_200", 1200), ("n", "16#FF", 255), ("n", "INT#5", 5),
                                  ("n", 2.5, 3), ("r", "1.5", 1.5), ("r", "1e3", 1000.0), ("t", "T#5s", 5000), ("s", "HELLO WORLD", "HELLO WORLD"), ("s", "'it$'s'", "it's"),
                                  ("s", "007", "007"), ("s", True, "TRUE"), ("m", "MAN", 1), ("byt", -1, 255), ("ul", "18446744073709551615", 18446744073709551615), ("tt.PT", "T#3s", 3000)):
            with self.subTest(name=name, given=given):
                p.set_input(name, given)
                self.assertEqual(p.get(name), want)

    def test_rejected(self):
        p = VirtualPLC(self.SRC)
        for name, given in (("b", "TRUE;"), ("b", "on"), ("b", 2), ("n", "12;"), ("n", "1,200"), ("n", 70000), ("n", "DINT#5"), ("n", None), ("n", [1]), ("r", "1e999"),
                            ("r", float("nan")), ("r", "1.5kg"), ("t", "5s"), ("m", "MAN;"), ("byt", 300), ("tt.IN", 5)):
            with self.subTest(name=name, given=given), self.assertRaises(STError):
                p.set_input(name, given)

    def test_web_events(self):
        code = "PROGRAM P\nVAR_INPUT s : STRING; u : ULINT; b : BOOL; END_VAR\nEND_PROGRAM"
        st, j = post("/api/run", code=code, cycles=2, events=[{"cycle": 0, "name": "s", "value": "'HELLO'"}, {"cycle": 0, "name": "u", "value": "18446744073709551615"}])
        self.assertEqual((st, j["rows"][-1][2:4]), (200, ["HELLO", "18446744073709551615"]))      # 原本是 "None" 與 384;超過 2^53 以文字傳送
        st, j = post("/api/run", code=code, cycles=2, events=[{"cycle": 0, "name": "b", "value": "TRUE;"}])
        self.assertEqual(st, 400)                                                                # 原本默默變成 FALSE
        self.assertIn("b is BOOL; cannot set it to 'TRUE;'", j["error"])

    def test_cli_set(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "a.st")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write("PROGRAM P\nVAR_INPUT n : INT; END_VAR\nEND_PROGRAM")
            self.assertEqual(cli("run", f, "--cycles", "1", "--set", "n=16#10")[1].strip().split("\n")[-1], "1,10,16")
            rc, _, e = cli("run", f, "--cycles", "1", "--set", "n=99999")
            self.assertEqual((rc, "does not fit" in e), (1, True), e)
            self.assertEqual(cli("run", f, "--cycles", "1", "--scan-ms", "0")[0], 1)


class ScanPeriod(unittest.TestCase):
    """掃描週期 0 / 負值會讓計時器停住或倒退,原本仍顯示「執行成功」。"""

    def test_rejected(self):
        for v in (0, -10, "abc", 1.5, 1e12):
            for path in ("/api/run", "/api/sim/start"):
                with self.subTest(v=v, path=path):
                    st, j = post(path, code="PROGRAM P\nEND_PROGRAM", scan_ms=v)
                    self.assertEqual(st, 400)
                    self.assertIn("scan_ms must be", j["error"])
        with self.assertRaises(STError):
            VirtualPLC("PROGRAM P\nEND_PROGRAM", scan_ms=0)


class SimSession(unittest.TestCase):
    """同一個互動模擬 session 的請求重疊(連按「執行」、執行中斷電重啟)時逐一執行;原本會弄壞虛擬 PLC 的狀態。"""

    def test_overlapping_steps(self):
        st = State()
        code, start = post("/api/sim/start", st, code=read("examples", "multiaxis", "lift4.st"), profile="siemens-s7-1200")
        self.assertEqual(code, 200)
        errs, last = [], []

        def work():
            for _ in range(25):
                c, j = post("/api/sim/step", st, id=start["id"], cycles=8)
                (last if c == 200 else errs).append(j["rows"][-1][0] if c == 200 else j["error"])
        ts = [threading.Thread(target=work) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errs, [])
        self.assertEqual(max(last), 4 * 25 * 8)


class ApiInput(unittest.TestCase):
    """錯誤的請求內容回 400 並指出欄位(原本 1,484 種異常請求有 191 種回 502 + Python 內部訊息)。"""

    def test_text_fields(self):
        for path, field in (("/api/check", "profile"), ("/api/check", "code"), ("/api/run", "profile"), ("/api/generate", "tags_csv"), ("/api/generate", "provider"),
                            ("/api/generate", "model"), ("/api/workspace/verify", "verified"), ("/api/spec/draft", "provider"), ("/api/rag/search", "query")):
            for bad in (7, 1.5, True, [1], {"a": 1}):
                with self.subTest(path=path, field=field, bad=bad):
                    st, j = post(path, **{**{"code": "PROGRAM P\nEND_PROGRAM", "requirement": "x", "name": "P", "provider": "mock"}, field: bad})
                    self.assertEqual((st, j["error"]), (400, f"STError: field {field} must be text, got {type(bad).__name__}"))

    def test_null_means_missing(self):
        self.assertEqual(post("/api/check", code="PROGRAM P\nEND_PROGRAM", profile=None)[0], 200)
        self.assertEqual(post("/api/check", code=None), (400, {"error": "STError: missing field: code(程式碼是空的)"}))

    def test_numbers(self):
        for path, field, bad in (("/api/generate", "max_rounds", -1), ("/api/generate", "max_rounds", "x"), ("/api/rag/search", "top_k", -1), ("/api/rag/search", "top_k", 1e9)):
            with self.subTest(path=path, bad=bad):
                st, j = post(path, requirement="x", query="x", provider="mock", **{field: bad})
                self.assertEqual(st, 400)
                self.assertIn(f"{field} must be an integer", j["error"])

    def test_nested(self):
        code = "PROGRAM P\nVAR_INPUT a : BOOL; END_VAR\nEND_PROGRAM"
        for path, body in (("/api/run", {"events": ["x"]}), ("/api/run", {"events": {"cycle": 0}}), ("/api/run", {"events": [{"cycle": 0, "name": 5, "value": 1}]}),
                           ("/api/run", {"events": [{"cycle": 0, "name": "a"}]}), ("/api/test", {"scenario": '{"steps":[{"set":[1]}]}'}), ("/api/test", {"scenario": '{"steps":[{"expect":"x"}]}'}),
                           ("/api/test", {"scenario": '{"steps":[{"ms":1e400}]}'}), ("/api/workspace/generate", {"pous": 5}), ("/api/spec/check", {"spec": {"plan": "x", "units": [{"name": "U"}]}})):
            with self.subTest(path=path, body=body):
                st, j = post(path, code=code, **body)
                self.assertEqual(st, 400, j)
                self.assertNotIn("object has no attribute", j["error"])

    def test_deep_nesting(self):
        st, j = post("/api/check", code=prog("x : INT;", "x := " + "(" * 20000 + "1" + ")" * 20000 + ";"))
        self.assertIn((st, "巢狀" in json.dumps(j, ensure_ascii=False)), ((400, True), (200, True)))

    def test_real_overflow_is_valid_json(self):
        st, j = post("/api/run", code=prog("y : REAL := 1.0E30;", "y := y * 1.0E6;"), cycles=3)
        self.assertEqual(st, 200)
        text = web._dumps(j)
        self.assertNotIn(": Infinity", text)
        self.assertEqual(json.loads(text, parse_constant=self.fail)["rows"][-1][2], "Infinity")      # 原本瀏覽器整份解析失敗


class Http(unittest.TestCase):
    """HTTP 層:只服務自己的頁面(沒有登入驗證),格式錯誤的請求回 400。"""

    @classmethod
    def setUpClass(cls):
        cls.srv = make_server(port=0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def req(self, method="POST", path="/api/check", body=b'{"code": "PROGRAM P\\nEND_PROGRAM"}', late=0, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.putrequest(method, path, skip_host="Host" in headers, skip_accept_encoding=True)
        for k, v in headers.items():
            c.putheader(k.replace("_", "-"), v)
        if "Content_Length" not in headers:
            c.putheader("Content-Length", str(len(body)))
        c.endheaders()
        if late:                                             # 內容晚到,而且分兩段:伺服器可能已經先回應
            time.sleep(late)
            c.send(body[:1])
            time.sleep(late)
            body = body[1:]
        c.send(body)
        r = c.getresponse()
        out = r.status, r.read()
        c.close()
        return out

    def test_cross_origin_is_refused(self):
        me = f"127.0.0.1:{self.port}"
        for headers, want in (({}, 200), ({"Origin": "http://" + me}, 200), ({"Origin": "http://evil.example"}, 403), ({"Origin": "null"}, 403),
                              ({"Origin": "http://127.0.0.1:1"}, 403), ({"Host": "attacker.example"}, 403), ({"Host": f"localhost:{self.port}"}, 200)):
            with self.subTest(headers):
                self.assertEqual(self.req(**headers)[0], want)
        self.assertEqual(self.req("GET", "/api/rag/status", b"", Host="attacker.example")[0], 403)      # DNS rebinding 讀不到內容

    def test_refuse_reason(self):
        for headers, bind, allowed, ok in (
                ({"Host": "plc.example:8765", "Origin": "http://plc.example:8765"}, "0.0.0.0", (), True),      # Docker / 區網:同源
                ({"Host": "plc.example:8765", "Origin": "http://evil.example"}, "0.0.0.0", (), False),
                ({"Host": "127.0.0.1:8765", "Origin": "https://plc.example", "X-Forwarded-Host": "plc.example"}, "127.0.0.1", (), True),      # 反向代理
                ({"Host": "localhost:8765", "Origin": "https://abc-8765.app.example"}, "127.0.0.1", (), False),
                ({"Host": "localhost:8765", "Origin": "https://abc-8765.app.example"}, "127.0.0.1", ("abc-8765.app.example",), True),
                ({"Host": "plc.local"}, "127.0.0.1", ("*",), True), ({"Host": "[::1]:8765"}, "127.0.0.1", (), True), ({}, "127.0.0.1", (), True)):
            with self.subTest(headers=headers, bind=bind, allowed=allowed):
                self.assertEqual(refuse_reason(headers, bind, allowed) is None, ok)

    def test_malformed_requests(self):
        for body, headers in ((b"[1]", {}), (b"{", {}), (b'{"cycles": NaN}', {}), (b"[" * 100000, {}), (b"{}", {"Content_Length": "abc"}), (b"{}", {"Content_Length": "-5"})):
            for late in (0, 0.05):                               # QA2:原本先回應就關閉連線,內容晚到時用戶端得到連線中斷(ISS-20261227-01)
                with self.subTest(body=body[:20], headers=headers, late=late):
                    self.assertEqual(self.req(body=body, late=late, **headers)[0], 400)

    def test_stop_ends_before_the_next_llm_call(self):
        """按「停止」後,進行中的呼叫結束就停;原本還會多送一次修正輪。"""
        calls, hold = [], threading.Event()

        class Slow(Provider):
            name = "mock"

            def __init__(self, **_):
                self.model, self.transport = "x", None

            def complete(self, system, user):
                calls.append(1)
                if len(calls) == 2:
                    hold.wait(5)
                return "```st\nPROGRAM P\nVAR a : BOOL; END_VAR\nundefined_x := a;\nEND_PROGRAM\n```"
        with mock.patch.object(web, "get_provider", lambda name, **kw: Slow()):
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            c.request("POST", "/api/generate/stream", json.dumps({"requirement": "x", "provider": "mock", "max_rounds": 6}), {"Content-Type": "application/json"})
            r = c.getresponse()
            r.readline()                                     # start
            r.readline()                                     # 第 0 輪
            r.close()
            c.close()
            hold.set()
            for t in list(threading.enumerate()):
                if t is not threading.current_thread() and t.daemon and "process_request" in t.name:
                    t.join(5)
        self.assertEqual(len(calls), 2)


class Keys(unittest.TestCase):
    """金鑰:伺服器環境變數的金鑰只送官方網址;錯誤訊息不含金鑰。"""
    FAKE = "sk-FAKE-0123456789abcdef"

    def test_env_key_is_not_sent_to_a_custom_url(self):
        sent = []
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": self.FAKE, "GEMINI_API_KEY": self.FAKE, "ANTHROPIC_API_KEY": self.FAKE}), \
                mock.patch("plc_st.llm.http_post_json", lambda *a, **k: sent.append(a) or {}):
            for prov in ("openai", "gemini", "claude", "gpt", "anthropic"):
                for path, body in (("/api/generate", {"requirement": "x"}), ("/api/spec/draft", {"requirement": "x"}),
                                   ("/api/workspace/generate", {"pous": [{"kind": "program", "name": "P", "requirement": "x"}]})):
                    with self.subTest(prov=prov, path=path):
                        st, j = post(path, provider=prov, base_url="http://evil.example/v1", **body)
                        self.assertEqual(st, 400)
                        self.assertIn("自訂 Base URL", j["error"])
            st, j = post("/api/rag/add", name="a.md", text="x", embedder="openai", embed_base_url="http://evil.example/v1")
            self.assertEqual(st, 400)
        self.assertEqual(sent, [])

    def test_key_never_appears_in_errors(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": self.FAKE + "\r"}):                 # 環境變數來自 CRLF 檔案
            from plc_st.llm import get_provider
            self.assertEqual(get_provider("openai").api_key, self.FAKE)
        with self.assertRaises(STError) as c:
            clean_key("sk-FAKE\n0123456789", "openai")
        self.assertNotIn("0123456789", str(c.exception))
        from plc_st.llm import LLMError, http_post_json
        with mock.patch("urllib.request.urlopen", side_effect=ValueError(f"Invalid header value b'Bearer {self.FAKE}'")), self.assertRaises(LLMError) as c:
            http_post_json("https://api.example/v1", {"Authorization": "Bearer " + self.FAKE}, {})
        self.assertNotIn(self.FAKE, str(c.exception))
        self.assertIn("***", str(c.exception))

    def test_base_url(self):
        self.assertEqual(clean_base_url(" http://localhost:1234/v1/ "), "http://localhost:1234/v1")
        self.assertIsNone(clean_base_url(""))
        for bad in ("localhost:11434", "file:///etc/hosts#", "ftp://x", "http://"):
            with self.subTest(bad), self.assertRaises(STError):
                clean_base_url(bad)


class Generation(unittest.TestCase):
    OK = "```st\nPROGRAM Main\nVAR_INPUT start : BOOL; END_VAR\nVAR_OUTPUT motor : BOOL; END_VAR\nmotor := start;\nEND_PROGRAM\n```"

    def test_bad_scenario_is_reported_before_calling_the_llm(self):
        """情境 JSON 打錯字是使用者要改的;原本送給 LLM 修正,白白呼叫 4 次。"""
        for bad in ('{"steps": [', '{"scan_ms": 100}', '{"steps":[{"restart":"hot"}]}', '{"steps":[{}],"invariants":[{"expr":"NOT ("}]}', '{"steps":[{"ms":-1}]}'):
            with self.subTest(bad), mock.patch("plc_st.llm.Mock.complete", side_effect=AssertionError("LLM 不應該被呼叫")):
                st, j = post("/api/generate", requirement="x", provider="mock", scenario=bad)
                self.assertEqual(st, 400, j)
                st, j = post("/api/workspace/generate", provider="mock", pous=[{"kind": "program", "name": "P", "requirement": "x", "scenario": bad}])
                self.assertEqual(st, 400, j)

    def test_extract_st_with_other_language_tags(self):
        body = self.OK[6:-3]
        for tag in ("structured_text", "iec", "iec-st", "iec61131", "scl", "plaintext", "text", "ST", ""):
            with self.subTest(tag):                          # 原本標籤不在清單時,會把後面的說明區塊當成程式
                self.assertEqual(extract_st(f"Here:\n```{tag}\n{body}```\nTest it:\n```text\nset start\n```\n"), body)
        self.assertEqual(extract_st(f'```json\n{{"a": 1}}\n```\nthen\n```st\n{body}```'), body)
        two = extract_st(f"```st\nFUNCTION_BLOCK F\nEND_FUNCTION_BLOCK\n```\n```st\n{body}```")
        self.assertTrue(two.startswith("FUNCTION_BLOCK F") and two.rstrip().endswith("END_PROGRAM"))
        with self.assertRaises(STError):                     # 完整程式的區塊寫到一半中斷:不把前面的小範例當答案
            extract_st("Example:\n```st\nx := 1;\n```\nFull program:\n```st\nPROGRAM Main\nVAR a : BOOL;")

    def test_generate_with_iec_fence(self):
        class P(Provider):
            name = "mock"

            def __init__(self, text):
                self.text, self.n = text, 0

            def complete(self, system, user):
                self.n += 1
                return self.text
        p = P(self.OK.replace("```st", "```iec61131") + "\nHow to test:\n```\npress start\n```")
        code, issues, rounds = generate_checked(p, "x")
        self.assertEqual((p.n, rounds, [i for i in issues if i.severity == "error"]), (1, 0, []))


class TextFiles(unittest.TestCase):
    """使用者的檔案:UTF-8 / UTF-16 / Big5 都讀得到正確文字;看不懂時報錯。"""
    CSV = "name,type,direction,init,comment,address\nstart,BOOL,IN,,啟動按鈕,%IX0.0\nmotor,BOOL,OUT,,馬達接觸器,%QX0.0\n"

    def test_decode(self):
        for enc in ("utf-8", "utf-8-sig", "utf-16", "cp950"):
            with self.subTest(enc):
                self.assertEqual(decode_text(self.CSV.replace("\n", "\r\n").encode(enc)), self.CSV)
        for bad in (b"\x89PNG\r\n\x1a\n\0\0\0", "文字".encode("utf-16-le") + b"\0\0", b"\xff\xff\xff\xff"):
            with self.subTest(bad), self.assertRaises(STError):
                decode_text(bad)
        with self.assertRaises(STError):
            read_text(os.path.join(ROOT, "沒有這個檔案.csv"))

    def test_cli_reads_big5_tags_and_bom_st(self):
        with tempfile.TemporaryDirectory() as d:
            t, s = os.path.join(d, "t.csv"), os.path.join(d, "p.st")
            with open(t, "wb") as f:
                f.write(self.CSV.encode("cp950"))
            with open(s, "wb") as f:
                f.write(b"\xef\xbb\xbfPROGRAM P\r\nVAR a : BOOL; END_VAR\r\na := TRUE;\r\nEND_PROGRAM\r\n")
            rc, out, err = cli("tags", t)
            self.assertEqual((rc, "啟動按鈕" in out), (0, True), err)
            self.assertEqual(cli("check", s)[0], 0)

    def test_rag_files(self):
        def add(name, data):
            return post("/api/rag/add", name=name, base64=base64.b64encode(data).decode())
        self.assertEqual(add("big5.txt", "冷卻水泵啟動前警報喇叭先響 3 秒".encode("cp950"))[0], 200)
        st = State()
        post("/api/rag/add", st, name="b.txt", base64=base64.b64encode("警報喇叭先響 3 秒".encode("cp950")).decode())
        self.assertIn("警報喇叭", post("/api/rag/search", st, query="喇叭")[1]["hits"][0]["text"])      # 原本變成亂碼卻顯示成功
        for name, data, text in (("empty.txt", b"", "沒有文字內容"), ("a.docx", b"not a zip", "不是有效的 Word 文件"), ("a.doc", b"x", "另存成 .docx"),
                                 ("a.png", b"x", "不支援的文件類型"), ("scan.pdf", b"%PDF-1.4\n%%EOF", "沒有可擷取的文字")):
            with self.subTest(name):
                st, j = add(name, data)
                self.assertEqual(st, 400)
                self.assertIn(text, j["error"])

    def test_index_folder_skips_unreadable_files(self):
        with tempfile.TemporaryDirectory() as d:
            for n, b in (("ok.md", "啟動條件".encode()), ("~$ok.docx", b"lock"), ("bad.docx", b"broken")):
                with open(os.path.join(d, n), "wb") as f:
                    f.write(b)
            s = VectorStore()
            skipped = s.add_path(d)
            self.assertEqual(([os.path.basename(x) for x, _ in skipped], len(s.docs)), (["bad.docx"], 1))      # 原本整個資料夾中止
            out = os.path.join(d, "i.json")
            rc, o, e = cli("index", d, "-o", out)
            self.assertEqual((rc, "略過" in e), (0, True), e)
            self.assertEqual(cli("search", out, "zzz")[2].strip(), "沒有相關的片段")
            with open(out, "w", encoding="utf-8") as f:
                f.write('{"a": 1}')
            for a in (("search", out, "x"), ("search", os.path.join(d, "none.json"), "x"), ("index", os.path.join(d, "none"), "-o", out)):
                rc, _, e = cli(*a)
                self.assertEqual((rc, e.startswith("error: ")), (1, True), e)


class SpecShape(unittest.TestCase):
    """手改 / LLM 產生的規格 JSON 型別不對時指出位置(原本 88 種組合讓指令列當掉)。"""
    BAD = (None, 7, 1.5, True, "abc", "", ["a"], [[1]], {"a": 1}, -5, float("inf"), float("nan"))

    def test_every_field_with_every_wrong_type(self):
        base = json.loads(read("examples", "spec", "water_tank.spec.json"))
        fields = [("plan",), ("draft",), ("signoff",)] + [("units", 0, k) for k in ("name", "pou", "description", "functions", "io", "sequences")]
        for key, ks in (("setpoints", ("name", "value", "hysteresis")), ("timeouts", ("name", "seconds")), ("sequences", ("name", "steps")),
                        ("interlocks", ("name", "expr")), ("safety_functions", ("name", "io", "responsibility")), ("open_questions", ("id", "question"))):
            fields += [("units", 0, key, 0, k) for k in ks]
        n = 0
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "s.json")
            for path in fields:
                for bad in self.BAD:
                    s = json.loads(json.dumps(base))
                    t = s
                    for p in path[:-1]:
                        t = t[p]
                    t[path[-1]] = bad
                    with open(f, "w", encoding="utf-8") as fh:
                        json.dump(s, fh)
                    for c in ("check", "prompt", "scenario", "header"):
                        with self.subTest(path=path, bad=bad, cmd=c):
                            rc, _, e = cli("spec", c, f)
                            self.assertIn(rc, (0, 1))
                            n += 1
        self.assertGreater(n, 900)

    def test_unreasonable_numbers(self):
        def issues(fn):
            s = load_spec(os.path.join(ROOT, "examples", "spec", "water_tank.spec.json"))
            fn(s["units"][0])
            return [i["msg"] for i in spec_check(s)["issues"] if i["severity"] == "error"]
        self.assertEqual(issues(lambda u: None), [])
        for v in (0, -5, 1e12, 0.0001):
            with self.subTest(v):
                self.assertIn("不合理", "".join(issues(lambda u: u["timeouts"][0].update(seconds=v))))
        self.assertIn("回差不能是負數", "".join(issues(lambda u: u["setpoints"][0].update(hysteresis=-1))))
        dup = [{"id": "Q1", "question": "a", "answer": "1"}, {"id": "q1", "question": "b", "answer": "2"}]
        self.assertIn("問題編號重複", "".join(issues(lambda u: u.update(open_questions=dup))))

    def test_sign_date(self):
        spec = load_spec(os.path.join(ROOT, "examples", "spec", "water_tank.spec.json"))
        self.assertEqual(post("/api/spec/sign", spec=spec, by="QA", date="2026-02-31")[0], 400)


TAGS = "name,type,direction,init,comment,address\nstart,BOOL,IN,,啟動,\nstop,BOOL,IN,,停止,%IX0.2\nlevel,INT,IN,,液位,\nq,BOOL,OUT,,馬達,%QX0.0\nMAXL,REAL,CONST,85.0,上限,\n"


def tagged(start="start", stop="stop AT %IX0.2", level="INT", q="q AT %QX0.0", maxl="85.0"):
    return (f"PROGRAM P\nVAR_INPUT {start} : BOOL; level : {level}; END_VAR\nVAR {stop} : BOOL; {q} : BOOL; END_VAR\n"
            f"VAR CONSTANT MAXL : REAL := {maxl}; END_VAR\nq := {start} AND NOT {stop.split()[0]} AND level < 100;\nEND_PROGRAM\n")


class TagNames(unittest.TestCase):
    """點位表的名稱 / 型別 / 位址:產生的程式沒有照用時,原本沒有任何提示、直接顯示通過。"""

    def issues(self, code):
        from plc_st.tags import check_tags, tags_to_var_blocks
        return [(i.severity, i.msg) for i in check_tags(tags_to_var_blocks(TAGS), code)]

    def test_exact_program_is_clean(self):
        self.assertEqual(self.issues(tagged()), [])

    def test_benchmark_references_have_no_false_positives(self):
        from plc_st.tags import check_tags, tags_to_var_blocks
        base, n = os.path.join(ROOT, "plc_st", "benchmark_tasks"), 0
        for d in sorted(os.listdir(base)):
            if os.path.exists(os.path.join(base, d, "points.csv")):
                n += 1
                with self.subTest(d):
                    self.assertEqual(check_tags(tags_to_var_blocks(read("plc_st", "benchmark_tasks", d, "points.csv")),
                                                read("plc_st", "benchmark_tasks", d, "reference.st")), [])
        self.assertEqual(n, 30)

    def test_differences(self):
        for kw, want in (({"stop": "stop_btn AT %IX0.2"}, "rename `stop_btn` to `stop`"), ({"start": "go"}, "`start : BOOL` is not declared"),
                         ({"level": "REAL"}, "`level` is INT in the tag table, but the program declares REAL"),
                         ({"q": "q AT %QX0.1"}, "has address %QX0.0 in the tag table, but the program uses %QX0.1"),
                         ({"maxl": "80.0"}, "constant `MAXL` is 85.0 in the tag table, but the program uses 80.0")):
            with self.subTest(kw):
                r = self.issues(tagged(**kw))
                self.assertEqual([s for s, _ in r], ["error"], r)
                self.assertIn(want, r[0][1])

    def test_made_up_address_is_a_warning(self):
        r = self.issues(tagged(start="start AT %IX5.0").replace("start AT %IX5.0 AND", "start AND"))
        self.assertEqual([s for s, _ in r], ["warning"])
        self.assertIn("start %IX5.0", r[0][1])

    def test_not_checked(self):
        from plc_st.tags import check_tags
        self.assertEqual(check_tags("啟動按鈕、停止按鈕", tagged()), [])                          # 自由文字
        self.assertEqual(self.issues("FUNCTION_BLOCK F\nVAR_INPUT a : BOOL; END_VAR\nEND_FUNCTION_BLOCK\n"), [])      # 只有 FB:另有訊息

    def test_llm_is_told_which_name_to_use(self):
        from plc_st.tags import tags_to_var_blocks
        from plc_st.workspace import generate_pou
        for run in (lambda p: generate_checked(p, "x", tags_to_var_blocks(TAGS)),
                    lambda p: generate_pou(p, "program", "P", "x", tags_text=tags_to_var_blocks(TAGS))[:3]):
            seen, answers = [], [tagged(stop="stop_btn AT %IX0.2"), tagged()]

            class Fake(Provider):
                name = "fake"

                def complete(self, system, user):
                    seen.append(user)
                    return "```st\n" + answers[min(len(seen), 2) - 1] + "```"
            code, issues, rounds = run(Fake("m"))
            self.assertEqual((rounds, [i.msg for i in issues if i.severity == "error"]), (1, []))
            self.assertIn("rename `stop_btn` to `stop`", seen[1])
            self.assertNotIn("stop_btn", code)

    def test_scenario_with_an_undeclared_variable(self):
        from plc_st.llm import _scenario_issues
        r = _scenario_issues(tagged(), json.dumps({"steps": [{"set": {"reset": True}, "cycles": 1}]}), "iec")
        self.assertIn("declare `reset` in the PROGRAM with exactly this name", r[0].msg)

    def test_fence_inside_a_comment(self):
        t = "```st\n(* 檢查:\n```\nq := a;\n```\nThat keeps q. *)\n\nPROGRAM P\nVAR a, q : BOOL; END_VAR\nq := a;\nEND_PROGRAM\n```\n"
        self.assertTrue(extract_st(t).startswith("PROGRAM P"), extract_st(t))
        keep = "```st\n(* ASSUMPTIONS:\n - a: NO\n*)\nPROGRAM P\nVAR a : BOOL; END_VAR\na := a;\nEND_PROGRAM\n```"
        self.assertTrue(extract_st(keep).startswith("(* ASSUMPTIONS"))


class Report(unittest.TestCase):
    """docs/test_report_v1.0.md 的表格由 docs/test_data/v1.0/*.json 產生,不手寫。"""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import build_test_report
        cls.tool = build_test_report
        cls.acc, cls.reg, cls.qa = (build_test_report.load(n) for n in ("acceptance", "regression", "qa"))

    def test_report_matches_the_data(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(self.tool.main([]), 0, out.getvalue())

    def test_screenshots_and_checks(self):
        self.assertEqual(self.tool.problems(self.acc, self.reg), [])
        used = {s["file"] for c in self.acc for s in c["shots"]}
        self.assertEqual({f for f in os.listdir(os.path.join(ROOT, "docs", self.tool.SHOTS)) if f.endswith(".png")}, used)      # 沒有用不到的截圖

    def test_every_defect_is_explained(self):
        ids = [d["id"] for d in self.qa["defects"]]
        self.assertEqual(len(ids), len(set(ids)))
        for d in self.qa["defects"]:
            self.assertTrue(d["title"] and d["note"] and d["severity"] in self.tool.SEV and d["status"] in self.tool.STATUS, d["id"])
        self.assertEqual(sum(a["defects"] for a in self.qa["areas"]), len(ids))

    def test_no_private_paths_or_keys(self):
        for n in ("acceptance", "regression", "qa"):
            s = json.dumps(self.tool.load(n), ensure_ascii=False)
            self.assertNotRegex(s, r"/tmp/claude|/home/[a-z]+/|/root/|sk-[A-Za-z0-9_-]{16}|AIza[A-Za-z0-9_-]{16}")


if __name__ == "__main__":
    unittest.main()
