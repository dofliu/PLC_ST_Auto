"""E11 H0:依 s7_1200_models.py 的外觀規格,用 Blender(bpy,無頭 Cycles)為每個型號算正視圖。

    # Python 3.13 獨立 venv:pip install bpy==5.3.0 pillow
    python tools/blender/render_models.py <輸出資料夾> [--samples 32] [--only 型號代號,…] [--rail]

每個型號輸出(PNG,不進版本控制;再由 build_models.py 轉成 WebP 與 index.json):
    <slug>.off.png   正交正視圖、透明背景、所有燈熄滅(介面底圖)
    <slug>.on.png    所有燈以主色點亮(綠 / 黃 / 紅)
    <slug>.alt.png   有第二種顏色的燈改亮替代色(CPU RUN/STOP 的 STOP 黃、SM DIAG 與類比通道故障紅);沒有就不產生
    rail.png         35 mm DIN 導軌一段(25 mm,可水平重複)— 加 --rail 時
    render_meta.json 每個型號的 spec_hash、算圖張數、LED 投影座標與規格的最大誤差(px)

原型 prototypes/s7_1200/build_rack.py(使用者已檢視)的材質、門蓋、燈窗與 RJ45 做法沿用;改為「一次一個模組、
左右不留白」,介面可把模組圖直接並排成任意機架。LED 位置以規格為準,算圖後把 Blender 投影的外框與規格換算的
像素座標比對,誤差超過 0.6 px 就中止(index.json 的座標因此不需要 Blender 也能重算)。
外觀為自行建模的示意圖,不含廠商商標;燈號與端子排列為示意。
"""
import json
import math
import os
import sys
import time

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s7_1200_models as SPEC  # noqa: E402

MM = 0.001
DEPTH = 75.0
BAND_PROTRUDE = 2.5
GAP = 0.35  # 模組之間的細縫
LED_STRENGTH = float(sys.argv[sys.argv.index("--led-strength") + 1]) if "--led-strength" in sys.argv else 1.0
# 色調:原型用 AgX,但 AgX 會把高飽和的亮燈「內縮」成粉色(綠燈中心 (185, 230, 179)、紅 (250, 158, 145)、黃 (235, 213, 168),
# 降低發光強度也一樣),介面上綠 / 黃 / 紅不易分辨 → 改 Standard(外殼幾乎不變,亮燈 (73, 255, 102) / (255, 80, 61) / 黃)。
VIEW_TRANSFORM = "Standard"


def _arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


# ------------------------------------------------------------------ 場景
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = VIEW_TRANSFORM
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.color = (0.02, 0.021, 0.023)
    return sc


def mat(name, color, rough=0.5, metal=0.0, coat=0.0, emit=None, strength=0.0, bump=0.0):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["Coat Weight"].default_value = coat
    if emit:
        p.inputs["Emission Color"].default_value = (*emit, 1)
        p.inputs["Emission Strength"].default_value = strength
    if bump:  # 塑膠表面細微顆粒
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = 2500.0
        tex.inputs["Detail"].default_value = 4.0
        bmp = nt.nodes.new("ShaderNodeBump")
        bmp.inputs["Strength"].default_value = bump
        bmp.inputs["Distance"].default_value = 0.00004
        nt.links.new(tex.outputs["Fac"], bmp.inputs["Height"])
        nt.links.new(bmp.outputs["Normal"], p.inputs["Normal"])
    return m


