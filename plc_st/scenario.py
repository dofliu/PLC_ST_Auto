"""測試情境腳本(JSON):輸入時序 + 預期輸出,於虛擬 PLC 上自動驗證。

{"scan_ms": 100, "profile": "iec",
 "steps": [{"name": "start", "set": {"start": true}, "ms": 600, "expect": {"motor": true, "t.Q": true}}]}
每個 step:(選用 "restart": "warm"|"cold" 模擬斷電再上電,warm 保留 RETAIN 變數)→ set → 掃描 cycles 次(或 ms 毫秒,向上取整,預設 1 週期)→ 比對 expect。

選用 "invariants": [{"name": "正逆轉互鎖", "expr": "NOT (fwd AND rev)"}, ...]:ST 布林運算式,
**每個掃描週期**結束後都會求值(安全/互鎖條件);step 也可有自己的 "invariants"(只在該步驟期間檢查)。
違反時該步驟多一筆 check:var 為 "⚠ 名稱",actual 為 False,另有 "cycle"(第幾個掃描週期,1 起算)。
每個不變式在每個步驟只記錄第一次違反。

step 選用 "observe": {"lamp": [true, false]}:該步驟期間(每個掃描週期結束時取樣)變數必須**出現過**清單中的每個值
(閃爍、脈波等不易以單一時間點判定的行為);未出現的值記為 var "lamp(observe)"、expected 該值、actual 實際出現過的值清單。

E4:`run_scenario_full` 另回傳 CASE 狀態覆蓋率(整個情境期間每個 CASE 走過哪些標籤 / ELSE,見 plc_st.coverage)。

E6 長時程模擬:預設啟用計時器快轉(`VirtualPLC.ff_begin/ff_end`),`"ms": 7200000` 這類步驟在狀態只剩計時器
經過時間變化的區間直接跳到下一個計時器到期前;每步結果、不變式違反週期、observe、覆蓋率與逐週期執行完全相同。
情境 `"fast_forward": false`(或 run_scenario_* 的 fast=False)改回逐週期執行。`run_scenario_full` 另回傳
`fast_forward: {"enabled", "cycles", "skipped", "jumps"}`。

E7 設備回授模型:情境頂層 `"feedback": [{"name", "when", "target", "delay", "off_delay"}, ...]`(格式見 plc_st.feedback),
每個掃描週期結束後依延遲規則改寫輸入;步驟 `"feedback": {"規則名稱": false}` 停用 / 啟用規則(模擬設備故障)。
`run_scenario_full` 另回傳 `feedback`:每條規則的狀態與觸發次數。

E11 H4 類比通道:情境頂層 `"analog": {"AI_Level": {"range": "4-20mA", "scale": [0, 100], "unit": "%"}}`(或只寫量程
`"AI_Level": "4-20mA"`;量程名稱同型錄 S7-1200,方向依 `kind` 或 AT 位址 %Q → 輸出),或由機架組態取得(`analog=`,
`plc-st test --rack`、UI 測試頁有機架組態時)。這些變數的 set 可寫 `{"eng": 50}`(工程值)、`{"mA": 12}` / `{"V": 5}`
(訊號值)、`{"raw": 13824}` 或 `"wire_break"` / `"overflow"` / `"underflow"`(斷線 / 上溢 / 下溢,也可寫中文);
數字仍是原始值。expect 可寫 `{"eng": 50, "tol": 0.5}`(容差預設額定範圍 0.5 %)、`{"mA": 12}` 或狀態字串。
換算見 plc_st.analog(數字摘自 S7-1200 系統手冊,待實機)。`run_scenario_full` 另回傳 `analog`:{變數: 量程說明}。"""
import difflib
import json
import math
import time

from .analog import SPECIALS, expect_check, raw_for, scenario_channels, value_raw
from .coverage import report as case_report
from .feedback import FeedbackModel
from .interpreter import VirtualPLC, STError, time_literal
from .parser import Parser


def _load(spec):
    if isinstance(spec, str):
        try:
            spec = json.loads(spec)
        except json.JSONDecodeError as e:
            raise STError(f"bad scenario JSON: {e}")
    if not isinstance(spec, dict) or not isinstance(spec.get("steps"), list):
        raise STError("scenario must be an object with a 'steps' list")
    return spec


