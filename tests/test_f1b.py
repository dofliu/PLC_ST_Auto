"""F1b:手冊逐節稽核與 README 功能表。

1. 手冊目錄列出每一章、每一節(與 `tools/manual_toc.py` 產生的結果相同),手冊與 README 的錨點連結都對得到標題。
2. 第 2 節介面總覽(① – ⑥ 區域、各頁籤的卡片)與 2.1 功能索引:E1 – E12 都有、指令與旗標都存在於 CLI、
   引用的介面文字都在 Web UI 裡;稽核時修正的三處介面描述(待寫入外框、非安全等級提示全名、假設檢核卡的「n / 總數 已確認」)。
3. 手冊中以「**粗體**」引用的按鈕 / 標籤都對得到 Web UI 的文字(改了介面文字卻沒改手冊時會失敗)。
4. 截圖:第 3 – 9 節的 D2 截圖(`tests/ui_d2.js` 重新產生)尺寸正確、F1b 截圖存在且被引用;README 的圖片都存在。
5. README:「目前狀態」改為精簡摘要 + 「功能一覽」表(每列連到手冊章節),E1 – E12 都有。
介面元件是否真的在所寫的頁籤內、狀態列與 Alt+1~6 的行為由 `tests/ui_f1b.js` 在瀏覽器驗證。
"""
import argparse
import contextlib
import html
import io
import json
import os
import re
import struct
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import manual_toc  # noqa: E402

import plc_st  # noqa: E402
from plc_st.cli import build_parser  # noqa: E402


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def section(md, title_prefix):
    """從以 title_prefix 開頭的標題到下一個同級或更高級標題之前。"""
    m = re.search(rf"^(#+) {re.escape(title_prefix)}.*$", md, re.M)
    level = len(m.group(1))
    rest = md[m.end():]
    n = re.search(rf"^#{{1,{level}}} ", rest, re.M)
    return rest[:n.start()] if n else rest


def table_rows(text):
    rows = [ln for ln in text.splitlines() if ln.startswith("|") and not re.match(r"^\|[-| ]+\|$", ln)]
    return [[c.strip() for c in r.strip("|").split(" | ")] for r in rows[1:]]  # 去掉表頭


def quoted(text):
    """「…」引號內的文字,支援巢狀(「以「測試」頁情境驗證並修正」)。"""
    out, depth, buf = [], 0, ""
    for ch in text:
        if ch == "「":
            if depth:
                buf += ch
            depth += 1
        elif ch == "」" and depth:
            depth -= 1
            if depth:
                buf += ch
            else:
                out.append(buf)
                buf = ""
        elif depth:
            buf += ch
    return out


def subparsers(parser):
    for a in parser._actions:
        if isinstance(a, argparse._SubParsersAction):
            return a.choices
    return {}


def options(parser):
    return {o for a in parser._actions for o in a.option_strings}


def cli_ok(cmd):
    """`plc-st sub [subsub] --flag …`:子指令存在、每個 --旗標都屬於該子指令。回傳錯誤訊息或 None。"""
    toks = cmd.split()
    if toks[0] != "plc-st":
        return f"不是 plc-st 指令:{cmd}"
    parser, i = build_parser(), 1
    while i < len(toks) and not toks[i].startswith("-"):
        ch = subparsers(parser)
        if not ch:
            break                     # 其餘是位置引數(檔案路徑等)
        if toks[i] not in ch:
            return f"沒有子指令 {toks[i]}:{cmd}"
        parser, i = ch[toks[i]], i + 1
    for t in toks[i:]:
        if t.startswith("--") and t.split("=")[0] not in options(parser):
            return f"{toks[1]} 沒有 {t}:{cmd}"
    return None


def ui_text():
    """index.html 的文字 + 由範例檔填入選單的名稱(規格 / 需求 / 工作區範例)。"""
    t = html.unescape(read("plc_st", "web", "index.html"))
    d = json.loads(read("plc_st", "samples", "spec_examples.json"))
    t += "\n" + "\n".join(x["name"] for x in d["requirements"] + d["specs"])
    return t, t.replace(" ", "")


def in_ui(label, ui):
    t, t0 = ui
    return label in t or label.replace(" ", "") in t0


