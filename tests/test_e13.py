"""E13 控制規格資料模型與確定性檢查(使用者決定 U21)。

- `plc_st/spec.py`:規格 JSON 載入 / 雜湊 / 簽核、完整度檢查(`plc-st spec check`)、程式與規格一致(`plc-st check --spec`);
- 點位表選用欄位 contact / active / fail_state / safety(舊點位表照常可用;註解與各廠牌標籤表帶上極性);
- 範例 `examples/spec/water_tank.{st,spec.json}`(題庫 BM-05 改寫)。
- 誤報稽核:30 題參考解依點位表產生規格(依註解推定 NC / NO)→ 0 error;把接點型式反過來 → 極性錯誤至少抓到 10 支。
"""
import csv
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from plc_st.cli import main
from plc_st.lexer import STError
from plc_st.spec import (check_program, is_trip_input, load_spec, sign, signoff_state,
                         spec_check, spec_hash, trip_value, unit_tags_csv)
from plc_st.tagexport import export_tags, tag_rows
from plc_st.tags import parse_tags, polarity_note, preview_tags, tags_to_var_blocks

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
EX = os.path.join(ROOT, "examples", "spec")
SPEC = os.path.join(EX, "water_tank.spec.json")
BENCH = os.path.join(ROOT, "plc_st", "benchmark_tasks")


def src():
    with open(os.path.join(EX, "water_tank.st"), encoding="utf-8") as f:
        return f.read()


def errs(issues):
    return [i for i in issues if i.severity == "error"]


