"""AI 規格訪談(E15 / 使用者決定 U22「從客戶需求開始」)。

客戶需求文字 → LLM 擬出系統 / 單元拆解、控制系統規劃與每個單元的控制規格草稿(`spec.py` 格式),
人逐題回答待確認問題 → `refine` 帶入回答再整理。原則(U21):**LLM 只找缺口與提問,不替人填數值**。

確定性的把關(不論 LLM 怎麼回答都會執行):
- `sanitize()`:LLM 填的每個數值(設定值、回差、逾時秒數)、點位極性(contact / active / fail_state / safety)、
  安全責任、互鎖條件都要附 `quote` —— 一字不差引用需求原文或人的回答,且數值出現在引文中
  (逾時可由分 / 小時換算);否則**改回 TBD**並記入 `draft.reverted`。描述、註解、順序步驟中來源找不到的數字改成 TBD。
  LLM 寫的位址一律移除(由機架規劃配置)。
- `auto_questions()`:每個 TBD 數值、沒有極性的 BOOL 輸入、沒有責任歸屬的安全功能各自產生一題待確認問題
  (帶 `target`,`refine` 可不經 LLM 直接把回答寫回對應欄位,來源 `user`)。
- `plan_rack()`:I/O 估算(DI / DQ / AI / AQ,預設預留 20 %)→ 建議的 S7-1200 機架(CPU 1214C DC/DC/DC +
  SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / SM 1232 AQ4),以 `rack.build` 驗證(插槽數、5 V 匯流排),
  BOOL 點位沿用 `hw assign` 配置位址,類比點依序配置到擴充模組的通道(量程 4–20 mA,待確認)。

範圍:本工具負責**控制系統**;製程設計、設備選型與計算、預算、工期、法規許可列在 `plan.external_inputs`
(需由製程 / 專業工程師提供)。
"""
import copy
import csv
import io
import json
import math
import re

from .lexer import STError
from .llm import LLMError
from .parser import parse_addr
from .spec import (CONTACTS, RESPONSIBILITIES, SAFETY_LEVELS, _expr_names, base_type, driven_elsewhere, io_role, is_hard_output,
                   is_trip_input, load_spec, polarity_needs)
from .spec_answers import _DUR, _UNIT, _dur_factor, mask_models, normalize, parse_io
from .spec_answers import _numbers as _find_numbers

DRAFT_MARK = "CONTROL SPEC DRAFT"
REFINE_MARK = "CONTROL SPEC REFINE"
DEFAULT_SPARE = 20
DEFAULT_CPU = "CPU 1214C DC/DC/DC"
MODULES = {"DI": ("SM 1221 DI16", 16), "DQ": ("SM 1222 DQ16", 16), "AI": ("SM 1231 AI4", 4), "AQ": ("SM 1232 AQ4", 4)}
CPU_IO = {"DI": 14, "DQ": 10}  # CPU 1214C 內建 AI 0–10 V 只有 2 點,現場類比多為 4–20 mA → 類比一律放擴充模組
_POLARITY = ("contact", "active", "fail_state", "safety")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

SCHEMA = """{
  "project": "<short project name>",
  "external_inputs": ["<what the process / professional engineers must supply (process design, equipment sizing, permits...)>"],
  "units": [{
    "name": "<ST identifier, e.g. CoolingTower>",
    "description": "<what the unit does, in the requirement's language>",
    "functions": ["<control function>", "..."],
    "io": [{"name": "<ST identifier>", "type": "BOOL|INT|REAL", "direction": "IN|OUT",
            "kind": "DI|DQ|AI|AQ", "comment": "<meaning>",
            "contact": "NO|NC|TBD", "active": "<what TRUE means>|TBD", "fail_state": "TRUE|FALSE|TBD",
            "safety": "none|backup|hardwired|TBD", "quote": "<verbatim text that states the polarity, or empty>"}],
    "setpoints": [{"name": "<UPPER_CASE constant>", "value": "TBD", "unit": "<unit>", "hysteresis": "TBD",
                   "comment": "<meaning>", "quote": ""}],
    "timeouts": [{"name": "<UPPER_CASE constant>", "seconds": "TBD", "comment": "<meaning>", "quote": ""}],
    "sequences": [{"name": "<start / stop ...>", "steps": ["<step>", "..."]}],
    "interlocks": [{"name": "<meaning>", "expr": "<ST boolean expression over io / setpoint names that must hold every scan>",
                    "quote": ""}],
    "safety_functions": [{"name": "<E-stop ...>", "description": "<what it protects>",
                          "responsibility": "safety_relay|safety_plc|plc_backup|TBD", "io": ["<io name>"], "quote": ""}],
    "open_questions": [{"question": "<one concrete question for the customer / engineer>"}]
  }]
}"""

DRAFT_SYSTEM = f"""You are a senior industrial control-system engineer interviewing a customer. ({DRAFT_MARK})
From the customer's requirement, draft the CONTROL SYSTEM part only: split the plant into control units (one PROGRAM / FUNCTION_BLOCK each),
list each unit's control functions, field I/O, setpoints, timeouts, start / stop sequences, interlocks and safety functions,
and ask the questions a careful engineer would ask before writing any PLC code.
Rules (strict):
- NEVER invent numbers. A setpoint value, hysteresis or timeout that the requirement states MUST be filled, with the exact fragment
  copied into "quote" (e.g. requirement "start the fan above 32 °C" -> "value": 32, "quote": "above 32 °C"); everything not stated
  is "TBD". The same holds for input contact type (NO / NC), what TRUE means, wire-break value, safety level and safety
  responsibility: "TBD" unless stated, with "quote". Outputs need no contact / fail_state.
- Interlocks are permissive / protective conditions that must be TRUE in EVERY scan, written as ST boolean expressions over io and
  constant names only, e.g. "NOT (pump_run AND low_level)"; do not write control rules (hysteresis, sequences) or timers as interlocks.
- Write description, comments, functions, steps, questions and external_inputs in the same natural language as the requirement.
- For every TBD you leave, the gap is recorded automatically; add open_questions only for things that are not a single field
  (missing functions, operating modes, alarm handling, start-up / shutdown philosophy, ambiguous wording).
- Safety functions (E-stop, guard, over-temperature / over-pressure trip) must be implemented by a certified safety relay or safety PLC;
  the main PLC program can only be a functional backup. Do not decide the responsibility yourself.
- Process design, equipment sizing / calculation, budget, schedule and permits are out of scope: list them in "external_inputs".
- Units: one per equipment group that becomes its own PROGRAM / FUNCTION_BLOCK (e.g. pump set, cooling tower fan); keep panel lamps
  and alarms with the equipment they belong to; a small plant may be a single unit. A unit's io lists EVERY point it reads or
  writes; a physical point used by several units appears in each of them with the same name.
- Names are ST identifiers (letters, digits, underscore). Do not write I/O addresses (they are assigned from the rack plan).
- Answer with exactly one ```json code block following this schema, then nothing else:
{SCHEMA}"""

