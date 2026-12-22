"""控制規格(E13 / 使用者決定 U21):產生 ST **之前**由人提供並簽核的結構化規格,以及兩種確定性檢查。

規格 JSON(`spec_version` 1):

    {"spec_version": 1, "project": "…",
     "units": [{"name": "WaterTank",            # 對應 PROGRAM / FUNCTION_BLOCK 名稱(或用 "pou" 指定)
                "description": "…",
                "io": [{"name", "type", "direction", "address", "comment",          # 與點位表 CSV 相同欄位
                        "contact": "NO|NC", "active": "TRUE 代表什麼", "fail_state": "TRUE|FALSE",
                        "safety": "none|backup|hardwired", "role": "stop"}],     # 或 "tags": "points.csv"
                "setpoints": [{"name", "value", "unit", "hysteresis", "source", "comment"}],
                "timeouts": [{"name", "seconds", "source", "comment"}],
                "sequences": [{"name", "steps": ["…", "…"]}],                    # 啟停順序(文字,E14 → 情境骨架)
                "interlocks": [{"name", "expr": "NOT (pump AND alarm_high)", "source"}],  # ST 布林運算式,每週期成立
                "safety_functions": [{"name", "description", "responsibility": "safety_relay|safety_plc|plc_backup",
                                      "io": ["estop_ok"]}],
                "open_questions": [{"id", "question", "answer"}]}],
     "signoff": {"by": "…", "date": "YYYY-MM-DD", "hash": "<spec_hash>"}}

每個數值都要記錄來源 `source`:`user`(使用者 / 業主提供)、`doc`(文件)、`tbd`(待確認)。**沒有來源的數值視為待補**
(E15 起 LLM 草稿只能找缺口與提問,不替人填數值;它填了沒有來源的數值會在這裡被標出)。

- `spec_check(spec)`:完整度(TBD 欄位、沒有數值的設定、互鎖引用不存在的點位、安全功能沒有責任歸屬、NC 輸入沒寫斷線狀態…)
  → 完整度百分比與待補清單。
- `check_program(spec, src)`:程式與規格一致(規格的 I/O 都有宣告、型別 / 位址、設定值與逾時常數一致、
  停止 / 跳脫類輸入的極性(NC 停止鈕寫成 `NOT stop` 才停機 → 馬達永遠無法啟動)、標成 hardwired 的輸出不得由程式寫入、
  責任為 plc_backup 的安全功能其輸入必須在程式中讀取)。訊息以 `spec:` 開頭,與 `check()` 的 Issue 相同格式。

極性分析刻意保守(寧可漏報不誤報),只看兩種結構:
① 自保持指派 `out := (start OR out) AND <x>`:x 是頂層 AND 條件 → 運轉需要 x 為「正常值」;
② 同一個 IF 內對同一輸出有 `:= FALSE` 與 `:= TRUE` 的閂鎖:`:= FALSE` 分支條件的頂層 OR 項 `<x>` → x 為「跳脫值」時停止。
跳脫值:NC 接點 = FALSE(按下 / 斷線),NO 接點 = TRUE。
"""
import copy
import csv
import hashlib
import io
import json
import os
import re

from .checker import Issue
from .lexer import STError
from .parser import Parser, parse
from .safety_lint import _words

SPEC_VERSION = 1
SOURCES = ("user", "doc", "tbd")
RESPONSIBILITIES = ("safety_relay", "safety_plc", "plc_backup")
SAFETY_LEVELS = ("none", "backup", "hardwired")
CONTACTS = ("NO", "NC")
_STOP_WORDS = {"stop", "estop", "emg", "emergency", "trip", "kill"}
IO_FIELDS = ("name", "type", "direction", "init", "comment", "address", "contact", "active", "fail_state", "safety")


