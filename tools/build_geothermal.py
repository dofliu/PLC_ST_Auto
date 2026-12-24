"""E17:由「AI 草稿 + 工程師回答 + 人工整理」確定性重建 examples/geothermal/ 的定稿規格與衍生檔(不經 LLM)。

  python tools/build_geothermal.py           # 重新產生
  python tools/build_geothermal.py --check   # 只比對(不一致 exit 1;tests/test_e17.py 也會比對)

輸入(人或 LLM 寫的,不會被改寫):
  request.txt          客戶需求(自行撰寫的匿名範例)
  01_draft.spec.json   真實 LLM 的規格草稿(plc-st spec draft;產生條件見 README)
  02_answers.txt       示範工程師逐題回答
  03_edits.json        回答帶入後的人工整理(每一項附原因;在 Web UI 就是規格表格的操作)
  fb_*.st、*.unit.json、geothermal.scenario.json   參考解與情境
輸出:
  03_final.spec.json   定稿規格(完整度 100%、0 錯誤、已簽核)
  rack.json / geothermal.csv   建議機架(含類比工程值)/ 全部實體點位
  main.st              依規格自動產生的接線主程式(plc-st spec workspace 的主程式)
  geothermal.st        四個 FB + 主程式合併,檔頭附規格的極性與安全責任
"""
import argparse
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DIR = os.path.join(ROOT, "examples", "geothermal")
NAME, RACK_NAME = "geothermal", "小型地熱發電示範機組輔機控制(匿名示範)"      # tools/build_wastewater.py 以同一套流程重建另一個範例(改這幾個常數)
PROGRAM, SIGNER, DATE = "GeoAux", "示範工程師", "2026-12-23"
FBS = {"Separator": "fb_separator.st", "PlantMaster": "fb_plant_master.st", "CoolingWaterPumpSet": "fb_pump_set.st", "CoolingTower": "fb_cooling_tower.st"}


def read(name):
    with open(os.path.join(DIR, name), encoding="utf-8") as f:
        return f.read()


def _rename(unit, key, old, new):
    """點位改名,同單元的互鎖、安全功能、題目一起改(同 Web UI 表格的改名連動)。"""
    import re
    same = lambda x: str(x or "").strip().lower() == old.lower()  # noqa: E731
    sub = lambda t: re.sub(r"(?<![A-Za-z0-9_.#])" + re.escape(old) + r"(?![A-Za-z0-9_#])", new, str(t or ""))  # noqa: E731
    row = next(r for r in unit[key] if same(r.get("name")))
    row["name"] = new
    for it in unit["interlocks"]:
        it["expr"] = sub(it.get("expr"))
    for f in unit["safety_functions"]:
        f["io"] = [new if same(n) else n for n in f.get("io") or []]
    for q in unit["open_questions"]:
        if q.get("target") and same(q["target"].get("name")):
            q["target"]["name"] = new
        q["question"] = sub(q.get("question"))
    for s in unit["sequences"]:
        s["steps"] = [sub(x) for x in s.get("steps") or []]
    unit["functions"] = [sub(x) for x in unit.get("functions") or []]


