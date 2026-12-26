"""實際案例(examples/cases/)× 真實 LLM:需求 + 點位表 + 情境 → 產生與自動修正 → 用「沒有給 LLM 看過」的保留情境再驗一次。

  python tools/run_cases.py --out docs/eval_cases_20261224 --model openai:gpt-5.4 --model gemini:gemini-2.5-pro [--case tunnel] [--jobs 8] [--rounds 3]
  python tools/run_cases.py --out docs/eval_cases_20261224 --markdown        # 由 results.json 印出表格

金鑰取自環境變數(OPENAI_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY)。wastewater 是多單元:依簽核規格逐一產生四個 FB,再以整廠情境驗證。
每個組合只跑一次,沒有通過的照實記錄;LLM 每次輸出不同,重跑結果會不一樣。
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = {"tunnel": ("公路隧道通風", "siemens-s7-1200"), "retort": ("食品殺菌釜", "rockwell"), "coldroom": ("冷凍庫壓縮機與除霜", "codesys"),
         "takeout": ("射出機取出手臂(規定在廠內 SOP)", "mitsubishi"), "wastewater": ("食品廠廢水處理(4 個單元)", "siemens-s7-1200")}


def cli(*args, timeout=1500):
    p = subprocess.run([sys.executable, "-m", "plc_st", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    return p.returncode, p.stdout + p.stderr


def test(st, scenario, profile):
    rc, out = cli("test", st, scenario, "--profile", profile)
    return {"passed": rc == 0, "failures": [x[5:] for x in out.splitlines() if x.startswith("FAIL step")][:6] or ([] if rc == 0 else [out.strip().splitlines()[-1][:300]])}


def run(case, prov, model, out, rounds, sop, max_tokens=None):
    d, (title, profile), t0 = f"examples/cases/{case}/", CASES[case], time.time()
    st = os.path.join(out, f"{case}__{model}.st")
    limit = ["--max-tokens", str(max_tokens)] if max_tokens else []
    if case == "wastewater":
        rc, log = cli("workspace", d + "wastewater_llm.json", "--provider", prov, "--model", model, "--max-rounds", str(rounds), "-o", st, *limit)
        units = re.findall(r"^\[(\d)/5\] ([✔✘]) \w+ (\w+)\((?:LLM 產生)\)(?:· 修正 (\d+) 輪|\s*·?\s*(?:修正 (\d+) 輪)?)", log, re.M)
        extra = {"units": [{"name": u[2], "ok": u[1] == "✔"} for u in units]}
        n = len(re.findall("修正 \\d+ 輪", log)) and sum(int(x) for x in re.findall("修正 (\\d+) 輪", log))
    else:
        args = ["generate", f"@{d}{case}.req.txt", "--provider", prov, "--model", model, "--tags", f"{d}{case}.csv", "--profile", profile,
                "--scenario", f"{d}{case}.scenario.json", "--max-rounds", str(rounds), "-o", st, *limit]
        rc, log = cli(*args, *(["--index", sop] if case == "takeout" else []))
        extra, m = {}, re.search(r"used (\d+) round", log)
        n = int(m.group(1)) if m else 0
    tok = re.search(r"輸入 ([\d,]+) / 輸出 ([\d,]+)(?:.*?)\((\d+) 次呼叫\)", log)
    r = {"case": case, "title": title, "provider": prov, "model": model, "profile": profile, "seconds": round(time.time() - t0, 1), "generated": rc == 0, "repair_rounds": n, "max_tokens": max_tokens,
         "tokens_in": int(tok.group(1).replace(",", "")) if tok else None, "tokens_out": int(tok.group(2).replace(",", "")) if tok else None, "calls": int(tok.group(3)) if tok else None,
         "errors": [x.strip()[7:300] for x in log.splitlines() if x.strip().startswith("error:")][:6], **extra}
    if rc == 0:
        r["scenario"] = test(st, f"{d}{case}.scenario.json", profile)
        if case != "wastewater":
            r["holdout"] = test(st, f"{d}{case}.holdout.json", profile)
    return r


def markdown(rs):
    models = list(dict.fromkeys(r["model"] for r in rs))
    L = ["| 案例 | " + " | ".join(f"`{m}`" for m in models) + " |", "|---|" + "---|" * len(models)]

    def cell(r):
        if not r:
            return "—"
        if not r["generated"]:
            return f"✘ 修正 {r['repair_rounds']} 輪後仍不通過" if r["repair_rounds"] else "✘ " + (r["errors"] or ["失敗"])[0][:60]
        h = r.get("holdout")
        head = f"✔ 修正 {r['repair_rounds']} 輪" if r["repair_rounds"] else "✔ 一次通過"
        return head + ("" if h is None else ";保留情境 ✔" if h["passed"] else ";**保留情境 ✘**")
    for c, (title, _) in CASES.items():
        by = {r["model"]: r for r in rs if r["case"] == c}
        if by:
            L.append(f"| {title} | " + " | ".join(cell(by.get(m)) for m in models) + " |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", action="append", default=[], help="provider:model(可多個)")
    ap.add_argument("--case", action="append", choices=list(CASES))
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--max-tokens", type=int, help="單次輸出上限(預設用各 provider 的預設值;輸出被截斷時調高)")
    ap.add_argument("--markdown", action="store_true")
    a = ap.parse_args(argv)
    rf = os.path.join(a.out, "results.json")
    old = json.load(open(rf, encoding="utf-8")) if os.path.exists(rf) else {"runs": []}
    if a.markdown:
        print(markdown(old["runs"]))
        return 0
    os.makedirs(a.out, exist_ok=True)
    sop = os.path.join(a.out, "sop.idx.json")
    cli("index", "examples/cases/takeout/SOP-IM-07.md", "examples/docs/sop", "-o", os.path.abspath(sop))
    jobs = [(c, *m.split(":", 1)) for m in a.model for c in (a.case or CASES)]
    with cf.ThreadPoolExecutor(a.jobs) as pool:
        fs = {pool.submit(run, *j, os.path.abspath(a.out), a.rounds, os.path.abspath(sop), a.max_tokens): j for j in jobs}
        for f in cf.as_completed(fs):
            r = f.result()
            old["runs"] = [x for x in old["runs"] if (x["case"], x["model"]) != (r["case"], r["model"])] + [r]
            print(f"{r['case']:11s} {r['model']:18s} 產生 {'✔' if r['generated'] else '✘'} 修正 {r['repair_rounds']} 輪 · 保留情境 {'—' if 'holdout' not in r else '✔' if r['holdout']['passed'] else '✘'} · {r['seconds']} s", flush=True)
    order = {c: i for i, c in enumerate(CASES)}
    old["runs"].sort(key=lambda r: (order[r["case"]], r["model"]))
    old.update(date=time.strftime("%Y-%m-%d %H:%M"), rounds=a.rounds)
    with open(rf, "w", encoding="utf-8") as f:
        json.dump(old, f, ensure_ascii=False, indent=1)
    os.remove(sop)
    print("\n" + markdown(old["runs"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
