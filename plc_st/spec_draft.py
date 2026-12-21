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
from .spec import RESPONSIBILITIES, SAFETY_LEVELS, _expr_names, is_trip_input, load_spec

DRAFT_MARK = "CONTROL SPEC DRAFT"
REFINE_MARK = "CONTROL SPEC REFINE"
DEFAULT_SPARE = 20
DEFAULT_CPU = "CPU 1214C DC/DC/DC"
MODULES = {"DI": ("SM 1221 DI16", 16), "DQ": ("SM 1222 DQ16", 16), "AI": ("SM 1231 AI4", 4), "AQ": ("SM 1232 AQ4", 4)}
CPU_IO = {"DI": 14, "DQ": 10}  # CPU 1214C 內建 AI 0–10 V 只有 2 點,現場類比多為 4–20 mA → 類比一律放擴充模組
_POLARITY = ("contact", "active", "fail_state", "safety")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_NUM = re.compile(r"(?<![A-Za-z0-9_.%#])\d+(?:\.\d+)?(?![A-Za-z0-9_])")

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


def _numbers(text):
    return {float(x) for x in _NUM.findall(str(text or ""))}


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
        """自由文字中來源找不到的數字 → TBD。"""
        if not isinstance(text, str):
            return text

        def rep(m):
            if float(m.group(0)) in self.nums:
                return m.group(0)
            self.revert(unit, item, field, m.group(0), "文字中的數字在需求原文與回答中都找不到")
            return "TBD"
        return _NUM.sub(rep, text)


def _states(field, value, quote):
    """引文有沒有寫到這一點:接點型式要出現 NO / NC(常開 / 常閉),斷線值要提到斷線,安全等級 / 責任要出現對應關鍵字;
    active(TRUE 代表什麼)只要求引文有來源。"""
    q = str(quote or "")
    if field == "contact":
        return bool(re.search(dict(_CONTACT)[value], q, re.I)) if value in dict(_CONTACT) else False
    if field == "fail_state":
        return bool(re.search(r"斷線|wire|break|open[- ]circuit", q, re.I))
    if field == "safety":
        return bool(re.search(dict(_LEVEL)[value], q, re.I)) if value in dict(_LEVEL) else False
    if field == "responsibility":
        return bool(re.search(dict(_RESP)[value], q, re.I))
    return True


def _value_ok(value, quote, factors=(1,)):
    nums = _numbers(quote)
    return any(abs(value - n * f) < 1e-9 for n in nums for f in factors)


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
    for kind, key, factors in (("setpoints", "value", (1,)), ("timeouts", "seconds", (1, 60, 3600))):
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
                if src and _value_ok(v, s.get("quote"), factors):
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
        for r in u["io"]:
            if r["direction"] == "IN" and r["type"] == "BOOL" and not r.get("contact"):
                ask("io", r["name"], f"輸入 {r['name']}({r.get('comment') or ''})的接點型式 NO / NC?TRUE 代表什麼?"
                    "NC 時斷線讀到 TRUE 或 FALSE?安全等級 none / backup / hardwired?")
        for it in u["interlocks"]:
            if it.get("source") == "tbd" and it.get("name"):
                ask("interlock", it["name"], f"互鎖「{it['name']}」:{it.get('expr')} 每週期都必須成立,是否正確?"
                    "(回答「確認」,或寫出正確的條件 expr: …)")
        for f in u["safety_functions"]:
            if f.get("responsibility") not in RESPONSIBILITIES:
                ask("safety", f["name"], f"安全功能「{f['name']}」由誰實作:認證安全繼電器(safety_relay)、"
                    "安全 PLC(safety_plc),或主控 PLC 只做功能層備援(plc_backup)?")
    return spec


_CONTACT = (("NC", r"\bNC\b|常閉|b\s*接點"), ("NO", r"\bNO\b|常開|a\s*接點"))
_RESP = (("safety_relay", r"safety_relay|安全繼電器|safety relay"), ("safety_plc", r"safety_plc|安全\s*PLC|safety plc"),
         ("plc_backup", r"plc_backup|備援|backup"))
