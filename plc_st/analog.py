"""E11 H4:類比模組換算(Siemens S7-1200)— 原始值 ⇄ 訊號(mA / V)⇄ 工程值、上衝 / 下衝 / 上溢 / 下溢、4–20 mA 斷線。

量程定義取自型錄 `analog_ranges`(`hwcatalog.py`,S7-1200 系統手冊表 A-56 / A-59 / A-79 / A-80 / A-138 / A-159~A-162),
數字全部**待實機**。工程值 = 額定原始值範圍線性對應到 `scale` [下限, 上限](同 S7 的 NORM_X + SCALE_X;沒有 scale 時只有訊號值)。

    ch = channel("4-20mA", "in", scale=[0, 100], unit="%")
    ch.raw_of(eng=50)                  # 13824
    ch.raw_of(signal=12)               # 13824(mA)
    ch.raw_of(special="wire_break")    # -32768:斷線 = 電流低於 1.185 mA → 下溢(表 A-138「低於 -4864 表示斷線」)
    ch.read(13824)                     # {"raw": 13824, "state": "rated", "signal": 12.0, "eng": 50.0, "text": "12 mA · 50 %", ...}
    ch.read(32767)                     # {"state": "overflow", "signal": None, "eng": None, "text": "上溢(> 22.81 mA)", ...}

輸入(AI)超出上衝上限讀到 32767(16#7FFF,上溢)、低於下衝下限讀到 -32768(16#8000,下溢;4–20 mA 為斷線);
沒有下衝的量程(CPU 內建 0–10 V)負電壓讀為 0(手冊:不支援負值)。輸出(AQ)的上溢 / 下溢輸出 STOP 模式替代值
(預設 0,裝置組態可改),4–20 mA 輸出 -6913…-32512 限制為 0 mA。斷線診斷啟用時的回報值與 DIAG 燈待實機(HV-A11)。
"""
import math
import re

from .lexer import STError

OVERFLOW_RAW = 32767    # 16#7FFF
UNDERFLOW_RAW = -32768  # 16#8000
STATE_TEXT = {"rated": "額定", "over": "上衝", "under": "下衝", "overflow": "上溢", "underflow": "下溢",
              "wire_break": "斷線", "clamped": "限制為 0"}
FAULT = ("overflow", "underflow", "wire_break")  # 輸入:模組回報錯誤值(H3 機架燈號紅色)
SPECIALS = {"wire_break": "wire_break", "斷線": "wire_break", "open_wire": "wire_break",
            "overflow": "overflow", "上溢": "overflow", "underflow": "underflow", "下溢": "underflow"}
SPEC_KEYS = ("range", "scale", "unit", "kind", "note")
_DIR = {"AI": "in", "AQ": "out", "in": "in", "out": "out"}


def norm_range(s):
    """量程名稱正規化:`4–20 mA`、`4..20MA`、`+-10 V`、`±10v` → 比對用字串。"""
    t = str(s).strip().replace(" ", "").replace("　", "").upper()
    t = re.sub(r"(\.\.|…|–|—|~|～|TO)", "-", t)
    t = t.replace("+/-", "±").replace("+-", "±")
    return t


def find_range(cat, name, direction, allowed=None):
    """型錄量程名稱(可寫 `4-20 mA`、`+-10V`)→ (正式名稱, 定義);找不到丟 STError(列出可用量程)。"""
    table = cat.ranges[direction]
    names = list(allowed) if allowed is not None else list(table)
    q = norm_range(name)
    for nm in names:
        if norm_range(nm) == q:
            return nm, table[nm]
    what = "輸入" if direction == "in" else "輸出"
    raise STError(f"類比{what}量程 {name!r} 不在可選量程({'、'.join(names)})")