REFINE_SYSTEM = f"""You are a senior industrial control-system engineer updating a control specification draft. ({REFINE_MARK})
You get the customer's original requirement, the current draft (JSON) and the answers the customer / engineers gave to open questions.
Update the units so they reflect the answers: fill values, polarity and responsibilities that the answers state, add / remove I/O,
functions, interlocks or sequences the answers require, and add new open_questions for gaps the answers reveal.
Rules (strict):
- A value may only be filled when the requirement or an answer states it; copy the exact fragment into "quote". Otherwise keep "TBD".
- Keep names stable (do not rename existing io / setpoints / timeouts). Keep existing question objects with their "id".
- Do not write I/O addresses. Do not decide safety responsibilities that nobody stated.
- Answer with exactly one ```json code block containing {{"units": [...]}} in the same schema as the draft, then nothing else:
{SCHEMA}"""


# ---------------------------------------------------------------- prompt / 回應解析
def draft_prompt(requirement):
    return DRAFT_SYSTEM, "Customer requirement:\n" + requirement.strip() + "\n"


def refine_prompt(spec, answers):
    body = {"project": spec.get("project", ""), "units": [_strip_meta(u) for u in spec["units"]]}
    qa = [f"- {q['id']} [{u['name']}] {q.get('question', '')}\n  answer: {answers.get(q['id'], q.get('answer') or '(no answer yet)')}"
          for u in spec["units"] for q in u["open_questions"]]
    user = ("Customer requirement:\n" + (spec.get("requirement") or "").strip() + "\n\nCurrent draft:\n```json\n"
            + json.dumps(body, ensure_ascii=False, indent=1) + "\n```\n\nAnswers:\n" + "\n".join(qa) + "\n")
    return REFINE_SYSTEM, user


def _strip_meta(u):
    out = copy.deepcopy(u)
    for r in out.get("io", []):
        r.pop("address", None)
    return out


def parse_json_reply(text):
    """LLM 回覆 → dict:優先取 ```json 區塊,否則取第一個 { 到最後一個 }。"""
    m = re.search(r"```(?:json)?\s*\n(.*?)```", text, re.S)
    body = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, ValueError) as e:
        raise LLMError(f"spec draft: LLM 回覆不是合法的 JSON({e});回覆開頭:{text[:200]!r}") from None
    if not isinstance(data, dict) or not isinstance(data.get("units"), list) or not data["units"]:
        raise LLMError("spec draft: LLM 回覆缺少 units 清單")
    return data


# ---------------------------------------------------------------- 來源把關
def _norm(s):
    return re.sub(r"\s+", "", str(s or "")).lower()


# 條列編號(「4. 泵浦出口有壓力開關」的 4)不是數值來源
_LIST_NO = re.compile(r"^\s*[(]?\d{1,2}\s*[.、)](?!\d)", re.M)


def _numbers(text):
    """文字中的數值(全形、千分位、中文數字、`10s` 這種緊接單位的都算;條列編號與識別字內的數字不算)。"""
    return {float(n[0]) for n in _find_numbers(_LIST_NO.sub(" ", normalize(text)))}


def _quote_seconds(quote):
    """引文中的時間 → 可接受的秒數:有寫單位的依單位換算(「10 分鐘」→ 600,填 10 不算有來源);沒有單位的數字當秒。"""
    s = _LIST_NO.sub(" ", normalize(quote))
    ds = list(_DUR.finditer(s))
    out = {round(float(d.group(1)) * _dur_factor(d.group(2)), 6) for d in ds}
    if len(ds) > 1:                                   # 「1 分 30 秒」
        out.add(round(sum(float(d.group(1)) * _dur_factor(d.group(2)) for d in ds), 6))
    return out | {float(n[0]) for n in _find_numbers(_DUR.sub(" ", s))}


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _to_num(v):
    if _is_num(v):
        return v
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", v):
        f = float(v)
        return int(f) if f.is_integer() else f
    return None


class _Guard:
    """依需求原文與人的回答判斷 LLM 填的內容有沒有來源。"""

    def __init__(self, requirement, answers=()):
        self.req = _norm(requirement)
        self.ans = [_norm(a) for a in answers if str(a or "").strip()]
        self.nums = _numbers(requirement) | set().union(*[_numbers(a) for a in answers]) if answers else _numbers(requirement)
        self.reverted = []

    def source_of(self, quote):
        """引文出現在回答 → user、出現在需求原文 → doc、都沒有 → None。"""
        q = _norm(quote)
        if len(q) < 2:
            return None
        if any(q in a for a in self.ans):
            return "user"
        if q in self.req:
            return "doc"
        return None

    def revert(self, unit, item, field, value, reason):
        self.reverted.append({"unit": unit, "item": item, "field": field, "llm_value": value, "reason": reason})

    def scrub(self, unit, item, field, text):
        """自由文字中來源找不到的數字 → TBD(含緊接單位的 `5s`、中文數字「五秒」)。"""
        if not isinstance(text, str):
            return text

        text = text.translate(_FULL)
        masked = [mask_models(text)]                     # 硬體型號 / 標準編號原樣保留(不是數值)

        def rep(m):
            n, unit_ = m.group("n"), m.groupdict().get("u") or ""
            if "u" in m.groupdict() and not masked[0][m.start("n"):m.end("n")].strip():
                return m.group(0)
            vals = _numbers(n + (unit_ or "秒"))
            if vals and vals <= self.nums:
                return m.group(0)
            self.revert(unit, item, field, n, "文字中的數字在需求原文與回答中都找不到")
            return "TBD" + (" " + unit_ if unit_ and unit_[0] not in " %°" and unit_[0].isascii() else unit_)
        return _TXT_CN.sub(rep, _TXT_NUM.sub(rep, text))


_FULL = {ord("0") + i: str(i) for i in range(10)}
_TXT_NUM = re.compile(r"(?<![A-Za-z0-9_.%#])(?P<n>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?P<u>\s*(?:" + _UNIT + r"))?(?![A-Za-z0-9_])")
_TXT_CN = re.compile(r"(?<![第零〇一二兩三四五六七八九十百千])(?P<n>[一二兩三四五六七八九十百千]+)(?=\s*(?:毫秒|秒|分鐘|小時|度|%|rpm|bar|公[尺分釐升斤噸]))")


def _states(field, value, quote):
    """引文有沒有寫到這一點:接點型式要出現 NO / NC(常開 / 常閉),斷線值要寫明斷線時讀到同一個值,安全等級 / 責任要出現對應關鍵字;
    active(TRUE 代表什麼)只要求引文有來源。"""
    q = str(quote or "")
    if field == "contact":
        return bool(re.search(dict(_CONTACT)[value], q, re.I)) if value in dict(_CONTACT) else False
    if field == "fail_state":        # 引文寫的斷線讀值必須就是這個值;沒寫明 TRUE / FALSE、寫了兩種 → 不算(PR #117 審查:引文 FALSE、填 TRUE 也通過)
        return parse_io(re.sub(r"((?:斷線|斷電|wire[- ]?break|open[- ]circuit)[^,、,。;;]{0,6})\s*[,、,]\s*", r"\1 ", q, flags=re.I))[0].get("fail_state") == value
    if field == "safety":
        return bool(re.search(dict(_LEVEL)[value], q, re.I)) if value in dict(_LEVEL) else False
    if field == "responsibility":
        return bool(re.search(dict(_RESP)[value], q, re.I))
    return True


def _value_ok(value, quote, seconds=False):
    return any(abs(value - n) < 1e-6 for n in (_quote_seconds(quote) if seconds else _numbers(quote)))


