"""E11 H2:機架組態與位址配置、點位表交叉檢查(`plc_st/rack.py`)。

- 組態:型號寫法(代號 / 名稱 / 訂貨號)、插槽鍵(字串或數字)、結構錯誤丟 STError、其餘問題收進 rack.issues
  (插槽不存在、種類不對、超出 CPU 可接數、起始位址覆蓋不合法、位址重疊、5 V 匯流排電流、插槽空著)。
- 位址配置:每個 CPU / SB / SM × 插槽的展開結果與 H1 `default_io()` 一致;覆蓋起始位址;最滿機架的通道不重複。
- 交叉檢查:不在模組上、不存在的通道、位元接到類比通道、數值型別接到數位通道、類比通道對不齊 / 型別、
  型別與位址大小、兩個點位同一通道、點數超出、IEC word 定址、陣列展開與合併訊息。
- 整合:checker(`hw:` 警告、profile 不符、組態錯誤)、點位表預覽、自動配置位址、CLI、Web API、範例程式模擬。"""
import contextlib
import copy
import csv
import io
import json
import os
import tempfile
import unittest

from plc_st.checker import check
from plc_st.cli import build_parser, main
from plc_st.hwcatalog import Catalog, STError, load, raw_data
from plc_st.rack import (as_rack, assign, build, check_points, points_from_decls, points_from_tags, program_points,
                         report, tidy)
from plc_st.parser import parse
from plc_st.tags import parse_tags, preview_tags
from plc_st.web import handle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RACK_DIR = os.path.join(ROOT, "examples", "rack")
DEMO = os.path.join(RACK_DIR, "s7_1200_demo.json")


def _read(name):
    with open(os.path.join(RACK_DIR, name), encoding="utf-8") as f:
        return f.read()


def _demo():
    return json.loads(_read("s7_1200_demo.json"))


def _cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


def _pts(*rows):
    """(名稱, 型別, 位址[, 方向]) → 點位。"""
    return [{"name": r[0], "type": r[1], "address": r[2], "line": i + 2, "direction": r[3] if len(r) > 3 else "VAR"}
            for i, r in enumerate(rows)]


def _codes(issues):
    return [i["code"] for i in issues]


def _errors(rack):
    return [i["msg"] for i in rack.issues if i["severity"] == "error"]


