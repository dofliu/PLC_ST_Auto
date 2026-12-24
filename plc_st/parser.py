"""Recursive-descent ST parser producing tuple ASTs."""
import re
from .lexer import tokenize, STError, TYPE_ALIASES

SECTIONS = {"VAR": "local", "VAR_INPUT": "input", "VAR_OUTPUT": "output", "VAR_IN_OUT": "inout", "VAR_TEMP": "temp",
            "VAR_GLOBAL": "global", "VAR_EXTERNAL": "external"}
_QUALS = ("RETAIN", "CONSTANT", "NON_RETAIN", "PERSISTENT")
_BAD_SECTIONS = {"VAR_" + q: q for q in _QUALS}  # LLM 常見誤寫 VAR_CONSTANT → VAR CONSTANT
_ADDR = re.compile(r"%([IQM])([XBWDL]?)(\d+)(?:\.(\d+))?$")
_ADDR_BITS = {"X": 1, "B": 8, "W": 16, "D": 32, "L": 64}


def parse_addr(text):
    """'%IX0.3' → {area: I|Q|M, size: X|B|W|D|L, bits, index, bit};格式不符回傳 None。
    省略大小字首(%I0.3)視為位元。"""
    m = _ADDR.match(text.upper())
    if not m:
        return None
    area, size, idx, bit = m.group(1), m.group(2) or "X", int(m.group(3)), m.group(4)
    if bit is not None and (size != "X" or int(bit) > 7):
        return None
    return {"area": area, "size": size, "bits": _ADDR_BITS[size], "index": idx,
            "bit": int(bit) if bit is not None else None}


