"""E8b:產生 plc_st/samples/ 內隨套件安裝的 Web UI 範例(由 examples/ 的原始檔組成,不手動維護第二份)。

  python tools/build_samples.py           # 重新產生
  python tools/build_samples.py --check   # 只比對(不一致 exit 1;tests/test_e8b.py 也會比對)

workspace_tank.json:examples/workspace/ 的儲槽轉送站(多 POU 工作區)。每個 POU 同時帶既有程式碼
(tank_ws.json 的 file)與 LLM 需求文字(tank_llm.json 的 requirement):UI 載入後預設「使用既有程式碼」只驗證
(不需 LLM、離線可跑),把 POU 改成「由 LLM 產生」即可用同一份需求試 LLM。

sop_docs.json(E9 U3b):「文件」頁「載入範例廠內 SOP」。examples/docs/sop/*.md 兩份自行撰寫的虛構廠內文件
(程式撰寫規範、二號輸送線啟停 SOP)+ 範例查詢 + 「試用 RAG 產生」用的需求 / 點位表 / 情境
(examples/sop_conveyor.req.txt / .csv / .scenario.json;參考解 examples/sop_conveyor.st 由 tests/test_e9.py 驗證)。

workspace_lift4.json(E12b):examples/multiaxis/ 的四柱同步升降平台(大型多軸綜合範例,多 POU 工作區)。三個 POU 只帶既有
程式碼與情境(lift4_ws.json;沒有 LLM 需求版),另附 S7-1200 原型機架組態 rack.json 與 52 點點位表 lift4.csv:UI 載入時一併
套用到「模擬」頁機架卡片與「產生」頁點位表,合併後即可在機架上回放。

workspace_geothermal.json(E17):examples/geothermal/ 的小型地熱輔機(四個 FB + 自動接線主程式),另附控制規格、機架與點位表:
UI 載入時一併帶到「規格」「模擬」「產生」頁,逐一驗證時規格的互鎖與常數都會核對。

spec_examples.json(E16、E17):「規格」頁的範例需求(examples/spec/cooling_loop.req.txt、examples/geothermal/request.txt)與範例控制規格
(examples/spec/ 三份題庫改寫;examples/geothermal/ 的 AI 草稿與定稿)。

rack_s7_1200.json(E11 H3):「模擬」頁機架卡片的「載入示範機架」與「試用:液位槽範例」。examples/rack/ 的示範機架組態
(CPU 1214C + SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / SM 1232 AQ2)、液位槽點位表與程式(tests/test_e11_h2.py 驗證
0 個 hw: 警告)。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st.workspace import load_workspace  # noqa: E402

OUT = os.path.join(ROOT, "plc_st", "samples", "workspace_tank.json")
LIFT4_OUT = os.path.join(ROOT, "plc_st", "samples", "workspace_lift4.json")
LIFT4_DIR = os.path.join(ROOT, "examples", "multiaxis")
GEO_OUT = os.path.join(ROOT, "plc_st", "samples", "workspace_geothermal.json")
GEO_DIR = os.path.join(ROOT, "examples", "geothermal")
SOP_OUT = os.path.join(ROOT, "plc_st", "samples", "sop_docs.json")
RACK_OUT = os.path.join(ROOT, "plc_st", "samples", "rack_s7_1200.json")
RACK_DIR = os.path.join(ROOT, "examples", "rack")
RACK_DESC = ("液位槽進料控制(examples/rack/):示範機架 CPU 1214C DC/DC/DC + SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / "
             "SM 1232 AQ2,點位表 13 點(數位輸入 6、數位輸出 3、類比 3)與依點位表宣告 AT 位址的程式;位址為 TIA Portal "
             "預設配置(插槽 3–5 與類比模組為推定,待實機 HV-S11)。")
SOP_DIR = os.path.join(ROOT, "examples", "docs", "sop")
# (檔名, RAG 來源名稱):來源名稱會出現在檢索結果與送給 LLM 的片段標頭
SOP_DOCS = [("sop_plc01_coding.md", "SOP-PLC-01_程式撰寫規範.md"),
            ("sop_cv02_conveyor.md", "SOP-CV-02_二號輸送線啟停.md")]
# 範例查詢(「檢索測試」晶片)。tests/test_e9.py 確認每一句以 TF-IDF 檢索的第一名片段含 phrase
# (有 source 時也必須是該文件);兩份文件都有寫的規定(急停後不自動再啟動)不限定文件
SOP_QUERIES = [
    {"q": "急停解除後可以自動再啟動嗎?", "phrase": "自動再啟動"},
    {"q": "輸送帶啟動順序與間隔時間", "phrase": "下游先啟動", "source": "SOP-CV-02_二號輸送線啟停.md"},
    {"q": "計時器可以寫在 CASE 分支裡嗎?", "phrase": "分支外呼叫一次", "source": "SOP-PLC-01_程式撰寫規範.md"},
    {"q": "警報保持與復歸怎麼寫", "phrase": "栓鎖保持", "source": "SOP-PLC-01_程式撰寫規範.md"},
    {"q": "堵料光電遮斷多久要停機?", "phrase": "連續遮斷", "source": "SOP-CV-02_二號輸送線啟停.md"},
    {"q": "4-20mA 類比訊號斷線偵測", "phrase": "NAMUR", "source": "SOP-PLC-01_程式撰寫規範.md"},
]
SOP_DESC = ("虛構「範例工廠」的兩份廠內文件(專案自行撰寫,不對應任何真實工廠):SOP-PLC-01 程式撰寫規範"
            "(命名、急停與安全輸入、計時器寫法、警報保持、狀態機、4–20 mA)、SOP-CV-02 二號輸送線啟停作業標準"
            "(啟動預警 3 s、下游先啟動、上游先停、急停 / 過載 / 堵料)。離線 TF-IDF 即可檢索。")
LIFT4_DESC = ("四柱同步升降平台(examples/multiaxis/,自行撰寫的匿名設備):TYPE E_AxisState / E_Seq、單一立柱軸 "
              "FUNCTION_BLOCK FB_Axis(鎖銷 + 伺服 + 保持煞車 + 上下極限;單元情境 14 步、5 條設備回授)、主程式 PROGRAM Lift4"
              "(ax : ARRAY[1..4] OF FB_Axis;整合情境 38 步、21 條設備回授、8 條逐週期不變式、兩段 2.5 h 長時程)。"
              "另附 S7-1200 原型機架(CPU 1214C DC/DC/DC + SM 1221 DI16 + SM 1222 DQ16 + SM 1231 AI4)與 52 點點位表,"
              "載入時一併套用;三個 POU 都是既有程式碼(只驗證,不需 LLM)。")
GEO_DESC = ("小型地熱發電示範機組輔機控制(examples/geothermal/,自行撰寫的匿名設備):從客戶需求、AI 草稿、工程師回答到簽核規格,"
            "再到四個 FUNCTION_BLOCK(汽水分離器、起停順序、循環水泵一用一備、冷卻水塔;單元情境共 103 步)與依規格自動產生的接線主程式"
            "(整合情境 64 步、模擬 8 小時)。附控制規格、S7-1200 機架(CPU 1214C + SM 1221 DI16 + SM 1231 AI4)與 24 點點位表,載入時一併套用;"
            "五個 POU 都是既有程式碼(只驗證,不需 LLM)。")
DESC = ("儲槽轉送站(examples/workspace/):TYPE E_Tank、電動閥 FUNCTION_BLOCK FB_Valve(單元情境 8 步)、"
        "主程式 PROGRAM Main(整合情境 6 步,含 4 條設備回授規則)。每個 POU 都附既有程式碼與 LLM 需求:"
        "預設「使用既有程式碼」只驗證(不需 LLM),改成「由 LLM 產生」即可用同一份需求試 LLM。")


def build():
    ws_dir = os.path.join(ROOT, "examples", "workspace")
    spec, given = load_workspace(os.path.join(ws_dir, "tank_ws.json"))
    _, llm = load_workspace(os.path.join(ws_dir, "tank_llm.json"))
    reqs = {p["name"]: p.get("requirement") for p in llm}
    pous = []
    for p in given:
        item = {"kind": p["kind"], "name": p["name"], "code": p["code"]}
        if reqs.get(p["name"]):
            item["requirement"] = reqs[p["name"]]
        if p.get("scenario"):
            item["scenario"] = p["scenario"]
        pous.append(item)
    return {"id": "tank", "name": "儲槽轉送站", "description": DESC, "profile": spec.get("profile", "iec"),
            "max_rounds": spec.get("max_rounds", 3), "pous": pous}


def build_lift4():
    """E12b:四柱同步升降平台工作區 + 機架組態 + 點位表(UI「載入範例」選單的第二個範例)。"""
    spec, given = load_workspace(os.path.join(LIFT4_DIR, "lift4_ws.json"))
    pous = []
    for p in given:
        item = {"kind": p["kind"], "name": p["name"], "code": p["code"]}
        if p.get("scenario"):
            item["scenario"] = p["scenario"]
        pous.append(item)
    return {"id": "lift4", "name": "四柱同步升降平台", "description": LIFT4_DESC, "profile": spec.get("profile", "iec"),
            "max_rounds": spec.get("max_rounds", 3), "pous": pous,
            "rack": json.loads(_read(os.path.join(LIFT4_DIR, "rack.json"))),
            "tags_csv": _read(os.path.join(LIFT4_DIR, "lift4.csv")),
            "files": ["examples/multiaxis/lift4_ws.json", "examples/multiaxis/rack.json", "examples/multiaxis/lift4.csv"]}


def build_geothermal():
    """E17:小型地熱輔機 —— 工作區 + 控制規格 + 機架 + 點位表(UI「載入範例」選單的第三個範例)。"""
    spec, given = load_workspace(os.path.join(GEO_DIR, "geothermal_ws.json"))
    pous = []
    for p in given:
        item = {"kind": p["kind"], "name": p["name"], "code": p["code"], "scenario": p["scenario"]}
        if p.get("unit"):
            item["unit"] = p["unit"]
        pous.append(item)
    return {"id": "geothermal", "name": "小型地熱輔機(依控制規格)", "description": GEO_DESC, "profile": spec["profile"], "max_rounds": spec.get("max_rounds", 3),
            "pous": pous, "rack": json.loads(_read(os.path.join(GEO_DIR, "rack.json"))), "tags_csv": _read(os.path.join(GEO_DIR, "geothermal.csv")),
            "spec": json.loads(_read(os.path.join(GEO_DIR, "03_final.spec.json"))),
            "files": ["examples/geothermal/geothermal_ws.json", "examples/geothermal/03_final.spec.json", "examples/geothermal/rack.json", "examples/geothermal/geothermal.csv"]}


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def build_sop():
    docs = [{"name": name, "file": f"examples/docs/sop/{fn}", "text": _read(os.path.join(SOP_DIR, fn))}
            for fn, name in SOP_DOCS]
    demo = {"name": "二號輸送線啟停(依 SOP 產生)",
            "requirement": _read(os.path.join(ROOT, "examples", "sop_conveyor.req.txt")).strip(),
            "tags_csv": _read(os.path.join(ROOT, "examples", "sop_conveyor.csv")),
            "scenario": json.loads(_read(os.path.join(ROOT, "examples", "sop_conveyor.scenario.json"))),
            "reference": "examples/sop_conveyor.st"}
    return {"name": "範例廠內 SOP(虛構)", "description": SOP_DESC, "docs": docs,
            "queries": [x["q"] for x in SOP_QUERIES], "demo": demo}


def build_rack():
    rack = json.loads(_read(os.path.join(RACK_DIR, "s7_1200_demo.json")))
    return {"name": "液位槽進料控制(S7-1200 示範機架)", "description": RACK_DESC, "profile": "siemens-s7-1200",
            "rack": rack, "tags_csv": _read(os.path.join(RACK_DIR, "tank_s7_1200.csv")),
            "code": _read(os.path.join(RACK_DIR, "tank_s7_1200.st")),
            "files": ["examples/rack/s7_1200_demo.json", "examples/rack/tank_s7_1200.csv", "examples/rack/tank_s7_1200.st"]}


# 隨套件安裝的範例:(輸出檔, 產生函式)
SPEC_OUT = os.path.join(ROOT, "plc_st", "samples", "spec_examples.json")
# (id, 檔案, 選單名稱)
SPEC_FILES = [("water_tank", "examples/spec/water_tank.spec.json", "水塔供水(9 點、互鎖 3、安全功能 2)"),
              ("fwd_rev", "examples/spec/fwd_rev.spec.json", "捲揚馬達正逆轉"),
              ("star_delta", "examples/spec/star_delta.spec.json", "星-三角降壓啟動"),
              ("geothermal_draft", "examples/geothermal/01_draft.spec.json", "小型地熱輔機:AI 草稿(37 題待回答)"),
              ("geothermal", "examples/geothermal/03_final.spec.json", "小型地熱輔機:定稿(4 單元、已簽核)")]
SPEC_REQS = [("cooling_loop", "examples/spec/cooling_loop.req.txt", "冷卻水循環系統(自行撰寫的匿名需求)"),
             ("geothermal", "examples/geothermal/request.txt", "小型地熱發電示範機組輔機(自行撰寫的匿名需求)")]


def build_spec():
    """E16 / E17:「規格」頁「載入範例需求」與「載入範例規格」。requirement = 第一份範例需求(E16a 的欄位,保留相容)。"""
    reqs = [{"id": i, "name": n, "file": fn, "text": _read(os.path.join(ROOT, fn)).strip() + "\n"} for i, fn, n in SPEC_REQS]
    return {"requirement": {k: v for k, v in reqs[0].items() if k != "id"}, "requirements": reqs,
            "specs": [{"id": i, "name": n, "file": fn, "spec": json.loads(_read(os.path.join(ROOT, fn)))} for i, fn, n in SPEC_FILES]}


TARGETS = [(OUT, lambda: build()), (LIFT4_OUT, lambda: build_lift4()), (GEO_OUT, lambda: build_geothermal()), (SOP_OUT, lambda: build_sop()),
           (RACK_OUT, lambda: build_rack()), (SPEC_OUT, lambda: build_spec())]


def render(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    bad = 0
    for out, make in TARGETS:
        text = render(make())
        rel = os.path.relpath(out, ROOT)
        cur = None
        if os.path.exists(out):
            with open(out, encoding="utf-8") as f:
                cur = f.read()
        if "--check" in argv:
            if cur != text:
                print(f"{rel} 與 examples/ 的原始檔不一致,請執行 python tools/build_samples.py", file=sys.stderr)
                bad += 1
            else:
                print(f"{rel} 一致")
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"已寫入 {rel}({len(text)} 字元)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
