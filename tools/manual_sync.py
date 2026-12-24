"""中英文手冊同步檢查:docs/user_manual.md(中文,唯一來源)↔ docs/user_manual_en.md(完整英譯)。

改了中文手冊卻沒有更新英文時,tests/test_manual_sync.py 會失敗並指出是哪幾節。英文版每個標題(## / ###)的下一行有標記
`<!-- zh:5.3 sha:0123456789 -->`:對應的中文章節編號,與翻譯當時該節中文內容的雜湊(檔頭為 zh:0)。

    python tools/manual_sync.py                  # 檢查,有問題 exit 1,逐項列出原因與修法
    python tools/manual_sync.py --status         # 每一節一列:ok / stale / missing / extra
    python tools/manual_sync.py --stamp 5.3 6.1  # 更新英文內容之後,寫入目前中文章節的雜湊(all = 全部)

除了「中文改了、英文沒改」,也逐節核對翻譯有沒有漏:圖片、程式碼區塊與指令、行內程式碼(旗標、檔名、識別字)、數字、內部連結、
表格列數、殘留的中文(UI 標籤只能放在括號內)。例外要列在 EXCEPTIONS 並寫原因。
"""
import argparse
import hashlib
import os
import re
import sys

import manual_toc

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ZH, EN = manual_toc.MANUAL, manual_toc.MANUAL_EN
MARK = re.compile(r"^<!-- zh:(\d+(?:\.\d+)?) sha:([0-9a-f]{10}|-) -->$")
CJK = re.compile(r"[\u3400-\u9fff\uff00-\uffef\u3000-\u303f]+")
COMMANDS = re.compile(r"^(?:\$ )?((?:plc-st|python|python3|pip|docker|node|npm|git|curl) .*)$")
# (章節, 檢查種類, 內容): 原因 —— 只放翻譯上真的不可能相同的項目
EXCEPTIONS = {
    ("7.3", "number", "1000"): "中文「1,000 萬」= 英文 10,000,000",
    ("8.5", "number", "7.2"): "中文「7.2 萬」= 英文 72,000",
}


class Section:
    def __init__(self, key, level, title):
        self.key, self.level, self.title, self.lines, self.mark = key, level, title, [], None

    @property
    def text(self):
        return "\n".join(x.rstrip() for x in self.lines).strip("\n")

    @property
    def sha(self):
        return hashlib.sha256((self.title + "\n" + self.text).encode("utf-8")).hexdigest()[:10]


def sections(md):
    """[(Section)…]:檔頭為 "0",之後依 ## / ### 的編號(5、5.3);目錄不列入(由 manual_toc 產生)。"""
    out, fence = [Section("0", 1, "")], False
    for line in md.splitlines():
        if line.startswith("```"):
            fence = not fence
        m = None if fence else re.match(r"(#{2,3}) (.+?)\s*$", line)
        if m:
            num = re.match(r"(\d+(?:\.\d+)?)\.? ", m[2])
            key = num[1] if num else ("toc" if m[2] in manual_toc.TOC_TITLES else m[2])
            out.append(Section(key, len(m[1]), m[2]))
            continue
        out[-1].lines.append(line)
    for s in out:
        for k, line in enumerate(s.lines[:4]):  # 英文版:標記在標題的下一行
            m = MARK.match(line.strip())
            if m:
                s.mark = (m[1], m[2])
                del s.lines[k]
                break
        while s.lines and s.lines[-1].strip() in ("", "---"):  # 章末分隔線
            s.lines.pop()
    return [s for s in out if s.key != "toc"]


def split_code(text):
    """(內文, [程式碼區塊…]);程式碼區塊為去掉 ``` 的文字。"""
    prose, blocks, cur = [], [], None
    for line in text.splitlines():
        if line.startswith("```"):
            if cur is None:
                cur = []
            else:
                blocks.append("\n".join(cur))
                cur = None
            continue
        (prose if cur is None else cur).append(line)
    return "\n".join(prose), blocks


