"""控制規格的編輯操作與「依單元建立多 POU 工作區」(E16b;「規格」頁表格編輯、`plc-st spec merge-units / rename-unit / replan / workspace`)。

全部是純函式:輸入規格 dict,回傳新的 dict(不改動傳入物件)與說明清單。

- `settle_questions`:表格把 TBD 補好 → 對應的待確認問題自動結案;又變回不完整 → 重新打開;欄位已刪除 → 移除沒有回答的題目。
- `rename_unit` / `add_unit` / `delete_unit` / `merge_units`:LLM 的單元拆分在不同次執行不穩定(1–5 個),由人改名 / 合併。
- `replan`:點位改變後重新估算 I/O 與建議機架(保留既有位址)。
- `workspace_from_spec`:每個單元一個 FUNCTION_BLOCK(需求文字與單元情境由規格確定性產生,程式由 LLM 或人寫),
  主程式 PROGRAM 是**確定性產生的接線程式**(不經 LLM):宣告實體點位、每個 FB 一個實例、同名接線。
  接線會造成危險或接不起來的規格一律拒絕並說明:同一輸出由兩個單元驅動(雙線圈)、同名點位型別不同、名稱不能當識別字。
"""
import copy
import re

from .lexer import STError
from .parser import parse
from .spec import (_expr_names, address_conflict_text, address_conflicts, base_type, driven_elsewhere, io_role, is_hard_output, is_trip_input,
                   load_spec, name_error, pou_names, unit_tags_csv)
from .spec_assets import inlined_invariants, normal_inputs, pick_unit, scenario_skeleton
from .spec_draft import DEFAULT_SPARE, _is_num, _outputs, infer_kind, plan_rack, target_done, target_row
from .tags import polarity_note, tags_to_var_blocks

SETTLED = "(規格表格填寫)"
LISTS = ("functions", "io", "setpoints", "timeouts", "sequences", "interlocks", "safety_functions", "open_questions")


def _nm(x):
    return str(x.get("name") or "").strip()


# ---------------------------------------------------------------- 待確認問題自動結案
def _summary(kind, r):
    if kind == "setpoint":
        return f"{r['value']} {r.get('unit') or ''}".strip() + (f",回差 {r['hysteresis']}" if _is_num(r.get("hysteresis")) else "")
    if kind == "timeout":
        return f"{r['seconds']} 秒"
    if kind == "io":
        return ",".join(x for x in (str(r.get("contact") or ""), f"TRUE={r['active']}" if r.get("active") else "",
                                    f"斷線 {r['fail_state']}" if r.get("fail_state") else "", str(r.get("safety") or "")) if x)
    return str(r.get("expr") if kind == "interlock" else r.get("responsibility"))


def settle_questions(spec):
    """回傳 (新規格, 說明)。人親自寫的回答(沒有 settled 標記)不會被清除或改寫。"""
    spec, notes = copy.deepcopy(spec), []
    for u in spec["units"]:
        keep = []
        for q in u["open_questions"]:
            t, ans = q.get("target"), str(q.get("answer") or "").strip()
            r = target_row(u, t) if t else None
            if t and r is None:
                if not ans or q.get("settled"):
                    notes.append(f"{q.get('id')}:{t.get('name')} 已從規格移除,題目一併移除")
                    continue
            elif t and target_done(u, t, driven_elsewhere(spec, u)):
                if not ans or q.get("settled"):
                    new = SETTLED + _summary(t["kind"], r)
                    if ans != new:
                        q["answer"], q["settled"] = new, "table"
                        notes.append(f"{q.get('id')}:已依規格表格結案({new[len(SETTLED):]})")
            elif t and q.get("settled"):
                q.pop("settled")
                q.pop("answer", None)
                notes.append(f"{q.get('id')}:{t.get('name')} 又變回待確認,題目重新打開")
            keep.append(q)
        u["open_questions"] = keep
    return spec, notes


# ---------------------------------------------------------------- 單元操作
def _unit(spec, name):
    return pick_unit(spec, name or None)


def _check_name(spec, name, skip=None):
    nm = str(name or "").strip()
    err = name_error(nm)
    if err:
        raise STError(f"spec: 單元{err}")
    if any(u is not skip and u["name"].lower() == nm.lower() for u in spec["units"]):
        raise STError(f"spec: 已有單元 {nm},名稱不可重複")
    return nm


