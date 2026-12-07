"""把 Blender 算圖 + LED 座標 + 虛擬 PLC 軌跡組成單一檔案的示範頁 demo.html(圖片以 WebP 內嵌)。

    python make_demo.py render demo.html
"""
import base64
import io
import json
import os
import sys

from PIL import Image

src, dst = sys.argv[1], sys.argv[2]


def webp(name, quality=88, max_w=None):
    im = Image.open(os.path.join(src, name))
    if max_w and im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


leds = json.load(open(os.path.join(src, "leds.json"), encoding="utf-8"))
traces = json.load(open(os.path.join(src, "traces.json"), encoding="utf-8"))
html = open(os.path.join(os.path.dirname(__file__), "demo_template.html"), encoding="utf-8").read()
html = (html.replace("__HERO__", webp("hero.png", 82, 1600))
            .replace("__OFF__", webp("front_off.png", 90))
            .replace("__ON__", webp("front_on.png", 90))
            .replace("__LEDS__", json.dumps(leds, ensure_ascii=False))
            .replace("__TRACES__", json.dumps(traces, ensure_ascii=False)))
open(dst, "w", encoding="utf-8").write(html)
print(dst, f"{len(html) / 1024:.0f} KB")
