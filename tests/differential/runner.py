"""交叉驗證執行器:同一支 ST 程式 + 同一組輸入序列,逐掃描週期比對虛擬 PLC 與 matiec(獨立參考實作)。

matiec(beremiz/matiec,OpenPLC 使用)把 ST 編譯成 C;這裡自動產生 CONFIGURATION 與一支 C 測試主程式,
用 gcc 編譯後執行,每個掃描週期:寫入輸入 → `config_run__` → 印出觀察變數 → 時間前進一個掃描週期。

案例格式(dict):
    name     案例名稱
    st       ST 原始碼(一個 PROGRAM,可含 FUNCTION / FUNCTION_BLOCK / TYPE;不要寫 CONFIGURATION)
    cycles   每週期的輸入變更 list[dict],{} 表示沿用上一週期;長度即掃描週期數
    observe  要比對的變數 list:頂層變數、`fb.Q`、一維陣列元素 `a[3]`
    scan_ms  掃描週期(預設 10)
    tol      REAL 相對誤差(預設 1e-6)
    expect_diff  已知差異 {變數: 說明};這些變數允許(且必須)出現不一致,見 docs/differential_report.md
    matiec_st    (選用)matiec 編譯的另一份原文;虛擬 PLC 仍執行 st。E2b 用來證明「匯出降轉後的程式」
                 (列舉 → 整數字面量)在獨立實作上與原程式逐週期一致
    matiec_fix   已知 matiec 缺陷編號(例 "M-D5");`compare(case, fixed=True)` 以修正後的 matiec 標頭編譯,
                 必須完全一致 → 證明差異全部來自該缺陷(見 MATIEC_FIXES)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from plc_st.interpreter import VirtualPLC, TIME_TYPES, time_literal  # noqa: E402

INT_TYPES = {"SINT", "INT", "DINT", "LINT", "USINT", "UINT", "UDINT", "ULINT",
             "BYTE", "WORD", "DWORD", "LWORD"}


def matiec_home():
    """回傳 matiec 目錄(含 iec2c 與 lib/C),找不到回傳 None。"""
    for d in (os.environ.get("MATIEC_HOME"), os.path.expanduser("~/.cache/plc_st/matiec")):
        if d and os.path.isfile(os.path.join(d, "iec2c")) and os.path.isdir(os.path.join(d, "lib", "C")):
            return d
    return None


# matiec 自身缺陷的最小修正(只用於證明「差異全部來自該缺陷」,預設比對仍用原版 matiec)
MATIEC_FIXES = {
    # M-D5:__normalize_timespec 以 `>` 判斷,tv_nsec 剛好 1e9 時不進位;T#500ms + T#500ms 得 {0 s, 1e9 ns},
    # 而 __time_cmp 先比秒 → 比 T#1s 小(OpenPLC 執行期同樣受影響)
    "M-D5": ("iec_std_lib.h", [("ts->tv_nsec < -1000000000 ||", "ts->tv_nsec <= -1000000000 ||"),
                               ("ts->tv_nsec > 1000000000 ||", "ts->tv_nsec >= 1000000000 ||")]),
}


def available():
    return matiec_home() is not None and shutil.which("gcc") is not None


class MatiecError(Exception):
    """matiec 編譯(iec2c)或 C 編譯失敗。"""


def _program_name(st):
    m = re.search(r"^\s*PROGRAM\s+(\w+)", st, re.I | re.M)
    if not m:
        raise ValueError("找不到 PROGRAM")
    return m.group(1)


def _c_path(plc, name):
    """ST 變數名 → C 存取式(INST0 為程式實例)。"""
    m = re.fullmatch(r"(\w+)\[(-?\d+)\]", name)
    if m:
        base, i = m.group(1), int(m.group(2))
        dims = plc.arrays.get(base.lower())
        if not dims or len(dims) != 1:
            raise ValueError(f"只支援一維陣列元素:{name}")
        # matiec:基本型別陣列元素包成 __IEC_xxx_t(需 .value);STRUCT 元素不包
        suffix = ".value" if plc.types.get(base.lower()) else ""
        return f"INST0.{base.upper()}.value.table[{i - dims[0][0]}]{suffix}"
    parts = name.upper().split(".")
    if len(parts) > 1 and parts[0].lower() in plc.fbs:  # FB 實例成員:INST0.T.Q.value
        return "INST0." + ".".join(parts) + ".value"
    if len(parts) > 1:  # STRUCT 欄位:INST0.S.value.B.X.value(巢狀 STRUCT 欄位不包,基本型別葉節點包 .value)
        return f"INST0.{parts[0]}.value." + ".".join(parts[1:]) + ".value"
    return f"INST0.{parts[0]}.value"


def _c_literal(typ, v):
    typ = (typ or "").upper()
    if typ == "BOOL":
        return "1" if v else "0"
    if typ in TIME_TYPES:
        if isinstance(v, str):  # 情境可寫 T#1s / TOD#08:00:00(C3:BM-29 照明時段)
            v = time_literal(v)
        ns = int(round(float(v) * 1_000_000))
        return f"(IEC_TIMESPEC){{{ns // 1_000_000_000}, {ns % 1_000_000_000}}}"
    if typ in ("REAL", "LREAL"):
        return repr(float(v))
    if typ.startswith("STRING"):
        return None
    return f"{int(v)}LL"


_PRELUDE = r"""
#include <stdio.h>
#include "iec_std_lib.h"
#include "accessor.h"
#include "POUS.h"
IEC_TIME __CURRENT_TIME;
BOOL __DEBUG;
extern unsigned long long common_ticktime__;
void config_init__(void); void config_run__(unsigned long);
extern %(T)s_data__ RES0__INST0;
#define INST0 RES0__INST0
/* matiec 的 runtime 轉接函式(OpenPLC runtime 也是這樣提供) */
#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
int iec_lib_snprintf(char *s, size_t n, const char *f, ...) { va_list a; va_start(a, f); int r = vsnprintf(s, n, f, a); va_end(a); return r; }
double iec_lib_strtod(const char *p, char **e) { return strtod(p, e); }
float iec_lib_strtof(const char *p, char **e) { return strtof(p, e); }
double iec_lib_acos(double x) { return acos(x); }
double iec_lib_asin(double x) { return asin(x); }
double iec_lib_atan(double x) { return atan(x); }
double iec_lib_cos(double x) { return cos(x); }
double iec_lib_exp(double x) { return exp(x); }
double iec_lib_fmod(double x, double y) { return fmod(x, y); }
double iec_lib_log(double x) { return log(x); }
double iec_lib_log10(double x) { return log10(x); }
double iec_lib_pow(double x, double y) { return pow(x, y); }
double iec_lib_sin(double x) { return sin(x); }
double iec_lib_sqrt(double x) { return sqrt(x); }
double iec_lib_tan(double x) { return tan(x); }
static void set_str(IEC_STRING *s, const char *v, int n) { s->len = n; memcpy(s->body, v, n); }
static void p_i(long long v) { printf("I %%lld\n", v); }
static void p_u(unsigned long long v) { printf("U %%llu\n", v); }
static void p_f(float v) { printf("F %%.9g\n", v); }
static void p_d(double v) { printf("D %%.17g\n", v); }
static void p_t(IEC_TIMESPEC v) { printf("T %%lld\n", (long long)v.tv_sec * 1000000000LL + v.tv_nsec); }
static void p_s(IEC_STRING v) { printf("S "); for (int i = 0; i < v.len; i++) printf("%%02x", v.body[i]); printf("\n"); }
#define P(x) _Generic((x), int8_t: p_i, int16_t: p_i, int32_t: p_i, int64_t: p_i, \
    uint8_t: p_u, uint16_t: p_u, uint32_t: p_u, uint64_t: p_u, float: p_f, double: p_d, \
    IEC_TIMESPEC: p_t, IEC_STRING: p_s)(x)
