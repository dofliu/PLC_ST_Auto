"""E11 H3(第 1 次):「模擬」頁機架卡片的後端與資料。

- `GET /api/hw/catalog`:組態下拉選單(CPU 13 / SM 18 / SB 9、每個 CPU 可接的插槽、寬度與 H0 模型庫一致)+ 液位槽範例
  (`plc_st/samples/rack_s7_1200.json`,由 `tools/build_samples.py` 從 `examples/rack/` 產生,兩者必須一致)
- 機架:每個通道有 id(`cpu:DI.3`、`2:AI.0`,對應模型庫燈號 `kind.index`)、組態問題標出位置(DIAG 紅 / 空插槽 / 紅框)、
  裝不上的模組列在 rejected、summary 附 CPU 可用插槽
- 通道綁定 `bindings()`:位元位址、BYTE / WORD 整組讀取數位通道(位元序號依 S7 big-endian / IEC little-endian,與虛擬 PLC
  共用記憶體相同)、類比通道對齊的 16 位元存取;寫錯的(INT 接數位通道、類比對不齊 / 跨通道、%M)不綁定;點位表與程式合併
- `mismatches()`:點位表與程式的位址不一致、程式宣告沒有 AT;`view()` / `POST /api/hw/rack`(帶 code / profile)
- UI 靜態檢查(卡片、tabHook、清除記憶)與 CI 加入 `tests/ui_e11_h3.js`
"""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_samples  # noqa: E402
from plc_st import rack as R  # noqa: E402
from plc_st.hwcatalog import catalog_data, load  # noqa: E402
from plc_st.lexer import STError  # noqa: E402
from plc_st.parser import parse  # noqa: E402
from plc_st.web import handle  # noqa: E402

RACK_DIR = os.path.join(ROOT, "examples", "rack")
HW = os.path.join(ROOT, "plc_st", "web", "hw", "s7_1200")


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def _demo():
    return json.loads(_read("examples", "rack", "s7_1200_demo.json"))


def _index():
    return json.loads(_read("plc_st", "web", "hw", "s7_1200", "index.json"))


def _pt(name, addr, typ="BOOL", line=1, **kw):
    return dict({"name": name, "type": typ, "address": addr, "line": line}, **kw)


class Catalog(unittest.TestCase):
    def test_catalog_data(self):
        d = catalog_data()
        self.assertEqual((len(d["cpu"]), len(d["sm"]), len(d["sb"])), (13, 18, 9))
        self.assertEqual(d["slots"], list(range(2, 10)))
        self.assertEqual(d["profile"], "siemens-s7-1200")
        self.assertEqual(d["images"], "/hw/s7_1200/index.json")
        cat = load()
        for c in d["cpu"]:
            self.assertEqual(c["slots"], cat.cpu_slots(cat.find(c["id"])), c["id"])
        self.assertEqual([c["slots"] for c in d["cpu"] if c["family"] == "CPU 1211C"], [[], [], []])
        self.assertEqual([c["slots"] for c in d["cpu"] if c["family"] == "CPU 1212C"], [[2, 3]] * 3)

    def test_every_catalog_model_has_an_image_of_the_same_width(self):
        """下拉選單的每個型號在 H0 模型庫都有正視圖,寬度相同(機架圖用型錄寬度排版)。"""
        models = _index()["models"]
        d = catalog_data()
        for e in d["cpu"] + d["sm"] + d["sb"]:
            self.assertIn(e["id"], models)
            self.assertEqual(models[e["id"]]["width_mm"], e["width_mm"], e["id"])
            self.assertEqual(models[e["id"]]["type"], e["type"], e["id"])

    def test_api_catalog_and_example(self):
        code, out = handle("GET", "/api/hw/catalog", {}, None)
        self.assertEqual(code, 200)
        self.assertEqual(len(out["cpu"]), 13)
        ex = out["example"]
        self.assertEqual(ex, build_samples.build_rack())
        self.assertEqual(ex["rack"], _demo())
        self.assertEqual(ex["code"], _read("examples", "rack", "tank_s7_1200.st"))
        self.assertEqual(ex["profile"], "siemens-s7-1200")

    def test_sample_file_in_sync(self):
        self.assertEqual(_read("plc_st", "samples", "rack_s7_1200.json"), build_samples.render(build_samples.build_rack()),
                         "plc_st/samples/rack_s7_1200.json 與 examples/rack/ 不一致:執行 python tools/build_samples.py")
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_samples.py"), "--check"],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("rack_s7_1200.json 一致", out.stdout)


