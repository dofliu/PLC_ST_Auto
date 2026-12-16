"""E11 H3(第 2 次):機架燈號跟著模擬。

UI(`plc_st/web/index.html` 的 rkLive / rkApply)把互動模擬每個掃描週期、批次 / 長時程波形游標所在週期的那一列,
依 `POST /api/hw/rack` 的 bindings 變數名稱對到快照欄位,整組讀取取 `bit` 位元(floor(v / 2**bit) % 2)。
這裡驗證 UI 依賴的資料契約(JS 本身由 `tests/ui_e11_h3b.js` 驗證):
1. 程式 AT 綁定的名稱 = 虛擬 PLC 快照欄位(陣列元素、多維陣列列優先 `grid[1,2]`(修正前為 `grid[#5]` 對不到)、VAR_GLOBAL),
   AT %I → section input(可切換)、AT %Q → output;S7 與 IEC 定址都成立
2. 點位表與程式都有時以程式為準:只在點位表的綁定 code 行號為 None(UI 顯示「沒有模擬值」);功能塊內的 AT 變數有綁定但不在快照
3. 點 WORD 整組讀取的輸入燈 = 切換該位元:寫入 2**bit 後,接在同一通道的 BOOL 變為 TRUE、其他通道不變(S7 big-endian / IEC little-endian)
4. 液位槽範例經 API 實際跑:啟動 → Q_Pump 通道 TRUE;AI 原始值 13824 → 出料閥 TRUE、閥開度讀值 13824
5. UI 靜態(hook、CI 執行 ui_e11_h3b.js)
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st import rack as R  # noqa: E402
from plc_st.interpreter import VirtualPLC  # noqa: E402
from plc_st.web import State, _meta, handle  # noqa: E402


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def _demo():
    return json.loads(_read("examples", "rack", "s7_1200_demo.json"))


TANK_ST = _read("examples", "rack", "tank_s7_1200.st")
TANK_CSV = _read("examples", "rack", "tank_s7_1200.csv")

ARRAYS_S7 = """VAR_GLOBAL
  g_in AT %I0.5 : BOOL;
END_VAR
PROGRAM P
VAR
  lim AT %I0.0 : ARRAY[0..3] OF BOOL;
  grid AT %I1.0 : ARRAY[1..2, 0..2] OF BOOL;
  w AT %IW8 : WORD;
  ai AT %IW128 : ARRAY[0..1] OF INT;
  q AT %Q12.0 : BOOL;
  qa AT %Q0.0 : ARRAY[1..2] OF BOOL;
  aq AT %QW144 : INT;