_LEVEL = (("hardwired", r"hardwired|硬線|硬體迴路"), ("backup", r"\bbackup\b|備援"), ("none", r"\bnone\b|非安全|一般"))


def _first_num(text, units=None):
    m = re.search(r"-?\d+(?:\.\d+)?", text)
    if not m:
        return None
    v = float(m.group(0))
    if units:
        rest = text[m.end():m.end() + 6].strip().lower()
        if rest.startswith(("min", "分")):
            v *= 60
        elif rest.startswith(("h", "小時", "hr")):
            v *= 3600
        elif rest.startswith("ms"):
            v /= 1000
    return int(v) if float(v).is_integer() else v


def apply_answers(spec, answers):
    """回答寫回 open_questions[].answer;帶 target 的題目以確定性規則把回答寫進對應欄位(來源 user)。
    回傳 [(題號, 欄位說明)] 已寫入的欄位;回答看不懂的保留 TBD(由 LLM refine 或人手動補)。"""
    done = []
    for u in spec["units"]:
        for q in u["open_questions"]:
            a = answers.get(q.get("id"))
            if a is None or not str(a).strip():
                continue
            a = str(a).strip()
            q["answer"] = a
            t = q.get("target")
            if not t:
                continue
            nm = t["name"].lower()
            if t["kind"] == "setpoint":
                s = next((x for x in u["setpoints"] if x["name"].lower() == nm), None)
                if s:
                    hm = re.search(r"回差\s*[:=:]?\s*(-?\d+(?:\.\d+)?)|hysteresis\s*[:=]?\s*(-?\d+(?:\.\d+)?)", a, re.I)
                    main = a[:hm.start()] if hm else a
                    v = _first_num(main)
                    if v is not None:
                        s["value"], s["source"] = v, "user"
                        done.append((q["id"], f"{s['name']} = {v}"))
                    if hm:
                        h = float(hm.group(1) or hm.group(2))
                        s["hysteresis"] = int(h) if h.is_integer() else h
                        done.append((q["id"], f"{s['name']} 回差 = {s['hysteresis']}"))
                    um = re.search(r"-?\d+(?:\.\d+)?\s*([^\s,,;;。0-9]+)", main)
                    if um and not s.get("unit"):
                        s["unit"] = um.group(1)
            elif t["kind"] == "timeout":
                s = next((x for x in u["timeouts"] if x["name"].lower() == nm), None)
                v = _first_num(a, units=True)
                if s and v is not None:
                    s["seconds"], s["source"] = v, "user"
                    done.append((q["id"], f"{s['name']} = {v} s"))
            elif t["kind"] == "io":
                r = next((x for x in u["io"] if x["name"].lower() == nm), None)
                if not r:
                    continue
                for val, pat in _CONTACT:
                    if re.search(pat, a, re.I):
                        r["contact"] = val
                        done.append((q["id"], f"{r['name']} contact = {val}"))
                        break
                m = re.search(r"TRUE\s*(?:=|代表|表示|:|:)\s*([^,,;;。]+)", a, re.I)
                if m:
                    r["active"] = m.group(1).strip()
                    done.append((q["id"], f"{r['name']} active = {r['active']}"))
                m = re.search(r"斷線[^,,;;。]*?(TRUE|FALSE)|wire[- ]?break[^,;.]*?(TRUE|FALSE)", a, re.I)
                if m:
                    r["fail_state"] = (m.group(1) or m.group(2)).upper()
                    done.append((q["id"], f"{r['name']} fail_state = {r['fail_state']}"))
                for val, pat in _LEVEL:
                    if re.search(pat, a, re.I):
                        r["safety"] = val
                        done.append((q["id"], f"{r['name']} safety = {val}"))
                        break
                r["source"] = "user"
            elif t["kind"] == "interlock":
                it = next((x for x in u["interlocks"] if x["name"].lower() == nm), None)
                if not it:
                    continue
                m = re.search(r"expr\s*[:=:]\s*(.+)$", a, re.I)
                if m:
                    ex = m.group(1).strip()
                    try:
                        bad = sorted(_expr_names(ex) - ({r["name"].lower() for r in u["io"]}
                                                        | {x["name"].lower() for x in u["setpoints"] + u["timeouts"]}))
                    except STError:
                        bad = ["?"]
                    if not bad:
                        it["expr"], it["source"] = ex, "user"
                        done.append((q["id"], f"互鎖 {it['name']} = {ex}"))
                elif re.match(r"\s*(確認|同意|正確|是|對|ok|yes|confirm)", a, re.I) and it["expr"] != "TBD":
                    it["source"] = "user"
                    done.append((q["id"], f"互鎖 {it['name']} 已確認"))
            elif t["kind"] == "safety":
                f = next((x for x in u["safety_functions"] if x["name"].lower() == nm), None)
                for val, pat in _RESP:
                    if f and re.search(pat, a, re.I):
                        f["responsibility"] = val
                        done.append((q["id"], f"{f['name']} responsibility = {val}"))
                        break
    return done


