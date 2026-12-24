"""E7 設備回授模型(plant feedback):以延遲跟隨規則模擬現場設備對 PLC 輸出的回應,不必手寫數十個輸入事件。

規則(情境 JSON 頂層 "feedback",Web 批次 / 互動模擬共用同一格式):
  {"name": "煞車放開", "when": "Q_BrakeRelease", "target": "I_BrakeReleased", "delay": "500ms", "off_delay": 0}
- when:ST 布林運算式(可讀輸出、輸入、FB 成員、其他規則的目標)。
- target:被驅動的變數(輸入或內部變數;程式的輸出不可當目標)。
- delay / off_delay:when 變成 TRUE / FALSE 後經過多久目標才跟著改變(毫秒數字,或 "500ms"、"0.5s"、"2min"、"1h"、"T#1s500ms";預設 0)。
  條件在延遲期間又變回去就重新計時(短於延遲的脈衝不會讓設備動作)。
- value / off_value:目標在 when 成立 / 不成立時的值(預設 TRUE / FALSE;非 BOOL 目標兩個都要給,例如類比回授 80.0 / 20.0)。
- initial:開始時的回授狀態(TRUE / FALSE);省略時以初始狀態求值 when(設備一開始就處於穩態,例:`NOT Q_Extend` → 後退到位感測器一開始為 TRUE)。
  initial 與當時的 when 不同時,延遲從時間 0 開始計(設備一上電就往 when 的狀態移動)。
- enabled:false 時規則一開始停用(目標維持原值,可由情境 set 改寫)。

時序:每個掃描週期結束後(不變式 / observe / 波形取樣之後)以該週期結束時的狀態求值所有規則的 when,
到期的規則同時寫入目標,下一個掃描週期讀到新值;延遲 0 = 下一個掃描週期就讀到。
情境步驟 expect 看到的是步驟結束時刻(含回授寫入)的值。

情境步驟可用 "feedback": {"煞車放開": false} 停用 / 啟用規則(模擬設備故障:煞車放不開、感測器斷線);
停用期間目標維持原值、可由 set 改寫;重新啟用時以目標目前的值為起點再跟隨。啟用中的規則目標不可被 set 改寫(會報錯)。
PLC 斷電再上電(restart)不影響設備:啟用中的規則在重啟後立即把目前的回授值寫回目標。

E6 快轉相容:規則的 when 在探測週期內求值(讀取前進中計時器的 ET 就不快轉),`quiet()` 回傳到下一個回授到期前
最多可跳過的週期數,到期那一週期照常逐週期執行 → 有回授規則時快轉與逐週期結果完全相同。"""
import math
import re

from .interpreter import STError, time_literal
from .parser import Parser

_DUR = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(ms|s|sec|min|m|h|d)\s*$", re.I)
_UNIT = {"ms": 1, "s": 1000, "sec": 1000, "min": 60000, "m": 60000, "h": 3600000, "d": 86400000}
_KEYS = {"name", "when", "target", "delay", "off_delay", "value", "off_value", "initial", "enabled"}


def duration_ms(v, what):
    """延遲:毫秒數字、`500ms` / `0.5s` / `2min` / `1.5h`,或 IEC `T#1s500ms`。"""
    if isinstance(v, bool):
        raise STError(f"{what} must be a duration, got {v!r}")
    if isinstance(v, (int, float)):
        ms = v
    elif isinstance(v, str):
        m = _DUR.match(v)
        if m:
            ms = float(m[1]) * _UNIT[m[2].lower()]
        else:
            try:
                ms = time_literal(v)
            except STError:
                raise STError(f"{what}: {v!r} is not a duration (e.g. 500, \"500ms\", \"2s\", \"T#1s500ms\")")
    else:
        raise STError(f"{what} must be a duration, got {v!r}")
    if not math.isfinite(ms) or ms < 0:
        raise STError(f"{what} must be >= 0, got {v!r}")
    return int(round(ms))


def _same(a, b):
    if isinstance(a, float) or isinstance(b, float):
        if isinstance(a, bool) or isinstance(b, bool):
            return a is b
        return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)
    return a == b and isinstance(a, bool) == isinstance(b, bool)


class _Rule:
    __slots__ = ("name", "when", "ast", "target", "delay", "off_delay", "value", "off_value", "initial",
                 "enabled", "out", "since", "fires")


