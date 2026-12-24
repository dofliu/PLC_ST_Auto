"""Vendor dialect hints: warnings for ST that is valid IEC but risky on a target platform.

Rules are conservative approximations; they never produce errors.
"""
import re

from .interpreter import FB_TYPES, FUNCS
from .lexer import STError, tokenize

_IEC_NAMES = set(FUNCS) | {n.upper() for n in FB_TYPES} | {
    "INT", "DINT", "REAL", "BOOL", "TIME", "STRING", "BYTE", "WORD", "DWORD",
    "LTIME", "TOD", "DATE", "DT", "WSTRING", "CHAR",
}
# IEC 61131-3 keywords outside plain ST (SFC, configuration, EN/ENO); this tool's lexer accepts them as
# identifiers, but strict compilers (matiec, CODESYS) reject e.g. `step : INT;`
_IEC_KEYWORDS = {
    "STEP", "END_STEP", "INITIAL_STEP", "TRANSITION", "END_TRANSITION", "ACTION", "END_ACTION", "FROM",
    "CONFIGURATION", "RESOURCE", "TASK", "ON", "WITH", "SINGLE", "INTERVAL", "PRIORITY",
    "READ_ONLY", "READ_WRITE", "R_EDGE", "F_EDGE", "EN", "ENO",
}
# keywords that close a compound statement; IEC 61131-3 still requires the statement's terminating ';' after them
_END_STMT = {"END_IF", "END_CASE", "END_FOR", "END_WHILE", "END_REPEAT"}
# function blocks of IEC 61131-3 1st edition annex, shipped in the matiec/OpenPLC (and Beremiz) standard library
_ANNEX_FBS = {"INTEGRAL", "DERIVATIVE", "PID", "RAMP", "HYSTERESIS"}
# identifiers a given platform rejects or treats specially (extra to _IEC_NAMES)
_RESERVED = {
    "codesys": {"THIS", "SUPER", "POINTER", "REFERENCE", "METHOD", "PROPERTY", "INTERFACE", "ADR", "SIZEOF"},
    "siemens": {"DB", "FC", "FB", "OB", "DATE", "TOD", "DT", "ANY", "VARIANT", "REGION"},
    "rockwell": {"TIMER", "COUNTER", "CONTROL", "MESSAGE", "AXIS"},
}
# Logix 5000 Structured Text equivalents of IEC function blocks (used in rockwell warnings).
# D3:ST 的 TONR/TOFR/CTUD 使用 FBD_TIMER / FBD_COUNTER 型別(TIMER / COUNTER 是階梯圖 TON/CTU 用的);待實機 HV-R2
_LOGIX_EQUIV = {
    "TON": "use an FBD_TIMER tag with the TONR instruction",
    "TOF": "use an FBD_TIMER tag with the TOFR instruction",
    "TP": "no pulse-timer instruction; build it from TONR plus a one-shot (OSRI)",
    "CTU": "use an FBD_COUNTER tag with the CTUD instruction (CUEnable)",
    "CTD": "use an FBD_COUNTER tag with the CTUD instruction (CDEnable)",
    "CTUD": "use an FBD_COUNTER tag with the CTUD instruction",
    "R_TRIG": "use the OSRI (one shot rising with input) instruction with a FBD_ONESHOT tag",
    "F_TRIG": "use the OSFI (one shot falling with input) instruction with a FBD_ONESHOT tag",
    "RS": "write the latch as boolean logic, e.g. q := NOT reset1 AND (set OR q)",
    "SR": "write the latch as boolean logic, e.g. q := set1 OR (NOT reset AND q)",
}


def _logix_equiv(fb):
    """型別化變體(LTON、TON_LTIME、CTU_DINT…)沿用基本 FB 的 Logix 對應建議。"""
    base = re.sub(r"_(LTIME|DINT|LINT|UDINT|ULINT)$", "", fb)
    if base not in _LOGIX_EQUIV and base.startswith("L") and base[1:] in _LOGIX_EQUIV:
        base = base[1:]
    return _LOGIX_EQUIV.get(base, "no direct equivalent; rewrite with Logix instructions")


