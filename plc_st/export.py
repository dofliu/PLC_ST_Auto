"""匯出:PLCopen XML(TC6 v2.01,CODESYS/Beckhoff/多數工具可匯入)、Siemens SCL(.scl)、純文字 ST。

以文字層級切分 PROGRAM(宣告區 / 本體),不改動使用者程式邏輯。"""
import os
import re
from datetime import datetime, timezone
from xml.sax.saxutils import escape, quoteattr

from .enumlower import enum_defs, enum_notes, lower_enums
from .lexer import STError, parse_time
from .parser import Parser
from .textio import xml_safe

_PROG = re.compile(r"PROGRAM\s+(\w+)(.*?)END_PROGRAM", re.S | re.I)
_BLOCK = re.compile(r"\b(VAR(?:_INPUT|_OUTPUT|_IN_OUT|_TEMP|_GLOBAL|_EXTERNAL)?)\b((?:\s+(?:CONSTANT|RETAIN|NON_RETAIN|PERSISTENT)\b)*)(.*?)\bEND_VAR\b",
                    re.S | re.I)
_AT = re.compile(r"(\w+)\s+AT\s+(%[\w.]+)$", re.I)


class _Kind(str):
    """VAR 區段名稱(字串,與舊介面相容),另帶 mods(CONSTANT/RETAIN/PERSISTENT…)與 addrs {變數: 位址}。"""
    mods = frozenset()
    addrs = {}


def _blocks(nocom, masked, i0, i1):
    """[i0, i1) 內的 VAR 區段 → ([( _Kind, [(name, type, init)] )], 最後一個 END_VAR 之後的位置)。"""
    blocks, last = [], i0
    for b in _BLOCK.finditer(masked, i0, i1):
        kind = _Kind(b.group(1).upper())
        kind.mods = frozenset(b.group(2).upper().split())
        kind.addrs = {}
        decls = []
        for names, typ, init in _decls(nocom, masked, *b.span(3)):
            for n in names:
                m = _AT.match(n)
                if m:
                    n = m.group(1)
                    kind.addrs[n] = m.group(2).upper()
                decls.append((n, typ, init))
        blocks.append((kind, decls))
        last = b.end()
    return blocks, last
_BASE = {"BOOL", "SINT", "INT", "DINT", "LINT", "USINT", "UINT", "UDINT", "ULINT",
         "BYTE", "WORD", "DWORD", "LWORD", "REAL", "LREAL", "TIME", "STRING", "TOD", "DATE", "DT"}
_SECTION = {"VAR": "localVars", "VAR_INPUT": "inputVars", "VAR_OUTPUT": "outputVars", "VAR_IN_OUT": "inOutVars",
            "VAR_TEMP": "tempVars", "VAR_EXTERNAL": "externalVars", "VAR_GLOBAL": "globalVars"}


# 字串需認得 IEC 跳脫($' 是字串內的單引號),否則遮罩會提早結束,字串後半被當成程式碼改寫
_LIT = re.compile(r"'(?:\$.|[^'$])*'|\"(?:\$.|[^\"$])*\"|\(\*.*?\*\)|//[^\n]*", re.S)


def _cdata(line):
    return line.replace("]]>", "]]]]><![CDATA[>")


def _sub_code(pattern, repl, text, flags=0):
    """只在程式碼上取代:於遮罩文字(註解變空白、字串內容變 '_')比對,套用到原文同一區間。
    比對區間內含註解或字串(原文與遮罩不同)時略過,確保字串與註解內容不被改動。"""
    masked = _views(text)[1]
    out, pos = [], 0
    for m in re.finditer(pattern, masked, flags):
        if m.start() < pos or text[m.start():m.end()] != m.group():
            continue
        out.append(text[pos:m.start()] + (repl(m) if callable(repl) else m.expand(repl)))
        pos = m.end()
    return "".join(out) + text[pos:]


def _views(src):
    """同長度的兩份文字:nocom = 註解換成空白(字串保留);masked = 再把字串內容換成 '_'。
    結構判斷(找 TYPE/VAR 區塊、切 ';'、找 ':'/':=')一律在 masked 上做,取值時切 nocom 同位置,
    因此字串內的 ';'、'(*'、'//'、':=' 不會被誤判。"""
    nocom, masked = list(src), list(src)
    for m in _LIT.finditer(src):
        a, b = m.span()
        if m.group()[0] in "'\"":
            for i in range(a + 1, b - 1):
                masked[i] = "\n" if src[i] == "\n" else "_"
        else:
            for i in range(a, b):
                nocom[i] = masked[i] = "\n" if src[i] == "\n" else " "
    return "".join(nocom), "".join(masked)


def _decls(nocom, masked, a, b, what="宣告"):
    """把 [a, b) 區間依頂層 ';' 切成 [(names, type, init|None)]。"""
    out, start = [], a
    for i in range(a, b + 1):
        if i < b and masked[i] != ";":
            continue
        ms, ns, start = masked[start:i], nocom[start:i], i + 1
        if not ms.strip():
            continue
        c = ms.find(":")
        if c < 0 or ms.startswith(":=", c):
            raise STError(f"export: 無法解析{what} {ns.strip()!r}")
        ce = ms.find(":=", c + 1)
        typ = ns[c + 1:ce] if ce >= 0 else ns[c + 1:]
        init = ns[ce + 2:].strip() if ce >= 0 else ""
        names = [n.strip() for n in ns[:c].split(",")]
        out.append((names, " ".join(typ.split()), init or None))
    return out


def split_program(src):
    """回傳 (name, [(kind, [(name,type,init)])], decl_text, body_text)。"""
    nocom, masked = _views(src)
    m = _PROG.search(masked)
    if not m:
        raise STError("export: 找不到 PROGRAM ... END_PROGRAM")
    name, (i0, i1) = m.group(1), m.span(2)
    blocks, last = _blocks(nocom, masked, i0, i1)
    return name, blocks, src[i0:last].strip(), src[last:i1].strip()


_POU = re.compile(r"\b(FUNCTION_BLOCK|FUNCTION|PROGRAM)\s+(\w+)(.*?)\bEND_\1\b", re.S | re.I)
_KIND = {"FUNCTION": "function", "FUNCTION_BLOCK": "fb", "PROGRAM": "program"}


def split_pous(src):
    """依原始順序切出所有 POU:[{kind: function|fb|program, name, rtype, blocks, decl, body}]。
    blocks = [(VAR 區段, [(name, type, init)])];decl / body 為原文(保留註解)。"""
    nocom, masked = _views(src)
    out = []
    for m in _POU.finditer(masked):
        kind, (i0, i1) = _KIND[m.group(1).upper()], m.span(3)
        rtype = None
        if kind == "function":
            r = re.match(r"\s*:\s*(\w+)", masked[i0:i1])
            if not r:
                raise STError(f"export: FUNCTION {m.group(2)} 缺少回傳型別")
            rtype, i0 = r.group(1), i0 + r.end()
        blocks, last = _blocks(nocom, masked, i0, i1)
        out.append({"kind": kind, "name": m.group(2), "rtype": rtype, "blocks": blocks,
                    "decl": src[i0:last].strip(), "body": src[last:i1].strip()})
    if sum(p["kind"] == "program" for p in out) != 1:
        raise STError("export: 找不到 PROGRAM ... END_PROGRAM" if not any(p["kind"] == "program" for p in out)
                      else "export: 僅支援單一 PROGRAM")
    return out


def global_blocks(src):
    """POU 之外(頂層,CODESYS GVL 寫法)的 VAR_GLOBAL 區段:[(_Kind, [(name, type, init)])]。"""
    nocom, masked = _views(src)
    spans = [m.span() for m in _POU.finditer(masked)]
    out = []
    for b in _BLOCK.finditer(masked):
        if b.group(1).upper() != "VAR_GLOBAL" or any(a <= b.start() < e for a, e in spans):
            continue
        out += _blocks(nocom, masked, b.start(), b.end())[0]
    return out


def _consts(blocks, where="", seed=None):
    """VAR CONSTANT 區段中可算出整數值的常數 {小寫名稱: 值}(可引用先前宣告的常數;
    seed = 外層已知常數,例如全域常數,本地常數可引用它們,同名時本地優先)。"""
    out = dict(seed or {})
    for kind, decls in blocks:
        if "CONSTANT" not in kind.mods:
            continue
        for n, t, init in decls:
            if init and not re.match(r"(?i)ARRAY\b", t):
                try:
                    out[n.lower()] = _const_int(init, where, out)
                except STError:
                    pass
    return out


def _const_int(text, where, consts=None):
    """陣列邊界:完整解析並計算整數常數運算式(+ - * / MOD、括號、負號、VAR CONSTANT 整數常數)。
    無法完整解析或含變數/實數時明確報錯,不做部分比對。"""
    try:
        p = Parser(text)
        e = p.expr()
        p.expect("eof")
    except STError:
        raise STError(f"export: {where} 陣列邊界 {text.strip()!r} 無法解析") from None

    def ev(e):
        if e[0] == "num" and isinstance(e[1], int):
            return e[1]
        if e[0] == "var" and consts and e[1].lower() in consts:
            return consts[e[1].lower()]
        if e[0] == "neg":
            return -ev(e[1])
        if e[0] == "bin" and e[1] in ("+", "-", "*", "/", "MOD"):
            a, b = ev(e[2]), ev(e[3])
            if e[1] in ("/", "MOD") and b == 0:
                raise STError(f"export: {where} 陣列邊界 {text.strip()!r} 除以 0")
            if e[1] == "/":
                return int(a / b)
            if e[1] == "MOD":
                return a - b * int(a / b)
            return {"+": a + b, "-": a - b, "*": a * b}[e[1]]
        raise STError(f"export: {where} 陣列邊界 {text.strip()!r} 須為整數常數運算式"
                      "(僅支援整數與 VAR CONSTANT 整數常數,不支援變數/實數)")
    return ev(e)


def _array_type(t, where, consts=None):
    """'ARRAY[lo..hi, ...] OF T' → ([(lo, hi), ...], 'T');非陣列回傳 None。"""
    t = t.strip()
    if not re.match(r"(?i)ARRAY\b", t):
        return None
    m = re.fullmatch(r"(?is)ARRAY\s*\[(.*?)\]\s*OF\s+(\w+(?:\s*[\[(]\s*\w+\s*[\])])?)", t)
    if not m:
        raise STError(f"export: {where} 陣列型別 {t!r} 無法解析")
    dims = []
    for part in _split_top(m.group(1)):
        lo, sep, hi = part.partition("..")
        if not sep:
            raise STError(f"export: {where} 陣列範圍 {part!r} 須為 lo..hi")
        a, b = _const_int(lo, where, consts), _const_int(hi, where, consts)
        if b < a:
            raise STError(f"export: {where} 陣列上界 {b} < 下界 {a}")
        dims.append((a, b))
    return dims, m.group(2)


_STRN = re.compile(r"^\s*(W?)STRING\s*[\(\[]\s*(\d+)\s*[\)\]]\s*$", re.I)
_STRN_ANY = re.compile(r"(?<!\w)(W?)STRING\s*[\(\[]\s*(\d+)\s*[\)\]]", re.I)


def _strn(t, fmt):
    """STRING(n) / STRING[n] / WSTRING[n](含 `ARRAY[…] OF STRING[n]` 的元素)→ 各廠牌寫法;沒有長度的型別原樣傳回。
    TIA / Sysmac:STRING[n];GX Works3:String(n);Logix:STRING 固定 82 字元(長度宣告無對應)。"""
    def repl(m):
        w, n = m.group(1).upper(), m.group(2)
        return {"scl": f"{w}String[{n}]", "sysmac": f"{w}STRING[{n}]", "gxworks": f"{w}String({n})", "l5x": f"{w}STRING"}.get(fmt, m.group())
    return _STRN_ANY.sub(repl, t.strip()) if _STRN_ANY.search(t) else t


def _tc6_type(t):
    """IEC 型別 → TC6 型別元素;TC6 的 string/wstring 為小寫,其餘基本型別大寫。"""
    m = _STRN.match(t)
    if m:
        return f'<{m.group(1).lower()}string length="{m.group(2)}"/>'
    u = {"TIME_OF_DAY": "TOD", "DATE_AND_TIME": "DT"}.get(t.upper(), t.upper())
    if u in ("STRING", "WSTRING"):
        return f"<{u.lower()}/>"
    return f"<{u}/>" if u in _BASE else f"<derived name={quoteattr(t)}/>"


_TYPEBLK = re.compile(r"\bTYPE\b(.*?)\bEND_TYPE\b", re.S | re.I)
_TDNAME = re.compile(r"\s*(\w+)\s*:\s*")
_TDSTRUCT = re.compile(r"STRUCT\b(.*?)\bEND_STRUCT\b\s*;?", re.S | re.I)


