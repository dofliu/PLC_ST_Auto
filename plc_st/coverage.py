"""E4(U14)CASE 狀態覆蓋率:情境測試期間記錄每個 CASE 敘述實際走過的標籤與 ELSE,結束後列出未涵蓋的狀態。

實測案例:情境從初始狀態出發 10/10 PASS,卻沒有走過「從 110 啟動 → 40」這條最致命的路徑;
覆蓋率報告讓這類「沒測到的狀態」直接顯示出來(`⚠ 未覆蓋:main 第 12 行 CASE seq:110, 75, ELSE`)。

- 覆蓋項目 = 每個 CASE 的每個標籤(`10, 20:` 算兩項;範圍 `100..199:` 算一項,選擇子落在範圍內任一值即算涵蓋)+ ELSE 分支(有寫才算)。
- 靜態列出程式、FUNCTION_BLOCK、FUNCTION 內所有 CASE(含巢狀,以及從未執行到的分支裡的 CASE)。
- FUNCTION_BLOCK 內的 CASE 以**程式碼**計算:所有實例(含實例陣列每個元素)合併,任一實例走過就算涵蓋。
- 沒有 ELSE 時選擇子出現不屬於任何標籤的值,記在 `unmatched`(不計入覆蓋率,但值得檢查是否漏寫狀態)。
"""

MAX_UNMATCHED = 8


def _fmt(e):
    """標籤 / 選擇子運算式 → 顯示文字(列舉常數顯示 `E_State#RUN`)。"""
    k = e[0]
    if k == "var":
        return e[1]
    if k == "num":
        return str(e[1])
    if k == "neg":
        return "-" + _fmt(e[1])
    if k == "member":
        return f"{_fmt(e[1])}.{e[2]}"
    if k == "index":
        return f"{_fmt(e[1])}[{_fmt(e[2])}]"
    if k == "bin":
        a, b = (f"({_fmt(x)})" if x[0] == "bin" else _fmt(x) for x in (e[2], e[3]))
        return f"{a} {e[1]} {b}"
    if k == "bool":
        return "TRUE" if e[1] else "FALSE"
    if k == "enum":
        return f"{e[1]}#{e[2]}"
    if k == "str":
        return repr(e[1])
    return "…"


def _walk(body, out):
    """依出現順序收集 body 內的 CASE 敘述(含巢狀)。"""
    for s in body:
        k = s[0]
        if k == "case":
            out.append(s)
            for _, arm in s[2]:
                _walk(arm, out)
            _walk(s[3], out)
        elif k == "if":
            for _, b in s[1]:
                _walk(b, out)
            _walk(s[2], out)
        elif k == "for":
            _walk(s[5], out)
        elif k == "while":
            _walk(s[2], out)
        elif k == "repeat":
            _walk(s[1], out)
    return out


def case_sites(ast):
    """[(POU 名稱, 種類 program|fb|function, CASE 敘述)],依 程式 → FUNCTION_BLOCK → FUNCTION 順序。"""
    sites = [(ast.get("name") or "PROGRAM", "program", s) for s in _walk(ast.get("body") or [], [])]
    for kind, key in (("fb", "fbs"), ("function", "functions")):
        for d in (ast.get(key) or {}).values():
            sites += [(d["name"], kind, s) for s in _walk(d.get("body") or [], [])]
    return sites


def record(cov, s, hit, value):
    """虛擬 PLC 執行 CASE 時呼叫:hit = (分支, 標籤) / "else" / None(沒有分支符合且沒有 ELSE)。"""
    rec = cov.get(id(s))
    if rec is None:
        rec = cov[id(s)] = {"hits": {}, "unmatched": []}
    if hit is None:
        if value not in rec["unmatched"] and len(rec["unmatched"]) < MAX_UNMATCHED:
            rec["unmatched"].append(value)
    else:
        rec["hits"][hit] = rec["hits"].get(hit, 0) + 1


