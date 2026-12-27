"""E9:U6 波形訊號篩選 / 釘選(前端,由 tests/ui_e9.js 驗證)+ U3b「文件」頁一鍵載入範例廠內 SOP。

- 範例檔 `plc_st/samples/sop_docs.json` 隨套件安裝,由 `tools/build_samples.py` 從 `examples/docs/sop/*.md`、
  `examples/sop_conveyor.{req.txt,csv,scenario.json}` 產生(兩者必須一致)。
- SOP 是自行撰寫的虛構文件,但內容要「真的對」:文件內每段 ST 範例通過 check(含工控安全 lint)0 錯 0 警告;
  依 SOP 撰寫的參考解 `examples/sop_conveyor.st` 通過點位表一致性、check、黑箱情境(只用點位表上的 I/O)與 CASE 100%;
  情境確實檢查 SOP 的規定(7 個違反 SOP 的變異解全部被抓到)。
- 範例查詢的 TF-IDF 檢索第一名是對的段落;試用需求只寫「依 SOP…」,RAG 取回的片段涵蓋 SOP-CV-02 的時間與異常規定。
- API:`GET /api/rag/status`(已索引文件清單)、`GET /api/rag/sample`(說明,不改索引)、`POST /api/rag/sample`
  (加入索引,重複按不重複加入)、`/api/rag/add`、`/api/rag/clear` 回傳文件清單;CLI `plc-st index --sample`。"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from plc_st import cli
from plc_st.benchmark import points_mismatch
from plc_st.checker import check
from plc_st.rag import SAMPLE_SOP, VectorStore, sample_sop
from plc_st.scenario import run_scenario_full
from plc_st.tags import parse_tags
from plc_st.web import INDEX_HTML, State, handle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_samples  # noqa: E402


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


REF = _read("examples", "sop_conveyor.st")
SCN = _read("examples", "sop_conveyor.scenario.json")
CSV = _read("examples", "sop_conveyor.csv")
DOCS = {fn: _read("examples", "docs", "sop", fn) for fn, _ in build_samples.SOP_DOCS}

# SOP 內的 ST 範例是片段:包進一支宣告了片段用到的所有變數的程式後檢查
SNIPPET_HDR = """TYPE E_LineState : (IDLE := 0, STARTING := 10, RUNNING := 20, ALARM := 90); END_TYPE
PROGRAM SopSnippet
VAR_INPUT
    I_StartPB : BOOL; I_StopOk : BOOL; I_EStopOk : BOOL; I_ResetPB : BOOL; I_M1OlOk : BOOL; AI_LevelmA : REAL;
END_VAR
VAR_OUTPUT
    Q_Motor1 : BOOL; Q_AlarmLamp : BOOL;
END_VAR
VAR
    state : E_LineState; prevState : E_LineState; runReq : BOOL; alarmActive : BOOL; faultNow : BOOL; blink : BOOL;
    wireBreak : BOOL; levelPct : REAL; rtStartPB : R_TRIG; rtResetPB : R_TRIG; tmrStep : TON; tmrBlink : TON;
