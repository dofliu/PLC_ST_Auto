"""E12 大型多軸綜合驗收(第 1 次,E12a):自行撰寫的匿名多軸範例 `examples/multiaxis/`(四柱同步升降平台)串起階段 E 新功能。

範例(不使用使用者的原始文件):`types.st` 兩個列舉(E2)、`fb_axis.st` FUNCTION_BLOCK FB_Axis(鎖銷 + 伺服 + 煞車 + 上下極限,
9 個狀態)、`main.st` PROGRAM Lift4(`ax : ARRAY[1..4] OF FB_Axis`(E3),52 個 I/O 依 S7-1200 原型機架配置(E11)),
多 POU 工作區 `lift4_ws.json`(E8)合併為 `lift4.st`。
1. 工作區(E8):三個 POU 逐一驗證(FB 單元情境 14 步、CASE 9/9;整合情境 38 步、CASE 14/14),合併結果與 lift4.st 逐字相同
2. 檢查(E1 / E2 / E3):IEC 0 個問題;S7-1200 只有 4 個方言提示(列舉 ×2、實例陣列、AT 位址),0 個 safety: / hw:;
   三條安全 lint(U11 / U12 / U13)在範例上的變異都會被抓到
3. 情境(E4 / E6 / E7 / H4):21 條設備回授、8 條逐週期不變式、荷重工程值 / 斷線、warm 重啟、兩段 2.5 h 長時程;
   快轉跳過 99% 以上的掃描週期,與逐週期執行的結果完全相同(前段逐週期比對 + 給油間隔縮短版逐週期比對)
4. 變異:11 種故意寫錯的程式(互鎖、傾斜、超載、急停、光柵、看門狗、斷線、RETAIN、給油壓力、停止鈕、超行程)全部被情境抓到;
   拿掉故障步驟 → 覆蓋率 < 100%(`--require-coverage` exit 1)
5. 機架(E11):組態 0 問題、點位表 52 點交叉檢查 0 問題、程式 AT 綁定 52 個通道、類比量程可由機架取得、
   TIA 標籤表依機架(類比註解、沒有位址的 BOOL 依序配置到機架通道)
6. 現場假設(E10)6 項;匯出 PLCopen(TC6 XSD)/ SCL(FB + DB + OB、多重背景陣列)/ ST,L5X / GX Works3 / Sysmac 明確拒絕並說明原因
7. Web API 與 CLI 一致;tools/ci_examples.py 涵蓋範例子資料夾(工作區 POU 片段檔不單獨檢查)
"""
import contextlib
import copy
import io
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from plc_st import rack as R  # noqa: E402
from plc_st.assumptions import extract  # noqa: E402
from plc_st.checker import check  # noqa: E402
from plc_st.cli import main as cli_main  # noqa: E402
from plc_st.export import export, to_plcopen, to_scl  # noqa: E402
from plc_st.interpreter import STError  # noqa: E402
from plc_st.parser import parse  # noqa: E402
from plc_st.scenario import failures, run_scenario_full  # noqa: E402
from plc_st.tagexport import export_tags  # noqa: E402
from plc_st.web import handle  # noqa: E402
from plc_st.workspace import generate_workspace, interface, load_workspace, merge, unit_test  # noqa: E402
from test_e11_h5 import tags_sheet  # noqa: E402

try:
    import lxml  # noqa: F401
    HAVE_LXML = True
except ImportError:
    HAVE_LXML = False

EX = os.path.join(ROOT, "examples", "multiaxis")
RACK = os.path.join(EX, "rack.json")


def _ex(name):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return f.read()


def _cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_main(list(args))
    return code, out.getvalue(), err.getvalue()


SRC = _ex("lift4.st")
SCN = json.loads(_ex("lift4.scenario.json"))
UNIT = json.loads(_ex("fb_axis.unit.json"))
LONG = [i for i, s in enumerate(SCN["steps"]) if s["ms"] >= 3600000]  # 兩段 2.5 h 長時程待機


def _run(src=SRC, scn=None, **kw):
    return run_scenario_full(src, json.dumps(scn if scn is not None else SCN, ensure_ascii=False), **kw)


def _without_long(scn):
    """長時程步驟之前的部分(逐週期執行也只要約 1 秒)。"""
    s = copy.deepcopy(scn)
    s["steps"] = s["steps"][:LONG[0]]
    return s