def _typedefs(src):
    """TYPE 區塊內的每個定義(E2a 起一個區塊可含多個定義):[(名稱, "struct"|"enum", 欄位區間)]。
    STRUCT 的欄位區間為 END_STRUCT 之前的文字(在 _views 的遮罩文字上切,字串/註解不影響);列舉為 None。
    原本以單一正規式比對 `TYPE x : STRUCT … END_STRUCT END_TYPE`,一個區塊有兩個 STRUCT 時欄位會吃到下一個定義。"""
    masked = _views(src)[1]
    out = []
    for b in _TYPEBLK.finditer(masked):
        pos, end = b.start(1), b.end(1)
        while True:
            m = _TDNAME.match(masked, pos, end)
            if not m:
                break
            s = _TDSTRUCT.match(masked, m.end(), end)
            if s:
                out.append((m.group(1), "struct", s.span(1)))
                pos = s.end()
                continue
            depth, j = 0, m.end()
            while j < end and not (depth == 0 and masked[j] == ";"):
                depth += (masked[j] == "(") - (masked[j] == ")")
                j += 1
            out.append((m.group(1), "enum", None))
            pos = j + 1
    return out


def _structs(src):
    """[(STRUCT 名稱, 欄位區間起, 迄)]。"""
    return [(n, a, b) for n, k, sp in _typedefs(src) if k == "struct" for a, b in [sp]]


def _split_top(text):
    """依最外層逗號切分(括號/中括號/字串內不切)。"""
    parts, depth, cur, q, esc = [], 0, [], "", False
    for ch in text:
        if esc:  # $' 等跳脫字元不結束字串
            esc = False
        elif q and ch == "$":
            esc = True
        elif q:
            q = "" if ch == q else q
        elif ch in "'\"":
            q = ch
        if not q:
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
            elif ch == "," and depth == 0:
                parts.append("".join(cur).strip())
                cur = []
                continue
        cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur).strip())
    return parts


def _tc6_value(v):
    """ST 初始值文字 → TC6 value 元素(simpleValue / arrayValue / structValue)。"""
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        return "<arrayValue>" + "".join(f"<value>{_tc6_value(x)}</value>" for x in _split_top(v[1:-1])) + "</arrayValue>"
    if v.startswith("(") and v.endswith(")"):
        out = []
        for item in _split_top(v[1:-1]):
            k, _, val = item.partition(":=")
            if not _:
                raise STError(f"export: 無法解析 STRUCT 初始值 {item!r}")
            out.append(f"<value member={quoteattr(k.strip())}>{_tc6_value(val)}</value>")
        return "<structValue>" + "".join(out) + "</structValue>"
    return f"<simpleValue value={quoteattr(v)}/>"


def _expand(t, where, consts):
    """型別文字中的陣列邊界改寫為數字(`ARRAY[1..N] OF INT` → `ARRAY[1..4] OF INT`);非陣列原樣回傳。"""
    arr = _array_type(t, where, consts)
    if not arr:
        return t
    return "ARRAY[" + ", ".join(f"{a}..{b}" for a, b in arr[0]) + f"] OF {arr[1]}"


def _expand_text(text, where, consts):
    """宣告原文中引用常數名稱的陣列邊界改寫為數字(註解與字串不動)。"""
    masked = _views(text)[1]
    for m in reversed(list(re.finditer(r"(?i)\bARRAY\s*\[[^\]]*\]\s*OF\s+\w+", masked))):
        if re.search(r"[A-Za-z_]", m.group().split("]")[0][5:]):
            text = text[:m.start()] + _expand(text[m.start():m.end()], where, consts) + text[m.end():]
    return text


_TEMP_MAX = 64  # 暫存陣列逐元素展開的上限


def _array_items(init):
    """陣列初值文字 `[1, 2, 3(0)]` → 逐元素清單(展開重複初值 n(v))。"""
    v = init.strip()
    if not (v.startswith("[") and v.endswith("]")):
        raise STError(f"export: 陣列初值 {init!r} 須為 [..] 形式")
    out = []
    for item in _split_top(v[1:-1]):
        m = re.fullmatch(r"(\d+)\s*\((.*)\)", item, re.S)
        out += [m.group(2).strip()] * int(m.group(1)) if m else [item]
    return out


def _temp_init(blocks, where, note, consts=None):
    """VAR_TEMP 在 IEC / 虛擬 PLC 每次執行都重新初始化;目標平台的暫存或區域變數不保證,
    因此回傳要補在本體開頭的指派敘述:純量一行;基本型別陣列(≤ _TEMP_MAX 個元素)逐元素指派,
    使匯出後的行為與虛擬 PLC 一致。結構或過大的陣列無法自動展開:有初值時報錯,無初值時加提醒註解。"""
    pre = []
    for kind, decls in blocks:
        if kind != "VAR_TEMP":
            continue
        for n, t, init in decls:
            arr = _array_type(t, f"{where}.{n}", consts)
            if not arr and t.upper() in _BASE:
                pre.append(f"{n} := {init or _SCL_ZERO.get(t.upper(), '0')};")
                continue
            size = 1
            for lo, hi in (arr[0] if arr else []):
                size *= hi - lo + 1
            if not arr or arr[1].upper() not in _BASE or size > _TEMP_MAX:
                if init:
                    raise STError(f"export: {where} 的 VAR_TEMP {n} 為結構或超過 {_TEMP_MAX} 個元素的陣列且有初始值,"
                                  "無法自動展開,請改在本體內指派")
                pre.append(f"// 注意:{n} 為暫存變數,{note},使用前請先指派")
                continue
            items = _array_items(init) if init else []
            if len(items) > size:
                raise STError(f"export: {where} 的 VAR_TEMP {n} 初始值 {len(items)} 個,超過陣列大小 {size}")
            zero = _SCL_ZERO.get(arr[1].upper(), "0")
            for k in range(size):  # 列優先,與虛擬 PLC 相同
                idx, r = [], k
                for lo, hi in reversed(arr[0]):
                    idx.append(lo + r % (hi - lo + 1))
                    r //= hi - lo + 1
                pre.append(f"{n}[{', '.join(map(str, reversed(idx)))}] := {items[k] if k < len(items) else zero};")
    return pre


def _tc6_vartype(t, where="", consts=None):
    arr = _array_type(t, where, consts)
    if arr:
        dims = "".join(f'<dimension lower="{a}" upper="{b}"/>' for a, b in arr[0])
        return f"<array>{dims}<baseType>{_tc6_type(arr[1])}</baseType></array>"
    return _tc6_type(t.strip())


def _datatypes(src):
    """TYPE ... STRUCT → TC6 <dataType>(欄位型別含 ARRAY / 巢狀 STRUCT / 初始值)。"""
    nocom, masked = _views(src)
    defs = _typedefs(src)
    enums = {ed["name"].lower(): ed for ed in enum_defs(src)} if any(k == "enum" for _, k, _ in defs) else {}
    out = []
    for tname, kind, span in defs:
        if kind == "enum":  # E2b:<enum><values><value name value/>…</values><baseType/></enum>
            ed = enums[tname.lower()]
            vals = "".join(f"<value name={quoteattr(vn)} value=\"{v}\"/>" for vn, v in ed["values"])
            iv = (f'<initialValue><simpleValue value={quoteattr(ed["default"])}/></initialValue>'
                  if ed["default"] != ed["values"][0][0] else "")  # 型別預設值(未給時 IEC 為第一個成員)
            out.append(f"<dataType name={quoteattr(ed['name'])}><baseType><enum><values>{vals}</values>"
                       f"<baseType>{_tc6_type(ed['base'])}</baseType></enum></baseType>{iv}</dataType>")
            continue
        fields = []
        for names, typ, init in _decls(nocom, masked, *span, what=" STRUCT 欄位"):
            iv = f"<initialValue>{_tc6_value(init)}</initialValue>" if init else ""
            for n in names:
                fields.append(f"<variable name={quoteattr(n)}><type>{_tc6_vartype(typ, f'{tname}.{n}')}</type>{iv}</variable>")
        out.append(f"<dataType name={quoteattr(tname)}><baseType><struct>{''.join(fields)}</struct></baseType></dataType>")
    return out


_POUTYPE = {"function": "function", "fb": "functionBlock", "program": "program"}


def _enum_prep(src, fmt):
    """E2b:沒有使用者列舉型別的平台(SCL / L5X / GX Works3)→ (改寫後原文, 對照表註解行);
    Sysmac → 成員名稱寫法。沒有列舉時原樣傳回、對照表為空。"""
    if not any(k == "enum" for _, k, _ in _typedefs(src)):
        return src, []
    defs = enum_defs(src)
    platform = {"scl": "TIA Portal SCL", "l5x": "Logix", "gxworks": "GX Works3", "sysmac": "Sysmac Studio"}[fmt]
    if fmt == "sysmac":
        return lower_enums(src, "name"), []
    head = [f"Enumerations converted for {platform} (no user-defined enumeration types): "
            "each value is written as its integer literal followed by the enumeration name in a comment"]
    base = _l5x_enum_base if fmt == "l5x" else None
    notes = enum_notes(defs)
    if base:  # 對照表寫實際使用的 Logix 型別
        notes = [n.replace(f"({ed['base']})", f"({base(ed)})", 1) for n, ed in zip(notes, defs)]
    return lower_enums(src, "num", base=base), head + ["  " + x for x in notes]


def _l5x_enum_base(ed):
    """Logix 只有有號整數:有號基底沿用;無號 / 位元字串基底改用 DINT(值放不下時 LINT,再放不下報錯)。"""
    if ed["base"] in ("SINT", "INT", "DINT", "LINT"):
        return ed["base"]
    for t in ("DINT", "LINT"):
        lo, hi = _L5X_RANGE[t]
        if all(lo <= v <= hi for _, v in ed["values"]):
            return t
    raise STError(f"export l5x: enumeration {ed['name']} ({ed['base']}) has values beyond Logix LINT")


def to_plcopen(src, project="PLC_ST_Auto"):
    """PROGRAM + 自訂 FUNCTION / FUNCTION_BLOCK → TC6 <pou>(function 帶 returnType);只有 PROGRAM 掛到 task。"""
    pous = split_pous(src)
    name = next(p["name"] for p in pous if p["kind"] == "program")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    o = ['<?xml version="1.0" encoding="utf-8"?>',
         '<project xmlns="http://www.plcopen.org/xml/tc6_0201">',
         f'  <fileHeader companyName="" productName="PLC_ST_Auto" productVersion="1.0" creationDateTime="{now}"/>',
         f'  <contentHeader name={quoteattr(project)}><coordinateInfo>'
         '<fbd><scaling x="1" y="1"/></fbd><ld><scaling x="1" y="1"/></ld><sfc><scaling x="1" y="1"/></sfc>'
         '</coordinateInfo></contentHeader>',
         '  <types><dataTypes>' + "".join(_datatypes(src)) + '</dataTypes><pous>']
    gblocks = global_blocks(src)
    gconsts = _consts(gblocks, "VAR_GLOBAL")

    def varlist(kind, decls, consts, tag, indent="      "):
        attrs = "".join(f' {a}="true"' for a, k in (("constant", "CONSTANT"), ("retain", "RETAIN"),
                                                     ("nonretain", "NON_RETAIN"), ("persistent", "PERSISTENT"))
                        if k in kind.mods)
        o.append(f"{indent}<{tag}{attrs}>")
        for n, t, init in decls:
            typ = _tc6_vartype(t, n, consts)
            iv = f"<initialValue>{_tc6_value(init)}</initialValue>" if init else ""
            at = f" address={quoteattr(kind.addrs[n])}" if n in kind.addrs else ""
            o.append(f"{indent}  <variable name={quoteattr(n)}{at}><type>{typ}</type>{iv}</variable>")
        o.append(f"{indent}</{tag}>")

    for p in pous:
        o.append(f'    <pou name={quoteattr(p["name"])} pouType="{_POUTYPE[p["kind"]]}"><interface>')
        if p["rtype"]:
            o.append(f'      <returnType>{_tc6_type(p["rtype"])}</returnType>')
        consts = _consts(p["blocks"], p["name"], gconsts)
        for kind, decls in p["blocks"]:
            if decls:
                varlist(kind, decls, consts, _SECTION[kind])
        o += ["    </interface><body><ST>",
              f'      <xhtml xmlns="http://www.w3.org/1999/xhtml">{escape(p["body"])}</xhtml>',
              "    </ST></body></pou>"]
    o += ["  </pous></types>",
          '  <instances><configurations><configuration name="Config"><resource name="Res">'
          f'<task name="MainTask" interval="T#10ms" priority="1"><pouInstance name="{name}_inst" typeName={quoteattr(name)}/></task>']
    for kind, decls in gblocks:  # 頂層 VAR_GLOBAL → resource 的 globalVars(CODESYS 匯入為 GVL)
        if decls:
            varlist(kind, decls, gconsts, "globalVars", "    ")
    o += ["</resource></configuration></configurations></instances>", "</project>", ""]
    return "\n".join(o)


