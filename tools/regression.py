"""F2:全專案回歸 —— 單元測試、全部 UI E2E、題庫、範例、標準函式庫、實機驗證包、打包安裝、手冊同步,並行執行並輸出 JSON。

  python tools/regression.py --work /tmp/reg [--lanes 4] [--only unit,ui,cli,package] [--ui ui_e12b,ui_d2] [--retry 1]
  python tools/regression.py --work /tmp/reg --markdown          # 由 results.json 產生測試報告用的表格

- unit:每個 tests/test_*.py 一個 pytest(沒有 pytest 時用 unittest)行程,動態分配到 --lanes 條。
- ui:每條各開一個 Web 伺服器(自動找空的連接埠),依序執行 tests/ui_*.js;截圖放工作資料夾,不動 repo 內已提交的截圖。
  失敗的腳本最多重跑 --retry 次(機器忙碌時的逾時);重跑才通過的會標 retried,報告要列出來。
- 結果只來自實際輸出:每支腳本最後一行「n/m PASS」與 exit code 都要對;任何一項沒有跑完就是失敗,不會略過不計。
需要 Node + Playwright(NODE_PATH=$(npm root -g))。matiec 交叉驗證需先執行 tools/build_matiec.sh(沒有時單元測試會有略過)。
"""
import argparse
import glob
import json
import os
import platform
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def sh(cmd, log, env=None, timeout=1500):
    t = time.time()
    with open(log, "w", encoding="utf-8") as f:
        try:
            rc = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, env=env, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            f.write(f"\n[逾時 {timeout} s]\n")
            rc = 124
    with open(log, encoding="utf-8", errors="replace") as f:
        return rc, f.read(), round(time.time() - t, 1)


def pool(items, lanes, fn):
    """items 動態分配到 lanes 條;fn(lane, item) → 結果。依原順序回傳。"""
    q, out = queue.Queue(), {}
    for i, x in enumerate(items):
        q.put((i, x))

    def work(lane):
        while True:
            try:
                i, x = q.get_nowait()
            except queue.Empty:
                return
            out[i] = fn(lane, x)
    ts = [threading.Thread(target=work, args=(k,)) for k in range(lanes)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return [out[i] for i in range(len(items))]


# ---------------------------------------------------------------- 單元測試
HEAVY = ("test_differential", "test_e6", "test_e7", "test_e12", "test_e12a", "test_e17", "test_d3", "test_f1a", "test_e11_h5", "test_e11_h6")


def unit_jobs():
    """一個檔案一個行程;最耗時的檔案(逐週期等價比對、matiec 編譯)依測試類別拆開,並排在最前面 → 總時間不被單一檔案拖長。"""
    heavy, rest = [], []
    for path in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py")), key=lambda p: -os.path.getsize(p)):
        name = os.path.basename(path)[:-3]
        if name in HEAVY:
            with open(path, encoding="utf-8") as f:
                cls = re.findall(r"^class (\w+)\(", f.read(), re.M)
            heavy += [(name, c, f"{path}::{c}") for c in cls]
        else:
            rest.append((name, "", path))
    return heavy + rest


def run_unit(work, lanes):
    d = os.path.join(work, "unit")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)

    def one(_, job):
        name, cls, target = job
        tag = name + (f".{cls}" if cls else "")
        rc, text, sec = sh([PY, "-m", "pytest", target, "-q", "-p", "no:cacheprovider"], os.path.join(d, tag + ".log"))
        tail = text.strip().splitlines()[-1] if text.strip() else ""
        r = {"file": name, "sec": sec}
        for key, word in (("passed", r"(\d+) passed"), ("failed", r"(\d+) failed"), ("errors", r"(\d+) error"), ("skipped", r"(\d+) skipped"), ("subtests", r"(\d+) subtests passed")):
            m = re.search(word, tail)
            r[key] = int(m.group(1)) if m else 0
        r["failed"] += r.pop("errors")
        if rc == 5 and cls:                       # 不是測試類別(輔助類別):沒有收集到測試
            return None
        if rc and not r["failed"]:                # 逾時、收集失敗…:一定算失敗,不可默默略過
            r["failed"] = 1
        r["log"] = tag + ".log" if r["failed"] else ""
        print(f"  {'✔' if not r['failed'] else '✘'} {tag}  {r['passed']} 項 {sec} s", flush=True)
        return r
    by = {}
    for r in filter(None, pool(unit_jobs(), lanes, one)):
        b = by.setdefault(r["file"], {"file": r["file"], "tests": 0, "passed": 0, "failed": 0, "skipped": 0, "subtests": 0, "sec": 0, "logs": []})
        for k in ("passed", "failed", "skipped", "subtests", "sec"):
            b[k] = round(b[k] + r[k], 1)
        b["tests"] = b["passed"] + b["failed"] + b["skipped"]
        b["logs"] += [r["log"]] if r["log"] else []
    rs = [by[k] for k in sorted(by)]
    return {"files": rs, **{k: sum(r[k] for r in rs) for k in ("tests", "passed", "failed", "skipped", "subtests")}}