def rename_unit(spec, unit, name):
    spec = load_spec(spec)
    u = _unit(spec, unit)
    old, u["name"] = u["name"], _check_name(spec, name, skip=u)
    return spec, [f"單元 {old} 改名為 {u['name']}" + (f"(POU 名稱維持 {u['pou']})" if u.get("pou") else "")]


def add_unit(spec, name):
    spec = load_spec(spec)
    spec["units"].append({"name": _check_name(spec, name), "description": "", **{k: [] for k in LISTS}})
    return spec, [f"已新增單元 {name}"]


def delete_unit(spec, unit):
    spec = load_spec(spec)
    u = _unit(spec, unit)
    if len(spec["units"]) == 1:
        raise STError("spec: 規格至少要有一個單元,不能刪除最後一個")
    spec["units"].remove(u)
    return spec, [f"已刪除單元 {u['name']}(點位 {len(u['io'])}、設定值 {len(u['setpoints'])}、互鎖 {len(u['interlocks'])}、題目 {len(u['open_questions'])})"]


_SAME = {"io": ("type", "contact", "active", "fail_state", "safety"), "setpoints": ("value", "unit", "hysteresis"), "timeouts": ("seconds",),
         "interlocks": ("expr",), "safety_functions": ("responsibility",), "sequences": ("steps",)}
_ZH = {"type": "型別", "contact": "接點型式", "active": "TRUE 代表", "fail_state": "斷線讀值", "safety": "安全等級", "value": "數值", "unit": "單位",
       "hysteresis": "回差", "seconds": "秒數", "expr": "條件", "responsibility": "責任", "steps": "步驟", "address": "位址"}


def _empty(v):
    return v is None or v == "" or v == [] or str(v).strip().upper() == "TBD"


def merge_units(spec, src, dst):
    """把單元 src 併入 dst 並移除 src。同名項目內容相容(一方空白 / TBD,或相同)→ 併成一筆;不相容 → STError 列出全部衝突。"""
    spec = load_spec(spec)
    a, b = _unit(spec, src), _unit(spec, dst)
    if a is b:
        raise STError("spec: 不能把單元併入自己")
    conflicts, notes, merged = [], [], 0
    for key, fields in _SAME.items():
        have = {_nm(x).lower(): x for x in b[key] if _nm(x)}
        for x in a[key]:
            y = have.get(_nm(x).lower()) if _nm(x) else None
            if y is None:
                b[key].append(x)
                continue
            for f in fields:
                p, q = x.get(f), y.get(f)
                if _empty(p) or str(p).strip().lower() == str(q).strip().lower():
                    continue
                if _empty(q):
                    y[f] = p
                    if f in ("value", "seconds", "expr"):
                        y["source"] = x.get("source", y.get("source"))
                else:
                    conflicts.append(f"{_nm(x)} 的{_ZH[f]}:{a['name']} 為 {p},{b['name']} 為 {q}")
            if key == "io":
                rx, ry = io_role(x), io_role(y)
                if rx != ry and {rx, ry} == {"in", "out"}:       # 一方輸出、另一方讀取 → 合併後就是輸出(單元內部直接讀)
                    if ry == "in":
                        y["direction"] = "OUT"
                        for f in ("address", "kind"):
                            y.pop(f, None)
                            if x.get(f):
                                y[f] = x[f]
                    notes.append(f"{_nm(x)} 原本是單元間訊號,合併後為輸出")
                elif rx != ry:
                    conflicts.append(f"{_nm(x)} 的方向:{a['name']} 為 {x.get('direction')},{b['name']} 為 {y.get('direction')}")
                elif not _empty(x.get("address")):
                    if _empty(y.get("address")):
                        y["address"] = x["address"]
                    elif str(x["address"]).upper() != str(y["address"]).upper():
                        conflicts.append(f"{_nm(x)} 的位址:{a['name']} 為 {x['address']},{b['name']} 為 {y['address']}")
                if _empty(y.get("comment")) and not _empty(x.get("comment")):
                    y["comment"] = x["comment"]
            if key == "safety_functions":
                y["io"] = list(y.get("io") or []) + [n for n in (x.get("io") or []) if n not in (y.get("io") or [])]
            merged += 1
    pts = {_nm(x).lower(): _nm(x) for x in b["io"]}
    conflicts += [f"{_nm(x)} 同時是點位與常數名稱" for x in b["setpoints"] + b["timeouts"] if _nm(x).lower() in pts]
    if conflicts:
        raise STError(f"spec: {a['name']} 與 {b['name']} 有 {len(conflicts)} 處衝突,請先在表格改名或改成一致再合併:\n- " + "\n- ".join(conflicts))
    b["functions"] = list(b.get("functions") or []) + [f for f in (a.get("functions") or []) if f not in (b.get("functions") or [])]
    ids = {q.get("id") for q in b["open_questions"]}
    texts = {(re.sub(r"\s+", "", str(q.get("question") or "")), str((q.get("target") or {}).get("name") or "").lower()) for q in b["open_questions"]}
    for q in a["open_questions"]:
        k = (re.sub(r"\s+", "", str(q.get("question") or "")), str((q.get("target") or {}).get("name") or "").lower())
        if k in texts and not str(q.get("answer") or "").strip():
            continue
        if q.get("id") in ids:
            q.pop("id")
        b["open_questions"].append(q)
    b["description"] = ";".join(x for x in (str(b.get("description") or "").strip(), str(a.get("description") or "").strip()) if x)
    spec["units"].remove(a)
    from .spec_draft import ensure_ids
    ensure_ids(spec)
    return spec, [f"單元 {a['name']} 已併入 {b['name']}" + (f"(同名項目併成一筆 {merged} 項)" if merged else "")] + notes


