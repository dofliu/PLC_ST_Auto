"""E11 H2:機架組態與位址配置、點位表交叉檢查(Siemens S7-1200;型錄見 `hwcatalog.py`)。

組態 JSON(範例 `examples/rack/s7_1200_demo.json`):

    {"catalog": "s7_1200", "cpu": "CPU 1214C DC/DC/DC", "sb": null,
     "slots": {"2": "SM 1221 DI16", "3": "SM 1222 DQ16", "4": "SM 1231 AI4", "5": "SM 1232 AQ2"}}

型號寫法同 `plc-st hw show`(代號、名稱或訂貨號)。TIA Portal 的裝置組態可以改模組的起始位址(也可能依加入順序配置,
見實機驗證 HV-S11),所以每個位置也可寫成 `{"model": "SM 1231 AI4", "start": {"AI": 96}}`(起始位元組,或 `"%IW96"`)。

    rack = build(config)                  # 結構錯誤(不是物件、未知欄位、CPU 不存在)丟 STError;其餘問題收在 rack.issues
    rack.channels                         # 每個通道:位置、模組、種類、序號、位址(%I8.0 / %IW96)
    check_points(rack, points)            # 點位(點位表列或 AT 宣告)→ 問題清單(訊息前綴由呼叫端加 `hw:`)
    assign(rack, csv_text)                # 沒有位址的 BOOL 輸入 / 輸出依序配置到空的 DI / DQ 通道

位址以 S7 位元組定址比對(`%IW64` = 位元組 64–65);點位表若用 IEC word 編號(`%IW32` = 位元組 64–65)傳
`addressing="iec"`。只做 S7-1200(其他廠牌沒有型錄,維持文字說明);數字來自 H1 型錄,全部待實機。
"""
import csv
import io
import json
import math
import re

from .hwcatalog import AREA, KINDS, TYPE_LABEL, _table, io_bytes, load
from .lexer import STError
from .memory import _BITS
from .parser import parse_addr

CONFIG_KEYS = ("catalog", "name", "note", "cpu", "sb", "slots", "ranges")
SPEC_KEYS = ("model", "start", "note")
RANGE_KEYS = ("range", "eng", "unit", "note")
RANGE_EXAMPLE = '{"4:AI.0": {"range": "4-20mA", "eng": [0, 100], "unit": "%"}}'
BIT_STRING = {"BYTE", "WORD", "DWORD", "LWORD"}
ADDRESSING = ("s7", "iec")
EXAMPLE = '{"cpu": "CPU 1214C DC/DC/DC", "slots": {"2": "SM 1221 DI16", "3": "SM 1222 DQ16"}}'

# 點位檢查的訊息(英文給 checker / LLM 修正迴圈,中文給點位表預覽與 plc-st hw check)
_T = {
    "no-module": ("{p} at {addr}: no module of the rack uses this address ({area} area in use: {ranges}) — {effect}",
                  "{p} 的 {addr} 不在機架任何模組上(%{area} 區已配置:{ranges}):{effect}"),
    "no-channel": ("{p} at {addr}: channel does not exist — {where} has only {n} {kind} channels ({span})",
                   "{p} 的 {addr} 通道不存在:{where} 的 {kind} 只有 {n} 點({span})"),
    "bit-on-analog": ("{p} at {addr}: this byte belongs to analog channel {ch} of {where} ({chaddr}, 16-bit raw value) "
                      "— read the channel as INT at {chaddr}",
                      "{p} 的 {addr} 落在 {where} 的類比通道 {ch}({chaddr},16 位元原始值)上:類比通道請以 INT 讀取 {chaddr}"),
    "number-on-digital": ("{p} ({type}) at {addr}: these are digital channels of {where} ({span}), not an analog channel",
                          "{p}({type})的 {addr} 是 {where} 的數位通道({span}),不是類比通道"),
    "analog-access": ("{p} at {addr}: does not match the analog channels of {where} — each channel is one 16-bit word "
                      "({chs}); read it as INT at {suggest}",
                      "{p} 的 {addr} 與 {where} 的類比通道對不齊:每個類比通道是一個 16 位元字({chs}),請以 INT 讀取 {suggest}"),
    "analog-type": ("{p} at {addr}: analog raw values are signed INT (rated 0…27648 or ±27648, undershoot is negative) — "
                    "as {type} negative values become large positive numbers; declare it INT",
                    "{p} 的 {addr} 是類比通道:原始值為有號 INT(額定 0…27648 或 ±27648,下衝為負值),"
                    "宣告為 {type} 時負值會變成很大的正數,建議改為 INT"),
    "type-size": ("{p}: type {type} ({tb} bit) does not fit address {addr} ({ab} bit)",
                  "{p} 的型別 {type}({tb} 位元)與位址 {addr}({ab} 位元)大小不符"),
    "type-place": ("{p}: type {type} cannot be placed at I/O address {addr}",
                   "{p} 的型別 {type} 不能放在 I/O 位址 {addr}"),
    "duplicate": ("{p} at {addr}: same channel as {other}", "{p} 的 {addr} 與 {other} 接在同一個通道"),
    "partial": ("{p} at {addr}: bytes {bytes} are not on any module", "{p} 的 {addr} 有部分位元組({bytes})不在任何模組上"),
    "count": ("the point table has {n} digital {dir} points (BOOL) but the rack has only {m} {kind} channels ({detail})",
              "點位表有 {n} 個數位{dir}點(BOOL),機架只有 {m} 個 {kind} 通道({detail})"),
}
_EFFECT = {"I": ("the input never changes on the real PLC", "實機上這個輸入永遠不會變化"),
           "Q": ("the output drives no terminal on the real PLC", "實機上這個輸出不會接到任何端子")}
_DIR = {"DI": ("input", "輸入"), "DQ": ("output", "輸出")}
_MORE = (" (and {k} more element(s) of array {g})", "(陣列 {g} 另有 {k} 個元素同樣情況)")


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _L(lang):
    return 0 if lang == "en" else 1


# ---------------------------------------------------------------- 組態 → 機架
def _spec(spec, what):
    """組態中的一個位置:"型號" 或 {"model": "型號", "start": …}。回傳 (型號, start 原始值或 None)。"""
    if isinstance(spec, str):
        return spec, None
    if isinstance(spec, dict):
        bad = [k for k in spec if k not in SPEC_KEYS]
        if bad:
            raise STError(f"{what}:未知欄位 {', '.join(map(repr, bad))}(可用:{', '.join(SPEC_KEYS)})")
        if not isinstance(spec.get("model"), str) or not spec["model"].strip():
            raise STError(f"{what}:缺少 model(型號、名稱或訂貨號)")
        return spec["model"], spec.get("start")
    raise STError(f'{what}:必須是型號字串或 {{"model": …, "start": …}},實際 {spec!r}')


def _model_text(spec):
    """組態位置的型號文字(畫被拒絕的模組用);格式不對時回傳 None。"""
    if isinstance(spec, str):
        return spec.strip() or None
    if isinstance(spec, dict) and isinstance(spec.get("model"), str):
        return spec["model"].strip() or None
    return None


def _example_start(kind):
    area, cls = AREA[kind]
    return f'"{kind}": 8 或 "%{area}8.0"' if cls == "digital" else f'"{kind}": 96 或 "%{area}W96"'