TOP_KEYS = ("name", "description", "scan_ms", "profile", "invariants", "steps", "feedback", "analog", "fast_forward", "spec")
STEP_KEYS = ("name", "set", "expect", "cycles", "ms", "observe", "feedback", "restart", "invariants", "todo")


def _known(o, allowed, where):
    """未知欄位報錯:把 expect 拼成 expected、invariants 拼成 invariant 時,檢查會整個消失卻顯示 PASS。`_` 開頭的欄位是註解。"""
    for k in o:
        if k not in allowed and not k.startswith("_"):
            near = difflib.get_close_matches(k.lower(), allowed, 1)
            raise STError(f"{where}: unknown field {k!r}" + (f" (did you mean {near[0]!r}?)" if near else "")
                          + f"; allowed: {', '.join(allowed)} (a name starting with _ is a comment)")


def check_shape(spec):
    """不需要程式就能檢查的部分:JSON、步驟結構、ms / cycles、不變式語法。產生前先檢查,使用者打錯字不會耗掉 LLM 的修正輪。
    回傳解析後的 dict;錯誤丟 STError(附 step_index)。"""
    spec = _load(spec)
    _known(spec, TOP_KEYS, "scenario")
    _invariants(spec.get("invariants"), "scenario")
    for i, st in enumerate(spec["steps"]):
        try:
            if not isinstance(st, dict):
                raise STError(f"step #{i + 1}: must be an object")
            label = st.get("name", f"#{i + 1}")
            _known(st, STEP_KEYS, f"step {label}")
            for k, eg in (("set", '{"start": true}'), ("expect", '{"motor": true}'), ("observe", '{"seq": [0, 10]}')):
                if st.get(k) is not None and not isinstance(st[k], dict):
                    raise STError(f"step {label}: {k} must be an object like {eg}")
            if st.get("restart") is not None and st["restart"] not in ("warm", "cold"):
                raise STError(f"step {label}: restart must be 'warm' or 'cold'")
            ms, cyc = st.get("ms", 0), st.get("cycles", 0)
            if isinstance(ms, bool) or not isinstance(ms, (int, float)) or not 0 <= ms <= MAX_STEP_MS \
                    or isinstance(cyc, bool) or not isinstance(cyc, int) or cyc < 0:
                raise STError(f"step {label}: invalid cycles/ms")
            _invariants(st.get("invariants"), f"step {label}")
        except STError as e:
            raise _at(e, i)
    return spec


MAX_STEP_MS = 1e13  # 一步最長約 300 年;擋掉 Infinity / NaN


def _same(a, b):
    if isinstance(a, float) or isinstance(b, float):
        if isinstance(a, bool) or isinstance(b, bool):
            return a is b
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            return False
        return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)
    return a == b and isinstance(a, bool) == isinstance(b, bool)


def _invariants(items, where):
    """[{name, expr}] → [(name, expr_text, ast)];運算式語法錯誤立即報錯。"""
    out = []
    if items is None:
        return out
    if not isinstance(items, list):
        raise STError(f"{where}: invariants must be a list")
    for k, it in enumerate(items):
        if isinstance(it, str):
            it = {"expr": it}
        if not isinstance(it, dict) or not isinstance(it.get("expr"), str) or not it["expr"].strip():
            raise STError(f"{where}: invariant #{k + 1} needs an 'expr' string")
        try:
            p = Parser(it["expr"])
            ast = p.expr()
            if p.peek()[0] != "eof":
                raise STError(f"unexpected {p.peek()[1]!r}")
        except STError as e:
            raise STError(f"{where}: invariant {it.get('name') or it['expr']!r}: {e}")
        out.append((it.get("name") or it["expr"], it["expr"], ast))
    return out


def _holds(plc, ast, label, name):
    try:
        v = plc.eval(ast)
    except (STError, KeyError) as e:
        raise STError(f"step {label}: invariant {name!r}: {e}")
    if not isinstance(v, bool):
        raise STError(f"step {label}: invariant {name!r} is not BOOL (got {v!r})")
    return v


