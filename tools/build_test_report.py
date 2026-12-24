"""F2:docs/test_report_v1.0.md 的自動區塊 —— 由實際測試結果產生,報告裡的數字不手寫。

  python tools/build_test_report.py --write      # 依 docs/test_data/v1.0/*.json 改寫報告的自動區塊
  python tools/build_test_report.py              # 檢查報告與資料是否一致(tests/test_f2.py 也會檢查)

資料(docs/test_data/v1.0/):
  acceptance.json  tests/acceptance/run.js 的 results.json(驗收案例:步驟 / 預期 / 實際 / 檢查 / 指令輸出 / 截圖)
  regression.json  tools/regression.py 的 results.json(單元、UI E2E、題庫與工具、打包)
  qa.json          探索性測試:各區做了什麼、正常的重點、缺陷(發現 → 重現 → 處理)
報告中以 <!-- auto:名稱 --> … <!-- /auto --> 標示的區塊會被改寫,其他文字由人撰寫。
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT = os.path.join(ROOT, "docs", "test_report_v1.0.md")
DATA = os.path.join(ROOT, "docs", "test_data", "v1.0")
SHOTS = "screenshots/v1_acceptance"
SEV = {"critical": "嚴重", "major": "主要", "minor": "次要", "ux": "易用性", "doc": "文件"}
STATUS = {"fixed": "已修正", "wontfix": "不修(原因見說明)", "v1.1": "列入 v1.1", "by_design": "設計如此"}


def load(name):
    p = os.path.join(DATA, name + ".json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def cell(s):
    return str(s).replace("|", "\\|").replace("\n", "<br>")


def mark(ok):
    return "✔" if ok else "✘"


def areas(acc):
    out = {}
    for c in acc:
        a = out.setdefault(c["area"], {"order": c["order"], "cases": []})
        a["cases"].append(c)
    return sorted(out.items(), key=lambda kv: kv[1]["order"])


# ---------------------------------------------------------------- 區塊
def b_summary(acc, reg, qa):
    L = ["| 測試類別 | 內容 | 結果 |", "|---|---|---|"]
    ok = sum(c["pass"] for c in acc)
    L.append(f"| 功能驗收 | {len(acc)} 個案例、{sum(len(c['checks']) for c in acc)} 項檢查、{sum(len(c['shots']) for c in acc)} 張標註截圖 | **{ok} / {len(acc)} 通過** |")
    u, w = reg["unit"], reg["ui"]
    L.append(f"| 單元測試 | {len(u['files'])} 個檔案(另有 {u['subtests']} 個子測試) | **{u['passed']} 通過、{u['failed']} 失敗、{u['skipped']} 略過** |")
    L.append(f"| UI E2E 回歸 | {w['suites_total']} 套 Playwright 腳本、{w['total']} 項檢查 | **{w['suites_ok']} / {w['suites_total']} 套、{w['passed']} / {w['total']} 項通過** |")
    for r in reg.get("cli", []):
        L.append(f"| {cell(r['name'])} | `{r['cmd']}` | {'**' + cell(r['summary']) + '**' if r['ok'] else '✘ ' + cell(r['summary'])} |")
    if reg.get("package"):
        p = reg["package"]
        L.append(f"| 打包與安裝 | wheel / sdist → 乾淨環境安裝 → 安裝版檢查 | **{'全部通過' if all(x['ok'] for x in p) else '有失敗'}** |")
    if qa:
        d = qa["defects"]
        L.append(f"| 探索性測試 | {len(qa['areas'])} 個功能區(見第 3 節) | 確認缺陷 {len(d)} 項({_by_severity(d)}),**已修正 {sum(x['status'] == 'fixed' for x in d)} 項** |")
    return L


def b_env(acc, reg, qa):
    e = reg["env"]
    return ["| 項目 | 內容 |", "|---|---|", f"| 受測程式 | `plc_st/` 內容雜湊 `{reg['tree']}`{'(含未提交變更)' if reg.get('dirty') else ''} —— `git rev-parse HEAD:plc_st` 可核對 |", f"| 回歸執行時間 | {reg['date']} |",
            f"| 作業系統 | {cell(e['os'])} |", f"| Python / Node | {e['python']} / {e['node']} |", f"| 瀏覽器 | {cell(e['browser'])} |",
            f"| 交叉驗證 | matiec {'已建置(交叉驗證沒有略過)' if e['matiec'] else '未建置(交叉驗證略過)'} |"]


def b_matrix(acc, reg, qa):
    L = ["| # | 功能區 | 案例 | 通過 | 檢查 | 截圖 | 手冊 |", "|---:|---|---:|---:|---:|---:|---|"]
    for i, (name, a) in enumerate(areas(acc), 1):
        cs, refs = a["cases"], []
        for c in cs:
            for r in re.findall(r"\d+(?:\.\d+)?", c["ref"]):
                if r not in refs:
                    refs.append(r)
        L.append(f"| {i} | [{cell(name)}](#area-{a['order']}) | {len(cs)} | {sum(c['pass'] for c in cs)} | {sum(len(c['checks']) for c in cs)} | {sum(len(c['shots']) for c in cs)} | "
                 + "、".join(sorted(refs, key=lambda x: [int(y) for y in x.split('.')])) + " |")
    return L


def b_acceptance(acc, reg, qa):
    L = []
    for i, (name, a) in enumerate(areas(acc), 1):
        L += [f'<a id="area-{a["order"]}"></a>', "", f"### 4.{i} {name}", ""]
        for c in a["cases"]:
            L += [f"#### {c['id']} {c['title']} — {'✔ 通過' if c['pass'] else '✘ 失敗'}", ""]
            L += ["| 步驟 | 預期 |", "|---|---|"]
            n = max(len(c["steps"]), len(c["expect"]))
            for k in range(n):
                s = f"{k + 1}. {c['steps'][k]}" if k < len(c["steps"]) else ""
                L.append(f"| {cell(s)} | {cell(c['expect'][k]) if k < len(c['expect']) else ''} |")
            L += ["", "**實際**:" + (";".join(c["actual"]) if c["actual"] else "(見檢查項目)") + (f"({c['ref']})" if c["ref"] else ""), ""]
            if c["error"]:
                L += [f"> ✘ {c['error']}", ""]
            L += ["檢查:" + "、".join(f"{mark(k['ok'])} {k['label']}" for k in c["checks"]), ""]
            for m in c["cmds"]:
                L += ["```", "$ " + m["cmd"], *m["out"].splitlines(), f"[exit {m['exit']}]", "```", ""]
            for s in c["shots"]:
                cap = f"{c['id']} {s['caption']}".strip()
                L += [f"![{cap.replace('[', '(').replace(']', ')')}]({SHOTS}/{s['file']})", ""]
    return L


def b_unit(acc, reg, qa):
    L = ["| 檔案 | 測試 | 子測試 | 結果 |", "|---|---:|---:|---|"]
    for r in reg["unit"]["files"]:
        L.append(f"| `{r['file']}` | {r['tests']} | {r['subtests'] or ''} | {'✔' if not r['failed'] else '✘ ' + str(r['failed']) + ' 失敗'}{'(略過 ' + str(r['skipped']) + ')' if r['skipped'] else ''} |")
    return L


def b_ui(acc, reg, qa):
    L = ["| 腳本 | 涵蓋內容 | 檢查 | 結果 |", "|---|---|---:|---|"]
    for r in reg["ui"]["suites"]:
        L.append(f"| `{r['name']}` | {cell(r['title'])} | {r['passed']}/{r['total']} | {mark(r['ok'])}{'(第 ' + str(r['retried'] + 1) + ' 次執行通過)' if r['retried'] else ''} |")
    return L


def b_tools(acc, reg, qa):
    L = ["| 項目 | 結果 | 輸出摘要 |", "|---|---|---|"]
    for r in reg.get("cli", []) + reg.get("package", []):
        L.append(f"| {cell(r['name'])} | {mark(r['ok'])} | {cell(r['summary'])} |")
    return L


def b_qa(acc, reg, qa):
    L = ["| 功能區 | 做了什麼 | 測過且正常的重點 | 缺陷 |", "|---|---|---|---:|"]
    for a in qa["areas"]:
        L.append(f"| {cell(a['name'])} | {cell(a['done'])} | " + "<br>".join("• " + cell(h) for h in a["ok"]) + f" | {a['defects']} |")
    L.append(f"| **合計** | | | **{sum(a['defects'] for a in qa['areas'])}** |")
    return L


def _by_severity(defects):
    return "、".join(f"{SEV[s]} {n}" for s in SEV if (n := sum(d["severity"] == s for d in defects)))


def b_defects(acc, reg, qa):
    L = ["| 編號 | 嚴重度 | 功能區 | 問題 | 處理 | 說明 |", "|---|---|---|---|---|---|"]
    order = list(SEV)
    for d in sorted(qa["defects"], key=lambda d: (order.index(d["severity"]), d["id"])):
        L.append(f"| {d['id']} | {SEV[d['severity']]} | {cell(d['area'])} | {cell(d['title'])} | {STATUS[d['status']]} | {cell(d['note'])} |")
    return L


BLOCKS = {"summary": b_summary, "env": b_env, "matrix": b_matrix, "acceptance": b_acceptance, "unit": b_unit, "ui": b_ui, "tools": b_tools, "qa": b_qa, "defects": b_defects}


def build(text, acc, reg, qa):
    def sub(m):
        name = m.group(1)
        if name not in BLOCKS:
            raise SystemExit(f"未知的自動區塊:{name}")
        return f"<!-- auto:{name} -->\n" + "\n".join(BLOCKS[name](acc, reg, qa)).rstrip("\n") + "\n<!-- /auto -->"
    return re.sub(r"<!-- auto:(\w+) -->\n.*?<!-- /auto -->", sub, text, flags=re.S)


def problems(acc, reg):
    """報告不該出現的狀況:截圖檔不存在、案例沒有檢查、失敗。"""
    out = []
    for c in acc:
        if not c["checks"]:
            out.append(f"{c['id']} 沒有任何檢查項目")
        for s in c["shots"]:
            if not os.path.isfile(os.path.join(ROOT, "docs", SHOTS, s["file"])):
                out.append(f"{c['id']} 截圖不存在:{s['file']}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    acc, reg, qa = load("acceptance"), load("regression"), load("qa")
    if acc is None or reg is None:
        sys.exit(f"缺少資料:{DATA}/acceptance.json、regression.json")
    bad = problems(acc, reg)
    if bad:
        print("\n".join(bad), file=sys.stderr)
        return 1
    with open(REPORT, encoding="utf-8") as f:
        cur = f.read()
    new = build(cur, acc, reg, qa)
    if new == cur:
        print("測試報告已是最新")
        return 0
    if not a.write:
        print("測試報告與資料不一致:請執行 python tools/build_test_report.py --write", file=sys.stderr)
        return 1
    with open(REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    print(f"已改寫 {os.path.relpath(REPORT, ROOT)}({len(new) / 1000:.0f} 千字元)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