def _starts(entry, start, what, pi):
    """start 覆蓋值 → {種類: 起始位元組}(S7 位元組定址);不合法丟 STError。"""
    if start is None:
        return {}
    kinds = [k for k in KINDS if entry["io"].get(k)]
    if not isinstance(start, dict):
        if len(kinds) != 1:
            raise STError(f"{what}:{entry['id']} 有 {'、'.join(kinds)},start 請分別指定,例:"
                          f"{{{', '.join(_example_start(k) for k in kinds)}}}")
        start = {kinds[0]: start}
    out = {}
    for k, v in start.items():
        ku = str(k).strip().upper()
        if ku not in kinds:
            raise STError(f"{what}:{entry['id']} 沒有 {k}(有:{'、'.join(kinds)})")
        area, cls = AREA[ku]
        if isinstance(v, str):
            a = parse_addr(v.strip())
            if a is None or a["area"] != area or (a["size"] == "X" and a["bit"]):
                raise STError(f"{what}:{ku} 起始位址 {v!r} 不合法(%{area} 區、從位元組開頭,例:{_example_start(ku)})")
            b = a["index"]
        elif _int(v) and v >= 0:
            b = v
        else:
            raise STError(f"{what}:{ku} 起始位址 {v!r} 必須是位元組編號或位址字串(例:{_example_start(ku)})")
        if cls == "analog" and b % 2:
            raise STError(f"{what}:{ku} 起始位元組 {b} 必須是偶數(類比通道以字為單位)")
        n = io_bytes(ku, entry["io"][ku])
        if b + n > pi:
            raise STError(f"{what}:{ku} 位址 {b}…{b + n - 1} 超出程序映像區 {pi} 位元組")
        out[ku] = b
    return out


def _slot_no(key, cat):
    try:
        s = int(str(key).strip())
    except ValueError:
        raise STError(f"插槽 {key!r} 必須是數字 {cat.slots[0]}–{cat.slots[-1]}") from None
    if s not in cat.slots:
        raise STError(f"插槽 {s} 不存在:擴充模組裝在 CPU 右側的插槽 {cat.slots[0]}–{cat.slots[-1]}"
                      + ("(插槽 1 是 CPU)" if s == 1 else ""))
    return s


def _row(place, label, entry, kind, start, basis):
    n = entry["io"][kind]
    area, cls = AREA[kind]
    if cls == "digital":
        last = start * 8 + n - 1
        first_s, last_s = f"%{area}{start}.0", f"%{area}{last // 8}.{last % 8}"
    else:
        first_s, last_s = f"%{area}W{start}", f"%{area}W{start + 2 * (n - 1)}"
    return {"place": place, "label": label, "module": entry["id"], "kind": kind, "count": n, "area": area,
            "cls": cls, "start": start, "bytes": io_bytes(kind, n), "first": first_s, "last": last_s, "basis": basis}


def where(row, lang="zh"):
    """`CPU 1214C DC/DC/DC 內建`、`訊號板 SB 1232 AQ1`、`插槽 2 SM 1221 DI16`(英文:onboard / signal board / slot)。"""
    p, m = row["place"], row["module"]
    if lang == "en":
        return f"{m} onboard" if p == "cpu" else f"signal board {m}" if p == "sb" else f"slot {p} {m}"
    return f"{m} 內建" if p == "cpu" else f"訊號板 {m}" if p == "sb" else f"插槽 {p} {m}"


def span(row, addressing="s7"):
    a, b = _disp(row["first"], addressing), _disp(row["last"], addressing)
    return a if row["count"] == 1 else f"{a}–{b}"


def _disp(addr, addressing):
    """S7 位址 → 顯示用位址(addressing="iec" 時換成 IEC word 編號 %IW32 / %IX0.0)。"""
    if addressing != "iec":
        return addr
    from .tagexport import convert_addr
    return convert_addr(addr, "s7", "iec") or addr


class Rack:
    """展開後的機架:places(位置 → 模組與每種 I/O 的位址列)、channels(每個通道)、issues(組態問題)。"""

    def __init__(self, cat, config):
        self.cat = cat
        self.config = config
        self.name = config.get("name") or ""
        self.cpu = None
        self.places = []
        self.rejected = []  # 組態中有寫、但因錯誤沒有裝上的 SB / 插槽(H3 畫成紅色虛線框):{"place", "model", "msg"}
        self.issues = []
        self.channels = []
        self.bus = {}
        self.totals = {}
        self.ranges = {}  # E11 H4:類比通道 id → 量程(_range_view)
        self._bit, self._word, self._byte = {}, {}, {}

    def _issue(self, sev, msg, places=()):
        """places:問題所在的位置("cpu" / "sb" / 插槽號;H3 機架視圖把該模組的 DIAG 燈標紅、空插槽畫出提示),
        全機架的問題(5 V 匯流排)為空清單。"""
        self.issues.append({"severity": sev, "msg": tidy(msg), "places": list(places)})

    def _add(self, place, entry, starts):
        pos = self.cat.positions[place]
        rows = []
        for kind in KINDS:
            if not entry["io"].get(kind):
                continue
            cls = AREA[kind][1]
            start, basis = (starts[kind], "自訂") if kind in starts else (pos[cls], pos["basis"][cls])
            rows.append(_row(place, pos["label"], entry, kind, start, basis))
        self.places.append({"place": place, "label": pos["label"], "module": entry["id"], "name": entry["name"],
                            "order_no": entry["order_no"], "type": entry["type"], "bus_ma": entry["bus_ma"],
                            "rows": rows})

    @property
    def rows(self):
        return [r for pl in self.places for r in pl["rows"]]

    def _finish(self):
        owner = {}
        for r in self.rows:
            clash = {}
            for b in range(r["start"], r["start"] + r["bytes"]):
                o = owner.get((r["area"], b))
                if o is None:
                    owner[(r["area"], b)] = r
                else:
                    clash.setdefault(id(o), (o, []))[1].append(b)
            for o, bs in clash.values():
                share = f"%{r['area']}B{bs[0]}" + (f"–%{r['area']}B{bs[-1]}" if len(bs) > 1 else "")
                self._issue("error", f"位址重疊:{where(r)} 的 {r['kind']} {span(r)} 與 {where(o)} 的 {o['kind']} {span(o)} "
                                     f"共用 {share}(TIA Portal 不允許;請改其中一個的起始位址,組態檔用 start 同步)",
                            [o["place"], r["place"]] if o["place"] != r["place"] else [r["place"]])
        self._byte = owner
        for r in self.rows:
            for i in range(r["count"]):
                if r["cls"] == "digital":
                    b, bit = r["start"] + i // 8, i % 8
                    addr = f"%{r['area']}{b}.{bit}"
                else:
                    b, bit = r["start"] + 2 * i, None
                    addr = f"%{r['area']}W{b}"
                ch = {"id": f"{r['place']}:{r['kind']}.{i}", "place": r["place"], "label": r["label"], "module": r["module"],
                      "kind": r["kind"], "index": i, "address": addr, "area": r["area"], "byte": b, "bit": bit}
                self.channels.append(ch)
                if owner.get((r["area"], b)) is r:
                    if bit is None:
                        self._word[(r["area"], b)] = ch
                    else:
                        self._bit[(r["area"], b, bit)] = ch
        used = sum(pl["bus_ma"] for pl in self.places if pl["type"] != "cpu")
        self.bus = {"used_ma": used, "available_ma": self.cpu["bus_ma"]}
        if used > self.cpu["bus_ma"]:
            self._issue("error", f"5 V 背板匯流排耗電 {used} mA 超過 {self.cpu['id']} 可供的 {self.cpu['bus_ma']} mA"
                                 "(減少擴充模組;S7-1200 的 5 V 匯流排只由 CPU 供電)")
        self.totals = {k: sum(r["count"] for r in self.rows if r["kind"] == k) for k in KINDS}

    # ------------------------------------------------------------ 查詢
    def row_at(self, area, byte):
        return self._byte.get((area, byte))

    def summary(self):
        """JSON 摘要(CLI --json、Web API、H3 機架視圖共用)。"""
        return {"catalog": self.cat.name, "title": self.cat.title, "profile": self.cat.profile, "name": self.name,
                "cpu": self.cpu["id"], "places": self.places, "rejected": self.rejected, "slots": self.cat.cpu_slots(self.cpu),
                "totals": self.totals, "bus": self.bus,
                "issues": self.issues, "errors": sum(i["severity"] == "error" for i in self.issues),
                "verified": self.cat.data["verified"], "source": self.cat.source_line()}


