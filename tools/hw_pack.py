"""D3:依 docs/hardware_validation_checklist.md 產生「實機驗證包」——每個驗證項目要匯入的檔案一次備齊。

用法:
    python tools/hw_pack.py                 # 輸出到 ./hw_pack/
    python tools/hw_pack.py -o D:/hw --zip  # 另外打包成 D:/hw.zip

做的事:
    1. 清單中以反引號包住的每一個 `plc-st export|tags|check|hw|test …` 指令都在 repo 根目錄執行;
       `-o 檔名` 改寫到輸出目錄,check 指令的輸出存成 <編號>_check.txt(check 回報錯誤本身就是預期結果),
       hw 指令(E11 硬體型錄,供對照 TIA 裝置總覽)的輸出存成 <編號>_hw.txt(同一項目第二個起為 <編號>_hw_<子指令>.txt),
       test 指令(F1a:同一支程式在虛擬 PLC 上的情境結果,給實機對照)存成 <編號>_test.txt
       (同一項目第二個同類指令起加上程式檔名,例 <編號>_test_<檔名>.txt)。
    2. examples/hw_validation/*.st 探測程式複製到 probes/,並匯出為 PLCopen XML / SCL / Sysmac / GX Works3 / L5X;
       不支援的格式在 index.md 記下原因(例:含 FUNCTION_BLOCK 不能匯出 Sysmac)。
    3. E11 H5:機架組態與液位槽範例(examples/rack/)複製到 rack/;index.md 附機架組態摘要(模組、位址、類比量程),
       清單中的 `plc-st hw sheet … -o` 產生 HV-S11 / HV-S12 實機對照表,`plc-st tags … --rack` 產生位址依機架的 TIA 標籤表。
    4. F1a:E12 多軸綜合範例(examples/multiaxis/)複製到 multiaxis/,index.md 附它的機架摘要(HV-S13)。
    5. index.md:每個 HV 編號對應的檔案與匯出警告。

export / tags / hw / test 指令失敗(test = 情境不通過)時 exit 1(清單與匯出器 / 型錄 / 範例不同步),供 tests/test_d3.py 與 CI 使用。
"""
import argparse
import contextlib
import glob
import io
import os
import re
import shlex
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from plc_st.cli import main as cli_main  # noqa: E402

CHECKLIST = os.path.join(ROOT, "docs", "hardware_validation_checklist.md")
PROBES = os.path.join(ROOT, "examples", "hw_validation")
RACKS = os.path.join(ROOT, "examples", "rack")
RACK_DEMO = "s7_1200_demo.json"
MULTIAXIS = os.path.join(ROOT, "examples", "multiaxis")
CMD = re.compile(r"`plc-st ((?:export|tags|check|hw|test) [^`]+)`")
ITEM = re.compile(r"\*\*(HV-[A-Z]+\d+)\b")
PROBE_FORMATS = (("plcopen", "xml"), ("scl", "scl"), ("sysmac", "sysmac.txt"), ("gxworks", "gx.txt"), ("l5x", "L5X"))


def commands(md):
    """清單中的指令 → [(HV 編號, argv)],依出現順序。"""
    out, cur = [], None
    for line in md.splitlines():
        m = ITEM.search(line)
        if m:
            cur = m.group(1)
        for c in CMD.findall(line):
            out.append((cur, shlex.split(c)))
    return out


def run_cli(argv):
    so, se = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(so), contextlib.redirect_stderr(se):
        try:
            rc = cli_main(argv)
        except SystemExit as e:  # argparse 錯誤
            rc = e.code if isinstance(e.code, int) else 2
    return rc or 0, so.getvalue(), se.getvalue()