# ---------------------------------------------------------------- UI E2E
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run_ui(work, lanes, names, retry):
    d = os.path.join(work, "ui")
    os.makedirs(d, exist_ok=True)
    env = dict(os.environ)
    if not env.get("NODE_PATH"):
        env["NODE_PATH"] = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()
    servers = []
    for k in range(lanes):
        port = free_port()
        log = open(os.path.join(d, f"server{k}.log"), "w")
        p = subprocess.Popen([PY, "-m", "plc_st", "serve", "--port", str(port)], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        servers.append((p, port))
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=2)
                break
            except OSError:
                time.sleep(0.25)

    def one(lane, name):
        e = dict(env, PLC_URL=f"http://127.0.0.1:{servers[lane][1]}/")
        shots = os.path.join(d, name)
        for attempt in range(retry + 1):
            rc, text, sec = sh(["node", os.path.join("tests", name + ".js"), shots], os.path.join(d, f"{name}.log"), e, 900)
            m = re.findall(r"^\s*(\d+)/(\d+) (?:PASS|passed)\s*$", text, re.M)
            np, nt = map(int, m[-1]) if m else (0, 0)
            ok = rc == 0 and nt > 0 and np == nt
            if ok or attempt == retry:
                break
            os.replace(os.path.join(d, f"{name}.log"), os.path.join(d, f"{name}.fail{attempt + 1}.log"))
        fails = re.findall(r"^FAIL (.+)$", text, re.M)
        print(f"  {'✔' if ok else '✘'} {name}  {np}/{nt}  {sec} s" + (f"(第 {attempt + 1} 次)" if attempt else ""), flush=True)
        with open(os.path.join(ROOT, "tests", name + ".js"), encoding="utf-8") as f:
            head = next((ln[2:].strip() for ln in f if ln.startswith("//")), "")
        return {"name": name, "passed": np, "total": nt, "ok": ok, "rc": rc, "sec": sec, "retried": attempt, "fails": fails[:10], "title": head[:160]}
    try:
        rs = pool(names, lanes, one)
    finally:
        for p, _ in servers:
            p.terminate()
    return {"suites": sorted(rs, key=lambda r: r["name"]), "passed": sum(r["passed"] for r in rs), "total": sum(r["total"] for r in rs),
            "suites_ok": sum(r["ok"] for r in rs), "suites_total": len(rs)}


# ---------------------------------------------------------------- 指令列工具
def last(text, pat):
    m = re.findall(pat, text, re.M)
    return m[-1] if m else None


def run_cli(work, lanes):
    d = os.path.join(work, "cli")
    os.makedirs(d, exist_ok=True)
    jobs = [("bench", "實務工控題庫參考解", [PY, "-m", "plc_st", "bench"], r"^(\d+ 題;通過 \d+,失敗 \d+)$"),
            ("examples", "範例 check + PLCopen XSD + 情境", [PY, "tools/ci_examples.py"], r"^(.+;失敗 \d+)$"),
            ("stdlib", "標準函式庫覆蓋率", [PY, "tools/stdlib_probe.py", "--summary"], r"^(總計 .+)$"),
            ("hw_pack", "實機驗證包", [PY, "tools/hw_pack.py", "-o", os.path.join(d, "hw_pack")], r"^(\d+ 個檔案)"),
            ("samples", "套件內範例與 examples/ 一致", [PY, "tools/build_samples.py", "--check"], None),
            ("toc", "手冊目錄同步", [PY, "tools/manual_toc.py"], "=中、英兩份都是最新")]      # 「=」開頭:通過時顯示這段文字
    if os.path.exists(os.path.join(ROOT, "tools", "manual_sync.py")):
        jobs.append(("manual_sync", "中英文手冊同步", [PY, "tools/manual_sync.py"], r"^(.+)$"))

    def one(_, j):
        rc, text, sec = sh(j[2], os.path.join(d, j[0] + ".log"))
        s = j[3][1:] if rc == 0 and j[3] and j[3].startswith("=") else (last(text, j[3]) if j[3] else None) or ("一致" if rc == 0 else text.strip()[-200:])
        print(f"  {'✔' if rc == 0 else '✘'} {j[1]}:{s}  {sec} s", flush=True)
        return {"id": j[0], "name": j[1], "ok": rc == 0, "summary": s.strip(), "sec": sec, "cmd": " ".join(["python" if c == PY else c.replace(work, "<work>") for c in j[2]])}
    return pool(jobs, lanes, one)