class RackConfig(unittest.TestCase):
    def test_demo_rack_builds_clean(self):
        r = build(_demo())
        self.assertEqual(r.issues, [])
        self.assertEqual([p["place"] for p in r.places], ["cpu", 2, 3, 4, 5])
        self.assertEqual(r.totals, {"DI": 30, "DQ": 26, "AI": 6, "AQ": 2})
        self.assertEqual(r.bus, {"used_ma": 130 + 140 + 80 + 80, "available_ma": 1600})
        self.assertEqual(r.cpu["id"], "CPU 1214C DC/DC/DC")
        s = r.summary()
        self.assertEqual((s["profile"], s["errors"], s["verified"]), ("siemens-s7-1200", 0, "待實機"))

    def test_model_spellings_and_slot_keys(self):
        a = build({"cpu": "6ES7 214-1AG40-0XB0", "slots": {2: "6ES7 221-1BH32-0XB0", "3": "sm1222dq16"}})
        b = build('{"catalog": "s7_1200", "cpu": "1214C DC/DC/DC", "slots": {"2": "SM 1221 DI16", "3": "SM 1222 DQ16"}}')
        self.assertEqual([p["module"] for p in a.places], [p["module"] for p in b.places])
        self.assertEqual([p["module"] for p in a.places], ["CPU 1214C DC/DC/DC", "SM 1221 DI16", "SM 1222 DQ16"])
        self.assertEqual(a.channels, b.channels)
        self.assertIs(as_rack(b), b)  # 已經是 Rack 就原樣回傳(checker / 預覽可傳 dict、JSON 文字或 Rack)

    def test_structural_errors_raise(self):
        cases = [
            ("{not json", "不是合法的 JSON"),
            ("[1, 2]", "必須是 JSON 物件"),
            ({"cpu": "CPU 1214C DC/DC/DC", "slot": {}}, "未知欄位 'slot'"),
            ({"slots": {"2": "SM 1221 DI16"}}, "缺少 cpu"),
            ({"cpu": "SM 1221 DI16"}, "是擴充模組 SM,不是 CPU"),
            ({"cpu": "1214C"}, "不明確"),
            ({"cpu": "CPU 1299C"}, "型錄中沒有硬體型號"),
            ({"cpu": "CPU 1214C DC/DC/DC", "slots": ["SM 1221 DI16"]}, "slots 必須是物件"),
            ({"cpu": {"modle": "CPU 1214C DC/DC/DC"}}, "未知欄位 'modle'"),
            ({"cpu": {"start": {"DI": 0}}}, "缺少 model"),
            ({"cpu": 1214}, "必須是型號字串"),
            ({"catalog": "s7_1500", "cpu": "CPU 1214C DC/DC/DC"}, "unknown hardware catalog"),
        ]
        for cfg, frag in cases:
            with self.subTest(cfg=cfg), self.assertRaises(STError) as cm:
                build(cfg)
            self.assertIn(frag, str(cm.exception))

    def test_collected_errors(self):
        base = "CPU 1214C DC/DC/DC"
        cases = [
            ({"cpu": base, "slots": {"1": "SM 1221 DI16"}}, "插槽 1 不存在", "(插槽 1 是 CPU)"),
            ({"cpu": base, "slots": {"10": "SM 1221 DI16"}}, "插槽 10 不存在", "插槽 2–9"),
            ({"cpu": base, "slots": {"x": "SM 1221 DI16"}}, "插槽 'x' 必須是數字", "2–9"),
            ({"cpu": base, "slots": {"2": "SB 1232 AQ1"}}, "插槽 2:SB 1232 AQ1 是訊號板 SB", "只能放擴充模組 SM"),
            ({"cpu": base, "slots": {"2": "CPU 1215C DC/DC/DC"}}, "插槽 2:CPU 1215C DC/DC/DC 是 CPU,插槽只能放", "只能放擴充模組 SM"),
            ({"cpu": base, "slots": {"2": "SM 1299 DI8"}}, "插槽 2:型錄中沒有硬體型號", "plc-st hw list"),
            ({"cpu": base, "sb": "SM 1221 DI8"}, "sb:SM 1221 DI8 是擴充模組 SM", "sb 只能填訊號板"),
            ({"cpu": "CPU 1211C DC/DC/DC", "slots": {"2": "SM 1221 DI16"}}, "插槽 2:CPU 1211C DC/DC/DC 不能接擴充模組", ""),
            ({"cpu": "CPU 1212C AC/DC/RLY", "slots": {"2": "SM 1221 DI8", "3": "SM 1221 DI8", "4": "SM 1221 DI8"}},
             "插槽 4:CPU 1212C AC/DC/RLY 最多接 2 個擴充模組(插槽 2–3)", ""),
            ({"cpu": base, "slots": {"2": {"model": "SM 1231 AI4", "start": {"AI": 97}}}}, "AI 起始位元組 97 必須是偶數", ""),
            ({"cpu": base, "slots": {"2": {"model": "SM 1231 AI8", "start": 1016}}}, "AI 位址 1016…1031 超出程序映像區 1024", ""),
            ({"cpu": base, "slots": {"2": {"model": "SM 1221 DI16", "start": {"DQ": 8}}}}, "SM 1221 DI16 沒有 DQ", "有:DI"),
            ({"cpu": base, "slots": {"2": {"model": "SM 1223 DI8/DQ8", "start": 8}}}, "有 DI、DQ,start 請分別指定", '"DQ": 8'),
            ({"cpu": base, "slots": {"2": {"model": "SM 1231 AI4", "start": {"AI": "%QW96"}}}}, "AI 起始位址 '%QW96' 不合法", "%I 區"),
            ({"cpu": base, "slots": {"2": {"model": "SM 1221 DI8", "start": {"DI": "%I8.3"}}}}, "DI 起始位址 '%I8.3' 不合法", ""),
            ({"cpu": base, "slots": {"2": {"model": "SM 1221 DI8", "start": {"DI": -1}}}}, "必須是位元組編號或位址字串", ""),
            ({"cpu": {"model": base, "start": {"AI": 63}}}, None, None),  # CPU 的 start 錯誤直接丟出(見下)
        ]
        for cfg, frag, frag2 in cases:
            with self.subTest(cfg=cfg):
                if frag is None:
                    with self.assertRaises(STError) as cm:
                        build(cfg)
                    self.assertIn("cpu:AI 起始位元組 63 必須是偶數", str(cm.exception))
                    continue
                errs = _errors(build(cfg))
                self.assertEqual(len(errs), 1, errs)
                self.assertIn(frag, errs[0])
                self.assertIn(frag2, errs[0])

    def test_overlap_after_override(self):
        r = build({"cpu": "CPU 1214C DC/DC/DC",
                   "slots": {"2": "SM 1221 DI16", "3": {"model": "SM 1221 DI8", "start": {"DI": 9}},
                             "4": {"model": "SM 1231 AI4", "start": {"AI": "%IW64"}}}})
        errs = _errors(r)
        self.assertEqual(len(errs), 2, errs)
        self.assertIn("位址重疊:插槽 3 SM 1221 DI8 的 DI %I9.0–%I9.7 與插槽 2 SM 1221 DI16 的 DI %I8.0–%I9.7 共用 %IB9", errs[0])
        self.assertIn("插槽 4 SM 1231 AI4 的 AI %IW64–%IW70 與 CPU 1214C DC/DC/DC 內建的 AI %IW64–%IW66 共用 %IB64–%IB67",
                      errs[1])
        for m in errs:
            self.assertNotRegex(m, r"[\u4e00-\u9fff] [\u4e00-\u9fff]")
        # 重疊的位元組只算第一個模組的通道
        self.assertEqual(sum(1 for c in r.channels if c["address"] == "%I9.0"), 2)
        self.assertEqual(r._bit[("I", 9, 0)]["module"], "SM 1221 DI16")

    def test_gap_warning(self):
        r = build({"cpu": "CPU 1214C DC/DC/DC", "slots": {"2": "SM 1221 DI8", "5": "SM 1222 DQ8"}})
        self.assertEqual(_errors(r), [])
        warn = [i["msg"] for i in r.issues if i["severity"] == "warning"]
        self.assertEqual(len(warn), 1)
        self.assertIn("插槽 3、4 空著", warn[0])
        self.assertIn("待實機", warn[0])
        self.assertEqual(build({"cpu": "CPU 1214C DC/DC/DC", "slots": {"2": "SM 1221 DI8", "3": "SM 1222 DQ8"}}).issues, [])

    def test_bus_budget(self):
        d = raw_data()
        for c in d["cpus"]:
            if c["family"] == "CPU 1214C":
                c["bus_ma"] = 300
        cat = Catalog(d)
        r = build(_demo(), cat=cat)
        errs = _errors(r)
        self.assertEqual(len(errs), 1)
        self.assertIn("5 V 背板匯流排耗電 430 mA 超過 CPU 1214C DC/DC/DC 可供的 300 mA", errs[0])
        # 型錄內的模組最多 185 mA × 8 + 訊號板 50 mA = 1530 mA,實際的 CPU 1214C(1600 mA)不會超過
        full = {"cpu": "CPU 1214C DC/DC/DC", "sb": "SB 1223 DI2/DQ2",
                "slots": {str(s): "SM 1223 DI16/DQ16" for s in range(2, 10)}}
        r = build(full)
        self.assertEqual(r.bus, {"used_ma": 8 * 185 + 50, "available_ma": 1600})
        self.assertEqual(_errors(r), [])

    def test_override_applies(self):
        r = build({"cpu": "CPU 1214C DC/DC/DC",
                   "slots": {"2": {"model": "SM 1231 AI4", "start": {"AI": "%IW96"}}, "3": {"model": "SM 1222 DQ8", "start": 20},
                             "4": {"model": "SM 1223 DI8/DQ8", "start": {"DI": "%IB30", "dq": "%Q31.0"}}}})
        self.assertEqual(r.issues, [])
        rows = {(row["place"], row["kind"]): row for row in r.rows}
        self.assertEqual((rows[2, "AI"]["first"], rows[2, "AI"]["last"], rows[2, "AI"]["basis"]), ("%IW96", "%IW102", "自訂"))
        self.assertEqual((rows[3, "DQ"]["first"], rows[3, "DQ"]["last"]), ("%Q20.0", "%Q20.7"))
        self.assertEqual((rows[4, "DI"]["first"], rows[4, "DQ"]["first"]), ("%I30.0", "%Q31.0"))
        self.assertEqual(rows["cpu", "DI"]["basis"], "手冊")


