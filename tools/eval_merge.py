"""U8:合併多次 `plc-st eval` 的 results_<model>.json(例如把 `--repeat 3` 拆成平行的 `--repeat 1`、分題組執行),離線、不呼叫 LLM。

用法:python tools/eval_merge.py a/results_m.json b/results_m.json … -o docs/eval_<日期>/ [--price 模型=輸入,輸出]
輸出:每個模型一份合併的 results_<model>.json、report.md(與 eval 相同的報告 + 「各次執行」「題目穩定度」「未通過原因」)。
同一模型、同一題第 n 次出現就是第 n 次執行(依輸入檔順序)。設定不同(模型以外的修正輪數、輸出上限、Profile)時拒絕合併;
ERROR(API 呼叫失敗)照樣保留並列出,不會默默略過。"""
import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from plc_st.lexer import STError  # noqa: E402
from plc_st.llm_eval import CASES, _safe, report_md  # noqa: E402

SAME = ("provider", "max_rounds", "max_tokens", "profile")


def merge(results):
    """多個 run_eval 結果(任意模型順序)→ 每個模型一個合併結果;run 重新編號。"""
    out = {}
    for r in results:
        m = out.get(r["model"])
        if m is None:
            m = out[r["model"]] = {**r, "runs": []}
        bad = [k for k in SAME if m.get(k) != r.get(k)]
        if bad:
            raise STError(f"{r['model']}: 設定不同,不能合併({', '.join(f'{k}={m.get(k)!r} / {r.get(k)!r}' for k in bad)})")
        seen, new = Counter(x["id"] for x in m["runs"]), []
        for x in r["runs"]:
            seen[x["id"]] += 1
            new.append({**x, "run": seen[x["id"]]})
        m["runs"] += new
        m["timestamp"] = min(m["timestamp"], r["timestamp"])
    order = {c.id: i for i, c in enumerate(CASES)}
    for m in out.values():
        m["runs"].sort(key=lambda x: (x["run"], order.get(x["id"], 999)))
        m["repeat"] = max(x["run"] for x in m["runs"])
        suites = {x.get("suite", "tc") for x in m["runs"]}
        m["suite"] = "all" if len(suites) > 1 else next(iter(suites))
        n = Counter(x["id"] for x in m["runs"])
        m["uneven"] = sorted(i for i, k in n.items() if k != m["repeat"])  # 次數不足的題目(中斷等)要看得到
    return list(out.values())


def reason(x):
    """一次未通過的主要原因(由上而下取第一個成立的)。"""
    if x["status"] == "PASS":
        return None
    if x["status"] == "ERROR":
        return "API 失敗"
    err, c = x.get("error") or "", x.get("checks") or {}
    if re.search(r"unknown (variable|name)|no variable", err):
        return "改了變數名稱(情境找不到變數)"
    if err:
        return "程式無法執行"
    if not c.get("safety_invariants", True):
        return "違反安全不變式"
    if not c.get("points_match", True):
        return "點位不一致"
    if x.get("final_errors") or not c.get("check_clean", True):
        return "check error"
    if not c.get("scenario_pass", True):
        return "情境不符,只晚 1 個掃描週期" if (x.get("info") or {}).get("late_only") else "情境不符"
    return "行為檢查不符:" + ", ".join(k for k, v in c.items() if not v)


def stability_md(merged):
    """各次執行的通過數、每題 k/n 的分布、未通過原因。"""
    L = ["", "## 各次執行", "", "| 模型 | 執行 | 通過 | TC | 題庫 | ERROR |", "|---|---|---|---|---|---|"]
    for m in merged:
        for n in range(1, m["repeat"] + 1):
            R = [x for x in m["runs"] if x["run"] == n]
            cell = lambda q: f"{sum(x['status'] == 'PASS' for x in q)}/{len(q)}" if q else "—"  # noqa: E731
            L.append(f"| `{m['model']}` | {n} | {cell(R)} | {cell([x for x in R if x.get('suite', 'tc') == 'tc'])} | "
                     f"{cell([x for x in R if x.get('suite') == 'bench'])} | {sum(x['status'] == 'ERROR' for x in R)} |")
        if m["uneven"]:
            L.append(f"| `{m['model']}` | — | 次數不足:{', '.join(m['uneven'])} | | | |")
    L += ["", "## 題目穩定度", "", "| 模型 | 每次都通過 | 有時通過 | 從未通過 |", "|---|---|---|---|"]
    for m in merged:
        by = {}
        for x in m["runs"]:
            by.setdefault(x["id"], []).append(x["status"] == "PASS")
        g = [[i for i, v in by.items() if all(v)], [i for i, v in by.items() if any(v) and not all(v)], [i for i, v in by.items() if not any(v)]]
        L.append(f"| `{m['model']}` | {len(g[0])} | {len(g[1])}:{', '.join(sorted(g[1])) or '—'} | {len(g[2])}:{', '.join(sorted(g[2])) or '—'} |")
    L += ["", "## 未通過原因(每次執行只計一個主要原因)", "", "| 模型 | 原因 | 次數 | 題目 |", "|---|---|---|---|"]
    for m in merged:
        why = {}
        for x in m["runs"]:
            if reason(x):
                why.setdefault(reason(x), []).append(x["id"])
        for k, ids in sorted(why.items(), key=lambda t: -len(t[1])):
            L.append(f"| `{m['model']}` | {k} | {len(ids)} | " + ", ".join(i + (f"×{n}" if n > 1 else "") for i, n in sorted(Counter(ids).items())) + " |")
    return "\n".join(L) + "\n"


def slim(m):
    """存檔用:各輪程式碼和最終程式碼相同時不重複存(以 same_as_final 標示),檔案約少一半。"""
    runs = []
    for x in m["runs"]:
        log = [{**{k: v for k, v in r.items() if k != "code"}, "same_as_final": True} if r.get("code") and r["code"] == x.get("code") else r
               for r in x.get("rounds_log") or []]
        runs.append({**x, "rounds_log": log})
    return {**m, "runs": runs}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("results", nargs="+", help="eval 產生的 results_<model>.json")
    ap.add_argument("-o", "--out", required=True, help="輸出資料夾")
    ap.add_argument("--price", action="append", default=[], help="同 eval --price:模型=輸入USD/百萬token,輸出USD/百萬token")
    a = ap.parse_args(argv)
    data = []
    for p in a.results:
        with open(p, encoding="utf-8") as f:
            data.append(json.load(f))
    prices = {}
    for item in a.price:
        m, _, v = item.partition("=")
        prices[m] = tuple(float(t) for t in v.split(","))
    try:
        merged = merge(data)
    except STError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    os.makedirs(a.out, exist_ok=True)
    for m in merged:
        with open(os.path.join(a.out, f"results_{_safe(m['model'])}.json"), "w", encoding="utf-8") as f:
            json.dump(slim(m), f, ensure_ascii=False, indent=1)
    head, sep, tail = report_md(merged, prices).partition("\n## 方言警告")
    with open(os.path.join(a.out, "report.md"), "w", encoding="utf-8") as f:
        f.write(head.rstrip("\n") + "\n" + stability_md(merged) + sep + tail)
    for m in merged:
        print(f"{m['model']}: {sum(x['status'] == 'PASS' for x in m['runs'])}/{len(m['runs'])} PASS({m['repeat']} 次)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
