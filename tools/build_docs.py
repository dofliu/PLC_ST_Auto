"""把 docs/ 的 Markdown(使用手冊、測試報告)轉成可列印的 PDF / 單檔 HTML。GitHub 上直接看 Markdown 即可,PDF 給要列印或離線閱讀的人。

  pip install markdown-it-py pygments pillow          # 只有這支工具需要,核心套件不需要
  python tools/build_docs.py docs/user_manual.md --pdf 使用手冊.pdf
  python tools/build_docs.py docs/user_manual_en.md --pdf user_manual_en.pdf
  python tools/build_docs.py docs/test_report_v1.0.md --pdf test_report.pdf [--html report.html] [--img-width 1500]

- 標題錨點與 GitHub 相同(tools/manual_toc.py 的 slug),文件內連結在 PDF 內可點;PDF 帶書籤。
- 圖片縮到 --img-width 並轉 JPEG 內嵌(原始截圖 2880 px,直接放會到數十 MB);連到 repo 內其他檔案的相對連結改成 GitHub 網址。
- PDF 由 Chromium(Playwright,Node)列印:NODE_PATH=$(npm root -g)。中文建議安裝 Noto Sans CJK TC(fonts-noto-cjk)。
"""
import argparse
import base64
import datetime
import html
import io
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from manual_toc import slug  # noqa: E402

REPO_URL = "https://github.com/dofliu/PLC_ST_Auto/blob/main/"
CSS = """
@page { size: A4; margin: 17mm 15mm 17mm 15mm }
* { box-sizing: border-box }
html { font: 10pt/1.62 Inter, "Noto Sans TC", "Noto Sans CJK TC", "Microsoft JhengHei", "PingFang TC", sans-serif; color: #1a2332 }
body { margin: 0; max-width: 960px }
@media screen { body { margin: 24px auto; padding: 0 20px; font-size: 15px } }
h1 { font-size: 21pt; line-height: 1.3; margin: 0 0 10pt; color: #0e2a5c }
h2 { font-size: 15.5pt; margin: 22pt 0 8pt; padding-bottom: 4pt; border-bottom: 1.6pt solid #2f5fc4; color: #0e2a5c; break-after: avoid }
.chapters h2 { break-before: page; margin-top: 0 }
h3 { font-size: 12.3pt; margin: 15pt 0 5pt; color: #1b3f86; break-after: avoid }
h4 { font-size: 10.8pt; margin: 11pt 0 4pt; color: #24467f; break-after: avoid }
p { margin: 5pt 0; orphans: 3; widows: 3 }
ul, ol { margin: 4pt 0 6pt; padding-left: 18pt } li { margin: 2pt 0 }
a { color: #1f4fd1; text-decoration: none }
code { font: 8.6pt/1.45 "JetBrains Mono", "DejaVu Sans Mono", "Noto Sans Mono CJK TC", monospace; background: #eef2f8; border-radius: 3px; padding: .5pt 3pt; overflow-wrap: anywhere }
pre { background: #f4f7fb; border: .7pt solid #d5deeb; border-left: 2.6pt solid #5b86dd; border-radius: 4px; padding: 7pt 9pt; white-space: pre-wrap; overflow-wrap: anywhere; margin: 6pt 0 9pt }
pre code { background: none; padding: 0; font-size: 8.1pt; line-height: 1.5 }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 10pt; font-size: 8.9pt; line-height: 1.5 }
th, td { border: .6pt solid #c9d3e2; padding: 3.2pt 5.5pt; vertical-align: top; text-align: left; overflow-wrap: anywhere }
th { background: #e8eefa; color: #173a78; font-weight: 700 }
th.nw, td.nw { white-space: nowrap }
tr { break-inside: avoid } thead { display: table-header-group }
blockquote { margin: 7pt 0; padding: 5pt 11pt; border-left: 3pt solid #e0a23a; background: #fdf7ea } blockquote p { margin: 3pt 0 }
figure { margin: 8pt 0 11pt; break-inside: avoid; text-align: center }
figure img { max-width: 100%; max-height: 205mm; border: .7pt solid #cfd8e6; border-radius: 4px }
figure.tall img { max-height: 150mm }
figcaption { font-size: 8.6pt; color: #51607a; margin-top: 3pt; line-height: 1.45 }
td img { max-width: 100%; border: .6pt solid #cfd8e6; border-radius: 3px; vertical-align: top }
hr { border: 0; border-top: .7pt solid #d5deeb; margin: 12pt 0 } .chapters hr { display: none }
kbd { font: 8.4pt "JetBrains Mono", monospace; border: .7pt solid #b9c5d8; border-bottom-width: 1.6pt; border-radius: 3px; padding: 0 3pt; background: #fff }
.meta { color: #51607a; font-size: 8.8pt; margin-bottom: 12pt }
"""


