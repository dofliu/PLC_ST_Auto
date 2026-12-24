"""CSV 點位表 → ST 變數宣告。欄位: name,type,direction,init,comment,address(選用)

direction:IN / OUT / INOUT / VAR,另有 CONST(VAR CONSTANT)、RETAIN(VAR RETAIN)。
address(或 addr / 位址)填 IEC 直接位址(%IX0.0、%QW2…)時,變數宣告為 `name AT 位址 : 型別`,
放在 VAR 區段(IEC 規定),輸入/輸出角色由 %I / %Q 決定。"""
import csv
import difflib
import io
import re

from .interpreter import FB_TYPES, INT_RANGES, SCALAR_TYPES, STError
from .lexer import KEYWORDS
from .parser import parse_addr
from .safety_lint import is_safety_name

SECTIONS = {"IN": "VAR_INPUT", "OUT": "VAR_OUTPUT", "INOUT": "VAR_IN_OUT", "VAR": "VAR",
            "CONST": "VAR CONSTANT", "CONSTANT": "VAR CONSTANT", "RETAIN": "VAR RETAIN"}
ORDER = ["VAR_INPUT", "VAR_OUTPUT", "VAR_IN_OUT", "VAR CONSTANT", "VAR RETAIN", "VAR"]
# E13(U21)選用的接線極性欄位;沒有這些欄位的舊點位表照常可用
POLARITY_COLS = ("contact", "active", "fail_state", "safety")
_POL_VALUES = {"contact": ("NO", "NC"), "fail_state": ("TRUE", "FALSE"), "safety": ("NONE", "BACKUP", "HARDWIRED")}


def _polarity_error(r):
    """選用極性欄位的值檢查 → 錯誤訊息或 None。fail_state 只對 BOOL 限定 TRUE / FALSE(類比點可填讀值)。"""
    for col, allowed in _POL_VALUES.items():
        v = (r.get(col) or "").strip().upper()
        if not v or (col == "fail_state" and (r.get("type") or "").upper() != "BOOL"):
            continue
        if v not in allowed:
            return f"{col} {r.get(col)!r} 應為 {' / '.join(a if col != 'safety' else a.lower() for a in allowed)}"
    if (r.get("contact") or "").strip() and (r.get("type") or "").upper() not in ("", "BOOL"):
        return "contact(NO / NC)只用於 BOOL 點位"
    return None


def polarity_note(r):
    """點位的極性摘要(附在註解後面,例 `[NC; TRUE=未按下; 斷線=FALSE; 安全=hardwired]`);沒有極性欄位回傳 ''。"""
    parts = []
    if (r.get("contact") or "").strip():
        parts.append(r["contact"].strip().upper())
    if (r.get("active") or "").strip():
        parts.append(f"TRUE={r['active'].strip()}")
    if (r.get("fail_state") or "").strip():
        parts.append(f"斷線={r['fail_state'].strip().upper() if (r.get('type') or '').upper() == 'BOOL' else r['fail_state'].strip()}")
    sf = (r.get("safety") or "").strip().lower()
    if sf and sf != "none":
        parts.append(f"安全={sf}")
    return f"[{'; '.join(parts)}]" if parts else ""


def _with_polarity(comment, r):
    note = polarity_note(r)
    return (comment + " " + note if comment else note) if note else comment


def _address(r, d):
    """回傳 (位址大寫或 '', 錯誤訊息或 None)。"""
    a = (r.get("address") or r.get("addr") or r.get("位址") or "").upper()
    if not a:
        return "", None
    if parse_addr(a) is None:
        return a, f"address {a!r} 不是合法的 IEC 直接位址(例:%IX0.0、%QW2、%MD10)"
    if d in ("IN", "OUT") and a[1] != {"IN": "I", "OUT": "Q"}[d]:
        return a, f"direction {d} 與位址 {a} 不一致(IN 用 %I、OUT 用 %Q)"
    if d not in ("IN", "OUT", "VAR"):
        return a, f"direction {d} 不可指定位址"
    return a, None


