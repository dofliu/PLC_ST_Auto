"""CI 範例檢查:對 examples/ 每支 .st 跑靜態檢查(含所有廠牌 profile)、PLCopen 匯出 + TC6 XSD 驗證,
並執行所有情境腳本(*scenario.json)與多 POU 工作區範例(examples/*/*_ws.json,E8a)。任一失敗 exit 1。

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
    print(f"\n{len(files)} 支範例、{len(pairs)} 個情境、{len(wss)} 個多 POU 工作區;失敗 {len(fails)}")
    for m in fails:
        print("  - " + m)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
