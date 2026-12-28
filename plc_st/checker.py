"""Static checker: undeclared names, type mismatches, writes to inputs, profile limits."""
import math
import re
from dataclasses import dataclass

from .dialect import dialect_issues
from .interpreter import FB_TYPES, FUNCS, INT_RANGES, SCALAR_TYPES, TIME_TYPES, _idiv, _order_args, _ref_text as _txt, unknown_func
from .lexer import STError
from .parser import enum_index, parse, parse_addr
from .profiles import get_profile
from .reach import text as expr_text
from .safety_lint import safety_issues

_NUM = set(INT_RANGES) | {"REAL", "LREAL"}
_BITS = {"BOOL": 1, "SINT": 8, "USINT": 8, "BYTE": 8, "INT": 16, "UINT": 16, "WORD": 16,
         "DINT": 32, "UDINT": 32, "DWORD": 32, "REAL": 32, "TIME": 32,
         "LINT": 64, "ULINT": 64, "LWORD": 64, "LREAL": 64}


def _written(body):
    """程式本體寫入的變數 → 第一次寫入的行號:指派目標(含陣列元素 / 成員的基底變數)與 FB 呼叫的 `=>` 輸出。
    只收「一定會寫」的寫法(VAR_IN_OUT 傳入不算),供輸出位址重疊檢查(ISS-20261218-02)。"""
    out = {}

    def base(t):
        while isinstance(t, tuple) and t and t[0] in ("index", "member"):
            t = t[1]
        return t[1].lower() if isinstance(t, tuple) and len(t) > 1 and t[0] == "var" and isinstance(t[1], str) else None

    def walk(n, ln=0):
        if isinstance(n, list):
            for x in n:
                walk(x, ln)
            return
        if not isinstance(n, tuple) or not n:
            return
        if n[0] == "assign" and len(n) >= 3:
            b = base(n[1])
            if b:
                out.setdefault(b, n[3] if len(n) > 3 and isinstance(n[3], int) else ln)
        elif n[0] == "call" and len(n) >= 3 and isinstance(n[2], list):
            for a in n[2]:
                if isinstance(a, tuple) and len(a) == 3 and a[1] == "=>":
                    b = base(a[2])
                    if b:
                        out.setdefault(b, n[3] if len(n) > 3 and isinstance(n[3], int) else ln)
        for x in n[1:]:
            if isinstance(x, (list, tuple)):
                walk(x, ln)

    walk(body)
    return out


_WIDE = {"REAL", "LREAL", "TIME", "LTIME"}  # 位元沒有各自意義的型別
_AREA_WORD = {"I": "input", "M": "memory variable"}


def _clash(area, big, small, same):
    """位址重疊的兩個純量(型別 big 較寬)是不是定址錯誤;same = 同一個位址。BYTE / WORD… 內的位元、
    用 WORD 拆開 REAL(通訊暫存器)是刻意的別名,不算。"""
    if area == "I":
        return big == small if same else big not in _BITSTR and small not in _BITSTR
    return area == "M" and not same and big in _WIDE and small not in _BITSTR


