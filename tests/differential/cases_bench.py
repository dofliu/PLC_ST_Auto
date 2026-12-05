"""交叉驗證案例(C2):把實務工控題庫(tests/benchmark)的參考解 + 情境輸入時序,轉成逐掃描週期比對案例。

每個情境步驟的 `set` 在該步驟第一個週期寫入,`ms` 依 scan_ms 換成週期數;遇到 `restart`(斷電再上電)就截斷,
因為 matiec 測試主程式不模擬重新上電。觀察變數為點位表中所有 OUT 點位。"""
import json
import math
import re
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from plc_st.benchmark import load_tasks  # noqa: E402
from plc_st.tags import parse_tags  # noqa: E402


def case_from_task(t):
    spec = json.loads(t.scenario)
    scan = spec.get("scan_ms", 100)
    cycles = []
    for st in spec["steps"]:
        if st.get("restart"):
            break
        n = math.ceil(st["ms"] / scan) if "ms" in st else st.get("cycles", 1)
        for k in range(max(n, 1)):
            cycles.append(dict(st.get("set", {})) if k == 0 else {})
    observe = [r["name"] for r in parse_tags(t.points) if r["section"] == "VAR_OUTPUT"]
    # matiec 以 latin-1 讀檔:去掉含中文的註解(程式本身只用 ASCII 識別字)
    st = re.sub(r"\(\*.*?\*\)", lambda m: "" if any(ord(ch) > 127 for ch in m.group(0)) else m.group(0),
                t.reference, flags=re.S)
    return dict(name=f"bench_{t.id}", st=st, cycles=cycles, observe=observe, scan_ms=scan)


def cases(ids=None):
    return [case_from_task(t) for t in load_tasks(ids=ids)]


CASES = cases()