def _plausible(row):
    """合併後的一列看起來是否合理(給 _split_fix 挑選逗號最可能在哪一欄)。"""
    d = (row.get("direction") or "VAR").upper()
    a = row.get("address") or row.get("addr") or row.get("位址") or ""
    balanced = all(v.count(o) == v.count(c) for v in row.values() for o, c in ("()", "[]", "（）"))
    return sum([bool(IDENT.match(row.get("name", ""))), d in SECTIONS, balanced,
                bool(re.match(r"[A-Za-z_]", row.get("type", ""))), not a or parse_addr(a.upper()) is not None])


def _split_fix(fieldnames, values, extra):
    """欄位比表頭多(常見:註解含半形逗號未加引號)。猜是哪一欄多了逗號:把相鄰欄位併回一欄後
    整列最合理者優先,同分時優先 comment、再來越後面的欄位。回傳 (欄名, 併回後的值, 加上引號的整列示範)。"""
    raw = [values.get(f) or "" for f in fieldnames] + list(extra)
    names = [(f or "").strip().lower() for f in fieldnames]
    k, best = len(extra), None
    for j in range(len(names)):
        fixed = raw[:j] + [",".join(raw[j:j + k + 1])] + raw[j + k + 1:]
        score = (_plausible({n: (v or "").strip() for n, v in zip(names, fixed)}), names[j] == "comment", j)
        if best is None or score > best[0]:
            best = (score, j, fixed)
    _, j, fixed = best
    buf = io.StringIO()
    csv.writer(buf, lineterminator="").writerow(fixed)
    return fieldnames[j].strip(), fixed[j], buf.getvalue()


def _extra_msg(i, fieldnames, values, extra, zh=False):
    col, val, line = _split_fix(fieldnames, values, extra)
    n, m = len(fieldnames) + len(extra), len(fieldnames)
    if zh:
        return (f"這一列有 {n} 欄、表頭只有 {m} 欄:「{col}」欄的 {val!r} 含半形逗號,"
                f"請用雙引號包住該欄,例如:{line}")
    return (f"tag table line {i}: too many columns ({n}, header has {m}); field '{col}' probably contains an "
            f"unquoted comma ({val!r}) — quote it with double quotes, e.g. {line}")


def _numbered(reader):
    """逐列回傳 (檔案的實際行號, 列):空白列、引號內換行都計入(csv 的 line_num 是該列最後一行)。"""
    for r in reader:
        vals = [x for v in r.values() if v for x in (v if isinstance(v, list) else [v])]
        yield reader.line_num - sum(v.count("\n") for v in vals), r


def _head(text):
    return next((x for x in text.lstrip("\ufeff").splitlines() if x.strip()), "")


def delimiter(text):
    """點位表的分隔符號,依表頭判斷:從 Excel 複製貼上是 TAB,部分地區設定存出的 CSV 是分號。"""
    head = _head(text)
    return max("\t;", key=head.count) if "," not in head and re.search(r"[\t;]", head) else ","


def tag_reader(text):
    """點位表文字 → csv.DictReader。第一列不是欄位名稱(沒有 name)→ STError;
    原本每一列都報「缺少 name」,看不出是少了表頭。"""
    head = _head(text)
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), delimiter=delimiter(text))
    names = [(f or "").strip().lower() for f in reader.fieldnames or []]
    if names and "name" not in names:
        raise STError(f"第一列必須是表頭(欄位名稱,例:name,type,direction,init,comment,address),目前是「{head.strip()[:60]}」")
    return reader


