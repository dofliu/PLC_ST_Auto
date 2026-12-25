"""E8a(U17)多 POU 工作區:把程式拆成多個 POU(FUNCTION_BLOCK / FUNCTION / TYPE / PROGRAM)逐一產生、逐一驗證再組裝。

- `split(src)`:依頂層關鍵字切出每個 POU(含前置註解),`merge(sources)`:多個檔案 / 片段合併成一份原始碼;
  `normalize(src)`:依相依關係重排(被呼叫的 FB / FUNCTION / TYPE 在前、PROGRAM 最後),原本順序已正確時**原文不變**。
- `interface(src, name)`:FB / FUNCTION 的介面(標頭 + VAR_INPUT / VAR_OUTPUT / VAR_IN_OUT 原文,不含內部變數與本體),
  組裝主程式時放進 prompt,LLM 只需宣告實例並呼叫,不得重寫已驗證的 FB。
- `harness(src, name)`:FB / FUNCTION 的單元測試外殼(自動產生 `PROGRAM Test_<name>`:FB 的輸入 / 輸出同名成為程式的
  輸入 / 輸出、每週期呼叫一次),情境腳本直接用 FB 的參數名稱 set / expect;FB 原始碼行號不變。
- `generate_pou` / `generate_workspace`:依計畫逐一呼叫 LLM 產生 POU(每個 POU 各自 check + 選用單元情境,error 回饋修正),
  已驗證的 POU 以介面提供給後續 POU,最後合併成一份可 check / 模擬 / 匯出的原始碼。

工作區 JSON(CLI `plc-st workspace`):
{"profile": "siemens-s7-1200", "tags": "points.csv", "max_rounds": 3,
 "pous": [{"kind": "fb", "name": "FB_Valve", "file": "fb_valve.st", "scenario": "fb_valve.unit.json"},
          {"kind": "fb", "name": "FB_Pump", "requirement": "…", "scenario": {...}},
          {"kind": "program", "name": "Main", "requirement": "@main.txt", "scenario": "main.scenario.json"}]}
每個 POU 給 `file` / `code`(既有程式,只驗證不呼叫 LLM)或 `requirement`(LLM 產生;`@檔案` 讀檔);路徑相對於 JSON 檔
(`tags_csv` 可直接放點位表內容)。
E14:頂層 `"spec": "plant.spec.json"`(控制規格,見 plc_st.spec)→ POU 的 `"unit"`(或與單元同名)對應的單元規格
放進該 POU 的 prompt(CONTROL SPECIFICATION 區段),單元情境另加規格互鎖產生的逐週期不變式。
"""
import json
import os
import re

from .lexer import KEYWORDS, STError, scan
from .textio import read_text

_START = {"TYPE": ("type", "END_TYPE"), "VAR_GLOBAL": ("global", "END_VAR"), "FUNCTION": ("function", "END_FUNCTION"),
          "FUNCTION_BLOCK": ("fb", "END_FUNCTION_BLOCK"), "PROGRAM": ("program", "END_PROGRAM")}
KIND_WORD = {"fb": "FUNCTION_BLOCK", "function": "FUNCTION", "program": "PROGRAM", "type": "TYPE", "global": "VAR_GLOBAL"}
_KIND_ALIAS = {"fb": "fb", "function_block": "fb", "function": "function", "fc": "function", "program": "program",
               "prog": "program", "type": "type"}
_IFACE = ("VAR_INPUT", "VAR_OUTPUT", "VAR_IN_OUT")


def _line(src, pos):
    return src.count("\n", 0, pos) + 1


def kind_of(text):
    """`fb` / `FUNCTION_BLOCK` / `function` / `program` / `type` → fb | function | program | type。"""
    k = _KIND_ALIAS.get(str(text or "").strip().lower())
    if not k:
        raise STError(f"unknown POU kind {text!r}; use fb, function, program or type")
    return k


def split(src):
    """→ [{kind, name, names, text, start, end, head, line}](依原始順序)。
    kind:type | global | function | fb | program;name 為 POU 名稱(TYPE / VAR_GLOBAL 為 None);
    names 為這段定義的名稱(TYPE 區塊可定義多個型別);text = src[start:end],含前置註解 / 空白,
    最後一段另含檔尾的註解;head 為 POU 關鍵字的位置。POU 之外出現敘述時丟 STError。"""
    toks = scan(src)
    out, i, prev = [], 0, 0
    while i < len(toks):
        kind, text, a, _ = toks[i]
        up = text.upper()
        if kind != "kw" or up not in _START:
            raise STError(f"line {_line(src, a)}: {text!r} is outside any POU "
                          "(expected TYPE / VAR_GLOBAL / FUNCTION / FUNCTION_BLOCK / PROGRAM)")
        k, end_kw = _START[up]
        j = i + 1
        while j < len(toks) and not (toks[j][0] == "kw" and toks[j][1].upper() == end_kw):
            j += 1
        if j == len(toks):
            raise STError(f"line {_line(src, a)}: {up} without {end_kw}")
        end = toks[j][3]
        if j + 1 < len(toks) and toks[j + 1][1] == ";":  # `END_TYPE;` 等多寫的分號併入本段
            j, end = j + 1, toks[j + 1][3]
        name = None
        if k in ("function", "fb", "program") and toks[i + 1][0] == "id":
            name = toks[i + 1][1]
        names = [name] if name else (_type_names(toks[i + 1:j]) if k == "type" else [])
        out.append({"kind": k, "name": name, "names": names, "start": prev, "end": end, "head": a,
                    "line": _line(src, a), "toks": toks[i:j + 1]})
        prev, i = end, j + 1
    if out:
        out[-1]["end"] = len(src)
    for c in out:
        c["text"] = src[c["start"]:c["end"]]
    return out


