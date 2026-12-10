"""E2b:列舉型別的匯出改寫(原文層級,其餘文字與註解原樣保留)。

各平台對使用者列舉型別的支援不同:
- PLCopen XML(CODESYS / TwinCAT):原生 `<enum>`,程式本體不改(見 export._datatypes)。
- Siemens TIA(SCL)、Rockwell Logix(L5X)、Mitsubishi GX Works3:**沒有使用者列舉型別**
  → mode="num":型別定義移除、宣告型別改為基底整數型別、引用改成數值並以註解保留名稱
  (`seq := 20 (*E_Step#WORK*);`)、未給初值的列舉變數補上預設成員的數值(IEC:第一個成員,不一定是 0)。
  CASE 標籤也是數值字面量,不依賴「常數可否當 CASE 標籤」這類各家不一的規則。
- Omron Sysmac Studio:有列舉資料型別,程式中以成員名稱直接引用
  → mode="name":定義移除(另列在資料型別表)、宣告型別不變、引用改成裸名稱、未給初值補預設成員名稱。

引用的判斷與 parser.resolve_enums() 相同:`E#X`、`E.X`(E 不是變數時)、裸名稱 `X`(該 POU 沒有同名變數、
只有一個列舉有此成員時);`s.X`(成員存取)、`f(X := …)`(具名參數)、`X(…)`(呼叫)不是列舉引用。"""
from .lexer import STError, scan
from .parser import enum_index, parse

_POU_KW = {"PROGRAM": "END_PROGRAM", "FUNCTION": "END_FUNCTION", "FUNCTION_BLOCK": "END_FUNCTION_BLOCK"}
_QUALS = {"CONSTANT", "RETAIN", "NON_RETAIN", "PERSISTENT"}
_NO_INIT = {"VAR_IN_OUT", "VAR_EXTERNAL"}  # 參照別處的儲存區,不可給初值
_BINOPS = {"+", "-", "*", "/", "**", "=", "<>", "<", ">", "<=", ">=", "&", "AND", "OR", "XOR", "MOD", "NOT"}


def enum_defs(src):
    """程式中的列舉定義(依原始順序):[{"name", "base", "values": [(名稱, 值)], "default"}];沒有列舉回傳 []。"""
    return sorted(parse(src).get("enums", {}).values(), key=lambda ed: ed["line"])


def enum_notes(defs):
    """列舉對照表(給匯出檔的註解):`E_Step (INT): IDLE=0, CLAMP=10, … (default IDLE)`。"""
    out = []
    for ed in defs:
        vals = ", ".join(f"{n}={v}" for n, v in ed["values"])
        dflt = f"; default {ed['default']}" if ed["default"] != ed["values"][0][0] else ""
        out.append(f"{ed['name']} ({ed['base']}): {vals}{dflt}")
    return out


def _ival(e, consts):
    """陣列邊界 AST → 整數(整數、列舉值、VAR CONSTANT、+ - * / MOD、負號)。"""
    h = e[0]
    if h == "num" and isinstance(e[1], int):
        return e[1]
    if h == "enum" and e[3] is not None:
        return e[3]
    if h == "var" and e[1].lower() in consts:
        return consts[e[1].lower()]
    if h == "neg":
        return -_ival(e[1], consts)
    if h == "bin" and e[1] in ("+", "-", "*", "/", "MOD"):
        a, b = _ival(e[2], consts), _ival(e[3], consts)
        if e[1] in ("/", "MOD") and b == 0:
            raise STError("export: array bound divides by zero")
        if e[1] == "/":
            return int(a / b)
        if e[1] == "MOD":
            return a - b * int(a / b)
        return {"+": a + b, "-": a - b, "*": a * b}[e[1]]
    raise STError("export: array bound is not an integer constant expression")


def _consts(decls, seed=None):
    out = dict(seed or {})
    for d in decls:
        if d.get("const") and d.get("init") is not None and not d.get("array"):
            try:
                out[d["name"].lower()] = _ival(d["init"], out)
            except (STError, TypeError, IndexError, KeyError):
                pass
    return out