def parse_tags(text):
    rows = []
    reader = tag_reader(text)
    for i, r in _numbered(reader):
        if None in r:  # 欄位比表頭多(常見:註解含半形逗號未加引號)
            raise STError(_extra_msg(i, reader.fieldnames, r, r[None]))
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        if not r.get("name"):
            continue
        d = (r.get("direction") or "VAR").upper()
        if d not in SECTIONS:
            raise STError(f"tag table line {i}: bad direction {d!r}")
        if not r.get("type"):
            raise STError(f"tag table line {i}: missing type")
        addr, aerr = _address(r, d)
        if aerr:
            raise STError(f"tag table line {i}: {aerr}")
        perr = _polarity_error(r)
        if perr:
            raise STError(f"tag table line {i}: {perr}")
        rows.append({"name": r["name"], "type": r["type"].upper(), "section": "VAR" if addr else SECTIONS[d],
                     "init": r.get("init", ""), "comment": _with_polarity(r.get("comment", ""), r), "address": addr,
                     **{c: r.get(c, "") for c in POLARITY_COLS}})
    return rows


def comment_text(s):
    """點位註解 → 可安全放進 (* … *) 或 // 的單行文字:Excel 儲存格換行(Alt+Enter)換成空白、拆開註解符號。"""
    return re.sub(r"\s*[\r\n]+\s*", " ", s).replace("*)", "* )").replace("(*", "( *").strip()


def tags_to_var_blocks(text):
    rows = parse_tags(text)
    out = []
    for sec in ORDER:
        sel = [r for r in rows if r["section"] == sec]
        if not sel:
            continue
        out.append(sec)
        for r in sel:
            line = f"  {r['name']}{' AT ' + r['address'] if r['address'] else ''} : {r['type']}"
            if r["init"]:
                line += f" := {r['init']}"
            line += ";"
            if r["comment"]:
                line += f" (* {comment_text(r['comment'])} *)"
            out.append(line)
        out.append("END_VAR")
    return "\n".join(out) + "\n"


def check_tags(decls, code):
    """產生的程式是否照點位表宣告 → list[Issue](訊息以 `tag table:` 開頭,會回饋給 LLM 修正)。
    decls:給 LLM 的 VAR 區塊(tags_to_var_blocks 的輸出);看不懂時(自由文字)不檢查。
    F2:原本 prompt 要求照點位表宣告,卻從不檢查 —— LLM 把 `stop` 寫成 `stop_btn`、漏掉一點、自己編位址,都顯示通過。"""
    from .checker import Issue
    from .parser import parse, parse_addr
    from .spec import _const_num, _has_program
    try:
        tab, prog = parse(f"PROGRAM TagTable\n{decls}\nEND_PROGRAM"), parse(code)
    except STError:
        return []  # 程式的語法錯誤由 check 回報
    if not _has_program(prog):
        return []  # 只有 FB:由 _missing_program / 工作區回報
    have, want = {d["name"].lower(): d for d in prog["decls"]}, {d["name"].lower(): d for d in tab["decls"]}
    rest = [n for n in have if n not in want]  # 點位表沒有的變數:可能是改了名稱的點位
    out, made = [], []

    def ty(d):
        b = d["type"] + (f"({d['strlen']})" if d.get("strlen") else "")
        return f"ARRAY[{', '.join('..'.join(str(b[1]) if b[0] == 'num' else '?' for b in p) for p in d['dims'])}] OF {b}" if d.get("dims") else b

    for key, t in want.items():
        d, nm = have.get(key), t["name"]
        if not d:
            near = difflib.get_close_matches(key, rest, 1, 0.6) or [n for n in rest if key in n.split("_")]
            fix = f"rename `{have[near[0]]['name']}` to `{nm}` everywhere" if near else "add the declaration and use it in the logic"
            at = f" AT {t['addr']}" if t.get("addr") else ""
            out.append(Issue("error", 0, f"tag table: `{nm}{at} : {ty(t)}` is not declared in PROGRAM {prog['name']}; "
                                         f"tag names must be exactly as given — {fix}"))
            continue
        ln = d.get("line") or 0
        if ty(d).upper() != ty(t).upper() and "?" not in ty(d) + ty(t):
            out.append(Issue("error", ln, f"tag table: `{nm}` is {ty(t)} in the tag table, but the program declares {ty(d)}"))
        if t.get("addr") and d.get("addr") and d["addr"].upper() != t["addr"].upper():
            out.append(Issue("error", ln, f"tag table: `{nm}` has address {t['addr']} in the tag table, but the program uses {d['addr']}"))
        elif t.get("addr") and not d.get("addr"):
            out.append(Issue("warning", ln, f"tag table: `{nm}` has address {t['addr']} in the tag table, but the program declares it without AT"))
        elif d.get("addr") and not t.get("addr"):
            made.append(f"{nm} {d['addr']}")
        a, b = (_const_num(x.get("init"), m) for x, m in ((t, want), (d, have))) if t.get("const") else (None, None)
        if a is not None and b is not None and a != b:
            out.append(Issue("error", ln, f"tag table: constant `{nm}` is {a} in the tag table, but the program uses {b}"))
    # 點位表的兩個不同點位宣告在同一個位址:寫其中一個就蓋掉另一個,情境只會顯示看不出原因的「輸出不對」(點位表自己就共用位址時不算)
    at_ = {}
    for key, t in want.items():
        p = parse_addr(have[key]["addr"]) if key in have and have[key].get("addr") else None
        if p:
            at_.setdefault((p["area"], p["size"], p["index"], p["bit"]), []).append((have[key], bool(t.get("addr"))))
    for ds in at_.values():
        if len(ds) > 1 and not all(given for _, given in ds):
            names = " and ".join(f"`{d['name']}`" for d, _ in ds)
            out.append(Issue("error", ds[1][0].get("line") or 0, f"tag table: {names} are different points but the program puts them at the same address {ds[0][0]['addr']} — "
                                                              "writing one overwrites the other; remove the AT address (the tag table gives none) or give each point its own"))
    if made:
        out.append(Issue("warning", 0, f"tag table: the tag table has no address for {', '.join(made[:6])}{' …' if len(made) > 6 else ''}; "
                                       "the program made these up — check them against the wiring"))
    return out


IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")


def preview_tags(text, rack=None, addressing="s7"):
    """點位表預覽(不中斷):每列附 line、section 與 error;回傳 {"rows": [...], "errors": n}。
    與 parse_tags 同樣的規則,另外檢查識別字格式與重複名稱(不分大小寫)。

    rack(E11 H2,選用):機架組態(dict / JSON 文字 / rack.Rack)→ 每列加 `hw`(該列的交叉檢查訊息),
    結果加 `hw: {"warnings": n, "issues": [...]}`;addressing 為點位表位址的定址("s7" 位元組 | "iec" word 編號)。"""
    pv = _preview(text)
    if rack is not None:
        from .rack import as_rack, check_points
        rk = as_rack(rack)
        pts = [{"name": r["name"], "type": r["type"], "address": r["address"], "line": r["line"],
                "direction": r["direction"]} for r in pv["rows"] if not r["error"] and r["name"]]
        iss = check_points(rk, pts, addressing, lang="zh") if not pv.get("fatal") else []
        by = {}
        for it in iss:
            by.setdefault(it["line"], []).append(it["msg"])
        for r in pv["rows"]:
            r["hw"] = by.get(r["line"], [])
        pv["hw"] = {"warnings": len(iss), "issues": iss}
    return pv


def _type_warn(row):
    """型別不是標準 IEC 型別:多半是打錯字(INTT);也可能是程式另外定義的 TYPE,所以只提醒、不擋。"""
    t = re.split(r"[\[(]", row["type"], maxsplit=1)[0].strip()
    m = re.match(r"ARRAY\s*\[.*\]\s*OF\s+(\w+)", row["type"])
    t = m[1] if m else t
    known = set(INT_RANGES) | SCALAR_TYPES | set(FB_TYPES) | {"TIME_OF_DAY", "DATE_AND_TIME", "ARRAY"}
    return None if t in known else f"型別 {row['type']} 不是標準 IEC 型別(BOOL、INT、REAL、TIME…);打錯字請修正,自訂型別要在程式裡定義 TYPE"