def build(outdir, md=None):
    """產生驗證包;回傳 (index 列, 失敗訊息清單)。"""
    outdir = os.path.abspath(outdir)
    os.makedirs(os.path.join(outdir, "probes"), exist_ok=True)
    if md is None:
        with open(CHECKLIST, encoding="utf-8") as f:
            md = f.read()
    rows, failures, used = [], [], set()
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        for hv, argv in commands(md):
            argv = list(argv)
            if "-o" in argv:
                i = argv.index("-o")
                name = argv[i + 1]
                argv[i + 1] = os.path.join(outdir, name)
            else:
                name = f"{(hv or 'misc').lower().replace('-', '_')}_{argv[0]}.txt"
                if name in used and len(argv) > 1:  # 同一項目第二個同類指令(例 hw list 與 hw check)不覆蓋前一個
                    sub = argv[1] if argv[0] == "hw" else os.path.splitext(os.path.basename(argv[1]))[0]
                    name = name[:-4] + f"_{sub}.txt"
            used.add(name)
            rc, so, se = run_cli(argv)
            if argv[0] == "check":  # check 的輸出(含錯誤)本身就是要對照的預期結果
                with open(os.path.join(outdir, name), "w", encoding="utf-8") as f:
                    f.write(f"$ plc-st {' '.join(shlex.quote(a) for a in argv)}\n{so}{se}")
            elif "-o" not in argv:
                with open(os.path.join(outdir, name), "w", encoding="utf-8") as f:
                    f.write(so)
            warn = [ln[len("warning: "):] for ln in se.splitlines() if ln.startswith("warning: ")]
            ok = ("PASS" if rc == 0 else "FAIL") if argv[0] == "test" else ("OK" if rc == 0 else "FAIL")
            rows.append((hv, name, "check" if argv[0] == "check" else ok, warn))
            if argv[0] != "check" and rc != 0:
                failures.append(f"{hv}: plc-st {' '.join(argv)} → exit {rc}: {se.strip()}")
        for path in sorted(glob.glob(os.path.join(PROBES, "*.st"))):
            base = os.path.splitext(os.path.basename(path))[0]
            shutil.copy(path, os.path.join(outdir, "probes", base + ".st"))
            for fmt, ext in PROBE_FORMATS:
                name = f"probes/{base}.{ext}"
                argv = ["export", path, "--format", fmt, "-o", os.path.join(outdir, name)]
                if fmt == "plcopen":
                    argv.append("--validate")
                rc, so, se = run_cli(argv)
                reason = se.strip().replace("error: ", "") if rc else ""
                rows.append((f"probe {base}", name, "OK" if rc == 0 else f"不支援:{reason}", []))
                if rc and fmt == "plcopen":  # 每支探測程式至少要能以 PLCopen 匯入 CODESYS / TwinCAT
                    failures.append(f"probe {base}: PLCopen 匯出失敗:{reason}")
        rack_md = _racks(outdir, rows, failures)
        rack_md += _multiaxis(outdir, rows, failures)
    finally:
        os.chdir(cwd)
    with open(os.path.join(outdir, "index.md"), "w", encoding="utf-8") as f:
        f.write("# 實機驗證包\n\n由 `tools/hw_pack.py` 依 `docs/hardware_validation_checklist.md` 產生;"
                "每一項的匯入步驟與預期結果請看清單。\n\n| 項目 | 檔案 | 狀態 | 匯出警告 |\n|---|---|---|---|\n")
        for hv, name, st, warn in rows:
            f.write(f"| {hv} | `{name}` | {st} | {'<br>'.join(w.replace('|', '/') for w in warn)} |\n")
        f.write(rack_md)
    return rows, failures


def _racks(outdir, rows, failures):
    """E11 H5:examples/rack/ → rack/(機架組態 JSON、液位槽點位表 / 程式 / 情境;E11 H6 起含子資料夾,
    例 rack/mixer_1215c/),回傳 index.md 的機架組態摘要段落。"""
    from plc_st.rack import build as rack_build, format_rack
    for path in sorted(glob.glob(os.path.join(RACKS, "**", "*"), recursive=True)):
        if not os.path.isfile(path):
            continue
        name = os.path.relpath(path, RACKS).replace(os.sep, "/")
        os.makedirs(os.path.dirname(os.path.join(outdir, "rack", name)), exist_ok=True)
        shutil.copy(path, os.path.join(outdir, "rack", name))
        rows.append(("機架組態" if name.endswith(".json") and "scenario" not in name else "HV-S12 範例", f"rack/{name}", "OK", []))
    try:
        with open(os.path.join(RACKS, RACK_DEMO), encoding="utf-8") as f:
            rk = rack_build(f.read())
    except Exception as e:  # 型錄與範例組態不同步
        failures.append(f"rack/{RACK_DEMO}: {e}")
        return ""
    errs = rk.summary()["errors"]
    if errs:
        failures.append(f"rack/{RACK_DEMO}: 機架組態有 {errs} 個錯誤")
    return ("\n## 機架組態(E11 H5:HV-S11 / HV-S12)\n\n"
            f"`rack/{RACK_DEMO}` 是 HV-S11 / HV-S12 使用的機架組態(與 Web「模擬」頁機架卡「下載 rack.json」同格式)。"
            "TIA Portal 裝置總覽的位址與下表不同時,把實際起始位址寫進組態檔的 `start`,再執行 "
            f"`plc-st hw check rack/{RACK_DEMO}` 確認;對照表 `hv_s11_s12_sheet.md` 可直接填寫實際位址與類比讀值,"
            "`hv_s11_tags_rack.xlsx` / `hv_s12_tags_rack.xlsx` 為位址依機架配置的 TIA PLC 變數表(類比點註解附量程與工程值)。\n\n"
            "```text\n" + format_rack(rk, f"rack/{RACK_DEMO}") + "```\n")