# how each platform handles IEC direct addresses (AT %I/%Q/%M) and VAR_TEMP
_ADDR_HINT = {
    "rockwell": "Logix has no direct addresses; make the tag an alias of the module point (e.g. Local:1:I.Data.0)",
    "mitsubishi": "GX Works3 assigns devices (X0 / Y0 / M0 / D0) in the label table instead of %I/%Q/%M addresses",
    "omron": "Sysmac NJ/NX maps I/O through the I/O Map (device variables), not %I/%Q addresses",
}
_NO_TEMP = {
    "rockwell": "Logix has no VAR_TEMP; use a local tag and initialise it at the start of the routine",
    "mitsubishi": "GX Works3 has no VAR_TEMP label class; use VAR and initialise it every scan",
    "omron": "Sysmac Studio has no VAR_TEMP; use an internal variable and initialise it every scan",
}
_GLOBAL_HINT = {
    "siemens": "TIA Portal has no VAR_GLOBAL in SCL source; put shared data in a global DB (or the PLC tag table) "
               "and access it as \"DB\".member",
    "rockwell": "Logix has no VAR_GLOBAL; create controller-scoped tags (programs see them without VAR_EXTERNAL)",
    "mitsubishi": "GX Works3 declares shared data as global labels in the Global Label table, not in ST source",
    "omron": "Sysmac Studio declares shared data in the Global Variable table; POUs reference it as External variables",
}
# MELSEC device labels like X0, Y1F, D100:X / Y / B / W 以 16 進位編號,其餘(M、D、T、C…)為 10 進位
# (E3b 修正:原本全部當 16 進位,`tDeb`、`cAdd` 這類一般名稱被誤判為裝置)
_DEVICE = re.compile(r"^(?:[XYBW][0-9A-F]+|[MDLFVSTCRZ][0-9]+)$", re.I)


def _family(profile):
    return profile.split("-")[0]


# E2b:沒有使用者列舉型別的平台,匯出時以整數字面量取代(名稱留在註解)
_ENUM_HINT = {
    "siemens": "TIA Portal has no user-defined enumeration types; the SCL export writes each value as an integer "
               "literal with the name in a comment (alternatively define the values as constants in the PLC tag table)",
    "rockwell": "Logix has no enumeration types; the L5X export writes each value as an integer literal "
                "with the name in a comment",
    "mitsubishi": "GX Works3 has no enumeration types; the GX Works3 export writes each value as an integer literal "
                  "with the name in a comment",
}


def _enums(src):
    """程式的列舉定義 {小寫名稱: 定義};語法錯誤時回傳 {}(由檢查器報錯)。"""
    if "TYPE" not in src.upper():
        return {}
    from .parser import parse
    try:
        return parse(src).get("enums") or {}
    except STError:
        return {}


def _enum_issues(warn, fam, enums, toks):
    for ed in sorted(enums.values(), key=lambda e: e["line"]):
        if fam in _ENUM_HINT:
            warn(ed["line"], f"enumeration {ed['name']}: {_ENUM_HINT[fam]}")
    if fam == "omron":
        seen = {}
        for ed in sorted(enums.values(), key=lambda e: e["line"]):
            for vn, _ in ed["values"]:
                other = seen.setdefault(vn.upper(), ed)
                if other is not ed:
                    warn(ed["line"], f"enumeration value {vn} exists in both {other['name']} and {ed['name']}: "
                                     "Sysmac Studio references enumerators by bare name, so they must be unique "
                                     "(the Sysmac export stops); rename one of them")
    if fam != "rockwell":
        return
    # Logix UDT 成員沒有預設值:STRUCT 欄位初值(含列舉欄位隱含的非 0 預設成員)匯入後都是 0
    in_struct, after, ftype, finit = False, False, None, False
    for k, v, ln in toks:
        if k == "kw" and v in ("STRUCT", "END_STRUCT"):
            in_struct, after = v == "STRUCT", False
        elif not in_struct:
            continue
        elif k == "op" and v == ":":
            after, ftype, finit = True, None, False
        elif k == "op" and v == ":=" and after:
            finit = True
            warn(ln, "STRUCT member initial value is not exported to L5X: Logix UDT members have no default value "
                     "and start at 0 after import; assign it on the first scan (IF S:FS THEN ... END_IF)")
        elif k == "id" and after and not finit:
            ftype = v
        elif k == "op" and v == ";":
            ed = enums.get((ftype or "").lower())
            if after and not finit and ed and dict(ed["values"])[ed["default"]] != 0:
                warn(ln, f"STRUCT member of enumeration type {ed['name']} starts at {ed['default']} "
                         f"({dict(ed['values'])[ed['default']]}) in IEC but at 0 after L5X import "
                         "(Logix UDT members have no default value); assign it on the first scan")
            after = False


