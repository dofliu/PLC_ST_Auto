"""CI 範例檢查:對 examples/ 每支 .st 跑靜態檢查(含所有廠牌 profile)、PLCopen 匯出 + TC6 XSD 驗證,
並執行所有情境腳本(*scenario.json)與多 POU 工作區範例(examples/*/*_ws.json,E8a)、
機架組態範例(examples/rack/*.json 與同資料夾的點位表、.st 交叉檢查,E11 H2)。任一失敗 exit 1。

用法:python tools/ci_examples.py [--no-xsd]
"""
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st.checker import check  # noqa: E402
from plc_st.export import to_plcopen, validate_plcopen  # noqa: E402
from plc_st.scenario import run_scenario  # noqa: E402


def scenario_pairs():
    """情境檔 → 對應 .st:`x.scenario.json` / `x_scenario.json` → `x.st`。"""
    for sc in sorted(glob.glob(os.path.join(ROOT, "examples", "*scenario.json"))):
        base = os.path.basename(sc)
        for suffix in (".scenario.json", "_scenario.json"):
            if base.endswith(suffix):
                st = os.path.join(ROOT, "examples", base[: -len(suffix)] + ".st")
                yield st, sc
                break


def main(argv):
    xsd = "--no-xsd" not in argv
    fails = []
    files = sorted(glob.glob(os.path.join(ROOT, "examples", "*.st")))
    for f in files:
        name = os.path.relpath(f, ROOT)
        src = open(f, encoding="utf-8").read()
        errs = [str(i) for i in check(src) if i.severity == "error"]
        if errs:
            fails.append(f"{name}: check 錯誤 {errs}")
        if xsd:
            try:
                bad = validate_plcopen(to_plcopen(src))
            except Exception as e:  # 匯出失敗也算失敗
                bad = [f"{type(e).__name__}: {e}"]
            if bad:
                fails.append(f"{name}: PLCopen XSD {bad[:3]}")
        print(("FAIL " if fails and fails[-1].startswith(name) else "ok   ") + name)
    pairs = list(scenario_pairs())
    for st, sc in pairs:
        name = os.path.relpath(sc, ROOT)
        if not os.path.exists(st):
            fails.append(f"{name}: 找不到對應的 {os.path.basename(st)}")
            continue
        try:
            bad = run_scenario(open(st, encoding="utf-8").read(), open(sc, encoding="utf-8").read())
        except Exception as e:
            bad = [f"{type(e).__name__}: {e}"]
        print(("FAIL " if bad else "ok   ") + name)
        if bad:
            fails.append(f"{name}: 情境不通過 {bad[:3]}")
    # E8a 多 POU 工作區範例:每個 POU(皆為既有程式)check + 單元 / 整合情境,合併後 PLCopen XSD
    from plc_st.workspace import generate_workspace, load_workspace  # noqa: E402
    wss = sorted(glob.glob(os.path.join(ROOT, "examples", "*", "*_ws.json")))
    for w in wss:
        name = os.path.relpath(w, ROOT)
        try:
            spec, pous = load_workspace(w)
            res = generate_workspace(None, pous, vendor=spec.get("profile") or "iec")
            bad = [] if res["ok"] else [f"{res['failed']}: {[str(i) for i in res['issues'] if i.severity == 'error'][:3]}"]
            if res["ok"] and xsd:
                bad = validate_plcopen(to_plcopen(res["code"]))
        except Exception as e:
            bad = [f"{type(e).__name__}: {e}"]
        print(("FAIL " if bad else "ok   ") + name)
        if bad:
            fails.append(f"{name}: 工作區驗證不通過 {bad[:3]}")
    # E11 H2 機架組態範例:組態沒有錯誤 / 警告;同資料夾的點位表(*_mistakes.csv 是故意寫錯的示範,略過)與 .st 交叉檢查 0 警告
    from plc_st.rack import build, check_points, points_from_tags  # noqa: E402
    racks = sorted(f for f in glob.glob(os.path.join(ROOT, "examples", "rack", "*.json")) if not f.endswith("scenario.json"))
    rack_scen = 0
    for rk in racks:
        name = os.path.relpath(rk, ROOT)
        try:
            rack = build(open(rk, encoding="utf-8").read())
            bad = [i["msg"] for i in rack.issues]
            for csvf in sorted(glob.glob(os.path.join(os.path.dirname(rk), "*.csv"))):
                if csvf.endswith("_mistakes.csv"):
                    continue
                pts = points_from_tags(open(csvf, encoding="utf-8").read())
                bad += [f"{os.path.basename(csvf)}: {i['msg']}" for i in check_points(rack, pts)]
            for stf in sorted(glob.glob(os.path.join(os.path.dirname(rk), "*.st"))):  # 程式的 AT 位址:0 錯誤、0 個 hw 警告
                iss = check(open(stf, encoding="utf-8").read(), rack.cat.profile, rack=rack)
                bad += [f"{os.path.basename(stf)}: {i}" for i in iss if i.severity == "error" or i.msg.startswith("hw:")]
        except Exception as e:
            bad = [f"{type(e).__name__}: {e}"]
        print(("FAIL " if bad else "ok   ") + name)
        if bad:
            fails.append(f"{name}: 機架組態 / 點位表交叉檢查 {bad[:3]}")
        # E11 H4:同資料夾的 x.scenario.json(類比工程值寫法)以這個機架組態執行
        for sc in sorted(glob.glob(os.path.join(os.path.dirname(rk), "*.scenario.json"))):
            st = sc[:-len(".scenario.json")] + ".st"
            sname = os.path.relpath(sc, ROOT) + f"(--rack {os.path.basename(rk)})"
            try:
                bad = run_scenario(open(st, encoding="utf-8").read(), open(sc, encoding="utf-8").read(),
                                   rack=open(rk, encoding="utf-8").read())
            except Exception as e:
                bad = [f"{type(e).__name__}: {e}"]
            rack_scen += 1
            print(("FAIL " if bad else "ok   ") + sname)
            if bad:
                fails.append(f"{sname}: 情境不通過 {bad[:3]}")
    print(f"\n{len(files)} 支範例、{len(pairs) + rack_scen} 個情境、{len(wss)} 個多 POU 工作區、{len(racks)} 個機架組態;失敗 {len(fails)}")
    for m in fails:
        print("  - " + m)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