def _data_uri(path, width, quality, cache={}):
    from PIL import Image
    key = (path, width)
    if key not in cache:
        im = Image.open(path)
        w, h = im.size
        if w > width:
            im = im.resize((width, round(h * width / w)), Image.LANCZOS)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, "white")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True)
        cache[key] = ("data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), h / w)
    return cache[key]


def to_html(md_path, img_width=1500, quality=84, chapters=None):
    from markdown_it import MarkdownIt
    with open(md_path, encoding="utf-8") as f:
        md = f.read()
    base = os.path.dirname(os.path.abspath(md_path))
    md = re.sub(r"<!--.*?-->\n?", "", md, flags=re.S)
    mi = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])
    tokens = mi.parse(md)
    seen, title = {}, None
    for i, t in enumerate(tokens):
        if t.type == "heading_open":
            text = tokens[i + 1].content
            title = title or (re.sub(r"[`*]", "", text) if t.tag == "h1" else None)
            s = slug(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text))
            n = seen.get(s, 0)
            seen[s] = n + 1
            t.attrSet("id", s if not n else f"{s}-{n}")
        if t.type == "inline":
            for c in t.children or []:
                if c.type == "link_open":
                    href = c.attrGet("href") or ""
                    if href.startswith("#") or re.match(r"[a-z]+:", href):
                        continue
                    p, _, frag = href.partition("#")
                    rel = os.path.relpath(os.path.normpath(os.path.join(base, p)), ROOT).replace(os.sep, "/")
                    c.attrSet("href", REPO_URL + rel + ("#" + frag if frag else ""))
    body = mi.renderer.render(tokens, mi.options, {})

    def img(m):
        tag = m.group(0)
        src = html.unescape(re.search(r'src="([^"]*)"', tag).group(1))
        alt = html.unescape((re.search(r'alt="([^"]*)"', tag) or [None, ""])[1])
        if re.match(r"https?:", src):
            return ""                                   # 徽章等外部圖片不放進離線文件
        p = os.path.join(base, src)
        if not os.path.isfile(p):
            sys.exit(f"{md_path}:圖片不存在 {src}")
        uri, ratio = _data_uri(p, img_width, quality)
        return f'<img src="{uri}" alt="{html.escape(alt, quote=True)}" data-r="{ratio:.2f}">'

    body = re.sub(r"<img [^>]*>", img, body)

    def short(m):      # 短的儲存格(編號、嚴重度、結果)不換行,否則窄欄會被擠成直排
        n = sum(2 if ord(c) > 0x2E80 else 1 for c in html.unescape(re.sub(r"<[^>]+>", "", m[3])))
        return f'<{m[1]}{m[2]} class="nw">{m[3]}</{m[1]}>' if 0 < n <= 10 and "<br" not in m[3] else m[0]
    body = re.sub(r"<(t[hd])((?: (?!class)[^>]*)?)>((?:(?!</t[hd]>).)*)</\1>", short, body, flags=re.S)

    def fig(m):
        im = m.group(1)
        alt = re.search(r'alt="([^"]*)"', im).group(1)
        tall = float(re.search(r'data-r="([\d.]+)"', im).group(1)) > 1.25
        return f'<figure{" class=tall" if tall else ""}>{im}' + (f"<figcaption>{alt}</figcaption>" if alt else "") + "</figure>"

    body = re.sub(r"<p>(<img [^>]*>)</p>", fig, body)
    if chapters is None:
        chapters = len(re.findall(r"<h2", body)) > 8
    lang = "en" if re.search(r"_en\.md$", md_path) else "zh-Hant"
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{html.escape(title or os.path.basename(md_path))}</title><style>{CSS}</style></head>"
            f'<body class="{"chapters" if chapters else ""}">{body}</body></html>'), title


PRINT_JS = r"""
const { chromium } = require('playwright');
(async () => {
  const [, , src, out, foot] = process.argv, b = await chromium.launch(), p = await b.newPage();
  await p.goto('file://' + src); await p.evaluate(() => document.fonts.ready);
  await p.pdf({ path: out, format: 'A4', printBackground: true, outline: true, tagged: true, displayHeaderFooter: true, preferCSSPageSize: true,
    headerTemplate: '<span></span>',
    footerTemplate: `<div style="font:7.5pt Inter,'Noto Sans CJK TC',sans-serif;color:#66758f;width:100%;padding:0 15mm;display:flex;justify-content:space-between"><span>${foot}</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>` });
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("md")
    ap.add_argument("--pdf")
    ap.add_argument("--html")
    ap.add_argument("--img-width", type=int, default=1500)
    ap.add_argument("--quality", type=int, default=84)
    a = ap.parse_args(argv)
    if not (a.pdf or a.html):
        ap.error("請指定 --pdf 或 --html")
    text, title = to_html(a.md, a.img_width, a.quality)
    if a.html:
        with open(a.html, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"已寫入 {a.html}({len(text) / 1e6:.1f} MB)")
    if a.pdf:
        with tempfile.TemporaryDirectory() as d:
            src, js = os.path.join(d, "doc.html"), os.path.join(d, "print.js")
            for p, s in ((src, text), (js, PRINT_JS)):
                with open(p, "w", encoding="utf-8") as f:
                    f.write(s)
            foot = html.escape(f"{title} · {datetime.date.today().isoformat()}")
            env = dict(os.environ)
            if not env.get("NODE_PATH"):
                env["NODE_PATH"] = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()
            subprocess.run(["node", js, src, os.path.abspath(a.pdf), foot], check=True, env=env)
        print(f"已寫入 {a.pdf}({os.path.getsize(a.pdf) / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