# E3b:FB 實例陣列(IEC 第 3 版)在各平台 / 各匯出格式的對應
_FB_ARRAY_HINT = {
    "siemens": "the SCL export keeps it as a multi-instance array inside an FB (a PROGRAM becomes FB + instance DB + OB, "
               "since TIA OBs have no static area; TON → TON_TIME); calling elements with a variable index needs "
               "optimized block access, verify on your CPU / TIA version",
    "mitsubishi": "the GX Works3 export does not support arrays of function block instances; "
                  "declare separate instances",
    "omron": "the Sysmac export does not support arrays of function block instances; declare separate instances",
}


def _fb_array_issues(warn, fam, toks):
    """`x : ARRAY[..] OF <標準 FB 或自訂 FB>` 宣告的平台提示(只在宣告行報一次)。"""
    if fam not in _FB_ARRAY_HINT and fam != "rockwell":
        return
    std = {n.upper() for n in FB_TYPES}
    user = {toks[i + 1][1].upper() for i, t in enumerate(toks[:-1])
            if t[:2] == ("kw", "FUNCTION_BLOCK") and toks[i + 1][0] == "id"}
    for i, (k, v, ln) in enumerate(toks):
        if not (k == "kw" and v == "ARRAY") or i < 2 or toks[i - 1][:2] != ("op", ":") or toks[i - 2][0] != "id":
            continue
        j = i
        while j < len(toks) and toks[j][:2] not in (("kw", "OF"), ("op", ";")):
            j += 1
        if j + 1 >= len(toks) or toks[j][1] != "OF" or toks[j + 1][0] != "id":
            continue
        name, et = toks[i - 2][1], toks[j + 1][1].upper()
        if et not in std and et not in user:
            continue
        if fam == "rockwell":
            msg = (f"Logix ST cannot call IEC {et} elements and the L5X export stops; rewrite it as an array of "
                   f"Logix tags ({_logix_equiv(et)})" if et in std else
                   "the L5X export makes it an array of Add-On Instruction tags called as "
                   f"{toks[j + 1][1]}({name}[i]); Logix arrays start at 0, so declare ARRAY[0..n-1]")
        else:
            msg = _FB_ARRAY_HINT[fam]
        warn(ln, f"function block instance array {name} (ARRAY OF {toks[j + 1][1]}): {msg}")


def _l5x_init_warning(warn, ln, block, names, decl_type, enums=()):
    """D3:L5X 只能把基本型別(BOOL/SINT/INT/DINT/LINT/REAL 及其對映)的純量與陣列初值寫進標籤;
    STRING、STRUCT(UDT)、FB 實例的初值匯出時沒有對應寫法,匯入後是空字串 / 0,與虛擬 PLC 不同 → 明確提醒。"""
    from .export import _L5X_ATOMIC, _L5X_TYPE
    if block in ("VAR_TEMP", "VAR_IN_OUT") or not decl_type:  # VAR_TEMP 初值由匯出改為本體開頭指派
        return
    up = [t.upper() for t in decl_type]
    base = decl_type[up.index("OF") + 1] if "ARRAY" in up and "OF" in up[:-1] else decl_type[0]
    if _L5X_TYPE.get(base.upper(), base.upper()) in _L5X_ATOMIC or base.lower() in enums:
        return  # E2b:列舉匯出為基底整數型別,初值是整數字面量
    who = ", ".join(n for n, _ in names) or "?"
    warn(ln, f"initial value of {who} ({base}{' array' if 'ARRAY' in up else ''}) is not exported to L5X: "
             "Logix STRING / UDT / instance tags start empty or 0 after import; set the value in Studio 5000 "
             "or assign it on the first scan (IF S:FS THEN ... END_IF)")


