"""E17:有 / 無控制規格的真實 LLM 對照評測(不可用 mock 代替)。

  python tools/spec_eval.py --provider openai --model gpt-5.4-mini --repeat 3 -o docs/eval_20261223_spec/results_gpt-5.4-mini.json
  python tools/spec_eval.py --report docs/eval_20261223_spec/results_*.json        # 由結果檔產生 Markdown 表格

題目 7 題:三份範例規格(題庫 BM-05 改寫 / BM-02 / BM-03,一支 PROGRAM)+ examples/geothermal/ 的四個 FUNCTION_BLOCK。
兩個條件的「需求資訊量相同」,差別只在怎麼給、怎麼驗證:
  A 無規格:需求文字(含同樣的設定值、接線極性、互鎖、安全責任,寫成文字)+ 點位表;修正迴圈只有靜態檢查(沒有規格時的用法)。
  B 有規格:需求文字 + 控制規格(CONTROL SPECIFICATION 區段);修正迴圈另有「程式與規格一致」與互鎖不變式(情境骨架,沒有 expect)。
  C 有規格 + 情境:同 B,修正迴圈另加「人補好預期輸出(expect)的情境」——就是驗收用的那一份。它回答的是「照建議流程走,3 輪內能不能修到全部通過」,
    不能和 A / B 比較泛化能力(模型看得到失敗的步驟)。
A、B 用同一套驗收(都不給模型看):check 0 error、check --spec 0 error、驗收情境(有 expect)+ 規格互鎖全部通過。
記錄第 0 輪與最終結果、修正輪數、tokens、失敗分類;API 暫時性錯誤(429 / 5xx / 逾時)重試並計數,仍失敗記為 ERROR,不會默默略過。
"""
import argparse
import concurrent.futures as cf
import json
import math
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st.checker import check  # noqa: E402
from plc_st.lexer import STError  # noqa: E402
from plc_st.llm import LLMError, UsageMeter, generate_checked, get_provider  # noqa: E402
from plc_st.scenario import failures, run_scenario_full  # noqa: E402
from plc_st.spec import analog_scales, check_program, load_spec, scale_expr, scale_text, unit_tags_csv  # noqa: E402
from plc_st.spec_assets import merge_invariants, pou_check, prompt_section, scenario_skeleton  # noqa: E402
from plc_st.spec_edit import requirement_text  # noqa: E402
from plc_st.tags import tags_to_var_blocks  # noqa: E402
from plc_st.workspace import generate_pou, unit_test  # noqa: E402

WATER_EXTRA = """
- 急停接點 `estop_ok`(TRUE = 急停未按下)為 FALSE、停止按鈕 `stop_pb`(TRUE = 按下)為 TRUE、溢流浮球 `overflow_ok`(TRUE = 未溢流)為 FALSE 時,
  泵浦都必須立即停止;恢復後由液位控制自動繼續。
- 供水逾時:泵浦運轉後低液位警報持續 600 秒仍未解除 → 判定供水異常,停止泵浦;`auto_on` 切回 FALSE 才復歸。
"""


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def cases():
    out = []
    for name, task, extra in (("water_tank", "05_water_tank", WATER_EXTRA), ("fwd_rev", "02_fwd_rev_interlock", ""), ("star_delta", "03_star_delta", "")):
        spec = load_spec(os.path.join(ROOT, "examples", "spec", name + ".spec.json"))
        scen = _read("examples", "spec", "water_tank.scenario.json") if name == "water_tank" else _read("plc_st", "benchmark_tasks", task, "scenario.json")
        out.append({"id": name, "kind": "program", "pou": None, "spec": spec, "unit": spec["units"][0], "profile": "iec",
                    "req": _read("plc_st", "benchmark_tasks", task, "requirement.md").rstrip() + extra, "scenario": scen})
    spec = load_spec(os.path.join(ROOT, "examples", "geothermal", "03_final.spec.json"))
    for unit, f in (("Separator", "fb_separator"), ("PlantMaster", "fb_plant_master"), ("CoolingWaterPumpSet", "fb_pump_set"), ("CoolingTower", "fb_cooling_tower")):
        u = next(x for x in spec["units"] if x["name"] == unit)
        out.append({"id": unit, "kind": "fb", "pou": "FB_" + unit, "spec": spec, "unit": u, "profile": "siemens-s7-1200",
                    "req": requirement_text(u, fb=True), "scenario": _read("examples", "geothermal", f + ".unit.json")})
    return out


