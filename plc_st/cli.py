"""python -m plc_st run file.st --cycles N --set x=1 --at 3:y=0 --trace out.csv
python -m plc_st tags points.csv   # 輸出 VAR 宣告
`pip install .` 後同樣的指令可用 `plc-st run …`(pyproject.toml 的 console script)。"""
import argparse
import csv
import json
import os
import re
import sys
import time

from . import __version__
from .checker import check
from .llm import UsageMeter, get_provider, generate_checked, retry_text
from .rag import DOC_EXT, TEXT_EXT, VectorStore
from .coverage import summary_lines as coverage_lines
from .feedback import FeedbackModel, rules_of
from .scenario import LONG_CYCLES, failures, json_safe, long_run_line, run_scenario_full
from .interpreter import VirtualPLC, STError
from .profiles import PROFILES, get_profile
from .tags import tags_to_var_blocks, validate_tags
from .textio import open_text


def parse_value(s):
    low = s.lower()
    if low in ("true", "false"):
        return low == "true"
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        # T#5s / TOD#08:00:00 / D#2026-11-30、列舉 RUN / E_State#RUN:由虛擬 PLC 依變數型別解析
        if "#" in s or re.fullmatch(r"[A-Za-z_]\w*(?:\.\w+)?", s):
            return s
        raise


def parse_assign(s, with_cycle=False):
    cycle = 0
    if with_cycle:
        c, _, s = s.partition(":")
        cycle = int(c)
    name, eq, val = s.partition("=")
    if not eq:
        raise STError(f"bad assignment {s!r}, expected name=value")
    return cycle, name.strip(), parse_value(val.strip())


def run(args):
    with open_text(args.file) as f:
        plc = VirtualPLC(f.read(), scan_ms=args.scan_ms, profile=args.profile)
    events = [parse_assign(a) for a in args.set] + [parse_assign(a, True) for a in args.at]
    fbm = FeedbackModel(plc, [], "feedback")
    if args.feedback:  # E7 設備回授規則:JSON 規則清單,或含 "feedback" 的情境檔
        with open_text(args.feedback) as f:
            try:
                spec = json.load(f)
            except json.JSONDecodeError as e:
                raise STError(f"bad feedback JSON: {e}")
        fbm = FeedbackModel(plc, rules_of(spec), "feedback").start()
        for c, n, v in events:
            rule = fbm.driven(n)
            if rule:
                raise STError(f"{n} is driven by feedback rule {rule!r}; it cannot be set")
    cols = list(plc.snapshot())
    rows = []
    for cyc in range(args.cycles):
        for c, n, v in events:
            if c == cyc:
                plc.set_input(n, v)
        plc.scan(1)
        rows.append([plc.cycles, plc.time_ms] + [plc.snapshot()[k] for k in cols])
        fbm.after_scan()
    out = open(args.trace, "w", newline="", encoding="utf-8") if args.trace else sys.stdout
    w = csv.writer(out)
    w.writerow(["cycle", "time_ms"] + cols)
    w.writerows(rows)
    if args.trace:
        out.close()
    return 0


def _provider(a):
    """--provider / --model / --base-url / --max-tokens → Provider;服務忙碌而自動重試(QA5)時在 stderr 說明在等什麼。"""
    prov = get_provider(a.provider, model=a.model, base_url=a.base_url, max_tokens=a.max_tokens)
    prov.on_retry = lambda i: i["wait_s"] and print(f"info: {retry_text(i)}", file=sys.stderr, flush=True)
    return prov


def gen(args):
    price = _price(args.price) if args.price else None  # 先驗證,格式錯誤時不呼叫 LLM
    req = args.requirement or ""
    if req.startswith("@"):
        with open_text(req[1:]) as f:
            req = f.read()
    spec = unit = None
    if args.unit and not args.spec:
        raise STError("--unit 要與 --spec 一起使用")
    if args.spec:  # E14:控制規格 → prompt 區段、點位表(未給 --tags 時)、不變式、程式與規格一致檢查
        from .spec import load_spec, refuse_errors
        from .spec_assets import pick_unit
        spec = load_spec(args.spec)
        unit = pick_unit(spec, args.unit)
        refuse_errors(spec, unit)  # 不呼叫 LLM
        if not req.strip():
            req = unit.get("description") or ""
    if not req.strip():
        raise STError("需要需求文字(或 --spec 的單元有 description)")
    tags = ""
    if args.tags:
        with open_text(args.tags) as f:
            text = f.read()
        validate_tags(text)  # U2:點位表有錯誤時不呼叫 LLM
        tags = tags_to_var_blocks(text)
    elif spec and unit["io"]:
        from .spec import unit_tags_csv
        text = unit_tags_csv(unit)
        validate_tags(text)
        tags = tags_to_var_blocks(text)
    prov = _provider(args)
    ctx = None
    if args.index:
        ctx = VectorStore.load(args.index).context(req, args.top_k)
        if not ctx:
            print("warning: RAG found no relevant passages", file=sys.stderr)
    scenario = None
    if args.scenario:
        with open_text(args.scenario) as f:
            scenario = f.read()
    spec_text = extra = None
    if spec:
        from .spec import check_program
        from .spec_assets import invariants, merge_invariants, prompt_section, scenario_skeleton
        spec_text = prompt_section(spec, unit)
        if scenario is not None:
            scenario = merge_invariants(scenario, spec, unit)
        elif invariants(unit):  # 沒有情境時以規格的情境骨架驗證(沒有 expect 的步驟只檢查互鎖不變式)
            scenario = scenario_skeleton(spec, unit)
        extra = lambda code: check_program(spec, code, unit=unit["name"])  # noqa: E731
    meter = UsageMeter(prov)
    try:
        code, issues, rounds = generate_checked(prov, req, tags, args.profile, ctx, args.max_rounds, scenario,
                                                spec_text=spec_text, extra_check=extra)
    finally:  # U3a:失敗(例:回應被截斷)前已呼叫的 token 也已計費,一併列出
        if meter.calls:
            print(usage_line(meter.totals(), price), file=sys.stderr)
    if spec:  # 檔頭附規格的點位極性 / 安全責任(假設檢核卡、匯出檔都帶著);問題的行號以附檔頭後的程式為準
        from dataclasses import replace
        from .spec_assets import apply_header
        bare, code = code, apply_header(code, spec, unit)
        moved = code.count("\n") - bare.count("\n")
        issues = [replace(i, line=i.line + moved) if i.line else i for i in issues]
    if rounds:
        print(f"info: auto-repair used {rounds} round(s)", file=sys.stderr)
    for i in issues:
        print(i, file=sys.stderr)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(code)
    else:
        sys.stdout.write(code)
    return 1 if any(i.severity == "error" for i in issues) else 0


def _price(text):
    """--price 輸入,輸出(USD / 百萬 token,依官方價目自行填入)→ (float, float)。"""
    pin, sep, pout = text.partition(",")
    try:
        p = (float(pin), float(pout))
    except ValueError:
        p = None
    if not sep or p is None or min(p) < 0:
        raise STError(f"--price must be INPUT,OUTPUT in USD per million tokens (e.g. 3,15), got {text!r}")
    return p


def usage_line(u, price=None):
    """U3a:`info: tokens 輸入 1,234 / 輸出 567(2 次呼叫)· 估算 $0.0122`;服務端未回報用量時明確說明。"""
    if not u.get("reported"):
        return f"info: tokens 未回報({u['calls']} 次呼叫;此服務的回應沒有附 token 用量)"
    s = (f"info: tokens 輸入 {u['input_tokens']:,} / 輸出 {u['output_tokens']:,}({u['calls']} 次呼叫"
         + (f",其中 {u['calls'] - u['reported']} 次未回報用量" if u["reported"] < u["calls"] else "") + ")")
    if price:
        s += f" · 估算 ${(u['input_tokens'] * price[0] + u['output_tokens'] * price[1]) / 1e6:.4f}"
    return s