def _bool_array_issues(warn, toks):
    """F2:Logix 的 BOOL 陣列長度是 32 的倍數,L5X 匯出時往上補齊。"""
    for i in range(len(toks) - 7):
        t = [x[:2] for x in toks[i:i + 8]]
        if t[0] == ("kw", "ARRAY") and t[1] == ("op", "[") and t[2][0] == t[4][0] == "num" and t[5] == ("op", "]") \
                and t[7][1] == "BOOL":
            n = int(t[4][1]) - int(t[2][1]) + 1
            if n % 32:
                warn(toks[i][2], f"BOOL array of {n} elements is exported as BOOL[{-(-n // 32) * 32}]: "
                                 "Logix BOOL arrays come in multiples of 32")


def _fb_init_issues(warn, fam, toks):
    """F2:`t : TON := (PT := T#2s);` 是合法的 IEC 宣告初值;SCL / GX Works3 / Sysmac 匯入時能不能帶進實例沒有實機確認。"""
    from .interpreter import FB_TYPES
    for i in range(len(toks) - 3):
        if toks[i][:2] == ("op", ":") and toks[i + 1][0] == "id" and toks[i + 1][1].upper() in FB_TYPES and toks[i + 2][:2] == ("op", ":="):
            tool = {"siemens": "TIA Portal", "mitsubishi": "GX Works3", "omron": "Sysmac Studio"}[fam]
            warn(toks[i][2], f"initial value of a {toks[i + 1][1].upper()} instance: {tool} may not import it into the instance data; "
                             "pass the value in the call instead, e.g. t(IN := x, PT := T#2s)")


_L5X_NARROW = {"USINT": "SINT", "UINT": "INT", "UDINT": "DINT", "BYTE": "SINT", "WORD": "INT", "DWORD": "DINT", "LREAL": "REAL"}


