"""規格 → 驗證資產與 prompt(E14 / 使用者決定 U21)。

控制規格(plc_st.spec)由人提供並簽核;本模組把規格**確定性地**轉成產生與驗證要用的東西,不經過 LLM:

- `invariants(unit)`:互鎖條件 → 情境的逐週期不變式(`{"name", "expr"}`,TBD 或語法錯誤的略過)。
- `scenario_skeleton(spec, unit)`:情境骨架(`plc-st spec scenario`)—— 不變式 + 初始步驟(BOOL 輸入設在正常值)
  + 每個啟停順序步驟 / 逾時 / 停止跳脫輸入的觸發與復歸 / 類比斷線各一步;沒有 expect 的步驟只檢查不變式,
  `todo` 欄位寫明要補什麼。骨架立即可執行(`plc-st test`),人再依順序補 set / expect。
- `assumption_lines(spec, unit)` / `apply_header(src, spec, unit)`:點位極性、斷線值、安全責任 → 程式檔頭的
  `(* ASSUMPTIONS (control spec …): … *)`,現場假設檢核卡(E10)直接列出、不再只靠 LLM 抽取;匯出時
  `export._carry_assumptions` 把它帶進 PROGRAM 本體 → 匯出檔附安全責任清單(`plc-st export --spec`)。
- `prompt_section(spec, unit)`:system prompt 之外、需求之前的「CONTROL SPECIFICATION」區段
  (`plc-st generate --spec`、工作區 `"spec"`):設定值 / 逾時用規格的名稱與數值,TBD 不得自行假設。
- `merge_invariants(scenario, spec, unit)`:既有情境加上規格的不變式(`plc-st test --spec`)。
"""
import copy
import json
import re

from .lexer import STError
from .lexer import scan
from .spec import (_expr_names, _num, check_program, check_wiring, const_value, io_role, is_trip_input, pou_names, signoff_state, spec_hash,
                   trip_value)

RESP_TEXT = {
    "safety_relay": "implemented by a certified safety relay (hardwired)",
    "safety_plc": "implemented by a certified safety PLC",
    "plc_backup": "functional backup in this PLC program (NOT safety-rated)",
}
RESP_ZH = {"safety_relay": "認證安全繼電器", "safety_plc": "認證安全 PLC", "plc_backup": "本程式功能層備援(非安全等級)"}
HEADER_MARK = "control spec"


def pick_unit(spec, unit=None):
    """規格中的單元:指定名稱(不分大小寫),或規格只有一個單元時取它。"""
    units = spec["units"]
    if unit:
        for u in units:
            if u["name"].lower() == str(unit).lower() or str(u.get("pou") or "").lower() == str(unit).lower():
                return u
        raise STError(f"spec: 找不到單元 {unit}(有:{', '.join(u['name'] for u in units)})")
    if len(units) == 1:
        return units[0]
    raise STError(f"spec: 規格有 {len(units)} 個單元,請用 --unit 指定(有:{', '.join(u['name'] for u in units)})")


def find_unit(spec, pou_name):
    """多 POU 工作區:POU 名稱 → 對應的單元(unit.pou;沒有時單元名稱或 FB_<單元>);沒有回傳 None。"""
    want = str(pou_name).lower()
    for u in spec["units"]:
        if want in [n.lower() for n in pou_names(u)]:
            return u
    return None


def pou_check(spec, name, unit=None):
    """工作區 POU 的規格檢查函式 fn(原始碼) → list[Issue](E16b):有對應單元 → 點位宣告 / 型別 / 方向、設定值常數、停止輸入極性;
    沒有對應單元(只負責接線的主程式、輔助 FB)→ 接線檢查(hardwired 輸出、雙線圈)。error 進入修正迴圈。"""
    u = pick_unit(spec, unit) if unit else find_unit(spec, name)
    if u is None:
        return lambda src: check_wiring(spec, src)
    return lambda src: check_program(spec, src, unit=u["name"], pou=name)


def _io(unit):
    return [r for r in unit["io"] if str(r.get("name") or "").strip()]