def _round(x):
    """四捨五入到整數(遠離 0;Python round() 是銀行家捨入)。"""
    return int(math.floor(abs(x) + 0.5)) * (1 if x >= 0 else -1)


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _fmt(x, unit=""):
    if x is None:
        return "—"
    s = f"{x:.4g}" if abs(x) < 1000 else f"{x:.6g}"
    if "e" in s:
        s = f"{x:.2f}"
    return f"{s} {unit}".strip() if unit else s


class Channel:
    """一個類比通道的量程 + 工程值換算。direction "in"(AI)/ "out"(AQ)。"""

    def __init__(self, name, rng, direction, scale=None, unit="", note=""):
        self.range = name
        self.rng = rng
        self.direction = direction
        self.scale = list(scale) if scale else None
        self.unit = unit or ""
        self.note = note or ""
        (self.r0, self.r1), (self.e0, self.e1) = rng["raw"], rng["eng"]

    # ------------------------------------------------------------ 換算
    def signal_of_raw(self, raw):
        return self.e0 + (raw - self.r0) * (self.e1 - self.e0) / (self.r1 - self.r0)

    def eng_of_raw(self, raw):
        if not self.scale:
            return None
        lo, hi = self.scale
        return lo + (raw - self.r0) * (hi - lo) / (self.r1 - self.r0)

    def _raw_f(self, signal=None, eng=None):
        if eng is not None:
            if not self.scale:
                raise STError(f"量程 {self.range} 沒有設定工程值 scale [下限, 上限],只能寫原始值或訊號值({self.rng['unit']})")
            lo, hi = self.scale
            return self.r0 + (eng - lo) * (self.r1 - self.r0) / (hi - lo)
        return self.r0 + (signal - self.e0) * (self.r1 - self.r0) / (self.e1 - self.e0)

    def raw_of(self, raw=None, signal=None, eng=None, special=None):
        """輸入通道要寫入的原始值:工程值 / 訊號值 → 量化為整數;超出上衝上限 → 32767、低於下衝下限 → -32768
        (沒有下衝的量程夾到 0);special:wire_break / overflow / underflow。"""
        if special is not None:
            sp = SPECIALS.get(str(special).strip().lower(), SPECIALS.get(str(special).strip()))
            if sp is None:
                raise STError(f"未知的類比狀態 {special!r}(可用:wire_break / overflow / underflow)")
            if sp == "overflow":
                return OVERFLOW_RAW
            if sp == "underflow":
                if self.rng.get("underflow") is None:
                    raise STError(f"量程 {self.range} 沒有下溢(不支援負值)")
                return UNDERFLOW_RAW
            if self.rng.get("wire_break_below") is not None:
                return UNDERFLOW_RAW
            return _round(self.raw_f_clamped(self._raw_f(signal=0.0 if self.e0 <= 0 <= self.e1 else self.e0)))
        if raw is not None:
            if not (isinstance(raw, int) and not isinstance(raw, bool)) or not -32768 <= raw <= 32767:
                raise STError(f"原始值 {raw!r} 必須是 -32768…32767 的整數")
            return raw
        if signal is None and eng is None:
            raise STError("需要 raw、signal(mA / V)、eng(工程值)或 wire_break / overflow / underflow 其中一個")
        v = eng if eng is not None else signal
        if not _num(v):
            raise STError(f"類比值 {v!r} 必須是數字")
        return _round(self.raw_f_clamped(self._raw_f(signal, eng)))

    def raw_f_clamped(self, f):
        o, u = self.rng["over"], self.rng["under"]
        if f > o["max"] + 0.5:
            return OVERFLOW_RAW
        if u is not None:
            if f < u["min"] - 0.5:
                return UNDERFLOW_RAW
        elif f < self.r0:
            return self.r0  # 不支援負值(CPU 內建 0–10 V):讀為 0
        return f

    def state(self, raw):
        """原始值的狀態:rated / over / under / overflow / underflow / wire_break(輸入)、clamped(4–20 mA 輸出夾到 0 mA)。"""
        o, u, uf = self.rng["over"], self.rng["under"], self.rng["underflow"]
        if raw > o["max"]:
            return "overflow"
        if raw > self.r1:
            return "over"
        if raw >= self.r0:
            return "rated"
        if self.direction == "in":
            if u is not None and raw >= u["min"]:
                return "under"
            wb = self.rng.get("wire_break_below")
            return "wire_break" if wb is not None and raw < wb else "underflow"
        if uf is not None and raw <= uf[1]:
            return "underflow"
        if u is not None and raw >= u["min"]:
            return "under"
        return "clamped"  # 4–20 mA 輸出 -6913…-32512 → 0 mA;0–20 mA 負值(手冊未定義)→ 0 mA

    def read(self, raw):
        """原始值 → {raw, state, state_text, fault, signal, unit, eng, eng_unit, text}。"""
        if 32767 < raw <= 65535:  # 宣告為 WORD / UINT 的類比變數:同一個 16 位元字的負值
            raw -= 65536
        st = self.state(raw)
        sig = eng = None
        unit = self.rng["unit"]
        if st in ("rated", "over", "under"):
            sig, eng = self.signal_of_raw(raw), self.eng_of_raw(raw)
        elif st == "clamped":
            sig = 0.0 if unit == "mA" else self.signal_of_raw(raw)
            eng = None
        if st in ("rated", "over", "under", "clamped"):
            text = _fmt(sig, unit) + (f" · {_fmt(eng, self.unit)}" if eng is not None else "")
            if st != "rated":
                text += f"({STATE_TEXT[st]})"
        elif st == "overflow":
            text = (f"上溢(> {_fmt(self.rng['over']['eng'], unit)})" if self.direction == "in"
                    else "上溢:輸出 STOP 模式替代值(預設 0)")
        elif st == "wire_break":
            text = f"斷線 / 下溢(< {_fmt(self.rng['under']['eng'], unit)})"
        else:
            text = (f"下溢(< {_fmt(self.rng['under']['eng'], unit)})" if self.direction == "in" and self.rng["under"]
                    else "下溢:輸出 STOP 模式替代值(預設 0)" if self.direction == "out" else "下溢")
        return {"raw": raw, "state": st, "state_text": STATE_TEXT[st], "fault": st in FAULT,
                "signal": sig, "unit": unit, "eng": eng, "eng_unit": self.unit, "text": text}

    def describe(self):
        """`4-20mA(0…27648 = 4…20 mA)→ 0…100 %`。"""
        s = f"{self.range}({self.r0}…{self.r1} = {_fmt(self.e0)}…{_fmt(self.e1)} {self.rng['unit']})"
        if self.scale:
            s += f" → {_fmt(self.scale[0])}…{_fmt(self.scale[1])}{' ' + self.unit if self.unit else ''}"
        return s

    def as_dict(self):
        """JSON(Web API / UI 換算用):量程定義 + scale。"""
        r = self.rng
        return {"range": self.range, "dir": self.direction, "signal": r["signal"], "unit": r["unit"],
                "raw": list(r["raw"]), "eng": list(r["eng"]), "over": r["over"], "under": r["under"],
                "overflow": r["overflow"], "underflow": r["underflow"], "wire_break_below": r.get("wire_break_below"),
                "scale": self.scale, "scale_unit": self.unit, "note": self.note, "text": self.describe()}


