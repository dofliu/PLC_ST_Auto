"""D1:驗證「安裝後」的 plc-st 可用(不是從原始碼目錄執行)。

用法:
    python tools/check_install.py --bin /path/to/venv/bin/plc-st     # pip install ".[xsd]" 之後
    python tools/check_install.py --url http://127.0.0.1:8765       # 已在執行的 Web UI(例:docker run)
    python tools/check_install.py --bin ... --no-xsd                 # 沒裝 lxml 時略過 TC6 XSD

--bin 模式在暫存資料夾(不在 repo 內)執行,確認:
    1. 載入的是安裝版套件(site-packages),不是 repo 原始碼
    2. plc-st --version 與 plc_st.__version__ 相同
    3. check / run / test(examples 的程式與情境)
    4. export --format plcopen --validate(套件內的 TC6 XSD)
    5. bench --tasks BM-01,BM-29(套件內的 30 題題庫)
    6. eval --provider mock --cases BM-01(題庫可被 eval 載入;mock 不是 LLM 評測,只檢查流程)
    7. index --sample + search(套件內的範例廠內 SOP,E9)
    7b. hw list / hw show --json(套件內的 S7-1200 硬體型錄,E11 H1);hw check 機架組態 + 點位表(E11 H2);
        hw sheet 實機對照表、tags --format tia --rack 位址依機架(E11 H5)
    8. serve:GET /、/api/version、/api/profiles、/api/workspace/example(s)、/api/rag/sample,POST /api/check、/api/run
--url 模式只做第 8 項。
"""
import argparse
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
EX = os.path.join(ROOT, "examples")
MOTOR = os.path.join(EX, "motor.st")


def _version():
    with open(os.path.join(ROOT, "plc_st", "__init__.py"), encoding="utf-8") as f:
        return re.search(r'__version__\s*=\s*"([^"]+)"', f.read()).group(1)


class Checker:
    def __init__(self):
        self.fails = 0
        self.n = 0

    def ok(self, name, cond, detail=""):
        self.n += 1
        if not cond:
            self.fails += 1
        print(f"{'PASS' if cond else 'FAIL'}  {name}" + ("" if cond else f"\n      {detail}"[:600]), flush=True)
        return cond


def _get(url, timeout=10):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, r.read()


def _post(url, body, timeout=30):
    req = urllib.request.Request(url, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read())


