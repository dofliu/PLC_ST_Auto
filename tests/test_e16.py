"""E16a 控制規格 Web API(「規格」頁籤的後端):

GET  /api/spec/examples  範例需求 + 三份範例規格(套件 samples/spec_examples.json,由 tools/build_samples.py 從 examples/spec/ 產生)
POST /api/spec/draft     需求文字 → AI 規格草稿(E15 spec_draft.draft:來源把關、自動待確認問題、建議機架)
POST /api/spec/refine    帶入回答再整理(確定性寫回;use_llm 時也請 LLM 更新)
POST /api/spec/check     完整度 / 待補清單 / 簽核狀態 / 雜湊
POST /api/spec/sign      簽核(姓名、日期、雜湊)
POST /api/spec/assets    單元的點位表 / prompt 區段 / 情境骨架(含互鎖不變式)/ 檔頭 / 建議機架 /(code)程式與規格一致
POST /api/generate、/api/workspace/generate 接受 spec(+ unit):同 CLI generate --spec(E14)

LLM 一律用 mock provider(離線)。
"""
import json
import os
import unittest

from plc_st.spec import load_spec, sign, spec_hash
from plc_st.web import SPEC_EXAMPLES, State, handle

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
WT = os.path.join(ROOT, "examples", "spec", "water_tank.spec.json")
WT_ST = os.path.join(ROOT, "examples", "spec", "water_tank.st")


def post(path, body, state=None):
    return handle("POST", path, body, state or State())


def wt():
    with open(WT, encoding="utf-8") as f:
        return json.load(f)


class Examples(unittest.TestCase):
    def test_examples_endpoint(self):
        code, j = handle("GET", "/api/spec/examples", {}, State())
        self.assertEqual(code, 200)
        self.assertEqual([s["id"] for s in j["specs"]], ["water_tank", "fwd_rev", "star_delta", "geothermal_draft", "geothermal"])
        with open(os.path.join(ROOT, "examples", "spec", "cooling_loop.req.txt"), encoding="utf-8") as f:
            self.assertEqual(j["requirement"]["text"], f.read().strip() + "\n")
        self.assertEqual(j["specs"][0]["spec"], wt())
        for s in j["specs"]:  # 每份範例規格都能通過結構檢查;AI 草稿是 LLM 的原樣輸出(E17),3 個 REAL 類比點放不進 %IW 正是要人整理的地方
            c, r = post("/api/spec/check", {"spec": s["spec"]})
            self.assertEqual(c, 200, r)
            self.assertEqual(r["check"]["errors"], 3 if s["id"] == "geothermal_draft" else 0, s["id"])

    def test_sample_in_sync(self):
        import subprocess
        import sys
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_samples.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(SPEC_EXAMPLES))