def _scale(v, what):
    if v is None:
        return None
    if not (isinstance(v, list) and len(v) == 2 and all(_num(x) for x in v)) or v[0] == v[1]:
        raise STError(f"{what}:scale 必須是 [下限, 上限] 兩個不同的數字,例:[0, 100]")
    return [v[0], v[1]]


def parse_spec(spec, what):
    """通道設定 → {"range", "scale", "unit", "kind", "note"}:可寫量程字串 `"4-20mA"` 或物件
    `{"range": "4-20mA", "scale": [0, 100], "unit": "%"}`(range 省略 = 型錄預設量程)。"""
    if isinstance(spec, str):
        return {"range": spec, "scale": None, "unit": "", "kind": None, "note": ""}
    if not isinstance(spec, dict):
        raise STError(f'{what}:必須是量程字串或 {{"range": "4-20mA", "scale": [0, 100], "unit": "%"}},實際 {spec!r}')
    bad = [k for k in spec if k not in SPEC_KEYS]
    if bad:
        raise STError(f"{what}:未知欄位 {', '.join(map(repr, bad))}(可用:{', '.join(SPEC_KEYS)})")
    rng = spec.get("range")
    if rng is not None and (not isinstance(rng, str) or not rng.strip()):
        raise STError(f"{what}:range 必須是量程名稱字串,例:\"4-20mA\"")
    unit = spec.get("unit") or ""
    if not isinstance(unit, str) or len(unit) > 16:
        raise STError(f"{what}:unit 必須是 16 字以內的字串,例:\"%\"、\"°C\"")
    kind = spec.get("kind")
    if kind is not None and str(kind).strip().upper() not in ("AI", "AQ"):
        raise STError(f"{what}:kind 只能是 AI 或 AQ")
    note = spec.get("note") or ""
    if not isinstance(note, str):
        raise STError(f"{what}:note 必須是字串")
    return {"range": rng, "scale": _scale(spec.get("scale"), what), "unit": unit.strip(),
            "kind": str(kind).strip().upper() if kind else None, "note": note}