def _type_names(toks):
    """TYPE 區塊內頂層定義的型別名稱(`A : STRUCT … END_STRUCT; E : (X, Y);`)。"""
    names, depth, prev = [], 0, ";"
    for n, (kind, text, _, _) in enumerate(toks):
        up = text.upper()
        if depth == 0 and kind == "id" and prev == ";" and n + 1 < len(toks) and toks[n + 1][1] == ":":
            names.append(text)
        if up == "STRUCT" or text == "(":
            depth += 1
        elif up == "END_STRUCT" or text == ")":
            depth -= 1
        if depth == 0:
            prev = text
    return names


_VAR_KW = ("VAR", "VAR_INPUT", "VAR_OUTPUT", "VAR_IN_OUT", "VAR_TEMP", "VAR_EXTERNAL", "VAR_GLOBAL")


def _decl_names(toks):
    """VAR… / STRUCT 區塊內宣告的名稱(每個宣告冒號前的識別字,含 `a, b : INT`)。"""
    out, end_kw, start, depth = set(), None, False, 0
    for kind, text, _, _ in toks:
        up = text.upper()
        if end_kw is None:
            if kind == "kw" and (up in _VAR_KW or up == "STRUCT"):
                end_kw, start, depth = ("END_STRUCT" if up == "STRUCT" else "END_VAR"), True, 0
            continue
        if kind == "kw" and up == end_kw:
            end_kw = None
        elif text in ("(", "["):
            depth += 1
        elif text in (")", "]"):
            depth -= 1
        elif depth == 0 and text == ";":
            start = True
        elif depth == 0 and text == ":":
            start = False
        elif start and kind == "id":
            out.add(text.lower())
    return out


def _refs(chunk):
    """這段定義引用的其他名稱(型別、FB、FUNCTION)。排除自己的名稱、區域宣告的變數與 STRUCT 欄位、成員存取 `x.name`、
    呼叫的具名參數 `name :=` / `name =>` —— 區域變數與其他 POU 同名時不算相依(原本會形成假循環,normalize 無法重排)。"""
    toks, refs, depth = chunk["toks"], set(), 0
    for k, (kind, text, _, _) in enumerate(toks):
        if text == "(":
            depth += 1
        elif text == ")":
            depth -= 1
        if kind != "id" or (k and toks[k - 1][1] == "."):
            continue
        if depth > 0 and k + 1 < len(toks) and toks[k + 1][1] in (":=", "=>"):
            continue
        refs.add(text.lower())
    return refs - {n.lower() for n in chunk["names"]} - _decl_names(toks)


def order(chunks):
    """穩定的相依排序:每次取原始順序中第一個「引用到的名稱都已輸出」的區塊;PROGRAM 一定最後。
    原本順序已正確時回傳相同順序;循環相依(IEC 不允許遞迴)時保留原順序。"""
    remaining, out = list(chunks), []
    while remaining:
        pick = remaining[0]
        for c in remaining:
            others = [o for o in remaining if o is not c]
            provided = {n.lower() for o in others for n in o["names"]}
            if c["kind"] == "program" and any(o["kind"] != "program" for o in others):
                continue
            if not (_refs(c) & provided):
                pick = c
                break
        remaining.remove(pick)
        out.append(pick)
    return out


def _join(chunks):
    parts = []
    for c in chunks:
        t = c["text"]
        if parts and not parts[-1].endswith("\n"):
            parts[-1] += "\n"
        if parts and not t.startswith("\n"):
            t = "\n" + t
        parts.append(t)
    s = "".join(parts)
    return s if s.endswith("\n") else s + "\n"


def normalize(src):
    """依相依順序重排 POU(匯出用:TIA 等平台要求被呼叫的區塊先定義);順序已正確或無法切分時原文不變。"""
    try:
        chunks = split(src)
    except STError:
        return src
    ordered = order(chunks)
    if all(a is b for a, b in zip(ordered, chunks)):
        return src
    for c in ordered:
        c["text"] = c["text"].strip("\n") + "\n"
    return _join(ordered).lstrip("\n")


