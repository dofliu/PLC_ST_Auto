"""S7-1200 風格機架(示意模型,不含廠商商標)— Blender 程序化建模 + 算圖 + LED 座標匯出。

    python build_rack.py <輸出資料夾> [--samples 96] [--hero-only|--front-only]

輸出:
    hero.png          透視「照片風格」:機架裝在配電盤背板與線槽之間,部分 LED 亮
    front_off.png     正視正交投影、透明背景、所有 LED 熄滅(介面底圖)
    front_on.png      同上,所有 LED 點亮(介面依變數狀態逐顆「挖」出亮的區塊)
    leds.json         每顆 LED 在正視圖中的像素位置/大小、顏色、所屬模組與通道

尺寸依公開型錄外形(CPU 1214C 110×100×75 mm、SM 122x/1231 45×100×75 mm);
細部(門蓋、標籤條、LED 排列)為示意,不代表實機的每個細節。
"""
import json
import math
import os
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

MM = 0.001
OUT = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "out"
SAMPLES = int(sys.argv[sys.argv.index("--samples") + 1]) if "--samples" in sys.argv else 96
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
COL = scene.collection

# ------------------------------------------------------------------ materials
def mat(name, color, rough=0.5, metal=0.0, coat=0.0, emit=None, strength=0.0, transmission=0.0, bump=0.0):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["Coat Weight"].default_value = coat
    p.inputs["Transmission Weight"].default_value = transmission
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


M = {
    "housing": mat("housing", (0.045, 0.05, 0.055), rough=0.42, bump=0.25),
    "door": mat("door", (0.075, 0.08, 0.087), rough=0.5, bump=0.3),
    "band": mat("band", (0.055, 0.06, 0.066), rough=0.38, bump=0.2),
    "label": mat("label", (0.3, 0.31, 0.32), rough=0.65),
    "print": mat("print", (0.92, 0.93, 0.93), rough=0.6),
    "print_dark": mat("print_dark", (0.02, 0.02, 0.02), rough=0.6),
    "window": mat("window", (0.004, 0.004, 0.005), rough=0.06, coat=1.0),
    "led_off": mat("led_off", (0.03, 0.06, 0.035), rough=0.15, coat=0.6),
    "led_g": mat("led_g", (0.05, 1.0, 0.1), rough=0.2, emit=(0.04, 1.0, 0.08), strength=2.2),
    "led_y": mat("led_y", (1.0, 0.7, 0.05), rough=0.2, emit=(1.0, 0.55, 0.0), strength=2.2),
    "led_r": mat("led_r", (1.0, 0.08, 0.05), rough=0.2, emit=(1.0, 0.03, 0.02), strength=2.2),
    "metal": mat("metal", (0.75, 0.75, 0.74), rough=0.28, metal=1.0),
    "gold": mat("gold", (1.0, 0.76, 0.33), rough=0.25, metal=1.0),
    "rail": mat("rail", (0.8, 0.81, 0.82), rough=0.33, metal=1.0),
    "plate": mat("plate", (0.55, 0.57, 0.58), rough=0.5, metal=0.85, bump=0.15),
    "duct": mat("duct", (0.42, 0.43, 0.44), rough=0.55, bump=0.2),
    "hole": mat("hole", (0.005, 0.005, 0.005), rough=0.9),
}
LED_ON = {"g": M["led_g"], "y": M["led_y"], "r": M["led_r"]}


# ------------------------------------------------------------------ geometry helpers
def box(name, sx, sy, sz, x, y, z, material, bevel=0.0, segments=3):
    """sx/sy/sz/x/y/z 以 mm 為單位;(x, y, z) 為中心。X=寬(左→右)、Y=深(負值朝前)、Z=高。"""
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


def cyl(name, r, depth, x, y, z, material, axis="Y", verts=24):
    rot = {"Y": (math.pi / 2, 0, 0), "Z": (0, 0, 0), "X": (0, math.pi / 2, 0)}[axis]
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r * MM, depth=depth * MM,
                                        location=(x * MM, y * MM, z * MM), rotation=rot)
    o = bpy.context.active_object
    o.name = name
    o.data.shade_smooth()
    o.data.materials.append(material)
    return o


def text(body, size, x, y, z, material=None, align="CENTER", bold=False):
    cu = bpy.data.curves.new(f"t_{body[:12]}", "FONT")
    cu.body = body
    cu.size = size * MM
    cu.extrude = 0.02 * MM
    cu.align_x = align
    cu.align_y = "CENTER"
    if bold:
        cu.offset = 0.0
    o = bpy.data.objects.new(f"txt_{body[:12]}", cu)
    o.location = (x * MM, y * MM, z * MM)
    o.rotation_euler = (math.pi / 2, 0, 0)  # 字面朝 -Y(正面)
    o.data.materials.append(material or M["print"])
    COL.objects.link(o)
    return o