def sanitize(data, requirement, answers=(), prev=None):
    """LLM 的草稿(dict)→ 正規化後的規格 dict(spec_version 1)與 reverted 清單。prev:refine 前的規格(保留位址、問題與回答)。"""
    g = _Guard(requirement, answers)
    units, seen_units = [], set()
    for k, u in enumerate(data.get("units") or []):
        if not isinstance(u, dict):
            continue
        name = str(u.get("name") or "").strip()
        if not _IDENT.match(name) or name.lower() in seen_units:
            fixed = re.sub(r"\W", "_", name) if name else ""
            fixed = fixed if _IDENT.match(fixed) and fixed.lower() not in seen_units else f"Unit{k + 1}"
            if name != fixed:
                g.revert(fixed, "unit", "name", name, "單元名稱不是合法的 ST 識別字或重複,已改名")
            name = fixed
        seen_units.add(name.lower())
        units.append(_sanitize_unit(u, name, g))
    if not units:
        raise LLMError("spec draft: LLM 回覆沒有可用的單元")
    out = {"spec_version": 1, "project": str(data.get("project") or (prev or {}).get("project") or "").strip(),
           "requirement": requirement, "units": units}
    ext = data.get("external_inputs") or (prev or {}).get("plan", {}).get("external_inputs") or []
    out["plan"] = {"scope": "控制系統(製程設計、設備選型與計算、預算、工期、法規許可不在範圍內)",
                   "external_inputs": [str(x) for x in ext if str(x).strip()]}
    return out, g.reverted


def _sanitize_unit(u, name, g):
    U = {"name": name, "description": g.scrub(name, "unit", "description", str(u.get("description") or "")),
         "functions": [g.scrub(name, "functions", "text", str(f)) for f in (u.get("functions") or []) if str(f).strip()]}
    # ---- io
    io_rows, names = [], set()
    for r in u.get("io") or []:
        if not isinstance(r, dict):
            continue
        nm = str(r.get("name") or "").strip()
        if not _IDENT.match(nm) or nm.lower() in names:
            g.revert(name, f"io {nm}", "name", nm, "點位名稱不是合法的 ST 識別字或重複,已略過")
            continue
        names.add(nm.lower())
        typ = str(r.get("type") or "BOOL").strip().upper()
        d = str(r.get("direction") or "").strip().upper()
        d = d if d in ("IN", "OUT") else ("IN" if str(r.get("kind") or "").upper() in ("DI", "AI") else "OUT")
        kind = ("DI" if d == "IN" else "DQ") if typ == "BOOL" else \
            ("AI" if d == "IN" else "AQ") if str(r.get("kind") or "").upper() in ("AI", "AQ") else ""
        row = {"name": nm, "type": typ, "direction": d, "kind": kind,
               "comment": g.scrub(name, f"io {nm}", "comment", str(r.get("comment") or ""))}
        if r.get("address"):
            g.revert(name, f"io {nm}", "address", r["address"], "位址由機架規劃配置,LLM 寫的位址已移除")
        src = g.source_of(r.get("quote"))
        fields = _POLARITY if d == "IN" else ("safety",)  # 輸出不需要接點型式 / 斷線值,LLM 填了也直接略過
        bad = []
        for f in fields:
            v = str(r.get(f) or "").strip()
            if not v or v.upper() == "TBD":
                continue
            v = v.upper() if f in ("contact", "fail_state") else v.lower() if f == "safety" else v
            if f == "safety" and v == "none" and (d == "OUT" or not is_trip_input({"name": nm})):
                continue  # 非停止 / 跳脫類點位的 none 就是預設,不算 LLM 替人決定
            if src and _states(f, v, r.get("quote")):
                row[f], row["source"] = v, src
            else:
                bad.append(f"{f}={v}")
        if bad:
            g.revert(name, f"io {nm}", "極性", ", ".join(bad),
                     "極性 / 安全等級沒有引用需求原文或回答(quote),或引文沒有寫到這一點,改回 TBD")
        if row.get("safety") and row["safety"] not in SAFETY_LEVELS:
            g.revert(name, f"io {nm}", "safety", row.pop("safety"), "safety 應為 none / backup / hardwired")
        io_rows.append(row)
    U["io"] = io_rows
    # ---- 設定值 / 逾時
    consts = set()
    for kind, key in (("setpoints", "value"), ("timeouts", "seconds")):
        rows = []
        for s in u.get(kind) or []:
            if not isinstance(s, dict):
                continue
            nm = str(s.get("name") or "").strip()
            if not _IDENT.match(nm) or nm.lower() in consts or nm.lower() in names:
                g.revert(name, f"{kind[:-1]} {nm}", "name", nm, "常數名稱不是合法的 ST 識別字或重複,已略過")
                continue
            consts.add(nm.lower())
            item = f"{kind[:-1]} {nm}"
            row = {"name": nm, key: "TBD", "source": "tbd"}
            if kind == "setpoints":
                unit_ = str(s.get("unit") or "").strip()
                row["unit"] = "" if unit_.upper() == "TBD" else unit_
            row["comment"] = g.scrub(name, item, "comment", str(s.get("comment") or ""))
            src = g.source_of(s.get("quote"))
            v = _to_num(s.get(key))
            if v is not None:
                if src and _value_ok(v, s.get("quote"), kind == "timeouts"):
                    row[key], row["source"] = v, src
                else:
                    g.revert(name, item, key, v, "數值沒有引用需求原文或回答(quote),或引文中沒有這個數值,改回 TBD")
            if kind == "setpoints" and "hysteresis" in s:
                h = _to_num(s.get("hysteresis"))
                row["hysteresis"] = "TBD"
                if h is not None:
                    if src and _value_ok(h, s.get("quote")):
                        row["hysteresis"] = h
                    else:
                        g.revert(name, item, "hysteresis", h, "回差沒有來源,改回 TBD")
            rows.append(row)
        U[kind] = rows
    # ---- 順序
    U["sequences"] = []
    for sq in u.get("sequences") or []:
        if isinstance(sq, dict):
            nm = str(sq.get("name") or "").strip()
            steps = [g.scrub(name, f"sequence {nm}", "steps", str(x)) for x in (sq.get("steps") or []) if str(x).strip()]
            U["sequences"].append({"name": nm, "steps": steps})
    # ---- 互鎖(LLM 推論的邏輯 → 來源 tbd,除非引用)
    known = names | consts
    outs = {r["name"].lower() for r in io_rows if r["direction"] == "OUT"}
    U["interlocks"] = []
    for it in u.get("interlocks") or []:
        if not isinstance(it, dict):
            continue
        nm = str(it.get("name") or "").strip()
        ex = str(it.get("expr") or "").strip()
        # LLM 把文字需求寫成運算式是一種解讀:一律 source tbd,由人確認(auto_questions 會問);引文留著供確認時對照
        row = {"name": nm, "expr": ex or "TBD", "source": "tbd"}
        if g.source_of(it.get("quote")):
            row["quote"] = str(it["quote"]).strip()
        if ex and ex.upper() != "TBD":
            try:
                refs = _expr_names(ex)
                bad = sorted(refs - known)
            except STError as e:
                refs, bad = set(), [f"語法錯誤 {e}"]
            if bad:
                g.revert(name, f"interlock {nm}", "expr", ex, f"互鎖運算式引用不存在的點位 / 常數或語法錯誤({', '.join(bad)}),改回 TBD")
                row["expr"] = "TBD"
            elif not refs & outs:
                g.revert(name, f"interlock {nm}", "expr", ex, "互鎖只引用輸入 / 常數,程式無法保證它每週期成立;"
                                                              "應寫成輸出與條件的關係(例 NOT (pump AND low_level)),改回 TBD")
                row["expr"] = "TBD"
        U["interlocks"].append(row)
    # ---- 安全功能
    U["safety_functions"] = []
    for f in u.get("safety_functions") or []:
        if not isinstance(f, dict):
            continue
        nm = str(f.get("name") or "").strip()
        resp = str(f.get("responsibility") or "").strip().lower()
        row = {"name": nm, "description": g.scrub(name, f"safety {nm}", "description", str(f.get("description") or "")),
               "responsibility": "tbd", "io": [x for x in (f.get("io") or []) if str(x).lower() in names]}
        if resp and resp != "tbd":
            if resp in RESPONSIBILITIES and g.source_of(f.get("quote")) and _states("responsibility", resp, f.get("quote")):
                row["responsibility"] = resp
            else:
                g.revert(name, f"safety {nm}", "responsibility", resp, "安全責任沒有引用需求原文或回答(quote),改回 TBD")
        U["safety_functions"].append(row)
    U["open_questions"] = [{"question": str(q.get("question") if isinstance(q, dict) else q).strip(),
                            **({"id": str(q["id"])} if isinstance(q, dict) and q.get("id") else {})}
                           for q in (u.get("open_questions") or []) if str(q.get("question") if isinstance(q, dict) else q).strip()]
    return U