def _is_input(r):
    return str(r.get("direction") or "").upper() == "IN" or str(r.get("address") or "").upper().startswith("%I")


def _is_bool(r):
    return str(r.get("type") or "").upper() == "BOOL"


def _num_value(v):
    """fail_state 等文字 → 數字(-32768、"32767")或 None。"""
    if _num(v):
        return v
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return int(f) if f.is_integer() else f


def _secs(s):
    return f"{s:g}"


# ---------------------------------------------------------------- 不變式 / 情境
def invariants(unit):
    """互鎖 → [{"name", "expr", "source"}];TBD、空白、語法錯誤的互鎖略過(spec check 會列出)。"""
    out = []
    for k, it in enumerate(unit["interlocks"]):
        ex = str(it.get("expr") or "").strip()
        if not ex or ex.upper() == "TBD":
            continue
        try:
            _expr_names(ex)
        except STError:
            continue
        out.append({"name": str(it.get("name") or f"interlock {k + 1}"), "expr": ex, "source": "spec"})
    return out


def inline_constants(unit, expr):
    """運算式中的設定值 / 逾時名稱 → 規格的數值(TIME 寫成 T#…);有 TBD 的 → None。
    FB 的單元測試外殼與工作區主程式看不到 FB 內部的 VAR CONSTANT,不變式直接寫名稱會是 unknown variable。
    以詞法單元替換(成員存取 `x.NAME`、字串內的文字不會誤換)。"""
    vals = {}
    for key, f in (("setpoints", "value"), ("timeouts", "seconds")):
        for s in unit[key]:
            nm = str(s.get("name") or "").strip().lower()
            if nm:
                v = const_value(s, f)
                vals[nm] = None if v is None else _tlit(v) if key == "timeouts" else (f"({v})" if v < 0 else str(v))
    out, pos, prev = [], 0, ""
    toks = scan(expr)
    for k, (kind, text, a, b) in enumerate(toks):
        member = prev == "." or (k + 1 < len(toks) and toks[k + 1][1] == ".")      # `x.NAME`、`NAME.ET`:不是常數
        if kind == "id" and not member and text.lower() in vals:
            if vals[text.lower()] is None:
                return None
            out += [expr[pos:a], vals[text.lower()]]
            pos = b
        prev = text
    return "".join(out) + expr[pos:]


def local_names(unit):
    """單元的 FB 內部點位(方向 VAR / CONST / RETAIN)名稱(小寫):從 FB 外面要寫成「實例.名稱」。"""
    return {str(r["name"]).strip().lower() for r in _io(unit) if io_role(r) in ("var", "const", "retain")}


def uut_name(unit):
    """單元測試外殼的 FB 實例名稱(同 workspace.harness:`uut`,與參數同名時 uut1…)。"""
    from .workspace import _fresh
    return _fresh("uut", {str(r["name"]).strip().lower() for r in _io(unit)} | {n.lower() for n in pou_names(unit)})


def qualify_locals(unit, expr, inst):
    """互鎖引用的 FB 內部點位 `ready` → `<實例>.ready`:測試外殼與主程式只看得到 FB 的介面,直接寫名稱會是 unknown variable
    (PR #119 審查)。以詞法單元替換,成員存取與字串不受影響。"""
    names = local_names(unit)
    out, pos, prev = [], 0, ""
    for kind, text, a, b in scan(expr) if names else ():
        if kind == "id" and prev != "." and text.lower() in names:
            out += [expr[pos:a], f"{inst}.{text}"]
            pos = b
        prev = text
    return "".join(out) + expr[pos:]


def inlined_invariants(unit, prefix="", inst=None):
    """互鎖不變式(常數換成數值,給 FB 單元測試與主程式整合情境)→ (不變式清單, 略過的說明)。
    inst:FB 的實例名稱,FB 內部點位寫成 `<inst>.名稱`(預設 = 單元測試外殼的實例;"" = 單元就是程式本身,不加前綴)。"""
    out, skipped = [], []
    inst = uut_name(unit) if inst is None else inst
    for x in invariants(unit):
        ex = inline_constants(unit, x["expr"])
        if ex is None:
            skipped.append(f"互鎖「{x['name']}」引用的設定值 / 逾時還是 TBD,暫不檢查(補上數值後會自動加入)")
        else:
            out.append(dict(x, name=prefix + x["name"], expr=qualify_locals(unit, ex, inst) if inst else ex))
    return out, skipped