def apply_edits(spec, edits):
    """依序套用 03_edits.json;找不到目標 → KeyError(編輯與草稿不同步)。回傳 rack_analog 設定(重新規劃機架後才套用)。"""
    analog = {}
    for n, e in enumerate(edits, 1):
        op = e["op"]
        u = next((x for x in spec["units"] if x["name"] == e.get("unit")), None)
        if e.get("unit") and u is None:
            raise KeyError(f"第 {n} 項:沒有單元 {e['unit']}")
        rows = u[e["list"]] if u and e.get("list") else None
        find = lambda: next((r for r in rows if r.get("name") == e["name"]), None)  # noqa: E731
        if op in ("rename", "set", "remove") and find() is None:
            raise KeyError(f"第 {n} 項:{e['unit']} 的 {e['list']} 沒有 {e['name']}")
        if op == "rename":
            _rename(u, e["list"], e["name"], e["to"])
            next(r for r in rows if r["name"] == e["to"]).update(e.get("fields") or {})
        elif op == "set":
            r = find()
            for k, v in e["fields"].items():
                if v is None:
                    r.pop(k, None)
                else:
                    if k == "name":                       # 互鎖 / 安全功能改名:題目的目標跟著改
                        for q in u["open_questions"]:
                            if q.get("target") and q["target"].get("name") == r["name"]:
                                q["target"]["name"] = v
                    r[k] = copy.deepcopy(v)
        elif op == "remove":
            rows.remove(find())
        elif op == "add":
            if any(r.get("name") == e["item"]["name"] for r in rows):
                raise KeyError(f"第 {n} 項:{e['item']['name']} 已存在")
            rows.insert(e.get("at", len(rows)), copy.deepcopy(e["item"]))
        elif op == "unit":
            u.update(copy.deepcopy(e["fields"]))
        elif op == "order":
            pos = {nm: i for i, nm in enumerate(e["units"])}
            spec["units"].sort(key=lambda x: pos[x["name"]])
        elif op == "clear_addresses":
            for x in spec["units"]:
                for r in x["io"]:
                    r.pop("address", None)
        elif op == "rack_analog":
            analog.update(e["channels"])
        else:
            raise KeyError(f"第 {n} 項:未知的 op {op}")
    return analog


def final_spec():
    """01_draft + 02_answers + 03_edits → 定稿規格(已簽核)。"""
    from plc_st.rack import build
    from plc_st.spec import load_spec, sign
    from plc_st.spec_draft import parse_answers, refine
    from plc_st.spec_edit import replan, settle_questions
    draft = load_spec(os.path.join(DIR, "01_draft.spec.json"))
    spec, _, _ = refine(draft, parse_answers(read("02_answers.txt")))
    analog = apply_edits(spec, json.loads(read("03_edits.json"))["edits"])
    spec, _ = replan(spec)
    spec, _ = settle_questions(spec)
    rack = spec["plan"]["rack"]
    rack["name"] = RACK_NAME
    addr = {r["name"]: r["address"] for u in spec["units"] for r in u["io"] if r.get("address")}
    used = {addr[nm]: cfg for nm, cfg in analog.items()}
    for c in build(rack).channels:                        # 類比通道 → 位址 → 量程與工程值;沒用到的通道標「備用」
        if c["kind"] != "AI" or c["place"] == "cpu":
            continue
        slot = rack["slots"][str(c["place"])]
        slot["analog"][f"AI.{c['index']}"] = {"range": "4-20mA", **used.get(c["address"], {"note": "備用"})}
    return sign(spec, SIGNER, DATE)


def outputs():
    """{檔名: 內容}。"""
    from plc_st.spec_assets import apply_headers
    from plc_st.spec_edit import workspace_from_spec
    from plc_st.workspace import merge
    spec = final_spec()
    ws = workspace_from_spec(spec, PROGRAM)
    main = next(p["code"] for p in ws["pous"] if p["kind"] == "program")
    code = merge([(f, read(f)) for f in FBS.values()] + [("main.st", main)])
    code = apply_headers(code, spec, spec["units"])
    dump = lambda x: json.dumps(x, ensure_ascii=False, indent=1) + "\n"  # noqa: E731
    return {"03_final.spec.json": dump(spec), "rack.json": dump(spec["plan"]["rack"]), f"{NAME}.csv": ws["tags_csv"], "main.st": main, f"{NAME}.st": code}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="只比對,不一致 exit 1")
    a = ap.parse_args(argv)
    bad = 0
    for name, text in outputs().items():
        p = os.path.join(DIR, name)
        old = read(name) if os.path.exists(p) else None
        if old == text:
            print(f"{name} 一致")
        elif a.check:
            print(f"{name} 不一致:請執行 python tools/build_{NAME}.py", file=sys.stderr)
            bad += 1
        else:
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print(f"已寫入 {os.path.relpath(p, ROOT)}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