LEDS = []  # (object, id, color, module, group, channel)


def led(mod_id, group, ch, color, x, z, front_y, w=2.6, h=1.6):
    o = box(f"LED|{mod_id}|{group}|{ch}", w, 0.6, h, x, front_y - 0.15, z, M["led_off"], bevel=0.25, segments=2)
    LEDS.append({"obj": o, "id": f"{mod_id}:{group}{'' if ch == '' else '.' + str(ch)}", "color": color,
                 "module": mod_id, "group": group, "channel": ch})
    return o


# ------------------------------------------------------------------ module builder
DEPTH = 75.0
BAND_PROTRUDE = 2.5


def module(mod_id, x0, width, title, subtitle, kind):
    """在 x0(左邊緣 mm)建立一個模組。kind: cpu | di16 | dq16 | ai4。回傳模組正面 y。"""
    cx = x0 + width / 2
    gap = 0.35  # 模組之間的細縫
    w = width - gap
    front = -DEPTH
    box(f"{mod_id}_body", w, DEPTH, 100, cx, -DEPTH / 2, 50, M["housing"], bevel=1.2)
    # 中段凸出帶(LED 與標示)
    band_front = front - BAND_PROTRUDE
    box(f"{mod_id}_band", w - 1.6, BAND_PROTRUDE + 1, 58, cx, front - BAND_PROTRUDE / 2 + 0.5, 50, M["band"], bevel=0.8)
    # 上下門蓋(可掀式,示意)
    for nm, zc in (("top", 90.5), ("bot", 9.5)):
        box(f"{mod_id}_door_{nm}", w - 2.2, 1.6, 16.5, cx, front - 0.5, zc, M["door"], bevel=0.6)
        # 鉸鏈側細紋
        hz = zc + (7.2 if nm == "top" else -7.2)
        for k in range(int((w - 8) / 1.6)):
            box(f"{mod_id}_{nm}_rib{k}", 0.6, 0.4, 1.0, x0 + 4.5 + k * 1.6, front - 1.35, hz, M["housing"])
        # 端子標籤條(淺灰)+ 端子編號小字
        lz = zc - (1.8 if nm == "top" else -1.8)
        box(f"{mod_id}_{nm}_label", w - 6, 0.25, 4.2, cx, front - 1.38, lz, M["label"], bevel=0.15, segments=1)
        marks = {"cpu": ("L+  M  PE  1M  .0 .1 .2 .3 .4 .5 .6 .7  .0 .1 .2 .3 .4 .5",
                         "3L+ 3M   .0 .1 .2 .3 .4 .5 .6 .7  .0 .1   2M 0 1"),
                 "di16": ("1M  .0 .1 .2 .3 .4 .5 .6 .7", "2M  .0 .1 .2 .3 .4 .5 .6 .7"),
                 "dq16": ("1L+ .0 .1 .2 .3 .4 .5 .6 .7", "2L+ .0 .1 .2 .3 .4 .5 .6 .7"),
                 "ai4": ("L+ M  0+ 0- 1+ 1-", "2+ 2- 3+ 3-")}[kind]
        text(marks[0 if nm == "top" else 1], 1.6, cx, front - 1.53, lz, M["print_dark"])
        # 門蓋缺口(手指扣)
        box(f"{mod_id}_{nm}_notch", 6, 0.5, 1.2, cx, front - 1.2, zc + (-7.4 if nm == "top" else 7.4), M["hole"], bevel=0.3)
    # 頂面/底面散熱槽
    for zf in (100.0, 0.0):
        for k in range(int((w - 10) / 3.2)):
            box(f"{mod_id}_vent{zf}_{k}", 1.4, 22, 0.8, x0 + 6 + k * 3.2, -DEPTH + 18, zf + (-0.3 if zf else 0.3), M["hole"], bevel=0.3)
    # 模組名稱
    yb = band_front - 0.02
    text(title, 3.0 if kind == "cpu" else 2.4, cx if kind != "cpu" else x0 + 24, yb, 46 if kind == "cpu" else 43, align="CENTER")
    text(subtitle, 1.9, cx if kind != "cpu" else x0 + 24, yb, 41.5 if kind == "cpu" else 39, align="CENTER")

    def window(xc, zc, ww, hh):
        box(f"{mod_id}_win_{xc:.0f}_{zc:.0f}", ww, 0.5, hh, xc, band_front - 0.1, zc, M["window"], bevel=0.4, segments=2)

    def led_rows(rows, xl, z_top, pitch=4.3, label_left=None):
        # rows: [(group, n, color)];每列由 xl 起,通道號標在第一列上方;黑色燈窗依 LED 範圍產生
        nmax = max(n for _, n, _ in rows)
        x_end = xl + (nmax - 1) * pitch
        z_bot = z_top - (len(rows) - 1) * 3.4
        window((xl + x_end) / 2, (z_top + z_bot) / 2 + 1.0, x_end - xl + 6.0, z_top - z_bot + 8.0)
        for ri, (grp, n, color) in enumerate(rows):
            zr = z_top - ri * 3.4
            for ch in range(n):
                led(mod_id, grp, ch, color, xl + ch * pitch, zr, band_front - 0.35)
            if label_left:
                text(grp, 1.4, xl - 4.6, band_front - 0.05, zr, align="RIGHT")
        for ch in range(max(n for _, n, _ in rows)):
            text(f".{ch}", 1.3, xl + ch * pitch, band_front - 0.5, z_top + 2.7)

    if kind == "cpu":
        # 狀態燈
        for i, (grp, color, lab) in enumerate((("RUN", "g", "RUN/STOP"), ("ERROR", "r", "ERROR"), ("MAINT", "y", "MAINT"))):
            z = 71 - i * 4.6
            window(x0 + 9.5, z, 5.0, 3.4)
            led(mod_id, grp, "", color, x0 + 9.5, z, band_front - 0.35)
            text(lab, 1.5, x0 + 13.5, band_front - 0.05, z, align="LEFT")
        # DI / DQ 燈號窗
        led_rows([("DIa", 8, "g"), ("DIb", 6, "g")], x0 + 62, 73.0, label_left=True)
        led_rows([("DQa", 8, "g"), ("DQb", 2, "g")], x0 + 62, 29.4, label_left=True)
        # Signal Board 蓋板(凹槽)
        box(f"{mod_id}_sb", 40, 0.6, 18, x0 + 72, band_front - 0.05, 50.5, M["door"], bevel=0.5)
        box(f"{mod_id}_sb_slot", 6, 0.3, 1.0, x0 + 72, band_front - 0.4, 42.3, M["hole"], bevel=0.2)
        # PROFINET RJ45
        rx, rz = x0 + 14, 30.0
        box(f"{mod_id}_rj45_frame", 15, 0.8, 13, rx, band_front - 0.2, rz, M["door"], bevel=0.6)
        box(f"{mod_id}_rj45_hole", 11.6, 2.0, 9.4, rx, band_front + 0.4, rz - 0.6, M["hole"], bevel=0.5)
        for k in range(8):
            box(f"{mod_id}_rj45_pin{k}", 0.45, 0.4, 2.6, rx - 3.9 + k * 1.1, band_front + 0.6, rz + 2.2, M["gold"])
        led(mod_id, "LINK", "", "g", rx - 5.2, rz + 5.4, band_front - 0.35, w=1.6, h=1.2)
        led(mod_id, "RXTX", "", "y", rx + 5.2, rz + 5.4, band_front - 0.35, w=1.6, h=1.2)
        text("X1 P1", 1.4, rx, band_front - 0.05, rz - 8.2)
    else:
        group = {"di16": ("DIa", "DIb"), "dq16": ("DQa", "DQb"), "ai4": ("AI",)}[kind]
        if kind == "ai4":
            led_rows([("AI", 4, "g")], cx - 6.45, 72.4, pitch=4.3)
        else:
            led_rows([(group[0], 8, "g"), (group[1], 8, "g")], cx - 15.05, 72.6)
            for i, g in enumerate(group):
                text(g[-1], 1.3, x0 + 3.4, band_front - 0.05, 72.6 - i * 3.4, align="CENTER")
        window(cx - 10, 56.5, 5.0, 3.4)
        led(mod_id, "DIAG", "", "g", cx - 10, 56.5, band_front - 0.35)
        text("DIAG", 1.5, cx - 6.2, band_front - 0.05, 56.5, align="LEFT")
    return band_front