def normal_inputs(unit):
    """BOOL 輸入的正常值:停止 / 跳脫類 = 跳脫值的相反(NC 急停 → TRUE),其他 = FALSE(未按下)。"""
    out = {}
    for r in _io(unit):
        if not (_is_input(r) and _is_bool(r)):
            continue
        tv = trip_value(r)
        out[r["name"]] = (not tv) if (tv is not None and is_trip_input(r)) else False
    return out


def scenario_skeleton(spec, unit, scan_ms=100, inline=False):
    """規格 → 情境骨架 dict(見模組說明)。每一步都可執行;沒有 expect 的步驟只檢查不變式。
    inline:不變式中的常數換成數值(FUNCTION_BLOCK 單元測試用,見 inline_constants)。"""
    unit = pick_unit(spec, unit) if not isinstance(unit, dict) else unit
    if not isinstance(scan_ms, int) or isinstance(scan_ms, bool) or scan_ms <= 0:
        raise STError("scan_ms must be a positive integer")
    st = signoff_state(spec)
    steps = [{"name": "初始:輸入在正常狀態", "set": normal_inputs(unit), "ms": 2 * scan_ms,
              "todo": "補 expect:上電後各輸出的初始值(通常全部 FALSE)"}]
    for sq in unit["sequences"]:
        for k, text in enumerate(sq.get("steps") or [], 1):
            steps.append({"name": f"{sq.get('name') or '順序'} {k}:{text}", "set": {}, "ms": 10 * scan_ms,
                          "todo": "依此步驟填 set(操作 / 感測器)與 expect(預期輸出)"})
    for t in unit["timeouts"]:
        s = const_value(t, "seconds")
        if s is None or not 0 <= s <= 86400 * 30:       # 負數 / 離譜的秒數由 spec check 指出,不放進情境
            continue
        steps.append({"name": f"逾時 {t['name']}({_secs(s)} s)", "set": {}, "ms": int(round(s * 1000)) + 2 * scan_ms,
                      "todo": f"先在前一步讓逾時條件成立({t.get('comment') or '見規格'}),"
                              "此步 expect 逾時後的故障 / 停止輸出;長時間步驟會自動快轉(E6)"})
    normal = normal_inputs(unit)
    breaks = []  # 類比斷線放最後(斷線值會留在之後的步驟)
    for r in _io(unit):
        if not _is_input(r):
            continue
        nm = r["name"]
        tv = trip_value(r)
        if _is_bool(r) and tv is not None and is_trip_input(r):
            steps.append({"name": f"觸發 {nm}({str(r.get('contact')).upper()},{'TRUE' if tv else 'FALSE'} = 按下 / 跳脫)",
                          "set": {nm: tv}, "ms": 3 * scan_ms,
                          "todo": "先在前面的步驟讓設備運轉,再觸發;expect 被停止的輸出 = FALSE(互鎖不變式逐週期檢查)"})
            steps.append({"name": f"復歸 {nm}", "set": {nm: normal.get(nm, not tv)}, "ms": 3 * scan_ms,
                          "todo": "expect:復歸後是否需要重新按啟動(不得自行再啟動時填 FALSE)"})
        elif not _is_bool(r):
            fv = _num_value(r.get("fail_state"))
            if fv is not None:
                breaks.append({"name": f"斷線 {nm}(讀到 {fv})", "set": {nm: fv}, "ms": 3 * scan_ms,
                               "todo": "expect:故障輸出 = TRUE、相關輸出停止"})
    steps += breaks
    return {"description": f"由控制規格產生的情境骨架:單元 {unit['name']}、規格雜湊 {spec_hash(spec)}"
                           f"({'已簽核' if st[0] == 'valid' else '未簽核' if st[0] == 'unsigned' else '簽核失效'})。"
                           "不變式來自規格的互鎖條件(每個掃描週期檢查);依每步的 todo 補 set / expect 後刪除 todo。",
            "scan_ms": scan_ms, "spec": {"unit": unit["name"], "hash": spec_hash(spec)},
            "invariants": [{"name": x["name"], "expr": x["expr"]} for x in (inlined_invariants(unit)[0] if inline else invariants(unit))],
            "steps": steps}


