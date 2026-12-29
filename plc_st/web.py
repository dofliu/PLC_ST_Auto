"""python -m plc_st serve [--port 8765] [--host 127.0.0.1]:stdlib http.server Web UI + JSON API(預設僅綁 127.0.0.1;Docker 用 --host 0.0.0.0)。

POST /api/{check,run,test,export,export/status,assumptions,tags,tags/export,tags/preview,hw/rack,generate,generate/stream,workspace/merge,workspace/verify,workspace/generate,spec/draft,spec/refine,spec/check,spec/edit,spec/sign,spec/assets,spec/workspace,rag/add,rag/sample,rag/search,rag/clear,sim/start,sim/step,sim/stop};
GET /api/profiles、/api/version、/api/spec/examples、/api/workspace/example[/<id>]、/api/workspace/examples、/api/rag/status、/api/rag/sample、/api/hw/catalog、/;
GET /hw/<型錄>/<檔名>:模組正視圖模型庫(E11 H0,plc_st/web/hw/,只限 .webp / .json)。
handle() 與 HTTP 分離,方便單元測試。"""
import base64
import copy
import json
import os
import platform
import re
import secrets
import select
import socket
import tempfile
import threading
import time
from collections import OrderedDict
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__
from .checker import check
from .interpreter import MAX_SCAN_MS, VirtualPLC, STError
from .dialect import prompt_rules
from .feedback import FeedbackModel, rules_of
from .llm import DEFAULT_MODELS, KEY_ENV, LLMError, UsageMeter, get_provider, generate_checked, to_fix
from .profiles import PROFILES
from .rag import VectorStore, sample_sop
from .scenario import check_shape, failures, json_safe, run_scenario_full
from .spec import spec_hash as spec_hash_of
from .tags import tags_to_var_blocks, preview_tags, validate_tags

MAX_CYCLES = 5000
MAX_BODY = 50_000_000  # 請求內容上限(位元組);UI 上傳前的檢查見 index.html 的 MAXFILE
# 提早回應(拒絕、內容太大…)之後,最多再讀掉多少剩餘內容、等多久(秒):用戶端停止傳送 / 全部加起來
DRAIN_BYTES, DRAIN_IDLE_S, DRAIN_TOTAL_S = 1_000_000_000, 5, 60
# E6 長時程批次(計時器快轉 + 只回傳有變化的週期):週期上限、回傳列數上限、單次執行時間上限
MAX_LONG_CYCLES = 10_000_000
LONG_MAX_ROWS = 20000
LONG_BUDGET_S = 30.0
MAX_SIMS = 16  # 互動模擬 session 上限(超過時淘汰最久未用的)
INDEX_HTML = os.path.join(os.path.dirname(__file__), "web", "index.html")
# E8b:隨套件安裝的多 POU 工作區範例(由 examples/workspace/ 以 tools/build_samples.py 產生,測試確認兩者一致)
WS_EXAMPLE = os.path.join(os.path.dirname(__file__), "samples", "workspace_tank.json")
# 「產生」頁多 POU 工作區「載入範例」選單(E12b):id → 套件內範例檔(第一個是 GET /api/workspace/example 的預設)
WS_EXAMPLES = {"tank": WS_EXAMPLE,
               "lift4": os.path.join(os.path.dirname(__file__), "samples", "workspace_lift4.json"),
               "geothermal": os.path.join(os.path.dirname(__file__), "samples", "workspace_geothermal.json")}
# E11 H3:機架卡片「試用:液位槽範例」(由 examples/rack/ 以 tools/build_samples.py 產生)
RACK_EXAMPLE = os.path.join(os.path.dirname(__file__), "samples", "rack_s7_1200.json")
# E16:「規格」頁的範例需求與範例規格(由 examples/spec/、examples/geothermal/ 以 tools/build_samples.py 產生)
SPEC_EXAMPLES = os.path.join(os.path.dirname(__file__), "samples", "spec_examples.json")
# E11 H0:模組正視圖模型庫(plc_st/web/hw/<型錄>/:WebP + index.json,由 tools/blender/ 產生;H3 機架視圖使用)
HW_DIR = os.path.join(os.path.dirname(__file__), "web", "hw")
_HW_PATH = re.compile(r"^/hw/([a-z0-9_]+)/([a-z0-9][a-z0-9_-]*(?:\.[a-z0-9_-]+)*\.(webp|json))$")
_HW_TYPES = {"webp": "image/webp", "json": "application/json; charset=utf-8"}


def hw_asset(path):
    """GET /hw/<型錄>/<檔名> → (內容, Content-Type);只限 .webp / .json、檔名不可含路徑,沒有這個檔案回傳 None。"""
    m = _HW_PATH.match(path.split("?", 1)[0])
    if not m:
        return None
    fp = os.path.join(HW_DIR, m.group(1), m.group(2))
    if not os.path.isfile(fp):
        return None
    with open(fp, "rb") as f:
        return f.read(), _HW_TYPES[m.group(3)]


class State:
    def __init__(self):
        self.store = VectorStore()
        self.sims = OrderedDict()       # 互動模擬 session:id → (plc, 欄位, 回授, 鎖)
        self.lock = threading.Lock()    # 保護 sims;每個 session 另有自己的鎖,同一個虛擬 PLC 不會被兩個請求同時掃描


# 所有端點共用的文字欄位:送成其他型別時指出是哪個欄位(原本是 502 + Python 的 AttributeError)
_TEXT_FIELDS = frozenset(
    "code profile csv tags_csv requirement provider model api_key base_url format addressing verified pou_kind pou_name kind name unit by "
    "date query text base64 embedder embed_model embed_api_key embed_base_url id op into".split())
_EMPTY_HINT = {"code": "程式碼是空的", "csv": "點位表是空的", "scenario": "情境是空的", "query": "沒有輸入查詢文字", "requirement": "需求是空的"}


def _clean(p):
    """請求欄位的共同檢查:null 等於沒有給;文字欄位必須是文字。內層結構(events、pous、spec、rack……)由各功能檢查。"""
    out = {k: v for k, v in p.items() if v is not None}
    for k in _TEXT_FIELDS & out.keys():
        if not isinstance(out[k], str):
            raise STError(f"field {k} must be text, got {type(out[k]).__name__}")
    return out


def _int(p, key, default, lo, hi):
    """整數欄位;空字串 = 預設值。1.0 視為 1,1.5 / "abc" / 超出範圍 → 說明可用範圍。"""
    v = p.get(key, default)
    if isinstance(v, str) and not v.strip():
        v = default
    try:
        n = int(float(v)) if not isinstance(v, bool) and float(v).is_integer() else None
    except (TypeError, ValueError, OverflowError):
        n = None
    if n is None or not lo <= n <= hi:
        raise STError(f"{key} must be an integer {lo}..{hi}, got {v!r}")
    return n


def _scan(p, default=10):
    return _int(p, "scan_ms", default, 1, MAX_SCAN_MS)


def _llm(p, default="ollama"):
    """請求的 provider 設定 → Provider。自訂 Base URL 而沒有給金鑰時拒絕:伺服器環境變數的金鑰只送到官方網址,
    否則任何能連到這個伺服器的人都能填自己的網址把金鑰要走。"""
    kw = {k: p[k] for k in ("model", "api_key", "base_url", "max_tokens") if p.get(k)}
    name = p.get("provider", default)
    _own_key_only(name, kw)
    return get_provider(name, **kw)


def _own_key_only(name, kw):
    env = KEY_ENV.get({"gpt": "openai", "anthropic": "claude"}.get(str(name).lower(), str(name).lower()))
    if env and kw.get("base_url") and not kw.get("api_key") and os.environ.get(env):
        raise STError("使用自訂 Base URL 時請在「API Key」欄填入該服務的金鑰(不需要金鑰的本機服務可填任意文字);"
                      "伺服器環境變數的金鑰只會送到官方網址")