NON_LOCAL_WARNING = ("警告:Web UI 沒有登入驗證,任何連得到此位址的人都能使用;若伺服器環境變數設有 LLM API 金鑰,"
                     "他人也能用它呼叫 LLM。請只在信任的網路使用,Docker 建議 -p 127.0.0.1:8765:8765。")


def _prog():
    """`pip install .` 後的指令名為 plc-st;原始碼執行時為 python -m plc_st。"""
    name = os.path.basename(sys.argv[0] or "")
    return "plc-st" if name.startswith("plc-st") else "python -m plc_st"


def test_cmd(a):
    """plc-st test:情境結果 + CASE 狀態覆蓋率(E4);--require-coverage 未達門檻時 exit 1。"""
    if a.require_coverage is not None and not 0 <= a.require_coverage <= 100:
        raise STError("--require-coverage must be between 0 and 100")
    with open_text(a.file) as f:
        src = f.read()
    if a.pou:  # E8a:FB / FUNCTION 單元測試(自動產生測試外殼,情境用 FB 的參數名稱)
        from .workspace import fit_scenario, harness
        raw, src = src, harness(src, a.pou)
    analog = None
    if getattr(a, "rack", None):  # E11 H4:機架組態的類比量程 → 情境可寫工程值 / 斷線
        from .parser import parse
        from .rack import addressing_for, analog_map, build
        with open_text(a.rack) as f:
            rk = build(f.read())
        errs = [i["msg"] for i in rk.issues if i["severity"] == "error"]
        if errs:
            raise STError(f"機架組態有 {len(errs)} 個錯誤,請先修正(plc-st hw check):" + ";".join(errs[:3]))
        analog = analog_map(rk, parse(src), addressing_for(a.profile) if a.profile else "s7")
    with open_text(a.scenario) as f:
        scen = f.read()
    if a.unit and not a.spec:
        raise STError("--unit 要與 --spec 一起使用")
    if a.spec:  # E14:加上規格互鎖產生的逐週期不變式
        from .spec import load_spec, refuse_errors
        from .spec_assets import find_unit, merge_invariants
        sp = load_spec(a.spec)
        refuse_errors(sp, item="interlock", what="驗證")  # 看不懂的互鎖不能略過後顯示 PASS
        for u in sp["units"]:
            for it in u["interlocks"]:
                if str(it.get("expr") or "").strip().upper() in ("", "TBD"):
                    print(f"說明:[{u['name']}] 互鎖「{it.get('name') or '(未命名)'}」還沒寫成條件(TBD),這次沒有檢查", file=sys.stderr)
        fbs = {u["name"] for u in (find_unit(sp, n) for n in re.findall(r"\bFUNCTION_BLOCK\s+(\w+)", src, re.I)) if u}
        if len(fbs) > 1 and not a.unit and not a.pou:           # E17:多單元合併檔 → 全部單元的互鎖
            from .spec_edit import merge_plant_invariants
            scen, notes = merge_plant_invariants(scen, sp, src)
            for t in notes:
                print("說明:" + t, file=sys.stderr)
        elif a.pou and not a.unit and find_unit(sp, a.pou):     # 單元測試:FB 內部常數換成數值
            scen = merge_invariants(scen, sp, find_unit(sp, a.pou), inline=True)
        else:
            scen = merge_invariants(scen, sp, a.unit or _only_unit(a.spec, src), inline=bool(a.pou))
    if a.pou:
        scen = fit_scenario(scen, raw, a.pou)
    t0 = time.monotonic()
    res = run_scenario_full(src, scen, profile=a.profile, fast=not a.no_fast, analog=analog)
    secs = time.monotonic() - t0
    if a.pou:                                   # 單元測試:覆蓋率只算受測的 POU(檔案裡的其他 POU 沒有執行)
        from .coverage import only
        res["coverage"] = only(res["coverage"], a.pou)
    fails, cov, ff = failures(res["steps"]), res["coverage"], res["fast_forward"]
    low = (a.require_coverage is not None and cov["percent"] is not None
           and cov["percent"] < a.require_coverage)
    if a.json:
        out = {"passed": not fails, "failures": fails, "coverage": cov, "steps": res["steps"],
               "fast_forward": ff, "feedback": res["feedback"], "analog": res["analog"]}
        print(json.dumps(json_safe(out), ensure_ascii=False, indent=1, default=str))
        return 1 if fails or low else 0
    if ff["cycles"] >= LONG_CYCLES:  # E6 長時程情境:印出模擬時間與快轉統計(短情境輸出與之前相同)
        print(long_run_line(ff, res["steps"][-1]["t_ms"] if res["steps"] else 0, secs))
    if res["feedback"]:  # E7:有設備回授規則時印出規則數與觸發次數
        print(feedback_line(res["feedback"]))
    if res["analog"]:  # E11 H4:類比通道量程 / 工程值
        print("類比通道:" + ";".join(f"{n} {d}" for n, d in res["analog"].items()))
    for x in fails:
        if "cycle" in x:
            print(f"FAIL step {x['step']}: {x['var']} violated at cycle {x['cycle']}")
        else:
            got = x.get("actual_text", x["actual"])  # 列舉變數顯示成員名稱
            print(f"FAIL step {x['step']}: {x['var']} expected {x['expected']!r} got {got!r}")
    print("PASS" if not fails else f"{len(fails)} failure(s)")
    if cov["total"] or a.require_coverage is not None:
        for line in coverage_lines(cov):
            print(line)
    if low:
        print(f"FAIL coverage: {cov['percent']:g}% < {a.require_coverage:g}%")
    return 1 if fails or low else 0


def scenario_brief(res):
    """`單元情境 PASS 4/4 · CASE 3/3(100%)`(E8a 工作區每個 POU 的結果摘要)。"""
    if not res:
        return ""
    steps, fails, cov = res["steps"], failures(res["steps"]), res["coverage"]
    s = f"情境 PASS {len(steps)}/{len(steps)}" if not fails else f"情境 {len(fails)} 項不符"
    if cov["total"]:
        s += f" · CASE {cov['covered']}/{cov['total']}({cov['percent']:g}%)"
    return s