# ---------------------------------------------------------------- 待確認問題
def auto_questions(spec):
    """每個 TBD 數值、沒有極性的 BOOL 輸入、沒有責任歸屬的安全功能各一題(帶 target);已有同 target 的題目不重複。
    LLM 的題目與新題目依序編號 Q1、Q2…(已有 id 的保留)。"""
    used = {q["id"] for u in spec["units"] for q in u["open_questions"] if q.get("id")}
    n = [0]

    def nid():
        while True:
            n[0] += 1
            if f"Q{n[0]}" not in used:
                used.add(f"Q{n[0]}")
                return f"Q{n[0]}"

    for u in spec["units"]:
        for q in u["open_questions"]:
            if not q.get("id"):
                q["id"] = nid()
        have = {(q["target"]["kind"], q["target"]["name"].lower()) for q in u["open_questions"] if q.get("target")}

        def ask(kind, nm, text):
            if (kind, nm.lower()) not in have:
                u["open_questions"].append({"id": nid(), "question": text, "target": {"kind": kind, "name": nm}})
                have.add((kind, nm.lower()))
        for s in u["setpoints"]:
            if s.get("value") == "TBD" or s.get("hysteresis") == "TBD":
                ask("setpoint", s["name"], f"設定值 {s['name']}({s.get('comment') or s.get('unit') or ''})的數值與單位?"
                    + ("有回差嗎(回差 = ?)" if "hysteresis" in s else ""))
        for t in u["timeouts"]:
            if t.get("seconds") == "TBD":
                ask("timeout", t["name"], f"逾時 {t['name']}({t.get('comment') or ''})是幾秒?")
        other = driven_elsewhere(spec, u)
        for r in u["io"]:
            nm = str(r.get("name") or "").strip()
            want = polarity_needs(r, driven=nm.lower() in other) if nm else ()
            if not want or target_done(u, {"kind": "io", "name": nm}, other):
                continue
            if want == ("active",) and not r.get("active"):
                ask("io", nm, f"內部訊號 {nm}({r.get('comment') or 'HMI / 通訊'})的 TRUE 代表什麼?(例:TRUE=按下)")
            elif "contact" in want and not r.get("contact"):
                ask("io", nm, f"輸入 {nm}({r.get('comment') or ''})的接點型式 NO / NC?TRUE 代表什麼?"
                    "NC 時斷線讀到 TRUE 或 FALSE?安全等級 none / backup / hardwired?")
            else:                    # 需求只寫了一部分(例:只寫 NC)→ 問還缺的欄位(PR #117 審查:原本不出題,refine 沒有題號可以補)
                lack = [t for f, t in (("active", "TRUE 代表什麼?"), ("fail_state", "斷線讀到 TRUE 或 FALSE?")) if f in want and not r.get(f)]
                if is_trip_input(r) and not r.get("safety"):
                    lack.append("安全等級 none / backup / hardwired?")
                ask("io", nm, f"輸入 {nm}({r.get('comment') or ''},{r.get('contact') or '接點型式未定'}):" + "".join(lack))
        for it in u["interlocks"]:
            if it.get("source") == "tbd" and it.get("name"):
                text = (f"互鎖「{it['name']}」:{it.get('expr')} 每週期都必須成立,是否正確?"
                        "(回答「確認」,或寫出正確的條件 expr: …)")
                for q in u["open_questions"]:   # 條件改過(LLM 再整理)→ 題目要顯示目前的條件,對舊條件的回答不算數
                    if q.get("target") and (q["target"]["kind"], q["target"]["name"].lower()) == ("interlock", it["name"].lower()) \
                            and q["question"].startswith("互鎖「") and q["question"] != text:
                        q["question"] = text
                        q.pop("answer", None)
                ask("interlock", it["name"], text)
        for f in u["safety_functions"]:
            if f.get("responsibility") not in RESPONSIBILITIES:
                ask("safety", f["name"], f"安全功能「{f['name']}」由誰實作:認證安全繼電器(safety_relay)、"
                    "安全 PLC(safety_plc),或主控 PLC 只做功能層備援(plc_backup)?")
    return spec


# 來源把關(引文有沒有寫到這一點)。中文與英文相連時 \b 不成立(「為NC接點」)→ 用「前後不是英數字」判斷
_CONTACT = (("NC", r"(?<![A-Za-z0-9])N\.?C\.?(?![A-Za-z0-9])|常[閉闭]|normally[- ]closed|(?<![A-Za-z])b\s*接點"),
            ("NO", r"(?<![A-Za-z0-9])N\.?O\.?(?![A-Za-z0-9])|常[開开]|normally[- ]open|(?<![A-Za-z])a\s*接點"))
_RESP = (("safety_relay", r"safety_relay|安全繼電器|safety relay"), ("safety_plc", r"safety_plc|安全\s*PLC|safety plc"),
         ("plc_backup", r"plc_backup|備援|backup"))
_LEVEL = (("hardwired", r"hardwired|硬線|硬體迴路"), ("backup", r"\bbackup\b|備援"), ("none", r"\bnone\b|非安全|一般"))


def target_row(unit, target):
    """題目的 target → 規格中的那一列;已不存在 → None。"""
    key = {"setpoint": "setpoints", "timeout": "timeouts", "io": "io", "interlock": "interlocks", "safety": "safety_functions"}.get((target or {}).get("kind"))
    nm = str((target or {}).get("name") or "").strip().lower()
    return next((x for x in unit[key] if str(x.get("name") or "").strip().lower() == nm), None) if key and nm else None