def run_package(work):
    """wheel / sdist → 乾淨 venv 安裝 → check_install.py(在 repo 外執行)→ 安裝版 serve。"""
    d = os.path.join(work, "package")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    out = []

    def step(name, cmd, log):
        rc, text, sec = sh(cmd, os.path.join(d, log), timeout=600)
        n = len(re.findall(r"^\s*(?:ok|✔|PASS)\b", text, re.M | re.I))
        ls = [x.strip() for x in text.replace(d, "<work>").splitlines() if x.strip() and not x.startswith("[notice]")]      # pip 的更新提示不算結果
        s = ls[-1][:160] if ls else "完成" if rc == 0 else f"exit {rc}"
        out.append({"name": name, "ok": rc == 0, "summary": s, "checks": n, "sec": sec})
        print(f"  {'✔' if rc == 0 else '✘'} {name}:{s}  {sec} s", flush=True)
        return rc == 0
    bv, v = os.path.join(d, "bv"), os.path.join(d, "venv")
    b = "Scripts" if os.name == "nt" else "bin"
    ok = step("建立建置環境(build)", [PY, "-m", "venv", bv], "venv0.log") and \
        step("安裝 build", [os.path.join(bv, b, "pip"), "install", "-q", "build"], "pip0.log") and \
        step("建置 wheel / sdist", [os.path.join(bv, b, "python"), "-m", "build", "--outdir", os.path.join(d, "dist")], "build.log") and \
        step("乾淨 venv", [PY, "-m", "venv", v], "venv.log")
    if ok:
        wheel = glob.glob(os.path.join(d, "dist", "*.whl"))[0]
        ok = step("pip install wheel[xsd]", [os.path.join(v, b, "pip"), "install", "-q", wheel + "[xsd]"], "pip.log") and \
            step("安裝版檢查(check_install --bin)", [PY, "tools/check_install.py", "--bin", os.path.join(v, b, "plc-st")], "check.log")
        for f in glob.glob(os.path.join(d, "dist", "*")):
            out.append({"name": os.path.basename(f), "ok": True, "summary": f"{os.path.getsize(f) / 1024:.0f} KB", "checks": 0, "sec": 0})
    return out