END_VAR
q := lim[1] OR g_in OR grid[2,2] OR w <> 0;
qa[2] := q;
aq := ai[1];
END_PROGRAM
"""
# 同樣的通道,IEC word 編號(%IX、%IW4 = 位元組 8–9、%IW64 = 位元組 128–129、%QW72 = 位元組 144–145)
ARRAYS_IEC = (ARRAYS_S7.replace("%I0.5", "%IX0.5").replace("%I0.0", "%IX0.0").replace("%I1.0", "%IX1.0")
              .replace("%IW8", "%IW4").replace("%IW128", "%IW64").replace("%Q12.0", "%QX12.0")
              .replace("%Q0.0", "%QX0.0").replace("%QW144", "%QW72"))


def _led(binds, cols, row):
    """與 UI rkChLive + rkBit 相同的規則:只取程式(code)宣告、在快照裡的綁定;整組讀取取 bit 位元;類比回傳原始值。"""
    idx = {c.lower(): i for i, c in enumerate(cols)}
    for b in binds:
        if b["code"] is None or b["name"].lower() not in idx:
            continue
        v = row[idx[b["name"].lower()]]
        if b["bit"] is not None:
            return int(abs(v) // 2 ** b["bit"]) % 2 == 1
        return v
    return None


class Contract(unittest.TestCase):
    def check_names(self, code, profile):
        rk = R.build(_demo())
        v = R.view(rk, None, code, profile)
        plc = VirtualPLC(code, profile=profile)
        cols = list(plc.snapshot())
        meta = {m["name"].lower(): m for m in _meta(plc, cols)}
        names = {b["name"] for lst in v["bindings"].values() for b in lst if b["code"] is not None}
        self.assertTrue(names, profile)
        for n in names:
            self.assertIn(n.lower(), meta, (profile, n, cols))
        for ch, lst in v["bindings"].items():
            kind = ch.split(":")[1].split(".")[0]
            for b in lst:
                want = "input" if kind in ("DI", "AI") else "output"
                self.assertEqual(meta[b["name"].lower()]["section"], want, (profile, ch, b["name"]))
        return v, cols

    def test_code_binding_names_are_snapshot_columns(self):
        for code, prof in ((TANK_ST, "siemens-s7-1200"), (ARRAYS_S7, "siemens-s7-1200"), (ARRAYS_IEC, "iec")):
            self.check_names(code, prof)

    def test_multidim_array_elements_row_major(self):
        v, cols = self.check_names(ARRAYS_S7, "siemens-s7-1200")
        got = {lst[0]["name"]: ch for ch, lst in v["bindings"].items() if lst[0]["name"].startswith("grid")}
        # 列優先、位址連續:grid[1,0..2] = %I1.0–%I1.2、grid[2,0..2] = %I1.3–%I1.5(CPU DI 8–13)
        self.assertEqual(got, {f"grid[{r},{c}]": f"cpu:DI.{8 + (r - 1) * 3 + c}" for r in (1, 2) for c in range(3)})
        self.assertEqual([c for c in cols if c.startswith("grid")], [f"grid[{r},{c}]" for r in (1, 2) for c in range(3)])
        pts = [p for p in R.program_points(__import__("plc_st.parser", fromlist=["parse"]).parse(ARRAYS_S7)) if p.get("group") == "grid"]
        self.assertEqual([p["address"] for p in pts], [f"%I1.{k}" for k in range(6)])

    def test_tags_only_and_fb_internal(self):
        """只在點位表的點 code = None(UI:沒有模擬值、虛線外框);功能塊內的 AT 變數有綁定但快照沒有(UI 提示放到 PROGRAM 層)。"""
        rk = R.build(_demo())
        csv = TANK_CSV + "I_Spare,BOOL,IN,,只在點位表,%I0.5\n"
        v = R.view(rk, csv, TANK_ST, "siemens-s7-1200")
        self.assertEqual(v["bindings"]["cpu:DI.5"], [{"name": "I_Spare", "type": "BOOL", "address": "%I0.5", "bit": None, "tags": 15, "code": None}])
        self.assertTrue(all(b["code"] is not None for ch, lst in v["bindings"].items() if ch != "cpu:DI.5" for b in lst))
        fb = ("FUNCTION_BLOCK FB_X\nVAR\n  inx AT %I0.3 : BOOL;\nEND_VAR\nEND_FUNCTION_BLOCK\n"
              "PROGRAM P\nVAR\n  f : FB_X;\n  q AT %Q0.0 : BOOL;\nEND_VAR\nf();\nq := TRUE;\nEND_PROGRAM\n")
        v = R.view(rk, None, fb, "siemens-s7-1200")
        self.assertEqual(v["bindings"]["cpu:DI.3"][0]["name"], "inx")
        self.assertNotIn("inx", VirtualPLC(fb, profile="siemens-s7-1200").snapshot())


class WordBitToggle(unittest.TestCase):
    """UI 點整組讀取的輸入燈:w ± 2**bit。寫入 2**bit 後,接在那個通道的 BOOL(共用記憶體)為 TRUE,其他為 FALSE。"""
    SRC = ("PROGRAM P\nVAR\n w AT %IW8 : WORD;\n b0 AT %I8.0 : BOOL;\n b7 AT %I8.7 : BOOL;\n b8 AT %I9.0 : BOOL;\n"
           " b15 AT %I9.7 : BOOL;\nEND_VAR\nEND_PROGRAM\n")

    def test_bit_toggle_hits_exactly_one_channel(self):
        rk = R.build(_demo())
        chans = {"b0": "2:DI.0", "b7": "2:DI.7", "b8": "2:DI.8", "b15": "2:DI.15"}
        for prof, src in (("siemens-s7-1200", self.SRC),
                          ("iec", self.SRC.replace("%IW8", "%IW4").replace("%I8.", "%IX8.").replace("%I9.", "%IX9."))):
            v = R.view(rk, None, src, prof)
            bit = {ch: next(b["bit"] for b in lst if b["name"] == "w") for ch, lst in v["bindings"].items()}
            self.assertEqual(len(bit), 16, prof)
            for name, ch in chans.items():
                plc = VirtualPLC(src, profile=prof)
                plc.set_input("w", 2 ** bit[ch])
                plc.scan()
                snap = plc.snapshot()
                self.assertEqual({n: snap[n] for n in chans}, {n: n == name for n in chans}, (prof, name, bit[ch]))
                cols = list(snap)
                row = [snap[c] for c in cols]
                self.assertTrue(_led(v["bindings"][ch], cols, row), (prof, ch))
                self.assertFalse(any(_led(v["bindings"][c], cols, row) for c in chans.values() if c != ch), (prof, ch))
            # S7 big-endian:%I8.0 = 位元 8、%I9.0 = 位元 0;IEC little-endian:%IX8.0 = 位元 0
            self.assertEqual((bit["2:DI.0"], bit["2:DI.8"]), (8, 0) if prof != "iec" else (0, 8))


class TankRunViaApi(unittest.TestCase):
    """液位槽範例:/api/hw/rack 的綁定 + /api/sim/start・step 的快照列 → 燈號(與 UI 相同的規則)。"""

    def test_start_pump_then_analog(self):
        st = State()
        code, j = handle("POST", "/api/hw/rack", {"rack": _demo(), "csv": TANK_CSV, "code": TANK_ST, "profile": "siemens-s7-1200"}, st)
        self.assertEqual(code, 200)
        binds = j["bindings"]
        code, s = handle("POST", "/api/sim/start", {"code": TANK_ST, "profile": "siemens-s7-1200", "scan_ms": 10}, st)
        self.assertEqual(code, 200)
        cols, row = s["columns"], s["row"]
        leds = lambda r: {ch: _led(lst, cols, r) for ch, lst in binds.items()}  # noqa: E731
        first = leds(row)
        self.assertEqual({ch for ch, v in first.items() if v is True}, set(), first)
        self.assertEqual((first["4:AI.0"], first["5:AQ.0"], first["cpu:AI.0"]), (0, 0, 0))
        code, r = handle("POST", "/api/sim/step", {"id": s["id"], "cycles": 1,
                                                    "set": {"I_StopOk": True, "I_EStopOk": True, "I_LevelLow": True, "I_StartPB": True}}, st)
        on = {ch for ch, v in leds(r["rows"][-1]).items() if v is True}
        self.assertEqual(on, {"cpu:DI.0", "cpu:DI.1", "cpu:DI.2", "2:DI.1", "cpu:DQ.0"})  # 泵浦 Q_Pump(%Q0.0)亮
        code, r = handle("POST", "/api/sim/step", {"id": s["id"], "cycles": 1, "set": {"I_StartPB": False, "AI_Level": 13824}}, st)
        last = leds(r["rows"][-1])
        self.assertTrue(last["cpu:DQ.0"] and last["cpu:DQ.1"] and not last["cpu:DI.0"])  # 自保持;液位 50 % > 20 % → 出料閥
        self.assertEqual((last["4:AI.0"], last["5:AQ.0"]), (13824, 13824))
        # 回授驅動的輸入不可強制(UI 不讓點):API 也拒絕
        code, s2 = handle("POST", "/api/sim/start", {"code": TANK_ST, "profile": "siemens-s7-1200", "scan_ms": 10,
                                                     "feedback": [{"name": "fb", "when": "Q_Pump", "target": "I_PumpFb", "delay": "200ms"}]}, st)
        self.assertIn("I_PumpFb", s2["feedback"]["driven"])
        code, e = handle("POST", "/api/sim/step", {"id": s2["id"], "cycles": 1, "set": {"I_PumpFb": True}}, st)
        self.assertEqual(code, 400)


class Ui(unittest.TestCase):
    def test_static(self):
        html = _read("plc_st", "web", "index.html")
        for s in ("rkLive(r)}", "rkMode(m)}", "rk.simErr={msg:e.message,key:simKey()};simMode('err')", "j.key=key;simMode('replay')",
                  "if(sent){rk.simErr={msg:e.message,key};rkApply()}", "function simSet(name,v)", "simSet(meta[k].name,", 'id="rklive"',
                  "function rkApply()", "function rkToggle(t)", "function rkFocusIo(t)", "tg('rksw',i&&i.sw)", 'class="rkav"',
                  '<td class="lv">', "rkTableVals(L)", "const RK_LEG0=$('rklegend').innerHTML", "rkDraw();rkSum();rkIss();rkTable();rkRgTable();rkFit();rkApply()"):
            self.assertIn(s, html, s)
        # 機架燈號的切換 class 不可用 .sw(I/O 面板開關的全域樣式會蓋掉燈號外觀)
        self.assertNotIn(".rkled.sw", html)

    def test_ci_runs_ui_test(self):
        self.assertIn("node tests/ui_e11_h3b.js", _read(".github", "workflows", "ci.yml"))


if __name__ == "__main__":
    unittest.main()