# ---------------------------------------------------------------- 載入 / 雜湊 / 簽核
def load_spec(path_or_text, base_dir=None):
    """讀規格(檔案路徑、JSON 文字或 dict)→ 正規化後的 dict;`tags` 指向 CSV 時讀入成 io 列。結構錯誤丟 STError。"""
    if isinstance(path_or_text, dict):
        spec = copy.deepcopy(path_or_text)
    else:
        text = path_or_text
        if not text.lstrip().startswith(("{", "[")):
            base_dir = base_dir or os.path.dirname(os.path.abspath(text))
            with open(text, encoding="utf-8-sig") as f:
                text = f.read()
        try:
            spec = json.loads(text)
        except json.JSONDecodeError as e:
            raise STError(f"spec: JSON 格式錯誤:{e}") from None
    if not isinstance(spec, dict):
        raise STError("spec: 最上層必須是 JSON 物件")
    if spec.get("spec_version", SPEC_VERSION) != SPEC_VERSION:
        raise STError(f"spec: 不支援的 spec_version {spec.get('spec_version')!r}(目前 {SPEC_VERSION})")
    units = spec.get("units")
    if not isinstance(units, list) or not units:
        raise STError("spec: 需要 units 清單(至少一個單元)")
    for k, u in enumerate(units):
        if not isinstance(u, dict) or not u.get("name"):
            raise STError(f"spec: units[{k}] 需要 name")
        for key in ("io", "setpoints", "timeouts", "sequences", "interlocks", "safety_functions", "open_questions"):
            v = u.setdefault(key, [])
            if not isinstance(v, list):
                raise STError(f"spec: 單元 {u['name']} 的 {key} 必須是清單")
            for j, it in enumerate(v):
                if not isinstance(it, dict):
                    raise STError(f"spec: 單元 {u['name']} 的 {key}[{j}] 必須是物件")
        if u.get("tags") and not u["io"]:
            p = u["tags"]
            if base_dir and not os.path.isabs(p):
                p = os.path.join(base_dir, p)
            with open(p, encoding="utf-8-sig") as f:
                u["io"] = [{k2: v2 for k2, v2 in r.items() if k2} for r in csv.DictReader(f)]
    return spec


def _canon(v):
    """雜湊用正規化:整數值的浮點數(32.0)與整數(32)視為相同 —— Web UI 的 JSON 來回(JavaScript 沒有 32.0)不改變雜湊。"""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: _canon(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_canon(x) for x in v]
    return v


def spec_hash(spec):
    """規格內容雜湊(不含 signoff);鍵排序後的 JSON → sha256 前 16 碼。規格任何內容改變,雜湊就改變、簽核失效。
    E16:整數值的浮點數先轉整數(見 _canon),同一份規格經過 Web UI 來回雜湊不變。"""
    body = _canon({k: v for k, v in spec.items() if k != "signoff"})
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def sign(spec, by, date):
    """回傳加上簽核的新規格 dict(signoff.hash = 目前內容雜湊)。"""
    if not by or not str(by).strip():
        raise STError("spec sign: 需要簽核人姓名(--by)")
    out = copy.deepcopy(spec)
    out["signoff"] = {"by": str(by).strip(), "date": date, "hash": spec_hash(spec)}
    return out


def signoff_state(spec):
    """("unsigned" | "valid" | "stale", 說明)。"""
    so = spec.get("signoff")
    if not so or not isinstance(so, dict) or not so.get("hash"):
        return "unsigned", "規格尚未簽核"
    if so["hash"] != spec_hash(spec):
        return "stale", f"簽核失效:規格在 {so.get('by', '?')} {so.get('date', '')} 簽核後已改變(雜湊 {so['hash']} → {spec_hash(spec)})"
    return "valid", f"{so.get('by', '?')} 於 {so.get('date', '')} 簽核(雜湊 {so['hash']})"


