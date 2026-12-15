"""E11 H0:把 render_models.py 的算圖(PNG)整理成介面用的模型庫 plc_st/web/hw/s7_1200/。

  python tools/blender/build_models.py <算圖資料夾>   # 需要 Pillow(用算圖的 venv 即可);寫入 WebP 與 index.json
  python tools/blender/build_models.py --check        # 不需要 Pillow / Blender:index.json 與目前外觀規格一致、
                                                       # 每個型錄型號都有圖、圖檔存在且像素大小正確(tests/test_e11_h0.py 也會跑)

輸出(每個型號):
  <slug>.off.webp    正視圖底圖(所有燈熄滅,透明背景;CPU / SM 為 寬 × 104 mm、SB 為 38 × 18 mm,6 px/mm)
  <slug>.leds.webp   燈號精靈圖,寬同底圖、高為兩倍:上半 = 每顆燈以主色點亮的區塊(座標同底圖),
                     下半 = 有替代色的燈(RUN/STOP 的 STOP、DIAG / 類比通道故障)— 其餘全透明,所以檔案很小
  rail.webp          35 mm DIN 導軌一段(25 mm,可水平重複;放在模組後面,只在機架右端露出)
  index.json         型號 → 圖檔、像素大小、每顆燈的像素座標(kind + index 對應 H2 rack.channels)、spec_hash
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import s7_1200_models as SPEC  # noqa: E402

ROOT = SPEC.ROOT
OUT = os.path.join(ROOT, "plc_st", "web", "hw", "s7_1200")
LED_PAD = 2          # 燈號區塊每邊多取的像素(含 LED 周圍的一點反光)
QUALITY = {"off": 82, "leds": 88, "rail": 80}
RAIL = {"img": "rail.webp", "length_mm": 25.0, "height_mm": 35.0}
NOTICE = ("自行建模的示意外觀(Blender 程序化建模算圖),不是廠商產品照片、不含商標;外形寬度取硬體型錄,"
          "燈號與端子排列為示意(待實機)")


def files_for(s):
    return {"off": f"{s['slug']}.off.webp", "leds_img": f"{s['slug']}.leds.webp" if s["leds"] else None}


def rail_entry():
    w, h = round(RAIL["length_mm"] * SPEC.PX_PER_MM), round(RAIL["height_mm"] * SPEC.PX_PER_MM)
    # 導軌中心與模組中心同高(z = 50 mm)→ 在模組圖上的 y
    y = round((SPEC.HEIGHT_MM + SPEC.MARGIN_Y_MM - 50.0 - RAIL["height_mm"] / 2) * SPEC.PX_PER_MM, 1)
    return {"img": RAIL["img"], "w": w, "h": h, "y": y, "repeat_x": True}


def manifest(specs, render=None):
    """目前規格對應的 index.json 內容(render = 算圖資訊,--check 時沿用既有 index.json 的值)。"""
    render = render or {}
    return {
        "schema": 1,
        "catalog": "s7_1200",
        "title": "Siemens S7-1200 模組正視圖(示意)",
        "notice": NOTICE,
        "generator": "tools/blender/render_models.py + tools/blender/build_models.py",
        "blender": render.get("blender"),
        "samples": render.get("samples"),
        "px_per_mm": SPEC.PX_PER_MM,
        "margin_y_mm": SPEC.MARGIN_Y_MM,
        "led_pad_px": LED_PAD,
        "sprite": "leds_img:上半 = 主色(on),座標同底圖;下半 = 替代色(alt),y 加上底圖高 h",
        "rail": rail_entry(),
        "models": {s["id"]: SPEC.manifest_entry(s, files_for(s)) for s in specs},
    }


def dumps(data):
    """index.json 的文字:每個型號一個標頭行、每顆燈一行(diff 友善,比逐欄縮排小約三成)。"""
    def one(x):
        return json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    lines = ["{"]
    for k, v in data.items():
        if k != "models":
            lines.append(f" {one(k)}: {one(v)},")
    lines.append(' "models": {')
    mids = list(data["models"])
    for j, mid in enumerate(mids):
        m = data["models"][mid]
        head = one({k: v for k, v in m.items() if k != "leds"})[:-1]
        lines.append(f"  {one(mid)}: {head},\"leds\":[")
        lines += [f"   {one(L)}" + ("," if i < len(m["leds"]) - 1 else "") for i, L in enumerate(m["leds"])]
        lines.append("  ]}" + ("," if j < len(mids) - 1 else ""))
    lines += [" }", "}"]
    text = "\n".join(lines) + "\n"
    assert json.loads(text) == data
    return text


# ---------------------------------------------------------------- WebP 大小(不需要 Pillow)
def webp_size(path):
    """讀 WebP 檔頭的像素大小(VP8X / VP8L / VP8)。"""
    with open(path, "rb") as f:
        b = f.read(40)
    if len(b) < 30 or b[:4] != b"RIFF" or b[8:12] != b"WEBP":
        raise ValueError(f"{path}: 不是 WebP 檔")
    chunk = b[12:16]
    if chunk == b"VP8X":
        return 1 + int.from_bytes(b[24:27], "little"), 1 + int.from_bytes(b[27:30], "little")
    if chunk == b"VP8L":
        bits = int.from_bytes(b[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8 ":
        return int.from_bytes(b[26:28], "little") & 0x3FFF, int.from_bytes(b[28:30], "little") & 0x3FFF
    raise ValueError(f"{path}: 不支援的 WebP 格式 {chunk!r}")


def check(out=OUT):
    """index.json 與目前規格一致、圖檔齊全且大小正確、資料夾沒有多餘檔案 → 問題清單(空 = OK)。"""
    p = []
    path = os.path.join(out, "index.json")
    try:
        with open(path, encoding="utf-8") as f:
            have = json.load(f)
    except (OSError, ValueError) as e:
        return [f"讀不到 {os.path.relpath(path, ROOT)}:{e}"]
    specs = SPEC.all_specs()
    want = manifest(specs, have)
    for k in want:
        if k != "models" and have.get(k) != want[k]:
            p.append(f"index.json 的 {k} 與規格不同:{have.get(k)!r} ≠ {want[k]!r}")
    if not have.get("blender") or not have.get("samples"):
        p.append("index.json 缺少算圖資訊(blender / samples)")
    hm = have.get("models", {})
    for mid in sorted(set(want["models"]) - set(hm)):
        p.append(f"缺少型號 {mid} 的模型圖(python tools/blender/render_models.py … --only \"{mid}\")")
    for mid in sorted(set(hm) - set(want["models"])):
        p.append(f"index.json 有型錄中沒有的型號 {mid}")
    expected_files = {"index.json", want["rail"]["img"]}
    for mid, w in want["models"].items():
        h = hm.get(mid)
        if h is None:
            continue
        if h.get("spec_hash") != w["spec_hash"]:
            p.append(f"{mid}:外觀規格已變更(spec_hash {h.get('spec_hash')} → {w['spec_hash']}),請重新算圖")
        elif h != w:
            diff = sorted(k for k in set(h) | set(w) if h.get(k) != w.get(k))
            p.append(f"{mid}:index.json 與規格不同({', '.join(diff)})")
        for key, mult in (("off", 1), ("leds_img", 2)):
            fn = w.get(key)
            if not fn:
                continue
            expected_files.add(fn)
            fp = os.path.join(out, fn)
            if not os.path.exists(fp):
                p.append(f"{mid}:缺少圖檔 {fn}")
                continue
            try:
                size = webp_size(fp)
            except ValueError as e:
                p.append(str(e))
                continue
            if size != (w["w"], w["h"] * mult):
                p.append(f"{mid}:{fn} 大小 {size[0]}×{size[1]},應為 {w['w']}×{w['h'] * mult}")
    rp = os.path.join(out, want["rail"]["img"])
    if not os.path.exists(rp):
        p.append(f"缺少 {want['rail']['img']}")
    elif webp_size(rp) != (want["rail"]["w"], want["rail"]["h"]):
        p.append(f"{want['rail']['img']} 大小不符")
    extra = sorted(set(os.listdir(out)) - expected_files)
    if extra:
        p.append(f"{os.path.relpath(out, ROOT)} 有多餘的檔案:{', '.join(extra)}")
    return p


# ---------------------------------------------------------------- 打包(需要 Pillow)
def build(src, out=OUT):
    from PIL import Image

    with open(os.path.join(src, "render_meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    specs = SPEC.all_specs()
    missing = [s["id"] for s in specs if meta["models"].get(s["id"], {}).get("spec_hash") != s["spec_hash"]]
    if missing:
        raise SystemExit(f"這些型號沒有算圖或規格已變更,請先重新算圖:{', '.join(missing)}")
    os.makedirs(out, exist_ok=True)
    for fn in os.listdir(out):  # 只保留這次產生的檔案
        os.remove(os.path.join(out, fn))
    total = 0
    for s in specs:
        w, h = SPEC.image_size(s)
        off = Image.open(os.path.join(src, f"{s['slug']}.off.png")).convert("RGBA")
        if off.size != (w, h):
            raise SystemExit(f"{s['id']}:算圖大小 {off.size} ≠ 規格 {(w, h)}")
        f = files_for(s)
        off.save(os.path.join(out, f["off"]), "WEBP", quality=QUALITY["off"], method=6)
        if f["leds_img"]:
            sheet = Image.new("RGBA", (w, 2 * h), (0, 0, 0, 0))
            for state, dy in (("on", 0), ("alt", h)):
                fp = os.path.join(src, f"{s['slug']}.{state}.png")
                if not os.path.exists(fp):
                    continue
                im = Image.open(fp).convert("RGBA")
                for L in s["leds"]:
                    if state == "alt" and "alt" not in L:
                        continue
                    r = SPEC.to_px(s, L)
                    box = (max(0, int(r["x"]) - LED_PAD), max(0, int(r["y"]) - LED_PAD),
                           min(w, int(r["x"] + r["w"] + 0.999) + LED_PAD), min(h, int(r["y"] + r["h"] + 0.999) + LED_PAD))
                    sheet.paste(im.crop(box), (box[0], box[1] + dy))
            sheet.save(os.path.join(out, f["leds_img"]), "WEBP", quality=QUALITY["leds"], method=6)
        total += sum(os.path.getsize(os.path.join(out, x)) for x in f.values() if x)
    rail = Image.open(os.path.join(src, "rail.png")).convert("RGBA")
    rail.save(os.path.join(out, RAIL["img"]), "WEBP", quality=QUALITY["rail"], method=6)
    data = manifest(specs, meta)
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(dumps(data))
    total += os.path.getsize(os.path.join(out, RAIL["img"])) + os.path.getsize(os.path.join(out, "index.json"))
    print(f"wrote {len(specs)} 個型號 → {os.path.relpath(out, ROOT)}(合計 {total / 1024:.0f} KB)")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--check" in argv:
        probs = check()
        for x in probs:
            print("✘", x, file=sys.stderr)
        if not probs:
            print(f"{os.path.relpath(OUT, ROOT)} OK")
        return 1 if probs else 0
    if not argv:
        print(__doc__)
        return 2
    build(argv[0])
    probs = check()
    for x in probs:
        print("✘", x, file=sys.stderr)
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