def run_cli(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = main(list(argv))
    return rc, buf.getvalue()


class SpecModel(unittest.TestCase):
    def test_example_complete_and_consistent(self):
        s = load_spec(SPEC)
        res = spec_check(s)
        self.assertEqual(res["percent"], 100.0)
        self.assertFalse([i for i in res["issues"] if i["severity"] in ("error", "todo")])
        self.assertEqual(res["signoff"][0], "unsigned")
        self.assertEqual(check_program(s, src()), [])

    def test_hash_and_signoff(self):
        s = load_spec(SPEC)
        h = spec_hash(s)
        self.assertEqual(len(h), 16)
        signed = sign(s, "工程師 A", "2026-12-20")
        self.assertEqual(signed["signoff"]["hash"], h)
        self.assertEqual(spec_hash(signed), h)  # signoff 不計入雜湊
        self.assertEqual(signoff_state(signed)[0], "valid")
        signed["units"][0]["setpoints"][0]["value"] = 310
        st = signoff_state(signed)
        self.assertEqual(st[0], "stale")
        self.assertIn("簽核失效", st[1])
        with self.assertRaises(STError):
            sign(s, " ", "2026-12-20")

    def test_load_errors(self):
        for bad, frag in (("[]", "JSON 物件"), ('{"units": []}', "units"), ('{"units": [{}]}', "name"),
                          ('{"spec_version": 9, "units": [{"name": "a"}]}', "spec_version"),
                          ('{"units": [{"name": "a", "io": {}}]}', "清單"), ("{bad", "JSON")):
            with self.assertRaises(STError) as cm:
                load_spec(bad)
            self.assertIn(frag, str(cm.exception))

    def test_tags_csv_reference(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "p.csv"), "w", encoding="utf-8") as f:
                f.write("name,type,direction,contact,active,fail_state\nstop,BOOL,IN,NC,未按下,FALSE\nm,BOOL,OUT,,,\n")
            p = os.path.join(d, "s.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"units": [{"name": "M", "tags": "p.csv"}]}, f)
            s = load_spec(p)
            self.assertEqual([r["name"] for r in s["units"][0]["io"]], ["stop", "m"])
            self.assertEqual(s["units"][0]["io"][0]["contact"], "NC")
            rc = main(["spec", "sign", p, "--by", "x"])
            self.assertEqual(rc, 1)  # tags 引用 CSV 不能簽核

    def test_trip_helpers(self):
        self.assertTrue(is_trip_input({"name": "StopPB"}))
        self.assertTrue(is_trip_input({"name": "I_EStop"}))
        self.assertTrue(is_trip_input({"name": "door", "safety": "hardwired"}))
        self.assertTrue(is_trip_input({"name": "float_sw", "role": "stop"}))
        self.assertFalse(is_trip_input({"name": "start"}))
        self.assertFalse(is_trip_input({"name": "auto_on"}))
        self.assertIs(trip_value({"contact": "NC"}), False)
        self.assertIs(trip_value({"contact": "no"}), True)
        self.assertIsNone(trip_value({}))


class Completeness(unittest.TestCase):
    def base(self):
        return load_spec(SPEC)

    def items(self, s):
        return {(i["severity"], i["item"]): i["msg"] for i in spec_check(s)["issues"]}

    def test_tbd_and_missing_source(self):
        s = self.base()
        sp = s["units"][0]["setpoints"]
        sp[0]["value"] = "TBD"
        sp[1]["source"] = "tbd"
        del sp[2]["source"]
        sp[3]["hysteresis"] = None
        s["units"][0]["timeouts"][0]["seconds"] = None
        res = spec_check(s)
        self.assertLess(res["percent"], 100)
        it = self.items(s)
        self.assertIn("TBD", it[("todo", "setpoint LEVEL_ON")])
        self.assertIn("TBD", it[("todo", "setpoint LEVEL_OFF")])
        self.assertIn("沒有來源", it[("todo", "setpoint ALARM_HIGH_SP")])
        self.assertIn(("todo", "setpoint ALARM_LOW_SP 回差"), it)
        self.assertIn(("todo", "timeout FILL_TIMEOUT"), it)

    def test_bad_values_are_errors(self):
        s = self.base()
        u = s["units"][0]
        u["setpoints"][0]["value"] = "三百"
        u["setpoints"][1]["source"] = "llm"
        u["io"][2]["contact"] = "N/C"
        u["io"][2]["safety"] = "sil3"
        u["io"][4]["fail_state"] = "0"
        u["safety_functions"][0]["responsibility"] = "plc"
        res = spec_check(s)
        msgs = [i["msg"] for i in res["issues"] if i["severity"] == "error"]
        for frag in ("數字", "source", "contact", "safety", "fail_state", "responsibility"):
            self.assertTrue(any(frag in m for m in msgs), frag)
        rc, out = run_cli("spec", "check", "--json", SPEC)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["percent"], 100.0)

    def test_io_polarity_todo(self):
        s = self.base()
        io_ = s["units"][0]["io"]
        del io_[2]["contact"]           # estop_ok 沒有接點型式
        del io_[4]["fail_state"]        # overflow_ok NC 沒有斷線狀態
        del io_[3]["safety"]            # stop_pb 停止類沒有安全等級
        io_[1]["active"] = ""          # auto_on 沒寫 TRUE 代表什麼
        it = self.items(s)
        self.assertIn("contact", it[("todo", "io estop_ok")])
        self.assertIn("斷線", it[("todo", "io overflow_ok")])
        self.assertIn("safety", it[("todo", "io stop_pb")])
        self.assertIn("active", it[("todo", "io auto_on")])

    def test_interlocks_and_safety_refs(self):
        s = self.base()
        u = s["units"][0]
        u["interlocks"].append({"name": "x", "expr": "NOT (pump AND valve_open)", "source": "user"})
        u["interlocks"].append({"name": "y", "expr": "pump AND", "source": "user"})
        u["interlocks"].append({"name": "z", "expr": "TBD"})
        u["interlocks"].append({"name": "w", "expr": "level < LEVEL_OFF OR NOT pump", "source": "user"})  # 引用常數 OK
        u["safety_functions"].append({"name": "門", "io": ["door_sw"]})
        u["open_questions"].append({"id": "Q2", "question": "泵浦額定電流?"})
        it = self.items(s)
        self.assertIn("valve_open", it[("error", "interlock x")])
        self.assertIn("語法", it[("error", "interlock y")])
        self.assertIn(("todo", "interlock z"), it)
        self.assertNotIn(("error", "interlock w"), it)
        self.assertIn("door_sw", it[("error", "safety 門")])
        self.assertIn("責任", it[("todo", "safety 門")])
        self.assertIn("泵浦額定電流", it[("todo", "question Q2")])

    def test_cli_strict_and_errors(self):
        rc, out = run_cli("spec", "check", SPEC)
        self.assertEqual(rc, 0)
        self.assertIn("完整度 100.0%", out)
        rc, _ = run_cli("spec", "check", "--strict", SPEC)
        self.assertEqual(rc, 1)  # 尚未簽核
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            rc, out = run_cli("spec", "sign", SPEC, "--by", "示範", "--date", "2026-12-20", "-o", p)
            self.assertEqual(rc, 0)
            rc, out = run_cli("spec", "check", "--strict", p)
            self.assertEqual(rc, 0, out)
            with open(p, encoding="utf-8") as f:
                s = json.load(f)
            s["units"][0]["interlocks"][0]["expr"] = "NOT (pump AND nope)"
            with open(p, "w", encoding="utf-8") as f:
                json.dump(s, f, ensure_ascii=False)
            rc, out = run_cli("spec", "check", p)
            self.assertEqual(rc, 1)
            self.assertIn("nope", out)
            self.assertIn("簽核失效", out)


