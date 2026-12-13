"""E8 審查修正(PR #92 / #93 的程式碼審查意見,2026-12-13)。

PR #92(後端 `plc_st/workspace.py`):
- 介面宣告用到 FB 區域常數(`VAR CONSTANT N`、`VAR_INPUT a : ARRAY[1..N]`)時,單元測試外殼與介面要一併帶上常數
  (原本外殼 `unknown variable N`,合法的陣列 FB 無法做單元測試)。
- LLM 回答沒有 POU 標頭(只有 VAR + 敘述)時要回報缺少目標 POU(原本 check 當成無標頭程式而「通過」、修正 0 輪)。
- POU 相依只看真正的型別 / FB / FUNCTION 引用:區域變數、STRUCT 欄位、成員存取、具名參數與其他 POU 同名時不算相依
  (原本形成假循環,normalize 無法把 FB 排到 PROGRAM 前,SCL 匯出先引用後定義)。
PR #93(Web UI)的 4 項修正由 `tests/ui_e8b.js` E8BUI-33–39 驗證(重新產生使後面的 POU 失效、停止不自動合併、
已刪除 POU 的時間軸不覆蓋編輯器、取消記住草稿立即清掉工作區);此處只確認頁面含對應程式。"""
import glob
import json
import os
import unittest

from plc_st import workspace as ws
from plc_st.checker import check
from plc_st.export import export
from plc_st.llm import Provider
from plc_st.web import INDEX_HTML

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FB_SUM = """(* 加總 N 個輸入 *)
FUNCTION_BLOCK FB_Sum
VAR CONSTANT N : INT := 3; END_VAR
VAR CONSTANT UNUSED : INT := 9; END_VAR
VAR_INPUT a : ARRAY[1..N] OF INT; END_VAR
VAR_OUTPUT s : INT; END_VAR
VAR i : INT; END_VAR
s := 0;
FOR i := 1 TO N DO s := s + a[i]; END_FOR;
END_FUNCTION_BLOCK
"""
SUM_SC = json.dumps({"steps": [{"set": {"a[1]": 1, "a[2]": 2, "a[3]": 3}, "expect": {"s": 6}},
                               {"set": {"a[3]": 10}, "expect": {"s": 13}}]})

FB_CHAIN = """FUNCTION_BLOCK FB_Buf
VAR CONSTANT BASE : INT := 2; END_VAR
VAR CONSTANT LEN : INT := BASE * 2; END_VAR
VAR_INPUT x : ARRAY[0..LEN] OF BOOL; END_VAR
VAR_OUTPUT any : BOOL; END_VAR
VAR k : INT; END_VAR
any := FALSE;
FOR k := 0 TO LEN DO any := any OR x[k]; END_FOR;
END_FUNCTION_BLOCK
"""

FN_MAX = """FUNCTION FC_Max : INT
VAR CONSTANT N : INT := 2; END_VAR
VAR_INPUT v : ARRAY[1..N] OF INT; END_VAR
IF v[1] > v[2] THEN FC_Max := v[1]; ELSE FC_Max := v[2]; END_IF;
END_FUNCTION
"""

GOOD_FB = """FUNCTION_BLOCK FB_Expected
VAR_INPUT s : BOOL; END_VAR
VAR_OUTPUT q : BOOL; END_VAR
q := s;
END_FUNCTION_BLOCK
"""
HEADERLESS = "VAR_OUTPUT q : BOOL; END_VAR\nq := TRUE;\n"

SHADOW = """PROGRAM Main
VAR t : FB_Test; x : BOOL; END_VAR
t();
x := t.q;
END_PROGRAM
FUNCTION_BLOCK FB_Test
VAR_OUTPUT q : BOOL; END_VAR
VAR main : BOOL; END_VAR
main := NOT main;
q := main;
END_FUNCTION_BLOCK
"""


class Scripted(Provider):
    name = "scripted"

    def __init__(self, replies):
        super().__init__(model="scripted")
        self.replies, self.calls = list(replies), []

    def complete(self, system, user):
        self.calls.append(user)
        return "```st\n" + self.replies.pop(0) + "\n```"


def errors(issues):
    return [i for i in issues if i.severity == "error"]


