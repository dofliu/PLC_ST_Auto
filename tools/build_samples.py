"""E8b:產生 plc_st/samples/ 內隨套件安裝的 Web UI 範例(由 examples/ 的原始檔組成,不手動維護第二份)。

  python tools/build_samples.py           # 重新產生
  python tools/build_samples.py --check   # 只比對(不一致 exit 1;tests/test_e8b.py 也會比對)

workspace_tank.json:examples/workspace/ 的儲槽轉送站(多 POU 工作區)。每個 POU 同時帶既有程式碼
(tank_ws.json 的 file)與 LLM 需求文字(tank_llm.json 的 requirement):UI 載入後預設「使用既有程式碼」只驗證
(不需 LLM、離線可跑),把 POU 改成「由 LLM 產生」即可用同一份需求試 LLM。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st.workspace import load_workspace  # noqa: E402

OUT = os.path.join(ROOT, "plc_st", "samples", "workspace_tank.json")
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
    return {"name": "儲槽轉送站", "description": DESC, "profile": spec.get("profile", "iec"),
            "max_rounds": spec.get("max_rounds", 3), "pous": pous}


def render(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    text = render(build())
    cur = None
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            cur = f.read()
    if "--check" in argv:
        if cur != text:
            print(f"{os.path.relpath(OUT, ROOT)} 與 examples/workspace/ 不一致,請執行 python tools/build_samples.py",
                  file=sys.stderr)
            return 1
        print(f"{os.path.relpath(OUT, ROOT)} 一致")
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"已寫入 {os.path.relpath(OUT, ROOT)}({len(text)} 字元)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