class ProgramConsistency(unittest.TestCase):
    def mut(self, a, b, spec=None):
        s = src()
        self.assertIn(a, s)
        return check_program(spec or load_spec(SPEC), s.replace(a, b))

    def test_polarity_nc_and_no(self):
        e = errs(self.mut("NOT estop_ok OR stop_pb", "estop_ok OR stop_pb"))
        self.assertEqual(len(e), 1)
        self.assertIn("NC", e[0].msg)
        self.assertIn("應寫成 `NOT estop_ok`", e[0].msg)
        self.assertEqual(e[0].line, 53)
        e = errs(self.mut("OR stop_pb OR", "OR NOT stop_pb OR"))
        self.assertEqual(len(e), 1)
        self.assertIn("應寫成 `stop_pb`", e[0].msg)
        e = errs(self.mut("OR NOT overflow_ok OR", "OR overflow_ok = TRUE OR"))  # 比較式寫法也算
        self.assertEqual(len(e), 1)
        self.assertIn("overflow_ok", e[0].msg)
        self.assertEqual(errs(self.mut("OR NOT overflow_ok OR", "OR overflow_ok = FALSE OR")), [])

    def test_polarity_seal_in(self):
        hdr = ("PROGRAM WaterTank\nVAR_INPUT level:INT; auto_on:BOOL; estop_ok:BOOL; stop_pb:BOOL; overflow_ok:BOOL; END_VAR\n"
               "VAR_OUTPUT pump:BOOL; alarm_high:BOOL; alarm_low:BOOL; sensor_fault:BOOL; END_VAR\n")
        sp = load_spec(SPEC)
        sp["units"][0]["setpoints"] = []
        sp["units"][0]["timeouts"] = []
        good = hdr + "pump := (auto_on OR pump) AND estop_ok AND NOT stop_pb AND overflow_ok;\nEND_PROGRAM"
        self.assertEqual(check_program(sp, good), [])
        bad = hdr + "pump := (auto_on OR pump) AND NOT estop_ok AND stop_pb AND overflow_ok;\nEND_PROGRAM"
        e = errs(check_program(sp, bad))
        self.assertEqual(len(e), 2)
        self.assertTrue(all("自保持" in i.msg and i.line == 4 for i in e))
        # 警示燈跟著急停亮:不是自保持也不是停止分支 → 不報
        lamp = hdr.replace("sensor_fault:BOOL;", "sensor_fault:BOOL; lamp:BOOL;") + "lamp := NOT estop_ok;\nEND_PROGRAM"
        self.assertEqual(errs(check_program(sp, lamp)), [])

    def test_polarity_state_machine_reset(self):
        s = ("PROGRAM WaterTank\nVAR_INPUT level:INT; auto_on:BOOL; estop_ok:BOOL; stop_pb:BOOL; overflow_ok:BOOL; END_VAR\n"
             "VAR_OUTPUT pump:BOOL; alarm_high:BOOL; alarm_low:BOOL; sensor_fault:BOOL; END_VAR\nVAR st : INT; END_VAR\n"
             "IF {c} THEN\n  st := 0;\nELSE\n  CASE st OF 0: IF auto_on THEN st := 1; END_IF; 1: pump := TRUE; END_CASE;\nEND_IF;\n"
             "END_PROGRAM")
        sp = load_spec(SPEC)
        sp["units"][0]["setpoints"] = []
        sp["units"][0]["timeouts"] = []
        self.assertEqual(errs(check_program(sp, s.format(c="NOT estop_ok OR stop_pb"))), [])
        e = errs(check_program(sp, s.format(c="estop_ok OR stop_pb")))
        self.assertEqual(len(e), 1)
        self.assertIn("st 回到初始狀態", e[0].msg)

    def test_constants_and_declarations(self):
        e = errs(self.mut("LEVEL_ON : INT := 300", "LEVEL_ON : INT := 350"))
        self.assertEqual([i.line for i in e], [18])
        self.assertIn("程式為 350,規格為 300", e[0].msg)
        e = errs(self.mut("T#10m", "T#5m"))
        self.assertIn("程式為 300 s,規格為 600 s", e[0].msg)
        self.assertEqual(errs(self.mut("T#10m", "T#600s")), [])
        e = errs(self.mut("  overflow_ok : BOOL;   (* 溢流浮球 NC:TRUE = 未溢流 *)\n", ""))
        self.assertTrue(any("overflow_ok 沒有在 WaterTank 中宣告" in i.msg for i in e))
        e = errs(self.mut("level : INT;", "level : DINT;"))
        self.assertIn("DINT", e[0].msg)
        w = self.mut("  LEVEL_OFF : INT := 800;       (* 高於此值停止泵浦 *)\n", "")
        # 移除常數宣告 → 程式也引用不到(不是本檢查的範圍),規格檢查本身提醒「沒有宣告為常數」
        self.assertTrue(any(i.severity == "warning" and "LEVEL_OFF" in i.msg for i in w))

    def test_hardwired_output_and_backup_input(self):
        sp = load_spec(SPEC)
        u = sp["units"][0]
        u["io"][5]["safety"] = "hardwired"  # pump 由安全繼電器驅動
        e = errs(check_program(sp, src()))
        self.assertTrue(e and all("hardwired" in i.msg for i in e))
        sp = load_spec(SPEC)
        s = src().replace("OR NOT overflow_ok ", "")
        w = [i for i in check_program(sp, s) if "plc_backup" in i.msg]
        self.assertEqual(len(w), 1)
        self.assertIn("overflow_ok", w[0].msg)

    def test_unit_selection(self):
        sp = load_spec(SPEC)
        sp["units"].append({"name": "Other", "io": [{"name": "zz", "type": "BOOL", "direction": "IN"}]})
        sp = load_spec(sp)
        self.assertEqual(errs(check_program(sp, src())), [])  # 依 POU 名稱對應 WaterTank
        e = errs(check_program(sp, src(), unit="Other"))
        self.assertTrue(any("zz" in i.msg for i in e))
        with self.assertRaises(STError):
            check_program(sp, src(), unit="Nope")
        sp["units"] = [sp["units"][1]]
        e = check_program(sp, src().replace("PROGRAM WaterTank", "PROGRAM WT"))
        self.assertTrue(any("zz" in i.msg for i in e))  # 只有一個單元 → 直接對應 PROGRAM

    def test_fb_unit(self):
        st = ("FUNCTION_BLOCK FB_Pump\nVAR_INPUT stop_pb : BOOL; END_VAR\nVAR_OUTPUT run : BOOL; END_VAR\n"
              "IF NOT stop_pb THEN run := FALSE; ELSE run := TRUE; END_IF;\nEND_FUNCTION_BLOCK\n"
              "PROGRAM Main\nVAR p : FB_Pump; END_VAR\np(stop_pb := TRUE);\nEND_PROGRAM\n")
        sp = load_spec({"units": [{"name": "FB_Pump", "io": [{"name": "stop_pb", "type": "BOOL", "direction": "IN",
                                                              "contact": "NO"}]},
                                  {"name": "Main", "io": []}]})
        e = errs(check_program(sp, st))
        self.assertEqual(len(e), 1)
        self.assertIn("NO", e[0].msg)

    def test_cli_check_spec(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "w.st")
            with open(p, "w", encoding="utf-8") as f:
                f.write(src().replace("NOT estop_ok OR stop_pb", "estop_ok OR stop_pb"))
            rc, out = run_cli("check", p, "--spec", SPEC, "--profile", "siemens-s7-1200")
            self.assertEqual(rc, 1)
            self.assertIn("極性", out)
            rc, out = run_cli("check", os.path.join(EX, "water_tank.st"), "--spec", SPEC)
            self.assertEqual((rc, out), (0, ""))
            self.assertEqual(main(["check", p, "--unit", "WaterTank"]), 1)  # --unit 需要 --spec

    def test_syntax_error_passthrough(self):
        e = check_program(load_spec(SPEC), "PROGRAM X\nx := ;\nEND_PROGRAM")
        self.assertEqual(e[0].severity, "error")
        self.assertIn("syntax", e[0].msg)