class InterfaceConstants(unittest.TestCase):
    def test_unit_test_with_array_bound_constant(self):
        self.assertEqual(errors(check(FB_SUM)), [])
        res = ws.unit_test(FB_SUM, "FB_Sum", SUM_SC)  # 原本:STError unknown variable N
        self.assertTrue(all(st["passed"] for st in res["steps"]), res["steps"])
        h = ws.harness(FB_SUM, "FB_Sum")
        test_part = h[h.index("PROGRAM Test_FB_Sum"):]
        self.assertIn("VAR CONSTANT N : INT := 3; END_VAR", test_part)
        self.assertLess(test_part.index("VAR CONSTANT N"), test_part.index("VAR_INPUT"))  # 常數先宣告
        self.assertNotIn("UNUSED", test_part)  # 介面沒用到的常數不帶

    def test_interface_lists_needed_constants_only(self):
        iface = ws.interface(FB_SUM, "FB_Sum")
        self.assertIn("VAR CONSTANT N : INT := 3; END_VAR", iface)
        self.assertNotIn("UNUSED", iface)
        self.assertNotIn("VAR i", iface)  # 內部變數仍不帶
        self.assertLess(iface.index("VAR CONSTANT"), iface.index("VAR_INPUT"))
        # 常數初值再引用其他常數 → 一併帶上(依原始順序)
        chain = ws.interface(FB_CHAIN, "FB_Buf")
        self.assertLess(chain.index("BASE : INT := 2"), chain.index("LEN : INT := BASE * 2"))
        res = ws.unit_test(FB_CHAIN, "FB_Buf", {"steps": [{"set": {"x[4]": True}, "expect": {"any": True}},
                                                           {"set": {"x[4]": False}, "expect": {"any": False}}]})
        self.assertTrue(all(st["passed"] for st in res["steps"]))
        # 沒有用到常數的既有範例介面不變
        with open(os.path.join(ROOT, "examples", "workspace", "fb_valve.st"), encoding="utf-8") as f:
            valve = f.read()
        self.assertNotIn("CONSTANT", ws.interface(valve, "FB_Valve"))

    def test_function_harness_with_constant(self):
        res = ws.unit_test(FN_MAX, "FC_Max", {"steps": [{"set": {"v[1]": 4, "v[2]": 7}, "expect": {"result": 7}},
                                                         {"set": {"v[1]": 9}, "expect": {"result": 9}}]})
        self.assertTrue(all(st["passed"] for st in res["steps"]))

    def test_verify_pou_with_constant(self):
        code, issues, res = ws.verify_pou(FB_SUM, "fb", "FB_Sum", "", "iec", SUM_SC)
        self.assertEqual(errors(issues), [])
        self.assertTrue(all(st["passed"] for st in res["steps"]))


class MissingTarget(unittest.TestCase):
    def test_headerless_answer_is_missing_target(self):
        self.assertEqual(errors(check(HEADERLESS)), [])  # checker 接受無標頭程式 —— 所以不能只靠 check
        _, _, missing = ws._select(HEADERLESS, "fb", "FB_Expected", "")
        self.assertIn("must define FUNCTION_BLOCK FB_Expected", missing)
        _, _, missing = ws._select(HEADERLESS, "function", "FC_X", "")
        self.assertIn("must define FUNCTION FC_X", missing)
        # 標頭在註解裡不算
        _, _, missing = ws._select("(* FUNCTION_BLOCK FB_Expected *)\n" + HEADERLESS, "fb", "FB_Expected", "")
        self.assertIsNotNone(missing)
        # 有目標標頭但切不開(缺 END_FUNCTION_BLOCK)→ 交給 check 報語法錯誤,不是「缺少 POU」
        code, _, missing = ws._select("FUNCTION_BLOCK FB_Expected\nVAR_INPUT s : BOOL; END_VAR\n", "fb", "FB_Expected", "")
        self.assertIsNone(missing)
        self.assertTrue(errors(check(code)))

    def test_generate_pou_repairs_headerless_answer(self):
        prov = Scripted([HEADERLESS, GOOD_FB])
        code, issues, rounds, _ = ws.generate_pou(prov, "fb", "FB_Expected", "pass s through to q", max_rounds=2)
        self.assertEqual(rounds, 1)  # 原本:0 輪就「通過」,實際上沒有 FB
        self.assertEqual(errors(issues), [])
        self.assertIn("FUNCTION_BLOCK FB_Expected", code)
        self.assertIn("must define FUNCTION_BLOCK FB_Expected", prov.calls[1])  # 錯誤回饋進修正 prompt

    def test_workspace_fails_cleanly(self):
        prov = Scripted([HEADERLESS, HEADERLESS])
        res = ws.generate_workspace(prov, [{"kind": "fb", "name": "FB_Expected", "requirement": "x"},
                                           {"kind": "program", "name": "Main", "requirement": "y"}], max_rounds=1)
        self.assertFalse(res["ok"])  # 原本:合併時丟例外,跳過修正迴圈與結構化的失敗結果
        self.assertEqual(res["failed"], "FB_Expected")
        self.assertEqual(len(prov.calls), 2)  # 主程式未呼叫 LLM

    def test_verify_pou_headerless(self):
        _, issues, _ = ws.verify_pou(HEADERLESS, "fb", "FB_Expected")
        self.assertTrue(errors(issues)[0].msg.startswith("the given code must define FUNCTION_BLOCK FB_Expected"))