class Files(unittest.TestCase):
    def test_example_files(self):
        for f in ("types.st", "fb_axis.st", "main.st", "lift4.st", "lift4_ws.json", "fb_axis.unit.json",
                  "lift4.scenario.json", "rack.json", "lift4.csv"):
            self.assertTrue(os.path.exists(os.path.join(EX, f)), f)
        self.assertIn("自行撰寫的匿名設備", _ex("main.st"))
        self.assertIn("自行撰寫的匿名設備", _ex("fb_axis.st"))

    def test_program_scale(self):
        """大型多軸程式的規模:52 個 I/O(27 DI / 24 DQ / 1 AI)、四軸 FB 實例陣列、兩個列舉、14 個 CASE 標籤。"""
        prog = parse(SRC)
        pts = R.points_from_tags(_ex("lift4.csv"))
        self.assertEqual(len(pts), 52)
        dirs = [l.split(",")[2] for l in _ex("lift4.csv").splitlines()[1:]]
        self.assertEqual((dirs.count("IN"), dirs.count("OUT")), (28, 24))
        self.assertEqual(len(re.findall(r"\bAT %[IQ]", SRC)), 52)
        self.assertIn("ax : ARRAY[1..4] OF FB_Axis;", SRC)
        self.assertEqual(sorted(prog["enums"]), ["e_axisstate", "e_seq"])
        self.assertEqual(len(prog["enums"]["e_axisstate"]["values"]), 9)
        self.assertGreater(SRC.count("\n"), 350)


class Workspace(unittest.TestCase):
    """E8 多 POU 工作區:TYPE → FB_Axis(單元情境)→ PROGRAM Lift4(整合情境),合併結果 = lift4.st。"""

    @classmethod
    def setUpClass(cls):
        cls.spec, cls.pous = load_workspace(os.path.join(EX, "lift4_ws.json"))
        cls.res = generate_workspace(None, cls.pous, vendor=cls.spec["profile"])

    def test_plan(self):
        self.assertEqual([(p["kind"], p["name"]) for p in self.pous], [("type", "E_AxisState"), ("fb", "FB_Axis"), ("program", "Lift4")])
        self.assertEqual(self.spec["profile"], "siemens-s7-1200")

    def test_all_pous_verified(self):
        r = self.res
        self.assertTrue(r["ok"], r["failed"])
        fb, prog = r["pous"][1], r["pous"][2]
        self.assertEqual((fb["scenario"]["coverage"]["covered"], fb["scenario"]["coverage"]["total"]), (9, 9))
        self.assertEqual(len(fb["scenario"]["steps"]), 14)
        self.assertEqual(failures(fb["scenario"]["steps"]), [])
        self.assertEqual((prog["scenario"]["coverage"]["covered"], prog["scenario"]["coverage"]["total"]), (14, 14))
        self.assertEqual(len(prog["scenario"]["steps"]), 38)
        self.assertEqual(failures(prog["scenario"]["steps"]), [])
        for p in r["pous"]:
            self.assertEqual([i for i in p["issues"] if i.severity == "error"], [], p["name"])

    def test_merged_equals_lift4(self):
        self.assertEqual(self.res["code"], SRC, "lift4.st 必須是工作區合併結果(plc-st workspace examples/multiaxis/lift4_ws.json -o lift4.st)")
        self.assertEqual(merge([("t", _ex("types.st")), ("f", _ex("fb_axis.st")), ("m", _ex("main.st"))]), SRC)

    def test_fb_interface_and_no_direct_address(self):
        itf = interface(SRC, "FB_Axis")
        for name in ("Enable : BOOL", "DriveReady : BOOL", "StepTimeout : TIME := T#2s", "Faulted : BOOL", "State : E_AxisState"):
            self.assertIn(name, itf)
        self.assertNotIn("tWd", itf, "介面不含內部變數")
        self.assertNotRegex(_ex("fb_axis.st"), r"\bAT\s+%", "工作區 FB 不使用 AT 直接位址")

    def test_unit_scenario_directly(self):
        res = unit_test(SRC, "FB_Axis", json.dumps(UNIT, ensure_ascii=False))
        self.assertEqual(failures(res["steps"]), [])
        self.assertEqual(res["coverage"]["cases"][0]["uncovered"], [])
        self.assertEqual(len(res["feedback"]), 5)

    def test_cli_workspace(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "lift4.st")
            code, so, se = _cli("workspace", os.path.join(EX, "lift4_ws.json"), "-o", out)
            self.assertEqual(code, 0, so + se)
            self.assertIn("單元情境 PASS 14/14 · CASE 9/9(100%)", so + se)
            self.assertIn("整合情境 PASS 38/38 · CASE 14/14(100%)", so + se)
            with open(out, encoding="utf-8") as f:
                self.assertEqual(f.read(), SRC)


