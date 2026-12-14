"""E11 H1:S7-1200 硬體型錄(資料 `plc_st/hardware/s7_1200.json`,模組 `plc_st/hwcatalog.py`)。

- 資料一致性:欄位齊全、profile 存在、訂貨號格式 / 唯一 / 與型號系列及 CPU 版本碼相符、名稱與代號的點數 = io、
  佔用位元組不超過每個位置的預留、預設位址不重疊且在程序映像區內、類比值表的上衝 / 下衝工程值 = 線性換算。
- 手冊對照:S7-1200 System Manual 03/2014(A5E02486680-AG)的 CPU 點數 / 尺寸 / 匯流排電流、第 109 頁裝置總覽
  (CPU 1214C DI14/DQ10 = I 0…1 / Q 0…1、AI2 = I 64…67、AQ1 訊號板 = Q 80…81、插槽 2 的 SM 1221 DI8 = I 8)、
  表 9-57(SB I/O = I4.0–I4.3)、類比值表 A-159 / A-160 / A-162。
- 故意改壞的型錄(19 種)每一種都必須被 validate() 抓到;load() 遇到不一致的資料丟 STError。
- 查詢(代號 / 名稱 / 訂貨號、不分大小寫與空白、Relay = RLY、唯一的部分比對、不明確時列出候選)、
  CLI `plc-st hw list / show`、docs/hardware_catalog.md 與資料同步、打包設定。"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import unittest
from unittest import mock

import plc_st.hwcatalog as hw
from plc_st.cli import build_parser, main
from plc_st.hwcatalog import (KINDS, Catalog, STError, io_bytes, load, markdown, raw_data, scale,
                             validate)
from plc_st.profiles import PROFILES, get_profile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


def _bits(row):
    """default_io 的一列 → 佔用的 (區, 位元組) 集合。"""
    return {(row["area"], row["start"] + i) for i in range(row["bytes"])}


class CatalogData(unittest.TestCase):
    def setUp(self):
        self.cat = load()

    def test_shipped_catalog_is_consistent(self):
        self.assertEqual(validate(raw_data()), [])

    def test_counts(self):
        self.assertEqual(len(self.cat.cpus), 13)  # 1211C / 1212C / 1214C / 1215C 各 3 版本 + 1217C
        self.assertEqual(len({c["family"] for c in self.cat.cpus}), 5)
        self.assertEqual(len(self.cat.of_type("sm")), 18)
        self.assertEqual(len(self.cat.of_type("sb")), 9)

    def test_profile_exists(self):
        self.assertIn(self.cat.profile, PROFILES)
        self.assertEqual(get_profile(self.cat.profile).name, "siemens-s7-1200")

    def test_required_fields_after_flattening(self):
        for e in self.cat.entries:
            with self.subTest(e=e["id"]):
                for k in ("id", "type", "name", "order_no", "io", "size_mm", "bus_ma", "ref"):
                    self.assertIn(k, e)
                self.assertTrue(e["ref"].startswith("SM 表") or e["ref"].startswith("SM 第"), e["ref"])
                self.assertTrue(set(e["io"]) <= set(KINDS))
        for c in self.cat.cpus:
            for k in ("family", "variant", "max_sm", "max_sb", "max_cm", "sensor_ma"):
                self.assertIn(k, c)

    def test_order_numbers_unique_and_formatted(self):
        nos = [e["order_no"] for e in self.cat.entries] + [x for e in self.cat.entries for x in e.get("alt_order_nos", [])]
        self.assertEqual(len(nos), len(set(nos)))
        for o in nos:
            self.assertRegex(o, r"^6ES7 \d{3}-\d[A-Z]{2}\d{2}-0X[AB]0$")

    def test_cpu_figures_match_manual(self):
        # (DI, DQ, AI, AQ, 最多 SM, 寬 mm, 5 V 匯流排 mA, 24 V 感測器 mA):手冊表 A-9 / A-28 / A-47 / A-66 / A-87 與 CPU features
        want = {"CPU 1211C": (6, 4, 2, 0, 0, 90, 750, 300), "CPU 1212C": (8, 6, 2, 0, 2, 90, 1000, 300),
                "CPU 1214C": (14, 10, 2, 0, 8, 110, 1600, 400), "CPU 1215C": (14, 10, 2, 2, 8, 130, 1600, 400),
                "CPU 1217C": (14, 10, 2, 2, 8, 150, 1600, 400)}
        for c in self.cat.cpus:
            with self.subTest(cpu=c["id"]):
                got = (*(c["io"].get(k, 0) for k in KINDS), c["max_sm"], c["size_mm"][0], c["bus_ma"], c["sensor_ma"])
                self.assertEqual(got, want[c["family"]])
                self.assertEqual((c["max_sb"], c["max_cm"]), (1, 3))
        orders = {c["id"]: c["order_no"] for c in self.cat.cpus}
        self.assertEqual(orders["CPU 1214C DC/DC/DC"], "6ES7 214-1AG40-0XB0")
        self.assertEqual(orders["CPU 1214C AC/DC/RLY"], "6ES7 214-1BG40-0XB0")
        self.assertEqual(orders["CPU 1214C DC/DC/RLY"], "6ES7 214-1HG40-0XB0")
        self.assertEqual(orders["CPU 1217C DC/DC/DC"], "6ES7 217-1AG40-0XB0")

    def test_prototype_modules_present(self):
        # 原型(prototypes/s7_1200)與 H1 計畫的預設組合
        for q, io_ in (("SM 1221 DI16", {"DI": 16}), ("SM 1222 DQ16", {"DQ": 16}), ("SM 1231 AI4", {"AI": 4}),
                       ("SM 1232 AQ2", {"AQ": 2})):
            m = self.cat.find(q)
            self.assertEqual((m["type"], m["io"], m["size_mm"]), ("sm", io_, [45, 100, 75]))

    def test_default_addresses_match_manual_figure(self):
        cpu = self.cat.find("CPU 1214C DC/DC/DC")
        rows = {r["kind"]: (r["first"], r["last"], r["start"], r["bytes"], r["basis"]) for r in self.cat.default_io(cpu)}
        self.assertEqual(rows, {"DI": ("%I0.0", "%I1.5", 0, 2, "手冊"), "DQ": ("%Q0.0", "%Q1.1", 0, 2, "手冊"),
                                "AI": ("%IW64", "%IW66", 64, 4, "手冊")})  # 第 109 頁:I 0…1、Q 0…1、I 64…67
        aq1 = self.cat.default_io(self.cat.find("SB 1232 AQ1"))
        self.assertEqual([(r["first"], r["start"], r["bytes"]) for r in aq1], [("%QW80", 80, 2)])  # Q 80…81
        di8 = self.cat.default_io(self.cat.find("SM 1221 DI8"), 2)
        self.assertEqual([(r["first"], r["last"], r["basis"]) for r in di8], [("%I8.0", "%I8.7", "手冊")])  # I 8
        sb = self.cat.default_io(self.cat.find("SB 1221 DI4"))
        self.assertEqual([(r["first"], r["last"]) for r in sb], [("%I4.0", "%I4.3")])  # 表 9-57
        # 推定的位置一律標「推定」
        ai = self.cat.default_io(self.cat.find("SM 1231 AI4"), 3)
        self.assertEqual([(r["first"], r["last"], r["basis"]) for r in ai], [("%IW112", "%IW118", "推定")])
        self.assertEqual(self.cat.default_io(self.cat.find("SM 1231 AI4"), 2)[0]["basis"], "推定")

    def test_position_rule(self):
        # 數位 = 4 × 位置、類比 = 64 + 16 × 位置(CPU = 0、SB = 1、插槽 n = n):CPU / SB / 插槽 2 數位為手冊值,其餘依此推定
        order = {"cpu": 0, "sb": 1}
        for pl, pos in self.cat.positions.items():
            n = order.get(pl, pl)
            self.assertEqual((pos["digital"], pos["analog"]), (4 * n, 64 + 16 * n), pl)
        self.assertEqual(self.cat.slots, list(range(2, 10)))
        manual = {(pl, cls) for pl, pos in self.cat.positions.items() for cls in ("digital", "analog")
                  if pos["basis"][cls] == "手冊"}
        self.assertEqual(manual, {("cpu", "digital"), ("cpu", "analog"), ("sb", "digital"), ("sb", "analog"), (2, "digital")})

    def test_cpu_slots(self):
        f = self.cat.find
        self.assertEqual(self.cat.cpu_slots(f("CPU 1211C DC/DC/DC")), [])
        self.assertEqual(self.cat.cpu_slots(f("CPU 1212C AC/DC/RLY")), [2, 3])
        self.assertEqual(self.cat.cpu_slots(f("CPU 1215C DC/DC/RLY")), list(range(2, 10)))

    def test_module_channel_counts_and_bytes(self):
        for m in self.cat.modules:
            with self.subTest(m=m["id"]):
                named = {k: int(n) for k, n in re.findall(r"\b(DI|DQ|AI|AQ) (\d+) x\b", m["name"])}
                self.assertEqual(named, m["io"])
                for kind, n in m["io"].items():
                    cls = "digital" if kind in ("DI", "DQ") else "analog"
                    self.assertLessEqual(io_bytes(kind, n), self.cat.reserve[cls])
        self.assertEqual(io_bytes("DI", 14), 2)
        self.assertEqual(io_bytes("DQ", 4), 1)
        self.assertEqual(io_bytes("AI", 8), 16)

    def test_full_racks_never_overlap(self):
        """每個 CPU × 訊號板 × 每個插槽放每一種模組:各區佔用的位元組互不重疊、都在程序映像區內。"""
        pi = self.cat.data["process_image_bytes"]
        sms, sbs = self.cat.of_type("sm"), self.cat.of_type("sb")
        for cpu in self.cat.cpus:
            places = [("cpu", [cpu])] + [("sb", sbs)] + [(s, sms) for s in self.cat.cpu_slots(cpu)]
            # 每個位置取「每一區佔用最多」的模組組合 → 最壞情況
            used = {}
            for place, cands in places:
                worst = {}
                for e in cands:
                    for r in self.cat.default_io(e, place if isinstance(place, int) else None):
                        key = (r["area"], "digital" if r["kind"] in ("DI", "DQ") else "analog")
                        if r["bytes"] > worst.get(key, (0, None))[0]:
                            worst[key] = (r["bytes"], r)
                for key, (_, r) in worst.items():
                    for b in _bits(r):
                        self.assertNotIn(b, used, f"{cpu['id']}: {place} 與 {used.get(b)} 重疊於 {b}")
                        self.assertLess(b[1], pi)
                        used[b] = place
        # 實際組一台滿載機架:CPU 1214C + SB 1223 + 插槽 2–9 八種模組
        cpu = self.cat.find("CPU 1214C DC/DC/DC")
        rack = [(cpu, None), (self.cat.find("SB 1223 DI2/DQ2 200kHz"), None)] + [
            (self.cat.find(q), s) for s, q in zip(range(2, 10), (
                "SM 1223 DI16/DQ16", "SM 1231 AI8", "SM 1234 AI4/AQ2", "SM 1232 AQ4", "SM 1221 DI16",
                "SM 1222 DQ16 RLY", "SM 1231 AI4 HF", "SM 1223 DI8/DQ8"))]
        seen = {}
        for e, s in rack:
            for r in self.cat.default_io(e, s):
                for b in _bits(r):
                    self.assertNotIn(b, seen, f"{e['id']} 與 {seen.get(b)} 重疊")
                    seen[b] = e["id"]
        self.assertEqual(self.cat.default_io(rack[-1][0], 9)[0]["first"], "%I36.0")

    def test_analog_ranges(self):
        r = self.cat.ranges
        self.assertEqual(scale(r["in"]["4-20mA"], 0), 4)
        self.assertEqual(scale(r["in"]["4-20mA"], 27648), 20)
        self.assertEqual(scale(r["in"]["4-20mA"], 13824), 12)
        self.assertEqual(scale(r["in"]["±10V"], -27648), -10)
        self.assertAlmostEqual(scale(r["in"]["0-20mA"], -4864), -3.52, places=2)  # 表 A-160
        self.assertAlmostEqual(scale(r["in"]["4-20mA"], 32511), 22.81, places=2)
        self.assertAlmostEqual(scale(r["out"]["4-20mA"], -6912), 0)  # 表 A-162
        self.assertEqual(r["in"]["4-20mA"]["wire_break_below"], -4864)  # 表 A-138:低於 -4864 表示斷線
        for d in ("in", "out"):
            for nm, x in r[d].items():
                with self.subTest(range=f"{d}:{nm}"):
                    self.assertEqual(x["raw"][1], 27648)
                    self.assertEqual(x["overflow"], [32512, 32767])
                    if x["signal"] == "voltage" and x["eng"][0] < 0:
                        self.assertEqual(x["raw"][0], -27648)
        # 每個類比通道都有量程,數位模組沒有;CPU 內建 AI 0–10 V、AQ 0–20 mA
        for e in self.cat.entries:
            for kind in ("AI", "AQ"):
                self.assertEqual(bool(e["io"].get(kind)), bool(self.cat.range_info(e, kind)), (e["id"], kind))
        self.assertEqual(list(self.cat.range_info(self.cat.find("CPU 1215C DC/DC/DC"), "AQ")), ["0-20mA"])
        self.assertEqual(list(self.cat.range_info(self.cat.find("CPU 1211C DC/DC/DC"), "AI")), ["0-10V"])
        self.assertIn("±1.25V", self.cat.range_info(self.cat.find("SM 1231 AI4 HF"), "AI"))
        self.assertNotIn("±1.25V", self.cat.range_info(self.cat.find("SM 1231 AI4"), "AI"))


class Validation(unittest.TestCase):
    """故意改壞的型錄:每一種都要被 validate() 抓到(訊息含關鍵字)。"""

    def _broken(self, change):
        d = raw_data()
        change(d)
        return validate(d)

    def _mod(self, d, mid):
        return next(m for m in d["modules"] if m["id"] == mid)

    def _cpu(self, d, fam):
        return next(c for c in d["cpus"] if c["family"] == fam)

    def assertCaught(self, change, word):
        problems = self._broken(change)
        self.assertTrue(any(word in x for x in problems), f"沒有抓到({word}):{problems}")

    def test_mutations_are_caught(self):
        cases = [
            ("缺少欄位", lambda d: self._cpu(d, "CPU 1214C").pop("max_sm")),
            ("profile", lambda d: d.update(profile="siemens-s7-1300")),
            ("重複", lambda d: self._mod(d, "SM 1222 DQ16").update(order_no="6ES7 222-1BF32-0XB0")),
            ("第 10 碼", self._swap_variants),
            ("不一致", lambda d: self._mod(d, "SM 1221 DI16").update(io={"DI": 8})),
            ("超過", lambda d: self._mod(d, "SM 1231 AI8").update(id="SM 1231 AI9", name="SM 1231 AI 9 x 13 bit",
                                                                    io={"AI": 9})),
            ("換算", lambda d: d["analog_ranges"]["in"]["4-20mA"]["over"].update(eng=22.18)),
            ("未定義", lambda d: self._mod(d, "SM 1231 AI4")["ranges"]["AI"].append("1-5V")),
            ("重疊", lambda d: d["positions"][3].update(digital=10)),
            ("超出程序映像區", lambda d: d["positions"][-1].update(analog=1020)),
            ("ref", lambda d: self._mod(d, "SB 1231 AI1").update(ref="Datasheet 2020")),
            ("斷線", lambda d: d["analog_ranges"]["in"]["±10V"].update(wire_break_below=-32512)),
            ("max_sm", lambda d: self._cpu(d, "CPU 1214C").update(max_sm=9)),
            ("訂貨號", lambda d: self._mod(d, "SM 1232 AQ2").update(order_no="6ES7 232-4HB32")),
            ("系列", lambda d: self._mod(d, "SM 1232 AQ4").update(order_no="6ES7 231-4HD99-0XB0")),
            ("量程", lambda d: self._mod(d, "SM 1232 AQ2").pop("ranges")),
            ("額定", lambda d: d["analog_ranges"]["out"]["±10V"]["raw"].__setitem__(1, 27000)),
            ("basis", lambda d: d["positions"][2].update(basis="手冊")),
            ("高 × 深", lambda d: self._mod(d, "SM 1221 DI8").update(size_mm=[45, 90, 75])),
        ]
        for word, change in cases:
            with self.subTest(word=word):
                self.assertCaught(change, word)

    def _swap_variants(self, d):
        v = self._cpu(d, "CPU 1214C")["variants"]
        v[0]["order_no"], v[1]["order_no"] = v[1]["order_no"], v[0]["order_no"]

    def test_load_rejects_inconsistent_data(self):
        bad = raw_data()
        bad["positions"][4]["digital"] = 13
        hw.load.cache_clear()
        try:
            with mock.patch.object(hw, "_raw", return_value=bad):
                with self.assertRaisesRegex(STError, "inconsistent"):
                    hw.load()
        finally:
            hw.load.cache_clear()
        self.assertEqual(len(hw.load().cpus), 13)
        with self.assertRaisesRegex(STError, "unknown hardware catalog"):
            hw.load("s7_1500")

    def test_missing_top_level_keys(self):
        d = raw_data()
        del d["analog_ranges"]
        self.assertEqual(validate(d), ["型錄缺少欄位:analog_ranges"])

    def test_raw_data_is_a_copy(self):
        d = raw_data()
        d["cpus"].clear()
        self.assertEqual(len(raw_data()["cpus"]), 5)


class Find(unittest.TestCase):
    def setUp(self):
        self.cat = load()

    def test_exact_forms(self):
        f = lambda q: self.cat.find(q)["id"]  # noqa: E731
        for q in ("CPU 1214C DC/DC/DC", "cpu 1214c dc/dc/dc", "CPU1214C DC/DC/DC", "1214C DC/DC/DC",
                  "6ES7 214-1AG40-0XB0", "6ES72141AG400XB0", "6es7214-1ag40-0xb0"):
            self.assertEqual(f(q), "CPU 1214C DC/DC/DC", q)
        self.assertEqual(f("CPU 1214C AC/DC/Relay"), "CPU 1214C AC/DC/RLY")
        self.assertEqual(f("SM 1222 DQ 16 x Relay"), "SM 1222 DQ16 RLY")
        self.assertEqual(f("6ES7 231-5ND30-0XB0"), "SM 1231 AI4 HF")  # 舊訂貨號
        self.assertEqual(f("SM 1231 AI4"), "SM 1231 AI4")  # 完全相符優先,不和 AI4 HF 混淆

    def test_unique_partial(self):
        self.assertEqual(self.cat.find("1217C")["id"], "CPU 1217C DC/DC/DC")
        self.assertEqual(self.cat.find("SM 1234")["id"], "SM 1234 AI4/AQ2")
        self.assertEqual(self.cat.find("sb 1232")["id"], "SB 1232 AQ1")

    def test_ambiguous_and_unknown(self):
        with self.assertRaisesRegex(STError, r"不明確,符合 3 個:CPU 1214C DC/DC/DC、CPU 1214C AC/DC/RLY、CPU 1214C DC/DC/RLY"):
            self.cat.find("1214C")
        with self.assertRaisesRegex(STError, "不明確"):
            self.cat.find("DI16")
        with self.assertRaisesRegex(STError, "型錄中沒有硬體型號 'S7-1500'"):
            self.cat.find("S7-1500")
        with self.assertRaisesRegex(STError, "請指定"):
            self.cat.find("  ")

    def test_place_rules(self):
        cpu, sm = self.cat.find("CPU 1214C DC/DC/DC"), self.cat.find("SM 1221 DI16")
        self.assertEqual(self.cat.place_for(sm), 2)
        self.assertEqual(self.cat.default_io(sm, 4)[0]["first"], "%I16.0")
        for bad in (1, 10, "3"):
            with self.assertRaisesRegex(STError, "插槽必須是 2–9"):
                self.cat.default_io(sm, bad)
        with self.assertRaisesRegex(STError, "不能指定插槽"):
            self.cat.default_io(cpu, 2)
        with self.assertRaisesRegex(STError, "不能指定插槽"):
            self.cat.default_io(self.cat.find("SB 1231 AI1"), 2)


class Cli(unittest.TestCase):
    def test_list(self):
        code, out, err = _cli("hw", "list")
        self.assertEqual((code, err), (0, ""))
        for c in load().cpus:
            self.assertIn(c["id"], out)
        for s in ("SM 1231 AI4", "SB 1232 AQ1", "插槽 9", "%IW208 / %QW208", "推定", "待實機", "A5E02486680-AG"):
            self.assertIn(s, out)
        code, out, _ = _cli("hw", "list", "--type", "sb")
        self.assertEqual(code, 0)
        self.assertIn("SB 1223 DI2/DQ2", out)
        self.assertNotIn("CPU 1214C", out)
        self.assertNotIn("SM 1221", out)

    def test_list_json(self):
        code, out, _ = _cli("hw", "list", "--json")
        d = json.loads(out)
        self.assertEqual((code, len(d["cpus"]), len(d["modules"]), d["profile"]), (0, 13, 27, "siemens-s7-1200"))
        self.assertEqual(d["verified"], "待實機")
        _, out, _ = _cli("hw", "list", "--type", "sm", "--json")
        d = json.loads(out)
        self.assertEqual((len(d["cpus"]), len(d["modules"])), (0, 18))

    def test_show(self):
        code, out, _ = _cli("hw", "show", "SM 1231 AI4", "--slot", "3")
        self.assertEqual(code, 0)
        for s in ("訂貨號 6ES7 231-4HD32-0XB0", "%IW112 – %IW118", "推定", "每 2 通道一組", "4-20mA", "斷線", "表 A-137"):
            self.assertIn(s, out)
        code, out, _ = _cli("hw", "show", "CPU 1214C DC/DC/DC")
        for s in ("%I0.0 – %I1.5", "%Q0.0 – %Q1.1", "%IW64 – %IW66", "插槽 2–9", "1600 mA", "110 × 100 × 75"):
            self.assertIn(s, out)
        code, out, _ = _cli("hw", "show", "1211C AC/DC/RLY")
        self.assertIn("不能接擴充模組 SM", out)
        _, out, _ = _cli("hw", "show", "SM 1221 DI16")
        self.assertIn("位址以插槽 2 顯示", out)

    def test_show_json(self):
        code, out, _ = _cli("hw", "show", "6ES7 215-1AG40-0XB0", "--json")
        d = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(d["id"], "CPU 1215C DC/DC/DC")
        self.assertEqual([(r["kind"], r["first"]) for r in d["default_io"]],
                         [("DI", "%I0.0"), ("DQ", "%Q0.0"), ("AI", "%IW64"), ("AQ", "%QW64")])
        self.assertEqual(d["slots"], list(range(2, 10)))
        self.assertEqual(list(d["analog_ranges"]["AQ"]), ["0-20mA"])

    def test_errors_exit_1(self):
        for args, msg in ((("hw", "show", "1214C"), "不明確"), (("hw", "show", "SM 1221 DI16", "--slot", "12"), "插槽"),
                          (("hw", "show", "nope"), "型錄中沒有")):
            code, out, err = _cli(*args)
            self.assertEqual((code, out), (1, ""), args)
            self.assertIn(msg, err)

    def test_parser(self):
        a = build_parser().parse_args(["hw", "show", "SM 1231 AI4", "--slot", "3", "--json"])
        self.assertEqual((a.cmd, a.hw_cmd, a.model, a.slot, a.json), ("hw", "show", "SM 1231 AI4", 3, True))
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                build_parser().parse_args(["hw"])


class DocsAndPackaging(unittest.TestCase):
    def test_doc_in_sync(self):
        with open(os.path.join(ROOT, "docs", "hardware_catalog.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), markdown(Catalog(raw_data())),
                             "docs/hardware_catalog.md 與型錄不一致:執行 python tools/build_hw_doc.py")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_hw_doc.py"), "--check"],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_doc_mentions_scope_and_unverified(self):
        md = markdown()
        for s in ("待實機", "推定", "A5E02486680-AG", "不含 S7-1200 G2", "%IW112–%IW118", "低於 -4864 表示斷線"):
            self.assertIn(s, md)

    def test_packaging(self):
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
            toml = f.read()
        self.assertIn('packages = ["plc_st"]', toml)  # 型錄 JSON 是 plc_st 的套件資料(test_d1:不可有子套件)
        self.assertIn('"hardware/*.json"', toml)
        with open(os.path.join(ROOT, "tools", "check_install.py"), encoding="utf-8") as f:
            self.assertIn('run("hw", "list")', f.read())
        self.assertTrue(os.path.exists(os.path.join(ROOT, "plc_st", "hardware", "s7_1200.json")))


if __name__ == "__main__":
    unittest.main()