TC6_XSD = os.path.join(os.path.dirname(__file__), "schemas", "tc6_xml_v201.xsd")


def validate_plcopen(xml_text, xsd=TC6_XSD):
    """以 PLCopen TC6 v2.01 XSD 驗證;回傳錯誤訊息清單(空 = 通過)。需要 lxml。"""
    try:
        from lxml import etree
    except ImportError:
        raise STError("PLCopen schema 驗證需要 lxml(pip install lxml)") from None
    schema = etree.XMLSchema(etree.parse(xsd))
    try:
        doc = etree.fromstring(xml_text.encode("utf-8"))
    except (etree.XMLSyntaxError, UnicodeEncodeError) as e:
        return [f"not well-formed XML: {e}"]
    if schema.validate(doc):
        return []
    return [f"line {e.line}: {e.message}" for e in schema.error_log]


def _scl_quote(text, names):
    """把已定義的 STRUCT 型別名稱在型別位置加上雙引號(SCL UDT 引用語法)。"""
    for n in names:
        text = _sub_code(rf'(:\s*|\bOF\s+){re.escape(n)}\b(?!")', lambda m: f'{m.group(1)}"{n}"', text, re.I)
    return text


def _scl_types(src):
    """TYPE ... STRUCT → SCL `TYPE "Name" ... END_TYPE`(UDT)。回傳 (名稱清單, 文字)。"""
    nocom, masked = _views(src)
    defs = _structs(src)
    names = [d[0] for d in defs]
    out = []
    for tname, a, b in defs:
        fields = []
        for fnames, typ, init in _decls(nocom, masked, a, b, what=" STRUCT 欄位"):
            stmt = f"{', '.join(fnames)} : {_scl_quote(': ' + typ, names)[2:]}" + (f" := {init}" if init else "")
            fields.append("      " + stmt + ";")
        out.append(f'TYPE "{tname}"\nVERSION : 0.1\n   STRUCT\n' + "\n".join(fields)
                   + "\n   END_STRUCT;\nEND_TYPE\n")
    return names, "\n".join(out)


_SCL_ZERO = {"BOOL": "FALSE", "REAL": "0.0", "LREAL": "0.0", "TIME": "T#0s", "STRING": "''"}


def _in(n):
    return [f"IN{k}" for k in range(1, n + 1)]


# TIA 標準函式的正式參數(STEP 7 說明 / S7-1200 系統手冊):SCL 呼叫兩個以上參數的函式要寫參數名稱,只有一個參數時可省略。
# 可擴充輸入的函式依引數個數產生。待以 TIA Portal 編譯確認(HV-S2)。
_SCL_STD = {"LIMIT": ["MN", "IN", "MX"], "SEL": ["G", "IN0", "IN1"], "SHL": ["IN", "N"], "SHR": ["IN", "N"],
            "ROL": ["IN", "N"], "ROR": ["IN", "N"], "LEFT": ["IN", "L"], "RIGHT": ["IN", "L"],
            "MID": ["IN", "L", "P"], "DELETE": ["IN", "L", "P"], "INSERT": ["IN1", "IN2", "P"],
            "REPLACE": ["IN1", "IN2", "L", "P"], "FIND": ["IN1", "IN2"], "CONCAT": ["IN1", "IN2"],
            "MIN": _in, "MAX": _in, "MUX": lambda n: ["K"] + [f"IN{k}" for k in range(n - 1)]}
# 運算的函式形式:SCL 只有運算子(`EXPT(a, b)` → `(a ** b)`、`ADD(a, b, c)` → `(a + b + c)`、`GT(a, b)` → `(a > b)`)
_SCL_OPS = {"EXPT": "**", "ADD": "+", "SUB": "-", "MUL": "*", "DIV": "/", "MOD": "MOD", "AND": "AND", "OR": "OR", "XOR": "XOR",
            "GT": ">", "GE": ">=", "EQ": "=", "LE": "<=", "LT": "<", "NE": "<>"}


def _scl_calls(text, funcs):
    """呼叫改寫為 TIA 語法(字串與註解內不改寫;引數內的註解會被移除):
    - 自訂 FUNCTION:名稱加雙引號、位置引數補成具名(`F(a, 1)` → `"F"(x := a, y := 1)`);funcs = {小寫名稱: (名稱, [參數名…])}
    - 標準函式:位置引數補成具名(`LIMIT(0, x, 9)` → `LIMIT(MN := 0, IN := x, MX := 9)`),運算的函式形式改成運算子。"""
    from .interpreter import _order_args
    nocom, masked = _views(text)
    out, pos = [], 0

    def arg(a):
        return _scl_calls(a, funcs)

    def positional(up, args):
        """引數名稱去掉,並依 IEC 順序排好:`SUB(IN2 := 2, IN1 := 10)` → 10, 2(F2f:原本只去掉名稱,匯出成 `2 - 10`)。"""
        got = [re.match(r"\s*(?:(\w+)\s*:=)?(.*)", a, re.S).groups() for a in args]
        try:
            return [v.strip() for _, _, v in _order_args(up, [(n, ":=", v) for n, v in got])]
        except STError as e:
            raise STError(f"export scl: {e}") from None

    def paren(a):
        a = a.strip()
        return a if re.fullmatch(r"[\w.#]+", a) else f"({a})"
    for m in re.finditer(r"(?<![\w.\"])(\w+)\s*\(", masked):
        up = m.group(1).upper()
        f = funcs.get(m.group(1).lower())
        if m.start() < pos or not (f or up in _SCL_STD or up in _SCL_OPS or up == "MOVE"):
            continue
        depth, j = 1, m.end()
        while j < len(masked) and depth:
            depth += (masked[j] == "(") - (masked[j] == ")")
            j += 1
        if depth:
            raise STError(f"export scl: {m.group(1)}( 呼叫括號不成對")
        args = _split_top(nocom[m.end():j - 1])
        if not f and up in _SCL_OPS and len(args) < 2:
            continue  # 中置運算子後面剛好是括號(`a AND (b OR c)`),不是函式形式
        if not f and (up in _SCL_OPS or up == "MOVE"):
            vals = [paren(arg(a)) for a in positional(up, args)]
            op = f" {_SCL_OPS[up]} " if up in _SCL_OPS else ""
            if up in ("GT", "GE", "EQ", "LE", "LT") and len(vals) > 2:  # 多引數比較:相鄰兩兩成立
                txt = "(" + " AND ".join(f"({x}{op}{y})" for x, y in zip(vals, vals[1:])) + ")"
            else:
                txt = "(" + op.join(vals) + ")" if op else vals[0]
            out.append(text[pos:m.start()] + txt)
            pos = j
            continue
        params = f[1] if f else _SCL_STD[up](len(args)) if callable(_SCL_STD[up]) else _SCL_STD[up]
        if not f and up == "CONCAT" and len(args) > 2:  # CONCAT 只有兩個輸入 → 巢狀呼叫
            args = positional(up, args)
            txt = arg(args[0])
            for a in args[1:]:
                txt = f"{m.group(1)}(IN1 := {txt}, IN2 := {arg(a)})"
            out.append(text[pos:m.start()] + txt)
            pos = j
            continue
        if len(args) > len(params):
            raise STError(f"export scl: {m.group(1)} 呼叫引數 {len(args)} 個,超過參數 {len(params)} 個")
        named = []
        for k, a in enumerate(args):
            a = arg(a)
            top = re.sub(r"\([^()]*\)", "", _views(a)[1])
            while re.search(r"\([^()]*\)", top):
                top = re.sub(r"\([^()]*\)", "", top)
            named.append(a if ":=" in top or "=>" in top else f"{params[k]} := {a}")
        out.append(text[pos:m.start()] + (f'"{f[0]}"' if f else m.group(1)) + "(" + ", ".join(named) + ")")
        pos = j
    return "".join(out) + text[pos:]


def _scl_function(p, names, funcs):
    """FUNCTION → TIA FC:區域 VAR 改為 VAR_TEMP(FC 無靜態區),並在本體開頭補上初值指派,
    使行為與 IEC(每次呼叫重新初始化)及虛擬 PLC 一致。"""
    decl, pre = [], []
    consts = _consts(p["blocks"], p["name"])
    for kind, decls in p["blocks"]:
        if not decls:
            continue
        if kind.addrs:
            raise STError(f'export scl: FUNCTION {p["name"]} 內不可宣告直接位址(AT),請移到 PROGRAM')
        const = "CONSTANT" in kind.mods
        local = kind in ("VAR", "VAR_TEMP") and not const
        decl.append("   " + ("VAR_TEMP" if local else "VAR CONSTANT" if const else kind))
        for n, t, init in decls:
            t = _expand(t, f'{p["name"]}.{n}', consts)
            if local:
                one = _Kind("VAR_TEMP")  # 與 FB / OB 的 VAR_TEMP 同一套規則:純量一行、小陣列逐元素、其餘提醒或報錯
                pre += ["   " + x for x in _temp_init([(one, [(n, t, init)])], f'FUNCTION {p["name"]}',
                                                      "TIA 不會自動清零", consts)]
                init = None
            decl.append(f"      {n} : {t}" + (f" := {init}" if init else "") + ";")
        decl.append("   END_VAR")
    body = "\n".join(pre + [_scl_calls(p["body"], funcs)])
    return (f'FUNCTION "{p["name"]}" : {_scl_quote(": " + p["rtype"], names)[2:]}\n'
            f"{{ S7_Optimized_Access := 'TRUE' }}\nVERSION : 0.1\n"
            f'{_scl_quote(chr(10).join(decl), names)}\nBEGIN\n{body}\nEND_FUNCTION\n')


def _scl_addr(a):
    """IEC 位址 → TIA 寫法:位元位址不寫 X(%IX0.0 → %I0.0),其餘相同。"""
    return re.sub(r"^(%[IQM])X", r"\1", a.upper())


_SCL_TAGTYPE = {"BOOL": "Bool", "SINT": "SInt", "USINT": "USInt", "BYTE": "Byte", "INT": "Int", "UINT": "UInt",
                "WORD": "Word", "DINT": "DInt", "UDINT": "UDInt", "DWORD": "DWord", "REAL": "Real", "TIME": "Time",
                "LINT": "LInt", "ULINT": "ULInt", "LREAL": "LReal"}


def _cut_stmt(text, pattern):
    """在遮罩文字上找到 pattern,從原文刪除同一區間(註解/字串內不比對)。"""
    m = re.search(pattern, _views(text)[1], re.I | re.S)
    return (text[:m.start()] + text[m.end():]) if m else text


def _scl_block(p, names):
    """FB / OB 的宣告原文與本體前置敘述:直接位址變數移出(改為 PLC 變數表)、VAR_TEMP 初值移到本體開頭、
    PERSISTENT → RETAIN、引用常數的陣列邊界展開為數字。回傳 (decl, pre, tags=[(name, type, addr, init)])。"""
    text, tags, where = p["decl"], [], p["name"]
    for kind, decls in p["blocks"]:
        for n, t, init in decls:
            if n in kind.addrs:
                if p["kind"] != "program":
                    raise STError(f"export scl: FUNCTION_BLOCK {where} 內不可宣告直接位址(AT),請移到 PROGRAM")
                tags.append((n, t, kind.addrs[n], init))
                text = _cut_stmt(text, rf"[ \t]*\b{re.escape(n)}\s+AT\s+%[\w.]+\s*:[^;]*;[ \t]*\n?")
    pre = _temp_init(p["blocks"], where, "TIA 不保證清零", _consts(p["blocks"], where))
    masked = _views(text)[1]
    for b in reversed(list(_BLOCK.finditer(masked))):  # VAR_TEMP 不能帶初值:移除 `:= 值`
        if b.group(1).upper() != "VAR_TEMP":
            continue
        a, e = b.span(3)
        for m in reversed(list(re.finditer(r":=[^;]*(?=;)", masked[a:e]))):
            text = text[:a + m.start()].rstrip() + text[a + m.end():]
    def header(m):
        mods = []
        for w in m.group(2).upper().split():
            w = "RETAIN" if w == "PERSISTENT" else w
            if w not in mods:
                mods.append(w)
        return m.group(1) + "".join(" " + w for w in mods)
    masked = _views(text)[1]
    for m in reversed(list(re.finditer(r"\b(VAR\w*)((?:\s+(?:CONSTANT|RETAIN|NON_RETAIN|PERSISTENT)\b)+)", masked, re.I))):
        text = text[:m.start()] + header(m) + text[m.end():]
    text = _sub_code(r"\bVAR\w*(?:[ \t]+\w+)*\s*END_VAR[ \t]*\n?", "", text, re.I)  # 清掉變空的區段(字串/註解內不算)
    text = _expand_text(text, where, _consts(p["blocks"], where))
    return _scl_quote(text.strip(), names), pre, tags