class DraftRefineSign(unittest.TestCase):
    def setUp(self):
        self.st = State()
        c, self.d = post("/api/spec/draft", {"requirement": "示範需求:液位控制泵浦", "provider": "mock"}, self.st)
        self.assertEqual(c, 200, self.d)

    def test_draft_shape(self):
        d = self.d
        self.assertEqual(d["hash"], spec_hash(d["spec"]))
        self.assertEqual(d["provider"], "mock")
        self.assertEqual(len(d["reverted"]), 3)  # mock 故意填了沒有來源的設定值、極性、安全責任
        self.assertEqual([u["name"] for u in d["units"]], ["TransferPump"])
        self.assertEqual(d["units"][0]["counts"]["io"], 5)
        self.assertTrue(all(q["unit"] == "TransferPump" and q["id"].startswith("Q") for q in d["questions"]))
        self.assertEqual(len(d["questions"]), d["units"][0]["counts"]["open_questions"])
        ck = d["check"]
        self.assertLess(ck["percent"], 100)
        self.assertEqual(ck["errors"], 0)
        self.assertEqual(ck["todo"], sum(i["severity"] == "todo" for i in ck["issues"]))
        self.assertEqual(ck["signoff"]["state"], "unsigned")
        self.assertTrue(d["spec"]["plan"]["rack"]["cpu"].startswith("CPU 1214C"))

    def test_draft_needs_requirement(self):
        c, j = post("/api/spec/draft", {"requirement": " ", "provider": "mock"})
        self.assertEqual(c, 400)
        self.assertIn("requirement", j["error"])

    def test_refine_answers(self):
        q = {x["target"]["name"]: x["id"] for x in self.d["questions"] if x.get("target")}
        ans = {q["LEVEL_HIGH"]: "85 %", q["DRY_RUN_TIMEOUT"]: "30 秒", q["急停"]: "safety_relay"}
        c, r = post("/api/spec/refine", {"spec": self.d["spec"], "answers": ans})
        self.assertEqual(c, 200, r)
        msgs = [a["msg"] for a in r["applied"]]
        self.assertIn("LEVEL_HIGH = 85", msgs)
        self.assertIn("DRY_RUN_TIMEOUT = 30 s", msgs)
        self.assertGreater(r["check"]["percent"], self.d["check"]["percent"])
        sp = {s["name"]: s for s in r["spec"]["units"][0]["setpoints"]}
        self.assertEqual(sp["LEVEL_HIGH"]["value"], 85)
        self.assertEqual(r["spec"]["draft"]["round"], 2)
        # 回答保存在題目上
        self.assertEqual({x["id"]: x.get("answer") for x in r["questions"]}[q["LEVEL_HIGH"]], "85 %")

    def test_refine_errors(self):
        c, j = post("/api/spec/refine", {"spec": self.d["spec"], "answers": {}})
        self.assertEqual(c, 400)
        self.assertIn("至少回答一題", j["error"])
        c, j = post("/api/spec/refine", {"spec": self.d["spec"], "answers": {"Q99": "x"}})
        self.assertEqual(c, 400)
        self.assertIn("Q99", j["error"])
        c, j = post("/api/spec/refine", {"spec": self.d["spec"], "answers": ["Q1"]})
        self.assertEqual(c, 400)

    def test_refine_blank_answers_ignored(self):
        q1 = self.d["questions"][0]["id"]
        c, j = post("/api/spec/refine", {"spec": self.d["spec"], "answers": {q1: "  "}})
        self.assertEqual(c, 400)  # 只有空白回答 = 沒有回答

    def test_sign_and_stale(self):
        c, s = post("/api/spec/sign", {"spec": self.d["spec"], "by": "王工程師", "date": "2026-12-23"})
        self.assertEqual(c, 200, s)
        so = s["check"]["signoff"]
        self.assertEqual((so["state"], so["by"], so["date"], so["hash"]), ("valid", "王工程師", "2026-12-23", s["hash"]))
        spec = json.loads(json.dumps(s["spec"]))  # 瀏覽器 JSON 來回
        c, k = post("/api/spec/check", {"spec": spec})
        self.assertEqual(k["check"]["signoff"]["state"], "valid")
        spec["units"][0]["setpoints"][0]["value"] = 90
        spec["units"][0]["setpoints"][0]["source"] = "user"
        c, k = post("/api/spec/check", {"spec": spec})
        self.assertEqual(k["check"]["signoff"]["state"], "stale")
        self.assertIn("簽核失效", k["check"]["signoff"]["msg"])
        self.assertTrue(any(i["item"] == "signoff" and i["severity"] == "warning" for i in k["check"]["issues"]))
        # 再整理(refine)一律移除簽核
        q = self.d["questions"][0]["id"]
        c, r = post("/api/spec/refine", {"spec": s["spec"], "answers": {q: "不需要"}})
        self.assertEqual(r["check"]["signoff"]["state"], "unsigned")

    def test_sign_validation(self):
        c, j = post("/api/spec/sign", {"spec": self.d["spec"], "by": " "})
        self.assertEqual(c, 400)
        self.assertIn("簽核人", j["error"])
        c, j = post("/api/spec/sign", {"spec": self.d["spec"], "by": "A", "date": "2026/12/23"})
        self.assertEqual(c, 400)
        self.assertIn("YYYY-MM-DD", j["error"])
        c, j = post("/api/spec/sign", {"spec": self.d["spec"], "by": "A"})  # 日期預設今天
        self.assertEqual(c, 200)
        self.assertRegex(j["check"]["signoff"]["date"], r"^\d{4}-\d{2}-\d{2}$")


