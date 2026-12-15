"""E11 H0:S7-1200 模組正視圖模型庫(tools/blender/ 產生器 → plc_st/web/hw/s7_1200/)。

不需要 Blender / Pillow:
- 外觀規格(tools/blender/s7_1200_models.py)與 H1 型錄一致:每個型錄型號一份、寬度 = size_mm、通道燈數 = 型錄點數
  (CPU 內建類比與類比訊號板沒有通道燈)、序號 0…n−1、狀態燈(RUN/STOP 雙色、ERROR、MAINT、每個 PROFINET 埠
  LINK + RX/TX、SM 的 DIAG)、版面檢查(元素在正面 / 中段凸出帶內、互不重疊、文字估算寬度)全部通過;
  故意改壞的規格必須被版面檢查抓到。
- 與使用者已檢視的原型一致:CPU 1214C、SM 1221 DI16、SM 1222 DQ16、SM 1231 AI4 的 66 顆燈與
  prototypes/s7_1200/render/leds.json 的位置相同(換算座標原點後差 ≤ 0.5 px)。
- 隨套件的 index.json 與目前規格一致(spec_hash、每顆燈的像素座標)、每個型號都有圖、WebP 像素大小正確、
  沒有多餘檔案;H2 機架的每個數位通道與 SM 類比通道都對得到燈(kind + index);套件大小上限。
- Web:GET /hw/<型錄>/<檔名> 提供 WebP / JSON,拒絕路徑穿越與其他副檔名;package-data 涵蓋模型庫。
"""
import copy
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "blender"))

import build_models as BM  # noqa: E402
import s7_1200_models as S  # noqa: E402

from plc_st import rack as R  # noqa: E402
from plc_st.hwcatalog import load  # noqa: E402
from plc_st.web import hw_asset, make_server  # noqa: E402

HW = os.path.join(ROOT, "plc_st", "web", "hw", "s7_1200")
PROTO = os.path.join(ROOT, "prototypes", "s7_1200", "render", "leds.json")


def _count(spec, kind):
    return sum(1 for L in spec["leds"] if L["kind"] == kind)