def workspace_cmd(a):
    """plc-st workspace:依工作區 JSON 逐一產生 / 驗證 POU(FB 先、PROGRAM 最後),全部通過後合併輸出。"""
    from .workspace import KIND_WORD, generate_workspace, load_workspace
    spec, pous = load_workspace(a.file)
    profile = a.profile or spec.get("profile") or "iec"
    get_profile(profile)
    tags = ""
    if spec.get("tags_text"):
        validate_tags(spec["tags_text"])
        tags = tags_to_var_blocks(spec["tags_text"])
    price = _price(a.price) if a.price else None
    need_llm = any(isinstance(p, dict) and not p.get("code") for p in pous)
    prov = _provider(a) if need_llm else None
    ctx = None
    if a.index:
        store = VectorStore.load(a.index)
        ctx = lambda req: store.context(req, a.top_k)  # noqa: E731
    max_rounds = a.max_rounds if a.max_rounds is not None else int(spec.get("max_rounds", 3))
    total = len(pous)
    done = [0]

    def on_event(ev):
        if ev["type"] != "pou_done" or a.json:
            return
        done[0] += 1
        ne = sum(i.severity == "error" for i in ev["issues"])
        src = "既有程式" if ev["source"] == "given" else "LLM 產生"
        word = KIND_WORD[ev["kind"]]
        parts = [f"修正 {ev['rounds']} 輪"] if ev["rounds"] else []
        parts.append(f"check {ne} error / {len(ev['issues']) - ne} warning")
        if ev["scenario"]:
            parts.append(("單元" if ev["kind"] != "program" else "整合") + scenario_brief(ev["scenario"]))
        mark = "✘" if ne else "✔"
        print(f"[{done[0]}/{total}] {mark} {word} {ev['name']}({src})· " + " · ".join(parts), file=sys.stderr)
        for i in ev["issues"]:
            print(f"    {i}", file=sys.stderr)

    if spec.get("spec_data"):
        from .spec import refuse_errors
        refuse_errors(spec["spec_data"])
    meter = UsageMeter(prov) if prov else None
    try:
        res = generate_workspace(prov, pous, tags, profile, ctx, max_rounds, on_event, spec=spec.get("spec_data"))
    finally:
        if meter and meter.calls:
            print(usage_line(meter.totals(), price), file=sys.stderr)
    if a.out_dir:
        os.makedirs(a.out_dir, exist_ok=True)
        for r in res["pous"]:
            with open(os.path.join(a.out_dir, f"{r['name']}.st"), "w", encoding="utf-8") as f:
                f.write(r["code"])
    if a.json:
        out = {"ok": res["ok"], "failed": res["failed"], "code": res["code"],
               "issues": [str(i) for i in res["issues"]],
               "pous": [{**{k: r[k] for k in ("kind", "name", "source", "code", "rounds")},
                         "issues": [str(i) for i in r["issues"]],
                         "scenario": None if not r["scenario"] else
                         {"passed": not failures(r["scenario"]["steps"]), "failures": failures(r["scenario"]["steps"]),
                          "coverage": r["scenario"]["coverage"]}} for r in res["pous"]]}
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
        return 0 if res["ok"] else 1
    if not res["ok"]:
        print(f"工作區中止:{res['failed']} 驗證未通過(修正輪數用完),後續 POU 未產生", file=sys.stderr)
        return 1
    for i in res["issues"]:
        print(i, file=sys.stderr)
    n = res["code"].count("\n")
    print(f"工作區完成:{len(res['pous'])} 個 POU 已驗證,合併 {n} 行" + (f" → {a.output}" if a.output else ""),
          file=sys.stderr)
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(res["code"])
    else:
        sys.stdout.write(res["code"])
    return 1 if any(i.severity == "error" for i in res["issues"]) else 0


def merge_cmd(a):
    """plc-st merge:多個 POU 檔合併成一份(依相依順序:TYPE / FB / FUNCTION 在前、PROGRAM 最後)並檢查。"""
    from .workspace import merge
    srcs = []
    for path in a.files:
        with open_text(path) as f:
            srcs.append((os.path.basename(path), f.read()))
    code = merge(srcs)
    issues = check(code, a.profile)
    for i in issues:
        print(i, file=sys.stderr)
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(code)
        print(f"merged {len(srcs)} file(s) -> {a.output}", file=sys.stderr)
    else:
        sys.stdout.write(code)
    return 1 if any(i.severity == "error" for i in issues) else 0


def asm_count(path):
    from .assumptions import extract
    with open_text(path) as f:
        return len(extract(f.read()))


def assumptions_cmd(a):
    """E10(U7):`plc-st assumptions prog.st [--json]` 列出現場假設(資訊性質,一律 exit 0)。"""
    from .assumptions import summary
    with open_text(a.file) as f:
        s = summary(f.read())
    if a.json:
        print(json.dumps(s, ensure_ascii=False, indent=1))
        return 0
    if not s["items"]:
        print("程式中沒有假設註解。建議在檔頭以 (* ASSUMPTIONS: - … *) 列出停止鈕 NO / NC、急停迴路、"
              "感測器極性、換相死區等程式依賴的現場條件,匯出前逐項確認。")
        return 0
    print(f"現場電氣 / 接線假設 {s['count']} 項(上機前請逐項到現場確認接線與設定):")
    for x in s["items"]:
        print(f"  [ ] 第 {x['line']} 行  {x['text']}")
    return 0


def hw_rack_cmd(a):
    """E11 H2:`plc-st hw check rack.json [--tags points.csv]`、`plc-st hw assign rack.json --tags points.csv [-o]`;
    E11 H5:`plc-st hw sheet rack.json [-o sheet.md]`。"""
    from .rack import assign, build, format_rack, format_tags, report, sheet
    with open_text(a.rack) as f:
        rack = build(f.read())
    if a.hw_cmd == "sheet":
        md = sheet(rack, a.rack)
        if a.output:
            with open(a.output, "w", encoding="utf-8", newline="\n") as f:
                f.write(md)
            print(f"wrote {a.output}", file=sys.stderr)
        else:
            sys.stdout.write(md)
        return 0
    text = None
    if a.tags:
        with open_text(a.tags) as f:
            text = f.read()
    if a.hw_cmd == "assign":
        if rack.summary()["errors"]:
            sys.stderr.write(format_rack(rack, a.rack))
            raise STError("機架組態有錯誤,請先修正再配置位址")
        out, done, skipped = assign(rack, text, a.addressing)
        for ln, name, addr, ch in done:
            print(f"  line {ln}: {name} → {addr}({ch})", file=sys.stderr)
        for ln, name, why in skipped:
            print(f"  line {ln}: {name} 未配置:{why}", file=sys.stderr)
        print(f"已配置 {len(done)} 個點位、未配置 {len(skipped)} 個(機架 {rack.cpu['id']} + {len(rack.places) - 1} 個模組)",
              file=sys.stderr)
        if a.output:
            with open(a.output, "w", encoding="utf-8", newline="") as f:
                f.write(out)
            print(f"wrote {a.output}", file=sys.stderr)
        else:
            sys.stdout.write(out)
        return 0
    rep = report(rack, text, a.addressing)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        sys.stdout.write(format_rack(rack, a.rack, a.addressing))
        if text is not None:
            sys.stdout.write(format_tags(rep["tags"], a.tags))
    tags = rep.get("tags") or {}
    if rep["rack"]["errors"] or tags.get("errors"):
        return 1
    warned = len(rack.issues) > rep["rack"]["errors"] or tags.get("issues")
    return 1 if a.strict and warned else 0


def hw_cmd(a):
    """E11 H1:`plc-st hw list [--type cpu|sm|sb] [--json]`、`plc-st hw show 型號 [--slot N] [--json]`。"""
    if a.hw_cmd in ("check", "assign", "sheet"):
        return hw_rack_cmd(a)
    from .hwcatalog import format_list, format_show, load, show_data
    cat = load()
    if a.hw_cmd == "list":
        if a.json:
            ents = [e for e in cat.entries if a.type in (None, e["type"])]
            print(json.dumps({"catalog": cat.name, "title": cat.title, "profile": cat.profile,
                              "verified": cat.data["verified"], "source": cat.source_line(),
                              "cpus": [e for e in ents if e["type"] == "cpu"],
                              "modules": [e for e in ents if e["type"] != "cpu"],
                              "positions": cat.data["positions"], "analog_ranges": cat.ranges},
                             ensure_ascii=False, indent=1))
        else:
            sys.stdout.write(format_list(cat, a.type))
        return 0
    e = cat.find(a.model)
    if a.json:
        print(json.dumps(show_data(cat, e, a.slot), ensure_ascii=False, indent=1))
    else:
        sys.stdout.write(format_show(cat, e, a.slot))
    return 0


def feedback_line(rules):
    """`設備回授 2 條規則 · 觸發 6 次(煞車放開 4、夾爪到位 2)· 結束時停用:煞車放開`。"""
    n = sum(x["fires"] for x in rules)
    s = f"設備回授 {len(rules)} 條規則 · 觸發 {n} 次(" + "、".join(f"{x['name']} {x['fires']}" for x in rules) + ")"
    off = [x["name"] for x in rules if not x["enabled"]]
    return s + (f"· 結束時停用:{'、'.join(off)}" if off else "")


