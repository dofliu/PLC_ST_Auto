"""永遠不成立的 IF / ELSIF 分支(F2h QA1 ②),由 safety_lint 呼叫。

實例:`fault := NOT ok; IF fault THEN alarm := TRUE; ELSIF reset AND NOT ok THEN alarm := FALSE; END_IF;`
—— fault 為 FALSE 時 ok 必為 TRUE,復歸分支永遠不會執行,警報永遠無法復歸;靜態檢查與語法都沒有錯。

做法:依執行順序走訪一個 POU 的敘述,記住每個 BOOL 變數「目前的值」是哪個布林函數(以掃描開始時的值、輸入、比較式為基本條件),
分支的條件在「外層條件成立、前面的分支都不成立、程式還沒 RETURN」之下若沒有任何組合能成立就回報。布林函數用小型 BDD 表示,
所以 `x AND NOT x`、重複的 ELSIF、代入中間變數後才看得出來的矛盾都用同一個規則判斷;數值比較只處理同一個量的大小關係
(`level > 50` 之後的 `ELSIF level > 80` 永遠不會執行)。

走不到的分支不一定有害(多寫一次的保護、已經鎖存的跳脫條件再檢查一次),只回報**會少掉功能**的:分支裡有某個動作
(指派、FB 呼叫)在走得到的程式裡沒有別的地方做,例如唯一的 `alarm := FALSE`。

寧可漏報不誤報 —— 不能確定的一律當成「可能是任何值」:
- 變數在使用後才指派(讀到的是上一個掃描週期的值)、CASE / 迴圈內改過、FB 呼叫的輸出、VAR_IN_OUT / 全域變數在呼叫自訂 POU 之後、
  位址重疊的變數;條件太複雜時也放棄判斷。
- VAR CONSTANT 當開關(`IF SIMULATE THEN`)是刻意停用,不算。
- 對自己輸出命令的檢查(`IF Q_Fwd AND Q_Rev THEN`、`IF stop AND Q_Run THEN`)是刻意的防呆,互鎖寫對了本來就不會成立,不算:
  把輸出的值當成未知再分析一次,矛盾就消失的屬於這一類(和前面的分支重複時除外)。
"""
from .coverage import _fmt as _atom_text
from .interpreter import FB_TYPES, INT_RANGES, to_real32
from .parser import parse_addr

LIMIT = 400          # 單一布林函數的節點上限:超過就當成未知值
BUDGET = 60000       # 每個 POU 的 BDD 節點總數上限:超過就停止分析這個 POU(已找到的照樣回報)

_CMP = {"=", "<>", "<", ">", "<=", ">="}
_CMP_FN = {"EQ": "=", "NE": "<>", "LT": "<", "GT": ">", "LE": "<=", "GE": ">="}
_LOGIC = {"AND", "OR", "XOR"}


class _TooBig(Exception):
    """BDD 節點用完:停止分析。"""


class _Bdd:
    """最小的 ROBDD:0 = FALSE、1 = TRUE,其餘為 (變數編號, 低, 高) 節點的編號;相同函數一定是同一個編號。"""

    def __init__(self):
        self.nodes, self.uniq, self.memo = [None, None], {}, {}

    def mk(self, v, lo, hi):
        if lo == hi:
            return lo
        k = (v, lo, hi)
        n = self.uniq.get(k)
        if n is None:
            if len(self.nodes) > BUDGET:
                raise _TooBig
            n = self.uniq[k] = len(self.nodes)
            self.nodes.append(k)
        return n

    def ite(self, f, g, h):
        if f == 1 or g == h:
            return g
        if f == 0:
            return h
        if g == 1 and h == 0:
            return f
        k = (f, g, h)
        r = self.memo.get(k)
        if r is None:
            if len(self.memo) > 4 * BUDGET:
                raise _TooBig
            v = min(self.nodes[x][0] for x in k if x > 1)
            lo, hi = zip(*((self.nodes[x][1:] if x > 1 and self.nodes[x][0] == v else (x, x)) for x in k))
            r = self.memo[k] = self.mk(v, self.ite(*lo), self.ite(*hi))
        return r

    def neg(self, f):
        return self.ite(f, 0, 1)

    def and_(self, f, g):
        return self.ite(f, g, 0)

    def or_(self, f, g):
        return self.ite(f, 1, g)

    def support(self, f):
        """(出現的變數編號, 節點數)。"""
        seen, todo, vs = set(), [f], set()
        while todo:
            x = todo.pop()
            if x > 1 and x not in seen:
                seen.add(x)
                v, lo, hi = self.nodes[x]
                vs.add(v)
                todo += [lo, hi]
        return vs, len(seen)


