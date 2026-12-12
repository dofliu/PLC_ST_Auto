"""E8b(U17):多 POU 工作區 UI 所需的後端。

- `workspace.verify_pou`:既有程式碼的單一 POU 只驗證(取出目標 POU、與已驗證 POU 一起 check、單元 / 整合情境),
  CLI 工作區的 `file` / `code` 與 UI 的「使用既有程式碼」共用。
- `POST /api/workspace/verify`:UI 逐一驗證 POU;FB / FUNCTION 回傳介面。
- `GET /api/workspace/example`:UI「載入範例」;範例檔 `plc_st/samples/workspace_tank.json` 隨套件安裝,
  由 `tools/build_samples.py` 從 `examples/workspace/` 產生(兩者必須一致)。
- UI 頁面含工作區元件;逐一產生 / 合併的完整流程由 `tests/ui_e8b.js`(瀏覽器)驗證。"""
import json
import os
import subprocess
import sys
import unittest

from plc_st import workspace as ws
from plc_st.web import INDEX_HTML, WS_EXAMPLE, State, handle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_samples  # noqa: E402


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


TYPES = _read("examples", "workspace", "types.st")
VALVE = _read("examples", "workspace", "fb_valve.st")
MAIN = _read("examples", "workspace", "main.st")
VALVE_SC = _read("examples", "workspace", "fb_valve.unit.json")
MAIN_SC = _read("examples", "workspace", "main.scenario.json")

LATCH = """FUNCTION_BLOCK FB_Latch
VAR_INPUT s : BOOL; r : BOOL; END_VAR
VAR_OUTPUT q : BOOL; END_VAR
q := (s OR q) AND NOT r;
END_FUNCTION_BLOCK
"""


def errors(issues):
    return [i for i in issues if (i.severity if hasattr(i, "severity") else i["severity"]) == "error"]


class VerifyPou(unittest.TestCase):
    def test_example_chain(self):
        """儲槽轉送站:TYPE → FB(單元情境 8 步)→ PROGRAM(整合情境 6 步),逐一以已驗證 POU 為前提驗證。"""
        code, issues, res = ws.verify_pou(TYPES, "type", "E_Tank", "", "siemens-s7-1200")
        self.assertEqual(errors(issues), [])
        self.assertIsNone(res)
        verified = code
        code, issues, res = ws.verify_pou(VALVE, "fb", "FB_Valve", verified, "siemens-s7-1200", VALVE_SC)
        self.assertEqual(errors(issues), [])
        self.assertEqual(len(res["steps"]), 8)
        verified = ws.merge([("v", verified), ("FB_Valve", code)])
        code, issues, res = ws.verify_pou(MAIN, "program", "Main", verified, "siemens-s7-1200", MAIN_SC)
        self.assertEqual(errors(issues), [])
        self.assertEqual(len(res["steps"]), 6)
        self.assertEqual(code, MAIN)  # 既有程式碼原樣保留

    def test_mutant_caught_by_unit_scenario(self):
        bad = VALVE.replace("qOpen := cmdOpen AND NOT alarm;", "qOpen := cmdOpen;")
        self.assertNotEqual(bad, VALVE)
        _, issues, res = ws.verify_pou(bad, "fb", "FB_Valve", TYPES, "iec", VALVE_SC)
        self.assertTrue(any("scenario step" in i.msg and "qOpen" in i.msg for i in errors(issues)), issues)
        self.assertIsNotNone(res)

    def test_select_rules(self):
        # 目標 POU 不存在:訊息列出實際定義的名稱(TYPE 區塊列出型別名稱)
        _, issues, _ = ws.verify_pou(TYPES, "type", "E_Other")
        self.assertIn("must define TYPE E_Other", errors(issues)[0].msg)
        self.assertIn("it contained: TYPE E_Tank", errors(issues)[0].msg)
        self.assertTrue(errors(issues)[0].msg.startswith("the given code"))
        # 重寫已驗證 POU → 丟掉、保留已驗證版本並警告;FB 步驟多寫的 PROGRAM 丟掉
        src = LATCH + "\n" + VALVE + "\nPROGRAM Main\nVAR x : BOOL; END_VAR\nx := TRUE;\nEND_PROGRAM\n"
        code, issues, _ = ws.verify_pou(src, "fb", "FB_Valve", LATCH)
        self.assertNotIn("FB_Latch", code)
        self.assertNotIn("PROGRAM", code)
        self.assertIn("FUNCTION_BLOCK FB_Valve", code)
        msgs = " | ".join(i.msg for i in issues)
        self.assertIn("redefined verified FUNCTION_BLOCK FB_Latch", msgs)
        self.assertIn("the PROGRAM was discarded", msgs)
        self.assertEqual(errors(issues), [])

    def test_workspace_given_code_unchanged(self):
        """generate_workspace 的「既有程式碼」改用 verify_pou:結果與 E8a 相同。"""
        res = ws.generate_workspace(None, [
            {"kind": "type", "name": "E_Tank", "code": TYPES},
            {"kind": "fb", "name": "FB_Valve", "code": VALVE, "scenario": VALVE_SC},
            {"kind": "program", "name": "Main", "code": MAIN, "scenario": MAIN_SC}], vendor="siemens-s7-1200")
        self.assertTrue(res["ok"])
        self.assertEqual([p["source"] for p in res["pous"]], ["given"] * 3)
        self.assertEqual(res["code"], ws.merge([("t", TYPES), ("v", VALVE), ("m", MAIN)]))