def _issues(items):
    return [{"severity": i.severity, "line": i.line, "msg": i.msg, **({"feedback": True} if i.feedback else {})} for i in items]


def _need(p, key):
    v = p.get(key)
    if not isinstance(v, str) or not v.strip():
        raise STError(f"missing field: {key}" + (f"({_EMPTY_HINT[key]})" if key in _EMPTY_HINT else ""))
    return v


def _meta(plc, cols):
    """每個 snapshot 欄位的型別與區段(input/output/inout/local),供 UI 畫開關/燈號。"""
    out = []
    for c in cols:
        key = re.sub(r"\[[^\]]*\]", "", c.lower())
        d = plc.meta.get(key.split(".")[0]) or {}
        ed = plc.enum_of(key)  # E2a 列舉:型別顯示列舉名稱、附成員表供 UI 顯示名稱與下拉選單
        fbm = plc.member_info(c) if key not in plc.types else None  # E3a 實例陣列元素的輸出 `ax[1].busy`
        typ = ed["name"] if ed else (fbm[0] if fbm else plc.types.get(key, ""))
        out.append({"name": c, "type": typ, "section": fbm[1] if fbm else plc.section.get(key, "local"),
                    **({"fb": True} if fbm else {}),
                    **({"enum": [[n, v] for n, v in ed["values"]]} if ed else {}),
                    "addr": d.get("addr"), "const": bool(d.get("const")), "retain": bool(d.get("retain")), "global": bool(d.get("glob")),
                    "shared": [plc.names.get(k, k) for k in plc.image.peers.get(key, [])]})
    return out


def _cycles(p, default=50, limit=MAX_CYCLES):
    try:
        cycles = int(p.get("cycles", default))
    except (TypeError, ValueError, OverflowError):
        raise STError(f"cycles must be an integer 1..{limit}, got {p.get('cycles')!r}")
    if not 0 < cycles <= limit:
        hint = "; use long mode for longer runs" if limit == MAX_CYCLES else ""
        raise STError(f"cycles must be 1..{limit}{hint}")
    return cycles


def _row(plc, cols):
    snap = plc.snapshot()
    return [plc.cycles, plc.time_ms] + [snap[k] for k in cols]


_INT64 = ("LINT", "ULINT", "LWORD")


def _exact(plc, cols, rows):
    """64 位元整數超過 2^53 時改以文字傳送:瀏覽器的 JSON 數值是浮點數,原本 18446744073709551615 會顯示成 …552000。"""
    big = [k + 2 for k, c in enumerate(cols) if plc.types.get(re.sub(r"\[[^\]]*\]", "", c.lower())) in _INT64]
    for r in rows if big else ():
        for k in big:
            if isinstance(r[k], int) and abs(r[k]) > 9007199254740991:
                r[k] = str(r[k])
    return rows


def _feedback(plc, p):
    """E7:payload 的 "feedback"(規則清單,或含 feedback 的情境物件)→ 已套用初始穩態的 FeedbackModel。"""
    return FeedbackModel(plc, rules_of(p.get("feedback")), "feedback").start()


def _fb_info(fbm):
    """UI 用:被回授驅動的變數(I/O 面板不可強制)與規則摘要。"""
    return {"driven": fbm.driven_targets(), "rules": fbm.summary()} if fbm else None


def _no_driven(fbm, name, where=""):
    rule = fbm.driven(name)
    if rule:
        raise STError(f"{where}{name} is driven by feedback rule {rule!r}; it cannot be forced")


def _sim_start(p, state):
    plc = VirtualPLC(_need(p, "code"), scan_ms=_scan(p), profile=p.get("profile", "iec"))
    fbm = _feedback(plc, p)
    cols = list(plc.snapshot())
    sid = secrets.token_hex(8)
    with state.lock:
        state.sims[sid] = (plc, cols, fbm, threading.Lock())
        while len(state.sims) > MAX_SIMS:
            state.sims.popitem(last=False)
    return {"id": sid, "columns": ["cycle", "time_ms"] + cols, "meta": _meta(plc, cols), "row": _exact(plc, cols, [_row(plc, cols)])[0],
            "feedback": _fb_info(fbm)}


def _sim_get(p, state):
    sid = p.get("id")
    with state.lock:
        if sid not in state.sims:
            raise STError("simulation session not found (expired or stopped); press reset")
        state.sims.move_to_end(sid)
        return state.sims[sid]


def _sim_step(p, state):
    plc, cols, fbm, lock = _sim_get(p, state)
    with lock:                                   # 連按「執行」、執行中按斷電重啟時請求會重疊:逐一執行,狀態才不會錯亂
        return _sim_advance(p, plc, cols, fbm)


def _sim_advance(p, plc, cols, fbm):
    sets = p.get("set") or {}
    if not isinstance(sets, dict):
        raise STError("set must be an object {name: value}")
    if p.get("restart") is not None:  # 模擬斷電再上電:warm 保留 RETAIN,cold 全部回初值
        if p["restart"] not in ("warm", "cold"):
            raise STError("restart must be 'warm' or 'cold'")
        plc.restart(warm=p["restart"] == "warm")
        fbm.apply()  # E7:設備狀態不受 PLC 斷電影響
    for n, v in sets.items():
        mi = plc.member_info(n)  # E3a:FB 實例成員依 FB 內的宣告區段判斷
        if (mi[1] if mi else plc.section.get(re.sub(r"\[[^\]]*\]", "", n.lower()))) == "output":
            raise STError(f"{n} is an output; only inputs/locals can be forced")
        _no_driven(fbm, n)
        plc.set_input(n, v)
    rows = []
    for _ in range(_cycles(p, 1)):
        plc.scan(1)
        rows.append(_row(plc, cols))  # 波形取樣:這個週期讀到的輸入與產生的輸出(回授寫入在下一列出現)
        fbm.after_scan()
    return {"rows": _exact(plc, cols, rows)}


def _events(p):
    """批次輸入事件 [{cycle, name, value}] → [(週期, 名稱, 值)];值可為文字,由虛擬 PLC 依變數型別解析。"""
    evs = p.get("events", [])
    if not isinstance(evs, list) or not all(isinstance(e, dict) and isinstance(e.get("name"), str) and "value" in e for e in evs):
        raise STError('events must be a list of {"cycle": 0, "name": "start", "value": true}')
    return [(_int(e, "cycle", 0, 0, MAX_LONG_CYCLES), e["name"], e["value"]) for e in evs]


def _run(p):
    plc = VirtualPLC(_need(p, "code"), scan_ms=_scan(p), profile=p.get("profile", "iec"))
    long_mode = bool(p.get("long"))
    cycles = _cycles(p, limit=MAX_LONG_CYCLES if long_mode else MAX_CYCLES)
    events = _events(p)
    fbm = _feedback(plc, p)
    for c, n, v in events:
        _no_driven(fbm, n, f"event {c}:")
    cols = list(plc.snapshot())
    if long_mode:
        return _run_long(plc, cols, cycles, events, fbm)
    rows = []
    for cyc in range(cycles):
        for c, n, v in events:
            if c == cyc:
                plc.set_input(n, v)
        plc.scan(1)
        rows.append(_row(plc, cols))
        fbm.after_scan()
    out = {"columns": ["cycle", "time_ms"] + cols, "rows": _exact(plc, cols, rows), "meta": _meta(plc, cols)}
    if fbm:
        out["feedback"] = _fb_info(fbm)
    return out