# E3b:TIA 的 IEC 計時器 / 計數器多重背景型別名稱(S7-1200 V4 起 / S7-1500);型別化變體(TON_LTIME、CTU_DINT…)原樣保留
_SCL_FBTYPE = {"TON": "TON_TIME", "TOF": "TOF_TIME", "TP": "TP_TIME",
               "LTON": "TON_LTIME", "LTOF": "TOF_LTIME", "LTP": "TP_LTIME",
               "CTU": "CTU_INT", "CTD": "CTD_INT", "CTUD": "CTUD_INT"}


def _scl_fbtypes(decl):
    """宣告中的標準 FB 型別(單一實例與 `ARRAY[..] OF TON`)改為 TIA 名稱;初值、註解、字串不動。"""
    return _sub_code(r"(:\s*|\bOF\s+)(" + "|".join(_SCL_FBTYPE) + r")\b(?![\w\"])",
                     lambda m: m.group(1) + _SCL_FBTYPE[m.group(2).upper()], decl, re.I)


def _scl_taghead(tags):
    head = ["// === PLC 變數表(PLC tags):匯入本檔前,請先在 TIA Portal 建立下列變數 ===",
            "// Name\tData Type\tLogical Address"]
    for n, t, a, init in tags:
        head.append(f'// {n}\t{_SCL_TAGTYPE.get(t.upper(), t)}\t{_scl_addr(a)}'
                    + (f"\t(初始值 {init} 未匯出:PLC 變數無初值)" if init else ""))
    return "\n".join(head) + "\n"


def _scl_program_fb(p):
    """E3b:TIA 的 OB 只有 Temp / Constant 區(沒有 Static、Input/Output 參數),
    PROGRAM 若有需要跨掃描保存的變數(VAR / VAR_INPUT / VAR_OUTPUT,含 FB 實例與實例陣列)→ 改成 FB + 背景 DB,
    由同名 OB 呼叫。只有 VAR_TEMP / VAR CONSTANT / AT 位址變數的 PROGRAM 維持直接輸出為 OB。"""
    need = False
    for kind, decls in p["blocks"]:
        if kind == "VAR_IN_OUT" and decls:
            raise STError(f'export scl: PROGRAM {p["name"]} 的 VAR_IN_OUT 無法對應到 TIA(OB 沒有參數,'
                          "背景 DB 呼叫也沒有實際參數可傳),請改為 VAR 或移到 FUNCTION_BLOCK")
        if kind in ("VAR", "VAR_INPUT", "VAR_OUTPUT") and "CONSTANT" not in kind.mods \
                and any(n not in kind.addrs for n, _, _ in decls):
            need = True
    return need


def _scl_tagrefs(body, tags):
    """本體中引用 PLC 變數表變數處加雙引號(`start` → `"start"`);FB 呼叫的具名參數(`IN := …`)不動。"""
    if not tags:
        return body
    masked = _views(body)[1]
    pat = re.compile(r'(?<![\w.#"])(' + "|".join(re.escape(t[0]) for t in tags) + r')(?![\w"])', re.I)
    out, pos = [], 0
    for m in pat.finditer(masked):
        before, after = masked[:m.start()].rstrip(), masked[m.end():].lstrip()
        if before[-1:] in ("(", ",") and (after.startswith(":=") or after.startswith("=>")):
            continue
        out.append(body[pos:m.start()] + f'"{body[m.start():m.end()]}"')
        pos = m.end()
    return "".join(out) + body[pos:]


def to_scl(src):
    """Siemens TIA(SCL 外部來源檔 .scl):TYPE STRUCT → UDT、FUNCTION → FC、FUNCTION_BLOCK → FB、
    PROGRAM → ORGANIZATION_BLOCK;依原始順序輸出(被呼叫者在前)。
    E3b:PROGRAM 有靜態變數 / FB 實例時(TIA 的 OB 沒有 Static 區)→ `FUNCTION_BLOCK "<P>_FB"` + 背景 DB `"<P>_DB"`
    + `ORGANIZATION_BLOCK "<P>"`(本體只呼叫 `"<P>_DB"();`);FB 實例陣列成為多重背景陣列;TON → TON_TIME 等。
    列舉(E2b):TIA 沒有使用者列舉型別 → 基底整數型別 + 數值字面量(名稱寫在註解),檔頭列出對照表。"""
    src, notes = _enum_prep(src, "scl")
    pous = split_pous(src)
    names, types = _scl_types(src)
    names = names + [p["name"] for p in pous if p["kind"] == "fb"]
    funcs = {p["name"].lower(): (p["name"], [n for k, d in p["blocks"] if k in ("VAR_INPUT", "VAR_IN_OUT") for n, _, _ in d])
             for p in pous if p["kind"] == "function"}
    out = [types] if types else []
    for p in pous:
        if p["kind"] == "function":
            out.append(_scl_function(p, names, funcs))
            continue
        block = "FUNCTION_BLOCK" if p["kind"] == "fb" else "ORGANIZATION_BLOCK"
        decl, pre, tags = _scl_block(p, names)
        decl = _scl_fbtypes(decl)
        body = "\n".join(pre + [_scl_tagrefs(_scl_calls(p["body"], funcs), tags)])
        if p["kind"] == "program" and _scl_program_fb(p):
            pn = p["name"]
            taken = {n.lower() for n in names} | {q["name"].lower() for q in pous}
            for extra in (f"{pn}_FB", f"{pn}_DB"):
                if extra.lower() in taken:
                    raise STError(f"export scl: PROGRAM {pn} 需轉成 FB {pn}_FB + 背景 DB {pn}_DB,但名稱 {extra} 已被使用,請改名")
            if tags:
                out.insert(0, _scl_taghead(tags))
            out.append(f"// PROGRAM {pn} → FB \"{pn}_FB\" + 背景 DB \"{pn}_DB\" + OB \"{pn}\":TIA 的 OB 沒有靜態區,\n"
                       f"// 需跨掃描保存的變數與 FB 實例(含實例陣列 = 多重背景)放在 FB 的背景 DB;監看表用 \"{pn}_DB\".<變數>。\n"
                       f'FUNCTION_BLOCK "{pn}_FB"\n{{ S7_Optimized_Access := \'TRUE\' }}\nVERSION : 0.1\n'
                       f'{decl}\nBEGIN\n{body}\nEND_FUNCTION_BLOCK\n')
            out.append(f'DATA_BLOCK "{pn}_DB"\n{{ S7_Optimized_Access := \'TRUE\' }}\nVERSION : 0.1\n'
                       f'"{pn}_FB"\nBEGIN\nEND_DATA_BLOCK\n')
            out.append(f'ORGANIZATION_BLOCK "{pn}"\n{{ S7_Optimized_Access := \'TRUE\' }}\nVERSION : 0.1\n'
                       f'BEGIN\n"{pn}_DB"();\nEND_ORGANIZATION_BLOCK\n')
            continue
        if tags:
            out.insert(0, _scl_taghead(tags))
        out.append(f'{block} "{p["name"]}"\n{{ S7_Optimized_Access := \'TRUE\' }}\nVERSION : 0.1\n'
                   f'{decl}\nBEGIN\n{body}\nEND_{block}\n')
    if notes:
        out.insert(0, "\n".join("// " + x for x in notes) + "\n")
    return _sub_code(_STRN_ANY.pattern, lambda m: _strn(m.group(), "scl"), "\n".join(out), re.I)


_L5X_TYPE = {"TON": "TIMER", "TOF": "TIMER", "TP": "TIMER", "CTU": "COUNTER", "CTD": "COUNTER",
             "CTUD": "COUNTER", "TIME": "DINT", "UINT": "INT", "UDINT": "DINT", "USINT": "SINT",
             "BYTE": "SINT", "WORD": "INT", "DWORD": "DINT", "LREAL": "REAL"}


