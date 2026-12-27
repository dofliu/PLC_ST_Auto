"""工控安全 lint(E1 / 使用者實測回饋 U11–U13)。

規則都是「靜態檢查 0 錯、情境全過,實機卻會出事」的寫法,由 checker.check() 呼叫,訊息以 `safety:` 開頭:

- U11(error)CASE 永假/永真分支:`CASE st OF 40:` 分支內比對 `st = 110`(110 不是本分支的標籤)、
  且在比對之前分支內沒有改寫 st → 條件永不成立(`st <> 110` 則永遠成立)。ELSE 分支內比對其他分支的標籤同理。
  實例:從 110 狀態啟動時想先解除機構鎖定,卻把判斷寫在 40 的分支內,永遠不會執行。
- U12(warning)計時器/邊緣偵測/計數器(含內含計時器的自訂 FB 實例)只在 IF/CASE 分支內呼叫:
  分支沒執行時 IN 不會被清成 FALSE,ET/Q 停在舊值,下次進入同一狀態可能立刻到期;邊緣偵測會漏掉或補發邊緣。
  只要有一次呼叫在每條路徑都會執行(分支外、或 IF/ELSE、CASE/ELSE 每個分支都有呼叫),或有以 `IN := FALSE`
  (CLK/CU/CD := FALSE)呼叫的重設,就不警告。
- U13(warning)危險側預設值:名稱表示「安全/正常/允許」的 BOOL 輸入(VAR_INPUT、%I 位址)初值為 TRUE →
  斷線或沒接線時會被當成「正常」。
- QA1 ①(warning)內部 BOOL(VAR / VAR_TEMP,沒有位址)被讀取,但程式沒有任何地方寫入、初值也不是 TRUE → 永遠是 FALSE。
  實例:復歸按鈕宣告成內部變數,警報永遠無法復歸。常數、全域變數、有 AT 位址的變數(HMI 可寫)不檢查。
- QA1 ②(warning)IF / ELSIF 的條件永遠不成立(代入中間變數後互相矛盾)→ 該分支永遠不會執行(reach.py)。
  QA1 兩條雖然是 warning,由 LLM 產生程式時一樣回饋修正(checker.Issue.feedback)。

所有規則寧可漏報不誤報:無法靜態確定(標籤不是常數、選擇子可能經由 VAR_IN_OUT / 全域變數被改寫…)就不報。
"""
import re

from .interpreter import FB_TYPES
from .reach import Usage, never_true

_TIMERS = {"TON", "TOF", "TP", "LTON", "LTOF", "LTP", "TON_LTIME", "TOF_LTIME", "TP_LTIME"}
_EDGES = {"R_TRIG", "F_TRIG"}
_COUNTERS = {k for k in FB_TYPES if k.startswith(("CTU", "CTD"))}
# 判斷「重設呼叫」用的主要輸入(以 FALSE 字面值呼叫 = 刻意重設)
_PRIMARY = {**{t: ("IN",) for t in _TIMERS}, **{t: ("CLK",) for t in _EDGES},
            **{t: tuple(x for x in ("CU", "CD") if x in FB_TYPES[t].inputs_t) for t in _COUNTERS}}

# U13:名稱中的字(大小寫不敏感)
_SAFE_WORDS = {"estop", "emergency", "emg", "safety", "safe", "permit", "permissive", "ok", "dumpok", "clamped",
               "engaged", "locked", "interlock", "guard", "guarded"}
# 含這些字表示訊號為 TRUE 時是「異常/已觸發」,預設 TRUE 反而是安全側(例:EStopPressed、SafetyFault、GuardOpen)
_NEG_WORDS = {"not", "no", "pressed", "active", "triggered", "trig", "fault", "fail", "failed", "failure", "alarm",
              "alm", "trip", "tripped", "error", "err", "open", "opened", "lost", "bad", "hit", "req", "request",
              "broken", "unsafe", "nok", "ng"}
_LONG_PREFIX = ("estop", "emergency", "safety", "permit", "interlock")