def build_parser():
    """指令列 parser(D2:手冊的指令範例以它逐行解析,確保文件裡的旗標都存在)。"""
    p = argparse.ArgumentParser(prog=_prog(), description="PLC Structured Text(IEC 61131-3)產生、檢查、模擬、情境測試與多廠牌匯出")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="在虛擬 PLC 執行 ST 並輸出每週期 trace(CSV)")
    r.add_argument("file")
    r.add_argument("--cycles", type=int, default=10)
    r.add_argument("--scan-ms", type=int, default=10)
    r.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="第 0 週期前設定")
    r.add_argument("--at", action="append", default=[], metavar="CYCLE:NAME=VALUE", help="指定週期前設定")
    r.add_argument("--profile", default="iec", help="廠牌 profile(見 `profiles` 指令)")
    r.add_argument("--trace", help="寫入 CSV 檔(預設 stdout)")
    r.add_argument("--feedback", metavar="JSON", help="設備回授規則(JSON 規則清單,或含 \"feedback\" 的情境檔)")
    c = sub.add_parser("check", help="靜態檢查 ST(未宣告變數、型別、輸入被寫入、廠牌型別限制)")
    c.add_argument("file")
    c.add_argument("--profile", help="廠牌 profile(預設 iec;指定 --rack 時預設為機架的 profile,例 siemens-s7-1200)")
    c.add_argument("--rack", metavar="JSON", help="機架組態(E11 H2):AT 位址與機架模組通道交叉檢查,警告以 hw: 開頭")
    c.add_argument("--spec", metavar="JSON", help="控制規格(E13):程式與規格一致(I/O 宣告、設定值 / 逾時常數、停止輸入極性、"
                                                  "hardwired 輸出),訊息以 spec 開頭")
    c.add_argument("--unit", help="與 --spec 一起用:規格中的單元名稱(預設依 POU 名稱對應)")
    sp = sub.add_parser("spec", help="控制規格(E13 / E14):完整度檢查、簽核、轉成點位表 / 情境骨架 / prompt 區段 / 檔頭")
    sps = sp.add_subparsers(dest="spec_cmd", required=True)
    spc = sps.add_parser("check", help="規格完整度:TBD / 沒有來源的數值、互鎖引用不存在的點位、安全功能責任、NC 輸入斷線狀態"
                                       "→ 完整度百分比與待補清單;規格有錯 exit 1(--strict:未達 100%% 也 exit 1)")
    spc.add_argument("file")
    spc.add_argument("--json", action="store_true", help="輸出 JSON")
    spc.add_argument("--strict", action="store_true", help="完整度未達 100%% 或簽核失效時 exit 1")
    sps_ = sps.add_parser("sign", help="簽核:寫入 signoff(姓名、日期、規格內容雜湊);規格之後再改變,簽核即失效")
    sps_.add_argument("file")
    sps_.add_argument("--by", required=True, help="簽核人")
    sps_.add_argument("--date", help="日期(預設今天,YYYY-MM-DD)")
    sps_.add_argument("-o", "--output", help="輸出檔(預設覆寫原檔)")
    sss = sps.add_parser("scenario", help="規格 → 情境骨架 JSON(E14):互鎖 → 逐週期不變式、啟停順序 / 逾時 / 停止輸入觸發與復歸 / "
                                          "類比斷線各一步(每步 todo 寫明要補的 set / expect),可直接 plc-st test")
    sss.add_argument("file")
    sss.add_argument("--unit", help="單元名稱(規格只有一個單元時可省略)")
    sss.add_argument("--scan-ms", type=int, default=100)
    sss.add_argument("-o", "--output", help="輸出 JSON 檔(預設 stdout)")
    ssp = sps.add_parser("prompt", help="規格 → 送給 LLM 的「CONTROL SPECIFICATION」區段(E14,generate --spec 使用)")
    ssp.add_argument("file")
    ssp.add_argument("--unit", help="單元名稱(規格只有一個單元時可省略)")
    ssh = sps.add_parser("header", help="規格 → 程式檔頭的假設 / 安全責任註解(E14);--st 指定程式時輸出加上檔頭後的程式")
    ssh.add_argument("file")
    ssh.add_argument("--unit", help="單元名稱(規格只有一個單元時可省略)")
    ssh.add_argument("--st", metavar="FILE", help="要加上檔頭的 ST 程式(已有同一單元的規格檔頭時換成新的)")
    ssh.add_argument("-o", "--output", help="輸出檔(預設 stdout)")
    sdr = sps.add_parser("draft", help="AI 規格訪談(E15):客戶需求文字 → LLM 擬出單元拆解、控制系統規劃(I/O 估算 → 建議的 S7-1200 機架)"
                                       "與每個單元的規格草稿;數值與極性一律 TBD 並列出待確認問題(LLM 填了沒有來源的內容會改回 TBD)")
    sdr.add_argument("requirement", help="客戶需求文字,或 @檔案 讀取")
    sdr.add_argument("--provider", default="ollama", help="gemini|openai|claude|ollama|mock(離線示範)")
    sdr.add_argument("--model")
    sdr.add_argument("--base-url")
    sdr.add_argument("--max-tokens", type=int, metavar="N")
    sdr.add_argument("--spare", type=int, default=20, metavar="PCT", help="I/O 預留百分比(預設 20)")
    sdr.add_argument("--rack-out", metavar="JSON", help="另存建議的機架組態(可給 hw check / tags --rack / 模擬頁使用)")
    sdr.add_argument("-o", "--output", help="輸出規格 JSON(預設 stdout)")
    srf = sps.add_parser("refine", help="帶入人的回答再整理(E15):帶 target 的題目以確定性規則寫回欄位(來源 user),"
                                        "有 --provider 時再請 LLM 依回答更新規格(同樣經來源把關);簽核會移除")
    srf.add_argument("file")
    srf.add_argument("--answers", metavar="FILE", help="回答檔:JSON {\"Q1\": \"…\"} 或每行「Q1: 回答」")
    srf.add_argument("--answer", action="append", default=[], metavar="Qn=TEXT", help="單題回答(可重複)")
    srf.add_argument("--provider", help="省略時只做確定性寫回,不呼叫 LLM")
    srf.add_argument("--model")
    srf.add_argument("--base-url")
    srf.add_argument("--max-tokens", type=int, metavar="N")
    srf.add_argument("--rack-out", metavar="JSON", help="另存建議的機架組態")
    srf.add_argument("-o", "--output", help="輸出檔(預設覆寫原檔)")
    spt = sps.add_parser("tags", help="單元的 io → 點位表 CSV(含 contact / active / fail_state / safety 欄位)")
    spt.add_argument("file")
    spt.add_argument("--unit", help="單元名稱(規格只有一個單元時可省略)")
    spt.add_argument("-o", "--output", help="輸出 CSV 檔(預設 stdout)")
    srn = sps.add_parser("rename-unit", help="單元改名(E16b)")
    smg = sps.add_parser("merge-units", help="把單元併入另一個單元(E16b);同名項目內容不一致時列出衝突、規格不變")
    srp = sps.add_parser("replan", help="點位改變後重新估算 I/O 與建議機架,沒有位址的點位配置到空通道(E16b;既有位址保留)")
    sws = sps.add_parser("workspace", help="依單元建立多 POU 工作區(E16b):每個單元一個 FUNCTION_BLOCK(需求與單元情境由規格產生),"
                                           "主程式為自動產生的接線程式;輸出可直接給 plc-st workspace")
    for x in (srn, smg, srp, sws):
        x.add_argument("file")
    srn.add_argument("--unit", required=True, help="要改名的單元")
    srn.add_argument("--name", required=True, help="新名稱")
    smg.add_argument("--unit", required=True, help="要併入的單元(合併後移除)")
    smg.add_argument("--into", required=True, help="目標單元")
    srp.add_argument("--spare", type=int, metavar="PCT", help="I/O 預留百分比(預設沿用規格,沒有時 20)")
    srp.add_argument("--rack-out", metavar="JSON", help="另存建議的機架組態")
    for x in (srn, smg, srp):
        x.add_argument("-o", "--output", help="輸出檔(預設覆寫原檔)")
    sws.add_argument("--program", default="Main", help="主程式名稱(預設 Main)")
    sws.add_argument("--profile", default="siemens-s7-1200", help="工作區的廠牌 profile(預設 siemens-s7-1200)")
    sws.add_argument("-o", "--output", help="輸出工作區 JSON(預設 stdout)")
    t = sub.add_parser("tags", help="CSV 點位表 → VAR 宣告,或以 --format 匯出各廠牌標籤表")
    t.add_argument("file")
    t.add_argument("--format", help="tia(xlsx)|logix(CSV)|gxworks|sysmac|codesys(GVL);省略則輸出 VAR 宣告")
    t.add_argument("-o", "--output", help="輸出檔(tia 必填,因為是 xlsx 二進位)")
    t.add_argument("--addressing", choices=["iec", "s7"],
                   help="點位表位址的定址:iec(預設,%%QW2=第 2 個 word)| s7(%%QW2=位元組 2;指定 --rack 時預設);"
                        "匯出時換成目標廠牌定址")
    t.add_argument("--logix-slots", help="logix:為 BOOL 位元位址建立 ALIAS,例 I=1,Q=2 → Local:1:I.Data.n")
    t.add_argument("--rack", metavar="JSON",
                   help="機架組態(E11 H5,搭配 --format tia):沒有位址的 BOOL 輸入 / 輸出依機架配置到空的 DI / DQ 通道"
                        "(同 hw assign)、類比點註解附量程與工程值、位址與機架交叉檢查(hw: 警告);其他格式只提醒沒有套用")
    g = sub.add_parser("generate", help="呼叫 LLM 產生 ST,並以靜態檢查驗證(輸出到 stdout 或 -o)")
    g.add_argument("requirement", nargs="?", help="需求文字,或 @檔案 讀取(有 --spec 時可省略,改用單元的 description)")
    g.add_argument("--provider", default="ollama", help="gemini|openai|claude|ollama|mock(離線示範)")
    g.add_argument("--model")
    g.add_argument("--base-url")
    g.add_argument("--tags", help="CSV 點位表")
    g.add_argument("--profile", default="iec")
    g.add_argument("--index", help="RAG 索引檔(`index` 指令建立),檢索結果注入 prompt")
    g.add_argument("--top-k", type=int, default=4)
    g.add_argument("--max-rounds", type=int, default=3, help="check 有 error 時回饋 LLM 修正的最大次數(0=不修正)")
    g.add_argument("--max-tokens", type=int, metavar="N",
                   help="LLM 單次回應的輸出 token 上限(Claude 預設 32000,其他 provider 預設沿用服務端設定);回應被截斷時調高")
    g.add_argument("--scenario", help="情境腳本 JSON;check 通過後在虛擬 PLC 驗證,不符則回饋 LLM 修正")
    g.add_argument("--spec", metavar="JSON",
                   help="控制規格(E14):prompt 加「CONTROL SPECIFICATION」區段、未給 --tags 時用規格的點位、"
                        "互鎖成為情境不變式(沒有 --scenario 時用規格的情境骨架)、程式與規格不一致的 error 回饋修正、"
                        "輸出檔頭附點位極性與安全責任")
    g.add_argument("--unit", help="與 --spec 一起用:規格中的單元名稱(規格只有一個單元時可省略)")
    g.add_argument("--price", metavar="IN,OUT",
                   help="估算費用:輸入,輸出 USD/百萬 token(依官方價目自行填入,例 3,15);結束時與 token 用量一起印出")
    g.add_argument("-o", "--output")
    s = sub.add_parser("test", help="以情境腳本(JSON:輸入時序+預期輸出)驗證 ST;有不符則 exit 1;結束後列出 CASE 狀態覆蓋率")
    s.add_argument("file")
    s.add_argument("scenario")
    s.add_argument("--profile")
    s.add_argument("--require-coverage", type=float, nargs="?", const=100.0, metavar="PCT",
                   help="CASE 狀態覆蓋率未達 PCT%%(預設 100)時 exit 1")
    s.add_argument("--json", action="store_true", help="以 JSON 輸出 passed / failures / steps / coverage")
    s.add_argument("--pou", metavar="NAME",
                   help="單元測試 FUNCTION_BLOCK / FUNCTION NAME(自動產生測試外殼,情境用 FB 的參數名稱 set / expect)")
    s.add_argument("--spec", metavar="JSON", help="控制規格(E14):情境加上規格互鎖產生的逐週期不變式(名稱以「規格:」開頭)")
    s.add_argument("--unit", help="與 --spec 一起用:規格中的單元名稱(預設依 POU 名稱對應)")
    s.add_argument("--no-fast", action="store_true",
                   help="關閉計時器快轉(E6),每個掃描週期都實際執行(結果相同,只是較慢;用於比對)")
    s.add_argument("--rack", metavar="JSON",
                   help="機架組態(E11 H4):AT 位址接到類比通道的變數依組態量程 / 工程值換算,情境可寫 "
                        "{\"eng\": 50}、{\"mA\": 12}、\"wire_break\"(情境的 analog 設定優先)")
    w = sub.add_parser("workspace", help="多 POU 工作區:依 JSON 逐一產生 / 驗證 FB(可附單元情境),再組裝 PROGRAM 並合併")
    w.add_argument("file", help="工作區 JSON(pous:kind / name / requirement 或 file / scenario)")
    w.add_argument("--provider", default="ollama", help="gemini|openai|claude|ollama|mock;所有 POU 都給 file 時不呼叫 LLM")
    w.add_argument("--model")
    w.add_argument("--base-url")
    w.add_argument("--max-tokens", type=int, metavar="N")
    w.add_argument("--profile", help="廠牌 profile(預設取工作區 JSON 的 profile,再不然 iec)")
    w.add_argument("--max-rounds", type=int, help="每個 POU 的修正輪數(預設取 JSON 的 max_rounds,再不然 3)")
    w.add_argument("--index", help="RAG 索引檔,每個 POU 以其需求檢索")
    w.add_argument("--top-k", type=int, default=4)
    w.add_argument("--price", metavar="IN,OUT", help="估算費用用的單價(USD / 百萬 tokens)")
    w.add_argument("--out-dir", help="另把每個 POU 寫成 <名稱>.st")
    w.add_argument("--json", action="store_true", help="以 JSON 輸出每個 POU 的程式碼、問題與情境結果")
    w.add_argument("-o", "--output", help="合併後的原始碼(預設 stdout)")
    mg = sub.add_parser("merge", help="多個 POU 檔合併成一份 ST(依相依順序重排,PROGRAM 最後)並檢查")
    mg.add_argument("files", nargs="+")
    mg.add_argument("--profile", default="iec")
    mg.add_argument("-o", "--output")
    ix = sub.add_parser("index", help="把文件(檔案/資料夾)建成 RAG 索引 JSON")
    ix.add_argument("paths", nargs="*", help="文件檔案或資料夾(可多個)")
    ix.add_argument("--sample", action="store_true",
                    help="加入隨套件安裝的範例廠內 SOP(虛構;同 Web UI「文件」頁「載入範例廠內 SOP」)")
    ix.add_argument("-o", "--output", required=True)
    ix.add_argument("--embedder", help="dense embedding:hash|openai|ollama|gemini(預設 TF-IDF)")
    ix.add_argument("--embed-model")
    ix.add_argument("--embed-base-url")
    q = sub.add_parser("search", help="查詢 RAG 索引")
    q.add_argument("index")
    q.add_argument("query")
    q.add_argument("--top-k", type=int, default=4)
    e = sub.add_parser("export", help="匯出 ST:plcopen(XML)|scl(Siemens)|l5x(Rockwell)|gxworks(Mitsubishi)|sysmac(Omron)|st")
    e.add_argument("file")
    e.add_argument("--format", default="plcopen")
    e.add_argument("-o", "--output")
    e.add_argument("--validate", action="store_true", help="plcopen:以 TC6 XSD 驗證(需 lxml),失敗 exit 1")
    e.add_argument("--spec", metavar="JSON", help="控制規格(E14):匯出檔附點位極性與安全責任清單(放進 PROGRAM 本體的假設註解)")
    e.add_argument("--unit", help="與 --spec 一起用:規格中的單元名稱(預設依 PROGRAM 名稱對應)")
    am = sub.add_parser("assumptions", help="列出程式註解中的現場電氣 / 接線假設((* ASSUMPTIONS: … *) 等),上機前逐項確認")
    am.add_argument("file")
    am.add_argument("--json", action="store_true", help="輸出 JSON(items:text / line / key、logic、count)")
    ev = sub.add_parser("eval", help="LLM 產生 ST 評測(14 功能案例 + 30 題實務題庫 = 44 題,可多模型對照、重複執行),"
                                     "輸出 results JSON + report.md")
    ev.add_argument("--provider", default="claude", help="gemini|openai|claude|ollama|mock(離線示範)")
    ev.add_argument("--model", action="append", help="可重複指定以對照多個模型,例:--model claude-haiku-5-5 --model claude-sonnet-5-5")
    ev.add_argument("--repeat", type=int, default=1, help="每個案例重複次數(LLM 輸出不固定,建議 ≥3)")
    ev.add_argument("--suite", default="all", choices=["all", "tc", "bench"],
                    help="all=44 題(預設);tc=TC-01–TC-14 功能案例;bench=BM-01–BM-30 實務題庫")
    ev.add_argument("--cases", help="只跑部分案例,逗號分隔,例:TC-01,TC-04,BM-03")
    ev.add_argument("--max-rounds", type=int, default=2)
    ev.add_argument("--max-tokens", type=int, metavar="N", help="同 gen --max-tokens")
    ev.add_argument("--price", action="append", default=[],
                    help="估算費用:模型=輸入USD/百萬token,輸出USD/百萬token(依官方價目自行填入),可重複")
    ev.add_argument("--profile", default="iec",
                    help="目標 Profile:產生與檢查都用它(system prompt 帶入平台規則),報告列出方言警告數;"
                         "TC-07 / TC-08 固定 S7-1200 / Rockwell")
    ev.add_argument("--out", default="eval_out", help="輸出資料夾(會建立時間戳子資料夾)")
    bm = sub.add_parser("bench", help="驗證實務工控題庫參考解(plc_st/benchmark_tasks:點位表、check、情境含逐週期互鎖、多廠牌匯出)")
    bm.add_argument("--tasks", help="只驗證部分題目,逗號分隔,例:BM-01,BM-03")
    bm.add_argument("--no-xsd", action="store_true", help="略過 PLCopen TC6 XSD 驗證(未安裝 lxml 時)")
    bm.add_argument("-v", "--verbose", action="store_true", help="通過的題目也列出未成功的匯出格式")
    sub.add_parser("profiles", help="列出可用的廠牌 profile")
    hw = sub.add_parser("hw", help="硬體型錄:S7-1200 CPU、擴充模組 SM、訊號板 SB 的點數、訂貨號、預設位址與類比量程"
                                   "(數字摘自公開手冊,待實機);機架組態的位址配置與點位表交叉檢查")
    hws = hw.add_subparsers(dest="hw_cmd", required=True)
    hl = hws.add_parser("list", help="列出型錄與預設位址表")
    hl.add_argument("--type", choices=["cpu", "sm", "sb"], help="只列出一類(cpu / sm 擴充模組 / sb 訊號板)")
    hl.add_argument("--json", action="store_true", help="輸出 JSON(cpus / modules / positions / analog_ranges)")
    hs = hws.add_parser("show", help="一個型號的詳細資料:預設位址、類比量程與原始值範圍、擴充數、尺寸、來源表號")
    hs.add_argument("model", help="型號代號、名稱或訂貨號,例:\"CPU 1214C DC/DC/DC\"、\"SM 1231 AI4\"、6ES7232-4HB32-0XB0")
    hs.add_argument("--slot", type=int, help="擴充模組(SM)所在插槽 2–9(預設 2),決定預設位址")
    hs.add_argument("--json", action="store_true", help="輸出 JSON")
    hc = hws.add_parser("check", help="機架組態(CPU + 訊號板 + 各插槽模組)→ 位址配置與組態檢查;加 --tags 與點位表交叉檢查(E11 H2)")
    hc.add_argument("rack", help="機架組態 JSON,例:examples/rack/s7_1200_demo.json")
    hc.add_argument("--tags", help="點位表 CSV:位址是否在模組通道上、數位 / 類比種類與型別、重複通道、點數")
    hc.add_argument("--addressing", default="s7", choices=["s7", "iec"],
                    help="點位表位址的定址:s7(預設,%%IW64 = 位元組 64)| iec(%%IW32 = 第 32 個 word = 位元組 64)")
    hc.add_argument("--json", action="store_true", help="輸出 JSON(rack / channels / tags)")
    hc.add_argument("--strict", action="store_true", help="有警告也以 exit 1 結束(CI 用)")
    hsh = hws.add_parser("sheet", help="實機對照表(Markdown,E11 H5):HV-S11 每個模組的預期位址、HV-S12 每個類比通道的"
                                       "測試點與預期原始值 / 輸出,「實際」欄留給 TIA Portal / 實機填寫")
    hsh.add_argument("rack", help="機架組態 JSON")
    hsh.add_argument("-o", "--output", help="寫入檔案(預設 stdout)")
    ha = hws.add_parser("assign", help="把點位表中沒有位址的 BOOL 輸入 / 輸出依序配置到機架空的 DI / DQ 通道(E11 H2)")
    ha.add_argument("rack", help="機架組態 JSON")
    ha.add_argument("--tags", required=True, help="點位表 CSV")
    ha.add_argument("-o", "--output", help="寫入新的點位表(預設 stdout);配置結果列在 stderr")
    ha.add_argument("--addressing", default="s7", choices=["s7", "iec"],
                    help="寫入的位址格式:s7(預設,%%I0.0)| iec(%%IX0.0)")
    sv = sub.add_parser("serve", help="啟動 Web UI(預設僅 127.0.0.1)")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--host", default="127.0.0.1",
                    help="綁定位址(預設 127.0.0.1 僅本機);Docker 容器內用 0.0.0.0。Web UI 沒有登入驗證,勿對不信任的網路開放")
    sv.add_argument("--allow-host", action="append", default=[], metavar="NAME",
                    help="允許以這個主機名稱開啟(可重複;經反向代理或轉址服務使用時)。預設只接受本機位址與同一網站送來的請求")
    return p