def _run_long(plc, cols, cycles, events, fbm=None):
    """E6 長時程批次:輸入事件之間以計時器快轉執行(結果與逐週期相同),只回傳數值有變化的週期
    (變化點;第一個與最後一個週期一定列出)。超過 LONG_MAX_ROWS 列後不再記錄(truncated),
    超過 LONG_BUDGET_S 秒停止(stopped_at)。"""
    evs = sorted(events, key=lambda e: e[0])
    rows, last, ei, cyc, cur = [], None, 0, 0, None
    truncated, stopped = False, None
    t0 = time.monotonic()
    while cyc < cycles:
        while ei < len(evs) and evs[ei][0] <= cyc:
            if evs[ei][0] == cyc:
                plc.set_input(evs[ei][1], evs[ei][2])
            ei += 1
        limit = min(evs[ei][0] if ei < len(evs) else cycles, cycles) - cyc  # 到下一個事件前可連續執行的週期數
        probe = limit > 1 and plc.ff_begin()
        plc.scan(1)
        cyc += 1
        for k in (0, 1):  # 探測週期本身的變化點(例:剛套用的輸入事件),再來是快轉後(計時器 ET 欄位)
            if k:
                if fbm:  # E7:回授在取樣後寫入(下一列出現),快轉不越過下一個回授到期的週期
                    fbm.after_scan()
                skipped = plc.ff_end(fbm.limit(limit - 1) if fbm else limit - 1) if probe else 0
                if not skipped:
                    break
                cyc += skipped
            snap = plc.snapshot()
            vals = cur = [snap[c] for c in cols]
            if vals != last:
                if len(rows) < LONG_MAX_ROWS:
                    rows.append([plc.cycles, plc.time_ms] + vals)
                else:
                    truncated = True
                last = vals
        if time.monotonic() - t0 > LONG_BUDGET_S and cyc < cycles:
            stopped = cyc
            break
    if not rows or rows[-1][0] != plc.cycles:  # 最後一個週期一定列出(最終狀態;回授寫入前的取樣,同逐週期批次)
        rows.append([plc.cycles, plc.time_ms] + cur)
    info = {"cycles": plc.cycles, "time_ms": plc.time_ms, "rows": len(rows), **plc.ff_stats,
            "seconds": round(time.monotonic() - t0, 3), "truncated": truncated, "stopped_at": stopped}
    out = {"columns": ["cycle", "time_ms"] + cols, "rows": _exact(plc, cols, rows), "meta": _meta(plc, cols), "long": info}
    if fbm:
        out["feedback"] = _fb_info(fbm)
    return out


class Cancelled(Exception):
    """串流用戶端已斷線(按下停止或關閉頁面):中止後續修正輪。"""


def _generate(p, state, emit=None):
    """emit(event_dict) 若提供,於開始、每一輪完成時即送出事件(供 /api/generate/stream 串流)。"""
    spec, unit = _gen_spec(p)  # E16:控制規格(+ 單元)→ prompt 區段、點位表(未給時)、不變式、程式與規格一致、檔頭
    req = p.get("requirement") if isinstance(p.get("requirement"), str) else ""
    if unit and not req.strip():
        req = unit.get("description") or ""
    if not req.strip():
        raise STError("missing field: requirement" + ("(規格單元也沒有 description)" if spec else ""))
    pou = _pou_spec(p)
    tags = ""
    if p.get("tags_csv", "").strip():
        validate_tags(p["tags_csv"])  # U2:預覽標示錯誤(重複名稱、非法識別字…)的點位表不送 LLM
        tags = tags_to_var_blocks(p["tags_csv"])
    elif unit and unit["io"] and not pou:
        from .spec import unit_tags_csv
        text = unit_tags_csv(unit)
        validate_tags(text)
        tags = tags_to_var_blocks(text)
    max_rounds = _int(p, "max_rounds", 3, 0, 20)
    scenario = p.get("scenario") or None
    if scenario is not None:
        check_shape(scenario)  # 情境 JSON 打錯字是使用者要改的,不要送給 LLM 修正(原本會白白呼叫 1 + max_rounds 次)
    prov = _llm(p)
    ctx = state.store.context(req, _int(p, "top_k", 4, 1, 50)) if p.get("use_rag") and state.store.docs else None
    spec_text = extra_chk = None
    if spec:  # 同 CLI generate --spec(E14)
        from .spec import check_program
        from .spec_assets import invariants, merge_invariants, prompt_section, scenario_skeleton
        if unit:
            spec_text = prompt_section(spec, unit)
            if scenario is not None:
                scenario = merge_invariants(scenario, spec, unit, inline=bool(pou) and pou[0] != "program")
            elif invariants(unit) and not pou:  # 沒有情境:以規格情境骨架驗證(工作區 POU 同 generate_workspace,不自動加骨架)
                scenario = scenario_skeleton(spec, unit)
        if pou:    # E16b:工作區 POU 也做規格一致檢查(FB 的 I/O 走參數,不要求 AT 位址;主程式檢查接線)
            from .spec_assets import pou_check
            extra_chk = pou_check(spec, pou[1], unit and unit["name"])
        else:
            extra_chk = lambda code: check_program(spec, code, unit=unit["name"])  # noqa: E731
    timeline, t0 = [], [time.monotonic()]
    meter = UsageMeter(prov)  # U3a:每輪與總計 input/output tokens(服務端回報值)
    last = [meter.totals()]
    profile = p.get("profile", "iec")
    rules = prompt_rules(profile)  # U4:依 Profile 注入 system prompt 的平台規則(UI 顯示條數與內容)
    if emit:
        emit({"type": "start", "provider": prov.name, "model": prov.model, "max_rounds": max_rounds,
              "rag_passages": len(ctx or []), "profile": profile, "platform_rules": rules})
        # QA5:服務忙碌(429 / 5xx)自動重試時通知畫面;等完、重送之前再送一次(wait_s = 0),使用者已按「停止」時寫入失敗 → 不再呼叫 LLM
        prov.on_retry = lambda info: emit({"type": "retry", "round": len(timeline), **info})

    asked = []  # 只剩要回饋的警告時多修一輪,只有一次(llm.repair_loop)

    def on_round(n, code, issues):  # 每輪(含初稿)的程式碼、問題與耗時,供 UI 時間軸/差異比較
        now = time.monotonic()
        ne = sum(i.severity == "error" for i in issues)
        # more:還有要修的問題且尚未用完修正輪數 → 下一輪即將呼叫 LLM,UI 顯示「修正中」
        item = {"round": n, "code": code, "issues": _issues(issues), "errors": ne,
                "warnings": len(issues) - ne, "ms": round((now - t0[0]) * 1000), "usage": _usage_delta(meter, last),
                "retries": _retries(prov, sum(len(t["retries"]) for t in timeline)),
                "more": bool(to_fix(issues, bool(asked))) and n < max_rounds}
        if item["more"] and not ne:
            asked.append(n)
        timeline.append(item)
        if emit:
            emit({"type": "round", **item})
        t0[0] = time.monotonic()

    extra = {}
    try:
        if pou:  # E8a 多 POU 工作區:只產生一個 FB / FUNCTION / PROGRAM,已驗證 POU(verified)以介面提供
            from .workspace import generate_pou
            code, issues, rounds, sres = generate_pou(prov, pou[0], pou[1], req, p.get("verified") or "", tags, profile,
                                                      ctx, max_rounds, scenario, on_round, spec_text, extra_chk)
            extra = {"pou_kind": pou[0], "pou_name": pou[1], "scenario": _scen(sres)}
            kept = _kept(timeline, code, asked)
        else:
            code, issues, rounds = generate_checked(prov, req, tags, profile, ctx, max_rounds, scenario, on_round,
                                                    spec_text=spec_text, extra_check=extra_chk)
            kept = _kept(timeline, code, asked)
            if spec:  # 檔頭附規格的點位極性 / 安全責任(假設檢核卡、匯出檔都帶著)
                from .spec_assets import apply_header
                bare, code = code, apply_header(code, spec, unit)
                moved = code.count("\n") - bare.count("\n")   # 檔頭讓程式往下移 → 問題的行號跟著移(PR #118 審查)
                issues = [replace(i, line=i.line + moved) if i.line else i for i in issues]
                extra = {"spec": {"unit": unit["name"], "hash": spec_hash_of(spec)}}
    except Exception as e:  # 失敗(含回應被截斷)前已呼叫的 token 也已計費 → 附在錯誤事件
        e.usage = meter.totals()
        raise
    return {"code": code, "issues": _issues(issues), "rounds": rounds, "rag_passages": len(ctx or []),
            "timeline": timeline, "provider": prov.name, "model": prov.model, "usage": meter.totals(),
            "profile": profile, "platform_rules": rules, **({} if kept is None else {"kept": kept}), **extra}