def build(config, cat=None):
    """組態(dict 或 JSON 文字)→ Rack。CPU 缺少 / 不存在、組態不是物件、未知欄位丟 STError;
    SB / 插槽的問題(型號不存在、種類不對、插槽超出 CPU 可接數、位址重疊、匯流排電流)收在 rack.issues。"""
    if isinstance(config, (str, bytes)):
        try:
            config = json.loads(config)
        except ValueError as e:
            raise STError(f"機架組態不是合法的 JSON:{e}") from None
    if not isinstance(config, dict):
        raise STError(f"機架組態必須是 JSON 物件,例:{EXAMPLE}")
    bad = [k for k in config if k not in CONFIG_KEYS]
    if bad:
        raise STError(f"機架組態有未知欄位 {', '.join(map(repr, bad))}(可用:{', '.join(CONFIG_KEYS)})")
    cat = cat or load(config.get("catalog") or "s7_1200")
    pi = cat.data["process_image_bytes"]
    rack = Rack(cat, config)
    if not config.get("cpu"):
        raise STError(f"機架組態缺少 cpu,例:{EXAMPLE}")
    model, start = _spec(config["cpu"], "cpu")
    cpu = cat.find(model)
    if cpu["type"] != "cpu":
        raise STError(tidy(f"cpu:{cpu['id']} 是 {TYPE_LABEL[cpu['type']]},不是 CPU(例:CPU 1214C DC/DC/DC)"))
    rack.cpu = cpu
    rack._add("cpu", cpu, _starts(cpu, start, "cpu", pi))

    sb = config.get("sb")
    if sb:
        try:
            model, start = _spec(sb, "sb")
            e = cat.find(model)
            if e["type"] != "sb":
                raise STError(f"{e['id']} 是 {TYPE_LABEL[e['type']]},sb 只能填訊號板(例:SB 1232 AQ1)")
            if cpu["max_sb"] < 1:
                raise STError(f"{cpu['id']} 不能裝訊號板")
            rack._add("sb", e, _starts(e, start, "sb", pi))
        except STError as ex:
            rack._issue("error", f"sb:{ex}" if not str(ex).startswith("sb") else str(ex), ["sb"])
            rack.rejected.append({"place": "sb", "model": _model_text(sb), "msg": rack.issues[-1]["msg"]})

    slots = config.get("slots") or {}
    if not isinstance(slots, dict):
        raise STError(f"slots 必須是物件(插槽號 → 型號),例:{EXAMPLE}")
    allowed = cat.cpu_slots(cpu)
    used = []

    def order(k):
        try:
            return (0, int(str(k).strip()))
        except ValueError:
            return (1, str(k))

    for key in sorted(slots, key=order):
        what = f"插槽 {str(key).strip()}"
        slot = None
        try:
            slot = _slot_no(key, cat)
            if slot in used:
                raise STError(f"{what} 重複")
            model, start = _spec(slots[key], what)
            e = cat.find(model)
            if e["type"] != "sm":
                raise STError(f"{what}:{e['id']} 是 {TYPE_LABEL[e['type']]},插槽只能放擴充模組 SM"
                              "(訊號板寫在 sb、CPU 寫在 cpu)")
            if slot not in allowed:
                raise STError(f"{what}:{cpu['id']} 不能接擴充模組(SM)" if not allowed else
                              f"{what}:{cpu['id']} 最多接 {cpu['max_sm']} 個擴充模組(插槽 {allowed[0]}–{allowed[-1]})")
            used.append(slot)
            rack._add(slot, e, _starts(e, start, what, pi))
        except STError as ex:
            msg = str(ex)
            rack._issue("error", msg if msg.startswith("插槽") else f"{what}:{msg}", [slot] if slot is not None else [])
            if slot is not None and slot not in used:
                rack.rejected.append({"place": slot, "model": _model_text(slots[key]), "msg": rack.issues[-1]["msg"]})
    gaps = [s for s in range(cat.slots[0], max(used)) if s not in used] if used else []
    if gaps:
        rack._issue("warning", f"插槽 {'、'.join(map(str, gaps))} 空著:S7-1200 擴充模組以匯流排連接器一個接一個裝在 CPU 右側,"
                               "實體上不能跳過插槽;請確認 TIA Portal 裝置組態與實際排列相同(待實機)", gaps)
    rack.places.sort(key=lambda pl: (0, 0) if pl["place"] == "cpu" else (1, 0) if pl["place"] == "sb" else (2, pl["place"]))
    rack._finish()
    _apply_ranges(rack, config.get("ranges"))
    return rack


def as_rack(x):
    """Rack、dict 或 JSON 文字 → Rack。"""
    return x if isinstance(x, Rack) else build(x)


# ---------------------------------------------------------------- 類比量程與工程值(E11 H4)
# 組態 "ranges":{通道: 量程}。通道寫 `4:AI.0`、`cpu:AI.1`、`sb:AQ.0`(= H3 通道 id)或 S7 位址 `%IW128`;量程寫型錄名稱
# 字串("4-20mA")或 {"range", "eng": [下限, 上限], "unit", "note"}(都可省略:量程用模組預設 = 型錄第一個,工程值範圍與
# 單位預設為訊號本身(4…20 mA))。工程值對應「額定」原始值範圍(0…27648 或 ±27648)的線性換算,上衝 / 下衝照比例延伸。
# 型錄有 range_group 的類比輸入(SM 1231 AI4:通道 0–1、2–3 一組)同一組只能選一種量程:只寫其中一個時另一個跟著用。
# 原始值狀態(raw_state):ok / over(上衝)/ under(下衝)/ overflow(上溢)/ underflow(下溢)/ wire_break(4–20 mA 輸入
# 低於下衝下限 = 斷線)/ clamp(4–20 mA 輸出低於 0 mA 的部分限制為 0 mA)/ invalid(量程沒有負值)。數字依 H1 型錄,待實機。
STATES = {
    "ok": ("額定範圍", ""),
    "over": ("上衝範圍:超出額定、仍可量測 / 輸出", "warn"),
    "under": ("下衝範圍:低於額定、仍可量測 / 輸出", "warn"),
    "overflow": ("上溢:超出量測範圍(模組診斷錯誤;輸出則改為 STOP 模式的替代值)", "error"),
    "underflow": ("下溢:低於量測範圍(模組診斷錯誤;輸出則改為 STOP 模式的替代值)", "error"),
    "wire_break": ("斷線:4–20 mA 輸入低於下衝下限(約 1.185 mA 以下 = 線路開路)", "error"),
    "clamp": ("超出可輸出範圍:4–20 mA 輸出低於 0 mA 的部分限制為 0 mA", "warn"),
    "invalid": ("這個量程沒有負值:實機不會出現(輸出為手冊未定義)", "error"),
}
_ENG_TEXT = re.compile(r"^\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)\s*([^\d\s#.:,;=\[\]()'\"][^#:;=\[\]()'\"]*?)\s*$")
_UNIT = re.compile(r"(?:[^\d\s#.:,;=\[\]()'\"+-][^#:;=\[\]()'\"]*)?")
_CH_KEY = re.compile(r"^\s*(cpu|sb|\d+)\s*:\s*(AI|AQ|DI|DQ)\s*\.?\s*(\d+)\s*$", re.I)


def _rng_norm(s):
    s = str(s).strip().replace("–", "-").replace("—", "-").replace("~", "-").replace("～", "-").replace("…", "-")
    s = s.replace("+/-", "±").replace("+-", "±")
    return re.sub(r"\s+", "", re.sub(r"\.\.+", "-", s)).upper()


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float("inf")


def _range_channel(rack, key):
    """組態 ranges 的鍵 → 通道(找不到回傳 None)。"""
    k = str(key).strip()
    m = _CH_KEY.match(k)
    if m:
        place = m.group(1).lower()
        cid = f"{place if place in ('cpu', 'sb') else int(place)}:{m.group(2).upper()}.{int(m.group(3))}"
        return next((c for c in rack.channels if c["id"] == cid), None)
    r = _resolve(k, "s7") if k.startswith("%") else None
    if r is None or r[0] not in ("I", "Q"):
        return None
    if r[2] == 0:
        return rack._bit.get((r[0], r[1], r[3]))
    return rack._word.get((r[0], r[1])) if r[2] == 2 else None