def quiet(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*a)


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    assert head[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", head[16:24])


class ManualToc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.md = read("docs", "user_manual.md")

    def test_toc_is_generated_and_up_to_date(self):
        self.assertEqual(manual_toc.current_toc(self.md), manual_toc.build_toc(self.md),
                         "目錄過時:python tools/manual_toc.py --write")
        self.assertEqual(quiet(manual_toc.main, ["--manual", os.path.join(ROOT, "docs", "user_manual.md")]), 0)

    def test_toc_lists_every_chapter_and_section(self):
        toc = manual_toc.current_toc(self.md)
        heads = manual_toc.headings(self.md)
        self.assertGreaterEqual(len(heads), 55)
        links = re.findall(r"\]\(#([^)]+)\)", toc)
        self.assertEqual(links, [manual_toc.slug(t) for _, t in heads])       # 每個標題一次、依順序
        for want in ("21-功能索引依功能找章節", "76-類比模組換算原始值--工程值斷線與超量程", "105-位址依機架匯出與實機對照表",
                     "155-指令列對照", "165-機架模擬與匯出", "183-快捷鍵"):
            self.assertIn(want, links)
        # 10 章以後的子清單縮排 4 格,才會巢狀在該章底下
        self.assertRegex(toc, r"\n10\. \[[^\n]+\n    - \[10\.1 ")
        self.assertRegex(toc, r"(?m)^1\. \[[^\n]+\n   - \[1\.1 ")

    def test_toc_tool_rewrites_stale_toc(self):
        import tempfile
        stale = self.md.replace("### 2.1 功能索引(依功能找章節)", "### 2.1 功能索引")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "m.md")
            with open(p, "w", encoding="utf-8") as f:
                f.write(stale)
            self.assertEqual(quiet(manual_toc.main, ["--manual", p]), 1)
            self.assertEqual(quiet(manual_toc.main, ["--manual", p, "--write"]), 0)
            self.assertEqual(quiet(manual_toc.main, ["--manual", p]), 0)
            with open(p, encoding="utf-8") as f:
                new = f.read()
        self.assertIn("[2.1 功能索引](#21-功能索引)", new)
        self.assertIn("\n\n---\n", new[new.index("## 目錄"):][:6000])     # 目錄與分隔線之間保留空行

    def test_all_internal_anchors_resolve(self):
        heads = manual_toc.anchors(self.md)
        links = re.findall(r"\]\(#([^)]+)\)", self.md)
        self.assertGreaterEqual(len(links), 150)
        for a in set(links):
            with self.subTest(a):
                self.assertIn(a, heads)

    def test_header_version_and_audit_date(self):
        head = self.md[:600]
        self.assertIn(f"適用版本:{plc_st.__version__}", head)      # F2 改版本時手冊要一起改
        self.assertIn("逐節稽核:2026-12-18", head)
        self.assertIn("[2.1 功能索引](#21-功能索引依功能找章節)", head)