def _mix_msg(area, addr, name, typ, others, span, byte_addr, end):
    """QA3:輸入 / 記憶體位址重疊的訊息:寫出兩邊的位址、佔用的位元組,以及一個沒用到的位址。
    (QA1 實測:`level AT %ID0 : REAL` 與按鈕 `%IX0.0` 共用位元,情境只顯示「輸出不符」,gemini-2.5-flash 3 輪都沒改對。)"""
    a = parse_addr(addr)
    pre = re.match(r"%[IQM][XBWDL]?", addr, re.I).group(0)
    unit = a["bits"]
    k = -(-end // unit)
    if a["size"] == "X":
        free = f"{pre}{end // 8}.{end % 8}"
    else:
        free = f"{pre}{k * unit // 8 if byte_addr else k}"
    word = _AREA_WORD[area]
    them = " and ".join(f"{n} at {oa}" for n, oa in others[:4]) + (f" and {len(others) - 4} more" if len(others) > 4 else "")
    if a["size"] == "X" or all(oa.upper() == addr.upper() for _, oa in others):
        return (f"safety: {word} {name} at {addr} has the same address as {them}: they are one physical signal and always have the same value; "
                f"give each {word} its own address ({free} is not used in this program), or use one variable")
    lo, hi = span[0] // 8, (span[1] - 1) // 8
    return (f"safety: {word} {name} at {addr} ({typ}, {f'bytes {lo}-{hi}' if hi > lo else f'byte {lo}'} in this profile) overlaps {them}: they share the same bits, "
            f"so a change of one also changes the other; give {name} an address that no other {word} uses ({free} is free in this program), "
            "or remove the AT addresses if the requirement does not specify them")


def _addr_issues(decls, prof, in_pou=None, written=None, rack=False):
    """直接位址(AT %I/%Q/%M)檢查:大小與型別相符、位址重疊;CONSTANT 需有初值。
    written(程式本體寫入的變數 → 行號,選用):兩個位址重疊的 %Q 變數都被寫入 → error(ISS-20261218-02:
    `Q_State AT %QW0 := 90` 會把同一位元組內 `Q_Pump2 AT %QX0.1` 的實際輸出改成 TRUE)。"""
    out, used, mixed = [], [], {}
    written = written or {}
    byte_addr = prof.name.split("-")[0] == "siemens"  # S7:%IW1 = byte 1..2;IEC/CODESYS:%IW1 = word 1
    consts = {d["name"].lower(): d for d in decls if d.get("const") and d.get("init") is not None and not d.get("array")}

    def cval(x):
        if x[0] == "var" and x[1].lower() in consts:
            return cval(consts[x[1].lower()]["init"])
        if x[0] == "neg":
            v = cval(x[1])
            return None if v is None else -v
        return _lit(x)

    def count(d):
        """陣列元素總數(邊界無法靜態求值時回傳 None)。"""
        n = 1
        for lo, hi in d.get("dims") or [d["array"]]:
            a, b = cval(lo), cval(hi)
            if a is None or b is None:
                return None
            n *= max(b - a + 1, 0)
        return n

    for d in decls:
        ln = d.get("line", 0)
        if d.get("const") and d.get("init") is None and d["section"] != "external":
            out.append(Issue("warning", ln, f"CONSTANT {d['name']} has no initial value"))
        if d.get("const") and d.get("addr"):
            out.append(Issue("error", ln, f"CONSTANT {d['name']} cannot have a direct address"))
        if not d.get("addr"):
            continue
        a = parse_addr(d["addr"])
        if in_pou:
            out.append(Issue("warning", ln, f"direct address {d['addr']} inside {in_pou}: located variables "
                                            "belong in PROGRAM (or global) declarations"))
        if d["section"] == "temp":
            out.append(Issue("error", ln, f"VAR_TEMP {d['name']} cannot have a direct address"))
        tb = _BITS.get(d["type"])
        if tb is None:
            out.append(Issue("error", ln, f"{d['name']}: type {d['type']} cannot be placed at {d['addr']}"))
        elif tb != a["bits"]:
            out.append(Issue("error", ln, f"{d['name']}: {d['type']} ({tb} bit) does not fit address "
                                          f"{d['addr']} ({a['bits']} bit)"))
        if a["size"] == "X":
            start = a["index"] * 8 + (a["bit"] or 0)
        else:
            start = a["index"] * (8 if byte_addr else a["bits"])
        is_arr = bool(d.get("array"))
        # 陣列從起始位址連續佔用「元素數 × 元素位元」;邊界無法求值時至少算一個元素
        width = a["bits"] * ((count(d) or 1) if is_arr else 1)
        for area, s0, s1, other, oaddr, oarr, otype, oln in used:
            if area == a["area"] and start < s1 and s0 < start + width:
                wa, wb = written.get(d["name"].lower()), written.get(other.lower())
                if area == "Q" and wa is not None and wb is not None:
                    # 兩個變數寫同一段實際輸出:寫其中一個就改變另一個的輸出位元(不是刻意的別名)
                    out.append(Issue("error", ln, f"output {d['name']} at {d['addr']} overlaps output {other} at {oaddr} "
                                                  f"and the program writes both (lines {wb} and {wa}): writing one changes "
                                                  "the other's physical output bits; give each output its own address "
                                                  "(keep internal values such as a state word in %M or a plain variable)"))
                    continue
                if is_arr or oarr:
                    # 虛擬 PLC 只同步純量的重疊位址,陣列元素不會同步:模擬結果與實機可能不同,一律警告
                    arr = d["name"] if is_arr else other
                    out.append(Issue("warning", ln, f"{d['name']} at {d['addr']} overlaps {other} at {oaddr}; "
                                                    f"array {arr} is NOT kept in sync by the virtual PLC, "
                                                    "simulation results may differ from the real PLC"))
                    continue
                same, wide = (s0, s1) == (start, start + width), s1 - s0 > width  # wide:先宣告的那個比較寬
                if _clash(area, *((otype, d["type"]) if wide else (d["type"], otype)), same) and not (same and rack):
                    # 訊息記在較寬的變數上(改它的位址最省事),同一個變數的重疊合併成一則;有機架組態時,同一個位址由 hw: 報告
                    big, small = ((other, oaddr, otype, oln, (s0, s1)), (d["name"], d["addr"])) if wide else \
                                 ((d["name"], d["addr"], d["type"], ln, (start, start + width)), (other, oaddr))
                    mixed.setdefault(big, []).append(small)
                    continue
                # 一個完全包含另一個(位元在位元組/字內、REAL 與 DWORD 同位址)是常見的刻意別名,虛擬 PLC 會同步模擬;
                # 只有部分重疊(例:S7 的 %MW0 與 %MW1 共用 byte 1)才多半是定址錯誤
                inside = (s0 <= start and start + width <= s1) or (start <= s0 and s1 <= start + width)
                if not inside:
                    out.append(Issue("warning", ln, f"{d['name']} at {d['addr']} partially overlaps {other} at {oaddr}; "
                                                    "they share bytes (the virtual PLC keeps them in sync)"))
        used.append((a["area"], start, start + width, d["name"], d["addr"], is_arr, d["type"], ln))
    for (name, addr, typ, ln, span), others in mixed.items():
        area = parse_addr(addr)["area"]
        end = max(u[2] for u in used if u[0] == area)
        out.append(Issue("warning", ln, _mix_msg(area, addr, name, typ, others, span, byte_addr, end), True))
    return out


@dataclass(frozen=True)
class Issue:
    severity: str  # "error" | "warning"
    line: int  # 0 when unknown
    msg: str
    feedback: bool = False  # warning,但由 LLM 產生程式時一樣要回饋修正(F2h QA1;見 llm.needs_fix)

    def __str__(self):
        loc = f"line {self.line}: " if self.line else ""
        return f"{self.severity}: {loc}{self.msg}"


def _lit(x):
    """integer value of a literal initialiser (n / -n), else None."""
    if x[0] == "num" and isinstance(x[1], int) and not isinstance(x[1], bool):
        return x[1]
    if x[0] == "neg":
        v = _lit(x[1])
        return None if v is None else -v
    return None


_BITSTR = {"BYTE", "WORD", "DWORD", "LWORD"}
_CINT_OPS = {"+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b,
             "/": lambda a, b: _idiv(a, b) if b else None, "MOD": lambda a, b: a - b * _idiv(a, b) if b else None}


def _cint(x, lookup, stack=()):
    """編譯期整數值:字面值、負號、+ - * / MOD,以及 lookup(名稱) 回傳的 CONSTANT 宣告;算不出來回傳 None。"""
    if x is None:
        return None
    if x[0] == "num" and isinstance(x[1], int) and not isinstance(x[1], bool):
        return x[1]
    if x[0] == "enum":  # 列舉常數(E2a;不存在的成員值為 None)
        return x[3]
    if x[0] == "neg":
        v = _cint(x[1], lookup, stack)
        return None if v is None else -v
    if x[0] == "bin" and x[1] in _CINT_OPS:
        a, b = _cint(x[2], lookup, stack), _cint(x[3], lookup, stack)
        return None if a is None or b is None else _CINT_OPS[x[1]](a, b)
    if x[0] == "var":
        n = x[1].lower()
        d = lookup(n)
        if d and d.get("const") and d.get("init") is not None and not d.get("array") and n not in stack:
            return _cint(d["init"], lookup, stack + (n,))
    return None


def _init_range_issues(name, tname, init, ln):
    """初值超出宣告型別範圍(例:SINT := 300、USINT := -1),含陣列初值每個元素。"""
    if tname not in INT_RANGES or init is None:
        return []
    lo, hi = INT_RANGES[tname]
    items = init[1] if init[0] == "arrinit" else [init]
    out, seen = [], set()
    for x in items:
        v = _lit(x)
        if v is not None and not lo <= v <= hi and v not in seen:
            seen.add(v)
            out.append(Issue("error", ln, f"initial value {v} of {name} out of range for {tname} [{lo}..{hi}]"))
    return out


_ALIAS = {"TIME_OF_DAY": "TOD", "DATE_AND_TIME": "DT", "WSTRING": "STRING"}
_TIME_FUNCS = {"ADD_TIME": "TIME", "SUB_TIME": "TIME", "MUL_TIME": "TIME", "DIV_TIME": "TIME",
               "ADD_LTIME": "LTIME", "SUB_LTIME": "LTIME", "ADD_TOD_TIME": "TOD", "SUB_TOD_TIME": "TOD",
               "ADD_DT_TIME": "DT", "SUB_DT_TIME": "DT", "SUB_TOD_TOD": "TIME", "SUB_DATE_DATE": "TIME",
               "SUB_DT_DT": "TIME", "CONCAT_DATE_TOD": "DT"}
_STR_FUNCS = {"CONCAT", "LEFT", "RIGHT", "MID", "INSERT", "DELETE", "REPLACE", "TO_STRING"}
_BOOL_FUNCS = {"GT", "GE", "EQ", "LE", "LT", "NE"}


def _builtin_type(name, argt):
    """標準函式的回傳型別(用於型別檢查);無法確定時傳回 None。"""
    if name in _STR_FUNCS or name.endswith("_TO_STRING"):
        return "STRING"
    if name in ("LEN", "FIND"):
        return "INT"
    if name in _BOOL_FUNCS:
        return "BOOL"
    if name in ("SHL", "SHR", "ROL", "ROR", "MOVE") and argt:
        return argt[0]
    dst = name.rsplit("_TO_", 1)[1] if "_TO_" in name else name[3:] if name.startswith("TO_") else None
    if dst and dst.startswith("BCD_"):
        dst = dst[4:]
    dst = _ALIAS.get(dst, dst)
    if dst in INT_RANGES or dst in ("REAL", "LREAL", "BOOL") or dst in TIME_TYPES:
        return dst
    return _TIME_FUNCS.get(name)


def _bad_type(t, name, prof):
    """宣告的型別不能用:平台沒有這個標準型別,或程式裡沒有定義(打錯字、FB 還沒寫、排在後面)—— 兩種的修法不同。"""
    if t.upper() in INT_RANGES or t.upper() in SCALAR_TYPES or t.upper() in FB_TYPES or t.upper() in ("LTOD", "LDATE", "LDT", "LTIME_OF_DAY", "LDATE_AND_TIME"):
        return f"type {t} of {name} not supported by profile {prof.name}"
    return f"type {t} of {name} is not defined: no TYPE or FUNCTION_BLOCK with this name in the source (check the spelling, or add the definition)"


def _kind(t):
    if t == "BOOL":
        return "bool"
    if t in _NUM:
        return "num"
    if t in ("TIME", "LTIME"):
        return "time"  # TIME ⇄ LTIME 可互相指定(CODESYS 隱含轉換)
    if t in ("WSTRING", "CHAR"):
        return "STRING"
    return t  # TOD / DATE / DT / STRING / FB name / None (unknown)


def check(src, profile="iec", rack=None):
    """Return a list of Issue; a parse failure is reported as a single error.

    rack(E11 H2,選用):機架組態(dict / JSON 文字 / rack.Rack)→ AT 位址與機架通道交叉檢查,警告以 `hw:` 開頭。"""
    prof = get_profile(profile)
    if rack is not None:
        from .rack import as_rack
        rack = as_rack(rack)  # 組態結構錯誤在解析程式前就丟 STError
    try:
        prog = parse(src)
    except STError as e:
        m = re.match(r"line (\d+): (.*)", str(e), re.S)
        if m:  # carry the line so the UI can mark/jump to it
            return [Issue("error", int(m.group(1)), f"syntax: {m.group(2)}")]
        return [Issue("error", 0, f"syntax: {e}")]
    issues = []
    env = {}
    ufn, ufb = prog["functions"], prog["fbs"]
    structs = prog.get("types", {})
    enums = prog.get("enums", {})
    eidx = enum_index(enums)

    def edef(t):
        """型別名稱 → 列舉定義(不是列舉傳回 None)。"""
        return enums.get(t.lower()) if isinstance(t, str) else None

    def evals(ed):
        return ", ".join(f"{n}={v}" for n, v in ed["values"])

    def emember(ed, k):
        return next((n for n, v in ed["values"] if v == k), None)

    def enum_to_int(ed, e, dst):
        """列舉值放進整數:每個編譯器都接受的寫法(QA3)。e:列舉運算式;dst:目標變數的文字(引數 / 初值沒有,傳 None)。"""
        if e[0] == "enum":
            v = next((v for n, v in ed["values"] if n.lower() == e[2].lower()), None)
            return f"write the number instead: {f'{dst} := ' if dst else ''}{v}{';' if dst else ''} (* {ed['name']}#{e[2]} *)"
        src = expr_text(e)
        rows = [f"{ed['name']}#{n}: {dst or 'n'} := {v};" for n, v in ed["values"]]
        return ("map it with CASE" + ("" if dst else " to an INT variable n first") + f": CASE {src} OF "
                + " ".join(rows[:4]) + (f" … ({len(rows)} values)" if len(rows) > 4 else "") + " END_CASE;")

    def enum_mix(et, ot, oexpr, ln, what, dst=None, out=None):
        """列舉型別 et 與另一邊(型別 ot、運算式 oexpr)混用:指派、比較、CASE 標籤共用的規則。
        what:'assign' | 'compare=' | 'compare<' | 'label' | 'from-enum'(列舉指派給整數;此時 oexpr 是列舉那一邊,dst 是目標;
        out:值來自 FB 呼叫的 `out => dst`,要改成呼叫之後再對應)。"""
        ed = edef(et)
        if ot is None:
            return
        od = edef(ot)
        if od is not None:
            if od is not ed:
                verb = {"assign": "assigned to", "label": "used as a CASE label for"}.get(what, "compared with")
                err(ln, f"type mismatch: {od['name']} value {verb} {ed['name']}")
            return
        if _kind(ot) != "num":
            verb = {"assign": "assigned to", "label": "used as a CASE label for"}.get(what, "compared with")
            err(ln, f"type mismatch: {ot} {verb} enumeration {ed['name']}")
            return
        if what == "from-enum":
            err(ln, f"{ed['name']} assigned to {ot} relies on implicit enum-to-integer conversion "
                    "(CODESYS allows it, strict IEC compilers do not); "
                    + (f"remove `{out} => {dst}` from the call; after the call, " if out else "") + enum_to_int(ed, oexpr, dst), "warning")
            return
        k = _lit(oexpr) if oexpr is not None else None
        if k is not None and what in ("assign", "compare=", "label"):
            name = emember(ed, k)
            if name is None:
                consequence = {"assign": "the variable would hold an invalid state",
                               "compare=": "the comparison never matches",
                               "label": "this branch can never run"}[what]
                err(ln, f"{k} is not a value of {ed['name']} ({evals(ed)}); {consequence}")
            else:
                err(ln, f"integer {k} used for {ed['name']}; write {ed['name']}#{name} "
                        "(strict IEC typing / TwinCAT 'strict' enums reject integers)", "warning")
            return
        err(ln, f"implicit {ot} / {ed['name']} conversion: the integer may not be a valid {ed['name']} value; "
                f"use {ed['name']} values ({', '.join(n for n, _ in ed['values'])})", "warning")

    class _UFB:  # adapter so user FBs look like built-in FB classes
        def __init__(self, d):
            self.inputs_t = {x["name"]: x["type"] for x in d["decls"] if x["section"] in ("input", "inout")}
            self.outputs_t = {x["name"]: x["type"] for x in d["decls"] if x["section"] == "output"}
            self.inouts = {x["name"].upper() for x in d["decls"] if x["section"] == "inout"}
            self.params = {x["name"].upper(): x for x in d["decls"] if x["section"] in ("input", "inout")}

    def fb_of(t):
        if t in FB_TYPES:
            return FB_TYPES[t]
        if t.lower() in ufb:
            return _UFB(ufb[t.lower()])
        return None

    gmap = {d["name"].lower(): d for d in prog["decls"] if d.get("glob")}

    def _bounds(d, lookup):
        """陣列各維 (下界, 上界) 的整數值(常數先求值);純量回傳 [];有任何一維算不出來回傳 None。"""
        out = []
        for a, b in d.get("dims") or ([d["array"]] if d.get("array") else []):
            lo, hi = _cint(a, lookup), _cint(b, lookup)
            if lo is None or hi is None:
                return None
            out.append((lo, hi))
        return out

    def check_external(d, g, ln):
        """VAR_EXTERNAL 與 VAR_GLOBAL 比對:型別、陣列界限(各自在宣告處求常數值)、CONSTANT 修飾詞。"""
        gb = _bounds(g, gmap.get)
        eb = _bounds(d, env.get)
        if g["type"] != d["type"] or bool(g.get("array")) != bool(d.get("array")) or (
                gb is not None and eb is not None and gb != eb):
            rng = "".join(f"[{a}..{b}]" for a, b in gb or [])
            issues.append(Issue("error", ln, f"VAR_EXTERNAL {d['name']} type does not match VAR_GLOBAL "
                                             f"({'ARRAY' + rng + ' OF ' if g.get('array') else ''}{g['type']})"))
        elif gb is None or eb is None:
            issues.append(Issue("warning", ln, f"VAR_EXTERNAL {d['name']}: array bounds cannot be evaluated at "
                                               "compile time; cannot verify they match VAR_GLOBAL"))
        if g.get("const") and not d.get("const"):
            issues.append(Issue("warning", ln, f"VAR_GLOBAL {g['name']} is CONSTANT; "
                                               "declare it in VAR_EXTERNAL CONSTANT"))
        if d.get("const") and not g.get("const"):
            issues.append(Issue("error", ln, f"VAR_EXTERNAL CONSTANT {d['name']} refers to a writable VAR_GLOBAL; "
                                             "declare the global CONSTANT or drop CONSTANT here"))

    enum_init = []  # (宣告, 行):列舉變數的初值,型別檢查函式定義好後再檢查

    def load_scope(decls, owner=None):
        """owner=None:PROGRAM(VAR_GLOBAL 已併在 decls 內);否則 FUNCTION/FB 名稱,先放入全域變數
        (VAR_EXTERNAL 或 CODESYS 式直接存取皆可),本地宣告同名時遮蔽全域並警告。"""
        env.clear()
        if owner is not None:
            env.update(gmap)
        seen, externals = set(), []
        for d in decls:
            n = d["name"].lower()
            ln = d.get("line", 0)
            if d["section"] == "external":
                g = gmap.get(n)
                if g is None:
                    issues.append(Issue("error", ln, f"VAR_EXTERNAL {d['name']} has no matching VAR_GLOBAL"))
                    continue
                if n in seen:
                    issues.append(Issue("error", ln, f"duplicate declaration {d['name']}"))
                seen.add(n)
                externals.append((d, g, ln))
                # 外部宣告為 CONSTANT 時,本 POU 內一律唯讀(即使全域可寫,已另報錯)
                env[n] = {**g, "const": True} if d.get("const") else g
                continue
            if n in seen and owner is None and n in gmap and not d.get("glob"):
                issues.append(Issue("error", ln, f"{d['name']} conflicts with VAR_GLOBAL {gmap[n]['name']}"))
            elif n in seen:
                issues.append(Issue("error", ln, f"duplicate declaration {d['name']}"))
            elif owner is not None and n in gmap and n != owner.lower():
                issues.append(Issue("warning", ln, f"{d['name']} in {owner} hides VAR_GLOBAL {gmap[n]['name']}"))
            seen.add(n)
            env[n] = d
            t = d["type"]
            issues.extend(_init_range_issues(d["name"], t, d.get("init"), ln))
            if n.upper() in eidx:
                e0 = eidx[n.upper()][0][0]
                vn = next(x for x, _ in e0["values"] if x.upper() == n.upper())
                issues.append(Issue("warning", ln, f"variable {d['name']} hides enumeration value {e0['name']}#{vn} "
                                                   f"(identifiers are case-insensitive); write {e0['name']}#{vn} "
                                                   "where the value is meant"))
            if t.lower() in structs:
                struct_types(t, d["name"], ())
            elif edef(t) is not None:
                if edef(t)["base"] not in prof.types:
                    issues.append(Issue("error", 0, f"base type {edef(t)['base']} of enumeration {edef(t)['name']} "
                                                    f"not supported by profile {prof.name}"))
                if d.get("init") is not None and d["init"][0] not in ("arrinit", "structinit"):
                    enum_init.append((d, ln))
            elif fb_of(t) is None and t not in prof.types:
                issues.append(Issue("error", ln, _bad_type(t, d["name"], prof)))
        for d, g, ln in externals:  # 本地常數都載入後再比對界限(外部宣告可引用本地或全域常數)
            check_external(d, g, ln)

    def struct_types(t, owner, stack):
        sd = structs[t.lower()]
        if t.lower() in stack:
            issues.append(Issue("error", 0, f"recursive STRUCT {sd['name']}"))
            return
        for f in sd["fields"]:
            ft = f["type"]
            for i in _init_range_issues(f"{sd['name']}.{f['name']}", ft, f.get("init"), 0):
                if i not in issues:
                    issues.append(i)
            if ft.lower() in structs:
                struct_types(ft, owner, stack + (t.lower(),))
            elif edef(ft) is not None:
                continue
            elif ft not in INT_RANGES and ft not in SCALAR_TYPES:
                issues.append(Issue("error", 0, f"unknown type {ft} in STRUCT {sd['name']}"))
            elif ft not in prof.types:
                issues.append(Issue("error", 0, f"type {ft} of {owner}.{f['name']} not supported by profile {prof.name}"))

    load_scope(prog["decls"])
    def ebase(ds):
        """直接位址檢查用:列舉型別以基底整數型別計算大小(`st AT %MW10 : E_State;`)。"""
        return [dict(d, type=edef(d["type"])["base"]) if edef(d["type"]) else d for d in ds]

    issues += _addr_issues(ebase(prog["decls"]), prof, written=_written(prog["body"]), rack=rack is not None)

    def const_guard(target, ln):
        b = target
        while b[0] in ("index", "member"):
            b = b[1]
        d = env.get(b[1].lower()) if b[0] == "var" else None
        if d and d.get("const"):
            err(ln, f"write to CONSTANT {b[1]}")
            return True
        return False

    def err(ln, msg, sev="error"):
        if not any(i.line == ln and i.msg == msg and i.severity == sev for i in issues):
            issues.append(Issue(sev, ln, msg))

    def index_range(lo, hi, ie, name, ln):
        a, z, i = _cint(lo, env.get), _cint(hi, env.get), _cint(ie, env.get)
        if None not in (a, z, i) and not a <= i <= z:
            err(ln, f"array index {i} out of range [{a}..{z}] for {name}")

    def ty(e, ln):
        """Infer the expression's type name (None if unknown)."""
        k = e[0]
        if k == "num":
            return "REAL" if isinstance(e[1], float) else "INT"
        if k == "bool":
            return "BOOL"
        if k == "time":
            return "TIME"
        if k == "dtlit":
            return e[1]
        if k == "str":
            return "STRING"
        if k == "enum":
            ed = edef(e[1])
            if ed is None:
                err(ln, f"unknown enumeration type {e[1]} (in {e[1]}#{e[2]})")
                return None
            if e[3] is None:
                err(ln, f"{ed['name']} has no value {e[2]} ({', '.join(n for n, _ in ed['values'])})")
            return ed["name"].upper()
        if k == "var":
            d = env.get(e[1].lower())
            if d is None:
                hits = eidx.get(e[1].upper())
                if hits and len(hits) > 1:
                    err(ln, f"{e[1]} is ambiguous: a value of {' and '.join(h[0]['name'] for h in hits)}; "
                            f"write {hits[0][0]['name']}#{e[1]}")
                    return None
                err(ln, f"undeclared variable {e[1]}")
                return None
            if d.get("array"):
                err(ln, f"array {e[1]} used without index")
                return None
            if d["type"].lower() in structs:
                err(ln, f"STRUCT {e[1]} used without member")
                return None
            return d["type"]
        if k == "index":
            chain, b = [], e
            while b[0] == "index":
                chain.append(b[2])
                b = b[1]
            chain.reverse()
            for ie in chain:
                it = ty(ie, ln)
                if it is not None and it not in INT_RANGES:
                    err(ln, f"array index must be an integer, got {it}")
            if b[0] == "member":
                f = field_of(b, ln)
                if f is None:
                    return None
                if not f.get("array"):
                    err(ln, f"{b[2]} is not an array")
                    return None
                dims = f.get("dims") or [f["array"]]
                if len(chain) != len(dims):
                    err(ln, f"{b[2]} needs {len(dims)} index(es), got {len(chain)}")
                    return None
                for (lo, hi), ie in zip(dims, chain):
                    index_range(lo, hi, ie, b[2], ln)
                return f["type"]
            d = env.get(b[1].lower()) if b[0] == "var" else None
            if d is None:
                if b[0] == "var":
                    err(ln, f"undeclared variable {b[1]}")
                return None
            if not d.get("array"):
                err(ln, f"{b[1]} is not an array")
                return None
            dims = d.get("dims") or [d["array"]]
            if len(chain) != len(dims):
                err(ln, f"{b[1]} needs {len(dims)} index(es), got {len(chain)}")
                return None
            for (lo, hi), ie in zip(dims, chain):
                index_range(lo, hi, ie, b[1], ln)
            return d["type"]
        if k == "member":
            t = member(e, ln)
            f = field_of(e, ln, quiet=True)
            if f is not None and f.get("array"):
                err(ln, f"array {e[2]} used without index")
                return None
            return t
        if k == "not":
            return ty(e[1], ln)
        if k == "neg":
            return ty(e[1], ln)
        if k == "bin":
            a, b = ty(e[2], ln), ty(e[3], ln)
            op = e[1]
            if op in ("=", "<>", "<", ">", "<=", ">="):
                for t1, t2, x2 in ((a, b, e[3]), (b, a, e[2])):
                    if edef(t1) is not None:
                        enum_mix(t1, t2, x2, ln, "compare=" if op in ("=", "<>") else "compare<")
                        break
                else:
                    ka, kb = _kind(a) if a else None, _kind(b) if b else None
                    if ka and kb and ka != kb and {ka, kb} != {"bool", "num"}:
                        if {ka, kb} != {"num", "time"}:
                            err(ln, f"operator {op} compares {a} with {b}; convert one side explicitly")
                        elif prof.name != "rockwell":  # Logix 沒有 TIME,時間就是 DINT 毫秒
                            err(ln, f"operator {op} compares {a} with {b}: strict IEC compilers reject it, write a TIME "
                                    "literal such as T#500ms", "warning")
                return "BOOL"
            if op in ("+", "-", "*", "/", "MOD", "**") and (edef(a) or edef(b)):
                en = (edef(a) or edef(b))["name"]
                err(ln, f"arithmetic {op} on enumeration {en}: the result is a plain integer, "
                        "not a valid state (strict IEC compilers reject it)", "warning")
                return (edef(a) or edef(b))["base"]
            if op in ("AND", "OR", "XOR"):
                for t in (a, b):
                    if t is not None and (_kind(t) not in ("bool", "num") or t in ("REAL", "LREAL")):
                        err(ln, f"operator {op} applied to {t}")
                        return a
                if a and b and (a == "BOOL") != (b == "BOOL"):  # `start AND level`:少寫比較;文字 0 / 1 可以當 BOOL
                    t, x = (b, e[3]) if a == "BOOL" else (a, e[2])
                    if not (x[0] == "num" and x[1] in (0, 1)):
                        err(ln, f"operator {op} mixes BOOL and {t}; write a condition, e.g. {_txt(x).replace('?', 'value')} > 0")
                    return "BOOL"
                return "BOOL" if a == b == "BOOL" else a
            if op in ("+", "-", "*", "/", "MOD", "**"):
                if "BOOL" in (a, b):
                    err(ln, f"arithmetic {op} on BOOL")
                if "STRING" in (_kind(a) if a else None, _kind(b) if b else None):
                    err(ln, f"arithmetic {op} on STRING" + ("; use CONCAT to join texts" if op == "+" else ""))
                    return None
                dts = {"TOD", "DATE", "DT"}
                if op == "-" and a == b and a in dts:
                    return "TIME"  # TOD - TOD、DATE - DATE、DT - DT = 時間差
                if a in dts or b in dts:
                    d, o = (a, b) if a in dts else (b, a)
                    if op == "+" and a in dts and b in dts or op not in ("+", "-") or a not in dts or \
                            d == "DATE" or (o is not None and _kind(o) != "time"):
                        err(ln, f"operator {op} not allowed between {a} and {b}; use ADD_TOD_TIME / SUB_DT_TIME …")
                        return None
                    return d
                if op in ("*", "/") and a in ("TIME", "LTIME") and (b in _NUM or b is None):
                    return a  # MUL_TIME / DIV_TIME:TIME * ANY_NUM、TIME / ANY_NUM = TIME
                return "REAL" if "REAL" in (a, b) or "LREAL" in (a, b) else (a or b)
            return None
        if k == "func":
            uf = ufn.get(e[1].lower())
            if uf:
                ins = [x["name"].lower() for x in uf["decls"] if x["section"] in ("input", "inout")]
                io = {x["name"].lower() for x in uf["decls"] if x["section"] == "inout"}
                pdecl = {x["name"].lower(): x for x in uf["decls"] if x["section"] in ("input", "inout")}
                pos = 0
                for nm, op, v in e[2]:
                    if op == "=>":
                        ty(v, ln)
                        const_guard(v, ln)  # 輸出會寫回引數
                        continue
                    key = nm.lower() if nm else (ins[pos] if pos < len(ins) else None)
                    arg(pdecl.get(key), v, ln, uf["name"])
                    if key in pdecl and not pdecl[key].get("array") and whole_array(v, ln) is None and stype(v, ln) is None:
                        fits(pdecl[key]["type"], ty(v, ln), v, ln, f"{uf['name']}.{pdecl[key]['name']}: ")
                    if key in io:
                        const_guard(v, ln)  # VAR_IN_OUT 會寫回引數
                    if nm is None:
                        pos += 1
                    elif nm.lower() not in ins:
                        err(ln, f"function {uf['name']} has no input {nm}")
                if pos > len(ins):
                    err(ln, f"too many arguments for function {uf['name']}")
                return uf["type"]
            args = e[2]
            if e[1].upper() not in FUNCS:
                argt = [ty(v, ln) for _, _, v in args]
                err(ln, no_func(e[1], args, argt))
                return _builtin_type(e[1].upper(), argt)
            try:
                args = _order_args(e[1].upper(), args)
            except STError as x:
                err(ln, str(x))
            argt = [ty(v, ln) for _, _, v in args]
            return _builtin_type(e[1].upper(), argt)
        return None

    def no_func(name, args, argt):
        """找不到函式的訊息:先看是不是把變數 / 功能塊 / 列舉當成函式(只有檢查器知道宣告),其餘見 unknown_func。"""
        d, msg = env.get(name.lower()), f"unknown function {name}"
        fb = fb_of(d["type"]) if d else fb_of(name.upper() if name.upper() in FB_TYPES else name)
        if fb is not None:
            out = next(iter(fb.outputs_t), None)
            if not d:
                return (f"{msg}: {name} is a function block type; declare an instance (VAR fb1 : {name}; END_VAR), call it as its own "
                        f"statement fb1(...);" + (f" and then read its output, e.g. fb1.{out}" if out else ""))
            inst = d["name"] + ("[i]" if d.get("array") else "")
            return (f"{msg}: {d['name']} is a function block instance ({d['type']}), which returns no value; call it as its own statement "
                    f"{inst}(...);" + (f" and then read its output, e.g. {inst}.{out}" if out else ""))
        if d:
            return f"{msg}: {d['name']} is " + (f"an array; use square brackets: {d['name']}[i]" if d.get("array") else
                                                f"a variable ({d['type']}), not a function")
        a = args[0][2] if args else None
        ed = edef(argt[0]) if argt else None
        if ed is not None and "_TO_" in name.upper() and name.upper().rsplit("_TO_", 1)[1] in INT_RANGES:
            return f"{msg}: there is no standard conversion for enumerations; " + enum_to_int(ed, a, None)
        shown = expr_text(a) if a else None
        return unknown_func(name, shown if shown and len(shown) <= 30 else None, argt[0] if argt else None,
                            [f["name"] for f in ufn.values()])

    def struct_field(t, name, ln, _owner):
        sd = structs.get(t.lower())
        if sd is None:
            err(ln, f"{t} has no member {name}")
            return None
        for f in sd["fields"]:
            if f["name"].lower() == name.lower():
                return f["type"]
        err(ln, f"STRUCT {sd['name']} has no field {name}")
        return None

    def field_of(e, ln, quiet=False):
        """STRUCT field definition referenced by member expression `e` (None if unresolved)."""
        base, st = e[1], None
        if base[0] == "var":
            d = env.get(base[1].lower())
            if d and d["type"].lower() in structs:
                st = d["type"]
        elif base[0] == "member":
            bf = field_of(base, ln, quiet=True)
            if bf and not bf.get("array") and bf["type"].lower() in structs:
                st = bf["type"]
        elif base[0] == "index":
            bt = ty(base, ln) if not quiet else None
            if bt is None and quiet:
                b = base
                while b[0] == "index":
                    b = b[1]
                d = env.get(b[1].lower()) if b[0] == "var" else None
                bt = d["type"] if d else None
            st = bt if bt and bt.lower() in structs else None
        if st is None:
            return None
        for f in structs[st.lower()]["fields"]:
            if f["name"].lower() == e[2].lower():
                return f
        return None

    def member(e, ln):
        base = e[1]
        if base[0] == "index":
            bt = ty(base, ln)
            if bt and bt.lower() in structs:
                return struct_field(bt, e[2], ln, "")
            if bt and fb_of(bt) is not None:  # E3a 實例陣列元素 `ax[i].busy`、`t[0].Q`
                b = base
                while b[0] == "index":
                    b = b[1]
                if b[0] == "var":
                    fb_used.setdefault(b[1].lower(), ln)
                return fb_member(fb_of(bt), bt, e[2], ln)
            if bt:
                err(ln, f"{bt} element has no member {e[2]}")
            return None
        if base[0] == "member":
            bt = member(base, ln)
            return struct_field(bt, e[2], ln, "") if bt else None
        if base[0] != "var":
            return None
        d = env.get(base[1].lower())
        if d is None:
            err(ln, f"undeclared variable {base[1]}")
            return None
        if d["type"].lower() in structs:
            return struct_field(d["type"], e[2], ln, base[1])
        fb = fb_of(d["type"])
        if fb is None:
            err(ln, f"{base[1]} is {d['type']}, has no member {e[2]}")
            return None
        if d.get("array"):
            err(ln, f"{base[1]} is an array of {fbname(d['type'])}; use {base[1]}[i].{e[2]}")
            return None
        fb_used.setdefault(base[1].lower(), ln)
        return fb_member(fb, d["type"], e[2], ln)

    def fbname(t):
        """FB 型別的宣告名稱(parser 會把型別名稱轉大寫)。"""
        return ufb[t.lower()]["name"] if t.lower() in ufb else t

    def fb_member(fb, t, m, ln):
        outs = {**fb.inputs_t, **fb.outputs_t}
        mt = {k.upper(): x for k, x in outs.items()}.get(m.upper())
        if mt is None:
            err(ln, f"{fbname(t)} has no member {m}")
        return mt

    def stype(x, ln):
        if x[0] == "var":
            d = env.get(x[1].lower())
            if d and not d.get("array") and d["type"].lower() in structs:
                return d["type"].lower()
        elif x[0] in ("member", "index"):
            t = member(x, ln) if x[0] == "member" else ty(x, ln)
            if t and t.lower() in structs:
                return t.lower()
        return None

    def cval(x):
        """compile-time integer value of an array bound (literal, -literal, + - * / MOD, VAR CONSTANT), else None."""
        return _cint(x, env.get)

    def shape(d):
        out = []
        for lo, hi in d.get("dims") or [d["array"]]:
            a, b = cval(lo), cval(hi)
            if a is None or b is None:
                return None
            out.append(b - a + 1)
        return out

    def whole_array(e, ln):
        """declaration of a bare (unindexed) array reference `a` / `s.f`, else None."""
        if e[0] == "var":
            d = env.get(e[1].lower())
            return d if d and d.get("array") else None
        if e[0] == "member":
            f = field_of(e, ln, quiet=True)
            return f if f and f.get("array") else None
        return None

    def array_match(dst, src, ln, what):
        """whole-array assignment / argument: same element type and same shape."""
        if dst["type"].lower() in structs or src["type"].lower() in structs:
            err(ln, f"{what}: ARRAY OF STRUCT cannot be passed or assigned as a whole yet")
            return
        if dst["type"] != src["type"]:
            err(ln, f"{what}: ARRAY OF {src['type']} given, ARRAY OF {dst['type']} expected")
            return
        a, b = shape(dst), shape(src)
        if a is not None and b is not None and a != b:
            err(ln, f"{what}: array shape {b} does not match {a}")

    def arg(param, v, ln, owner):
        """check one call argument; array parameters take a whole array variable, STRUCT parameters a STRUCT of the same type."""
        if param is not None and not param.get("array") and param["type"].lower() in structs:
            if stype(v, ln) != param["type"].lower():
                sn = structs[param["type"].lower()]["name"]
                err(ln, f"parameter {param['name']} of {owner} is a STRUCT; pass a variable of type {sn}")
            return
        if param is None or not param.get("array"):
            ty(v, ln)
            return
        src = whole_array(v, ln)
        if src is None:
            ty(v, ln)
            err(ln, f"parameter {param['name']} of {owner} is an ARRAY; pass a whole array variable")
            return
        array_match(param, src, ln, f"argument {param['name']} of {owner}")

    def assign(target, e, ln):
        if target[0] == "enum":
            err(ln, f"cannot assign to enumeration value {target[1]}#{target[2]}")
            ty(e, ln)
            return
        if const_guard(target, ln):
            ty(e, ln)
            return
        dst = whole_array(target, ln)
        if dst is not None:
            src = whole_array(e, ln)
            if src is None:
                n = target[1] if target[0] == "var" else target[2]
                err(ln, f"cannot assign whole array {n}; use {n}[i] (or assign an array of the same shape)")
                return
            array_match(dst, src, ln, "array assignment")
            return
        st = stype(target, ln)
        if st:
            if stype(e, ln) != st:
                err(ln, f"STRUCT {structs[st]['name']} can only be assigned a STRUCT of the same type")
            return
        tt = ty(target, ln)
        if target[0] == "var" and target[1].lower() in for_vars:
            err(ln, f"FOR control variable {target[1]} must not be changed inside its loop; use EXIT to leave early", "warning")
        if target[0] == "member":
            b = target[1]
            while b[0] == "index":
                b = b[1]
            bd = env.get(b[1].lower()) if b[0] == "var" else None
            fb = fb_of(bd["type"]) if bd else None
            if fb is not None and target[2].upper() in {k.upper() for k in fb.outputs_t}:
                err(ln, f"output {target[2]} of function block {b[1]} is read-only outside the block")
        if target[0] == "var":
            d = env.get(target[1].lower())
            if d and d["section"] == "input":
                err(ln, f"write to input variable {target[1]}", "warning")
            if d and d.get("array"):
                err(ln, f"cannot assign whole array {target[1]}; use {target[1]}[i]")
                return
            if d and fb_of(d["type"]) is not None:
                err(ln, f"cannot assign to function block instance {target[1]}")
                return
            if d and d["type"].lower() in structs:
                err(ln, f"cannot assign whole STRUCT {target[1]}; assign its fields")
                return
        et = ty(e, ln)
        if target[0] == "var" and e[0] == "str":
            d = env.get(target[1].lower())
            if d and d.get("strlen") and len(e[1]) > d["strlen"]:
                err(ln, f"string '{e[1]}' ({len(e[1])} chars) is longer than {target[1]} : STRING({d['strlen']}); "
                        "it will be truncated", "warning")
        fits(tt, et, e, ln, dst=_txt(target))

    def fits(tt, et, e, ln, what="", dst=None, out=None):
        """值(型別 et、運算式 e)能不能放進型別 tt:指派、初值、FB / FUNCTION 引數共用。what:訊息前綴;dst:指派目標的文字。
        FB 輸出 `out => dst` 沒有運算式(e = None),以 out = (輸出名稱, 讀取它的運算式) 代替,只用於訊息。"""
        if tt is None or et is None or fb_of(tt) is not None or tt.lower() in structs:
            return
        if edef(tt) is not None:
            enum_mix(tt, et, e, ln, "assign")
            return
        if edef(et) is not None:
            if _kind(tt) == "num":
                enum_mix(et, tt, out[1] if out else e, ln, "from-enum", dst, out and out[0])
            else:
                err(ln, f"{what}type mismatch: {edef(et)['name']} assigned to {tt}")
            return
        if what and tt in ("TIME", "LTIME") and et in INT_RANGES and prof.name == "rockwell":
            return  # Logix 沒有 TIME:PT 以 DINT 毫秒傳入(手冊 5.1)
        kt, ke = _kind(tt), _kind(et)
        if kt == "bool" and e in (("num", 0), ("num", 1)):  # IEC 表 5:布林字面值也可寫 0 / 1
            return
        if kt != ke:
            err(ln, f"{what}type mismatch: {et} assigned to {tt}")
        elif tt in INT_RANGES and et in ("REAL", "LREAL"):
            err(ln, f"{what}REAL assigned to {tt} needs explicit conversion", "warning")
        elif tt in INT_RANGES and et in INT_RANGES:
            k = _cint(e, env.get) if e is not None else None
            if k is not None:
                if not INT_RANGES[tt][0] <= k <= INT_RANGES[tt][1] and not (tt in _BITSTR and -(1 << _BITS[tt] - 1) <= k < 0):
                    err(ln, f"{what}constant {k} does not fit {tt} [{INT_RANGES[tt][0]}..{INT_RANGES[tt][1]}]; it would be stored as a wrapped value", "warning")
            elif e is not None and e[0] in ("var", "member", "index", "func") and _BITS[et] > _BITS[tt]:
                err(ln, f"{what}{et} assigned to {tt} may lose data; convert explicitly ({et}_TO_{tt})", "warning")

    def stmts(body, depth=0):
        for s in body:
            k = s[0]
            if k == "assign":
                assign(s[1], s[2], s[3])
            elif k == "call":
                call(s)
            elif k in ("exit", "continue") and depth == 0:
                err(s[1], f"{k.upper()} used outside of a loop")
            elif k == "if":
                lns = s[3] if len(s) > 3 else []
                for i, (c, b) in enumerate(s[1]):
                    cond(c, lns[i] if i < len(lns) else 0)  # IF / ELSIF 所在行(原本一律 0,訊息沒有行號)
                    stmts(b, depth)
                stmts(s[2], depth)
            elif k == "case":
                cln = s[4] if len(s) > 4 else 0
                st = ty(s[1], cln)
                if st is not None and edef(st) is None and (_kind(st) != "num" or st in ("REAL", "LREAL")):
                    err(cln, f"CASE selector must be an integer or an enumeration, not {st}", "warning" if st == "BOOL" else "error")
                for ai, (labels, b) in enumerate(s[2]):
                    aln = s[5][ai] if len(s) > 5 and ai < len(s[5]) else cln
                    for lo, hi in labels:
                        for x in (lo, hi):
                            if x is None:
                                continue
                            lt = ty(x, aln)
                            if edef(st) is not None:
                                enum_mix(st, lt, x, aln, "label")
                            elif edef(lt) is not None and st is not None:
                                if _kind(st) == "num":
                                    err(aln, f"CASE label {lt and edef(lt)['name']}#{x[2]} on {st} selector "
                                             "relies on implicit enum-to-integer conversion; declare the selector "
                                             f"as {edef(lt)['name']}", "warning")
                                else:
                                    err(aln, f"type mismatch: {edef(lt)['name']} label for {st} selector")
                    stmts(b, depth)
                stmts(s[3], depth)
            elif k == "for":
                ty(("var", s[1]), s[6])
                const_guard(("var", s[1]), s[6])
                for x in s[2:5]:
                    ty(x, s[6])
                for_vars.append(s[1].lower())
                stmts(s[5], depth + 1)
                for_vars.pop()
            elif k == "while":
                cond(s[1], s[3])
                stmts(s[2], depth + 1)
            elif k == "repeat":
                stmts(s[1], depth + 1)
                cond(s[2], s[3])

    def cond(c, ln=0):
        t = ty(c, ln)
        if t is not None and _kind(t) != "bool":
            err(ln, f"condition is {t}, expected BOOL", "warning")

    def call(s):
        ln = s[3]
        tgt = s[1]
        if tgt[0] == "index":  # E3a 實例陣列元素 `ax[i](...)`
            b = tgt
            while b[0] == "index":
                b = b[1]
            d = env.get(b[1].lower()) if b[0] == "var" else None
            if d is None or fb_of(d["type"]) is None:
                what = f"ARRAY OF {d['type']}" if d is not None and d.get("array") else (
                    "not declared" if d is None and b[0] == "var" else None)
                err(ln, f"call target {_txt(tgt)} is not a function block instance"
                        + (f" ({b[1]} is {what})" if what else ""))
                return
            if ty(tgt, ln) is None:  # 索引個數 / 型別 / 常數索引範圍
                return
            fb_called.add(b[1].lower())
        else:
            d = env.get(tgt[1].lower()) if tgt[0] == "var" else None
            if d is not None and d.get("array") and fb_of(d["type"]) is not None:
                err(ln, f"{tgt[1]} is an array of {fbname(d['type'])}; call one element: {tgt[1]}[i](...)")
                return
            if d is not None:
                fb_called.add(tgt[1].lower())
        fb = fb_of(d["type"]) if d else None
        if fb is None and d is None and tgt[0] == "var" and tgt[1].lower() in ufn:
            ty(("func", tgt[1], s[2]), ln)  # user function called as a statement
            return
        if fb is None:
            err(ln, f"call target {tgt[1] if tgt[0] == 'var' else '?'} is not a declared function block")
            return
        ins = {k.upper() for k in fb.inputs_t}
        outs = {k.upper() for k in fb.outputs_t}
        params = getattr(fb, "params", {})
        itypes, otypes = {k.upper(): t for k, t in fb.inputs_t.items()}, {k.upper(): t for k, t in fb.outputs_t.items()}
        order, pos = list(itypes), 0
        for name, op, v in s[2]:
            if name is None:
                if pos >= len(order):
                    err(ln, f"too many arguments for {fbname(d['type'])}")
                    break
                name, pos = order[pos], pos + 1
            if op != "=>":
                p = params.get(name.upper())
                arg(p, v, ln, fbname(d["type"]))
                if not (p or {}).get("array") and whole_array(v, ln) is None and stype(v, ln) is None:
                    fits(itypes.get(name.upper()), ty(v, ln), v, ln, f"{fbname(d['type'])}.{name}: ")
            elif (otypes.get(name.upper()) or "").lower() in structs:
                if stype(v, ln) != otypes[name.upper()].lower():
                    err(ln, f"output {name} of {fbname(d['type'])} is a STRUCT; assign it to a variable of type "
                            f"{structs[otypes[name.upper()].lower()]['name']}")
            else:
                fits(ty(v, ln), otypes.get(name.upper()), None, ln, f"{fbname(d['type'])}.{name} => ", expr_text(v), (name, ("member", tgt, name)))
            if op == "=>" or (name and name.upper() in getattr(fb, "inouts", ())):
                const_guard(v, ln)
            if name and name.upper() not in (outs if op == "=>" else ins):
                err(ln, f"{fbname(d['type'])} has no {'output' if op == '=>' else 'input'} {name}")

    def enum_inits():
        """列舉變數的初值(例 `st : E_State := 10;`)套用與指派相同的規則。"""
        for d, ln in enum_init:
            enum_mix(d["type"], ty(d["init"], ln), d["init"], ln, "assign")
        enum_init.clear()

    fb_called, fb_used = set(), {}
    for_vars = []

    looped = {}

    def contains(t):
        """FB 型別直接 / 間接包含自己(IEC 不允許遞迴)。每個型別只走一次(F2f:原本每條路徑重走,
        22 層各宣告兩個下層實例的 FB 要檢查 10 秒);走訪中先記 True,再遇到就是迴圈。"""
        t = t.lower()
        if t not in ufb:
            return False
        if t not in looped:
            looped[t] = True
            looped[t] = any([contains(x["type"]) for x in ufb[t]["decls"]])
        return looped[t]
    for d in ufb.values():
        if contains(d["name"]):
            err(0, f"FUNCTION_BLOCK {d['name']} contains an instance of itself (recursion is not allowed)")

    def never_called():
        """E3a:讀寫成員卻從未呼叫的 FB 實例(含實例陣列)— 輸出永遠停在初值。
        全域 / 外部實例可能在其他 POU 呼叫,不檢查。"""
        for n, ln in sorted(fb_used.items(), key=lambda x: x[1]):
            d = env.get(n)
            if n in fb_called or d is None or d.get("glob") or d["section"] in ("external", "inout"):
                continue
            nm = d["name"] + ("[i]" if d.get("array") else "")
            err(ln, f"function block instance {nm} ({fbname(d['type'])}) is used but never called — "
                    f"its outputs never update; call {nm}(...) every scan", "warning")
        fb_called.clear()
        fb_used.clear()

    def decl_inits(decls):
        """宣告初值與陣列邊界:型別規則同指派;邊界必須是編譯期整數常數(VAR CONSTANT 不論宣告先後)。"""
        def one(t, x, ln, nm):
            if x[0] in ("arrinit", "structinit"):
                return
            if edef(t) is None:
                fits(t, ty(x, ln), x, ln, f"initial value of {nm}: ")

        def struct(t, x, ln, nm):
            if x[0] != "structinit":
                err(ln, f"{nm}: STRUCT needs an initialiser like (a := 1)")
                return
            fs = {f["name"].lower(): f for f in structs[t.lower()]["fields"]}
            for k, v in x[1]:
                f = fs.get(k.lower())
                if f is None:
                    err(ln, f"{nm}: STRUCT {structs[t.lower()]['name']} has no field {k}")
                else:
                    value(f, v, ln, f"{nm}.{k}")

        def value(d, x, ln, nm):
            items = x[1] if x[0] == "arrinit" else [x]
            if d.get("array"):
                if x[0] != "arrinit":
                    err(ln, f"array {nm} needs an initialiser like [1, 2, 3]")
                    return
                size = shape(d)
                if size and len(items) > math.prod(size):
                    err(ln, f"array {nm}: too many initial values ({len(items)} for {math.prod(size)} elements)")
            for v in items:
                if d["type"].lower() in structs:
                    struct(d["type"], v, ln, nm)
                else:
                    one(d["type"], v, ln, nm)
        for d in decls:
            ln = d.get("line", 0)
            for lo, hi in d.get("dims") or ([d["array"]] if d.get("array") else []):
                a, z = _cint(lo, env.get), _cint(hi, env.get)
                if a is None or z is None:
                    err(ln, f"array bounds of {d['name']} must be integer constants")
                elif z < a:
                    err(ln, f"array {d['name']}: upper bound {z} < lower bound {a}")
            x, fb = d.get("init"), fb_of(d["type"])
            if x is None:
                continue
            if fb is not None:
                ps = {k.upper(): t for k, t in fb.inputs_t.items()}
                if x[0] != "structinit":
                    err(ln, f"{d['name']}: function block instance needs an initialiser like (PT := T#1s)")
                    continue
                for k, v in x[1]:
                    if k.upper() not in ps:
                        err(ln, f"{fbname(d['type'])} has no input {k}")
                    else:
                        one(ps[k.upper()], v, ln, f"{d['name']}.{k}")
            else:
                value(d, x, ln, d["name"])

    enum_inits()
    decl_inits(prog["decls"])
    stmts(prog["body"])
    never_called()
    for fn in list(ufn.values()) + list(ufb.values()):
        decls = list(fn["decls"])
        if fn["kind"] == "function":
            if fn["type"] not in prof.types and edef(fn["type"]) is None:
                err(0, "return " + _bad_type(fn["type"], fn["name"], prof))
            decls.append({"name": fn["name"], "type": fn["type"], "section": "local", "init": None, "array": None})
        load_scope(decls, fn["name"])
        enum_inits()
        decl_inits(fn["decls"])
        issues += _addr_issues(ebase(fn["decls"]), prof, f"{'FUNCTION' if fn['kind'] == 'function' else 'FUNCTION_BLOCK'} {fn['name']}")
        stmts(fn["body"])
        never_called()
    issues += [Issue("warning", ln, f"dialect: {m}") for ln, m in dialect_issues(src, prof.name)]
    issues += [Issue(*x) for x in safety_issues(prog)]  # E1 工控安全 lint(U11–U13、QA1)
    if rack is not None:  # E11 H2:AT 位址是否在機架模組的通道上、種類 / 大小相符、沒有兩個變數接同一通道
        from .rack import code_issues
        issues += [Issue("warning", ln, f"hw: {m}") for ln, m in code_issues(rack, prog, prof.name)]
    return issues
