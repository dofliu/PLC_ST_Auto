"""E10(U7):現場電氣 / 接線假設檢核 —— 從程式註解抽出「程式依賴的現場條件」清單。

程式常隱含接線前提(停止鈕 NO / NC、急停迴路、換相死區、感測器極性…),寫錯不會被靜態檢查或模擬抓到,
只能到現場確認。本模組把註解中的假設抽成清單,供 Web UI「⚠️ 現場電氣 / 接線假設確認」卡逐項勾選、
`plc-st assumptions` 列出,以及匯出時把檔頭的假設帶進輸出檔(export._carry_assumptions)。

認得的寫法(英文不分大小寫;LLM 依 system prompt 以第一種格式列在檔頭):

    (* ASSUMPTIONS:
       - Stop push button is wired NC: stop = FALSE while pressed.
       - E-stop is cut by a safety relay; I_EStopOk = TRUE when healthy.
    *)
    (* Assumption: motor contactor has no feedback contact *)     單行
    // ASSUME conveyor speed sensor is PNP                         // 單行;動詞開頭(Assume…)保留整句
    (* 現場假設:
       - 停止按鈕為常閉(NC)接線 *)                                 中文標題須接冒號或單獨一行
    // Assumptions:                                                連續的單行註解視為同一段
    // - start is NO

檔頭說明區塊中間的 `Assumptions:` / `現場假設:` 小節也會抽出(到空白行、另一個 `標籤:` 或非項目行為止)。
規則:標題後同一行的文字算一項;項目符號(- * • · 1. 1) (1) a))各開始一項,縮排比符號深的下一行接在
同一項後面;沒有項目符號時每個非空行一項(空行結束)。重複的項目只列一次。

勾選記憶(依程式記住):`logic` 為去掉註解與空白、識別字轉大寫後的 token 雜湊 → 只改註解或排版不會清掉勾選,
程式邏輯改變就要全部重新確認;每項的 `key` = 雜湊(logic + 項目文字),假設文字改變的那一項要重新確認。"""
import hashlib
import re

from .lexer import _TOKEN, STError, scan

_EN = r"(?P<en>assumptions?|assumed|assumes|assume)\b"
_ZH = r"(?P<zh>(?:現場|接線|配線|電氣|安全|硬體|設備|場域)?(?:假設|假定|前提)(?:條件|事項|清單|項目)?)"
_HEAD = re.compile(rf"^[\[【<]?[ \t]*(?:{_EN}|{_ZH})[ \t]*[\]】>]?[ \t]*"
                   r"(?P<qual>[(（][^)）\n]{0,80}[)）])?[ \t]*(?P<sep>[:：]|-(?=\s)|—|–|=)?[ \t]*", re.I)
_VERB = {"assume", "assumes", "assumed"}
_DECOR = re.compile(r"^[\s=*\-#~_+.]*$")             # 只有裝飾字元(==== / ---- / ****)的行視為空行
_EDGE = re.compile(r"^[\s=#~*_]+|[\s=#~*_]+$")        # 標題前後的裝飾(== ASSUMPTIONS ==、**Assumptions:**)
_BULLET = re.compile(r"^(?:[-*•·+▪●○◦>]|\d{1,2}[.)、]|[(（]\d{1,2}[)）]|[a-zA-Z][.)](?=\s)|[①-⑳])[ \t]*"
                     r"(?:\[[ xX✓✔]?\][ \t]*)?")
_LABEL = re.compile(r"^[^\s\-*•·:：(（][^:：]{0,30}[:：]\s*$")  # 另一個小節標題(Inputs: / 版本:)→ 假設小節結束
MAX_TEXT = 400


def _indent(s):
    return len(s) - len(s.lstrip(" \t")) + 3 * s[:len(s) - len(s.lstrip(" \t"))].count("\t")


