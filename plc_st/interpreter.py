"""Tree-walking ST interpreter with scan-cycle semantics and standard FBs."""
import difflib
import math
import struct
import re
import time
from .lexer import STError, DAY_MS
from .parser import parse, enum_index, enum_value
from .memory import LocatedVars, ProcessImage
from .profiles import get_profile
from .coverage import record as record_case

INT_RANGES = {
    "SINT": (-2**7, 2**7 - 1), "INT": (-2**15, 2**15 - 1), "DINT": (-2**31, 2**31 - 1),
    "LINT": (-2**63, 2**63 - 1), "USINT": (0, 2**8 - 1), "UINT": (0, 2**16 - 1),
    "UDINT": (0, 2**32 - 1), "ULINT": (0, 2**64 - 1), "BYTE": (0, 255),
    "WORD": (0, 65535), "DWORD": (0, 2**32 - 1), "LWORD": (0, 2**64 - 1),
}
# 位元寬度(位移/旋轉/NOT 依運算元宣告型別);無號型別的 NOT 需遮罩
BIT_WIDTH = {"BYTE": 8, "WORD": 16, "DWORD": 32, "LWORD": 64, "SINT": 8, "USINT": 8, "INT": 16, "UINT": 16,
             "DINT": 32, "UDINT": 32, "LINT": 64, "ULINT": 64}
_UNSIGNED = {"BYTE", "WORD", "DWORD", "LWORD", "USINT", "UINT", "UDINT", "ULINT"}
# 時間/日期型別皆以毫秒整數表示:TIME/LTIME 為時間長度、TOD 為午夜起算、DATE/DT 為 1970-01-01 起算(UTC)。
# LTIME 的解析度在模擬中同為 1 ms(實機為 ns)。
TIME_TYPES = {"TIME", "LTIME", "TOD", "DATE", "DT"}
STR_TYPES = {"STRING", "WSTRING", "CHAR"}
BIT_TYPES = {"BYTE", "WORD", "DWORD", "LWORD"}
SCALAR_TYPES = {"BOOL", "REAL", "LREAL"} | TIME_TYPES | STR_TYPES
MAX_LOOP = 100000
MAX_SCAN_MS = 86_400_000  # 掃描週期上限(1 天);0 或負值會讓計時器停住或倒退


class _Exit(Exception):
    pass


class _Return(Exception):
    pass


class _Continue(Exception):
    pass


MAX_DEPTH = 32


def rnd(x):
    """REAL→整數捨入:四捨五入、.5 遠離零(IEC/多數 PLC),非 Python 的銀行家捨入。"""
    if isinstance(x, float):
        if x != x or x in (float("inf"), float("-inf")):
            raise STError("cannot convert NaN/Inf to integer")
        return int(math.floor(x + 0.5)) if x >= 0 else -int(math.floor(-x + 0.5))
    return int(x)


def to_real32(v):
    """REAL 是 IEEE 754 單精度:儲存時捨入到 float32(B3 交叉驗證:原本以 Python 雙精度儲存,
    與 PLC / matiec 的 REAL 精度不同,例 SIN(-3.14159)、累加 0.1)。超出範圍為 ±inf。"""
    v = float(v)
    try:
        return _F32.unpack(_F32.pack(v))[0]
    except OverflowError:
        return math.copysign(math.inf, v)


_F32 = struct.Struct("<f")
_CMP_OPS = frozenset(("=", "<>", "<", ">", "<=", ">="))


def wrap(tname, v, overflow="wrap"):
    """Coerce value to declared type; overflow: wrap | saturate | fault."""
    if tname == "BOOL":
        return bool(v)
    if tname in INT_RANGES:
        lo, hi = INT_RANGES[tname]
        v = rnd(v)
        if overflow != "wrap" and not lo <= int(v) <= hi:
            if overflow == "fault":
                raise STError(f"integer overflow: {int(v)} does not fit {tname}")
            return lo if int(v) < lo else hi
        bits = (hi - lo).bit_length()
        v = int(v) & ((1 << bits) - 1)
        if lo < 0 and v > hi:
            v -= 1 << bits
        return v
    if tname == "REAL":
        return to_real32(v)
    if tname == "LREAL":
        return float(v)
    if tname in ("TIME", "LTIME", "DT"):
        return rnd(v)
    if tname == "TOD":  # 超過 24 h 回繞(午夜起算)
        return rnd(v) % DAY_MS
    if tname == "DATE":  # 只保留整日
        v = rnd(v)
        return v - v % DAY_MS
    if tname in ("STRING", "WSTRING"):
        return str(v)
    if tname == "CHAR":
        return str(v)[:1]
    return v


def default(tname):
    return {"BOOL": False, "REAL": 0.0, "LREAL": 0.0, "STRING": "", "WSTRING": "", "CHAR": ""}.get(tname, 0)


def time_literal(text):
    """外部給值(CLI --set、情境 JSON、UI 強制)用的時間日期常數文字 → 毫秒;純數字視為毫秒。"""
    from .lexer import tokenize
    t = text.strip()
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    toks = tokenize(t)
    if len(toks) != 2 or toks[0][0] not in ("time", "dtlit"):
        raise STError(f"'{text}' is not a time/date literal (e.g. T#5s, TOD#08:00:00, D#2026-11-30)")
    return toks[0][1] if toks[0][0] == "time" else toks[0][1][1]


