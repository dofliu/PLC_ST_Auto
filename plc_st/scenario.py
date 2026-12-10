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

E4:`run_scenario_full` 另回傳 CASE 狀態覆蓋率(整個情境期間每個 CASE 走過哪些標籤 / ELSE,見 plc_st.coverage)。"""
import json
import math

from .coverage import report as case_report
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


def _same(a, b):
    if isinstance(a, float) or isinstance(b, float):
        if isinstance(a, bool) or isinstance(b, bool):
            return a is b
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


def run_scenario_detail(source, spec, profile=None, scan_ms=None, probe_late=False):
    """逐步結果(UI 用)。回傳 list:每步 {index, step, cycles, t_ms, set, checks:[{var, expected, actual, pass}], passed}。

    probe_late=True(評測診斷用,不影響判定):expect 不符時複製 PLC、以相同輸入多掃描 1 週期再比對,
    該 check 多一個 "late_ok"(True = 只是晚 1 個掃描週期才達到期望值)。
    執行期錯誤時拋出 STError,其 `step_index` 屬性為出錯步驟(0 起算;建立 PLC 階段為 None)。"""
    return run_scenario_full(source, spec, profile, scan_ms, probe_late)["steps"]


def run_scenario_full(source, spec, profile=None, scan_ms=None, probe_late=False):
    """{"steps": 同 run_scenario_detail, "coverage": CASE 狀態覆蓋率(E4,見 plc_st.coverage.report)}。"""
    spec = _load(spec)
    scan_ms = scan_ms or spec.get("scan_ms", 10)
    if not isinstance(scan_ms, int) or isinstance(scan_ms, bool) or scan_ms <= 0:
        raise STError("scan_ms must be a positive integer")
    plc = VirtualPLC(source, scan_ms=scan_ms, profile=profile or spec.get("profile", "iec"))
    plc.coverage = {}
    inv_all = _invariants(spec.get("invariants"), "scenario")
    out, total = [], 0
    for i, st in enumerate(spec["steps"]):
        if not isinstance(st, dict):
            raise _at(STError(f"step #{i + 1}: must be an object"), i)
        label = st.get("name", f"#{i + 1}")
        try:
            if st.get("restart") is not None:  # 斷電再上電:warm 保留 RETAIN,cold 全部回初值
                if st["restart"] not in ("warm", "cold"):
                    raise STError(f"step {label}: restart must be 'warm' or 'cold'")
                plc.restart(warm=st["restart"] == "warm")
            for n, v in (st.get("set") or {}).items():
                plc.set_input(n, v)
            if "ms" in st:
                if not isinstance(st["ms"], (int, float)) or isinstance(st["ms"], bool) or st["ms"] < 0:
                    raise STError(f"step {label}: invalid cycles/ms")
                cycles = math.ceil(st["ms"] / scan_ms)
            else:
                cycles = st.get("cycles", 1)
            if not isinstance(cycles, int) or isinstance(cycles, bool) or cycles < 0:
                raise STError(f"step {label}: invalid cycles/ms")
            invs = inv_all + _invariants(st.get("invariants"), f"step {label}")
            obs = st.get("observe") or {}
            if not isinstance(obs, dict) or not all(isinstance(v, list) and v for v in obs.values()):
                raise STError(f"step {label}: observe must map variable names to non-empty lists")
            got_vals = {n: [] for n in obs}
            checks = []
            if invs or obs:  # 逐週期檢查安全/互鎖條件、收集 observe 取樣
                seen = set()
                for c in range(cycles):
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
                for n, wants in obs.items():
                    for w in wants:
                        wv = plc.enum_literal(n, w)  # 列舉可寫名稱(E2a)
                        if not any(_same(v, wv) for v in got_vals[n]):
                            chk = {"var": f"{n}(observe)", "expected": w, "actual": got_vals[n], "pass": False}
                            if plc.enum_of(n):
                                chk["actual_text"] = [_enum_text(plc, n, v) for v in got_vals[n]]
                            checks.append(chk)
            else:
                plc.scan(cycles)
            total += cycles
            for n, want in (st.get("expect") or {}).items():
                try:
                    got = plc.get(n)
                except (STError, KeyError):
                    raise STError(f"step {label}: unknown variable {n}")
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
        out.append({"index": i, "step": label, "cycles": cycles, "t_ms": total * scan_ms,
                    "set": dict(st.get("set") or {}), "checks": checks,
                    "passed": all(c["pass"] for c in checks)})
    return {"steps": out, "coverage": case_report(plc.ast, plc.coverage)}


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