def text(e, top=True):
    """運算式 → 原始碼樣式文字(訊息用)。"""
    k = e[0]
    if k == "not":
        return "NOT " + text(e[1], False)
    if k == "bin":
        s = f"{text(e[2], False)} {e[1]} {text(e[3], False)}"
        return s if top else f"({s})"
    if k == "func":
        return f"{e[1]}({', '.join((f'{n} {op} ' if n else '') + text(v) for n, op, v in e[2])})"
    if k == "time":
        return f"T#{e[1]}ms"
    return _atom_text(e)


def _short(e, n=90):
    s = text(e)
    return s if len(s) <= n else s[:n - 1] + "…"


def _base(e):
    while e[0] in ("index", "member"):
        e = e[1]
    return e[1].lower() if e[0] == "var" and isinstance(e[1], str) else None


def funcs(e, out):
    """運算式中的函式呼叫節點(含巢狀)。"""
    if isinstance(e, tuple) and e:
        if e[0] == "func":
            out.append(e)
            for _, _, v in e[2]:
                funcs(v, out)
        else:
            for x in e[1:]:
                funcs(x, out)
    return out


def variables(e, out):
    """運算式讀取的變數名稱(小寫;成員 / 陣列元素取基底變數)。"""
    if isinstance(e, tuple) and e:
        if e[0] == "var" and isinstance(e[1], str):
            out.add(e[1].lower())
        elif e[0] == "func":
            for _, _, v in e[2]:
                variables(v, out)
        else:
            for x in e[1:]:
                variables(x, out)
    return out