def _only_unit(spec, src):
    """--spec 沒給 --unit:規格只有一個單元 → 它;否則依程式中的 PROGRAM / FUNCTION_BLOCK 名稱對應。"""
    from .spec import load_spec
    from .spec_assets import find_unit
    sp = load_spec(spec) if isinstance(spec, str) else spec
    if len(sp["units"]) == 1:
        return sp["units"][0]["name"]
    for m in re.finditer(r"\b(?:PROGRAM|FUNCTION_BLOCK)\s+(\w+)", src, re.I):
        u = find_unit(sp, m.group(1))
        if u:
            return u["name"]
    raise STError(f"spec: 程式中找不到規格單元對應的 POU,請用 --unit 指定(有:{', '.join(u['name'] for u in sp['units'])})")


def _spec_interview(a):
    """E15:spec draft / spec refine。"""
    from . import spec_draft as sd
    from .spec import load_spec
    prov = None
    if a.provider:
        prov = _provider(a)
    if a.spec_cmd == "draft":
        req = a.requirement
        if req.startswith("@"):
            with open_text(req[1:]) as f:
                req = f.read()
        spec, rev = sd.draft(prov, req, a.spare)
        out = a.output
    else:
        answers = {}
        with open_text(a.file) as f:
            old = load_spec(f.read(), os.path.dirname(os.path.abspath(a.file)))
        sd.ensure_ids(old)
        ids = [q["id"] for u in old["units"] for q in u["open_questions"]]
        if a.answers:
            with open_text(a.answers) as f:
                got, skipped = sd.read_answers(f.read(), ids)
            if not got:
                raise STError(f"spec refine: {a.answers} 沒有可辨識的回答;每行一題「Q1: 回答」,或 JSON {{\"Q1\": \"回答\"}}")
            for x in skipped:
                print(f"略過(不是「題號: 回答」):{x[:80]}", file=sys.stderr)
            answers.update(got)
        for x in a.answer:
            k, sep, v = x.partition("=")
            if not sep:
                raise STError(f"--answer 格式應為 Qn=回答,得到 {x!r}")
            answers[next((i for i in ids if i.lower() == k.strip().lower()), k.strip())] = v.strip()
        if not answers and prov is None:
            raise STError("spec refine: 需要 --answers / --answer,或 --provider 讓 LLM 重新整理")
        spec, rev, done = sd.refine(old, answers, prov)
        out = a.output or a.file
        for qid, what in done:
            print(f"寫回 {qid}:{what}", file=sys.stderr)
        for x in spec["draft"].get("not_applied") or []:
            print(f"未採用 {x['id']}:{x['msg']}", file=sys.stderr)
        for x in spec["draft"].get("kept") or []:
            print(f"保留:{x}", file=sys.stderr)
    text = json.dumps(spec, ensure_ascii=False, indent=1) + "\n"
    if a.rack_out:
        with open(a.rack_out, "w", encoding="utf-8") as f:
            json.dump(spec["plan"]["rack"], f, ensure_ascii=False, indent=2)
            f.write("\n")
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        print(sd.format_draft(spec, rev), file=sys.stderr)
        print(f"wrote {out}" + (f", {a.rack_out}" if a.rack_out else ""), file=sys.stderr)
    else:
        sys.stdout.write(text)
        print(sd.format_draft(spec, rev), file=sys.stderr)
    return 0