# ---------------------------------------------------------------- 重新規劃機架
def replan(spec, spare=None):
    spec = load_spec(spec)
    driven = _outputs(spec)
    for u in spec["units"]:
        for r in u["io"]:
            k = infer_kind(r, driven=_nm(r).lower() in driven)
            if k or str(r.get("kind") or "").strip().lower() != "internal":
                r["kind"] = k
    plan = spec.get("plan") if isinstance(spec.get("plan"), dict) else {}
    spec["plan"] = dict(plan)
    n = spare if spare is not None else plan.get("spare_percent", DEFAULT_SPARE)
    if not _is_num(n) or not 0 <= n <= 200:
        raise STError(f"spec: 預留比例應為 0–200 的數字(得到 {n!r})")
    plan_rack(spec, n)
    e = spec["plan"]["io_estimate"]
    return spec, ["已重新規劃:" + "、".join(f"{k} {e[k]}" for k in ("DI", "DQ", "AI", "AQ")) + f"(預留 {n:g}%)"]


def plan_stale(spec):
    """點位與目前的 I/O 估算不一致(表格增刪點位後)→ True;沒有規劃過 → False。"""
    plan = spec.get("plan") or {}
    if not plan.get("io_estimate"):
        return False
    driven, cnt = _outputs(spec), {"DI": 0, "DQ": 0, "AI": 0, "AQ": 0}
    seen = set()
    for u in spec["units"]:
        for r in u["io"]:
            nm = _nm(r).lower()
            k = infer_kind(r, driven=nm in driven)
            if k and nm not in seen:
                seen.add(nm)
                cnt[k] += 1
    return any(cnt[k] != plan["io_estimate"].get(k, 0) for k in cnt)


# ---------------------------------------------------------------- 依單元建立多 POU 工作區
def fb_name(unit):
    return pou_names(unit)[-1]


def requirement_text(unit, fb=False):
    """單元 → 需求文字(繁中,確定性):說明、功能、介面(FB)、啟停順序。數值與極性由 CONTROL SPECIFICATION 區段提供,這裡不重複。"""
    L = [f"{unit['name']}:{unit.get('description') or '(規格沒有說明)'}"]
    if unit.get("functions"):
        L += ["", "控制功能:"] + [f"- {f}" for f in unit["functions"]]
    if fb:
        rows = {"in": [], "out": [], "inout": []}
        for r in unit["io"]:
            role = io_role(r)
            if role in rows and _nm(r) and not is_hard_output(r):
                note = " ".join(x for x in (str(r.get("comment") or "").strip(), polarity_note(r)) if x)
                rows[role].append(f"  {_nm(r)} : {str(r.get('type') or 'BOOL').strip()};" + (f"  // {note}" if note else ""))
        L += ["", "介面(名稱、型別、方向不可改變;主程式依同名參數接線。全部走參數,不要使用 AT 位址):"]
        for role, kw in (("in", "VAR_INPUT"), ("out", "VAR_OUTPUT"), ("inout", "VAR_IN_OUT")):
            if rows[role]:
                L += [kw] + rows[role] + ["END_VAR"]
        if any(is_hard_output(r) for r in unit["io"]):
            L.append("由安全迴路(硬線)驅動、程式不得宣告為輸出或寫入:" + "、".join(_nm(r) for r in unit["io"] if is_hard_output(r)))
        if unit["setpoints"] or unit["timeouts"]:
            L.append("設定值與逾時在 FB 內宣告為 VAR CONSTANT(名稱與數值依 CONTROL SPECIFICATION)。")
    for sq in unit["sequences"]:
        if sq.get("steps"):
            L += ["", f"{sq.get('name') or '順序'}順序:"] + [f"{k}. {x}" for k, x in enumerate(sq["steps"], 1)]
    return "\n".join(L).strip() + "\n"