class Check(unittest.TestCase):
    """E1 安全 lint、E2 列舉、E3 實例陣列:範例乾淨;範例上的三種典型錯誤寫法會被抓到。"""

    def test_iec_clean(self):
        self.assertEqual(check(SRC, "iec"), [])

    def test_s7_only_dialect_notes(self):
        iss = check(SRC, "siemens-s7-1200", rack=R.build(_ex("rack.json")))
        self.assertEqual([i for i in iss if i.severity == "error"], [])
        self.assertEqual([i.msg for i in iss if i.msg.startswith(("safety:", "hw:"))], [])
        msgs = [i.msg for i in iss]
        self.assertEqual(len(msgs), 4, msgs)
        self.assertTrue(all(m.startswith("dialect:") for m in msgs), msgs)
        self.assertEqual(sum("enumeration" in m for m in msgs), 2)
        self.assertTrue(any("function block instance array ax" in m for m in msgs))
        self.assertTrue(any("PLC tag table" in m for m in msgs))

    def test_safety_lint_mutations(self):
        # U12:看門狗改成只在 CASE 分支內呼叫
        bad = SRC.replace("tWd(IN := State = stLast AND tmo > T#0s, PT := tmo);\n", "", 1).replace(
            "  E_AxisState#MOVING:\n    IF NOT Enable THEN",
            "  E_AxisState#MOVING:\n    tWd(IN := State = stLast, PT := tmo);\n    IF NOT Enable THEN", 1)
        self.assertNotEqual(bad, SRC)
        w = [i.msg for i in check(bad, "iec") if i.msg.startswith("safety:")]
        self.assertTrue(any("tWd" in m for m in w), w)
        # U13:急停迴路輸入預設 TRUE(斷線會被當成正常)
        bad = SRC.replace("I_EStopOk AT %I0.4 : BOOL;", "I_EStopOk AT %I0.4 : BOOL := TRUE;", 1)
        w = [i.msg for i in check(bad, "iec") if i.msg.startswith("safety:")]
        self.assertTrue(any("I_EStopOk" in m for m in w), w)
        # U11:TRAVEL 分支內比對 seq 的其他狀態(永假)→ error
        bad = SRC.replace("  E_Seq#TRAVEL:\n    IF nAtTarget = 4 THEN", "  E_Seq#TRAVEL:\n    IF nAtTarget = 4 OR seq = E_Seq#POWER_UP THEN", 1)
        e = [i for i in check(bad, "iec") if i.severity == "error" and i.msg.startswith("safety:")]
        self.assertTrue(e, "CASE 永假分支應為 error")

    def test_enum_member_hidden_by_variable_is_reported(self):
        """撰寫範例時抓到的問題:FB 輸出原名 Fault 與列舉成員 FAULT 同名(不分大小寫)→ 檢查器警告;改名 Faulted 後乾淨。"""
        bad = SRC.replace("Faulted", "Fault")
        self.assertTrue(any("hides enumeration value E_AxisState#FAULT" in i.msg for i in check(bad, "iec")))