# ------------------------------------------------------------------ rack
RACK = [("cpu", 110, "CPU 1214C", "DC/DC/DC", "cpu"),
        ("sm2", 45, "SM 1221", "DI 16x24VDC", "di16"),
        ("sm3", 45, "SM 1222", "DQ 16x24VDC", "dq16"),
        ("sm4", 45, "SM 1231", "AI 4x13bit", "ai4")]
x = 0.0
MODULES = []
for mid, width, title, sub, kind in RACK:
    module(mid, x, width, title, sub, kind)
    MODULES.append({"id": mid, "x0": x, "width": width, "title": title, "subtitle": sub, "kind": kind})
    x += width
RACK_W = x

# DIN 導軌(35 mm 頂帽型)
rail_len = RACK_W + 120
box("rail_web", rail_len, 1.0, 27, RACK_W / 2, 7.0, 50, M["rail"], bevel=0.3)
for zz in (50 + 16.0, 50 - 16.0):
    box(f"rail_lip{zz}", rail_len, 7.5, 1.0, RACK_W / 2, 3.2, zz, M["rail"], bevel=0.3)
for k in range(int(rail_len / 25)):
    box(f"rail_slot{k}", 15, 1.2, 5.2, RACK_W / 2 - rail_len / 2 + 12 + k * 25, 6.9, 50, M["hole"], bevel=1.0)

