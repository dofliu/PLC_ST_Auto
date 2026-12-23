"""CSV 點位表 → ST 變數宣告。欄位: name,type,direction,init,comment,address(選用)

direction:IN / OUT / INOUT / VAR,另有 CONST(VAR CONSTANT)、RETAIN(VAR RETAIN)。
address(或 addr / 位址)填 IEC 直接位址(%IX0.0、%QW2…)時,變數宣告為 `name AT 位址 : 型別`,
放在 VAR 區段(IEC 規定),輸入/輸出角色由 %I / %Q 決定。"""
import csv
import io
import re

from .interpreter import STError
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


def parse_tags(text):
    rows = []
    reader = csv.DictReader(io.StringIO(text))
    for i, r in enumerate(reader, start=2):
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
                line += f" (* {r['comment'].replace('*)', '* )')} *)"
            out.append(line)
        out.append("END_VAR")
    return "\n".join(out) + "\n"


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


def _preview(text):
    rows, seen = [], {}
    try:
        reader = csv.DictReader(io.StringIO(text))
        for i, r in enumerate(reader, start=2):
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
            row["warn"] = None if row["error"] else _safety_warn(row)
            row["note"] = polarity_note(row)  # E16b:預覽的「說明」欄一併顯示接線極性(與產生的 VAR 註解同一寫法)
            rows.append(row)
    except csv.Error as e:
        return {"rows": rows, "errors": len([r for r in rows if r["error"]]) + 1, "fatal": f"CSV 格式錯誤:{e}",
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