class Usage:
    """一個 POU 的讀寫分析:decls 為本 POU 的宣告,gmap 為全域變數,ufb / ufn 為自訂 FB / FUNCTION。"""

    def __init__(self, decls, gmap, ufb, ufn):
        self.env = {**gmap, **{d["name"].lower(): d for d in decls}}
        self.ufb, self.ufn = ufb, ufn
        self.shared = {n for n, d in self.env.items() if d.get("glob") or d["section"] == "external"}
        self.inouts = {n for n, d in self.env.items() if d["section"] == "inout"}
        self.located = {n: a for n, d in self.env.items() if d.get("addr") and (a := parse_addr(d["addr"]))}

    def _pou(self, name):
        """呼叫目標名稱 → (自訂 POU 定義或 None, 是否為已知的標準 FB / 函式)。"""
        d = self.env.get(name)
        t = d["type"] if d else name
        p = self.ufb.get(t.lower()) if d else self.ufn.get(t.lower())
        return p, p is None and (t.upper() in FB_TYPES if d else True)

    def call_writes(self, target, args):
        """呼叫(FB 實例或函式)可能改寫的變數(小寫基底名稱)。"""
        name = target.lower() if isinstance(target, str) else _base(target)
        p, std = self._pou(name)
        out = {name} if name in self.env else set()
        ins = [x for x in p["decls"] if x["section"] in ("input", "inout")] if p else []
        io = {x["name"].lower() for x in ins if x["section"] == "inout"}
        for pos, (nm, op, v) in enumerate(args):
            key = nm.lower() if nm else (ins[pos]["name"].lower() if pos < len(ins) else None)
            if op == "=>" or key in io or not (p or std):    # 不認得的呼叫對象:引數都可能被改寫
                b = _base(v)
                if b:
                    out.add(b)
        if p:
            out |= self.shared
        return out

    def expr_writes(self, e):
        out = set()
        for f in funcs(e, []):
            if f[1].lower() in self.ufn or any(op == "=>" for _, op, _ in f[2]):
                out |= self.call_writes(f[1], f[2])
        return out

    def aliases(self, names):
        """names 被改寫時可能一起改變的變數:位址重疊、VAR_IN_OUT 與全域變數可能指到同一個變數。"""
        out = set(names)
        if out & self.inouts:
            out |= self.inouts | self.shared
        elif out & self.shared:
            out |= self.inouts
        for n in out & set(self.located):
            a = self.located[n]
            for m, b in self.located.items():
                if b["area"] == a["area"] and not (a["size"] == b["size"] == "X" and (a["index"], a["bit"]) != (b["index"], b["bit"])):
                    out.add(m)
        return out

    def writes(self, body, out=None):
        """敘述串(含巢狀)可能改寫的變數。"""
        out = set() if out is None else out
        for s in body:
            k = s[0]
            if k == "assign":
                out.add(_base(s[1]))
                out |= self.expr_writes(s[2]) | self.expr_writes(s[1])
            elif k == "call":
                out |= self.call_writes(s[1], s[2]) | self.expr_writes(("args", s[1], *(v for _, _, v in s[2])))   # s[1]:`t[Idx(x)](…)` 的索引
            elif k == "if":
                for c, b in s[1]:
                    out |= self.expr_writes(c)
                    self.writes(b, out)
                self.writes(s[2], out)
            elif k == "case":
                out |= self.expr_writes(s[1])
                for _, b in s[2]:
                    self.writes(b, out)
                self.writes(s[3], out)
            elif k == "for":
                out.add(s[1].lower())
                out |= self.expr_writes(("args", *s[2:5]))
                self.writes(s[5], out)
            elif k == "while":
                out |= self.expr_writes(s[1])
                self.writes(s[2], out)
            elif k == "repeat":
                out |= self.expr_writes(s[2])
                self.writes(s[1], out)
        out.discard(None)
        return out

    def reads(self, body, out=None):
        """敘述串(含巢狀)讀取的變數:條件、指派右邊、引數、索引;指派目標與 `=>` 目標本身不算。"""
        out = set() if out is None else out

        def target(t):
            while t[0] in ("index", "member"):
                if t[0] == "index":
                    variables(t[2], out)
                t = t[1]
        for s in body:
            k = s[0]
            if k == "assign":
                target(s[1])
                variables(s[2], out)
            elif k == "call":
                target(s[1])
                for _, op, v in s[2]:
                    target(v) if op == "=>" else variables(v, out)
            elif k == "if":
                for c, b in s[1]:
                    variables(c, out)
                    self.reads(b, out)
                self.reads(s[2], out)
            elif k == "case":
                variables(s[1], out)
                for _, b in s[2]:
                    self.reads(b, out)
                self.reads(s[3], out)
            elif k == "for":
                for x in s[2:5]:
                    variables(x, out)
                self.reads(s[5], out)
            elif k == "while":
                variables(s[1], out)
                self.reads(s[2], out)
            elif k == "repeat":
                variables(s[2], out)
                self.reads(s[1], out)
        return out


class _State:
    """目前各變數的值(沒有記錄 = 掃描開始時的值)與 BOOL 變數最近一次的指派式(訊息用)。"""

    def __init__(self, v=None, src=None):
        self.v, self.src = dict(v or {}), dict(src or {})

    def copy(self):
        return _State(self.v, self.src)