def commands(blocks):
    out = []
    for b in blocks:
        for line in b.splitlines():
            m = COMMANDS.match(line.strip())
            if m:
                out.append(re.sub(r"\s+#\s.*$", "", m[1]).strip())
    return out


def inline_codes(prose):
    return [m[2] for m in re.finditer(r"(`+)(.+?)\1", prose)]


def images(prose):
    return re.findall(r"!\[[^\]]*\]\(([^)]+)\)", prose)


def links(prose):
    return re.findall(r"(?<!!)\[[^\]]*\]\(([^)]+)\)", re.sub(r"!\[[^\]]*\]\([^)]+\)", "", prose))


def numbers(text):
    """兩位數以上的數字(去掉千分位);小數保留。逗號只有在千分位的位置才算數字的一部分(「AI4,24 個點位」是 4 與 24)。"""
    return {x for x in (n.replace(",", "") for n in re.findall(r"\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?", text)) if len(x.replace(".", "")) >= 2}


def table_rows(prose):
    return sum(1 for line in prose.splitlines() if line.lstrip().startswith("|") and not re.fullmatch(r"\s*\|[\s:|-]+\|\s*", line))


def leftover_cjk(prose):
    """去掉行內程式碼、連結網址、括號內的 UI 標籤後還剩下的中文。"""
    t = re.sub(r"(`+).+?\1", "", prose)
    t = re.sub(r"\]\([^)]*\)", "]", t)
    for _ in range(3):
        t = re.sub(r"\([^()]*\)", "", t)
    return CJK.findall(t)


def anchor_map(md):
    """錨點 → 章節編號。"""
    out, seen = {}, {}
    for _, text in manual_toc.headings(md):
        s = manual_toc.slug(text)
        n = seen.get(s, 0)
        seen[s] = n + 1
        num = re.match(r"(\d+(?:\.\d+)?)\.? ", text)
        out[s if n == 0 else f"{s}-{n}"] = num[1] if num else text
    return out


def compare(zh_md, en_md, docs_dir=None):
    """回傳 (status, issues):status = [(章節, ok|stale|missing|extra)],issues = [(章節, 種類, 說明)]。"""
    zs, es = sections(zh_md), sections(en_md)
    issues, status = [], []

    def add(key, kind, msg, token=""):
        if (key, kind, token) not in EXCEPTIONS:
            issues.append((key, kind, msg))

    zkeys, ekeys = [s.key for s in zs], [s.key for s in es]
    by = {s.key: s for s in es}
    for s in es:
        if s.key not in zkeys:
            status.append((s.key, "extra"))
            add(s.key, "extra", f"英文版多出「{s.title}」,中文版沒有這一節")
    common = [k for k in zkeys if k in by]
    if [k for k in ekeys if k in zkeys] != common:
        add("0", "order", "章節順序與中文版不同")
    za, ea = anchor_map(zh_md), anchor_map(en_md)
    for z in zs:
        e = by.get(z.key)
        if e is None:
            status.append((z.key, "missing"))
            add(z.key, "missing", f"英文版缺少這一節(中文:「{z.title}」)")
            continue
        if e.level != z.level:
            add(z.key, "level", "標題層級與中文版不同")
        if e.mark is None or e.mark[0] != z.key:
            status.append((z.key, "stale"))
            add(z.key, "mark", f"標題下一行要有 <!-- zh:{z.key} sha:{z.sha} -->")
        elif e.mark[1] != z.sha:
            status.append((z.key, "stale"))
            add(z.key, "stale", f"中文版已改變:請更新英文內容,再執行 python tools/manual_sync.py --stamp {z.key}")
        else:
            status.append((z.key, "ok"))
        zp, zb = split_code(z.text)
        ep, eb = split_code(e.text)
        if images(zp) != images(ep):
            add(z.key, "image", f"圖片不同:中文 {images(zp)} / 英文 {images(ep)}")
        for img in images(ep) if docs_dir else ():
            if not os.path.exists(os.path.join(docs_dir, img)):
                add(z.key, "image", f"圖片不存在:{img}")
        if len(zb) != len(eb):
            add(z.key, "code", f"程式碼區塊數不同:中文 {len(zb)} / 英文 {len(eb)}")
        elif commands(zb) != commands(eb):
            diff = [f"{a} ≠ {b}" for a, b in zip(commands(zb) + [""] * 9, commands(eb) + [""] * 9) if a != b][:2]
            add(z.key, "command", f"指令不同:{'; '.join(diff)}")
        for c in dict.fromkeys(inline_codes(zp)):
            if c.isascii() and c not in e.text:
                add(z.key, "token", f"英文版沒有 `{c}`", c)
        for n in sorted(numbers(re.sub(r"\]\([^)]*\)", "]", re.sub(r"(`+).+?\1", "", zp))) - numbers(e.text)):
            add(z.key, "number", f"英文版沒有數字 {n}", n)
        zl = {za.get(x[1:], x) if x.startswith("#") else x for x in links(zp)}
        el = {ea.get(x[1:], x) if x.startswith("#") else x for x in links(ep)}
        fix = lambda s: {x.replace("user_manual_en.md", "user_manual.md") for x in s}  # noqa: E731
        if fix(zl) != fix(el) and z.key != "0":
            add(z.key, "link", f"連結不同:只在中文 {sorted(zl - el)} / 只在英文 {sorted(el - zl)}")
        for x in links(ep):
            if x.startswith("#") and x[1:] not in ea:
                add(z.key, "anchor", f"英文版的連結對不到標題:{x}")
        if table_rows(zp) != table_rows(ep):
            add(z.key, "table", f"表格列數不同:中文 {table_rows(zp)} / 英文 {table_rows(ep)}")
        for c in leftover_cjk(e.title + "\n" + ep):
            add(z.key, "cjk", f"殘留中文「{c}」(UI 標籤放在括號內,例 **Generate (產生)**)", c)
    return status, issues