class Addresses(unittest.TestCase):
    def test_demo_channels(self):
        r = build(_demo())
        by = {}
        for c in r.channels:
            by.setdefault((c["place"], c["kind"]), []).append(c["address"])
        self.assertEqual(by["cpu", "DI"], [f"%I0.{b}" for b in range(8)] + [f"%I1.{b}" for b in range(6)])
        self.assertEqual(by["cpu", "DQ"], [f"%Q0.{b}" for b in range(8)] + ["%Q1.0", "%Q1.1"])
        self.assertEqual(by["cpu", "AI"], ["%IW64", "%IW66"])
        self.assertEqual(by[2, "DI"], [f"%I8.{b}" for b in range(8)] + [f"%I9.{b}" for b in range(8)])
        self.assertEqual(by[3, "DQ"][0], "%Q12.0")
        self.assertEqual(by[3, "DQ"][-1], "%Q13.7")
        self.assertEqual(by[4, "AI"], ["%IW128", "%IW130", "%IW132", "%IW134"])
        self.assertEqual(by[5, "AQ"], ["%QW144", "%QW146"])
        self.assertEqual(len(r.channels), 64)
        self.assertEqual([c["index"] for c in r.channels if c["place"] == 4], [0, 1, 2, 3])

    def test_matches_catalog_default_io(self):
        cat = load()
        keys = ("kind", "count", "area", "start", "bytes", "first", "last", "basis")
        for cpu in cat.cpus:
            r = build({"cpu": cpu["id"]})
            self.assertEqual([{k: x[k] for k in keys} for x in r.rows],
                             [{k: x[k] for k in keys} for x in cat.default_io(cpu)], cpu["id"])
            self.assertEqual(len(r.channels), sum(cpu["io"].values()))
        for sb in cat.of_type("sb"):
            r = build({"cpu": "CPU 1214C DC/DC/DC", "sb": sb["id"]})
            self.assertEqual(r.issues, [])
            self.assertEqual([{k: x[k] for k in keys} for x in r.rows if x["place"] == "sb"],
                             [{k: x[k] for k in keys} for x in cat.default_io(sb)], sb["id"])
        n = 0
        for sm in cat.of_type("sm"):
            for slot in cat.slots:
                r = build({"cpu": "CPU 1214C DC/DC/DC", "slots": {str(s): "SM 1221 DI8" for s in range(2, slot)} | {str(slot): sm["id"]}})
                self.assertEqual(_errors(r), [], (sm["id"], slot))
                got = [{k: x[k] for k in keys} for x in r.rows if x["place"] == slot]
                self.assertEqual(got, [{k: x[k] for k in keys} for x in cat.default_io(sm, slot)], (sm["id"], slot))
                n += 1
        self.assertEqual(n, 18 * 8)

    def test_fullest_rack_channels_unique(self):
        r = build({"cpu": "CPU 1215C DC/DC/DC", "sb": "SB 1223 DI2/DQ2",
                   "slots": {"2": "SM 1223 DI16/DQ16", "3": "SM 1234 AI4/AQ2", "4": "SM 1231 AI8", "5": "SM 1232 AQ4",
                             "6": "SM 1223 DI16/DQ16 RLY", "7": "SM 1221 DI16", "8": "SM 1222 DQ16", "9": "SM 1231 AI4 HF"}})
        self.assertEqual(r.issues, [])
        keys = [(c["area"], c["byte"], c["bit"]) for c in r.channels]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(r.totals, {"DI": 14 + 2 + 16 + 16 + 16, "DQ": 10 + 2 + 16 + 16 + 16, "AI": 2 + 4 + 8 + 4,
                                    "AQ": 2 + 2 + 4})
        self.assertEqual(len(r.channels), sum(r.totals.values()))