FRONT_ONLY_HIDE = []  # 正視圖不顯示的場景物件(背板、線槽)
plate = box("backplate", RACK_W + 400, 2, 420, RACK_W / 2, 8.5, 50, M["plate"])
FRONT_ONLY_HIDE.append(plate)
for zc in (150.0, -50.0):  # 上下線槽(示意)
    d = box(f"duct{zc}", RACK_W + 380, 60, 40, RACK_W / 2, -22, zc, M["duct"], bevel=1.0)
    FRONT_ONLY_HIDE.append(d)
    for k in range(int((RACK_W + 370) / 8)):
        s = box(f"duct_slot{zc}_{k}", 3.2, 2, 26, RACK_W / 2 - (RACK_W + 370) / 2 + 6 + k * 8, -52.4, zc + (4 if zc > 0 else -4), M["hole"])
        FRONT_ONLY_HIDE.append(s)

# 配線(只在 hero 出現):端子台 → 上下線槽;24 VDC 訊號線深藍、L+ 紅、M 藍、PE 黃綠
import random
random.seed(7)
WIRE = {"sig": mat("wire_sig", (0.02, 0.05, 0.28), rough=0.35, coat=0.3),
        "lp": mat("wire_lp", (0.45, 0.02, 0.02), rough=0.35, coat=0.3),
        "m": mat("wire_m", (0.05, 0.15, 0.55), rough=0.35, coat=0.3),
        "pe": mat("wire_pe", (0.35, 0.4, 0.03), rough=0.35, coat=0.3)}