def target_done(unit, target, driven=()):
    """題目指到的欄位是否已完整(與 spec_check 的待補判斷一致)。driven = 由其他單元驅動的名稱(driven_elsewhere;單元間訊號不需要極性)。"""
    r = target_row(unit, target)
    if r is None:
        return False
    kind, src = target["kind"], str(r.get("source") or "").strip().lower()
    if kind == "setpoint":
        return _is_num(r.get("value")) and src in ("user", "doc") and ("hysteresis" not in r or _is_num(r.get("hysteresis")))
    if kind == "timeout":
        return _is_num(r.get("seconds")) and src in ("user", "doc")
    if kind == "io":
        want = polarity_needs(r, driven=str(r.get("name") or "").strip().lower() in driven)
        return (("contact" not in want or str(r.get("contact") or "").strip().upper() in CONTACTS)
                and ("active" not in want or bool(str(r.get("active") or "").strip()))
                and ("fail_state" not in want or str(r.get("fail_state") or "").strip().upper() in ("TRUE", "FALSE"))
                and (not want or not is_trip_input(r) or bool(str(r.get("safety") or "").strip())))
    if kind == "interlock":
        ex = str(r.get("expr") or "").strip()
        return bool(ex) and ex.upper() != "TBD" and src in ("user", "doc")
    return str(r.get("responsibility") or "").strip().lower() in RESPONSIBILITIES


def apply_answers(spec, answers, problems=None, old=()):
    """回答寫回 open_questions[].answer;帶 target 的題目以確定性規則(spec_answers:看得懂、只有一種解讀才寫)寫進對應欄位,來源 user。
    回傳 [(題號, 欄位說明)] 已寫入的欄位;沒有採用的內容以 (題號, 原因) 加進 problems(欄位維持 TBD,由人改寫回答或在表格填寫)。
    old:這次不是人剛回答、只是重新套用的題號 —— 「確認」只對當時看到的互鎖條件有效,不會重新套用。"""
    from .spec_answers import parse_interlock, parse_io, parse_responsibility, parse_seconds, parse_setpoint
    done, problems = [], problems if problems is not None else []
    for u in spec["units"]:
        for q in u["open_questions"]:
            a = answers.get(q.get("id"))
            if a is None or not str(a).strip():
                continue
            q["answer"] = a = str(a).strip()
            q.pop("settled", None)                      # 人親自回答 → 不再是「表格填寫」自動結案
            t = q.get("target")
            r = target_row(u, t) if t else None
            if r is None:
                if t:
                    problems.append((q["id"], f"{t.get('name')} 已不在規格中,回答只保存在題目上"))
                continue
            kind, notes, wrote = t["kind"], [], len(done)
            if kind == "setpoint":
                got, notes = parse_setpoint(a, r.get("unit"), "hysteresis" in r and not _is_num(r.get("hysteresis")))
                if "value" in got:
                    r["value"], r["source"] = got["value"], "user"
                    done.append((q["id"], f"{r['name']} = {got['value']}"))
                if "unit" in got:
                    r["unit"] = got["unit"]
                    done.append((q["id"], f"{r['name']} 單位 = {got['unit']}"))
                if "hysteresis" in got:
                    r["hysteresis"] = got["hysteresis"]
                    done.append((q["id"], f"{r['name']} 回差 = {got['hysteresis']}"))
            elif kind == "timeout":
                got, notes = parse_seconds(a)
                if got:
                    r["seconds"], r["source"] = got["seconds"], "user"
                    done.append((q["id"], f"{r['name']} = {got['seconds']} s"))
            elif kind == "io":
                got, notes = parse_io(a)
                for f in _POLARITY:
                    if f in got:
                        r[f] = got[f]
                        done.append((q["id"], f"{r['name']} {f} = {got[f]}"))
                if got:
                    r["source"] = "user"
            elif kind == "interlock":
                known = {str(x.get("name") or "").lower() for x in u["io"] + u["setpoints"] + u["timeouts"]}
                outs = {str(x.get("name") or "").lower() for x in u["io"] if io_role(x) in ("out", "inout")}
                got, notes = parse_interlock(a, known, outs, _expr_names)
                if "expr" in got:
                    r["expr"], r["source"] = got["expr"], "user"
                    done.append((q["id"], f"互鎖 {r['name']} = {got['expr']}"))
                elif got.get("confirm") and q["id"] in old:
                    notes = ["先前的「確認」不是針對目前的條件,請看過目前的條件後重新回答"]
                elif got.get("confirm") and str(r.get("expr") or "TBD").upper() != "TBD":
                    r["source"] = "user"
                    done.append((q["id"], f"互鎖 {r['name']} 已確認"))
                elif got.get("confirm"):
                    notes = ["互鎖條件還是 TBD,沒有內容可以確認;請寫「expr: 條件」"]
            elif kind == "safety":
                got, notes = parse_responsibility(a)
                if got:
                    r["responsibility"] = got["responsibility"]
                    done.append((q["id"], f"{r['name']} responsibility = {got['responsibility']}"))
            if len(done) == wrote and not notes:
                notes = ["回答沒有可寫回的內容"]
            problems += [(q["id"], n) for n in notes]
    return done


# ---------------------------------------------------------------- I/O 估算 → 機架建議
_KINDS = ("DI", "DQ", "AI", "AQ")


def infer_kind(r, driven=False):
    """點位的通道類別:DI / DQ / AI / AQ,不佔實體通道 → ""。表格新增的列、匯入的規格沒有 kind(或改過方向 / 型別後不符)時推定:
    有位址看位址,沒有位址看方向與型別(BOOL → 數位,INT / WORD… → 類比原始值;REAL / TIME 不是模組的通道型別 → 內部)。
    明確標 internal、VAR / CONST / RETAIN、由安全迴路驅動的輸出(hardwired)、別的單元驅動的輸入(driven)都不佔通道。"""
    role, k = io_role(r), str(r.get("kind") or "").strip()
    if k.lower() == "internal" or role not in ("in", "out"):
        return ""
    a = parse_addr(str(r.get("address") or "").strip())
    if (driven and role == "in") or (is_hard_output(r) and not a):
        return ""
    digital = a["bits"] == 1 if a else base_type(r.get("type")) == "BOOL"
    if not a and not digital and base_type(r.get("type")) not in ("INT", "UINT", "WORD"):
        return k.upper() if k.upper() in _KINDS and (k[-1].upper() == "I") == (role == "in") else ""
    return ("DI" if digital else "AI") if role == "in" else ("DQ" if digital else "AQ")


def _outputs(spec):
    """由某個單元驅動的名稱(小寫);別的單元以同名輸入讀取它 = 單元間訊號,不是另一個實體輸入。"""
    return {str(r["name"]).strip().lower() for u in spec["units"] for r in u["io"] if r.get("name") and io_role(r) == "out"}


def _physical(spec):
    """實體點位:不同單元同名的點位視為同一點(共用位址),依第一次出現排序。回傳 {名稱小寫: [(單元, io 列)…]}。
    A 單元的輸出 = B 單元的輸入時只算輸出那一點(原本先出現的是輸入時會算成 DI,還把 %Q 位址複製給輸入列)。"""
    out, driven = {}, _outputs(spec)
    for u in spec["units"]:
        for r in u["io"]:
            nm = str(r.get("name") or "").strip().lower()
            if nm and r.get("kind") in _KINDS and not (nm in driven and io_role(r) == "in"):
                out.setdefault(nm, []).append((u, r))
    return out


def io_estimate(spec):
    cnt = {k: 0 for k in ("DI", "DQ", "AI", "AQ")}
    for rows in _physical(spec).values():
        cnt[rows[0][1]["kind"]] += 1
    return cnt


def _addr_key(a):
    p = parse_addr(str(a or "").strip())
    return (p["area"], p["size"], p["index"], p["bit"]) if p else str(a).upper()


