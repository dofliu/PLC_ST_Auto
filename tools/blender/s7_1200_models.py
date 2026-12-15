"""E11 H0:S7-1200 模組外觀參數(純 Python,不需要 Blender;算圖見 render_models.py)。

由 H1 硬體型錄(plc_st/hardware/s7_1200.json)為每個型號產生一份「外觀規格」:寬度取型錄 size_mm、
燈號依 io 點數排列(數位每 8 點一列 = 一個位元組;SM 類比每通道一顆;CPU 內建類比與類比訊號板沒有通道燈)、
端子標示、PROFINET 埠數、CPU 上的訊號板位置。Blender 只照規格建模,所以:

- LED 的像素座標可以不經 Blender 直接由規格算出(正交正視圖:px = x_mm × PX_PER_MM,py = (頂端 − z_mm) × PX_PER_MM),
  render_models.py 算圖時再把 Blender 投影的座標與這裡比對(差超過 0.6 px 就中止);
- 單元測試(tests/test_e11_h0.py)不需要 Blender 就能檢查:通道燈數 = 型錄點數、元素都在模組正面內且互不重疊、
  plc_st/web/hw/s7_1200/index.json 與目前規格一致(spec_hash 不同 = 規格改了但沒重新算圖)。

座標:模組左下角為原點,x 向右、z 向上,單位 mm;CPU / SM 正面 W × 100 mm,訊號板正面 38 × 18 mm。
外觀為自行建模的示意圖(不使用廠商照片或商標),燈號與端子排列為示意,不代表實機的每個細節。
"""
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from plc_st.hwcatalog import load  # noqa: E402

PX_PER_MM = 6
HEIGHT_MM = 100.0              # CPU / SM 高度(型錄 size_mm[1])
MARGIN_Y_MM = 2.0              # 正視圖上下留白;左右不留白 → 模組圖可直接並排成機架
SB_FACE = (38.0, 18.0)         # 訊號板正面(寬取型錄 size_mm[0];高 = CPU 上 SB 開口)
BAND = (21.0, 79.0)            # CPU / SM 中段凸出帶(燈號與型號)的 z 範圍
DOOR_TOP, DOOR_BOT = 90.5, 9.5  # 上下端子門蓋中心 z(高 16.5 mm)
LED = (2.6, 1.6)               # 通道燈 w × h
PITCH = (4.3, 3.4)             # 通道燈間距 x、列距 z
SB_LED = (2.2, 1.3)
SB_PITCH = (3.6, 2.8)
SB_STRIP = 13.6                # 訊號板正面 z ≥ 13.6 為端子台(燈、文字不可壓到)
GLYPH = 0.62                   # 估算字寬 = 字高 × GLYPH(Blender 內建字型平均字寬約 0.55–0.6;取保守值)
COLORS = {"g": "綠", "y": "黃", "r": "紅"}
CHANNEL_KINDS = ("DI", "DQ", "AI", "AQ")


def slug(model_id):
    """型號 → 檔名:'CPU 1214C DC/DC/DC' → 'cpu-1214c-dc-dc-dc'、'SM 1223 DI8/DQ8 RLY' → 'sm-1223-di8-dq8-rly'。"""
    return re.sub(r"[^a-z0-9]+", "-", model_id.lower()).strip("-")


def _r(x):
    return round(float(x), 3)


def _rect(x, z, w, h):
    """中心 (x, z)、大小 w × h → 規格中的矩形(左下角 + 大小)。"""
    return {"x": _r(x - w / 2), "z": _r(z - h / 2), "w": _r(w), "h": _r(h)}


def text_rect(t):
    """文字的估算外框(對齊方式同 Blender:CENTER / LEFT / RIGHT,垂直置中)。"""
    w = len(t["text"]) * t["size"] * GLYPH
    x = {"CENTER": t["x"] - w / 2, "LEFT": t["x"], "RIGHT": t["x"] - w}[t["align"]]
    return {"x": _r(x), "z": _r(t["z"] - t["size"] / 2), "w": _r(w), "h": _r(t["size"])}


class _Face:
    """收集一個正面上的元素(燈、燈窗、文字、埠、SB 位置)。"""

    def __init__(self):
        self.leds, self.windows, self.texts, self.ports = [], [], [], []

    def led(self, ident, kind, index, x, z, on, alt=None, size=LED, label=None):
        e = dict(_rect(x, z, *size), id=ident, kind=kind, on=on)
        if index is not None:
            e["index"] = index
        if alt:
            e["alt"] = alt
        if label:
            e["label"] = label
        self.leds.append(e)

    def text(self, s, size, x, z, align="CENTER", role="print"):
        self.texts.append({"text": s, "size": size, "x": _r(x), "z": _r(z), "align": align, "role": role})

    def window(self, x, z, w, h):
        self.windows.append(_rect(x, z, w, h))