def add_invariants(scenario, items):
    """情境(JSON 文字或 dict)加上不變式清單(**同運算式**者不重複)→ 新 dict。
    只有名稱相同、條件不同時兩個都檢查:情境裡可能是規格修改前的舊條件,略過新條件會讓不符合目前規格的程式通過(PR #116 審查)。"""
    sc = json.loads(scenario) if isinstance(scenario, str) else copy.deepcopy(scenario)
    if not isinstance(sc, dict):
        raise STError("scenario must be an object with a 'steps' list")
    have = sc.get("invariants") or []
    if not isinstance(have, list):
        raise STError("scenario: invariants must be a list")
    key = lambda t: re.sub(r"\s+", " ", re.sub(r"\s*([^\w\s])\s*", r"\1", str(t or ""))).strip().lower()  # noqa: E731
    keys = {key(x.get("expr") if isinstance(x, dict) else x) for x in have}
    names = {x.get("name") for x in have if isinstance(x, dict)}
    sc["invariants"] = list(have)
    for x in items:
        if key(x["expr"]) not in keys:
            keys.add(key(x["expr"]))
            sc["invariants"].append(dict(x, name=x["name"] + "(目前規格)") if x["name"] in names else x)
    return sc


def merge_invariants(scenario, spec, unit=None, inline=False):
    """既有情境加上規格一個單元的不變式(名稱以「規格:」開頭)→ 新 dict。inline 見 scenario_skeleton。"""
    u = pick_unit(spec, unit) if not isinstance(unit, dict) else unit
    return add_invariants(scenario, [{"name": f"規格:{x['name']}", "expr": x["expr"]} for x in (inlined_invariants(u)[0] if inline else invariants(u))])


# ---------------------------------------------------------------- 假設檢核卡 / 匯出檔頭
def assumption_lines(spec, unit):
    """點位極性、斷線值、安全責任 → 檔頭假設清單(每項一行文字)。"""
    unit = pick_unit(spec, unit) if not isinstance(unit, dict) else unit
    out = []
    for r in _io(unit):
        nm, addr = r["name"], str(r.get("address") or "").strip()
        where = f"{nm}({addr})" if addr else nm
        c = str(r.get("contact") or "").upper()
        act = str(r.get("active") or "").strip()
        fs = str(r.get("fail_state") or "").strip()
        sf = str(r.get("safety") or "").lower()
        parts = []
        if c in ("NO", "NC"):
            parts.append(f"{c} 接點")
        if act:
            parts.append(f"TRUE = {act}")
        if fs:
            parts.append(f"斷線時讀到 {fs.upper() if _is_bool(r) else fs}")
        if sf == "hardwired":
            parts.append("由安全迴路硬體處理(hardwired),程式只能讀取 / 備援" if _is_input(r)
                         else "由安全繼電器 / 安全 PLC 驅動(hardwired),本程式不得寫入")
        elif sf == "backup":
            parts.append("本程式為功能層備援(非安全等級)")
        if parts:
            out.append(f"{where}:" + ",".join(parts))
    for f in unit["safety_functions"]:
        resp = str(f.get("responsibility") or "").lower()
        who = RESP_ZH.get(resp, "責任未定(TBD)")
        io = "、".join(str(x) for x in (f.get("io") or []))
        tail = ";主控 PLC 程式只算功能層備援,不可取代" if resp in ("safety_relay", "safety_plc") else ""
        out.append(f"安全責任「{f.get('name') or '?'}」:{who}" + (f"(點位 {io})" if io else "") + tail)
    return out