def channel(range_name, direction="in", scale=None, unit="", cat=None, allowed=None, note=""):
    """量程名稱 → Channel(型錄預設 s7_1200)。"""
    from .hwcatalog import load
    cat = cat or load()
    d = _DIR.get(direction, direction)
    if d not in ("in", "out"):
        raise STError(f"direction must be 'in' or 'out', got {direction!r}")
    nm, rng = find_range(cat, range_name, d, allowed)
    return Channel(nm, rng, d, _scale(scale, nm), unit, note)


# ---------------------------------------------------------------- 情境 / 模擬寫入值
_SIG_KEYS = ("mA", "V", "signal")


def raw_for(raw, typ):
    """類比原始值寫進 UINT / WORD 變數:負值(下衝、斷線 -32768)是同一個 16 位元字的無號寫法。"""
    return raw + 65536 if raw < 0 and (typ or "").upper() in ("UINT", "WORD") else raw


def value_raw(ch, v, what):
    """情境 set 的值 → 原始值:數字 = 原始值;"wire_break" / "overflow" / "underflow"(或 斷線 / 上溢 / 下溢);
    物件 {"raw": n} / {"eng": x} / {"mA": x} / {"V": x} / {"signal": x}。"""
    if isinstance(v, bool):
        raise STError(f"{what}:類比值不能是 TRUE / FALSE")
    if isinstance(v, (int, float)):
        if isinstance(v, float) and not v.is_integer():
            raise STError(f"{what}:原始值必須是整數(要寫工程值請用 {{\"eng\": {v}}})")
        return ch.raw_of(raw=int(v))
    if isinstance(v, str):
        return ch.raw_of(special=v)
    if isinstance(v, dict):
        keys = [k for k in v if k != "tol"]
        if len(keys) != 1:
            raise STError(f"{what}:類比值物件要剛好一個 raw / eng / mA / V / signal,實際 {v!r}")
        k = keys[0]
        x = v[k]
        if k == "raw":
            return ch.raw_of(raw=x)
        if k == "eng":
            return ch.raw_of(eng=x)
        if k in _SIG_KEYS:
            if k != "signal" and k != ch.rng["unit"]:
                raise STError(f"{what}:量程 {ch.range} 的訊號單位是 {ch.rng['unit']},不是 {k}")
            return ch.raw_of(signal=x)
        raise STError(f"{what}:未知的類比值寫法 {k!r}(可用 raw / eng / {ch.rng['unit']} / signal)")
    raise STError(f"{what}:類比值 {v!r} 格式不對")