def _comments(src):
    """原始碼中的註解:[{start, end, line, last, kind, text, alone}],與 lexer 同一套 token 規則
    (字串內的 `(*`、`//` 不算註解);無法辨識的字元略過(抽取假設不因語法錯誤失敗)。
    alone:註解所在的每一行都沒有程式碼或其他註解(可與相鄰的單行註解合併成一段)。"""
    out, busy, pos, line = [], {}, 0, 1
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m:
            pos += 1
            continue
        kind, text = m.lastgroup, m.group()
        n = text.count("\n")
        if kind in ("bcomment", "lcomment"):
            out.append({"start": m.start(), "end": m.end(), "line": line, "last": line + n, "kind": kind, "text": text})
        if kind != "ws":
            for k in range(line, line + n + 1):
                busy[k] = busy.get(k, 0) + 1
        line += n
        pos = m.end()
    for c in out:
        c["alone"] = c["line"] == c["last"] and busy.get(c["line"]) == 1
    return out


def _lines(c, cid=0):
    """註解內容的 [(行號, 文字, 註解編號, 是否 // 註解)](去掉 `(*` `*)` `//`)。"""
    line = c["kind"] == "lcomment"
    body = c["text"][2:] if line else c["text"][2:-2]
    rows = [(c["line"] + k, p.rstrip()) for k, p in enumerate(body.split("\n"))]
    rest = [t for _, t in rows[1:] if t.strip()]
    if rest and all(t.lstrip().startswith("*") for t in rest):  # JavaDoc 式左側 * 欄:去掉
        rows = rows[:1] + [(ln, re.sub(r"^(\s*)\*\s?", r"\1", t)) for ln, t in rows[1:]]
    return [(ln, t, cid, line) for ln, t in rows]


def _groups(src):
    """相鄰的單行註解(各自獨佔一行)合併成一段;其他註解各自一段。回傳 [(註解起點, rows)]。"""
    out, run = [], None
    for k, c in enumerate(_comments(src)):
        if c["alone"] and run and run["last"] == c["line"] - 1:
            run["rows"] += _lines(c, k)
            run["last"] = c["line"]
            continue
        run = {"start": c["start"], "rows": _lines(c, k), "last": c["last"]} if c["alone"] else None
        out.append(run or (c["start"], _lines(c, k)))
    return [(g["start"], g["rows"]) if isinstance(g, dict) else g for g in out]


def _header(raw):
    """註解行是否為假設標題 → (同一行的項目文字 or '') ;不是則 None。"""
    s = _EDGE.sub("", raw)
    m = _HEAD.match(s)
    if not m:
        return None
    rest = s[m.end():].strip()
    if m.group("zh"):
        return rest if (m.group("sep") or not rest) else None  # 中文「假設」也當「如果」用:須接冒號或單獨一行
    if not m.group("sep") and rest:
        # 「Assume the valve is closed」「Assumed …」:動詞開頭的句子保留整句;名詞標題後直接接文字也保留整句
        return s.strip()
    return rest


def _parse(rows):
    """一段註解的 rows → 假設項目 [(行號, 文字)]。"""
    items, i = [], 0
    while i < len(rows):
        ln, raw, cid, _ = rows[i]
        rest = _header(raw)
        i += 1
        if rest is None:
            continue
        mode, cur, gap = None, None, False
        if rest:
            cur = [ln, [rest], _indent(raw)]
            items.append(cur)
            mode = "inline"
        while i < len(rows):
            ln2, raw2, cid2, lc2 = rows[i]
            if _DECOR.match(raw2):
                gap = True
                i += 1
                continue
            if _header(raw2) is not None:
                break  # 下一個假設小節:交給外層迴圈
            body = raw2.strip()
            b = _BULLET.match(body)
            if b and body[b.end():].strip():
                cur = [ln2, [body[b.end():].strip()], _indent(raw2)]
                items.append(cur)
                mode, gap = "bullet", False
                i += 1
                continue
            if _LABEL.match(body):
                break
            if mode == "bullet":
                if gap or _indent(raw2) <= cur[2]:
                    break  # 項目清單之後的一般文字:小節結束
                cur[1].append(body)
            elif mode == "inline":
                # 標題同一行的句子換行接續:同一個註解內,或連續 // 註解且縮排較深;
                # 另一個 (* *) 註解是獨立的一句(例:VAR 區內的 (* 假設:… *) 下一行 (* 物理 I/O *))
                if gap or (cid2 != cid and not (lc2 and _indent(raw2) > cur[2])):
                    break
                cur[1].append(body)
            elif mode == "plain" and gap:
                break
            else:
                cur = [ln2, [body], _indent(raw2)]
                items.append(cur)
                mode = "plain"
            gap = False
            i += 1
    return [(ln, _join(parts)) for ln, parts, _ in items]