def _kept_slots(spec):
    """重新規劃時要保留的模組:現有機架中,到「最後一個有點位使用的插槽」為止原樣保留(含量程設定),新模組加在後面。
    S7-1200 的預設位址依插槽而定 —— 在前面插入模組會讓後面模組的位址全部改變,已配置的點位就指到不存在的通道(PR #117 審查)。
    沒有任何點位使用擴充模組 → 不保留,依 DI / DQ / AI / AQ 順序重新排。回傳 ({插槽: 設定}, {種類: 保留的通道數})。"""
    from .rack import build
    old = (spec.get("plan") or {}).get("rack")
    if not isinstance(old, dict) or old.get("cpu") != DEFAULT_CPU or not isinstance(old.get("slots"), dict) or not old["slots"]:
        return {}, {}
    bare = dict(copy.deepcopy(old), slots={k: {f: x for f, x in v.items() if f != "analog"} if isinstance(v, dict) else v for k, v in old["slots"].items()})
    try:                              # 只看模組型號與位址:量程設定寫錯不影響保留(由機架檢查指出)
        chans = [c for c in build(bare).channels if str(c["place"]).isdigit()]
    except STError:
        return {}, {}
    used = {_addr_key(r["address"]) for u in spec["units"] for r in u["io"] if r.get("address")}
    last = max((int(c["place"]) for c in chans if _addr_key(c["address"]) in used), default=0)
    kept = {str(k): copy.deepcopy(v) for k, v in old["slots"].items() if str(k).isdigit() and int(k) <= last}
    have = {}
    for c in chans:
        if str(c["place"]) in kept:
            have[c["kind"]] = have.get(c["kind"], 0) + 1
    return kept, have


def plan_rack(spec, spare=DEFAULT_SPARE):
    """I/O 估算 → 建議機架組態(dict,`hw` / 模擬頁可直接使用)、配置點位位址(已有位址保留),寫進 spec["plan"]。
    重新規劃時保留使用中的模組(_kept_slots),新模組加在後面;不在機架上的位址列入 rack_notes。"""
    from .rack import assign, build
    cnt = io_estimate(spec)
    need = {k: math.ceil(v * (100 + spare) / 100) for k, v in cnt.items()}
    notes, (kept, have) = [], _kept_slots(spec)
    slots = []
    for k in ("DI", "DQ", "AI", "AQ"):
        model, per = MODULES[k]
        extra = max(0, need[k] - CPU_IO.get(k, 0) - have.get(k, 0))
        slots += [(k, model)] * math.ceil(extra / per)
    room = 8 - len(kept)
    if len(slots) > room:
        notes.append(f"需要 {len(kept) + len(slots)} 個擴充模組,超過 {DEFAULT_CPU} 的 8 個插槽:請改用分散式 I/O(例 ET 200SP)"
                     "或較大的控制器(型錄未收錄),以下只列前 8 個")
        slots = slots[:room]
    config = {"name": f"{spec.get('project') or '專案'} 控制系統建議機架(E15 規劃,待確認)", "catalog": "s7_1200",
              "cpu": DEFAULT_CPU, "slots": dict(kept)}
    free_no = [n for n in range(2, 10) if str(n) not in kept]
    for i, (k, model) in zip(free_no, slots):
        ent = {"model": model}
        if k in ("AI", "AQ"):
            ent["analog"] = {f"{k}.{c}": {"range": "4-20mA", "note": "量程待確認"} for c in range(MODULES[k][1])}
        config["slots"][str(i)] = ent
    rack = build(config)
    notes += [i["msg"] for i in rack.issues]
    # BOOL 點位:沿用 hw assign(CPU 內建 → 插槽 2、3…);同名點位共用一個位址,名稱以 p<序號> 送進 assign
    phys, driven = _physical(spec), _outputs(spec)
    for u in spec["units"]:     # 單元間訊號的輸入端不佔通道:清掉舊版複製過來的 %Q 位址
        for r in u["io"]:
            if io_role(r) == "in" and str(r.get("name") or "").strip().lower() in driven and str(r.get("address") or "").upper().startswith("%Q"):
                r.pop("address")
    for rows in phys.values():  # 已有位址(refine 保留)的點位,同名的其他單元跟著用
        addr = next((r.get("address") for _, r in rows if r.get("address")), "")
        for _, r in rows:
            r["address"] = addr
    pts = [rows[0] for rows in phys.values()]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["name", "type", "direction", "address", "comment"])
    for k, (u, r) in enumerate(pts):
        if r.get("kind") in ("DI", "DQ"):
            w.writerow([f"p{k}", "BOOL", r["direction"], r.get("address") or "", ""])
    _, done, skipped = assign(rack, buf.getvalue(), "s7")
    for _line, nm, addr, _where in done:
        pts[int(nm[1:])][1]["address"] = addr
    for _line, nm, why in skipped:
        u, r = pts[int(nm[1:])]
        notes.append(f"[{u['name']}] {r['name']}:{why}")
    # 類比點:依序配置到擴充模組的 AI / AQ 通道(CPU 內建 AI 為 0–10 V,保留)
    used = {r.get("address") for _, r in pts if r.get("address")}
    for kind in ("AI", "AQ"):
        free = [c for c in rack.channels if c["kind"] == kind and c["place"] != "cpu" and c["address"] not in used]
        for u, r in pts:
            if r.get("kind") == kind and not r.get("address"):
                if free:
                    r["address"] = free.pop(0)["address"]
                else:
                    notes.append(f"[{u['name']}] {r['name']}:{kind} 通道不足")
    for rows in phys.values():
        for _, r in rows:
            if not r.get("address"):
                r.pop("address", None)
            if rows[0][1].get("address"):
                r["address"] = rows[0][1]["address"]
    chans = {_addr_key(c["address"]) for c in rack.channels}
    for rows in phys.values():       # 人指定 / 匯入的位址不在這個機架上 → 不改位址,但一定要說
        a = rows[0][1].get("address")
        if a and _addr_key(a) not in chans:
            notes.append(f"[{rows[0][0]['name']}] {rows[0][1]['name']}:位址 {a} 不在建議機架的任何通道上,請改位址或調整機架")
    spec.setdefault("plan", {})
    spec["plan"].update({"io_estimate": cnt, "spare_percent": spare, "io_with_spare": need,
                         "rack": config, "rack_totals": rack.totals, "rack_notes": notes})
    return rack


# ---------------------------------------------------------------- 對外流程
def _call(provider, system, user):
    return parse_json_reply(provider.complete(system, user))


def draft(provider, requirement, spare=DEFAULT_SPARE):
    """需求文字 → (規格草稿 dict, reverted 清單)。草稿可直接 `spec check` / `spec scenario` / UI 規格頁使用。"""
    if not str(requirement or "").strip():
        raise STError("spec draft: 需要客戶需求文字")
    data = _call(provider, *draft_prompt(requirement))
    spec, reverted = sanitize(data, requirement)
    auto_questions(spec)
    plan_rack(spec, spare)
    spec["draft"] = {"provider": getattr(provider, "name", ""), "model": getattr(provider, "model", ""), "round": 1,
                     "reverted": reverted}
    load_spec(spec)  # 結構自我檢查
    return spec, reverted