def materials():
    return {
        "housing": mat("housing", (0.045, 0.05, 0.055), rough=0.42, bump=0.25),
        "door": mat("door", (0.075, 0.08, 0.087), rough=0.5, bump=0.3),
        "band": mat("band", (0.055, 0.06, 0.066), rough=0.38, bump=0.2),
        "label": mat("label", (0.3, 0.31, 0.32), rough=0.65),
        "print": mat("print", (0.92, 0.93, 0.93), rough=0.6),
        "print_dark": mat("print_dark", (0.02, 0.02, 0.02), rough=0.6),
        "window": mat("window", (0.004, 0.004, 0.005), rough=0.06, coat=1.0),
        "led_off": mat("led_off", (0.03, 0.06, 0.035), rough=0.15, coat=0.6),
        "g": mat("led_g", (0.02, 0.35, 0.04), rough=0.2, emit=(0.04, 1.0, 0.08), strength=LED_STRENGTH),
        "y": mat("led_y", (0.5, 0.3, 0.02), rough=0.2, emit=(1.0, 0.55, 0.0), strength=LED_STRENGTH),
        "r": mat("led_r", (0.5, 0.04, 0.02), rough=0.2, emit=(1.0, 0.03, 0.02), strength=LED_STRENGTH),
        "metal": mat("metal", (0.75, 0.75, 0.74), rough=0.28, metal=1.0),
        "gold": mat("gold", (1.0, 0.76, 0.33), rough=0.25, metal=1.0),
        "rail": mat("rail", (0.72, 0.73, 0.74), rough=0.62, metal=0.9, bump=0.15),  # 鍍鋅鋼(原型 0.33 正視時反射出燈的形狀)
        "hole": mat("hole", (0.005, 0.005, 0.005), rough=0.9),
        "terminal": mat("terminal", (0.03, 0.032, 0.035), rough=0.55),
    }


def box(name, sx, sy, sz, x, y, z, material, bevel=0.0, segments=3):
    """sx/sy/sz/x/y/z 以 mm 為單位;(x, y, z) 為中心。X = 寬(左 → 右)、Y = 深(負值朝前)、Z = 高。"""
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x * MM, y * MM, z * MM))
    o = bpy.context.active_object
    o.name = name
    o.scale = (sx * MM, sy * MM, sz * MM)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        b = o.modifiers.new("bevel", "BEVEL")
        b.width = bevel * MM
        b.segments = segments
        b.harden_normals = True
        b.limit_method = "ANGLE"
    o.data.shade_smooth()
    o.data.materials.append(material)
    return o


def cyl(name, r, depth, x, y, z, material, verts=20):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r * MM, depth=depth * MM,
                                        location=(x * MM, y * MM, z * MM), rotation=(math.pi / 2, 0, 0))
    o = bpy.context.active_object
    o.name = name
    o.data.shade_smooth()
    o.data.materials.append(material)
    return o


def text(body, size, x, y, z, material, align="CENTER"):
    if not body:
        return None
    cu = bpy.data.curves.new(f"t_{body[:12]}", "FONT")
    cu.body = body
    cu.size = size * MM
    cu.extrude = 0.02 * MM
    cu.align_x = align
    cu.align_y = "CENTER"
    o = bpy.data.objects.new(f"txt_{body[:12]}", cu)
    o.location = (x * MM, y * MM, z * MM)
    o.rotation_euler = (math.pi / 2, 0, 0)  # 字面朝 -Y(正面)
    o.data.materials.append(material)
    bpy.context.scene.collection.objects.link(o)
    return o