class CrossCheck(unittest.TestCase):
    def setUp(self):
        self.rack = build(_demo())

    def chk(self, *rows, **kw):
        return check_points(self.rack, _pts(*rows), **kw)

    def test_clean_example_table(self):
        self.assertEqual(check_points(self.rack, points_from_tags(_read("tank_s7_1200.csv"))), [])
        self.assertEqual(check_points(self.rack, points_from_tags(_read("tank_unassigned.csv"))), [])

    def test_mistakes_example_table(self):
        iss = check_points(self.rack, points_from_tags(_read("tank_mistakes.csv")))
        self.assertEqual({i["line"]: i["code"] for i in iss},
                         {3: "duplicate", 4: "no-channel", 5: "no-module", 6: "bit-on-analog", 8: "no-module",
                          9: "number-on-digital", 10: "analog-type", 11: "analog-access", 12: "analog-access"})
        msg = {i["line"]: i["msg"] for i in iss}
        self.assertIn("I_StopOk 的 %I0.0 與 I_StartPB(第 2 行)接在同一個通道", msg[3])
        self.assertIn("通道不存在:CPU 1214C DC/DC/DC 內建的 DI 只有 14 點(%I0.0–%I1.5)", msg[4])
        self.assertIn("不在機架任何模組上(%I 區已配置:CPU 1214C DC/DC/DC 內建 DI %I0.0–%I1.5、插槽 2 SM 1221 DI16 DI %I8.0–%I9.7)", msg[5])
        self.assertIn("實機上這個輸入永遠不會變化", msg[5])
        self.assertIn("落在 CPU 1214C DC/DC/DC 內建的類比通道 0(%IW64,16 位元原始值)上", msg[6])
        self.assertIn("實機上這個輸出不會接到任何端子", msg[8])
        self.assertIn("AI_Level(INT)的 %IW8 是插槽 2 SM 1221 DI16 的數位通道(%I8.0–%I9.7),不是類比通道", msg[9])
        self.assertIn("宣告為 WORD 時負值會變成很大的正數", msg[10])
        self.assertIn("(%IW128、%IW130),請以 INT 讀取 %IW128", msg[11])
        self.assertIn("AI_Press 的 %IW129 與插槽 4 SM 1231 AI4 的類比通道對不齊", msg[12])
        self.assertTrue(all(i["severity"] == "warning" for i in iss))

    def test_digital_access_widths(self):
        iss = self.chk(("w", "WORD", "%IW8"), ("b", "BYTE", "%IB0"), ("d", "DWORD", "%ID0"), ("q", "WORD", "%QW12"),
                       ("n", "INT", "%IW0"), ("u", "USINT", "%IB9"))
        self.assertEqual([(i["name"], i["code"]) for i in iss],
                         [("d", "partial"), ("n", "number-on-digital"), ("u", "number-on-digital")])
        self.assertIn("%IB2、%IB3", iss[0]["msg"])

    def test_bits_beyond_channels_and_on_analog(self):
        iss = self.chk(("a", "BOOL", "%I1.5"), ("b", "BOOL", "%I1.6"), ("c", "BOOL", "%Q1.2"), ("d", "BOOL", "%I65.3"),
                       ("e", "BOOL", "%I67.0"), ("f", "BOOL", "%I134.0"), ("g", "BOOL", "%I136.0"), ("h", "BOOL", "%Q147.7"))
        got = [(i["name"], i["code"]) for i in iss]
        self.assertEqual(got, [("b", "no-channel"), ("c", "no-channel"), ("d", "bit-on-analog"), ("e", "bit-on-analog"),
                               ("f", "bit-on-analog"), ("g", "no-module"), ("h", "bit-on-analog")])
        msg = {i["name"]: i["msg"] for i in iss}
        self.assertIn("類比通道 0(%IW64", msg["d"])
        self.assertIn("類比通道 1(%IW66", msg["e"])
        self.assertIn("插槽 4 SM 1231 AI4 的類比通道 3(%IW134", msg["f"])
        self.assertIn("CPU 1214C DC/DC/DC 內建的 DQ 只有 10 點(%Q0.0–%Q1.1)", msg["c"])

    def test_analog_access(self):
        iss = self.chk(("ok", "INT", "%IW130"), ("lo", "BYTE", "%IB66"), ("d", "DINT", "%ID64"), ("odd", "INT", "%IW65"),
                       ("u", "UINT", "%QW146"), ("r", "REAL", "%QD144"), ("aq", "INT", "%QW144"), ("i", "REAL", "%ID144"))
        self.assertEqual([(i["name"], i["code"]) for i in iss],
                         [("lo", "analog-access"), ("d", "analog-access"), ("odd", "analog-access"), ("u", "analog-type"),
                          ("r", "analog-access"), ("i", "no-module")])
        msg = {i["name"]: i["msg"] for i in iss}
        self.assertIn("(%IW66),請以 INT 讀取 %IW66", msg["lo"])
        self.assertIn("(%IW64、%IW66)", msg["d"])
        self.assertIn("插槽 5 SM 1232 AQ2", msg["r"])

    def test_type_and_size(self):
        iss = self.chk(("a", "BOOL", "%IW64"), ("b", "INT", "%I0.0"), ("c", "TON", "%I0.1"), ("d", "REAL", "%IW64"))
        self.assertEqual(_codes(iss), ["type-size", "type-size", "type-place", "type-size"])
        self.assertIn("a 的型別 BOOL(1 位元)與位址 %IW64(16 位元)大小不符", iss[0]["msg"])
        self.assertIn("c 的型別 TON 不能放在 I/O 位址 %I0.1", iss[2]["msg"])
        self.assertEqual(self.chk(("a", "BOOL", "%IW64"), ("b", "INT", "%I0.0"), type_check=False), [])

    def test_duplicate_channel(self):
        iss = self.chk(("a", "BOOL", "%I0.0"), ("b", "BOOL", "%I0.0"), ("c", "INT", "%IW64"), ("d", "INT", "%IW64"),
                       ("e", "WORD", "%IW0"), ("f", "BOOL", "%Q0.0"), ("g", "BOOL", "%QX0.0"))
        self.assertEqual([(i["name"], i["code"]) for i in iss], [("b", "duplicate"), ("d", "duplicate"), ("g", "duplicate")])
        self.assertIn("與 a(第 2 行)接在同一個通道", iss[0]["msg"])

    def test_memory_area_and_bad_addresses_ignored(self):
        self.assertEqual(self.chk(("m", "INT", "%MW10"), ("x", "BOOL", "%M0.0"), ("y", "BOOL", ""), ("z", "BOOL", "nonsense")), [])

    def test_point_count(self):
        di = [(f"i{k}", "BOOL", "", "IN") for k in range(31)]
        iss = self.chk(*di)
        self.assertEqual(_codes(iss), ["count"])
        self.assertIn("點位表有 31 個數位輸入點(BOOL),機架只有 30 個 DI 通道(CPU 1214C DC/DC/DC 內建 14、插槽 2 SM 1221 DI16 16)",
                      iss[0]["msg"])
        self.assertEqual(iss[0]["line"], 0)
        self.assertEqual(self.chk(*di[:30]), [])
        self.assertEqual(self.chk(*di, count=False), [])
        # 有位址的 %I 位元點位也算;%M 與數值點位不算
        mix = di[:29] + [("a", "BOOL", "%I9.7", "VAR"), ("m", "BOOL", "%M0.0", "IN"), ("n", "INT", "", "IN")]
        self.assertEqual(self.chk(*mix), [])
        dq = [(f"q{k}", "BOOL", "", "OUT") for k in range(27)]
        iss = self.chk(*dq)
        self.assertEqual(_codes(iss), ["count"])
        self.assertIn("27 個數位輸出點", iss[0]["msg"])
        self.assertIn("26 個 DQ 通道", iss[0]["msg"])

    def test_iec_word_addressing(self):
        iss = self.chk(("a", "INT", "%IW64"), ("b", "INT", "%IW32"), ("c", "INT", "%IW65"), ("d", "BOOL", "%IX2.0"),
                       ("e", "INT", "%QW72"), addressing="iec")
        self.assertEqual([(i["name"], i["code"]) for i in iss], [("d", "no-module")])
        self.assertIn("%IX0.0–%IX1.5", iss[0]["msg"])
        self.assertIn("%IX8.0–%IX9.7", iss[0]["msg"])
        # 同樣的 %IW64 在 S7 定址是 CPU 內建 AI 0
        self.assertEqual(self.chk(("a", "INT", "%IW64")), [])
        self.assertEqual(_codes(self.chk(("b", "INT", "%IW32"))), ["no-module"])
        with self.assertRaises(STError):
            self.chk(("a", "INT", "%IW64"), addressing="word")

    def test_english_messages_for_checker(self):
        iss = self.chk(("a", "BOOL", "%I2.0"), ("b", "BOOL", "%Q1.2"), ("c", "INT", "%IW8"), lang="en")
        self.assertIn("a at %I2.0: no module of the rack uses this address (I area in use: CPU 1214C DC/DC/DC onboard DI "
                      "%I0.0–%I1.5; slot 2 SM 1221 DI16 DI %I8.0–%I9.7) — the input never changes on the real PLC", iss[0]["msg"])
        self.assertIn("CPU 1214C DC/DC/DC onboard has only 10 DQ channels (%Q0.0–%Q1.1)", iss[1]["msg"])
        self.assertIn("c (INT) at %IW8: these are digital channels of slot 2 SM 1221 DI16", iss[2]["msg"])

    def test_tidy(self):
        self.assertEqual(tidy("內建 的 DI"), "內建的 DI")
        self.assertEqual(tidy("a(第 2 行) 接在"), "a(第 2 行)接在")
        self.assertEqual(tidy("落在 插槽 4 SM 1231 AI4 的類比"), "落在插槽 4 SM 1231 AI4 的類比")
        self.assertEqual(tidy("%I 區已配置"), "%I 區已配置")
        for i in check_points(self.rack, points_from_tags(_read("tank_mistakes.csv"))):
            self.assertNotRegex(i["msg"], r"[一-鿿] [一-鿿]")