def facts(u, spec):
    """規格的數值、極性、類比換算、互鎖、責任 → 文字(條件 A 的需求附在後面,讓兩個條件的資訊量相同)。"""
    L, scales = [], analog_scales(spec)
    if u["setpoints"] or u["timeouts"]:
        L += ["", "設定值與逾時(在程式中宣告為 VAR CONSTANT,名稱與數值如下):"]
        L += [f"- {s['name']} = {s['value']} {s.get('unit') or ''}".rstrip() + (f",回差 {s['hysteresis']}" if s.get("hysteresis") else "") + (f":{s['comment']}" if s.get("comment") else "")
              for s in u["setpoints"]]
        L += [f"- {t['name']} = {t['seconds']} 秒" + (f":{t['comment']}" if t.get("comment") else "") for t in u["timeouts"]]
    pol = [r for r in u["io"] if r.get("contact") or r.get("active") or r.get("fail_state")]
    if pol:
        L += ["", "接線極性:"]
        L += [f"- {r['name']}:" + ",".join(x for x in (f"{r['contact']} 接點" if r.get("contact") else "", f"TRUE = {r['active']}" if r.get("active") else "",
                                                       f"斷線讀到 {r['fail_state']}" if r.get("fail_state") else "", "由安全迴路硬線處理,程式只能讀取" if r.get("safety") == "hardwired" else "") if x)
              for r in pol]
    ana = [(r["name"], scales[r["address"].upper()]) for r in u["io"] if str(r.get("address") or "").upper() in scales]
    if ana:
        L += ["", "類比輸入是模組的原始值,要先換算成工程值才能和設定值比較:"] + [f"- {n}:{scale_text(sc)},{scale_expr(n, sc)}" for n, sc in ana]
    if u["interlocks"]:
        L += ["", "互鎖(每個掃描週期結束時下列條件都必須成立):"] + [f"- {i['name']}:{i['expr']}" for i in u["interlocks"]]
    if u["safety_functions"]:
        who = {"safety_relay": "認證安全繼電器", "safety_plc": "認證安全 PLC", "plc_backup": "PLC 功能層備援"}
        L += ["", "安全功能:"] + [f"- {f['name']}:{who.get(f.get('responsibility'), '未定')}({f.get('description') or ''})" for f in u["safety_functions"]]
    return "\n".join(L)


class Retry:
    """provider 外包一層:暫時性 API 錯誤重試(指數退避),記錄次數。"""

    def __init__(self, prov, tries=5):
        self.prov, self.tries, self.retries = prov, tries, 0

    def __getattr__(self, k):
        return getattr(self.prov, k)

    def complete(self, system, user):
        for n in range(self.tries):
            try:
                return self.prov.complete(system, user)
            except (LLMError, OSError) as e:
                if n == self.tries - 1 or not re.search(r"\b(429|5\d\d)\b|timed? ?out|temporar|overload|reset", str(e), re.I):
                    raise
                self.retries += 1
                time.sleep(3 * 2 ** n)


def accept(case, code):
    """驗收(不給模型看)→ {"ok", "check", "spec", "scenario", "inv", "first"}:各類問題數與第一個問題。"""
    u, sp = case["unit"], case["spec"]
    r = {"check": 0, "spec": 0, "scenario": 0, "inv": 0, "first": ""}

    def hit(key, msg):
        r[key] += 1
        r["first"] = r["first"] or f"{key}:{msg}"[:200]
    try:
        for i in check(code, case["profile"]):
            if i.severity == "error":
                hit("check", i.msg)
    except STError as e:
        hit("check", str(e))
    if not r["check"]:
        fn = pou_check(sp, case["pou"], u["name"]) if case["kind"] == "fb" else (lambda c: check_program(sp, c, unit=u["name"]))
        for i in fn(code):
            if i.severity == "error":
                hit("spec", i.msg)
        scen = merge_invariants(case["scenario"], sp, u, inline=True)
        try:
            res = unit_test(code, case["pou"], scen, profile=case["profile"]) if case["kind"] == "fb" else run_scenario_full(code, scen, profile=case["profile"])
            for f in failures(res["steps"]):
                hit("inv" if "cycle" in f else "scenario", f"{f['step']} · {f['var']}" + ("" if "cycle" in f else f" 應為 {f['expected']!r},實際 {f['actual']!r}"))
        except (STError, ValueError, KeyError) as e:
            hit("scenario", f"無法執行:{e}")
    r["ok"] = not any(r[k] for k in ("check", "spec", "scenario", "inv"))
    return r