class RackModel(unittest.TestCase):
    def test_channel_ids_map_to_leds(self):
        """通道 id = 位置:種類.序號,與 H0 模型庫的燈號(kind, index)一一對應(CPU 內建類比沒有燈)。"""
        cfg = _demo()
        cfg["sb"] = "SB 1223 DI2/DQ2"
        rk = R.build(cfg)
        ids = [c["id"] for c in rk.channels]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("cpu:DI.13", ids)
        self.assertIn("sb:DQ.1", ids)
        self.assertIn("5:AQ.1", ids)
        models = _index()["models"]
        led = {pl["place"]: {f"{L['kind']}.{L.get('index')}" for L in models[pl["module"]]["leds"]} for pl in rk.places}
        no_led = [c["id"] for c in rk.channels if c["id"].split(":")[1] not in led[c["place"]]]
        self.assertEqual(no_led, ["cpu:AI.0", "cpu:AI.1"])

    def test_issue_places_and_rejected(self):
        r = R.build({"cpu": "CPU 1212C DC/DC/DC", "sb": "SM 1221 DI8",
                     "slots": {"2": "SM 1221 DI16", "4": "SM 1222 DQ16", "5": "XYZ", "9": {"model": "SM 1231 AI4"}}})
        by = {tuple(i["places"]): i for i in r.issues}
        self.assertEqual(set(by), {("sb",), (4,), (5,), (9,)})
        self.assertTrue(all(i["severity"] == "error" for i in r.issues))
        self.assertEqual([(x["place"], x["model"]) for x in r.rejected],
                         [("sb", "SM 1221 DI8"), (4, "SM 1222 DQ16"), (5, "XYZ"), (9, "SM 1231 AI4")])
        self.assertIn("最多接 2 個擴充模組", r.rejected[1]["msg"])
        s = r.summary()
        self.assertEqual(s["slots"], [2, 3])
        self.assertEqual(s["rejected"], r.rejected)

    def test_overlap_marks_both_places_gap_marks_empty_slots(self):
        cfg = _demo()
        cfg["slots"]["2"] = {"model": "SM 1221 DI8", "start": {"DI": 0}}
        r = R.build(cfg)
        err = [i for i in r.issues if i["severity"] == "error"]
        self.assertEqual(len(err), 1)
        self.assertEqual(err[0]["places"], ["cpu", 2])
        self.assertIn("位址重疊", err[0]["msg"])
        cfg = _demo()
        del cfg["slots"]["3"]
        r = R.build(cfg)
        self.assertEqual([(i["severity"], i["places"]) for i in r.issues], [("warning", [3])])
        self.assertEqual(r.rejected, [])

    def test_bus_overcurrent_is_rack_wide(self):
        """型錄裡任何合法組合都不會超過 5 V 匯流排(1214C 接滿 8 個最耗電的 SM 1223 DI16/DQ16 = 1480 / 1600 mA),
        所以把型錄副本的 CPU 可供電流調低來驗證:匯流排問題屬於整個機架(places 空),不標在某個模組上。"""
        full = {"cpu": "CPU 1214C DC/DC/DC", "slots": {str(n): "SM 1223 DI16/DQ16" for n in range(2, 10)}}
        self.assertEqual(R.build(full).issues, [])
        cat = load()
        cat.find("CPU 1214C DC/DC/DC")["bus_ma"] = 300
        r = R.build(full, cat=cat)
        bus = [i for i in r.issues if "匯流排" in i["msg"]]
        self.assertEqual([(i["severity"], i["places"]) for i in bus], [("error", [])])
        self.assertIn("1480 mA", bus[0]["msg"])


