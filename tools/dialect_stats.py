"""E5(U4):統計評測結果中最終程式的方言警告,依目標 Profile 重新檢查(離線,不呼叫 LLM)。

用法:python tools/dialect_stats.py docs/eval_20261206/results_*.json --profile rockwell [--top 10]
用途:注入平台規則前(既有評測輸出)與注入後(`plc-st eval --profile rockwell` 的新輸出)對照方言警告數與類別。"""
import argparse
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from plc_st.checker import check  # noqa: E402
from plc_st.lexer import STError  # noqa: E402
from plc_st.llm_eval import dialect_kind  # noqa: E402


def stats(paths, profile):
    codes = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            codes += [r["code"] for r in json.load(f)["runs"] if r.get("code")]
    kinds, type_errors, unparsable = Counter(), 0, 0
    for code in codes:
        try:
            issues = check(code, profile)
        except STError:
            unparsable += 1
            continue
        type_errors += sum(i.severity == "error" and "not supported by profile" in i.msg for i in issues)
        kinds.update(dialect_kind(i.msg) for i in issues if i.msg.startswith("dialect: "))
    return {"programs": len(codes), "unparsable": unparsable, "type_errors": type_errors,
            "dialect_warnings": sum(kinds.values()), "kinds": kinds}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("results", nargs="+", help="eval 產生的 results_<model>.json")
    ap.add_argument("--profile", default="iec")
    ap.add_argument("--top", type=int, default=10)
    a = ap.parse_args(argv)
    s = stats(a.results, a.profile)
    print(f"profile {a.profile}: {s['programs']} 支程式,方言警告 {s['dialect_warnings']} 項,"
          f"型別不支援 error {s['type_errors']} 項" + (f",無法解析 {s['unparsable']} 支" if s["unparsable"] else ""))
    for k, n in s["kinds"].most_common(a.top):
        print(f"  {n:5d}  {k}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