def _words(name):
    out = []
    for part in re.split(r"[_\d]+", name):
        out += [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", part)]
    return out


def is_safety_name(name):
    """名稱是否表示「安全/正常/允許」條件(例:EStop、I_DumpOk、SafetyDoorClosed、bClamped、estop_ok)。"""
    ws = _words(name)
    if not ws or any(w in _NEG_WORDS for w in ws):
        return False
    cands = set(ws) | {a + b for a, b in zip(ws, ws[1:])}  # E + Stop → estop
    if cands & _SAFE_WORDS:
        return True
    return any(w.startswith(_LONG_PREFIX) for w in ws)  # 全小寫複合字:estopok、safetyok


SAFE_DEFAULT_HINT = ("a broken wire or unconnected input would read as \"safe/OK\"; default it to FALSE (fail-safe: "
                     "the machine stays stopped until the signal is really present)")


def _base(e):
    """指定目標 / 指示子的基底變數名稱(小寫);不是指示子時回傳 None。"""
    while e[0] in ("index", "member"):
        e = e[1]
    return e[1].lower() if e[0] == "var" else None


def _key(e):
    """選擇子的正規化鍵(名稱不分大小寫);只接受變數、成員、索引,其餘回傳 None。"""
    if e[0] == "var":
        return ("var", e[1].lower())
    if e[0] == "member":
        b = _key(e[1])
        return None if b is None else ("member", b, e[2].lower())
    if e[0] == "index":
        b, i = _key(e[1]), e[2]
        if b is None:
            return None
        if i[0] == "num":
            return ("index", b, i[1])
        ik = _key(i)
        return None if ik is None else ("index", b, ik)
    return None


def _vars(e, out):
    """運算式中出現的所有變數名稱(小寫)。"""
    if not isinstance(e, tuple):
        return out
    if e[0] == "var":
        out.add(e[1].lower())
        return out
    if e[0] == "func":
        for _, _, v in e[2]:
            _vars(v, out)
        return out
    for x in e[1:]:
        if isinstance(x, tuple):
            _vars(x, out)
    return out


def _funcs(e, out):
    """運算式中的函式呼叫節點。"""
    if not isinstance(e, tuple):
        return out
    if e[0] == "func":
        out.append(e)
        for _, _, v in e[2]:
            _funcs(v, out)
        return out
    for x in e[1:]:
        if isinstance(x, tuple):
            _funcs(x, out)
    return out


def _fmt(e):
    """運算式還原成簡短文字(訊息用)。"""
    k = e[0]
    if k == "var":
        return e[1]
    if k == "num":
        return str(e[1])
    if k == "neg":
        return "-" + _fmt(e[1])
    if k == "member":
        return f"{_fmt(e[1])}.{e[2]}"
    if k == "index":
        return f"{_fmt(e[1])}[{_fmt(e[2])}]"
    if k == "bool":
        return "TRUE" if e[1] else "FALSE"
    if k == "enum":
        return f"{e[1]}#{e[2]}"
    return "…"


def _lbl(x, v):
    """CASE 標籤 / 比對常數的顯示文字:列舉常數顯示 `E_State#RUN`,其餘顯示數值。"""
    return f"{x[1]}#{x[2]}" if x[0] == "enum" else str(v)


class _Pou:
    """一個 POU(PROGRAM / FUNCTION_BLOCK / FUNCTION)的宣告查詢與呼叫對象資訊。"""

    def __init__(self, decls, gmap, ufn, ufb, cint):
        self.env = dict(gmap)
        self.env.update({d["name"].lower(): d for d in decls})
        self.ufn, self.ufb, self._cint = ufn, ufb, cint

    def const(self, e):
        return self._cint(e, self.env.get)

    def aliased(self, name):
        """變數可能在本 POU 之外被改寫(全域、VAR_IN_OUT、VAR_EXTERNAL):呼叫任何自訂 POU 後就不再假設其值。"""
        d = self.env.get(name)
        return d is not None and (d.get("glob") or d["section"] in ("inout", "external"))

    def inouts(self, pou_name):
        p = self.ufb.get(pou_name) or self.ufn.get(pou_name)
        return [x["name"].lower() for x in p["decls"] if x["section"] == "inout"] if p else []


# ---------------------------------------------------------------- U11 CASE 永假/永真分支
class _CaseLint:
    def __init__(self, pou, out):
        self.pou, self.out = pou, out

    def labels(self, labels):
        """分支標籤 → [(lo, hi)];有任何一個不是編譯期常數回傳 None。"""
        rs = []
        for lo, hi in labels:
            a = self.pou.const(lo)
            b = a if hi is None else self.pou.const(hi)
            if a is None or b is None:
                return None
            rs.append((a, b))
        return rs

    def run(self, body):
        """走訪敘述,對每個 CASE 檢查各分支(巢狀 CASE 也會被找到)。"""
        for s in body:
            k = s[0]
            if k == "if":
                for _, b in s[1]:
                    self.run(b)
                self.run(s[2])
            elif k == "case":
                self.case(s)
                for _, b in s[2]:
                    self.run(b)
                self.run(s[3])
            elif k == "for":
                self.run(s[5])
            elif k == "while":
                self.run(s[2])
            elif k == "repeat":
                self.run(s[1])

    def case(self, s):
        key = _key(s[1])
        if key is None:
            return
        deps = _vars(s[1], set())
        case_ln = s[4] if len(s) > 4 else 0
        arm_lns = s[5] if len(s) > 5 else []
        arms = [self.labels(lb) for lb, _ in s[2]]
        sel = _fmt(s[1])
        for i, (lb, body) in enumerate(s[2]):
            if arms[i] is None:
                continue
            ctx = {"key": key, "deps": deps, "sel": sel, "ranges": arms[i], "else": False,
                   "arm": ", ".join(_lbl(lo, a) if hi is None else f"{_lbl(lo, a)}..{_lbl(hi, b)}"
                                    for (lo, hi), (a, b) in zip(lb, arms[i])),
                   "ln": arm_lns[i] if i < len(arm_lns) else case_ln}
            self.scan(body, False, ctx)
        if s[3] and all(r is not None for r in arms):
            others = [r for rs in arms for r in rs]
            ctx = {"key": key, "deps": deps, "sel": sel, "ranges": others, "else": True, "arm": "ELSE",
                   "ln": case_ln}
            self.scan(s[3], False, ctx)

    # -- 是否改寫選擇子
    def call_mods(self, target, args, ctx):
        """FB / 函式呼叫是否可能改寫選擇子:輸出 =>、VAR_IN_OUT、呼叫選擇子所屬的 FB 實例、全域/IN_OUT 別名。"""
        deps = ctx["deps"]
        name = target.lower() if isinstance(target, str) else _base(target)
        if name in deps:  # 例:CASE fbAxis.State OF … 分支內呼叫 fbAxis(...)
            return True
        d = self.pou.env.get(name)
        pou_name = d["type"].lower() if d else name
        io = self.pou.inouts(pou_name)
        for nm, op, v in args:
            if v[0] not in ("var", "member", "index") or _base(v) not in deps:
                continue
            if op == "=>" or (io and (nm is None or nm.lower() in io)):
                return True
        user = pou_name in self.pou.ufb or pou_name in self.pou.ufn
        return user and any(self.pou.aliased(x) for x in deps)

    def expr_mods(self, e, ctx):
        return any(self.call_mods(f[1], f[2], ctx) for f in _funcs(e, []))

    def body_mods(self, body, ctx):
        """敘述串中任何位置是否可能改寫選擇子(迴圈預先檢查用)。"""
        for s in body:
            k = s[0]
            if k == "assign":
                if _base(s[1]) in ctx["deps"] or self.expr_mods(s[2], ctx):
                    return True
            elif k == "call":
                if self.call_mods(s[1], s[2], ctx):
                    return True
            elif k == "if":
                if any(self.expr_mods(c, ctx) or self.body_mods(b, ctx) for c, b in s[1]) or self.body_mods(s[2], ctx):
                    return True
            elif k == "case":
                if self.expr_mods(s[1], ctx) or any(self.body_mods(b, ctx) for _, b in s[2]) or self.body_mods(s[3], ctx):
                    return True
            elif k == "for":
                if s[1].lower() in ctx["deps"] or any(self.expr_mods(x, ctx) for x in s[2:5]) or self.body_mods(s[5], ctx):
                    return True
            elif k == "while":
                if self.expr_mods(s[1], ctx) or self.body_mods(s[2], ctx):
                    return True
            elif k == "repeat":
                if self.expr_mods(s[2], ctx) or self.body_mods(s[1], ctx):
                    return True
        return False

    # -- 比對
    def compares(self, e, ln, ctx):
        """找出 `sel = k` / `sel <> k`(含左右對調、EQ/NE 函式)並判斷是否恆真/恆假。"""
        if not isinstance(e, tuple):
            return
        pair = None
        if e[0] == "bin" and e[1] in ("=", "<>"):
            pair = (e[1], e[2], e[3])
        elif e[0] == "func" and e[1].upper() in ("EQ", "NE") and len(e[2]) == 2 and all(o == ":=" for _, o, _ in e[2]):
            pair = ("=" if e[1].upper() == "EQ" else "<>", e[2][0][2], e[2][1][2])
        if pair:
            op, a, b = pair
            for x, y in ((a, b), (b, a)):
                if _key(x) == ctx["key"]:
                    k = self.pou.const(y)
                    if k is not None:
                        self.judge(op, k, y, ln, ctx)
        if e[0] == "func":
            for _, _, v in e[2]:
                self.compares(v, ln, ctx)
        else:
            for x in e[1:]:
                if isinstance(x, tuple):
                    self.compares(x, ln, ctx)

    def judge(self, op, k, kexpr, ln, ctx):
        inside = any(a <= k <= b for a, b in ctx["ranges"])
        single = len(ctx["ranges"]) == 1 and ctx["ranges"][0][0] == ctx["ranges"][0][1]
        sel, ks = ctx["sel"], _fmt(kexpr)
        k = _lbl(kexpr, k)  # 列舉常數顯示名稱(E2a)
        if ctx["else"]:
            if not inside:
                return
            always = "FALSE" if op == "=" else "TRUE"
            where = f"in the ELSE branch of CASE {sel} ({sel} is never {k} there: {k} has its own branch)"
        else:
            if inside and not (op == "<>" and single):
                return  # `=` 可能成立;`<>` 對多值分支可能成立
            if inside:  # `<>` 且分支只有這個值
                always, why = "FALSE", f"{sel} is always {k} here"
            else:
                always = "FALSE" if op == "=" else "TRUE"
                why = f"{sel} is {ctx['arm']} here, never {k}"
            where = f"inside CASE {sel} branch {ctx['arm']} ({why}; it is not reassigned before this point)"
        cond = f"{sel} {op} {ks}"
        fix = ("check it before the CASE or in the branch for that state (e.g. remember the previous state in "
               "a separate variable)") if always == "FALSE" else "remove the redundant condition or move the check"
        self.out.append(("error", ln or ctx["ln"],
                         f"safety: condition '{cond}' is always {always} {where} — {fix}"))

    def scan(self, body, mod, ctx):
        """依執行順序走訪分支內敘述;mod=選擇子可能已被改寫(之後的比對不再判斷)。回傳走完後的 mod。"""
        for s in body:
            if mod:
                return True
            k = s[0]
            if k == "assign":
                ln = s[3]
                if self.expr_mods(s[2], ctx):
                    return True
                self.compares(s[2], ln, ctx)
                if s[1][0] == "index":
                    self.compares(s[1], ln, ctx)
                if _base(s[1]) in ctx["deps"]:
                    mod = True
            elif k == "call":
                for _, op, v in s[2]:
                    if op != "=>":
                        self.compares(v, s[3], ctx)
                mod = self.call_mods(s[1], s[2], ctx)
            elif k == "if":
                lines = s[3] if len(s) > 3 else []
                after = False
                for i, (c, b) in enumerate(s[1]):
                    if self.expr_mods(c, ctx):  # 條件內呼叫的函式可能改寫:之後一律不判斷
                        return True
                    self.compares(c, lines[i] if i < len(lines) else 0, ctx)
                    after = self.scan(b, False, ctx) or after
                after = self.scan(s[2], False, ctx) or after
                mod = after
            elif k == "case":
                if self.expr_mods(s[1], ctx):
                    return True
                self.compares(s[1], s[4] if len(s) > 4 else 0, ctx)
                after = False
                for _, b in s[2]:
                    after = self.scan(b, False, ctx) or after
                mod = self.scan(s[3], False, ctx) or after
            elif k in ("for", "while", "repeat"):
                if self.body_mods([s], ctx):
                    return True  # 迴圈內任何位置改寫,下一圈的比對就不再恆定
                if k == "for":
                    self.scan(s[5], False, ctx)
                elif k == "while":
                    self.compares(s[1], 0, ctx)
                    self.scan(s[2], False, ctx)
                else:
                    self.scan(s[1], False, ctx)
                    self.compares(s[2], 0, ctx)
            elif k == "return":
                return True
        return mod


# ---------------------------------------------------------------- U12 分支內才呼叫的計時器
def _hit(s, inst, arr):
    """敘述 s 是否呼叫 inst(實例陣列:任一元素 `inst[i](...)`)。"""
    if s[0] != "call":
        return False
    t = s[1]
    if arr:
        if t[0] != "index":
            return False
        while t[0] == "index":
            t = t[1]
    return t[0] == "var" and t[1].lower() == inst


def _calls(body, inst, acc, depth=0, arr=False):
    """收集對 inst 的呼叫:(行號, 是否在分支/迴圈內, 參數)。
    實例陣列(arr):FOR 迴圈逐一呼叫元素是正常寫法,不算分支。"""
    for s in body:
        k = s[0]
        if _hit(s, inst, arr):
            acc.append((s[3], depth > 0, s[2]))
        elif k == "if":
            for _, b in s[1]:
                _calls(b, inst, acc, depth + 1, arr)
            _calls(s[2], inst, acc, depth + 1, arr)
        elif k == "case":
            for _, b in s[2]:
                _calls(b, inst, acc, depth + 1, arr)
            _calls(s[3], inst, acc, depth + 1, arr)
        elif k == "for":
            _calls(s[5], inst, acc, depth + (0 if arr else 1), arr)
        elif k == "while":
            _calls(s[2], inst, acc, depth + 1, arr)
        elif k == "repeat":
            _calls(s[1], inst, acc, depth + 1, arr)
    return acc


def _always(body, inst, arr=False):
    """敘述串的每條執行路徑是否都會呼叫 inst(RETURN 之後的不算;實例陣列的 FOR 迴圈視為會執行)。"""
    for s in body:
        k = s[0]
        if _hit(s, inst, arr):
            return True
        if k == "if" and s[2] and all(_always(b, inst, arr) for _, b in s[1]) and _always(s[2], inst, arr):
            return True
        if k == "case" and s[3] and all(_always(b, inst, arr) for _, b in s[2]) and _always(s[3], inst, arr):
            return True
        if k == "repeat" and _always(s[1], inst, arr):  # REPEAT 至少執行一次
            return True
        if k == "for" and arr and _always(s[5], inst, arr):
            return True
        if k == "return":
            return False
    return False


def _is_reset(args, fbtype):
    keys = _PRIMARY.get(fbtype, ())
    return any(nm and nm.upper() in keys and op == ":=" and v == ("bool", False) for nm, op, v in args)


def _timing_fbs(ufb):
    """自訂 FB 名稱(小寫)→ 內含的計時器/邊緣偵測/計數器型別(遞迴;只列一層名稱供訊息用)。"""
    memo = {}

    def inner(n, stack=()):
        if n in memo:
            return memo[n]
        found = []
        for d in ufb[n]["decls"]:
            t = d["type"].upper()
            if t in _TIMERS or t in _EDGES or t in _COUNTERS:
                found.append(t)
            elif d["type"].lower() in ufb and d["type"].lower() not in stack and n != d["type"].lower():
                if inner(d["type"].lower(), stack + (n,)):
                    found.append(ufb[d["type"].lower()]["name"])
        memo[n] = sorted(set(found))
        return memo[n]

    for n in ufb:
        inner(n)
    return memo


def _branch_calls(decls, body, ufb, timing, out):
    for d in decls:
        arr = bool(d.get("array"))  # E3a 實例陣列 `t : ARRAY[1..4] OF TON;`:以元素呼叫 `t[i](...)` 判斷
        t = d["type"].upper()
        user = timing.get(d["type"].lower())
        if t not in _TIMERS and t not in _EDGES and t not in _COUNTERS and not user:
            continue
        inst = d["name"].lower()
        calls = _calls(body, inst, [], arr=arr)
        if not calls or _always(body, inst, arr) or any(not br for _, br, _ in calls):
            continue
        if any(_is_reset(a, t) for _, _, a in calls):
            continue  # 狀態切換時以 IN := FALSE 呼叫重設 = 已處理
        ln = min(c[0] for c in calls)
        nm = d["name"] + ("[i]" if arr else "")
        if t in _TIMERS:
            msg = (f"safety: {t} {nm} is only called inside IF/CASE branches — while the branch is skipped its IN is "
                   f"never reset to FALSE, so ET/Q keep their old values and on re-entry the timer can expire "
                   f"immediately; call {nm}(IN := <condition>, PT := …) every scan outside the branch, or call "
                   f"{nm}(IN := FALSE) when leaving the state")
        elif t in _EDGES:
            msg = (f"safety: {t} {nm} is only called inside IF/CASE branches — it does not see CLK while the branch "
                   f"is skipped, so edges are missed or a stale edge fires on re-entry; call {nm}(CLK := …) "
                   f"every scan outside the branch")
        elif t in _COUNTERS:
            msg = (f"safety: {t} {nm} is only called inside IF/CASE branches — count edges are missed while the "
                   f"branch is skipped and a stale edge may count on re-entry; call {nm}(...) every scan outside "
                   f"the branch")
        else:
            msg = (f"safety: {ufb[d['type'].lower()]['name']} instance {nm} contains {', '.join(user)} but is only "
                   f"called inside IF/CASE branches — its internal timers/edge detectors freeze while the branch "
                   f"is skipped; call {nm}(...) every scan and pass the enable condition as an input")
        out.append(("warning", ln, msg))


# ---------------------------------------------------------------- U13 危險側預設值
def _safe_defaults(decls, out, owner=None):
    for d in decls:
        if d["type"].upper() != "BOOL" or d.get("array") or d.get("init") not in (("bool", True), ("num", 1)):
            continue
        is_in = d["section"] == "input" or (d.get("addr") or "").upper().startswith("%I")
        if not is_in or not is_safety_name(d["name"]):
            continue
        where = f" of {owner}" if owner else ""
        out.append(("warning", d.get("line", 0),
                    f"safety: safety-related input {d['name']}{where} defaults to TRUE — {SAFE_DEFAULT_HINT}"))


# ---------------------------------------------------------------- QA1 ① 讀取但從未寫入的內部 BOOL
def _all_false(init):
    """初值是否確定為 FALSE(沒寫、FALSE、0,或陣列初值全部如此);看不出來時傳回 False(不檢查)。"""
    if init is None or init in (("bool", False), ("num", 0)):
        return True
    return init[0] == "arrinit" and all(_all_false(x) for x in init[1])


def _never_written(decls, body, usage, out):
    cand = [d for d in decls if d["type"].upper() == "BOOL" and d["section"] in ("local", "temp") and not d.get("const")
            and not d.get("addr") and not d.get("glob") and _all_false(d.get("init"))]
    if not cand:
        return
    reads, writes = usage.reads(body), usage.writes(body)
    for d in cand:
        n = d["name"].lower()
        if n in reads and n not in writes:
            nm = d["name"] + ("[i]" if d.get("array") else "")
            out.append(("warning", d.get("line", 0),
                        f"safety: BOOL variable {nm} is read but nothing in the program ever writes it, so it is always FALSE "
                        "— logic that waits for it can never run; connect it to the real signal (a VAR_INPUT or an AT %I / %M "
                        "address, e.g. a push button or HMI bit), assign it in the program, or remove it", True))


def safety_issues(prog):
    """回傳 [(severity, line, msg)] 或 [(…, True)](True = warning 也要回饋給 LLM 修正);prog 為 parser.parse() 的結果。"""
    from .checker import _cint  # 延後匯入避免循環
    out = []
    ufn, ufb = prog["functions"], prog["fbs"]
    gmap = {d["name"].lower(): d for d in prog["decls"] if d.get("glob")}
    timing = {k: v for k, v in _timing_fbs(ufb).items() if v}
    main = _Pou(prog["decls"], {}, ufn, ufb, _cint)
    _CaseLint(main, out).run(prog["body"])
    structs = prog.get("types") or {}

    def logic(decls, body, glob):                              # QA1:每個 POU 各自分析讀寫與分支條件
        usage = Usage(decls, glob, ufb, ufn)
        _never_written(decls, body, usage, out)
        out.extend(("warning", ln, msg, True) for ln, msg in never_true(usage, body, structs))
    logic(prog["decls"], prog["body"], {})
    _branch_calls(prog["decls"], prog["body"], ufb, timing, out)
    _safe_defaults(prog["decls"], out)
    for p in list(ufb.values()) + list(ufn.values()):
        pou = _Pou(p["decls"], gmap, ufn, ufb, _cint)
        _CaseLint(pou, out).run(p["body"])
        result = [{"name": p["name"], "type": p["type"], "section": "result"}] if p["kind"] == "function" else []
        logic(p["decls"] + result, p["body"], gmap)
        if p["kind"] != "function":
            _branch_calls(p["decls"], p["body"], ufb, timing, out)
            _safe_defaults(p["decls"], out, p["name"])
    seen, res = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            res.append(x)
    return res