def dialect_issues(src, profile):
    """Return (line, message) warnings for `profile`; empty for generic profiles."""
    fam = _family(profile)
    toks = tokenize(src)
    out = []
    seen = set()

    def warn(ln, msg):
        if (ln, msg) not in seen:
            seen.add((ln, msg))
            out.append((ln, msg))

    enums = _enums(src)
    _enum_issues(warn, fam, enums, toks)
    _fb_array_issues(warn, fam, toks)
    if fam == "rockwell":
        _bool_array_issues(warn, toks)
    if fam in ("siemens", "mitsubishi", "omron"):
        _fb_init_issues(warn, fam, toks)

    reserved = _RESERVED.get(fam, set())
    fb_names = {n.upper() for n in FB_TYPES}
    in_var = addr_seen = False
    names = []  # declared names awaiting their ':' (handles `a, b : INT`)
    after_colon = False
    block, decl_type, init_seen = "", [], False  # D3:Rockwell 初值無法寫入 L5X 標籤的宣告
    for k, v, ln in toks:
        if k == "addr":
            if names and names[-1][0].upper() == "AT":
                names.pop()
            if fam in _ADDR_HINT and not addr_seen:
                warn(ln, f"direct address {v}: {_ADDR_HINT[fam]}")
            elif fam == "siemens":
                if re.match(r"%[IQM]X", v):
                    warn(ln, f"{v}: TIA Portal writes bit addresses without X ({v[:2]}{v[3:]})")
                if not addr_seen:
                    warn(ln, "in TIA Portal absolute addresses belong in the PLC tag table; "
                             "the SCL export moves located variables there")
            addr_seen = True
        elif k == "kw" and v == "PERSISTENT" and fam not in ("codesys", "iec"):
            warn(ln, "PERSISTENT is a CODESYS extension; use RETAIN or the platform's retentive setting")
        elif k == "kw" and v == "VAR_TEMP" and fam in _NO_TEMP:
            warn(ln, _NO_TEMP[fam])
        elif k == "kw" and v == "VAR_GLOBAL" and fam in _GLOBAL_HINT and not any("VAR_GLOBAL" in m for _, m in out):
            warn(ln, f"VAR_GLOBAL: {_GLOBAL_HINT[fam]}")
        if k == "kw" and v.startswith("VAR"):
            in_var, names, after_colon, block = True, [], False, v
        elif k == "kw" and v == "END_VAR":
            in_var = False
        elif in_var:
            if fam == "rockwell" and after_colon and not init_seen:
                if k == "op" and v == ":=":
                    init_seen = True
                    _l5x_init_warning(warn, ln, block, names, decl_type, enums)
                elif k in ("id", "kw"):
                    decl_type.append(v)
            if k == "op" and v == ":":
                after_colon, decl_type, init_seen = True, [], False
                for nm, nl in names:
                    up = nm.upper()
                    if up in _IEC_KEYWORDS:
                        edge = up in ("R_EDGE", "F_EDGE")  # C3:LLM 常把邊緣偵測實例取名 r_edge / f_edge
                        warn(nl, f"variable {nm} is an IEC 61131-3 keyword "
                                 f"({'edge-detection qualifier' if edge else 'SFC/configuration'}); "
                                 f"matiec rejects it and other compilers may, rename it "
                                 f"(e.g. {nm.lower()}{'_trig' if edge else '_no'})")
                    elif up in _ANNEX_FBS:
                        warn(nl, f"variable {nm} collides with the {up} function block of the OpenPLC/matiec "
                                 f"standard library; rename it for portability")
                    elif up in _IEC_NAMES:
                        warn(nl, f"variable {nm} shadows a standard function/type name; rename it for portability")
                    elif up in reserved:
                        warn(nl, f"variable {nm} is reserved on {fam}")
                    elif fam == "mitsubishi" and _DEVICE.match(nm):
                        warn(nl, f"label {nm} looks like a MELSEC device address; GX Works rejects it")
            elif k == "op" and v == ";":
                names, after_colon = [], False
            elif k == "id" and not after_colon:
                names.append((v, ln))
            elif k in ("id", "kw") and fam == "rockwell" and not init_seen and v.upper() in _L5X_NARROW:
                t = _L5X_NARROW[v.upper()]
                warn(ln, f"{', '.join(n for n, _ in names)}: {v.upper()} is exported to L5X as {t} "
                         + ("(32-bit float, about 7 digits); add small steps up in a DINT, a long running REAL total stops growing"
                            if t == "REAL" else "(signed: large values turn negative); use a wider signed type such as DINT "
                                                "if the value can exceed it"))
            elif k == "id" and fam == "rockwell" and v.upper() in fb_names:
                warn(ln, f"Logix has no IEC {v.upper()} block; {_logix_equiv(v.upper())}")
        if fam == "rockwell":
            if k == "time":
                warn(ln, "Logix has no T# literal; use DINT milliseconds")
            elif k == "dtlit":
                warn(ln, f"Logix has no {v[0]} type or literal; use DINT milliseconds or the wall-clock "
                         "GSV WallClockTime object")
            elif k == "op" and v == "**":
                warn(ln, "Logix uses XPY(a, b) instead of **")
            elif k == "kw" and v == "CONTINUE":
                warn(ln, "Logix ST has no CONTINUE; put the rest of the loop body inside an IF")
        elif k == "kw" and v == "CONTINUE" and fam in ("mitsubishi", "omron"):
            warn(ln, "CONTINUE is an IEC 61131-3 3rd edition statement; check that this tool accepts it, "
                     "or put the rest of the loop body inside an IF")
    # D2-F2:IEC 61131-3 每個敘述(含 IF/CASE/FOR/WHILE/REPEAT)都以 ';' 結尾。本工具與 CODESYS 接受 `END_IF` 後不加分號,
    # matiec/OpenPLC 則編譯失敗(`';' missing at the end of statement`);LLM(例:gpt-5-mini)常這樣寫。
    for i, (k, v, ln) in enumerate(toks):
        if k == "kw" and v in _END_STMT and not (i + 1 < len(toks) and toks[i + 1][:2] == ("op", ";")):
            warn(ln, f"{v} without ';': IEC 61131-3 ends every statement with ';' and matiec/OpenPLC rejects it "
                     f"(some IDEs accept it); write {v};")
    return out