class InterfaceOverview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.md = read("docs", "user_manual.md")
        cls.sec = section(cls.md, "2. 介面總覽")
        cls.idx = section(cls.md, "2.1 功能索引")
        cls.ui = ui_text()

    def test_regions_table_and_screenshot(self):
        self.assertIn("](screenshots/f1b/01_overview_annotated.png)", self.sec)
        regions = [r[0] for r in table_rows(self.sec.split("**各頁籤的卡片**")[0])]
        self.assertEqual(regions, ["①", "②", "③", "④", "⑤", "⑥"])
        self.assertIn("點「檢查」打開下方的問題清單", self.sec)         # 檢查膠囊開問題抽屜,不是切頁籤
        self.assertIn("`Alt`+`0`~`6`", self.sec)
        self.assertNotIn("點一下跳到對應頁籤", self.sec)

    def test_tab_cards_table(self):
        part = self.sec.split("**各頁籤的卡片**")[1].split("### 2.1")[0]
        tabs = [r[0] for r in table_rows(part)]
        self.assertEqual(tabs, ["**規格**", "**產生**", "**模擬**", "**測試**", "**匯出**", "**文件**", "**設定**"])   # E16:規格是第一個頁籤
        for card in ("客戶需求 → 控制規格", "規劃摘要", "待確認問題", "完整度", "規格內容", "簽核", "用規格產生", "需求輸入", "LLM 產生", "產生流程", "虛擬 PLC", "機架(S7-1200)", "波形", "情境測試", "CASE 狀態覆蓋率",
                     "RAG 文件庫", "檢索測試", "試用:依範例 SOP 產生程式", "LLM 設定", "介面記憶", "關於"):
            with self.subTest(card):
                self.assertIn(card, part)
                self.assertTrue(in_ui(card, self.ui), card)

    def test_quoted_ui_text_in_section_2_exists(self):
        labels = quoted(self.sec)
        self.assertGreaterEqual(len(labels), 25)
        for q in labels:
            for part in q.split(" / "):          # 「單一程式 / 多 POU 工作區」= 兩個按鈕
                with self.subTest(part):
                    self.assertTrue(in_ui(part, self.ui), part)

    def test_feature_index_covers_stage_e(self):
        rows = table_rows(self.idx)
        self.assertGreaterEqual(len(rows), 24)
        feats = " ".join(r[0] for r in rows)
        for n in range(1, 18):
            self.assertRegex(feats, rf"\bE{n}\b", f"E{n}")
        for h in ("H0", "H1", "H2", "H3", "H4", "H5"):
            self.assertIn(h, feats)

    def test_feature_index_links_and_commands(self):
        heads = manual_toc.anchors(self.md)
        ncmd = 0
        for feat, where, cli, links in table_rows(self.idx):
            with self.subTest(feat):
                anchors = re.findall(r"\]\(#([^)]+)\)", links)
                self.assertTrue(anchors, feat)
                for a in anchors:
                    self.assertIn(a, heads)
                for cmd in re.findall(r"`(plc-st [^`]+)`", cli):
                    self.assertIsNone(cli_ok(cmd))
                    ncmd += 1
                if cli != "—":
                    self.assertIn("plc-st", cli)
                for q in quoted(where):
                    self.assertTrue(in_ui(q, self.ui), q)
        self.assertGreaterEqual(ncmd, 30)

    def test_cli_checker_rejects_bad_commands(self):
        self.assertIsNone(cli_ok("plc-st hw sheet"))
        self.assertIsNone(cli_ok("plc-st tags --format --rack"))
        self.assertIsNotNone(cli_ok("plc-st hw nosuch"))
        self.assertIsNotNone(cli_ok("plc-st test --no-such-flag"))
        self.assertIsNotNone(cli_ok("plc-st nosuch"))


class ManualUiLabels(unittest.TestCase):
    """手冊中以「**粗體**」引用的按鈕 / 標籤 / 卡片名稱都在 Web UI 裡(動態組成的計數文字除外)。"""
    DYNAMIC = {"rockwell 平台規則 9 條", "已綁定 52 / 62", "已綁定 7 / 45 · ⚠ 4"}

    def test_bold_quoted_labels_exist_in_ui(self):
        md, ui = read("docs", "user_manual.md"), ui_text()
        labels = set(re.findall(r"「\*\*([^」*]+)\*\*」", md))
        self.assertGreaterEqual(len(labels), 30)
        self.assertLessEqual(self.DYNAMIC, labels)       # 動態文字仍在手冊裡(否則從清單移除)
        for lb in sorted(labels - self.DYNAMIC):
            with self.subTest(lb):
                self.assertTrue(in_ui(lb, ui), lb)

    def test_audit_fixes(self):
        md, (ui, _) = read("docs", "user_manual.md"), ui_text()
        # I/O 面板的待寫入是琥珀色外框(.pend),沒有「待套用」字樣
        self.assertNotIn("「待套用」", md)
        self.assertNotIn("待套用", ui)
        self.assertIn("**琥珀色外框**標示為待寫入", md)
        self.assertIn(".sw.pend{box-shadow", ui)
        # 非安全等級提示的全名
        self.assertIn("「⚠ 非安全等級(Non-Safety-Rated)控制邏輯」", md)
        self.assertIn("非安全等級(Non-Safety-Rated)控制邏輯", ui)
        # 假設檢核卡右上角:「n / 總數 已確認」
        self.assertIn("「n / 總數 已確認」", md)
        self.assertNotIn("已確認 n / 總數", md)
        self.assertIn("${n-left} / ${n} 已確認", ui)
        # 「清除記憶」在「介面記憶」卡片裡;手冊寫法一致
        self.assertNotIn("設定 → 清除介面記憶", md)
        self.assertNotIn("「設定 → 清除記憶」", md)
        self.assertEqual(md.count("設定 → 介面記憶 → 清除記憶"), 3)