class Parser:
    def __init__(self, src):
        self.t = tokenize(src)
        self.i = 0

    # -- helpers
    def peek(self):
        return self.t[self.i]

    def next(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def is_(self, kind, val=None):
        k, v, _ = self.peek()
        return k == kind and (val is None or v == val)

    def accept(self, kind, val=None):
        if self.is_(kind, val):
            return self.next()
        return None

    def expect(self, kind, val=None):
        if not self.is_(kind, val):
            k, v, ln = self.peek()
            raise STError(f"line {ln}: expected {val or kind}, got {v!r}")
        return self.next()

    # -- program
    def pou_def(self):
        """FUNCTION name : TYPE ... END_FUNCTION  |  FUNCTION_BLOCK name ... END_FUNCTION_BLOCK."""
        kind = "function" if self.next()[1] == "FUNCTION" else "fb"
        name = self.expect("id")[1]
        rtype = None
        if kind == "function":
            self.expect("op", ":")
            rtype = self.type_name()[0]
        decls = []
        while self.peek()[0] == "kw" and self.peek()[1] in SECTIONS:
            ln = self.peek()[2]
            if self.peek()[1] == "VAR_GLOBAL":
                raise STError(f"line {ln}: VAR_GLOBAL is not allowed inside {name}; "
                              "declare it at top level (or in the PROGRAM) and use VAR_EXTERNAL here")
            decls += self.var_block()
        end = "END_FUNCTION" if kind == "function" else "END_FUNCTION_BLOCK"
        body = self.statements({end})
        self.expect("kw", end)
        return {"kind": kind, "name": name, "type": rtype, "decls": decls, "body": body}

    def type_defs(self):
        """TYPE 區塊(可含多個定義):
        name : STRUCT f : T [:= init]; ... END_STRUCT;
        name : (A, B := 5, C) [BASE] [:= A];           列舉(E2a;CODESYS 把基底型別寫在括號後)
        name : BASE (A := 1, B := 2) [:= A];           IEC 第 3 版具名值寫法"""
        self.expect("kw", "TYPE")
        out = []
        while True:
            name_tok = self.expect("id")
            name = name_tok[1]
            self.expect("op", ":")
            if self.accept("kw", "STRUCT"):
                out.append(self.struct_body(name))
            else:
                out.append(self.enum_body(name, name_tok[2]))
            self.accept("op", ";")
            if self.accept("kw", "END_TYPE"):
                break
        self.accept("op", ";")
        return out

    def struct_body(self, name):
        fields = []
        while not self.accept("kw", "END_STRUCT"):
            names = [self.expect("id")[1]]
            while self.accept("op", ","):
                names.append(self.expect("id")[1])
            self.expect("op", ":")
            arr, dims = None, None
            if self.accept("kw", "ARRAY"):
                self.expect("op", "[")
                dims = []
                while True:
                    lo = self.expr()
                    self.expect("op", "..")
                    hi = self.expr()
                    dims.append((lo, hi))
                    if not self.accept("op", ","):
                        break
                self.expect("op", "]")
                self.expect("kw", "OF")
                arr = dims[0]
            tname, slen = self.type_name()
            init = self.init_value() if self.accept("op", ":=") else None
            self.expect("op", ";")
            for n in names:
                fields.append({"name": n, "type": tname, "init": init, "array": arr, "dims": dims, "strlen": slen})
        return {"name": name, "fields": fields}

    def enum_body(self, name, ln):
        """列舉型別定義 → {"name", "kind": "enum", "base", "values": [(名稱, 值)...], "default", "line"}。
        未給值的成員 = 前一個值 + 1(第一個為 0);未給初值時預設為第一個成員(IEC 61131-3 表 11)。"""
        base = None
        if self.is_("id") and self.t[self.i + 1][1] == "(":
            base = self.type_name()[0]
        if not self.is_("op", "("):
            k, v, l2 = self.peek()
            raise STError(f"line {l2}: expected STRUCT or an enumeration like (IDLE := 0, RUN := 10) "
                          f"after TYPE {name} :, got {v!r}")
        self.next()
        values, seen, nxt = [], set(), 0
        while True:
            vn = self.expect("id")[1]
            if vn.upper() in seen:
                raise STError(f"line {ln}: duplicate enumeration value {vn} in {name}")
            seen.add(vn.upper())
            if self.accept("op", ":="):
                neg = bool(self.accept("op", "-"))
                k, v, l2 = self.next()
                if k != "num" or not isinstance(v, int):
                    raise STError(f"line {l2}: enumeration value {name}.{vn} must be an integer constant")
                nxt = -v if neg else v
            values.append((vn, nxt))
            nxt += 1
            if self.accept("op", ")"):
                break
            self.expect("op", ",")
        if base is None and self.is_("id") and not self.is_("op", ":="):
            base = self.type_name()[0]  # CODESYS:TYPE E : (A, B) DINT; END_TYPE
        base = base or "INT"
        from .interpreter import INT_RANGES  # 延後匯入避免循環
        if base not in INT_RANGES:
            raise STError(f"line {ln}: base type of enumeration {name} must be an integer type, got {base}")
        lo, hi = INT_RANGES[base]
        for vn, v in values:
            if not lo <= v <= hi:
                raise STError(f"line {ln}: enumeration value {name}.{vn} = {v} out of range for {base}")
        default = values[0][0]
        if self.accept("op", ":="):
            k, v, l2 = self.next()
            if k == "enum" and v[0].lower() == name.lower():
                v = v[1]
            elif k == "id" and self.is_("op", ".") and v.lower() == name.lower():
                self.next()
                v = self.expect("id")[1]
            if k not in ("id", "enum") or v.upper() not in seen:
                raise STError(f"line {l2}: default value of enumeration {name} must be one of its values")
            default = next(n for n, _ in values if n.upper() == v.upper())
        return {"name": name, "kind": "enum", "base": base, "values": values, "default": default, "line": ln}

    def type_name(self):
        """型別名稱;STRING(n) / STRING[n](CODESYS / TIA 寫法)另傳回長度上限 n(整數常數),其餘為 None。"""
        k, v, ln = self.expect("id")
        t = TYPE_ALIASES.get(v.upper(), v.upper())
        if t in ("STRING", "WSTRING") and (self.is_("op", "(") or self.is_("op", "[")):
            close = ")" if self.next()[1] == "(" else "]"
            k, n, ln = self.next()
            if k != "num" or not isinstance(n, int) or n < 1:
                raise STError(f"line {ln}: STRING length must be a positive integer constant")
            self.expect("op", close)
            return t, n
        return t, None

    def init_value(self):
        """expression, array initialiser [1, 2, 3], or struct initialiser (a := 1, b := 2);
        nests freely, e.g. (buf := [1, 2], m := (x := 3))."""
        if self.accept("op", "["):
            items = []
            while True:
                v = self.init_value()
                if self.is_("op", "(") and v[0] == "num" and isinstance(v[1], int):
                    self.next()  # 重複初值 n(v)
                    items.extend([self.init_value()] * v[1])
                    self.expect("op", ")")
                else:
                    items.append(v)
                if not self.accept("op", ","):
                    break
            self.expect("op", "]")
            return ("arrinit", items)
        if self.is_("op", "(") and self.t[self.i + 1][0] == "id" and self.t[self.i + 2][1] == ":=":
            self.next()
            items = []
            while True:
                fname = self.expect("id")[1]
                self.expect("op", ":=")
                items.append((fname, self.init_value()))
                if self.accept("op", ")"):
                    return ("structinit", items)
                self.expect("op", ",")
        return self.expr()

    def parse(self):
        """[TYPE | FUNCTION | FUNCTION_BLOCK | VAR_GLOBAL]* PROGRAM ... END_PROGRAM [TYPE | FUNCTION | …]*
        頂層 VAR_GLOBAL(CODESYS GVL 寫法)與 PROGRAM 內的 VAR_GLOBAL 都併入程式宣告(section=global,放最前面)。
        E8a:END_PROGRAM 之後也可以再定義 FUNCTION_BLOCK / FUNCTION / TYPE(IEC 沒有規定順序;多 POU 合併、
        LLM 先寫 PROGRAM 再寫 FB 都常見),語意與寫在前面相同;匯出時由 workspace.normalize 依相依順序重排。"""
        functions, fbdefs, types, enums, gdecls = {}, {}, {}, {}, []
        self._toplevel(functions, fbdefs, types, enums, gdecls)
        name, hdr_line = "Main", None
        if self.is_("kw", "PROGRAM"):
            hdr_line = self.next()[2]
            name = self.expect("id")[1]
        decls = []
        while self.peek()[0] == "kw" and self.peek()[1] in SECTIONS:
            decls += self.var_block()
        body = self.statements({"END_PROGRAM"})
        # 沒有 PROGRAM 標頭的片段(只有 VAR + 敘述)可以模擬;但標頭與 END_PROGRAM 只寫一半是不完整的程式:
        # 2026-12-19 使用者實測 gpt-5.4-mini 有 6 題漏寫 `PROGRAM <名稱>`,原本 parse / check 都通過、匯出才失敗,修正迴圈沒有機會補上
        if self.is_("kw", "END_PROGRAM") and hdr_line is None:
            raise STError(f"line {self.peek()[2]}: END_PROGRAM without a PROGRAM header; the program must start with "
                          "'PROGRAM <name>' before its first VAR block (required by every IEC 61131-3 tool and for export)")
        if hdr_line is not None and not self.is_("kw", "END_PROGRAM"):
            raise STError(f"line {hdr_line}: PROGRAM {name} has no END_PROGRAM (the answer may be truncated); "
                          "end the program with END_PROGRAM")
        if self.accept("kw", "END_PROGRAM"):
            self._toplevel(functions, fbdefs, types, enums, gdecls)
            if self.is_("kw", "PROGRAM"):
                raise STError(f"line {self.peek()[2]}: only one PROGRAM is supported per source "
                              "(call the other logic as a FUNCTION_BLOCK instance from one PROGRAM)")
        self.expect("eof")
        # 依 glob 旗標(而非 section)提前:帶 %I/%Q 位址的全域變數 section 已改成 input/output
        gdecls += [d for d in decls if d.get("glob")]
        decls = gdecls + [d for d in decls if not d.get("glob")]
        for key, ed in enums.items():
            if key in functions or key in fbdefs or key in types:
                raise STError(f"duplicate definition of {ed['name']}")
        prog = {"name": name, "decls": decls, "body": body, "functions": functions, "fbs": fbdefs, "types": types,
                "enums": enums}
        if enums:
            resolve_enums(prog)
        return prog

    def _toplevel(self, functions, fbdefs, types, enums, gdecls):
        """PROGRAM 之外的頂層定義:TYPE / FUNCTION / FUNCTION_BLOCK / VAR_GLOBAL(PROGRAM 前、後都可呼叫)。"""
        while self.peek()[0] == "kw" and self.peek()[1] in ("TYPE", "FUNCTION", "FUNCTION_BLOCK", "VAR_GLOBAL"):
            k = self.peek()[1]
            if k == "TYPE":
                for td in self.type_defs():
                    key = td["name"].lower()
                    if key in types or key in enums:
                        raise STError(f"duplicate definition of {td['name']}")
                    (enums if td.get("kind") == "enum" else types)[key] = td
            elif k == "VAR_GLOBAL":
                gdecls += self.var_block()
            else:
                d = self.pou_def()
                tbl = functions if d["kind"] == "function" else fbdefs
                if d["name"].lower() in functions or d["name"].lower() in fbdefs:
                    raise STError(f"duplicate definition of {d['name']}")
                tbl[d["name"].lower()] = d

    def var_block(self):
        section = SECTIONS[self.next()[1]]
        quals = set()
        while self.peek()[0] == "kw" and self.peek()[1] in _QUALS:
            quals.add(self.next()[1])
        const, retain = "CONSTANT" in quals, bool(quals & {"RETAIN", "PERSISTENT"})
        out = []
        while not self.accept("kw", "END_VAR"):
            k0, v0, ln = self.peek()
            # 常見 LLM 錯誤給出可修正的訊息(原本是下一行的「expected :, got 'IF'」,修正迴圈常改不對)
            nk, nv = self.t[self.i + 1][:2] if self.i + 1 < len(self.t) else (None, None)
            is_decl = (nk == "op" and nv in (":", ",")) or (nk == "id" and str(nv).upper() == "AT")
            if k0 == "id" and v0.upper().startswith("END_") and not is_decl:  # end_pos : INT 仍是合法名稱
                raise STError(f"line {ln}: {v0} is not valid; every VAR / VAR_INPUT / VAR CONSTANT ... "
                              f"section must end with END_VAR")
            if k0 in ("kw", "eof"):
                raise STError(f"line {ln}: expected a variable name or END_VAR, got {v0!r} (missing END_VAR?)")
            names = [self.expect("id")[1]]
            while self.accept("op", ","):
                names.append(self.expect("id")[1])
            addr = None
            if self.peek()[0] == "id" and self.peek()[1].upper() == "AT":
                self.next()
                k, v, aln = self.next()
                if k != "addr" or parse_addr(v) is None:
                    raise STError(f"line {aln}: AT needs a direct address like %IX0.0 / %QW2 / %MD10")
                if len(names) > 1:
                    raise STError(f"line {aln}: AT address can only be given to a single variable")
                addr = v
            self.expect("op", ":")
            arr = None
            if self.accept("kw", "ARRAY"):
                self.expect("op", "[")
                dims = []
                while True:
                    lo = self.expr()
                    self.expect("op", "..")
                    hi = self.expr()
                    dims.append((lo, hi))
                    if not self.accept("op", ","):
                        break
                self.expect("op", "]")
                self.expect("kw", "OF")
                arr = dims[0]
            tname, slen = self.type_name()
            init = self.init_value() if self.accept("op", ":=") else None
            self.expect("op", ";")
            # 直接位址決定模擬時的 I/O 角色:%I 視為輸入、%Q 視為輸出(%M 維持原區段)
            if section == "external" and addr:
                raise STError(f"line {ln}: AT address is not allowed in VAR_EXTERNAL (give it in VAR_GLOBAL)")
            if section == "external" and init is not None:
                raise STError(f"line {ln}: VAR_EXTERNAL {names[0]} cannot have an initial value (set it in VAR_GLOBAL)")
            eff = section
            if addr and section in ("local", "global"):
                eff = {"I": "input", "Q": "output"}.get(addr[1], section)
            for n in names:
                out.append({"name": n, "type": tname, "section": eff, "init": init, "array": arr,
                            "dims": dims if arr else None, "const": const, "retain": retain,
                            "addr": addr, "line": ln, "glob": section == "global", "strlen": slen})
        return out

    def statements(self, stops):
        out = []
        while True:
            k, v, ln = self.peek()
            if k == "eof" or (k == "kw" and v in stops):
                return out
            s = self.statement()
            if s:
                out.append(s)

    def statement(self):
        k, v, ln = self.peek()
        if self.accept("op", ";"):
            return None
        if k == "kw":
            if v == "IF":
                return self.if_stmt()
            if v == "CASE":
                return self.case_stmt()
            if v == "FOR":
                ln = self.next()[2]
                var = self.expect("id")[1]
                self.expect("op", ":=")
                a = self.expr()
                self.expect("kw", "TO")
                b = self.expr()
                step = self.expr() if self.accept("kw", "BY") else ("num", 1)
                self.expect("kw", "DO")
                body = self.statements({"END_FOR"})
                self.expect("kw", "END_FOR")
                self.accept("op", ";")
                return ("for", var, a, b, step, body, ln)
            if v == "WHILE":
                ln = self.next()[2]
                c = self.expr()
                self.expect("kw", "DO")
                body = self.statements({"END_WHILE"})
                self.expect("kw", "END_WHILE")
                self.accept("op", ";")
                return ("while", c, body, ln)
            if v == "REPEAT":
                ln = self.next()[2]
                body = self.statements({"UNTIL"})
                uln = self.expect("kw", "UNTIL")[2]
                c = self.expr()
                self.expect("kw", "END_REPEAT")
                self.accept("op", ";")
                return ("repeat", body, c, uln, ln)
            if v == "RETURN":
                self.next()
                self.accept("op", ";")
                return ("return",)
            if v in ("EXIT", "CONTINUE"):
                ln = self.next()[2]
                self.accept("op", ";")
                return (v.lower(), ln)
            if v in SECTIONS:  # LLM 常把宣告寫在程式碼中間
                raise STError(f"line {ln}: unexpected keyword {v}: variable declarations are not allowed inside "
                              f"the code body; move this {v} ... END_VAR block before the first statement")
            raise STError(f"line {ln}: unexpected keyword {v}")
        if k == "id" and v.upper() in _BAD_SECTIONS:  # VAR_CONSTANT / VAR_RETAIN 不是 IEC 區段名稱
            raise STError(f"line {ln}: {v} is not a valid section; write VAR {_BAD_SECTIONS[v.upper()]} ... END_VAR "
                          f"(qualifier separated by a space) before the first statement")
        target = self.designator()
        if self.accept("op", ":="):
            e = self.expr()
            self.expect("op", ";")
            return ("assign", target, e, ln)
        if self.accept("op", "("):
            args = self.call_args()
            self.expect("op", ";")
            return ("call", target, args, ln)
        name = target[1] if target[0] == "var" else None
        if name and name.upper() == "BEGIN":  # Siemens SCL 的 FB/OB 原始檔寫法,IEC ST 沒有
            raise STError(f"line {ln}: BEGIN is Siemens SCL source syntax, not IEC 61131-3 ST; remove it "
                          f"(statements follow the last END_VAR directly)")
        raise STError(f"line {ln}: expected := or ( after {name or target}")

    def designator(self):
        name = self.expect("id")[1]
        return self.selectors(("var", name))

    def selectors(self, node):
        while True:
            if self.accept("op", "."):
                node = ("member", node, self.expect("id")[1])
            elif self.accept("op", "["):
                node = ("index", node, self.expr())
                while self.accept("op", ","):  # a[i,j] == a[i][j] (row-major)
                    node = ("index", node, self.expr())
                self.expect("op", "]")
            else:
                return node

    def call_args(self):
        args = []
        if self.accept("op", ")"):
            return args
        while True:
            if self.peek()[0] == "id" and self.t[self.i + 1][1] in (":=", "=>"):
                name = self.next()[1]
                op = self.next()[1]
                args.append((name, op, self.expr()))
            else:
                args.append((None, ":=", self.expr()))
            if self.accept("op", ")"):
                return args
            self.expect("op", ",")

    def if_stmt(self):
        """("if", [(條件, 敘述)...], else 敘述, [各分支 IF/ELSIF 所在行])。行號附在最後,供安全 lint 標示。"""
        lines = [self.expect("kw", "IF")[2]]
        branches = []
        c = self.expr()
        self.expect("kw", "THEN")
        branches.append((c, self.statements({"ELSIF", "ELSE", "END_IF"})))
        els = []
        while True:
            if tok := self.accept("kw", "ELSIF"):
                lines.append(tok[2])
                c = self.expr()
                self.expect("kw", "THEN")
                branches.append((c, self.statements({"ELSIF", "ELSE", "END_IF"})))
            elif self.accept("kw", "ELSE"):
                els = self.statements({"END_IF"})
            else:
                break
        self.expect("kw", "END_IF")
        self.accept("op", ";")
        return ("if", branches, els, lines)

    def case_stmt(self):
        """("case", 選擇子, [(標籤, 敘述)...], else 敘述, CASE 所在行, [各分支標籤所在行], ELSE 所在行或 0)。"""
        ln = self.expect("kw", "CASE")[2]
        sel = self.expr()
        self.expect("kw", "OF")
        arms, els, arm_lines, else_ln = [], [], [], 0
        while not self.is_("kw", "END_CASE"):
            if self.is_("kw", "ELSE"):
                else_ln = self.peek()[2]
                self.accept("kw", "ELSE")
                els = self.statements({"END_CASE"})
                break
            arm_lines.append(self.peek()[2])
            labels = []
            while True:
                lo = self.expr()
                if self.accept("op", ".."):
                    labels.append((lo, self.expr()))
                else:
                    labels.append((lo, None))
                if not self.accept("op", ","):
                    break
            self.expect("op", ":")
            body = []
            while not (self.is_("kw", "END_CASE") or self.is_("kw", "ELSE") or self._label_ahead()):
                s = self.statement()
                if s:
                    body.append(s)
            arms.append((labels, body))
        self.expect("kw", "END_CASE")
        self.accept("op", ";")
        return ("case", sel, arms, els, ln, arm_lines, else_ln)

    def _label_ahead(self):
        k, v, _ = self.peek()
        if k in ("num", "enum") or (k == "kw" and v in ("TRUE", "FALSE")) or (k == "op" and v == "-"):
            return True
        if k == "id" and self.t[self.i + 1][1] == "." and self.t[self.i + 2][0] == "id":  # E_State.RUN:
            return self.t[self.i + 3][1] in (":", ",", "..")
        return k == "id" and self.t[self.i + 1][1] in (":", ",", "..")  # E2b:裸名稱範圍 MOVE..DWELL:

    # -- expressions
    def expr(self):
        return self.binary(0)

    LEVELS = [("OR",), ("XOR",), ("AND",), ("=", "<>"), ("<", ">", "<=", ">="),
              ("+", "-"), ("*", "/", "MOD")]

    def binary(self, lvl):
        if lvl == len(self.LEVELS):
            return self.power()
        left = self.binary(lvl + 1)
        while True:
            k, v, _ = self.peek()
            if (k in ("kw", "op")) and v in self.LEVELS[lvl]:
                self.next()
                left = ("bin", v, left, self.binary(lvl + 1))
            else:
                return left

    def power(self):
        left = self.unary()
        while self.accept("op", "**"):  # IEC:同優先順序由左至右(2 ** 3 ** 2 = 64)
            left = ("bin", "**", left, self.unary())
        return left

    def unary(self):
        if self.accept("kw", "NOT"):
            return ("not", self.unary())
        if self.accept("op", "-"):
            return ("neg", self.unary())
        if self.accept("op", "+"):
            return self.unary()
        return self.primary()

    def primary(self):
        k, v, ln = self.next()
        if k == "num":
            return ("num", v)
        if k == "time":
            return ("time", v)
        if k == "dtlit":  # ("dtlit", 型別, 毫秒):LTIME / TOD / DATE / DT 字面值
            return ("dtlit", v[0], v[1])
        if k == "str":
            return ("str", v)
        if k == "enum":  # E_State#RUN;值在 resolve_enums() 填入
            return ("enum", v[0], v[1], None)
        if k == "kw" and v in ("TRUE", "FALSE"):
            return ("bool", v == "TRUE")
        if k == "op" and v == "(":
            e = self.expr()
            self.expect("op", ")")
            return e
        if k == "id" or (k == "kw" and v in ("AND", "OR", "XOR", "MOD") and self.is_("op", "(")):
            if self.is_("op", "("):
                self.next()
                return ("func", v, self.call_args())
            return self.selectors(("var", v))
        if k == "addr":
            raise STError(f"line {ln}: direct address {v} cannot be used in code; "
                          f"declare a variable for it, e.g. `name AT {v} : BOOL;`")
        raise STError(f"line {ln}: unexpected token {v!r}")


def enum_index(enums):
    """{值名稱大寫: [(列舉定義, 值)...]}(同名成員出現在多個列舉時有多筆,裸名稱即為不明確)。"""
    idx = {}
    for ed in enums.values():
        for vn, v in ed["values"]:
            idx.setdefault(vn.upper(), []).append((ed, v))
    return idx


def enum_value(enums, tname, vname):
    """E_State#RUN → (列舉定義, 值);型別或成員不存在時回傳 (列舉定義或 None, None)。"""
    ed = enums.get(tname.lower())
    if ed is None:
        return None, None
    for vn, v in ed["values"]:
        if vn.upper() == vname.upper():
            return ed, v
    return ed, None


def resolve_enums(prog):
    """把列舉參照統一改寫成 ("enum", 型別名稱, 成員名稱, 值) 節點(E2a):
    `E_State#RUN`、`E_State.RUN`(CODESYS 限定寫法,E_State 不是變數時)與裸名稱 `RUN`
    (該 POU 沒有同名變數、且只有一個列舉有此成員時)。不存在的成員值為 None,由檢查器/虛擬 PLC 報錯;
    多個列舉同名的裸名稱維持 ("var", …),由檢查器/虛擬 PLC 報「不明確」。"""
    enums = prog["enums"]
    idx = enum_index(enums)
    gnames = {d["name"].lower() for d in prog["decls"] if d.get("glob")}

    def make(names):
        def rw(node):
            if isinstance(node, list):
                return [rw(x) for x in node]
            if not isinstance(node, tuple) or not node:
                return node
            head = node[0]
            if head == "enum" and len(node) == 4:
                ed, v = enum_value(enums, node[1], node[2])
                if ed is None:
                    return node
                vn = next((n for n, _ in ed["values"] if n.upper() == node[2].upper()), node[2])
                return ("enum", ed["name"], vn, v)
            if head == "var" and len(node) == 2 and isinstance(node[1], str):
                key = node[1].lower()
                hits = idx.get(node[1].upper())
                if key not in names and hits and len(hits) == 1:
                    ed, v = hits[0]
                    vn = next(n for n, _ in ed["values"] if n.upper() == node[1].upper())
                    return ("enum", ed["name"], vn, v)
                return node
            if (head == "member" and len(node) == 3 and isinstance(node[1], tuple) and node[1][:1] == ("var",)
                    and isinstance(node[2], str) and node[1][1].lower() in enums and node[1][1].lower() not in names):
                ed, v = enum_value(enums, node[1][1], node[2])
                vn = next((n for n, _ in ed["values"] if n.upper() == node[2].upper()), node[2])
                return ("enum", ed["name"], vn, v)
            return tuple(rw(x) for x in node)
        return rw

    def decls(ds, rw):
        for d in ds:
            for k in ("init", "array"):
                if d.get(k) is not None:
                    d[k] = rw(d[k])
            if d.get("dims"):
                d["dims"] = rw(d["dims"])

    names = {d["name"].lower() for d in prog["decls"]}
    rw = make(names)
    decls(prog["decls"], rw)
    prog["body"] = rw(prog["body"])
    for p in list(prog["functions"].values()) + list(prog["fbs"].values()):
        names = gnames | {d["name"].lower() for d in p["decls"]} | {p["name"].lower()}
        rw = make(names)
        decls(p["decls"], rw)
        p["body"] = rw(p["body"])
    rw = make(set())
    for sd in prog["types"].values():
        decls(sd["fields"], rw)


def parse(src):
    return Parser(src).parse()