class Bindings(unittest.TestCase):
    def setUp(self):
        self.rk = R.build(_demo())

    def ids(self, p, adr="s7"):
        return [(c["id"], b) for c, b in R.bind_targets(self.rk, p, adr)]

    def test_bit_and_analog(self):
        self.assertEqual(self.ids(_pt("a", "%I0.3")), [("cpu:DI.3", None)])
        self.assertEqual(self.ids(_pt("a", "%IX8.7")), [("2:DI.7", None)])
        self.assertEqual(self.ids(_pt("q", "%Q13.7")), [("3:DQ.15", None)])
        self.assertEqual(self.ids(_pt("t", "%IW66", "INT")), [("cpu:AI.1", None)])
        self.assertEqual(self.ids(_pt("t", "%IW130", "WORD")), [("4:AI.1", None)])
        self.assertEqual(self.ids(_pt("v", "%QW146", "INT")), [("5:AQ.1", None)])

    def test_word_on_digital_bit_positions(self):
        """WORD 整組讀取 SM 1221 DI16:S7 big-endian(%I8.0 = 位元 8、%I9.0 = 位元 0),IEC 定址 %IW4 = 位元組 8–9、little-endian。"""
        got = dict(self.ids(_pt("w", "%IW8", "WORD")))
        self.assertEqual(len(got), 16)
        self.assertEqual((got["2:DI.0"], got["2:DI.7"], got["2:DI.8"], got["2:DI.15"]), (8, 15, 0, 7))
        got = dict(self.ids(_pt("w", "%IW4", "WORD"), "iec"))
        self.assertEqual((got["2:DI.0"], got["2:DI.8"], got["2:DI.15"]), (0, 8, 15))
        got = dict(self.ids(_pt("b", "%IB1", "BYTE")))
        self.assertEqual(got, {f"cpu:DI.{8 + k}": k for k in range(6)})  # CPU 只有 14 點:%I1.6、%I1.7 沒有通道

    def test_bit_positions_match_virtual_plc_memory(self):
        """位元序號與虛擬 PLC 的共用記憶體一致:WORD 寫入後,同位址的 BOOL 讀到的值 = WORD 的該位元。"""
        from plc_st.interpreter import VirtualPLC
        src = ("PROGRAM P\nVAR\n w AT %QW12 : WORD;\n a AT %Q12.0 : BOOL;\n b AT %Q13.0 : BOOL;\n"
               " c AT %Q12.7 : BOOL;\nEND_VAR\nw := 16#8001;\nEND_PROGRAM\n")
        for prof, adr, word_addr in (("siemens-s7-1200", "s7", "%QW12"), ("iec", "iec", "%QW6")):
            plc = VirtualPLC(src.replace("%QW12", word_addr), profile=prof)
            plc.scan()
            bits = dict(self.ids(_pt("w", word_addr, "WORD"), adr))
            w = 0x8001
            for name, ch in (("a", "3:DQ.0"), ("b", "3:DQ.8"), ("c", "3:DQ.7")):
                self.assertEqual(plc.vars[name], bool(w >> bits[ch] & 1), (prof, name))

    def test_not_bound(self):
        for p in (_pt("i", "%IW8", "INT"), _pt("d", "%ID128", "DINT"), _pt("r", "%ID128", "REAL"),
                  _pt("x", "%IW129", "INT"), _pt("y", "%I64.0"), _pt("m", "%M0.0"), _pt("m", "%MW2", "WORD"),
                  _pt("z", "%I1.6"), _pt("n", "%I2.0"), _pt("e", ""), _pt("e", "bogus")):
            self.assertEqual(self.ids(p), [], p)

    def test_bindings_merge_and_duplicates(self):
        tags = [_pt("I_Start", "%I0.0", line=2), _pt("I_Stop", "%I0.0", line=3), _pt("Lvl", "%IW128", "INT", line=4)]
        code = [_pt("i_start", "%IX0.0", line=10), _pt("Lvl", "%IW128", "INT", line=12), _pt("extra", "%Q0.1", line=13)]
        b = R.bindings(self.rk, tags, code)
        self.assertEqual(b["cpu:DI.0"], [
            {"name": "I_Start", "type": "BOOL", "address": "%I0.0", "bit": None, "tags": 2, "code": 10},
            {"name": "I_Stop", "type": "BOOL", "address": "%I0.0", "bit": None, "tags": 3, "code": None}])
        self.assertEqual(b["4:AI.0"], [{"name": "Lvl", "type": "INT", "address": "%IW128", "bit": None, "tags": 4, "code": 12}])
        self.assertEqual(b["cpu:DQ.1"][0]["tags"], None)
        self.assertEqual(set(b), {"cpu:DI.0", "4:AI.0", "cpu:DQ.1"})

    def test_code_arrays_expand(self):
        prog = parse("PROGRAM P\nVAR\n lim AT %I8.6 : ARRAY[0..3] OF BOOL;\n ai AT %IW128 : ARRAY[1..2] OF INT;\nEND_VAR\nEND_PROGRAM\n")
        b = R.bindings(self.rk, (), R.program_points(prog))
        self.assertEqual(sorted(b), ["2:DI.6", "2:DI.7", "2:DI.8", "2:DI.9", "4:AI.0", "4:AI.1"])  # %I8.6、%I8.7、%I9.0、%I9.1
        self.assertEqual(b["2:DI.8"][0]["name"], "lim[2]")
        self.assertEqual(b["4:AI.1"][0]["name"], "ai[2]")