def _spec_edit_cmd(a):
    """E16b:單元改名 / 合併、重新規劃機架、依單元建立多 POU 工作區(與「規格」頁相同的函式)。"""
    from . import spec_edit as se
    from .spec import load_spec
    spec = load_spec(a.file)
    if a.spec_cmd == "workspace":
        ws = se.workspace_from_spec(spec, a.program)
        get_profile(a.profile)
        out = {"description": f"由控制規格「{spec.get('project') or '未命名'}」依單元建立;主程式為自動產生的接線程式,FB 由 LLM 依規格產生"
                              "(或把 requirement 換成 file 使用既有程式)。",
               "profile": a.profile, "tags_csv": ws["tags_csv"], "spec": spec, "pous": ws["pous"]}
        text = json.dumps(out, ensure_ascii=False, indent=1) + "\n"
        for w in ws["warnings"]:
            print(f"warning: {w}", file=sys.stderr)
        if a.output:
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(text)
            print(f"wrote {a.output}({len(ws['pous'])} 個 POU:{'、'.join(p['name'] for p in ws['pous'])})", file=sys.stderr)
        else:
            sys.stdout.write(text)
        return 0
    if a.spec_cmd == "rename-unit":
        spec, notes = se.rename_unit(spec, a.unit, a.name)
    elif a.spec_cmd == "merge-units":
        spec, notes = se.merge_units(spec, a.unit, a.into)
    else:
        spec, notes = se.replan(spec, a.spare)
        notes += (spec["plan"].get("rack_notes") or [])
        if a.rack_out:
            with open(a.rack_out, "w", encoding="utf-8") as f:
                json.dump(spec["plan"]["rack"], f, ensure_ascii=False, indent=2)
                f.write("\n")
    with open(a.output or a.file, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=1)
        f.write("\n")
    for n in notes:
        print(n, file=sys.stderr)
    print(f"wrote {a.output or a.file}" + (";簽核已失效,請重新簽核" if spec.get("signoff") else ""), file=sys.stderr)
    return 0


