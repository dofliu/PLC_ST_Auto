"""2026-12-19 使用者實測的三家 LLM 44 題評測整理進 repo(docs/eval_report_20261219_user.md)。

- 報告標明「使用者實測」、每題 1 次、排程尚未重現;README 與手冊 14.2 引用的數字與報告一致。
- OpenAI `gpt-5-mini` 已下架(HTTP 404):手冊 / README 的程式碼區塊與範例檔不再要人執行 `--model gpt-5-mini`
  (2026-12-06 的歷史數字與 14.3 的歷史範例保留)。
"""
import json
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def code_blocks(md):
    return "\n".join(re.findall(r"```[^\n]*\n(.*?)```", md, re.S))


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = read("docs", "eval_report_20261219_user.md")

    def test_marked_as_user_run(self):
        head = self.rep[:800]
        self.assertIn("使用者實測", head)
        self.assertIn("排程環境尚未重現", head)
        self.assertIn("`--repeat 1`", head)
        self.assertIn("33ddbdf", head)

    def test_main_table(self):
        rows = {m.group(1): m.group(2) for m in re.finditer(r"^\| \*{0,2}([\w.-]+)\*{0,2} \| [^|]+ \| \*{0,2}(\d+/44)\*{0,2} \|", self.rep, re.M)}
        # 本次 4 個模型;gpt-4.1-mini 是 2026-12-06 的歷史對照列(斜體,舊 prompt)
        self.assertEqual(rows, {"claude-sonnet-5-5": "35/44", "claude-haiku-5-5": "24/44", "gpt-5.4-mini": "17/44",
                                "gemini-2.5-flash": "15/44", "gpt-4.1-mini": "18/44"})
        self.assertIn("**225 / 225**", self.rep)
        self.assertIn("gpt-5-mini(已下架)", self.rep)

    def test_readme_and_manual_cite_same_numbers(self):
        readme, man = read("README.md"), read("docs", "user_manual.md")
        for doc in (readme, man):
            self.assertIn("docs/eval_report_20261219_user.md", doc)
            self.assertIn("35/44", doc)
            self.assertIn("26/30", doc)
        sec = man.split("### 14.2 LLM 評測")[1].split("### 14.3")[0]
        for model, total, bm in (("claude-sonnet-5-5", "35/44", "26/30"), ("claude-haiku-5-5", "24/44", "18/30"),
                                 ("gpt-5.4-mini", "17/44", "7/30"), ("gemini-2.5-flash", "15/44", "8/30")):
            row = re.search(rf"^\| `{re.escape(model)}` \|(.*)$", sec, re.M)
            self.assertTrue(row, model)
            self.assertIn(total, row.group(1))
            self.assertIn(bm, row.group(1))
            self.assertIn(model, self.rep)


class DeprecatedModel(unittest.TestCase):
    def test_no_runnable_gpt5_mini_commands(self):
        for doc in (("docs", "user_manual.md"), ("README.md",)):
            self.assertNotIn("--model gpt-5-mini", code_blocks(read(*doc)), doc)
        man = read("docs", "user_manual.md")
        self.assertNotIn("--model gpt-5-mini -o", man)
        self.assertIn("`gpt-5-mini` 已於 2026-12 下架", man)
        for p in ("tank_llm.json",):
            d = json.loads(read("examples", "workspace", p))
            self.assertNotIn("gpt-5-mini", json.dumps(d, ensure_ascii=False))
        self.assertNotIn("'gpt-5-mini'", read("tests", "ui_d2.js"))


if __name__ == "__main__":
    unittest.main()