class HashCanon(unittest.TestCase):
    def test_integral_float_same_hash(self):
        a = wt()
        b = json.loads(json.dumps(a))
        b["units"][0]["setpoints"][0]["value"] = float(b["units"][0]["setpoints"][0]["value"])
        self.assertEqual(spec_hash(a), spec_hash(b))
        b["units"][0]["setpoints"][0]["value"] += 0.5
        self.assertNotEqual(spec_hash(a), spec_hash(b))

    def test_cli_signed_file_valid_after_roundtrip(self):
        s = sign(load_spec(WT), "A", "2026-12-23")
        c, j = post("/api/spec/check", {"spec": json.loads(json.dumps(s))})
        self.assertEqual(j["check"]["signoff"]["state"], "valid")


class SpecInput(unittest.TestCase):
    def test_bad_specs(self):
        for body, frag in (({}, "spec"), ({"spec": []}, "spec"), ({"spec": {"units": []}}, "units"),
                           ({"spec": "{not json"}, "JSON"),
                           ({"spec": {"units": [{"name": "U", "tags": "points.csv"}]}}, "io")):
            c, j = post("/api/spec/check", body)
            self.assertEqual(c, 400, body)
            self.assertIn(frag, j["error"], body)

    def test_spec_as_json_text(self):
        with open(WT, encoding="utf-8") as f:
            c, j = post("/api/spec/check", {"spec": f.read()})
        self.assertEqual(c, 200, j)
        self.assertEqual(j["units"][0]["name"], "WaterTank")

    def test_check_counts(self):
        c, j = post("/api/spec/check", {"spec": wt()})
        ck = j["check"]
        self.assertEqual(ck["percent"], 100.0)
        self.assertEqual(ck["errors"], 0)
        self.assertEqual(j["units"][0]["counts"]["interlocks"], len(wt()["units"][0]["interlocks"]))


class Assets(unittest.TestCase):
    def test_assets(self):
        with open(WT_ST, encoding="utf-8") as f:
            src = f.read()
        c, a = post("/api/spec/assets", {"spec": wt(), "code": src})
        self.assertEqual(c, 200, a)
        self.assertEqual(a["unit"], "WaterTank")
        self.assertTrue(a["tags_csv"].startswith("name,type,direction"))
        self.assertIn("CONTROL SPECIFICATION", a["prompt"])
        self.assertEqual(len(a["invariants"]), len(wt()["units"][0]["interlocks"]))
        self.assertEqual(a["scenario"]["invariants"], [{"name": x["name"], "expr": x["expr"]} for x in a["invariants"]])
        self.assertIn("ASSUMPTIONS", a["header"])
        self.assertIsNone(a["rack"])  # 範例規格沒有 plan
        self.assertEqual([i for i in a["program_issues"] if i["severity"] == "error"], [])

    def test_assets_program_mismatch(self):
        c, a = post("/api/spec/assets", {"spec": wt(), "code": "PROGRAM WaterTank\nVAR_INPUT level : INT; END_VAR\nEND_PROGRAM\n"})
        self.assertEqual(c, 200, a)
        self.assertTrue(any(i["severity"] == "error" and i["msg"].startswith("spec") for i in a["program_issues"]))

    def test_assets_unknown_unit_and_scan(self):
        c, j = post("/api/spec/assets", {"spec": wt(), "unit": "Nope"})
        self.assertEqual(c, 400)
        c, a = post("/api/spec/assets", {"spec": wt(), "scan_ms": 50})
        self.assertEqual(a["scenario"]["scan_ms"], 50)

    def test_draft_rack_in_assets(self):
        c, d = post("/api/spec/draft", {"requirement": "x", "provider": "mock"})
        c, a = post("/api/spec/assets", {"spec": d["spec"]})
        self.assertEqual(a["rack"], d["spec"]["plan"]["rack"])


