"""中英文手冊同步(docs/user_manual.md ↔ docs/user_manual_en.md):

- repo 的兩份手冊必須同步:改了中文某一節,英文也要更新並重新標記(tools/manual_sync.py --stamp);
- 檢查工具本身:中文改變、英文漏翻(圖片、指令、旗標、數字、表格列、連結)、殘留中文都要抓得到;
- 18.4 的介面用語對照表:每個中文標籤都真的存在於介面。
"""
import os
import re
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))

import manual_sync  # noqa: E402
import manual_toc  # noqa: E402

ZH = """# 手冊

## 目錄
1. x

## 1. 安裝
需要 3.10 以上,見 [2.1](#21-執行)。

![畫面](screenshots/D2/01_requirement_tags.png)

## 2. 使用

### 2.1 執行
```
plc-st run a.st --cycles 60      # 註解
```
- `--cycles` 上限 5,000 週期;`--long` 為長時程。

| 欄位 | 說明 |
|---|---|
| `name` | 名稱 |
"""
EN = """# Manual

## Contents
1. x

## 1. Installation
Requires 3.10 or later, see [2.1](#21-run).

![Screen](screenshots/D2/01_requirement_tags.png)

## 2. Use

### 2.1 Run
```
plc-st run a.st --cycles 60      # comment
```
- `--cycles` is limited to 5,000 cycles, `--long` for long runs; press **Run (執行)**.

| Column | Description |
|---|---|
| `name` | Name |
"""


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


class Repository(unittest.TestCase):
    def test_both_manuals_are_in_sync(self):
        status, issues = manual_sync.compare(read("docs", "user_manual.md"), read("docs", "user_manual_en.md"), os.path.join(ROOT, "docs"))
        self.assertEqual(issues, [], "改了中文手冊要同步更新英文:python tools/manual_sync.py")
        self.assertGreater(len(status), 60)
        self.assertEqual({s for _, s in status}, {"ok"})

    def test_contents_are_current(self):
        for f in (manual_toc.MANUAL, manual_toc.MANUAL_EN):
            with self.subTest(f):
                self.assertEqual(manual_toc.main(["--manual", f]), 0)

    def test_every_label_in_the_glossary_exists_in_the_ui(self):
        ui = read("plc_st", "web", "index.html")
        rows = {}
        for name in ("user_manual.md", "user_manual_en.md"):
            part = read("docs", name).split("### 18.4 ", 1)[1]
            rows[name] = [[c.strip() for c in x.strip().strip("|").split("|")] for x in part.splitlines() if x.startswith("| `")]
        self.assertEqual([r[:2] for r in rows["user_manual.md"]], [r[:2] for r in rows["user_manual_en.md"]])      # 兩份的標籤與英文名稱相同
        self.assertGreater(len(rows["user_manual.md"]), 100)
        for zh, en, where in rows["user_manual.md"]:
            labels = re.findall(r"`([^`]+)`", zh)
            if where == "術語":                                  # 手冊內文的固定用語,不是介面標籤
                continue
            with self.subTest(zh):
                self.assertEqual(len(labels), len(en.split(" / ")) if len(labels) > 1 else 1)
                self.assertEqual([t for t in labels if t not in ui and re.sub(r"[…:]", "", t) not in ui], [])

    def test_manuals_link_to_each_other(self):
        self.assertIn("(user_manual_en.md)", read("docs", "user_manual.md").split("## 目錄")[0])
        self.assertIn("(user_manual.md)", read("docs", "user_manual_en.md").split("## Contents")[0])
        readme = read("README.md")
        for f in ("docs/user_manual.md", "docs/user_manual_en.md"):
            self.assertIn(f, readme)


class Tool(unittest.TestCase):
    def setUp(self):
        self.en = manual_sync.stamp(ZH, EN, ["all"])

    def issues(self, zh=ZH, en=None):
        return [(k, kind) for k, kind, _ in manual_sync.compare(zh, en if en is not None else self.en, os.path.join(ROOT, "docs"))[1]]

    def test_stamped_translation_is_clean(self):
        self.assertEqual(self.issues(), [])
        self.assertEqual(manual_sync.stamp(ZH, self.en, ["all"]), self.en)      # 重複執行不會重複加標記

    def test_changed_chinese_section_is_reported(self):
        zh = ZH.replace("需要 3.10 以上", "需要 3.10 以上(建議 3.12)")
        self.assertEqual(self.issues(zh), [("1", "stale"), ("1", "number")])
        en = self.en.replace("Requires 3.10 or later", "Requires 3.10 or later (3.12 recommended)")
        self.assertEqual(self.issues(zh, en), [("1", "stale")])                 # 內容補上了,還要重新標記
        self.assertEqual(self.issues(zh, manual_sync.stamp(zh, en, ["1"])), [])

    def test_missing_translation_is_reported(self):
        for old, new, want in (
                ("![Screen](screenshots/D2/01_requirement_tags.png)", "", ("1", "image")),
                ("--cycles 60 ", "--cycles 50 ", ("2.1", "command")),
                ("`--long` for", "an option for", ("2.1", "token")),
                ("5,000 cycles", "five thousand cycles", ("2.1", "number")),
                ("| `name` | Name |\n", "", ("2.1", "table")),
                ("see [2.1](#21-run)", "see 2.1", ("1", "link")),
                ("(#21-run)", "(#21-running)", ("1", "anchor")),
                ("press **Run (執行)**", "press 執行", ("2.1", "cjk")),
                ("### 2.1 Run\n", "### 2.2 Run\n", ("2.1", "missing"))):
            with self.subTest(want=want):
                self.assertIn(old, self.en)
                self.assertIn(want, self.issues(en=self.en.replace(old, new)))

    def test_numbers(self):
        self.assertEqual(manual_sync.numbers("SM 1231 AI4,24 個點位、10,000,000 週期、1.5 h、0.25"), {"1231", "24", "10000000", "1.5", "0.25"})


if __name__ == "__main__":
    unittest.main()