# ---------------------------------------------------------------- 點位表
def unit_tags_csv(unit):
    """單元的 io → 點位表 CSV 文字(含選用的極性欄位),可直接給 `tags` / 產生流程使用。"""
    cols = [c for c in IO_FIELDS if c in ("name", "type", "direction", "init", "comment", "address")
            or any(str(r.get(c) or "").strip() for r in unit["io"])]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in unit["io"]:
        w.writerow([str(r.get(c) if r.get(c) is not None else "") for c in cols])
    return buf.getvalue()


def is_trip_input(r):
    """停止 / 跳脫類輸入:role=stop、safety 為 backup/hardwired,或名稱含 stop / estop / emg…(需知道接點型式才判斷極性)。"""
    if str(r.get("role") or "").lower() == "stop":
        return True
    if str(r.get("safety") or "none").lower() in ("backup", "hardwired"):
        return True
    ws = _words(r.get("name") or "")
    return bool(set(ws) & _STOP_WORDS or {a + b for a, b in zip(ws, ws[1:])} & _STOP_WORDS)


def trip_value(r):
    """跳脫值(按下 / 觸發 / 斷線時讀到的值):NC → False、NO → True;沒有接點型式 → None。"""
    c = str(r.get("contact") or "").upper()
    return {"NC": False, "NO": True}.get(c)


# ---------------------------------------------------------------- 完整度檢查
def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _expr_names(expr_text):
    """解析 ST 布林運算式,回傳引用的變數名稱(小寫,取最外層名稱);語法錯誤丟 STError。"""
    p = Parser(expr_text)
    e = p.expr()
    if p.peek()[0] != "eof":
        raise STError(f"運算式後面有多餘的內容 {p.peek()[1]!r}")
    names = set()

    def walk(n):
        if isinstance(n, tuple):
            if n and n[0] == "var":
                names.add(n[1].lower())
                return
            if n and n[0] == "func":
                for a in n[2]:
                    walk(a[2])
                return
            for x in n[1:]:
                walk(x)
        elif isinstance(n, list):
            for x in n:
                walk(x)
    walk(e)
    return names