# ---------------------------------------------------------------- I/O 估算 → 機架建議
def _physical(spec):
    """實體點位:不同單元同名的點位視為同一點(共用位址),依第一次出現排序。回傳 {名稱小寫: [(單元, io 列)…]}。"""
    out = {}
    for u in spec["units"]:
        for r in u["io"]:
            if r.get("kind") in ("DI", "DQ", "AI", "AQ"):
                out.setdefault(r["name"].lower(), []).append((u, r))
    return out


def io_estimate(spec):
    cnt = {k: 0 for k in ("DI", "DQ", "AI", "AQ")}
    for rows in _physical(spec).values():
        cnt[rows[0][1]["kind"]] += 1
    return cnt


def plan_rack(spec, spare=DEFAULT_SPARE):
    """I/O 估算 → 建議機架組態(dict,`hw` / 模擬頁可直接使用)、配置點位位址(已有位址保留),寫進 spec["plan"]。"""
    from .rack import assign, build
    cnt = io_estimate(spec)
    need = {k: math.ceil(v * (100 + spare) / 100) for k, v in cnt.items()}
    slots, notes = [], []
    for k in ("DI", "DQ", "AI", "AQ"):
        model, per = MODULES[k]
        extra = max(0, need[k] - CPU_IO.get(k, 0))
        slots += [(k, model)] * math.ceil(extra / per)
    if len(slots) > 8:
        notes.append(f"需要 {len(slots)} 個擴充模組,超過 {DEFAULT_CPU} 的 8 個插槽:請改用分散式 I/O(例 ET 200SP)"
                     "或較大的控制器(型錄未收錄),以下只列前 8 個")
        slots = slots[:8]
    config = {"name": f"{spec.get('project') or '專案'} 控制系統建議機架(E15 規劃,待確認)", "catalog": "s7_1200",
              "cpu": DEFAULT_CPU, "slots": {}}
    for i, (k, model) in enumerate(slots):
        ent = {"model": model}
        if k in ("AI", "AQ"):
            ent["analog"] = {f"{k}.{c}": {"range": "4-20mA", "note": "量程待確認"} for c in range(MODULES[k][1])}
        config["slots"][str(i + 2)] = ent
    rack = build(config)
    notes += [i["msg"] for i in rack.issues]
    # BOOL 點位:沿用 hw assign(CPU 內建 → 插槽 2、3…);同名點位共用一個位址,名稱以 p<序號> 送進 assign
    phys = _physical(spec)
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


