"""F1a:實機驗證清單補齊階段 E 新功能、驗證包加入多軸範例。

1. 清單新增 HV-S13(E12 多軸綜合範例 SCL + 位址依機架的變數表 + PLCSIM 冒煙測試)、HV-S14 / HV-R12(E10 現場假設註解)、
   HV-S15(E11 H3 機架視圖燈號與實機);1.1 節「不需要實機驗證的功能」(覆蓋率、回授、快轉…)。
2. 清單上寫的預期值 = 匯出器 / 虛擬 PLC 的實際結果(SCL 區塊名稱與宣告、變數表註解、假設區塊的位置與內容、冒煙測試每一步、
   液位槽燈號對應的通道),讓清單不會和程式脫節。
3. todo.md 中階段 E / H 系列的「待實機」都有對應項目;清單內的錨點連結都對得到標題。
4. tools/hw_pack.py:執行清單中的 `plc-st test`(虛擬 PLC 參考結果)、複製 examples/multiaxis/、index.md 多軸範例段落;
   情境不通過時 exit 1、同一項目兩個 test 指令不互相覆蓋。
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from plc_st import assumptions as A  # noqa: E402
from plc_st import rack as R  # noqa: E402
from plc_st.export import export  # noqa: E402
from plc_st.interpreter import VirtualPLC  # noqa: E402
from plc_st.tagexport import export_tags  # noqa: E402

CHECKLIST = os.path.join(ROOT, "docs", "hardware_validation_checklist.md")
MULTI = os.path.join(ROOT, "examples", "multiaxis")
NEW = ("HV-S13", "HV-S14", "HV-S15", "HV-R12")


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def item(md, hv):
    """清單中某一項的全文(到下一項或下一節為止)。"""
    body = md.split(f"- [ ] **{hv} ", 1)[1]
    return re.split(r"\n- \[[ x]\] \*\*HV-|\n## ", body, 1)[0]


def overview(md):
    """總覽表 → {編號: (平台, 項目, 來源, 檔案, 優先)}。"""
    sec = md.split("## 1. 總覽", 1)[1].split("\n## 2.", 1)[0]
    rows = re.findall(r"^\| (HV-[A-Z]+\d+) \|([^\n]+)\|$", sec, re.M)
    return {hv: tuple(c.strip() for c in rest.split("|")) for hv, rest in rows}


def sources(cell):
    """來源欄「E11 H1 / H2 / H5」「E12 / E8」→ {"E11 H1", "E11 H2", "E11 H5"}、{"E12", "E8"}。"""
    out, major = set(), None
    for tok in (t.strip() for t in cell.split("/")):
        m = re.match(r"(E\d+)(?: (H\d+))?$", tok)
        if m:
            major = m.group(1)
            out.add(tok)
        elif re.match(r"H\d+$", tok) and major:
            out.add(f"{major} {tok}")
        else:
            out.add(tok)
    return out


def slug(heading):
    """GitHub 標題錨點:小寫、去掉標點(含全形括號、句點、斜線)、空白 → '-'。"""
    s = heading.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def xlsx_rows(path):
    x = zipfile.ZipFile(path).read("xl/worksheets/sheet1.xml").decode("utf-8")
    return [re.findall(r"<t[^>]*>(.*?)</t>", r, re.S) for r in re.findall(r"<row[^>]*>(.*?)</row>", x, re.S)]


class ChecklistItems(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.md = read("docs", "hardware_validation_checklist.md")
        cls.ov = overview(cls.md)

    def test_new_items_and_priorities(self):
        want = {"HV-S13": ("P1", {"E12", "E8"}), "HV-S14": ("P2", {"E10"}),
                "HV-S15": ("P3", {"E11 H3"}), "HV-R12": ("P3", {"E10"}), "HV-R13": ("P1", {"F2"})}
        for hv, (prio, src) in want.items():
            with self.subTest(hv):
                self.assertIn(hv, self.ov)
                self.assertEqual(self.ov[hv][-1], prio)
                self.assertEqual(sources(self.ov[hv][2]), src)
                self.assertIn(f"({prio};來源 {self.ov[hv][2]}", item(self.md, hv))
        self.assertEqual(len(self.ov), 59)
        # S7-1200 建議順序表列出三個新的 TIA 項目
        order = self.md.split("### 本專案的實際機型", 1)[1].split("\n## 1.", 1)[0]
        for hv in ("HV-S13", "HV-S14", "HV-S15"):
            self.assertRegex(order, rf"(?m)^\| \w+ \| {hv} \|", hv)

    def test_counts_in_manual_and_readme(self):
        n = len(re.findall(r"^- \[[ x]\] \*\*HV-", self.md, re.M))
        self.assertEqual(n, 59)
        self.assertIn(f"{n} 項", read("docs", "user_manual.md"))
        self.assertIn(f"{n} 項待驗證項目", read("README.md"))
        self.assertNotIn("54 項", read("README.md"))

    def test_todo_pending_stage_e_items_covered(self):
        """todo.md「下一步」裡每個階段 E / H 系列的「待實機」,總覽表的來源欄都有對應(H3b 屬 H3);
        F1 指定的 E10(現場假設註解)、E12(多軸範例)也要有。"""
        todo = read("todo.md")
        labels = set(re.findall(r"\*\*(E\d+[a-z]?(?: H\d+[a-z]?)?) (?:後續 / )?待實機\*\*", todo))
        self.assertGreaterEqual(labels, {"E3b", "E11 H1", "E11 H2", "E11 H3b", "E11 H4", "E11 H5"})
        covered = set()
        for row in self.ov.values():
            covered |= sources(row[2])
        for lab in sorted(labels | {"E10", "E12"}):
            with self.subTest(lab):
                base = re.sub(r"(\d)[a-z]$", r"\1", lab) if " H" in lab else lab
                self.assertTrue(lab in covered or base in covered, f"{lab} 沒有對應的實機驗證項目")

    def test_virtual_only_section(self):
        sec = self.md.split("### 1.1 不需要實機驗證的功能", 1)[1].split("\n---", 1)[0]
        rows = re.findall(r"^\| ([^|]+) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|$", sec, re.M)
        feats = {r[1].strip(): r for r in rows if r[0] != "功能"}  # 去掉表頭(分隔列 |---| 本來就不符合)
        self.assertGreaterEqual(len(feats), 10)
        for src, word in (("E4", "覆蓋率"), ("E6", "快轉"), ("E7", "回授"), ("E1", "安全"), ("E8", "工作區"),
                          ("E9", "釘選"), ("E10", "假設"), ("E5", "prompt")):
            with self.subTest(src):
                row = next((r for k, r in feats.items() if src in sources(k)), None)
                self.assertIsNotNone(row, src)
                self.assertIn(word, row[0])
        # 「實機相關」欄提到的 HV 編號都存在
        for hv in set(re.findall(r"HV-[A-Z]+\d+", sec)):
            self.assertIn(hv, self.ov, hv)
        for short in re.findall(r"(?<=、)([SRMOC]\d+)(?=[、 ])", sec):  # 「HV-S9、S10、R10…」的縮寫
            self.assertIn(f"HV-{short}", self.ov, short)
        # 需要實機的 H 系列不在這張表(分別是 HV-S11、HV-S12)
        self.assertIn("HV-S11、HV-S12", sec)

    def test_anchor_links_resolve(self):
        heads = {slug(h) for h in re.findall(r"^#{2,4} (.+)$", self.md, re.M)}
        links = set(re.findall(r"\]\(#([^)]+)\)", self.md))
        self.assertIn("11-不需要實機驗證的功能", links)
        for a in links:
            with self.subTest(a):
                self.assertIn(a, heads)


class HvS13MultiAxis(unittest.TestCase):
    """HV-S13:SCL 區塊與宣告、變數表、交叉檢查、PLCSIM 冒煙測試的每一步。"""

    @classmethod
    def setUpClass(cls):
        cls.md = read("docs", "hardware_validation_checklist.md")
        cls.text = item(cls.md, "HV-S13")
        cls.src = read("examples", "multiaxis", "lift4.st")
        cls.scl = export(cls.src, "scl")

    def test_scl_blocks_and_declarations(self):
        for in_text, in_scl in (('FUNCTION_BLOCK "FB_Axis"',) * 2, ('FUNCTION_BLOCK "Lift4_FB"',) * 2,
                                ('背景 DB `"Lift4_DB"`', 'DATA_BLOCK "Lift4_DB"'), ('ORGANIZATION_BLOCK "Lift4"',) * 2,
                                ('ax : ARRAY[1..4] OF "FB_Axis"',) * 2):
            with self.subTest(in_scl):
                self.assertIn(in_text, self.text)
                self.assertIn(in_scl, self.scl)
        fb_axis = self.scl.split('FUNCTION_BLOCK "FB_Axis"', 1)[1].split("END_FUNCTION_BLOCK", 1)[0]
        self.assertRegex(fb_axis, r"\n  FaultAt : INT;")
        self.assertRegex(fb_axis, r"\n  State : INT;")
        self.assertRegex(fb_axis, r"\n  tWd : TON_TIME;")
        self.assertIn("  0 (*E_AxisState#LOCKED*):", fb_axis)
        lift = self.scl.split('FUNCTION_BLOCK "Lift4_FB"', 1)[1].split("END_FUNCTION_BLOCK", 1)[0]
        retain = lift.split("VAR RETAIN", 1)[1].split("END_VAR", 1)[0]
        self.assertRegex(retain, r"nLifts : UDINT;")
        self.assertRegex(retain, r"nLube : UDINT;")
        const = lift.split("VAR CONSTANT", 1)[1].split("END_VAR", 1)[0]
        self.assertRegex(const, r"LUBE_INTERVAL : TIME := T#2h;")
        self.assertRegex(lift, r"rRaise : R_TRIG;")
        self.assertRegex(lift, r"tSkew : TON_TIME;")
        self.assertIn('"Lift4_DB"();', self.scl.split('ORGANIZATION_BLOCK "Lift4"', 1)[1])
        # 現場假設區塊在 Lift4_FB 本體開頭(E10;HV-S14 的同一個規則)
        self.assertTrue(lift.split("BEGIN\n", 1)[1].startswith("(* ASSUMPTIONS (field wiring"))

    def test_tag_table_matches_checklist(self):
        rk = R.build(read("examples", "multiaxis", "rack.json"))
        data, _, warns = export_tags(read("examples", "multiaxis", "lift4.csv"), "tia", addressing="s7", rack=rk)  # 同 CLI --rack
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.xlsx")
            with open(p, "wb") as f:
                f.write(data)
            rows = xlsx_rows(p)
        self.assertEqual(len(rows) - 1, 52)
        self.assertIn("52 點", self.text)
        self.assertIn("52 筆", self.text)
        ai = next(r for r in rows if r[0] == "AI_Load")
        self.assertEqual(ai[3], "%IW128")
        want = re.search(r"的註解結尾為 `(\[[^`]+\])`", self.text).group(1)
        self.assertTrue(ai[4].endswith(want), ai[4])
        self.assertEqual([w for w in warns if w.startswith("hw:")], [])

    def test_hw_check_clean(self):
        from plc_st.cli import main as cli_main
        so = io.StringIO()
        with contextlib.redirect_stdout(so), contextlib.redirect_stderr(io.StringIO()):
            rc = cli_main(["hw", "check", os.path.join(MULTI, "rack.json"), "--tags", os.path.join(MULTI, "lift4.csv")])
        self.assertEqual(rc or 0, 0)
        self.assertIn("`plc-st hw check examples/multiaxis/rack.json --tags examples/multiaxis/lift4.csv`", self.text)
        self.assertIn("組態檢查:沒有問題", so.getvalue())
        self.assertIn("交叉檢查:沒有問題", so.getvalue())

    def test_smoke_procedure_step_by_step(self):
        """冒煙測試 a–e 在同一次執行中逐步檢查(清單寫的 `seq` 90 → 90 → 0 → 10 → 90 → 0 等)。"""
        plc = VirtualPLC(self.src, scan_ms=100)
        ax = lambda m: [plc.get(f"ax[{i}].{m}") for i in range(1, 5)]  # noqa: E731
        plc.scan(3)                                   # a. 上電:輸入全部 FALSE
        self.assertEqual((plc.get("seq"), plc.get("alarmAt"), plc.get("Q_AlarmLamp")), (90, 0, True))
        for n in ("I_EStopOk", "I_GuardOk", "I_StopOk"):
            plc.set_input(n, True)
        plc.scan(3)                                   # b. 回復正常 → 警報保持
        self.assertEqual(plc.get("seq"), 90)
        plc.set_input("I_ResetPB", True)
        plc.scan(2)
        plc.set_input("I_ResetPB", False)
        plc.scan(2)
        self.assertEqual((plc.get("seq"), plc.get("Q_AlarmLamp")), (0, False))
        plc.set_input("I_RaisePB", True)              # c. 上升 → 解除鎖銷
        plc.scan(2)
        plc.set_input("I_RaisePB", False)
        plc.scan(1)
        self.assertEqual((plc.get("seq"), plc.get("Q_RunLamp")), (10, True))
        self.assertEqual([plc.get(f"Q_Ax{i}_Unlock") for i in range(1, 5)], [True] * 4)
        self.assertEqual(ax("State"), [10] * 4)
        plc.scan(25)                                  # d. 不給回授 2 s → 逾時故障 → 警報
        self.assertEqual((plc.get("seq"), plc.get("alarmAt"), plc.get("Q_AlarmLamp")), (90, 10, True))
        self.assertEqual(ax("State"), [90] * 4)
        self.assertEqual(ax("FaultAt"), [10] * 4)
        self.assertEqual([plc.get(f"Q_Ax{i}_Unlock") for i in range(1, 5)], [False] * 4)
        plc.set_input("I_ResetPB", True)              # e. 按住復歸 → LOCKED、待機;alarmAt / FaultAt 保留
        plc.scan(5)
        plc.set_input("I_ResetPB", False)
        plc.scan(2)
        self.assertEqual((plc.get("seq"), plc.get("alarmAt")), (0, 10))
        self.assertEqual(ax("State"), [0] * 4)
        self.assertEqual(ax("FaultAt"), [10] * 4)
        for s in ("`seq` 依序 90(ALARM)→ 90 → 0(IDLE)→ 10(POWER_UP)→ 90 → 0",
                  "`ax[1].State` 在 c 為 10(UNLOCKING)、d 為 90(FAULT)、e 為 0(LOCKED)",
                  "四軸 `FaultAt` = 10", "復歸後兩者都保留原值"):
            self.assertIn(s, self.text)

    def test_enum_values_in_text(self):
        """清單括號中的列舉名稱 = 數值(E_Seq / E_AxisState 的定義)。"""
        types = read("examples", "multiaxis", "types.st")
        vals = {n: int(v) for n, v in re.findall(r"(\w+) := (\d+)", types)}
        for name, v in (("ALARM", 90), ("POWER_UP", 10), ("UNLOCKING", 10), ("FAULT", 90), ("LOCKED", 0)):
            self.assertEqual(vals[name], v)
            self.assertIn(name, self.text)

    def test_reference_scenario_numbers(self):
        scn = json.loads(read("examples", "multiaxis", "lift4.scenario.json"))
        self.assertEqual(len(scn["steps"]), 38)
        self.assertEqual(len(scn["feedback"]), 21)
        self.assertIn("38 步 PASS、CASE 14/14、21 條設備回授", self.text)


class HvS14R12Assumptions(unittest.TestCase):
    """HV-S14 / HV-R12:假設區塊在 SCL FB 本體開頭、L5X MainRoutine 第 2–9 行,6 項依序、中文不經轉碼。"""

    @classmethod
    def setUpClass(cls):
        cls.md = read("docs", "hardware_validation_checklist.md")
        cls.src = read("examples", "sop_conveyor.st")
        cls.items = [x["text"] for x in A.extract(cls.src)]

    def test_six_items(self):
        self.assertEqual(len(self.items), 6)
        self.assertIn("6 項", item(self.md, "HV-S14"))
        self.assertIn("6 項", item(self.md, "HV-R12"))

    def test_scl_body_start(self):
        scl = export(self.src, "scl")
        text = item(self.md, "HV-S14")
        self.assertIn('"ConveyorLine_FB"', text)
        fb = scl.split('FUNCTION_BLOCK "ConveyorLine_FB"', 1)[1].split("END_FUNCTION_BLOCK", 1)[0]
        body = fb.split("BEGIN\n", 1)[1]
        self.assertTrue(body.startswith("(* ASSUMPTIONS (field wiring / electrical; confirm on site before commissioning):"))
        block = body.split("*)", 1)[0]
        self.assertEqual(re.findall(r"^   - (.+)$", block, re.M), self.items)
        self.assertEqual(scl.count("ASSUMPTIONS"), 1)
        # 檔頭 // 註解在區塊以外(清單說明不保留是預期行為)
        head = scl.split("FUNCTION_BLOCK", 1)[0]
        self.assertTrue(all(ln.startswith("//") or not ln.strip() for ln in head.splitlines()))
        self.assertIn("`//` 註解(列舉對照表、PROGRAM → FB 的說明)在區塊以外", text)

    def test_scl_file_is_utf8_without_bom(self):
        """清單第 2 節寫「匯出檔是 UTF-8(沒有 BOM)」;HV-S14 結果若要求 BOM,改匯出器時這裡與清單要一起改。"""
        from plc_st.cli import main as cli_main
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "a.scl")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli_main(["export", os.path.join(ROOT, "examples", "sop_conveyor.st"), "--format", "scl", "-o", out]) or 0, 0)
            with open(out, "rb") as f:
                raw = f.read()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertIn("常閉".encode("utf-8"), raw)
        self.assertIn("UTF-8(沒有 BOM)", self.md)

    def test_l5x_lines(self):
        out = export(self.src, "l5x")
        self.assertTrue(out.startswith('<?xml version="1.0" encoding="UTF-8"'))
        root = ET.fromstring(out)
        prog = root.find(".//Program")
        self.assertEqual(prog.get("Name"), "ConveyorLine")
        lines = {int(ln.get("Number")): ln.text or "" for ln in root.iter("Line")}
        self.assertTrue(lines[0].startswith("//") and lines[1].startswith("//"))
        self.assertTrue(lines[2].startswith("(* ASSUMPTIONS (field wiring"))
        self.assertEqual(lines[9], "*)")
        self.assertEqual([lines[i][len("   - "):] for i in range(3, 9)], self.items)
        text = item(self.md, "HV-R12")
        for s in ("`ConveyorLine`", "第 0–1 行是 `//` 列舉對照表、第 2–9 行是", "`tmrStep`"):
            self.assertIn(s, text)
        self.assertIn('Name="tmrStep"', out)


class HvS15RackLeds(unittest.TestCase):
    """HV-S15:液位槽在清單步驟 ① 的輸入下,輸出值與燈號所在的通道。"""

    def test_outputs_and_channels(self):
        src = read("examples", "rack", "tank_s7_1200.st")
        plc = VirtualPLC(src, scan_ms=10)
        for n in ("I_StopOk", "I_EStopOk", "I_LevelLow", "I_PumpFb"):
            plc.set_input(n, True)
        plc.set_input("AI_Level", 13824)  # 12 mA(4–20 mA,0…27648)
        plc.scan(2)
        plc.set_input("I_StartPB", True)
        plc.scan(2)
        plc.set_input("I_StartPB", False)
        plc.scan(400)  # 4 s:有接觸器回授 → 不會警報
        self.assertEqual((plc.get("Q_Pump"), plc.get("Q_Valve"), plc.get("Q_AlarmLamp"), plc.get("AQ_ValvePos")),
                         (True, True, False, 13824))
        rk = R.build(read("examples", "rack", "s7_1200_demo.json"))
        b = R.view(rk, code=src, profile="siemens-s7-1200")["bindings"]
        names = {cid: [v["name"] for v in vs] for cid, vs in b.items()}
        for cid, name in (("cpu:DI.1", "I_StopOk"), ("cpu:DI.2", "I_EStopOk"), ("2:DI.1", "I_LevelLow"),
                          ("2:DI.2", "I_PumpFb"), ("cpu:DQ.0", "Q_Pump"), ("cpu:DQ.1", "Q_Valve"), ("3:DQ.0", "Q_AlarmLamp")):
            with self.subTest(cid):
                self.assertEqual(names.get(cid), [name])
        text = item(read("docs", "hardware_validation_checklist.md"), "HV-S15")
        for s in ("CPU DI .1 / .2", "SM 1221 DI .1 / .2", "CPU DQ .0(`Q_Pump`)/ .1(`Q_Valve`", "SM 1222 DQ .0(`Q_AlarmLamp`)不亮",
                  "`AQ_ValvePos` = 13824(12 mA)", "`tests/ui_f1a.js`"):
            self.assertIn(s, text)


class HwPackF1a(unittest.TestCase):
    def test_pack_runs_tests_and_copies_multiaxis(self):
        import hw_pack
        with tempfile.TemporaryDirectory() as d:
            with contextlib.redirect_stdout(io.StringIO()):
                rows, failures = hw_pack.build(d)
            self.assertEqual(failures, [])
            st = {name: s for hv, name, s, _ in rows}
            for hv in ("hv_s2", "hv_s9", "hv_s10", "hv_s13"):
                with self.subTest(hv):
                    self.assertEqual(st[f"{hv}_test.txt"], "PASS")
                    self.assertIn("PASS", read(d, f"{hv}_test.txt"))
            self.assertIn("CASE 覆蓋率 14/14", read(d, "hv_s13_test.txt"))
            self.assertIn("交叉檢查:沒有問題", read(d, "hv_s13_hw.txt"))
            for name in ("hv_s13_lift4.scl", "hv_s13_tags_rack.xlsx", "hv_s14_assumptions.scl", "hv_s15_tank.scl",
                         "hv_r12_assumptions.L5X"):
                with self.subTest(name):
                    self.assertGreater(os.path.getsize(os.path.join(d, name)), 0)
            for fn in sorted(os.listdir(MULTI)):
                with self.subTest(fn):
                    self.assertEqual(read(d, "multiaxis", fn), read("examples", "multiaxis", fn))
                    self.assertEqual(st[f"multiaxis/{fn}"], "OK")
            index = read(d, "index.md")
            self.assertIn("## 多軸綜合範例(E12:HV-S13)", index)
            sec = index.split("## 多軸綜合範例", 1)[1]
            self.assertIn("機架組態 multiaxis/rack.json", sec)
            self.assertIn("組態檢查:沒有問題", sec)
            self.assertIn("| HV-S13 | `hv_s13_test.txt` | PASS |", index)

    def test_failing_scenario_and_duplicate_names(self):
        import hw_pack
        md = ("- [ ] **HV-X1 x**\n"
              "  - `plc-st test examples/enum_station.st examples/enum_station.scenario.json`\n"
              "  - `plc-st test examples/fb_array_axes.st examples/fb_array_axes.scenario.json`\n"
              "- [ ] **HV-X2 y**\n"
              "  - `plc-st test examples/fb_array_axes.st examples/enum_station.scenario.json`\n")
        with tempfile.TemporaryDirectory() as d:
            with contextlib.redirect_stdout(io.StringIO()):
                rows, failures = hw_pack.build(d, md=md)
            names = [(hv, n, s) for hv, n, s, _ in rows if hv in ("HV-X1", "HV-X2")]
            self.assertEqual(names, [("HV-X1", "hv_x1_test.txt", "PASS"), ("HV-X1", "hv_x1_test_fb_array_axes.txt", "PASS"),
                                     ("HV-X2", "hv_x2_test.txt", "FAIL")])
            self.assertEqual(len(failures), 1)
            self.assertIn("HV-X2", failures[0])


if __name__ == "__main__":
    unittest.main()