class Scenario(unittest.TestCase):
    """E4 覆蓋率、E6 長時程快轉、E7 設備回授、H4 類比工程值 / 斷線、warm 重啟。"""

    @classmethod
    def setUpClass(cls):
        cls.res = _run()

    def test_passes_with_full_coverage(self):
        r = self.res
        self.assertEqual(failures(r["steps"]), [])
        self.assertEqual(len(r["steps"]), 38)
        cov = r["coverage"]
        self.assertEqual((cov["covered"], cov["total"], cov["percent"]), (14, 14, 100.0))
        by = {c["pou"].lower(): [it["label"] for it in c["items"]] for c in cov["cases"]}
        self.assertEqual(by["fb_axis"], [f"E_AxisState#{x}" for x in
                                         ("LOCKED", "UNLOCKING", "SERVO_ON", "BRAKE_OPEN", "READY", "MOVING", "BRAKE_CLOSE", "LOCKING", "FAULT")])
        self.assertEqual(by["lift4"], [f"E_Seq#{x}" for x in ("IDLE", "POWER_UP", "TRAVEL", "POWER_DOWN", "ALARM")])

    def test_feedback_rules(self):
        fb = self.res["feedback"]
        self.assertEqual(len(SCN["feedback"]), 21)
        self.assertEqual(len(fb), 21)
        fires = {x["name"]: x["fires"] for x in fb}
        self.assertTrue(all(n > 0 for n in fires.values()), fires)
        self.assertEqual(fires["給油壓力"], 2, "給油壓力規則在第二次給油前停用:只觸發一次 ON / OFF")
        self.assertIn("I_EStopOk", SCN["feedback"][1]["when"], "急停以 STO 切斷伺服:伺服就緒規則讀取急停輸入")

    def test_invariants_every_scan(self):
        self.assertEqual(len(SCN["invariants"]), 8)
        for inv in SCN["invariants"]:
            if "Q_Ax1" in inv["expr"]:  # 每軸的不變式四軸都要寫到
                self.assertTrue(all(f"Q_Ax{n}_" in inv["expr"] for n in range(1, 5)), inv["name"])
        self.assertTrue(all(c["pass"] for s in self.res["steps"] for c in s["checks"]))
        self.assertFalse([c for s in self.res["steps"] for c in s["checks"] if c["var"].startswith("⚠")])

    def test_long_run_fast_forward(self):
        ff = self.res["fast_forward"]
        self.assertTrue(ff["enabled"])
        self.assertGreaterEqual(ff["cycles"] * 100, 5 * 3600 * 1000, "整個情境模擬超過 5 h")
        self.assertGreater(ff["skipped"] / ff["cycles"], 0.99)
        self.assertEqual(len(LONG), 2)
        a, b = (self.res["steps"][i] for i in LONG)
        self.assertEqual(a["cycles"], 90000)
        self.assertTrue(a["passed"] and b["passed"])

    def test_fast_equals_per_cycle_before_long_steps(self):
        s = _without_long(SCN)
        f, c = _run(scn=s), _run(scn=s, fast=False)
        self.assertEqual(f["steps"], c["steps"])
        self.assertEqual(f["coverage"], c["coverage"])
        self.assertEqual(f["feedback"], c["feedback"])
        self.assertEqual(c["fast_forward"]["skipped"], 0)

    def test_fast_equals_per_cycle_scaled_lube(self):
        """給油間隔 2 h → 2 min、長時程步驟 2.5 h → 2.5 min 的縮短版:逐週期執行與快轉完全相同(含給油脈波與保養燈)。"""
        src = SRC.replace("LUBE_INTERVAL : TIME := T#2h;", "LUBE_INTERVAL : TIME := T#2m;")
        self.assertNotEqual(src, SRC)
        s = copy.deepcopy(SCN)
        for i in LONG:
            s["steps"][i]["ms"] = 150000
        f, c = _run(src, s), _run(src, s, fast=False)
        self.assertEqual(failures(f["steps"]), [])
        self.assertEqual(f["steps"], c["steps"])
        self.assertEqual(f["coverage"], c["coverage"])
        self.assertGreater(f["fast_forward"]["skipped"], 0)

    def test_analog_engineering_values(self):
        self.assertIn("AI_Load", self.res["analog"])
        steps = json.dumps(SCN["steps"], ensure_ascii=False)
        for w in ('{"eng": 5}', '{"eng": 17}', '{"eng": 18}', '"wire_break"'):
            self.assertIn(w, steps)

    def test_warm_restart_keeps_retain(self):
        i = next(k for k, s in enumerate(SCN["steps"]) if s.get("restart"))
        self.assertEqual(SCN["steps"][i]["restart"], "warm")
        chk = {c["var"]: c["actual"] for c in self.res["steps"][i]["checks"]}
        self.assertEqual(chk["nLifts"], 3)


def _mut(old, new, src=SRC):
    assert src.count(old) == 1, old
    return src.replace(old, new)