def _collect(spec):
    """全部單元的點位依名稱彙整;問題(接不起來 / 危險)收進 problems。"""
    pts, problems = {}, []
    for u in spec["units"]:
        for r in u["io"]:
            nm, role = _nm(r), io_role(r)
            if not nm:
                problems.append(f"[{u['name']}] 有點位沒有名稱")
                continue
            if role in (None, "var", "const", "retain"):
                if role is None:
                    problems.append(f"[{u['name']}] {nm}:沒有方向(IN / OUT)")
                continue
            err = name_error(nm)
            if err:
                problems.append(f"[{u['name']}] {err}")
                continue
            p = pts.setdefault(nm.lower(), {"name": nm, "rows": [], "drv": [], "type": base_type(r.get("type")) or "BOOL", "full": str(r.get("type") or "BOOL").strip()})
            t = base_type(r.get("type")) or "BOOL"
            if t != p["type"]:
                problems.append(f"點位 {nm} 的型別不一致:{p['rows'][0][0]['name']} 為 {p['type']},{u['name']} 為 {t}")
            p["rows"].append((u, r, role))
            if role in ("out", "inout") and not is_hard_output(r):
                p["drv"].append(u["name"])
    problems += [address_conflict_text(nm, rows) for nm, rows in address_conflicts(spec)]
    for p in pts.values():
        outs = [u["name"] for u, r, role in p["rows"] if role == "out" and not is_hard_output(r)]
        if len(outs) > 1:
            problems.append(f"輸出 {p['name']} 同時由單元 {'、'.join(outs)} 驅動(雙線圈:後執行的會蓋掉前面的)。"
                            "請把其中一個改名、把其中一個改成輸入(IN),或把這些單元合併")
        hard = [u["name"] for u, r, _ in p["rows"] if is_hard_output(r)]
        if hard and outs:
            problems.append(f"輸出 {p['name']} 在 {'、'.join(hard)} 標為 hardwired(由安全迴路驅動),{'、'.join(outs)} 卻要寫入它")
    return pts, problems


def _order(units, pts):
    """呼叫順序:產生單元間訊號的單元先呼叫;循環時依規格順序。回傳 (單元順序, 晚一個掃描週期的訊號 [(名稱, 來源單元, 接收單元)])。"""
    need = {u["name"]: set() for u in units}
    for p in pts.values():
        src = next((u["name"] for u, r, role in p["rows"] if role == "out" and not is_hard_output(r)), None)
        for u, _, role in p["rows"]:
            if src and role == "in" and u["name"] != src:
                need[u["name"]].add(src)
    left, out = [u["name"] for u in units], []
    while left:
        pick = next((n for n in left if not (need[n] & set(left) - {n})), left[0])
        left.remove(pick)
        out.append(pick)
    pos = {n: i for i, n in enumerate(out)}
    late = []
    for p in pts.values():
        src = next((u["name"] for u, r, role in p["rows"] if role == "out" and not is_hard_output(r)), None)
        for u, _, role in p["rows"]:
            if src and role == "in" and pos[u["name"]] < pos[src]:
                late.append((p["name"], src, u["name"]))
    by = {u["name"]: u for u in units}
    return [by[n] for n in out], late


def _late_text(late):
    return "、".join(f"{n}({a} → {b})" for n, a, b in late)