class Arrays(unittest.TestCase):
    SRC = """PROGRAM P
VAR CONSTANT N : INT := 3; END_VAR
VAR
  bits AT %IX8.0 : ARRAY[0..23] OF BOOL;
  ai AT %IW128 : ARRAY[0..N] OF INT;
  ai5 AT %IW64 : ARRAY[1..3] OF INT;
  grid AT %IX0.0 : ARRAY[0..1, 0..3] OF BOOL;
END_VAR
END_PROGRAM"""

    def test_expansion(self):
        pts = points_from_decls(parse(self.SRC)["decls"])
        names = [p["name"] for p in pts]
        self.assertEqual(names[:2], ["bits[0]", "bits[1]"])
        self.assertEqual(pts[16]["address"], "%I10.0")
        self.assertEqual([p["address"] for p in pts if p["group"] == "ai"], ["%IW128", "%IW130", "%IW132", "%IW134"])
        self.assertEqual([p["address"] for p in pts if p["group"] == "ai5"], ["%IW64", "%IW66", "%IW68"])
        # E11 H3b:多維陣列元素名稱與虛擬 PLC 快照欄位相同(列優先),原本為 grid[#0]、grid[#1]
        self.assertEqual([p["name"] for p in pts if p["group"] == "grid"], [f"grid[{r},{c}]" for r in range(2) for c in range(4)])
        iec = points_from_decls(parse(self.SRC)["decls"], "iec")
        self.assertEqual([p["address"] for p in iec if p["group"] == "ai"], ["%IW128", "%IW129", "%IW130", "%IW131"])
        self.assertEqual(iec[16]["address"], "%IX10.0")

    def test_collapse(self):
        rack = build(_demo())
        prog = parse(self.SRC)
        iss = check_points(rack, program_points(prog), type_check=False, count=False)
        self.assertEqual([(i["name"], i["code"]) for i in iss], [("bits[16]", "no-module"), ("ai5[3]", "no-module")])
        self.assertIn("(陣列 bits 另有 7 個元素同樣情況)", iss[0]["msg"])
        self.assertNotIn("另有", iss[1]["msg"])
        # 兩個陣列接在同樣的類比通道 → 重複(合併成一筆)
        two = parse("PROGRAM P\nVAR a AT %IW128 : ARRAY[0..3] OF INT; b AT %IW130 : ARRAY[0..3] OF INT; END_VAR\nEND_PROGRAM")
        iss = check_points(rack, program_points(two), type_check=False, count=False)
        self.assertEqual([(i["name"], i["code"]) for i in iss], [("b[0]", "duplicate"), ("b[3]", "no-module")])
        self.assertIn("b[0] 的 %IW130 與 a[1](第 2 行)接在同一個通道(陣列 b 另有 2 個元素同樣情況)", iss[0]["msg"])
        en = check_points(rack, program_points(prog), lang="en", type_check=False, count=False)
        self.assertIn("(and 7 more element(s) of array bits)", en[0]["msg"])