_INT_TEXT = re.compile(r"[+-]?\d[\d_]*(?:\.0*)?(?:[eE]\+?\d+)?|(?:2|8|10|16)#[0-9A-Fa-f_]+")
_REAL_TEXT = re.compile(r"[+-]?(?:\d[\d_]*(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def text_value(t, text, name):
    """外部給的文字(CLI --set / --at、情境 JSON、Web 事件與 I/O 面板)依型別 t 解析;看不懂就報錯,不猜。
    BOOL:TRUE / FALSE / 1 / 0;整數:12、1_000、16#FF、INT#5;REAL:1.5、1e3;時間日期:T#5s;字串可加引號。"""
    s = text.strip()
    bad = STError(f"{name} is {t}; cannot set it to {text!r}")
    if t in STR_TYPES:
        q = s[:1]
        if q in ("'", '"') and len(s) > 1 and s[-1] == q:
            from .lexer import tokenize
            toks = tokenize(s)
            if len(toks) == 2 and toks[0][0] == "str":
                return toks[0][1]
            raise bad
        return text
    if t in TIME_TYPES:
        return time_literal(s)
    m = re.fullmatch(r"(?i)([A-Z]+)#(.+)", s)
    if m and m[1].upper() == t:  # INT#5、REAL#1.5、BOOL#TRUE:型別要相同
        s = m[2]
    if t == "BOOL":
        if s.upper() in ("TRUE", "FALSE", "1", "0"):
            return s.upper() in ("TRUE", "1")
        raise bad
    if t in INT_RANGES and _INT_TEXT.fullmatch(s):
        if "#" in s:
            base, digits = s.split("#")
            try:
                return int(digits.replace("_", ""), int(base))
            except ValueError:
                raise bad from None
        s = s.replace("_", "")
        return int(s) if re.fullmatch(r"[+-]?\d+", s) else int(float(s))
    if t in ("REAL", "LREAL") or t in INT_RANGES:
        if _REAL_TEXT.fullmatch(s):
            v = float(s.replace("_", ""))
            if math.isfinite(v):
                return v
    raise bad


def outside_value(t, value, name):
    """外部給的值 → 可寫入型別 t 的值:文字依型別解析;整數超出型別範圍、NaN / 無限大、空值一律報錯(不靜默截斷)。"""
    if isinstance(value, str):
        value = text_value(t, value, name)
    if isinstance(value, bool):
        return _to_str(value) if t in STR_TYPES else value
    if not isinstance(value, (int, float)):
        if isinstance(value, str) and t in STR_TYPES:
            return value
        what = "an empty value" if value is None else f"a {type(value).__name__}"
        raise STError(f"{name} is {t}; cannot set it to {what}")
    if isinstance(value, float) and not math.isfinite(value):
        raise STError(f"{name} is {t}; cannot set it to {value}")
    if t == "BOOL" and value not in (0, 1):
        raise STError(f"{name} is BOOL; cannot set it to {value} (use TRUE / FALSE)")
    if t in INT_RANGES:
        lo, hi = INT_RANGES[t]
        if t in BIT_TYPES:
            lo = -((hi + 1) // 2)  # 位元串可寫 -1 = 全部為 1
        if not lo <= rnd(value) <= hi:
            raise STError(f"{name} is {t} ({INT_RANGES[t][0]}..{hi}); {value} does not fit")
    return value


def fmt_time(t, v):
    """時間/日期值 → IEC 字面值字串(TIME_TO_STRING 等;與 CODESYS 輸出格式相同)。"""
    import datetime
    if t in ("TIME", "LTIME"):
        sign, v = ("-", -v) if v < 0 else ("", v)
        parts = []
        for unit, ms in (("d", 86400000), ("h", 3600000), ("m", 60000), ("s", 1000), ("ms", 1)):
            q, v = divmod(v, ms)
            if q:
                parts.append(f"{q}{unit}")
        return f"{'T' if t == 'TIME' else 'LTIME'}#{sign}{''.join(parts) or '0ms'}"
    day, ms = divmod(v, DAY_MS)
    h, r = divmod(ms, 3600000)
    m, r = divmod(r, 60000)
    sec, frac = divmod(r, 1000)
    tod = f"{h:02d}:{m:02d}:{sec:02d}" + (f".{frac:03d}" if frac else "")
    if t == "TOD":
        return f"TOD#{tod}"
    date = (datetime.date(1970, 1, 1) + datetime.timedelta(days=day)).isoformat()
    return f"D#{date}" if t == "DATE" else f"DT#{date}-{tod}"


_BASE_RE = re.compile(r"[.\[]")
_TABLES = ("vars", "types", "section", "fbs", "arrays", "sarr", "meta")


class _Linked(dict):
    """FUNCTION / FUNCTION_BLOCK 的變數表:本地沒有宣告、但屬於 VAR_GLOBAL 的名稱(含 VAR_EXTERNAL
    與 CODESYS 式直接存取)讀寫都轉到程式的全域 scope(以 plc.gscope 動態查,斷電重啟後仍指向新 scope)。"""

    def __init__(self, plc, tbl, local):
        super().__init__()
        self.plc, self.tbl, self.local = plc, tbl, local

    def _g(self, k):
        if dict.__contains__(self, k) or not isinstance(k, str):
            return None
        b = _BASE_RE.split(k, 1)[0]
        if b in self.local or b not in self.plc.gnames:
            return None
        return self.plc.gscope[self.tbl]

    def __getitem__(self, k):
        g = self._g(k)
        return g[k] if g is not None else dict.__getitem__(self, k)

    def __setitem__(self, k, v):
        g = self._g(k)
        if g is not None:
            g[k] = v
        else:
            dict.__setitem__(self, k, v)

    def __contains__(self, k):
        g = self._g(k)
        return k in g if g is not None else dict.__contains__(self, k)

    def get(self, k, default=None):
        return self[k] if k in self else default

    def pop(self, k, *default):
        g = self._g(k)
        return g.pop(k, *default) if g is not None else dict.pop(self, k, *default)

    def __delitem__(self, k):
        g = self._g(k)
        if g is not None:
            del g[k]
        else:
            dict.__delitem__(self, k)


def _prefixed(m, pre):
    """`m` 中以 pre 開頭的鍵;_Linked 變數表的全域名稱(例:FB 內整份複製全域 STRUCT)也列出全域 scope 的鍵。"""
    keys = [k for k in m if k.startswith(pre)]
    if isinstance(m, _Linked):
        g = m._g(pre)
        if g is not None:
            keys += [k for k in g if k.startswith(pre)]
    return keys


class _View:
    """Case-insensitive dict-like view over a user FB instance's variables."""

    def __init__(self, fb):
        self.fb = fb

    def __getitem__(self, k):
        sc = self.fb.sc
        n = k.lower()
        if n not in sc["vars"]:
            raise STError(f"{self.fb.d['name']} has no member {k}")
        return sc["vars"][n]

    def __setitem__(self, k, val):
        sc = self.fb.sc
        n = k.lower()
        if n not in sc["vars"]:
            raise STError(f"{self.fb.d['name']} has no member {k}")
        plc = self.fb.plc
        sc["vars"][n] = plc._cap(n, plc.wrap(sc["types"][n], val), sc["meta"])


class UserFB:
    """Instance of a user-defined FUNCTION_BLOCK; locals persist between calls."""

    def __init__(self, plc, d):
        self.plc, self.d = plc, d
        self.sc = plc._build(d["decls"])
        self.v = _View(self)

    def call(self, dt):
        self.plc._reinit_temps(self.sc, self.d["decls"])
        self.plc._exec_in(self.sc, self.d["body"])


class FBArray:
    """E3a 功能塊實例陣列 `ax : ARRAY[1..4] OF FB_Axis;`、`t : ARRAY[0..3] OF TON;`:
    每個元素是獨立的 FB 實例(各自保留狀態),元素以列優先順序存放。"""

    def __init__(self, tname, dims, items):
        self.tname, self.dims, self.items = tname, dims, items

    def at(self, idxs, name):
        if len(idxs) != len(self.dims):
            raise STError(f"{name} needs {len(self.dims)} index(es), got {len(idxs)}")
        flat = 0
        for (lo, hi), ix in zip(self.dims, idxs):
            if isinstance(ix, bool) or not isinstance(ix, int):
                raise STError(f"array index of {name} must be an integer, got {ix!r}")
            if not lo <= ix <= hi:
                raise STError(f"array index {ix} out of range [{lo}..{hi}] for {name}")
            flat = flat * (hi - lo + 1) + (ix - lo)
        return self.items[flat]

    def indexed(self):
        """[(索引文字 '2' / '1,3', 實例)],列優先順序。"""
        out = []
        for k, fb in enumerate(self.items):
            sub, r = [], k
            for lo, hi in reversed(self.dims):
                w = hi - lo + 1
                sub.append(lo + r % w)
                r //= w
            out.append((",".join(map(str, sub[::-1])), fb))
        return out


def _ref_text(e):
    """呼叫目標 / 成員運算式 → 原始碼樣式文字(錯誤訊息用):`ax[i].busy`。"""
    if e[0] == "var":
        return e[1]
    if e[0] == "member":
        return f"{_ref_text(e[1])}.{e[2]}"
    if e[0] == "index":
        idx, b = [], e
        while b[0] == "index":
            i = b[2]
            idx.append(str(i[1]) if i[0] in ("num", "var") else "…")
            b = b[1]
        return f"{_ref_text(b)}[{', '.join(reversed(idx))}]"
    return "?"


_FB_ELEM = re.compile(r"^\s*(\w+)\s*\[([-\d,\s]+)\]\s*\.\s*(\w+)\s*$")
FB_SNAPSHOT_MAX = 64  # 快照 / I/O 面板 / 波形最多列出每個 FB 實例陣列的前 64 個元素(get/強制不受限)


class FB:
    inputs, outputs = (), ()

    def __init__(self):
        self.v = {n: default_of(t) for n, t in {**self.inputs_t, **self.outputs_t}.items()}

    def call(self, dt):
        raise NotImplementedError


def default_of(t):
    return default(t)


class TON(FB):
    inputs_t = {"IN": "BOOL", "PT": "TIME"}
    outputs_t = {"Q": "BOOL", "ET": "TIME"}

    def __init__(self):
        super().__init__()
        self.el, self.prev = 0, False

    def call(self, dt):
        v = self.v
        if v["IN"]:
            if not self.prev:  # 上升緣那次 ET=0,之後每次呼叫才累加經過時間
                self.el, v["Q"] = 0, False
            elif not v["Q"]:
                self.el = min(self.el + dt, v["PT"])
            # Q 一旦成立就保持到 IN 變 FALSE、ET 停在當時的 PT(matiec / CODESYS 標準庫實作;
            # B3 交叉驗證:原本每次重算 Q = ET >= PT,執行中把 PT 調大會讓 Q 掉回 FALSE)
            v["Q"] = v["Q"] or self.el >= v["PT"]
        else:
            self.el, v["Q"] = 0, False
        v["ET"] = self.el
        self.prev = v["IN"]


class TOF(FB):
    inputs_t = {"IN": "BOOL", "PT": "TIME"}
    outputs_t = {"Q": "BOOL", "ET": "TIME"}

    def __init__(self):
        super().__init__()
        self.el, self.fell = 0, False

    def call(self, dt):
        v = self.v
        if v["IN"]:
            self.el, v["Q"], self.fell = 0, True, False
        elif v["Q"]:
            if self.fell:  # 下降緣那次 ET=0
                self.el += dt
            self.fell = True
            if self.el >= v["PT"]:
                v["Q"] = False
                self.el = v["PT"]
        v["ET"] = self.el


class TP(FB):
    inputs_t = {"IN": "BOOL", "PT": "TIME"}
    outputs_t = {"Q": "BOOL", "ET": "TIME"}

    def __init__(self):
        super().__init__()
        self.el, self.prev, self.run = 0, False, False

    def call(self, dt):
        v = self.v
        started = False
        if v["IN"] and not self.prev and not self.run:
            self.run, self.el, started = True, 0, True
        if self.run:
            if not started:
                self.el += dt
            if self.el >= v["PT"]:
                self.el, self.run = v["PT"], False
        v["Q"] = self.run
        if not self.run and not v["IN"]:
            self.el = 0
        v["ET"] = self.el
        self.prev = v["IN"]


class CTU(FB):
    inputs_t = {"CU": "BOOL", "R": "BOOL", "PV": "INT"}
    outputs_t = {"Q": "BOOL", "CV": "INT"}

    def __init__(self):
        super().__init__()
        self.prev = False

    def call(self, dt):
        v = self.v
        if v["R"]:
            v["CV"] = 0
        elif v["CU"] and not self.prev and v["CV"] < INT_RANGES[self.outputs_t["CV"]][1]:
            v["CV"] += 1
        self.prev = v["CU"]
        v["Q"] = v["CV"] >= v["PV"]


class CTD(FB):
    inputs_t = {"CD": "BOOL", "LD": "BOOL", "PV": "INT"}
    outputs_t = {"Q": "BOOL", "CV": "INT"}

    def __init__(self):
        super().__init__()
        self.prev = False

    def call(self, dt):
        v = self.v
        if v["LD"]:
            v["CV"] = v["PV"]
        elif v["CD"] and not self.prev and v["CV"] > INT_RANGES[self.outputs_t["CV"]][0]:
            v["CV"] -= 1
        self.prev = v["CD"]
        v["Q"] = v["CV"] <= 0


class CTUD(FB):
    inputs_t = {"CU": "BOOL", "CD": "BOOL", "R": "BOOL", "LD": "BOOL", "PV": "INT"}
    outputs_t = {"QU": "BOOL", "QD": "BOOL", "CV": "INT"}

    def __init__(self):
        super().__init__()
        self.pu = self.pd = False

    def call(self, dt):
        v = self.v
        if v["R"]:
            v["CV"] = 0
        elif v["LD"]:
            v["CV"] = v["PV"]
        else:
            lo, hi = INT_RANGES[self.outputs_t["CV"]]
            cu, cd = v["CU"] and not self.pu, v["CD"] and not self.pd
            if cu and cd:
                pass  # IEC:IF NOT (CU AND CD) — 同一次呼叫兩個上升緣互相抵銷,CV 不變
            elif cu and v["CV"] < hi:
                v["CV"] += 1
            elif cd and v["CV"] > lo:
                v["CV"] -= 1
        self.pu, self.pd = v["CU"], v["CD"]
        v["QU"] = v["CV"] >= v["PV"]
        v["QD"] = v["CV"] <= 0


class R_TRIG(FB):
    inputs_t = {"CLK": "BOOL"}
    outputs_t = {"Q": "BOOL"}

    def __init__(self):
        super().__init__()
        self.prev = False

    def call(self, dt):
        self.v["Q"] = self.v["CLK"] and not self.prev
        self.prev = self.v["CLK"]


class F_TRIG(R_TRIG):
    def call(self, dt):
        self.v["Q"] = (not self.v["CLK"]) and self.prev
        self.prev = self.v["CLK"]


# RS / SR 參數名:IEC 61131-3 為 RS(S, R1)、SR(S1, R);CODESYS 為 RS(SET, RESET1)、SR(SET1, RESET)。
# 兩套名稱都接受(B3 交叉驗證:原本只有 CODESYS 名稱,B-F1 之後 IEC 寫法 SR(S1 := …) 會被拒絕)。
class RS(FB):
    inputs_t = {"S": "BOOL", "R1": "BOOL", "SET": "BOOL", "RESET1": "BOOL"}
    outputs_t = {"Q1": "BOOL"}

    def call(self, dt):
        v = self.v
        v["Q1"] = (v["S"] or v["SET"] or v["Q1"]) and not (v["R1"] or v["RESET1"])


class SR(FB):
    inputs_t = {"S1": "BOOL", "R": "BOOL", "SET1": "BOOL", "RESET": "BOOL"}
    outputs_t = {"Q1": "BOOL"}

    def call(self, dt):
        v = self.v
        v["Q1"] = v["S1"] or v["SET1"] or (v["Q1"] and not (v["R"] or v["RESET"]))


def _typed_fb(base, name, **types):
    """型別化變體:LTON(PT/ET 為 LTIME)、CTU_DINT(PV/CV 為 DINT)……,行為與原 FB 相同。"""
    it = {k: types.get(k, t) for k, t in base.inputs_t.items()}
    ot = {k: types.get(k, t) for k, t in base.outputs_t.items()}
    return type(name, (base,), {"inputs_t": it, "outputs_t": ot})


FB_TYPES = {c.__name__: c for c in (TON, TOF, TP, CTU, CTD, CTUD, R_TRIG, F_TRIG, RS, SR)}
_TIMERS = (TON, TOF, TP)  # 含 LTON / TON_LTIME 等子類別;E6 快轉只針對這些 FB 的經過時間 el
for _b in (TON, TOF, TP):  # CODESYS LTON / IEC 第 3 版 TON_LTIME
    for _n in (f"L{_b.__name__}", f"{_b.__name__}_LTIME"):
        FB_TYPES[_n] = _typed_fb(_b, _n, PT="LTIME", ET="LTIME")
for _b in (CTU, CTD, CTUD):  # IEC 第 3 版型別化計數器 CTU_DINT / CTU_LINT / CTU_UDINT / CTU_ULINT
    for _t in ("DINT", "LINT", "UDINT", "ULINT"):
        _n = f"{_b.__name__}_{_t}"
        FB_TYPES[_n] = _typed_fb(_b, _n, PV=_t, CV=_t)

FUNCS = {
    "ABS": abs, "SQRT": math.sqrt, "SIN": math.sin, "COS": math.cos, "TAN": math.tan,
    "LN": math.log, "LOG": math.log10, "EXP": math.exp,
    "MIN": min, "MAX": max,
    "TRUNC": lambda x: int(x),
    "INT_TO_REAL": float, "DINT_TO_REAL": float,  # 目標是整數的轉換一律用 _make_conv(依目標型別環繞),不在這裡另寫
    "BOOL_TO_INT": int, "INT_TO_BOOL": bool,
    "LIMIT": lambda mn, x, mx: max(mn, min(x, mx)),
    "SEL": lambda g, a, b: b if g else a,
    "ASIN": math.asin, "ACOS": math.acos, "ATAN": math.atan,
    "FLOOR": lambda x: int(math.floor(x)), "CEIL": lambda x: int(math.ceil(x)),
    "DINT_TO_BOOL": bool, "BOOL_TO_DINT": int,
    "SHL": None, "SHR": None, "ROL": None, "ROR": None,  # 依運算元型別寬度,見 VirtualPLC._shift
    "LEN": len, "CONCAT": lambda *a: "".join(_to_str(x) for x in a),
    "LEFT": lambda s, n: s[:max(n, 0)], "RIGHT": lambda s, n: s[max(len(s) - n, 0):] if n > 0 else "",
    "MID": lambda s, n, p: _str_pos(s, p) and s[p - 1:p - 1 + max(n, 0)],
    "INSERT": lambda s, t, p: _str_pos(s, p, 0) and s[:p] + t + s[p:],
    "DELETE": lambda s, n, p: _str_pos(s, p) and s[:p - 1] + s[p - 1 + max(n, 0):],
    "REPLACE": lambda s, t, n, p: _str_pos(s, p) and s[:p - 1] + t + s[p - 1 + max(n, 0):],
    "FIND": lambda s, t: s.find(t) + 1 if t else 0,
    "MUX": lambda k, *v: _mux(k, v), "MOVE": lambda x: x,
    "EXPT": lambda a, b: _pow(a, b), "ATAN2": math.atan2,
    "ADD_TIME": lambda a, b: a + b, "SUB_TIME": lambda a, b: a - b,
    "ADD_LTIME": lambda a, b: a + b, "SUB_LTIME": lambda a, b: a - b,
    "ADD_TOD_TIME": lambda a, b: (a + b) % DAY_MS, "SUB_TOD_TIME": lambda a, b: (a - b) % DAY_MS,
    "ADD_DT_TIME": lambda a, b: a + b, "SUB_DT_TIME": lambda a, b: a - b,
    "SUB_TOD_TOD": lambda a, b: a - b, "SUB_DATE_DATE": lambda a, b: a - b, "SUB_DT_DT": lambda a, b: a - b,
    "CONCAT_DATE_TOD": lambda d, t: d - d % DAY_MS + t % DAY_MS,
    "DT_TO_TOD": lambda x: x % DAY_MS, "DT_TO_DATE": lambda x: x - x % DAY_MS,
    "DATE_AND_TIME_TO_TIME_OF_DAY": lambda x: x % DAY_MS, "DATE_AND_TIME_TO_DATE": lambda x: x - x % DAY_MS,
    "MUL_TIME": lambda a, b: rnd(a * b), "DIV_TIME": lambda a, b: _binop("/", a, b) if isinstance(b, int) else rnd(a / b),
    "ADD": lambda *a: _fold("+", a), "MUL": lambda *a: _fold("*", a),
    "SUB": lambda a, b: a - b, "DIV": lambda a, b: _binop("/", a, b), "MOD": lambda a, b: _binop("MOD", a, b),
    "AND": lambda *a: _fold("AND", a), "OR": lambda *a: _fold("OR", a), "XOR": lambda *a: _fold("XOR", a),
    "GT": lambda *a: _chain_cmp(">", a), "GE": lambda *a: _chain_cmp(">=", a),
    "EQ": lambda *a: _chain_cmp("=", a), "LE": lambda *a: _chain_cmp("<=", a),
    "LT": lambda *a: _chain_cmp("<", a), "NE": lambda a, b: a != b,
}


def _idiv(a, b):
    """整數除法,往零截斷。用整數運算,LINT / ULINT 超過 2^53 時不經過浮點而失去精度。"""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def _pow(a, b):
    """EXPT / **:結果不是實數(負底數的小數次方)、除以零或超出範圍時報錯,不讓 Python 例外外露。"""
    try:
        r = float(a) ** b
    except OverflowError:
        raise STError(f"{a} ** {b} is out of range") from None
    except ZeroDivisionError:
        raise STError(f"{a} ** {b}: zero cannot be raised to a negative power") from None
    if isinstance(r, complex):
        raise STError(f"{a} ** {b}: a negative base needs an integer exponent")
    return r


def _to_str(x):
    """ST 風格字串轉換:BOOL → 'TRUE'/'FALSE'(非 Python 的 'True')。"""
    if isinstance(x, bool):
        return "TRUE" if x else "FALSE"
    return str(x)


def _str_pos(s, p, lo=1):
    """字串函式位置參數 P 檢查:MID/DELETE/REPLACE 為 1..LEN(空字串允許 1),INSERT 為 0..LEN。
    IEC 規定超出範圍為錯誤,各廠牌處理不一,模擬時明確報錯而非默默回傳。"""
    hi = max(len(s), 1) if lo == 1 else len(s)
    if not lo <= p <= hi:
        raise STError(f"string position P={p} out of range {lo}..{hi} for '{s}'")
    return True


def _mux(k, vals):
    if not isinstance(k, int) or isinstance(k, bool) or not 0 <= k < len(vals):
        raise STError(f"MUX selector K={k} out of range 0..{len(vals) - 1}")
    return vals[k]


def _tname(v):
    return "BOOL" if isinstance(v, bool) else "INT" if isinstance(v, int) else "REAL" if isinstance(v, float) else "STRING"


def _binop(op, a, b):
    return VirtualPLC.binop(op, a, b)


def _fold(op, args):
    if len(args) < 2:
        raise TypeError("needs at least 2 arguments")
    v = args[0]
    for x in args[1:]:
        v = _binop(op, v, x)
    return v


def _chain_cmp(op, args):
    """GT(a, b, c) = (a > b) AND (b > c)(IEC 可延伸比較函式)。"""
    if len(args) < 2:
        raise TypeError("needs at least 2 arguments")
    return all(_binop(op, a, b) for a, b in zip(args, args[1:]))


def _str_to_num(x, real=False):
    t = str(x).strip().replace("_", "")
    try:
        if "#" in t and not real:
            b, d = t.split("#", 1)
            return int(d, int(b))
        return float(t) if real else int(float(t)) if ("." in t or "e" in t.lower()) else int(t)
    except ValueError:
        raise STError(f"cannot convert string '{x}' to a number") from None


def _to_bcd(x):
    if not isinstance(x, int) or x < 0:
        raise STError(f"BCD conversion needs a non-negative integer, got {x}")
    return int(str(x), 16)


def _from_bcd(x):
    digits = f"{int(x):x}"
    if any(c > "9" for c in digits):
        raise STError(f"invalid BCD value 16#{int(x):X} (digit > 9)")
    return int(digits)


def _make_conv(dst):
    if dst in INT_RANGES:
        lo, hi = INT_RANGES[dst]
        span = hi - lo + 1
        return lambda x: (rnd(x) - lo) % span + lo if not isinstance(x, str) else int(float(x))
    if dst in ("REAL", "LREAL"):
        return float
    if dst == "BOOL":
        return bool
    if dst in TIME_TYPES:
        return lambda x: wrap(dst, x)
    return None


def _build_conversions():
    """標準 *_TO_* 轉換函式(整數型別、REAL/LREAL、BOOL、TIME/LTIME/TOD/DATE/DT)。時間日期以毫秒整數表示。
    已在 FUNCS 明確定義者不覆蓋。"""
    names = list(INT_RANGES) + ["REAL", "LREAL", "BOOL"] + sorted(TIME_TYPES)
    out = {}
    for src in names:
        for dst in names:
            if src == dst or "BOOL" in (src, dst) and TIME_TYPES & {src, dst}:
                continue
            if src in TIME_TYPES and dst in TIME_TYPES and {src, dst} not in ({"TIME", "LTIME"}, {"DT", "TOD"}, {"DT", "DATE"}):
                continue  # 無意義的轉換(例 TOD_TO_DATE)不提供
            out[f"{src}_TO_{dst}"] = _make_conv(dst)
    out.update({f"{t}_TO_STRING": _to_str for t in names})
    out.update({f"{t}_TO_STRING": lambda x, t=t: fmt_time(t, x) for t in TIME_TYPES})
    out["TIME_OF_DAY_TO_STRING"], out["DATE_AND_TIME_TO_STRING"] = out["TOD_TO_STRING"], out["DT_TO_STRING"]
    for dst in names + ["STRING", "WSTRING"]:
        conv = _make_conv(dst) if dst not in ("STRING", "WSTRING") else _to_str
        out[f"TO_{dst}"] = conv  # CODESYS / TwinCAT 通用轉換 TO_INT(x)、TO_REAL(x)……
    for dst in INT_RANGES:
        c = _make_conv(dst)
        out[f"STRING_TO_{dst}"] = lambda x, c=c: c(_str_to_num(x))
        out[f"TRUNC_{dst}"] = out[f"REAL_TRUNC_{dst}"] = out[f"LREAL_TRUNC_{dst}"] = \
            lambda x, c=c: c(int(x))  # 型別化 TRUNC(往零截斷)
        out[f"{dst}_TO_BCD"] = lambda x: _to_bcd(int(x))
        out[f"BCD_TO_{dst}"] = lambda x, c=c: c(_from_bcd(x))
        for bit in ("BYTE", "WORD", "DWORD", "LWORD"):  # IEC 第 3 版型別化寫法
            cb = _make_conv(bit)
            out[f"{dst}_TO_BCD_{bit}"] = lambda x, cb=cb: cb(_to_bcd(int(x)))
            out[f"{bit}_BCD_TO_{dst}"] = lambda x, c=c: c(_from_bcd(x))
    for dst in ("REAL", "LREAL"):
        out[f"STRING_TO_{dst}"] = lambda x: _str_to_num(x, real=True)
    out["STRING_TO_BOOL"] = lambda x: str(x).strip().upper() in ("TRUE", "1")
    return out


for _k, _v in _build_conversions().items():
    FUNCS.setdefault(_k, _v)


# 常見的「不是 IEC 函式」→ 改法(QA3);型別的別名 → IEC 型別
_NOT_IEC = {"ROUND": "REAL_TO_INT / REAL_TO_DINT already round to the nearest integer", "MODULO": "use the operator: a MOD b",
            "POW": "use EXPT(base, exponent)", "POWER": "use EXPT(base, exponent)", "CEILING": "use CEIL(x)", "CLAMP": "use LIMIT(min, x, max)",
            "NORM_X": "it is a Siemens instruction; write the arithmetic: (x - min) / (max - min) with REAL values",
            "SCALE_X": "it is a Siemens instruction; write the arithmetic: min + x * (max - min) with REAL values"}
_TYPE_ALIAS = {"FLOAT": "REAL", "SINGLE": "REAL", "DOUBLE": "LREAL", "INTEGER": "INT", "LONG": "DINT", "BOOLEAN": "BOOL", "BIT": "BOOL",
               "TIME_OF_DAY": "TOD", "DATE_AND_TIME": "DT"}


def unknown_func(name, arg=None, argt=None, known=()):
    """找不到函式的錯誤訊息,寫出可以照做的改法(QA3,ISS-20261227-03:原本只說 unknown function INT_TO_INT,LLM 連修 2 輪都沒改對)。
    arg / argt:第一個引數的原始碼文字 / 型別(知道的話);known:使用者自訂函式名稱,一併比對相近的名稱。"""
    up, msg = name.upper(), f"unknown function {name}"
    x = arg or "x"
    types = set(INT_RANGES) | SCALAR_TYPES
    argt = argt if argt in types else None

    def to(dst):  # 轉成 dst 要寫什麼
        if argt == dst:
            v = f"({arg})" if arg and " " in arg else arg
            return (f"{arg} is already {dst}, so no conversion is needed; write {v} instead of {name}({arg})" if arg else
                    f"the value is already {dst}, so no conversion is needed; write the value itself, without {name}(...)")
        f = f"{argt}_TO_{dst}"
        return f"write {f}({x})" if argt and f in FUNCS else None
    if up in _NOT_IEC:
        return f"{msg}: {_NOT_IEC[up]}"
    if up in types:
        return f"{msg}: {up} is a type, not a function; " + (to(up) or f"use a conversion named <FROM>_TO_{up}, e.g. {'REAL' if up != 'REAL' else 'INT'}_TO_{up}({x})")
    src, sep, dst = up.partition("_TO_")
    if sep:
        s, d = _TYPE_ALIAS.get(src, src), _TYPE_ALIAS.get(dst, dst)
        if d in types and s == d:
            return f"{msg}: " + ((to(d) if argt else None) or f"a value that is already {d} needs no conversion; write the value itself, without {name}(...)")
        if f"{s}_TO_{d}" in FUNCS:
            return f"{msg}: write {s}_TO_{d}({x})"
        if s in types and d in types:
            return f"{msg}: there is no conversion from {s} to {d}"
        if d in types and (to(d) or "").startswith("write "):
            return f"{msg}: {to(d)}"
        return f"{msg}: conversions are named <FROM>_TO_<TO> with IEC type names, e.g. INT_TO_REAL"
    names = {**{f: f for f in FUNCS}, **{k.upper(): k for k in known}}
    near = difflib.get_close_matches(up, names, 1, 0.8)
    return msg + (f"; did you mean {names[near[0]]}?" if near else "")


_FUNC_PARAMS = {"LIMIT": "MN IN MX", "SEL": "G IN0 IN1", "LEFT": "IN L", "RIGHT": "IN L", "MID": "IN L P", "LEN": "IN",
                "INSERT": "IN1 IN2 P", "DELETE": "IN L P", "REPLACE": "IN1 IN2 L P", "FIND": "IN1 IN2",
                "SHL": "IN N", "SHR": "IN N", "ROL": "IN N", "ROR": "IN N", "ATAN2": "Y X"}


def _const_order(late, decls):
    """late 的常數加上它們(直接 / 間接)引用的常數,被引用的排在前面。沒有 late 時不做事;互相引用時照原順序,由求值報錯。"""
    if not late:
        return late
    consts = {d["name"].lower(): d for d in decls if d.get("const") and d["section"] != "external"}
    out, seen = [], set()

    def names(e):
        if isinstance(e, (tuple, list)):
            if len(e) > 1 and e[0] == "var" and isinstance(e[1], str):
                yield e[1].lower().split(".")[0]
            for x in e:
                yield from names(x)

    def visit(d):
        n = d["name"].lower()
        if n in seen:
            return
        seen.add(n)
        for x in names([d.get("init"), d.get("array"), d.get("dims")]):
            if x in consts:
                visit(consts[x])
        out.append(d)
    for d in late:
        visit(d)
    return out


def _order_args(name, args):
    """標準函式的具名引數依 IEC 參數名排回宣告順序(LIMIT(IN := x, MN := 0, MX := 10));MUX / 可延伸函式的 IN0…INn 依編號。
    原本不看名稱、直接依書寫順序帶入:順序不同時上下限等於沒有作用,而且沒有任何訊息。"""
    if not any(a[0] for a in args):
        return args
    if not all(a[0] for a in args):
        raise STError(f"{name}: do not mix named and positional arguments")
    order = _FUNC_PARAMS.get(name, "K IN" if name == "MUX" else "IN").split()

    def key(a):
        p = a[0].upper()
        if p in order:
            return order.index(p), 0
        m = re.fullmatch(r"IN(\d+)", p)
        if m and name not in _FUNC_PARAMS:
            return len(order), int(m[1])
        raise STError(f"{name} has no input {a[0]}")
    keys = [key(a) for a in args]
    if len(set(keys)) < len(keys):
        raise STError(f"{name}: an input is given twice")
    return sorted(args, key=key)


class VirtualPLC:
    def __init__(self, source, scan_ms=10, profile="iec"):
        self.profile = get_profile(profile)
        self.ast = parse(source)
        if isinstance(scan_ms, bool) or not isinstance(scan_ms, (int, float)) or not 0 < scan_ms <= MAX_SCAN_MS:
            raise STError(f"scan_ms must be 1..{MAX_SCAN_MS} (ms), got {scan_ms!r}")
        self.scan_ms = scan_ms
        self.udefs = {**self.ast.get("fbs", {})}
        self.nest = []  # 建立中的自訂 FB(偵測包含自己的 FB)
        self.structs = dict(self.ast.get("types", {}))
        self.enums = dict(self.ast.get("enums", {}))  # E2a 列舉型別:變數以基底整數型別儲存
        self._enum_idx = enum_index(self.enums)
        self.disp = {}
        self.ufuncs = dict(self.ast.get("functions", {}))
        self.depth = 0
        self.deadline = None  # time.monotonic() 上限(Web API 用);None = 不限時
        self.coverage = None  # E4:設為 {} 後記錄每個 CASE 走過的標籤(plc_st.coverage)
        self.cycles = 0
        self.time_ms = 0
        self.ff_stats = {"jumps": 0, "skipped": 0}  # E6 快轉:跳躍次數、跳過的週期數
        self._ff_wait = self._ff_back = 0
        self._ff0 = self._ff_cov0 = self._et_watch = None
        self.gdecls = {d["name"].lower(): d for d in self.ast["decls"] if d.get("glob")}
        self.gnames = set(self.gdecls)
        self.gscope = None
        self._set_scope(self._image(self._build(self.ast["decls"], top=True)))
        self.names = {d["name"].lower(): d["name"] for d in self.ast["decls"]}

    def wrap(self, t, v):
        return wrap(t, v, self.profile.overflow)

    # -- scopes (program / user FUNCTION / user FUNCTION_BLOCK instance)
    def _get_scope(self):
        return {"vars": self.vars, "types": self.types, "section": self.section,
                "fbs": self.fbs, "arrays": self.arrays, "sarr": self.sarr, "meta": self.meta}

    def _set_scope(self, sc):
        self.vars, self.types, self.section = sc["vars"], sc["types"], sc["section"]
        self.fbs, self.arrays, self.sarr = sc["fbs"], sc["arrays"], sc["sarr"]
        self.meta = sc["meta"]

    def _build(self, decls, into=None, top=False):
        """Create the variables of `decls`. With `into`, (re)create them inside that existing scope
        (used to re-initialise VAR_TEMP each scan/call and for warm restarts).
        top=True:程式 scope(也是 VAR_GLOBAL 所在的全域 scope);否則建立連到全域的 _Linked 變數表。"""
        if into is not None:
            sc = into
        elif top or not self.gnames:
            sc = {t: {} for t in _TABLES}
        else:
            local = {d["name"].lower() for d in decls if d["section"] != "external"}
            sc = {t: _Linked(self, t, local) for t in _TABLES}
        if top:
            self.gscope = sc
        saved = self._get_scope() if hasattr(self, "vars") else None
        self._set_scope(sc)
        try:
            # 常數可以宣告在使用它的陣列之後(TIA 習慣把 VAR CONSTANT 放最後):先建立一次,輪到它時再依原本的順序放回去
            late = [] if into is not None else \
                [d for k, d in enumerate(decls) if d.get("const") and d["section"] != "external"
                 and any(not x.get("const") for x in decls[:k])]
            late = _const_order(late, decls)                # F2f:連同它引用的其他常數,依相依順序建立
            again = {id(d) for d in late}
            for k, d in enumerate([*late, *decls]):
                if k >= len(late) and id(d) in again:
                    self.vars.pop(d["name"].lower(), None)
                try:
                    self._declare(d)
                except (STError, TypeError, ValueError, KeyError, ArithmeticError) as e:
                    if d.get("line") and not str(e).startswith("line "):
                        raise STError(f"line {d['line']}: {d['name']}: {e}") from None
                    raise
        finally:
            if saved is not None:
                self._set_scope(saved)
        return sc

    def _user_fb(self, key):
        if key in self.nest:
            raise STError(f"FUNCTION_BLOCK {self.udefs[key]['name']} contains an instance of itself (recursion is not allowed)")
        self.nest.append(key)
        try:
            return UserFB(self, self.udefs[key])
        finally:
            self.nest.pop()

    def _declare(self, d):
        """在目前的 scope 建立一個宣告的變數 / FB 實例 / STRUCT。"""
        n = d["name"].lower()
        if d["section"] == "external":  # 參照全域變數,不另外配置
            if n not in self.gnames:
                raise STError(f"VAR_EXTERNAL {d['name']} has no matching VAR_GLOBAL")
            if d.get("const") and not self.gdecls[n].get("const"):
                raise STError(f"VAR_EXTERNAL CONSTANT {d['name']} refers to a writable VAR_GLOBAL")
            return
        self.section[n] = d["section"]
        self.meta[n] = d
        t = d["type"]
        if t in FB_TYPES or t.lower() in self.udefs:
            def make(t=t):
                return FB_TYPES[t]() if t in FB_TYPES else self._user_fb(t.lower())
            if d.get("array"):  # E3a 功能塊實例陣列
                if d["init"] is not None:
                    raise STError(f"array of function blocks {d['name']} cannot have an initialiser")
                dims, size = [], 1
                for dl, dh in d.get("dims") or [d["array"]]:
                    lo, hi = self.eval(dl), self.eval(dh)
                    if hi < lo:
                        raise STError(f"array {d['name']}: upper bound {hi} < lower bound {lo}")
                    dims.append((lo, hi))
                    size *= hi - lo + 1
                if size > MAX_LOOP:
                    raise STError(f"array of function blocks {d['name']} is too large ({size} instances)")
                disp = t if t in FB_TYPES else self.udefs[t.lower()]["name"]
                self.fbs[n] = FBArray(disp, dims, [make() for _ in range(size)])
            else:
                self.fbs[n] = make()
                self._fb_init(self.fbs[n], d)
            self.types[n] = t
            return
        if t.lower() in self.structs and d.get("array"):
            self._struct_array(d)
            return
        if t.lower() in self.structs:
            self._flatten(d["name"], t, d["init"], d["section"])
            return
        t, dflt = self._base_type(t)
        if t not in INT_RANGES and t not in SCALAR_TYPES:
            raise STError(f"unknown type {t} for {d['name']}")
        if t not in self.profile.types:
            raise STError(f"type {t} of {d['name']} not supported on profile {self.profile.name}")
        self.types[n] = t
        if d.get("array"):
            dims, size = [], 1
            for dl, dh in d.get("dims") or [d["array"]]:
                lo, hi = self.eval(dl), self.eval(dh)
                if hi < lo:
                    raise STError(f"array {d['name']}: upper bound {hi} < lower bound {lo}")
                dims.append((lo, hi))
                size *= hi - lo + 1
            if d["init"] is not None and d["init"][0] != "arrinit":
                raise STError(f"array {d['name']} needs an initialiser like [1, 2, 3]")
            init = d["init"][1] if d["init"] else []
            if len(init) > size:
                raise STError(f"array {d['name']}: too many initial values")
            vals = [self._cap(n, self.wrap(t, self.eval(x))) for x in init]
            self.arrays[n] = dims
            self.vars[n] = vals + [dflt] * (size - len(vals))
        else:
            self._scalar_init(d["name"], d["init"])
            self.vars[n] = self._cap(n, self.wrap(t, self.eval(d["init"]))) if d["init"] else dflt

    def _flatten(self, name, tname, init, section, stack=()):
        """STRUCT instance -> scalar variables 'name.field' (nested structs recurse)."""
        sd = self.structs[tname.lower()]
        if tname.lower() in stack:
            raise STError(f"recursive STRUCT {sd['name']}")
        given = {}
        if init is not None:
            if init[0] != "structinit":
                raise STError(f"{name}: STRUCT {sd['name']} needs an initialiser like (a := 1)")
            given = {k.lower(): v for k, v in init[1]}
        known = {f["name"].lower() for f in sd["fields"]}
        for k in given:
            if k not in known:
                raise STError(f"{name}: STRUCT {sd['name']} has no field {k}")
        for f in sd["fields"]:
            key = f"{name}.{f['name']}"
            fi = given.get(f["name"].lower(), f["init"])
            ft = f["type"]
            if f.get("array"):
                self._array_field(key, f, fi, section)
                continue
            if ft.lower() in self.structs:
                self._flatten(key, ft, fi, section, stack + (tname.lower(),))
                continue
            ft, dflt = self._base_type(ft)
            if ft not in INT_RANGES and ft not in SCALAR_TYPES:
                raise STError(f"unknown type {ft} for field {key}")
            if ft not in self.profile.types:
                raise STError(f"type {ft} of {key} not supported on profile {self.profile.name}")
            self._scalar_init(key, fi)
            n = key.lower()
            self.section[n] = section
            self.types[n] = ft
            self.disp[n] = key
            self.meta[n] = f
            self.vars[n] = self._cap(n, self.wrap(ft, self.eval(fi))) if fi is not None else dflt

    def _base_type(self, t):
        """宣告型別 → (儲存用型別, 預設值);列舉型別以基底整數型別儲存、預設值為其預設成員(IEC:第一個)。"""
        ed = self.enums.get(t.lower())
        if ed is None:
            return t, default(t)
        return ed["base"], dict((n.upper(), v) for n, v in ed["values"])[ed["default"].upper()]

    def enum_of(self, name):
        """程式層變數(可含 STRUCT 欄位、陣列索引,例 `axes[2].state`)的列舉型別定義;不是列舉傳回 None。"""
        key = re.sub(r"\[[^\]]*\]", "", name.lower())
        parts = key.split(".")
        d = (self.gscope or self._get_scope())["meta"].get(parts[0])
        if d is None:
            return None
        t = d["type"]
        for f in parts[1:]:  # STRUCT 欄位或自訂 FB 實例的成員(情境 expect `ax.state`)
            sd = self.structs.get(t.lower())
            items = sd["fields"] if sd else (self.udefs[t.lower()]["decls"] if t.lower() in self.udefs else [])
            fd = next((x for x in items if x["name"].lower() == f), None)
            if fd is None:
                return None
            t = fd["type"]
        return self.enums.get(t.lower())

    def enum_literal(self, name, text):
        """外部給值(情境 set/expect、UI 強制、CLI --set)的列舉文字 → 整數:`RUN`、`E_State#RUN`、`E_State.RUN`。
        name 不是列舉變數或 text 不是字串時原樣傳回。"""
        ed = self.enum_of(name) if isinstance(text, str) else None
        if ed is None:
            return text
        t = text.strip()
        m = re.fullmatch(r"(\w+)\s*[#.]\s*(\w+)", t)
        if m:
            if m[1].lower() != ed["name"].lower():
                raise STError(f"{name} is {ed['name']}, cannot take {t}")
            t = m[2]
        if re.fullmatch(r"-?\d+", t):
            return int(t)
        for vn, v in ed["values"]:
            if vn.upper() == t.upper():
                return v
        raise STError(f"{t} is not a value of {ed['name']} ({', '.join(n for n, _ in ed['values'])})")

    @staticmethod
    def _scalar_init(name, init):
        if init is not None and init[0] in ("arrinit", "structinit"):
            kind = "array" if init[0] == "arrinit" else "STRUCT"
            raise STError(f"{name} is not {'an array' if kind == 'array' else 'a STRUCT'}; "
                          f"{kind} initialiser not allowed")

    def _array_field(self, key, f, fi, section):
        """STRUCT field `f : ARRAY[..] OF scalar` -> array variable 'inst.f'."""
        ft = f["type"]
        if ft.lower() in self.structs:
            raise STError(f"field {key}: ARRAY OF STRUCT inside STRUCT is not supported")
        ft, dflt = self._base_type(ft)
        if ft not in INT_RANGES and ft not in SCALAR_TYPES:
            raise STError(f"unknown type {ft} for field {key}")
        if ft not in self.profile.types:
            raise STError(f"type {ft} of {key} not supported on profile {self.profile.name}")
        if fi is not None and fi[0] != "arrinit":
            raise STError(f"{key}: ARRAY field needs an initialiser like [1, 2, 3]")
        dims, size = [], 1
        for dl, dh in f.get("dims") or [f["array"]]:
            lo, hi = self.eval(dl), self.eval(dh)
            if hi < lo:
                raise STError(f"array {key}: upper bound {hi} < lower bound {lo}")
            dims.append((lo, hi))
            size *= hi - lo + 1
        init = fi[1] if fi else []
        if len(init) > size:
            raise STError(f"array {key}: too many initial values")
        vals = [self.wrap(ft, self.eval(x)) for x in init]
        n = key.lower()
        self.section[n] = section
        self.types[n] = ft
        self.disp[n] = key
        self.arrays[n] = dims
        self.vars[n] = vals + [dflt] * (size - len(vals))

    def _struct_array(self, d):
        """ARRAY OF STRUCT -> one array per (flattened) field, key 'arr.field'."""
        dims, size = [], 1
        for dl, dh in d.get("dims") or [d["array"]]:
            lo, hi = self.eval(dl), self.eval(dh)
            if hi < lo:
                raise STError(f"array {d['name']}: upper bound {hi} < lower bound {lo}")
            dims.append((lo, hi))
            size *= hi - lo + 1
        before = set(self.vars)
        self._flatten(d["name"], d["type"], None, d["section"])
        for k in set(self.vars) - before:
            if k in self.arrays:  # 陣列欄位:外層維度在前(列優先),每個元素佔一段連續區塊
                self.vars[k] = list(self.vars[k]) * size
                self.arrays[k] = dims + self.arrays[k]
            else:
                self.vars[k] = [self.vars[k]] * size
                self.arrays[k] = dims
        self.sarr[d["name"].lower()] = dims
        items = d["init"][1] if d["init"] else []
        if d["init"] and d["init"][0] != "arrinit":
            raise STError(f"{d['name']}: ARRAY OF STRUCT needs an initialiser like [(a := 1), (a := 2)]")
        if len(items) > size:
            raise STError(f"array {d['name']}: too many initial values")
        tmp = "__init"
        for pos, it in enumerate(items):
            if it[0] != "structinit":
                raise STError(f"{d['name']}: element initialiser must be a STRUCT value like (a := 1)")
            self._flatten(tmp, d["type"], it, d["section"])
            for k in [k for k in self.vars if k.startswith(tmp + ".")]:
                dst = d["name"].lower() + k[len(tmp):]
                v = self.vars.pop(k)
                if isinstance(v, list):
                    self.vars[dst][pos * len(v):(pos + 1) * len(v)] = v
                else:
                    self.vars[dst][pos] = v
                for tbl in (self.section, self.types, self.disp, self.arrays, self.meta):
                    tbl.pop(k, None)

    def _sa_resolve(self, e):
        """a[i].f / a[i].m.f on an ARRAY OF STRUCT -> (array key, [indexes]) or None."""
        fields = []
        while e[0] == "member":
            fields.insert(0, e[2].lower())
            e = e[1]
        if e[0] != "index" or not fields:
            return None
        idx = []
        while e[0] == "index":
            idx.append(self.eval(e[2]))
            e = e[1]
        if e[0] != "var" or e[1].lower() not in self.sarr:
            return None
        key = e[1].lower() + "." + ".".join(fields)
        if key not in self.arrays:
            raise STError(f"unknown member {key}")
        return key, idx[::-1]

    def _sa_scalar(self, r):
        key, idx = r
        if len(self.arrays[key]) > len(idx):
            raise STError(f"array {key.split('.', 1)[1]} used without index")

    def _sa_outer(self, key):
        """外層(ARRAY OF STRUCT)維度數;key 不屬於 ARRAY OF STRUCT 時為 0。"""
        dims = self.sarr.get(key.split(".", 1)[0])
        return len(dims) if dims is not None and "." in key else 0

    def _sa_slot(self, key, idx):
        """ARRAY OF STRUCT 欄位 key 在元素 idx 的位置:純量欄位 -> int;陣列欄位 -> slice(整段)。"""
        dims = self.arrays[key]
        no = self._sa_outer(key)
        if no and len(idx) == no and len(dims) > no:
            inner = 1
            for lo, hi in dims[no:]:
                inner *= hi - lo + 1
            flat = 0
            for (lo, hi), ix in zip(dims[:no], idx):
                if not lo <= ix <= hi:
                    raise STError(f"array index {ix} out of range [{lo}..{hi}] for {key.split('.')[0]}")
                flat = flat * (hi - lo + 1) + (ix - lo)
            return slice(flat * inner, (flat + 1) * inner)
        return self._elem(key, idx)

    def _path(self, e):
        """var/member chain -> lowercase dotted name (None if not a plain chain)."""
        if e[0] == "var":
            return e[1].lower()
        if e[0] == "member":
            b = self._path(e[1])
            return None if b is None else f"{b}.{e[2].lower()}"
        return None

    def _reinit_temps(self, sc, decls):
        """VAR_TEMP 不保留跨週期/跨呼叫的值:每次執行前重新初始化。"""
        temps = [d for d in decls if d["section"] == "temp"]
        for d in temps:  # 先清掉舊值(含 STRUCT 展開的 name.field),否則 ARRAY OF STRUCT 重建時會沿用舊鍵
            n = d["name"].lower()
            for tbl in ("vars", "types", "arrays", "sarr", "fbs"):
                for k in [k for k in sc[tbl] if k == n or k.startswith(n + ".")]:
                    del sc[tbl][k]
        if temps:
            self._build(temps, into=sc)

    def restart(self, warm=True):
        """模擬斷電再上電。warm:RETAIN / PERSISTENT 變數保留,其餘回到初始值;cold:全部回到初始值。"""
        old = self._get_scope()
        sc = self._image(self._build(self.ast["decls"], top=True))
        if warm:
            self._carry_retain(old, sc, self.ast["decls"])
        self._set_scope(sc)

    def _image(self, sc):
        """位址重疊的直接位址變數改用共用記憶體(M37);沒有重疊時維持一般 dict。"""
        decls = [dict(d, type=self._base_type(d["type"])[0]) for d in self.ast["decls"]]  # 列舉 → 基底整數型別
        img = ProcessImage(decls, sc["types"], self.profile.name.startswith("siemens"))
        if img:
            sc["vars"] = LocatedVars(sc["vars"], img)
        self.image = img
        return sc

    def _carry_retain(self, old, new, decls):
        """把 RETAIN 變數的值從舊 scope 搬到新 scope;非 RETAIN 的自訂 FB 實例則往內遞迴,
        保留該 FB 內部宣告為 VAR RETAIN 的變數(其餘內部變數回初值)。"""
        for d in decls:
            n = d["name"].lower()
            if d.get("retain"):
                for tbl in ("vars", "fbs"):
                    for k, v in old[tbl].items():
                        if k == n or k.startswith(n + "."):
                            new[tbl][k] = v
            elif isinstance(old["fbs"].get(n), UserFB) and isinstance(new["fbs"].get(n), UserFB):
                self._carry_retain(old["fbs"][n].sc, new["fbs"][n].sc, new["fbs"][n].d["decls"])
            elif isinstance(old["fbs"].get(n), FBArray) and isinstance(new["fbs"].get(n), FBArray):
                for a, b in zip(old["fbs"][n].items, new["fbs"][n].items):  # 實例陣列:逐元素保留內部 RETAIN
                    if isinstance(a, UserFB) and isinstance(b, UserFB):
                        self._carry_retain(a.sc, b.sc, b.d["decls"])

    def _const_guard(self, target):
        b = target
        while b[0] in ("index", "member"):
            b = b[1]
        if b[0] == "var" and (self.meta.get(b[1].lower()) or {}).get("const"):
            raise STError(f"write to CONSTANT {b[1]}")

    def _exec_in(self, sc, body):
        """Run `body` with `sc` as the active variable scope (RETURN ends the body)."""
        self.depth += 1
        if self.depth > MAX_DEPTH:
            self.depth -= 1
            raise STError("call depth exceeded (recursion is not allowed in IEC 61131-3)")
        saved = self._get_scope()
        self._set_scope(sc)
        try:
            self.run(body)
        except _Return:
            pass
        finally:
            self._set_scope(saved)
            self.depth -= 1

    def call_function(self, fn, args):
        decls = fn["decls"] + [{"name": fn["name"], "type": fn["type"], "section": "local",
                                "init": None, "array": None}]
        sc = self._build(decls)
        ins = [d["name"].lower() for d in fn["decls"] if d["section"] in ("input", "inout")]
        outs, pos = [], 0
        for name, op, e in args:
            if op == "=>":
                outs.append((name, e))
                continue
            if name is None:
                if pos >= len(ins):
                    raise STError(f"too many arguments for function {fn['name']}")
                key, pos = ins[pos], pos + 1
            else:
                key = name.lower()
                if key not in ins:
                    raise STError(f"function {fn['name']} has no input {name}")
            if key in sc["arrays"]:
                self._copy_array_in(sc, key, e, fn["name"])
            elif self._struct_param(sc, key):
                self._copy_struct_in(sc, key, e, fn["name"])
            else:
                sc["vars"][key] = self._cap(key, self.wrap(sc["types"][key], self.eval(e)), sc["meta"])
        self._exec_in(sc, fn["body"])
        for name, e in outs:
            if self._struct_param(sc, name.lower()):
                self._copy_struct_out(sc, name.lower(), e, fn["name"])
            else:
                self.assign(e, sc["vars"][name.lower()])
        self._write_back(fn["decls"], args, lambda k: sc["vars"][k], ins, fn["name"], sc)
        return sc["vars"][fn["name"].lower()]

    def _whole_array(self, e):
        """bare array reference `a` / `s.f` / `fb.arr` (no index) -> array key in the current scope, else None."""
        p = self._path(e) if e[0] in ("var", "member") else None
        if p is None:
            return None
        return p if p in self.arrays else None  # ARRAY OF STRUCT (sarr) is not a plain array

    def _arr_ref(self, e):
        """整個陣列參照 -> (key, 形狀, slice|None):`a`、`s.f`,或 ARRAY OF STRUCT 元素的陣列欄位 `a[i].f`。"""
        k = self._whole_array(e)
        if k is not None:
            return k, self._shape(self.arrays[k]), None
        if e[0] == "member":
            try:
                r = self._sa_resolve(e)
            except STError:  # 例如 a[i].sub(巢狀 STRUCT,不是陣列欄位)
                return None
            if r and len(self.arrays[r[0]]) > len(r[1]):
                return r[0], self._shape(self.arrays[r[0]][len(r[1]):]), self._sa_slot(*r)
        return None

    def _arr_get(self, ref):
        k, _, sl = ref
        return self.vars[k] if sl is None else self.vars[k][sl]

    def _arr_set(self, ref, vals):
        k, _, sl = ref
        vals = [self.wrap(self.types[k], v) for v in vals]
        if sl is None:
            self.vars[k] = vals
        else:
            self.vars[k][sl] = vals

    @staticmethod
    def _shape(dims):
        return [hi - lo + 1 for lo, hi in dims]

    def _copy_array_in(self, sc, key, e, owner):
        """copy-in of a whole-array argument into array parameter `key` of scope `sc`."""
        ref = self._arr_ref(e)
        if ref is None:
            raise STError(f"parameter {key} of {owner} is an ARRAY; pass a whole array variable "
                          "(ARRAY OF STRUCT arguments are not supported yet)")
        if ref[1] != self._shape(sc["arrays"][key]):
            raise STError(f"array {self.disp.get(ref[0], ref[0])} {ref[1]} does not match "
                          f"parameter {key} of {owner} {self._shape(sc['arrays'][key])}")
        t = sc["types"][key]
        sc["vars"][key] = [self.wrap(t, v) for v in self._arr_get(ref)]

    def _struct_param(self, sc, key):
        d = sc["meta"].get(key)
        return d is not None and not d.get("array") and d["type"].lower() in self.structs

    def _struct_arg(self, sc, key, e, owner):
        """整個 STRUCT 當引數:(呼叫端欄位 {後綴: (鍵, 位置)}, 參數欄位 {後綴: 鍵});型別不同時報錯。"""
        ref, pre = self._fields_of(e), key + "."
        dst = {k[len(pre):]: k for k in _prefixed(sc["vars"], pre)}
        if ref is None or set(ref) != set(dst):
            raise STError(f"parameter {key} of {owner} is a STRUCT; pass a STRUCT of the same type")
        return ref, dst

    def _copy_struct_in(self, sc, key, e, owner):
        ref, dst = self._struct_arg(sc, key, e, owner)
        for suffix, (k, pos) in ref.items():
            v = self.vars[k] if pos is None else self.vars[k][pos]
            sc["vars"][dst[suffix]] = list(v) if isinstance(v, list) else v

    def _copy_struct_out(self, sc, key, e, owner):
        ref, dst = self._struct_arg(sc, key, e, owner)
        for suffix, (k, pos) in ref.items():
            v = sc["vars"][dst[suffix]]
            v = list(v) if isinstance(v, list) else v
            if pos is None:
                self.vars[k] = v
            else:
                self.vars[k][pos] = v

    def _array_copy(self, target, src):
        """whole-array assignment `a := b` (same shape); True if handled."""
        tr = self._arr_ref(target)
        if tr is None:
            return False
        tk = tr[0]
        self._const_guard(target)
        sr = self._arr_ref(src)
        if sr is None:
            raise STError(f"cannot assign a scalar to whole array {self.disp.get(tk, tk)}; use {self.disp.get(tk, tk)}[i]")
        if tr[1] != sr[1]:
            raise STError(f"array assignment needs the same shape: {tr[1]} vs {sr[1]}")
        self._arr_set(tr, list(self._arr_get(sr)))
        return True

    def _write_back(self, decls, args, getter, ins, owner, sc):
        """Copy VAR_IN_OUT values back to the caller's variables."""
        io = {d["name"].lower() for d in decls if d["section"] == "inout"}
        if not io:
            return
        pos = 0
        for name, op, e in args:
            if op == "=>":
                continue
            if name is None:
                key, pos = (ins[pos] if pos < len(ins) else None), pos + 1
            else:
                key = name.lower()
            if key in io:
                if e[0] not in ("var", "index", "member"):
                    raise STError(f"VAR_IN_OUT {key} of {owner} needs a variable argument")
                if self._struct_param(sc, key):
                    self._const_guard(e)
                    self._copy_struct_out(sc, key, e, owner)
                    continue
                v = getter(key)
                if isinstance(v, list):
                    dst = self._arr_ref(e)
                    self._const_guard(e)
                    self._arr_set(dst, v)
                else:
                    self.assign(e, v)

    # -- external interface
    def _split_index(self, name):
        """'arr[3]' -> ('arr', 3); 'a[1].f[2]' -> ('a.f', [1, 2]); plain names -> (name, None)."""
        m = re.match(r"^(\w+)\[([^\]]*)\]\.([\w.]+)\[([^\]]*)\]$", name.lower().replace(" ", ""))
        if m:
            return f"{m[1]}.{m[3]}", [int(x) for x in (m[2] + "," + m[4]).split(",")]
        n = re.sub(r"^(\w+)\[([^\]]*)\]\.(.+)$", r"\1.\3[\2]", name.lower())
        if n.endswith("]") and "[" in n:
            base, _, idx = n[:-1].partition("[")
            return base, [int(x) for x in idx.split(",")]
        return n, None

    def _elem(self, base, idxs):
        if base not in self.arrays:
            raise STError(f"{base} is not an array")
        if not isinstance(idxs, (list, tuple)):
            idxs = [idxs]
        dims = self.arrays[base]
        if len(idxs) != len(dims):
            raise STError(f"{base} needs {len(dims)} index(es), got {len(idxs)}")
        flat = 0
        for (lo, hi), ix in zip(dims, idxs):
            if not lo <= ix <= hi:
                raise STError(f"array index {ix} out of range [{lo}..{hi}] for {base}")
            flat = flat * (hi - lo + 1) + (ix - lo)
        return flat

    def _chain(self, e):
        """index chain a[i][j] / a[i,j] -> (array name, [index values])."""
        idx = []
        while e[0] == "index":
            idx.append(self.eval(e[2]))
            e = e[1]
        name = self._path(e)
        if name is None and e[0] == "member":
            r = self._sa_resolve(e)  # a[i].f[j]:ARRAY OF STRUCT 的陣列欄位
            if r and len(self.arrays[r[0]]) > len(r[1]):
                return r[0], r[1] + idx[::-1]
        if name is None or name not in self.arrays:
            raise STError("indexing a non-array expression")
        return name, idx[::-1]

    # -- FB 實例成員(E3a:含實例陣列元素 `ax[2].busy`)
    def _fb_ref(self, e):
        """呼叫目標 / 成員存取的基底 → FB 實例:`t`、`ax[i]`、`grid[r, c]`;不是 FB 傳回 None。"""
        if e[0] == "var":
            fb = self.fbs.get(e[1].lower())
            if isinstance(fb, FBArray):
                raise STError(f"{e[1]} is an array of {fb.tname}; use {e[1]}[i]")
            return fb
        if e[0] != "index":
            return None
        idx, b = [], e
        while b[0] == "index":
            idx.append(b[2])
            b = b[1]
        if b[0] != "var":
            return None
        fa = self.fbs.get(b[1].lower())
        if fa is None:
            return None
        if not isinstance(fa, FBArray):
            raise STError(f"{b[1]} is not an array")
        return fa.at([self.eval(x) for x in reversed(idx)], b[1])

    @staticmethod
    def _fb_mtype(fb, m):
        """FB 成員 m 的宣告型別;沒有此成員傳回 None。"""
        if isinstance(fb, UserFB):
            return fb.sc["types"].get(m.lower())
        return {**fb.inputs_t, **fb.outputs_t}.get(m.upper())

    def _fb_get(self, fb, m, owner):
        if isinstance(fb, UserFB):
            return fb.v[m]
        if m.upper() not in fb.v:
            raise STError(f"{type(fb).__name__} {owner} has no member {m}")
        if self._et_watch is not None and m.upper() == "ET":  # E6:讀取計時器 ET 的實例不可快轉
            self._et_watch.add(id(fb))
        return fb.v[m.upper()]

    def _fb_set(self, fb, m, value, owner):
        if isinstance(fb, UserFB):
            if m.lower() in fb.sc["arrays"]:
                raise STError(f"{owner}.{m} is an array; use {owner}.{m}[i]")
            fb.v[m] = value
            return
        t = self._fb_mtype(fb, m)
        if t is None:  # 舊版會靜默新增欄位(例 t.FOO := 1),實際沒有作用
            raise STError(f"{type(fb).__name__} {owner} has no member {m}")
        fb.v[m.upper()] = self.wrap(t, value)

    def _fb_init(self, fb, d):
        """`t : TON := (PT := T#3s);`:宣告初值寫入 FB 輸入(IEC 表 41 / CODESYS)。"""
        init = d.get("init")
        if init is None:
            return
        if init[0] != "structinit":
            raise STError(f"line {d.get('line', 0)}: {d['name']} is a function block instance; "
                          "its initial value must look like (PT := T#1s)")
        for m, e in init[1]:
            self._fb_set(fb, m, self.eval(e), d["name"])

    def _fb_member_ref(self, name):
        """外部名稱 `t.Q` / `ax[2].busy` / `grid[1,2].done` → (實例, 成員, 基底名稱);不是 FB 成員傳回 None。"""
        m = _FB_ELEM.match(name)
        if m and isinstance(self.fbs.get(m[1].lower()), FBArray):
            try:
                idx = [int(x) for x in m[2].split(",")]
            except ValueError:
                raise STError(f"bad index in {name}") from None
            return self.fbs[m[1].lower()].at(idx, m[1]), m[3], f"{m[1]}[{m[2].replace(' ', '')}]"
        base, dot, mem = name.strip().partition(".")
        fb = self.fbs.get(base.strip().lower()) if dot and re.fullmatch(r"\s*\w+\s*", mem) else None
        if fb is None:
            return None
        if isinstance(fb, FBArray):
            raise STError(f"{base.strip()} is an array of {fb.tname}; use {base.strip()}[i].{mem.strip()}")
        return fb, mem.strip(), base.strip()

    def member_info(self, name):
        """FB 實例成員(`ax[2].busy`、`t.Q`)的 (宣告型別, 區段 input/output/inout/local);不是 FB 成員傳回 None。
        供 UI I/O 面板與波形顯示型別、決定能否強制。"""
        try:
            r = self._fb_member_ref(name)
        except STError:
            return None
        if r is None:
            return None
        fb, m, _ = r
        if isinstance(fb, UserFB):
            k = m.lower()
            if k not in fb.sc["types"]:
                return None
            d = fb.sc["meta"].get(k) or {}
            ed = self.enums.get(str(d.get("type", "")).lower())
            return (ed["name"] if ed else fb.sc["types"][k]), fb.sc["section"].get(k, "local")
        if m.upper() in fb.outputs_t:
            return fb.outputs_t[m.upper()], "output"
        if m.upper() in fb.inputs_t:
            return fb.inputs_t[m.upper()], "input"
        return None

    def set_input(self, name, value):
        n, idx = self._split_index(name)
        if n not in self.vars:
            r = self._fb_member_ref(name)
            if r is not None:  # E3a:強制 FB 實例成員(`ax[2].go`、`t[1].PT`、`t.PT`)
                fb, m, owner = r
                t = self._fb_mtype(fb, m)
                if t is None:
                    raise STError(f"{owner} has no member {m}")
                self._fb_set(fb, m, outside_value(self._base_type(t)[0], self.enum_literal(name, value), name), owner)
                return
            raise STError(f"unknown variable {name}")
        value = self.enum_literal(n, value)
        if (self.meta.get(n.split(".")[0]) or {}).get("const"):
            raise STError(f"{name} is CONSTANT and cannot be forced")
        if idx is not None:
            self.vars[n][self._elem(n, idx)] = self._cap(n, self.wrap(self.types[n], outside_value(self.types[n], value, name)))
        elif n in self.arrays:
            raise STError(f"{name} is an array; use {name}[i]")
        else:
            self.vars[n] = self._cap(n, self.wrap(self.types[n], outside_value(self.types[n], value, name)))

    def get(self, name):
        m = _FB_ELEM.match(name)
        if m and isinstance(self.fbs.get(m[1].lower()), FBArray):  # E3a `ax[2].busy`、`t[0].Q`
            fb, mem, owner = self._fb_member_ref(name)
            return self._fb_get(fb, mem, owner)
        n = re.sub(r"^(\w+)\[([^\]]*)\]\.(.+)$", r"\1.\3[\2]", name.lower())
        if n.endswith("]"):
            base, idx = self._split_index(name)
            if base not in self.vars:
                raise STError(f"unknown variable {name}")
            return self.vars[base][self._elem(base, idx)]
        if "." in n and n not in self.vars:
            r = self._fb_member_ref(name)
            if r is None:
                raise STError(f"unknown variable {name}")
            return self._fb_get(*r)
        if n not in self.vars:
            raise STError(f"unknown variable {name}")
        return self.vars[n]

    def snapshot(self):
        out = {}
        for n, v in self.vars.items():
            if n in self.arrays:
                dims = self.arrays[n]
                for i, x in enumerate(v):
                    sub, r = [], i
                    for lo, hi in reversed(dims):
                        w = hi - lo + 1
                        sub.append(lo + r % w)
                        r //= w
                    sub = sub[::-1]
                    ix = ",".join(map(str, sub))
                    base, dot, rest = n.partition(".")
                    if dot and base in self.sarr:
                        no = len(self.sarr[base])
                        fld = self.disp.get(n, n).partition('.')[2]
                        if len(sub) > no:
                            fld += "[" + ",".join(map(str, sub[no:])) + "]"
                        ox = ",".join(map(str, sub[:no]))
                        out[f"{self.names.get(base, base)}[{ox}].{fld}"] = x
                    else:
                        out[f"{self.names.get(n) or self.disp.get(n, n)}[{ix}]"] = x
            else:
                out[self.names.get(n) or self.disp.get(n, n)] = v
        for n, fa in self.fbs.items():  # E3a 實例陣列:每個元素的純量輸出(`ax[1].busy`、`t[0].Q`、`t[0].ET`)
            if isinstance(fa, FBArray):
                for ix, fb in fa.indexed()[:FB_SNAPSHOT_MAX]:
                    for m in self._fb_outputs(fb):  # 顯示用,不算程式讀取 ET(E6)
                        out[f"{self.names.get(n, n)}[{ix}].{m}"] = fb.v[m] if isinstance(fb, UserFB) else fb.v[m.upper()]
        return out

    @staticmethod
    def _fb_outputs(fb):
        """FB 的純量 VAR_OUTPUT 名稱(宣告順序;陣列 / STRUCT 輸出不列)。"""
        if isinstance(fb, UserFB):
            return [d["name"] for d in fb.d["decls"]
                    if d["section"] == "output" and d["name"].lower() in fb.sc["vars"]
                    and d["name"].lower() not in fb.sc["arrays"]]
        return list(fb.outputs_t)

    def scan(self, cycles=1, fast=False):
        """執行 cycles 個掃描週期。fast=True(E6 長時程模擬):狀態只剩計時器經過時間在變的區間直接快轉,
        結果(所有變數、FB 內部狀態、CASE 覆蓋率、週期數 / 時間)與逐週期執行完全相同,見 ff_begin / ff_end。"""
        n = 0
        while n < cycles:
            probe = fast and cycles - n > 1 and self.ff_begin()
            try:
                self._scan1()
            except BaseException:
                self._ff0 = self._et_watch = None
                raise
            n += 1
            if probe:
                n += self.ff_end(cycles - n)

    def _scan1(self):
        self._reinit_temps(self._get_scope(), self.ast["decls"])
        try:
            self.run(self.ast["body"])
        except _Return:
            pass
        except _Exit:
            raise STError("EXIT used outside of a loop")
        self.cycles += 1
        self.time_ms += self.scan_ms
        if self.deadline is not None and not self.cycles & 255 and time.monotonic() > self.deadline:
            raise STError(f"stopped after {self.cycles:,} scans: the time limit is used up; use fewer cycles, "
                          "a longer scan period, or run it with plc-st test")

    # -- E6 長時程模擬:計時器快轉
    # 探測:記下掃描前的完整狀態 → 執行一個真正的掃描週期 →(情境可在此求值不變式 / observe)→ 比對。
    # 若除了「計時器(TON/TOF/TP 與 LTON 等變體)的經過時間 el / ET 往前走」以外狀態完全相同,
    # 且沒有任何程式碼 / 不變式 / observe 讀取前進中計時器的 ET,下一個週期必然走完全相同的路徑、
    # 只差計時器再前進同樣的量 → 直接跳到「下一個計時器到期(Q 改變)之前」,到期那一週期照常逐週期執行。
    # 狀態完全不變(沒有計時器在走)時可跳過全部剩餘週期。無法保證時(讀取 ET、浮點時間、計時器倒退……)不快轉。
    FF_BACKOFF_MAX = 16
    FF_MIN_GAIN = 4

    def ff_begin(self):
        """開始探測(呼叫端接著執行 1 個掃描週期,再呼叫 ff_end)。近期探測失敗時暫不探測,傳回 False。"""
        if self._ff_wait > 0:
            self._ff_wait -= 1
            return False
        self._ff0 = self._ff_capture()
        self._ff_cov0 = ({sid: dict(rec["hits"]) for sid, rec in self.coverage.items()}
                         if self.coverage is not None else None)
        self._et_watch = set()
        return True

    def ff_end(self, max_skip):
        """結束探測;條件成立時跳過最多 max_skip 個週期,傳回實際跳過的週期數(0 = 不快轉)。"""
        watch, self._et_watch = self._et_watch, None
        (s0, t0), self._ff0 = self._ff0, None
        k = self._ff_skip(s0, t0, watch, max_skip) if max_skip > 0 else 0
        if k <= 0:
            if max_skip > 0:
                self._ff_wait = min(self.FF_BACKOFF_MAX, self._ff_back * 2 or 1)
                self._ff_back = self._ff_wait
            return 0
        # 跳得很短(例:500 ms 閃爍計時器)時探測成本高於節省,比照失敗暫緩探測;跳躍本身仍有效
        self._ff_back = 0 if k >= self.FF_MIN_GAIN else min(self.FF_BACKOFF_MAX, self._ff_back * 2 or 1)
        self._ff_wait = self._ff_back
        return k

    def _ff_skip(self, s0, t0, watch, max_skip):
        s1, t1 = self._ff_capture()
        if s0 != s1 or len(t0) != len(t1):
            return 0
        k, moving = max_skip, []
        for (fa, e0), (fb, e1) in zip(t0, t1):
            if fa is not fb or type(e0) is not int or type(e1) is not int:
                return 0
            d = e1 - e0
            if d == 0:
                continue
            pt = fb.v["PT"]
            if d < 0 or id(fb) in watch or type(pt) is not int or e1 >= pt or fb.v["ET"] != e1:
                return 0
            # F2f:停止呼叫一段時間後重新呼叫的那一週期,一次補上整段經過時間(d > 掃描週期),下一週期起才回到一個掃描週期
            # → 不能拿來外推(原本每個跳過的週期都加整段時間,1 秒的 TON 只過 200 ms 就到時)
            if d != self.scan_ms:
                return 0
            k = min(k, (pt - e1 - 1) // d)  # 最大的 k 使 e1 + k·d < PT(跳過的週期內 Q 都不會改變)
            moving.append((fb, d))
        if k <= 0:
            return 0
        for fb, d in moving:
            fb.el += k * d
            fb.v["ET"] = fb.el
        for fb, _ in t1:  # 探測週期有被呼叫的計時器,跳過的週期也都會被呼叫 → 上次呼叫時刻一起前進
            if getattr(fb, "at", None) == self.time_ms - self.scan_ms:
                fb.at += k * self.scan_ms
        if self._ff_cov0 is not None:  # CASE 覆蓋率命中次數:每個跳過的週期與探測週期相同
            for sid, rec in self.coverage.items():
                before = self._ff_cov0.get(sid, {})
                for h, c in list(rec["hits"].items()):
                    if c > before.get(h, 0):
                        rec["hits"][h] = c + k * (c - before.get(h, 0))
        self.cycles += k
        self.time_ms += k * self.scan_ms
        self.ff_stats["jumps"] += 1
        self.ff_stats["skipped"] += k
        return k

    def _ff_capture(self):
        """(非計時器時間的完整狀態清單, [(計時器實例, el)])。"""
        out, timers = [], []
        self._ff_walk(self._get_scope(), out, timers)
        return out, timers

    def _ff_walk(self, sc, out, timers):
        for k, v in dict.items(sc["vars"]):  # _Linked:只列本地(全域在程式 scope 已列過)
            out.append((k, v.copy() if isinstance(v, list) else v))
        for k, fb in dict.items(sc["fbs"]):
            out.append(k)
            self._ff_fb(fb, out, timers)

    def _ff_fb(self, fb, out, timers):
        if isinstance(fb, FBArray):
            for x in fb.items:
                self._ff_fb(x, out, timers)
        elif isinstance(fb, UserFB):
            self._ff_walk(fb.sc, out, timers)
        else:
            if isinstance(fb, _TIMERS):
                timers.append((fb, fb.el))
                el = fb.el
                # ET 與 el 的差(正常為 0)也列入:程式直接改寫 ET 時不會被誤判為不變
                out.append(fb.v["ET"] - el if type(fb.v["ET"]) is int and type(el) is int else (fb.v["ET"], el))
            out.append(tuple(x for x in fb.v.items() if x[0] != "ET" or not isinstance(fb, _TIMERS)))
            out.append(tuple(x for x in vars(fb).items() if x[0] not in ("v", "el", "at")))

    # -- execution
    @staticmethod
    def _stmt_line(s, at):
        """敘述的行號(錯誤訊息用);at = IF 的第幾個條件。語法樹各敘述的行號位置見 parser。"""
        op = s[0]
        if op == "if":
            return s[3][at] if len(s) > 3 and at < len(s[3]) else 0
        k = {"assign": 3, "call": 3, "case": 4, "for": 6, "while": 3, "repeat": 3 if at else 4}.get(op, 99)
        return s[k] if len(s) > k and isinstance(s[k], int) else 0

    def run(self, stmts):
        for s in stmts:
            at = 0
            try:
                op = s[0]
                if op == "assign":
                    if not self._array_copy(s[1], s[2]) and not self._struct_copy(s[1], s[2]):
                        self.assign(s[1], self.eval(s[2]))
                elif op == "call":
                    self.call_fb(s[1], s[2])
                elif op == "if":
                    for at, (cond, body) in enumerate(s[1]):
                        if self.eval(cond):
                            self.run(body)
                            break
                    else:
                        self.run(s[2])
                elif op == "case":
                    self._case(s)
                elif op == "for":
                    self.for_loop(s)
                elif op == "while":
                    n = 0
                    while self.eval(s[1]):
                        n += 1
                        if n > MAX_LOOP:
                            raise STError(f"WHILE exceeded iteration limit ({MAX_LOOP:,} iterations in one scan)")
                        try:
                            self.run(s[2])
                        except _Exit:
                            break
                        except _Continue:
                            pass
                elif op == "repeat":
                    n = 0
                    while True:
                        n += 1
                        if n > MAX_LOOP:
                            raise STError(f"REPEAT exceeded iteration limit ({MAX_LOOP:,} iterations in one scan)")
                        try:
                            self.run(s[1])
                        except _Exit:
                            break
                        except _Continue:
                            pass
                        at = 1
                        if self.eval(s[2]):
                            break
                        at = 0
                elif op == "exit":
                    raise _Exit()
                elif op == "continue":
                    raise _Continue()
                elif op == "return":
                    raise _Return()
            except (STError, TypeError, ValueError, KeyError, ArithmeticError) as e:
                # 執行期錯誤補上行號(最內層先補,外層不重複),讓 UI 能標記到正確行;
                # 型別不合等 Python 例外(檢查器漏掉的寫法)也轉成 STError,不讓指令列印出 traceback
                msg = str(e) if isinstance(e, STError) else f"cannot evaluate this statement ({type(e).__name__}: {e})"
                ln = 0 if msg.startswith("line ") else self._stmt_line(s, at)
                if ln or not isinstance(e, STError):
                    raise STError(f"line {ln}: {msg}" if ln else msg) from None
                raise

    def _case(self, s):
        """CASE:選擇子只求值一次,依序比對標籤 / 範圍。"""
        v = self.eval(s[1])
        hit = None
        for ai, (labels, _) in enumerate(s[2]):
            for li, (lo, hi) in enumerate(labels):
                if (self.eval(lo) <= v <= self.eval(hi)) if hi else v == self.eval(lo):
                    hit = (ai, li)
                    break
            if hit:
                break
        if self.coverage is not None:  # E4 CASE 狀態覆蓋率(情境測試時啟用)
            record_case(self.coverage, s, hit if hit else ("else" if s[3] or s[6] else None), v)  # `ELSE ;` 也算有寫 ELSE
        self.run(s[2][hit[0]][1] if hit else s[3])

    def for_loop(self, s):
        var, a, b, step, body = s[1:6]
        n = var.lower()
        if n not in self.vars:
            raise STError(f"unknown variable {var}")
        self._const_guard(("var", var))
        i, end, st = self.eval(a), self.eval(b), self.eval(step)
        if st == 0:
            raise STError("FOR step is 0")
        count = 0
        while (i <= end) if st > 0 else (i >= end):
            count += 1
            if count > MAX_LOOP:
                raise STError(f"FOR exceeded iteration limit ({MAX_LOOP:,} iterations in one scan)")
            self.vars[n] = self.wrap(self.types[n], i)
            try:
                self.run(body)
            except _Exit:
                break
            except _Continue:
                pass
            i += st
        else:
            self.vars[n] = self.wrap(self.types[n], i)

    def _fields_of(self, e):
        """flattened {suffix: (key, flat index|None)} of a STRUCT value expression
        (plain instance, or element / nested member of an ARRAY OF STRUCT), or None."""
        p = self._path(e)
        if p is not None:
            if p in self.vars:
                return None
            pre = p + "."
            f = {k[len(pre):]: (k, None) for k in _prefixed(self.vars, pre)}
            return f or None
        fields, b = [], e
        while b[0] == "member":
            fields.insert(0, b[2].lower())
            b = b[1]
        base = b
        while base[0] == "index":
            base = base[1]
        if b[0] != "index" or base[0] != "var" or base[1].lower() not in self.sarr:
            return None
        idx = []
        while b[0] == "index":
            idx.append(self.eval(b[2]))
            b = b[1]
        name, idx = b[1].lower(), idx[::-1]
        pre = ".".join([name] + fields) + "."
        f = {k[len(pre):]: (k, self._sa_slot(k, idx)) for k in _prefixed(self.arrays, pre)}
        return f or None

    def _struct_copy(self, target, src):
        """whole-STRUCT assignment `a := b` (same type); True if handled."""
        tf = self._fields_of(target)
        if tf is None:
            return False
        sf = self._fields_of(src)
        if sf is None or set(sf) != set(tf):
            raise STError("STRUCT assignment needs a STRUCT of the same type")
        def get(r):
            return self.vars[r[0]] if r[1] is None else self.vars[r[0]][r[1]]

        vals = {k: (list(v) if isinstance(v, list) else v) for k, v in ((k, get(sf[k])) for k in tf)}
        for k, (key, pos) in tf.items():
            old = self.vars[key] if pos is None else self.vars[key][pos]
            if isinstance(old, list) != isinstance(vals[k], list) or (
                    isinstance(old, list) and len(old) != len(vals[k])):
                raise STError("STRUCT assignment needs a STRUCT of the same type")
            if pos is None:
                self.vars[key] = vals[k]
            else:
                self.vars[key][pos] = vals[k]
        return True

    def assign(self, target, value):
        if target[0] == "enum":
            raise STError(f"cannot assign to enumeration value {target[1]}#{target[2]}")
        self._const_guard(target)
        if target[0] == "var":
            n = target[1].lower()
            if n not in self.vars:
                raise STError(f"assignment to unknown variable {target[1]}")
            if n in self.arrays:
                raise STError(f"cannot assign whole array {target[1]}; use {target[1]}[i]")
            if self.section[n] == "input":
                pass  # allowed for testing; real PLCs forbid it (see validator, M4)
            self.vars[n] = self._cap(n, self.wrap(self.types[n], value))
        elif target[0] == "index":
            n, ix = self._chain(target)
            self.vars[n][self._elem(n, ix)] = self._cap(n, self.wrap(self.types[n], value))
        else:
            r = self._sa_resolve(target)
            if r:
                self._sa_scalar(r)
                self.vars[r[0]][self._elem(*r)] = self._cap(r[0], self.wrap(self.types[r[0]], value))
                return
            p = self._path(target)
            if p in self.arrays:
                raise STError(f"cannot assign whole array {self.disp.get(p, p)}; use {self.disp.get(p, p)}[i]")
            if p in self.vars:
                self.vars[p] = self._cap(p, self.wrap(self.types[p], value))
                return
            fb = self._fb_ref(target[1]) if target[1][0] in ("var", "index") else None
            if fb is None:
                raise STError(f"assignment to unknown member {p or _ref_text(target)}")
            self._fb_set(fb, target[2], value, _ref_text(target[1]))

    def call_fb(self, target, args):
        fb = self._fb_ref(target) if target[0] in ("var", "index") else None
        if fb is None and target[0] == "var" and target[1].lower() in self.ufuncs:
            self.call_function(self.ufuncs[target[1].lower()], args)  # function as statement
            return
        if fb is None:
            raise STError(f"{_ref_text(target)} is not a function block instance")
        outs, pos = [], 0
        for name, op, e in args:
            if name is None:  # f(x, y):依宣告順序對應輸入(IEC 非正式呼叫)
                ins = ([d["name"] for d in fb.d["decls"] if d["section"] in ("input", "inout")] if isinstance(fb, UserFB)
                       else list(fb.inputs_t))
                if pos >= len(ins):
                    raise STError(f"too many arguments for {_ref_text(target)}")
                name, pos = ins[pos], pos + 1
            if op == "=>":
                outs.append((name, e))
            elif isinstance(fb, UserFB) and name and name.lower() in fb.sc["arrays"]:
                self._copy_array_in(fb.sc, name.lower(), e, fb.d["name"])
            elif isinstance(fb, UserFB) and self._struct_param(fb.sc, name.lower()):
                self._copy_struct_in(fb.sc, name.lower(), e, fb.d["name"])
            elif isinstance(fb, FB):
                # 標準 FB:未知參數報錯(舊版靜默新增欄位,例:CTU 的 CODESYS 寫法 RESET 實際沒有作用),
                # 並依輸入型別截斷(例:PV := 70000 → INT)
                t = fb.inputs_t.get((name or "").upper())
                if t is None:
                    raise STError(f"{type(fb).__name__} has no input {name}")
                fb.v[name.upper()] = self.wrap(t, self.eval(e))
            else:
                fb.v[name.upper()] = self.eval(e)
        last, fb.at = getattr(fb, "at", None), self.time_ms  # 計時器經過時間 = PLC 時鐘差,不是呼叫次數 × 掃描週期
        fb.call(self.scan_ms if last is None else self.time_ms - last)
        for name, e in outs:
            if isinstance(fb, FB) and (name or "").upper() not in fb.outputs_t:
                raise STError(f"{type(fb).__name__} has no output {name}")
            if self._et_watch is not None and (name or "").upper() == "ET":
                self._et_watch.add(id(fb))
            if isinstance(fb, UserFB) and self._struct_param(fb.sc, name.lower()):
                self._copy_struct_out(fb.sc, name.lower(), e, fb.d["name"])
                continue
            self.assign(e, fb.v[name.upper()])
        if isinstance(fb, UserFB):
            ins = [d["name"].lower() for d in fb.d["decls"] if d["section"] in ("input", "inout")]
            self._write_back(fb.d["decls"], args, lambda k: fb.v[k], ins, fb.d["name"], fb.sc)

    def eval(self, e):
        k = e[0]
        if k in ("num", "time", "bool", "str"):
            return e[1]
        if k == "dtlit":
            return e[2]
        if k == "enum":
            return self._enum_val(e[1], e[2]) if e[3] is None else e[3]
        if k == "var":
            n = e[1].lower()
            if n in self.arrays:
                raise STError(f"array {e[1]} used without index")
            if n in self.vars:
                return self.vars[n]
            if _prefixed(self.vars, n + "."):
                raise STError(f"STRUCT {e[1]} used without member")
            hits = self._enum_idx.get(e[1].upper())
            if hits:  # 情境不變式等另行解析的運算式:裸列舉名稱
                if len(hits) > 1:
                    raise STError(f"{e[1]} is ambiguous ({', '.join(h[0]['name'] for h in hits)}); "
                                  f"write {hits[0][0]['name']}#{e[1]}")
                return hits[0][1]
            raise STError(f"unknown variable {e[1]}")
        if k == "index":
            n, ix = self._chain(e)
            return self.vars[n][self._elem(n, ix)]
        if k == "member":
            r = self._sa_resolve(e)
            if r:
                self._sa_scalar(r)
                return self.vars[r[0]][self._elem(*r)]
            p = self._path(e)
            if p in self.arrays:
                raise STError(f"array {p} used without index")
            if p in self.vars:
                return self.vars[p]
            if e[1][0] == "var" and e[1][1].lower() in self.enums and e[1][1].lower() not in self.fbs:
                return self._enum_val(e[1][1], e[2])  # E_State.RUN(另行解析的運算式)
            fb = self._fb_ref(e[1]) if e[1][0] in ("var", "index") else None
            if fb is None:
                raise STError(f"unknown member {p or _ref_text(e)}")
            return self._fb_get(fb, e[2], _ref_text(e[1]))
        if k == "not":
            v = self.eval(e[1])
            if isinstance(v, bool):
                return not v
            t = self._etype(e[1])
            return ~v & ((1 << BIT_WIDTH[t]) - 1) if t in _UNSIGNED else ~v
        if k == "neg":
            return -self.eval(e[1])
        if k == "func":
            uf = self.ufuncs.get(e[1].lower())
            if uf:
                return self.call_function(uf, e[2])
            name = e[1].upper()
            if name in ("SHL", "SHR", "ROL", "ROR"):
                return self._shift(name, _order_args(name, e[2]))
            f = FUNCS.get(name)
            if not f:
                raise STError(unknown_func(e[1], known=self.ufuncs))
            vals = [self.eval(a[2]) for a in _order_args(name, e[2])]
            if name in ("TO_STRING", "TO_WSTRING", "ANY_TO_STRING") and len(vals) == 1:
                t = self._etype(e[2][0][2])
                if t in TIME_TYPES:  # 通用轉換依引數型別輸出 T#1s500ms / TOD#12:00:00 ……
                    return fmt_time(t, vals[0])
            try:
                return f(*vals)
            except TypeError:
                raise STError(f"wrong number or type of arguments for {name}({len(vals)} given)") from None
            except (ValueError, OverflowError, ZeroDivisionError) as x:
                raise STError(f"{name}: {x}") from None
        if k == "bin":
            a, b = self.eval(e[2]), self.eval(e[3])
            if e[1] in _CMP_OPS and isinstance(a, float) and isinstance(b, float):
                # REAL 與字面值 / 未具型別運算式比較時以 REAL(單精度)比較:r = 0.1 為 TRUE(IEC 字面值取對方型別)
                ta, tb = self._etype(e[2]), self._etype(e[3])
                if "REAL" in (ta, tb) and "LREAL" not in (ta, tb):
                    a, b = to_real32(a), to_real32(b)
            return self.binop(e[1], a, b)
        raise STError(f"bad expression {e}")

    def _enum_val(self, tname, vname):
        ed, v = enum_value(self.enums, tname, vname)
        if ed is None:
            raise STError(f"unknown enumeration type {tname} (in {tname}#{vname})")
        if v is None:
            raise STError(f"{ed['name']} has no value {vname} ({', '.join(n for n, _ in ed['values'])})")
        return v

    def _cap(self, n, v, meta=None):
        """STRING(n) 宣告的長度上限:超過的部分截斷(與 CODESYS / TIA 相同)。"""
        d = (self.meta if meta is None else meta).get(n) if isinstance(v, str) else None
        lim = d.get("strlen") if d else None
        return v[:lim] if lim else v

    def _etype(self, e):
        """運算式的宣告型別(只用於位元寬度:變數、陣列元素、STRUCT 欄位、轉換函式、位移/位元運算);未知傳回 None。
        未具型別的整數字面值傳回 None(位移時依數值大小取 16/32/64 位元)。"""
        k = e[0]
        if k == "time":
            return "TIME"
        if k == "dtlit":
            return e[1]
        if k == "enum":
            ed = self.enums.get(e[1].lower())
            return ed["base"] if ed else None
        try:
            if k in ("var", "member", "index"):
                b = e
                while b[0] == "index":
                    b = b[1]
                p = self._path(b)
                if p is not None and p in self.types:
                    return self.types[p]
                if k != "var":
                    r = self._sa_resolve(e if k == "member" else b)
                    return self.types.get(r[0]) if r else None
                return None
            if k in ("not", "neg"):
                return self._etype(e[1])
            if k == "bin" and e[1] in ("AND", "OR", "XOR"):
                ts = [self._etype(e[2]), self._etype(e[3])]
                ts = [t for t in ts if t in BIT_WIDTH]
                return max(ts, key=BIT_WIDTH.get) if ts else None
            if k == "func":
                n = e[1].upper()
                if n in ("SHL", "SHR", "ROL", "ROR", "MOVE") and e[2]:
                    return self._etype(e[2][0][2])
                if "_TO_" in n or n.startswith("TO_"):
                    return n.rsplit("_TO_", 1)[-1] if "_TO_" in n else n[3:]
                uf = self.ufuncs.get(e[1].lower())
                return uf["type"] if uf else None
        except STError:
            return None
        return None

    def _shift(self, name, args):
        """SHL/SHR/ROL/ROR 依第一個運算元的宣告型別寬度運算(BYTE 8、WORD 16、DWORD 32、LWORD 64);
        n 取 MOD 寬度(旋轉)或超過寬度得 0(位移)。未具型別字面值依數值取 16/32/64 位元。"""
        if len(args) != 2:
            raise STError(f"{name} needs 2 arguments (IN, N), {len(args)} given")
        x, n = self.eval(args[0][2]), self.eval(args[1][2])
        if isinstance(x, bool) or not isinstance(x, int) or not isinstance(n, int) or isinstance(n, bool):
            raise STError(f"{name} needs integer/bit-string arguments")
        if n < 0:
            raise STError(f"{name}: shift count N={n} must not be negative")
        t = self._etype(args[0][2])
        w = BIT_WIDTH.get(t) or (16 if 0 <= x <= 0xFFFF else 32 if -2**31 <= x <= 2**32 - 1 else 64)
        mask = (1 << w) - 1
        u = x & mask
        if name == "SHL":
            r = (u << n) & mask if n < w else 0
        elif name == "SHR":
            if t in _UNSIGNED or t is None and x >= 0:
                r = u >> n
            else:  # 有號整數:算術右移(CODESYS/TwinCAT 行為)
                return x >> n
        else:
            n %= w
            r = ((u << n) | (u >> (w - n))) & mask if name == "ROL" else ((u >> n) | (u << (w - n))) & mask
        return wrap(t, r) if t in BIT_WIDTH and t not in _UNSIGNED else r

    @staticmethod
    def binop(op, a, b):
        try:
            if op == "AND":
                return (a and b) if isinstance(a, bool) else a & b
            if op == "OR":
                return (a or b) if isinstance(a, bool) else a | b
            if op == "XOR":
                return (a != b) if isinstance(a, bool) else a ^ b
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if op == "/":
                if b == 0:
                    raise STError("division by zero")
                if isinstance(a, int) and isinstance(b, int):
                    return _idiv(a, b)  # truncate toward zero like IEC
                return a / b
            if op == "MOD":
                if b == 0:
                    raise STError("MOD by zero")
                return a - b * (_idiv(a, b) if isinstance(a, int) and isinstance(b, int) else int(a / b))
            if op == "**":
                return _pow(a, b)
            if isinstance(a, str) != isinstance(b, str):    # 字串和數字比較(`=` 在 Python 會得到 False,不報錯)
                raise TypeError
            return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b,
                    "<=": a <= b, ">=": a >= b}[op]
        except TypeError:
            raise STError(f"operator {op} cannot be applied to {_tname(a)} and {_tname(b)}; convert one side explicitly") from None
        except OverflowError:
            raise STError(f"operator {op}: the result is out of range") from None