class _Walk:
    """走訪一個 POU,找出條件永遠不成立的 IF / ELSIF 分支 → self.dead。opaque:指派後的值一律當成未知的變數。"""

    def __init__(self, usage, structs=None, opaque=()):
        self.opaque = opaque
        self.u, self.env, self.structs = usage, usage.env, structs or {}
        self.bdd, self.atoms, self.ids = _Bdd(), [], {}
        self.n = 0
        self.dead = []                                         # [_Dead]

    # -- 基本條件
    def atom(self, key):
        i = self.ids.get(key)
        if i is None:
            i = self.ids[key] = len(self.atoms)
            self.atoms.append(key)
        return self.bdd.mk(i, 0, 1)

    def fresh(self, name=""):
        self.n += 1
        return ("v", name, self.n)

    def decl_bool(self, d):
        return d is not None and d["type"].upper() == "BOOL" and not d.get("array")

    # -- 型別:只需要知道是不是 BOOL、是不是整數
    def typ(self, e):
        k = e[0]
        if k == "var":
            d = self.env.get(e[1].lower())
            return None if d is None else ("[]" if d.get("array") else "") + d["type"].upper()
        if k == "index":
            t, n = e, 0
            while t[0] == "index":
                t, n = t[1], n + 1
            b = self.typ(t)
            return b[2:] if b and b.startswith("[]") else None
        if k == "member":
            b = self.typ(e[1])
            m = e[2].lower()
            if b in FB_TYPES:
                fb = FB_TYPES[b]
                return next((t.upper() for n, t in {**fb.inputs_t, **fb.outputs_t}.items() if n.lower() == m), None)
            ds = (self.ufb_decls(b) or (self.structs.get((b or "").lower()) or {}).get("fields") or [])
            return next((("[]" if d.get("array") else "") + d["type"].upper() for d in ds if d["name"].lower() == m), None)
        if k == "bool" or k == "not" and self.is_bool(e[1]):
            return "BOOL"
        if k == "bin":
            if e[1] in _CMP or e[1] in _LOGIC and (self.is_bool(e[2]) or self.is_bool(e[3])):
                return "BOOL"
        if k == "num":
            return "INT" if isinstance(e[1], int) else "REAL"
        if k == "func":
            n = e[1].upper()
            if e[1].lower() in self.u.ufn:
                return self.u.ufn[e[1].lower()]["type"].upper()
            if n in _CMP_FN or n.endswith("_TO_BOOL") or n == "TO_BOOL" or n in _LOGIC and any(self.is_bool(v) for _, _, v in e[2]):
                return "BOOL"
        return None

    def ufb_decls(self, t):
        p = self.u.ufb.get((t or "").lower())
        return p["decls"] if p else None

    def is_bool(self, e):
        return self.typ(e) == "BOOL"

    # -- 常數
    def const(self, e, depth=0):
        """編譯期數值(字面值、VAR CONSTANT、列舉成員、整數四則運算);不是常數傳回 None。"""
        k = e[0]
        if k in ("num", "time") and not isinstance(e[1], bool):
            return e[1]
        if k == "enum":
            return e[3]
        if k == "neg":
            v = self.const(e[1], depth)
            return None if v is None else -v
        if k == "var" and depth < 20:
            d = self.env.get(e[1].lower())
            if d and d.get("const") and d.get("init") is not None and not d.get("array"):
                return self.stored(d["type"].upper(), self.const(d["init"], depth + 1))
        if k == "bin" and e[1] in ("+", "-", "*"):
            a, b = self.const(e[2], depth), self.const(e[3], depth)
            if isinstance(a, int) and isinstance(b, int):      # 浮點運算的捨入依型別而異:不求值
                return a + b if e[1] == "+" else a - b if e[1] == "-" else a * b
        return None

    @staticmethod
    def stored(t, c):
        """數值 c 存進型別 t 的變數後的值;可能改變而無法確定時傳回 None(REAL 是單精度:16777217 存成 16777216)。"""
        if t in INT_RANGES:
            return c if isinstance(c, int) and INT_RANGES[t][0] <= c <= INT_RANGES[t][1] else None
        if t in ("REAL", "LREAL"):
            return None if c is None else to_real32(c) if t == "REAL" else float(c)
        return c if isinstance(c, int) else None

    # -- 值
    def term(self, st, e):
        """非 BOOL 運算式 → 可比較的符號值;同樣的符號值代表同樣的數值。"""
        k = e[0]
        c = self.const(e)
        if c is not None:
            return ("c", c)
        if k == "var":
            n = e[1].lower()
            d = self.env.get(n)
            if self.decl_bool(d):
                return ("b", self.cond(st, e))
            return st.v.get(n, ("v", n, 0))
        if k == "member":
            return ("m", self.term(st, e[1]), e[2].lower())
        if k == "index":
            return ("i", self.term(st, e[1]), self.term(st, e[2]))
        if k == "func":
            if e[1].lower() in self.u.ufn:                     # 自訂函式:每次呼叫的結果都當成未知
                return self.fresh(e[1].lower())
            return ("f", e[1].upper(), tuple((n and n.upper(), op, self.term(st, v)) for n, op, v in e[2]))
        if k in ("bin", "not") and self.is_bool(e):
            return ("b", self.cond(st, e))
        if k in ("bin", "neg", "not"):
            return (k, *(x if isinstance(x, str) else self.term(st, x) for x in e[1:]))
        return ("lit", repr(e))

    def flow(self, e):
        """常數比較常數時:有沒有用到一般變數(值來自程式流程,而不是宣告的常數)。"""
        return any(not (self.env.get(n) or {}).get("const") for n in variables(e, set()))

    def compare(self, st, op, a, b, fn=False):
        """數值比較 → BDD。fn:GT(…) 等函式寫法。"""
        ta, tb = self.term(st, a), self.term(st, b)
        kinds = (self.typ(a), self.typ(b))
        if "REAL" in kinds and "LREAL" not in kinds and not fn:   # 同虛擬 PLC:REAL 與字面值以單精度比較(r = 0.1 可以成立)
            ta, tb = (("c", to_real32(t[1])) if t[0] == "c" and isinstance(t[1], float) else t for t in (ta, tb))
        if ta[0] == tb[0] == "c" and isinstance(ta[1], (int, float)) and isinstance(tb[1], (int, float)):
            if self.flow(a) or self.flow(b):
                x, y = ta[1], tb[1]
                return int({"=": x == y, "<>": x != y, "<": x < y, ">": x > y, "<=": x <= y, ">=": x >= y}[op])
            return self.atom(("cfg", text(a), op, text(b)))    # 兩邊都是宣告的常數:刻意的組態開關
        if ta == tb or "lit" in (ta[0], tb[0]):                # `x <> x`(NaN 判斷)、字串:只比較寫法是否相同
            neg = op in ("<>", ">", "<")
            op = {"<>": "=", ">": "<=", "<": ">="}.get(op, op)
            f = self.atom(("cmp", op, ta, tb))
            return self.bdd.neg(f) if neg else f
        whole = all(t[0] == "c" and isinstance(t[1], int) or self.typ(e) in INT_RANGES for t, e in ((ta, a), (tb, b)))

        def le(x, y):                                          # x <= y;整數與常數的比較統一成「變數 <= 常數」
            if whole and x[0] == "c":
                return self.bdd.neg(self.atom(("le", y, ("c", x[1] - 1))))
            return self.atom(("le", x, y))
        if op in ("=", "<>"):
            f = self.bdd.and_(le(ta, tb), le(tb, ta))
            return f if op == "=" else self.bdd.neg(f)
        if op in ("<=", ">"):
            f = le(ta, tb)
            return f if op == "<=" else self.bdd.neg(f)
        f = le(tb, ta)                                         # a >= b;a < b 為其否定
        return f if op == ">=" else self.bdd.neg(f)

    def cond(self, st, e):
        """BOOL 運算式 → BDD。"""
        k, B = e[0], self.bdd
        if k == "bool" or k == "num" and e[1] in (0, 1):
            return int(bool(e[1]))
        if k == "var":
            n = e[1].lower()
            d = self.env.get(n)
            if self.decl_bool(d) and not d.get("const"):
                return st.v[n] if n in st.v else self.atom(("v", n, 0))
            return self.atom(("k", n) if d is None or d.get("const") else ("t", self.term(st, e)))
        if k == "not":
            return B.neg(self.cond(st, e[1]))
        op, args = None, None
        if k == "func" and e[1].lower() in self.u.ufn:         # 自訂函式優先於同名的標準函式(例:自訂的 EQ)
            return self.atom(("t", self.term(st, e)))
        if k == "bin":
            op, args = e[1], [e[2], e[3]]
        elif k == "func" and all(o == ":=" for _, o, _ in e[2]):
            f = e[1].upper()
            vals = [v for _, _, v in e[2]]
            if f in _LOGIC and len(vals) >= 2:
                op, args = f, vals
            elif f == "NOT" and len(vals) == 1:
                return B.neg(self.cond(st, vals[0]))
            elif f in _CMP_FN and len(vals) == 2 and all(n is None for n, _, _ in e[2]):
                op, args = _CMP_FN[f], vals
        if op in _LOGIC:
            r = self.cond(st, args[0])
            for x in args[1:]:
                g = self.cond(st, x)
                r = B.and_(r, g) if op == "AND" else B.or_(r, g) if op == "OR" else B.ite(r, B.neg(g), g)
            return self.small(r)
        if op in _CMP:
            if op in ("=", "<>") and (self.is_bool(args[0]) or self.is_bool(args[1])):
                a, b = self.cond(st, args[0]), self.cond(st, args[1])
                r = self.small(B.ite(a, b, B.neg(b)))
                return r if op == "=" else B.neg(r)
            return self.compare(st, op, *args, fn=k == "func")
        return self.atom(("t", self.term(st, e)))

    def small(self, f):
        """太大的函數換成未知值(寧可漏報)。"""
        return f if self.bdd.support(f)[1] <= LIMIT else self.atom(self.fresh())

    # -- 可滿足性:布林部分由 BDD 決定,再加上同一個量的大小關係
    def possible(self, f):
        if f == 0:
            return False
        if f == 1:
            return True
        les = [(i, *self.atoms[i][1:]) for i in sorted(self.bdd.support(f)[0]) if self.atoms[i][0] == "le"]
        if len(les) < 2:
            return True
        if len(les) > 60:
            return True
        B, v = self.bdd, lambda i: self.bdd.mk(i, 0, 1)
        for n, (i, a, b) in enumerate(les):
            for j, c, d in les[n + 1:]:
                g = 1
                if a == c and b[0] == d[0] == "c":             # t <= b、t <= d
                    p, q = (i, j) if b[1] <= d[1] else (j, i)
                    g = B.or_(B.neg(v(p)), v(q))
                elif b == d and a[0] == c[0] == "c":           # a <= t、c <= t
                    p, q = (i, j) if a[1] >= c[1] else (j, i)
                    g = B.or_(B.neg(v(p)), v(q))
                elif a == d and b[0] == c[0] == "c":           # t <= b、c <= t
                    g = self._pair(i, b[1], j, c[1])
                elif b == c and a[0] == d[0] == "c":           # a <= t、t <= d
                    g = self._pair(j, d[1], i, a[1])
                elif a == d and b == c:                        # a <= b、b <= a:至少一個成立
                    g = B.or_(v(i), v(j))
                if g != 1:
                    f = B.and_(f, g)
                    if f == 0:
                        return False
        return True

    def _pair(self, i, hi, j, lo):
        """i:t <= hi、j:lo <= t。hi < lo 時不可能同時成立,否則至少一個成立。"""
        B, x, y = self.bdd, self.bdd.mk(i, 0, 1), self.bdd.mk(j, 0, 1)
        return B.neg(B.and_(x, y)) if hi < lo else B.or_(x, y)

    # -- 執行
    def bump(self, st, names):
        """這些變數(與可能一起改變的變數)改成未知值。"""
        for n in self.u.aliases(names):
            v = self.fresh(n)
            st.v[n] = self.atom(v) if self.decl_bool(self.env.get(n)) else v
            st.src.pop(n, None)

    def assign(self, st, s):
        side = self.u.expr_writes(s[2]) | self.u.expr_writes(s[1])
        if side:
            self.bump(st, side)
        t, e = s[1], s[2]
        n = _base(t)
        d = self.env.get(n)
        val = None
        if t[0] == "var" and d is not None and not d.get("array"):
            if self.decl_bool(d):
                val = self.cond(st, e)
            else:
                val = self._numeric(st, d, e)
        if side:
            self.bump(st, side)
        self.bump(st, {n})
        if val is not None and n not in self.opaque:
            st.v[n] = val
            if self.decl_bool(d) and e[0] != "bool":
                st.src[n] = e

    def _numeric(self, st, d, e):
        """非 BOOL 純量的指派:值不會因型別轉換而改變時才沿用(常數在範圍內、同型別變數),否則未知。"""
        t, c = d["type"].upper(), self.const(e)
        if c is not None:
            c = self.stored(t, c)
            return None if c is None else ("c", c)
        return self.term(st, e) if e[0] in ("var", "member", "index") and self.typ(e) == t else None

    def run(self, body):
        try:
            self.block(body, _State(), 1, [])
        except (_TooBig, RecursionError):
            pass
        return self.dead

    def block(self, body, st, pc, parts):
        """依序執行敘述;pc = 走到這裡的條件,parts = 組成 pc 的各個條件 [(說明種類, 運算式, BDD)](訊息用)。
        回傳 (是否會執行到最後, pc, parts)。"""
        for s in body:
            k = s[0]
            if k == "assign":
                self.assign(st, s)
            elif k == "call":
                self.bump(st, self.u.writes([s]))
            elif k == "if":
                alive, pc, parts = self.if_(s, st, pc, parts)
                if not alive:
                    return False, pc, parts
            elif k == "case":
                if not self.case(s, st, pc, parts):
                    return False, pc, parts
            elif k in ("for", "while", "repeat"):
                self.loop(s, st, pc, parts)
            elif k in ("return", "exit", "continue"):
                return False, pc, parts
        return True, pc, parts

    def if_(self, s, st, pc, parts):
        B, lines = self.bdd, s[3] if len(s) > 3 else []
        rest, done, ends = pc, [], []                          # rest:前面的分支都不成立;done:[(條件, 結束狀態)];ends:提早結束的分支
        prev, full = [], False
        for i, (c, body) in enumerate(s[1]):
            side = self.u.expr_writes(c)
            if side:
                self.bump(st, side)
            f = self.cond(st, c)
            if side:
                self.bump(st, side)
            here = B.and_(rest, f)
            if self.possible(here):
                b = st.copy()
                alive, _, _ = self.block(body, b, self._pc(here), parts + prev + [("in", c, f)])
                (done if alive else ends).append((f, b) if alive else (c, f, here))
            else:
                self.report(lines[i] if i < len(lines) else 0, s, i, f, parts + prev, st, full)
            full = not self.possible(rest)                     # 前面的分支已涵蓋所有情況:只回報第一個走不到的 ELSIF
            rest = self._pc(B.and_(rest, B.neg(f)))
            prev.append(("prev", c, B.neg(f)))
        if self.possible(rest):
            b = st.copy()
            if self.block(s[2], b, rest, parts + prev)[0]:
                done.append((1, b))
        for c, f, here in ends:                                # 該分支 RETURN / EXIT 了 → 後面的敘述執行時它的條件不成立
            g = B.neg(here)
            pc = self._pc(B.and_(pc, g))
            parts = parts + [("ret", c, g)]
        if not done:
            return False, pc, parts
        self.merge(st, done)
        return True, pc, parts

    def _pc(self, f):
        """路徑條件太大時放寬成「不限」(只會少報)。"""
        return f if self.bdd.support(f)[1] <= LIMIT else 1

    def merge(self, st, done):
        """各分支結束時的值合併:BOOL 依分支條件組合,其他型別不一致就當成未知。"""
        names = {n for _, b in done for n in b.v}
        for n in names:
            boolean = self.decl_bool(self.env.get(n))
            init = self.atom(("v", n, 0)) if boolean else ("v", n, 0)
            vals = [(f, b.v.get(n, init)) for f, b in done]
            srcs = [b.src.get(n) for _, b in done]
            v = vals[-1][1]
            if any(x != v for _, x in vals):
                if boolean and all(f is not None for f, _ in vals):
                    for f, x in reversed(vals[:-1]):
                        v = self.bdd.ite(f, x, v)
                    v = self.small(v)
                else:
                    v = self.atom(self.fresh(n)) if boolean else self.fresh(n)
            st.v[n] = v
            if srcs[0] is not None and all(x == srcs[0] for x in srcs) and all(x == v for _, x in vals):
                st.src[n] = srcs[0]
            else:
                st.src.pop(n, None)

    def case(self, s, st, pc, parts):
        self.bump(st, self.u.expr_writes(s[1]))
        done = []
        for _, body in s[2]:
            b = st.copy()
            if self.block(body, b, pc, parts)[0]:
                done.append((None, b))                         # 不使用選擇子的值(U11 已檢查分支內的比對)
        b = st.copy()
        if self.block(s[3], b, pc, parts)[0]:
            done.append((None, b))
        if not done:
            return False
        self.merge(st, done)
        return True

    def loop(self, s, st, pc, parts):
        self.bump(st, self.u.writes([s]))                      # 迴圈內改過的變數:每一圈開始時都可能是任何值
        b = st.copy()
        body = s[5] if s[0] == "for" else s[2] if s[0] == "while" else s[1]
        if s[0] == "while":
            f = self.cond(b, s[1])
            pc, parts = self._pc(self.bdd.and_(pc, f)), parts + [("in", s[1], f)]
        if self.possible(pc):
            self.block(body, b, pc, parts)
        self.bump(st, self.u.writes([s]))

    # -- 記錄
    def report(self, ln, s, i, f, why, st, full):
        """記下走不到的分支與造成矛盾的條件(逐一拿掉用不到的條件,只留下必要的)。"""
        B, (c, body) = self.bdd, s[1][i]

        def left(ps):
            g = f
            for p in ps:
                g = B.and_(g, p[2])
            return g
        for p in list(why):
            rest = [x for x in why if x is not p]
            if not self.possible(left(rest)):
                why = rest
        if self.possible(left(why)):                           # 路徑條件曾經放寬,說不出原因 → 不報
            return
        names = variables(c, set())
        const = all((self.env.get(n) or {"const": True}).get("const") for n in names)   # 整個條件都是常數:刻意停用的程式碼
        for p in why:
            variables(p[1], names)
        defs = [f"{self.env[n]['name']} := {_short(st.src[n], 60)}" for n in sorted(names) if n in st.src]
        self.dead.append(_Dead(ln, "IF" if i == 0 else "ELSIF", c, body, [(p[0], p[1]) for p in why], defs, const or full))