class GenerateWithSpec(unittest.TestCase):
    def test_generate_uses_unit_description_and_header(self):
        c, g = post("/api/generate", {"spec": wt(), "provider": "mock", "max_rounds": 0})
        self.assertEqual(c, 200, g)
        self.assertEqual(g["spec"], {"unit": "WaterTank", "hash": spec_hash(load_spec(WT))})
        self.assertIn("(control spec WaterTank", g["code"])
        # 規格的 io 成為點位表(E16b 起 mock 依規格宣告點位與常數)→ 程式與規格一致
        self.assertFalse([i for i in g["issues"] if i["msg"].startswith("spec") and i["severity"] == "error"], g["issues"])
        self.assertIn("estop_ok AT %I0.1 : BOOL;", g["code"])

    def test_generate_reports_program_not_matching_spec(self):
        import plc_st.web as web
        real = web.get_provider

        class Bad:
            name, model = "bad", "b"

            def complete(self, system, user):
                return "```st\nPROGRAM WaterTank\nVAR_INPUT level : INT; END_VAR\nEND_PROGRAM\n```"
        web.get_provider = lambda *a, **k: Bad()
        try:
            c, g = post("/api/generate", {"spec": wt(), "provider": "x", "max_rounds": 0})
        finally:
            web.get_provider = real
        self.assertEqual(c, 200, g)
        self.assertTrue(any(i["severity"] == "error" and "沒有在 WaterTank 中宣告" in i["msg"] for i in g["issues"]), g["issues"])

    def test_generate_without_spec_unchanged(self):
        c, g = post("/api/generate", {"requirement": "start/stop motor", "provider": "mock", "max_rounds": 0})
        self.assertEqual(c, 200)
        self.assertNotIn("spec", g)
        self.assertNotIn("control spec", g["code"])
        c, j = post("/api/generate", {"requirement": "", "provider": "mock"})
        self.assertEqual(c, 400)
        self.assertIn("requirement", j["error"])

    def test_generate_spec_prompt_reaches_provider(self):
        seen = []
        import plc_st.web as web
        real = web.get_provider

        class Rec:
            name, model = "rec", "r"

            def complete(self, system, user):
                seen.append(system + "\n" + user)
                with open(WT_ST, encoding="utf-8") as f:
                    return "```st\n" + f.read() + "\n```"
        web.get_provider = lambda *a, **k: Rec()
        try:
            c, g = post("/api/generate", {"spec": wt(), "requirement": "依規格", "provider": "x", "max_rounds": 0})
        finally:
            web.get_provider = real
        self.assertEqual(c, 200, g)
        self.assertIn("CONTROL SPECIFICATION", seen[0])
        self.assertIn("estop_ok", seen[0])  # 規格點位表進 prompt
        self.assertEqual([i for i in g["issues"] if i["severity"] == "error"], [])

    def test_workspace_generate_accepts_spec(self):
        with open(WT_ST, encoding="utf-8") as f:
            src = f.read()
        c, r = post("/api/workspace/generate", {"spec": wt(), "pous": [{"kind": "program", "name": "WaterTank", "code": src,
                    "scenario": {"steps": [{"set": {"estop_ok": True, "overflow_ok": True}, "ms": 200}]}}]})
        self.assertEqual(c, 200, r)
        self.assertTrue(r["ok"], r)


if __name__ == "__main__":
    unittest.main()