class CheckerIntegration(unittest.TestCase):
    SRC = """PROGRAM Main
VAR
  start AT %I0.0 : BOOL;
  stop_ok AT %I0.0 : BOOL;
  door AT %I2.0 : BOOL;
  lvl AT %IW128 : INT;
  flow AT %ID130 : DINT;
  pump AT %Q0.0 : BOOL;
END_VAR
pump := start AND stop_ok AND NOT door AND lvl > 100 AND flow > 0;
END_PROGRAM"""

    def hw(self, issues):
        return [(i.line, i.msg) for i in issues if i.msg.startswith("hw:")]

    def test_hw_warnings(self):
        iss = check(self.SRC, "siemens-s7-1200", rack=_demo())
        hw = self.hw(iss)
        self.assertEqual([ln for ln, _ in hw], [4, 5, 7])
        self.assertIn("hw: stop_ok at %I0.0: same channel as start (line 3)", hw[0][1])
        self.assertIn("hw: door at %I2.0: no module of the rack", hw[1][1])
        self.assertIn("hw: flow at %ID130: does not match the analog channels of slot 4 SM 1231 AI4", hw[2][1])
        self.assertTrue(all(i.severity == "warning" for i in iss if i.msg.startswith("hw:")))
        self.assertEqual([i for i in iss if i.severity == "error"], [])
        self.assertEqual(self.hw(check(self.SRC, "siemens-s7-1200")), [])  # 沒有機架 → 沒有 hw 檢查(既有行為不變)
        self.assertEqual(self.hw(check(self.SRC, "siemens-s7-1200", rack=json.dumps(_demo()))), hw)  # JSON 文字也可以

    def test_profile_mismatch_and_rack_errors(self):
        hw = self.hw(check(self.SRC, "iec", rack=_demo()))
        self.assertEqual(hw[0][0], 0)
        self.assertIn("rack is a siemens-s7-1200 configuration", hw[0][1])
        self.assertIn("--profile siemens-s7-1200", hw[0][1])
        bad = dict(_demo(), cpu="CPU 1212C DC/DC/DC")
        hw = self.hw(check(self.SRC, "siemens-s7-1200", rack=bad))
        self.assertIn("rack configuration has 2 error(s) (plc-st hw check): 插槽 4:", hw[0][1])

    def test_type_errors_not_duplicated(self):
        src = "PROGRAM P\nVAR a AT %IW64 : BOOL; END_VAR\nEND_PROGRAM"
        iss = check(src, "siemens-s7-1200", rack=_demo())
        self.assertEqual(len([i for i in iss if "does not fit address" in i.msg]), 1)
        self.assertEqual(self.hw(iss), [])

    def test_syntax_error_and_bad_rack(self):
        iss = check("PROGRAM P\nVAR a AT %I2.0 : BOOL END_VAR\nEND_PROGRAM", "siemens-s7-1200", rack=_demo())
        self.assertEqual([i.severity for i in iss], ["error"])
        with self.assertRaises(STError):
            check(self.SRC, "siemens-s7-1200", rack={"cpu": "SM 1221 DI16"})

    def test_globals_and_fb_decls(self):
        src = """VAR_GLOBAL g_door AT %I2.1 : BOOL; END_VAR
FUNCTION_BLOCK FB_X
VAR fb_in AT %I3.0 : BOOL; END_VAR
END_FUNCTION_BLOCK
PROGRAM P
VAR x : FB_X; END_VAR
x();
END_PROGRAM"""
        hw = self.hw(check(src, "siemens-s7-1200", rack=_demo()))
        self.assertEqual([ln for ln, _ in hw], [1, 3])

    def test_tank_example_program(self):
        src = _read("tank_s7_1200.st")
        iss = check(src, "siemens-s7-1200", rack=_demo())
        self.assertEqual([str(i) for i in iss if i.severity == "error" or i.msg.startswith("hw:")], [])
        code, out, err = _cli("run", os.path.join(RACK_DIR, "tank_s7_1200.st"), "--profile", "siemens-s7-1200", "--cycles", "3",
                              "--set", "I_StopOk=TRUE", "--set", "I_EStopOk=TRUE", "--set", "I_LevelLow=TRUE",
                              "--set", "AI_Level=13824", "--at", "1:I_StartPB=TRUE")
        self.assertEqual(code, 0, err)
        rows = list(csv.DictReader(io.StringIO(out)))
        self.assertEqual([r["Q_Pump"] for r in rows], ["False", "True", "True"])
        self.assertEqual(rows[-1]["AQ_ValvePos"], "13824")  # 50 % → 13824(4–20 mA 原始值)
        # 宣告與點位表一致(由 plc-st tags 產生)
        decl = {p["name"]: p["address"] for p in points_from_decls(parse(src)["decls"])}
        table = {p["name"]: p["address"] for p in points_from_tags(_read("tank_s7_1200.csv")) if p["address"]}
        self.assertEqual(decl, table)


class TagPreview(unittest.TestCase):
    def test_preview_with_rack(self):
        pv = preview_tags(_read("tank_mistakes.csv"), rack=_demo())
        self.assertEqual(pv["hw"]["warnings"], 9)
        by = {r["line"]: r["hw"] for r in pv["rows"]}
        self.assertEqual(by[2], [])
        self.assertEqual(len(by[3]), 1)
        self.assertIn("接在同一個通道", by[3][0])
        self.assertEqual(pv["errors"], 0)

    def test_preview_without_rack_unchanged(self):
        pv = preview_tags(_read("tank_mistakes.csv"))
        self.assertNotIn("hw", pv)
        self.assertTrue(all("hw" not in r for r in pv["rows"]))

    def test_rows_with_errors_skipped(self):
        text = "name,type,direction,init,comment,address\na,BOOL,SIDEWAYS,,,\nb,BOOL,IN,,,%I2.0\n"
        pv = preview_tags(text, rack=_demo())
        self.assertEqual(pv["errors"], 1)
        self.assertEqual([(r["line"], len(r["hw"])) for r in pv["rows"]], [(2, 0), (3, 1)])

    def test_iec_addressing(self):
        text = "name,type,direction,init,comment,address\nlvl,INT,IN,,,%IW64\n"
        self.assertEqual(preview_tags(text, rack=_demo(), addressing="iec")["hw"]["warnings"], 0)
        self.assertEqual(preview_tags(text, rack=_demo())["hw"]["warnings"], 0)
        text = "name,type,direction,init,comment,address\nlvl,INT,IN,,,%IW32\n"
        self.assertEqual(preview_tags(text, rack=_demo(), addressing="iec")["hw"]["warnings"], 0)
        self.assertEqual(preview_tags(text, rack=_demo())["hw"]["warnings"], 1)