def merge(sources):
    """sources:[(標籤, 原始碼)] 或原始碼字串清單 → 合併並依相依排序後的一份原始碼。
    同名 POU / 型別定義在兩處、超過一個 PROGRAM 時丟 STError(訊息含標籤)。"""
    seen, chunks, progs = {}, [], []
    for n, item in enumerate(sources):
        label, text = item if isinstance(item, (tuple, list)) else (f"source {n + 1}", item)
        try:
            parts = split(text)
        except STError as e:
            raise STError(f"{label}: {e}") from None
        for c in parts:
            c["text"] = c["text"].strip("\n") + "\n"
            if c["kind"] == "program":
                progs.append((c["name"] or "Main", label))
            for nm in c["names"]:
                key = nm.lower()
                if key in seen:
                    raise STError(f"{nm} is defined in both {seen[key]} and {label}")
                seen[key] = label
            chunks.append(c)
    if len(progs) > 1:
        raise STError("only one PROGRAM can be merged, found " + ", ".join(f"{p} ({lb})" for p, lb in progs)
                      + "; call the other logic as FUNCTION_BLOCK instances from one PROGRAM")
    if not chunks:
        raise STError("nothing to merge: no POU found")
    rank = {"type": 0, "global": 1, "function": 2, "fb": 2, "program": 3}
    chunks.sort(key=lambda c: rank[c["kind"]])  # 新檔案的版面:TYPE → VAR_GLOBAL → FB / FUNCTION(相依排序)→ PROGRAM
    return _join(order(chunks)).lstrip("\n")


def find(src, name, kinds=("fb", "function")):
    for c in split(src):
        if c["kind"] in kinds and c["name"] and c["name"].lower() == name.lower():
            return c
    what = " / ".join(KIND_WORD[k] for k in kinds)
    raise STError(f"no {what} named {name} in the source")


def _blocks(src, chunk, sections=_IFACE):
    """區塊內 VAR_xxx … END_VAR 的 [(區段關鍵字, 標頭結束位置, 內容起點, END_VAR 起點, END_VAR 結束位置, 區段起點)]。"""
    toks, out, k = chunk["toks"], [], 0
    while k < len(toks):
        kind, text, a, b = toks[k]
        up = text.upper()
        if kind == "kw" and up in ("VAR", "VAR_INPUT", "VAR_OUTPUT", "VAR_IN_OUT", "VAR_TEMP", "VAR_EXTERNAL",
                                   "VAR_GLOBAL"):
            m = k + 1
            while m < len(toks) and toks[m][1].upper() in ("RETAIN", "CONSTANT", "NON_RETAIN", "PERSISTENT"):
                m += 1
            e = m
            while e < len(toks) and toks[e][1].upper() != "END_VAR":
                e += 1
            if e == len(toks):
                break
            if up in sections:
                out.append((up, toks[m - 1][3], toks[m - 1][3], toks[e][2], toks[e][3], a))
            k = e + 1
            continue
        k += 1
    return out


def _const_blocks(src, chunk):
    """區塊內 `VAR CONSTANT … END_VAR` 的 [(原文, 宣告的名稱集合)](依原始順序)。"""
    toks, out, k = chunk["toks"], [], 0
    while k < len(toks):
        if toks[k][0] == "kw" and toks[k][1].upper() in _VAR_KW:
            m = k + 1
            quals = set()
            while m < len(toks) and toks[m][1].upper() in ("RETAIN", "CONSTANT", "NON_RETAIN", "PERSISTENT"):
                quals.add(toks[m][1].upper())
                m += 1
            e = m
            while e < len(toks) and toks[e][1].upper() != "END_VAR":
                e += 1
            if e == len(toks):
                break
            if toks[k][1].upper() == "VAR" and "CONSTANT" in quals:
                out.append((src[toks[k][2]:toks[e][3]], _decl_names(toks[k:e + 1])))
            k = e + 1
            continue
        k += 1
    return out


def _needed_consts(src, chunk, texts):
    """texts(介面宣告原文)用到的 VAR CONSTANT 區段(含常數初值再引用的其他常數區段),依原始順序。"""
    blocks = _const_blocks(src, chunk)
    want = {t[1].lower() for x in texts for t in scan(x) if t[0] == "id"}
    keep, grew = set(), True
    while grew:
        grew = False
        for n, (text, names) in enumerate(blocks):
            if n not in keep and names & want:
                keep.add(n)
                want |= {t[1].lower() for t in scan(text) if t[0] == "id"}
                grew = True
    return [blocks[n][0] for n in sorted(keep)]