END_VAR
"""


def fails(src, scn=SCN):
    """情境失敗的步驟名稱(含不變式違反)。"""
    res = run_scenario_full(src, scn)
    return [s["step"] for s in res["steps"] if not s["passed"]]


def sample_store():
    st = VectorStore()
    for d in sample_sop()["docs"]:
        st.add_text(d["name"], d["text"], reindex=False)
    st.reindex()
    return st


class SampleBundle(unittest.TestCase):
    def test_bundle_matches_examples(self):
        """plc_st/samples/sop_docs.json 由 examples/ 的原始檔產生(不手動維護第二份);--check 兩個範例都一致。"""
        self.assertEqual(_read("plc_st", "samples", "sop_docs.json"), build_samples.render(build_samples.build_sop()),
                         "plc_st/samples/sop_docs.json 與 examples/ 不一致:執行 python tools/build_samples.py")
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_samples.py"), "--check"],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("sop_docs.json 一致", out.stdout)
        self.assertEqual(os.path.normpath(SAMPLE_SOP), os.path.join(ROOT, "plc_st", "samples", "sop_docs.json"))
        self.assertIn('"samples/*.json"', _read("pyproject.toml"))  # 隨套件安裝

    def test_bundle_content(self):
        s = sample_sop()
        self.assertEqual([d["name"] for d in s["docs"]], ["SOP-PLC-01_程式撰寫規範.md", "SOP-CV-02_二號輸送線啟停.md"])
        self.assertEqual([d["text"] for d in s["docs"]], list(DOCS.values()))
        self.assertEqual(s["queries"], [q["q"] for q in build_samples.SOP_QUERIES])
        demo = s["demo"]
        self.assertEqual(demo["tags_csv"], CSV)
        self.assertEqual(demo["scenario"], json.loads(SCN))
        self.assertIn("SOP-CV-02", demo["requirement"])
        for t in DOCS.values():  # 虛構聲明:repo 公開,不放真實工廠資料
            self.assertIn("虛構範例", t.splitlines()[0])
            self.assertIn("不對應任何真實工廠", t)

    def test_chunks_align_with_sections(self):
        """每一節是一個段落(標題與內容之間沒有空行):切塊後每個片段都從標題開始、不超過 800 字,檢索結果不會只拿到半節。"""
        for fn, t in DOCS.items():
            st = VectorStore()
            st.add_text(fn, t)
            self.assertGreaterEqual(len(st.docs), 3, fn)
            for d in st.docs:
                self.assertTrue(d["text"].startswith("#"), f"{fn}: 片段不是從標題開始:{d['text'][:40]!r}")
                self.assertLessEqual(len(d["text"]), 800)


class SopContent(unittest.TestCase):
    def test_snippets_pass_check(self):
        """SOP 內每段 ST 範例(包進宣告後)check 0 錯 0 警告,含工控安全 lint(U11–U13);寫錯的範例會被 LLM 照抄。"""
        n = 0
        for fn, t in DOCS.items():
            for block in re.findall(r"```st\n(.*?)```", t, re.S):
                n += 1
                # 片段只是程式的一部分:用到的變數可能在別的片段才寫入(第 4 節讀 alarmActive,第 6 節才指派)→ 不算「從未寫入」(QA1)
                issues = [i for i in check(SNIPPET_HDR + block + "END_PROGRAM\n", "iec") if "ever writes it" not in i.msg]
                self.assertEqual([str(i) for i in issues], [], f"{fn}:\n{block}")
        self.assertEqual(n, 4)

    def test_reference_solution(self):
        """依 SOP 撰寫的參考解:點位表一致、check 0 問題(iec)、S7-1200 沒有 error、情境 PASS 且 CASE 100%。"""
        self.assertEqual(points_mismatch(REF, CSV), [])
        self.assertEqual([str(i) for i in check(REF, "iec")], [])
        self.assertEqual([str(i) for i in check(REF, "siemens-s7-1200") if i.severity == "error"], [])
        res = run_scenario_full(REF, SCN)
        self.assertEqual([s["step"] for s in res["steps"] if not s["passed"]], [])
        self.assertEqual(len(res["steps"]), 27)
        self.assertEqual((res["coverage"]["covered"], res["coverage"]["total"]), (8, 8))

    def test_scenario_is_black_box(self):
        """情境只用點位表上的名稱(不依賴參考解的內部變數或狀態名稱),才能拿來驗證 LLM 依 SOP 產生的程式。"""
        names = {r["name"] for r in parse_tags(CSV)}
        spec = json.loads(SCN)
        used = set()
        for st in spec["steps"]:
            for k in ("set", "expect", "observe"):
                used |= set((st.get(k) or {}).keys())
        for inv in spec["invariants"]:
            used |= set(re.findall(r"[A-Za-z_]\w*", inv["expr"])) - {"AND", "OR", "NOT"}
        self.assertEqual(used - names, set())
        self.assertEqual(len(spec["invariants"]), 4)

    def test_scenario_catches_sop_violations(self):
        """違反 SOP 的寫法(每個是參考解的一處改動)全部被情境抓到。"""
        mutants = {
            "啟動順序顛倒(CV1 先啟動)": [("Q_CV1 := state = E_LineState#RUNNING;", "Q_CV1 := state = E_LineState#START_CV3 OR state = E_LineState#START_CV2 OR state = E_LineState#RUNNING;")],
            "沒有啟動預警": [("            state := E_LineState#PREWARN;", "            state := E_LineState#START_CV3;")],
            "啟動間隔 1 s(SOP 2 s)": [("    stepPT := T#2s;", "    stepPT := T#1s;")],
            "停止時全部一起停": [("            state := E_LineState#STOP_CV1;\n        END_IF;\n    E_LineState#STOP_CV1:", "            state := E_LineState#IDLE;\n        END_IF;\n    E_LineState#STOP_CV1:")],
            "警報不保持(急停解除後自動恢復)": [("ELSIF rtResetPB.Q AND NOT I_JamPE THEN", "ELSE")],
            "堵料光電仍遮斷就能復歸": [("ELSIF rtResetPB.Q AND NOT I_JamPE THEN", "ELSIF rtResetPB.Q THEN")],
            "堵料 3 s 就停機(SOP 5 s)": [("PT := T#5s", "PT := T#3s")],
        }
        for name, reps in mutants.items():
            src = REF
            for old, new in reps:
                self.assertEqual(src.count(old), 1, f"{name}: 找不到要改的地方 {old!r}")
                src = src.replace(old, new)
            self.assertNotEqual(fails(src), [], f"變異「{name}」沒有被情境抓到")


class Retrieval(unittest.TestCase):
    def test_sample_queries_top1(self):
        """每個範例查詢(UI 晶片)以 TF-IDF 檢索的第一名片段含對應規定。"""
        st = sample_store()
        self.assertEqual(len(st.docs), 8)
        for q in build_samples.SOP_QUERIES:
            hits = st.search(q["q"], 4)
            self.assertTrue(hits, q["q"])
            _, src, text = hits[0]
            self.assertIn(q["phrase"], text, f"{q['q']} → 第一名 {src}:{text[:60]!r}")
            if "source" in q:
                self.assertEqual(src, q["source"], q["q"])

    def test_demo_requirement_context(self):
        """試用需求沒寫任何時間與條件;RAG(top 4,同 Web 預設)取回的片段涵蓋 SOP-CV-02 的時間、順序與異常規定。"""
        req = sample_sop()["demo"]["requirement"]
        for kw in ("3 s", "2 s", "5 s", "下游先啟動", "上游先停"):
            self.assertNotIn(kw, req)
        ctx = "\n".join(sample_store().context(req, 4))
        for kw in ("3 s", "2 s", "5 s", "下游先啟動", "上游先停", "連續遮斷", "不自動再啟動", "光電恢復後才可復歸"):
            self.assertIn(kw, ctx)


class Api(unittest.TestCase):
    def setUp(self):
        self.state = State()

    def call(self, method, path, payload=None):
        return handle(method, path, payload or {}, self.state)

    def test_status_and_sample_info(self):
        st, j = self.call("GET", "/api/rag/status")
        self.assertEqual((st, j), (200, {"total": 0, "docs": [], "embedder": "tfidf"}))
        st, info = self.call("GET", "/api/rag/sample")
        self.assertEqual(st, 200)
        self.assertEqual([d["name"] for d in info["docs"]], ["SOP-PLC-01_程式撰寫規範.md", "SOP-CV-02_二號輸送線啟停.md"])
        self.assertTrue(all(d["chars"] > 1500 for d in info["docs"]))
        self.assertNotIn("text", info["docs"][0])
        self.assertEqual(len(info["queries"]), 6)
        self.assertEqual(len(info["demo"]["scenario"]["steps"]), 27)
        self.assertEqual(self.call("GET", "/api/rag/status")[1]["total"], 0)  # GET 不改索引

    def test_sample_load_idempotent(self):
        st, j = self.call("POST", "/api/rag/sample")
        self.assertEqual(st, 200)
        self.assertEqual(j["added"], [{"source": "SOP-PLC-01_程式撰寫規範.md", "chunks": 5},
                                      {"source": "SOP-CV-02_二號輸送線啟停.md", "chunks": 3}])
        self.assertEqual((j["total"], j["skipped"], j["embedder"]), (8, [], "tfidf"))
        self.assertEqual(j["queries"][0], "急停解除後可以自動再啟動嗎?")
        st, j2 = self.call("POST", "/api/rag/sample")
        self.assertEqual((j2["added"], len(j2["skipped"]), j2["total"]), ([], 2, 8))  # 再按一次不重複加入
        st, h = self.call("POST", "/api/rag/search", {"query": "堵料光電遮斷多久要停機?"})
        self.assertEqual(h["hits"][0]["source"], "SOP-CV-02_二號輸送線啟停.md")

    def test_add_and_clear_return_docs(self):
        self.call("POST", "/api/rag/sample")
        st, j = self.call("POST", "/api/rag/add", {"name": "ton.md", "text": "# TON\nTON 計時器 IN PT Q ET"})
        self.assertEqual(st, 200)
        self.assertEqual((j["chunks"], j["total"]), (1, 9))
        self.assertEqual([d["source"] for d in j["docs"]], ["SOP-PLC-01_程式撰寫規範.md", "SOP-CV-02_二號輸送線啟停.md", "ton.md"])
        st, j = self.call("POST", "/api/rag/clear")
        self.assertEqual(j, {"total": 0, "docs": [], "embedder": "tfidf"})

    def test_embedder_rules(self):
        """embedder 規則同 /api/rag/add:不同 embedder 的索引不可混;空索引換回 TF-IDF(原本留著前一次失敗的 dense embedder)。"""
        st, j = self.call("POST", "/api/rag/sample", {"embedder": "hash"})
        self.assertEqual((st, j["embedder"], j["total"]), (200, "hash", 8))
        self.assertEqual(self.call("POST", "/api/rag/search", {"query": "警報保持與復歸怎麼寫"})[0], 200)
        st, j = self.call("POST", "/api/rag/sample", {"embedder": "tfidf"})
        self.assertEqual(st, 400)
        self.assertIn("embedder 與現有索引不同", j["error"])
        self.call("POST", "/api/rag/clear")
        from plc_st.embed import make_embedder
        self.state.store = VectorStore(embedder=make_embedder("hash"))  # 空索引但 embedder 還在
        st, j = self.call("POST", "/api/rag/sample", {})
        self.assertEqual((st, j["embedder"]), (200, "tfidf"))
        self.assertIsNone(self.state.store.embedder)

    def test_failed_embedding_rolls_back(self):
        """embedding 服務失敗時不留下沒有向量的片段(既有缺陷:原本片段已加入、向量沒算,之後檢索結果對不上)。"""
        from unittest import mock

        class FailEmb:
            def spec(self):
                return {"name": "fail", "model": "x"}

            def embed(self, texts):
                raise RuntimeError("embedding service down")

        with mock.patch("plc_st.embed.make_embedder", lambda name, **kw: FailEmb()):
            st, j = self.call("POST", "/api/rag/sample", {"embedder": "fail"})
            self.assertEqual(st, 502)
            self.assertIn("embedding service down", j["error"])
            self.assertEqual(self.state.store.docs, [])
            st, j = self.call("POST", "/api/rag/add", {"name": "a.md", "text": "# A\nTON", "embedder": "fail"})
            self.assertEqual(st, 502)
            self.assertEqual(self.state.store.docs, [])
        st, j = self.call("POST", "/api/rag/sample", {})  # 之後改用 TF-IDF 正常加入
        self.assertEqual((st, j["total"], j["embedder"]), (200, 8, "tfidf"))

    def test_generate_uses_sample_passages(self):
        """載入範例後勾選 RAG 產生(mock provider 離線):依試用需求取回 4 個片段。"""
        self.call("POST", "/api/rag/sample")
        demo = sample_sop()["demo"]
        st, j = self.call("POST", "/api/generate", {"requirement": demo["requirement"], "tags_csv": demo["tags_csv"],
                                                    "provider": "mock", "use_rag": True, "max_rounds": 0})
        self.assertEqual(st, 200, j)
        self.assertEqual(j["rag_passages"], 4)

    def test_ui_elements(self):
        """UI 含 E9 元件(行為由 tests/ui_e9.js 在瀏覽器驗證)。"""
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        for needle in ('id="wsigbar"', 'id="wsigq"', 'data-wv="pin"', 'id="wsiglist"', "mem.get('wvsig'",
                       'id="ragsamplebtn"', 'id="ragdocs"', 'id="ragqs"', 'id="ragdemo"', "/api/rag/sample", "/api/rag/status"):
            self.assertIn(needle, html)


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli.main(list(args))
        return rc, out.getvalue(), err.getvalue()

    def test_index_sample(self):
        with tempfile.TemporaryDirectory() as d:
            idx = os.path.join(d, "sop.json")
            rc, out, _ = self.run_cli("index", "--sample", "-o", idx)
            self.assertEqual(rc, 0)
            self.assertIn("indexed 8 chunks", out)
            rc, out, _ = self.run_cli("search", idx, "4-20mA 類比訊號斷線偵測", "--top-k", "1")
            self.assertEqual(rc, 0)
            self.assertIn("SOP-PLC-01_程式撰寫規範.md", out)
            rc, out, _ = self.run_cli("index", os.path.join(ROOT, "examples", "docs", "ton_usage.md"), "--sample", "-o", idx)
            self.assertIn("indexed 9 chunks", out)
            rc, _, err = self.run_cli("index", "-o", idx)
            self.assertEqual(rc, 2)
            self.assertIn("--sample", err)


if __name__ == "__main__":
    unittest.main()