def environment():
    def v(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout.strip().splitlines()[0]
        except (OSError, IndexError, subprocess.TimeoutExpired):
            return "—"
    pw = v(["node", "-e", "const p=require('playwright');(async()=>{const b=await p.chromium.launch();console.log('Playwright '+require('playwright/package.json').version+' / Chromium '+b.version());await b.close()})()"])
    return {"os": platform.platform(), "python": platform.python_version(), "node": v(["node", "--version"]), "browser": pw,
            "cpu": os.cpu_count(), "matiec": os.path.exists(os.path.expanduser("~/.cache/plc_st/matiec/iec2c"))}


# ---------------------------------------------------------------- 報告表格
def markdown(res):
    L = []
    u = res.get("unit")
    if u:
        L += [f"<!-- 單元測試 --> 單元測試 **{u['passed']} 通過 / {u['failed']} 失敗 / {u['skipped']} 略過**(另有 {u['subtests']} 個子測試),{len(u['files'])} 個檔案", "",
              "| 檔案 | 測試 | 子測試 | 結果 | 秒 |", "|---|---:|---:|---|---:|"]
        L += [f"| `{r['file']}` | {r['tests']} | {r['subtests']} | {'✔' if not r['failed'] else '✘ ' + str(r['failed']) + ' 失敗'}{'(略過 ' + str(r['skipped']) + ')' if r['skipped'] else ''} | {r['sec']} |" for r in u["files"]]
    w = res.get("ui")
    if w:
        L += ["", f"<!-- UI E2E --> UI E2E **{w['suites_ok']} / {w['suites_total']} 套通過,{w['passed']} / {w['total']} 項檢查**", "",
              "| 腳本 | 涵蓋內容 | 檢查 | 結果 | 秒 |", "|---|---|---:|---|---:|"]
        L += [f"| `{r['name']}` | {r['title'].replace('|', '/')} | {r['passed']}/{r['total']} | {'✔' if r['ok'] else '✘'}{'(重跑 ' + str(r['retried']) + ' 次)' if r['retried'] else ''} | {r['sec']} |" for r in w["suites"]]
    for key, title in (("cli", "工具與題庫"), ("package", "打包與安裝")):
        if res.get(key):
            L += ["", f"<!-- {key} --> {title}", "", "| 項目 | 結果 | 輸出摘要 | 秒 |", "|---|---|---|---:|"]
            L += [f"| {r['name']} | {'✔' if r['ok'] else '✘'} | {r['summary'].replace('|', '/')} | {r['sec']} |" for r in res[key]]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--work", required=True)
    ap.add_argument("--lanes", type=int, default=max(2, min(4, os.cpu_count() or 2)))
    ap.add_argument("--only", default="unit,ui,cli,package")
    ap.add_argument("--ui", help="只跑指定的 UI 腳本(逗號分隔)")
    ap.add_argument("--retry", type=int, default=1)
    ap.add_argument("--markdown", action="store_true")
    a = ap.parse_args(argv)
    work = os.path.abspath(a.work)
    os.makedirs(work, exist_ok=True)
    rf = os.path.join(work, "results.json")
    res = {}
    if os.path.exists(rf):
        with open(rf, encoding="utf-8") as f:
            res = json.load(f)
    if a.markdown:
        sys.stdout.write(markdown(res))
        return 0
    parts = a.only.split(",")
    res["commit"] = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    res["dirty"] = bool(subprocess.run(["git", "status", "--porcelain", "-uno"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    res["tree"] = subprocess.run(["git", "rev-parse", "--short=12", "HEAD:plc_st"], cwd=ROOT, capture_output=True, text=True).stdout.strip()      # 程式內容的雜湊:合併方式不同也不變,可核對
    res["date"] = time.strftime("%Y-%m-%d %H:%M")
    res["env"] = environment()
    t = time.time()
    if "unit" in parts:
        print("單元測試", flush=True)
        res["unit"] = run_unit(work, a.lanes)
    if "cli" in parts:
        print("題庫 / 範例 / 工具", flush=True)
        res["cli"] = run_cli(work, a.lanes)
    if "ui" in parts:
        names = a.ui.split(",") if a.ui else [os.path.basename(p)[:-3] for p in sorted(glob.glob(os.path.join(ROOT, "tests", "ui_*.js")), key=lambda p: -os.path.getsize(p))]
        print(f"UI E2E({len(names)} 套)", flush=True)
        new = run_ui(work, a.lanes, names, a.retry)
        if a.ui and res.get("ui"):                          # 只重跑部分:合併進既有結果
            old = {r["name"]: r for r in res["ui"]["suites"]}
            old.update({r["name"]: r for r in new["suites"]})
            rs = sorted(old.values(), key=lambda r: r["name"])
            new = {"suites": rs, "passed": sum(r["passed"] for r in rs), "total": sum(r["total"] for r in rs),
                   "suites_ok": sum(r["ok"] for r in rs), "suites_total": len(rs)}
        res["ui"] = new
    if "package" in parts:
        print("打包與安裝", flush=True)
        res["package"] = run_package(work)
    with open(rf, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    bad = (res.get("unit", {}).get("failed", 0) > 0 or res.get("ui", {}).get("suites_ok", 0) != res.get("ui", {}).get("suites_total", 0)
           or any(not r["ok"] for k in ("cli", "package") for r in res.get(k, [])))
    u, w = res.get("unit"), res.get("ui")
    print(f"\n{'✘ 有失敗' if bad else '✔ 全部通過'}" + (f" · 單元 {u['passed']}/{u['tests']}(略過 {u['skipped']})" if u else "")
          + (f" · UI {w['suites_ok']}/{w['suites_total']} 套 {w['passed']}/{w['total']} 項" if w else "") + f" · {time.time() - t:.0f} s → {rf}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
