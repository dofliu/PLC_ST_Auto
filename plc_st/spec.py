"""控制規格(E13 / 使用者決定 U21):產生 ST **之前**由人提供並簽核的結構化規格,以及兩種確定性檢查。

規格 JSON(`spec_version` 1):

    {"spec_version": 1, "project": "…",
     "units": [{"name": "WaterTank",            # 對應 PROGRAM / FUNCTION_BLOCK 名稱(或用 "pou" 指定)
                "description": "…",
                "io": [{"name", "type", "direction", "address", "comment",          # 與點位表 CSV 相同欄位
                        "contact": "NO|NC", "active": "TRUE 代表什麼", "fail_state": "TRUE|FALSE",
                        "safety": "none|backup|hardwired", "role": "stop"}],     # 或 "tags": "points.csv"
                "setpoints": [{"name", "value", "unit", "hysteresis", "source", "comment"}],
                "timeouts": [{"name", "seconds", "source", "comment"}],
                "sequences": [{"name", "steps": ["…", "…"]}],                    # 啟停順序(文字,E14 → 情境骨架)
                "interlocks": [{"name", "expr": "NOT (pump AND alarm_high)", "source"}],  # ST 布林運算式,每週期成立
                "safety_functions": [{"name", "description", "responsibility": "safety_relay|safety_plc|plc_backup",
                                      "io": ["estop_ok"]}],
                "open_questions": [{"id", "question", "answer"}]}],
     "signoff": {"by": "…", "date": "YYYY-MM-DD", "hash": "<spec_hash>"}}

每個數值都要記錄來源 `source`:`user`(使用者 / 業主提供)、`doc`(文件)、`tbd`(待確認)。**沒有來源的數值視為待補**
(E15 起 LLM 草稿只能找缺口與提問,不替人填數值;它填了沒有來源的數值會在這裡被標出)。

- `spec_check(spec)`:完整度(TBD 欄位、沒有數值的設定、互鎖引用不存在的點位、安全功能沒有責任歸屬、NC 輸入沒寫斷線狀態…)
  → 完整度百分比與待補清單。
- `check_program(spec, src)`:程式與規格一致(規格的 I/O 都有宣告、型別 / 位址、設定值與逾時常數一致、
  停止 / 跳脫類輸入的極性(NC 停止鈕寫成 `NOT stop` 才停機 → 馬達永遠無法啟動)、標成 hardwired 的輸出不得由程式寫入、
  責任為 plc_backup 的安全功能其輸入必須在程式中讀取)。訊息以 `spec:` 開頭,與 `check()` 的 Issue 相同格式。

E16b(表格可自由輸入 + 依單元建立多 POU 工作區):
- `spec_check` 另外攔下「產生時一定會失敗」的內容(error):名稱不是 ST 識別字 / 保留字、常數與點位同名、位址格式錯誤、
  方向與位址不一致、型別放不進位址(例 REAL 放在 %IW96)、兩個輸出用同一個 %Q 位址;同一輸出由兩個單元驅動 → warning
  (單元各自產生單一程式時仍可用,依單元建立工作區時會拒絕)。
- `check_program` 認得單元對應的 FUNCTION_BLOCK(`pou` 欄位、與單元同名或 `FB_<單元>`):FB 的 I/O 走參數,**不要求 AT 位址**,
  但點位必須是 VAR_INPUT / VAR_OUTPUT;hardwired 輸出不必宣告、不得出現在 FB 的輸出參數;規格仍是 TBD 的常數不得填數值;
  合併後的 PROGRAM 只負責接線時另做接線檢查(hardwired 輸出被寫入、同一輸出由兩個 FB 驅動)。

極性分析刻意保守(寧可漏報不誤報),只看兩種結構:
① 自保持指派 `out := (start OR out) AND <x>`:x 是頂層 AND 條件 → 運轉需要 x 為「正常值」;
② 同一個 IF 內對同一輸出有 `:= FALSE` 與 `:= TRUE` 的閂鎖(或把狀態機設回初始狀態):`:= FALSE` 分支條件的頂層 OR 項 `<x>`
   → x 為「跳脫值」時停止。
`NOT (a OR b)` 先展開成 `NOT a AND NOT b`,狀態值可以是具名常數。
跳脫值:NC 接點 = FALSE(按下 / 斷線),NO 接點 = TRUE。
不報的正確寫法(F2 修正;原本會誤報,產生時 LLM 會被要求把對的程式改成錯的):
- 跳脫時點亮、正常時熄滅的輸出(警示燈、蜂鳴器、失電煞車):只靠跳脫就會變 TRUE、全部正常時為 FALSE;
- 狀態機在「因跳脫而進入」的狀態(故障、等待停止鈕放開)裡,等輸入恢復正常才回到初始狀態。
"""
import copy
import csv
import hashlib
import io
import json
import math
import os
import re

from .checker import _BITS, Issue, check
from .interpreter import INT_RANGES, SCALAR_TYPES, _idiv
from .textio import read_text
from .lexer import KEYWORDS, STError
from .parser import Parser, parse, parse_addr
from .safety_lint import _words
from .tags import tag_reader

SPEC_VERSION = 1
SOURCES = ("user", "doc", "tbd")
RESPONSIBILITIES = ("safety_relay", "safety_plc", "plc_backup")
SAFETY_LEVELS = ("none", "backup", "hardwired")
CONTACTS = ("NO", "NC")
_STOP_WORDS = {"stop", "estop", "emg", "emergency", "trip", "kill"}
_DRIVE_WORDS = {"motor", "pump", "run", "running", "fan", "blower", "conveyor", "conv", "belt", "heater", "compressor", "drive", "contactor", "mixer", "agitator", "fwd", "rev",
                "forward", "reverse", "spindle", "hoist", "winch", "crusher", "screw", "km"}  # 運轉輸出:按下停止時反而動作一定是寫反(不當成警示燈)
_LAMP_WORDS = {"lamp", "light", "led", "alarm", "alm", "warn", "warning", "horn", "buzzer", "siren", "beacon", "fault", "err", "error", "brake", "ind", "indicator", "stopped", "not", "no"}
_SHARED_STOP = _STOP_WORDS - {"stop", "trip"}
_PLAIN_WORDS = {"i", "q", "di", "do", "x", "b", "in", "out", "input", "output", "ok", "ready", "rdy", "healthy", "normal", "avail", "available", "fb", "cmd", "on", "run", "running",
                "start", "enable"}  # 不分設備的字:兩個名稱只有這些字相同,不代表是同一種設備
_KIND_WORDS = _DRIVE_WORDS - {"run", "running", "drive", "contactor", "km", "fwd", "rev", "forward", "reverse"}
IO_FIELDS = ("name", "type", "direction", "init", "comment", "address", "contact", "active", "fail_state", "safety")


# ---------------------------------------------------------------- 載入 / 雜湊 / 簽核
def _no_constant(name):
    raise ValueError(f"{name} 不是有效的 JSON 數值")


def _check_shape(spec):
    """規格的結構與型別(人手改 JSON、LLM 輸出、匯入舊檔都可能不對):指出是哪個單元、哪一項、哪個欄位。
    只管型別;內容是否齊全、合理由 spec_check 列出。"""
    for k in ("plan", "draft", "signoff"):
        if spec.get(k) is None:
            spec.pop(k, None)
        elif not isinstance(spec[k], dict):
            raise STError(f"spec: {k} 必須是物件(得到 {spec[k]!r})")
    if not isinstance((spec.get("plan") or {}).get("rack") or {}, dict):
        raise STError("spec: plan.rack 必須是物件(機架組態)")
    for u in spec["units"]:
        for k in ("pou", "description"):
            if u.get(k) is not None and not isinstance(u[k], str):
                raise STError(f"spec: 單元 {u['name']} 的 {k} 必須是文字(得到 {u[k]!r})")
        fn = u.get("functions")
        if fn is not None and not (isinstance(fn, list) and all(isinstance(x, str) for x in fn)):
            raise STError(f"spec: 單元 {u['name']} 的 functions 必須是文字清單")
        for key in _ITEM_KEYS:
            for j, it in enumerate(u[key]):
                where = f"spec: 單元 {u['name']} 的 {key}[{j}]"
                if key != "open_questions":
                    it.setdefault("name", "")
                for k, v in it.items():
                    if (key, k) in (("sequences", "steps"), ("safety_functions", "io")):
                        if v is not None and not (isinstance(v, list) and all(isinstance(x, (str, dict) if k == "steps" else str) for x in v)):
                            raise STError(f"{where} 的 {k} 必須是清單(得到 {v!r})")
                    elif (key, k) == ("open_questions", "target"):
                        if v is not None and not isinstance(v, dict):
                            raise STError(f"{where} 的 target 必須是物件(得到 {v!r})")
                    elif isinstance(v, (list, dict)) or k in ("name", "id", "question") and v is not None and not isinstance(v, str):
                        raise STError(f"{where} 的 {k} 必須是{'文字' if k in ('name', 'id', 'question') else '單一值'}(得到 {v!r})")
                    elif isinstance(v, float) and not math.isfinite(v):
                        raise STError(f"{where} 的 {k} 不是有限的數值(得到 {v})")


_ITEM_KEYS = ("io", "setpoints", "timeouts", "sequences", "interlocks", "safety_functions", "open_questions")