def _preview(text):
    rows, seen = [], {}
    try:
        for i, r in _numbered(reader := tag_reader(text)):
            extra = r.pop(None, None)
            row_raw = {k: v for k, v in r.items() if k is not None}
            r = {(k or "").strip().lower(): (v or "").strip() if isinstance(v, str) else "" for k, v in r.items()}
            if not any(r.values()):
                continue
            d = (r.get("direction") or "VAR").upper()
            row = {"line": i, "name": r.get("name", ""), "type": (r.get("type") or "").upper(),
                   "direction": d, "section": SECTIONS.get(d, ""), "init": r.get("init", ""),
                   "comment": r.get("comment", ""), "error": None, **{c: r.get(c, "") for c in POLARITY_COLS}}
            row["address"], aerr = _address(r, d)
            perr = _polarity_error(r)
            if row["address"] and not aerr:
                row["section"] = "VAR"
            if extra:
                row["error"] = _extra_msg(i, reader.fieldnames, row_raw, extra, zh=True)
            elif not row["name"]:
                row["error"] = "缺少 name"
            elif not IDENT.match(row["name"]):
                row["error"] = f"name {row['name']!r} 不是合法識別字"
            elif row["name"].lower() in seen:
                row["error"] = f"與第 {seen[row['name'].lower()]} 行名稱重複"
            elif d not in SECTIONS:
                row["error"] = f"direction {d!r} 應為 IN / OUT / INOUT / VAR / CONST / RETAIN"
            elif not row["type"]:
                row["error"] = "缺少 type"
            elif aerr:
                row["error"] = aerr
            elif perr:
                row["error"] = perr
            if row["name"]:
                seen.setdefault(row["name"].lower(), i)
            if not row["error"] and row["name"].upper() in KEYWORDS:
                row["error"] = f"name {row['name']!r} 是 ST 保留字,請改名"
            row["warn"] = None if row["error"] else _type_warn(row) or _safety_warn(row)
            row["note"] = polarity_note(row)  # E16b:預覽的「說明」欄一併顯示接線極性(與產生的 VAR 註解同一寫法)
            rows.append(row)
    except (csv.Error, STError) as e:
        return {"rows": rows, "errors": len([r for r in rows if r["error"]]) + 1, "fatal": str(e) if isinstance(e, STError) else f"CSV 格式錯誤:{e}",
                "warnings": len([r for r in rows if r.get("warn")])}
    return {"rows": rows, "errors": len([r for r in rows if r["error"]]), "fatal": None,
            "warnings": len([r for r in rows if r.get("warn")])}


def _safety_warn(row):
    """U13:安全相關的 BOOL 輸入點初值為 TRUE(斷線/漏接會被當成「正常」)→ 預覽提醒(不阻擋產生)。"""
    is_in = row["direction"] == "IN" or (row.get("address") or "").startswith("%I")
    if is_in and row["type"] == "BOOL" and row["init"].upper() == "TRUE" and is_safety_name(row["name"]):
        return "安全相關輸入預設 TRUE:斷線或未接線時會被當成「正常/允許」,建議初值改 FALSE(斷線即安全)"
    return None


def validate_tags(text):
    """U2:點位表有預覽會標示的錯誤(欄位數、重複名稱、非法識別字、方向/位址…)時丟出 STError,
    列出每一處(行號 + 原因),供產生 ST 前把關:錯的點位表送給 LLM 只會讓產生結果跟著錯。"""
    pv = preview_tags(text)
    bad = [f"line {r['line']}: {r['error']}" for r in pv["rows"] if r["error"]]
    if pv.get("fatal"):
        bad.append(pv["fatal"])
    if bad:
        raise STError(f"tag table has {len(bad)} error(s), fix it before generating — 點位表有錯誤,請先修正再產生:\n  "
                      + "\n  ".join(bad))