class Specs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = load()
        cls.specs = {s["id"]: s for s in S.all_specs(cls.cat)}

    def test_one_spec_per_catalog_model(self):
        self.assertEqual(set(self.specs), {e["id"] for e in self.cat.entries})
        self.assertEqual(len(self.specs), 40)  # CPU 13 + SM 18 + SB 9
        slugs = [s["slug"] for s in self.specs.values()]
        self.assertEqual(len(slugs), len(set(slugs)))
        for sl in slugs:
            self.assertRegex(sl, r"^[a-z0-9]+(-[a-z0-9]+)*$")

    def test_width_from_catalog(self):
        for e in self.cat.entries:
            s = self.specs[e["id"]]
            if e["type"] == "sb":
                self.assertEqual((s["width_mm"], s["height_mm"]), S.SB_FACE)
                self.assertEqual(s["width_mm"], e["size_mm"][0])
            else:
                self.assertEqual(s["width_mm"], e["size_mm"][0], e["id"])
                self.assertEqual(s["height_mm"], e["size_mm"][1], e["id"])
        # 原型的寬度:CPU 1214C 110 mm、SM 45 mm;切換型繼電器與 DI16/DQ16 為 70 mm
        self.assertEqual(self.specs["CPU 1214C DC/DC/DC"]["width_mm"], 110)
        self.assertEqual(self.specs["SM 1223 DI16/DQ16"]["width_mm"], 70)

    def test_channel_leds_match_catalog_io(self):
        for e in self.cat.entries:
            s = self.specs[e["id"]]
            for kind in S.CHANNEL_KINDS:
                n = e["io"].get(kind, 0)
                has_led = kind in ("DI", "DQ") or e["type"] == "sm"
                self.assertEqual(_count(s, kind), n if has_led else 0, f"{e['id']} {kind}")
                idx = sorted(L["index"] for L in s["leds"] if L["kind"] == kind)
                self.assertEqual(idx, list(range(len(idx))), f"{e['id']} {kind}")
            ids = [L["id"] for L in s["leds"]]
            self.assertEqual(len(ids), len(set(ids)), e["id"])

    def test_status_leds(self):
        for s in self.specs.values():
            st = {L["id"]: L for L in s["leds"] if L["kind"] == "status"}
            if s["type"] == "cpu":
                ports = 2 if s["io"].get("AQ") else 1  # CPU 1215C / 1217C 兩個 PROFINET 埠
                want = {"RUN", "ERROR", "MAINT"} | {f"P{p}.{x}" for p in range(1, ports + 1) for x in ("LINK", "RXTX")}
                self.assertEqual(set(st), want, s["id"])
                self.assertEqual((st["RUN"]["on"], st["RUN"]["alt"]), ("g", "y"))  # RUN 綠 / STOP 黃
                self.assertEqual(st["ERROR"]["on"], "r")
                self.assertEqual(len(s["ports"]), ports)
                self.assertIn("sb_area", s)
                self.assertEqual((s["sb_area"]["w"], s["sb_area"]["h"]), S.SB_FACE)
            elif s["type"] == "sm":
                self.assertEqual(set(st), {"DIAG"}, s["id"])
                self.assertEqual((st["DIAG"]["on"], st["DIAG"]["alt"]), ("g", "r"))
            else:
                self.assertEqual(st, {}, s["id"])

    def test_analog_channels_have_fault_color(self):
        for s in self.specs.values():
            for L in s["leds"]:
                if L["kind"] in ("AI", "AQ"):
                    self.assertEqual((L["on"], L.get("alt")), ("g", "r"), s["id"])
                elif L["kind"] in ("DI", "DQ"):
                    self.assertEqual((L["on"], L.get("alt")), ("g", None), s["id"])

    def test_layout_is_clean(self):
        for s in self.specs.values():
            self.assertEqual(S.layout_problems(s), [], s["id"])

    def test_layout_checker_catches_mistakes(self):
        base = self.specs["CPU 1214C DC/DC/DC"]

        def broken(fn):
            s = copy.deepcopy(base)
            fn(s)
            return S.layout_problems(s)

        def led(s, ident):
            return next(L for L in s["leds"] if L["id"] == ident)

        cases = {
            "燈超出正面": lambda s: led(s, "DI.0").update(x=-3.0),
            "燈重疊": lambda s: led(s, "DI.1").update(x=led(s, "DI.0")["x"] + 0.5),
            "燈在端子門蓋上": lambda s: led(s, "DQ.9").update(z=12.0),
            "型號壓到燈窗": lambda s: next(t for t in s["texts"] if t["role"] == "title").update(x=78.0, z=73.0),
            "文字重疊": lambda s: s["texts"].append(dict(s["texts"][0])),
            "SB 位置壓到燈窗": lambda s: s["sb_area"].update(z=60.0),
            "埠壓到 SB 位置": lambda s: s["ports"][0].update(x=55.0, z=45.0),
            "端子標示過長": lambda s: s["terminals"].update(top=".0 " * 80),
        }
        for name, fn in cases.items():
            self.assertTrue(broken(fn), name)
        sb = copy.deepcopy(self.specs["SB 1223 DI2/DQ2"])
        sb["leds"][0]["z"] = S.SB_STRIP  # 訊號板的燈壓到端子台
        self.assertTrue(S.layout_problems(sb))

    def test_spec_hash_changes_with_layout(self):
        s = copy.deepcopy(self.specs["SM 1231 AI4"])
        h = s["spec_hash"]
        self.assertEqual(S.spec_hash(s), h)
        s["leds"][0]["x"] += 0.1
        self.assertNotEqual(S.spec_hash(s), h)

    def test_no_vendor_marks(self):
        for s in self.specs.values():
            for t in s["texts"]:
                self.assertNotRegex(t["text"].upper(), r"SIEMENS|SIMATIC", s["id"])

    def test_pixel_mapping(self):
        s = self.specs["SM 1221 DI16"]
        self.assertEqual(S.image_size(s), (270, 624))  # 45 mm × (100 + 2 × 2) mm × 6 px/mm
        self.assertEqual(S.to_px(s, {"x": 0, "z": 100, "w": 1, "h": 2}), {"x": 0.0, "y": -0.0, "w": 6.0, "h": 12.0})
        self.assertEqual(S.to_px(s, {"x": 0, "z": -2, "w": 45, "h": 104}), {"x": 0.0, "y": 0.0, "w": 270.0, "h": 624.0})
        sb = self.specs["SB 1221 DI4"]
        self.assertEqual(S.image_size(sb), (228, 108))
        cpu = self.specs["CPU 1214C DC/DC/DC"]
        e = S.manifest_entry(cpu, BM.files_for(cpu))
        self.assertEqual((e["sb_area"]["w"], e["sb_area"]["h"]), S.image_size(sb))  # SB 圖剛好疊在 CPU 的 SB 位置