class Web(unittest.TestCase):
    def setUp(self):
        self.state = State()

    def post(self, path, payload):
        return handle("POST", path, payload, self.state)

    def test_verify_api_chain(self):
        st, r = self.post("/api/workspace/verify", {"kind": "type", "name": "E_Tank", "code": TYPES,
                                                    "profile": "siemens-s7-1200"})
        self.assertEqual(st, 200, r)
        self.assertEqual((r["kind"], r["name"], r["scenario"]), ("type", "E_Tank", None))
        self.assertNotIn("interface", r)
        self.assertEqual(errors(r["issues"]), [])
        self.assertTrue(any("enumeration" in i["msg"] for i in r["issues"]))  # S7 方言提示照常(warning)
        verified = r["code"]
        st, r = self.post("/api/workspace/verify", {"kind": "fb", "name": "FB_Valve", "code": VALVE,
                                                    "verified": verified, "scenario": VALVE_SC})
        self.assertEqual(st, 200, r)
        self.assertEqual(r["issues"], [])
        self.assertEqual((r["scenario"]["passed"], r["scenario"]["steps"]), (True, 8))
        self.assertIn("VAR_INPUT", r["interface"])
        self.assertNotIn("tTravel", r["interface"])  # 介面不含內部變數
        verified += "\n\n" + r["code"]  # UI 依分頁順序串接已驗證 POU
        st, r = self.post("/api/workspace/verify", {"kind": "program", "name": "Main", "code": MAIN,
                                                    "verified": verified, "scenario": MAIN_SC})
        self.assertEqual(st, 200, r)
        self.assertEqual(errors(r["issues"]), [])
        self.assertEqual((r["scenario"]["passed"], r["scenario"]["steps"]), (True, 6))
        self.assertEqual(r["scenario"]["coverage"]["covered"], r["scenario"]["coverage"]["total"])

    def test_verify_api_errors(self):
        # 主程式少了已驗證的 FB → check error(不是 HTTP 錯誤),情境不執行
        st, r = self.post("/api/workspace/verify", {"kind": "program", "name": "Main", "code": MAIN,
                                                    "scenario": MAIN_SC})
        self.assertEqual(st, 200, r)
        self.assertTrue(errors(r["issues"]))
        self.assertIsNone(r["scenario"])
        # 缺目標 POU:介面為 None、error 說明
        st, r = self.post("/api/workspace/verify", {"kind": "fb", "name": "FB_X", "code": VALVE})
        self.assertEqual(st, 200, r)
        self.assertIsNone(r["interface"])
        self.assertIn("must define FUNCTION_BLOCK FB_X", r["issues"][0]["msg"])
        # 情境 JSON 錯誤 → error 訊息(scenario could not run)
        st, r = self.post("/api/workspace/verify", {"kind": "fb", "name": "FB_Latch", "code": LATCH,
                                                    "scenario": '{"steps": [{"set": {"nope": true}}]}'})
        self.assertEqual(st, 200, r)
        self.assertIn("scenario could not run", errors(r["issues"])[0]["msg"])
        for bad, msg in (({"kind": "fb", "name": "1x", "code": LATCH}, "not a valid identifier"),
                         ({"kind": "fb", "name": "FB_A"}, "missing field: code"),
                         ({"kind": "class", "name": "FB_A", "code": LATCH}, "unknown POU kind")):
            st, r = self.post("/api/workspace/verify", bad)
            self.assertEqual(st, 400, bad)
            self.assertIn(msg, r["error"])

    def test_example_api(self):
        st, ex = handle("GET", "/api/workspace/example", {}, self.state)
        self.assertEqual(st, 200)
        self.assertEqual([(p["kind"], p["name"]) for p in ex["pous"]],
                         [("type", "E_Tank"), ("fb", "FB_Valve"), ("program", "Main")])
        self.assertEqual(ex["profile"], "siemens-s7-1200")
        self.assertEqual(ex["pous"][1]["code"], VALVE)
        self.assertEqual(json.loads(ex["pous"][1]["scenario"]), json.loads(VALVE_SC))
        self.assertTrue(ex["pous"][1]["requirement"].startswith("Motorised valve"))
        self.assertIn("E_Tank", ex["pous"][2]["requirement"])
        self.assertNotIn("requirement", ex["pous"][0])  # TYPE 只給程式碼
        # 範例的每個 POU 依序驗證通過(UI「載入範例」後按「逐一產生 / 驗證」不需 LLM)
        verified = ""
        for p in ex["pous"]:
            st, r = self.post("/api/workspace/verify", {"kind": p["kind"], "name": p["name"], "code": p["code"],
                                                        "verified": verified, "scenario": p.get("scenario"),
                                                        "profile": ex["profile"]})
            self.assertEqual(errors(r["issues"]), [], p["name"])
            verified += ("\n\n" if verified else "") + r["code"]
        st, m = self.post("/api/workspace/merge", {"pous": [{"name": p["name"], "code": p["code"]} for p in ex["pous"]],
                                                   "profile": ex["profile"]})
        self.assertEqual(st, 200, m)
        self.assertEqual([p["kind"] for p in m["pous"]], ["type", "fb", "program"])


class Packaging(unittest.TestCase):
    def test_sample_in_sync_with_examples(self):
        with open(WS_EXAMPLE, encoding="utf-8") as f:
            self.assertEqual(f.read(), build_samples.render(build_samples.build()),
                             "plc_st/samples/workspace_tank.json 與 examples/workspace/ 不一致:執行 python tools/build_samples.py")
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_samples.py"), "--check"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_package_data(self):
        self.assertIn('"samples/*.json"', _read("pyproject.toml"))
        self.assertIn("/api/workspace/example", _read("tools", "check_install.py"))


class Page(unittest.TestCase):
    """index.html 含工作區元件與 API 呼叫(行為由 tests/ui_e8b.js 驗證)。"""
    def test_elements(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        for needle in ('id="genmode_w"', 'id="wsbox"', 'id="wstabs"', 'id="wscode"', 'id="wsscn"', 'id="wsmerge"',
                       "/api/workspace/verify", "/api/workspace/merge", "/api/workspace/example", "pou_kind",
                       "verified"):
            self.assertTrue(needle in html, f"index.html 缺少 {needle}")


if __name__ == "__main__":
    unittest.main()
