"""LLM provider 抽象(Gemini / OpenAI / Claude / Ollama),僅用標準庫 HTTP。
transport 可注入(測試用):transport(url, headers, payload) -> dict"""
import email.utils
import json
import os
import random
import re
import time
import urllib.error
import urllib.request

from .assumptions import has_header
from .checker import check, Issue
from .interpreter import STError

DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",  # U10:gemini-2.0-flash 已被 Google 下架(HTTP 404)
    "openai": "gpt-4o",
    "claude": "claude-sonnet-5-5",
    "ollama": "llama3.1",
    "mock": "demo",
}
KEY_ENV = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY"}
# U1:Claude 的 max_tokens 為必填,原本寫死 4096,約 200 行以上的程式(例:24 點位聯鎖)會在中途被截斷。
# 其他 provider 不指定時沿用服務端預設(OpenAI 推理模型的上限含推理 token,硬設 8192 反而可能截斷)。
# ISS-20261218-03:8192 對多狀態機程式仍會截斷(claude-haiku-5-5 實測),預設調為 16384。
# U8(2026-12-27):claude-haiku-5-5 預設會先思考,思考 tokens 也算在 max_tokens 內;16384 時五個實際案例截斷 1 個、有順序控制的 FB 多次截斷。
# 調為 32000(只是上限,沒用到不計費;claude-*-5-5 的 API 上限是 128000)。
DEFAULT_MAX_TOKENS = 32000
TRUNCATION_HINT = ("LLM 回應因達到 max_tokens 上限被截斷,請調高上限(指令列 --max-tokens、"
                   "Web UI 設定頁「最大輸出 tokens」)或精簡規格")


def usage_of(d):
    """從各家回應取出 (input_tokens, output_tokens);回應沒有附用量時回傳 None。
    Claude usage.input/output_tokens、OpenAI usage.prompt/completion_tokens、
    Gemini usageMetadata(2.5 系列的思考 token thoughtsTokenCount 依官方計價算輸出)、Ollama prompt_eval_count/eval_count。"""
    if not isinstance(d, dict):
        return None
    u, g = d.get("usage"), d.get("usageMetadata")
    if isinstance(u, dict) and any(k in u for k in ("input_tokens", "prompt_tokens", "output_tokens", "completion_tokens")):
        return (int(u.get("input_tokens", u.get("prompt_tokens", 0)) or 0),
                int(u.get("output_tokens", u.get("completion_tokens", 0)) or 0))
    if isinstance(g, dict) and any(k in g for k in ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount")):
        return (int(g.get("promptTokenCount", 0) or 0),
                int(g.get("candidatesTokenCount", 0) or 0) + int(g.get("thoughtsTokenCount", 0) or 0))
    if "prompt_eval_count" in d or "eval_count" in d:
        return int(d.get("prompt_eval_count", 0) or 0), int(d.get("eval_count", 0) or 0)
    return None


class UsageMeter:
    """包住 provider.transport,記錄呼叫次數與 token(評測 llm_eval 與 Web 時間軸共用;U3a)。
    reported = 回應有附用量的呼叫次數(部分 OpenAI 相容服務不回報;mock 不經 transport,calls 為 0)。
    回應被截斷(LLMTruncated)時 transport 已回傳,該次 token 仍會計入(實際已計費)。"""

    def __init__(self, provider):
        self.calls = self.tin = self.tout = self.reported = 0
        inner = getattr(provider, "transport", None)
        if inner is None:
            return

        def wrapped(url, headers, payload):
            d = inner(url, headers, payload)
            self.calls += 1
            u = usage_of(d)
            if u:
                self.reported += 1
                self.tin += u[0]
                self.tout += u[1]
            return d
        provider.transport = wrapped

    def snap(self):
        return self.calls, self.tin, self.tout

    def totals(self):
        return {"calls": self.calls, "input_tokens": self.tin, "output_tokens": self.tout, "reported": self.reported}


class LLMError(STError):
    """LLM 服務呼叫失敗(網路、HTTP 4xx/5xx、額度用完、回應格式不符)。屬於環境/服務問題,
    不是產生的程式有錯;評測(llm_eval)據此把結果記為 ERROR 而不是 FAIL。"""
    status = None         # HTTP 狀態碼(網路錯誤、逾時、回應格式不符時為 None)
    temporary = False     # 稍後重送同一個請求可能成功(with_retry 才會重試)
    retry_after = None    # 服務要求等待的秒數


class LLMTruncated(LLMError):
    """回應因達到輸出 token 上限被截斷(Claude stop_reason=max_tokens、OpenAI finish_reason=length、
    Gemini finishReason=MAX_TOKENS、Ollama done_reason=length)。程式碼不完整,不送檢查、不進修正輪。"""


def clean_key(key, name):
    """去掉金鑰前後的空白與換行(環境變數來自 CRLF 檔案時常見);中間夾雜控制字元 / 非 ASCII 時報錯,訊息不含金鑰。"""
    k = str(key or "").strip()
    if any(not 32 < ord(c) < 127 for c in k):
        raise STError(f"{name} 的 API Key 含有空白、換行或非英數字元,請重新設定(為安全起見不顯示內容)")
    return k


def clean_base_url(url):
    """自訂服務網址:只接受 http / https,去掉結尾的 /(否則會組出 //chat/completions)。"""
    u = str(url or "").strip().rstrip("/")
    if u and not re.match(r"https?://[^\s/]+", u, re.I):
        raise STError(f"Base URL 要以 http:// 或 https:// 開頭(例 http://localhost:11434),目前是 {u[:80]!r}")
    return u or None


def _redact(text, headers):
    """錯誤訊息裡若帶出認證標頭的值,換成 ***。"""
    for v in headers.values():
        for part in {str(v), str(v).split(" ", 1)[-1]}:
            if len(part) >= 8:
                text = text.replace(part, "***")
    return text


def _http_error_body(e):
    """HTTPError 的回應本文 → (服務端的錯誤說明, 本文原文)。OpenAI / Gemini / Claude 皆為 {"error": {"message": ...}}。"""
    try:
        body = e.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return "", ""
    try:
        err = json.loads(body).get("error")
        msg = err.get("message", "") if isinstance(err, dict) else str(err or "")
    except (ValueError, AttributeError):
        msg = body
    return " ".join(str(msg).split())[:200], body


# QA5:重送也不會成功的 429 / 5xx:額度或餘額用完、每日上限、方案沒有這個模型的額度(Gemini「limit: 0」)、
# 單一請求就超過上限(OpenAI「Request too large」)、本機模型記憶體不足(Ollama 500)
_HOPELESS = re.compile(r"insufficient_quota|billing_hard_limit|credits?\b[^.\n]{0,40}\b(?:depleted|exhausted|too low)|per[ _]?day\b|PerDay|"
                       r"\blimit: 0\b|request too large|more system memory", re.I)


def _is_temporary(code, body, headers):
    """這個 HTTP 錯誤稍後重送是否可能成功:429(太頻繁)與 5xx(服務忙碌 / 故障),扣掉重送沒有用的。"""
    if code != 429 and not 500 <= code < 600 or code in (501, 505):
        return False
    if str((headers or {}).get("x-should-retry") or "").lower() == "false":  # OpenAI / Anthropic 明確表示不要重試
        return False
    return not _HOPELESS.search(body)


def _retry_after(headers, body):
    """服務要求的等待秒數:Retry-After(秒或日期)、retry-after-ms、Gemini 錯誤本文的 retryDelay;沒有 → None。"""
    h = headers or {}
    for text, unit in ((h.get("retry-after-ms"), 0.001), (h.get("Retry-After"), 1.0)):
        try:
            v = float(text) * unit
        except (TypeError, ValueError):
            continue
        if 0 <= v < float("inf"):
            return v
    try:
        return max(0.0, email.utils.parsedate_to_datetime(h.get("Retry-After")).timestamp() - time.time())
    except (TypeError, ValueError, AttributeError, OverflowError):
        pass
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body)
    return float(m[1]) if m else None