int main(void) {
  config_init__();
"""


def _parse_line(line):
    kind, _, val = line.partition(" ")
    if kind in ("I", "U"):
        return int(val)
    if kind in ("F", "D"):
        return float(val)
    if kind == "T":
        ns = int(val)
        return ns // 1_000_000 if ns % 1_000_000 == 0 else ns / 1_000_000
    if kind == "S":
        return bytes.fromhex(val).decode("latin-1")
    raise ValueError(line)


def run_matiec(case, workdir=None, fixed=False):
    """以 matiec 執行案例,回傳 list[dict](每週期觀察值)。fixed=True 時套用 case["matiec_fix"] 的標頭修正。"""
    home = matiec_home()
    if home is None:
        raise MatiecError("找不到 matiec(先執行 tools/build_matiec.sh)")
    st, scan = case.get("matiec_st") or case["st"], case.get("scan_ms", 10)
    plc = VirtualPLC(st, scan_ms=scan)  # 只用來取得變數型別與陣列界限
    prog = _program_name(st)
    src = st + f"""
CONFIGURATION Config0
  RESOURCE Res0 ON PLC
    TASK task0(INTERVAL := T#{scan}ms, PRIORITY := 0);
    PROGRAM inst0 WITH task0 : {prog};
  END_RESOURCE
END_CONFIGURATION
"""
    body = []
    for k, inputs in enumerate(case["cycles"]):
        for name, v in inputs.items():
            base = re.sub(r"\[.*", "", name).lower()
            typ = plc.types.get(base)
            lit = _c_literal(typ, v)
            path = _c_path(plc, name)
            if lit is None:
                b = str(v).encode("latin-1")
                cstr = "".join(f"\\x{c:02x}" for c in b)
                body.append(f'  set_str(&{path}, "{cstr}", {len(b)});')
            else:
                body.append(f"  {path} = {lit};")
        body.append(f"  config_run__({k});")
        body += [f"  P({_c_path(plc, n)});" for n in case["observe"]]
        body.append("  __CURRENT_TIME.tv_nsec += common_ticktime__;"
                    " while (__CURRENT_TIME.tv_nsec >= 1000000000) {"
                    " __CURRENT_TIME.tv_nsec -= 1000000000; __CURRENT_TIME.tv_sec++; }")
    harness = _PRELUDE % {"T": prog.upper()} + "\n".join(body) + "\n  return 0;\n}\n"

    tmp = workdir or tempfile.mkdtemp(prefix="plcdiff_")
    try:
        with open(os.path.join(tmp, "prog.st"), "w", encoding="latin-1") as f:
            f.write(src)
        with open(os.path.join(tmp, "harness.c"), "w") as f:
            f.write(harness)
        if fixed:  # 修正版標頭放在工作目錄,#include "..." 會先找到它
            header, repl = MATIEC_FIXES[case["matiec_fix"]]
            with open(os.path.join(home, "lib", "C", header)) as f:
                text = f.read()
            for a, b in repl:
                if a not in text:
                    raise MatiecError(f"{case['matiec_fix']}: 找不到要修正的程式碼 {a!r}(matiec 版本不同?)")
                text = text.replace(a, b)
            with open(os.path.join(tmp, header), "w") as f:
                f.write(text)
        r = subprocess.run([os.path.join(home, "iec2c"), "-I", os.path.join(home, "lib"), "prog.st"],
                           cwd=tmp, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise MatiecError("iec2c: " + (r.stderr or r.stdout).strip()[-2000:])
        r = subprocess.run(["gcc", "-w", "-O0", "-I.", "-I" + os.path.join(home, "lib", "C"), "-o", "run",
                            "harness.c", "Config0.c", "Res0.c", "-lm"],
                           cwd=tmp, capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            raise MatiecError("gcc: " + r.stderr.strip()[-2000:])
        r = subprocess.run([os.path.join(tmp, "run")], capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            raise MatiecError(f"執行失敗 rc={r.returncode}: {r.stderr[-500:]}")
    finally:
        if workdir is None:
            shutil.rmtree(tmp, ignore_errors=True)
    lines = r.stdout.splitlines()
    obs, out = case["observe"], []
    for k in range(len(case["cycles"])):
        chunk = lines[k * len(obs):(k + 1) * len(obs)]
        out.append({n: _parse_line(x) for n, x in zip(obs, chunk)})
    return out


def run_vplc(case):
    """以本專案虛擬 PLC 執行案例,回傳 list[dict]。"""
    plc = VirtualPLC(case["st"], scan_ms=case.get("scan_ms", 10))
    out = []
    for inputs in case["cycles"]:
        for name, v in inputs.items():
            plc.set_input(name, v)
        plc.scan(1)
        out.append({n: plc.get(n) for n in case["observe"]})
    return out


def _norm(v):
    if isinstance(v, bool):
        return int(v)
    return v


def _same(a, b, tol):
    a, b = _norm(a), _norm(b)
    if isinstance(a, float) or isinstance(b, float):
        try:
            a, b = float(a), float(b)
        except (TypeError, ValueError):
            return False
        if a == b:
            return True
        return abs(a - b) <= tol * max(abs(a), abs(b), 1e-30)
    return a == b


def compare(case, fixed=False):
    """回傳不一致清單 [(週期, 變數, 虛擬PLC值, matiec值)];空清單表示一致。"""
    ref, got = run_matiec(case, fixed=fixed), run_vplc(case)
    tol = case.get("tol", 1e-6)
    diffs = []
    for k, (r, g) in enumerate(zip(ref, got)):
        for n in case["observe"]:
            if not _same(g[n], r[n], tol):
                diffs.append((k, n, g[n], r[n]))
    return diffs