def lower_enums(src, mode="num", drop_defs=True, base=None):
    """回傳改寫後的原文(沒有列舉時原樣傳回)。mode 見模組說明;無法安全改寫時 STError。
    drop_defs=False 保留列舉型別定義(mode="name" 時結果仍是可模擬的 IEC 原文,測試用來比對行為);
    base = 列舉定義 → 宣告用的整數型別(預設為列舉的基底型別;Logix 只有有號整數,由匯出端改用 DINT)。"""
    base = base or (lambda ed: ed["base"])
    prog = parse(src)
    enums = prog.get("enums") or {}
    if not enums:
        return src
    idx = enum_index(enums)
    if mode == "name":  # 以裸名稱引用:不同列舉的同名成員無法區分
        for up, hits in idx.items():
            if len(hits) > 1:
                raise STError(f"export sysmac: enumeration value {hits[0][0]['name']}#{up} also exists in "
                              f"{', '.join(ed['name'] for ed, _ in hits[1:])}; Sysmac Studio references enumerators "
                              "by bare name, so they must be unique — rename one of them")
    toks = scan(src)
    n = len(toks)
    gdecls = [d for d in prog["decls"] if d.get("glob")]
    gnames = {d["name"].lower() for d in gdecls}
    pnames = {d["name"].lower() for d in prog["decls"]}
    pconsts = _consts(prog["decls"])
    gconsts = _consts(gdecls)
    pous = {**prog["functions"], **prog["fbs"]}
    edits = []  # (start, end, 取代文字)

    def tok(j):
        return toks[j] if 0 <= j < n else ("eof", "", len(src), len(src))

    def is_op(j, *ops):
        k, t = tok(j)[:2]
        return k == "op" and t in ops

    def value_text(ed, member, value, j):
        """引用的取代文字;j = 引用第一個 token(判斷前一個 token 是否為二元運算子)。"""
        if mode == "name":
            return member
        lit = str(value)
        prev = tok(j - 1)
        if value < 0 and prev[0] in ("op", "kw") and prev[1].upper() in _BINOPS:
            lit = f"({value})"  # `a - -1` 在部分編譯器不合法
        return f"{lit} (*{ed['name']}#{member}*)"

    def member(ed, name, where):
        for vn, v in ed["values"]:
            if vn.upper() == name.upper():
                return vn, v
        raise STError(f"export: enumeration {ed['name']} has no value {name} ({where}); "
                      f"values: {', '.join(vn for vn, _ in ed['values'])}")

    def check_name(member_name, names, where):
        if mode == "name" and member_name.lower() in names:
            raise STError(f"export sysmac: {where} would become the bare name {member_name}, but a variable with "
                          "the same name (identifiers are case-insensitive) is visible there; Sysmac Studio references "
                          "enumerators by bare name — rename the variable")

    def ref(j, names):
        """j 起是否為列舉引用 → (消耗的 token 數, 取代文字);不是回傳 None。"""
        k, t, s, e = tok(j)
        if k == "enumlit":
            tn, vn = t.split("#", 1)
            ed = enums.get(tn.lower())
            if ed is None:
                raise STError(f"export: unknown enumeration type {tn} in {t}")
            m, v = member(ed, vn, t)
            check_name(m, names, t)
            return 1, value_text(ed, m, v, j)
        if k != "id" or is_op(j - 1, "."):
            return None
        low = t.lower()
        if low in enums and low not in names and is_op(j + 1, ".") and tok(j + 2)[0] == "id":
            ed = enums[low]
            m, v = member(ed, tok(j + 2)[1], f"{t}.{tok(j + 2)[1]}")
            check_name(m, names, f"{t}.{m}")
            return 3, value_text(ed, m, v, j)
        hits = idx.get(t.upper())
        if not hits or low in names or is_op(j + 1, ":=", "=>", "("):
            return None
        if len(hits) > 1:
            raise STError(f"export: {t} is ambiguous (a value of {', '.join(ed['name'] for ed, _ in hits)}); "
                          f"write {hits[0][0]['name']}#{t}")
        ed, v = hits[0]
        m = member(ed, t, t)[0]
        return 1, (m if mode == "name" else value_text(ed, m, v, j))

    def refs(a, b, names):
        """[a, b) 區間的列舉引用改寫。"""
        j = a
        while j < b:
            r = ref(j, names)
            if r:
                cnt, text = r
                edits.append((tok(j)[2], tok(j + cnt - 1)[3], text))
                j += cnt
            else:
                j += 1

    def default_text(ed):
        dv = dict(ed["values"])[ed["default"]]
        if mode == "name":
            return ed["default"]
        return None if dv == 0 else f"{dv} (*{ed['name']}#{ed['default']}*)"

    def decl(j, names, no_init, info, consts):
        """一個宣告 `names [AT addr] : type [:= init];`,回傳 ';' 之後的位置。
        no_init = 不可補初值的區段;info = {小寫名稱: parser 宣告}(算陣列大小用)。"""
        first = tok(j)[1].lower()
        while not is_op(j, ":"):
            if tok(j)[0] == "eof":
                raise STError("export: unterminated declaration")
            j += 1
        j += 1
        t0, depth = j, 0
        while not (depth == 0 and is_op(j, ":=", ";")):
            k, t = tok(j)[:2]
            if k == "eof" or (k == "kw" and t.upper() in ("END_VAR", "END_STRUCT")):
                raise STError("export: declaration without ';'")
            if k == "op" and t in "([":
                depth += 1
            elif k == "op" and t in ")]":
                depth -= 1
            j += 1
        t1 = j
        of = next((x for x in range(t0, t1) if tok(x)[0] == "kw" and tok(x)[1].upper() == "OF"), None)
        if of is not None:
            refs(t0, of, names)  # ARRAY[E#A..E#B] 的邊界
        et = of + 1 if of is not None else t0
        ed = enums.get(tok(et)[1].lower()) if tok(et)[0] == "id" else None
        if ed and mode == "num":
            edits.append((tok(et)[2], tok(et)[3], base(ed)))
        if is_op(j, ":="):
            a = j + 1
            depth = 0
            while not (depth == 0 and is_op(j, ";")):
                k, t = tok(j)[:2]
                if k == "eof":
                    raise STError("export: declaration without ';'")
                if k == "op" and t in "([":
                    depth += 1
                elif k == "op" and t in ")]":
                    depth -= 1
                j += 1
            refs(a, j, names)
        elif ed and not no_init:
            dt = default_text(ed)
            if dt is not None:
                if of is not None:
                    d = info.get(first)
                    size = 1
                    for lo, hi in (d or {}).get("dims") or []:
                        size *= _ival(hi, consts) - _ival(lo, consts) + 1
                    if not d or not d.get("dims"):
                        raise STError(f"export: cannot size enumeration array {first}")
                    dt = f"[{size}({dt})]"
                edits.append((tok(j)[2], tok(j)[2], f" := {dt}"))
        return j + 1

    def var_block(j, names, info, consts, in_function):
        section = tok(j)[1].upper()
        # FUNCTION 的參數不補預設值:TIA FC / 多數平台的函式參數沒有預設值,呼叫時必須給
        no_init = section in _NO_INIT or (in_function and section in ("VAR_INPUT", "VAR_OUTPUT"))
        j += 1
        while tok(j)[0] == "kw" and tok(j)[1].upper() in _QUALS:
            j += 1
        while not (tok(j)[0] == "kw" and tok(j)[1].upper() == "END_VAR"):
            if tok(j)[0] == "eof":
                raise STError("export: VAR block without END_VAR")
            j = decl(j, names, no_init, info, consts)
        return j + 1

    def type_block(j):
        start, defs = tok(j)[2], []
        j += 1
        while not (tok(j)[0] == "kw" and tok(j)[1].upper() == "END_TYPE"):
            name = tok(j)
            if name[0] != "id" or not is_op(j + 1, ":"):
                raise STError(f"export: cannot parse TYPE definition near {name[1]!r}")
            if tok(j + 2)[0] == "kw" and tok(j + 2)[1].upper() == "STRUCT":
                sd = prog["types"].get(name[1].lower(), {"fields": []})
                info = {f["name"].lower(): f for f in sd["fields"]}
                j += 3
                while not (tok(j)[0] == "kw" and tok(j)[1].upper() == "END_STRUCT"):
                    if tok(j)[0] == "eof":
                        raise STError("export: STRUCT without END_STRUCT")
                    j = decl(j, set(), False, info, gconsts)
                j += 1
                if is_op(j, ";"):
                    j += 1
                defs.append(("struct", name[2], tok(j - 1)[3]))
                continue
            depth, j = 0, j + 2
            while not (depth == 0 and (is_op(j, ";") or (tok(j)[0] == "kw" and tok(j)[1].upper() == "END_TYPE"))):
                if tok(j)[0] == "eof":
                    raise STError("export: TYPE without END_TYPE")
                depth += is_op(j, "(") - is_op(j, ")")
                j += 1
            if is_op(j, ";"):
                j += 1
            defs.append(("enum", name[2], tok(j - 1)[3]))
        end = tok(j)[3]
        j += 1
        if is_op(j, ";"):
            end = tok(j)[3]
            j += 1
        if not drop_defs:
            pass
        elif all(k == "enum" for k, _, _ in defs):
            edits.append((start, end, ""))
        else:
            edits.extend((a, b, "") for k, a, b in defs if k == "enum")
        return j

    names, info, consts = pnames, {d["name"].lower(): d for d in prog["decls"]}, pconsts
    top, in_function = (names, info, consts), False
    j = 0
    while j < n:
        k, t = tok(j)[:2]
        up = t.upper() if k == "kw" else ""
        if up == "TYPE":
            j = type_block(j)
        elif up in _POU_KW:
            pname = tok(j + 1)[1]
            in_function = up == "FUNCTION"
            if up == "PROGRAM":
                names, info, consts = top
            else:
                p = pous[pname.lower()]
                names = gnames | {d["name"].lower() for d in p["decls"]} | {pname.lower()}
                info = {d["name"].lower(): d for d in p["decls"]}
                consts = _consts(p["decls"], gconsts)
            j += 2
            if up == "FUNCTION" and is_op(j, ":"):
                ed = enums.get(tok(j + 1)[1].lower())
                if ed and mode == "num":
                    edits.append((tok(j + 1)[2], tok(j + 1)[3], base(ed)))
                j += 2
        elif up in _POU_KW.values():
            names, info, consts = top
            in_function = False
            j += 1
        elif up.startswith("VAR"):
            j = var_block(j, names, info, consts, in_function)
        else:
            r = ref(j, names)
            if r:
                edits.append((tok(j)[2], tok(j + r[0] - 1)[3], r[1]))
                j += r[0]
            else:
                j += 1
    out, pos = [], 0
    for a, b, text in sorted(edits, key=lambda x: (x[0], x[1])):
        if a < pos:
            raise STError("export: overlapping enumeration rewrites")  # 不應發生;寧可報錯也不輸出錯誤程式
        out.append(src[pos:a] + text)
        pos = b
    return "".join(out) + src[pos:]