def run_scenario_detail(source, spec, profile=None, scan_ms=None, probe_late=False, fast=True):
    """逐步結果(UI 用)。回傳 list:每步 {index, step, cycles, t_ms, set, checks:[{var, expected, actual, pass}], passed}。

    probe_late=True(評測診斷用,不影響判定):expect 不符時複製 PLC、以相同輸入多掃描 1 週期再比對,
    該 check 多一個 "late_ok"(True = 只是晚 1 個掃描週期才達到期望值)。
    執行期錯誤時拋出 STError,其 `step_index` 屬性為出錯步驟(0 起算;建立 PLC 階段為 None)。"""
    return run_scenario_full(source, spec, profile, scan_ms, probe_late, fast)["steps"]


def _analog_want(want):
    """expect 的值是否為類比寫法(物件或 wire_break / overflow / underflow)。"""
    return isinstance(want, dict) or (isinstance(want, str) and
                                      (want.strip().lower() in SPECIALS or want.strip() in SPECIALS))


def json_safe(o):
    """JSON 沒有 Infinity / NaN(瀏覽器會整份解析失敗):換成同名文字,UI 顯示為 ∞ / NaN。REAL 溢位時會出現。"""
    if isinstance(o, float):
        return o if math.isfinite(o) else "NaN" if o != o else "Infinity" if o > 0 else "-Infinity"
    if isinstance(o, dict):
        return {k: json_safe(v) for k, v in o.items()}
    return [json_safe(v) for v in o] if isinstance(o, (list, tuple)) else o


