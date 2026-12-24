"""實務工控題庫(plc_st/benchmark_tasks/,隨套件安裝):載入題目並批次驗證參考解。

每題一個資料夾(名稱 `NN_slug`):
    task.json       {"id": "BM-01", "title": "...", "tags": [...], "exports": [...](選用)}
    requirement.md  需求文字(交給 LLM 的就是這份,加上點位表)
    points.csv      點位表(name,type,direction,init,comment[,address])
    scenario.json   情境:輸入時序 + 預期輸出 + "invariants"(互鎖/安全條件,每個掃描週期檢查)
    reference.st    參考解

驗證項目(`validate_task`):
    points    參考解宣告與點位表一致(名稱、型別、區段、位址)
    check     靜態檢查無 error
    scenario  情境全部通過(含逐週期不變式)
    export    依 exports 清單匯出;plcopen 必須通過 TC6 XSD,且至少 MIN_EXPORTS 種格式成功
"""
import glob
import json
import os

from .checker import check
from .export import export, validate_plcopen
from .lexer import STError
from .parser import parse
from .scenario import run_scenario_detail
from .tags import parse_tags

# D1:題庫放在套件內(原 tests/benchmark/tasks/),`pip install .` 後 `plc-st bench` / `eval --suite bench` 也有題目
TASK_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "benchmark_tasks")
ALL_EXPORTS = ["plcopen", "scl", "l5x", "gxworks", "sysmac"]
MIN_EXPORTS = 3
FILES = ("task.json", "requirement.md", "points.csv", "scenario.json", "reference.st")
_SECTION = {"VAR_INPUT": "input", "VAR_OUTPUT": "output", "VAR_IN_OUT": "inout"}


class Task:
    def __init__(self, path):
        self.path = path
        self.slug = os.path.basename(path)
        missing = [f for f in FILES if not os.path.exists(os.path.join(path, f))]
        if missing:
            raise STError(f"benchmark {self.slug}: 缺少 {', '.join(missing)}")
        meta = json.loads(self._read("task.json"))
        self.id, self.title = meta["id"], meta["title"]
        self.tags = meta.get("tags", [])
        self.exports = meta.get("exports", ALL_EXPORTS)
        self.requirement = self._read("requirement.md").strip()
        self.points = self._read("points.csv")
        self.scenario = self._read("scenario.json")
        self.reference = self._read("reference.st")

    def _read(self, name):
        with open(os.path.join(self.path, name), encoding="utf-8") as f:
            return f.read()

    def prompt(self):
        """交給 LLM 的需求:需求文字 + 點位表(變數名稱必須照點位表)。"""
        return (f"{self.requirement}\n\n點位表(變數名稱、型別、方向必須完全照此宣告):\n"
                f"```csv\n{self.points.strip()}\n```")


def load_tasks(task_dir=TASK_DIR, ids=None):
    tasks = [Task(p) for p in sorted(glob.glob(os.path.join(task_dir, "*"))) if os.path.isdir(p)]
    seen = set()
    for t in tasks:
        if t.id in seen:
            raise STError(f"benchmark: 題號重複 {t.id}")
        seen.add(t.id)
    if ids:
        want = {i.upper() for i in ids}
        miss = [i for i in ids if i.upper() not in {t.id.upper() for t in tasks} and i not in {t.slug for t in tasks}]
        if miss:
            raise STError(f"benchmark: unknown task {', '.join(miss)}")
        tasks = [t for t in tasks if t.id.upper() in want or t.slug in ids]
    return tasks


def points_mismatch(src, points):
    """點位表每一列都要在程式中以相同型別/區段/位址宣告。回傳差異訊息清單。"""
    decls = {d["name"].lower(): d for d in parse(src)["decls"]}
    out = []
    for r in parse_tags(points):
        d = decls.get(r["name"].lower())
        if d is None:
            out.append(f"{r['name']}: 未宣告")
            continue
        want_sec = _SECTION.get(r["section"], "local")
        typ = (d["type"] or "").upper() + (f"({d['strlen']})" if d.get("strlen") else "")
        if typ.replace(" ", "") != r["type"].replace(" ", ""):
            out.append(f"{r['name']}: 型別 {typ} ≠ 點位表 {r['type']}")
        if r["address"]:
            if (d.get("addr") or "").upper() != r["address"].upper():
                out.append(f"{r['name']}: 位址 {d.get('addr')} ≠ 點位表 {r['address']}")
        elif d["section"] != want_sec:
            out.append(f"{r['name']}: 區段 {d['section']} ≠ 點位表 {r['section']}")
        if r["section"] == "VAR CONSTANT" and not d.get("const"):
            out.append(f"{r['name']}: 點位表為 CONST,程式未宣告 CONSTANT")
        if r["section"] == "VAR RETAIN" and not d.get("retain"):
            out.append(f"{r['name']}: 點位表為 RETAIN,程式未宣告 RETAIN")
    return out