class Dependencies(unittest.TestCase):
    def test_local_variable_named_like_program(self):
        self.assertEqual(errors(check(SHADOW)), [])
        out = ws.normalize(SHADOW)
        self.assertLess(out.index("FUNCTION_BLOCK FB_Test"), out.index("PROGRAM Main"))  # 原本仍是 PROGRAM 在前
        scl = export(SHADOW, "scl")
        self.assertLess(scl.index('FUNCTION_BLOCK "FB_Test"'), scl.index('FUNCTION_BLOCK "Main_FB"'))
        merged = ws.merge([("main", SHADOW.split("FUNCTION_BLOCK")[0]),
                           ("fb", "FUNCTION_BLOCK" + SHADOW.split("FUNCTION_BLOCK", 1)[1])])
        self.assertLess(merged.index("FUNCTION_BLOCK FB_Test"), merged.index("PROGRAM Main"))

    def test_member_param_and_struct_field_names(self):
        src = """PROGRAM Main
VAR a : FB_A; b : FB_B; END_VAR
a(fb_b := TRUE);
b(x := a.fb_b);
END_PROGRAM
FUNCTION_BLOCK FB_B
VAR_INPUT x : BOOL; END_VAR
VAR_OUTPUT y : BOOL; END_VAR
y := x;
END_FUNCTION_BLOCK
FUNCTION_BLOCK FB_A
VAR_INPUT fb_b : BOOL; END_VAR
VAR_OUTPUT q : BOOL; END_VAR
q := fb_b;
END_FUNCTION_BLOCK
TYPE ST_Pair : STRUCT fb_a : INT; END_STRUCT; END_TYPE
"""
        chunks = {(c["kind"], c["name"] or c["names"][0]): c for c in ws.split(src)}
        self.assertNotIn("fb_b", ws._refs(chunks[("fb", "FB_A")]))  # 區域參數 fb_b ≠ FB_B
        self.assertNotIn("fb_a", ws._refs(chunks[("type", "ST_Pair")]))  # STRUCT 欄位 fb_a ≠ FB_A
        main_refs = ws._refs(chunks[("program", "Main")])
        self.assertTrue({"fb_a", "fb_b"} <= main_refs)  # 型別引用照常
        out = ws.normalize(src)
        self.assertLess(out.index("FUNCTION_BLOCK FB_B"), out.index("PROGRAM Main"))
        self.assertLess(out.index("FUNCTION_BLOCK FB_A"), out.index("PROGRAM Main"))
        self.assertEqual(errors(check(out)), [])

    def test_existing_sources_unchanged(self):
        """相依計算收斂後,順序本來就正確的範例仍原文不變(normalize 回傳同一物件)。"""
        files = glob.glob(os.path.join(ROOT, "examples", "**", "*.st"), recursive=True)
        self.assertGreater(len(files), 25)
        for path in files:
            with open(path, encoding="utf-8") as f:
                src = f.read()
            self.assertIs(ws.normalize(src), src, path)


class Page(unittest.TestCase):
    def test_review_fixes_present(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        for needle in ("async function api(p,b,sig)", "signal:sig", "function wsPersist()", "if(llm)after();",
                       "這一輪所屬的 POU 已刪除", "if(e.name=='AbortError')throw e;"):
            self.assertTrue(needle in html, f"index.html 缺少 {needle}")


if __name__ == "__main__":
    unittest.main()