def _l5x_dims(dims, elem):
    """F2:Logix 的 BOOL 陣列以 DWORD 存放,長度是 32 的倍數 → 一維 BOOL 陣列往上補齊(多出的元素程式不會用到)。其他型別原樣。"""
    if elem.strip().upper() != "BOOL" or len(dims) != 1 or dims[0][0] != 0:
        return dims
    return [(0, -(-(dims[0][1] + 1) // 32) * 32 - 1)]


def _l5x_datatypes(src):
    """TYPE ... STRUCT → L5X <DataType>(UDT)。BOOL 欄位依 Logix 慣例打包進隱藏 SINT 主機成員。
    限制:Logix 成員陣列為一維且從 0 起算;STRUCT 欄位初始值無對應(UDT 不帶預設值)。"""
    nocom, masked = _views(src)
    out = []
    for tname, a, b in _structs(src):
        members = []  # (name, dtype, dim)
        for names, typ, _ in _decls(nocom, masked, a, b, what=" STRUCT 欄位"):
            where = f"{tname}.{names[0]}"
            dim = 0
            arr = _array_type(typ, where)
            if arr:
                if len(arr[0]) != 1:
                    raise STError(f"export l5x: {where} 為多維陣列,Logix UDT 成員僅支援一維")
                lo, hi = arr[0][0]
                if lo != 0:
                    raise STError(f"export l5x: {where} 陣列下界須為 0(Logix 陣列從 0 起算)")
                dim, typ = _l5x_dims([(lo, hi)], arr[1])[0][1] + 1, arr[1]
            typ = _strn(typ, "l5x")
            dt = _L5X_TYPE.get(typ.upper(), typ.upper() if typ.upper() in _BASE else typ)
            members += [(n, dt, dim) for n in names]
        # 隱藏主機名稱不可與任何欄位撞名(Logix 名稱不分大小寫)
        taken = {n.lower() for n, _, _ in members}
        k = 0
        while f"zzzzzzzzzz{tname.lower()}{k}" in taken:
            k += 1
        host = f"ZZZZZZZZZZ{tname}{k}"
        bools = [x for x in members if x[1] == "BOOL" and not x[2]]
        rows, hidden = [], bool(bools)
        if hidden:
            rows.append(f'<Member Name={quoteattr(host)} DataType="SINT" Dimension="0" Radix="Decimal" '
                        f'Hidden="true" ExternalAccess="Read/Write"/>')
        bit = 0
        for n, dt, dim in members:
            if dt == "BOOL" and not dim:
                if bit > 7:
                    raise STError(f"export l5x: {tname} 的 BOOL 欄位超過 8 個,尚未支援多個隱藏主機")
                rows.append(f'<Member Name={quoteattr(n)} DataType="BIT" Dimension="0" Radix="Decimal" '
                            f'Hidden="false" Target={quoteattr(host)} BitNumber="{bit}" ExternalAccess="Read/Write"/>')
                bit += 1
            else:
                rows.append(f'<Member Name={quoteattr(n)} DataType={quoteattr(dt)} Dimension="{dim}" '
                            f'Radix="{"Float" if dt == "REAL" else "Decimal"}" Hidden="false" ExternalAccess="Read/Write"/>')
        out.append(f'<DataType Name={quoteattr(tname)} Family="NoFamily" Class="User"><Members>'
                   + "".join(rows) + "</Members></DataType>")
    return out


_L5X_RANGE = {"SINT": (-2**7, 2**7 - 1), "INT": (-2**15, 2**15 - 1), "DINT": (-2**31, 2**31 - 1),
              "LINT": (-2**63, 2**63 - 1)}
_REAL_MAX = 3.4028235e38


def _l5x_data(dt, src_type, init, name=""):
    """純量字面量初值 → L5X <Data Format="Decorated">;無法表示(運算式/字串等)回傳 None。
    值超出 Logix 目標型別範圍時報錯(例:UINT 對映為 INT 後 60000 放不下、TIME 以 DINT 毫秒最多約 24.8 天),
    不輸出會被匯入端截斷或拒絕的數值。"""
    val = _l5x_value(dt, src_type, init, name)
    if val is None:
        return None
    radix = "Float" if dt == "REAL" else "Decimal"
    return f'<Data Format="Decorated"><DataValue DataType="{dt}" Radix="{radix}" Value="{val}"/></Data>'


def _l5x_array_data(dt, elem_type, dims, init, name, consts):
    """D3:基本型別陣列初值 → <Data Format="Decorated"><Array …><Element Index="[i,j]" …/></Array></Data>。
    原本陣列初值一律不輸出,匯入後全部為 0,與虛擬 PLC 結果不同(例 `m : ARRAY[0..1,0..2] OF INT := [1,2,3,4,5,6]`)。
    依列優先展開(含 `n(v)` 重複),未列出的元素為 0;元素不是字面量時報錯而不是靜默丟掉。
    `<Array>` 的 Dimensions 以逗號分隔、Index 為 `[i,j]`(依 Studio 5000 匯出檔慣例,尚未以實機匯入確認,見實機驗證清單 HV-R4)。"""
    if not (init or "").strip() or dt not in _L5X_ATOMIC:
        return None
    vals = {}
    for path, item in _flat_init(name, init, f"ARRAY[{', '.join(f'{lo}..{hi}' for lo, hi in dims)}] OF {elem_type}",
                                 {}, consts):
        v = _l5x_value(dt, elem_type, item, path)
        if v is None:
            raise STError(f"export l5x: 陣列 {name} 的初值 {item.strip()!r}({path})不是字面量,無法寫入標籤;"
                          "請改為字面量,或改在程式開頭指派")
        vals[path[len(name):].replace(" ", "")] = v
    radix = "Float" if dt == "REAL" else "Decimal"
    zero = "0.0" if dt == "REAL" else "0"
    idx = [[]]
    for lo, hi in dims:
        idx = [p + [i] for p in idx for i in range(lo, hi + 1)]
    elems = "".join(f'<Element Index="[{",".join(map(str, p))}]" '
                    f'Value="{vals.get("[" + ",".join(map(str, p)) + "]", zero)}"/>' for p in idx)
    return (f'<Data Format="Decorated"><Array DataType="{dt}" Dimensions="{",".join(str(hi + 1) for _, hi in dims)}" '
            f'Radix="{radix}">{elems}</Array></Data>')


def _l5x_value(dt, src_type, init, name=""):
    """純量字面量 → L5X 數值字串;無法表示回傳 None,超出 Logix 型別範圍報錯。"""
    v = (init or "").strip()
    if not v:
        return None
    v = re.sub(r"(?i)^[A-Z]+#(?=[\d\-+TF]|16#|8#|2#)", "", v) if not re.match(r"(?i)T(IME)?#", v) else v
    try:
        if dt == "BOOL":
            val = {"TRUE": "1", "FALSE": "0", "1": "1", "0": "0"}[v.upper()]
        elif src_type.upper() == "TIME":
            if not re.fullmatch(r"(?i)T(IME)?#[\w.\-]+", v):
                return None
            val = str(parse_time(v))
        elif dt == "REAL":
            val = repr(float(v.replace("_", "")))
        elif dt in ("SINT", "INT", "DINT", "LINT"):
            m = re.fullmatch(r"(-?)\s*(?:(2|8|16)#)?([0-9A-Fa-f_]+)", v)
            if not m or (not m.group(2) and not m.group(3).replace("_", "").isdigit()):
                return None
            val = str(int(m.group(3).replace("_", ""), int(m.group(2) or 10)) * (-1 if m.group(1) else 1))
        else:
            return None
    except (KeyError, ValueError):
        return None
    mapped = "" if src_type.upper() == dt else f"(原型別 {src_type.upper()} 對映為 {dt})"
    if dt in _L5X_RANGE and not _L5X_RANGE[dt][0] <= int(val) <= _L5X_RANGE[dt][1]:
        raise STError(f"export l5x: 標籤 {name} 的初值 {v} 超出 Logix {dt} 範圍 "
                      f"{_L5X_RANGE[dt][0]}..{_L5X_RANGE[dt][1]}{mapped}")
    if dt == "REAL" and not abs(float(val)) <= _REAL_MAX:  # 也擋掉 inf / nan
        raise STError(f"export l5x: 標籤 {name} 的初值 {v} 超出 Logix REAL(單精度)範圍{mapped}")
    return val


_L5X_ATOMIC = {"BOOL", "SINT", "INT", "DINT", "LINT", "REAL"}
_AOI_RESERVED = {"enablein", "enableout"}


def _l5x_fbinfo(pous):
    """FUNCTION_BLOCK 介面 {小寫名稱: {name, inputs, outputs, inouts, order}};order = 位置引數順序(IN 與 IN_OUT 依宣告順序)。"""
    fbs = {}
    for p in pous:
        if p["kind"] != "fb":
            continue
        info = {"name": p["name"], "inputs": [], "outputs": [], "inouts": [], "order": []}
        for kind, decls in p["blocks"]:
            key = {"VAR_INPUT": "inputs", "VAR_OUTPUT": "outputs", "VAR_IN_OUT": "inouts"}.get(kind)
            if key:
                info[key] += [n for n, _, _ in decls]
                if key != "outputs":
                    info["order"] += [n for n, _, _ in decls]
        fbs[p["name"].lower()] = info
    return fbs


def _l5x_instances(blocks, fbs, where):
    """宣告中自訂 FB 型別的實例 {小寫實例名: (FB 小寫名, 是否為實例陣列)}。
    E3b:自訂 FB 實例陣列 → AOI 標籤陣列(下界須為 0,由標籤檢查報錯);標準 FB(TON/CTU/R_TRIG…)實例陣列
    在 Logix ST 沒有可自動轉換的寫法(IEC 呼叫語法不被接受),明確拒絕並說明改寫方式。"""
    from .interpreter import FB_TYPES
    std = {k.upper() for k in FB_TYPES}
    out = {}
    for _, decls in blocks:
        for n, t, _ in decls:
            arr = re.match(r"(?is)ARRAY\s*\[.*\]\s*OF\s+(\w+)\s*$", t)
            if arr and arr.group(1).upper() in std:
                fb = arr.group(1).upper()
                ins = {"TON": "TONR", "TOF": "TOFR"}.get(re.sub(r"^L|_LTIME$", "", fb))
                ex = (f";例:標籤 {n} 改為 FBD_TIMER 陣列,本體 `{n}[i].PRE := 毫秒; {n}[i].TimerEnable := 條件; "
                      f"{ins}({n}[i]);`、`.Q` 改讀 `.DN`" if ins else "")
                raise STError(f"export l5x: {where}.{n} 為 {fb} 實例陣列:Logix ST 沒有 IEC {fb} 呼叫,"
                              f"陣列無法自動轉換({_logix_hint(fb)}{ex}),或改用 plcopen / scl / st")
            if arr and arr.group(1).lower() in fbs:
                out[n.lower()] = (arr.group(1).lower(), True)
            elif t.strip().lower() in fbs:
                out[n.lower()] = (t.strip().lower(), False)
    return out


def _l5x_kept(blocks, pous, fbs):
    """F2f:自訂 FB 型別的實例是否保持 → {小寫 FB 名: {True / False}}。整個實例宣告為 RETAIN(`VAR RETAIN c : Counter`)時,
    IEC 保留它的全部內部狀態(含裡層的 FB 實例);AOI 的 Prescan 常式屬於定義、不分實例,要先知道每個型別怎麼用。"""
    inner = {p["name"].lower(): p["blocks"] for p in pous if p["kind"] == "fb"}
    out, todo = {}, [(blocks, False)]
    while todo:
        bs, outer = todo.pop()
        for kind, decls in bs:
            if kind == "VAR_IN_OUT":        # 參照別處的實例,不是自己的
                continue
            keep = outer or bool(kind.mods & {"RETAIN", "PERSISTENT"})
            for _, t, _ in decls:
                arr = re.match(r"(?is)ARRAY\s*\[.*\]\s*OF\s+(\w+)\s*$", t)
                key = (arr.group(1) if arr else t.strip()).lower()
                if key in fbs and keep not in out.setdefault(key, set()):
                    out[key].add(keep)
                    todo.append((inner[key], keep))
    return out


def _logix_hint(fb):
    from .dialect import _logix_equiv
    return _logix_equiv(fb)


def _l5x_fbcalls(body, insts, fbs, where):
    """IEC FB 呼叫 `inst(a := x, q => y);` → Logix AOI 呼叫:
    `inst.a := x;` / `Name(inst, <VAR_IN_OUT 引數…>);` / `y := inst.q;`。
    非必要的 Input 參數以成員寫入(與 IEC 未給引數時保留上次值的行為相同),InOut 為 Logix 必要參數依宣告順序傳入。"""
    if not insts:
        return body
    nocom, masked = _views(body)
    out, pos = [], 0
    # E3b:實例陣列元素呼叫 `ax[i + 1](...)`(索引可含一層巢狀方括號)→ `FB_Axis(ax[i + 1]);`
    for m in re.finditer(r"(?<![\w.#])(\w+)\s*(\[(?:[^\[\]]|\[[^\[\]]*\])*\])?\s*\(", masked):
        hit = insts.get(m.group(1).lower())
        if m.start() < pos or not hit:
            continue
        fbkey, is_arr = hit
        if is_arr != bool(m.group(2)):
            raise STError(f"export l5x: {where} 中 {m.group(1)} "
                          + ("是實例陣列,請呼叫單一元素 " + m.group(1) + "[i](...)" if is_arr else "不是實例陣列,不可加索引"))
        fb = fbs[fbkey]
        inst = m.group(1) + (re.sub(r"\s+", " ", nocom[m.start(2):m.end(2)]) if m.group(2) else "")
        depth, j = 1, m.end()
        while j < len(masked) and depth:
            depth += (masked[j] == "(") - (masked[j] == ")")
            j += 1
        if depth:
            raise STError(f"export l5x: {where} 中 {inst}( 呼叫括號不成對")
        semi = re.match(r"\s*;", masked[j:])
        before = masked[:m.start()].rstrip()
        stmt = not before or before[-1] == ";" or re.search(r"(?i)\b(THEN|ELSE|DO|REPEAT)$", before) \
            or (before[-1] == ":" and not before.endswith(":="))
        if not semi or not stmt:
            raise STError(f"export l5x: {where} 中 {inst}(...) 須為獨立敘述(以 ; 結尾)")
        end = j + semi.end()
        lower = {n.lower(): n for n in fb["inputs"] + fb["outputs"] + fb["inouts"]}
        pre, post, inout = [], [], {}
        for k, a in enumerate(_split_top(nocom[m.end():j - 1])):
            mm = re.fullmatch(r"\s*(\w+)\s*(:=|=>)(.*)", a, re.S)
            if mm:
                pname, op, val = lower.get(mm.group(1).lower()), mm.group(2), mm.group(3).strip()
                if not pname:
                    raise STError(f"export l5x: {where} 中 {inst} 沒有參數 {mm.group(1)}")
            else:
                if k >= len(fb["order"]):
                    raise STError(f"export l5x: {where} 中 {inst} 位置引數過多")
                pname, op, val = fb["order"][k], ":=", a.strip()
            if op == "=>":
                if pname not in fb["outputs"]:
                    raise STError(f"export l5x: {where} 中 {inst}.{pname} 不是輸出,不可用 =>")
                post.append(f"{val} := {inst}.{pname};")
            elif pname in fb["inouts"]:
                inout[pname] = val
            elif pname in fb["inputs"]:
                pre.append(f"{inst}.{pname} := {val};")
            else:
                raise STError(f"export l5x: {where} 中 {inst}.{pname} 是輸出,請用 => 取值")
        missing = [n for n in fb["inouts"] if n not in inout]
        if missing:
            raise STError(f"export l5x: {where} 中 {inst} 未給 VAR_IN_OUT 引數 {', '.join(missing)}(Logix AOI 必要參數)")
        call = f"{fb['name']}({', '.join([inst] + [inout[n] for n in fb['inouts']])});"
        line0 = body.rfind("\n", 0, m.start()) + 1
        ind = re.match(r"[ \t]*", body[line0:]).group()
        out.append(body[pos:m.start()] + ("\n" + ind).join(pre + [call] + post))
        pos = end
    return "".join(out) + body[pos:]


def _l5x_arraycopy(body, blocks, where, consts=None):
    """整個陣列賦值 `dst := src;`(IEC 允許同型別陣列)→ Logix ST 無此語法,改寫為 `COP(src[0], dst[0], n);`。
    兩邊須為同一 POU 內宣告的陣列、元素型別與每一維長度相同(下界皆為 0,已由標籤檢查保證)。"""
    arrs = {}
    for _, decls in blocks:
        for n, t, _ in decls:
            a = _array_type(t, f"{where}.{n}", consts)
            if a:
                arrs[n.lower()] = (n, a[0], a[1].upper())

    def repl(m):
        d, s_ = arrs.get(m.group(2).lower()), arrs.get(m.group(3).lower())
        if not d or not s_:
            return m.group()
        if d[2] != s_[2] or [hi - lo for lo, hi in d[1]] != [hi - lo for lo, hi in s_[1]]:
            raise STError(f"export l5x: {where} 中 {d[0]} := {s_[0]} 陣列型別或大小不同,無法以 COP 複製")
        size = 1
        for lo, hi in d[1]:
            size *= hi - lo + 1
        if d[2] == "BOOL":  # F2:COP 的運算元不含 BOOL(1756-RM003 COP / CPS),BOOL 陣列逐元素指派
            if len(d[1]) > 1 or size > _TEMP_MAX:
                raise STError(f"export l5x: {where} 中 {d[0]} := {s_[0]} 為 BOOL 陣列,Logix 的 COP 不支援 BOOL;"
                              "請改用 FOR 迴圈逐元素指派")
            return m.group(1) + " ".join(f"{d[0]}[{k}] := {s_[0]}[{k}];" for k in range(size))
        z = ",".join("0" for _ in d[1])
        return f"{m.group(1)}COP({s_[0]}[{z}], {d[0]}[{z}], {size});"

    return _sub_code(r"(?m)(^[ \t]*|(?<=;)[ \t]*|(?<=\bTHEN)\s+|(?<=\bELSE)\s+|(?<=\bDO)\s+)"
                     r"(\w+)\s*:=\s*(\w+)\s*;", repl, body)


_RESET_MAX = 256  # 第一次掃描逐一設回初值時,一個變數最多展開的成員數


class _TooMany(Exception):
    pass


def _leaves(name, typ, init, types, consts):
    """變數的全部純量成員 [(路徑, 型別, 初值文字|None)]:陣列依列優先、STRUCT 逐欄位(含欄位預設值)。"""
    given, out = {}, []

    def note(path, text, t):
        if text:
            given.update((q.replace(" ", "").lower(), v.strip()) for q, v in _flat_init(path, text, t, types, consts))

    def walk(path, t):
        arr = _array_type(t, path, consts)
        if arr:
            dims, elem = arr
            size = 1
            for lo, hi in dims:
                size *= hi - lo + 1
            if size > _RESET_MAX:
                raise _TooMany
            for k in range(size):
                idx, r = [], k
                for lo, hi in reversed(dims):
                    idx.append(lo + r % (hi - lo + 1))
                    r //= hi - lo + 1
                walk(f"{path}[{', '.join(map(str, reversed(idx)))}]", elem)
        elif t.strip().lower() in types:
            for n, ft, fi in types[t.strip().lower()]:
                note(f"{path}.{n}", fi, ft)
                walk(f"{path}.{n}", ft)
        else:
            out.append((path, t.strip()))
            if len(out) > _RESET_MAX:
                raise _TooMany
    walk(name, typ)
    note(name, init, typ)
    return [(q, t, given.get(q.replace(" ", "").lower())) for q, t in out]


def _l5x_reset(blocks, where, types, fbs, consts):
    """F2:IEC 上電(暖啟動)時只有 RETAIN 變數保留,其餘回到初值;Logix 的標籤一律保留斷電前的值(ST 的 `:=` 是保持式指派,
    1756-RM003 Structured Text 一節),自保持的輸出會在復電後自己重新啟動。因此匯出時補上「把非保持變數設回初值」的敘述。
    回傳 (敘述清單, 沒有處理的說明清單)。輸入(VAR_INPUT、%I 位址)由現場更新,不處理;AOI 實例由各自的 Prescan 常式處理。"""
    from .interpreter import FB_TYPES
    std = {k.upper() for k in FB_TYPES}
    out, left = [], []
    for kind, decls in blocks:
        if kind not in ("VAR", "VAR_OUTPUT") or kind.mods & {"RETAIN", "PERSISTENT", "CONSTANT"}:
            continue
        for n, t, init in decls:
            arr = _array_type(t, f"{where}.{n}", consts)
            elem = (arr[1] if arr else t).strip()
            if kind.addrs.get(n, "").upper().startswith("%I") or elem.lower() in fbs:
                continue
            if elem.upper() in std:
                if "CT" in elem.upper():  # TONR / TOFR 第一次執行時自行清除 .ACC;CTUD 不會
                    left.append(f"{n} ({elem.upper()}: Logix counters keep .ACC, set .Reset on the first scan)")
                continue
            try:
                rows = _leaves(n, t, init, types, consts)
            except _TooMany:
                left.append(f"{n} (more than {_RESET_MAX} elements)")
                continue
            for path, typ, v in rows:
                if re.match(r"(?i)STRING\b", typ):
                    if v and v.strip() not in ("''", '""'):
                        left.append(f"{path} (STRING with an initial value)")
                    else:
                        out.append(f"{path}.LEN := 0;")
                    continue
                dt = _L5X_TYPE.get(typ.upper(), typ.upper())
                if dt not in _L5X_ATOMIC:
                    left.append(f"{path} ({typ})")
                    continue
                out.append(f"{path} := {(_l5x_value(dt, typ, v, path) or v) if v else '0.0' if dt == 'REAL' else '0'};")
    return out, left


def _body_lines(body):
    """本體分行:只以換行切(str.splitlines 也切 U+2028、U+0085 等,`//` 註解裡有這些字元時後半會變成程式碼)。"""
    return body.rstrip("\n").split("\n") if body.strip() else []


_L5X_KEEP = ("Logix tags keep their values through a power cycle: non-RETAIN variables go back to their initial values, "
             "so nothing restarts by itself")


def _l5x_aoi(p, fbs, now, types, kept=frozenset()):
    """FUNCTION_BLOCK → <AddOnInstructionDefinition>:VAR_INPUT/OUTPUT → Input/Output 參數(Logix 限基本型別純量),
    VAR_IN_OUT → InOut 必要參數(可為陣列/UDT/TIMER),VAR/VAR_TEMP/VAR CONSTANT → LocalTags。
    F2:非 RETAIN 的輸出與區域變數由 Prescan 常式(上電、PROGRAM → RUN 時執行一次)設回初值。
    F2f:實例全部宣告為 RETAIN(kept == {True})→ 不設回初值;有的保持、有的不保持 → 同一個 AOI 做不到,報錯說明改法。"""
    name, where = p["name"], f"FUNCTION_BLOCK {p['name']}"
    consts = _consts(p["blocks"], name)
    sysp = ('<Parameter Name="EnableIn" TagType="Base" DataType="BOOL" Usage="Input" Radix="Decimal" Required="false" '
            'Visible="false" ExternalAccess="Read Only"><Description><![CDATA[Enable Input - System Defined Parameter]]>'
            '</Description></Parameter>'
            '<Parameter Name="EnableOut" TagType="Base" DataType="BOOL" Usage="Output" Radix="Decimal" Required="false" '
            'Visible="false" ExternalAccess="Read Only"><Description><![CDATA[Enable Output - System Defined Parameter]]>'
            '</Description></Parameter>')
    params, locs = [sysp], []
    for kind, decls in p["blocks"]:
        if kind.addrs:
            raise STError(f"export l5x: {where} 內不可宣告直接位址(AT),請移到 PROGRAM")
        usage = {"VAR_INPUT": "Input", "VAR_OUTPUT": "Output", "VAR_IN_OUT": "InOut"}.get(kind)
        const = "CONSTANT" in kind.mods
        for n, t, init in decls:
            if n.lower() in _AOI_RESERVED:
                raise STError(f"export l5x: {where} 的變數 {n} 與 AOI 系統參數同名,請改名")
            src_type, dimattr = t, ""
            arr = _array_type(t, f"{name}.{n}", consts)
            if arr:
                rs, t = arr
                if len(rs) > 3 or any(lo != 0 for lo, _ in rs):
                    raise STError(f"export l5x: {name}.{n} 陣列須 ≤3 維且下界為 0(Logix 陣列從 0 起算)")
                rs = _l5x_dims(rs, t)
                dimattr = ' Dimensions="' + " ".join(str(hi + 1) for _, hi in rs) + '"'
            t = _strn(t, "l5x")
            dt = _L5X_TYPE.get(t.upper(), t.upper() if t.upper() in _BASE else t)
            atomic = dt in _L5X_ATOMIC and not arr
            if usage in ("Input", "Output") and not atomic:
                raise STError(f"export l5x: {name}.{n}({src_type})— AOI 的 Input/Output 參數只能是基本型別純量"
                              "(BOOL/SINT/INT/DINT/REAL…),陣列、STRING、STRUCT、計時器請改用 VAR_IN_OUT")
            radix = f' Radix="{"Float" if dt == "REAL" else "Decimal"}"' if atomic else ""
            data = None
            if usage != "InOut" and kind != "VAR_TEMP" and arr:  # D3:AOI 區域陣列初值原本靜默丟掉
                data = _l5x_array_data(dt, t, rs, init, f"{name}.{n}", consts)
            elif usage != "InOut" and kind != "VAR_TEMP":
                data = _l5x_data(dt, src_type, init, f"{name}.{n}")
                if const and data is None:
                    raise STError(f"export l5x: {name} 的常數 {n} 的值 {init!r} 無法寫入(僅支援純量字面量)")
            default = data.replace("<Data ", "<DefaultData ").replace("</Data>", "</DefaultData>") if data else ""
            desc = "<Description><![CDATA[VAR CONSTANT: do not write]]></Description>" if const else ""
            if usage:
                req = "true" if usage == "InOut" else "false"
                acc = {"Input": ' ExternalAccess="Read/Write"', "Output": ' ExternalAccess="Read Only"', "InOut": ""}[usage]
                head = (f'<Parameter Name={quoteattr(n)} TagType="Base" DataType={quoteattr(dt)}{dimattr} '
                        f'Usage="{usage}"{radix} Required="{req}" Visible="true"{acc}')
                params.append(head + (f">{desc}{default}</Parameter>" if desc or default else "/>"))
            else:
                head = f'<LocalTag Name={quoteattr(n)} DataType={quoteattr(dt)}{dimattr}{radix} ExternalAccess="None"'
                locs.append(head + (f">{desc}{default}</LocalTag>" if desc or default else "/>"))
    pre = _temp_init(p["blocks"], name, "AOI 區域標籤會保留上一次掃描的值", consts)
    body = _l5x_fbcalls(p["body"], _l5x_instances(p["blocks"], fbs, name), fbs, where)
    body = _l5x_arraycopy(body, p["blocks"], name, consts)
    reset, left = _l5x_reset(p["blocks"], name, types, fbs, consts)
    if (reset or left) and True in kept:
        if False in kept:
            raise STError(f"export l5x: {where} 的實例有的宣告為 RETAIN、有的沒有:Logix 的 AOI 上電時由 Prescan 常式設回初值,"
                          "同一個 AOI 不能只保留其中幾個實例。請把要保持的變數在 FB 內宣告為 VAR RETAIN / VAR_OUTPUT RETAIN"
                          "(實例不加 RETAIN),或把兩種用途拆成兩個 FB")
        reset, left = [], []
    scan = [("// " + _L5X_KEEP)] + reset + [f"// not reset here: {x}" for x in left] if reset or left else []

    def routine(rname, rows):
        return (f'<Routine Name="{rname}" Type="ST"><STContent>'
                + "".join(f'<Line Number="{i}"><![CDATA[{_cdata(ln)}]]></Line>' for i, ln in enumerate(rows))
                + "</STContent></Routine>")
    return (f'<AddOnInstructionDefinition Name={quoteattr(name)} Revision="1.0" ExecutePrescan="{"true" if scan else "false"}" '
            f'ExecutePostscan="false" ExecuteEnableInFalse="false" CreatedDate={quoteattr(now)} '
            f'CreatedBy="PLC_ST_Auto" EditedDate={quoteattr(now)} EditedBy="PLC_ST_Auto" '
            f'SoftwareRevision="v32.00"><Description><![CDATA[Converted from IEC FUNCTION_BLOCK {name}]]></Description>'
            f'<Parameters>{"".join(params)}</Parameters>'
            + (f'<LocalTags>{"".join(locs)}</LocalTags>' if locs else "")
            + "<Routines>" + routine("Logic", pre + _body_lines(body)) + (routine("Prescan", scan) if scan else "")
            + "</Routines></AddOnInstructionDefinition>")


def to_l5x(src, project="PLC_ST_Auto"):
    """Rockwell Studio 5000:Program(Tags + ST Routine)L5X 匯入檔。
    型別對映:TON/TOF→TIMER、CTU/CTD→COUNTER、TIME→DINT 等;函式塊呼叫語法需在 Logix 端人工調整(見 dialect 警告)。
    列舉(E2b):Logix 沒有列舉型別 → 基底整數型別 + 數值字面量,對照表寫在 MainRoutine 開頭的 // 註解。"""
    src, notes = _enum_prep(src, "l5x")
    name, blocks, _, body = split_program(src)
    dts = _l5x_datatypes(src)
    now = datetime.now(timezone.utc).strftime("%a %b %d %H:%M:%S %Y")
    pous = split_pous(src) if _FUNCPOU.search(_views(src)[1]) else []
    fbs = _l5x_fbinfo(pous)
    types = {n.lower(): f for n, f in _struct_defs(src)}
    kept = _l5x_kept(blocks, pous, fbs)
    aois = [_l5x_aoi(p, fbs, now, types, kept.get(p["name"].lower(), set())) for p in pous if p["kind"] == "fb"]
    body = _l5x_fbcalls(body, _l5x_instances(blocks, fbs, name), fbs, f"PROGRAM {name}")
    body = _l5x_arraycopy(body, blocks, name, _consts(blocks, name))
    o = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
         f'<RSLogix5000Content SchemaRevision="1.0" SoftwareRevision="32.00" TargetName={quoteattr(name)} '
         f'TargetType="Program" ContainsContext="false" ExportDate={quoteattr(now)}>',
         f'<Controller Use="Context" Name={quoteattr(project)}>',
         *(["<DataTypes>" + "".join(dts) + "</DataTypes>"] if dts else []),
         *(["<AddOnInstructionDefinitions>" + "".join(aois) + "</AddOnInstructionDefinitions>"] if aois else []),
         "<Programs>",
         f'<Program Use="Target" Name={quoteattr(name)} MainRoutineName="MainRoutine"><Tags>']
    consts = _consts(blocks, name)
    pre = ["// " + x for x in notes] + _temp_init(blocks, name, "Logix 區域標籤會保留上一次掃描的值", consts)
    rows = _body_lines(body)
    reset, left = _l5x_reset(blocks, name, types, fbs, consts)
    if reset or left:                                   # 放在本體開頭的註解(現場假設等)之後
        k = next((i for i, x in enumerate(_views(body)[0].split("\n")) if x.strip()), len(rows))
        rows[k:k] = ["// " + _L5X_KEEP, "IF S:FS THEN", *("  " + x for x in reset), *(f"  // not reset here: {x}" for x in left), "END_IF;"]
    for kind, decls in blocks:
        usage = {"VAR_INPUT": "Input", "VAR_OUTPUT": "Output", "VAR_IN_OUT": "InOut"}.get(kind, "Local")
        const = "CONSTANT" in kind.mods
        for n, t, init in decls:
            dimattr = ""
            src_type = t
            arr = _array_type(t, n, consts)
            if arr:
                rs, t = arr
                elem = t
                if len(rs) > 3 or any(lo != 0 for lo, _ in rs):
                    raise STError(f"export l5x: 標籤 {n} 陣列須 ≤3 維且下界為 0(Logix 陣列從 0 起算)")
                rs = _l5x_dims(rs, t)
                # Tag 的 Dimensions 以空白分隔(例 "2 3");尚未以 Studio 5000 實機匯入確認,見 docs/test_report_M29.md
                dimattr = ' Dimensions="' + " ".join(str(hi + 1) for _, hi in rs) + '"'
            t = _strn(t, "l5x")
            dt = _L5X_TYPE.get(t.upper(), t.upper() if t.upper() in _BASE else t)
            # 純量字面量初值寫入 <Data>(VAR_TEMP 的初值改由本體開頭指派);尚未以 Studio 5000 實機匯入確認
            if kind == "VAR_TEMP":
                data = None
            elif arr:
                data = _l5x_array_data(dt, elem, rs, init, n, consts)
            else:
                data = _l5x_data(dt, src_type, init, n)
            if const and data is None:
                raise STError(f"export l5x: 常數 {n} 的值 {init!r} 無法寫入標籤(僅支援純量字面量),"
                              "匯出後常數會變成 0,請改為字面量或改用 plcopen / st")
            desc = (f"<Description><![CDATA[IEC address {kind.addrs[n]}: alias this tag to the module point]]></Description>"
                    if n in kind.addrs else "")
            head = (f'<Tag Name={quoteattr(n)} TagType="Base" DataType={quoteattr(dt)}{dimattr} '
                    f'Usage={quoteattr(usage)} Constant="{"true" if const else "false"}" ExternalAccess="Read/Write"')
            o.append(head + (f">{desc}{data or ''}</Tag>" if desc or data else "/>"))
    o += ["</Tags><Routines>", '<Routine Name="MainRoutine" Type="ST"><STContent>']
    for i, line in enumerate(pre + rows):
        o.append(f'<Line Number="{i}"><![CDATA[{_cdata(line)}]]></Line>')
    o += ["</STContent></Routine></Routines></Program></Programs></Controller></RSLogix5000Content>", ""]
    return "\n".join(o)


_MELSEC_TYPE = {"BOOL": "Bit", "SINT": "Word [Signed]", "INT": "Word [Signed]", "DINT": "Double Word [Signed]",
                "USINT": "Word [Unsigned]/Bit String [16-bit]",
                "UINT": "Word [Unsigned]/Bit String [16-bit]", "UDINT": "Double Word [Unsigned]/Bit String [32-bit]",
                "BYTE": "Word [Unsigned]/Bit String [16-bit]", "WORD": "Word [Unsigned]/Bit String [16-bit]",
                "DWORD": "Double Word [Unsigned]/Bit String [32-bit]", "REAL": "FLOAT (Single Precision)",
                "LREAL": "FLOAT (Double Precision)", "TIME": "Time", "STRING": "String"}
_MELSEC_CLASS = {"VAR_INPUT": "VAR_GLOBAL", "VAR_OUTPUT": "VAR_GLOBAL", "VAR_IN_OUT": "VAR_GLOBAL", "VAR": "VAR"}


def _struct_defs(src):
    """TYPE ... STRUCT → [(型別名稱, [(欄位名稱, 型別, 初值|None)])](依原始順序)。"""
    nocom, masked = _views(src)
    out = []
    for tname, a, b in _structs(src):  # 列舉已在 to_gxworks / to_sysmac 開頭由 lower_enums 移除
        fields = []
        for names, typ, init in _decls(nocom, masked, a, b, what=" STRUCT 欄位"):
            fields += [(n, typ, init) for n in names]
        out.append((tname, fields))
    return out


def _flat_init(prefix, init, typ, types, consts):
    """STRUCT / ARRAY OF STRUCT 的初值文字展開為 [(成員路徑, 值)](例 `m.speed`、`ms[1].run`、`r.steps[0]`)。
    陣列依列優先配置元素(與虛擬 PLC 相同),`n(v)` 重複初值展開;未列出的元素/成員沿用型別預設值。"""
    init = init.strip()
    arr = _array_type(typ, prefix, consts)
    if arr:
        dims, elem = arr
        items = _array_items(init)
        size = 1
        for lo, hi in dims:
            size *= hi - lo + 1
        if len(items) > size:
            raise STError(f"export: {prefix} 初始值 {len(items)} 個,超過陣列大小 {size}")
        out = []
        for k, item in enumerate(items):
            idx, r = [], k
            for lo, hi in reversed(dims):
                idx.append(lo + r % (hi - lo + 1))
                r //= hi - lo + 1
            out += _flat_init(f"{prefix}[{', '.join(map(str, reversed(idx)))}]", item, elem, types, consts)
        return out
    fields = types.get(typ.strip().lower())
    if fields is None:
        return [(prefix, init)]
    if not (init.startswith("(") and init.endswith(")")):
        raise STError(f"export: {prefix} 的 STRUCT 初始值 {init!r} 須為 (成員 := 值, ...) 形式")
    ftype = {n.lower(): t for n, t, _ in fields}
    out = []
    for item in _split_top(init[1:-1]):
        k, sep, val = item.partition(":=")
        k = k.strip()
        if not sep or k.lower() not in ftype:
            raise STError(f"export: 無法解析 {prefix} 的 STRUCT 初始值 {item!r}")
        out += _flat_init(f"{prefix}.{k}", val, ftype[k.lower()], types, consts)
    return out


def _is_struct(t, types, where, consts):
    arr = _array_type(t, where, consts)
    return (arr[1] if arr else t).strip().lower() in types


def to_gxworks(src, project="PLC_ST_Auto"):
    """Mitsubishi GX Works3:標籤表(Tab 分隔,可貼入 Label Setting)+ ST 本體(貼入 ST 程式編輯器)。
    型別對映:INT→Word [Signed]、DINT→Double Word [Signed]、REAL→FLOAT (Single Precision) 等;
    FB(TON/CTU…)在 GX Works3 為 Timer/Counter 函式塊,需於標籤表手動確認實例型別。
    列舉(E2b):GX Works3 沒有列舉型別 → 基底整數型別 + 數值字面量,檔頭列出對照表。"""
    src, notes = _enum_prep(src, "gxworks")
    name, blocks, _, body = split_program(src)
    consts = _consts(blocks, name)
    defs = _struct_defs(src)
    types = {n.lower(): f for n, f in defs}
    o = [f"(* GX Works3 export: {project} / {name} *)", *(f"(* {x} *)" for x in notes)]
    if defs:  # 結構體定義:於「資料型別 → 結構體」新增後,將欄位列貼入成員表(尚未以實機確認欄位順序)
        o += ["(* === Structured Data Types(Tab 分隔:Structure / Label Name / Data Type / Initial Value)=== *)",
              "Structure\tLabel Name\tData Type\tInitial Value"]
        for sn, fields in defs:
            for fn, ft, fi in fields:
                o.append(f"{sn}\t{fn}\t{_MELSEC_TYPE.get(ft.upper(), _strn(_expand(ft, f'{sn}.{fn}', consts), 'gxworks'))}\t{fi or ''}")
    o += ["(* === Label Setting(Tab 分隔:Class / Label Name / Data Type / Initial Value)=== *)",
          "Class\tLabel Name\tData Type\tInitial Value"]
    struct_init = []
    located = any(kind.addrs for kind, _ in blocks)
    if located:  # MELSEC 裝置編號(X/Y 為 16 或 8 進位)無法由 IEC 位址可靠換算,列出原位址由使用者指定裝置
        o[-1] += "\tIEC Address (assign a device: X / Y / M / D)"
    for kind, decls in blocks:
        cls = _MELSEC_CLASS.get(kind, "VAR")
        if "CONSTANT" in kind.mods:
            cls += "_CONSTANT"
        elif kind.mods & {"RETAIN", "PERSISTENT"}:
            cls += "_RETAIN"
        for n, t, init in decls:
            dt = _MELSEC_TYPE.get(t.upper(), _strn(_expand(t, n, consts), "gxworks"))
            if kind == "VAR_TEMP":
                init = None
            elif init and _is_struct(t, types, n, consts):  # 結構體標籤的初始值需逐一成員設定
                struct_init += _flat_init(n, init, t, types, consts)
                init = None
            o.append(f"{cls}\t{n}\t{dt}\t{init or ''}"
                     + (f"\t{kind.addrs.get(n, '')}" if located else ""))
    if struct_init:
        o += ["(* === Structured Label Initial Values(於標籤的初始值設定逐一成員指定:Label / Initial Value)=== *)",
              *(f"{k}\t{v}" for k, v in struct_init)]
    o += ["(* === ST Program Body === *)", *_temp_init(blocks, name, "GX Works3 的 VAR 會保留上一次掃描的值", consts), body, ""]
    return "\n".join(o)


_OMRON_TYPE = {"SINT": "SINT", "USINT": "USINT", "BYTE": "BYTE", "WORD": "WORD", "DWORD": "DWORD",
               "LINT": "LINT", "ULINT": "ULINT", "TIME": "TIME", "STRING": "STRING",
               "TOD": "TIME_OF_DAY", "DT": "DATE_AND_TIME", "DATE": "DATE", "WSTRING": "WSTRING"}
_OMRON_CLASS = {"VAR": "Internal", "VAR_INPUT": "Input", "VAR_OUTPUT": "Output", "VAR_IN_OUT": "In Out"}


def to_sysmac(src, project="PLC_ST_Auto"):
    """Omron Sysmac Studio:變數表(Tab 分隔,可貼入 Global/Local Variables)+ ST 本體。
    Sysmac 為 IEC 61131-3 型別;TON/TOF/CTU 等 FB 於變數表型別保持原名,需確認實例。
    列舉(E2b):Data Types / Enumerations 表(成員與數值),程式中以成員名稱直接引用(`E_Step#WORK` → `WORK`),
    未給初值的列舉變數補上預設成員(IEC:第一個成員)。"""
    enums = enum_defs(src) if any(k == "enum" for _, k, _ in _typedefs(src)) else []
    src, _ = _enum_prep(src, "sysmac")
    name, blocks, _, body = split_program(src)
    consts = _consts(blocks, name)
    defs = _struct_defs(src)
    o = [f"(* Sysmac Studio export: {project} / {name} *)"]
    if enums:  # Data Types → Enumerations:新增列舉後貼入成員(尚未以實機確認欄位順序,見實機驗證清單)
        o += ["(* === Data Types / Enumerations(Tab 分隔:Enumeration / Enumerator / Value)=== *)",
              "Enumeration\tEnumerator\tValue"]
        o += [f"{ed['name']}\t{vn}\t{v}" for ed in enums for vn, v in ed["values"]]
    if defs:  # Data Types → Structures:新增結構體後貼入成員(尚未以實機確認欄位順序)
        o += ["(* === Data Types / Structures(Tab 分隔:Structure / Member / Base Type / Initial Value)=== *)",
              "Structure\tMember\tBase Type\tInitial Value"]
        for sn, fields in defs:
            for fn, ft, fi in fields:
                ft = _strn(_expand(ft, f"{sn}.{fn}", consts), "sysmac")
                o.append(f"{sn}\t{fn}\t{_OMRON_TYPE.get(ft.upper(), ft.upper() if ft.upper() in _BASE else ft)}\t{fi or ''}")
    o += ["(* === Variable Table(Tab 分隔:Name / Data Type / Initial Value / Class)=== *)",
          "Name\tData Type\tInitial Value\tClass"]
    extra = any(kind.addrs or kind.mods for kind, _ in blocks)
    if extra:  # Sysmac 的 I/O 由 I/O Map 指定,IEC 位址僅供對照
        o[-1] += "\tRetain\tConstant\tIEC Address (assign in I/O Map)"
    for kind, decls in blocks:
        for n, t, init in decls:
            t = _strn(_expand(t, n, consts), "sysmac")
            o.append(f"{n}\t{_OMRON_TYPE.get(t.upper(), t.upper() if t.upper() in _BASE else t)}"
                     f"\t{'' if kind == 'VAR_TEMP' else init or ''}\t{_OMRON_CLASS.get(kind, 'Internal')}"
                     + (f"\t{'TRUE' if kind.mods & {'RETAIN', 'PERSISTENT'} else 'FALSE'}"
                        f"\t{'TRUE' if 'CONSTANT' in kind.mods else 'FALSE'}\t{kind.addrs.get(n, '')}" if extra else ""))
    o += ["(* === ST Program Body === *)", *_temp_init(blocks, name, "Sysmac 的內部變數會保留上一次掃描的值", consts), body, ""]
    return "\n".join(o)


FORMATS = {"plcopen": ("xml", to_plcopen), "scl": ("scl", to_scl), "l5x": ("L5X", to_l5x),
           "gxworks": ("txt", to_gxworks),
           "sysmac": ("txt", to_sysmac), "st": ("st", lambda s: s)}


_FUNCPOU = re.compile(r"^\s*FUNCTION(?:_BLOCK)?\s+\w+", re.M | re.I)
_FUNCONLY = re.compile(r"^\s*FUNCTION\s+\w+", re.M | re.I)


_GLOBALS = re.compile(r"\bVAR_(?:GLOBAL|EXTERNAL)\b", re.I)
_GLOBAL_REASON = {
    "scl": "TIA Portal 以全域 DB / PLC 變數表共用資料",
    "l5x": "Logix 以 controller-scope 標籤共用資料",
    "gxworks": "GX Works3 以全域標籤表共用資料",
    "sysmac": "Sysmac Studio 以全域變數表共用資料",
}


# 各格式沒有對應的日期時間 / 字元型別(TC6 v2.01 無 LTIME,以 derived 輸出,匯入端需支援 LTIME)
_NO_TYPES = {
    "l5x": ("TOD", "TIME_OF_DAY", "DATE", "DT", "DATE_AND_TIME", "LTIME", "WSTRING", "CHAR", "LWORD", "ULINT"),
    "gxworks": ("TOD", "TIME_OF_DAY", "DATE", "DT", "DATE_AND_TIME", "LTIME", "CHAR", "LINT", "ULINT", "LWORD"),
    "sysmac": ("LTIME", "CHAR"),
}


# E10(U7):匯出時會遺失的註解 —— plcopen / l5x / gxworks / sysmac 只保留 POU 本體原文(檔頭與宣告區的註解遺失);
# scl 保留宣告區與本體原文,只有檔頭(POU 之外)的註解遺失;st 保留整份原文,不需要
_CARRY = ("plcopen", "l5x", "gxworks", "sysmac", "scl")


def _carry_assumptions(src, fmt="plcopen"):
    """把匯出時會遺失位置上的現場假設註解(檔頭、POU 之間;scl 以外的格式另含宣告區)整理成一段註解,
    放在 PROGRAM 本體開頭,讓工程軟體裡也看得到;會保留下來的假設註解原樣不動、不重複。
    沒有這類假設時原文不變(既有程式的匯出輸出不變)。"""
    from .assumptions import comment_block, extract
    items = extract(src)
    if not items:
        return src
    nocom, masked = _views(src)
    kept, prog = [], None
    for m in _POU.finditer(masked):
        i0, i1 = m.span(3)
        if m.group(1).upper() == "FUNCTION":
            r = re.match(r"\s*:\s*\w+", masked[i0:i1])
            i0 += r.end() if r else 0
        last = _blocks(nocom, masked, i0, i1)[1]
        kept.append((m.start() if fmt == "scl" else last, i1))
        if m.group(1).upper() == "PROGRAM":
            prog = last
    out = [x["text"] for x in items if not any(a <= x["pos"] < b for a, b in kept)]
    if not out or prog is None:
        return src
    return src[:prog] + "\n" + comment_block(out) + "\n" + src[prog:]


# 匯出卡片:格式 → (顯示名稱, 廠牌/軟體, 方言警告所用 profile)
EXPORT_CARDS = (
    ("plcopen", "PLCopen XML", "CODESYS / TwinCAT / 通用 TC6", "codesys"),
    ("scl", "Siemens SCL", "TIA Portal(S7-1200/1500)", "siemens-s7-1500"),
    ("l5x", "Rockwell L5X", "Studio 5000 Logix Designer", "rockwell"),
    ("gxworks", "Mitsubishi GX Works3", "MELSEC iQ-R / iQ-F", "mitsubishi"),
    ("sysmac", "Omron Sysmac Studio", "NJ / NX 系列", "omron"),
    ("st", "純 ST", "任何 IEC 61131-3 編輯器", None),
)


def _norm_calls(src, fmt):
    """F2:虛擬 PLC 接受 IEC 的位置引數與不照順序的具名引數,目標軟體比較嚴格 → 匯出前統一寫法(沒有這類呼叫時原文不變):
    - FB 呼叫的位置引數補上參數名稱(`t(TRUE, T#2s)` → `t(IN := TRUE, PT := T#2s)`)
    - GX Works3 / Logix 的標準函式只有位置引數 → 具名引數依 IEC 順序改成位置引數(只去掉名稱會讓上下限對調)"""
    from .interpreter import FB_TYPES, FUNCS, _order_args
    nocom, masked = _views(src)
    user = {p["name"].lower(): [n for k, d in p["blocks"] if k in ("VAR_INPUT", "VAR_IN_OUT") for n, _, _ in d]
            for p in split_pous(src) if p["kind"] == "fb"}
    glob = global_blocks(src)

    def rewrite(text, inst):
        nc, mk = _views(text)
        out, pos = [], 0
        for m in re.finditer(r"(?<![\w.#])(\w+)\s*(\[(?:[^\[\]]|\[[^\[\]]*\])*\])?\s*\(", mk):
            params = inst.get(m.group(1).lower())
            std = params is None and not m.group(2) and fmt in ("gxworks", "l5x") and m.group(1).upper() in FUNCS
            if m.start() < pos or not (params or std):
                continue
            depth, j = 1, m.end()
            while j < len(mk) and depth:
                depth += (mk[j] == "(") - (mk[j] == ")")
                j += 1
            args = []
            for a in _split_top(nc[m.end():j - 1]):
                mm = re.fullmatch(r"\s*(\w+)\s*(:=|=>)(.*)", a, re.S)
                args.append((mm.group(1), mm.group(2), mm.group(3).strip()) if mm else (None, ":=", a.strip()))
            named = [a[0] for a in args]
            if (params and all(named)) or (std and not any(named)):
                continue                                    # 不必改:裡層的呼叫由後面的比對處理
            if std:
                args = [(None, op, v) for _, op, v in _order_args(m.group(1).upper(), args)]
            else:
                order = iter(params)
                args = [(n or next(order, None), op, v) for n, op, v in args]
            txt = ", ".join((f"{n} {op} " if n else "") + rewrite(v, inst) for n, op, v in args)
            out.append(text[pos:m.end()] + txt + ")")
            pos = j
        return "".join(out) + text[pos:]
    out, pos = [], 0
    for m in _POU.finditer(masked):
        i0, i1 = m.span(3)
        blocks, last = _blocks(nocom, masked, i0, i1)
        inst = {}
        for _, decls in glob + blocks:
            for n, t, _ in decls:
                arr = re.match(r"(?is)ARRAY\s*\[.*\]\s*OF\s+(\w+)\s*$", t)
                elem = arr.group(1) if arr else t.strip()
                ins = list(FB_TYPES[elem.upper()].inputs_t) if elem.upper() in FB_TYPES else user.get(elem.lower())
                if ins is not None:
                    inst[n.lower()] = ins
                else:
                    inst.pop(n.lower(), None)
        out += [src[pos:last], rewrite(src[last:i1], inst)]
        pos = i1
    return "".join(out) + src[pos:]


def export(src, fmt):
    from .parser import parse
    from .workspace import normalize
    parse(src)  # 語法錯誤直接丟 STError(同匯出卡片),不輸出看起來正常的壞檔
    if fmt in ("plcopen", "l5x"):
        src = xml_safe(src)
    src = normalize(src)  # E8a:PROGRAM 在前、被呼叫的 FB / TYPE 在後時依相依順序重排(TIA 等要求先定義);順序正確時原文不變
    masked = _views(src)[1]
    if fmt in _NO_TYPES:
        m = re.search(r":\s*(?:ARRAY\s*\[[^\]]*\]\s*OF\s*)?(" + "|".join(_NO_TYPES[fmt]) + r")\b", masked, re.I)
        if m and m.group(1).upper() in ("LINT", "ULINT", "LWORD"):
            raise STError(f"export {fmt}: 型別 {m.group(1).upper()} 在此平台沒有對應("
                          + ("GX Works3 沒有 64 位元整數 / 位元字串" if fmt == "gxworks" else "Logix 的 64 位元型別只有 LINT(有號)")
                          + "),直接改成較短的型別會截斷數值;請改用 DINT / LREAL 或拆成兩個變數,或改用 plcopen / scl / st")
        if m:
            raise STError(f"export {fmt}: 型別 {m.group(1).upper()} 在此平台沒有對應"
                          "(Logix / GX Works3 沒有 TOD/DATE/DT/LTIME;Sysmac 的 TIME 已是 64 位元 ns,沒有 LTIME),"
                          "請改用 TIME 或 DINT 毫秒,或改用 plcopen / scl / st")
    if fmt in _GLOBAL_REASON and _GLOBALS.search(masked):
        raise STError(f"export {fmt}: 含 VAR_GLOBAL / VAR_EXTERNAL,此格式尚未支援({_GLOBAL_REASON[fmt]};"
                      "請改用 plcopen(CODESYS / TwinCAT 匯入為 GVL)或 st)")
    if fmt in ("gxworks", "sysmac") and _FUNCPOU.search(masked):
        raise STError(f"export {fmt}: 含自訂 FUNCTION/FUNCTION_BLOCK,此格式尚未支援"
                      "(TYPE STRUCT 已支援;FUNCTION/FUNCTION_BLOCK 請改用 plcopen / scl / st)")
    if fmt in ("gxworks", "sysmac"):  # E3b:標準 FB 實例陣列(ARRAY OF TON…)在這兩個平台的寫法未經實機確認 → 不輸出
        from .interpreter import FB_TYPES
        m = re.search(r"(\w+)\s*:\s*ARRAY\s*\[[^\]]*\]\s*OF\s+(" + "|".join(sorted(FB_TYPES, key=len, reverse=True))
                      + r")\b", masked, re.I)
        if m:
            tool = {"gxworks": "GX Works3", "sysmac": "Sysmac Studio"}[fmt]
            raise STError(f"export {fmt}: {m.group(1)} 為 {m.group(2).upper()} 實例陣列(FB 實例陣列),"
                          f"{tool} 的對應寫法未經實機確認,本工具不輸出;請改為獨立實例(例 {m.group(1)}_0、{m.group(1)}_1…),"
                          "或改用 plcopen / scl / st")
    if fmt == "l5x" and _FUNCONLY.search(masked):
        raise STError("export l5x: 含自訂 FUNCTION;Logix 無可在運算式中呼叫的使用者函式,尚未支援"
                      "(可改寫為 FUNCTION_BLOCK 以 Add-On Instruction 匯出,或改用 plcopen / scl / st)")
    if fmt != "st":
        src = _norm_calls(src, fmt)
    if fmt in _CARRY:
        src = _carry_assumptions(src, fmt)
    try:
        return FORMATS[fmt][1](src)
    except KeyError:
        raise STError(f"unknown export format {fmt!r}; available: {', '.join(FORMATS)}") from None