class Prototype(unittest.TestCase):
    """使用者已檢視的原型(prototypes/s7_1200/)的燈號位置要保留。"""

    MAP = {"cpu": "CPU 1214C DC/DC/DC", "sm2": "SM 1221 DI16", "sm3": "SM 1222 DQ16", "sm4": "SM 1231 AI4"}

    @staticmethod
    def _ours(group, ch):
        if group in ("RUN", "ERROR", "MAINT", "DIAG"):
            return group
        if group in ("LINK", "RXTX"):
            return f"P1.{group}"
        if group == "AI":
            return f"AI.{ch}"
        return f"{group[:2]}.{ch + (8 if group.endswith('b') else 0)}"

    def test_same_led_positions_as_prototype(self):
        with open(PROTO, encoding="utf-8") as f:
            proto = json.load(f)
        specs = {s["id"]: s for s in S.all_specs()}
        x0 = {m["id"]: m["x0"] for m in proto["modules"]}
        margin = proto["image"]["margin_mm"]
        n = 0
        for L in proto["leds"]:
            s = specs[self.MAP[L["module"]]]
            ours = {e["id"]: e for e in S.manifest_entry(s, BM.files_for(s))["leds"]}
            e = ours[self._ours(L["group"], L["channel"])]
            ppm = S.PX_PER_MM
            want = (L["x"] - (x0[L["module"]] + margin) * ppm, L["y"] - (margin - S.MARGIN_Y_MM) * ppm, L["w"], L["h"])
            for a, b in zip((e["x"], e["y"], e["w"], e["h"]), want):
                self.assertAlmostEqual(a, b, delta=0.5, msg=f"{L['id']} → {s['id']} {e['id']}")
            n += 1
        self.assertEqual(n, 68)