def spec_check(spec):
    """完整度檢查。回傳 {"percent", "filled", "total", "issues": [{severity, unit, item, msg}], "signoff": (狀態, 說明)}。
    severity:error = 規格本身有錯(引用不存在的點位、欄位值不合法);todo = 待補(TBD、沒有數值 / 來源、待確認問題);
    info = 提醒。"""
    issues, cnt = [], {"filled": 0, "total": 0}

    def add(sev, unit, item, msg):
        issues.append({"severity": sev, "unit": unit, "item": item, "msg": msg})

    def need(ok, unit, item, msg):
        cnt["total"] += 1
        if ok:
            cnt["filled"] += 1
        else:
            add("todo", unit, item, msg)

    def sourced(entry, unit, item, has_value):
        src = str(entry.get("source") or "").lower()
        if src and src not in SOURCES:
            add("error", unit, item, f"source {entry.get('source')!r} 應為 user / doc / tbd")
        if not has_value or src == "tbd":
            need(False, unit, item, "數值待確認(TBD)")
        elif not src:
            need(False, unit, item, "有數值但沒有來源(source:user / doc);沒有來源的數值不可直接採用")
        else:
            need(True, unit, item, "")

    for u in spec["units"]:
        un = u["name"]
        io_names = {}
        for k, r in enumerate(u["io"]):
            nm = str(r.get("name") or "").strip()
            item = f"io {nm or '#' + str(k + 1)}"
            if not nm:
                add("error", un, item, "點位缺少 name")
                continue
            if nm.lower() in io_names:
                add("error", un, item, "點位名稱重複")
            io_names[nm.lower()] = r
            need(bool(str(r.get("type") or "").strip()), un, item, "缺少型別 type")
            d = str(r.get("direction") or "").upper()
            need(d in ("IN", "OUT", "INOUT", "VAR", "CONST", "RETAIN"), un, item, "缺少或不合法的 direction(IN / OUT …)")
            is_in = d == "IN" or str(r.get("address") or "").upper().startswith("%I")
            is_bool = str(r.get("type") or "").upper() == "BOOL"
            c = str(r.get("contact") or "").upper()
            if c and c not in CONTACTS:
                add("error", un, item, f"contact {r.get('contact')!r} 應為 NO / NC")
            fs = str(r.get("fail_state") or "").upper()
            if fs and is_bool and fs not in ("TRUE", "FALSE"):
                add("error", un, item, f"fail_state {r.get('fail_state')!r} 應為 TRUE / FALSE(斷線時讀到的值)")
            sf = str(r.get("safety") or "").lower()
            if sf and sf not in SAFETY_LEVELS:
                add("error", un, item, f"safety {r.get('safety')!r} 應為 none / backup / hardwired")
            if is_in and is_bool:
                need(c in CONTACTS, un, item, "BOOL 輸入沒有接點型式 contact(NO / NC)")
                need(bool(str(r.get("active") or "").strip()), un, item, "沒有寫 TRUE 代表什麼(active)")
                if c == "NC":
                    need(fs in ("TRUE", "FALSE"), un, item, "NC 輸入沒有寫斷線時讀到的值(fail_state,通常為 FALSE)")
                    if fs == "TRUE":
                        add("info", un, item, "NC 接點斷線時一般讀到 FALSE;fail_state 寫 TRUE 請再確認接線")
                if is_trip_input(r) and not sf:
                    need(False, un, item, "停止 / 跳脫類輸入沒有安全等級 safety(none / backup / hardwired)")
        consts = {}
        for kind, key in (("setpoints", "value"), ("timeouts", "seconds")):
            for k, s in enumerate(u[kind]):
                nm = str(s.get("name") or "").strip()
                item = f"{kind[:-1]} {nm or '#' + str(k + 1)}"
                if not nm:
                    add("error", un, item, "缺少 name(程式中的常數名稱)")
                    continue
                consts[nm.lower()] = s
                v = s.get(key)
                if v is not None and not _num(v) and str(v).upper() != "TBD":
                    add("error", un, item, f"{key} 應為數字或 \"TBD\"(得到 {v!r})")
                sourced(s, un, item, _num(v))
                if kind == "setpoints":
                    need(bool(str(s.get("unit") or "").strip()), un, item, "設定值沒有單位 unit")
                    if "hysteresis" in s:
                        h = s.get("hysteresis")
                        need(_num(h), un, item + " 回差", "回差 hysteresis 待確認")
        known = set(io_names) | set(consts)
        for k, it in enumerate(u["interlocks"]):
            item = f"interlock {it.get('name') or '#' + str(k + 1)}"
            ex = str(it.get("expr") or "").strip()
            if not ex or ex.upper() == "TBD":
                need(False, un, item, "互鎖條件待寫成 ST 布林運算式(expr)")
                continue
            try:
                refs = _expr_names(ex)
            except STError as e:
                add("error", un, item, f"互鎖運算式語法錯誤:{e}")
                continue
            bad = sorted(refs - known)
            if bad:
                add("error", un, item, f"互鎖引用不存在的點位 / 常數:{', '.join(bad)}")
            sourced(it, un, item, True)
        for k, sq in enumerate(u["sequences"]):
            item = f"sequence {sq.get('name') or '#' + str(k + 1)}"
            steps = sq.get("steps")
            need(isinstance(steps, list) and len(steps) > 0, un, item, "啟停順序沒有步驟 steps")
        for k, f in enumerate(u["safety_functions"]):
            item = f"safety {f.get('name') or '#' + str(k + 1)}"
            resp = str(f.get("responsibility") or "").lower()
            if resp and resp not in RESPONSIBILITIES + ("tbd",):
                add("error", un, item, f"responsibility {f.get('responsibility')!r} 應為 safety_relay / safety_plc / plc_backup")
            need(resp in RESPONSIBILITIES, un, item, "安全功能沒有責任歸屬(safety_relay / safety_plc / plc_backup)")
            for nm in f.get("io") or []:
                if str(nm).lower() not in io_names:
                    add("error", un, item, f"安全功能引用不存在的點位 {nm}")
            if resp in ("safety_relay", "safety_plc"):
                add("info", un, item, "由認證安全裝置實作;主控 PLC 程式只能是功能層備援,不可取代")
        for k, q in enumerate(u["open_questions"]):
            item = f"question {q.get('id') or '#' + str(k + 1)}"
            ans = q.get("answer")
            need(ans is not None and str(ans).strip() != "", un, item, f"待確認:{q.get('question', '')}")
    st = signoff_state(spec)
    if st[0] != "valid":
        add("info" if st[0] == "unsigned" else "warning", "", "signoff", st[1])
    tot = cnt["total"] or 1
    return {"percent": round(100 * cnt["filled"] / tot, 1), "filled": cnt["filled"], "total": cnt["total"],
            "issues": issues, "signoff": st}