class FeedbackModel:
    def __init__(self, plc, rules, where="feedback", analog=None):
        """analog:{變數小寫: analog.Channel}(情境 / 機架的類比通道);value / off_value 可寫 {"eng": 50}、"wire_break"。"""
        if rules is None:
            rules = []
        if not isinstance(rules, list):
            raise STError(f"{where} must be a list of rules")
        self.plc = plc
        self.rules = []
        seen, targets = set(), {}
        for k, r in enumerate(rules):
            if not isinstance(r, dict):
                raise STError(f"{where} rule #{k + 1} must be an object")
            label = r.get("name") or f"#{k + 1}"
            bad = sorted(set(r) - _KEYS)
            if bad:
                raise STError(f"{where} rule {label!r}: unknown field(s) {', '.join(bad)} "
                              f"(allowed: {', '.join(sorted(_KEYS))})")
            x = _Rule()
            for key in ("when", "target"):
                if not isinstance(r.get(key), str) or not r[key].strip():
                    raise STError(f"{where} rule {label!r} needs a '{key}' string")
            x.when, x.target = r["when"].strip(), r["target"].strip()
            x.name = str(r.get("name") or f"{x.target} ← {x.when}")
            if x.name in seen:
                raise STError(f"{where}: duplicate rule name {x.name!r}")
            seen.add(x.name)
            try:
                p = Parser(x.when)
                x.ast = p.expr()
                if p.peek()[0] != "eof":
                    raise STError(f"unexpected {p.peek()[1]!r}")
            except STError as e:
                raise STError(f"{where} rule {x.name!r}: when: {e}")
            self._check_target(x.target, x.name, where)
            key = re.sub(r"\s+", "", x.target.lower())
            if key in targets:
                raise STError(f"{where}: {x.target} is driven by two rules ({targets[key]!r} and {x.name!r})")
            targets[key] = x.name
            x.delay = duration_ms(r.get("delay", 0), f"{where} rule {x.name!r}: delay")
            x.off_delay = duration_ms(r.get("off_delay", 0), f"{where} rule {x.name!r}: off_delay")
            ch = (analog or {}).get(key)
            x.value, x.off_value = (self._value(v, ch, f"{where} rule {x.name!r}: {k}", x.target, plc.types.get(key.split("[")[0]))
                                    for k, v in (("value", r.get("value", True)), ("off_value", r.get("off_value", False))))
            cur = plc.get(x.target)
            if not isinstance(cur, bool) and ("value" not in r or "off_value" not in r):
                raise STError(f"{where} rule {x.name!r}: {x.target} is not BOOL; give both 'value' and 'off_value'")
            x.initial = r.get("initial")
            if x.initial is not None and not isinstance(x.initial, bool):
                raise STError(f"{where} rule {x.name!r}: initial must be true or false")
            en = r.get("enabled", True)
            if not isinstance(en, bool):
                raise STError(f"{where} rule {x.name!r}: enabled must be true or false")
            x.enabled, x.out, x.since, x.fires = en, None, None, 0
            self.rules.append(x)
        self._by_name = {x.name: x for x in self.rules}

    @staticmethod
    def _value(v, ch, what, target, typ):
        """value / off_value:類比通道接受與情境 set 相同的寫法(換算成原始值);其他變數只接受單一值。"""
        if ch is not None and not isinstance(v, bool):
            from .analog import raw_for, value_raw
            return raw_for(value_raw(ch, v, what), typ)
        if isinstance(v, dict):
            raise STError(f"{what}: {v!r} is an engineering value, but {target} has no analog range "
                          "(give the raw number, or define the range in the scenario's \"analog\")")
        if v is None or isinstance(v, (list, tuple)):
            raise STError(f"{what}: must be TRUE / FALSE, a number or a text, got {v!r}")
        return v

    def _check_target(self, target, name, where):
        plc = self.plc
        try:
            plc.get(target)
        except (STError, KeyError):
            raise STError(f"{where} rule {name!r}: unknown target variable {target}")
        fbm = plc.member_info(target)
        sec = fbm[1] if fbm else plc.section.get(re.sub(r"\[[^\]]*\]", "", target.lower()).split(".")[0])
        if sec == "output":
            raise STError(f"{where} rule {name!r}: {target} is an output of the program; "
                          "feedback must drive an input (the device's sensor / signal)")
        if (plc.meta.get(target.lower().split("[")[0].split(".")[0]) or {}).get("const"):
            raise STError(f"{where} rule {name!r}: {target} is CONSTANT")

    def __bool__(self):
        return bool(self.rules)

    # -- 狀態
    def _eval(self, x):
        try:
            v = self.plc.eval(x.ast)
        except (STError, KeyError) as e:
            raise STError(f"feedback rule {x.name!r}: when: {e}")
        if not isinstance(v, bool):
            raise STError(f"feedback rule {x.name!r}: when is not BOOL (got {v!r})")
        return v

    def _write(self, x):
        try:
            self.plc.set_input(x.target, x.value if x.out else x.off_value)
        except STError as e:
            raise STError(f"feedback rule {x.name!r}: {e}")

    def start(self):
        """開始時的穩態:initial 或以初始狀態求值 when,立即寫入目標(第一個掃描週期就讀到)。"""
        for x in self.rules:
            if x.enabled:
                c = self._eval(x)
                x.out = x.initial if x.initial is not None else c
                x.since = self.plc.time_ms if c != x.out else None  # initial 與條件不同:設備從時間 0 開始動作
                self._write(x)
        return self

    def apply(self):
        """PLC 重新啟動後把啟用中規則的目前回授值寫回目標(設備狀態不受 PLC 斷電影響)。"""
        for x in self.rules:
            if x.enabled and x.out is not None:
                self._write(x)

    def driven(self, name):
        """name 被哪條啟用中的規則驅動(情境 set / UI 強制前檢查);沒有傳回 None。"""
        key = re.sub(r"\s+", "", str(name).lower())
        for x in self.rules:
            if x.enabled and re.sub(r"\s+", "", x.target.lower()) == key:
                return x.name
        return None

    def driven_targets(self):
        return {x.target: x.name for x in self.rules if x.enabled}

    def toggle(self, changes, where="feedback"):
        """{"規則名稱": true/false}:啟用 / 停用。重新啟用時以目標目前的值為起點(等於 value 視為 TRUE)。"""
        if not isinstance(changes, dict):
            raise STError(f"{where} must map rule names to true/false")
        for name, on in changes.items():
            x = self._by_name.get(name)
            if x is None:
                raise STError(f"{where}: unknown feedback rule {name!r} (rules: {', '.join(self._by_name) or 'none'})")
            if not isinstance(on, bool):
                raise STError(f"{where}: {name!r} must be true or false")
            if on and not x.enabled:
                x.out, x.since = _same(self.plc.get(x.target), x.value), None
            x.enabled = on

    def after_scan(self):
        """掃描週期結束後:求值所有啟用中的規則,延遲到期的同時寫入目標。傳回這次改變的規則數。"""
        t = self.plc.time_ms
        due = []
        for x in self.rules:
            if not x.enabled:
                continue
            c = self._eval(x)
            if c == x.out:
                x.since = None
                continue
            if x.since is None:
                x.since = t
            if t - x.since >= (x.delay if c else x.off_delay):
                due.append((x, c))
        for x, c in due:
            x.out, x.since = c, None
            x.fires += 1
            self._write(x)
        return len(due)

    def quiet(self):
        """不必逐週期處理的最大週期數(E6 快轉上限):到下一個回授到期之前。沒有計時中的規則傳回 None(不限)。"""
        k = None
        scan = self.plc.scan_ms
        t = self.plc.time_ms
        for x in self.rules:
            if x.enabled and x.since is not None:
                rem = (x.delay if not x.out else x.off_delay) - (t - x.since)
                n = max(0, math.ceil(rem / scan) - 1)  # 第 ceil(rem/scan) 個週期結束時到期,之前的都可跳過
                k = n if k is None else min(k, n)
        return k

    def limit(self, max_skip):
        q = self.quiet()
        return max_skip if q is None else min(max_skip, q)

    def summary(self):
        return [{"name": x.name, "when": x.when, "target": x.target, "delay": x.delay, "off_delay": x.off_delay,
                 "enabled": x.enabled, "state": x.out, "fires": x.fires} for x in self.rules]


def rules_of(spec):
    """情境 / API payload 的回授規則:list,或含 "feedback" 的情境物件。"""
    if spec is None:
        return []
    if isinstance(spec, dict):
        return spec.get("feedback") or []
    return spec