class Assign(unittest.TestCase):
    def setUp(self):
        self.rack = build(_demo())

    def test_assign_example(self):
        out, done, skipped = assign(self.rack, _read("tank_unassigned.csv"))
        self.assertEqual([(n, a) for _, n, a, _ in done],
                         [("I_StartPB", "%I0.0"), ("I_StopOk", "%I0.1"), ("I_EStopOk", "%I0.2"), ("I_LevelHigh", "%I0.3"),
                          ("I_LevelLow", "%I0.4"), ("Q_Pump", "%Q0.0"), ("Q_Valve", "%Q0.1")])
        self.assertEqual(done[0][3], "CPU 1214C DC/DC/DC 內建 DI 通道 0")
        self.assertEqual([(ln, n) for ln, n, _ in skipped], [(9, "level")])
        self.assertIn("INT 不自動配置", skipped[0][2])
        rows = parse_tags(out)
        self.assertEqual({r["name"]: r["address"] for r in rows}["I_StartPB"], "%I0.0")
        self.assertEqual({r["name"]: r["address"] for r in rows}["sp_level"], "")
        self.assertEqual(out.splitlines()[0], "name,type,direction,init,comment,address")
        self.assertEqual(check_points(self.rack, points_from_tags(out)), [])
        self.assertEqual(len(out.splitlines()), len(_read("tank_unassigned.csv").splitlines()))

    def test_existing_addresses_respected(self):
        text = ("name,type,direction,init,comment,addr\n\n"
                "a,BOOL,IN,,\"註解,含逗號\",%I0.0\n"
                "b,BOOL,IN,,,\n"
                "c,BOOL,IN,,,%I0.2\n"
                "d,BOOL,IN,,,\n"
                "e,BOOL,OUT,,,%Q0.0\n"
                "f,BOOL,OUT,,,\n")
        out, done, skipped = assign(self.rack, text)
        self.assertEqual([(n, a) for _, n, a, _ in done], [("b", "%I0.1"), ("d", "%I0.3"), ("f", "%Q0.1")])
        self.assertEqual(skipped, [])
        rows = list(csv.reader(io.StringIO(out)))
        self.assertEqual(rows[0], ["name", "type", "direction", "init", "comment", "addr"])
        self.assertEqual(rows[1][4], "註解,含逗號")
        self.assertEqual([r[5] for r in rows[1:]], ["%I0.0", "%I0.1", "%I0.2", "%I0.3", "%Q0.0", "%Q0.1"])

    def test_out_of_channels(self):
        rack = build({"cpu": "CPU 1211C DC/DC/DC"})
        text = "name,type,direction\n" + "".join(f"i{k},BOOL,IN\n" for k in range(8))
        out, done, skipped = assign(rack, text)
        self.assertEqual([a for _, _, a, _ in done], [f"%I0.{b}" for b in range(6)])
        self.assertEqual([(n, w) for _, n, w in skipped], [("i6", "DI 通道不足(機架共 6 點)"), ("i7", "DI 通道不足(機架共 6 點)")])

    def test_iec_format_and_order(self):
        rack = build({"cpu": "CPU 1211C DC/DC/DC", "sb": "SB 1221 DI4", "slots": {}})
        text = "name,type,direction\n" + "".join(f"i{k},BOOL,IN\n" for k in range(8))
        _, done, _ = assign(rack, text, "iec")
        self.assertEqual([a for _, _, a, _ in done], [f"%IX0.{b}" for b in range(6)] + ["%IX4.0", "%IX4.1"])
        self.assertIn("訊號板 SB 1221 DI4 DI 通道 0", done[6][3])

    def test_bad_table_rejected(self):
        with self.assertRaises(STError):
            assign(self.rack, "name,type,direction\na,BOOL,IN\na,BOOL,IN\n")
        with self.assertRaises(STError):
            assign(self.rack, "name,type,direction\na,BOOL,IN\n", "word")


class Cli(unittest.TestCase):
    def test_hw_check(self):
        code, out, err = _cli("hw", "check", DEMO)
        self.assertEqual(code, 0, err)
        for frag in ("機架組態", "示範機架(原型組合)", "CPU 內建  CPU 1214C DC/DC/DC  DI 14  %I0.0 – %I1.5", "插槽 4",
                     "%IW128 – %IW134  推定", "通道合計:DI 30 · DQ 26 · AI 6 · AQ 2", "模組耗電 430 mA / CPU 1214C DC/DC/DC 可供 1600 mA",
                     "組態檢查:沒有問題"):
            self.assertIn(frag, out)
        code, out, err = _cli("hw", "check", DEMO, "--tags", os.path.join(RACK_DIR, "tank_s7_1200.csv"))
        self.assertEqual(code, 0, err)
        self.assertIn("交叉檢查:沒有問題", out)
        mistakes = os.path.join(RACK_DIR, "tank_mistakes.csv")
        code, out, _ = _cli("hw", "check", DEMO, "--tags", mistakes)
        self.assertEqual(code, 0)
        self.assertIn("交叉檢查:9 個警告", out)
        self.assertIn("warning: line 4: hw: I_Spare 的 %I1.6 通道不存在", out)
        self.assertEqual(_cli("hw", "check", DEMO, "--tags", mistakes, "--strict")[0], 1)
        self.assertEqual(_cli("hw", "check", DEMO, "--strict")[0], 0)

    def test_hw_check_errors_and_json(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "rack.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"cpu": "CPU 1212C DC/DC/DC", "slots": {"2": "SM 1221 DI8", "4": "SM 1222 DQ8"}}, f)
            code, out, _ = _cli("hw", "check", p)
            self.assertEqual(code, 1)
            self.assertIn("組態檢查:1 個錯誤", out)
            self.assertIn("error: 插槽 4:CPU 1212C DC/DC/DC 最多接 2 個擴充模組", out)
            with open(p, "w", encoding="utf-8") as f:
                f.write('{"cpu": "SM 1221 DI8"}')
            code, out, err = _cli("hw", "check", p)
            self.assertEqual((code, out), (1, ""))
            self.assertIn("error: cpu:SM 1221 DI8 是擴充模組 SM", err)
            bad = os.path.join(d, "bad.csv")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("name,type,direction\na,BOOL,IN\na,BOOL,IN\n")
            code, out, _ = _cli("hw", "check", DEMO, "--tags", bad)
            self.assertEqual(code, 1)
            self.assertIn("點位表有 1 處錯誤", out)
        code, out, _ = _cli("hw", "check", DEMO, "--tags", os.path.join(RACK_DIR, "tank_mistakes.csv"), "--json")
        j = json.loads(out)
        self.assertEqual(set(j), {"rack", "channels", "addressing", "tags"})
        self.assertEqual(len(j["channels"]), 64)
        self.assertEqual(j["rack"]["totals"]["DI"], 30)
        self.assertEqual(len(j["tags"]["issues"]), 9)
        self.assertEqual(j["tags"]["io"], 11)

    def test_hw_assign(self):
        with tempfile.TemporaryDirectory() as d:
            o = os.path.join(d, "out.csv")
            code, out, err = _cli("hw", "assign", DEMO, "--tags", os.path.join(RACK_DIR, "tank_unassigned.csv"), "-o", o)
            self.assertEqual((code, out), (0, ""))
            self.assertIn("line 2: I_StartPB → %I0.0(CPU 1214C DC/DC/DC 內建 DI 通道 0)", err)
            self.assertIn("line 9: level 未配置", err)
            self.assertIn("已配置 7 個點位、未配置 1 個", err)
            with open(o, encoding="utf-8") as f:
                self.assertEqual(check_points(build(_demo()), points_from_tags(f.read())), [])
        code, out, _ = _cli("hw", "assign", DEMO, "--tags", os.path.join(RACK_DIR, "tank_unassigned.csv"), "--addressing", "iec")
        self.assertEqual(code, 0)
        self.assertIn("I_StartPB,BOOL,IN,,啟動按鈕(常開),%IX0.0", out)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "rack.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"cpu": "CPU 1211C DC/DC/DC", "slots": {"2": "SM 1221 DI8"}}, f)
            code, _, err = _cli("hw", "assign", p, "--tags", os.path.join(RACK_DIR, "tank_unassigned.csv"))
            self.assertEqual(code, 1)
            self.assertIn("機架組態有錯誤", err)

    def test_check_with_rack(self):
        st = os.path.join(RACK_DIR, "tank_s7_1200.st")
        code, out, _ = _cli("check", st, "--rack", DEMO)
        self.assertEqual(code, 0)
        self.assertNotIn("hw:", out)
        self.assertIn("dialect:", out)  # --rack 沒指定 --profile → 用機架的 siemens-s7-1200
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "p.st")
            with open(p, "w", encoding="utf-8") as f:
                f.write(CheckerIntegration.SRC)
            code, out, _ = _cli("check", p, "--rack", DEMO)
            self.assertEqual(code, 0)
            self.assertEqual(out.count("hw:"), 3)
            code, out, _ = _cli("check", p, "--rack", DEMO, "--profile", "codesys")
            self.assertIn("warning: hw: rack is a siemens-s7-1200 configuration", out)
            code, out, _ = _cli("check", p)
            self.assertNotIn("hw:", out)

    def test_parser(self):
        a = build_parser().parse_args(["hw", "check", "r.json", "--tags", "t.csv", "--addressing", "iec", "--json", "--strict"])
        self.assertEqual((a.hw_cmd, a.rack, a.tags, a.addressing, a.json, a.strict), ("check", "r.json", "t.csv", "iec", True, True))
        a = build_parser().parse_args(["hw", "assign", "r.json", "--tags", "t.csv", "-o", "o.csv"])
        self.assertEqual((a.hw_cmd, a.output, a.addressing), ("assign", "o.csv", "s7"))
        a = build_parser().parse_args(["check", "p.st", "--rack", "r.json"])
        self.assertEqual((a.rack, a.profile), ("r.json", None))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            build_parser().parse_args(["hw", "assign", "r.json"])  # --tags 必填