def check_server(c, base):
    base = base.rstrip("/")
    st, body = _get(base + "/")
    c.ok("GET / 回傳 Web UI(index.html 已打包)", st == 200 and b"<html" in body.lower(), body[:120])
    st, body = _get(base + "/api/version")
    ver = json.loads(body).get("version") if st == 200 else None
    c.ok(f"GET /api/version = {_version()}", ver == _version(), body[:120])
    st, body = _get(base + "/api/profiles")
    names = [p.get("name") for p in json.loads(body)] if st == 200 else []
    c.ok("GET /api/profiles 列出廠牌 profile", st == 200 and "siemens-s7-1500" in names and len(names) >= 5, names)
    try:  # E8b:UI「載入範例」用的多 POU 工作區範例要隨套件安裝(plc_st/samples/)
        st, body = _get(base + "/api/workspace/example")
        kinds = [p.get("kind") for p in json.loads(body).get("pous", [])]
    except OSError as e:
        st, body, kinds = None, str(e).encode(), []
    c.ok("GET /api/workspace/example 套件內的多 POU 工作區範例", st == 200 and kinds == ["type", "fb", "program"], body[:200])
    try:  # E12b:「載入範例」選單的第二個範例(四柱同步升降平台,plc_st/samples/workspace_lift4.json,附機架組態與點位表)
        st, body = _get(base + "/api/workspace/examples")
        ids = [e.get("id") for e in json.loads(body)]
        st2, body2 = _get(base + "/api/workspace/example/lift4")
        ex = json.loads(body2)
    except (OSError, ValueError) as e:
        st, st2, ids, ex, body = None, None, [], {}, str(e).encode()
    c.ok("GET /api/workspace/examples + /api/workspace/example/lift4 套件內的大型多軸工作區範例(附機架與點位表)",
         st == 200 and ids == ["tank", "lift4", "geothermal"] and st2 == 200 and [p.get("name") for p in ex.get("pous", [])] == ["E_AxisState", "FB_Axis", "Lift4"]
         and ex.get("rack", {}).get("cpu") and "AI_Load" in ex.get("tags_csv", ""), body[:200])
    try:  # E16 / E17:「規格」頁的範例需求與範例規格、依規格產生的工作區範例(附控制規格)要隨套件安裝
        st, body = _get(base + "/api/spec/examples")
        sp = json.loads(body)
        st2, body2 = _get(base + "/api/workspace/example/geothermal")
        geo = json.loads(body2)
    except (OSError, ValueError) as e:
        st, st2, sp, geo, body = None, None, {}, {}, str(e).encode()
    c.ok("GET /api/spec/examples + /api/workspace/example/geothermal 套件內的範例需求、範例規格與地熱輔機工作區",
         st == 200 and st2 == 200 and "geothermal" in [s.get("id") for s in sp.get("specs", [])] and len(sp.get("requirements", [])) == 2
         and len(geo.get("pous", [])) == 5 and geo.get("spec", {}).get("signoff"), body[:200])
    try:  # E9 U3b:「文件」頁「載入範例廠內 SOP」用的範例文件要隨套件安裝(plc_st/samples/sop_docs.json)
        st, body = _get(base + "/api/rag/sample")
        docs = [d.get("chars", 0) for d in json.loads(body).get("docs", [])]
    except OSError as e:
        st, body, docs = None, str(e).encode(), []
    c.ok("GET /api/rag/sample 套件內的範例廠內 SOP(2 份文件)", st == 200 and len(docs) == 2 and min(docs) > 500, body[:200])
    try:  # E11 H0:模組正視圖模型庫要隨套件安裝(plc_st/web/hw/s7_1200/:index.json + WebP)
        st, body = _get(base + "/hw/s7_1200/index.json")
        models = json.loads(body).get("models", {})
        img = models.get("CPU 1214C DC/DC/DC", {}).get("off", "")
        st2, body2 = _get(base + "/hw/s7_1200/" + img) if img else (None, b"")
    except (OSError, ValueError) as e:
        st, st2, body, body2, models = None, None, str(e).encode(), b"", {}
    c.ok("GET /hw/s7_1200/ 套件內的 S7-1200 模組正視圖(40 個型號 + WebP)",
         st == 200 and len(models) == 40 and st2 == 200 and body2[:4] == b"RIFF" and body2[8:12] == b"WEBP", body[:200])
    try:  # E11 H3:機架卡片的型錄下拉選單與「試用:液位槽範例」(plc_st/samples/rack_s7_1200.json)要隨套件安裝
        st, body = _get(base + "/api/hw/catalog")
        cat = json.loads(body)
        ex = cat.get("example", {})
        st2, d2 = _post(base + "/api/hw/rack", {"rack": ex.get("rack"), "csv": ex.get("tags_csv"), "code": ex.get("code"),
                                                "profile": ex.get("profile")})
    except (OSError, ValueError) as e:
        st, st2, body, cat, d2 = None, None, str(e).encode(), {}, {}
    c.ok("GET /api/hw/catalog 型錄 + 套件內的液位槽範例,POST /api/hw/rack 綁定 12 個通道",
         st == 200 and len(cat.get("cpu", [])) == 13 and st2 == 200 and d2.get("bound") == 12, body[:200])
    with open(MOTOR, encoding="utf-8") as f:
        src = f.read()
    st, d = _post(base + "/api/check", {"code": src})
    c.ok("POST /api/check motor.st 無 error", st == 200 and not any(i["severity"] == "error" for i in d.get("issues", [])), d)
    st, d = _post(base + "/api/run", {"code": src, "cycles": 3, "events": [{"cycle": 0, "name": "start", "value": True}]})
    c.ok("POST /api/run 虛擬 PLC 執行 3 週期", st == 200 and len(d.get("rows", [])) == 3, str(d)[:300])


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def check_bin(c, exe, xsd=True):
    exe = os.path.abspath(exe)
    py = os.path.join(os.path.dirname(exe), "python")
    if os.name == "nt":
        py += ".exe"
    with tempfile.TemporaryDirectory() as work:
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}

        def run(*args, timeout=300):
            return subprocess.run([exe, *args], cwd=work, env=env, capture_output=True, text=True,
                                  encoding="utf-8", timeout=timeout)

        if os.path.exists(py):
            r = subprocess.run([py, "-c", "import plc_st; print(plc_st.__file__)"], cwd=work, env=env,
                               capture_output=True, text=True)
            loc = r.stdout.strip()
            c.ok("載入安裝版套件(不在 repo 內)", r.returncode == 0 and loc and not loc.startswith(ROOT + os.sep), loc or r.stderr)
        r = run("--version")
        c.ok(f"plc-st --version = {_version()}", r.returncode == 0 and r.stdout.strip() == f"plc-st {_version()}",
             r.stdout + r.stderr)
        r = run("check", MOTOR)
        c.ok("plc-st check examples/motor.st", r.returncode == 0, r.stdout + r.stderr)
        r = run("run", MOTOR, "--cycles", "3", "--set", "start=true")
        c.ok("plc-st run examples/motor.st", r.returncode == 0 and len(r.stdout.strip().splitlines()) == 4, r.stdout + r.stderr)
        r = run("test", MOTOR, os.path.join(EX, "motor_scenario.json"))
        c.ok("plc-st test 情境", r.returncode == 0 and "PASS" in r.stdout, r.stdout + r.stderr)
        r = run("export", MOTOR, "--format", "plcopen", *(["--validate"] if xsd else []), "-o", "motor.xml")
        c.ok("plc-st export plcopen" + (" --validate(套件內 TC6 XSD)" if xsd else ""),
             r.returncode == 0 and os.path.getsize(os.path.join(work, "motor.xml")) > 500, r.stdout + r.stderr)
        r = run("bench", "--tasks", "BM-01,BM-29", *([] if xsd else ["--no-xsd"]))
        c.ok("plc-st bench(套件內題庫)", r.returncode == 0 and "BM-01" in r.stdout and "BM-29" in r.stdout,
             r.stdout + r.stderr)
        # mock 只回固定的示範程式,BM-01 判定 FAIL 是預期的(exit 1);這裡只確認題庫載得進 eval 並產出報告
        r = run("eval", "--provider", "mock", "--suite", "bench", "--cases", "BM-01", "--out", "ev")
        reports = [os.path.join(dp, f) for dp, _, fs in os.walk(os.path.join(work, "ev")) for f in fs if f == "report.md"]
        c.ok("plc-st eval --suite bench 載入題庫(mock 只測流程)",
             r.returncode in (0, 1) and "Traceback" not in r.stderr and "BM-01" in r.stderr and len(reports) == 1,
             r.stdout + r.stderr)
        r = run("index", "--sample", "-o", "sop_idx.json")
        r2 = run("search", "sop_idx.json", "堵料光電遮斷多久要停機?", "--top-k", "1") if r.returncode == 0 else r
        c.ok("plc-st index --sample(套件內範例廠內 SOP)+ search",
             r.returncode == 0 and "indexed" in r.stdout and r2.returncode == 0 and "SOP-CV-02" in r2.stdout,
             r.stdout + r.stderr + r2.stdout + r2.stderr)
        r = run("hw", "list")
        c.ok("plc-st hw list(套件內 S7-1200 硬體型錄)",
             r.returncode == 0 and "CPU 1214C DC/DC/DC" in r.stdout and "SM 1231 AI4" in r.stdout, r.stdout + r.stderr)
        r = run("hw", "show", "SM 1231 AI4", "--slot", "3", "--json")
        try:
            io = json.loads(r.stdout)["default_io"] if r.returncode == 0 else []
        except ValueError:
            io = []
        c.ok("plc-st hw show --json 預設位址(插槽 3 的 SM 1231 AI4 = %IW112)",
             [(x["first"], x["last"]) for x in io] == [("%IW112", "%IW118")], r.stdout[:300] + r.stderr)
        r = run("hw", "check", os.path.join(EX, "rack", "s7_1200_demo.json"), "--tags",
                os.path.join(EX, "rack", "tank_mistakes.csv"), "--json")
        try:
            rep = json.loads(r.stdout) if r.returncode == 0 else {}
        except ValueError:
            rep = {}
        c.ok("plc-st hw check 機架組態 + 點位表交叉檢查(E11 H2:64 個通道、9 個警告)",
             len(rep.get("channels", [])) == 64 and len(rep.get("tags", {}).get("issues", [])) == 9, r.stdout[:300] + r.stderr)
        r = run("hw", "sheet", os.path.join(EX, "rack", "s7_1200_demo.json"))
        c.ok("plc-st hw sheet 實機對照表(E11 H5:HV-S11 位址、HV-S12 類比測試點 12 mA = 13824)",
             r.returncode == 0 and "## HV-S11" in r.stdout and "| 中點 | 12 mA | 13824 | 額定 | 50 % |" in r.stdout,
             r.stdout[:300] + r.stderr)
        r = run("tags", os.path.join(EX, "rack", "tank_unassigned.csv"), "--format", "tia",
                "--rack", os.path.join(EX, "rack", "s7_1200_demo.json"), "-o", "tags_rack.xlsx")
        c.ok("plc-st tags --format tia --rack 位址依機架(E11 H5:7 點配置到 CPU 內建通道)",
             r.returncode == 0 and r.stderr.count("依機架配置") == 7 and os.path.exists(os.path.join(work, "tags_rack.xlsx")),
             r.stderr[:400])
        port = _free_port()
        p = subprocess.Popen([exe, "serve", "--port", str(port)], cwd=work, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            base = f"http://127.0.0.1:{port}"
            for _ in range(50):
                try:
                    _get(base + "/api/profiles", timeout=1)
                    break
                except OSError:
                    time.sleep(0.2)
            check_server(c, base)
        finally:
            p.terminate()
            p.wait(timeout=10)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--bin", help="安裝後的 plc-st 執行檔路徑")
    g.add_argument("--url", help="已啟動的 Web UI 位址")
    ap.add_argument("--no-xsd", action="store_true", help="略過 TC6 XSD(沒裝 lxml 時)")
    ap.add_argument("--wait", type=float, default=30, help="--url:等待伺服器就緒的秒數")
    a = ap.parse_args(argv)
    c = Checker()
    if a.url:
        deadline = time.time() + a.wait
        while True:
            try:
                _get(a.url.rstrip("/") + "/api/profiles", timeout=2)
                break
            except OSError:
                if time.time() > deadline:
                    print(f"FAIL  {a.url} 在 {a.wait:.0f} 秒內沒有回應")
                    return 1
                time.sleep(0.5)
        check_server(c, a.url)
    else:
        check_bin(c, a.bin, xsd=not a.no_xsd)
    print(f"\n{c.n - c.fails}/{c.n} 通過,失敗 {c.fails}")
    return 1 if c.fails else 0


if __name__ == "__main__":
    sys.exit(main())
