"""手冊目錄(中文 docs/user_manual.md「## 目錄」、英文 docs/user_manual_en.md「## Contents」)與章節標題同步。

目錄列出每一章(##)與每一節(###),連結用 GitHub 的標題錨點;改了章節標題後執行
`python tools/manual_toc.py --write` 重新產生,不加 `--write` 時只檢查,目錄過時 exit 1
(tests/test_f1b.py、tests/test_manual_sync.py 也會檢查)。兩份手冊的內容是否同步由 tools/manual_sync.py 檢查。

    python tools/manual_toc.py            # 檢查兩份手冊(沒有英文版時只檢查中文)
    python tools/manual_toc.py --write    # 改寫兩份手冊的目錄區塊
    python tools/manual_toc.py --manual docs/user_manual_en.md [--write]    # 只處理一份
"""
import argparse
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MANUAL = os.path.join(ROOT, "docs", "user_manual.md")
MANUAL_EN = os.path.join(ROOT, "docs", "user_manual_en.md")
TOC_TITLES = ("目錄", "Contents")       # 中文版、英文版的目錄標題


def slug(heading):
    """GitHub 標題錨點:小寫、去掉標點(含全形括號、冒號、斜線、句點)、空白 → '-'。"""
    s = heading.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def headings(md):
    """程式碼區塊以外的 ## / ### 標題(層級, 文字),依出現順序;不含「目錄」(Contents)本身。"""
    out, fence = [], False
    for line in md.splitlines():
        if line.startswith("```"):
            fence = not fence
            continue
        m = None if fence else re.match(r"(#{2,3}) (.+?)\s*$", line)
        if m and m.group(2) not in TOC_TITLES:
            out.append((len(m.group(1)), m.group(2)))
    return out


def anchors(md):
    """所有標題(# ~ ######,程式碼區塊以外)的錨點;重複標題依 GitHub 規則加 -1、-2。"""
    seen, out, fence = {}, set(), False
    for line in md.splitlines():
        if line.startswith("```"):
            fence = not fence
            continue
        m = None if fence else re.match(r"#{1,6} (.+?)\s*$", line)
        if m:
            s = slug(m.group(1))
            n = seen.get(s, 0)
            seen[s] = n + 1
            out.add(s if n == 0 else f"{s}-{n}")
    return out


def build_toc(md):
    """依章節產生目錄:每章一列(編號清單),該章的各節列在下一行(以 · 分隔)。
    子清單縮排 = 章節編號的寬度(`1. ` 3 格、`10. ` 4 格),否則 10 章以後的子清單不會巢狀在該章底下。"""
    lines, subs, indent = [], [], [3]

    def flush():
        if subs:
            lines.append(" " * indent[0] + "- " + " · ".join(subs))
            subs.clear()

    for level, text in headings(md):
        link = f"[{text}](#{slug(text)})"
        if level == 2:
            flush()
            m = re.match(r"(\d+)\. (.+)", text)
            if not m:          # 沒有編號的章節(不應出現)也列出,讓檢查看得到
                lines.append(f"- {link}")
                continue
            lines.append(f"{m.group(1)}. [{m.group(2)}](#{slug(text)})")
            indent[0] = len(m.group(1)) + 2
        else:
            subs.append(link)
    flush()
    return "\n".join(lines) + "\n"


def split_toc(md):
    """回傳 (目錄前, 目錄內容, 目錄後);目錄內容 = 「## 目錄」或「## Contents」標題之後、下一個 `---` 分隔線之前。"""
    m = re.search(rf"^## (?:{'|'.join(TOC_TITLES)})\n", md, re.M)
    if not m:
        raise ValueError("手冊沒有目錄標題(「## 目錄」或「## Contents」)")
    i = m.end()
    j = md.index("\n---\n", i)
    return md[:i], md[i:j + 1], md[j + 1:]


def current_toc(md):
    return split_toc(md)[1].strip("\n") + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help="改寫手冊的目錄區塊")
    ap.add_argument("--manual", help="只處理這一份(預設:中文版,有英文版時一併處理)")
    a = ap.parse_args(argv)
    paths = [a.manual] if a.manual else [MANUAL] + [p for p in (MANUAL_EN,) if os.path.exists(p)]
    return max([update(p, a.write) for p in paths])


def update(path, write):
    """檢查(write 時改寫)一份手冊的目錄;0 = 最新或已改寫、1 = 過時。"""
    name = os.path.basename(path)
    with open(path, encoding="utf-8") as f:
        md = f.read()
    want = build_toc(md)
    if current_toc(md) == want:
        print(f"{name}:目錄已是最新")
        return 0
    if not write:
        print(f"{name}:目錄過時,請執行 python tools/manual_toc.py --write", file=sys.stderr)
        return 1
    head, _, tail = split_toc(md)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(head + want + "\n" + tail)      # 目錄與 `---` 之間保留空行(否則 `---` 可能被當成標題底線)
    print(f"{name}:已改寫目錄({len(want.splitlines())} 列)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