# ---------------------------------------------------------------- E5(U4):目標平台規則注入 system prompt
# 規則來自本模組的方言知識(_RESERVED、_LOGIX_EQUIV、_NO_TEMP、_GLOBAL_HINT、_ENUM_HINT、_FB_ARRAY_HINT、_DEVICE)、
# profiles.py 的型別表與 export.py 會中止匯出的條件,與 check()/dialect_issues() 同一來源;
# 程式仍是在虛擬 PLC 上模擬的 IEC 61131-3 ST,規則只要求避開「目標平台沒有、匯出會中止或會出方言警告」的寫法,
# 不要求寫廠牌專屬指令(例:Rockwell 的 TONR 在這裡不能模擬)。
_TYPE_ORDER = ("BOOL", "SINT", "INT", "DINT", "LINT", "USINT", "UINT", "UDINT", "ULINT", "BYTE", "WORD", "DWORD",
               "LWORD", "REAL", "LREAL", "TIME", "LTIME", "TOD", "DATE", "DT", "STRING", "WSTRING", "CHAR")
_PORTABLE_KEYWORDS = ("STEP", "ACTION", "TRANSITION", "TASK", "ON", "FROM", "R_EDGE", "F_EDGE", "EN", "ENO")
_NO_TEMP_PROMPT = "no VAR_TEMP (use VAR and assign it at the start of every scan)"
_NO_GLOBAL_PROMPT = "no VAR_GLOBAL / VAR_EXTERNAL (keep shared data inside the PROGRAM)"
_VENDORS = ("siemens", "rockwell", "mitsubishi", "omron", "codesys")


def _cap(s):
    return s[:1].upper() + s[1:]


def _types_rule(prof):
    """依 profile 型別表列出可用 / 不可用型別(與 check() 的「type X not supported by profile」同一張表)。"""
    allowed = [t for t in _TYPE_ORDER if t in prof.types]
    missing = [t for t in _TYPE_ORDER if t not in prof.types]
    if not missing:
        return None
    return (f"Data types: use only {', '.join(allowed)}. Never declare {', '.join(missing)} "
            f"(the checker rejects them on {prof.name}).")


def _reserved_rule(fam):
    names = sorted(_RESERVED.get(fam, ()))
    return f"Do not name variables {', '.join(names)} (reserved on {fam})." if names else None


def _family_rules(fam, prof_name):
    if fam == "siemens":
        return [
            "Write IEC 61131-3 ST (PROGRAM ... END_PROGRAM), not TIA Portal SCL source: no '#' before local names, "
            "no quoted \"tags\" or \"DB\".member access, no REGION, no ORGANIZATION_BLOCK / DATA_BLOCK; "
            "the SCL export generates the TIA blocks.",
            "The SCL export turns a PROGRAM P with variables or FB instances into FUNCTION_BLOCK \"P_FB\" + instance DB "
            "\"P_DB\" + OB \"P\" (TIA OBs have no static area): never use VAR_IN_OUT in the PROGRAM and never name "
            "another POU P_FB or P_DB.",
            "Use the IEC names TON, TOF, TP, CTU, CTD, CTUD for timers / counters (the export maps them to TIA's "
            "TON_TIME, CTU_INT ...); never write TON_TIME, IEC_TIMER or instance DB names in the ST.",
            "Keep direct addresses in IEC form inside VAR of the PROGRAM (`x AT %IX0.0 : BOOL;`, the export writes "
            "TIA's %I0.0 to the PLC tag table); never declare AT addresses inside a FUNCTION or FUNCTION_BLOCK.",
            f"{_cap(_NO_GLOBAL_PROMPT)}: TIA Portal shares data through global DBs.",
            "Enumeration types (TYPE ... END_TYPE) are allowed; " + _ENUM_HINT["siemens"].partition("; ")[2] + ".",
        ]
    if fam == "rockwell":
        timers = ", ".join(f"{fb} ({_LOGIX_EQUIV[fb].replace('use ', '')})" for fb in ("TON", "TOF", "CTU"))
        return [
            "Logix has no TIME type and no T# literal: keep every duration in DINT milliseconds "
            "(`FillTime_ms : DINT := 5000;`) and pass it to timers as `PT := FillTime_ms` or `PT := 5000`.",
            "Edge detection: write one-shots as logic (`start_pulse := start AND NOT start_prev; start_prev := start;`) "
            "instead of R_TRIG / F_TRIG (Logix uses OSRI / OSFI).",
            "Latches: write boolean logic (`motor := (start OR motor) AND NOT stop;`) instead of RS / SR.",
            f"TON / TOF / CTU / CTD / CTUD are simulated here and converted by hand for Logix: {timers}; "
            "never use TP (Logix ST has no pulse timer), never declare arrays of timers / counters.",
            "Arrays must start at 0 with at most 3 dimensions: `ARRAY[0..9] OF INT` (Logix arrays are 0-based; "
            "the L5X export stops otherwise).",
            f"{_cap(_NO_TEMP_PROMPT)}; {_NO_GLOBAL_PROMPT}; no user FUNCTION "
            "(a FUNCTION_BLOCK becomes an Add-On Instruction whose VAR_INPUT / VAR_OUTPUT must be elementary scalars).",
            "Do not give STRING, STRUCT-member or FB-instance variables initial values (they are not exported to L5X); "
            "assign them on the first scan instead. Do not use the ** operator (Logix uses XPY).",
        ]
    if fam == "mitsubishi":
        return [
            "Label names must not look like MELSEC devices (X0, Y1F, B0, W10, M100, D200, T1, C5 ...): GX Works3 "
            "rejects them; use descriptive names such as tDelay, cntParts, stepNo.",
            f"{_cap(_NO_TEMP_PROMPT)}; {_NO_GLOBAL_PROMPT}.",
            "Write everything in one PROGRAM (STRUCT types are fine): the GX Works3 export does not support user "
            "FUNCTION / FUNCTION_BLOCK or arrays of function block instances (declare separate instances).",
            "Enumeration types (TYPE ... END_TYPE) are allowed; " + _ENUM_HINT["mitsubishi"].partition("; ")[2] + ".",
        ]
    if fam == "omron":
        return [
            "TIME is already 64-bit (nanosecond resolution) on Sysmac; use TIME, never LTIME.",
            f"{_cap(_NO_TEMP_PROMPT)}; {_NO_GLOBAL_PROMPT}.",
            "Write everything in one PROGRAM (STRUCT types are fine): the Sysmac export does not support user "
            "FUNCTION / FUNCTION_BLOCK or arrays of function block instances (declare separate instances).",
            "Enumeration value names must be unique across all enumeration types (Sysmac references them by bare name).",
        ]
    if prof_name == "strict":
        return ["Integer overflow faults the PLC on this profile: keep arithmetic inside the type range "
                "(check limits before adding / multiplying, use DINT for sums and counters)."]
    if prof_name == "saturate":
        return ["Integer overflow clamps to the type limit on this profile (no wrap-around): do not rely on wrapping."]
    return []