# (說明, 原文, 改成, 應失敗的步驟名稱片段或不變式名稱)
MUTATIONS = [
    ("放煞車不等鎖銷解除", "BrakeRelease := State = E_AxisState#BRAKE_OPEN OR",
     "BrakeRelease := State = E_AxisState#UNLOCKING OR State = E_AxisState#BRAKE_OPEN OR", "放開煞車前鎖銷已解除"),
    ("沒有傾斜保護", "OR tSkew.Q ", "", "傾斜保護"),
    ("超載仍可上升", "AND NOT allTop AND NOT overload THEN", "AND NOT allTop THEN", "超載(17 t)時按上升"),
    ("急停不觸發警報", "alarmReq := NOT I_EStopOk OR anyFault", "alarmReq := anyFault", "急停"),
    ("光柵遮斷不停機", "(NOT I_GuardOk OR tSkew.Q", "(tSkew.Q", "光柵遮斷"),
    ("FB 沒有回授看門狗", "IF tWd.Q OR swFault", "IF swFault", "煞車放不開"),
    ("荷重斷線沒偵測", "loadFault := AI_Load < -4864 OR AI_Load > 32511;", "loadFault := AI_Load > 32511;", "荷重訊號斷線"),
    ("上升次數沒有斷電保持", "VAR RETAIN\n  nLifts", "VAR\n  nLifts", "停電再復電"),
    ("給油壓力沒有檢查", "tLubeChk(IN := lubeReq AND NOT I_LubePress, PT := LUBE_CHECK);",
     "tLubeChk(IN := FALSE, PT := LUBE_CHECK);", "給油管路堵塞"),
    ("行程中停止鈕無效", "    ELSIF NOT I_StopOk THEN\n      seq := E_Seq#POWER_DOWN;\n    END_IF;\n  E_Seq#POWER_DOWN:",
     "    END_IF;\n  E_Seq#POWER_DOWN:", "上升途中按停止"),
    ("到極限不停(超行程)", "ELSIF MoveUp = MoveDown OR (MoveUp AND AtTop) OR (MoveDown AND AtBottom) THEN",
     "ELSIF MoveUp = MoveDown THEN", "防超行程"),
]


class Mutations(unittest.TestCase):
    """C2 / C3 同樣做法:每個故意寫錯的版本都要被情境(逐步 expect 或逐週期不變式)抓到。"""

    def test_each_mutation_is_caught(self):
        for desc, old, new, where in MUTATIONS:
            with self.subTest(desc):
                bad = _mut(old, new)
                self.assertEqual([i for i in check(bad, "iec") if i.severity == "error"], [], desc)
                fails = failures(_run(bad)["steps"])
                self.assertTrue(fails, f"{desc}:情境沒有抓到")
                self.assertTrue(any(where in str(x) for x in fails), f"{desc}:{fails[:3]}")

    def test_coverage_drops_without_fault_steps(self):
        s = copy.deepcopy(SCN)
        s["steps"] = [x for x in s["steps"] if "煞車2" not in json.dumps(x.get("feedback", {}), ensure_ascii=False)]
        self.assertEqual(len(s["steps"]), 36)
        tilt = next(x for x in s["steps"] if x["name"].startswith("傾斜保護"))
        tilt["set"]["I_LowerPB"] = False  # 原本由被拿掉的「煞車放不開」步驟放開下降鈕
        r = _run(scn=s)
        self.assertEqual(failures(r["steps"]), [])
        cov = r["coverage"]
        self.assertEqual((cov["covered"], cov["total"]), (13, 14))
        fb = next(c for c in cov["cases"] if c["pou"].lower() == "fb_axis")
        self.assertEqual(fb["uncovered"], ["E_AxisState#FAULT"])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(s, f, ensure_ascii=False)
            code, out, err = _cli("test", os.path.join(EX, "lift4.st"), p, "--require-coverage")
            self.assertEqual(code, 1, out + err)
            self.assertIn("FAULT", out + err)