class Assets(unittest.TestCase):
    def test_shipped_library_matches_specs(self):
        self.assertEqual(BM.check(), [])

    def test_index_contents(self):
        with open(os.path.join(HW, "index.json"), encoding="utf-8") as f:
            idx = json.load(f)
        self.assertEqual((idx["px_per_mm"], idx["margin_y_mm"]), (S.PX_PER_MM, S.MARGIN_Y_MM))
        self.assertIn("示意", idx["notice"])
        self.assertTrue(idx["blender"].startswith("5.3"))
        m = idx["models"]["CPU 1214C DC/DC/DC"]
        self.assertEqual((m["w"], m["h"]), (660, 624))
        self.assertEqual(m["off"], "cpu-1214c-dc-dc-dc.off.webp")
        self.assertEqual(idx["models"]["SB 1231 AI1"]["leds_img"], None)  # 類比訊號板沒有燈 → 沒有精靈圖
        self.assertEqual(idx["rail"]["w"], 150)

    def test_rack_channels_map_to_leds(self):
        """H2 機架(示範組態 + 訊號板)的每個數位通道與 SM 類比通道都對得到模型圖上的燈。"""
        with open(os.path.join(HW, "index.json"), encoding="utf-8") as f:
            models = json.load(f)["models"]
        with open(os.path.join(ROOT, "examples", "rack", "s7_1200_demo.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        cfg["sb"] = "SB 1223 DI2/DQ2"
        rk = R.build(cfg)
        cat = load()
        hit = miss = 0
        for ch in rk.channels:
            model = cat.find(ch["module"])["id"]
            leds = {(L["kind"], L.get("index")) for L in models[model]["leds"]}
            has = (ch["kind"], ch["index"]) in leds
            if ch["kind"] in ("DI", "DQ") or ch["place"] not in ("cpu", "sb"):
                self.assertTrue(has, f"{ch['label']} {ch['module']} {ch['kind']}.{ch['index']}")
                hit += 1
            else:  # CPU 內建類比、類比訊號板:沒有通道燈(H3 以數值顯示)
                self.assertFalse(has)
                miss += 1
        self.assertEqual((hit, miss), (66, 2))  # DI14+DQ10+DI16+DQ16+AI4+AQ2 + SB DI2/DQ2 = 66;CPU AI2

    def test_webp_header_parser(self):
        self.assertEqual(BM.webp_size(os.path.join(HW, "rail.webp")), (150, 210))
        vp8l = bytearray(b"RIFF\x00\x00\x00\x00WEBPVP8L\x00\x00\x00\x00\x2f")
        bits = (99) | (49 << 14)
        vp8l += bits.to_bytes(4, "little") + bytes(16)
        with tempfile.TemporaryDirectory() as d:
            tmp = os.path.join(d, "t.webp")
            with open(tmp, "wb") as f:
                f.write(vp8l)
            self.assertEqual(BM.webp_size(tmp), (100, 50))
            with open(tmp, "wb") as f:
                f.write(b"GIF89a" + bytes(40))
            with self.assertRaises(ValueError):
                BM.webp_size(tmp)

    def test_library_size_budget(self):
        total = sum(os.path.getsize(os.path.join(HW, f)) for f in os.listdir(HW))
        self.assertLess(total, 700 * 1024, f"模型庫 {total / 1024:.0f} KB")

    def test_package_data_globs(self):
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('"web/hw/*/*.webp"', text)
        self.assertIn('"web/hw/*/*.json"', text)


class WebRoute(unittest.TestCase):
    def test_hw_asset(self):
        body, ctype = hw_asset("/hw/s7_1200/index.json")
        self.assertTrue(ctype.startswith("application/json"))
        self.assertIn("CPU 1214C DC/DC/DC", json.loads(body)["models"])
        body, ctype = hw_asset("/hw/s7_1200/sm-1231-ai4.off.webp?v=2")
        self.assertEqual(ctype, "image/webp")
        self.assertEqual(body[:4], b"RIFF")
        for bad in ("/hw/../web.py", "/hw/s7_1200/../../web.py", "/hw/s7_1200/x.py", "/hw/s7_1200/.index.json",
                    "/hw/s7_1200/nope.webp", "/hw/S7_1200/index.json", "/hw/s7_1200/%2e%2e/web.py", "/hw/index.json"):
            self.assertIsNone(hw_asset(bad), bad)

    def test_served_over_http(self):
        srv = make_server("127.0.0.1", 0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/hw/s7_1200/cpu-1214c-dc-dc-dc.leds.webp") as r:
                self.assertEqual(r.headers["Content-Type"], "image/webp")
                self.assertEqual(r.read(4), b"RIFF")
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/hw/s7_1200/../../web.py")
            self.assertEqual(cm.exception.code, 404)
            cm.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