def _multiaxis(outdir, rows, failures):
    """F1a:E12 多軸綜合範例 examples/multiaxis/ → multiaxis/(HV-S13 的程式、多 POU 工作區、點位表、機架組態、情境),
    回傳 index.md 的多軸範例段落(機架摘要)。"""
    from plc_st.rack import build as rack_build, format_rack
    os.makedirs(os.path.join(outdir, "multiaxis"), exist_ok=True)
    for path in sorted(glob.glob(os.path.join(MULTIAXIS, "*"))):
        if os.path.isfile(path):
            name = os.path.basename(path)
            shutil.copy(path, os.path.join(outdir, "multiaxis", name))
            rows.append(("HV-S13 範例", f"multiaxis/{name}", "OK", []))
    try:
        with open(os.path.join(MULTIAXIS, "rack.json"), encoding="utf-8") as f:
            rk = rack_build(f.read())
    except Exception as e:  # 型錄與範例組態不同步
        failures.append(f"multiaxis/rack.json: {e}")
        return ""
    errs = rk.summary()["errors"]
    if errs:
        failures.append(f"multiaxis/rack.json: 機架組態有 {errs} 個錯誤")
    return ("\n## 多軸綜合範例(E12:HV-S13)\n\n"
            "`multiaxis/` 是 HV-S13 的四柱同步升降平台(使用者手冊第 15 節;自行撰寫的匿名設備):"
            "`lift4.st` 是多 POU 工作區 `lift4_ws.json`(`types.st` + `fb_axis.st` + `main.st`)合併後的程式,"
            "`lift4.csv` 是 52 點點位表,`rack.json` 是機架組態,`lift4.scenario.json` 是完整動作的 38 步情境(21 條設備回授),"
            "`fb_axis.unit.json` 是 FB_Axis 的單元情境。要匯入 TIA Portal 的是 `hv_s13_lift4.scl` 與 `hv_s13_tags_rack.xlsx`;"
            "`hv_s13_test.txt` 是同一支程式在虛擬 PLC 上的情境結果,`hv_s13_hw.txt` 是機架與點位表的交叉檢查。"
            "裝置組態與下表相同時,HV-S11 的位址對照結果可以直接沿用。\n\n"
            "```text\n" + format_rack(rk, "multiaxis/rack.json") + "```\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-o", "--out", default="hw_pack", help="輸出目錄(預設 ./hw_pack)")
    ap.add_argument("--zip", action="store_true", help="另外打包成 <輸出目錄>.zip")
    a = ap.parse_args(argv)
    rows, failures = build(a.out)
    if a.zip:
        out = os.path.abspath(a.out)
        with zipfile.ZipFile(out + ".zip", "w", zipfile.ZIP_DEFLATED) as z:
            for dirpath, _, files in os.walk(out):
                for fn in files:
                    full = os.path.join(dirpath, fn)
                    z.write(full, os.path.relpath(full, os.path.dirname(out)))
        print(f"wrote {out}.zip")
    print(f"{len(rows)} 個檔案 → {os.path.abspath(a.out)}(index.md)")
    for x in failures:
        print(f"FAIL {x}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