def _instances(units, pts, program=""):
    """主程式裡每個單元的 FB 實例名稱(與點位、主程式同名時加底線)→ {單元名稱: 實例名稱}。"""
    taken, inst = set(pts) | {program.lower()}, {}
    for u in units:
        nm = "u_" + re.sub(r"^FB_", "", fb_name(u), flags=re.I)
        while nm.lower() in taken:
            nm += "_"
        taken.add(nm.lower())
        inst[u["name"]] = nm
    return inst


def plant_interlocks(spec, inst=None):
    """合併後的整廠程式可以在每個掃描週期檢查的互鎖 → (不變式清單(常數換成數值,name 前面加單元名稱,unit / label 為原本的單元與互鎖名稱), 略過的說明)。
    inst:{單元名稱: FB 實例名稱},引用 FB 內部點位的互鎖寫成「實例.名稱」;預設 = 自動產生的主程式的實例名稱。
    引用「晚一個掃描週期的單元間訊號」的互鎖(例:警報燈 OR NOT 泵警報,而泵在控制盤之後才呼叫)在掃描結束時
    本來就會差一拍,整廠層級逐週期檢查會誤報 → 只在該單元的情境檢查(E17 範例發現)。"""
    pts, _ = _collect(spec)
    order, late = _order(spec["units"], pts)
    inst = _instances(order, pts) if inst is None else inst
    inv, skipped = [], []
    for u in spec["units"]:
        x, s = inlined_invariants(u, inst=inst.get(u["name"], "u_" + u["name"]))
        skipped += [f"[{u['name']}] {t}" for t in s]
        mine = {n.lower(): n for n, _, b in late if b == u["name"]}
        for i in x:
            hit = sorted(mine[n] for n in _expr_names(i["expr"]) & set(mine))
            if hit:
                skipped.append(f"[{u['name']}] 互鎖「{i['name']}」引用晚一個掃描週期的單元間訊號"
                               f"({'、'.join(hit)}),整合情境不逐週期檢查(單元情境仍會檢查)")
            else:
                inv.append({"name": f"{u['name']}:{i['name']}", "expr": i["expr"], "unit": u["name"], "label": i["name"]})
    return inv, skipped


def merge_plant_invariants(scenario, spec, src):
    """合併檔(主程式 + 各單元 FB)的情境加上「程式裡有的單元」的互鎖(E17:`plc-st test --spec` 沒有指定 --unit 時)→ (情境 dict, 略過的說明)。
    主程式沒有同名變數的互鎖無法在整廠層級檢查,列入略過。"""
    from .spec_assets import add_invariants, find_unit
    prog = parse(src)
    have = {m.lower() for m in re.findall(r"\bFUNCTION_BLOCK\s+(\w+)", src, re.I)} | {str(prog.get("name") or "").lower()}
    units = [u["name"] for u in spec["units"] if any((find_unit(spec, n) or {}).get("name") == u["name"] for n in have)]
    names = {str(d["name"]).lower() for d in prog["decls"]}
    inst = {}                                              # 單元 → 這支程式裡的 FB 實例名稱(不一定是自動產生的名稱)
    for u in spec["units"]:
        fbs = {n.lower() for n in pou_names(u)}
        d = next((d["name"] for d in prog["decls"] if str(d.get("type") or "").lower() in fbs), None)
        if d or str(prog.get("name") or "").lower() in fbs:     # 單元就是主程式本身 → 內部點位直接寫名稱
            inst[u["name"]] = d or ""
    inv, skipped = plant_interlocks(spec, inst)
    keep = []
    for x in inv:
        unit, nm = x["unit"], x["label"]
        miss = sorted(_expr_names(x["expr"]) - names)
        if unit not in units:
            continue
        if miss:
            skipped.append(f"[{unit}] 互鎖「{nm}」用到的 {'、'.join(miss)} 不是主程式的變數,整合情境不檢查")
        else:
            keep.append({"name": "規格:" + x["name"], "expr": x["expr"]})
    return add_invariants(scenario, keep), [t for t in skipped if any(t.startswith(f"[{n}]") for n in units)]


def _comment(t):
    return str(t or "").replace("(*", "( *").replace("*)", "* )").replace("\n", " ").strip()