# ------------------------------------------------------------------ 依規格建模
def build_face(s, M, front):
    """燈窗、燈、文字、PROFINET 埠(規格座標 x / z 為左下角 mm,front 為該面的 y)。回傳 [(燈規格, 物件)]。"""
    for i, r in enumerate(s["windows"]):
        box(f"win{i}", r["w"], 0.5, r["h"], r["x"] + r["w"] / 2, front - 0.1, r["z"] + r["h"] / 2, M["window"],
            bevel=0.4 if r["h"] > 3 else 0.25, segments=2)
    leds = []
    for L in s["leds"]:
        o = box(f"LED|{L['id']}", L["w"], 0.6, L["h"], L["x"] + L["w"] / 2, front - 0.5, L["z"] + L["h"] / 2,
                M["led_off"], bevel=0.25 if L["h"] > 1.3 else 0.18, segments=2)
        leds.append((L, o))
    for t in s["texts"]:
        text(t["text"], t["size"], t["x"], front - 0.05, t["z"], M["print"], t["align"])
    for i, p in enumerate(s["ports"]):
        rx, rz = p["x"] + p["w"] / 2, p["z"] + p["h"] / 2
        box(f"rj45_frame{i}", p["w"], 0.8, p["h"], rx, front - 0.2, rz, M["door"], bevel=0.6)
        box(f"rj45_hole{i}", p["w"] - 3.4, 2.0, p["h"] - 3.6, rx, front + 0.4, rz - 0.6, M["hole"], bevel=0.5)
        for k in range(8):
            box(f"rj45_pin{i}_{k}", 0.45, 0.4, 2.6, rx - 3.9 + k * 1.1, front + 0.6, rz + 2.2, M["gold"])
    return leds


def build_module(s, M):
    """CPU / SM:外殼、中段凸出帶、上下端子門蓋(端子標示)、規格元素;CPU 另有訊號板蓋板。"""
    w = s["width_mm"] - GAP
    cx = s["width_mm"] / 2
    front = -DEPTH
    box("body", w, DEPTH, 100, cx, -DEPTH / 2, 50, M["housing"], bevel=1.2)
    band_front = front - BAND_PROTRUDE
    b0, b1 = SPEC.BAND
    box("band", w - 1.6, BAND_PROTRUDE + 1, b1 - b0, cx, front - BAND_PROTRUDE / 2 + 0.5, (b0 + b1) / 2, M["band"], bevel=0.8)
    for nm, zc in (("top", SPEC.DOOR_TOP), ("bot", SPEC.DOOR_BOT)):
        box(f"door_{nm}", w - 2.2, 1.6, 16.5, cx, front - 0.5, zc, M["door"], bevel=0.6)
        hz = zc + (7.2 if nm == "top" else -7.2)  # 鉸鏈側細紋
        for k in range(int((w - 8) / 1.6)):
            box(f"{nm}_rib{k}", 0.6, 0.4, 1.0, 4.5 + k * 1.6, front - 1.35, hz, M["housing"])
        lz = zc - (1.8 if nm == "top" else -1.8)  # 端子標籤條 + 端子編號
        box(f"{nm}_label", w - 6, 0.25, 4.2, cx, front - 1.38, lz, M["label"], bevel=0.15, segments=1)
        text(s["terminals"]["top" if nm == "top" else "bottom"], 1.6, cx, front - 1.53, lz, M["print_dark"])
        box(f"{nm}_notch", 6, 0.5, 1.2, cx, front - 1.2, zc + (-7.4 if nm == "top" else 7.4), M["hole"], bevel=0.3)
    if "sb_area" in s:  # 訊號板蓋板(凹槽):裝了 SB 時介面把 SB 圖疊在這個位置
        r = s["sb_area"]
        box("sb_cover", r["w"], 0.6, r["h"], r["x"] + r["w"] / 2, band_front - 0.05, r["z"] + r["h"] / 2, M["door"], bevel=0.5)
        box("sb_slot", 6, 0.3, 1.0, r["x"] + r["w"] / 2, band_front - 0.4, r["z"] + 0.8, M["hole"], bevel=0.2)
    return build_face(s, M, band_front)


def build_signal_board(s, M):
    """訊號板正面(38 × 18 mm,裝在 CPU 中央 SB 開口):面板、上緣端子台(螺絲 + 端子編號)、燈窗與型號。"""
    w, h = s["width_mm"], s["height_mm"]
    front = -21.0
    box("sb_plate", w - 0.3, 2.0, h - 0.3, w / 2, front + 1.0, h / 2, M["door"], bevel=0.45)
    strip = SPEC.SB_STRIP
    th = h - strip - 0.3
    box("sb_terminal", w - 1.6, 2.4, th, w / 2, front - 0.6, strip + th / 2 + 0.1, M["terminal"], bevel=0.35)
    label = s["terminals"]["top"]
    n = max(len(label.split()), 1)
    for k in range(n):  # 螺絲孔(每個端子一顆)
        xk = 2.2 + (w - 4.4) * (k + 0.5) / n
        cyl(f"sb_screw{k}", 0.55, 0.6, xk, front - 1.9, strip + th * 0.68, M["metal"])
    text(label, 1.2, w / 2, front - 1.85, strip + th * 0.27, M["print"])
    return build_face(s, M, front - 0.0)