def portability_rules():
    """所有 profile 共用的可攜性規則(對應 dialect_issues 在任何 profile 都會報的警告)。"""
    return [
        "End every statement with ';', including " + "; ".join(sorted(_END_STMT, key=["END_IF", "END_CASE", "END_FOR",
                                                                                       "END_WHILE", "END_REPEAT"].index))
        + "; (matiec / OpenPLC reject a missing ';').",
        "Never name a variable after an IEC keyword or a standard function / type (e.g. "
        + ", ".join(_PORTABLE_KEYWORDS) + ", TON, MAX, TIME, PID, INTEGRAL); use names such as step_no, r_trig_start.",
    ]


def prompt_rules(profile):
    """E5(U4):目標平台的 prompt 規則清單(英文);未知 profile 回傳 []。"""
    from .profiles import PROFILES
    prof = PROFILES.get((profile or "").lower())
    if prof is None:
        return []
    fam = _family(prof.name)
    rules = [r for r in (_types_rule(prof),) if r]
    rules += _family_rules(fam, prof.name)
    rules += [r for r in (_reserved_rule(fam),) if r]
    return rules


def platform_prompt(profile):
    """system prompt 的目標平台段落:平台名稱與說明 + 平台規則(覆蓋前面的一般規則)。"""
    from .profiles import PROFILES
    prof = PROFILES.get((profile or "").lower())
    if prof is None:
        return f"Target vendor: {profile}."
    head = f"Target platform: {prof.name} ({prof.note})."
    rules = prompt_rules(prof.name)
    if not rules:
        return head
    where = ("simulated here as IEC 61131-3 ST and then exported for this platform"
             if _family(prof.name) in _VENDORS else "simulated here as IEC 61131-3 ST")
    return (head + f"\nPlatform rules for {prof.name} (the code is {where}; these rules take precedence over "
            "the general rules above):\n" + "\n".join(f"- {r}" for r in rules))