def run_scenario_full(source, spec, profile=None, scan_ms=None, probe_late=False, fast=True, analog=None, budget_s=None):
    """{"steps": 同 run_scenario_detail, "coverage": CASE 狀態覆蓋率(E4,見 plc_st.coverage.report),
    "fast_forward": 快轉統計(E6), "analog": 類比通道(E11 H4)}。analog:{變數小寫: analog.Channel}(機架組態);
    budget_s:執行時間上限(秒,Web API 用),超過時報錯並附步驟。"""
    spec = check_shape(spec)
    scan_ms = scan_ms or spec.get("scan_ms", 10)
    if not isinstance(scan_ms, int) or isinstance(scan_ms, bool) or scan_ms <= 0:
        raise STError("scan_ms must be a positive integer")
    ff = spec.get("fast_forward", True)
    if not isinstance(ff, bool):
        raise STError("fast_forward must be true or false")
    ff = ff and fast
    plc = VirtualPLC(source, scan_ms=scan_ms, profile=profile or spec.get("profile", "iec"))
    plc.coverage = {}
    if budget_s:
        plc.deadline = time.monotonic() + budget_s
    inv_all = _invariants(spec.get("invariants"), "scenario")
    achs = scenario_channels(spec, plc, analog)  # E11 H4:類比通道(工程值 / 斷線 / 上溢)
    fbm = FeedbackModel(plc, spec.get("feedback"), "scenario feedback", achs).start()
    out, total = [], 0
    for i, st in enumerate(spec["steps"]):
        label = st.get("name", f"#{i + 1}")
        try:
            if st.get("restart") is not None:  # 斷電再上電:warm 保留 RETAIN,cold 全部回初值
                plc.restart(warm=st["restart"] == "warm")
                fbm.apply()  # 設備狀態不受 PLC 斷電影響
            if st.get("feedback") is not None:
                fbm.toggle(st["feedback"], f"step {label}: feedback")
            set_raw = {}
            for n, v in (st.get("set") or {}).items():
                rule = fbm.driven(n)
                if rule:
                    raise STError(f"step {label}: {n} is driven by feedback rule {rule!r}; "
                                  f'disable it first with "feedback": {{"{rule}": false}}')
                ach = achs.get(str(n).lower())
                if ach is not None:
                    raw = raw_for(value_raw(ach, v, f"step {label}: {n}"), plc.types.get(str(n).lower().split("[")[0]))
                    if raw != v:
                        set_raw[n] = raw
                    v = raw
                elif _analog_want(v) and (isinstance(v, dict) or not (
                        plc.enum_of(str(n)) or (plc.types.get(str(n).lower()) or "").upper() in ("STRING", "WSTRING"))):
                    raise STError(_no_range(label, n, v, plc, analog))  # 列舉成員 OVERFLOW、字串值照舊交給 set_input
                plc.set_input(n, v)
            cycles = math.ceil(st["ms"] / scan_ms) if "ms" in st else st.get("cycles", 1)
            invs = inv_all + _invariants(st.get("invariants"), f"step {label}")
            obs = st.get("observe") or {}
            if not isinstance(obs, dict) or not all(isinstance(v, list) and v for v in obs.values()):
                raise STError(f"step {label}: observe must map variable names to non-empty lists")
            got_vals = {n: [] for n in obs}
            checks = []
            if invs or obs or fbm:  # 逐週期檢查安全/互鎖條件、收集 observe 取樣、設備回授(E7)
                seen = set()
                c = 0
                while c < cycles:
                    # E6:探測週期的不變式 / observe 也在探測範圍內(讀取前進中計時器的 ET 就不快轉);
                    # 跳過的週期狀態與探測週期相同(只差計時器經過時間),不變式結果與取樣值也相同
                    probe = ff and cycles - c > 1 and plc.ff_begin()
                    plc.scan(1)
                    for n in obs:
                        try:
                            v = plc.get(n)
                        except (STError, KeyError):
                            raise STError(f"step {label}: unknown variable {n}")
                        if not any(_same(v, x) for x in got_vals[n]):
                            got_vals[n].append(v)
                    for name, text, ast in invs:
                        if name not in seen and not _holds(plc, ast, label, name):
                            seen.add(name)
                            checks.append({"var": "⚠ " + name, "expected": True, "actual": False, "pass": False,
                                           "cycle": total + c + 1, "expr": text})
                    if fbm:  # E7:回授規則在探測範圍內求值;快轉不越過下一個回授到期的週期
                        fbm.after_scan()
                    c += 1
                    if probe:
                        c += plc.ff_end(fbm.limit(cycles - c))
                for n, wants in obs.items():
                    for w in wants:
                        wv = plc.enum_literal(n, w)  # 列舉可寫名稱(E2a)
                        if not any(_same(v, wv) for v in got_vals[n]):
                            chk = {"var": f"{n}(observe)", "expected": w, "actual": got_vals[n], "pass": False}
                            if plc.enum_of(n):
                                chk["actual_text"] = [_enum_text(plc, n, v) for v in got_vals[n]]
                            checks.append(chk)
            else:
                plc.scan(cycles, fast=ff)
            total += cycles
            for n, want in (st.get("expect") or {}).items():
                try:
                    got = plc.get(n)
                except (STError, KeyError):
                    raise STError(f"step {label}: unknown variable {n}")
                ach = achs.get(str(n).lower())
                if ach is None and isinstance(want, dict):
                    raise STError(_no_range(label, n, want, plc, analog))
                if ach is not None and _analog_want(want):  # E11 H4:工程值 / 訊號值(容差)或斷線等狀態
                    try:
                        ok, text = expect_check(ach, want, got)
                    except STError as e:
                        raise STError(f"step {label}: {n}: {e}") from None
                    checks.append({"var": n, "expected": want, "actual": got, "actual_text": text, "pass": ok})
                    continue
                cmp = plc.enum_literal(n, want)  # 列舉:RUN / E_State#RUN(E2a)
                if isinstance(cmp, str) and "#" in cmp and isinstance(got, int) and not isinstance(got, bool):
                    try:  # 期望值可寫成 T#1s / TOD#09:30:00 / D#2026-11-30(時間日期以毫秒比對)
                        cmp = time_literal(want)
                    except STError:
                        pass
                chk = {"var": n, "expected": want, "actual": got, "pass": _same(got, cmp)}
                if plc.enum_of(n):  # 列舉變數:結果另附名稱(actual 維持整數)
                    chk["actual_text"] = _enum_text(plc, n, got)
                if probe_late and not chk["pass"]:
                    chk["late_ok"] = _late_ok(plc, n, cmp)
                checks.append(chk)
        except STError as e:
            raise _at(e, i)
        rec = {"index": i, "step": label, "cycles": cycles, "t_ms": total * scan_ms,
               "set": dict(st.get("set") or {}), "checks": checks,
               "passed": all(c["pass"] for c in checks)}
        if set_raw:  # E11 H4:工程值 / 斷線換算後實際寫入的原始值
            rec["set_raw"] = set_raw
        out.append(rec)
    return {"steps": out, "coverage": case_report(plc.ast, plc.coverage),
            "fast_forward": {"enabled": ff, "cycles": total, **plc.ff_stats}, "feedback": fbm.summary(),
            "analog": {_disp_name(plc, n): c.describe() for n, c in achs.items()}}