def _kept(timeline, code, asked):
    """為了警告多修的一輪改壞了 → 最後採用的是哪一輪(llm.repair_loop 保留修正前的版本);採用最後一輪時傳回 None。"""
    return asked[0] if asked and (timeline[-1]["code"] != code or timeline[-1]["round"] == asked[0]) else None


def _scen(res):
    """情境結果摘要(E8a 工作區每個 POU):passed / failures / coverage;沒有情境時 None。
    E12b:另附模擬時間 t_ms(最後一步結束時)、快轉統計 fast_forward、設備回授 feedback = {rules, fires}(有規則時)。"""
    if not res:
        return None
    steps = res["steps"]
    fails = failures(steps)
    out = {"passed": not fails, "failures": fails, "steps": len(steps), "coverage": res["coverage"],
           "t_ms": steps[-1].get("t_ms", 0) if steps else 0, "fast_forward": res.get("fast_forward")}
    rules = res.get("feedback") or []
    if rules:
        out["feedback"] = {"rules": len(rules), "fires": sum(r.get("fires", 0) for r in rules)}
    return out


def _pou_spec(p):
    """/api/generate 的 pou_kind / pou_name(E8a):回傳 (kind, name) 或 None(一般單一 PROGRAM 產生)。"""
    if not p.get("pou_kind"):
        return None
    from .workspace import kind_of, pou_name_error
    kind = kind_of(p["pou_kind"])
    name = str(p.get("pou_name") or ("Main" if kind == "program" else "")).strip()
    if pou_name_error(name):
        raise STError(f"pou_name: {pou_name_error(name)}")
    return kind, name


def _ws_merge(p):
    """多 POU 合併:pous = [{name?, code}] → 合併後原始碼、check 結果、每個 POU 的種類 / 名稱 / 行號 / 介面。
    spec(E16b,選用):每個有對應 POU 的單元在檔頭附上規格的點位極性與安全責任(假設檢核卡、匯出檔都帶著)。"""
    from .workspace import interface, merge, split
    items = p.get("pous")
    if not isinstance(items, list) or not items or not all(isinstance(x, dict) for x in items):
        raise STError("pous must be a non-empty list of {name, code}")
    code = merge([(str(x.get("name") or f"POU {n}"), _need(x, "code")) for n, x in enumerate(items, 1)])
    issues, used = [], []
    if p.get("spec"):
        from .spec import check_program, spec_hash
        from .spec_assets import apply_headers, find_unit, pick_unit
        spec = _spec_in(p)
        given = {str(x.get("name") or "").lower(): str(x["unit"]).lower() for x in items if x.get("unit")}
        pairs = []                                                 # (單元, POU 名稱):工作區分頁指定的 unit 優先,否則依名稱對應
        for c in split(code):
            nm = str(c["name"] or "").lower()
            u = pick_unit(spec, given[nm]) if nm in given else find_unit(spec, nm) if nm else None   # 指定的單元已不存在 → 報錯,不悄悄略過檢查
            if u:
                pairs.append((u, c["name"]))
        code = apply_headers(code, spec, [u for u, _ in pairs])
        used = [u["name"] for u in spec["units"] if any(x is u for x, _ in pairs)]
        for u, nm in pairs:                                        # 合併後再核對一次(行號以合併後的程式為準)
            issues += [i for i in check_program(spec, code, unit=u["name"], pou=nm) if i.severity == "error" and i.msg not in {x.msg for x in issues}]
    pous = []
    for c in split(code):
        item = {"kind": c["kind"], "name": c["name"], "names": c["names"], "line": c["line"]}
        if c["kind"] in ("fb", "function"):
            item["interface"] = interface(code, c["name"])
        pous.append(item)
    out = {"code": code, "issues": _issues(check(code, p.get("profile", "iec")) + issues), "pous": pous}
    if used:
        out["spec"] = {"units": used, "hash": spec_hash(spec)}
    return out


def _ws_verify(p):
    """單一 POU 只驗證、不呼叫 LLM(E8b UI 的「使用既有程式碼」POU):kind / name / code / verified / scenario / profile
    → code(只含本 POU 與新的輔助定義)、issues、scenario 摘要、FB / FUNCTION 的介面。
    spec(+ unit,E16b):情境加上規格互鎖不變式,並檢查與規格一致(點位、設定值常數、停止輸入極性;主程式檢查接線)。"""
    from .workspace import interface, verify_pou
    kind, name = _pou_spec({"pou_kind": p.get("kind") or "fb", "pou_name": p.get("name")})
    scen, extra = p.get("scenario") or None, None
    if p.get("spec") and kind != "type":
        from .spec_assets import find_unit, merge_invariants, pick_unit, pou_check
        spec = _spec_in(p)
        unit = pick_unit(spec, p["unit"]) if p.get("unit") else find_unit(spec, name)
        extra = pou_check(spec, name, unit and unit["name"])
        if unit and scen is not None:
            scen = merge_invariants(scen, spec, unit, inline=kind != "program")
    code, issues, res = verify_pou(_need(p, "code"), kind, name, p.get("verified") or "", p.get("profile", "iec"), scen, extra)
    out = {"kind": kind, "name": name, "code": code, "issues": _issues(issues), "scenario": _scen(res)}
    if kind in ("fb", "function"):
        try:
            out["interface"] = interface(code, name)
        except STError:
            out["interface"] = None  # 語法錯誤 / 缺少目標 POU:issues 已有 error
    return out


def _ws_example(ex_id="tank"):
    """多 POU 工作區範例(套件內 samples/);未知 id → None。"""
    path = WS_EXAMPLES.get(ex_id)
    if not path:
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _ws_examples():
    """範例清單(E12b「載入範例」選單):id、名稱、說明、Profile、POU 種類 / 名稱、是否附機架組態、點位表與控制規格(E17)。"""
    out = []
    for ex_id in WS_EXAMPLES:
        ex = _ws_example(ex_id)
        out.append({"id": ex_id, "name": ex["name"], "description": ex.get("description", ""), "profile": ex.get("profile"),
                    "pous": [{"kind": p["kind"], "name": p["name"]} for p in ex["pous"]],
                    "rack": bool(ex.get("rack")), "tags": bool(ex.get("tags_csv")), "spec": bool(ex.get("spec"))})
    return out


def _ws_generate(p, state):
    """整個工作區一次產生 / 驗證(非串流):pous = [{kind, name, requirement | code, scenario}]。"""
    from .workspace import generate_workspace
    tags = ""
    if p.get("tags_csv", "").strip():
        validate_tags(p["tags_csv"])
        tags = tags_to_var_blocks(p["tags_csv"])
    pous = p.get("pous")
    if not isinstance(pous, list):
        raise STError("pous must be a non-empty list of {kind, name, requirement | code}")
    need = any(isinstance(x, dict) and not x.get("code") for x in pous or [])
    for k, x in enumerate(pous):
        if isinstance(x, dict) and x.get("scenario"):
            try:
                check_shape(x["scenario"])
            except STError as e:
                raise STError(f"pous[{k}] {x.get('name') or ''}: {e}") from None
    spec = _spec_in(p) if p.get("spec") else None
    if spec:
        from .spec import refuse_errors
        refuse_errors(spec)
    prov = _llm(p) if need else None
    top_k = _int(p, "top_k", 4, 1, 50)
    ctx = (lambda req: state.store.context(req, top_k)) if p.get("use_rag") and state.store.docs else None
    meter = UsageMeter(prov) if prov else None
    try:
        res = generate_workspace(prov, pous, tags, p.get("profile", "iec"), ctx, _int(p, "max_rounds", 3, 0, 20),
                                 spec=spec)  # E16:單元規格 → POU prompt / 不變式
    except Exception as e:
        if meter:
            e.usage = meter.totals()
        raise
    return {"ok": res["ok"], "failed": res["failed"], "code": res["code"], "issues": _issues(res["issues"]),
            "pous": [{"kind": r["kind"], "name": r["name"], "source": r["source"], "code": r["code"],
                      "rounds": r["rounds"], "issues": _issues(r["issues"]), "scenario": _scen(r["scenario"])}
                     for r in res["pous"]],
            "usage": meter.totals() if meter else None, "retries": _retries(prov)}