def clean_answers(d):
    """回答的 dict → {題號: 文字}:null / 空白 = 沒有回答;清單、物件、true / false 看不出意思 → STError(原本存成 "None"、"True")。"""
    out = {}
    for k, v in d.items():
        if v is None:
            continue
        if isinstance(v, (bool, list, dict)):
            raise STError(f"spec refine: 題目 {k} 的回答必須是文字或數字(得到 {json.dumps(v, ensure_ascii=False)[:60]})")
        if str(v).strip():
            out[str(k).strip()] = str(v).strip()
    return out


def read_answers(text, ids=()):
    """回答檔 → (回答 dict, 沒有採用的行)。JSON 物件 {"Q1": "…"},或每行「Q1: 回答」:題號不分大小寫,後面可接 : = . 、或空白,
    前面可有項目符號或粗體(Markdown);同一行可寫多題;縮排的行接在上一題後面。# 開頭為註解。ids:規格裡的題號(可用自訂題號,例 A-1)。"""
    t = text.strip()
    if t.startswith(("{", "[")):
        try:
            d = json.loads(t)
        except (ValueError, RecursionError) as e:
            raise STError(f"spec refine: 回答 JSON 格式錯誤:{e}") from None
        if not isinstance(d, dict):
            raise STError('spec refine: 回答 JSON 必須是物件,例:{"Q1": "85 %"}')
        return clean_answers(d), []
    known = {str(i).lower(): str(i) for i in ids}
    word = "|".join([r"Q\d+"] + [re.escape(i) for i in sorted(known, key=len, reverse=True)])
    sep = r"[:\uff1a=\uff1d]"      # 半形 / 全形冒號與等號
    start = re.compile(rf"\s*(?:[-*+\u2022\u30fb]\s+)?(?:\*\*|__)?({word})(?:\*\*|__)?(?:\s*(?:{sep}|[.\u3001\uff0e)\uff09])\s*|\s+|$)(?:\*\*|__)?\s*", re.I)
    out, skipped, last = {}, [], None
    for line in t.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = re.split(rf"(?<=\s)(?=(?:{word})\s*{sep})", line, flags=re.I)
        for k, part in enumerate(parts):
            m = start.match(part)
            if m:
                last = known.get(m[1].lower(), m[1].upper())
                out[last] = part[m.end():].strip()
            elif k == 0 and last and line[0] in " \t\u3000":
                out[last] = (out[last] + "," + part.strip()).strip(",")
            elif not re.fullmatch(r"\s*(?:[-*+\u2022\u30fb]|\d+[.)\u3001])?\s*", part):
                skipped.append(line.strip())
    return {k: v for k, v in out.items() if v}, skipped


def parse_answers(text, ids=()):
    return read_answers(text, ids)[0]


def ensure_ids(spec):
    """題目沒有題號或題號重複(手寫 / 匯入的規格)→ 補上唯一題號;已有的不變。直接修改 spec。"""
    used, blank = set(), []
    for u in spec["units"]:
        for q in u["open_questions"]:
            k = str(q.get("id") or "").strip()
            if not k or k in used:
                blank.append(q)
            else:
                used.add(k)
                q["id"] = k
    n = 0
    for q in blank:
        n += 1
        while f"Q{n}" in used:
            n += 1
        q["id"] = f"Q{n}"
        used.add(q["id"])


def refine(spec, answers, provider=None, spare=None):
    """帶入人的回答再整理:①確定性寫回 —— 只寫「這次新增或文字有改變」的回答,以及先前回答過但欄位仍不完整的;表格 / JSON 之後改過的值不會被舊回答蓋回去
    ②有 provider 時再請 LLM 依回答補充規格(經來源把關;只能補空白 / TBD 與新增,見 _merge_llm)。**先寫回再問 LLM**:人確認的是畫面上那個互鎖條件,
      LLM 同一次改寫的條件不能沾到這個確認(PR #117 審查)
    ③補上新的待確認問題、重新規劃機架(保留位址)。回傳 (新規格, reverted, 確定性寫入清單);簽核一律移除(規格已改變)。
    沒有採用的回答在 draft.not_applied(題號 + 原因),LLM 想改但未採用的在 draft.kept。"""
    spec = load_spec(spec)
    ensure_ids(spec)
    answers = clean_answers(answers)
    stored = {q["id"]: str(q.get("answer") or "").strip() for u in spec["units"] for q in u["open_questions"]}
    unknown = sorted(set(answers) - set(stored))
    if unknown:
        raise STError(f"spec refine: 找不到題號 {', '.join(unknown)}(有:{', '.join(sorted(stored, key=_qkey)) or '沒有待確認問題'})")
    fresh = {k: v for k, v in answers.items() if v != stored[k]}
    typed = set(fresh)
    for u in spec["units"]:
        for q in u["open_questions"]:
            if q["id"] not in fresh and stored[q["id"]] and q.get("target") and not q.get("settled") and not target_done(u, q["target"], driven_elsewhere(spec, u)):
                fresh[q["id"]] = stored[q["id"]]
    reverted, kept, problems = [], [], []
    new = copy.deepcopy(spec)
    done = apply_answers(new, fresh, problems, old=set(fresh) - typed)
    if provider is not None:
        every = dict({k: v for k, v in stored.items() if v}, **answers)
        data = _call(provider, *refine_prompt(new, every))
        llm, reverted = sanitize(dict(data, project=spec.get("project")), spec.get("requirement") or "", list(every.values()), prev=new)
        new, kept = _merge_llm(new, llm)
        have = {q["id"]: (u, q["target"]) for u in new["units"] for q in u["open_questions"] if q.get("id") and q.get("target")}
        problems = [(i, m) for i, m in problems          # 規則看不懂、但 LLM 依同一句回答補好的(有引文)→ 不再列為沒有採用
                    if i not in have or have[i][1]["kind"] == "interlock" or not target_done(*have[i], driven_elsewhere(new, have[i][0]))]
    new.pop("signoff", None)
    auto_questions(new)
    plan_rack(new, spare if spare is not None else (spec.get("plan") or {}).get("spare_percent", DEFAULT_SPARE))
    d = dict(spec.get("draft") or {})
    d.update({"round": int(d.get("round") or 1) + 1, "reverted": reverted, "applied": [f"{i}: {s}" for i, s in done],
              "not_applied": [{"id": i, "msg": m} for i, m in problems], "kept": kept})
    if provider is not None:
        d.update(provider=getattr(provider, "name", ""), model=getattr(provider, "model", ""))
    new["draft"] = d
    load_spec(new)
    return new, reverted, done


def _qkey(qid):
    m = re.match(r"Q(\d+)$", qid)
    return (0, int(m.group(1))) if m else (1, qid)


def _blank(v):
    return v is None or v == "" or v == [] or str(v).strip().upper() == "TBD"