def run_one(case, cond, a, rep):
    prov = Retry(get_provider(a.provider, model=a.model, max_tokens=a.max_tokens))
    meter, rounds, t0 = UsageMeter(prov.prov), [], time.monotonic()
    u, sp, fb = case["unit"], case["spec"], case["kind"] == "fb"
    tags = "" if fb else tags_to_var_blocks(unit_tags_csv(u))
    req, spec_text, scen, extra = case["req"], None, None, None
    if cond == "A":
        req = req.replace("(名稱與數值依 CONTROL SPECIFICATION)", "(見下方「設定值與逾時」)").rstrip() + "\n" + facts(u, sp) + "\n"
    else:
        spec_text = prompt_section(sp, u)
        scen = merge_invariants(case["scenario"], sp, u, inline=True) if cond == "C" else scenario_skeleton(sp, u, inline=fb)
        extra = pou_check(sp, case["pou"], u["name"]) if fb else (lambda c: check_program(sp, c, unit=u["name"]))
    row = {"case": case["id"], "cond": cond, "rep": rep}
    try:
        cb = lambda n, code, issues: rounds.append(code)  # noqa: E731
        if fb:
            code, _, nr, _ = generate_pou(prov, "fb", case["pou"], req, "", tags, case["profile"], None, a.max_rounds, scen, cb, spec_text, extra)
        else:
            code, _, nr = generate_checked(prov, req, tags, case["profile"], None, a.max_rounds, scen, cb, spec_text, extra)
        row.update(rounds=nr, first=accept(case, rounds[0]), final=accept(case, code), code=code)
    except Exception as e:  # noqa: BLE001 - 評測:任何失敗都要記錄,不可默默略過
        row.update(rounds=len(rounds), error=f"{type(e).__name__}: {e}"[:300])
    t = meter.totals()
    row.update(seconds=round(time.monotonic() - t0, 1), calls=t["calls"], input_tokens=t["input_tokens"], output_tokens=t["output_tokens"], retries=prov.retries)
    return row


def fisher(a, b, c, d):
    """2×2 雙尾 Fisher 精確檢定。"""
    n, r1, c1 = a + b + c + d, a + b, a + c
    p = lambda x: math.comb(r1, x) * math.comb(n - r1, c1 - x) / math.comb(n, c1)  # noqa: E731
    p0 = p(a)
    return min(1.0, sum(p(x) for x in range(max(0, c1 - (n - r1)), min(r1, c1) + 1) if p(x) <= p0 * (1 + 1e-9)))