# ---------------------------------------------------------------- E16 控制規格(「規格」頁籤)
def _spec_in(p):
    """payload["spec"](dict 或 JSON 文字)→ load_spec 正規化(結構錯誤丟 STError)。
    只接受內容,**絕不讀伺服器上的檔案**:JSON 文字先在這裡解析成物件、單元的 tags(點位表路徑)一律拒絕後才交給 load_spec
    (原本 JSON 文字直接交給 load_spec,`tags` 可讀出伺服器任意檔案的內容,`spec` 填路徑也能探測檔案)。"""
    from .spec import load_spec
    sp = p.get("spec")
    if isinstance(sp, str) and sp.strip():
        try:
            sp = json.loads(sp)
        except (ValueError, RecursionError) as e:
            raise STError(f"spec: JSON 格式錯誤:{e}") from None
    if not isinstance(sp, dict):
        raise STError("missing field: spec(控制規格 JSON 物件)")
    if any(u.get("tags") for u in sp.get("units") or [] if isinstance(u, dict)):
        raise STError("spec: Web UI 不讀取伺服器上的點位表檔案(tags),請把點位寫進單元的 io")
    return load_spec(sp)


def _spec_out(spec, **extra):
    """規格 + 完整度檢查 + 雜湊 + 待確認問題(依單元) + 每個單元的摘要計數(UI 規格頁一次重畫)。
    plan_stale(E16b):表格改過點位後,I/O 估算 / 建議機架已過時。"""
    from .spec import spec_check, spec_hash
    from .spec_draft import ensure_ids
    from .spec_edit import plan_stale
    res = spec_check(spec)
    st, msg = res["signoff"]
    view = copy.deepcopy(spec)
    ensure_ids(view)  # 已簽核的規格不改內容(雜湊會變),沒有題號 / 題號重複時只在畫面上編號(refine 用同樣的規則)
    qs = [dict(q, unit=u["name"]) for u in view["units"] for q in u["open_questions"]]
    units = [{"name": u["name"], "pou": u.get("pou") or u["name"], "description": u.get("description", ""),
              "functions": u.get("functions") or [],
              "counts": {k: len(u[k]) for k in ("io", "setpoints", "timeouts", "sequences", "interlocks",
                                                 "safety_functions", "open_questions")}} for u in spec["units"]]
    out = {"spec": spec, "hash": spec_hash(spec), "units": units, "questions": qs, "plan_stale": plan_stale(spec),
           "check": {"percent": res["percent"], "filled": res["filled"], "total": res["total"], "issues": res["issues"],
                     "errors": sum(i["severity"] == "error" for i in res["issues"]),
                     "todo": sum(i["severity"] == "todo" for i in res["issues"]),
                     "signoff": {"state": st, "msg": msg, **(spec.get("signoff") or {})}}}
    out.update(extra)
    return out


def _spec_check(p):
    """完整度 / 簽核狀態;settle(E16b):表格已補好的欄位,對應的待確認問題自動結案。"""
    from .spec import signoff_state
    from .spec_draft import ensure_ids
    spec, notes = _spec_in(p), []
    if signoff_state(spec)[0] != "valid":
        ensure_ids(spec)  # 手寫 / 匯入的規格:沒有題號或兩個單元都有 Q1 時,回答會寫到別題
    if p.get("settle"):
        from .spec_edit import settle_questions
        spec, notes = settle_questions(spec)
    return _spec_out(spec, notes=notes)


def _spec_edit(p):
    """單元改名 / 合併 / 刪除 / 新增、重新規劃機架(E16b)。衝突與不合法名稱 → 400 + 完整說明,規格不變。"""
    from . import spec_edit as se
    spec, op, unit = _spec_in(p), p.get("op"), p.get("unit")
    if op == "rename_unit":
        spec, notes = se.rename_unit(spec, unit, p.get("name"))
    elif op == "merge_units":
        spec, notes = se.merge_units(spec, unit, _need(p, "into"))
    elif op == "delete_unit":
        spec, notes = se.delete_unit(spec, _need(p, "unit"))
    elif op == "add_unit":
        spec, notes = se.add_unit(spec, p.get("name"))
    elif op == "replan":
        spec, notes = se.replan(spec, p.get("spare"))
    else:
        raise STError(f"spec edit: 未知的 op {op!r}(rename_unit / merge_units / delete_unit / add_unit / replan)")
    spec, more = se.settle_questions(spec)
    return _spec_out(spec, notes=notes + more)


def _spec_workspace(p):
    from .spec_edit import workspace_from_spec
    return workspace_from_spec(_spec_in(p))


def _spec_provider(p):
    return _llm(p)


def _spec_draft(p):
    """需求文字 → AI 規格草稿(E15 spec_draft.draft:來源把關、自動待確認問題、建議機架)。"""
    from .spec_draft import DEFAULT_SPARE, draft
    prov = _spec_provider(p)
    meter = UsageMeter(prov)
    try:
        spec, reverted = draft(prov, _need(p, "requirement"), _int(p, "spare", DEFAULT_SPARE, 0, 200))
    except Exception as e:
        e.usage = meter.totals()
        raise
    return _spec_out(spec, reverted=reverted, applied=[], usage=meter.totals(), retries=_retries(prov), provider=prov.name, model=prov.model)


def _spec_refine(p):
    """帶入回答再整理:answers = {"Q1": "…"};use_llm 為真時也請 LLM 依回答更新(同樣經來源把關)。"""
    from .spec_draft import clean_answers, refine
    answers = p.get("answers") or {}
    if not isinstance(answers, dict):
        raise STError("answers must be an object {\"Q1\": \"…\"}")
    answers = clean_answers(answers)
    prov = _spec_provider(p) if p.get("use_llm") else None
    if not answers and prov is None:
        raise STError("spec refine: 沒有回答(至少回答一題),或勾選「也請 LLM 依回答更新規格」")
    meter = UsageMeter(prov) if prov else None
    try:
        spec, reverted, done = refine(_spec_in(p), answers, prov)
    except Exception as e:
        if meter:
            e.usage = meter.totals()
        raise
    d = spec.get("draft") or {}
    return _spec_out(spec, reverted=reverted, applied=[{"id": i, "msg": m} for i, m in done], not_applied=d.get("not_applied") or [],
                     kept=d.get("kept") or [], usage=meter.totals() if meter else None, retries=_retries(prov))


def _spec_sign(p):
    import datetime as _dt
    from .spec import sign
    date = str(p.get("date") or _dt.date.today().isoformat()).strip()
    try:
        ok = re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) and _dt.date.fromisoformat(date)
    except ValueError:
        ok = None
    if not ok:
        raise STError(f"spec sign: 日期格式應為 YYYY-MM-DD(得到 {date!r})")
    return _spec_out(sign(_spec_in(p), p.get("by"), date))