def interface(src, name):
    """FB / FUNCTION 的介面原文:前置說明註解 + 標頭 + 介面宣告用到的 VAR CONSTANT 區段(例 `ARRAY[1..N]` 的 N)
    + VAR_INPUT / VAR_OUTPUT / VAR_IN_OUT 區段 + END_xxx。"""
    c = find(src, name)
    doc = src[c["start"]:c["head"]].strip()
    toks = c["toks"]
    hend = toks[1][3]  # FUNCTION_BLOCK Name
    if c["kind"] == "function" and len(toks) > 3 and toks[2][1] == ":":
        hend = toks[3][3]  # FUNCTION Name : TYPE
    lines = ([doc] if doc and re.search(r"\(\*|//", doc) else []) + [" ".join(src[c["head"]:hend].split())]
    iface = [src[a:b].strip("\n") for _, _, _, _, b, a in _blocks(src, c)]
    lines += _needed_consts(src, c, iface) + iface
    lines.append("END_" + KIND_WORD[c["kind"]])
    return "\n".join(lines) + "\n"


def library_view(src):
    """已驗證 POU 給 LLM 看的版本:TYPE / VAR_GLOBAL 原文,FB / FUNCTION 只給介面。"""
    if not src.strip():
        return ""
    parts = []
    for c in split(src):
        if c["kind"] in ("fb", "function"):
            parts.append(interface(src, c["name"]).strip("\n"))
        elif c["kind"] != "program":
            parts.append(src[c["head"]:c["end"]].strip("\n"))
    return "\n\n".join(parts) + "\n"


def _fresh(base, taken):
    n, cand = 0, base
    while cand.lower() in taken:
        n += 1
        cand = f"{base}{n}"
    return cand


def harness(src, name):
    """FB / FUNCTION 的單元測試外殼:原始碼的 PROGRAM 換成同行數的空行(其他 POU 行號不變),
    檔尾加上 `PROGRAM Test_<name>`,FB 的 VAR_INPUT / VAR_OUTPUT 原文(含初值)成為程式的輸入 / 輸出、
    VAR_IN_OUT 成為程式變數,實例 `uut` 每週期以同名參數呼叫一次;FUNCTION 的回傳值放在輸出 `result`。"""
    from .parser import parse
    c = find(src, name)
    text = "".join("\n" * x["text"].count("\n") if x["kind"] == "program" else x["text"] for x in split(src))
    try:
        pou = parse(text)["fbs" if c["kind"] == "fb" else "functions"][c["name"].lower()]
    except STError as e:
        raise STError(f"{c['name']}: {e}") from None
    decls = pou["decls"]
    taken = {d["name"].lower() for d in decls} | {c["name"].lower()}
    content = {"VAR_INPUT": [], "VAR_OUTPUT": [], "VAR_IN_OUT": []}
    for sec, _, s0, s1, _, _ in _blocks(src, c):
        content[sec].append(src[s0:s1].strip("\n"))
    out = [f"\n(* E8a:{KIND_WORD[c['kind']]} {c['name']} 的單元測試外殼(自動產生,不屬於使用者程式) *)",
           f"PROGRAM Test_{c['name']}"]
    # 介面宣告用到的 FB 區域常數(例 `VAR_INPUT a : ARRAY[1..N] OF INT`)也要宣告在外殼程式,否則 unknown variable N
    out += _needed_consts(src, c, [x for v in content.values() for x in v])
    res = None
    if c["kind"] == "function":
        res = _fresh("result", taken)
        taken.add(res.lower())
        content["VAR_OUTPUT"].insert(0, f"  {res} : {pou['type']};")
    inst = _fresh("uut", taken)
    for sec, hdr in (("VAR_INPUT", "VAR_INPUT"), ("VAR_OUTPUT", "VAR_OUTPUT"), ("VAR_IN_OUT", "VAR")):
        body = content[sec] + ([f"  {inst} : {c['name']};"] if sec == "VAR_IN_OUT" and c["kind"] == "fb" else [])
        if body:
            out += [hdr] + body + ["END_VAR"]
    args = []
    for d in decls:
        if d["section"] in ("input", "inout"):
            args.append(f"{d['name']} := {d['name']}")
        elif d["section"] == "output":
            args.append(f"{d['name']} => {d['name']}")
    call = f"{c['name']}({', '.join(args)})" if c["kind"] == "function" else f"{inst}({', '.join(args)})"
    out.append(f"{res} := {call};" if res else f"{call};")
    out.append("END_PROGRAM")
    return text.rstrip("\n") + "\n" + "\n".join(out) + "\n"