def validate_source(task, src, xsd=True):
    """以題目的點位表/情境/匯出規則驗證一支 ST(參考解或 LLM 產出)。

    回傳 {"points": [...], "check": [...], "scenario": [...], "invariants": [...](scenario 中逐週期不變式違反),
          "late_only": bool(診斷:情境失敗全部只是晚 1 個掃描週期;不影響 passed),
          "export": {fmt: "ok"|錯誤}, "export_ok": int, "passed": bool}。"""
    res = {"points": [], "check": [], "scenario": [], "export": {}}
    try:
        res["points"] = points_mismatch(src, task.points)
    except STError as e:
        res["points"] = [f"parse: {e}"]
    res["check"] = [str(i) for i in check(src) if i.severity == "error"]
    res["invariants"] = []  # 逐週期安全/互鎖條件違反(情境失敗的子集,評測時單獨統計)
    res["late_only"] = False  # 診斷(不影響 passed):情境失敗全部是 expect「晚 1 個掃描週期才達到」
    try:
        fails = [(s["step"], c) for s in run_scenario_detail(src, task.scenario, probe_late=True)
                 for c in s["checks"] if not c["pass"]]
        for step, f in fails:
            msg = (f"{step}: {f['var']} 期望 {f['expected']!r} 實際 {f['actual']!r}"
                   + (f"(第 {f['cycle']} 週期)" if "cycle" in f else "")
                   + (" [晚 1 週期即符合]" if f.get("late_ok") else ""))
            res["scenario"].append(msg)
            if "cycle" in f:
                res["invariants"].append(msg)
        res["late_only"] = bool(fails) and all(f.get("late_ok") for _, f in fails)
    except STError as e:
        res["scenario"] = [f"執行錯誤: {e}"]
    for fmt in task.exports:
        try:
            out = export(src, fmt)
            if fmt == "plcopen" and xsd:
                bad = validate_plcopen(out)
                res["export"][fmt] = "ok" if not bad else f"XSD: {bad[:2]}"
            else:
                res["export"][fmt] = "ok"
        except Exception as e:  # 匯出拒絕也記錄原因
            res["export"][fmt] = f"{type(e).__name__}: {e}"
    ok_exports = [f for f, v in res["export"].items() if v == "ok"]
    res["export_ok"] = len(ok_exports)
    res["passed"] = (not res["points"] and not res["check"] and not res["scenario"]
                     and res["export"].get("plcopen") == "ok" and len(ok_exports) >= MIN_EXPORTS)
    return res


def validate_task(task, xsd=True):
    return validate_source(task, task.reference, xsd)


def main_bench(ids=None, xsd=True, verbose=False, task_dir=TASK_DIR):
    """CLI `bench`:驗證題庫參考解,印出表格;全部通過回傳 0。"""
    tasks = load_tasks(task_dir, ids)
    fails = 0
    for t in tasks:
        r = validate_task(t, xsd)
        exp = " ".join(f"{f}{'✓' if v == 'ok' else '✗'}" for f, v in r["export"].items())
        print(f"{'PASS' if r['passed'] else 'FAIL'}  {t.id}  {t.title}  [匯出 {r['export_ok']}/{len(r['export'])}: {exp}]")
        if not r["passed"]:
            fails += 1
        if not r["passed"] or verbose:
            for k in ("points", "check", "scenario"):
                for m in r[k]:
                    print(f"      {k}: {m}")
            for f, v in r["export"].items():
                if v != "ok":
                    print(f"      export {f}: {v}")
    print(f"\n{len(tasks)} 題;通過 {len(tasks) - fails},失敗 {fails}")
    return 1 if fails or not tasks else 0
