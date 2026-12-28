"""F2h QA2:伺服器不讀請求內容就回應(400 / 403 / 411 / 413 / 501)時,用戶端仍然收得到回應(`docs/test_report_QA2_QA3.md`)。

ISS-20261227-01:原本回應後立刻關閉連線,還沒讀的內容讓作業系統重設連線:用戶端還在傳就得到 Broken pipe,Windows 連已送到的回應都會丟掉。
上傳超過 50 MB 也是同一個原因,畫面只看得到「Failed to fetch」。"""
import http.client
import json
import os
import socket
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st import web  # noqa: E402

MB = 1_000_000


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = web.make_server(port=0)
        # 已接受 / 處理中的連線數:連線關閉後伺服器可能還沒接受它,只看執行緒清單會太早下結論
        cls.cond, cls.accepted, cls.active = threading.Condition(), 0, 0
        start, work = cls.srv.process_request, cls.srv.process_request_thread

        def accept(*a):
            with cls.cond:
                cls.accepted += 1
                cls.active += 1
            start(*a)

        def handle(*a):
            try:
                work(*a)
            finally:
                with cls.cond:
                    cls.active -= 1
                    cls.cond.notify_all()
        cls.srv.process_request, cls.srv.process_request_thread = accept, handle
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def send(self, body, method="POST", path="/api/check", late=0.0, **headers):
        """分段送出內容,全部送完才讀回應(http.client、瀏覽器上傳都是這樣);late = 標頭之後隔多久才開始送。"""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        self.addCleanup(c.close)
        c.putrequest(method, path)
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        if not {"Content-Length", "Transfer-Encoding"} & set(headers):
            headers["Content-Length"] = str(len(body))
        for k, v in headers.items():
            c.putheader(k, v)
        c.endheaders()
        time.sleep(late)
        for i in range(0, len(body), 1 << 18):
            c.send(body[i:i + (1 << 18)])
        r = c.getresponse()
        return r.status, r.read()

    def assert_released(self, before):
        """before 之後的連線已被接受,而且所有處理執行緒都結束。"""
        with self.cond:
            self.assertTrue(self.cond.wait_for(lambda: self.accepted > before and not self.active, 10), (self.accepted, before, self.active))


class EarlyReply(Server):
    CASES = (("長度不是數字", 400, "invalid Content-Length", {"Content_Length": "abc"}), ("長度是負數", 400, "invalid Content-Length", {"Content_Length": "-5"}),
             ("其他網站送來的請求", 403, "其他網站", {"Origin": "http://evil.example"}), ("分段傳送", 411, "Content-Length", {"Transfer_Encoding": "chunked"}),
             ("不支援的方法", 501, None, {"method": "PUT"}))

    def test_reply_arrives_before_or_after_the_body(self):
        for name, want, text, kw in self.CASES:
            for late in (0, 0.1):
                with self.subTest(name, late=late):
                    st, out = self.send(b"x" * 3 * MB, late=late, **kw)
                    self.assertEqual(st, want)
                    if text:
                        self.assertIn(text, json.loads(out)["error"])

    def test_too_large(self):
        for late in (0, 0.1):
            with self.subTest(late=late):
                st, out = self.send(b"x" * 60 * MB, path="/api/rag/add", late=late)
                self.assertEqual(st, 413)
                e = json.loads(out)["error"]
                self.assertIn("60.0 MB,上限 50 MB", e)
                self.assertIn("37 MB 以內", e)                          # 寫出單一檔案實際能多大,不只說太大

    def test_absurd_length(self):
        """長度可以寫幾百位數:換算成 MB 會溢位(PR #130 審查意見:原本沒有任何回應)。"""
        for digits in (13, 20, 400):
            with self.subTest(digits=digits):
                st, out = self.send(b"{}", Content_Length="9" * digits)
                self.assertEqual(st, 413)
                self.assertIn("1 TB 以上,上限 50 MB", json.loads(out)["error"])
        self.assertEqual(self.send(b"{}", Content_Length="9" * 5000)[0], 400)

    def test_file_limit_matches_the_page(self):
        """UI 上傳前的檢查(MAXFILE)與伺服器上限一致:剛好 37 MB 的檔案轉成 base64 仍在上限內。"""
        with open(web.INDEX_HTML, encoding="utf-8") as f:
            self.assertIn("const MAXFILE=37e6;", f.read())
        self.assertLess(37 * MB * 4 / 3 + 1000, web.MAX_BODY)
        self.assertGreater(38 * MB * 4 / 3, web.MAX_BODY)

    def test_normal_requests_are_unchanged(self):
        st, out = self.send(json.dumps({"code": "PROGRAM P\nEND_PROGRAM"}).encode(), late=0.1)
        self.assertEqual((st, json.loads(out)["issues"]), (200, []))
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        c.request("GET", "/api/version")
        self.assertEqual(c.getresponse().status, 200)

    def test_client_that_gives_up_is_harmless(self):
        """送到一半就離開的用戶端:伺服器執行緒結束,下一個請求正常。"""
        before = self.accepted
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        s.sendall(b"POST /api/check HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 60000000\r\n\r\n" + b"x" * 1000)
        s.close()
        self.assert_released(before)
        self.assertEqual(self.send(b"{}", path="/api/spec/check")[0], 400)

    def test_bad_request_line(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self.addCleanup(s.close)
        s.sendall(b"GARBAGE\r\n\r\n" + b"x" * MB)
        s.shutdown(socket.SHUT_WR)
        got = b""
        while True:
            b = s.recv(65536)
            if not b:
                break
            got += b
        self.assertIn(b"400", got)


class Limits(Server):
    """讀掉剩餘內容有上限:停住不送、一直慢慢送、送個不停,都不會把執行緒占住。"""
    def attack(self, feed, **limits):
        before = self.accepted
        s = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        self.addCleanup(s.close)
        with mock.patch.multiple(web, **limits):
            t0 = time.monotonic()
            s.sendall(b"POST /api/check HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 900000000\r\n\r\n")
            self.assertIn(b"413", s.recv(200))
            feed(s)
            self.assert_released(before)
            return time.monotonic() - t0

    def test_silent_client(self):
        self.assertLess(self.attack(lambda s: None, DRAIN_IDLE_S=0.3), 3)

    def test_slow_client(self):
        def drip(s):
            try:
                for _ in range(60):
                    s.send(b"x")
                    time.sleep(0.05)
            except OSError:
                pass                                         # 伺服器到時間就關閉
        self.assertLess(self.attack(drip, DRAIN_IDLE_S=1, DRAIN_TOTAL_S=0.5), 4)

    def test_endless_client(self):
        sent = []

        def flood(s):
            try:
                for _ in range(400):
                    sent.append(s.send(b"x" * 100_000))
            except OSError:
                pass
        self.attack(flood, DRAIN_BYTES=5 * MB)
        self.assertLess(sum(sent), 39 * MB)                  # 讀了 5 MB 就停,沒有陪到最後


if __name__ == "__main__":
    unittest.main()