def _range_view(cat, kind, name, source, choices, spec):
    r = cat.ranges[{"AI": "in", "AQ": "out"}[kind]][name]
    eng = list(spec.get("eng") or r["eng"])
    unit = spec["unit"] if spec.get("unit") is not None else ("" if spec.get("eng") else r["unit"])
    return {"name": name, "source": source, "choices": choices, "dir": "in" if kind == "AI" else "out",
            "signal": r["signal"], "sig_unit": r["unit"], "raw": list(r["raw"]), "sig": list(r["eng"]),
            "eng": eng, "unit": unit, "over": r["over"]["max"], "under": r["under"]["min"] if r["under"] else None,
            "overflow": r["overflow"][0], "underflow": r["underflow"][1] if r["underflow"] else None,
            "wire_break": r.get("wire_break_below") if kind == "AI" else None,
            "note": spec.get("note") or r.get("note") or "", "ref": r["ref"]}


def _apply_ranges(rack, spec):
    """組態 ranges → 每個類比通道的 channel["range"](見 _range_view);設定問題收進 rack.issues(error)。"""
    if spec is None:
        spec = {}
    if not isinstance(spec, dict):
        raise STError(f"ranges 必須是物件(通道 → 量程),例:{RANGE_EXAMPLE}")
    analog = [c for c in rack.channels if c["kind"] in ("AI", "AQ")]
    entries = {}
    for c in analog:
        entries.setdefault(c["module"], rack.cat.find(c["module"]))
    chosen = {}
    for key, val in spec.items():
        what = f"ranges「{key}」"
        ch = _range_channel(rack, key)
        m = _CH_KEY.match(str(key))
        if ch is None and m and any(str(r["place"]) == m.group(1).lower() for r in rack.rejected):
            continue  # 模組沒有裝上(插槽 / SB 錯誤已列出),它的量程設定不另外報錯
        if ch is None:
            have = "、".join(c["id"] for c in analog[:6]) + ("…" if len(analog) > 6 else "")
            rack._issue("error", f"{what}:機架上沒有這個通道(寫法 4:AI.0、cpu:AI.1、sb:AQ.0 或位址 %IW96"
                                 + (f";類比通道:{have})" if analog else ";機架上沒有類比通道)"))
            continue
        if ch["kind"] not in ("AI", "AQ"):
            rack._issue("error", f"{what}:{ch['id']}({ch['address']})是數位通道,量程只用於類比通道 AI / AQ", [ch["place"]])
            continue
        if ch["id"] in chosen:
            rack._issue("error", f"{what}:通道 {ch['id']}({ch['address']})重複設定", [ch["place"]])
            continue
        if isinstance(val, str):
            val = {"range": val}
        if not isinstance(val, dict):
            rack._issue("error", f"{what}:必須是量程名稱或物件,例:{RANGE_EXAMPLE}", [ch["place"]])
            continue
        bad = [k for k in val if k not in RANGE_KEYS]
        choices = list(entries[ch["module"]].get("ranges", {}).get(ch["kind"], []))
        probs = []
        if bad:
            probs.append(f"未知欄位 {', '.join(map(repr, bad))}(可用:{', '.join(RANGE_KEYS)})")
        name = None
        if val.get("range") is not None:
            name = next((n for n in choices if _rng_norm(n) == _rng_norm(val["range"])), None)
            if name is None:
                probs.append(f"{ch['module']} 的 {ch['kind']} 不支援量程 {val['range']!r}(可選:{'、'.join(choices)})")
        eng = val.get("eng")
        if eng is not None and not (isinstance(eng, list) and len(eng) == 2 and all(_num(x) for x in eng) and eng[0] != eng[1]):
            probs.append(f"eng 必須是 [下限, 上限] 兩個不同的數字(對應額定範圍),實際 {eng!r}")
        unit = val.get("unit")
        if unit is not None and not (isinstance(unit, str) and len(unit.strip()) <= 12 and _UNIT.fullmatch(unit.strip())):
            probs.append(f"unit 必須是 12 字以內的單位文字(例 %、°C、bar、m3/h;不以數字開頭,不含 # : ; = 括號或引號),實際 {unit!r}")
        if probs:
            rack._issue("error", f"{what}({ch['address']}):" + ";".join(probs), [ch["place"]])
            continue
        chosen[ch["id"]] = {"name": name, "eng": eng, "unit": unit.strip() if isinstance(unit, str) else None,
                            "note": val.get("note") if isinstance(val.get("note"), str) else None}
    for c in analog:
        e = entries[c["module"]]
        choices = list(e.get("ranges", {}).get(c["kind"], []))
        if not choices:  # 型錄每個類比通道都有量程(H1 validate),保險起見
            continue
        mine = chosen.get(c["id"], {})
        name, source = mine.get("name"), "組態"
        g = e.get("range_group") if c["kind"] == "AI" else None
        if g:
            mates = [x for x in analog if x["place"] == c["place"] and x["kind"] == c["kind"] and x["index"] // g == c["index"] // g]
            named = [(x, chosen[x["id"]]["name"]) for x in mates if chosen.get(x["id"], {}).get("name")]
            if len({n for _, n in named}) > 1 and named[0][0] is c:
                lo = c["index"] // g * g
                rack._issue("error", f"{where(c)} 的類比輸入以 {g} 個通道為一組設定量程(通道 {lo}–{lo + g - 1}):"
                                     + "、".join(f"{x['kind']}.{x['index']} = {n}" for x, n in named)
                                     + " 不能不同(TIA Portal 同一組只能選一種量程)", [c["place"]])
            if name is None and named:
                name, source = named[0][1], "同組"
        if name is None:
            name, source = choices[0], "預設"
        c["range"] = _range_view(rack.cat, c["kind"], name, source, choices,
                                 {k: v for k, v in mine.items() if k in ("eng", "unit", "note") and v is not None})
    rack.ranges = {c["id"]: c["range"] for c in analog if c.get("range")}


def to_eng(rg, raw, sig=False):
    """原始值 → 工程值(sig=True:訊號值 mA / V);額定範圍線性換算,上衝 / 下衝照比例延伸。"""
    (r0, r1), (e0, e1) = rg["raw"], rg["sig" if sig else "eng"]
    return e0 + (raw - r0) * (e1 - e0) / (r1 - r0)


def from_eng(rg, x, sig=False):
    """工程值(或訊號值)→ 原始值(浮點,未取整)。"""
    (r0, r1), (e0, e1) = rg["raw"], rg["sig" if sig else "eng"]
    return r0 + (x - e0) * (r1 - r0) / (e1 - e0)


def to_raw(rg, x, sig=False):
    """工程值(或訊號值)→ 原始值 INT:四捨五入(與瀏覽器 Math.round 相同)後限制在 -32768…32767。"""
    return max(-32768, min(32767, math.floor(from_eng(rg, x, sig) + 0.5)))


def raw_state(rg, raw):
    """原始值 → 狀態代碼(STATES)。"""
    r0, r1 = rg["raw"]
    if r0 <= raw <= r1:
        return "ok"
    if raw > r1:
        return "over" if raw <= rg["over"] else "overflow"
    if rg["under"] is not None and raw >= rg["under"]:
        return "under"
    if rg["underflow"] is not None and raw <= rg["underflow"]:
        return "wire_break" if rg["wire_break"] is not None else "underflow"
    return "clamp" if rg["dir"] == "out" and rg["under"] is not None else "invalid"


def fmt_num(x):
    """工程值顯示:最多 3 位小數、去掉多餘的 0(50.0 → 50、49.99638 → 49.996)。"""
    s = f"{round(x, 3):.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def eng_text(rg, raw):
    """`13824 = 50 %(12 mA)`;工程值就是訊號值時只寫一次。"""
    e = f"{fmt_num(to_eng(rg, raw))}{(' ' + rg['unit']) if rg['unit'] else ''}"
    if rg["eng"] != rg["sig"] or rg["unit"] != rg["sig_unit"]:
        e += f"({fmt_num(to_eng(rg, raw, sig=True))} {rg['sig_unit']})"
    return e


def range_line(rg):
    """`4-20mA:0…27648 = 0…100 %(4…20 mA)`。"""
    (r0, r1), (e0, e1), (s0, s1) = rg["raw"], rg["eng"], rg["sig"]
    s = f"{rg['name']}:{r0}…{r1} = {fmt_num(e0)}…{fmt_num(e1)}{(' ' + rg['unit']) if rg['unit'] else ''}"
    if rg["eng"] != rg["sig"] or rg["unit"] != rg["sig_unit"]:
        s += f"({fmt_num(s0)}…{fmt_num(s1)} {rg['sig_unit']})"
    return s


# ---------------------------------------------------------------- 點位交叉檢查
def _resolve(addr, addressing):
    """位址 → (區, 起始位元組, 位元組數(位元位址為 0), 位元);不是合法位址回傳 None。"""
    a = parse_addr(addr) if addr else None
    if a is None:
        return None
    if a["size"] == "X":
        return a["area"], a["index"], 0, a["bit"] or 0
    n = a["bits"] // 8
    return a["area"], (a["index"] * n if addressing == "iec" else a["index"]), n, None


_CJK = "\u3000-\u303f\u4e00-\u9fff\uff00-\uffef"
_CJK_GAP = re.compile(f"(?<=[{_CJK})]) (?=[{_CJK}(])")


def tidy(s):
    """中文訊息:拿掉兩個中文字(或標點)之間的空白,例 `內建 的` → `內建的`、`(第 2 行) 接在` → `(第 2 行)接在`;
    中文與英數字之間保留空白(模板一律以空白分隔,依填入的內容決定要不要空白)。"""
    return _CJK_GAP.sub("", s)


def _msg(lang, code, **kw):
    s = _T[code][_L(lang)].format(**kw)
    return s if lang == "en" else tidy(s)


def check_points(rack, points, addressing="s7", lang="zh", type_check=True, count=True):
    """點位(dict:name、type、address、line,點位表另有 direction;陣列元素有 group)與機架交叉檢查。
    回傳 [{"severity", "line", "code", "name", "address", "msg"}](全部是 warning;呼叫端加 `hw:` 前綴)。
    type_check:型別與位址大小(checker 已另外報錯時關掉);count:數位輸入 / 輸出點數與通道數比較(點位表用)。"""
    if addressing not in ADDRESSING:
        raise STError(f"unknown addressing {addressing!r}; available: {', '.join(ADDRESSING)}")
    L = _L(lang)
    out, seen = [], {}

    def add(p, code, **kw):
        kw.setdefault("p", p["name"])
        kw.setdefault("addr", p["address"])
        out.append({"severity": "warning", "line": p.get("line", 0), "code": code, "name": p["name"],
                    "address": p["address"], "group": p.get("group"), "msg": _msg(lang, code, **kw)})

    def wh(row):
        return where(row, lang)

    def ranges(area, cls):
        rows = [r for r in rack.rows if r["area"] == area and r["cls"] == cls] or \
               [r for r in rack.rows if r["area"] == area]
        if not rows:
            return "none" if lang == "en" else "無"
        return ("; " if lang == "en" else "、").join(f"{wh(r)} {r['kind']} {span(r, addressing)}" for r in rows)

    def dup(p, key):
        o = seen.get(key)
        if o is None:
            seen[key] = p
            return
        other = o["name"] + ((f" (line {o['line']})" if lang == "en" else f"(第 {o['line']} 行)") if o.get("line") else "")
        add(p, "duplicate", other=other)

    for p in points:
        r = _resolve(p.get("address"), addressing)
        if r is None or r[0] == "M":
            continue
        area, start, nb, bit = r
        t = (p.get("type") or "").upper()
        ab = 1 if nb == 0 else nb * 8
        if type_check:
            if t not in _BITS:
                add(p, "type-place", type=t)
                continue
            if _BITS[t] != ab:
                add(p, "type-size", type=t, tb=_BITS[t], ab=ab)
                continue
        if nb == 0:  # 位元位址
            row = rack.row_at(area, start)
            if row is None:
                add(p, "no-module", area=area, ranges=ranges(area, "digital"), effect=_EFFECT[area][L])
            elif row["cls"] == "analog":
                ch = rack._word.get((area, start - (start - row["start"]) % 2))
                add(p, "bit-on-analog", where=wh(row), ch=ch["index"] if ch else "?",
                    chaddr=_disp(ch["address"], addressing) if ch else "?")
            elif (area, start, bit) not in rack._bit:
                add(p, "no-channel", where=wh(row), n=row["count"], kind=row["kind"], span=span(row, addressing))
            else:
                dup(p, (area, start, bit))
            continue
        bs = range(start, start + nb)
        owners = [rack.row_at(area, b) for b in bs]
        hit = [o for o in owners if o is not None]
        if not hit:
            cls = "analog" if nb >= 2 else "digital"
            add(p, "no-module", area=area, ranges=ranges(area, cls), effect=_EFFECT[area][L])
            continue
        analog = [o for o in hit if o["cls"] == "analog"]
        if analog:
            ch = rack._word.get((area, start))
            if nb == 2 and ch is not None and owners[1] is owners[0]:
                if t in ("WORD", "UINT"):
                    add(p, "analog-type", type=t)
                dup(p, (area, start))
                continue
            chs = []
            for b in bs:
                o = rack.row_at(area, b)
                c = rack._word.get((area, b - (b - o["start"]) % 2)) if o is not None and o["cls"] == "analog" else None
                if c is not None and c["address"] not in chs:
                    chs.append(c["address"])
            add(p, "analog-access", where=wh(analog[0]), chs="、".join(_disp(c, addressing) for c in chs) if L else
                ", ".join(_disp(c, addressing) for c in chs), suggest=_disp(chs[0], addressing) if chs else "?")
            continue
        row = hit[0]
        if t not in BIT_STRING and t:
            add(p, "number-on-digital", type=t, where=wh(row), span=span(row, addressing))
            continue
        missing = [b for b, o in zip(bs, owners) if o is None]
        if missing:
            add(p, "partial", bytes=("、" if L else ", ").join(f"%{area}B{b}" for b in missing))

    if count:
        for kind, area, d in (("DI", "I", "IN"), ("DQ", "Q", "OUT")):
            need = 0
            for p in points:
                if (p.get("type") or "").upper() != "BOOL" or p.get("group"):
                    continue
                r = _resolve(p.get("address"), addressing)
                if (r is not None and r[0] == area and r[2] == 0) or (not p.get("address") and p.get("direction") == d):
                    need += 1
            have = rack.totals.get(kind, 0)
            if need > have:
                detail = ("、" if L else ", ").join(f"{where(r, lang)} {r['count']}" for r in rack.rows if r["kind"] == kind)
                out.append({"severity": "warning", "line": 0, "code": "count", "name": "", "address": "", "group": None,
                            "msg": _msg(lang, "count", n=need, dir=_DIR[kind][L], m=have, kind=kind,
                                        detail=detail or ("none" if lang == "en" else "無"))})
    return _collapse(out, lang)


def _collapse(issues, lang):
    """同一個陣列的同類問題只留第一筆,附上其餘元素數。"""
    groups = {}
    for it in issues:
        if it.get("group"):
            groups.setdefault((it["group"], it["code"]), []).append(it)
    drop = set()
    for (g, _), its in groups.items():
        if len(its) > 1:
            its[0]["msg"] = tidy(its[0]["msg"] + _MORE[_L(lang)].format(k=len(its) - 1, g=g)) if lang != "en" else \
                its[0]["msg"] + _MORE[0].format(k=len(its) - 1, g=g)
            drop.update(id(x) for x in its[1:])
    return [it for it in issues if id(it) not in drop]


# ---------------------------------------------------------------- 點位來源
def points_from_tags(csv_text):
    """點位表 → 點位(沒有錯誤的列;line = 預覽的行號)。"""
    from .tags import preview_tags
    pv = preview_tags(csv_text)
    return [{"name": r["name"], "type": r["type"], "address": r["address"], "line": r["line"],
             "direction": r["direction"]} for r in pv["rows"] if not r["error"] and r["name"]]


def _cval(x, consts):
    if x[0] == "num" and _int(x[1]):
        return x[1]
    if x[0] == "neg":
        v = _cval(x[1], consts)
        return None if v is None else -v
    if x[0] == "var" and x[1].lower() in consts:
        return _cval(consts[x[1].lower()], consts)
    return None


def points_from_decls(decls, addressing="s7"):
    """有 AT 位址的宣告 → 點位;陣列展開成每個元素(元素位址依位址大小連續)。"""
    consts = {d["name"].lower(): d["init"] for d in decls if d.get("const") and d.get("init") is not None}
    out = []
    for d in decls:
        addr = d.get("addr")
        if not addr:
            continue
        base = {"name": d["name"], "type": d["type"], "address": addr, "line": d.get("line", 0)}
        dims = d.get("dims") or ([d["array"]] if d.get("array") else None)
        if not dims:
            out.append(base)
            continue
        n, firsts, sizes = 1, [], []
        for lo, hi in dims:
            a, b = _cval(lo, consts), _cval(hi, consts)
            if a is None or b is None:
                n = None
                break
            n *= max(b - a + 1, 0)
            firsts.append(a)
            sizes.append(max(b - a + 1, 0))
        a = parse_addr(addr)
        if a is None or not n:
            out.append(base)
            continue
        for i in range(min(n, 4096)):
            if a["size"] == "X":
                pos = a["index"] * 8 + (a["bit"] or 0) + i
                ea = f"%{a['area']}{'X' if addressing == 'iec' else ''}{pos // 8}.{pos % 8}"
            else:
                step = 1 if addressing == "iec" else a["bits"] // 8
                ea = f"%{a['area']}{a['size']}{a['index'] + i * step}"
            # 元素名稱與虛擬 PLC 快照欄位相同(多維為列優先 `grid[1,2]`),H3b 機架燈號依名稱取模擬值
            idx, k = [], i
            for lo, sz in zip(reversed(firsts), reversed(sizes)):
                idx.append(lo + k % sz)
                k //= sz
            name = f"{d['name']}[{','.join(str(x) for x in reversed(idx))}]"
            out.append(dict(base, name=name, address=ea, group=d["name"]))
    return out


def program_points(prog, addressing="s7"):
    """parse() 結果中所有 AT 宣告(PROGRAM、全域、FB / FUNCTION 內)的點位。"""
    decls = list(prog["decls"])
    for fn in list(prog["fbs"].values()) + list(prog["functions"].values()):
        decls += fn["decls"]
    return points_from_decls(decls, addressing)


def addressing_for(profile):
    """與 checker / 虛擬 PLC 相同:Siemens profile 用位元組定址,其他用 IEC word 編號。"""
    return "s7" if str(profile).split("-")[0] == "siemens" else "iec"


def code_issues(rack, prog, profile):
    """checker 用:程式中 AT 宣告與機架交叉檢查 → [(line, 英文訊息)](型別 / 大小已由 checker 報錯,不重複)。"""
    adr = addressing_for(profile)
    out = []
    if profile != rack.cat.profile:
        out.append((0, f"rack is a {rack.cat.profile} configuration (byte addressing: %IW64 = bytes 64–65); profile "
                       f"{profile} uses {'byte' if adr == 's7' else 'IEC word'} addressing — check the program with "
                       f"--profile {rack.cat.profile}"))
    bad = [i["msg"] for i in rack.issues if i["severity"] == "error"]
    if bad:
        out.append((0, f"rack configuration has {len(bad)} error(s) (plc-st hw check): " + "; ".join(bad[:3])))
    for it in check_points(rack, program_points(prog, adr), adr, lang="en", type_check=False, count=False):
        out.append((it["line"], it["msg"]))
    return out


# ---------------------------------------------------------------- 通道綁定(H3 機架視圖)
def bind_targets(rack, p, addressing="s7"):
    """點位 → [(通道, 位元序號)]。位元位址 → 該數位通道(位元序號 None);BYTE / WORD / DWORD / LWORD 整組讀取數位通道 →
    每個位元一筆(位元序號 = 在變數值中的位置:S7 位元組定址為 big-endian、IEC 為 little-endian,與虛擬 PLC 的
    共用記憶體相同);類比通道 → 對齊的 16 位元存取(INT / WORD / UINT)。對不上的寫法不綁定,例如 INT 接在數位通道
    (check_points 的 number-on-digital)、類比通道對不齊或跨兩個通道,交叉檢查會列出原因。"""
    r = _resolve(p.get("address"), addressing)
    if r is None or r[0] not in ("I", "Q"):
        return []
    area, start, nb, bit = r
    if nb == 0:
        ch = rack._bit.get((area, start, bit))
        return [(ch, None)] if ch is not None else []
    ch = rack._word.get((area, start))
    if ch is not None:
        return [(ch, None)] if nb == 2 else []
    if (p.get("type") or "").upper() not in BIT_STRING:
        return []
    out = []
    for k in range(nb):
        row = rack.row_at(area, start + k)
        if row is None or row["cls"] != "digital":
            continue
        for b in range(8):
            c = rack._bit.get((area, start + k, b))
            if c is not None:
                out.append((c, ((nb - 1 - k) if addressing == "s7" else k) * 8 + b))
    return out


def bindings(rack, tag_points=(), code_points=(), addressing="s7"):
    """每個通道綁定的變數:{通道 id: [{"name", "type", "address", "bit", "tags": 點位表行號, "code": 程式行號}]}。
    點位表與程式宣告同一個變數(名稱不分大小寫、同一個位置)合併成一筆,兩個行號都留下。"""
    out = {}
    for src, pts in (("tags", tag_points), ("code", code_points)):
        for p in pts:
            for ch, bit in bind_targets(rack, p, addressing):
                lst = out.setdefault(ch["id"], [])
                hit = next((v for v in lst if v["name"].lower() == p["name"].lower() and v["bit"] == bit), None)
                if hit is None:
                    hit = {"name": p["name"], "type": (p.get("type") or "").upper(), "address": p["address"].upper(),
                           "bit": bit, "tags": None, "code": None}
                    lst.append(hit)
                if hit[src] is None:
                    hit[src] = p.get("line") or 0
    return out


# ---------------------------------------------------------------- 工程值寫法(情境 / 批次事件,E11 H4)
ENG_HINT = ('engineering values ("50%", "12mA", {"eng": 50}) need a rack config with analog ranges — scenario "rack" '
            '(Web: the rack card on the Sim tab; CLI: --rack rack.json) — and the variable declared AT the %IW / %QW '
            'address of an analog channel')


def eng_like(v):
    """值是否看起來像工程值寫法(數字 + 單位文字,或 {"eng"} / {"sig"} 物件)。"""
    return (isinstance(v, str) and _ENG_TEXT.match(v) is not None) or (isinstance(v, dict) and bool({"eng", "sig"} & set(v)))


class Scaler:
    """程式中 AT 宣告接到類比通道的變數 → 該通道的量程(機架組態 ranges,沒寫用模組預設);把情境 set / expect /
    observe 與批次事件的工程值寫法換算為原始值:`"50%"`(工程值單位)、`"12mA"` / `"5V"`(訊號值)、
    `{"eng": 50}` / `{"sig": 12}`(expect / observe 可加 "tol" 容許誤差,單位同前;省略 = ±1 個原始值)。
    機架組態有錯或無法解析時,到真的用上工程值才報錯(Web 測試頁一律附上目前的機架)。"""

    def __init__(self, rack=None, code=None, profile=None):
        self.by, self.err, self.rack = {}, None, None
        if rack is None:
            return
        try:
            self.rack = as_rack(rack)
        except STError as e:
            self.err = f"rack configuration: {e}"
            return
        bad = [i["msg"] for i in self.rack.issues if i["severity"] == "error"]
        if bad:
            self.err = f"rack configuration has {len(bad)} error(s) (plc-st hw check): " + "; ".join(bad[:3])
        if code is None:
            return
        from .parser import parse
        adr = addressing_for(profile) if profile else "s7"
        for p in program_points(parse(code), adr):
            for ch, bit in bind_targets(self.rack, p, adr):
                if bit is None and ch.get("range"):
                    self.by.setdefault(p["name"].lower(), (p["name"], ch))

    def channel(self, name):
        hit = self.by.get(str(name).lower())
        return hit[1] if hit else None

    def _eng(self, name, v, what):
        """工程值寫法 → (量程, 數值, 是否訊號值, 容許誤差或 None);不是工程值寫法回傳 None。"""
        if isinstance(v, dict) and {"eng", "sig"} & set(v):
            bad = set(v) - {"eng", "sig", "tol"}
            if bad or ("eng" in v) == ("sig" in v):
                raise STError(f'{what}: {v!r}: write {{"eng": 50}} or {{"sig": 12}} (optional "tol")')
            sig = "sig" in v
            x, tol, unit = v["sig" if sig else "eng"], v.get("tol"), None
            if not _num(x) or (tol is not None and (not _num(tol) or tol < 0)):
                raise STError(f"{what}: {v!r}: eng / sig must be a number and tol a non-negative number")
        elif isinstance(v, str) and _ENG_TEXT.match(v):
            m = _ENG_TEXT.match(v)
            x, tol, unit, sig = float(m.group(1)), None, m.group(2).strip(), None
        else:
            return None
        if self.err:
            raise STError(f"{what}: {v!r}: {self.err}")
        ch = self.channel(name)
        if ch is None:
            if unit is not None:
                return None  # 字串寫法照原樣交給虛擬 PLC(STRING 變數的 '5 pcs');數值變數由呼叫端以 eng_error() 說明
            raise STError(self.eng_error(name, v, what))
        rg = ch["range"]
        if unit is not None:
            u = unit.lower()
            if rg["unit"] and u == rg["unit"].lower():
                sig = False
            elif u == rg["sig_unit"].lower():
                sig = True
            else:
                want = " or ".join(dict.fromkeys(x for x in (rg["unit"], rg["sig_unit"]) if x))
                raise STError(f"{what}: {v!r}: unit {unit!r} does not match {ch['id']} {ch['address']} "
                              f"({range_line(rg)}); write {want}"
                              + ("" if rg["unit"] != rg["sig_unit"] else
                                 f" — or set the engineering range in the rack config ranges, e.g. "
                                 f'"{ch["id"]}": {{"range": "{rg["name"]}", "eng": [0, 100], "unit": "{unit}"}}'))
        return rg, x, sig, tol

    def eng_error(self, name, v, what):
        """變數沒有接到有量程的類比通道時,工程值寫法的錯誤說明。"""
        if self.err:
            return f"{what}: {v!r}: {self.err}"
        if self.rack is None:
            return f"{what}: {v!r}: {ENG_HINT}"
        return (f"{what}: {v!r}: {name} is not wired to an analog channel of the rack "
                "(declare it AT the %IW / %QW address of an AI / AQ channel)")

    def raw(self, name, v, what="value"):
        """set / 批次事件:工程值寫法 → 原始值 INT;其他值原樣傳回。"""
        e = self._eng(name, v, what)
        return v if e is None else to_raw(e[0], e[1], e[2])

    def want(self, name, v, what="expect"):
        """expect / observe:工程值寫法 → 比對函式(實際原始值 → bool);不是工程值寫法回傳 None。"""
        e = self._eng(name, v, what)
        if e is None:
            return None
        rg, x, sig, tol = e
        exact = from_eng(rg, x, sig)
        lo, hi = rg["sig" if sig else "eng"]
        tol_raw = 1.0 if tol is None else abs(tol * (rg["raw"][1] - rg["raw"][0]) / (hi - lo))
        return lambda got: _num(got) and abs(got - exact) <= tol_raw + 1e-9

    def text(self, name, raw):
        """`13824 = 50 %(12 mA)` 給結果顯示;變數沒有接到類比通道回傳 None。"""
        ch = self.channel(name)
        if ch is None or not _num(raw):
            return None
        return f"{raw} = {eng_text(ch['range'], raw)}"


def mismatches(tag_points, decls, addressing="s7"):
    """點位表與程式對同一個變數寫了不同的 I/O 位址,或程式宣告了這個變數卻沒有 AT 位址(模擬與匯出都依程式,
    機架燈號以程式為準)→ [{"severity", "line", "tags_line", "name", "msg"}]。"""
    by = {}
    for d in decls:
        by.setdefault(d["name"].lower(), d)
    out = []
    for t in tag_points:
        r = _resolve(t.get("address"), addressing)
        d = by.get(t["name"].lower())
        if r is None or r[0] not in ("I", "Q") or d is None or d.get("array") or d.get("dims"):
            continue
        if not d.get("addr"):
            msg = f"{t['name']}:點位表第 {t['line']} 行為 {t['address']},程式第 {d.get('line', 0)} 行的宣告沒有 AT 位址" \
                  "(模擬與匯出依程式:這個變數不會接到機架通道;請在宣告加上 AT 位址)"
        elif _resolve(d["addr"], addressing) != r:
            msg = f"{t['name']}:點位表第 {t['line']} 行為 {t['address']},程式第 {d.get('line', 0)} 行為 {d['addr'].upper()}" \
                  "(模擬與匯出依程式;請統一位址)"
        else:
            continue
        out.append({"severity": "warning", "line": d.get("line", 0), "tags_line": t["line"], "name": t["name"],
                    "msg": tidy(msg)})
    return out


def _profile_note(rack, profile, addressing):
    if not profile or profile == rack.cat.profile:
        return None
    how = "位元組定址(%IW64 = 位元組 64–65)" if addressing == "s7" else " IEC word 編號(%IW32 = 位元組 64–65)"
    return (f"目前 Profile 為 {profile}:程式與點位表的 I/O 位址以{how}比對;機架是 {rack.cat.title.split('(')[0]} 組態"
            f"(TIA Portal 位元組定址),建議把 Profile 切換為 {rack.cat.profile}")


def view(rack, csv_text=None, code=None, profile=None, addressing=None):
    """`POST /api/hw/rack`(H3 機架視圖):report() + 每個通道綁定的變數(點位表、程式 AT 宣告)+ 程式的交叉檢查
    + 點位表與程式位址不一致。addressing 省略時依 profile(與 checker / 虛擬 PLC 相同),都沒有給時用 S7 位元組定址。"""
    adr = addressing or (addressing_for(profile) if profile else "s7")
    out = report(rack, csv_text, adr)
    tag_pts = []
    if csv_text is not None and not out["tags"]["errors"]:
        tag_pts = points_from_tags(csv_text)
    code_pts, decls = [], []
    if code is not None:
        from .parser import parse
        info = {"points": 0, "issues": [], "error": None}
        try:
            prog = parse(code)
        except STError as e:
            info["error"] = str(e)
        else:
            decls = list(prog["decls"])
            code_pts = program_points(prog, adr)
            info["points"] = sum(1 for p in code_pts if (_resolve(p["address"], adr) or ("M",))[0] in ("I", "Q"))
            info["issues"] = check_points(rack, code_pts, adr, lang="zh", type_check=False, count=False)
        out["code"] = info
    if adr != "s7":  # 通道位址的顯示寫法跟著定址(IEC word 編號);綁定與比對一律用 S7 位元組位址
        out["channels"] = [dict(c, display=_disp(c["address"], adr)) for c in out["channels"]]
    out["spans"] = {str(pl["place"]): [f"{r['kind']} {span(r, adr)}" for r in pl["rows"]] for pl in rack.places}
    out["bindings"] = bindings(rack, tag_pts, code_pts, adr)
    out["bound"] = len(out["bindings"])
    out["mismatch"] = mismatches(tag_pts, decls, adr) if tag_pts and decls else []
    out["profile_note"] = _profile_note(rack, profile, adr)
    out["states"] = STATES  # E11 H4:類比原始值狀態的說明(機架燈號 / 提示 / 通道表)
    return out


# ---------------------------------------------------------------- 自動配置位址
def assign(rack, csv_text, addressing="s7"):
    """沒有位址的 BOOL 輸入(IN)/ 輸出(OUT)依序配置到空的 DI / DQ 通道(CPU 內建 → 訊號板 → 插槽 2、3…);
    已有位址的點位保留,它用到的通道不再配置。數值點位(INT 等)不自動配置:可能是 HMI 設定值或計數,類比點請手動填
    %IW / %QW。回傳 (新的 CSV 文字, 已配置 [(行, 名稱, 位址, 通道說明)], 未配置 [(行, 名稱, 原因)])。"""
    from .tags import validate_tags
    if addressing not in ADDRESSING:
        raise STError(f"unknown addressing {addressing!r}; available: {', '.join(ADDRESSING)}")
    validate_tags(csv_text)
    pts = points_from_tags(csv_text)
    used = set()
    for p in pts:
        r = _resolve(p["address"], addressing)
        if r is not None and r[2] == 0:
            used.add((r[0], r[1], r[3]))
    free = {k: [c for c in rack.channels if c["kind"] == k and (c["area"], c["byte"], c["bit"]) not in used]
            for k in ("DI", "DQ")}
    plan, done, skipped = {}, [], []
    for p in pts:
        if p["address"]:
            continue
        kind = {"IN": "DI", "OUT": "DQ"}.get(p["direction"])
        if kind is None:
            continue
        if p["type"] != "BOOL":
            skipped.append((p["line"], p["name"], f"{p['type']} 不自動配置(可能是 HMI 設定值或計數);類比點請手動填 "
                                                  f"{'%IW' if kind == 'DI' else '%QW'} 位址(原始值 INT)"))
            continue
        if not free[kind]:
            skipped.append((p["line"], p["name"], f"{kind} 通道不足(機架共 {rack.totals.get(kind, 0)} 點)"))
            continue
        c = free[kind].pop(0)
        addr = _disp(c["address"], addressing)
        plan[p["line"]] = addr
        done.append((p["line"], p["name"], addr, f"{where(c)} {c['kind']} 通道 {c['index']}"))
    return _write_addresses(csv_text, plan), done, skipped


def _write_addresses(csv_text, plan):
    """依 preview_tags 的行號(第 2 列起、略過空白列)把位址寫進 address 欄(沒有就新增)。"""
    rows = list(csv.reader(io.StringIO(csv_text)))
    if not rows:
        return csv_text
    header = rows[0]
    names = [h.strip().lower() for h in header]
    col = next((names.index(n) for n in ("address", "addr", "位址") if n in names), None)
    if col is None:
        header = header + ["address"]
        col = len(header) - 1
    out, k = [header], 1
    for r in rows[1:]:
        if r == []:
            continue
        k += 1
        r = r + [""] * (len(header) - len(r))
        if k in plan:
            r[col] = plan[k]
        out.append(r)
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(out)
    return buf.getvalue()


# ---------------------------------------------------------------- 報告(CLI / Web)
def report(rack, csv_text=None, addressing="s7"):
    """`plc-st hw check --json` 與 `/api/hw/rack` 共用:機架摘要 + 通道 + (點位表)交叉檢查。"""
    out = {"rack": rack.summary(), "channels": rack.channels, "addressing": addressing}
    if csv_text is not None:
        from .tags import preview_tags
        pv = preview_tags(csv_text)
        pts = points_from_tags(csv_text)
        io_pts = [p for p in pts if (_resolve(p["address"], addressing) or ("M",))[0] in ("I", "Q")]
        unaddr = [p for p in pts if not p["address"] and p["type"] == "BOOL" and p["direction"] in ("IN", "OUT")]
        out["tags"] = {"rows": len(pv["rows"]), "errors": pv["errors"], "io": len(io_pts),
                       "unaddressed_bool_io": len(unaddr),
                       "issues": check_points(rack, pts, addressing, lang="zh") if not pv["errors"] else []}
    return out


def format_rack(rack, title=None, addressing="s7"):
    s = rack.summary()
    head = f"機架組態{' ' + title if title else ''}{' · ' + rack.name if rack.name else ''}"
    lines = [head, f"  {rack.cat.title} · Profile {rack.cat.profile} · 位址:S7 位元組定址(TIA Portal 寫法)"
                   + (";點位表以 IEC word 編號比對" if addressing == "iec" else "")]
    tab = [("位置", "型號", "I/O", "位址", "依據")]
    for pl in rack.places:
        for i, r in enumerate(pl["rows"]):
            tab.append((pl["label"] if i == 0 else "", pl["module"] if i == 0 else "", f"{r['kind']} {r['count']}",
                        span(r, addressing).replace("–", " – "), r["basis"]))
    lines += _table(tab)
    tot = " · ".join(f"{k} {s['totals'][k]}" for k in KINDS if s["totals"].get(k))
    lines.append(f"  通道合計:{tot}")
    lines.append(f"  5 V 背板匯流排:模組耗電 {s['bus']['used_ma']} mA / {rack.cpu['id']} 可供 {s['bus']['available_ma']} mA"
                 "(不含通訊模組 CM)")
    lines.append("  依據:手冊 = 手冊明寫的預設位址、推定 = 依規律推定(實機驗證 HV-S11)、自訂 = 組態檔 start;"
                 f"型錄數字{s['verified']}")
    an = [c for c in rack.channels if c.get("range")]
    if an:  # E11 H4:每個類比通道的量程與工程值範圍
        lines.append("類比量程(組態 ranges;預設 = 模組預設量程、同組 = 與同一組通道相同):")
        tab = [("通道", "位址", "量程", "來源", "原始值 = 工程值(訊號)")]
        for c in an:
            rg = c["range"]
            pl = {"cpu": "CPU", "sb": "SB"}.get(c["place"], f"插槽 {c['place']}")
            tab.append((f"{pl} {c['kind']}.{c['index']}", _disp(c["address"], addressing), rg["name"],
                        rg["source"], range_line(rg).split(":", 1)[1]))
        lines += _table(tab)
        wb = [c for c in an if c["range"]["wire_break"] is not None]
        if wb:
            lines.append(f"  4–20 mA 輸入原始值低於 {wb[0]['range']['wire_break']} 視為斷線(" +
                         "、".join(f"{c['place'] if c['place'] in ('cpu', 'sb') else '插槽 ' + str(c['place'])} "
                                  f"{c['kind']}.{c['index']}" for c in wb) + ")")
        lines.append('  情境 / 批次事件可寫工程值,例 "50%"、"12mA"(plc-st test --rack 組態檔)')
    if rack.issues:
        lines.append(f"組態檢查:{s['errors']} 個錯誤、{len(rack.issues) - s['errors']} 個警告")
        lines += [f"  {i['severity']}: {i['msg']}" for i in rack.issues]
    else:
        lines.append("組態檢查:沒有問題")
    return "\n".join(lines) + "\n"


def format_tags(tags, title=None):
    t = tags
    lines = [f"點位表{' ' + title if title else ''}:{t['rows']} 個點位 · I/O 位址 {t['io']} 個 · "
             f"沒有位址的 BOOL 輸入 / 輸出 {t['unaddressed_bool_io']} 個"
             + ("(plc-st hw assign 可自動配置)" if t["unaddressed_bool_io"] else "")]
    if t["errors"]:
        lines.append(f"  點位表有 {t['errors']} 處錯誤,請先修正(plc-st tags 或 Web 預覽)再交叉檢查")
    elif t["issues"]:
        lines.append(f"交叉檢查:{len(t['issues'])} 個警告")
        lines += [f"  warning: {'line ' + str(i['line']) + ': ' if i['line'] else ''}hw: {i['msg']}" for i in t["issues"]]
    else:
        lines.append("交叉檢查:沒有問題(位址都在模組的通道上、種類與型別相符、沒有重複)")
    return "\n".join(lines) + "\n"