def stamp(zh_md, en_md, keys):
    """把指定章節(all = 全部)的標記改成目前中文內容的雜湊;沒有標記時加上。"""
    zh = {s.key: s for s in sections(zh_md)}
    want = set(zh) if "all" in keys else set(keys)
    unknown = want - set(zh)
    if unknown:
        raise SystemExit(f"中文手冊沒有這些章節:{', '.join(sorted(unknown))}")
    out, fence, key, pending = [], False, "0", "0" in want
    for line in en_md.splitlines():
        if line.startswith("```"):
            fence = not fence
        m = None if fence else re.match(r"(#{1,3}) (.+?)\s*$", line)
        if m:
            num = re.match(r"(\d+(?:\.\d+)?)\.? ", m[2])
            key = "0" if len(m[1]) == 1 else num[1] if num else ""
            out.append(line)
            if key in want:
                out.append(f"<!-- zh:{key} sha:{zh[key].sha} -->")
            pending = key in want
            continue
        if pending and MARK.match(line.strip()):
            continue
        out.append(line)
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--status", action="store_true", help="每一節一列")
    ap.add_argument("--stamp", nargs="+", metavar="章節", help="英文更新後寫入中文章節的雜湊(all = 全部)")
    ap.add_argument("--zh", default=ZH)
    ap.add_argument("--en", default=EN)
    a = ap.parse_args(argv)
    with open(a.zh, encoding="utf-8") as f:
        zh = f.read()
    with open(a.en, encoding="utf-8") as f:
        en = f.read()
    if a.stamp:
        en = stamp(zh, en, a.stamp)
        with open(a.en, "w", encoding="utf-8", newline="\n") as f:
            f.write(en)
        print(f"已更新標記:{' '.join(a.stamp)}")
    status, issues = compare(zh, en, os.path.dirname(os.path.abspath(a.en)))
    if a.status:
        for k, s in status:
            print(f"{k:<6}{s}")
    for k, kind, msg in issues:
        print(f"{'§' + k:<7}[{kind}] {msg}")
    ok = sum(s == "ok" for _, s in status)
    print(f"{ok} / {len(status)} 節同步,{len(issues)} 個問題")
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