def main_program(spec, pts, program):
    """主程式接線(確定性產生)→ (原始碼, 點位表 CSV)。"""
    order, late = _order(spec["units"], pts)
    rows, internal = [], []
    for p in pts.values():
        live = [(u, r, role) for u, r, role in p["rows"] if not is_hard_output(r)]
        if not live:
            continue
        src = next(((u, r, role) for u, r, role in live if role == "out"), live[0])
        r = dict(src[1])
        addr = str(r.get("address") or "").strip()
        roles = {role for _, _, role in live}
        if not addr and roles == {"in"}:
            addr = next((str(x.get("address") or "").strip() for _, x, _ in live if str(x.get("address") or "").strip()), "")
        r.update(name=p["name"], type=p["full"], address=addr, direction="OUT" if "out" in roles else "INOUT" if "inout" in roles else "IN")
        if not addr and "in" in roles and ("out" in roles or "inout" in roles):
            internal.append((p, r))
        elif "inout" in roles and not addr:
            internal.append((p, r))
        else:
            for f in ("contact", "active", "fail_state", "safety", "comment"):       # 同名點位只有一方寫了極性 → 採用有寫的
                if _empty(r.get(f)):
                    r[f] = next((x.get(f) for _, x, _ in live if not _empty(x.get(f))), "")
            rows.append(r)
    csv_text = unit_tags_csv({"io": rows}) if rows else ""
    inst = _instances(order, pts, program)
    L = [f"(* {program}:由控制規格「{_comment(spec.get('project')) or '未命名'}」自動產生的接線程式(不經 LLM)。",
         "   每個單元一個 FUNCTION_BLOCK,以同名參數接線;實體位址只在這裡宣告。控制邏輯請寫在各 FB,不要寫在主程式。"]
    if late:
        L.append(f"   以下單元間訊號互相依賴,接收端會晚一個掃描週期:{_late_text(late)}")
    hard = sorted({p["name"] for p in pts.values() if any(is_hard_output(r) for _, r, _ in p["rows"])})
    if hard:
        L.append(f"   由安全迴路(硬線)驅動,程式不寫入:{'、'.join(hard)}")
    L += ["*)", f"PROGRAM {program}"]
    if csv_text:
        L.append(tags_to_var_blocks(csv_text).rstrip("\n"))
    L.append("VAR")
    for p, r in internal:
        who = next((u["name"] for u, _, role in p["rows"] if role == "out"), "")
        note = f"單元間訊號:{who} → " + "、".join(u["name"] for u, _, role in p["rows"] if role == "in") if who else "單元共用"
        c = _comment(r.get("comment"))
        L.append(f"  {p['name']} : {p['full']}; (* {note}{';' + c if c else ''} *)")
    L += [f"  {inst[u['name']]} : {fb_name(u)};" for u in order] + ["END_VAR"]
    for u in order:
        args = []
        for r in u["io"]:
            role = io_role(r)
            if _nm(r) and role in ("in", "inout"):
                args.append(f"{_nm(r)} := {pts[_nm(r).lower()]['name']}")
            elif _nm(r) and role == "out" and not is_hard_output(r):
                args.append(f"{_nm(r)} => {pts[_nm(r).lower()]['name']}")
        L += ["", f"(* {u['name']}:{_comment(u.get('description')) or '(沒有說明)'} *)"]
        if len(args) <= 3:
            L.append(f"{inst[u['name']]}({', '.join(args)});")
        else:
            L += [f"{inst[u['name']]}("] + [f"  {a}{',' if k < len(args) - 1 else ');'}" for k, a in enumerate(args)]
    return "\n".join(L + ["END_PROGRAM", ""]), csv_text