def fit_scenario(scenario, src, name):
    """情境不變式中的外殼實例名稱換成 harness 實際使用的名稱(F2f)→ 新的情境(不必改時原樣傳回)。
    規格產生的不變式以 `uut.<內部點位>` 引用 FB 內部,名稱在程式碼還沒有時只能預測(單元名稱本身就叫 uut 時預測為 uut1),
    而外殼的名稱取決於實際的 POU 名稱與宣告 → 原本會是 unknown member uut1.ready。"""
    from .interpreter import INT_RANGES, SCALAR_TYPES
    from .lexer import scan
    from .parser import parse
    from .scenario import _load
    sc = _load(scenario)
    if not isinstance(sc.get("invariants"), list):
        return scenario
    ast = parse(harness(src, name))
    inst = next((d["name"] for d in ast["decls"] if d["type"].lower() == name.lower()), None)
    if inst is None:                                        # FUNCTION:沒有實例
        return scenario
    own = {d["name"].lower() for d in ast["decls"] if d["type"].upper() not in SCALAR_TYPES and d["type"].upper() not in INT_RANGES}  # 真的有成員的名稱

    def fit(text):
        out, pos, prev, toks = [], 0, "", scan(text)
        for k, (tk, t, a, b) in enumerate(toks):
            if tk == "id" and prev != "." and re.fullmatch(r"uut\d*", t, re.I) and t.lower() not in own and k + 1 < len(toks) and toks[k + 1][1] == ".":
                out += [text[pos:a], inst]
                pos = b
            prev = t
        return "".join(out) + text[pos:]

    def one(x):
        if isinstance(x, str):
            return fit(x)
        return dict(x, expr=fit(x["expr"])) if isinstance(x, dict) and isinstance(x.get("expr"), str) else x
    return dict(sc, invariants=[one(x) for x in sc["invariants"]])


def unit_test(src, name, scenario, profile=None, fast=True):
    """以 FB / FUNCTION 的單元測試外殼執行情境(格式同 scenario.py,名稱用 FB 的參數名稱)。"""
    from .coverage import only
    from .scenario import run_scenario_full
    res = run_scenario_full(harness(src, name), fit_scenario(scenario, src, name), profile=profile, fast=fast)
    res["coverage"] = only(res["coverage"], name)
    return res


# ---------------------------------------------------------------- LLM 逐一產生

def _output_rule(kind, name):
    if kind == "program":
        return (f"Output exactly one complete PROGRAM {name} ... END_PROGRAM in a single ```st code block, then nothing else.\n"
                "The verified POUs listed in the request are already implemented and will be added automatically: "
                "declare instances of them and call them, never redefine, copy or rewrite them.")
    word = KIND_WORD[kind]
    return (f"Output exactly one complete {word} {name} ... END_{word} in a single ```st code block, then nothing else.\n"
            f"Write only this {word} (no PROGRAM). It must not use tag-table direct addresses (AT %I / %Q / %M): "
            "all I/O goes through VAR_INPUT / VAR_OUTPUT / VAR_IN_OUT so it can be reused. "
            "Verified POUs listed in the request already exist: call them, never redefine them.")


def pou_prompt(kind, name, requirement, verified="", tags_text="", vendor="iec", context=None, spec_text=None):
    """回傳 (system, user):system 同 llm.system_prompt 但輸出規則改為單一 POU;user 附已驗證 POU 的介面。
    E14:spec_text 為這個 POU 對應單元的控制規格區段(spec_assets.prompt_section),放在需求之前。"""
    from .llm import system_prompt
    parts = []
    if context:
        parts.append("Reference documentation (use only what is documented here):\n" + "\n---\n".join(context))
    lib = library_view(verified)
    if lib:
        parts.append("Verified POUs (already implemented and tested; use them as they are, do NOT redefine them):\n"
                     "```st\n" + lib.strip("\n") + "\n```")
    if kind == "program" and tags_text.strip():
        parts.append("Tag table (declare these exactly):\n" + tags_text.strip())
    if spec_text and spec_text.strip():
        parts.append(spec_text.strip())
    parts.append(f"Requirement for {KIND_WORD[kind]} {name}:\n" + requirement.strip())
    return system_prompt(vendor, output=_output_rule(kind, name)), "\n\n".join(parts)


def _mentions(raw, kind, name):
    """去掉註解後,原文是否出現目標 POU 的標頭(切分失敗時用來判斷是「語法錯誤」還是「根本沒有這個 POU」)。"""
    text = re.sub(r"\(\*[\s\S]*?\*\)|//[^\n]*", " ", raw)
    n = re.escape(name)
    pat = {"fb": rf"\bFUNCTION_BLOCK\s+{n}\b", "function": rf"\bFUNCTION\s+{n}\b",
           "program": r"\bPROGRAM\s+[A-Za-z_]\w*", "type": rf"\bTYPE\b[\s\S]*\b{n}\s*:"}[kind]
    return re.search(pat, text, re.I) is not None