def format_spec_check(res):
    lines = [f"完整度 {res['percent']}%({res['filled']}/{res['total']})· 簽核:{res['signoff'][1]}"]
    tags = {"error": "error", "todo": "待補", "warning": "warning", "info": "info"}
    for it in res["issues"]:
        where = f"[{it['unit']}] " if it["unit"] else ""
        lines.append(f"{tags[it['severity']]}: {where}{it['item']}: {it['msg']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- 程式與規格一致
def _lit_value(n):
    """初值 AST → 數值(秒以外的時間用毫秒);無法求值回傳 None。"""
    if not isinstance(n, tuple):
        return None
    if n[0] == "num":
        return n[1]
    if n[0] == "neg":
        v = _lit_value(n[1])
        return -v if v is not None else None
    if n[0] == "time":
        return n[1]
    if n[0] == "bool":
        return n[1]
    return None


def _literal(e):
    """布林「文字」:變數 x / NOT x / x = TRUE / x = FALSE / x <> … → (名稱小寫, 極性 +1/-1);否則 None。"""
    sign = 1
    while e[0] == "not":
        sign, e = -sign, e[1]
    if e[0] == "var":
        return e[1].lower(), sign
    if e[0] == "bin" and e[1] in ("=", "<>"):
        a, b = e[2], e[3]
        if b[0] == "var" and a[0] == "bool":
            a, b = b, a
        if a[0] == "var" and b[0] == "bool":
            s = 1 if b[1] else -1
            return a[1].lower(), sign * s * (1 if e[1] == "=" else -1)
    return None


def _chain(e, op):
    """頂層 AND / OR 鏈的各項。"""
    if e[0] == "bin" and e[1] == op:
        return _chain(e[2], op) + _chain(e[3], op)
    return [e]


def _mentions(e, name):
    if isinstance(e, tuple):
        if e and e[0] == "var" and isinstance(e[1], str):
            return e[1].lower() == name
        return any(_mentions(x, name) for x in e[1:])
    if isinstance(e, list):
        return any(_mentions(x, name) for x in e)
    return False


def _walk(stmts):
    """遞迴列出所有敘述(含 IF / CASE / 迴圈內)。"""
    for s in stmts:
        yield s
        k = s[0]
        if k == "if":
            for _, b in s[1]:
                yield from _walk(b)
            yield from _walk(s[2])
        elif k == "case":
            for arm in s[2]:
                yield from _walk(arm[1])
            yield from _walk(s[3])
        elif k == "for":
            yield from _walk(s[5])
        elif k in ("while",):
            yield from _walk(s[2])
        elif k == "repeat":
            yield from _walk(s[1])


def _base_name(t):
    while t[0] in ("member", "index"):
        t = t[1]
    return t[1].lower() if t[0] == "var" else None


def _bool_assign(stmts):
    """分支最上層的 `out := TRUE/FALSE` → {輸出名稱: 值}。"""
    out = {}
    for s in stmts:
        if s[0] == "assign" and s[1][0] == "var" and s[2][0] == "bool":
            out[s[1][1].lower()] = s[2][1]
    return out


def _pou(prog, unit, single):
    want = str(unit.get("pou") or unit["name"]).lower()
    if prog.get("name") and prog["name"].lower() == want:
        return prog["name"], prog["decls"], prog["body"]
    for fb in prog.get("fbs", {}).values():
        if fb["name"].lower() == want:
            gl = [d for d in prog["decls"] if d.get("glob")]
            return fb["name"], fb["decls"] + gl, fb["body"]
    if single and prog.get("name"):
        return prog["name"], prog["decls"], prog["body"]
    return None


def check_program(spec, src, unit=None):
    """程式與規格一致性 → list[Issue](訊息以 `spec:` 開頭)。unit:單元名稱(規格有多個單元時依 POU 名稱自動對應)。"""
    try:
        prog = parse(src)
    except STError as e:
        return [Issue("error", 0, f"syntax: {e}")]
    units = spec["units"]
    if unit:
        units = [u for u in units if u["name"].lower() == unit.lower()]
        if not units:
            raise STError(f"spec: 找不到單元 {unit}(有:{', '.join(u['name'] for u in spec['units'])})")
    issues = []
    matched = 0
    for u in units:
        found = _pou(prog, u, single=len(spec["units"]) == 1 or bool(unit))
        if not found:
            continue
        matched += 1
        issues += _check_unit(u, *found)
    if not matched:
        names = ", ".join(u["name"] for u in units)
        issues.append(Issue("error", 0, f"spec: 程式中找不到規格單元 {names} 對應的 PROGRAM / FUNCTION_BLOCK"
                                        f"(單元的 pou 欄位可指定 POU 名稱)"))
    st = signoff_state(spec)
    if st[0] == "stale":
        issues.append(Issue("warning", 0, f"spec: {st[1]}"))
    return issues


def _check_unit(u, pou_name, decls, body):
    issues = []
    tag = f"spec[{u['name']}]"
    dmap = {d["name"].lower(): d for d in decls}
    stmts = list(_walk(body))

    # 被寫入的變數(指派目標、FB 呼叫的 => 輸出、VAR_IN_OUT 不追)與被讀取的變數
    written, read = {}, set()
    for s in stmts:
        if s[0] == "assign":
            b = _base_name(s[1])
            if b:
                written.setdefault(b, s[3])
            _collect_reads(s[2], read)
        elif s[0] == "call":
            for a in s[2]:
                if a[1] == "=>":
                    b = _base_name(a[2])
                    if b:
                        written.setdefault(b, s[3])
                else:
                    _collect_reads(a[2], read)
        elif s[0] == "if":
            for c, _ in s[1]:
                _collect_reads(c, read)
        elif s[0] == "case":
            _collect_reads(s[1], read)
        elif s[0] in ("while", "repeat"):
            _collect_reads(s[1] if s[0] == "while" else s[2], read)
        elif s[0] == "for":
            for x in s[2:5]:
                _collect_reads(x, read)

    # ① I/O 宣告、型別、方向、位址
    for r in u["io"]:
        nm = str(r.get("name") or "").strip()
        if not nm:
            continue
        d = dmap.get(nm.lower())
        if not d:
            issues.append(Issue("error", 0, f"{tag}: 規格的點位 {nm} 沒有在 {pou_name} 中宣告"))
            continue
        ln = d.get("line") or 0
        t = str(r.get("type") or "").upper()
        if t and d["type"] and str(d["type"]).upper() != t:
            issues.append(Issue("error", ln, f"{tag}: {nm} 型別為 {d['type']},規格為 {t}"))
        dirn = str(r.get("direction") or "").upper()
        want = {"IN": "input", "OUT": "output", "INOUT": "inout"}.get(dirn)
        addr = str(r.get("address") or "").upper()
        if want and not d.get("addr") and d["section"] != want and not addr:
            issues.append(Issue("warning", ln, f"{tag}: {nm} 宣告在 {d['section']},規格方向為 {dirn}"))
        if addr and d.get("addr") and d["addr"].upper() != addr:
            issues.append(Issue("warning", ln, f"{tag}: {nm} 位址 {d['addr']} 與規格 {addr} 不同"))
        if addr and not d.get("addr") and d["section"] not in ("input", "output", "inout"):
            issues.append(Issue("warning", ln, f"{tag}: {nm} 規格位址 {addr},程式沒有 AT 位址也不是 VAR_INPUT / VAR_OUTPUT"))

    # ② 設定值 / 逾時常數
    for kind, key, scale in (("setpoints", "value", 1), ("timeouts", "seconds", 1000)):
        for s in u[kind]:
            nm = str(s.get("name") or "").strip()
            v = s.get(key)
            if not nm or not _num(v):
                continue
            d = dmap.get(nm.lower())
            what = "設定值" if kind == "setpoints" else "逾時"
            if not d:
                issues.append(Issue("warning", 0, f"{tag}: {what} {nm} = {v}{' s' if scale > 1 else ''} 沒有在程式中宣告為常數;"
                                                   f"數值可能直接寫死在程式中,建議宣告 VAR CONSTANT {nm}"))
                continue
            got = _lit_value(d.get("init"))
            if got is None:
                issues.append(Issue("warning", d.get("line") or 0, f"{tag}: {what} {nm} 沒有初值,無法比對規格的 {v}"))
                continue
            want_v = v * scale
            if abs(float(got) - float(want_v)) > 1e-9 * max(1.0, abs(float(want_v))):
                shown = f"{got / 1000:g} s" if scale > 1 else f"{got}"
                issues.append(Issue("error", d.get("line") or 0, f"{tag}: {what} {nm} 程式為 {shown},規格為 "
                                                                f"{v}{' s' if scale > 1 else ''}"))
            elif not d.get("const") and kind == "setpoints":
                issues.append(Issue("warning", d.get("line") or 0, f"{tag}: {what} {nm} 不是 VAR CONSTANT(可被程式改寫)"))

    # ③ 停止 / 跳脫類輸入的極性
    trips = {}
    for r in u["io"]:
        nm = str(r.get("name") or "").strip().lower()
        tv = trip_value(r)
        if nm and tv is not None and is_trip_input(r) and nm in dmap:
            trips[nm] = (tv, r)
    if trips:
        issues += _polarity(tag, stmts, trips, dmap)

    # ④ hardwired 輸出不得由程式寫入;plc_backup 的輸入必須被讀取
    for r in u["io"]:
        nm = str(r.get("name") or "").strip()
        is_out = str(r.get("direction") or "").upper() == "OUT" or str(r.get("address") or "").upper().startswith("%Q")
        if is_out and str(r.get("safety") or "").lower() == "hardwired" and nm.lower() in written:
            issues.append(Issue("error", written[nm.lower()],
                                f"{tag}: {nm} 標為 hardwired(由安全繼電器 / 安全 PLC 驅動),主控 PLC 程式不得寫入"))
    for f in u["safety_functions"]:
        if str(f.get("responsibility") or "").lower() != "plc_backup":
            continue
        for nm in f.get("io") or []:
            r = next((x for x in u["io"] if str(x.get("name") or "").lower() == str(nm).lower()), None)
            is_in = r is not None and (str(r.get("direction") or "").upper() == "IN"
                                       or str(r.get("address") or "").upper().startswith("%I"))
            if is_in and str(nm).lower() in dmap and str(nm).lower() not in read:
                issues.append(Issue("warning", 0, f"{tag}: 安全功能「{f.get('name', '')}」責任為 plc_backup,"
                                                   f"但程式沒有讀取 {nm}(備援邏輯不存在)"))
    return issues


def _collect_reads(e, acc):
    if isinstance(e, tuple):
        if e and e[0] == "var" and isinstance(e[1], str):
            acc.add(e[1].lower())
            return
        for x in e[1:]:
            _collect_reads(x, acc)
    elif isinstance(e, list):
        for x in e:
            _collect_reads(x, acc)


def _desc(r, tv):
    c = str(r.get("contact") or "").upper()
    return f"{r['name']} 為 {c} 接點(按下 / 觸發 / 斷線時 = {'TRUE' if tv else 'FALSE'})"


def _sets_true(stmts, out):
    return any(x[0] == "assign" and x[1][0] == "var" and x[1][1].lower() == out and x[2] == ("bool", True)
               for x in _walk(stmts))


def _state_resets(stmts, selectors, inits):
    """分支最上層把 CASE 選擇子設回初值(`state := 0`)→ 選擇子名稱。"""
    out = []
    for x in stmts:
        if x[0] == "assign" and x[1][0] == "var" and x[1][1].lower() in selectors:
            v = _lit_value(x[2])
            if v is not None and not isinstance(v, bool) and v == inits.get(x[1][1].lower(), 0):
                out.append(x[1][1])
    return out


def _polarity(tag, stmts, trips, dmap):
    issues, seen = [], set()
    selectors = {x[1][1].lower() for x in stmts if x[0] == "case" and x[1][0] == "var"}
    inits = {n: (_lit_value(d.get("init")) or 0) for n, d in dmap.items() if n in selectors}

    def report(ln, nm, msg):
        if (ln, nm) not in seen:
            seen.add((ln, nm))
            issues.append(Issue("error", ln, f"{tag}: 極性:{msg}"))

    for s in stmts:
        # ① 自保持:out := … AND <x> …,且 out 自己出現在運算式中
        if s[0] == "assign" and s[1][0] == "var":
            out = s[1][1].lower()
            if out in trips or not _mentions(s[2], out):
                continue
            for term in _chain(s[2], "AND"):
                lit = _literal(term)
                if lit and lit[0] in trips:
                    tv, r = trips[lit[0]]
                    run_needs = lit[1] > 0  # +1:運轉需要 x = TRUE
                    if run_needs == tv:
                        txt = r["name"] if lit[1] > 0 else f"NOT {r['name']}"
                        report(s[3], lit[0], f"{s[1][1]} 的自保持條件含 `{txt}`,但 {_desc(r, tv)}:"
                                             f"正常(未觸發)時 {s[1][1]} 無法運轉;"
                                             f"應寫成 `{'NOT ' if tv else ''}{r['name']}`")
        # ② 閂鎖:同一個 IF 內 out := FALSE(其他分支某處有 out := TRUE)或狀態機回到初始狀態的分支條件頂層 OR 項
        elif s[0] == "if":
            branches, els, lines = s[1], s[2], s[3]
            bodies = [b for _, b in branches] + [els]
            for k, (cond, body) in enumerate(branches):
                acts = []
                for out, val in _bool_assign(body).items():
                    if val is False and out not in trips and any(
                            _sets_true(bodies[j], out) for j in range(len(bodies)) if j != k):
                        acts.append(f"停止 {out}")
                for sel in _state_resets(body, selectors, inits):
                    acts.append(f"{sel} 回到初始狀態")
                if not acts:
                    continue
                for term in _chain(cond, "OR"):
                    lit = _literal(term)
                    if lit and lit[0] in trips:
                        tv, r = trips[lit[0]]
                        trig = lit[1] > 0  # +1:x = TRUE 時停止
                        if trig != tv:
                            txt = r["name"] if lit[1] > 0 else f"NOT {r['name']}"
                            report(lines[k], lit[0], f"{acts[0]} 的條件含 `{txt}`,但 {_desc(r, tv)}:"
                                                     f"按下時不會停止、正常時反而停止;"
                                                     f"應寫成 `{'' if tv else 'NOT '}{r['name']}`")
    return issues