# ---------------------------------------------------------------- 燈號列
def _digital_rows(kind, n, letters=True):
    """數位點數 → 每列 8 點(一個位元組):[(kind, 列名, 起始序號, 點數)]。"""
    rows = []
    for b in range(-(-n // 8)):
        k = min(8, n - 8 * b)
        rows.append((kind, "ab"[b] if letters else "", 8 * b, k))
    return rows


def _rows_for(io, analog_leds=True):
    rows = []
    for kind in CHANNEL_KINDS:
        n = io.get(kind)
        if not n:
            continue
        if kind in ("DI", "DQ"):
            rows += _digital_rows(kind, n)
        elif analog_leds:
            rows.append((kind, "", 0, n))
    return rows


def _row_label(kind, letter, mixed):
    if kind in ("AI", "AQ"):
        return kind
    return f"{kind}{letter}" if mixed or not letter else letter


def _led_block(face, rows, xl, z_top, pitch=PITCH, size=LED, mixed=True, numbers=True, label_gap=4.6,
               label_size=1.4, pad=(3.0, 4.0)):
    """一個燈窗:rows 由上而下,每列從 xl 開始;第一列上方標通道號、左側標列名。"""
    nmax = max(n for _, _, _, n in rows)
    x_end = xl + (nmax - 1) * pitch[0]
    z_bot = z_top - (len(rows) - 1) * pitch[1]
    ww = x_end - xl + 2 * pad[0]
    hh = z_top - z_bot + 2 * pad[1]
    face.window((xl + x_end) / 2, (z_top + z_bot) / 2 + (1.0 if numbers else 0.0), ww, hh)
    for ri, (kind, letter, first, n) in enumerate(rows):
        zr = z_top - ri * pitch[1]
        analog = kind in ("AI", "AQ")
        for k in range(n):
            face.led(f"{kind}.{first + k}", kind, first + k, xl + k * pitch[0], zr, "g", "r" if analog else None, size)
        lab = _row_label(kind, letter, mixed)
        if lab:
            face.text(lab, label_size, xl - label_gap, zr, align="RIGHT")
    if numbers:
        analog_only = all(k in ("AI", "AQ") for k, _, _, _ in rows)
        for c in range(nmax):
            face.text(str(c) if analog_only else f".{c}", 1.3, xl + c * pitch[0], z_top + 2.7)


# ---------------------------------------------------------------- 端子標示
def _terminals_cpu(cpu):
    io, variant = cpu["io"], cpu["variant"]
    power = "L1 N PE" if variant.startswith("AC") else "L+ M PE"
    top = [power, "1M"] + [" ".join(f".{i}" for i in range(min(8, io["DI"] - 8 * b))) for b in range(-(-io["DI"] // 8))]
    dq_supply = "1L 2L" if variant.endswith("RLY") else "3L+ 3M"
    bot = [dq_supply] + [" ".join(f".{i}" for i in range(min(8, io["DQ"] - 8 * b))) for b in range(-(-io["DQ"] // 8))]
    bot.append("2M " + " ".join(str(i) for i in range(io.get("AI", 0))))
    if io.get("AQ"):
        bot.append("0M " + " ".join(str(i) for i in range(io["AQ"])))
    return "  ".join(top), "  ".join(bot)


def _groups(entry):
    """擴充模組 / 訊號板的端子群組(每組一段文字),依序分到上下兩排。"""
    io, relay = entry["io"], "RLY" in entry["id"] or "Relay" in entry["name"]
    g = []
    for b in range(-(-io.get("DI", 0) // 8)):
        g.append(f"{b + 1}M " + " ".join(f".{i}" for i in range(min(8, io["DI"] - 8 * b))))
    for b in range(-(-io.get("DQ", 0) // 8)):
        sup = f"{b + 1}L" if relay else f"{b + 1}L+"
        g.append(f"{sup} " + " ".join(f".{i}" for i in range(min(8, io["DQ"] - 8 * b))))
    ai, aq = io.get("AI", 0), io.get("AQ", 0)
    if ai:
        ch = [f"{i}+ {i}-" for i in range(ai)]
        g += [" ".join(ch[:4]), " ".join(ch[4:])] if ai > 4 else [" ".join(ch[:2]), " ".join(ch[2:])] if ai > 2 else [" ".join(ch)]
    if aq:
        ch = [f"{i}M {i}" for i in range(aq)]
        g += [" ".join(ch[:2]), " ".join(ch[2:])] if aq > 2 else [" ".join(ch)]
    g = [x for x in g if x]
    return g


def _split(groups, supply):
    if supply:
        groups = [supply] + groups
    if len(groups) == 1:
        return groups[0], ""
    k = -(-len(groups) // 2)
    return "  ".join(groups[:k]), "  ".join(groups[k:])


# ---------------------------------------------------------------- 各類型
def _cpu(cpu):
    w = float(cpu["size_mm"][0])
    f = _Face()
    title_x = 20.0 if w < 100 else 24.0
    for i, (ident, color, alt, lab) in enumerate((("RUN", "g", "y", "RUN/STOP"), ("ERROR", "r", None, "ERROR"),
                                                  ("MAINT", "y", None, "MAINT"))):
        z = 71 - i * 4.6
        f.window(9.5, z, 5.0, 3.4)
        f.led(ident, "status", None, 9.5, z, color, alt, label=lab)
        f.text(lab, 1.5, 13.5, z, align="LEFT")
    f.text(cpu["family"], 3.0, title_x, 46.0, role="title")
    f.text(cpu["variant"], 1.9, title_x, 41.5, role="subtitle")
    xl = w - 48.0  # CPU 1214C(110 mm)= 62,與原型相同
    io = cpu["io"]
    _led_block(f, _digital_rows("DI", io["DI"]), xl, 73.0, mixed=True)
    _led_block(f, _digital_rows("DQ", io["DQ"]), xl, 29.4, mixed=True)
    ports = 2 if io.get("AQ") else 1  # CPU 1215C / 1217C 有兩個 PROFINET 埠
    for p in range(ports):
        rx, rz = 14.0 + 17.0 * p, 30.0
        f.ports.append(dict(_rect(rx, rz, 15.0, 13.0), name=f"X1 P{p + 1}"))
        f.led(f"P{p + 1}.LINK", "status", None, rx - 5.2, rz + 5.4, "g", size=(1.6, 1.2), label=f"X1 P{p + 1} LINK")
        f.led(f"P{p + 1}.RXTX", "status", None, rx + 5.2, rz + 5.4, "y", size=(1.6, 1.2), label=f"X1 P{p + 1} RX/TX")
        f.text(f"X1 P{p + 1}", 1.4, rx, rz - 8.2)
    sb = {"x": _r(w - 58.0), "z": 41.5, "w": SB_FACE[0], "h": SB_FACE[1]}
    top, bot = _terminals_cpu(cpu)
    return f, {"sb_area": sb, "terminals": {"top": top, "bottom": bot}, "title": cpu["family"], "subtitle": cpu["variant"]}


def _subtitle(entry):
    """'SM 1221 DI 16 x 24 VDC' → 'DI 16x24VDC';'SM 1223 DI 8 x 24 VDC / DQ 8 x Relay' → 'DI8 / DQ8 RLY';
    訊號板 ', 200 kHz' → 結尾 ' 200kHz'。"""
    name = entry["name"]
    fast = name.endswith(", 200 kHz")
    rest = name.replace(", 200 kHz", "").split(" ", 2)[2]
    if " / " in rest:
        parts = []
        for p in rest.split(" / "):
            kind, n, what = re.match(r"(DI|DQ|AI|AQ) (\d+) x (.*)", p.strip()).groups()
            sfx = " RLY" if "Relay" in what else " AC" if "VAC" in what else " 5V" if what == "5 VDC" else ""
            parts.append(f"{kind}{n}{sfx}")
        out = " / ".join(parts)
    else:
        out = re.sub(r"(\d+) x ", r"\1x", rest).replace("24 VDC", "24VDC").replace("5 VDC", "5VDC")
        out = out.replace(" bit", "bit").replace("Relay changeover", "RLY CO").replace("Relay", "RLY")
    return out + (" 200kHz" if fast else "")


def _sm(entry):
    w = float(entry["size_mm"][0])
    cx = w / 2
    f = _Face()
    rows = _rows_for(entry["io"])
    kinds = {k for k, _, _, _ in rows}
    mixed = len(kinds) > 1
    nmax = max(n for _, _, _, n in rows)
    xl = cx - (nmax - 1) * PITCH[0] / 2
    z_top = 72.4 if kinds <= {"AI", "AQ"} else 72.6  # 與原型相同(類比模組燈列略低 0.2 mm)
    _led_block(f, rows, xl, z_top, mixed=mixed, label_gap=3.6 if mixed else 4.0, label_size=1.3)
    f.window(cx - 10.0, 56.5, 5.0, 3.4)  # 與原型相同(4 列燈的 SM 1223 DI16/DQ16 燈窗底緣 59.4,不重疊)
    f.led("DIAG", "status", None, cx - 10.0, 56.5, "g", "r", label="DIAG")
    f.text("DIAG", 1.5, cx - 6.2, 56.5, align="LEFT")
    title = " ".join(entry["id"].split()[:2])
    f.text(title, 2.4, cx, 43.0, role="title")
    f.text(_subtitle(entry), 1.9 if w > 50 else 1.75, cx, 39.0, role="subtitle")
    top, bot = _split(_groups(entry), "L+ M" if kinds & {"AI", "AQ"} else None)
    return f, {"terminals": {"top": top, "bottom": bot}, "title": title, "subtitle": _subtitle(entry)}


def _sb(entry):
    w, h = SB_FACE
    f = _Face()
    rows = []
    for kind in ("DI", "DQ"):  # 類比訊號板沒有通道燈;數位每列標種類(DI / DQ)
        if entry["io"].get(kind):
            rows += _digital_rows(kind, entry["io"][kind], letters=False)
    if rows:
        nmax = max(n for _, _, _, n in rows)
        xl = w - 3.2 - (nmax - 1) * SB_PITCH[0]
        z_top = 8.6 if len(rows) > 1 else 7.2
        _led_block(f, rows, xl, z_top, pitch=SB_PITCH, size=SB_LED, mixed=len(rows) > 1, numbers=False,
                   label_gap=2.6, label_size=1.1, pad=(1.8, 1.6))
    title = " ".join(entry["id"].split()[:2])
    f.text(title, 1.8, 2.0, 8.6, align="LEFT", role="title")
    f.text(_subtitle(entry).replace(" 200kHz", ""), 1.1, 2.0, 5.6, align="LEFT", role="subtitle")
    if "200kHz" in _subtitle(entry):
        f.text("200 kHz", 1.1, 2.0, 3.6, align="LEFT", role="subtitle")
    groups = _groups(entry)
    return f, {"terminals": {"top": "  ".join(groups), "bottom": ""}, "title": title, "subtitle": _subtitle(entry)}


def spec_for(entry):
    if entry["type"] == "cpu":
        face, extra = _cpu(entry)
        w, h = float(entry["size_mm"][0]), HEIGHT_MM
    elif entry["type"] == "sm":
        face, extra = _sm(entry)
        w, h = float(entry["size_mm"][0]), HEIGHT_MM
    else:
        face, extra = _sb(entry)
        w, h = SB_FACE
    s = {"id": entry["id"], "slug": slug(entry["id"]), "type": entry["type"], "width_mm": w, "height_mm": h,
         "io": dict(entry["io"]), "leds": face.leds, "windows": face.windows, "texts": face.texts,
         "ports": face.ports, **extra}
    s["spec_hash"] = spec_hash(s)
    return s


def spec_hash(s):
    """外觀規格的雜湊(不含 spec_hash 本身):規格改了 → 雜湊不同 → 必須重新算圖。"""
    body = {k: v for k, v in s.items() if k != "spec_hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def all_specs(cat=None):
    cat = cat or load()
    return [spec_for(e) for e in cat.entries]


# ---------------------------------------------------------------- 像素座標(正交正視圖)
def image_size(s):
    """正視圖像素大小:CPU / SM 為 寬 × (100 + 上下留白);訊號板為 38 × 18 mm(不留白)。"""
    my = 0.0 if s["type"] == "sb" else MARGIN_Y_MM
    return round(s["width_mm"] * PX_PER_MM), round((s["height_mm"] + 2 * my) * PX_PER_MM)


def to_px(s, r):
    """規格矩形(mm,左下角)→ 圖上像素矩形(左上角原點)。"""
    my = 0.0 if s["type"] == "sb" else MARGIN_Y_MM
    top = s["height_mm"] + my
    return {"x": round(r["x"] * PX_PER_MM, 1), "y": round((top - r["z"] - r["h"]) * PX_PER_MM, 1),
            "w": round(r["w"] * PX_PER_MM, 1), "h": round(r["h"] * PX_PER_MM, 1)}


def manifest_entry(s, files):
    """index.json 中一個型號:圖檔、大小、每顆燈的像素座標(與 H2 rack.channels 的 kind + index 對應)。"""
    w, h = image_size(s)
    leds = []
    for L in s["leds"]:
        e = {"id": L["id"], "kind": L["kind"]}
        if "index" in L:
            e["index"] = L["index"]
        e.update(to_px(s, L))
        e["on"] = L["on"]
        if "alt" in L:
            e["alt"] = L["alt"]
        if "label" in L:
            e["label"] = L["label"]
        leds.append(e)
    out = {"slug": s["slug"], "type": s["type"], "width_mm": s["width_mm"], "w": w, "h": h, **files,
           "spec_hash": s["spec_hash"], "leds": leds}
    if "sb_area" in s:
        out["sb_area"] = to_px(s, s["sb_area"])
    return out


# ---------------------------------------------------------------- 版面檢查(測試與算圖前都跑)
def _inside(r, w, h, tol=0.05):
    return r["x"] >= -tol and r["z"] >= -tol and r["x"] + r["w"] <= w + tol and r["z"] + r["h"] <= h + tol


def _overlap(a, b, gap=0.0):
    return (a["x"] < b["x"] + b["w"] + gap and b["x"] < a["x"] + a["w"] + gap
            and a["z"] < b["z"] + b["h"] + gap and b["z"] < a["z"] + a["h"] + gap)


def layout_problems(s):
    """元素超出正面、燈號互相重疊、文字壓到燈窗 / 埠 / SB 位置 / 其他文字 → 問題清單(空 = 版面正常)。"""
    p = []
    w, h = s["width_mm"], s["height_mm"]
    face_w = w - 1.6  # 帶狀凸出區左右各內縮 0.8 mm
    texts = [(t, text_rect(t)) for t in s["texts"]]
    blocks = [("燈窗", r) for r in s["windows"]] + [("埠 " + r["name"], r) for r in s["ports"]]
    if "sb_area" in s:
        blocks.append(("SB 位置", s["sb_area"]))
    for L in s["leds"]:
        if not _inside(L, w, h):
            p.append(f"燈 {L['id']} 超出正面")
    for i, a in enumerate(s["leds"]):
        for b in s["leds"][i + 1:]:
            if _overlap(a, b, gap=0.3):
                p.append(f"燈 {a['id']} 與 {b['id']} 重疊")
    for t, r in texts:
        if not (r["x"] >= 0.8 and r["x"] + r["w"] <= face_w + 0.8 and r["z"] >= 0 and r["z"] + r["h"] <= h):
            p.append(f"文字 {t['text']!r} 超出正面")
        for nm, b in blocks:
            # 列名 / 通道號 / 燈號說明本來就緊貼燈窗;只檢查不屬於燈窗說明的文字(型號、副標、埠名)
            if t["role"] in ("title", "subtitle") and _overlap(r, b):
                p.append(f"文字 {t['text']!r} 壓到{nm}")
    for i, (t1, r1) in enumerate(texts):
        for t2, r2 in texts[i + 1:]:
            if _overlap(r1, r2):
                p.append(f"文字 {t1['text']!r} 與 {t2['text']!r} 重疊")
    for i, (n1, b1) in enumerate(blocks):
        for n2, b2 in blocks[i + 1:]:
            if _overlap(b1, b2):
                p.append(f"{n1} 與 {n2} 重疊")
    zone = (BAND[0], BAND[1]) if s["type"] != "sb" else (0.0, SB_STRIP)
    parts = ([("燈 " + L["id"], L) for L in s["leds"]] + [(nm, b) for nm, b in blocks if nm != "SB 位置"]
             + [("文字 " + repr(t["text"]), r) for t, r in texts])
    for nm, r in parts:
        if r["z"] < zone[0] - 0.05 or r["z"] + r["h"] > zone[1] + 0.05:
            p.append(f"{nm} 超出{'中段凸出帶' if s['type'] != 'sb' else '端子台以下的區域'}(z {zone[0]}–{zone[1]})")
    if s["type"] != "sb":
        for t in s["terminals"].values():
            if len(t) * 1.6 * GLYPH > w - 6.0:
                p.append(f"端子標示過長:{t!r}")
    else:
        if len(s["terminals"]["top"]) * 1.2 * GLYPH > w - 3.0:
            p.append(f"端子標示過長:{s['terminals']['top']!r}")
    return p


if __name__ == "__main__":
    specs = all_specs()
    bad = 0
    for s in specs:
        probs = layout_problems(s)
        n = {k: sum(1 for L in s["leds"] if L["kind"] == k) for k in CHANNEL_KINDS}
        print(f"{s['id']:<26} {s['slug']:<28} {s['width_mm']:>5} mm  燈 {len(s['leds']):>3}  "
              + " ".join(f"{k}{v}" for k, v in n.items() if v) + ("  ✘ " + "; ".join(probs) if probs else ""))
        bad += bool(probs)
    print(f"{len(specs)} 個型號,版面問題 {bad} 個")
    sys.exit(1 if bad else 0)