class Mismatch(unittest.TestCase):
    def test_address_differs_or_missing_at(self):
        tags = [_pt("A", "%I0.0", line=2), _pt("B", "%IX0.1", line=3), _pt("C", "%Q0.0", line=4), _pt("D", "%M0.0", line=5),
                _pt("E", "%I0.4", line=6)]
        prog = parse("PROGRAM P\nVAR\n a AT %I0.2 : BOOL;\n b AT %I0.1 : BOOL;\n c : BOOL;\n d : BOOL;\nEND_VAR\nEND_PROGRAM\n")
        mm = R.mismatches(tags, prog["decls"])
        self.assertEqual([(m["name"], m["line"], m["tags_line"]) for m in mm], [("A", 3, 2), ("C", 5, 4)])
        self.assertIn("點位表第 2 行為 %I0.0,程式第 3 行為 %I0.2", mm[0]["msg"])
        self.assertIn("宣告沒有 AT 位址", mm[1]["msg"])


class View(unittest.TestCase):
    def setUp(self):
        self.ex = build_samples.build_rack()
        self.rk = R.build(self.ex["rack"])

    def test_tank_example_clean(self):
        v = R.view(self.rk, self.ex["tags_csv"], self.ex["code"], "siemens-s7-1200")
        self.assertEqual(v["addressing"], "s7")
        self.assertEqual((v["bound"], v["tags"]["issues"], v["code"]["issues"], v["mismatch"], v["profile_note"]),
                         (12, [], [], [], None))
        self.assertEqual(v["code"]["points"], 12)
        self.assertEqual(v["spans"]["cpu"], ["DI %I0.0–%I1.5", "DQ %Q0.0–%Q1.1", "AI %IW64–%IW66"])
        self.assertTrue(all("display" not in c for c in v["channels"]))
        both = [x for lst in v["bindings"].values() for x in lst if x["tags"] and x["code"]]
        self.assertEqual(len(both), 12)

    def test_profile_iec(self):
        v = R.view(self.rk, self.ex["tags_csv"], self.ex["code"], "iec")
        self.assertEqual(v["addressing"], "iec")
        self.assertIn("目前 Profile 為 iec", v["profile_note"])
        self.assertIn("siemens-s7-1200", v["profile_note"])
        self.assertEqual(v["spans"]["4"], ["AI %IW64–%IW67"])
        ch = {c["id"]: c for c in v["channels"]}
        self.assertEqual((ch["4:AI.0"]["display"], ch["cpu:DI.0"]["display"]), ("%IW64", "%IX0.0"))
        self.assertLess(v["bound"], 12)  # %IW128 / %QW144 在 IEC word 編號下不在模組上
        self.assertTrue(v["code"]["issues"])
        self.assertEqual(R.view(self.rk, None, None, "siemens-s7-1500")["addressing"], "s7")

    def test_syntax_error_and_bad_tags(self):
        v = R.view(self.rk, self.ex["tags_csv"], "PROGRAM P\nVAR x AT %I0.0 : BOOL;\nEND_VAR\nx := ;\nEND_PROGRAM\n",
                   "siemens-s7-1200")
        self.assertTrue(v["code"]["error"])
        self.assertEqual(v["bound"], 12)  # 只剩點位表的綁定
        self.assertEqual(v["mismatch"], [])
        v = R.view(self.rk, "name,type,direction,address\na,BOOL,IN,%I0.0\na,BOOL,IN,%I0.1\n", self.ex["code"], "siemens-s7-1200")
        self.assertEqual(v["tags"]["errors"], 1)
        self.assertTrue(all(x["tags"] is None for lst in v["bindings"].values() for x in lst))