class WebApi(unittest.TestCase):
    def test_hw_rack(self):
        code, out = handle("POST", "/api/hw/rack", {"rack": _demo(), "csv": _read("tank_mistakes.csv")}, None)
        self.assertEqual(code, 200)
        self.assertEqual(out["rack"]["cpu"], "CPU 1214C DC/DC/DC")
        self.assertEqual(len(out["channels"]), 64)
        self.assertEqual(len(out["tags"]["issues"]), 9)
        code, out = handle("POST", "/api/hw/rack", {"rack": json.dumps(_demo())}, None)
        self.assertEqual((code, "tags" in out), (200, False))
        self.assertEqual(out, report(build(_demo())))
        code, out = handle("POST", "/api/hw/rack", {}, None)
        self.assertEqual(code, 400)
        self.assertIn("缺少 cpu", out["error"])

    def test_check_and_preview_with_rack(self):
        code, out = handle("POST", "/api/check", {"code": CheckerIntegration.SRC, "profile": "siemens-s7-1200",
                                                  "rack": _demo()}, None)
        self.assertEqual(code, 200)
        self.assertEqual(sum(i["msg"].startswith("hw:") for i in out["issues"]), 3)
        code, out = handle("POST", "/api/check", {"code": CheckerIntegration.SRC, "profile": "siemens-s7-1200"}, None)
        self.assertEqual(sum(i["msg"].startswith("hw:") for i in out["issues"]), 0)
        code, out = handle("POST", "/api/tags/preview", {"csv": _read("tank_mistakes.csv"), "rack": _demo()}, None)
        self.assertEqual((code, out["hw"]["warnings"]), (200, 9))
        code, out = handle("POST", "/api/tags/preview", {"csv": _read("tank_mistakes.csv")}, None)
        self.assertNotIn("hw", out)
        code, out = handle("POST", "/api/tags/preview", {"csv": "name,type\na,BOOL\n", "rack": {"cpu": "x"}}, None)
        self.assertEqual(code, 400)


class Examples(unittest.TestCase):
    def test_example_files(self):
        cfg = _demo()
        self.assertEqual(cfg["cpu"], "CPU 1214C DC/DC/DC")
        # E11 H4:插槽 4 / 5 寫成物件加 analog(量程 / 工程值),型號不變
        self.assertEqual({k: v if isinstance(v, str) else v["model"] for k, v in cfg["slots"].items()},
                         {"2": "SM 1221 DI16", "3": "SM 1222 DQ16", "4": "SM 1231 AI4", "5": "SM 1232 AQ2"})
        self.assertEqual(cfg["slots"]["4"]["analog"]["AI.0"]["range"], "4-20mA")
        self.assertEqual(build(copy.deepcopy(cfg)).issues, [])
        # 故意寫錯的點位表:每一列(除了第 2、7 行)都有一種問題
        iss = check_points(build(cfg), points_from_tags(_read("tank_mistakes.csv")))
        self.assertEqual(len({i["code"] for i in iss}), 7)

    def test_ci_examples_covers_racks(self):
        with open(os.path.join(ROOT, "tools", "ci_examples.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('"examples", "rack", "**", "*.json"', src)  # E11 H6:含子資料夾(examples/rack/mixer_1215c/)
        self.assertIn('_mistakes.csv', src)


if __name__ == "__main__":
    unittest.main()
