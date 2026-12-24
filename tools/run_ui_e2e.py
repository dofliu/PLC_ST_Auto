"""全部 UI E2E(tests/ui_*.js)平行執行:每支腳本配一個全新的 `plc-st serve`(各自的連接埠),互不影響。

  python tools/run_ui_e2e.py                       # 全部,截圖放系統暫存資料夾
  python tools/run_ui_e2e.py e17 f2a --shots docs/screenshots   # 只跑 ui_e17.js、ui_f2a.js,截圖更新到 docs/screenshots/<項目>/
  python tools/run_ui_e2e.py --jobs 2 --json out.json

需要 Node Playwright(`NODE_PATH=$(npm root -g)`)與 Chromium。任何腳本失敗 → exit 1。CI 仍以同一個伺服器依序執行(.github/workflows/ci.yml)。
"""
import argparse
import concurrent.futures as cf
import glob
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run(name, shots, timeout):
    """一支腳本 → {name, passed, total, seconds, rc, fails}。"""
    port, t0 = free_port(), time.time()
    url = f"http://127.0.0.1:{port}/"
    srv = subprocess.Popen([sys.executable, "-m", "plc_st", "serve", "--port", str(port)], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url, timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        try:
            p = subprocess.run(["node", os.path.join("tests", f"ui_{name}.js"), os.path.join(shots, name)], cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", timeout=timeout, env=dict(os.environ, PLC_URL=url, STUB_PORT=str(free_port())))   # STUB_PORT:腳本自己的假 LLM 服務
            out, rc = p.stdout + p.stderr, p.returncode
        except subprocess.TimeoutExpired as e:
            out, rc = ((e.stdout or b"").decode("utf-8", "replace") + f"\n逾時 {timeout} s"), 124
    finally:
        srv.terminate()
        srv.wait()
    good, bad = len(re.findall(r"^(?:PASS|✔|✅)", out, re.M)), len(re.findall(r"^(?:FAIL|✘|❌)", out, re.M))
    return {"name": name, "passed": good, "total": good + bad, "seconds": round(time.time() - t0, 1), "rc": rc,
            "fails": [x for x in out.splitlines() if re.match(r"FAIL|✘|❌", x)] if bad else [], "tail": out[-1500:] if rc else ""}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", help="腳本名稱(ui_<名稱>.js;預設全部)")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--shots", help="截圖根目錄(預設:系統暫存資料夾)")
    ap.add_argument("--timeout", type=int, default=420)
    ap.add_argument("--json", help="結果另存 JSON")
    a = ap.parse_args(argv)
    names = a.names or sorted(os.path.basename(p)[3:-3] for p in glob.glob(os.path.join(ROOT, "tests", "ui_*.js")))
    shots = os.path.abspath(a.shots or tempfile.mkdtemp(prefix="plcst_shots_"))
    t0, res = time.time(), []
    with cf.ThreadPoolExecutor(max_workers=a.jobs) as pool:
        for f in cf.as_completed([pool.submit(run, n, shots, a.timeout) for n in names]):
            r = f.result()
            res.append(r)
            print(f"{'OK  ' if not r['rc'] else 'FAIL'} ui_{r['name']}.js {r['passed']}/{r['total']} {r['seconds']} s", flush=True)
            for x in r["fails"] or ([r["tail"]] if r["rc"] else []):
                print("     " + x, flush=True)
    bad = [r["name"] for r in res if r["rc"]]
    print(f"{len(res) - len(bad)}/{len(res)} 套通過,{sum(r['passed'] for r in res)}/{sum(r['total'] for r in res)} 項,{time.time() - t0:.0f} s;截圖:{shots}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(sorted(res, key=lambda r: r["name"]), fh, ensure_ascii=False, indent=1)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