class Screenshots(unittest.TestCase):
    D2 = ["01_requirement_tags", "02_llm_settings", "03_generate_timeline", "04_check_profile", "05_sim_io", "06_sim_wave",
          "07_test_pass", "08_test_fail_interlock", "09_generate_with_scenario", "10_export_cards", "11_tag_export", "12_rag"]

    def test_d2_screenshots_sizes(self):
        for n in self.D2:          # 1440×900 @2x(tests/ui_d2.js)
            with self.subTest(n):
                self.assertEqual(png_size(os.path.join(ROOT, "docs", "screenshots", "D2", n + ".png")), (2880, 1800))
        w, h = png_size(os.path.join(ROOT, "docs", "screenshots", "D2", "13_mobile_test.png"))
        self.assertLess(w, h)

    def test_f1b_screenshots_exist_and_used(self):
        md, readme = read("docs", "user_manual.md"), read("README.md")
        self.assertEqual(png_size(os.path.join(ROOT, "docs", "screenshots", "f1b", "01_overview_annotated.png")), (2880, 1800))
        self.assertEqual(png_size(os.path.join(ROOT, "docs", "screenshots", "f1b", "02_dual_sim_test.png")), (3840, 2160))
        self.assertIn("](screenshots/f1b/01_overview_annotated.png)", md)
        self.assertIn("](screenshots/f1b/02_dual_sim_test.png)", md)
        self.assertIn("(docs/screenshots/f1b/01_overview_annotated.png)", readme)
        self.assertIn("(docs/screenshots/f1b/02_dual_sim_test.png)", readme)

    def test_readme_images_exist(self):
        readme = read("README.md")
        imgs = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", readme)
        self.assertGreaterEqual(len(imgs), 15)
        for p in imgs:
            if p.startswith("http"):
                continue                     # CI 徽章
            with self.subTest(p):
                self.assertTrue(os.path.isfile(os.path.join(ROOT, p)), p)
        # 舊版(UI7 / UI8,2026-11)的整頁截圖已換成目前的介面
        for old in ("ui7/desktop_1920.png", "ui7/mobile_390_jump.png", "ui8/01_dual_sim_test.png"):
            self.assertNotIn(old, readme)
        # 首圖在第一個章節之前
        self.assertLess(readme.index("f1b/02_dual_sim_test.png"), readme.index("## 目標功能"))


class Readme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.readme = read("README.md")
        cls.md = read("docs", "user_manual.md")

    def test_status_is_a_short_summary(self):
        st = section(self.readme, "目前狀態")
        lines = [ln for ln in st.strip().splitlines() if ln.strip()]
        self.assertLessEqual(len(lines), 16, "「目前狀態」只放摘要,功能列在「功能一覽」")
        self.assertIn("經使用者確認後", st)
        self.assertIn("59 項待驗證項目", st)
        self.assertIn("尚未驗證", st)
        self.assertNotIn("H0 模組正視圖模型庫完成", st)      # 舊的逐項長段落已移除

    def test_feature_table(self):
        tb = section(self.readme, "功能一覽")
        rows = table_rows(tb)
        self.assertGreaterEqual(len(rows), 18)
        feats = " ".join(r[0] for r in rows)
        for n in range(1, 18):
            self.assertRegex(feats, rf"\bE{n}\b", f"E{n}")
        heads = manual_toc.anchors(self.md)
        for feat, desc, cli, links in rows:
            with self.subTest(feat):
                anchors = re.findall(r"\]\(docs/user_manual\.md#([^)]+)\)", links)
                self.assertTrue(anchors)
                for a in anchors:
                    self.assertIn(a, heads)
                for cmd in re.findall(r"`(plc-st [^`]+)`", cli):
                    self.assertIsNone(cli_ok(cmd))

    def test_all_readme_links_to_manual_resolve(self):
        heads = manual_toc.anchors(self.md)
        links = re.findall(r"docs/user_manual\.md#([^)\s]+)\)", self.readme)
        self.assertGreaterEqual(len(links), 20)
        for a in links:
            self.assertIn(a, heads)
        own = manual_toc.anchors(self.readme)
        for a in re.findall(r"\]\(#([^)]+)\)", self.readme):
            self.assertIn(a, own)


if __name__ == "__main__":
    unittest.main()
