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
    # D2-F2:IEC 61131-3 每個敘述(含 IF/CASE/FOR/WHILE/REPEAT)都以 ';' 結尾。本工具與 CODESYS 接受 `END_IF` 後不加分號,
    # matiec/OpenPLC 則編譯失敗(`';' missing at the end of statement`);LLM(例:gpt-5-mini)常這樣寫。
    for i, (k, v, ln) in enumerate(toks):
        if k == "kw" and v in _END_STMT and not (i + 1 < len(toks) and toks[i + 1][:2] == ("op", ";")):
            warn(ln, f"{v} without ';': IEC 61131-3 ends every statement with ';' and matiec/OpenPLC rejects it "
                     f"(some IDEs accept it); write {v};")
    return out