def _spec_assets(p):
    """一個單元的驗證資產:點位表 CSV、prompt 區段、情境骨架(含互鎖不變式)、檔頭、(code 時)程式與規格一致檢查;
    以及規格的建議機架(plan.rack,沒有時 None)。"""
    from .spec import check_program, unit_tags_csv
    from .spec_assets import header_block, invariants, pick_unit, prompt_section, scenario_skeleton
    from .spec_edit import requirement_text
    spec = _spec_in(p)
    unit = pick_unit(spec, p.get("unit") or None)
    out = {"unit": unit["name"], "pou": unit.get("pou") or unit["name"], "requirement": requirement_text(unit),
           "tags_csv": unit_tags_csv(unit) if unit["io"] else "", "prompt": prompt_section(spec, unit),
           "scenario": scenario_skeleton(spec, unit, _scan(p, 100)), "invariants": invariants(unit),
           "header": header_block(spec, unit), "rack": (spec.get("plan") or {}).get("rack")}
    code = p.get("code")
    if isinstance(code, str) and code.strip():
        out["program_issues"] = _issues(check_program(spec, code, unit=unit["name"]))
    return out


def _spec_examples():
    with open(SPEC_EXAMPLES, encoding="utf-8") as f:
        return json.load(f)


def _gen_spec(p):
    """/api/generate 的 spec(+ unit):回傳 (spec, unit) 或 (None, None)。"""
    if not p.get("spec"):
        return None, None
    from .spec import refuse_errors
    from .spec_assets import find_unit, pick_unit
    spec = _spec_in(p)
    if p.get("pou_kind") and not p.get("unit"):              # 工作區 POU 沒有指定單元:依名稱對應;主程式 / 輔助 FB 沒有對應單元
        unit = find_unit(spec, p.get("pou_name") or "")
    else:
        unit = pick_unit(spec, p.get("unit") or None)
    refuse_errors(spec, unit)                                # UI 也會先擋;直接呼叫 API 時同樣不把錯的規格送給 LLM
    return spec, unit


def _retries(prov, since=0):
    """QA5:自動重試的紀錄 [{"status", "wait_s"}](since:略過前幾筆,取這一輪的);沒有 LLM 時為空。"""
    return list(getattr(prov, "retry_log", None) or [])[since:]


def _usage_delta(meter, last):
    """自上一輪以來的呼叫次數與 token;該輪沒有呼叫 transport(mock)或服務端未回報用量時 tokens 為 None。"""
    now = meter.totals()
    d = {k: now[k] - last[0][k] for k in now}
    last[0] = now
    return {"calls": d["calls"], "input_tokens": d["input_tokens"], "output_tokens": d["output_tokens"],
            "reported": d["reported"] > 0}


def generate_stream(payload, state, write):
    """串流產生:每個事件以一行 JSON(NDJSON)交給 write(bytes)。
    write 丟出 OSError(用戶端斷線)時中止,不再呼叫 LLM。錯誤以 {"type":"error"} 事件回報。"""
    def emit(ev):
        try:
            write((_dumps(ev) + "\n").encode("utf-8"))
        except OSError as e:
            raise Cancelled(str(e))
    try:
        out = _generate(_clean(payload), state, emit)
        out["timeline"] = [{k: v for k, v in t.items() if k != "code"} for t in out["timeline"]]  # 程式碼已在 round 事件送過
        emit({"type": "done", **out})
    except Cancelled:
        return False
    except Exception as e:  # 與 handle() 相同的錯誤分類
        status, text = _error(e)
        try:
            emit({"type": "error", "status": status, "error": text, **_err_usage(e)})
        except Cancelled:
            return False
    return True


def _rag_store(p, state):
    """依 payload 的 embedder 取得要加入的索引:與現有索引不同時明確報錯(先清空),空索引時換成新的 embedder。"""
    if p.get("embedder", "tfidf") == "tfidf" and state.store.embedder and state.store.docs:
        raise STError("embedder 與現有索引不同,請先清空索引")
    if p.get("embedder") and p["embedder"] != "tfidf":
        from .embed import make_embedder
        spec = {k: p[k] for k in ("embed_model", "embed_api_key", "embed_base_url") if p.get(k)}
        kw = {{"embed_model": "model", "embed_api_key": "api_key", "embed_base_url": "base_url"}[k]: v for k, v in spec.items()}
        _own_key_only(p["embedder"], kw)
        emb = make_embedder(p["embedder"], **kw)
        cur = state.store.embedder.spec() if state.store.embedder else None
        if not state.store.docs or cur != emb.spec():
            if state.store.docs:
                raise STError("embedder 與現有索引不同,請先清空索引")
            state.store = VectorStore(embedder=emb)
    elif not state.store.docs and state.store.embedder:
        state.store = VectorStore()  # 空索引:回到 TF-IDF
    return state.store


def _rag_summary(state):
    """目前索引:片段總數、每份文件(依加入順序)的片段數、embedder。"""
    count = OrderedDict()
    for d in state.store.docs:
        count[d["source"]] = count.get(d["source"], 0) + 1
    emb = state.store.embedder.spec() if state.store.embedder else None
    return {"total": len(state.store.docs), "docs": [{"source": k, "chunks": v} for k, v in count.items()],
            "embedder": emb["name"] if emb else "tfidf"}


def _rag_add(p, state):
    store = _rag_store(p, state)
    name = os.path.basename(_need(p, "name"))
    ext = os.path.splitext(name)[1].lower()[:20]
    if "base64" in p:
        try:
            data = base64.b64decode(p["base64"], validate=True)
        except ValueError:
            raise STError("base64 內容不正確") from None
    else:
        data = _need(p, "text").encode("utf-8")
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "doc" + ext)
        with open(path, "wb") as f:
            f.write(data)
        before = len(store.docs)
        try:
            store.add_file(path)
        except Exception:
            del store.docs[before:]  # 讀檔 / embedding 失敗:不留下沒有向量的片段(否則之後檢索對不上)
            raise
        for doc in store.docs[before:]:
            doc["source"] = name
    return {"chunks": len(store.docs) - before, **_rag_summary(state)}


def _rag_sample_info():
    """GET:範例廠內 SOP 的說明(文件名稱與字數、範例查詢、試用需求),不改變索引。"""
    s = sample_sop()
    return {"name": s["name"], "description": s["description"], "queries": s["queries"], "demo": s["demo"],
            "docs": [{"name": d["name"], "file": d["file"], "chars": len(d["text"])} for d in s["docs"]]}


def _rag_sample_load(p, state):
    """POST:把範例廠內 SOP 加入索引(embedder 規則同 /api/rag/add)。已在索引中的同名文件略過,重複按不會重複加入。"""
    s = sample_sop()
    store = _rag_store(p, state)
    have = {d["source"] for d in store.docs}
    added, skipped = [], []
    n0 = len(store.docs)
    for d in s["docs"]:
        if d["name"] in have:
            skipped.append(d["name"])
            continue
        before = len(store.docs)
        store.add_text(d["name"], d["text"], reindex=False)
        added.append({"source": d["name"], "chunks": len(store.docs) - before})
    if added:
        try:
            store.reindex()
        except Exception:
            del store.docs[n0:]  # embedding 失敗:回到加入前
            raise
    return {"added": added, "skipped": skipped, "queries": s["queries"], **_rag_summary(state)}


def _test(p):
    """情境測試:回傳 passed、failures(相容舊版)、逐步結果 steps 與 CASE 狀態覆蓋率 coverage(E4);
    執行期錯誤回 400 並附 step(0 起算)。"""
    try:
        code = _need(p, "code")
        if p.get("pou"):  # E8a:FB / FUNCTION 單元測試(自動產生測試外殼)
            from .workspace import harness
            code = harness(code, str(p["pou"]))
        analog = None
        if p.get("rack") and not p.get("pou"):  # E11 H4:機架組態的類比量程 → 情境可寫工程值 / 斷線
            from .parser import parse
            from .rack import addressing_for, analog_map, build
            prof = p.get("profile") or None
            try:
                analog = analog_map(build(p["rack"]), parse(code), addressing_for(prof) if prof else "s7")
            except STError:
                analog = None  # 機架組態或程式有錯誤:只用情境自己的 analog(錯誤由機架卡片 / 檢查器顯示)
        res = run_scenario_full(code, _need(p, "scenario"), profile=p.get("profile") or None, analog=analog, budget_s=LONG_BUDGET_S)
    except STError as e:
        return 400, {"error": f"STError: {e}", "step": getattr(e, "step_index", None)}
    if p.get("pou"):
        from .coverage import only
        res["coverage"] = only(res["coverage"], str(p["pou"]))
    fails = failures(res["steps"])
    return 200, {"passed": not fails, "failures": fails, "steps": res["steps"], "coverage": res["coverage"],
                 "fast_forward": res["fast_forward"], "feedback": res["feedback"], "analog": res["analog"]}