def llm_timeout():
    """單次呼叫最多等幾秒(環境變數 PLC_ST_LLM_TIMEOUT,預設 300):較強的推理模型一次回應常超過 2 分鐘,原本固定 120 秒會白白丟掉已計費的回應。"""
    try:
        v = float(os.environ.get("PLC_ST_LLM_TIMEOUT") or 300)
    except ValueError:
        return 300.0
    return v if 0 < v < 86400 else 300.0


def http_post_json(url, headers, payload, timeout=None):
    timeout = timeout or llm_timeout()
    req = urllib.request.Request(url, json.dumps(payload).encode("utf-8"),
                                 {"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail, body = _http_error_body(e)
        err = LLMError(_redact(f"LLM request failed: HTTP {e.code} {e.reason}" + (f" — {detail}" if detail else ""), headers))
        err.status, err.temporary, err.retry_after = e.code, _is_temporary(e.code, body, e.headers), _retry_after(e.headers, body)
        raise err from None
    except Exception as e:  # URLError / timeout / JSON
        if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
            raise LLMError(f"LLM request failed: 服務在 {timeout:g} 秒內沒有回應完 — 模型較慢或服務忙碌:稍後再試、換較快的模型,"
                           "或以環境變數 PLC_ST_LLM_TIMEOUT 設定更長的秒數") from None
        raise LLMError(_redact(f"LLM request failed: {e}", headers)) from None


RETRY_BASE_S = 2.0       # 第一次重試前等待的秒數,之後每次加倍(2、4、8…)
RETRY_MAX_WAIT_S = 60.0  # 服務要求等更久時不等,直接回報


def llm_retries():
    """暫時性錯誤最多自動重試幾次(環境變數 PLC_ST_LLM_RETRIES,0–10,預設 3;0 = 不重試)。"""
    try:
        n = int(os.environ.get("PLC_ST_LLM_RETRIES") or 3)
    except ValueError:
        return 3
    return n if 0 <= n <= 10 else 3


def with_retry(call, on_retry=None, retries=None):
    """QA5:執行 call();暫時性錯誤(LLMError.temporary:HTTP 429 / 5xx)等一下再送,間隔加倍,服務要求等更久時照它的秒數。
    逾時與網路中斷不重試:請求可能已經處理並計費。on_retry(info) 在每次等待前呼叫;等完、重送之前再以 wait_s = 0 呼叫一次
    (丟出例外就不再送 —— Web 用它在使用者按「停止」後中止)。"""
    limit, n = llm_retries() if retries is None else retries, 0
    while True:
        try:
            return call()
        except LLMError as e:
            if not e.temporary:
                raise
            tried = f"已自動重試 {n} 次;" if n else ""
            wait = max(min(RETRY_BASE_S * 2 ** n, RETRY_MAX_WAIT_S), e.retry_after or 0)
            if wait > RETRY_MAX_WAIT_S and n < limit:
                e.args = (f"{e}({tried}服務要求等 {wait:.0f} 秒後再送,超過自動重試的上限 {RETRY_MAX_WAIT_S:.0f} 秒,請稍後再執行)",)
                raise
            if n >= limit:
                if n:
                    e.args = (f"{e}(已自動重試 {n} 次仍然失敗,請稍後再試或換一個模型)",)
                raise
            n += 1
            info = {"attempt": n, "max": limit, "status": e.status, "wait_s": round(wait + random.uniform(0, RETRY_BASE_S / 4), 1), "error": str(e)}
        if on_retry:
            on_retry(info)
        time.sleep(info["wait_s"])
        if on_retry:
            on_retry({**info, "wait_s": 0})


def retry_text(info):
    """重試通知的一行說明(指令列、評測紀錄共用)。"""
    why = "請求太頻繁" if info["status"] == 429 else "服務暫時無法處理"
    return f"HTTP {info['status']}({why}),{info['wait_s']:g} 秒後自動重試({info['attempt']}/{info['max']})"


def post_json_retry(url, headers, payload):
    """http_post_json + 自動重試(embedding 用;產生程式的重試由 Provider 處理,要記錄次數與通知畫面)。"""
    return with_retry(lambda: http_post_json(url, headers, payload))


class Provider:
    name = ""

    def __init__(self, model=None, api_key=None, base_url=None, transport=None, max_tokens=None):
        self.model = model or DEFAULT_MODELS[self.name]
        try:
            self.max_tokens = int(max_tokens) if max_tokens not in (None, "") else None
        except (TypeError, ValueError):
            raise STError(f"max_tokens must be a positive integer, got {max_tokens!r}") from None
        if self.max_tokens is not None and self.max_tokens <= 0:
            raise STError(f"max_tokens must be a positive integer, got {max_tokens!r}")
        self.api_key = clean_key(api_key or os.environ.get(KEY_ENV.get(self.name, ""), ""), self.name)
        self.base_url = clean_base_url(base_url)
        self.retry_log = []       # QA5:自動重試的紀錄 [{"status", "wait_s"}],依發生順序
        self.on_retry = None      # 每次重試前後的通知,見 with_retry
        self.max_retries = None   # None = llm_retries()
        self.transport = transport or self._post
        if self.name in KEY_ENV and not self.api_key and transport is None:
            raise STError(f"missing API key for {self.name} (set {KEY_ENV[self.name]})")

    def _post(self, url, headers, payload):
        def notify(info):
            if info["wait_s"]:
                self.retry_log.append({"status": info["status"], "wait_s": info["wait_s"]})
            if self.on_retry:
                self.on_retry(info)
        return with_retry(lambda: http_post_json(url, headers, payload), notify, self.max_retries)

    @property
    def effective_max_tokens(self):
        """實際送出的輸出上限;None = 不指定,沿用服務端預設。"""
        return self.max_tokens

    def truncated(self, reason):
        lim = self.effective_max_tokens
        return LLMTruncated(f"LLM response truncated ({reason}; {self.name} {self.model}, "
                            f"max_tokens={lim if lim else 'service default'}) — {TRUNCATION_HINT}")

    def complete(self, system, user):
        raise NotImplementedError


class OpenAI(Provider):
    name = "openai"

    def complete(self, system, user):
        url = (self.base_url or "https://api.openai.com/v1") + "/chat/completions"
        payload = {"model": self.model,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if self.max_tokens:
            # 官方 API 的推理模型(gpt-5、o 系列)只接受 max_completion_tokens;自訂 base_url 的相容服務
            # (Ollama /v1、LM Studio、vLLM…)普遍只認 max_tokens
            payload["max_completion_tokens" if not self.base_url else "max_tokens"] = self.max_tokens
        d = self.transport(url, {"Authorization": f"Bearer {self.api_key}"}, payload)
        try:
            choice = d["choices"][0]
            text = choice["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise LLMError(f"unexpected OpenAI response: {str(d)[:200]}")
        if choice.get("finish_reason") == "length":
            raise self.truncated("finish_reason=length")
        return text or ""


class Claude(Provider):
    name = "claude"

    @property
    def effective_max_tokens(self):
        return self.max_tokens or DEFAULT_MAX_TOKENS  # Messages API 必填

    def complete(self, system, user):
        url = (self.base_url or "https://api.anthropic.com") + "/v1/messages"
        d = self.transport(url, {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}, {
            "model": self.model, "max_tokens": self.effective_max_tokens, "system": system,
            "messages": [{"role": "user", "content": user}]})
        try:
            text = "".join(b.get("text", "") for b in d["content"])
        except (KeyError, TypeError, AttributeError):
            raise LLMError(f"unexpected Claude response: {str(d)[:200]}")
        if d.get("stop_reason") == "max_tokens":
            think = ((d.get("usage") or {}).get("output_tokens_details") or {}).get("thinking_tokens")
            raise self.truncated("stop_reason=max_tokens" + (f", 其中思考 {think} tokens" if think else ""))
        return text


class Gemini(Provider):
    name = "gemini"

    def complete(self, system, user):
        base = self.base_url or "https://generativelanguage.googleapis.com/v1beta"
        url = f"{base}/models/{self.model}:generateContent"
        payload = {"systemInstruction": {"parts": [{"text": system}]},
                   "contents": [{"role": "user", "parts": [{"text": user}]}]}
        if self.max_tokens:
            payload["generationConfig"] = {"maxOutputTokens": self.max_tokens}
        d = self.transport(url, {"x-goog-api-key": self.api_key}, payload)
        try:
            cand = d["candidates"][0]
        except (KeyError, IndexError, TypeError):
            raise LLMError(f"unexpected Gemini response: {str(d)[:200]}")
        if isinstance(cand, dict) and cand.get("finishReason") == "MAX_TOKENS":  # 截斷時可能連 parts 都沒有
            raise self.truncated("finishReason=MAX_TOKENS")
        try:
            return "".join(p.get("text", "") for p in cand["content"]["parts"])
        except (KeyError, IndexError, TypeError, AttributeError):
            raise LLMError(f"unexpected Gemini response: {str(d)[:200]}")


class Ollama(Provider):
    name = "ollama"

    def complete(self, system, user):
        url = (self.base_url or "http://localhost:11434") + "/api/chat"
        payload = {"model": self.model, "stream": False,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if self.max_tokens:
            payload["options"] = {"num_predict": self.max_tokens}
        d = self.transport(url, {}, payload)
        try:
            text = d["message"]["content"]
        except (KeyError, TypeError):
            raise LLMError(f"unexpected Ollama response: {str(d)[:200]}")
        if d.get("done_reason") == "length":  # 達到 num_predict 或 context 長度
            raise self.truncated("done_reason=length")
        return text


class Mock(Provider):
    """離線示範 provider(不連網、不需金鑰):依 prompt 的點位表產生自保持程式。
    初稿故意引用一個未宣告的輸出 alarm_lamp,修正輪補上宣告,用來展示「產生 → 檢查 → 修正」流程。"""
    name = "mock"
    DEFAULT_DECL = [("VAR_INPUT", "start", "BOOL"), ("VAR_INPUT", "stop", "BOOL"), ("VAR_OUTPUT", "motor", "BOOL")]

    @staticmethod
    def _decls(user):
        m = re.search(r"Tag table \(declare these exactly\):\n(.*?)(?:\n\n|\Z)", user, re.S)
        if not m:
            return None
        out, sec = [], None
        for line in m.group(1).splitlines():
            t = line.strip()
            if re.fullmatch(r"VAR(_INPUT|_OUTPUT|_IN_OUT)?", t):
                sec = t
            elif sec and (d := re.match(r"(\w+(?:\s+AT\s+%\w+(?:\.\d+)?)?)\s*:\s*([^;:=]+?)\s*(?::=|;)", t, re.I)):
                out.append((sec, d.group(1), d.group(2).strip().upper()))      # 有位址的點位名稱帶著「AT %I0.0」,宣告時原樣保留
        return out or None

    def complete(self, system, user):
        if self.model.endswith("-slow"):  # 例:model=demo-slow,每次呼叫延遲 0.8 秒,用來示範串流時間軸
            time.sleep(0.8)
        if "CONTROL SPEC DRAFT" in system or "CONTROL SPEC REFINE" in system:  # E15 AI 規格訪談
            from .spec_draft import mock_draft_reply
            if "CONTROL SPEC DRAFT" in system:
                return "```json\n" + json.dumps(mock_draft_reply(), ensure_ascii=False) + "\n```"
            m = re.search(r"Current draft:\n```json\n(.*?)```", user, re.S)  # refine:原樣回傳(回答由確定性規則寫回)
            return "```json\n" + (m.group(1) if m else "{}") + "\n```"
        repair = "Your previous answer:" in user
        pou = re.search(r"Output exactly one complete (FUNCTION_BLOCK|FUNCTION|PROGRAM) (\w+)", system)
        spec = self._spec(user)
        if pou and pou.group(1) != "PROGRAM":  # E8a 多 POU 工作區:單一 FB / FUNCTION
            return self._pou(pou.group(1), pou.group(2), spec, user)
        prog = pou.group(2) if pou else "Main"
        ver = re.search(r"Verified POUs.*?```st\n(.*?)```", user, re.S)
        lib = re.findall(r"^FUNCTION_BLOCK (\w+)", ver.group(1), re.M) if ver else []  # 已驗證 FB → 宣告實例並呼叫
        decls = self._decls(user.split("\n\nYour previous answer:")[0]) or self.DEFAULT_DECL
        bins = [n.split()[0] for s, n, t in decls if t == "BOOL" and (s == "VAR_INPUT" or " %I" in n.upper())]
        bouts = [n.split()[0] for s, n, t in decls if t == "BOOL" and (s == "VAR_OUTPUT" or " %Q" in n.upper())]
        out_name = bouts[0] if bouts else "motor"
        extra = [] if bouts else [("VAR_OUTPUT", out_name, "BOOL")]
        if repair:
            extra.append(("VAR_OUTPUT", "alarm_lamp", "BOOL"))
        extra += [("VAR", f"{f.lower()}_1", f) for f in lib]
        starts = [n for n in bins if n not in spec["healthy"]] if spec else []
        # E10(U7):依 system prompt 在檔頭列出現場假設(與下方自保持邏輯一致:停止鈕為常開、TRUE = 按下)
        asm = ([f"{bins[0]} is a normally open (NO) push button: TRUE while pressed.",
                f"{bins[1]} is a normally open (NO) stop push button: TRUE while pressed; stop has priority over start."]
               if len(bins) >= 2 else [f"{bins[0]} is a normally open (NO) contact: TRUE = ON."] if bins else [])
        if spec and (starts or spec["healthy"]):       # E16b:接點極性以控制規格為準(檔頭另附規格的極性說明),不可寫出互相矛盾的假設
            asm = ["input polarity and stop / trip conditions follow the CONTROL SPECIFICATION."]
        asm.append(f"{out_name} drives the contactor / relay coil directly; no feedback contact is wired.")
        lines = ["(* mock provider: offline demo, not a real LLM *)", "(* ASSUMPTIONS:", *[f"   - {a}" for a in asm], "*)",
                 f"PROGRAM {prog}"]
        if spec:
            lines += spec["consts"]
        for sec in ("VAR_INPUT", "VAR_OUTPUT", "VAR_IN_OUT", "VAR"):
            sel = [(n, t) for s, n, t in decls + extra if s == sec]
            if sel:
                lines.append(sec)
                lines += [f"  {n} : {t};" for n, t in sel]
                lines.append("END_VAR")
        if spec and (starts or spec["healthy"]):       # E16b:有控制規格 → 停止條件依規格的接點極性
            lines.append(f"{out_name} := {self._run(out_name, starts, spec)};")
        elif len(bins) >= 2:
            lines.append(f"{out_name} := ({bins[0]} OR {out_name}) AND NOT {bins[1]};")
        elif bins:
            lines.append(f"{out_name} := {bins[0]};")
        lines.append(f"alarm_lamp := NOT {out_name};")
        lines += [f"{f.lower()}_1();" for f in lib]
        lines.append("END_PROGRAM")
        return "```st\n" + "\n".join(lines) + "\n```"

    @staticmethod
    def _spec(user):
        """prompt 的 CONTROL SPECIFICATION 區段 → 常數宣告與停止輸入的正常值(讓離線示範符合規格);沒有規格 → None。"""
        m = re.search(r"^CONTROL SPECIFICATION.*?(?=\n\n|\Z)", user, re.S | re.M)
        if not m:
            return None
        t, consts = m.group(0), []
        for nm, v in re.findall(r"^- (\w+) = (-?[\d.]+|TBD)\b", t, re.M):
            v = "0" if v == "TBD" else v
            consts.append(f"  {nm} : {'REAL' if '.' in v else 'INT' if abs(int(v)) < 32768 else 'DINT'} := {v};")
        consts += [f"  {nm} : TIME := {v};" for nm, v in re.findall(r"^- (\w+) : TIME := (T#\w+)", t, re.M)]
        consts += [f"  {nm} : TIME := T#0s; (* TBD: not confirmed *)" for nm in re.findall(r"^- (\w+) = TBD", t[t.find("Timeouts"):] if "Timeouts" in t else "", re.M)]
        seen, keep = set(), []
        for c in reversed(consts):                    # 逾時的 TBD 也會被設定值規則抓到 → 後面的 TIME 宣告優先
            nm = c.split(":")[0].strip().lower()
            if nm not in seen:
                seen.add(nm)
                keep.append(c)
        trips = re.findall(r"^- (\w+): (?:NO|NC) contact.*?stop / trip when \w+ = (TRUE|FALSE)", t, re.M)
        return {"consts": ["VAR CONSTANT", *reversed(keep), "END_VAR"] if keep else [],
                "healthy": {n: (f"NOT {n}" if v == "TRUE" else n) for n, v in trips}}

    @staticmethod
    def _run(out, starts, spec):
        cond = " AND ".join(spec["healthy"].values())
        run = f"({starts[0]} OR {out})" if starts else out
        return f"{run} AND {cond}" if cond else run

    @classmethod
    def _pou(cls, word, name, spec=None, user=""):
        """E8a:多 POU 工作區的單一 FUNCTION_BLOCK(自保持)/ FUNCTION(布林直通)示範。
        E16b:需求附有介面(依單元建立的工作區)→ 照介面宣告,第一個 BOOL 輸出做自保持,其他輸出維持 FALSE / 0。"""
        rows = {k: re.findall(r"^\s*(\w+) : ([^;]+);", b, re.M) for k, b in
                re.findall(r"^(VAR_INPUT|VAR_OUTPUT|VAR_IN_OUT)\n(.*?)^END_VAR", user.split("\n\nYour previous answer:")[0], re.S | re.M)}
        if word == "FUNCTION":
            body = [f"FUNCTION {name} : BOOL", "VAR_INPUT", "  a : BOOL;", "END_VAR", f"{name} := a;", "END_FUNCTION"]
        elif spec and rows.get("VAR_OUTPUT"):
            body = [f"FUNCTION_BLOCK {name}", *spec["consts"]]
            for k in ("VAR_INPUT", "VAR_OUTPUT", "VAR_IN_OUT"):
                if rows.get(k):
                    body += [k, *[f"  {n} : {t};" for n, t in rows[k]], "END_VAR"]
            starts = [n for n, t in rows.get("VAR_INPUT", []) if t.strip().upper() == "BOOL" and n not in spec["healthy"]]
            outs = [n for n, t in rows["VAR_OUTPUT"] if t.strip().upper() == "BOOL"]
            body += [f"{outs[0]} := {cls._run(outs[0], starts, spec)};"] if outs else []
            body += [f"{n} := FALSE;" for n in outs[1:]] + ["END_FUNCTION_BLOCK"]
        else:
            body = [f"FUNCTION_BLOCK {name}", "VAR_INPUT", "  start : BOOL;", "  stop : BOOL;", "END_VAR",
                    "VAR_OUTPUT", "  q : BOOL;", "END_VAR", "q := (start OR q) AND NOT stop;", "END_FUNCTION_BLOCK"]
        return "```st\n(* mock provider: offline demo, not a real LLM *)\n" + "\n".join(body) + "\n```"


PROVIDERS = {c.name: c for c in (OpenAI, Claude, Gemini, Ollama, Mock)}
PROVIDERS["gpt"] = OpenAI
PROVIDERS["anthropic"] = Claude


def get_provider(name, **kw):
    try:
        return PROVIDERS[name.lower()](**kw)
    except KeyError:
        raise STError(f"unknown provider {name!r}; choose from {sorted(set(PROVIDERS))}")


# E8a(U17):原本要求「exactly one PROGRAM」→ 允許在 PROGRAM 之前定義 FUNCTION_BLOCK / FUNCTION(多軸、多泵…重複邏輯);
# 多 POU 工作區逐一產生時,輸出規則改為單一 POU(workspace._output_rule)
OUTPUT_RULE = ("Output one complete PROGRAM ... END_PROGRAM in a single ```st code block, then nothing else.\n"
               "When logic repeats (one axis, pump or station), you may define FUNCTION_BLOCKs (or FUNCTIONs) in the same "
               "block before the PROGRAM and call them through instances or an instance array; the PROGRAM comes last "
               "and is the only PROGRAM.")

SYSTEM_PROMPT = """You are an expert IEC 61131-3 Structured Text (ST) programmer.
{output}
Rules:
- Declare every variable in VAR_INPUT / VAR_OUTPUT / VAR sections before use; never write to VAR_INPUT.
- Physical I/O from the tag table keeps its direct address: `name AT %IX0.0 : BOOL;` inside VAR (never use a bare %IX0.0 in code).
- Use VAR CONSTANT for fixed limits/setpoints (never assign to them) and VAR RETAIN for values that must survive power loss.
- Use only standard IEC types and function blocks (TON, TOF, CTU, R_TRIG, F_TRIG) unless told otherwise.
- Do not invent functions, libraries or instructions.
- Start the code with the field wiring / electrical assumptions the program relies on, one per line, exactly in this form:
  (* ASSUMPTIONS:
     - <assumption>
  *)
  Cover what applies: NO/NC wiring of push buttons and switches (what TRUE means), E-stop / safety circuit, sensor type and polarity (PNP/NPN, TRUE = detected), changeover / interlock dead time, actuator feedback, analog range and units, and anything assumed because the requirement is ambiguous. The list only documents the program as written; never change the logic because of it.
- Call every timer / edge detector / counter instance once per scan OUTSIDE IF/CASE branches, e.g. `tStep(IN := state = 10, PT := T#2s);`, then use tStep.Q inside the branch.
- Inside `CASE state OF 40:` the selector is already 40: never test `state = <other value>` there (it is always FALSE); keep the previous state in a separate variable if needed.
- Safety-related BOOL inputs (E-stop, guard, permit, clamped/locked feedback) must default to FALSE (fail-safe), never `:= TRUE`.
{portability}
{platform}"""


def build_prompt(requirement, tags_text="", vendor="iec", context=None, spec_text=None):
    """回傳 (system, user)。context 為 RAG 檢索片段列表(M6 使用);spec_text 為控制規格區段(E14,
    spec_assets.prompt_section),放在點位表之後、需求之前,並聲明以規格為準。"""
    parts = []
    if context:
        parts.append("Reference documentation (use only what is documented here):\n"
                     + "\n---\n".join(context))
    if tags_text.strip():
        parts.append("Tag table (declare these exactly):\n" + tags_text.strip())
    if spec_text and spec_text.strip():
        parts.append(spec_text.strip())
    parts.append("Requirement:\n" + requirement.strip())
    return system_prompt(vendor), "\n\n".join(parts)


def system_prompt(vendor="iec", output=None):
    """E5(U4):一般規則 + 所有平台共用的可攜性規則 + 目標 Profile 的平台規則(dialect.platform_prompt)。
    E8a:output 為輸出規則(預設 OUTPUT_RULE:一個 PROGRAM,可先定義 FB;多 POU 工作區改為單一 POU)。"""
    from .dialect import platform_prompt, portability_rules
    return SYSTEM_PROMPT.format(output=output or OUTPUT_RULE,
                                portability="\n".join(f"- {r}" for r in portability_rules()),
                                platform=platform_prompt(vendor))


_POU_HEAD = re.compile(r"^[ \t]*(?:\(\*.*?\*\)\s*)*(TYPE|VAR_GLOBAL|FUNCTION_BLOCK|FUNCTION|PROGRAM)\b", re.M | re.I)
_POU_ANY = re.compile(r"\b(TYPE|VAR_GLOBAL|FUNCTION_BLOCK|FUNCTION|PROGRAM)\b", re.I)
_POU_END = re.compile(r"\bEND_(?:PROGRAM|FUNCTION_BLOCK|FUNCTION|TYPE)\b", re.I)


_FENCE = re.compile(r"```([^\n`]*)\n(.*?)```", re.S)
_ST_TAGS = {"st", "iecst", "pascal", "structured-text", "structuredtext", "structured_text", "iec", "iec-st", "iec61131", "iec61131-3", "scl"}
_NOT_ST = {"json", "xml", "csv", "python", "yaml", "markdown", "md", "bash", "sh", "mermaid", "diff"}


def _drop_tail_comment(code):
    """註解裡夾帶 ``` 時,取到的區塊可能從註解中間開始(「…說明 *)」接 PROGRAM):去掉第一個 POU 前落單的註解尾巴。"""
    head = _POU_HEAD.search(code)
    if head and "*)" in re.sub(r"\(\*.*?\*\)", "", code[:head.start(1)], flags=re.S):
        return code[head.start(1):]
    return code


def extract_st(text, kind="program"):
    """從 LLM 回覆取出 ST 程式碼(優先 ```st 區塊,否則從第一個 POU 關鍵字到最後一個 END_xxx)。
    E8a:沒有程式碼區塊時也保留 PROGRAM 前後的 FUNCTION_BLOCK / FUNCTION / TYPE;kind 為多 POU 工作區
    要求的 POU 種類(fb / function / program),用於判斷截斷。"""
    word = {"fb": "FUNCTION_BLOCK", "function": "FUNCTION"}.get(kind, "PROGRAM")
    fences = list(_FENCE.finditer(text))  # 先依序配對所有 ``` 區塊再挑:語言標籤不在清單時(```iec、```json),不會把後面的說明文字當成程式
    if fences:
        end = re.compile(rf"\bEND_{word}\b", re.I)
        pous = [m[2] for m in fences if _POU_HEAD.search(m[2]) and m[1].strip().lower() not in _NOT_ST]
        if any(end.search(b) for b in pous):
            # 第一個 POU 區塊就完整 → 用它;FB 與 PROGRAM 分成多個區塊回答 → 合併所有含 POU 的區塊
            return _drop_tail_comment(pous[0] if end.search(pous[0]) else "\n\n".join(b.strip() for b in pous)).strip() + "\n"
        cut = re.search(rf"```[^\n`]*\n.*?^\s*{word}\s+\w+", text[fences[-1].end():], re.S | re.M | re.I)  # 最後一個區塊寫到一半就中斷
        st = [m[2] for m in fences if m[1].strip().lower() in _ST_TAGS] or [m[2] for m in fences if not m[1].strip()]
        if st and not cut:
            return st[0].strip() + "\n"
    head = _POU_HEAD.search(text) or _POU_ANY.search(text)  # 優先行首的 POU 關鍵字,否則文中任一處(舊行為)
    if head:
        ends = list(_POU_END.finditer(text, head.start(1)))
        has_main = re.search(rf"\bEND_{word}\b", text[head.start(1):], re.I)
        if ends and has_main:
            start = head.start(1)
            # E10:沒有程式碼區塊時,緊接在第一個 POU 前的 (* ASSUMPTIONS: … *) 一併保留(原本從關鍵字切,假設清單遺失)
            pre = re.search(r"\(\*(?:(?!\*\)).)*\*\)\s*$", text[:start], re.S)
            if pre and has_header(pre.group().strip()):
                start = pre.start()
            return text[start:ends[-1].end()].strip() + "\n"
    if re.search(rf"^\s*{word}\s+\w+", text, re.M | re.I):
        # 服務端沒回報截斷原因(部分 OpenAI 相容服務)時的備援判斷:有 PROGRAM 開頭、程式碼區塊沒結束、沒有 END_PROGRAM
        raise STError(f"no complete ST code found in LLM response: it has {word} but no END_{word}, "
                      f"the response was probably truncated — {TRUNCATION_HINT}")
    raise STError("no ST code found in LLM response")


def generate(provider, requirement, tags_text="", vendor="iec", context=None):
    system, user = build_prompt(requirement, tags_text, vendor, context)
    return extract_st(provider.complete(system, user))


def build_repair_prompt(user, code, issues, what="PROGRAM"):
    """把上一輪程式碼與檢查錯誤附在原 prompt 後,要求修正(what:多 POU 工作區為 FUNCTION_BLOCK 等)。"""
    errs = "\n".join(f"- {i}" for i in issues)
    return (f"{user}\n\nYour previous answer:\n```st\n{code.strip()}\n```\n"
            f"The static checker / test scenario reported these errors:\n{errs}\n"
            f"Fix all of them and output the complete corrected {what} in one ```st block.")


def _errs(issues):
    return any(i.severity == "error" for i in issues)


def to_fix(issues, asked=False):
    """這一輪要回饋給 LLM 的問題:有 error → error 和標了 feedback 的警告(F2h QA1:永遠是 FALSE 的變數 / 分支)一起;
    只剩那種警告 → 只回饋一次(asked = 已經回饋過),程式本身已通過檢查與情境,不為警告一直重寫。"""
    fix = [i for i in issues if i.severity == "error" or getattr(i, "feedback", False)]
    return fix if _errs(fix) or not asked else []


def repair_loop(attempt, user, max_rounds, on_round=None, what="PROGRAM"):
    """產生 → 檢查 → 回饋修正(generate_checked 與工作區 generate_pou 共用)。attempt(prompt) → (code, issues, …)。
    回傳 (attempt 的結果, 修正輪數)。為了警告而多修的那一輪若改壞了(到最後仍有 error,或 LLM 沒有給出程式),
    保留修正前已通過的版本,並附一則警告說明。"""
    from .checker import Issue
    res, rounds, kept, why = attempt(user), 0, None, "still fails the check or the scenario"
    if on_round:
        on_round(rounds, res[0], res[1])
    while rounds < max_rounds:
        fix = to_fix(res[1], kept is not None)
        if not fix:
            break
        if kept is None and not _errs(fix):
            kept = (rounds, res)
        try:
            res = attempt(build_repair_prompt(user, res[0], fix, what))
        except STError as e:
            if kept is None:
                raise
            why = f"failed ({e})"
            res = (res[0], [Issue("error", 0, str(e))], *res[2:])
            rounds += 1
            break
        rounds += 1
        if on_round:
            on_round(rounds, res[0], res[1])
    if kept and _errs(res[1]):
        n, res = kept
        res = (res[0], res[1] + [Issue("warning", 0, f"repair: the LLM was asked to fix the 'safety:' warnings, but the rewrite {why}; "
                                                     f"{'the first draft' if n == 0 else f'round {n}'} is kept — fix those warnings by hand")], *res[2:])
    return res, rounds


def unknown_hint(e):
    """情境用到程式沒有的變數:說明要宣告同名變數(原本只說 unknown variable,LLM 連修 3 輪都改不對)。"""
    m = re.search(r"unknown variable (\w+)", str(e))
    return f" — the test scenario sets / reads PROGRAM variables by name; declare `{m[1]}` in the PROGRAM with exactly this name" if m else ""


def _scenario_issues(code, scenario, vendor):
    """以情境在虛擬 PLC 執行,不符/執行錯誤轉成 error Issue。"""
    from .scenario import run_scenario
    try:
        fails = run_scenario(code, scenario, profile=vendor)
    except STError as e:
        return [Issue("error", 0, f"scenario could not run: {e}{unknown_hint(e)}")]
    return [Issue("error", 0, f"scenario step {f['step']}: {f['var']} expected {f['expected']!r} "
                              f"but program produced {f['actual']!r}") for f in fails]


def _missing_program(code):
    """E8a:允許先定義 FB 之後,LLM 可能只回答 FB 沒有 PROGRAM(check 會當成空的主程式而通過)→ 明確 error 回饋修正。"""
    from .parser import Parser
    from .workspace import split
    try:
        toks = Parser(code).t
    except STError:
        return []  # 詞法錯誤:交給 check
    if not any(k == "kw" and v in ("PROGRAM", "END_PROGRAM", "FUNCTION_BLOCK", "FUNCTION") for k, v, *_ in toks):
        # 只有 VAR + 敘述的片段:虛擬 PLC 可以模擬,但沒有 PROGRAM 就無法匯出到任何廠牌 → 產生時一律要完整的 PROGRAM
        return [Issue("error", 0, "the answer has no PROGRAM <name> ... END_PROGRAM wrapper; write one complete "
                                  "PROGRAM (it is required for export to the target PLC)")]
    try:
        chunks = split(code)
    except STError:
        return []  # 語法錯誤(含只寫一半的 PROGRAM / END_PROGRAM):check 已列出
    if chunks and not any(c["kind"] == "program" for c in chunks):
        got = ", ".join(f"{c['kind'].upper()} {c['name'] or ''}".strip() for c in chunks)
        return [Issue("error", 0, f"the answer has no PROGRAM ... END_PROGRAM (it only defined: {got}); "
                                  "write the PROGRAM that declares and calls these POUs")]
    return []


def generate_checked(provider, requirement, tags_text="", vendor="iec", context=None, max_rounds=3,
                     scenario=None, on_round=None, spec_text=None, extra_check=None):
    """產生 → check(+情境驗證)→ 把 error 回饋 LLM 修正,最多 max_rounds 次修正。
    scenario 為 JSON 字串/dict(見 scenario.py);靜態檢查通過後才執行情境。
    on_round(round_no, code, issues) 於每一輪(含第 0 輪)評估後呼叫,供評測記錄每輪錯誤。
    E14:spec_text 為控制規格 prompt 區段;extra_check(code) → list[Issue](例:spec.check_program 程式與規格一致),
    其 error 與 check 的 error 一樣回饋修正;標了 feedback 的警告多修一輪(repair_loop)。沒有規格但有點位表時,檢查是否照點位表宣告(tags.check_tags)。
    回傳 (code, issues, rounds);issues 為最後一輪結果(含 warning)。"""
    system, user = build_prompt(requirement, tags_text, vendor, context, spec_text)
    if extra_check is None and tags_text.strip():
        from .tags import check_tags
        extra_check = lambda code: check_tags(tags_text, code)  # noqa: E731

    def evaluate(code):
        issues = check(code, vendor) + _missing_program(code)
        if extra_check is not None and not any(i.severity == "error" and i.msg.startswith("syntax") for i in issues):
            issues = issues + list(extra_check(code))
        if scenario is not None and not any(i.severity == "error" for i in issues):
            issues = issues + _scenario_issues(code, scenario, vendor)
        return issues

    def attempt(prompt):
        code = extract_st(provider.complete(system, prompt))
        return code, evaluate(code)

    (code, issues), rounds = repair_loop(attempt, user, max_rounds, on_round)
    return code, issues, rounds