def load_spec(path_or_text, base_dir=None):
    """讀規格(檔案路徑、JSON 文字或 dict)→ 正規化後的 dict;`tags` 指向 CSV 時讀入成 io 列。結構錯誤丟 STError。"""
    if isinstance(path_or_text, dict):
        spec = copy.deepcopy(path_or_text)
    else:
        text = path_or_text
        if not text.lstrip().startswith(("{", "[")):
            base_dir = base_dir or os.path.dirname(os.path.abspath(text))
            text = read_text(text)
        try:
            spec = json.loads(text, parse_constant=_no_constant)
        except (ValueError, RecursionError) as e:
            raise STError(f"spec: JSON 格式錯誤:{e}") from None
    if not isinstance(spec, dict):
        raise STError("spec: 最上層必須是 JSON 物件")
    if spec.get("spec_version", SPEC_VERSION) != SPEC_VERSION:
        raise STError(f"spec: 不支援的 spec_version {spec.get('spec_version')!r}(目前 {SPEC_VERSION})")
    units = spec.get("units")
    if not isinstance(units, list) or not units:
        raise STError("spec: 需要 units 清單(至少一個單元)")
    for k, u in enumerate(units):
        if not isinstance(u, dict) or not u.get("name"):
            raise STError(f"spec: units[{k}] 需要 name")
        if not isinstance(u["name"], str):
            raise STError(f"spec: units[{k}] 的 name 必須是文字(得到 {u['name']!r})")
        for key in _ITEM_KEYS:
            if u.get(key) is None:
                u[key] = []
            v = u[key]
            if not isinstance(v, list):
                raise STError(f"spec: 單元 {u['name']} 的 {key} 必須是清單")
            for j, it in enumerate(v):
                if not isinstance(it, dict):
                    raise STError(f"spec: 單元 {u['name']} 的 {key}[{j}] 必須是物件")
        if u.get("tags") and not u["io"]:
            p = u["tags"]
            if not isinstance(p, str):
                raise STError(f"spec: 單元 {u['name']} 的 tags 必須是點位表 CSV 的檔名(得到 {p!r})")
            if base_dir and not os.path.isabs(p):
                p = os.path.join(base_dir, p)
            u["io"] = [{k2.strip().lower(): v2 for k2, v2 in r.items() if k2} for r in tag_reader(read_text(p))]
    _check_shape(spec)
    return spec


def _canon(v):
    """雜湊用正規化:整數值的浮點數(32.0)與整數(32)視為相同 —— Web UI 的 JSON 來回(JavaScript 沒有 32.0)不改變雜湊。"""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: _canon(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_canon(x) for x in v]
    return v


def spec_hash(spec):
    """規格內容雜湊(不含 signoff);鍵排序後的 JSON → sha256 前 16 碼。規格任何內容改變,雜湊就改變、簽核失效。
    E16:整數值的浮點數先轉整數(見 _canon),同一份規格經過 Web UI 來回雜湊不變。"""
    body = _canon({k: v for k, v in spec.items() if k != "signoff"})
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def sign(spec, by, date):
    """回傳加上簽核的新規格 dict(signoff.hash = 目前內容雜湊)。"""
    if not by or not str(by).strip():
        raise STError("spec sign: 需要簽核人姓名(--by)")
    out = copy.deepcopy(spec)
    out["signoff"] = {"by": str(by).strip(), "date": date, "hash": spec_hash(spec)}
    return out


def signoff_state(spec):
    """("unsigned" | "valid" | "stale", 說明)。"""
    so = spec.get("signoff")
    if not so or not isinstance(so, dict) or not so.get("hash"):
        return "unsigned", "規格尚未簽核"
    if so["hash"] != spec_hash(spec):
        return "stale", f"簽核失效:規格在 {so.get('by', '?')} {so.get('date', '')} 簽核後已改變(雜湊 {so['hash']} → {spec_hash(spec)})"
    return "valid", f"{so.get('by', '?')} 於 {so.get('date', '')} 簽核(雜湊 {so['hash']})"


# ---------------------------------------------------------------- 點位表
def unit_tags_csv(unit):
    """單元的 io → 點位表 CSV 文字(含選用的極性欄位),可直接給 `tags` / 產生流程使用。
    E16b:方向 IN 卻帶 %Q 位址 = 讀取其他單元輸出的單元間訊號(舊版機架規劃會把位址複製過來)→ 位址留空,
    在這個單元裡它只是一個輸入變數;保留 %Q 會讓整張點位表被判定錯誤而無法產生。"""
    cols = [c for c in IO_FIELDS if c in ("name", "type", "direction", "init", "comment", "address")
            or any(str(r.get(c) or "").strip() for r in unit["io"])]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in unit["io"]:
        if str(r.get("direction") or "").strip().upper() == "IN" and str(r.get("address") or "").strip().upper().startswith("%Q"):
            r = dict(r, address="")
        w.writerow([str(r.get(c) if r.get(c) is not None else "") for c in cols])
    return buf.getvalue()


def is_trip_input(r):
    """停止 / 跳脫類輸入:role=stop、safety 為 backup/hardwired,或名稱含 stop / estop / emg…(需知道接點型式才判斷極性)。"""
    if str(r.get("role") or "").lower() == "stop":
        return True
    if str(r.get("safety") or "none").lower() in ("backup", "hardwired"):
        return True
    ws = _words(r.get("name") or "")
    return bool(set(ws) & _STOP_WORDS or {a + b for a, b in zip(ws, ws[1:])} & _STOP_WORDS)


def trip_value(r):
    """跳脫值(按下 / 觸發 / 斷線時讀到的值):NC → False、NO → True;沒有接點型式 → None。"""
    c = str(r.get("contact") or "").upper()
    return {"NC": False, "NO": True}.get(c)


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def name_error(name):
    """名稱不能當 ST 識別字 → 說明文字;可以 → None(E16b:表格可自由輸入名稱)。"""
    nm = str(name or "").strip()
    if not nm:
        return "名稱不可空白"
    if not _IDENT.match(nm):
        return f"名稱 {nm!r} 不是合法的 ST 識別字(英文字母或底線開頭,只含英數字與底線)"
    if nm.upper() in KEYWORDS:
        return f"名稱 {nm} 是 ST 保留字"
    return None


def io_role(r):
    """點位在程式中的角色:in / out / inout / var / const / retain;判斷不出來 → None。
    direction 為 IN / OUT / INOUT 時以它為準,否則看直接位址(%I → in、%Q → out),再看 VAR / CONST / RETAIN。"""
    d = str(r.get("direction") or "").strip().upper()
    if d in ("IN", "OUT", "INOUT"):
        return d.lower()
    a = str(r.get("address") or "").strip().upper()
    if a[:2] in ("%I", "%Q"):
        return "in" if a[1] == "I" else "out"
    return {"VAR": "var", "CONST": "const", "CONSTANT": "const", "RETAIN": "retain"}.get(d)


def is_hard_output(r):
    """由安全繼電器 / 安全 PLC 驅動的輸出(safety = hardwired):主控 PLC 程式不得寫入。"""
    return io_role(r) == "out" and str(r.get("safety") or "").strip().lower() == "hardwired"


def driven_elsewhere(spec, unit):
    """由「其他單元」的輸出驅動的名稱(小寫)= 單元間訊號:在這個單元是輸入,但沒有現場接線。"""
    return {str(r.get("name") or "").strip().lower() for u in spec["units"] if u is not unit
            for r in u["io"] if io_role(r) == "out" and not is_hard_output(r) and str(r.get("name") or "").strip()}


def polarity_needs(r, driven=False):
    """BOOL 輸入需要寫清楚的極性欄位(E16b)。現場接線 → contact / active(NC 時加 fail_state);
    標為 internal 且沒有位址(HMI / 通訊,沒有接線)→ 只需要 active(TRUE 代表什麼);單元間訊號、非 BOOL、非輸入 → 不需要。"""
    is_in = str(r.get("direction") or "").upper() == "IN" or str(r.get("address") or "").upper().startswith("%I")
    if not is_in or str(r.get("type") or "").strip().upper() != "BOOL":
        return ()
    if not str(r.get("address") or "").strip().upper().startswith("%I"):
        if driven:
            return ()
        if str(r.get("kind") or "").strip().lower() == "internal":
            return ("active",)
    return ("contact", "active", "fail_state") if str(r.get("contact") or "").strip().upper() == "NC" else ("contact", "active")


def base_type(t):
    """型別名稱去掉長度(`STRING(20)` → `STRING`),大寫。"""
    return re.sub(r"\s*[\[(].*$", "", str(t or "").strip().upper(), flags=re.S)


def known_type(t):
    b = base_type(t)
    return b in INT_RANGES or b in SCALAR_TYPES or b in ("TIME_OF_DAY", "DATE_AND_TIME")