def main_scenario(spec, pts, scan_ms=100, program=""):
    """主程式整合情境骨架:全部單元的正常輸入 + 每個停止 / 跳脫輸入觸發與復歸;不變式 = 全部單元的互鎖(名稱加單元、常數換成數值)。"""
    base, steps, seen = {}, [], set()
    inv, skipped = plant_interlocks(spec, _instances(_order(spec["units"], pts)[0], pts, program))
    inv = [{"name": x["name"], "expr": x["expr"]} for x in inv]
    inputs = {k for k, p in pts.items() if {role for _, r, role in p["rows"] if not is_hard_output(r)} == {"in"}}
    for u in spec["units"]:
        nm = normal_inputs(u)
        base.update({pts[k.lower()]["name"]: v for k, v in nm.items() if k.lower() in inputs and pts[k.lower()]["name"] not in base})
        for r in u["io"]:
            k = _nm(r).lower()
            c = str(r.get("contact") or "").upper()
            if k in inputs and k not in seen and base_type(r.get("type")) == "BOOL" and is_trip_input(r) and c in ("NC", "NO"):
                seen.add(k)
                tv = c == "NO"
                n = pts[k]["name"]
                steps += [{"name": f"觸發 {n}({c},{'TRUE' if tv else 'FALSE'} = 按下 / 跳脫)", "set": {n: tv}, "ms": 3 * scan_ms,
                           "todo": "先在前面的步驟讓設備運轉,再觸發;expect 被停止的輸出 = FALSE(互鎖不變式逐週期檢查)"},
                          {"name": f"復歸 {n}", "set": {n: not tv}, "ms": 3 * scan_ms, "todo": "expect:復歸後不得自行再啟動的輸出 = FALSE"}]
    first = {"name": "初始:全部輸入在正常狀態", "set": base, "ms": 2 * scan_ms, "todo": "補 expect:上電後各輸出的初始值(通常全部 FALSE)"}
    return {"description": "由控制規格產生的整合情境骨架:依每步的 todo 補 set / expect;不變式來自各單元的互鎖條件(每個掃描週期檢查)。",
            "scan_ms": scan_ms, "invariants": inv, "steps": [first] + steps}, skipped


def workspace_from_spec(spec, program="Main"):
    """回傳 {"program", "pous": [{kind, name, unit?, requirement | code, scenario}], "tags_csv", "rack", "warnings"}。"""
    spec = load_spec(spec)
    pts, problems = _collect(spec)
    warnings, names = [], {program.lower(): "主程式"}
    for u in spec["units"]:
        nm = fb_name(u)
        if name_error(nm):
            problems.append(f"單元 {u['name']} 的 POU {name_error(nm)};請改單元名稱或指定 pou")
        elif nm.lower() in names:
            problems.append(f"POU 名稱 {nm} 重複({names[nm.lower()]} 與單元 {u['name']});請改單元名稱或指定 pou")
        elif nm.lower() in pts:
            problems.append(f"POU 名稱 {nm} 與點位同名;請在單元 {u['name']} 指定其他 pou 名稱")
        names[nm.lower()] = f"單元 {u['name']}"
        consts = {_nm(x).lower() for x in u["setpoints"] + u["timeouts"]}
        dup = [_nm(r) for r in u["io"] if _nm(r).lower() in consts]
        if dup:
            problems.append(f"[{u['name']}] {'、'.join(dup)} 同時是點位與常數名稱")
        if not any(io_role(r) == "out" and not is_hard_output(r) for r in u["io"]):
            warnings.append(f"單元 {u['name']} 沒有任何可寫入的輸出,請確認點位方向")
        for it in u["interlocks"]:
            try:
                bad = _expr_names(str(it.get("expr") or "FALSE")) if not _empty(it.get("expr")) else set()
            except STError:
                continue
            miss = sorted(bad - {_nm(r).lower() for r in u["io"]} - consts)
            if miss:
                warnings.append(f"[{u['name']}] 互鎖「{it.get('name') or '?'}」引用的 {'、'.join(miss)} 不在這個單元的點位中")
    if program.lower() in pts:
        problems.append(f"點位 {pts[program.lower()]['name']} 與主程式同名")
    if problems:
        raise STError(f"spec: 無法依單元建立工作區,請先處理 {len(problems)} 個問題:\n- " + "\n- ".join(problems))
    code, csv_text = main_program(spec, pts, program)
    pous = []
    for u in _order(spec["units"], pts)[0]:
        sc = scenario_skeleton(spec, u, inline=True)
        hard = {_nm(r) for r in u["io"] if is_hard_output(r)}
        for s in sc["steps"]:
            s["set"] = {k: v for k, v in s["set"].items() if k not in hard}
        warnings += [f"[{u['name']}] {t}" for t in inlined_invariants(u)[1]]
        pous.append({"kind": "fb", "name": fb_name(u), "unit": u["name"], "requirement": requirement_text(u, fb=True), "scenario": sc})
    scen, skipped = main_scenario(spec, pts, program=program)
    warnings += [t for t in skipped if t not in warnings]
    pous.append({"kind": "program", "name": program, "code": code, "scenario": scen})
    return {"program": program, "pous": pous, "tags_csv": csv_text, "rack": (spec.get("plan") or {}).get("rack"), "warnings": warnings}