def _merge_llm(old, llm):
    """LLM 重新整理的草稿併回目前規格:**目前規格為準**,LLM 只能補空白 / TBD、改寫尚未確認(來源 tbd)的互鎖,以及新增項目。
    LLM 漏掉的單元 / 點位 / 互鎖一律保留(不需要的由人在規格表格刪除),想改而未採用的列在 kept 告知。回傳 (新規格, kept)。"""
    new, kept = copy.deepcopy(old), []
    llm_units = {u["name"].lower(): u for u in llm["units"]}
    for u in new["units"]:
        nu = llm_units.pop(str(u["name"]).lower(), None)
        if nu is None:
            kept.append(f"[{u['name']}] LLM 的回覆沒有這個單元,已保留原內容")
            continue
        for f in ("description", "functions"):
            if _blank(u.get(f)) and not _blank(nu.get(f)):
                u[f] = nu[f]
        for key in ("io", "setpoints", "timeouts", "interlocks", "safety_functions", "sequences"):
            theirs = {str(x.get("name") or "").strip().lower(): x for x in nu[key]}
            for x in u[key]:
                y = theirs.pop(str(x.get("name") or "").strip().lower(), None)
                label = f"[{u['name']}] {x.get('name') or key}"
                if y is None:
                    if nu[key] or key != "sequences":
                        kept.append(f"{label}:LLM 的回覆沒有這一項,已保留(不需要請在規格表格刪除)")
                    continue
                if key == "interlocks" and str(x.get("source") or "tbd").lower() == "tbd" and not _blank(y.get("expr")):
                    x.update({k: v for k, v in y.items() if k != "name"})      # 尚未確認的條件:LLM 可以改寫,仍待人確認
                    continue
                num = "value" if key == "setpoints" else "seconds" if key == "timeouts" else None
                if num and _blank(x.get(num)) and not _blank(y.get(num)):
                    x[num], x["source"] = y[num], y.get("source", "tbd")
                for f, v in y.items():
                    if f in ("name", "source", "quote", num) or _blank(v):
                        continue
                    if _blank(x.get(f)):
                        x[f] = v
                        if f in _POLARITY and y.get("source"):
                            x.setdefault("source", y["source"])
                    elif str(x[f]).strip().lower() != str(v).strip().lower() and f not in ("comment", "description", "steps", "kind", "io"):
                        kept.append(f"{label}:LLM 想把 {f} 由 {x[f]} 改成 {v},未採用(以目前規格為準)")
                if num and not _blank(x.get(num)) and not _blank(y.get(num)) and x[num] != y[num]:
                    kept.append(f"{label}:LLM 想把數值由 {x[num]} 改成 {y[num]},未採用(以目前規格為準)")
            u[key] += list(theirs.values())
        have = {re.sub(r"\s+", "", str(q.get("question") or "")) for q in u["open_questions"]}
        ids = {q["id"] for q in u["open_questions"]}
        for q in nu["open_questions"]:
            if q.get("id") in ids or re.sub(r"\s+", "", q["question"]) in have:
                continue                               # 舊題目以舊的為準(含 target、回答)
            u["open_questions"].append({"question": q["question"]})
    for u in llm_units.values():                       # LLM 新增的單元
        for q in u["open_questions"]:
            q.pop("id", None)
        new["units"].append(u)
    ext = (llm.get("plan") or {}).get("external_inputs")
    if ext:
        new.setdefault("plan", {})["external_inputs"] = ext
    return new, kept


def format_draft(spec, reverted=None):
    """CLI 摘要:單元與功能、I/O 估算、建議機架、改回 TBD 的項目、待確認問題、完整度。"""
    from .spec import spec_check
    p = spec.get("plan", {})
    lines = [f"專案:{spec.get('project') or '(未命名)'} · 單元 {len(spec['units'])} 個"]
    for u in spec["units"]:
        lines.append(f"- {u['name']}:{u.get('description', '')}")
        for f in u.get("functions") or []:
            lines.append(f"    · {f}")
    est, need = p.get("io_estimate", {}), p.get("io_with_spare", {})
    lines.append("I/O 估算(含預留 {}%):".format(p.get("spare_percent", DEFAULT_SPARE))
                 + "、".join(f"{k} {est.get(k, 0)} → {need.get(k, 0)}" for k in ("DI", "DQ", "AI", "AQ")))
    rk = p.get("rack") or {}
    if rk:
        mods = [rk["cpu"]] + [f"插槽 {s}:{v['model'] if isinstance(v, dict) else v}" for s, v in rk.get("slots", {}).items()]
        lines.append("建議機架:" + " + ".join(mods))
        tot = p.get("rack_totals") or {}
        lines.append("  機架通道:" + "、".join(f"{k} {tot.get(k, 0)}" for k in ("DI", "DQ", "AI", "AQ")))
        lines += [f"  注意:{n}" for n in p.get("rack_notes", [])]
    if p.get("external_inputs"):
        lines.append("需由製程 / 專業工程師提供(不在本工具範圍):")
        lines += [f"  - {x}" for x in p["external_inputs"]]
    rv = reverted if reverted is not None else (spec.get("draft") or {}).get("reverted", [])
    if rv:
        lines.append(f"LLM 填了沒有來源的內容 → 已改回 TBD({len(rv)} 項):")
        lines += [f"  - [{r['unit']}] {r['item']} {r['field']} = {r['llm_value']!r}:{r['reason']}" for r in rv]
    qs = [(u["name"], q) for u in spec["units"] for q in u["open_questions"]]
    pend = [(n, q) for n, q in qs if not str(q.get("answer") or "").strip()]
    lines.append(f"待確認問題 {len(pend)} / {len(qs)} 題:")
    lines += [f"  {q['id']} [{n}] {q['question']}" for n, q in pend]
    res = spec_check(spec)
    lines.append(f"完整度 {res['percent']}%({res['filled']}/{res['total']});"
                 f"錯誤 {sum(i['severity'] == 'error' for i in res['issues'])} 項")
    return "\n".join(lines)


def mock_draft_reply():
    """Mock provider 的示範草稿(離線、不連網):故意填一個沒有來源的設定值與一個沒有引文的安全責任,
    展示「改回 TBD」的把關。"""
    return {"project": "離線示範(mock provider,不是真實 LLM)",
            "external_inputs": ["泵浦與管路選型、揚程計算(製程工程師)"],
            "units": [{"name": "TransferPump", "description": "示範單元:槽液位控制輸送泵浦,含急停與乾轉保護。",
                       "functions": ["液位低於下限啟動、高於上限停止", "乾轉保護", "急停"],
                       "io": [{"name": "start_pb", "type": "BOOL", "direction": "IN", "kind": "DI", "comment": "啟動按鈕"},
                              {"name": "stop_pb", "type": "BOOL", "direction": "IN", "kind": "DI", "comment": "停止按鈕"},
                              {"name": "estop_ok", "type": "BOOL", "direction": "IN", "kind": "DI", "comment": "急停迴路正常",
                               "contact": "NC", "quote": ""},
                              {"name": "level", "type": "INT", "direction": "IN", "kind": "AI", "comment": "液位傳送器"},
                              {"name": "pump_run", "type": "BOOL", "direction": "OUT", "kind": "DQ", "comment": "泵浦接觸器"}],
                       "setpoints": [{"name": "LEVEL_HIGH", "value": 80, "unit": "%", "comment": "停止液位", "quote": ""},
                                     {"name": "LEVEL_LOW", "value": "TBD", "unit": "%", "hysteresis": "TBD", "comment": "啟動液位"}],
                       "timeouts": [{"name": "DRY_RUN_TIMEOUT", "seconds": "TBD", "comment": "啟動後無流量判定乾轉"}],
                       "sequences": [{"name": "啟動", "steps": ["急停正常且液位低於 LEVEL_LOW", "pump_run 啟動"]}],
                       "interlocks": [{"name": "急停時泵浦停止", "expr": "estop_ok OR NOT pump_run"}],
                       "safety_functions": [{"name": "急停", "description": "切斷泵浦接觸器", "responsibility": "safety_relay",
                                             "io": ["estop_ok"]}],
                       "open_questions": [{"question": "泵浦是否需要手動 / 自動模式切換?"}]}]}