def io_problem(r, driven=False):
    """一列點位的方向 / 位址 / 型別矛盾 → 說明文字;沒有 → None。這些內容產生程式時一定會失敗,在規格檢查就說清楚。
    driven:這個輸入由其他單元的同名輸出驅動(單元間訊號)→ 允許帶著該輸出的 %Q 位址。"""
    a = str(r.get("address") or "").strip().upper()
    if not a:
        return None
    d, t = str(r.get("direction") or "").strip().upper(), base_type(r.get("type"))
    p = parse_addr(a)
    if p is None:
        return f"位址 {a} 不是合法的 IEC 直接位址(例 %I0.0、%Q0.1、%IW96)"
    want = {"IN": "I", "OUT": "Q"}.get(d)
    if want and p["area"] != want:
        if d == "IN" and p["area"] == "Q" and driven:
            return None
        return f"direction {d} 與位址 {a} 不一致(IN 用 %I、OUT 用 %Q);改方向、改位址,或清空位址後「重新規劃機架」"
    if d in ("INOUT", "CONST", "RETAIN"):
        return f"direction {d} 不可指定位址 {a}"
    bits = _BITS.get(t)
    if bits and bits != p["bits"]:
        tip = ";類比通道是 16 位元原始值,請把型別改成 INT(工程值在程式內換算)" if p["size"] == "W" and bits > 16 else ""
        return f"型別 {t}({bits} 位元)放不進位址 {a}({p['bits']} 位元){tip}"
    return None


def address_users(spec):
    """直接位址 → 使用它的點位:{(區域, 大小, 編號, 位元): {名稱小寫: [(單元, 列)…]}}(格式不合法的位址略過)。
    同一位址有兩個以上名稱 = 兩個點位接到同一個通道(%IX0.0 與 %I0.0 視為相同)。"""
    out = {}
    for u in spec["units"]:
        for r in u["io"]:
            nm = str(r.get("name") or "").strip()
            p = parse_addr(str(r.get("address") or "").strip())
            if nm and p:
                out.setdefault((p["area"], p["size"], p["index"], p["bit"]), {}).setdefault(nm.lower(), []).append((u, r))
    return out


def address_conflicts(spec):
    """同名點位在不同單元寫了不同的直接位址 → [(名稱, [(單元名稱, 位址)…])]。同名 = 同一個點位(共用一個通道);
    只採用其中一個位址等於悄悄拿掉另一個單元的接線(PR #119 審查:兩個急停接點只剩一個有作用)。"""
    seen = {}
    for u in spec["units"]:
        for r in u["io"]:
            nm, a = str(r.get("name") or "").strip(), str(r.get("address") or "").strip()
            p = parse_addr(a)
            if nm and a:
                key = (p["area"], p["size"], p["index"], p["bit"]) if p else a.upper()
                seen.setdefault(nm.lower(), []).append((key, nm, u["name"], a))
    return [(rows[0][1], [(un, a) for _, _, un, a in rows]) for rows in seen.values() if len({k for k, *_ in rows}) > 1]


def address_conflict_text(name, rows):
    return (f"點位 {name} 在各單元的位址不一致:{'、'.join(f'{u} {a}' for u, a in rows)}。同名代表同一個點位,請統一位址;"
            "如果是兩個不同的接點,請改成不同的名稱")


def pou_names(unit):
    """單元對應的 POU 名稱(依優先順序):有 `pou` 欄位時只認它;否則單元名稱,再來是工作區慣例 `FB_<單元>`(E16b)。"""
    if str(unit.get("pou") or "").strip():
        return [str(unit["pou"]).strip()]
    nm = unit["name"]
    return [nm] if nm.lower().startswith("fb_") else [nm, "FB_" + nm]


# ---------------------------------------------------------------- 完整度檢查
def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def const_value(row, key):
    """設定值 / 逾時的**可採用**數值;TBD、不是數字,或來源仍標 tbd → None(prompt 要求宣告為 0 並註明 TBD)。
    prompt 區段、程式一致性、情境、不變式代入都用同一個判斷(原本 prompt 說 TBD、一致性檢查卻拿數值比對,修正迴圈無解)。"""
    v = row.get(key)
    return v if _num(v) and str(row.get("source") or "").strip().lower() != "tbd" else None


def _expr_names(expr_text):
    """解析 ST 布林運算式,回傳引用的變數名稱(小寫,取最外層名稱);語法錯誤丟 STError。"""
    p = Parser(expr_text)
    e = p.expr()
    if p.peek()[0] != "eof":
        raise STError(f"運算式後面有多餘的內容 {p.peek()[1]!r}")
    names = set()

    def walk(n):
        if isinstance(n, tuple):
            if n and n[0] == "var":
                names.add(n[1].lower())
                return
            if n and n[0] == "func":
                for a in n[2]:
                    walk(a[2])
                return
            for x in n[1:]:
                walk(x)
        elif isinstance(n, list):
            for x in n:
                walk(x)
    walk(e)
    return names


def _interlock_types(u):
    """名稱都存在的互鎖:結果是不是 BOOL、函式與運算子用得對不對 → {索引: 訊息}。
    把單元的點位與常數宣告成一支小程式交給 check;原本 `level`、`FOO(level)` 要到跑情境才出錯,`check --spec` 還會略過。"""
    decls, known = [], set()
    for r in u["io"]:
        nm, t = str(r.get("name") or "").strip(), base_type(r.get("type"))
        if not name_error(nm) and nm.lower() not in known and t and known_type(t):
            decls.append(f"{nm} : {str(r.get('type')).strip()};")
            known.add(nm.lower())
    for kind, key in (("setpoints", "value"), ("timeouts", "seconds")):
        for s in u[kind]:
            nm, v = str(s.get("name") or "").strip(), const_value(s, key)
            if not name_error(nm) and nm.lower() not in known:
                decls.append(f"{nm} : {'TIME' if kind == 'timeouts' else 'DINT' if isinstance(v, int) else 'REAL'};")
                known.add(nm.lower())
    lines, at = [], {}
    head = "PROGRAM P\nVAR\n" + "\n".join(decls + ["ilk_result_ : BOOL;"]) + "\nEND_VAR\n"
    for k, it in enumerate(u["interlocks"]):
        ex = " ".join(re.sub(r"\(\*[\s\S]*?\*\)|//[^\n]*", " ", str(it.get("expr") or "")).split())
        try:
            if re.fullmatch(r"[\d_.]+", ex):  # `1` 指派給 BOOL 合法,當互鎖條件沒有意義
                at[0] = at.get(0, []) + [k]
            elif ex and ex.upper() != "TBD" and _expr_names(ex) <= known:
                at[head.count("\n") + len(lines) + 1] = k
                lines.append(f"ilk_result_ := ({ex});")
        except STError:
            pass
    out = {k: "互鎖必須是 TRUE / FALSE 的條件,不能只寫數字" for k in at.pop(0, [])}
    for i in check(head + "\n".join(lines) + "\nEND_PROGRAM\n", "iec") if lines else []:
        if i.severity == "error" and i.line in at:
            m = re.search(r"type mismatch: (\w+) assigned to BOOL", i.msg)
            out.setdefault(at[i.line], f"互鎖必須是 TRUE / FALSE 的條件,這個運算式的結果是 {m[1]}" if m else f"互鎖運算式有誤:{i.msg}")
    return out


MAX_TIMEOUT_S = 2147483.647  # S7 / IEC TIME 為 32 位元毫秒