def parse_answers(text):
    """回答:JSON 物件 {"Q1": "…"},或每行「Q1: 回答」/「Q1=回答」。"""
    t = text.strip()
    if t.startswith("{"):
        try:
            d = json.loads(t)
        except json.JSONDecodeError as e:
            raise STError(f"spec refine: 回答 JSON 格式錯誤:{e}") from None
        return {str(k).strip(): str(v) for k, v in d.items()}
    out = {}
    for line in t.splitlines():
        m = re.match(r"\s*(Q\d+)\s*[:=:]\s*(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


def refine(spec, answers, provider=None, spare=None):
    """帶入人的回答再整理:①確定性寫回(帶 target 的題目)②有 provider 時請 LLM 依回答更新規格,同樣經來源把關
    ③保留舊規格的位址、題目與回答 ④重新規劃機架。回傳 (新規格, reverted, 確定性寫入清單)。簽核一律移除(規格已改變)。"""
    spec = load_spec(spec)
    ids = {q["id"] for u in spec["units"] for q in u["open_questions"]}
    unknown = sorted(set(answers) - ids)
    if unknown:
        raise STError(f"spec refine: 找不到題號 {', '.join(unknown)}(有:{', '.join(sorted(ids, key=_qkey))})")
    req = spec.get("requirement") or ""
    reverted = []
    all_answers = dict({q["id"]: q["answer"] for u in spec["units"] for q in u["open_questions"] if q.get("answer")}, **answers)
    if provider is not None:
        data = _call(provider, *refine_prompt(spec, all_answers))
        new, reverted = sanitize(dict(data, project=spec.get("project")), req, list(all_answers.values()), prev=spec)
        _carry(spec, new)
    else:
        new = copy.deepcopy(spec)
    new.pop("signoff", None)
    done = apply_answers(new, all_answers)
    auto_questions(new)
    plan_rack(new, spare if spare is not None else spec.get("plan", {}).get("spare_percent", DEFAULT_SPARE))
    d = dict(spec.get("draft") or {})
    d.update({"round": int(d.get("round", 1)) + 1, "reverted": reverted, "applied": [f"{i}: {s}" for i, s in done]})
    if provider is not None:
        d.update(provider=getattr(provider, "name", ""), model=getattr(provider, "model", ""))
    new["draft"] = d
    load_spec(new)
    return new, reverted, done


def _qkey(qid):
    m = re.match(r"Q(\d+)$", qid)
    return (0, int(m.group(1))) if m else (1, qid)


def _carry(old, new):
    """refine:保留舊規格的位址、已有數值(LLM 回答把有來源的值改回 TBD 時以舊值為準)、題目(含 target / 回答)。"""
    for nu in new["units"]:
        ou = next((x for x in old["units"] if x["name"].lower() == nu["name"].lower()), None)
        if not ou:
            continue
        oio = {r["name"].lower(): r for r in ou["io"]}
        for r in nu["io"]:
            o = oio.get(r["name"].lower())
            if o:
                if o.get("address"):
                    r["address"] = o["address"]
                if not r.get("contact") and o.get("contact"):
                    for f in _POLARITY + ("source",):
                        if o.get(f):
                            r[f] = o[f]
        for kind, key in (("setpoints", "value"), ("timeouts", "seconds")):
            omap = {s["name"].lower(): s for s in ou[kind]}
            for s in nu[kind]:
                o = omap.get(s["name"].lower())
                if o and s.get(key) == "TBD" and _is_num(o.get(key)):
                    s[key], s["source"] = o[key], o.get("source", "user")
                if o and s.get("hysteresis") == "TBD" and _is_num(o.get("hysteresis")):
                    s["hysteresis"] = o["hysteresis"]
        ofs = {f["name"].lower(): f for f in ou["safety_functions"]}
        for f in nu["safety_functions"]:
            o = ofs.get(f["name"].lower())
            if o and f["responsibility"] == "tbd" and o.get("responsibility") in RESPONSIBILITIES:
                f["responsibility"] = o["responsibility"]
        oq = {q["id"]: q for q in ou["open_questions"]}
        keep = []
        for q in nu["open_questions"]:
            if q.get("id") in oq:
                continue  # 舊題目以舊的為準(含 target、回答)
            q.pop("id", None)
            keep.append(q)
        nu["open_questions"] = list(oq.values()) + keep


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