def _join(parts):
    """續行接回同一項:中日韓文字或全形標點相接時不加空白(「開關,」+「在抵達」→「開關,在抵達」)。"""
    out = parts[0]
    for p in parts[1:]:
        out += p if ord(out[-1]) > 0x2E7F or ord(p[0]) > 0x2E7F else " " + p
    return out


def _clean(text):
    t = re.sub(r"\s+", " ", text).strip()
    t = re.sub(r"[\s=#~*_]+$", "", t).strip()
    return t if len(t) <= MAX_TEXT else t[:MAX_TEXT - 1] + "…"


def _norm(text):
    return re.sub(r"\s+", " ", text).strip().casefold()


def logic_hash(src):
    """程式邏輯雜湊:token(不含註解與空白;識別字、關鍵字轉大寫)的 SHA-1 前 16 碼。
    無法 tokenize 時退回「去掉註解、壓縮空白」後的文字。"""
    try:
        toks = [t.upper() if k in ("id", "kw") else t for k, t, _, _ in scan(src)]
        basis = "\x00".join(toks)
    except STError:
        basis = re.sub(r"\s+", " ", re.sub(r"\(\*.*?\*\)|//[^\n]*", " ", src, flags=re.S)).strip()
    return hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]


def extract(src):
    """→ [{text, line, pos}],依出現順序、去除重複;pos 為所在註解(段)的起點(匯出判斷是否在 POU 本體內)。"""
    out, seen = [], set()
    for pos, rows in _groups(src):
        for ln, text in _parse(rows):
            t = _clean(text)
            k = _norm(t)
            if not t or k in seen:
                continue
            seen.add(k)
            out.append({"text": t, "line": ln, "pos": pos})
    return out


def summary(src):
    """Web API / CLI:{items: [{text, line, key}], logic, count}。key 用於「依程式記住勾選」。"""
    logic = logic_hash(src)
    items = [{"text": x["text"], "line": x["line"],
              "key": hashlib.sha1(f"{logic}\n{_norm(x['text'])}".encode("utf-8")).hexdigest()[:16]}
             for x in extract(src)]
    return {"items": items, "logic": logic, "count": len(items)}


def comment_block(texts, header="ASSUMPTIONS (field wiring / electrical; confirm on site before commissioning):"):
    """假設清單 → 一段 `(* … *)` 註解(項目內的 `(*` `*)` 拆開,避免提早結束註解)。"""
    safe = [t.replace("(*", "( *").replace("*)", "* )") for t in texts]
    return "(* " + header + "\n" + "".join(f"   - {t}\n" for t in safe) + "*)"


def has_header(comment_text):
    """單一註解(含 `(*` `*)` 或 `//`)是否含假設標題(llm.extract_st 判斷 PROGRAM 前的註解要不要保留)。"""
    kind = "bcomment" if comment_text.startswith("(*") else "lcomment"
    rows = _lines({"text": comment_text, "kind": kind, "line": 1})
    return any(_header(t) is not None for _, t, _, _ in rows)