def spec_check(spec):
    """完整度檢查。回傳 {"percent", "filled", "total", "issues": [{severity, unit, item, msg}], "signoff": (狀態, 說明)}。
    severity:error = 規格本身有錯(引用不存在的點位、欄位值不合法);todo = 待補(TBD、沒有數值 / 來源、待確認問題);
    info = 提醒。"""
    issues, cnt = [], {"filled": 0, "total": 0}

    def add(sev, unit, item, msg):
        issues.append({"severity": sev, "unit": unit, "item": item, "msg": msg})

    def need(ok, unit, item, msg):
        cnt["total"] += 1
        if ok:
            cnt["filled"] += 1
        else:
            add("todo", unit, item, msg)

    def sourced(entry, unit, item, has_value):
        src = str(entry.get("source") or "").lower()
        if src and src not in SOURCES:
            add("error", unit, item, f"source {entry.get('source')!r} 應為 user / doc / tbd")
        if not has_value or src == "tbd":
            need(False, unit, item, "數值待確認(TBD)")
        elif not src:
            need(False, unit, item, "有數值但沒有來源(source:user / doc);沒有來源的數值不可直接採用")
        else:
            need(True, unit, item, "")

    seen_q = {}  # 問題編號 → 單元
    driven = {}  # 輸出名稱 → 驅動它的單元(E16b:單元間訊號、雙線圈)
    for u in spec["units"]:
        for r in u["io"]:
            nm = str(r.get("name") or "").strip().lower()
            if nm and io_role(r) == "out" and not is_hard_output(r) and u["name"] not in driven.get(nm, []):
                driven.setdefault(nm, []).append(u["name"])

    for u in spec["units"]:
        un = u["name"]
        if not str(u.get("pou") or "").strip() and name_error(un):
            add("warning", un, "unit", f"單元{name_error(un)},不能當 PROGRAM / FUNCTION_BLOCK 名稱:請改名,或在 pou 指定 POU 名稱")
        elif str(u.get("pou") or "").strip() and name_error(u["pou"]):
            add("error", un, "unit", f"pou {name_error(u['pou'])}")
        io_names = {}
        for k, r in enumerate(u["io"]):
            nm = str(r.get("name") or "").strip()
            item = f"io {nm or '#' + str(k + 1)}"
            if not nm:
                add("error", un, item, "點位缺少 name")
                continue
            if nm.lower() in io_names:
                add("error", un, item, "點位名稱重複")
            io_names[nm.lower()] = r
            if name_error(nm):
                add("error", un, item, name_error(nm))
            need(bool(str(r.get("type") or "").strip()), un, item, "缺少型別 type")
            if r.get("type") and not known_type(r["type"]):
                add("warning", un, item, f"型別 {r['type']} 不是標準 IEC 型別(BOOL、INT、REAL、TIME…);自訂型別要先在程式 / 工作區定義 TYPE")
            others = [x for x in driven.get(nm.lower(), []) if x != un]
            bad = io_problem(r, driven=bool(others))
            if bad:
                add("error", un, item, bad)
            if others and io_role(r) == "out" and not is_hard_output(r) and un == driven[nm.lower()][0]:
                add("warning", un, item, f"同一輸出由 {'、'.join(driven[nm.lower()])} 共 {len(others) + 1} 個單元驅動(雙線圈:後執行的會蓋掉前面的);"
                                         "請把其中一個改名,或合併單元 —— 依單元建立工作區時會拒絕")
            d = str(r.get("direction") or "").upper()
            need(d in ("IN", "OUT", "INOUT", "VAR", "CONST", "RETAIN"), un, item, "缺少或不合法的 direction(IN / OUT …)")
            is_bool = str(r.get("type") or "").upper() == "BOOL"
            c = str(r.get("contact") or "").upper()
            if c and c not in CONTACTS:
                add("error", un, item, f"contact {r.get('contact')!r} 應為 NO / NC")
            fs = str(r.get("fail_state") or "").upper()
            if fs and is_bool and fs not in ("TRUE", "FALSE"):
                add("error", un, item, f"fail_state {r.get('fail_state')!r} 應為 TRUE / FALSE(斷線時讀到的值)")
            sf = str(r.get("safety") or "").lower()
            if sf and sf not in SAFETY_LEVELS:
                add("error", un, item, f"safety {r.get('safety')!r} 應為 none / backup / hardwired")
            want = polarity_needs(r, driven=bool(others))
            if want:
                if "contact" in want:
                    need(c in CONTACTS, un, item, "BOOL 輸入沒有接點型式 contact(NO / NC)")
                need(bool(str(r.get("active") or "").strip()), un, item, "沒有寫 TRUE 代表什麼(active)")
                if "fail_state" in want:
                    need(fs in ("TRUE", "FALSE"), un, item, "NC 輸入沒有寫斷線時讀到的值(fail_state,通常為 FALSE)")
                    if fs == "TRUE":
                        add("info", un, item, "NC 接點斷線時一般讀到 FALSE;fail_state 寫 TRUE 請再確認接線")
                if is_trip_input(r) and not sf:
                    need(False, un, item, "停止 / 跳脫類輸入沒有安全等級 safety(none / backup / hardwired)")
        consts = {}
        for kind, key in (("setpoints", "value"), ("timeouts", "seconds")):
            for k, s in enumerate(u[kind]):
                nm = str(s.get("name") or "").strip()
                item = f"{kind[:-1]} {nm or '#' + str(k + 1)}"
                if not nm:
                    add("error", un, item, "缺少 name(程式中的常數名稱)")
                    continue
                if name_error(nm):
                    add("error", un, item, name_error(nm))
                if nm.lower() in consts or nm.lower() in io_names:
                    add("error", un, item, f"常數名稱與同單元的{'點位' if nm.lower() in io_names else '其他設定值 / 逾時'}重複,程式無法同時宣告")
                consts[nm.lower()] = s
                v = s.get(key)
                if v is not None and not _num(v) and str(v).upper() != "TBD":
                    add("error", un, item, f"{key} 應為數字或 \"TBD\"(得到 {v!r})")
                elif kind == "timeouts" and _num(v) and not 0.001 <= v <= MAX_TIMEOUT_S:
                    add("error", un, item, f"逾時 {v:g} 秒不合理:必須大於 0(至少 1 ms),且不超過 TIME 上限 24.8 天")
                sourced(s, un, item, _num(v))
                if kind == "setpoints":
                    need(bool(str(s.get("unit") or "").strip()), un, item, "設定值沒有單位 unit")
                    if "hysteresis" in s:
                        h = s.get("hysteresis")
                        need(_num(h), un, item + " 回差", "回差 hysteresis 待確認")
                        if _num(h) and h < 0:
                            add("error", un, item + " 回差", f"回差不能是負數(得到 {h:g});方向由上限 / 下限的用法決定")
        known = set(io_names) | set(consts)
        wrong = _interlock_types(u)
        for k, it in enumerate(u["interlocks"]):
            item = f"interlock {it.get('name') or '#' + str(k + 1)}"
            ex = str(it.get("expr") or "").strip()
            if not ex or ex.upper() == "TBD":
                need(False, un, item, "互鎖條件待寫成 ST 布林運算式(expr)")
                continue
            try:
                refs = _expr_names(ex)
            except STError as e:
                add("error", un, item, f"互鎖運算式語法錯誤:{e}")
                continue
            bad = sorted(refs - known)
            if bad:
                add("error", un, item, f"互鎖引用不存在的點位 / 常數:{', '.join(bad)}")
            elif k in wrong:
                add("error", un, item, wrong[k])
            sourced(it, un, item, True)
        for k, sq in enumerate(u["sequences"]):
            item = f"sequence {sq.get('name') or '#' + str(k + 1)}"
            steps = sq.get("steps")
            need(isinstance(steps, list) and len(steps) > 0, un, item, "啟停順序沒有步驟 steps")
        for k, f in enumerate(u["safety_functions"]):
            item = f"safety {f.get('name') or '#' + str(k + 1)}"
            resp = str(f.get("responsibility") or "").lower()
            if resp and resp not in RESPONSIBILITIES + ("tbd",):
                add("error", un, item, f"responsibility {f.get('responsibility')!r} 應為 safety_relay / safety_plc / plc_backup")
            need(resp in RESPONSIBILITIES, un, item, "安全功能沒有責任歸屬(safety_relay / safety_plc / plc_backup)")
            for nm in f.get("io") or []:
                if str(nm).lower() not in io_names:
                    add("error", un, item, f"安全功能引用不存在的點位 {nm}")
            if resp in ("safety_relay", "safety_plc"):
                add("info", un, item, "由認證安全裝置實作;主控 PLC 程式只能是功能層備援,不可取代")
        for k, q in enumerate(u["open_questions"]):
            item = f"question {q.get('id') or '#' + str(k + 1)}"
            if q.get("id") and q["id"].strip().upper() in seen_q:
                add("error", un, item, f"問題編號重複(單元 {seen_q[q['id'].strip().upper()]} 也有):回答時無法分辨是哪一題,請改成不同編號")
            elif q.get("id"):
                seen_q[q["id"].strip().upper()] = un
            ans = q.get("answer")
            need(ans is not None and str(ans).strip() != "", un, item, f"待確認:{q.get('question', '')}")
    for nm, rows in address_conflicts(spec):
        add("error", rows[1][0], f"io {nm}", address_conflict_text(nm, rows))
    for key, by in address_users(spec).items():  # E16b:位址欄可自由輸入 → 不同名稱用到同一個通道
        if len(by) < 2 or key[0] == "M":
            continue
        rows = [x[0] for x in by.values()]
        who = "、".join(f"{r['name']}({u['name']})" for u, r in rows)
        u, r = rows[-1]
        a = str(r["address"]).strip().upper()
        add("error" if key[0] == "Q" else "warning", u["name"], f"io {str(r['name']).strip()}",
            f"位址 {a} 同時給了 {who}:" + ("兩個輸出會互相覆蓋,請各用一個位址" if key[0] == "Q" else
                                            "兩個名稱讀同一個輸入,請確認是不是同一個點位(是的話用同一個名稱)"))
    st = signoff_state(spec)
    if st[0] != "valid":
        add("info" if st[0] == "unsigned" else "warning", "", "signoff", st[1])
    tot = cnt["total"] or 1
    return {"percent": round(100 * cnt["filled"] / tot, 1), "filled": cnt["filled"], "total": cnt["total"],
            "issues": issues, "signoff": st}


def spec_errors(spec, unit=None, item=""):
    """規格本身的錯誤 → ["[單元] 項目: 說明"];unit:只看這個單元(dict);item:項目開頭(例 "interlock")。"""
    return [f"[{i['unit']}] {i['item']}: {i['msg']}" for i in spec_check(spec)["issues"]
            if i["severity"] == "error" and i["item"].startswith(item) and (unit is None or i["unit"] in ("", unit["name"]))]


def refuse_errors(spec, unit=None, item="", what="產生"):
    """規格有錯誤就停止(同 Web UI):錯的數值或看不懂的互鎖送給 LLM / 拿來驗證,結果一樣是錯的,還可能被當成通過。"""
    errs = spec_errors(spec, unit, item)
    if errs:
        raise STError(f"spec: 控制規格有 {len(errs)} 處錯誤,請先修正再{what}(plc-st spec check):\n  " + "\n  ".join(errs[:10]))