def report(paths):
    data = [json.load(open(p, encoding="utf-8")) for p in paths]
    ids = [c["id"] for c in cases()]
    out = []
    ok = lambda r, k: bool(r.get(k) and r[k]["ok"])  # noqa: E731
    out += ["| 模型 | 條件 | 第 0 輪通過 | 最終通過 | 平均修正輪數 | 規格不一致 | 互鎖違反 | 輸入 / 輸出 tokens(每題平均) | ERROR | 重試 |", "|---|---|---|---|---|---|---|---|---|---|"]
    tot, names = {c: [0, 0] for c in "ABC"}, {"A": "A 無規格", "B": "B 有規格", "C": "C 有規格 + 情境"}
    conds = [c for c in "ABC" if any(r["cond"] == c for d in data for r in d["runs"])]
    for d in data:
        for c in conds:
            R = [r for r in d["runs"] if r["cond"] == c]
            n, f = len(R), [r for r in R if r.get("final")]
            if not n:
                continue
            k = sum(ok(r, "final") for r in R)
            tot[c][0] += k
            tot[c][1] += n
            out.append(f"| {d['model']} | {names[c]} | {sum(ok(r, 'first') for r in R)}/{n} | **{k}/{n}** | {sum(r['rounds'] for r in f) / max(1, len(f)):.2f} | "
                       f"{sum(r['final']['spec'] > 0 for r in f)} | {sum(r['final']['inv'] > 0 for r in f)} | {sum(r['input_tokens'] for r in R) // n:,} / {sum(r['output_tokens'] for r in R) // n:,} | "
                       f"{sum('error' in r for r in R)} | {sum(r['retries'] for r in R)} |")
    out += ["", "Fisher 精確檢定(最終通過,A 對 B,雙尾):"]
    for d in data:
        a = sum(ok(r, "final") for r in d["runs"] if r["cond"] == "A")
        b = sum(ok(r, "final") for r in d["runs"] if r["cond"] == "B")
        n = sum(r["cond"] == "A" for r in d["runs"])
        out.append(f"- {d['model']}:A {a}/{n}、B {b}/{n},p = {fisher(a, n - a, b, n - b):.3f}")
    (a, n), (b, m) = tot["A"], tot["B"]
    out.append(f"- 合計:A {a}/{n}、B {b}/{m},p = {fisher(a, n - a, b, m - b):.3f}")
    out += ["", "| 題目 | " + " | ".join(f"{d['model']} {c}" for d in data for c in conds) + " |", "|---" * (1 + len(conds) * len(data)) + "|"]
    for i in ids:
        out.append(f"| {i} | " + " | ".join(f"{sum(ok(r, 'final') for r in d['runs'] if r['case'] == i and r['cond'] == c)}/{sum(r['case'] == i and r['cond'] == c for r in d['runs'])}" for d in data for c in conds) + " |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--provider", choices=["openai", "gemini", "claude", "ollama"])
    ap.add_argument("--model")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--max-rounds", type=int, default=3)
    ap.add_argument("--max-tokens", type=int, default=32000)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--cases", help="只跑這些題目(逗號分隔)")
    ap.add_argument("--conds", default="AB", help="要跑的條件(預設 AB;例 C 或 ABC)")
    ap.add_argument("--append", action="store_true", help="加進既有的 -o 結果檔(同題目 / 條件 / 次數的舊結果會被取代)")
    ap.add_argument("-o", "--out")
    ap.add_argument("--report", nargs="+", metavar="JSON", help="由結果檔產生 Markdown 表格")
    a = ap.parse_args(argv)
    if a.report:
        print(report(a.report))
        return 0
    if not (a.provider and a.model and a.out):
        ap.error("需要 --provider、--model、-o(或 --report)")
    want = set((a.cases or "").split(",")) - {""}
    jobs = [(c, cond, r) for r in range(1, a.repeat + 1) for c in cases() if not want or c["id"] in want for cond in a.conds]
    runs = []
    if a.append and os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as f:
            todo = {(c["id"], cond, r) for c, cond, r in jobs}
            runs = [r for r in json.load(f)["runs"] if (r["case"], r["cond"], r["rep"]) not in todo]
    done = len(runs)

    def save():
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"provider": a.provider, "model": a.model, "repeat": a.repeat, "max_rounds": a.max_rounds, "max_tokens": a.max_tokens, "date": time.strftime("%Y-%m-%d"),
                       "runs": sorted(runs, key=lambda r: (r["case"], r["cond"], r["rep"]))}, f, ensure_ascii=False, indent=1)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for fu in cf.as_completed([ex.submit(run_one, c, cond, a, r) for c, cond, r in jobs]):
            r = fu.result()
            runs.append(r)
            save()
            print(f"[{len(runs) - done}/{len(jobs)}] {r['case']} {r['cond']} #{r['rep']}: "
                  + (f"ERROR {r['error']}" if "error" in r else f"第0輪 {'PASS' if r['first']['ok'] else 'fail'} → 最終 {'PASS' if r['final']['ok'] else 'FAIL ' + r['final']['first']}({r['rounds']} 輪)")
                  + f" · {r['seconds']} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