class Rack(unittest.TestCase):
    """E11:S7-1200 原型組合 CPU 1214C + SM 1221 DI16 + SM 1222 DQ16 + SM 1231 AI4。"""

    @classmethod
    def setUpClass(cls):
        cls.rack = R.build(_ex("rack.json"))

    def test_config(self):
        s = self.rack.summary()
        self.assertEqual(s["issues"], [])
        self.assertEqual(s["totals"], {"DI": 30, "DQ": 26, "AI": 6, "AQ": 0})
        self.assertEqual(s["bus"], {"used_ma": 350, "available_ma": 1600})
        rows = {(r["place"], r["kind"]): (r["first"], r["last"]) for p in s["places"] for r in p["rows"]}
        self.assertEqual(rows[(2, "DI")], ("%I8.0", "%I9.7"))
        self.assertEqual(rows[(3, "DQ")], ("%Q12.0", "%Q13.7"))
        self.assertEqual(rows[(4, "AI")], ("%IW128", "%IW134"))

    def test_point_table_and_bindings(self):
        self.assertEqual(R.check_points(self.rack, R.points_from_tags(_ex("lift4.csv"))), [])
        v = R.view(self.rack, _ex("lift4.csv"), SRC, "siemens-s7-1200")
        self.assertEqual(v["bound"], 52)
        self.assertEqual((v["mismatch"], v["tags"]["issues"], v["code"]["issues"], v["profile_note"]), ([], [], [], None))
        names = {k: [x["name"] for x in b] for k, b in v["bindings"].items()}
        self.assertEqual(names["cpu:DI.4"], ["I_EStopOk"])
        self.assertEqual(names["2:DI.15"], ["I_Ax4_TopSw"])
        self.assertEqual(names["3:DQ.15"], ["Q_Ax4_Up"])
        self.assertEqual(names["4:AI.0"], ["AI_Load"])

    def test_analog_range_from_rack(self):
        am = R.analog_map(self.rack, parse(SRC), "s7")
        self.assertEqual(sorted(am), ["ai_load"])
        self.assertEqual((am["ai_load"].range, am["ai_load"].scale, am["ai_load"].unit), ("4-20mA", [0, 20], "t"))
        s = copy.deepcopy(SCN)
        del s["analog"]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(s, f, ensure_ascii=False)
            code, out, err = _cli("test", os.path.join(EX, "lift4.st"), p, "--rack", RACK)
            self.assertEqual(code, 0, out + err)
            self.assertIn("AI_Load 4-20mA(0…27648 = 4…20 mA) → 0…20 t", out)
            code, out, err = _cli("test", os.path.join(EX, "lift4.st"), p)
            self.assertNotEqual(code, 0)
            self.assertIn("has no analog range", out + err)

    def test_tia_tags_follow_rack(self):
        data, ext, warn = export_tags(_ex("lift4.csv"), "tia", "s7", rack=self.rack)
        rows = tags_sheet(data)
        self.assertEqual((ext, warn), ("xlsx", []))
        self.assertEqual(len(rows), 52)
        self.assertEqual(rows["AI_Load"][:2], ("Int", "%IW128"))
        self.assertIn("[插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…20 t]", rows["AI_Load"][2])

    def test_unassigned_bools_assigned_by_rack(self):
        """先列點位、位址交給機架:51 個 BOOL 依序配置到機架空的 DI / DQ 通道(不落到 %M),類比點保留 %IW128。"""
        lines = _ex("lift4.csv").splitlines()
        out = [lines[0]]
        for ln in lines[1:]:
            c = ln.split(",")
            if c[1] == "BOOL":
                c[-1] = ""
            out.append(",".join(c))
        data, _, warn = export_tags("\n".join(out) + "\n", "tia", "s7", rack=self.rack)
        rows = tags_sheet(data)
        addrs = [v[1] for v in rows.values()]
        self.assertEqual(len(set(addrs)), 52)
        self.assertFalse([a for a in addrs if a.startswith("%M")])
        self.assertEqual(sum("依機架配置" in w for w in warn), 51)
        self.assertEqual(rows["I_RaisePB"][1], "%I0.0")
        self.assertEqual(rows["I_Ax1_BottomSw"][1], "%I0.7", "依點位表順序填滿 CPU 內建 DI")
        self.assertEqual(rows["AI_Load"][1], "%IW128")
        pts = R.points_from_tags("name,type,direction,init,comment,address\n" + "\n".join(
            f"{k},{v[0].upper()},{'IN' if k.startswith(('I_', 'AI_')) else 'OUT'},,,{v[1]}" for k, v in rows.items()) + "\n")
        self.assertEqual(R.check_points(self.rack, pts), [])

    def test_hw_sheet(self):
        sh = R.sheet(self.rack, "lift4")
        self.assertIn("| 插槽 4 | SM 1231 AI4 | 6ES7 231-4HD32-0XB0 | AI 4 | %IW128–%IW134 | 推定 |", sh)
        self.assertIn("→ 0…20 t", sh)