def export_status(code):
    """每個匯出格式是否可匯出(不可時附原因)、輸出大小與該廠牌的方言警告。"""
    from .dialect import dialect_issues
    from .export import EXPORT_CARDS, FORMATS, export
    from .parser import parse
    try:
        parse(code)
        syntax = None
    except STError as e:
        syntax = str(e)
    out = []
    for fmt, label, vendor, prof in EXPORT_CARDS:
        item = {"format": fmt, "label": label, "vendor": vendor, "profile": prof, "ext": FORMATS[fmt][0],
                "ok": False, "size": 0, "error": None, "warnings": []}
        if syntax:
            item["error"] = f"語法錯誤:{syntax}"
        else:
            try:
                item["size"] = len(export(code, fmt))
                item["ok"] = True
            except STError as e:
                item["error"] = str(e)
            if prof:
                try:
                    item["warnings"] = [{"line": ln, "msg": m} for ln, m in dialect_issues(code, prof)]
                except STError:
                    pass
        out.append(item)
    return out


def _dumps(obj):
    try:
        return json.dumps(obj, ensure_ascii=False, allow_nan=False)
    except ValueError:
        return json.dumps(json_safe(obj), ensure_ascii=False, allow_nan=False)


def _error(e):
    """例外 → (HTTP 狀態, 訊息)。輸入造成的錯誤一律 400;結構不符(少一層、型別不對)不把 Python 的內部訊息丟給使用者。"""
    if isinstance(e, STError):
        return 400, f"{type(e).__name__ if isinstance(e, LLMError) else 'STError'}: {e}"
    if isinstance(e, RecursionError):
        return 400, "STError: 內容的巢狀層數太深,無法處理"
    if isinstance(e, (AttributeError, IndexError, KeyError, TypeError)):
        return 400, f"STError: 請求內容的結構或型別不正確({type(e).__name__}: {e})"
    if isinstance(e, (ValueError, ArithmeticError, OSError)):
        return 400, f"{type(e).__name__}: {e}"
    return 502, f"{type(e).__name__}: {e}"


def handle(method, path, payload, state):
    """回傳 (http_status, json_obj)。"""
    try:
        payload = _clean(payload)
        if method == "GET" and path == "/api/version":
            return 200, {"version": __version__, "python": platform.python_version(),
                         "default_models": {k: v for k, v in DEFAULT_MODELS.items() if k != "mock"}}
        if method == "GET" and path == "/api/profiles":
            return 200, [{"name": p.name, "overflow": p.overflow, "note": p.note} for p in PROFILES.values()]
        if method == "GET" and path == "/api/workspace/example":
            return 200, _ws_example()
        if method == "GET" and path == "/api/workspace/examples":  # E12b:「載入範例」選單
            return 200, _ws_examples()
        if method == "GET" and path.startswith("/api/workspace/example/"):  # E12b:/api/workspace/example/<id>
            ex = _ws_example(path.rsplit("/", 1)[1])
            return (200, ex) if ex else (404, {"error": f"unknown workspace example {path.rsplit('/', 1)[1]!r}; "
                                                        f"available: {', '.join(WS_EXAMPLES)}"})
        if method == "GET" and path == "/api/spec/examples":  # E16:「規格」頁範例需求 / 範例規格
            return 200, _spec_examples()
        if method == "GET" and path == "/api/rag/status":
            return 200, _rag_summary(state)
        if method == "GET" and path == "/api/rag/sample":
            return 200, _rag_sample_info()
        if method == "GET" and path == "/api/hw/catalog":  # E11 H3:機架組態下拉選單 + 示範組態(液位槽)
            from .hwcatalog import catalog_data
            with open(RACK_EXAMPLE, encoding="utf-8") as f:
                return 200, dict(catalog_data(), example=json.load(f))
        if method != "POST":
            return 404, {"error": "not found"}
        if path == "/api/check":  # rack(選用,E11 H2):機架組態 → AT 位址交叉檢查(hw: 警告)
            return 200, {"issues": _issues(check(_need(payload, "code"), payload.get("profile", "iec"),
                                                 rack=payload.get("rack") or None))}
        if path == "/api/hw/rack":  # E11 H2:機架組態 → 位址配置、組態問題、(csv)點位表交叉檢查
            from .rack import build, report, view
            rk = build(payload.get("rack") or {})
            if "code" in payload or "profile" in payload:  # E11 H3 機架視圖:+ 通道綁定的變數、程式交叉檢查、位址不一致
                code, csv_text = payload.get("code"), payload.get("csv")
                for k, v in (("code", code), ("csv", csv_text)):
                    if v is not None and not isinstance(v, str):
                        raise TypeError(f"{k} must be a string")
                return 200, view(rk, csv_text if csv_text and csv_text.strip() else None, code,
                                 payload.get("profile") or None, payload.get("addressing") or None)
            return 200, report(rk, payload.get("csv"), payload.get("addressing") or "s7")
        if path == "/api/run":
            return 200, _run(payload)
        if path == "/api/sim/start":
            return 200, _sim_start(payload, state)
        if path == "/api/sim/step":
            return 200, _sim_step(payload, state)
        if path == "/api/sim/stop":
            with state.lock:
                state.sims.pop(payload.get("id"), None)
            return 200, {"stopped": True}
        if path == "/api/test":
            return _test(payload)
        if path == "/api/export":
            from .export import export, FORMATS
            fmt = payload.get("format", "plcopen")
            return 200, {"text": export(_need(payload, "code"), fmt), "ext": FORMATS[fmt][0]}
        if path == "/api/export/status":
            code = _need(payload, "code")
            out = {"formats": export_status(code)}
            errs = 0 if any("語法錯誤" in (f["error"] or "") for f in out["formats"]) else \
                sum(i.severity == "error" for i in check(code, payload.get("profile") or "iec"))
            if errs:                                   # 能轉檔不代表能編譯:未宣告變數、型別不符等照樣會輸出
                out["check_errors"] = errs
            if payload.get("rack"):  # E11 H5:「匯出」頁「位址依機架」— 程式 AT 位址與機架交叉檢查、類比通道量程
                from .rack import build, export_summary
                try:
                    out["rack"] = export_summary(build(payload["rack"]), code, payload.get("profile") or None)
                except STError as e:
                    out["rack"] = {"error": str(e), "config": True}
            return 200, out
        if path == "/api/assumptions":  # E10(U7):現場電氣 / 接線假設清單(UI 檢核卡;key 依程式邏輯記住勾選)
            from .assumptions import summary
            code = payload.get("code") or ""
            if not isinstance(code, str):
                raise TypeError("code must be a string")
            return 200, summary(code)
        if path == "/api/tags":
            return 200, {"code": tags_to_var_blocks(_need(payload, "csv"))}
        if path == "/api/tags/export":
            import base64
            from .tagexport import export_tags
            info = {}  # E11 H5:rack(選用)→ TIA 標籤表位址依機架,info["rack"] 為配置摘要
            data, ext, warn = export_tags(_need(payload, "csv"), payload.get("format", "codesys"),
                                         payload.get("addressing") or "iec", payload.get("logix_slots"),
                                         rack=payload.get("rack") or None, info=info)
            out = {"ext": ext, "warnings": warn, "size": len(data), "rack": info.get("rack")}
            if isinstance(data, bytes):
                out["b64"] = base64.b64encode(data).decode("ascii")
            else:
                out["text"] = data
            return 200, out
        if path == "/api/tags/preview":
            return 200, preview_tags(payload.get("csv") or "", rack=payload.get("rack") or None,
                                     addressing=payload.get("addressing") or "s7")
        if path == "/api/generate":
            return 200, _generate(payload, state)
        if path == "/api/workspace/merge":
            return 200, _ws_merge(payload)
        if path == "/api/workspace/verify":
            return 200, _ws_verify(payload)
        if path == "/api/workspace/generate":
            return 200, _ws_generate(payload, state)
        if path == "/api/spec/draft":  # E16(E15 後端):需求文字 → AI 規格草稿
            return 200, _spec_draft(payload)
        if path == "/api/spec/refine":
            return 200, _spec_refine(payload)
        if path == "/api/spec/check":
            return 200, _spec_check(payload)
        if path == "/api/spec/edit":
            return 200, _spec_edit(payload)
        if path == "/api/spec/workspace":
            return 200, _spec_workspace(payload)
        if path == "/api/spec/sign":
            return 200, _spec_sign(payload)
        if path == "/api/spec/assets":
            return 200, _spec_assets(payload)
        if path == "/api/rag/add":
            return 200, _rag_add(payload, state)
        if path == "/api/rag/sample":
            return 200, _rag_sample_load(payload, state)
        if path == "/api/rag/search":
            hits = state.store.search(_need(payload, "query"), _int(payload, "top_k", 4, 1, 50))
            return 200, {"hits": [{"score": round(s, 3), "source": src, "text": t} for s, src, t in hits]}
        if path == "/api/rag/clear":
            state.store = VectorStore()
            return 200, _rag_summary(state)
        return 404, {"error": "not found"}
    except Exception as e:  # noqa: BLE001 — 伺服器不因單一請求中斷;分類見 _error
        status, text = _error(e)
        return status, {"error": text, **_err_usage(e)}