def wire(x, top, kind):
    cu = bpy.data.curves.new("wire", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 0.8 * MM
    cu.bevel_resolution = 3
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(2)
    sgn = 1 if top else -1
    z0 = 100 - 1.0 if top else 1.0
    pts = [(x, -DEPTH - 0.8, z0 - sgn * 2.0), (x + random.uniform(-1, 1), -DEPTH - 3.5, z0 + sgn * 9),
           (x + random.uniform(-3, 3), -DEPTH + 30 + random.uniform(-8, 8), z0 + sgn * 32)]
    for bp, (px, py, pz) in zip(sp.bezier_points, pts):
        bp.co = (px * MM, py * MM, pz * MM)
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    o = bpy.data.objects.new("wire", cu)
    o.data.materials.append(WIRE[kind])
    COL.objects.link(o)
    FRONT_ONLY_HIDE.append(o)


for m in MODULES:
    n = {"cpu": 18, "di16": 9, "dq16": 9, "ai4": 6}[m["kind"]]
    for top in (True, False):
        for k in range(n):
            kind = "sig"
            if m["kind"] == "cpu" and top and k < 3:
                kind = ("lp", "m", "pe")[k]
            elif k == 0:
                kind = "m" if m["kind"] != "dq16" else "lp"
            wire(m["x0"] + 5 + k * (m["width"] - 10) / max(n - 1, 1), top, kind)

# ------------------------------------------------------------------ lights / world
world = bpy.data.worlds.new("w")
scene.world = world
world.color = (0.02, 0.021, 0.023)


def area(name, loc, size, power, color=(1, 1, 1), target=(RACK_W / 2, 0, 50)):
    L = bpy.data.lights.new(name, "AREA")
    L.size = size
    L.energy = power
    L.color = color
    o = bpy.data.objects.new(name, L)
    o.location = loc
    COL.objects.link(o)
    tgt = Vector((target[0] * MM, target[1] * MM, target[2] * MM))
    o.rotation_euler = (tgt - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return o


scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.use_denoising = True
scene.view_settings.view_transform = "AgX"


def camera(name, loc, target, ortho=None, lens=60):
    cam = bpy.data.cameras.new(name)
    o = bpy.data.objects.new(name, cam)
    COL.objects.link(o)
    o.location = loc
    tgt = Vector(target)
    o.rotation_euler = (tgt - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    if ortho:
        cam.type = "ORTHO"
        cam.ortho_scale = ortho
    else:
        cam.lens = lens
    cam.clip_start = 0.01
    cam.clip_end = 10
    return o


def set_leds(on_ids):
    for L in LEDS:
        L["obj"].data.materials[0] = LED_ON[L["color"]] if L["id"] in on_ids else M["led_off"]


cx = RACK_W / 2 * MM
lights = [area("key", (cx - 0.25, -0.55, 0.45), 0.35, 5.0),
          area("fill", (cx + 0.45, -0.4, 0.12), 0.5, 1.6, (0.85, 0.9, 1.0)),
          area("top", (cx, -0.15, 0.6), 0.6, 2.5)]

if "--front-only" not in sys.argv:
    # ------------------------------ hero(照片風格)
    for o in FRONT_ONLY_HIDE:
        o.hide_render = False
    hero = camera("hero", (cx - 0.21, -0.50, 0.17), (cx + 0.012, -0.04, 0.05), lens=50)
    hero.data.dof.use_dof = True
    hero.data.dof.focus_distance = (Vector(hero.location) - Vector((cx, -0.07, 0.05))).length
    hero.data.dof.aperture_fstop = 8.0
    scene.camera = hero
    demo_on = {"cpu:RUN", "cpu:LINK", "cpu:DIa.0", "cpu:DIa.3", "cpu:DQa.0", "cpu:DQa.5", "sm2:DIa.0", "sm2:DIa.1",
               "sm2:DIAG", "sm3:DIAG", "sm4:DIAG", "sm3:DQa.0", "sm3:DQa.4", "sm4:AI.0", "sm4:AI.1"}
    set_leds(demo_on)
    scene.render.resolution_x, scene.render.resolution_y = (960, 540) if "--preview" in sys.argv else (1920, 1080)
    scene.render.film_transparent = False
    scene.cycles.samples = SAMPLES
    scene.render.filepath = os.path.join(OUT, "hero.png")
    bpy.ops.render.render(write_still=True)

if "--hero-only" not in sys.argv:
    # ------------------------------ 正視圖(介面用)
    for o in FRONT_ONLY_HIDE:
        o.hide_render = True
    margin = 8.0
    PX_PER_MM = 6
    view_w, view_h = RACK_W + 2 * margin, 100 + 2 * margin
    front = camera("front", (cx, -0.6, 0.05), (cx, 0.0, 0.05), ortho=view_w * MM)
    scene.camera = front
    scene.render.resolution_x = int(view_w * PX_PER_MM)
    scene.render.resolution_y = int(view_h * PX_PER_MM)
    scene.render.film_transparent = True
    scene.cycles.samples = max(32, SAMPLES // 2)
    for o, e in zip(lights, (4.5, 2.0, 3.0)):
        o.data.energy = e
    set_leds(set())
    scene.render.filepath = os.path.join(OUT, "front_off.png")
    bpy.ops.render.render(write_still=True)
    set_leds({L["id"] for L in LEDS})
    scene.render.filepath = os.path.join(OUT, "front_on.png")
    bpy.ops.render.render(write_still=True)

    # LED 像素座標(左上原點)
    rx, ry = scene.render.resolution_x, scene.render.resolution_y
    out = []
    dg = bpy.context.evaluated_depsgraph_get()
    for L in LEDS:
        o = L["obj"]
        corners = [o.matrix_world @ Vector(c) for c in o.bound_box]
        pts = [world_to_camera_view(scene, front, c) for c in corners]
        xs = [p.x * rx for p in pts]
        ys = [(1 - p.y) * ry for p in pts]
        out.append({"id": L["id"], "module": L["module"], "group": L["group"], "channel": L["channel"],
                    "color": L["color"], "x": round(min(xs), 1), "y": round(min(ys), 1),
                    "w": round(max(xs) - min(xs), 1), "h": round(max(ys) - min(ys), 1)})
    meta = {"image": {"w": rx, "h": ry, "px_per_mm": PX_PER_MM, "margin_mm": margin},
            "modules": [dict(m, x_px=round((m["x0"] + margin) * PX_PER_MM, 1), w_px=m["width"] * PX_PER_MM) for m in MODULES],
            "leds": out}
    with open(os.path.join(OUT, "leds.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"leds: {len(out)}")