def build_rail(M, length=25.0):
    """35 mm 頂帽型 DIN 導軌一段(中心 z = 50,與模組中心同高)。"""
    box("rail_web", length + 0.02, 1.0, 27, length / 2, 7.0, 50, M["rail"])
    for zz in (50 + 16.0, 50 - 16.0):
        box(f"rail_lip{zz}", length + 0.02, 7.5, 1.0, length / 2, 3.2, zz, M["rail"])
    box("rail_slot", 15, 1.2, 5.2, length / 2, 6.9, 50, M["hole"], bevel=1.0)


# ------------------------------------------------------------------ 燈光 / 相機 / 算圖
def area(name, loc, size, power, target):
    L = bpy.data.lights.new(name, "AREA")
    L.size = size
    L.energy = power
    o = bpy.data.objects.new(name, L)
    o.location = loc
    bpy.context.scene.collection.objects.link(o)
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return o


def lights(cx_mm, cz_mm, symmetric=False):
    """與原型正視圖相同的三盞面光源,位置相對於模組中心 → 每個模組打光一致、並排時沒有接縫。
    symmetric:主光 / 補光放在正中(導軌圖要水平重複,左右亮度必須相同,否則每 25 mm 一道明暗接縫)。"""
    cx, cz = cx_mm * MM, cz_mm * MM
    t = (cx, 0.0, cz)
    area("key", (cx if symmetric else cx - 0.25, -0.55, cz + 0.40), 0.35, 4.5, t)
    area("fill", (cx if symmetric else cx + 0.45, -0.40, cz + 0.07), 0.5, 2.0, t)
    area("top", (cx, -0.15, cz + 0.55), 0.6, 3.0, t)


def camera(s):
    """正交正視相機:寬 = 模組寬(左右不留白),高 = 模組高 + 上下留白;像素 = mm × PX_PER_MM。"""
    sc = bpy.context.scene
    rx, ry = SPEC.image_size(s)
    view_w = s["width_mm"]
    my = 0.0 if s["type"] == "sb" else SPEC.MARGIN_Y_MM
    cz = (s["height_mm"] + 2 * my) / 2 - my
    cam = bpy.data.cameras.new("front")
    cam.type = "ORTHO"
    cam.sensor_fit = "HORIZONTAL"
    cam.ortho_scale = view_w * MM
    cam.clip_start, cam.clip_end = 0.01, 10
    o = bpy.data.objects.new("front", cam)
    sc.collection.objects.link(o)
    o.location = (view_w / 2 * MM, -0.6, cz * MM)
    o.rotation_euler = (math.pi / 2, 0, 0)  # 看向 +Y
    sc.camera = o
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    sc.render.resolution_percentage = 100
    return o


def set_leds(leds, M, state):
    """state: off / on(主色)/ alt(有替代色的燈亮替代色,其他熄滅)。"""
    for L, o in leds:
        color = None if state == "off" else L["on"] if state == "on" else L.get("alt")
        o.data.materials[0] = M[color] if color else M["led_off"]


def projected(leds, cam):
    """Blender 投影的 LED 外框(px,左上角原點)。"""
    sc = bpy.context.scene
    rx, ry = sc.render.resolution_x, sc.render.resolution_y
    out = {}
    for L, o in leds:
        pts = [world_to_camera_view(sc, cam, o.matrix_world @ Vector(c)) for c in o.bound_box]
        xs, ys = [p.x * rx for p in pts], [(1 - p.y) * ry for p in pts]
        out[L["id"]] = {"x": min(xs), "y": min(ys), "w": max(xs) - min(xs), "h": max(ys) - min(ys)}
    return out