def _select(raw, kind, name, verified):
    """從 LLM 回覆的程式碼取出本次 POU(+ 新的輔助 FB / TYPE),丟掉重寫的已驗證 POU 與多餘的 PROGRAM。
    回傳 (code, notes, missing);notes 為 warning 訊息,missing 為找不到目標 POU 時的 error 訊息。"""
    try:
        chunks = split(raw)
    except STError:
        if not _mentions(raw, kind, name):  # 沒有 POU 標頭(例:只有 VAR + 敘述)—— check 會當成無標頭程式而通過
            return raw, [], (f"the answer must define {KIND_WORD[kind]} {name} ... END_{KIND_WORD[kind]} "
                             "(no such POU header was found; wrap the code in the requested POU)")
        return raw, [], None  # 有目標 POU 但無法切分 → 原樣交給 check 報語法錯誤
    known = set()
    if verified.strip():
        known = {n.lower() for c in split(verified) for n in c["names"]}
    keep, notes, target = [], [], None
    for c in chunks:
        word = KIND_WORD[c["kind"]] + (f" {c['name']}" if c["name"] else "")
        if any(n.lower() in known for n in c["names"]):
            notes.append(f"the answer redefined verified {word}; the verified version is kept and the redefinition "
                         "was discarded")
            continue
        if c["kind"] == "program" and kind != "program":
            notes.append(f"the answer contained {word}; only {KIND_WORD[kind]} {name} was requested, the PROGRAM "
                         "was discarded")
            continue
        if c["kind"] == kind and (kind == "program" or name.lower() in {n.lower() for n in c["names"]}):
            target = c
        keep.append(c)
    if target is None:
        got = ", ".join(KIND_WORD[c["kind"]] + (" " + ", ".join(c["names"]) if c["names"] else "") for c in chunks) or "nothing"
        return raw, notes, (f"the answer must define {KIND_WORD[kind]} {name} ... END_{KIND_WORD[kind]} "
                            f"(it contained: {got})")
    for c in keep:
        c["text"] = c["text"].strip("\n") + "\n"
    if kind == "program" and target["name"] and target["name"].lower() != name.lower():
        notes.append(f"the answer names the PROGRAM {target['name']}, but the workspace calls it {name}; merged code and exports use {target['name']}")
    return _join(keep).lstrip("\n"), notes, None


def evaluate_pou(code, kind, name, verified="", vendor="iec", scenario=None, notes=(), missing=None, extra_check=None):
    """檢查一個 POU:code 在前、已驗證 POU 接在後面(行號與 code 相同)一起 check;沒有 error 才跑情境
    (FB / FUNCTION 用單元測試外殼)。已驗證 POU 範圍內的 warning 不重複列出,error 標示來源。
    E16b:extra_check(原始碼) → list[Issue](spec_assets.pou_check:與控制規格一致),error 同樣要修正。
    回傳 (issues, scenario_result|None)。"""
    from .checker import Issue, check
    if missing:
        return [Issue("error", 0, missing)] + [Issue("warning", 0, n) for n in notes], None
    n_code = code.count("\n") + (0 if code.endswith("\n") else 1)
    full = code if not verified.strip() else code.rstrip("\n") + "\n" + verified
    issues = []
    for i in check(full, vendor):
        if i.line > n_code:
            if i.severity != "error":
                continue
            i = Issue("error", 0, f"(in the verified POUs, line {i.line - n_code}) {i.msg}")
        issues.append(i)
    issues += [Issue("warning", 0, n) for n in notes]
    if extra_check is not None and not any(i.severity == "error" and i.msg.startswith("syntax") for i in issues):
        issues += [i for i in extra_check(full) if i.line <= n_code]
    result = None
    if scenario is not None and not any(i.severity == "error" for i in issues):
        from .scenario import failures, run_scenario_full
        try:
            result = (run_scenario_full(full, scenario, profile=vendor) if kind == "program"
                      else unit_test(full, name, scenario, profile=vendor))
        except STError as e:
            from .llm import unknown_hint
            issues.append(Issue("error", 0, f"scenario could not run: {e}{unknown_hint(e) if kind == 'program' else ''}"))
        else:
            for f in failures(result["steps"]):
                if "cycle" in f:
                    issues.append(Issue("error", 0, f"scenario step {f['step']}: {f['var']} violated at cycle "
                                                    f"{f['cycle']}"))
                else:
                    issues.append(Issue("error", 0, f"scenario step {f['step']}: {f['var']} expected "
                                                    f"{f['expected']!r} but program produced {f['actual']!r}"))
    return issues, result


def verify_pou(code, kind, name, verified="", vendor="iec", scenario=None, extra_check=None):
    """既有程式碼(不呼叫 LLM)的單一 POU 驗證(CLI 工作區的 `file` / `code`、E8b UI 的「使用既有程式碼」):
    取出目標 POU(重寫已驗證 POU、多餘的 PROGRAM 丟掉並警告;缺少目標 POU 為 error)→ 與已驗證 POU 一起 check
    → 沒有 error 時跑單元(FB / FUNCTION)或整合(PROGRAM)情境。回傳 (code, issues, scenario_result|None)。"""
    kind = kind_of(kind)
    code, notes, missing = _select(code, kind, name, verified)
    notes = [n.replace("the answer", "the given code") for n in notes]
    if missing:
        missing = missing.replace("the answer", "the given code")
    issues, res = evaluate_pou(code, kind, name, verified, vendor, scenario, notes, missing, extra_check)
    return code, issues, res