class _Dead:
    def __init__(self, line, kw, cond, body, why, defs, skip):
        self.line, self.kw, self.cond, self.body, self.why, self.defs, self.skip = line, kw, cond, body, why, defs, skip

    def reason(self):
        say = []
        for kind, label, sep in (("in", "it is inside a branch that needs {}", " and "),
                                 ("prev", "every case is already taken by the earlier branch {}", " or "),
                                 ("ret", "the code has already returned when {}", " or ")):
            es = [f"'{_short(e)}'" for k, e in self.why if k == kind]
            if es:
                say.append(label.format(sep.join(es)))
        return "; ".join((say or ["it contradicts itself"]) + ([", ".join(self.defs)] if self.defs else []))


def _actions(body, skip, out):
    """敘述串(含巢狀)的動作:指派 → (目標, 運算式, 是否為固定值)、FB 呼叫 → (實例,)。skip:不走進去的敘述串 id。"""
    if id(body) in skip:
        return out
    for s in body:
        k = s[0]
        if k == "assign":
            e = s[2]
            out.append((text(s[1]).lower(), text(e).lower(), not variables(e, set()) and not funcs(e, []), f"{text(s[1])} := {_short(e, 40)}"))
        elif k == "call":
            out.append((text(s[1]).lower(), None, False, f"{text(s[1])}(…)"))
        elif k == "if":
            for _, b in s[1]:
                _actions(b, skip, out)
            _actions(s[2], skip, out)
        elif k == "case":
            for _, b in s[2]:
                _actions(b, skip, out)
            _actions(s[3], skip, out)
        elif k in ("for", "while", "repeat"):
            _actions(s[5] if k == "for" else s[2] if k == "while" else s[1], skip, out)
    return out