class Api(unittest.TestCase):
    def test_rack_api_backward_compatible(self):
        code, out = handle("POST", "/api/hw/rack", {"rack": _demo(), "csv": _read("examples", "rack", "tank_mistakes.csv")}, None)
        self.assertEqual(code, 200)
        self.assertEqual(set(out), {"rack", "channels", "addressing", "tags"})
        self.assertEqual(len(out["tags"]["issues"]), 9)

    def test_rack_api_view(self):
        ex = build_samples.build_rack()
        code, out = handle("POST", "/api/hw/rack", {"rack": ex["rack"], "csv": ex["tags_csv"], "code": ex["code"],
                                                    "profile": "siemens-s7-1200"}, None)
        self.assertEqual(code, 200)
        self.assertTrue({"bindings", "bound", "code", "mismatch", "profile_note", "spans"} <= set(out))
        self.assertEqual(out["bound"], 12)
        code, out = handle("POST", "/api/hw/rack", {"rack": ex["rack"], "csv": "", "code": "", "profile": "iec"}, None)
        self.assertEqual(code, 200)
        self.assertNotIn("tags", out)
        self.assertEqual((out["bound"], out["addressing"]), (0, "iec"))
        code, out = handle("POST", "/api/hw/rack", {"rack": ex["rack"], "code": 5}, None)
        self.assertEqual(code, 400)
        self.assertIn("field code must be text", out["error"])
        code, out = handle("POST", "/api/hw/rack", {"rack": {"cpu": "CPU 9999"}, "code": "", "profile": "iec"}, None)
        self.assertEqual(code, 400)
        self.assertIn("型錄中沒有硬體型號", out["error"])

    def test_cli_json_unchanged_keys(self):
        """`plc-st hw check --json` 仍只有 rack / channels / addressing / tags(通道多了 id)。"""
        rk = R.build(_demo())
        rep = R.report(rk, None)
        self.assertEqual(set(rep), {"rack", "channels", "addressing"})
        self.assertEqual(rep["channels"][0]["id"], "cpu:DI.0")
        with self.assertRaises(STError):
            R.build({"cpu": "SM 1221 DI8"})


class Ui(unittest.TestCase):
    def test_static(self):
        html = _read("plc_st", "web", "index.html")
        for s in ('id="rackcard"', 'id="rk_cpu"', 'id="rkslots"', 'id="rkjson"', 'id="rkstage"', 'id="rkch"',
                  "api('/api/hw/catalog')", "api('/api/hw/rack'", "rackShow()", "rk.zoom='fit';rackClear(true)",
                  "mem.set('rack',c)", "data-tline", '<symbol id="i-rack"'):
            self.assertIn(s, html, s)
        sim = html.index('id="tab_sim"')
        self.assertLess(sim, html.index('id="rackcard"'))
        self.assertLess(html.index('id="rackcard"'), html.index('id="tab_test"'))

    def test_ci_runs_ui_test(self):
        self.assertIn("node tests/ui_e11_h3.js", _read(".github", "workflows", "ci.yml"))


if __name__ == "__main__":
    unittest.main()