def render(path):
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def render_model(s, out, samples):
    sc = reset()
    sc.cycles.samples = samples
    M = materials()
    leds = build_signal_board(s, M) if s["type"] == "sb" else build_module(s, M)
    cam = camera(s)
    my = 0.0 if s["type"] == "sb" else SPEC.MARGIN_Y_MM
    lights(s["width_mm"] / 2, (s["height_mm"] + 2 * my) / 2 - my)
    bpy.context.view_layer.update()
    proj = projected(leds, cam)
    err = 0.0
    for L, _ in leds:
        want = SPEC.to_px(s, L)
        got = proj[L["id"]]
        err = max(err, *(abs(want[k] - got[k]) for k in ("x", "y", "w", "h")))
    if err > 0.6:
        raise SystemExit(f"{s['id']}: LED 投影座標與規格相差 {err:.2f} px(> 0.6)")
    files = []
    for state in ("off", "on", "alt"):
        if state == "on" and not leds:
            continue
        if state == "alt" and not any("alt" in L for L, _ in leds):
            continue
        set_leds(leds, M, state)
        p = os.path.join(out, f"{s['slug']}.{state}.png")
        render(p)
        files.append(os.path.basename(p))
    return {"spec_hash": s["spec_hash"], "files": files, "led_error_px": round(err, 3)}


def render_rail(out, samples):
    sc = reset()
    sc.cycles.samples = samples
    M = materials()
    build_rail(M)
    s = {"type": "rail", "width_mm": 25.0, "height_mm": 35.0}
    cam = bpy.data.cameras.new("front")
    cam.type = "ORTHO"
    cam.sensor_fit = "HORIZONTAL"
    cam.ortho_scale = s["width_mm"] * MM
    o = bpy.data.objects.new("front", cam)
    sc.collection.objects.link(o)
    o.location = (12.5 * MM, -0.6, 50 * MM)
    o.rotation_euler = (math.pi / 2, 0, 0)
    sc.camera = o
    sc.render.resolution_x = round(25.0 * SPEC.PX_PER_MM)
    sc.render.resolution_y = round(35.0 * SPEC.PX_PER_MM)
    lights(12.5, 50.0, symmetric=True)
    render(os.path.join(out, "rail.png"))


def main():
    out = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "hw_render"
    samples = int(_arg("--samples", 32))
    only = {x.strip().lower() for x in _arg("--only", "").split(",") if x.strip()}
    os.makedirs(out, exist_ok=True)
    meta_path = os.path.join(out, "render_meta.json")
    meta = {}
    if os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
    meta.setdefault("models", {})
    meta["blender"] = bpy.app.version_string
    meta["samples"] = samples
    meta["view_transform"] = VIEW_TRANSFORM
    meta["led_strength"] = LED_STRENGTH
    specs = SPEC.all_specs()
    bad = {s["id"]: SPEC.layout_problems(s) for s in specs}
    bad = {k: v for k, v in bad.items() if v}
    if bad:
        raise SystemExit("版面問題(先修 s7_1200_models.py):" + json.dumps(bad, ensure_ascii=False, indent=1))
    t0 = time.time()
    for s in specs:
        if only and s["id"].lower() not in only and s["slug"] not in only:
            continue
        t1 = time.time()
        meta["models"][s["id"]] = render_model(s, out, samples)
        print(f"[{time.time() - t0:7.1f}s] {s['id']:<26} {time.time() - t1:5.1f}s  "
              f"LED 誤差 {meta['models'][s['id']]['led_error_px']} px", flush=True)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
    if "--rail" in sys.argv:
        render_rail(out, samples)
        meta["rail"] = True
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
