"""以虛擬 PLC 實際執行題庫參考解 + 情境輸入,逐掃描週期記錄 I/O,輸出示範頁用的 traces.json。

    python make_traces.py <輸出 traces.json>

BM-04 交通號誌 → CPU 內建 I/O;BM-17 洗車機 → SM 1221 / SM 1222。
通道對應只是示範(實際位址依 TIA 硬體組態,待實機確認)。
"""
import json
import math
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from plc_st.benchmark import load_tasks  # noqa: E402
from plc_st.interpreter import VirtualPLC  # noqa: E402

PROGRAMS = [
    {"task": "BM-04", "label": "交通號誌(BM-04)", "map": {
        "run": "cpu:DIa.0",
        "ns_red": "cpu:DQa.0", "ns_yellow": "cpu:DQa.1", "ns_green": "cpu:DQa.2",
        "ew_red": "cpu:DQa.3", "ew_yellow": "cpu:DQa.4", "ew_green": "cpu:DQa.5"}},
    {"task": "BM-17", "label": "洗車機(BM-17)", "map": {
        "start": "sm2:DIa.0", "car_present": "sm2:DIa.1", "estop": "sm2:DIa.2",
        "water": "sm3:DQa.0", "soap": "sm3:DQa.1", "brush": "sm3:DQa.2", "dryer": "sm3:DQa.3",
        "busy": "sm3:DQa.4", "abort_lamp": "sm3:DQa.5"}},
]


def trace(task, names):
    spec = json.loads(task.scenario)
    scan_ms = spec.get("scan_ms", 10)
    plc = VirtualPLC(task.reference, scan_ms=scan_ms)
    rows, steps = [], []
    for st in spec["steps"]:
        if st.get("restart"):
            plc.restart(warm=st["restart"] == "warm")
        for n, v in (st.get("set") or {}).items():
            plc.set_input(n, v)
        cycles = math.ceil(st["ms"] / scan_ms) if "ms" in st else st.get("cycles", 1)
        steps.append({"at": len(rows), "name": st.get("name", "")})
        for _ in range(cycles):
            plc.scan(1)
            rows.append([1 if plc.get(n) else 0 for n in names])
    return {"scan_ms": scan_ms, "names": names, "rows": rows, "steps": steps}


out = []
for p in PROGRAMS:
    t = load_tasks(ids=[p["task"]])[0]
    names = list(p["map"])
    tr = trace(t, names)
    tr.update(label=p["label"], map=p["map"], title=t.title)
    out.append(tr)
    print(p["task"], len(tr["rows"]), "scans")
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False)