def header_block(spec, unit):
    """檔頭註解 `(* ASSUMPTIONS (control spec <單元> <雜湊>): … *)`;沒有任何項目回傳 ""。"""
    from .assumptions import comment_block
    unit = pick_unit(spec, unit) if not isinstance(unit, dict) else unit
    lines = assumption_lines(spec, unit)
    if not lines:
        return ""
    st = signoff_state(spec)
    so = spec.get("signoff") or {}
    lines.append(f"控制規格 {unit['name']} 雜湊 {spec_hash(spec)}:"
                 + (f"{so.get('by')} {so.get('date')} 簽核" if st[0] == "valid" else
                    "簽核已失效" if st[0] == "stale" else "尚未簽核"))
    return comment_block(lines, header=f"ASSUMPTIONS ({HEADER_MARK} {unit['name']}; confirm on site):")


_OLD = re.compile(r"\(\*\s*ASSUMPTIONS\s*\(" + HEADER_MARK + r" (?P<u>\w+)[^)]*\):(?:(?!\*\)).)*\*\)[ \t]*\n?", re.S | re.I)


def apply_header(src, spec, unit):
    """把規格的假設 / 安全責任檔頭放在原始碼最前面;已有同一單元的規格檔頭時換成新的(冪等)。"""
    unit = pick_unit(spec, unit) if not isinstance(unit, dict) else unit
    block = header_block(spec, unit)
    rest = src
    for m in list(_OLD.finditer(src)):
        if m.group("u").lower() == unit["name"].lower():
            rest = rest.replace(m.group(0), "", 1)
    if not block:
        return rest
    return block + "\n" + rest.lstrip("\n")


# ---------------------------------------------------------------- prompt
def apply_headers(src, spec, units):
    """多個單元的合併檔:檔頭依規格順序放每個單元的假設區塊(apply_header 放在最前面 → 反向套用)。"""
    names = {u["name"] for u in units}
    for u in reversed(spec["units"]):
        if u["name"] in names:
            src = apply_header(src, spec, u)
    return src


def _tlit(s):
    ms = int(round(s * 1000))
    return f"T#{ms // 1000}s" if ms % 1000 == 0 else f"T#{ms}ms"