class AssumptionsAndExport(unittest.TestCase):
    def test_assumptions(self):
        items = extract(SRC)
        self.assertEqual(len(items), 6)
        self.assertTrue(items[0]["text"].startswith("I_StopOk 為常閉停止按鈕"))
        self.assertTrue(any("不是安全等級控制邏輯" in x["text"] for x in items))

    @unittest.skipUnless(HAVE_LXML, "lxml not installed")
    def test_plcopen_xsd(self):
        from plc_st.export import validate_plcopen
        self.assertEqual(validate_plcopen(to_plcopen(SRC)), [])

    def test_scl_for_s7_1200(self):
        scl = to_scl(SRC)
        for w in ('FUNCTION_BLOCK "FB_Axis"', 'FUNCTION_BLOCK "Lift4_FB"', 'ax : ARRAY[1..4] OF "FB_Axis";', 'DATA_BLOCK "Lift4_DB"',
                  'ORGANIZATION_BLOCK "Lift4"', "tWd : TON_TIME;", "State := 90 (*E_AxisState#FAULT*);",
                  "//   E_Seq (INT): IDLE=0, POWER_UP=10, TRAVEL=20, POWER_DOWN=30, ALARM=90", "// Q_Ax4_Up\tBool\t%Q13.7"):
            self.assertIn(w, scl)
        self.assertEqual(scl.count("\tBool\t%"), 51)

    def test_other_formats(self):
        self.assertIn("PROGRAM Lift4", export(SRC, "st"))
        for fmt, why in (("l5x", "下界為 0"), ("gxworks", "自訂 FUNCTION/FUNCTION_BLOCK"), ("sysmac", "自訂 FUNCTION/FUNCTION_BLOCK")):
            with self.assertRaises(STError) as cm:
                export(SRC, fmt)
            self.assertIn(why, str(cm.exception), fmt)


class WebApi(unittest.TestCase):
    def test_workspace_verify_fb(self):
        code, j = handle("POST", "/api/workspace/verify", {"kind": "fb", "name": "FB_Axis", "code": _ex("fb_axis.st"),
                                                            "verified": _ex("types.st"), "profile": "siemens-s7-1200",
                                                            "scenario": _ex("fb_axis.unit.json")}, None)
        self.assertEqual(code, 200)
        self.assertTrue(j["scenario"]["passed"], j["scenario"]["failures"])
        self.assertEqual((j["scenario"]["steps"], j["scenario"]["coverage"]["covered"]), (14, 9))
        self.assertIn("MoveTimeout : TIME := T#10s", j["interface"])

    def test_test_with_rack(self):
        s = copy.deepcopy(_without_long(SCN))
        del s["analog"]
        code, j = handle("POST", "/api/test", {"code": SRC, "scenario": json.dumps(s, ensure_ascii=False),
                                               "profile": "siemens-s7-1200", "rack": json.loads(_ex("rack.json"))}, None)
        self.assertEqual(code, 200)
        self.assertTrue(j["passed"], j["failures"])
        self.assertEqual(j["coverage"]["covered"], 14)
        self.assertEqual(len(j["feedback"]), 21)

    def test_check_and_rack_api(self):
        code, j = handle("POST", "/api/check", {"code": SRC, "profile": "siemens-s7-1200", "rack": json.loads(_ex("rack.json"))}, None)
        self.assertEqual(code, 200)
        msgs = [i["msg"] for i in j["issues"]]
        self.assertFalse([m for m in msgs if m.startswith(("hw:", "safety:"))], msgs)
        code, j = handle("POST", "/api/hw/rack", {"rack": json.loads(_ex("rack.json")), "csv": _ex("lift4.csv"), "code": SRC,
                                                  "profile": "siemens-s7-1200"}, None)
        self.assertEqual(code, 200)
        self.assertEqual(j["bound"], 52)


class CiExamples(unittest.TestCase):
    def test_ci_examples_covers_multiaxis(self):
        import ci_examples
        rel = [os.path.relpath(sc, ROOT).replace(os.sep, "/") for _, sc in ci_examples.scenario_pairs()]
        self.assertIn("examples/multiaxis/lift4.scenario.json", rel)
        parts = {os.path.basename(p) for p in ci_examples.ws_parts(EX)}
        self.assertEqual(parts, {"types.st", "fb_axis.st", "main.st"})


if __name__ == "__main__":
    unittest.main()