def generate_pou(provider, kind, name, requirement, verified="", tags_text="", vendor="iec", context=None,
                 max_rounds=3, scenario=None, on_round=None, spec_text=None, extra_check=None):
    """產生單一 POU → check(+ 單元情境)→ error 回饋 LLM 修正,最多 max_rounds 次。
    回傳 (code, issues, rounds, scenario_result);code 只含本次 POU(與 LLM 新增的輔助定義),不含已驗證 POU。"""
    from .llm import build_repair_prompt, extract_st
    kind = kind_of(kind)
    system, user = pou_prompt(kind, name, requirement, verified, tags_text, vendor, context, spec_text)
    if extra_check is None and kind == "program" and tags_text.strip():
        from .tags import check_tags
        extra_check = lambda code: check_tags(tags_text, code)  # noqa: E731

    def attempt(prompt):
        code, notes, missing = _select(extract_st(provider.complete(system, prompt), kind), kind, name, verified)
        issues, res = evaluate_pou(code, kind, name, verified, vendor, scenario, notes, missing, extra_check)
        return code, issues, res

    code, issues, res = attempt(user)
    rounds = 0
    if on_round:
        on_round(rounds, code, issues)
    while rounds < max_rounds and any(i.severity == "error" for i in issues):
        rounds += 1
        errors = [i for i in issues if i.severity == "error"]
        code, issues, res = attempt(build_repair_prompt(user, code, errors, KIND_WORD[kind]))
        if on_round:
            on_round(rounds, code, issues)
    return code, issues, rounds, res


def pou_name_error(name):
    """POU 名稱不能用的原因;可以用 → None。保留字會讓產生的程式無法編譯;與標準型別 / 功能塊同名(例 FUNCTION_BLOCK TON)
    會蓋掉標準功能,其他 POU 的計時器跟著變樣。"""
    from .interpreter import FB_TYPES, INT_RANGES, SCALAR_TYPES
    nm = str(name or "").strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", nm):
        return f"name {nm!r} is not a valid identifier"
    if nm.upper() in KEYWORDS:
        return f"name {nm} is a reserved word"
    if nm.upper() in set(FB_TYPES) | set(INT_RANGES) | SCALAR_TYPES:
        return f"name {nm} is a standard type / function block and would hide it"
    return None


def plan_check(pous):
    """驗證工作區計畫:每項有 kind / name、名稱為識別字且不重複、最多一個 PROGRAM 且在最後、有程式碼或需求。"""
    if not isinstance(pous, list) or not pous:
        raise STError("workspace needs a non-empty \"pous\" list")
    names, out = set(), []
    for n, p in enumerate(pous, 1):
        if not isinstance(p, dict):
            raise STError(f"pous[{n}] must be an object")
        bad = set(p) - {"kind", "name", "requirement", "code", "file", "scenario", "unit"}
        if bad:
            raise STError(f"pous[{n}]: unknown field(s) {', '.join(sorted(bad))}")
        kind = kind_of(p.get("kind"))
        name = str(p.get("name") or ("Main" if kind == "program" else "")).strip()
        if pou_name_error(name):
            raise STError(f"pous[{n}]: {pou_name_error(name)}")
        if name.lower() in names:
            raise STError(f"pous[{n}]: duplicate POU name {name}")
        names.add(name.lower())
        if not (p.get("code") or p.get("requirement")):
            raise STError(f"pous[{n}] {name}: give \"code\" / \"file\" (existing POU) or \"requirement\" (LLM)")
        if kind == "type" and not p.get("code"):
            raise STError(f"pous[{n}] {name}: a TYPE must be given as \"code\" / \"file\" "
                          "(an LLM-generated FB / PROGRAM can define its own TYPE in its answer)")
        if kind == "type" and p.get("scenario") is not None:
            raise STError(f"pous[{n}] {name}: a TYPE has no scenario")
        out.append({**p, "kind": kind, "name": name})
    progs = [i for i, p in enumerate(out) if p["kind"] == "program"]
    if len(progs) > 1:
        raise STError("a workspace can have only one PROGRAM")
    if progs and progs[0] != len(out) - 1:
        raise STError(f"PROGRAM {out[progs[0]]['name']} must be the last POU (it is assembled from the verified POUs)")
    return out


def _order_hint(code, name, plan):
    """驗證未通過的 POU 用到排在後面的 POU → 直接說要調整順序(原本只看到型別未定義)。"""
    from .checker import Issue
    text = re.sub(r"\(\*[\s\S]*?\*\)|//[^\n]*", " ", code)
    k = next(i for i, p in enumerate(plan) if p["name"] == name)
    late = [p["name"] for p in plan[k + 1:] if p["kind"] != "program" and re.search(rf"\b{p['name']}\b", text, re.I)]
    return [Issue("error", 0, f"{name} uses {', '.join(late)}, listed after it in the workspace; list the POUs it uses first")] if late else []