def _no_range(label, n, v, plc, rack):
    addr = str((plc.meta.get(str(n).lower().split("[")[0]) or {}).get("addr") or "").upper()
    why = "has no analog range" if rack is None else \
        f"({addr or 'no AT address'}) is not on an analog channel of this rack (see plc-st hw check)"
    hint = " (or run with the rack config: plc-st test --rack rack.json)" if rack is None else ""
    return (f"step {label}: {n}: {json.dumps(v, ensure_ascii=False)} is an analog value (eng / mA / V / wire_break …) "
            f'but {n} {why} — add it to the scenario: "analog": {{"{n}": {{"range": "4-20mA", '
            f'"scale": [0, 100], "unit": "%"}}}}{hint}')


def _disp_name(plc, key):
    """小寫變數鍵 → 宣告時的寫法(`ai_level` → `AI_Level`;陣列元素保留索引)。"""
    base, sep, rest = key.partition("[")
    d = (getattr(plc, "meta", {}) or {}).get(base) or {}
    return (d.get("name") or base) + sep + rest


LONG_CYCLES = 10000  # 超過這個週期數的情境 / 批次視為長時程:CLI 另印模擬時間與快轉統計


def fmt_duration(ms):
    """毫秒 → `2 h 0 min 15 s` / `8.5 s` / `300 ms`(長時程摘要用)。"""
    if ms < 1000:
        return f"{ms:g} ms"
    s = ms / 1000
    if s < 60:
        return f"{s:g} s"
    h, rem = divmod(int(round(s)), 3600)
    m, sec = divmod(rem, 60)
    return " ".join(x for x in (f"{h} h" if h else "", f"{m} min" if m or h else "", f"{sec} s") if x)


def long_run_line(ff, t_ms, secs):
    """`模擬 2 h 0 min 15 s(72,150 個掃描週期;快轉跳過 72,141 個 = 99.99%)· 耗時 0.03 s`。"""
    if not ff.get("enabled"):
        how = "逐週期執行(未快轉)"
    else:
        pct = ff["skipped"] * 100.0 / ff["cycles"] if ff["cycles"] else 0
        how = f"快轉跳過 {ff['skipped']:,} 個 = {pct:.4g}%"
    return f"模擬 {fmt_duration(t_ms)}({ff['cycles']:,} 個掃描週期;{how})· 耗時 {secs:.2f} s"


def _enum_text(plc, name, v):
    """列舉值 → 成員名稱;不是成員(無效狀態)時顯示 `7 (not a E_State value)`。"""
    ed = plc.enum_of(name)
    for vn, x in ed["values"]:
        if x == v:
            return vn
    return f"{v} (not a {ed['name']} value)"


def _late_ok(plc, name, want):
    """複製 PLC 多掃描 1 週期(輸入不變)後是否等於期望值;原 PLC 不受影響。"""
    import copy
    try:
        twin = copy.deepcopy(plc)
        twin.scan(1)
        return _same(twin.get(name), want)
    except Exception:  # noqa: BLE001 — 診斷用,失敗就視為不是「只晚 1 週期」
        return False


def _at(err, i):
    err.step_index = i
    return err


def failures(steps):
    """逐步結果 → 失敗清單。每筆: dict(step, var, expected, actual[, cycle][, actual_text])。"""
    return [dict({"step": s["step"], "var": c["var"], "expected": c["expected"], "actual": c["actual"]},
                 **({"cycle": c["cycle"]} if "cycle" in c else {}),
                 **({"actual_text": c["actual_text"]} if "actual_text" in c else {}))
            for s in steps for c in s["checks"] if not c["pass"]]


def run_scenario(source, spec, profile=None, scan_ms=None):
    """回傳失敗清單(空=全部通過)。每筆: dict(step, var, expected, actual)。"""
    return failures(run_scenario_detail(source, spec, profile, scan_ms))