def _lost(body, live):
    """分支裡「別處都沒有」的動作(顯示文字)。固定值的指派:走得到的程式若以運算式指派同一個變數,也可能產生這個值 → 不算。"""
    out = []
    for target, e, fixed, shown in _actions(body, (), []):
        if not any(t == target and (x == e or fixed and x is not None and not fx) for t, x, fx, _ in live) and shown not in out:
            out.append(shown)
    return out


def never_true(usage, body, structs=None):
    """一個 POU 中永遠不會執行、而且會因此少掉功能的 IF / ELSIF 分支 → [(行號, 訊息)]。"""
    dead = _Walk(usage, structs).run(body)
    if not dead:
        return []
    outs = {n for n, d in usage.env.items() if d["section"] == "output"}
    outs |= {e[1].lower() for t, e in _copies(body, []) if t in outs}        # 輸出命令的內部變數:`Q_Run := run_cmd`
    firm = {id(x.body) for x in _Walk(usage, structs, outs).run(body)}       # 輸出值未知時仍然矛盾 = 不是在檢查自己的輸出
    live = _actions(body, {id(x.body) for x in dead}, [])
    res = []
    for x in dead:
        if x.skip or not (id(x.body) in firm or any(k in ("prev", "ret") for k, _ in x.why)):
            continue
        lost = _lost(x.body, live)
        if lost:
            res.append((x.line, f"safety: condition '{_short(x.cond)}' is always FALSE here ({x.reason()}), so this {x.kw} branch never "
                                f"runs and nothing else does '{lost[0]}' — check the polarity (NOT) and the order of the conditions"))
    return res


def _copies(body, out):
    """`a := b;` 形式的指派(含巢狀)→ [(目標小寫, ("var", 來源))]。"""
    for s in body:
        k = s[0]
        if k == "assign" and s[1][0] == s[2][0] == "var":
            out.append((s[1][1].lower(), s[2]))
        elif k == "if":
            for _, b in s[1]:
                _copies(b, out)
            _copies(s[2], out)
        elif k == "case":
            for _, b in s[2]:
                _copies(b, out)
            _copies(s[3], out)
        elif k in ("for", "while", "repeat"):
            _copies(s[5] if k == "for" else s[2] if k == "while" else s[1], out)
    return out
