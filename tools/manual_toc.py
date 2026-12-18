"""手冊目錄(docs/user_manual.md「## 目錄」)與章節標題同步。

目錄列出每一章(##)與每一節(###),連結用 GitHub 的標題錨點;改了章節標題後執行
`python tools/manual_toc.py --write` 重新產生,`--check`(預設)在目錄過時時 exit 1(tests/test_f1b.py 也會檢查)。

    python tools/manual_toc.py            # 檢查
    python tools/manual_toc.py --write    # 改寫 docs/user_manual.md 的目錄區塊
"""
import argparse
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MANUAL = os.path.join(ROOT, "docs", "user_manual.md")
TOC_HEAD = "## 目錄\n"


def slug(heading):
    """GitHub 標題錨點:小寫、去掉標點(含全形括號、冒號、斜線、句點)、空白 → '-'。"""
    s = heading.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def headings(md):
    """程式碼區塊以外的 ## / ### 標題(層級, 文字),依出現順序;不含「目錄」本身。"""
    out, fence = [], False
    for line in md.splitlines():
        if line.startswith("```"):
            fence = not fence
            continue
        m = None if fence else re.match(r"(#{2,3}) (.+?)\s*$", line)
        if m and m.group(2) != "目錄":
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
    """回傳 (目錄前, 目錄內容, 目錄後);目錄內容 = 「## 目錄」標題之後、下一個 `---` 分隔線之前。"""
    i = md.index(TOC_HEAD) + len(TOC_HEAD)
    j = md.index("\n---\n", i)
    return md[:i], md[i:j + 1], md[j + 1:]


def current_toc(md):
    return split_toc(md)[1].strip("\n") + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help="改寫手冊的目錄區塊")
    ap.add_argument("--manual", default=MANUAL)
    a = ap.parse_args(argv)
    with open(a.manual, encoding="utf-8") as f:
        md = f.read()
    want = build_toc(md)
    if current_toc(md) == want:
        print("目錄已是最新")
        return 0
    if not a.write:
        print("目錄過時:請執行 python tools/manual_toc.py --write", file=sys.stderr)
        return 1
    head, _, tail = split_toc(md)
    with open(a.manual, "w", encoding="utf-8", newline="\n") as f:
        f.write(head + want + "\n" + tail)      # 目錄與 `---` 之間保留空行(否則 `---` 可能被當成標題底線)
    print(f"已改寫目錄({len(want.splitlines())} 列)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