def spec_cmd(a):
    """E13 / E14 控制規格:check / sign / tags / scenario / prompt / header;E16b:rename-unit / merge-units / replan / workspace。"""
    from .spec import format_spec_check, load_spec, refuse_errors, sign, spec_check, unit_tags_csv
    if a.spec_cmd in ("draft", "refine"):
        return _spec_interview(a)
    if a.spec_cmd in ("rename-unit", "merge-units", "replan", "workspace"):
        return _spec_edit_cmd(a)
    spec = load_spec(a.file)
    if a.spec_cmd == "check":
        res = spec_check(spec)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(format_spec_check(res))
        if any(i["severity"] == "error" for i in res["issues"]):
            return 1
        return 1 if a.strict and (res["percent"] < 100 or res["signoff"][0] != "valid") else 0
    if a.spec_cmd == "sign":
        import datetime as _dt
        with open_text(a.file) as f:
            raw = json.load(f)  # 簽核原始內容(不展開 tags CSV),雜湊與 load_spec 後一致才有意義
        if any(u.get("tags") and not u.get("io") for u in raw.get("units", [])):
            raise STError("spec sign: 單元以 tags 引用 CSV 時無法簽核(CSV 內容不在規格中),請把點位寫進 io")
        out = sign(spec, a.by, a.date or _dt.date.today().isoformat())
        with open(a.output or a.file, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"signed by {out['signoff']['by']} {out['signoff']['date']} hash {out['signoff']['hash']}"
              f" -> {a.output or a.file}")
        return 0
    if a.spec_cmd in ("scenario", "prompt", "header"):
        from .spec_assets import apply_header, header_block, pick_unit, prompt_section, scenario_skeleton
        unit = pick_unit(spec, a.unit)
        if a.spec_cmd != "header":
            refuse_errors(spec, unit, what="轉換")
        if a.spec_cmd == "prompt":
            print(prompt_section(spec, unit))
            return 0
        if a.spec_cmd == "scenario":
            text = json.dumps(scenario_skeleton(spec, unit, a.scan_ms), ensure_ascii=False, indent=1) + "\n"
        elif a.st:
            with open_text(a.st) as f:
                text = apply_header(f.read(), spec, unit)
        else:
            text = header_block(spec, unit) + "\n"
        if a.output:
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(text)
            print(f"wrote {a.output}", file=sys.stderr)
        else:
            sys.stdout.write(text)
        return 0
    units = spec["units"]
    if a.unit:
        units = [u for u in units if u["name"].lower() == a.unit.lower()]
    if len(units) != 1:
        raise STError(f"spec tags: 請用 --unit 指定單元(有:{', '.join(u['name'] for u in spec['units'])})")
    text = unit_tags_csv(units[0])
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote {a.output} ({len(units[0]['io'])} points)", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0