def _err_usage(e):
    """產生失敗時已消耗的 token(_generate 附在例外上);其他 API 的錯誤沒有。"""
    u = getattr(e, "usage", None)
    return {"usage": u} if u and u.get("calls") else {}


def _no_constant(name):
    raise ValueError(f"{name} is not valid JSON")


_LOOPBACK = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}


def _host_of(value):
    """Host / Origin 的主機名(去掉埠號與 IPv6 括號),小寫。"""
    v = value.strip().lower()
    if v.startswith("["):
        return v[1:].split("]", 1)[0]
    return v.rsplit(":", 1)[0] if v.count(":") == 1 else v


def refuse_reason(headers, bind_host, allowed=()):
    """Web UI 沒有登入,只服務自己的頁面:其他網站的網頁送來的請求(Origin 不同)、把別的網域指到本機的請求
    (DNS rebinding,只綁本機時檢查 Host)一律拒絕。經反向代理或轉址服務使用時以 `serve --allow-host 名稱` 放行。回傳原因或 None。"""
    allowed = {a.strip().lower() for a in allowed}
    if "*" in allowed:
        return None
    host = headers.get("Host") or ""
    name = _host_of(host)
    if bind_host in _LOOPBACK - {"0.0.0.0"} and name and name not in _LOOPBACK | allowed and not name.endswith(".localhost"):
        return f"Host {name!r} 不是本機位址"
    origin = headers.get("Origin")
    if origin:
        o = origin.split("://", 1)[-1].lower()
        if o not in {host.strip().lower(), (headers.get("X-Forwarded-Host") or "").strip().lower()} and _host_of(o) not in allowed:
            return f"請求來自其他網站({origin[:80]})"
    return None


def make_server(host="127.0.0.1", port=8765, allow_hosts=()):
    state = State()

    class H(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            if not isinstance(body, bytes):
                body = _dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _refused(self):
            why = refuse_reason(self.headers, host, allow_hosts)
            if why:
                self._early(403, f"{why},已拒絕。請直接開啟 plc-st serve 顯示的網址;經代理使用時加 --allow-host")
            return bool(why)

        def _length(self):
            """請求內容的長度(沒有內容 = 0);格式不對或負數傳回 None。"""
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return None
            return n if n >= 0 else None

        def _early(self, code, error):
            """不讀請求內容就回應。"""
            try:
                self._send(code, {"error": error})
            except OSError:  # 用戶端已經離開:沒有人要收回應,不必在主控台印出例外
                self.close_connection = True
                return
            self._drain()

        def send_error(self, code, message=None, explain=None):  # 標準函式庫自己的錯誤(不支援的方法、請求行格式錯誤…)
            super().send_error(code, message, explain)
            self._drain()

        def _drain(self):
            """QA2(ISS-20261227-01):回應之後,把還沒讀的請求內容讀掉再關閉連線。
            留著沒讀的內容就關閉,作業系統會重設連線:用戶端還在傳就得到 Broken pipe,Windows 連已經送到的回應都會丟掉。
            先關閉寫入端,讓用戶端知道回應已結束;讀取限量限時,不會被慢速或無止盡的內容占住。"""
            self.close_connection = True
            headers = getattr(self, "headers", None)  # 請求行就有錯時還沒有標頭
            left = None if headers is None or headers.get("Transfer-Encoding") else self._length()
            left = DRAIN_BYTES if left is None else min(left, DRAIN_BYTES)
            end = time.monotonic() + DRAIN_TOTAL_S
            try:
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(DRAIN_IDLE_S)
                while left > 0 and time.monotonic() < end:
                    got = len(self.rfile.read1(min(left, 1 << 16)))
                    if not got:  # 用戶端已關閉
                        break
                    left -= got
            except (OSError, ValueError):
                pass

        def _gone(self):
            """瀏覽器已關閉連線(按「停止」或關掉分頁)?不等寫入失敗才發現,省下一次修正輪的 LLM 呼叫。"""
            try:
                return bool(select.select([self.connection], [], [], 0)[0]) and self.connection.recv(1, socket.MSG_PEEK) == b""
            except (OSError, ValueError):
                return True

        def _stream(self, payload):
            # NDJSON 串流:不設 Content-Length,每個事件寫完即 flush,結束時關閉連線
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()

            def write(b):
                if self._gone():
                    raise BrokenPipeError("client closed the connection")
                self.wfile.write(b)
                self.wfile.flush()
            generate_stream(payload, state, write)

        def do_GET(self):
            if self._refused():
                return
            if self.path in ("/", "/index.html"):
                with open(INDEX_HTML, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            elif self.path.startswith("/hw/"):
                asset = hw_asset(self.path)
                if asset is None:
                    self._send(404, {"error": "not found"})
                else:
                    self._send(200, *asset)
            else:
                self._send(*handle("GET", self.path, {}, state))

        def do_POST(self):
            if self._refused():
                return
            n = self._length()
            if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():  # 分段傳送沒有長度;原本當成空的內容,訊息會變成「缺少欄位」
                return self._early(411, "請求必須附 Content-Length(不支援 Transfer-Encoding)")
            if n is None:
                return self._early(400, "invalid Content-Length")
            if n > MAX_BODY:
                size = f"{n / 1e6:.1f} MB" if n < 10**12 else "1 TB 以上"  # 標頭可以寫幾百位數,直接換算會溢位
                return self._early(413, f"內容太大:{size},上限 {MAX_BODY // 1_000_000} MB。上傳的檔案傳送時會變大約三分之一,"
                                        "單一檔案請在 37 MB 以內,或拆成幾個較小的檔案")
            try:
                payload = json.loads(self.rfile.read(n) or b"{}", parse_constant=_no_constant)
                if not isinstance(payload, dict):
                    raise ValueError
            except (ValueError, RecursionError):
                return self._send(400, {"error": "body must be a JSON object"})
            if self.path == "/api/generate/stream":
                return self._stream(payload)
            self._send(*handle("POST", self.path, payload, state))

        def log_message(self, *a):
            pass

    return ThreadingHTTPServer((host, port), H)