def format_spec_check(res):
    lines = [f"完整度 {res['percent']}%({res['filled']}/{res['total']})· 簽核:{res['signoff'][1]}"]
    tags = {"error": "error", "todo": "待補", "warning": "warning", "info": "info"}
    for it in res["issues"]:
        where = f"[{it['unit']}] " if it["unit"] else ""
        lines.append(f"{tags[it['severity']]}: {where}{it['item']}: {it['msg']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- 程式與規格一致
def _lit_value(n):
    """初值 AST → 數值(秒以外的時間用毫秒);無法求值回傳 None。"""
    if not isinstance(n, tuple):
        return None
    if n[0] == "num":
        return n[1]
    if n[0] == "neg":
        v = _lit_value(n[1])
        return -v if v is not None else None
    if n[0] == "time":
        return n[1]
    if n[0] == "bool":
        return n[1]
    if n[0] == "enum":
        return n[3]
    return None


def _literal(e):
    """布林「文字」:變數 x / NOT x / x = TRUE / x = FALSE / x <> … → (名稱小寫, 極性 +1/-1);否則 None。"""
    sign = 1
    while e[0] == "not":
        sign, e = -sign, e[1]
    if e[0] == "var":
        return e[1].lower(), sign
    if e[0] == "bin" and e[1] in ("=", "<>"):
        a, b = e[2], e[3]
        if b[0] == "var" and a[0] == "bool":
            a, b = b, a
        if a[0] == "var" and b[0] == "bool":
            s = 1 if b[1] else -1
            return a[1].lower(), sign * s * (1 if e[1] == "=" else -1)
    return None


def _const_num(e, dmap, depth=0):
    """常數的初值 → 數值(時間用毫秒);可含加減乘除與其他常數(`60.0 / 2.0`、`T#1m + T#30s`、`BASE * 2`),算不出來 → None。"""
    if not isinstance(e, tuple) or depth > 20:
        return None
    if e[0] == "dtlit" and e[1] in ("TIME", "LTIME"):
        return e[2]
    if e[0] == "var":
        d = dmap.get(e[1].lower())
        return _const_num(d.get("init"), dmap, depth + 1) if d and d.get("const") else None
    if e[0] == "neg":
        v = _const_num(e[1], dmap, depth + 1)
        return -v if _num(v) else None
    if e[0] == "bin" and e[1] in ("+", "-", "*", "/"):
        a, b = _const_num(e[2], dmap, depth + 1), _const_num(e[3], dmap, depth + 1)
        if not _num(a) or not _num(b) or (e[1] == "/" and b == 0):
            return None
        if e[1] == "/":
            return _idiv(a, b) if isinstance(a, int) and isinstance(b, int) else a / b
        return a + b if e[1] == "+" else a - b if e[1] == "-" else a * b
    return _lit_value(e)


def _nnf(e, neg=False):
    """把 NOT 推到最內層(NOT (a OR b) → NOT a AND NOT b):停止條件寫成一組再反相,也看得出每一項。"""
    if e[0] == "not":
        return _nnf(e[1], not neg)
    if e[0] == "bin" and e[1] in ("AND", "OR"):
        op = e[1] if not neg else {"AND": "OR", "OR": "AND"}[e[1]]
        return ("bin", op, _nnf(e[2], neg), _nnf(e[3], neg))
    return ("not", e) if neg else e


def _bval(e, env):
    """布林運算式的值:env 有的變數用它的值,其他一律當 FALSE(沒有人按、沒有成立)。"""
    if e[0] == "bool":
        return e[1]
    if e[0] == "not":
        return not _bval(e[1], env)
    if e[0] == "bin" and e[1] in ("AND", "OR", "XOR"):
        a, b = _bval(e[2], env), _bval(e[3], env)
        return a and b if e[1] == "AND" else a or b if e[1] == "OR" else a != b
    lit = _literal(e)
    return env.get(lit[0], False) == (lit[1] > 0) if lit else False


def _run(stmts, env):
    """粗略執行一個掃描週期:只看 BOOL 指派與 IF(CASE、迴圈、功能塊略過)。"""
    for s in stmts:
        if s[0] == "assign" and s[1][0] == "var":
            env[s[1][1].lower()] = _bval(s[2], env)
        elif s[0] == "if":
            _run(next((b for c, b in s[1] if _bval(c, env)), s[2]), env)


def _on_when_tripped(body, trips, one, out):
    """跳脫時自己會亮、正常時不亮的輸出(警示燈、煞車…)。one:只有這個輸入跳脫,或全部一起跳脫,任一種會亮就算。"""
    def lit(tripped):
        env = {n: tv == (n in tripped) for n, (tv, _) in trips.items()}
        for _ in range(2):
            _run(body, env)
        return env.get(out, False)
    return (lit({one}) or lit(set(trips))) and not lit(set())


def _chain(e, op):
    """頂層 AND / OR 鏈的各項。"""
    if e[0] == "bin" and e[1] == op:
        return _chain(e[2], op) + _chain(e[3], op)
    return [e]


def _mentions(e, name):
    if isinstance(e, tuple):
        if e and e[0] == "var" and isinstance(e[1], str):
            return e[1].lower() == name
        return any(_mentions(x, name) for x in e[1:])
    if isinstance(e, list):
        return any(_mentions(x, name) for x in e)
    return False


def _walk(stmts):
    """遞迴列出所有敘述(含 IF / CASE / 迴圈內)。"""
    for s in stmts:
        yield s
        k = s[0]
        if k == "if":
            for _, b in s[1]:
                yield from _walk(b)
            yield from _walk(s[2])
        elif k == "case":
            for arm in s[2]:
                yield from _walk(arm[1])
            yield from _walk(s[3])
        elif k == "for":
            yield from _walk(s[5])
        elif k in ("while",):
            yield from _walk(s[2])
        elif k == "repeat":
            yield from _walk(s[1])


def _base_name(t):
    while t[0] in ("member", "index"):
        t = t[1]
    return t[1].lower() if t[0] == "var" else None


def _bool_assign(stmts):
    """分支最上層的 `out := TRUE/FALSE` → {輸出名稱: 值}。"""
    out = {}
    for s in stmts:
        if s[0] == "assign" and s[1][0] == "var" and s[2][0] == "bool":
            out[s[1][1].lower()] = s[2][1]
    return out


def _find_pou(prog, unit, single, pou=None):
    """單元對應的 POU → (名稱, 宣告, 本體, 是否 FB / FUNCTION);找不到 → None。
    pou:指定 POU 名稱(工作區的 POU 可以改名,只認這一個);否則依 pou_names(單元) 找。
    single:規格只有一個單元、或已指定單元時,名稱對不上也以唯一的 POU 為對象。"""
    gl = [d for d in prog["decls"] if d.get("glob")]
    has_prog = _has_program(prog)
    subs = {**prog.get("functions", {}), **prog.get("fbs", {})}
    for nm in [pou] if pou else pou_names(unit):
        key = str(nm).lower()
        if has_prog and prog["name"].lower() == key:
            return prog["name"], prog["decls"], prog["body"], False
        if key in subs:
            return subs[key]["name"], subs[key]["decls"] + gl, subs[key]["body"], True
    if pou or not single:
        return None
    if not has_prog and len(prog.get("fbs", {})) == 1:  # 只有一個 FB 的檔案:原本對到空的 PROGRAM,每個點位都報「沒有宣告」
        fb = next(iter(prog["fbs"].values()))
        return fb["name"], fb["decls"] + gl, fb["body"], True
    return (prog["name"], prog["decls"], prog["body"], False) if prog.get("name") else None


def _has_program(prog):
    """原始碼有沒有 PROGRAM 的內容(parse 對只有 FB 的檔案也會給預設名稱 Main)。"""
    return bool(prog["body"]) or any(not d.get("glob") for d in prog["decls"])


def check_program(spec, src, unit=None, pou=None):
    """程式與規格一致性 → list[Issue](訊息以 `spec:` 開頭)。unit:單元名稱(規格有多個單元時依 POU 名稱自動對應);
    pou:POU 名稱(E16b 工作區:POU 改名後仍用 unit 指定的單元檢查)。
    單元在 FUNCTION_BLOCK、PROGRAM 只負責接線時,另檢查接線(check_wiring)。"""
    try:
        prog = parse(src)
    except STError as e:
        return [Issue("error", 0, f"syntax: {e}")]
    units = spec["units"]
    if unit:  # 單元名稱,或單元的 pou(同 `test --spec --unit`)
        units = [u for u in units if unit.lower() in (u["name"].lower(), str(u.get("pou") or "").lower())]
        if not units:
            raise STError(f"spec: 找不到單元 {unit}(有:{', '.join(u['name'] for u in spec['units'])})")
    issues, scales = [], analog_scales(spec)
    matched, lost, wired = 0, [], []  # lost:程式裡沒有的單元;wired:不是由 PROGRAM 本身實作的單元(在 FB 裡,或這份程式沒有它)
    for u in units:
        found = _find_pou(prog, u, single=len(spec["units"]) == 1 or bool(unit), pou=pou)
        if not found or found[3]:
            wired.append(u)
        if not found:
            lost.append(u["name"])
            continue
        matched += 1
        issues += _check_unit(u, *found, scales=scales)
    if not matched:
        names = ", ".join(u["name"] for u in units)
        issues.append(Issue("error", 0, f"spec: 程式中找不到 POU {pou}(規格單元 {names})" if pou else
                            f"spec: 程式中找不到規格單元 {names} 對應的 PROGRAM / FUNCTION_BLOCK"
                            f"(單元的 pou 欄位可指定 POU 名稱)"))
    elif lost and not pou:
        issues.append(Issue("warning", 0, f"spec: 規格單元 {', '.join(lost)} 在程式中沒有對應的 PROGRAM / FUNCTION_BLOCK,這次沒有檢查"
                                          "(只想檢查其中一個單元請用 --unit)"))
    if matched and wired and _has_program(prog):
        issues += _wiring(wired, prog)
    st = signoff_state(spec)
    if st[0] == "stale":
        issues.append(Issue("warning", 0, f"spec: {st[1]}"))
    return issues


def check_wiring(spec, src):
    """只負責接線的 PROGRAM(工作區主程式)與規格:hardwired 輸出不得寫入、同一輸出不得由兩個 FB 實例驅動 → list[Issue]。
    主程式的程式碼可以手動修改,也可以改由 LLM 產生 —— 每次驗證都重新檢查。語法錯誤交給 check(),這裡不重複。"""
    try:
        prog = parse(src)
    except STError:
        return []
    return _wiring(spec["units"], prog)


def _wiring(units, prog):
    out, written = [], _usage(list(_walk(prog["body"])))[0]
    seen = set()
    for u in units:
        for r in u["io"]:
            nm = str(r.get("name") or "").strip()
            if not nm or (nm.lower(), "hard") in seen or not is_hard_output(r) or nm.lower() not in written:
                continue
            seen.add((nm.lower(), "hard"))
            out.append(Issue("error", written[nm.lower()], f"spec[{u['name']}]: 主程式 {prog['name']} 寫入 {nm},但它標為 hardwired"
                                                           "(由安全繼電器 / 安全 PLC 驅動),主控 PLC 程式不得寫入"))
    names = {str(r.get("name") or "").strip().lower(): str(r["name"]).strip()
             for u in units for r in u["io"] if r.get("name") and io_role(r) in ("out", "inout") and not is_hard_output(r)}
    calls = {}
    for s in prog["body"]:  # 只看最上層(每週期都會執行)的呼叫;IF / CASE 互斥分支中的寫法不判斷
        if s[0] != "call":
            continue
        inst = _base_name(s[1])
        for a in s[2]:
            b = _base_name(a[2]) if a[1] == "=>" else None
            if b in names and inst:
                calls.setdefault(b, {}).setdefault(inst, s[3])
    for b, by in calls.items():
        if len(by) > 1:
            who = "、".join(f"{i}(第 {ln} 行)" for i, ln in by.items())
            out.append(Issue("error", max(by.values()), f"spec: 輸出 {names[b]} 同時由 {who} 寫入(雙線圈:後面的呼叫會蓋掉前面的);"
                                                        "一個輸出只能由一個 FB 驅動"))
    return out


def _usage(stmts):
    """敘述清單(_walk 展開後)→ (被寫入的變數 {名稱: 行}, 被讀取的變數 set)。寫入 = 指派目標、FB 呼叫的 => 輸出;VAR_IN_OUT 不追。"""
    written, read = {}, set()
    for s in stmts:
        if s[0] == "assign":
            b = _base_name(s[1])
            if b:
                written.setdefault(b, s[3])
            _collect_reads(s[2], read)
        elif s[0] == "call":
            for a in s[2]:
                if a[1] == "=>":
                    b = _base_name(a[2])
                    if b:
                        written.setdefault(b, s[3])
                else:
                    _collect_reads(a[2], read)
        elif s[0] == "if":
            for c, _ in s[1]:
                _collect_reads(c, read)
        elif s[0] == "case":
            _collect_reads(s[1], read)
        elif s[0] in ("while", "repeat"):
            _collect_reads(s[1] if s[0] == "while" else s[2], read)
        elif s[0] == "for":
            for x in s[2:5]:
                _collect_reads(x, read)
    return written, read


def analog_scales(spec):
    """建議機架 / 機架組態(plan.rack)中設定了工程值的類比輸入 → {位址: (原始低, 原始高, 工程低, 工程高, 單位)}(E17)。"""
    plan = spec.get("plan")
    rack = plan.get("rack") if isinstance(plan, dict) else None
    if not isinstance(rack, dict):
        return {}
    from .rack import build
    try:
        chans = build(rack).channels
    except (STError, KeyError, TypeError, ValueError, AttributeError):
        return {}
    out = {}
    for c in chans:
        a = c.get("analog") or {}
        if c["kind"] == "AI" and a.get("scale") and a.get("raw") and list(a["scale"]) != list(a["raw"]):
            out[str(c["address"]).upper()] = (*a["raw"], *a["scale"], a.get("scale_unit") or "")
    return out


def scale_text(sc):
    r0, r1, e0, e1, unit = sc
    return f"原始值 {r0:g}…{r1:g} = {e0:g}…{e1:g} {unit}".rstrip()


def scale_expr(name, sc):
    """原始值 → 工程值的 ST 運算式(提示與修正建議用)。"""
    r0, r1, e0, e1, _ = sc
    base = f"INT_TO_REAL({name})" if not r0 else f"(INT_TO_REAL({name}) - {float(r0)!r})"
    return (f"{float(e0)!r} + " if e0 else "") + f"{base} * {float(e1 - e0)!r} / {float(r1 - r0)!r}"


def _unit_key(u):
    t = str(u or "").strip().lower().replace(" ", "")
    return {"°c": "c", "℃": "c", "degc": "c", "度c": "c", "度": "c", "攝氏": "c", "攝氏度": "c", "barg": "bar"}.get(t, t)


def _is_conv(e):
    return e[0] == "func" and re.fullmatch(r"(?:\w+_)?TO_\w+", str(e[1]), re.I) and len(e[2]) == 1


def _raw_name(e, raw):
    """運算式就是類比原始值本身(可包 INT_TO_REAL 這類型別轉換,沒有換算)→ 變數名稱(小寫);否則 None。"""
    while isinstance(e, tuple) and _is_conv(e):
        e = e[2][0][2]
    return e[1].lower() if isinstance(e, tuple) and e[0] == "var" and isinstance(e[1], str) and e[1].lower() in raw else None


def _consts_in(e, eng, acc):
    """運算式引用的設定值常數;含乘除或其他函式(可能已換算)→ False。"""
    if e[0] == "var":
        if isinstance(e[1], str) and e[1].lower() in eng:
            acc.append(e[1].lower())
        return True
    if e[0] == "bin":
        return e[1] in ("+", "-") and _consts_in(e[2], eng, acc) and _consts_in(e[3], eng, acc)
    if e[0] == "neg":
        return _consts_in(e[1], eng, acc)
    if _is_conv(e):
        return _consts_in(e[2][0][2], eng, acc)
    return e[0] == "num"


def _compares(e, out):
    if isinstance(e, tuple):
        if e and e[0] == "bin" and e[1] in ("<", ">", "<=", ">=", "=", "<>"):
            out.append((e[2], e[3]))
        for x in e[1:]:
            _compares(x, out)
    elif isinstance(e, list):
        for x in e:
            _compares(x, out)


def _raw_vs_eng(tag, stmts, raw, eng):
    """E17:類比**原始值**直接和工程值設定值比較(例:%IW 的 0…27648 和 32 °C 比)→ error。
    2026-12-23 真實 LLM 評測第一輪,兩個含類比的 FB 有 22 次失敗、其中 14 次是這個錯誤;語法與型別檢查都不會發現。"""
    raw = dict(raw)
    for _ in range(2):                                            # 單純複製(levelRaw := SeparatorLevel)也視為原始值
        cand = {}
        for s in stmts:
            if s[0] == "assign" and s[1][0] == "var" and isinstance(s[1][1], str):
                cand.setdefault(s[1][1].lower(), []).append(_raw_name(s[2], raw))
        for k, v in cand.items():
            if k not in raw and None not in v and len(set(v)) == 1:
                raw[k] = raw[v[0]]
    out, seen = [], set()
    for s in stmts:
        exprs = []
        if s[0] == "assign":
            exprs = [(s[2], s[3])]
        elif s[0] == "call":
            exprs = [(a[2], s[3]) for a in s[2] if a[1] != "=>"]
        elif s[0] == "if":
            lines = s[3] if len(s) > 3 and isinstance(s[3], list) else []
            exprs = [(c, lines[k] if k < len(lines) else 0) for k, (c, _) in enumerate(s[1])]
        elif s[0] in ("while", "repeat"):
            exprs = [(s[1] if s[0] == "while" else s[2], 0)]
        for e, ln in exprs:
            pairs = []
            _compares(e, pairs)
            for a, b in pairs:
                for x, y in ((a, b), (b, a)):
                    n, acc = _raw_name(x, raw), []
                    if not n or not _consts_in(y, eng, acc):
                        continue
                    nm, sc = raw[n]
                    for c in acc:
                        cn, unit = eng[c]
                        if _unit_key(unit) != _unit_key(sc[4]) or (nm, c) in seen:
                            continue
                        seen.add((nm, c))
                        out.append(Issue("error", ln if isinstance(ln, int) else 0, f"{tag}: {nm} 是類比模組的原始值({scale_text(sc)}),不可直接和工程值設定值 "
                                                                                 f"{cn}({unit})比較;請先換算,例:{scale_expr(nm, sc)}"))
    return out


def _check_unit(u, pou_name, decls, body, fb=False, scales=None):
    """一個單元與它的 POU。fb=True:FUNCTION_BLOCK / FUNCTION —— I/O 走參數,由主程式接到實體位址。scales 見 analog_scales。"""
    issues = []
    tag = f"spec[{u['name']}]"
    dmap = {d["name"].lower(): d for d in decls}
    stmts = list(_walk(body))
    written, read = _usage(stmts)

    # ① I/O 宣告、型別、方向、位址
    for r in u["io"]:
        nm = str(r.get("name") or "").strip()
        if not nm:
            continue
        d = dmap.get(nm.lower())
        hard = is_hard_output(r)
        role = {"in": "input", "out": "output", "inout": "inout"}.get(io_role(r))
        if not d:
            if hard:  # E16b:安全迴路驅動的輸出不必宣告(要求宣告又禁止寫入,FB 介面會無解)
                continue
            how = {"input": ",請宣告在 VAR_INPUT", "output": ",請宣告在 VAR_OUTPUT", "inout": ",請宣告在 VAR_IN_OUT"}.get(role, "") if fb else ""
            issues.append(Issue("error", 0, f"{tag}: 規格的點位 {nm} 沒有在 {pou_name} 中宣告{how}"))
            continue
        ln = d.get("line") or 0
        t = base_type(r.get("type"))
        if t and d["type"] and str(d["type"]).upper() != t:
            issues.append(Issue("error", ln, f"{tag}: {nm} 型別為 {d['type']},規格為 {t}"))
        if fb:  # 主程式依規格的名稱與方向接線:介面不同就接不起來(或變成 FB 直接碰實體 I/O)
            sec = {"input": "VAR_INPUT", "output": "VAR_OUTPUT", "inout": "VAR_IN_OUT"}
            if hard and d["section"] in ("output", "inout"):
                issues.append(Issue("error", ln, f"{tag}: {nm} 標為 hardwired(由安全繼電器 / 安全 PLC 驅動),不得放在 {pou_name} 的"
                                                 f" {sec[d['section']]}(主程式接線後就會寫入它);請從介面移除"))
            elif d.get("addr"):
                issues.append(Issue("error", ln, f"{tag}: {nm} 在 {pou_name} 中用了 AT 位址 {d['addr']};FB 的 I/O 一律走參數"
                                                 f"({sec.get(role, 'VAR_INPUT / VAR_OUTPUT')}),位址由主程式宣告"))
            elif role and not hard and d["section"] != role:
                issues.append(Issue("error", ln, f"{tag}: {nm} 宣告在 {sec.get(d['section'], 'VAR(內部變數)')},規格方向為 "
                                                 f"{str(r.get('direction') or role).upper()},必須是 {sec[role]}(主程式依規格接線)"))
            continue
        dirn = str(r.get("direction") or "").upper()
        want = {"IN": "input", "OUT": "output", "INOUT": "inout"}.get(dirn)
        addr = str(r.get("address") or "").upper()
        if want and not d.get("addr") and d["section"] != want and not addr:
            issues.append(Issue("warning", ln, f"{tag}: {nm} 宣告在 {d['section']},規格方向為 {dirn}"))
        if addr and d.get("addr") and d["addr"].upper() != addr:
            issues.append(Issue("warning", ln, f"{tag}: {nm} 位址 {d['addr']} 與規格 {addr} 不同"))
        if addr and not d.get("addr") and d["section"] not in ("input", "output", "inout"):
            issues.append(Issue("warning", ln, f"{tag}: {nm} 規格位址 {addr},程式沒有 AT 位址也不是 VAR_INPUT / VAR_OUTPUT"))

    # ② 設定值 / 逾時常數
    for kind, key, scale in (("setpoints", "value", 1), ("timeouts", "seconds", 1000)):
        for s in u[kind]:
            nm = str(s.get("name") or "").strip()
            v = const_value(s, key)
            if not nm:
                continue
            d = dmap.get(nm.lower())
            what = "設定值" if kind == "setpoints" else "逾時"
            if v is None:  # E16b:規格仍是 TBD,程式卻有數值 = 有人(或 LLM)自行假設
                got = _const_num(d.get("init"), dmap) if d else None
                if _num(got) and got != 0:
                    shown = f"{got / 1000:g} s" if scale > 1 else f"{got}"
                    issues.append(Issue("error", d.get("line") or 0, f"{tag}: {what} {nm} 在規格仍是 TBD,程式卻填了 {shown}:"
                                                                    "數值不可自行假設,請先在規格填入數值與來源,或宣告為 "
                                                                    f"{'T#0s' if scale > 1 else '0'} 並註明 TBD"))
                continue
            if not d:
                issues.append(Issue("warning", 0, f"{tag}: {what} {nm} = {v}{' s' if scale > 1 else ''} 沒有在程式中宣告為常數;"
                                                   f"數值可能直接寫死在程式中,建議宣告 VAR CONSTANT {nm}"))
                continue
            got = _const_num(d.get("init"), dmap)
            if not _num(got):
                why = "沒有初值" if d.get("init") is None else "的初值不是可以直接計算的常數"
                issues.append(Issue("warning", d.get("line") or 0, f"{tag}: {what} {nm} {why},無法比對規格的 {v}"))
                continue
            want_v = v * scale
            if abs(float(got) - float(want_v)) > 1e-9 * max(1.0, abs(float(want_v))):
                shown = f"{got / 1000:g} s" if scale > 1 else f"{got}"
                issues.append(Issue("error", d.get("line") or 0, f"{tag}: {what} {nm} 程式為 {shown},規格為 "
                                                                f"{v}{' s' if scale > 1 else ''}"))
            elif not d.get("const") and kind == "setpoints":
                issues.append(Issue("warning", d.get("line") or 0, f"{tag}: {what} {nm} 不是 VAR CONSTANT(可被程式改寫)"))

    # ③ 停止 / 跳脫類輸入的極性
    trips = {}
    for r in u["io"]:
        nm = str(r.get("name") or "").strip().lower()
        tv = trip_value(r)
        if nm and tv is not None and is_trip_input(r) and nm in dmap:
            trips[nm] = (tv, r)
    if trips:
        issues += _polarity(tag, body, stmts, trips, dmap)

    # ③b 類比原始值不可直接和工程值設定值比較(E17)
    raw = {}
    for r in u["io"]:
        nm = str(r.get("name") or "").strip()
        sc = (scales or {}).get(str(r.get("address") or "").strip().upper())
        if nm and sc and io_role(r) == "in" and nm.lower() in dmap:
            raw[nm.lower()] = (nm, sc)
    if raw:
        eng = {str(s["name"]).strip().lower(): (str(s["name"]).strip(), s.get("unit")) for s in u["setpoints"] if s.get("name") and s.get("unit")}
        issues += _raw_vs_eng(tag, stmts, raw, eng)

    # ④ hardwired 輸出不得由程式寫入;plc_backup 的輸入必須被讀取
    for r in u["io"]:
        nm = str(r.get("name") or "").strip()
        if is_hard_output(r) and nm.lower() in written:
            issues.append(Issue("error", written[nm.lower()],
                                f"{tag}: {nm} 標為 hardwired(由安全繼電器 / 安全 PLC 驅動),主控 PLC 程式不得寫入"))
    for f in u["safety_functions"]:
        if str(f.get("responsibility") or "").lower() != "plc_backup":
            continue
        for nm in f.get("io") or []:
            r = next((x for x in u["io"] if str(x.get("name") or "").lower() == str(nm).lower()), None)
            is_in = r is not None and (str(r.get("direction") or "").upper() == "IN"
                                       or str(r.get("address") or "").upper().startswith("%I"))
            if is_in and str(nm).lower() in dmap and str(nm).lower() not in read:
                issues.append(Issue("warning", 0, f"{tag}: 安全功能「{f.get('name', '')}」責任為 plc_backup,"
                                                   f"但程式沒有讀取 {nm}(備援邏輯不存在)"))
    return issues


def _collect_reads(e, acc):
    if isinstance(e, tuple):
        if e and e[0] == "var" and isinstance(e[1], str):
            acc.add(e[1].lower())
            return
        for x in e[1:]:
            _collect_reads(x, acc)
    elif isinstance(e, list):
        for x in e:
            _collect_reads(x, acc)


def _desc(r, tv):
    c = str(r.get("contact") or "").upper()
    return f"{r['name']} 為 {c} 接點(按下 / 觸發 / 斷線時 = {'TRUE' if tv else 'FALSE'})"


def _sets_true(stmts, out):
    return any(x[0] == "assign" and x[1][0] == "var" and x[1][1].lower() == out and x[2] == ("bool", True)
               for x in _walk(stmts))


def _state_resets(stmts, selectors, inits, const):
    """分支最上層把 CASE 選擇子設回初值(`state := 0`、`state := S_IDLE`)→ 選擇子名稱。"""
    out = []
    for x in stmts:
        if x[0] == "assign" and x[1][0] == "var" and x[1][1].lower() in selectors:
            v = const(x[2])
            if v is not None and not isinstance(v, bool) and v == inits.get(x[1][1].lower(), 0):
                out.append(x[1][1])
    return out


def _trip_states(body, selectors, trips, const):
    """因跳脫而進入的狀態 → {(選擇子, 值)}:指派 `state := 99` 的外層 IF 條件含跳脫值(例 `IF NOT estop_ok THEN state := 99`)。"""
    out = set()

    def tripped(cond):
        def walk(e):
            if e[0] == "bin" and e[1] in ("AND", "OR"):
                return walk(e[2]) or walk(e[3])
            lit = _literal(e)
            return bool(lit and lit[0] in trips and (lit[1] > 0) == trips[lit[0]][0])
        return walk(_nnf(cond))

    def go(stmts, under):
        for s in stmts:
            if s[0] == "assign" and under and s[1][0] == "var" and s[1][1].lower() in selectors:
                out.add((s[1][1].lower(), const(s[2])))
            elif s[0] == "if":
                for c, b in s[1]:
                    go(b, under or tripped(c))
                go(s[2], under)
            elif s[0] == "case":
                for arm in s[2]:
                    go(arm[1], under)
                go(s[3], under)
    go(body, False)
    return out


def _labels(arm, const):
    """CASE 分支的標號值(範圍取兩端之間)。"""
    out = set()
    for lo, hi in arm[0]:
        a, b = const(lo), const(hi) if hi else None
        out |= set(range(a, b + 1)) if isinstance(a, int) and isinstance(b, int) and 0 <= b - a <= 1000 else {a}
    return out


def _is_stop(r, words=_STOP_WORDS):
    """停止鈕 / 急停(角色或名稱):停的是全部設備,不屬於某一台。words = _SHARED_STOP:不含 stop / trip ——
    `pump1_trip_ok` 是 1 號泵自己的跳脫接點,名稱另外有設備字詞時可以是「另一台」。"""
    ws = _words(r.get("name") or "")
    return str(r.get("role") or "").lower() == "stop" or bool(set(ws) & words or {a + b for a, b in zip(ws, ws[1:])} & words)


def _name_parts(name):
    """名稱 → (設備字詞, 編號):`Q_Pump1_Run` → ({pump, run}, {1});不含 I / Q、ok、正常 / 就緒等不分設備的字。"""
    return set(_words(name)) - _PLAIN_WORDS, {n.lstrip("0") or "0" for n in re.findall(r"\d+", name)}


def _same_kind(a, b):
    """兩組設備字詞是否指同一種設備:有共同的字,或一兩個字母的縮寫(`p1_req` 與 `pump2_ok`、`m1` 與 `motor2_ok`)。"""
    return bool(a & b) or any(len(x) <= 2 and y.startswith(x) or len(y) <= 2 and x.startswith(y) for x in a for y in b)


def _sibling(new, out, r):
    """new 與 out 只差一個字詞 / 編號,而且 new 的那一個屬於 r、out 的不屬於(`p1_req` / `p2_req` 對 `pump1_ok`)→ new 是 r 的那一台。"""
    n, o, t = ([x.lower() for x in re.findall(r"\d+|[A-Z]+(?![a-z])|[A-Z]?[a-z]+", s)] for s in (new, out, r))
    diff = [(x, y) for x, y in zip(n, o) if x != y]
    return len(n) == len(o) and len(diff) == 1 and diff[0][0] in t and diff[0][1] not in t


def _other_device(out, r):
    """同一種設備、編號不同(`pump1_run` 與 `pump2_ok`):另一台的保護接點不是這個輸出的停止條件。
    只有編號不同不夠(F2f):`stop1_ok` 是共用的停止鈕、`zone2_ok` 不知道屬於誰,寫反了仍要報。"""
    (a, m), (b, n) = _name_parts(out), _name_parts(r.get("name") or "")
    return bool(not _is_stop(r, _SHARED_STOP) and (_same_kind(a, b) or not a | b) and m and n and not m & n)  # 都只有編號(run1 / ok2)時以編號為準


def _changeover(arm, out, r, dmap):
    """換用另一台:分支因 r 正常而停 out,同時啟動**r 所屬的另一台**,例 `ELSIF standby_ok THEN main := FALSE; standby := TRUE`
    → r 是另一台可用的條件,不是 out 的停止條件。停止鈕 / 急停不適用(它們停的是全部設備)。
    F2f:同時設定的必須真的是替代設備 —— 名稱和 out 成對(`_sibling`);或是輸出 / 運轉命令(不是內部旗標、警示燈),
    而且名稱與 r 有 out 沒有的共同字詞 / 編號(standby)、或 r 的名稱與 out 無關時是同一種設備(main_pump / spare_pump)。"""
    if _is_stop(r, _SHARED_STOP):
        return False
    name = str(r.get("name") or "")
    (oa, on), (ra, rn) = _name_parts(out), _name_parts(name)
    for x in arm:
        if x[0] != "assign" or x[1][0] != "var" or x[1][1].lower() == out or not (x[2] == ("bool", True) or _mentions(x[2], name)):
            continue
        ws, d, (a, n) = set(_words(x[1][1])), dmap.get(x[1][1].lower(), {}), _name_parts(x[1][1])
        real = d.get("section") == "output"                 # 含 AT %Q(解析器視為輸出)
        if ws & _LAMP_WORDS:
            continue
        if _sibling(x[1][1], out, name):
            return True
        if _is_stop(r) or not (real or ws & _DRIVE_WORDS):
            continue
        if (a & ra) - oa or (n & rn) - on or real and not (ra & oa or rn & on) and a & oa & _KIND_WORDS:
            return True
    return False


def _polarity(tag, body, stmts, trips, dmap):
    issues, seen, lamps = [], set(), {}

    def const(e):  # 數值或具名常數(VAR CONSTANT、列舉值以外的變數沒有固定值 → None)
        if e[0] == "var" and dmap.get(e[1].lower(), {}).get("const"):
            return _lit_value(dmap[e[1].lower()].get("init"))
        return _lit_value(e)

    selectors = {x[1][1].lower() for x in stmts if x[0] == "case" and x[1][0] == "var"}
    inits = {n: (const(d["init"]) if d.get("init") else 0) for n, d in dmap.items() if n in selectors}
    entered = _trip_states(body, selectors, trips, const)
    skip = {}  # id(IF 敘述) → 不檢查「回到初始狀態」的選擇子:它在因跳脫而進入的狀態裡,等輸入恢復正常才離開
    for x in stmts:
        if x[0] == "case" and x[1][0] == "var":
            sel = x[1][1].lower()
            for arm in x[2]:
                if any((sel, v) in entered for v in _labels(arm, const)):
                    for y in _walk(arm[1]):
                        skip.setdefault(id(y), set()).add(sel)

    def lamp(name, out):
        if (name, out) not in lamps:
            ws = set(_words(dmap[out]["name"] if out in dmap else out))
            lamps[name, out] = not (ws & _DRIVE_WORDS and not ws & _LAMP_WORDS) and _on_when_tripped(body, trips, name, out)
        return lamps[name, out]

    def report(ln, nm, msg):
        if (ln, nm) not in seen:
            seen.add((ln, nm))
            issues.append(Issue("error", ln, f"{tag}: 極性:{msg}"))

    for s in stmts:
        # ① 自保持:out := … AND <x> …,且 out 自己出現在運算式中
        if s[0] == "assign" and s[1][0] == "var":
            out = s[1][1].lower()
            if out in trips or not _mentions(s[2], out):
                continue
            for term in _chain(_nnf(s[2]), "AND"):
                lit = _literal(term)
                if lit and lit[0] in trips:
                    tv, r = trips[lit[0]]
                    run_needs = lit[1] > 0  # +1:運轉需要 x = TRUE
                    if run_needs == tv and not lamp(lit[0], out) and not _other_device(out, r):
                        txt = r["name"] if lit[1] > 0 else f"NOT {r['name']}"
                        report(s[3], lit[0], f"{s[1][1]} 的自保持條件含 `{txt}`,但 {_desc(r, tv)}:"
                                             f"正常(未觸發)時 {s[1][1]} 無法運轉;"
                                             f"應寫成 `{'NOT ' if tv else ''}{r['name']}`")
        # ② 閂鎖:同一個 IF 內 out := FALSE(其他分支某處有 out := TRUE)或狀態機回到初始狀態的分支條件頂層 OR 項
        elif s[0] == "if":
            branches, els, lines = s[1], s[2], s[3]
            bodies = [b for _, b in branches] + [els]
            for k, (cond, arm) in enumerate(branches):
                stops = [out for out, val in _bool_assign(arm).items() if val is False and out not in trips and any(
                    _sets_true(bodies[j], out) for j in range(len(bodies)) if j != k)]
                resets = [f"{sel} 回到初始狀態" for sel in _state_resets(arm, selectors, inits, const) if sel.lower() not in skip.get(id(s), ())]
                if not stops and not resets:
                    continue
                for term in _chain(_nnf(cond), "OR"):
                    lit = _literal(term)
                    if lit and lit[0] in trips:
                        tv, r = trips[lit[0]]
                        trig = lit[1] > 0  # +1:x = TRUE 時停止
                        acts = [f"停止 {o}" for o in stops if not lamp(lit[0], o) and not _other_device(o, r)
                                and not _changeover(arm, o, r, dmap)] + resets
                        if trig != tv and acts:
                            txt = r["name"] if lit[1] > 0 else f"NOT {r['name']}"
                            report(lines[k], lit[0], f"{acts[0]} 的條件含 `{txt}`,但 {_desc(r, tv)}:"
                                                     f"按下時不會停止、正常時反而停止;"
                                                     f"應寫成 `{'' if tv else 'NOT '}{r['name']}`")
    return issues