def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        if a.cmd == "profiles":
            for pr in PROFILES.values():
                print(f"{pr.name}\t{pr.overflow}\t{pr.note}")
            return 0
        if a.cmd == "serve":
            from .web import make_server
            srv = make_server(host=a.host, port=a.port, allow_hosts=a.allow_host)
            port = srv.server_address[1]
            if a.host in ("127.0.0.1", "localhost"):
                print(f"serving on http://127.0.0.1:{port}", flush=True)
            else:
                print(f"serving on http://{a.host}:{port}(本機瀏覽器請開 http://127.0.0.1:{port})", flush=True)
                print(NON_LOCAL_WARNING, file=sys.stderr, flush=True)
            try:
                srv.serve_forever()
            except KeyboardInterrupt:
                pass
            return 0
        if a.cmd == "export":
            from .dialect import dialect_issues
            from .export import EXPORT_CARDS, export
            with open_text(a.file) as f:
                src = f.read()
            if a.unit and not a.spec:
                raise STError("--unit 要與 --spec 一起使用")
            if a.spec:  # E14:檔頭附規格的點位極性與安全責任清單(匯出時帶進 PROGRAM 本體)
                from .spec import load_spec
                from .spec_assets import apply_header
                sp = load_spec(a.spec)
                src = apply_header(src, sp, a.unit or _only_unit(sp, src))
            out = export(src, a.format)
            prof = next((p for f, _, _, p in EXPORT_CARDS if f == a.format), None)
            for ln, m in dialect_issues(src, prof) if prof else []:       # 與「匯出」頁卡片相同的廠牌提醒
                print(f"warning: line {ln}: {m}", file=sys.stderr)
            if a.validate:
                if a.format != "plcopen":
                    raise STError("--validate 僅支援 --format plcopen")
                from .export import validate_plcopen
                errs = validate_plcopen(out)
                for m in errs:
                    print(f"schema: {m}", file=sys.stderr)
                if errs:
                    return 1
                print("schema: OK (PLCopen TC6 v2.01)", file=sys.stderr)
            if a.output:
                with open(a.output, "w", encoding="utf-8") as f:
                    f.write(out)
            else:
                sys.stdout.write(out)
            n = asm_count(a.file)
            if n:  # E10(U7):匯出不阻擋,只提醒(Web UI 匯出頁有逐項勾選的檢核卡)
                print(f"info: 程式列出 {n} 項現場電氣 / 接線假設,匯入實機前請逐項確認(plc-st assumptions {a.file})",
                      file=sys.stderr)
            return 0
        if a.cmd == "assumptions":
            return assumptions_cmd(a)
        if a.cmd == "spec":
            return spec_cmd(a)
        if a.cmd == "hw":
            return hw_cmd(a)
        if a.cmd == "check":
            rack = None
            if a.rack:
                from .rack import build
                with open_text(a.rack) as f:
                    rack = build(f.read())
            with open_text(a.file) as f:
                src = f.read()
            issues = check(src, a.profile or (rack.cat.profile if rack else "iec"), rack=rack)
            if a.unit and not a.spec:
                raise STError("--unit 要與 --spec 一起使用")
            if a.spec:
                from .spec import check_program, load_spec
                issues += check_program(load_spec(a.spec), src, unit=a.unit)
            for i in issues:
                print(i)
            return 1 if any(i.severity == "error" for i in issues) else 0
        if a.cmd == "index":
            emb = None
            if a.embedder:
                from .embed import make_embedder
                emb = make_embedder(a.embedder, model=a.embed_model, base_url=a.embed_base_url)
            if not a.paths and not a.sample:
                print("error: index 需要文件路徑,或加 --sample 使用範例廠內 SOP", file=sys.stderr)
                return 2
            st = VectorStore(emb)
            for pth in a.paths:
                for f, why in st.add_path(pth, exclude=[a.output]):
                    print(f"warning: 略過 {f}:{why}", file=sys.stderr)
            if a.sample:
                from .rag import sample_sop
                for d in sample_sop()["docs"]:
                    st.add_text(d["name"], d["text"], reindex=False)
                st.reindex()
            if not st.docs:
                raise STError("沒有可以索引的內容(支援 " + " ".join(sorted(TEXT_EXT | DOC_EXT)) + ")")
            st.save(a.output)
            print(f"indexed {len(st.docs)} chunks -> {a.output}")
            return 0
        if a.cmd == "search":
            hits = VectorStore.load(a.index).search(a.query, a.top_k)
            for sc, src, text in hits:
                print(f"{sc:.3f}\t{src}\t{text[:80]!r}")
            if not hits:
                print("沒有相關的片段", file=sys.stderr)
            return 0
        if a.cmd == "test":
            return test_cmd(a)
        if a.cmd == "generate":
            return gen(a)
        if a.cmd == "workspace":
            return workspace_cmd(a)
        if a.cmd == "merge":
            return merge_cmd(a)
        if a.cmd == "bench":
            from .benchmark import main_bench
            ids = [c.strip() for c in a.tasks.split(",")] if a.tasks else None
            return main_bench(ids, xsd=not a.no_xsd, verbose=a.verbose)
        if a.cmd == "eval":
            from .llm_eval import main_eval, select_cases
            if a.repeat < 1:
                raise STError("--repeat must be >= 1")
            ids = [c.strip().upper() for c in a.cases.split(",")] if a.cases else None
            unknown = set(ids or []) - {c.id for c in select_cases(a.suite)}
            if unknown:
                raise STError(f"unknown case(s) in suite {a.suite}: {', '.join(sorted(unknown))}")
            if not select_cases(a.suite, ids):
                raise STError(f"no cases selected (suite {a.suite}); benchmark tasks missing?")
            prices = {}
            for item in a.price:
                m, _, v = item.partition("=")
                pin, _, pout = v.partition(",")
                prices[m] = (float(pin), float(pout))
            results, path = main_eval(a.provider, a.model, a.repeat, ids, a.max_rounds, a.out, prices,
                                      log=lambda s: print(s, file=sys.stderr), suite=a.suite, max_tokens=a.max_tokens,
                                      profile=get_profile(a.profile).name)
            for r in results:
                ok = sum(x["status"] == "PASS" for x in r["runs"])
                print(f"{r['model']}: {ok}/{len(r['runs'])} PASS")
            print(f"report: {path}")
            return 0 if all(x["status"] == "PASS" for r in results for x in r["runs"]) else 1
        if a.cmd == "run":
            return run(a)
        with open_text(a.file) as f:
            text = f.read()
        if a.rack and not a.format:
            raise STError("--rack 用於 --format 匯出標籤表(要把位址寫回點位表請用 plc-st hw assign)")
        if a.format:
            from .tagexport import export_tags
            rack = None
            if a.rack:
                with open_text(a.rack) as f:
                    rack = f.read()
            data, ext, warn = export_tags(text, a.format, a.addressing or ("s7" if rack else "iec"), a.logix_slots,
                                          rack=rack)
            for w in warn:
                print(f"warning: {w}", file=sys.stderr)
            if isinstance(data, bytes) and not a.output:
                raise STError(f"--format {a.format} 產生二進位 .{ext},請用 -o 指定輸出檔")
            if a.output:
                with open(a.output, "wb") as f:
                    f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
                print(f"wrote {a.output} ({len(data)} bytes, {len(warn)} warnings)", file=sys.stderr)
            else:
                sys.stdout.write(data)
            return 0
        sys.stdout.write(tags_to_var_blocks(text))
        return 0
    except (STError, ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