def bench_spec(d, flip=False):
    """題庫點位表 → 規格:BOOL 輸入中註解寫「常閉」或名稱 *_ok 推定 NC,停止類推定 NO;flip 把接點型式反過來。"""
    io_, trips = [], []
    with open(os.path.join(d, "points.csv"), encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            r = {k: v for k, v in r.items() if k}
            if r.get("type", "").upper() == "BOOL" and r.get("direction", "").upper() == "IN":
                nc = "常閉" in r.get("comment", "") or r["name"].lower().endswith("_ok")
                if nc or is_trip_input(r):
                    r["contact"] = ("NO" if nc else "NC") if flip else ("NC" if nc else "NO")
                    r["role"] = "stop"
                    trips.append(r["name"])
            io_.append(r)
    return load_spec({"units": [{"name": "x", "io": io_}]}), trips


class BenchAudit(unittest.TestCase):
    def test_references_no_false_positive_and_recall(self):
        hit = total = 0
        for t in sorted(os.listdir(BENCH)):
            d = os.path.join(BENCH, t)
            if not os.path.isdir(d):
                continue
            with open(os.path.join(d, "reference.st"), encoding="utf-8") as f:
                ref = f.read()
            sp, trips = bench_spec(d)
            self.assertEqual(errs(check_program(sp, ref)), [], t)
            if trips:
                sp, trips = bench_spec(d, flip=True)
                pol = [i.msg for i in check_program(sp, ref) if "極性" in i.msg]
                total += len(trips)
                hit += sum(any(f"`{n}`" in m or f"NOT {n}`" in m for m in pol) for n in trips)
        self.assertEqual(total, 11)
        self.assertGreaterEqual(hit, 10)  # BM-28 的 stop 是「循環停止」請求(閂鎖到本循環結束),不在兩種結構內


class TagTablePolarity(unittest.TestCase):
    CSV = ("name,type,direction,comment,address,contact,active,fail_state,safety\n"
           "estop_ok,BOOL,IN,急停,%IX0.0,NC,未按下,FALSE,hardwired\n"
           "start,BOOL,IN,啟動,%IX0.1,NO,按下,,\n"
           "lvl,INT,IN,液位,%IW1,,,-32768,none\n"
           "pump,BOOL,OUT,泵浦,%QX0.0,,,,\n")

    def test_old_tables_unchanged(self):
        old = "name,type,direction,init,comment\na,BOOL,IN,,啟動\nb,BOOL,OUT,,燈\n"
        self.assertEqual(tags_to_var_blocks(old),
                         "VAR_INPUT\n  a : BOOL; (* 啟動 *)\nEND_VAR\nVAR_OUTPUT\n  b : BOOL; (* 燈 *)\nEND_VAR\n")
        self.assertEqual(preview_tags(old)["errors"], 0)

    def test_comments_carry_polarity(self):
        v = tags_to_var_blocks(self.CSV)
        self.assertIn("estop_ok AT %IX0.0 : BOOL; (* 急停 [NC; TRUE=未按下; 斷線=FALSE; 安全=hardwired] *)", v)
        self.assertIn("(* 啟動 [NO; TRUE=按下] *)", v)
        self.assertIn("(* 液位 [斷線=-32768] *)", v)
        self.assertIn("pump AT %QX0.0 : BOOL; (* 泵浦 *)", v)
        rows = {r["name"]: r for r in tag_rows(self.CSV)}
        self.assertIn("[NC; TRUE=未按下", rows["estop_ok"]["comment"])
        for fmt in ("logix", "gxworks", "sysmac", "codesys"):
            data, _, _ = export_tags(self.CSV, fmt)
            text = data if isinstance(data, str) else data.decode("utf-8", "replace")
            self.assertIn("NC; TRUE=未按下", text, fmt)
        self.assertEqual(polarity_note({"safety": "none"}), "")

    def test_invalid_values(self):
        for col, val, frag in (("contact", "N/C", "contact"), ("fail_state", "0", "fail_state"),
                               ("safety", "sil2", "safety")):
            bad = self.CSV.replace("NC,未按下,FALSE,hardwired",
                                   {"contact": f"{val},未按下,FALSE,hardwired", "fail_state": f"NC,未按下,{val},hardwired",
                                    "safety": f"NC,未按下,FALSE,{val}"}[col])
            pv = preview_tags(bad)
            self.assertEqual(pv["errors"], 1, col)
            self.assertIn(frag, pv["rows"][0]["error"])
            with self.assertRaises(STError):
                parse_tags(bad)
        bad = self.CSV.replace("lvl,INT,IN,液位,%IW1,,", "lvl,INT,IN,液位,%IW1,NO,")
        self.assertIn("只用於 BOOL", preview_tags(bad)["rows"][2]["error"])

    def test_spec_to_tags_roundtrip(self):
        sp = load_spec(SPEC)
        text = unit_tags_csv(sp["units"][0])
        self.assertTrue(text.startswith("name,type,direction,init,comment,address,contact,active,fail_state,safety\n"))
        self.assertEqual(preview_tags(text)["errors"], 0)
        rc, out = run_cli("spec", "tags", SPEC)
        self.assertEqual((rc, out), (0, text))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "p.csv")
            self.assertEqual(main(["spec", "tags", SPEC, "-o", p]), 0)
            with open(p, encoding="utf-8") as f:
                self.assertEqual(f.read(), text)
        v = tags_to_var_blocks(text)
        self.assertIn("estop_ok AT %I0.1 : BOOL; (* 急停 [NC; TRUE=急停未按下(迴路正常); 斷線=FALSE; 安全=hardwired] *)", v)


if __name__ == "__main__":
    unittest.main()