def prompt_section(spec, unit):
    """規格 → prompt 區段(英文指示 + 規格原文;LLM 不得自行填 TBD 數值)。"""
    unit = pick_unit(spec, unit) if not isinstance(unit, dict) else unit
    L = ["CONTROL SPECIFICATION (authoritative: follow it exactly; it overrides the requirement text. "
         "Never invent a number, polarity or responsibility that is not given here.)",
         f"Unit: {unit['name']}" + (f" (POU {unit['pou']})" if unit.get("pou") else "")
         + (f" — {unit['description']}" if unit.get("description") else "")]
    tbd = []
    if unit["setpoints"]:
        L.append("Setpoints — declare each in VAR CONSTANT with exactly this name and value:")
        for s in unit["setpoints"]:
            v = const_value(s, "value")
            if v is not None:
                extra = f", hysteresis {s['hysteresis']}" if _num(s.get("hysteresis")) else ""
                L.append(f"- {s['name']} = {v}" + (f" [{s['unit']}]" if s.get("unit") else "") + extra
                         + (f" — {s['comment']}" if s.get("comment") else ""))
            else:
                tbd.append(s["name"])
                L.append(f"- {s['name']} = TBD" + (f" [{s['unit']}]" if s.get("unit") else "")
                         + (f" — {s['comment']}" if s.get("comment") else ""))
    if unit["timeouts"]:
        L.append("Timeouts — declare each in VAR CONSTANT as a TIME with exactly this name and value:")
        for t in unit["timeouts"]:
            s = const_value(t, "seconds")
            if s is not None:
                L.append(f"- {t['name']} : TIME := {_tlit(s)}" + (f" — {t['comment']}" if t.get("comment") else ""))
            else:
                tbd.append(t["name"])
                L.append(f"- {t['name']} = TBD" + (f" — {t['comment']}" if t.get("comment") else ""))
    if tbd:
        L.append(f"TBD values ({', '.join(tbd)}): do NOT guess. Still declare the named constant with value 0 "
                 "(or T#0s) and the comment (* TBD: not confirmed *), and list it in the ASSUMPTIONS header.")
    if unit["sequences"]:
        L.append("Start / stop sequences (implement in this order):")
        for sq in unit["sequences"]:
            steps = sq.get("steps") or []
            L.append(f"- {sq.get('name') or 'sequence'}: " + " → ".join(f"({k}) {x}" for k, x in enumerate(steps, 1)))
    inv = invariants(unit)
    if inv:
        L.append("Interlocks — each BOOL expression must be TRUE at the end of EVERY scan "
                 "(they are checked automatically on the virtual PLC):")
        L += [f"- {x['name']}: {x['expr']}" for x in inv]
    pol = []
    for r in _io(unit):
        if not (_is_input(r) and _is_bool(r)):
            continue
        c = str(r.get("contact") or "").upper()
        if c not in ("NO", "NC"):
            continue
        line = f"- {r['name']}: {c} contact" + (f", TRUE = {r['active']}" if r.get("active") else "")
        if r.get("fail_state"):
            line += f", reads {str(r['fail_state']).upper()} on wire break"
        tv = trip_value(r)
        if is_trip_input(r) and tv is not None:
            line += (f" → stop / trip when {r['name']} = {'TRUE' if tv else 'FALSE'} "
                     f"(write `{'' if tv else 'NOT '}{r['name']}` in the stop condition)")
        pol.append(line)
    for r in _io(unit):
        if _is_input(r) and not _is_bool(r) and r.get("fail_state") not in (None, ""):
            pol.append(f"- {r['name']}: reads {r['fail_state']} on wire break → treat as sensor fault")
    if pol:
        L.append("I/O wiring polarity (from the signed tag table):")
        L += pol
    from .spec import analog_scales, scale_expr
    scales = analog_scales(spec)
    ana = [(r["name"], scales[a]) for r in _io(unit) for a in [str(r.get("address") or "").strip().upper()] if _is_input(r) and a in scales]
    if ana:                                                        # E17:真實 LLM 常把原始值直接和工程值設定值比較
        L.append("Analog inputs are RAW module values — convert to engineering units BEFORE comparing with any setpoint:")
        L += [f"- {nm}: raw {sc[0]:g}..{sc[1]:g} = {sc[2]:g}..{sc[3]:g} {sc[4]} → {scale_expr(nm, sc)}" for nm, sc in ana]
    hard = [r["name"] for r in _io(unit) if str(r.get("safety") or "").lower() == "hardwired" and not _is_input(r)]
    if unit["safety_functions"] or hard:
        L.append("Safety responsibility:")
        for f in unit["safety_functions"]:
            resp = str(f.get("responsibility") or "").lower()
            io = ", ".join(str(x) for x in (f.get("io") or []))
            what = RESP_TEXT.get(resp, "responsibility TBD")
            tail = ("; this program may add a functional backup only, never replace it"
                    if resp in ("safety_relay", "safety_plc") else
                    "; this program MUST read these inputs and stop the outputs" if resp == "plc_backup" else "")
            L.append(f"- {f.get('name') or '?'}" + (f" ({io})" if io else "") + f": {what}{tail}")
        if hard:
            L.append(f"- Outputs driven by the safety circuit, never write them: {', '.join(hard)}")
    qa = [q for q in unit["open_questions"] if str(q.get("answer") or "").strip()]
    open_q = [q for q in unit["open_questions"] if not str(q.get("answer") or "").strip()]
    if qa:
        L.append("Answered questions:")
        L += [f"- {q.get('question', '')} → {q['answer']}" for q in qa]
    if open_q:
        L.append("Open questions (not answered yet — do not assume an answer; list them in the ASSUMPTIONS header):")
        L += [f"- {q.get('question', '')}" for q in open_q]
    return "\n".join(L)