def _value_text(v, s, ast):
    """沒有符合標籤的選擇子值:標籤全是同一列舉型別時顯示成員名稱(`E_State#ALARM`),不是成員則註明。"""
    types = {x[1] for labels, _ in s[2] for lo, hi in labels for x in (lo, hi) if x is not None and x[0] == "enum"}
    ed = (ast.get("enums") or {}).get(next(iter(types)).lower()) if len(types) == 1 else None
    if ed is None or isinstance(v, bool) or not isinstance(v, int):
        return v
    for name, x in ed["values"]:
        if x == v:
            return f"{ed['name']}#{name}"
    return f"{v}(不是 {ed['name']} 的成員)"


def report(ast, cov):
    """覆蓋率報告:{"total", "covered", "percent"(無 CASE 時 None), "cases": [...]}。

    每個 case:{pou, kind, line, selector, items:[{label, line, covered, hits}], uncovered:[標籤文字], unmatched:[值]}。"""
    cases, total, covered = [], 0, 0
    for pou, kind, s in case_sites(ast):
        rec = cov.get(id(s)) or {"hits": {}, "unmatched": []}
        ln = s[4] if len(s) > 4 else 0
        arm_lines = s[5] if len(s) > 5 else []
        items = []
        for ai, (labels, _) in enumerate(s[2]):
            for li, (lo, hi) in enumerate(labels):
                n = rec["hits"].get((ai, li), 0)
                items.append({"label": _fmt(lo) if hi is None else f"{_fmt(lo)}..{_fmt(hi)}",
                              "line": arm_lines[ai] if ai < len(arm_lines) else ln, "covered": n > 0, "hits": n})
        if s[3] or (len(s) > 6 and s[6]):
            n = rec["hits"].get("else", 0)
            items.append({"label": "ELSE", "line": (s[6] if len(s) > 6 else 0) or ln, "covered": n > 0, "hits": n})
        total += len(items)
        covered += sum(it["covered"] for it in items)
        cases.append({"pou": pou, "kind": kind, "line": ln, "selector": _fmt(s[1]), "items": items,
                      "uncovered": [it["label"] for it in items if not it["covered"]],
                      "unmatched": [_value_text(v, s, ast) for v in rec["unmatched"]]})
    return {"total": total, "covered": covered,
            "percent": round(covered * 100.0 / total, 1) if total else None, "cases": cases}


def only(rep, pou):
    """只留下一個 POU 的覆蓋率(E17):單元情境只負責受測的 FB,一起載入的其他已驗證 FB 不列入
    (原本工作區第 3 個 FB 會把前面 FB 的 CASE 也算進分母,全走過仍顯示 40%)。"""
    cases = [c for c in rep["cases"] if str(c["pou"]).lower() == str(pou).lower()]
    total = sum(len(c["items"]) for c in cases)
    covered = sum(it["covered"] for c in cases for it in c["items"])
    return {**rep, "total": total, "covered": covered, "percent": round(covered * 100.0 / total, 1) if total else None, "cases": cases}


def summary_lines(rep):
    """CLI / 文字報告用:覆蓋率一行 + 每個有未涵蓋標籤的 CASE 一行。"""
    if not rep["total"]:
        return ["CASE 覆蓋率:程式沒有 CASE 敘述"]
    out = [f"CASE 覆蓋率 {rep['covered']}/{rep['total']} 個標籤({rep['percent']:g}%)"]
    for c in rep["cases"]:
        where = f"{c['pou']} 第 {c['line']} 行 CASE {c['selector']}"
        if c["uncovered"]:
            out.append(f"⚠ 未覆蓋狀態:{where}:{', '.join(c['uncovered'])}")
        if c["unmatched"]:
            out.append(f"⚠ 沒有符合的標籤(無 ELSE,不執行任何分支):{where} = " + ", ".join(map(str, c["unmatched"])))
    return out