def expect_check(ch, want, got):
    """情境 expect 的類比期望值(物件 {"eng": x, "tol": t} / {"mA": x} / {"raw": n} 或 "wire_break" 等狀態)
    → (pass, 實際值說明)。工程值 / 訊號預設容差 = 額定範圍的 0.5 %。"""
    r = ch.read(got) if isinstance(got, int) and not isinstance(got, bool) else None
    if r is None:
        return False, f"{got!r}(不是類比原始值)"
    if isinstance(want, str):
        sp = SPECIALS.get(want.strip().lower(), SPECIALS.get(want.strip()))
        if sp is None:
            raise STError(f"未知的類比狀態 {want!r}(可用:wire_break / overflow / underflow)")
        ok = r["state"] == sp or (sp == "underflow" and r["state"] == "wire_break")
        return ok, f"{got}({r['text']})"
    keys = [k for k in want if k != "tol"]
    if len(keys) != 1:
        raise STError(f"類比期望值要剛好一個 raw / eng / mA / V / signal,實際 {want!r}")
    k, x = keys[0], want[keys[0]]
    if k == "raw":
        return got == x, f"{got}({r['text']})"
    if not _num(x):
        raise STError(f"類比期望值 {want!r} 必須是數字")
    if k == "eng":
        if not ch.scale:
            raise STError(f"量程 {ch.range} 沒有設定工程值 scale,期望值請寫訊號值或原始值")
        actual, span = r["eng"], abs(ch.scale[1] - ch.scale[0])
    elif k in _SIG_KEYS:
        if k != "signal" and k != ch.rng["unit"]:
            raise STError(f"量程 {ch.range} 的訊號單位是 {ch.rng['unit']},不是 {k}")
        actual, span = r["signal"], ch.e1 - ch.e0
    else:
        raise STError(f"未知的類比期望值寫法 {k!r}")
    tol = want.get("tol", span * 0.005)
    if not _num(tol) or tol < 0:
        raise STError(f"tol 必須是 ≥ 0 的數字,實際 {tol!r}")
    ok = actual is not None and abs(actual - x) <= tol + 1e-9
    return ok, f"{got}({r['text']})"


def scenario_channels(spec, plc, defaults=None, cat=None):
    """情境頂層 "analog": {"變數": 量程字串或 {range, scale, unit, kind}} → {變數小寫: Channel}。
    defaults(機架組態得到的同格式 Channel 對照)先放入,情境的設定覆蓋;方向依 kind、AT 位址(%Q → 輸出)判斷。"""
    from .hwcatalog import load
    out = dict(defaults or {})
    items = spec.get("analog") if isinstance(spec, dict) else None
    if items is None:
        return out
    if not isinstance(items, dict):
        raise STError('scenario analog must be an object: {"AI_Level": {"range": "4-20mA", "scale": [0, 100], "unit": "%"}}')
    cat = cat or load()
    for name, s in items.items():
        what = f"analog {name}"
        p = parse_spec(s, what)
        key = str(name).lower()
        base = out.get(key)
        if p["kind"]:
            d = _DIR[p["kind"]]
        elif base is not None:
            d = base.direction
        else:
            meta = (getattr(plc, "meta", {}) or {}).get(key.split("[")[0]) or {}
            addr = str(meta.get("addr") or "").upper()
            d = "out" if addr.startswith("%Q") else "in"
        rname = p["range"] or (base.range if base is not None else None)
        if not rname:
            raise STError(f"{what}:需要 range(例:\"4-20mA\")")
        try:
            ch = channel(rname, d, p["scale"] if p["scale"] is not None else (base.scale if base else None),
                         p["unit"] or (base.unit if base else ""), cat)
        except STError as e:
            raise STError(f"{what}:{e}") from None
        out[key] = ch
    return out