def generate_workspace(provider, pous, tags_text="", vendor="iec", context_for=None, max_rounds=3, on_event=None,
                       spec=None):
    """依計畫逐一產生 / 驗證 POU,全部通過後合併。provider 可為 None(全部 POU 都有 code 時)。
    context_for(requirement) → RAG 片段(選用);on_event(dict) 於每個 POU 開始 / 每輪 / 完成時呼叫。
    E14:spec 為控制規格(spec.load_spec);POU 的 `unit`(或與單元同名 / 單元 pou 欄位相同)對應的單元規格
    加進該 POU 的 prompt,單元情境另加規格互鎖產生的不變式。
    回傳 {"ok", "pous": [...], "code", "issues", "failed"}:有 POU 驗證失敗時停止(ok=False、code=None)。"""
    from .checker import check
    plan = plan_check(pous)
    verified, results = "", []
    units = {}
    if spec is not None:
        from .spec_assets import find_unit, pick_unit
        for p in plan:
            u = pick_unit(spec, p["unit"]) if p.get("unit") else find_unit(spec, p["name"])
            if u:
                units[p["name"]] = u

    def emit(ev):
        if on_event:
            on_event(ev)

    for p in plan:
        kind, name = p["kind"], p["name"]
        emit({"type": "pou_start", "kind": kind, "name": name, "source": "given" if p.get("code") else "llm"})
        scen, spec_text, extra = p.get("scenario"), None, None
        if spec is not None and kind in ("fb", "function", "program"):
            from .spec_assets import merge_invariants, pou_check, prompt_section
            extra = pou_check(spec, name, units[name]["name"] if name in units else None)
            if name in units:
                spec_text = prompt_section(spec, units[name])
                if scen is not None:                    # FB 的單元測試外殼看不到 FB 內部常數 → 不變式中的常數換成數值
                    scen = merge_invariants(scen, spec, units[name], inline=kind != "program")
        if p.get("code"):
            code, issues, res = verify_pou(p["code"], kind, name, verified, vendor, scen, extra)
            rounds, source = 0, "given"
        else:
            if provider is None:
                raise STError(f"{name} needs an LLM provider (it has a requirement but no code)")
            ctx = context_for(p["requirement"]) if context_for else None

            def on_round(n, c, iss, _name=name):
                emit({"type": "pou_round", "name": _name, "round": n, "code": c, "issues": iss})
            code, issues, rounds, res = generate_pou(provider, kind, name, p["requirement"], verified, tags_text,
                                                     vendor, ctx, max_rounds, scen, on_round, spec_text, extra)
            source = "llm"
        if any(i.severity == "error" for i in issues):
            issues = _order_hint(code, name, plan) + issues
        item = {"kind": kind, "name": name, "source": source, "code": code, "issues": issues, "rounds": rounds,
                "scenario": res}
        results.append(item)
        emit({"type": "pou_done", **item})
        if any(i.severity == "error" for i in issues):
            return {"ok": False, "failed": name, "pous": results, "code": None, "issues": issues}
        verified = code if not verified.strip() else merge([("verified", verified), (name, code)])
    final = merge([(r["name"], r["code"]) for r in results])
    if units:                                                       # 同 Web UI 合併:檔頭附每個單元的點位極性與安全責任(E17)
        from .spec_assets import apply_headers
        final = apply_headers(final, spec, units.values())
    return {"ok": True, "failed": None, "pous": results, "code": final, "issues": check(final, vendor)}


def load_workspace(path):
    """讀工作區 JSON:`file` / `@需求檔` / 情境檔 / 點位表路徑相對於 JSON 檔,回傳 (設定 dict, pous)。"""
    base = os.path.dirname(os.path.abspath(path))
    try:
        spec = json.loads(read_text(path))
    except json.JSONDecodeError as e:
        raise STError(f"{path}: invalid JSON: {e}") from None
    if not isinstance(spec, dict):
        raise STError(f"{path}: workspace must be a JSON object with \"pous\"")
    bad = set(spec) - {"profile", "tags", "tags_csv", "max_rounds", "pous", "description", "spec"}
    if bad:
        raise STError(f"{path}: unknown field(s) {', '.join(sorted(bad))}")

    def read(rel):
        return read_text(os.path.join(base, rel))

    pous = []
    for p in spec.get("pous") or []:
        p = dict(p) if isinstance(p, dict) else p
        if isinstance(p, dict):
            if p.get("file"):
                p["code"] = read(p["file"])
            if isinstance(p.get("requirement"), str) and p["requirement"].startswith("@"):
                p["requirement"] = read(p["requirement"][1:])
            if isinstance(p.get("scenario"), str):
                p["scenario"] = read(p["scenario"])
        pous.append(p)
    if spec.get("tags_csv"):  # E16b:點位表內容直接寫在 JSON(plc-st spec workspace 產生的單檔工作區)
        spec["tags_text"] = str(spec["tags_csv"])
    if spec.get("tags"):
        spec["tags_text"] = read(spec["tags"])
    if spec.get("spec"):  # E14:控制規格(路徑相對於工作區 JSON,或直接內嵌)
        from .spec import load_spec
        sp = spec["spec"]
        spec["spec_data"] = load_spec(sp, base_dir=base) if isinstance(sp, dict) else load_spec(os.path.join(base, sp))
    return spec, pous
