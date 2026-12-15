"""E11 H1:PLC 硬體型錄(Siemens S7-1200:CPU、擴充模組 SM、訊號板 SB)。

資料檔 `plc_st/hardware/<型錄>.json`(套件資料,不是 Python 子套件) 摘自公開手冊,每一筆的 `ref` 寫出表號;**全部尚未在實機上確認(待實機)**。
預設位址的 `basis` 區分「手冊」(手冊圖表直接寫出)與「推定」(依規律推定,須在 TIA Portal 裝置總覽確認)。
本模組只負責載入、查詢、檢查資料一致性與顯示;機架組態 / 位址配置 / 點位表交叉檢查是 H2,UI 機架視圖是 H3。

    from plc_st.hwcatalog import load
    cat = load()                                   # 預設 s7_1200;資料不一致時丟 STError
    cpu = cat.find("CPU 1214C DC/DC/DC")           # 也可用訂貨號 6ES7 214-1AG40-0XB0、「1214C DC/DC/DC」
    cat.default_io(cpu)                            # [{'kind': 'DI', 'first': '%I0.0', 'last': '%I1.5', ...}, ...]
    cat.default_io(cat.find("SM 1231 AI4"), 3)     # 插槽 3 的預設位址(推定)

指令列:`plc-st hw list`、`plc-st hw show "SM 1231 AI4" --slot 3`;文件 `docs/hardware_catalog.md` 由
`tools/build_hw_doc.py` 以 `markdown()` 產生。
"""
import copy
import json
import os
import re
import unicodedata
from functools import lru_cache

from .lexer import STError
from .profiles import PROFILES

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hardware")
CATALOGS = ("s7_1200",)
KINDS = ("DI", "DQ", "AI", "AQ")
AREA = {"DI": ("I", "digital"), "DQ": ("Q", "digital"), "AI": ("I", "analog"), "AQ": ("Q", "analog")}
DIRECTION = {"AI": "in", "AQ": "out"}
TYPE_LABEL = {"cpu": "CPU", "sm": "擴充模組 SM", "sb": "訊號板 SB"}
KIND_LABEL = {"DI": "數位輸入", "DQ": "數位輸出", "AI": "類比輸入", "AQ": "類比輸出"}
VARIANT_CODE = {"DC/DC/DC": "A", "AC/DC/RLY": "B", "DC/DC/RLY": "H"}  # 訂貨號第 10 碼(6ES7 214-1?G40-0XB0)
RAW_RATED = 27648  # S7 類比額定值(手冊 4.3 節)

_ORDER = re.compile(r"^6ES7 \d{3}-\d[A-Z]{2}\d{2}-0X[AB]0$")
_NAME_IO = re.compile(r"\b(DI|DQ|AI|AQ) (\d+) x\b")
_ID_IO = re.compile(r"\b(DI|DQ|AI|AQ)(\d+)\b")
_REQ_TOP = ("schema", "catalog", "title", "vendor", "profile", "verified", "notice", "sources", "process_image_bytes",
            "reserve_bytes", "positions", "analog_ranges", "cpus", "modules")
_REQ_CPU = ("family", "io", "max_sm", "max_sb", "max_cm", "bus_ma", "sensor_ma", "size_mm", "ref", "variants")
_REQ_MOD = ("id", "type", "name", "order_no", "io", "size_mm", "bus_ma", "ref")
_REQ_RANGE = ("signal", "unit", "eng", "raw", "over", "under", "overflow", "underflow", "ref")
_REQ_POS = ("place", "label", "digital", "analog", "basis")


def io_bytes(kind, n):
    """通道數 → 佔用位元組:數位以 8 點(1 位元組)為單位,類比每通道 1 個字(2 位元組)。"""
    return -(-n // 8) if AREA[kind][1] == "digital" else 2 * n


def _norm(s):
    return re.sub(r"[\s_\-]+", "", str(s).upper()).replace("RELAY", "RLY")


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def scale(rng, raw):
    """原始值 → 工程值(額定範圍的線性換算,不截斷;H4 會在此之上處理上衝 / 溢位)。"""
    (r0, r1), (e0, e1) = rng["raw"], rng["eng"]
    return e0 + (raw - r0) * (e1 - e0) / (r1 - r0)


# ---------------------------------------------------------------- 一致性檢查
def validate(data):
    """回傳問題清單(空 = 一致)。檢查欄位齊全、profile 存在、訂貨號格式與唯一、名稱 / 代號與點數一致、
    佔用位元組不超過預留、預設位址不重疊、類比值表的數字自洽(上衝 / 下衝的工程值 = 線性換算)。"""
    p = []
    miss = [k for k in _REQ_TOP if k not in data]
    if miss:
        return [f"型錄缺少欄位:{', '.join(miss)}"]
    if data["schema"] != 1:
        p.append(f"不支援的 schema {data['schema']!r}")
    if data["profile"] not in PROFILES:
        p.append(f"profile {data['profile']!r} 不存在(可用:{', '.join(PROFILES)})")
    srcs = data["sources"]
    if not isinstance(srcs, dict) or not srcs:
        p.append("sources 必須是非空物件")
        srcs = {}
    for k, s in srcs.items():
        for f in ("title", "edition", "doc"):
            if not s.get(f):
                p.append(f"來源 {k} 缺少 {f}")

    def ref_ok(what, ref):
        if not isinstance(ref, str) or ref.split(" ", 1)[0] not in srcs:
            p.append(f"{what}:ref {ref!r} 必須以來源代號開頭({', '.join(srcs)})")

    pi = data["process_image_bytes"]
    res = data["reserve_bytes"]
    if not _int(pi) or pi <= 0:
        p.append("process_image_bytes 必須是正整數")
        pi = 0
    if not (isinstance(res, dict) and _int(res.get("digital")) and _int(res.get("analog"))
            and res["digital"] > 0 and res["analog"] > 0 and res["analog"] % 2 == 0):
        p.append("reserve_bytes 必須有正整數 digital / analog(類比為偶數)")
        res = {"digital": 1, "analog": 2}

    # 預設位址:每個位置預留 res 位元組,同一區不可重疊,且在程序映像區內
    places = []
    for pos in data["positions"]:
        mk = [k for k in _REQ_POS if k not in pos]
        if mk:
            p.append(f"位置 {pos.get('place')!r} 缺少欄位:{', '.join(mk)}")
            continue
        pl = pos["place"]
        if pl in places:
            p.append(f"位置 {pl!r} 重複")
        places.append(pl)
        if not (pl in ("cpu", "sb") or (_int(pl) and pl >= 2)):
            p.append(f"位置 {pl!r} 必須是 cpu、sb 或插槽號(≥ 2)")
        b = pos["basis"]
        if not (isinstance(b, dict) and all(b.get(c) in ("手冊", "推定") for c in ("digital", "analog"))):
            p.append(f"位置 {pl!r} 的 basis 必須寫出 digital / analog 各為「手冊」或「推定」")
        for cls in ("digital", "analog"):
            a = pos[cls]
            if not _int(a) or a < 0 or (cls == "analog" and a % 2):
                p.append(f"位置 {pl!r} 的 {cls} 起始位元組 {a!r} 不合法" + ("(類比須為偶數)" if cls == "analog" else ""))
            elif pi and a + res[cls] > pi:
                p.append(f"位置 {pl!r} 的 {cls} 位址 {a}…{a + res[cls] - 1} 超出程序映像區 {pi} 位元組")
    for cls in ("digital", "analog"):
        spans = sorted((pos[cls], pos[cls] + res[cls], pos.get("label", pos.get("place"))) for pos in data["positions"]
                       if _int(pos.get(cls)))
        for (a0, a1, x), (b0, b1, y) in zip(spans, spans[1:]):
            if b0 < a1:
                p.append(f"預設位址重疊:{x} 的 {cls} {a0}…{a1 - 1} 與 {y} 的 {b0}…{b1 - 1}")
    if "cpu" not in places or "sb" not in places:
        p.append("positions 必須包含 cpu 與 sb")
    slots = sorted(x for x in places if _int(x))
    if slots and slots != list(range(2, 2 + len(slots))):
        p.append(f"插槽必須從 2 起連續編號,實際 {slots}")

    # 類比值表示
    ranges = data["analog_ranges"]
    for d in ("in", "out"):
        if not isinstance(ranges.get(d), dict) or not ranges[d]:
            p.append(f"analog_ranges.{d} 必須是非空物件")
            continue
        for name, r in ranges[d].items():
            p += _check_range(f"類比{'輸入' if d == 'in' else '輸出'}量程 {name}", d, r, ref_ok)

    def ranges_ok(what, io, rg):
        rg = rg or {}
        for kind, n in io.items():
            if kind in DIRECTION:
                names = rg.get(kind)
                if not names or not isinstance(names, list):
                    p.append(f"{what}:{kind} 沒有列出量程 ranges.{kind}")
                    continue
                for nm in names:
                    if nm not in ranges.get(DIRECTION[kind], {}):
                        p.append(f"{what}:{kind} 量程 {nm!r} 未定義於 analog_ranges.{DIRECTION[kind]}")
        for kind in rg:
            if kind not in io or kind not in DIRECTION:
                p.append(f"{what}:ranges.{kind} 沒有對應的類比通道")

    def io_ok(what, io, place):
        if not isinstance(io, dict) or not io:
            p.append(f"{what}:io 必須列出通道數")
            return False
        good = True
        for kind, n in io.items():
            if kind not in KINDS:
                p.append(f"{what}:未知的 I/O 種類 {kind!r}(可用:{', '.join(KINDS)})")
                good = False
            elif not _int(n) or n <= 0:
                p.append(f"{what}:{kind} 通道數 {n!r} 必須是正整數")
                good = False
            elif io_bytes(kind, n) > res[AREA[kind][1]]:
                p.append(f"{what}:{kind} {n} 點佔用 {io_bytes(kind, n)} 位元組,超過{place}預留的 "
                         f"{res[AREA[kind][1]]} 位元組(會與下一個位置的預設位址重疊)")
                good = False
        return good

    orders = {}

    def order_ok(what, o, series, code=None):
        if not isinstance(o, str) or not _ORDER.match(o):
            p.append(f"{what}:訂貨號 {o!r} 格式不符(例:6ES7 214-1AG40-0XB0)")
            return
        if orders.get(o):
            p.append(f"訂貨號 {o} 重複({orders[o]}、{what})")
        orders[o] = what
        if o[5:8] != series:
            p.append(f"{what}:訂貨號 {o} 與型號系列 {series} 不符")
        if code and o[10] != code:
            p.append(f"{what}:訂貨號 {o} 第 10 碼應為 {code}(依 DC/DC/DC = A、AC/DC/RLY = B、DC/DC/RLY = H)")

    def size_ok(what, s, typ):
        if not (isinstance(s, list) and len(s) == 3 and all(_num(x) and x > 0 for x in s)):
            p.append(f"{what}:size_mm 必須是 [寬, 高, 深] 三個正數")
        elif typ in ("cpu", "sm") and list(s[1:]) != [100, 75]:
            p.append(f"{what}:CPU / SM 高 × 深應為 100 × 75 mm,實際 {s[1]} × {s[2]}")
        elif typ == "sb" and list(s) != [38, 62, 21]:
            p.append(f"{what}:訊號板尺寸應為 38 × 62 × 21 mm,實際 {s}")

    n_slots = len(slots)
    for c in data["cpus"]:
        what = c.get("family", "?")
        mk = [k for k in _REQ_CPU if k not in c]
        if mk:
            p.append(f"{what} 缺少欄位:{', '.join(mk)}")
            continue
        if not re.match(r"^CPU 12\d\dC$", what):
            p.append(f"CPU 型號 {what!r} 格式不符(例:CPU 1214C)")
        if io_ok(what, c["io"], " CPU 內建"):
            for k in ("DI", "DQ"):
                if k not in c["io"]:
                    p.append(f"{what}:缺少內建 {k} 點數")
            ranges_ok(what, c["io"], c.get("ranges"))
        if not (_int(c["max_sm"]) and 0 <= c["max_sm"] <= n_slots):
            p.append(f"{what}:max_sm {c['max_sm']!r} 必須在 0–{n_slots}(型錄插槽數)")
        if not (_int(c["max_sb"]) and 0 <= c["max_sb"] <= 1):
            p.append(f"{what}:max_sb 必須是 0 或 1")
        for k in ("max_cm", "bus_ma", "sensor_ma"):
            if not _int(c[k]) or c[k] < (0 if k == "max_cm" else 1):
                p.append(f"{what}:{k} {c[k]!r} 不合法")
        size_ok(what, c["size_mm"], "cpu")
        ref_ok(what, c["ref"])
        if not c["variants"]:
            p.append(f"{what}:沒有任何版本(variants)")
        seen = set()
        for v in c["variants"]:
            vn = v.get("variant")
            if vn not in VARIANT_CODE:
                p.append(f"{what}:版本 {vn!r} 不合法(可用:{', '.join(VARIANT_CODE)})")
                continue
            if vn in seen:
                p.append(f"{what}:版本 {vn} 重複")
            seen.add(vn)
            order_ok(f"{what} {vn}", v.get("order_no"), what[5:8], VARIANT_CODE[vn])

    ids = {}
    for m in data["modules"]:
        what = m.get("id", "?")
        mk = [k for k in _REQ_MOD if k not in m]
        if mk:
            p.append(f"{what} 缺少欄位:{', '.join(mk)}")
            continue
        if m["type"] not in ("sm", "sb"):
            p.append(f"{what}:type {m['type']!r} 必須是 sm 或 sb")
            continue
        key = _norm(m["id"])
        if key in ids:
            p.append(f"模組代號 {m['id']} 重複")
        ids[key] = m["id"]
        pre = "SM 12" if m["type"] == "sm" else "SB 12"
        if not (m["name"].startswith(pre) and m["id"].startswith(m["name"][:7])):
            p.append(f"{what}:名稱 {m['name']!r} / 代號須以 {pre}xx 開頭且系列相同")
        if io_ok(what, m["io"], "插槽" if m["type"] == "sm" else "訊號板"):
            named = {k: int(n) for k, n in _NAME_IO.findall(m["name"])}
            if named != m["io"]:
                p.append(f"{what}:名稱 {m['name']!r} 的點數 {named} 與 io {m['io']} 不一致")
            coded = {k: int(n) for k, n in _ID_IO.findall(m["id"])}
            if coded != m["io"]:
                p.append(f"{what}:代號的點數 {coded} 與 io {m['io']} 不一致")
            ranges_ok(what, m["io"], m.get("ranges"))
            g = m.get("range_group")
            if g is not None and not (_int(g) and g > 1 and all(
                    m["io"][k] % g == 0 for k in m["io"] if k == "AI")):
                p.append(f"{what}:range_group {g!r} 必須能整除類比輸入通道數")
        order_ok(what, m["order_no"], m["name"][4:7])
        for alt in m.get("alt_order_nos", []):
            order_ok(f"{what}(舊訂貨號)", alt, m["name"][4:7])
        if not _int(m["bus_ma"]) or m["bus_ma"] <= 0:
            p.append(f"{what}:bus_ma {m['bus_ma']!r} 必須是正整數")
        size_ok(what, m["size_mm"], m["type"])
        ref_ok(what, m["ref"])
    return p


def _check_range(what, d, r, ref_ok):
    p = []
    mk = [k for k in _REQ_RANGE if k not in r]
    if mk:
        return [f"{what} 缺少欄位:{', '.join(mk)}"]
    unit = {"voltage": "V", "current": "mA"}.get(r["signal"])
    if unit is None or r["unit"] != unit:
        p.append(f"{what}:signal {r['signal']!r} 與單位 {r['unit']!r} 不一致")
    pair = all(isinstance(r[k], list) and len(r[k]) == 2 and all(_num(x) for x in r[k]) for k in ("eng", "raw"))
    if not pair or not (r["eng"][0] < r["eng"][1] and r["raw"][0] < r["raw"][1]):
        return p + [f"{what}:eng / raw 必須是 [下限, 上限] 且下限 < 上限"]
    (r0, r1), (e0, e1) = r["raw"], r["eng"]
    if r1 != RAW_RATED:
        p.append(f"{what}:額定上限原始值應為 {RAW_RATED},實際 {r1}")
    bipolar = e0 < 0
    if bipolar and (r0 != -r1 or e0 != -e1):
        p.append(f"{what}:雙極性量程的原始值 / 工程值須對稱")
    if not bipolar and r0 != 0:
        p.append(f"{what}:單極性量程的原始值下限應為 0,實際 {r0}")

    def near(raw, eng, label):
        want = scale(r, raw)
        if abs(want - eng) > 0.005:
            p.append(f"{what}:{label}原始值 {raw} 換算為 {want:.4g} {r['unit']},表中寫 {eng}")

    o = r["over"]
    if not (isinstance(o, dict) and _int(o.get("max")) and _num(o.get("eng")) and o["max"] > r1):
        p.append(f"{what}:over 必須是 {{max, eng}} 且 max > 額定上限")
    else:
        near(o["max"], o["eng"], "上衝上限")
        if r["overflow"] != [o["max"] + 1, 32767]:
            p.append(f"{what}:上溢範圍應為 [{o['max'] + 1}, 32767],實際 {r['overflow']}")
    u = r["under"]
    if u is not None:
        if not (isinstance(u, dict) and _int(u.get("min")) and _num(u.get("eng")) and u["min"] < r0):
            p.append(f"{what}:under 必須是 {{min, eng}} 且 min < 額定下限")
            u = None
        else:
            near(u["min"], u["eng"], "下衝下限")
    uf = r["underflow"]
    if uf is not None:
        floor = u["min"] if u else r0
        ok = isinstance(uf, list) and len(uf) == 2 and uf[0] == -32768 and _int(uf[1]) and uf[1] < floor
        if ok and d == "in":
            ok = uf[1] == floor - 1  # 輸入:下溢緊接在下衝(或額定)範圍之下
        if not ok:
            p.append(f"{what}:下溢範圍 {uf} 必須是 [-32768, 低於 {floor}]" + ("(輸入須緊接)" if d == "in" else ""))
    wb = r.get("wire_break_below")
    if wb is not None and (r["signal"] != "current" or e0 <= 0 or not u or wb != u["min"]):
        p.append(f"{what}:斷線判斷只用於 4–20 mA 這類有活零點的電流量程,且應等於下衝下限")
    ref_ok(what, r["ref"])
    return p


# ---------------------------------------------------------------- 載入與查詢
@lru_cache(maxsize=None)
def _raw(name):
    if name not in CATALOGS:
        raise STError(f"unknown hardware catalog {name!r}; available: {', '.join(CATALOGS)}")
    with open(os.path.join(HERE, f"{name}.json"), encoding="utf-8") as f:
        return json.load(f)


def raw_data(name="s7_1200"):
    """型錄 JSON 的複本(測試改壞資料用,不影響快取)。"""
    return copy.deepcopy(_raw(name))


@lru_cache(maxsize=None)
def load(name="s7_1200"):
    data = _raw(name)
    problems = validate(data)
    if problems:
        raise STError(f"hardware catalog {name} is inconsistent: " + "; ".join(problems[:5]))
    return Catalog(data)


class Catalog:
    """展開後的型錄:cpus(每個版本一筆)、modules(SM + SB)、positions(位置 → 預設起始位元組)。"""

    def __init__(self, data):
        self.data = data
        self.name = data["catalog"]
        self.title = data["title"]
        self.profile = data["profile"]
        self.sources = data["sources"]
        self.reserve = data["reserve_bytes"]
        self.ranges = data["analog_ranges"]
        self.positions = {pos["place"]: pos for pos in data["positions"]}
        self.slots = sorted(x for x in self.positions if isinstance(x, int))
        self.cpus = []
        for c in data["cpus"]:
            for v in c["variants"]:
                e = {k: val for k, val in c.items() if k != "variants"}
                e.update(type="cpu", id=f"{c['family']} {v['variant']}", name=f"{c['family']} {v['variant']}", **v)
                self.cpus.append(e)
        self.modules = [dict(m) for m in data["modules"]]
        self.entries = self.cpus + self.modules
        self._keys = []
        for e in self.entries:
            keys = {_norm(e["id"]), _norm(e["name"]), _norm(e["order_no"])}
            keys |= {_norm(x) for x in e.get("alt_order_nos", [])}
            keys |= {k[3:] for k in keys if k.startswith("CPU")}
            self._keys.append((keys, e))

    def of_type(self, typ):
        return [e for e in self.entries if e["type"] == typ]

    def find(self, query):
        """型號代號、完整名稱或訂貨號(不分大小寫、空白與連字號,Relay = RLY);唯一的部分比對也可以。"""
        q = _norm(query)
        if not q:
            raise STError("請指定硬體型號或訂貨號")
        hit = [e for keys, e in self._keys if q in keys]
        if not hit:
            hit = [e for keys, e in self._keys if any(q in k for k in keys)]
        if len(hit) == 1:
            return hit[0]
        if hit:
            names = "、".join(e["id"] for e in hit[:12])
            raise STError(f"硬體型號 {query!r} 不明確,符合 {len(hit)} 個:{names}")
        raise STError(f"型錄中沒有硬體型號 {query!r}(plc-st hw list 列出全部;CPU 請寫版本,例:CPU 1214C DC/DC/DC)")

    def cpu_slots(self, cpu):
        """CPU 可用的擴充模組插槽號(CPU 1211C 沒有)。"""
        return self.slots[:cpu["max_sm"]]

    def place_for(self, entry, slot=None):
        if entry["type"] == "sm":
            slot = self.slots[0] if slot is None else slot
            if slot not in self.slots:
                raise STError(f"擴充模組插槽必須是 {self.slots[0]}–{self.slots[-1]},實際 {slot!r}")
            return slot
        if slot is not None:
            raise STError(f"{entry['id']} 不是擴充模組(SM),不能指定插槽")
        return "cpu" if entry["type"] == "cpu" else "sb"

    def default_io(self, entry, slot=None):
        """依預設位址表列出每種 I/O 的位址範圍(位元組定址,TIA 寫法 %I0.0 / %IW64)。"""
        place = self.place_for(entry, slot)
        pos = self.positions[place]
        rows = []
        for kind in KINDS:
            n = entry["io"].get(kind)
            if not n:
                continue
            area, cls = AREA[kind]
            start = pos[cls]
            if cls == "digital":
                last = start * 8 + n - 1
                first_s, last_s = f"%{area}{start}.0", f"%{area}{last // 8}.{last % 8}"
            else:
                first_s, last_s = f"%{area}W{start}", f"%{area}W{start + 2 * (n - 1)}"
            rows.append({"kind": kind, "count": n, "area": area, "start": start, "bytes": io_bytes(kind, n),
                         "first": first_s, "last": last_s, "place": place, "label": pos["label"],
                         "basis": pos["basis"][cls]})
        return rows

    def range_info(self, entry, kind):
        """類比通道可選的量程(名稱 → 定義)。"""
        return {nm: self.ranges[DIRECTION[kind]][nm] for nm in entry.get("ranges", {}).get(kind, [])}

    def source_line(self):
        return "、".join(f"{s['title']} {s['edition']}({s['doc']})" for s in self.sources.values())


# ---------------------------------------------------------------- 顯示(CLI / 文件)
def _w(s):
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(s))


def _table(rows, right=()):
    """rows[0] 為標題;依顯示寬度(中文 2 格)對齊。right:靠右的欄位索引。"""
    widths = [max(_w(r[i]) for r in rows) for i in range(len(rows[0]))]
    out = []
    for r in rows:
        cells = []
        for i, c in enumerate(r):
            pad = " " * (widths[i] - _w(c))
            cells.append(pad + str(c) if i in right else str(c) + pad)
        out.append("  " + "  ".join(cells).rstrip())
    return out


def _io_text(io):
    return " + ".join(f"{k} {io[k]}" for k in KINDS if io.get(k))


def _bytes_text(e):
    parts = []
    for area in ("I", "Q"):
        n = sum(io_bytes(k, e["io"][k]) for k in KINDS if e["io"].get(k) and AREA[k][0] == area)
        if n:
            parts.append(f"{area} {n} B")
    return " + ".join(parts)


def _num_text(x):
    return f"{x:g}"


def range_text(name, r):
    """`4-20mA  0…27648 = 4…20 mA;上衝到 32511(22.81 mA)、下衝到 -4864(1.185 mA);低於 -4864 表示斷線`"""
    (r0, r1), (e0, e1) = r["raw"], r["eng"]
    s = f"{r0}…{r1} = {_num_text(e0)}…{_num_text(e1)} {r['unit']}"
    s += f";上衝到 {r['over']['max']}({_num_text(r['over']['eng'])} {r['unit']})"
    if r["under"]:
        s += f"、下衝到 {r['under']['min']}({_num_text(r['under']['eng'])} {r['unit']})"
    if r.get("note"):
        s += f";{r['note']}"
    return s


def format_list(cat, typ=None):
    lines = [f"{cat.title} · Profile {cat.profile}",
             f"來源:{cat.source_line()} · 全部待實機(未經實機確認)", ""]
    if typ in (None, "cpu"):
        rows = [("型號", "訂貨號", "DI", "DQ", "AI", "AQ", "SM", "SB", "5V mA", "寬 mm")]
        for c in cat.cpus:
            rows.append((c["id"], c["order_no"], *(c["io"].get(k, 0) for k in KINDS),
                         c["max_sm"], c["max_sb"], c["bus_ma"], c["size_mm"][0]))
        lines += [f"CPU {len(cat.cpus)} 種(SM = 可接擴充模組數,SB = 訊號板數)"] + _table(rows, right=range(2, 10)) + [""]
    for t, head in (("sm", "擴充模組 SM {n} 種(CPU 右側插槽 2–9;CPU 1211C 不能接、1212C 最多 2 個)"),
                    ("sb", "訊號板 SB {n} 種(裝在 CPU 正面,每個 CPU 1 個)")):
        if typ not in (None, t):
            continue
        mods = cat.of_type(t)
        rows = [("代號", "訂貨號", "I/O", "佔用位址", "5V mA", "寬 mm")]
        for m in mods:
            rows.append((m["id"], m["order_no"], _io_text(m["io"]), _bytes_text(m), m["bus_ma"], m["size_mm"][0]))
        lines += [head.format(n=len(mods))] + _table(rows, right=(4, 5)) + [""]
    if typ is None:
        lines += ["預設位址(TIA Portal 加入時自動配置,可在裝置組態變更;推定 = 依規律推定,須在實機確認)"]
        rows = [("位置", "數位起始", "類比起始", "依據(數位 / 類比)")]
        for pl in ["cpu", "sb"] + cat.slots:
            pos = cat.positions[pl]
            rows.append((pos["label"], f"%I{pos['digital']}.0 / %Q{pos['digital']}.0",
                         f"%IW{pos['analog']} / %QW{pos['analog']}",
                         f"{pos['basis']['digital']} / {pos['basis']['analog']}"))
        lines += _table(rows) + [""]
        lines.append("詳細:plc-st hw show <型號或訂貨號> [--slot N];完整型錄與類比值表:docs/hardware_catalog.md")
    return "\n".join(lines).rstrip() + "\n"


def show_data(cat, entry, slot=None):
    """`plc-st hw show --json` 與 Web(H3)共用的資料:型錄欄位 + 預設位址 + 類比量程定義。"""
    out = {k: v for k, v in entry.items()}
    out["default_io"] = cat.default_io(entry, slot)
    out["analog_ranges"] = {k: cat.range_info(entry, k) for k in DIRECTION if entry["io"].get(k)}
    if entry["type"] == "cpu":
        out["slots"] = cat.cpu_slots(entry)
    out["profile"] = cat.profile
    out["source"] = cat.source_line()
    out["verified"] = cat.data["verified"]
    return out


def catalog_data(cat=None):
    """`GET /api/hw/catalog`(E11 H3 機架視圖的組態下拉選單):每個型號的種類、I/O 點數、寬度、5 V 匯流排電流,
    CPU 另有可接的插槽與訊號板數;模型圖在 `/hw/<型錄>/index.json`(H0)。"""
    cat = cat or load()

    def item(e):
        d = {"id": e["id"], "type": e["type"], "name": e["name"], "order_no": e["order_no"], "io": e["io"],
             "width_mm": e["size_mm"][0], "bus_ma": e["bus_ma"]}
        if e["type"] == "cpu":
            d.update(family=e["family"], variant=e["variant"], max_sm=e["max_sm"], max_sb=e["max_sb"],
                     slots=cat.cpu_slots(e))
        return d
    return {"catalog": cat.name, "title": cat.title, "profile": cat.profile, "verified": cat.data["verified"],
            "notice": cat.data["notice"], "source": cat.source_line(), "slots": cat.slots,
            "cpu": [item(e) for e in cat.cpus], "sm": [item(e) for e in cat.of_type("sm")],
            "sb": [item(e) for e in cat.of_type("sb")], "images": f"/hw/{cat.name}/index.json"}


def format_show(cat, entry, slot=None):
    t = entry["type"]
    head = entry["id"] if entry["name"] == entry["id"] else f"{entry['id']}({entry['name']})"
    lines = [f"{head}  訂貨號 {entry['order_no']}"]
    if entry.get("alt_order_nos"):
        lines[-1] += f"(舊訂貨號 {'、'.join(entry['alt_order_nos'])})"
    lines.append(f"  類型:{TYPE_LABEL[t]} · Profile {cat.profile}")
    lines.append("  I/O:" + " · ".join(f"{KIND_LABEL[k]} {k} {entry['io'][k]} 點" for k in KINDS if entry["io"].get(k)))
    io = cat.default_io(entry, slot)
    where = io[0]["label"]
    lines.append(f"  預設位址({where};TIA Portal 自動配置,可在裝置組態變更):")
    rows = [(r["kind"], f"{r['count']} 點", f"{r['first']} – {r['last']}" if r["count"] > 1 else r["first"],
             f"{r['bytes']} 位元組", r["basis"]) for r in io]
    lines += ["  " + x for x in _table(rows, right=(1,))]
    for k in DIRECTION:
        info = cat.range_info(entry, k)
        if not info:
            continue
        grp = entry.get("range_group")
        lines.append(f"  {KIND_LABEL[k]}量程" + (f"(每 {grp} 通道一組設定)" if grp and k == "AI" else "") + ":")
        lines += ["  " + x for x in _table([(nm, range_text(nm, r)) for nm, r in info.items()])]
    if entry.get("resolution"):
        lines.append(f"  解析度:{entry['resolution']}")
    if t == "cpu":
        sl = cat.cpu_slots(entry)
        lines.append("  擴充:" + (f"擴充模組 SM 最多 {entry['max_sm']} 個(插槽 {sl[0]}–{sl[-1]})" if sl else "不能接擴充模組 SM")
                     + f"、訊號板 {entry['max_sb']} 個、通訊模組 {entry['max_cm']} 個")
        lines.append(f"  電源:5 V 背板匯流排可供 {entry['bus_ma']} mA、24 V 感測器電源 {entry['sensor_ma']} mA")
    else:
        lines.append(f"  5 V 背板匯流排耗電:{entry['bus_ma']} mA")
    w, h, d = entry["size_mm"]
    lines.append(f"  尺寸:{w} × {h} × {d} mm(寬 × 高 × 深)")
    if entry.get("note"):
        lines.append(f"  說明:{entry['note']}")
    lines.append(f"  來源:{cat.source_line()} {entry['ref'].split(' ', 1)[1]} · {cat.data['verified']}")
    if t == "sm" and slot is None:
        lines.append("  (位址以插槽 2 顯示;其他插槽加 --slot N)")
    return "\n".join(lines) + "\n"


def markdown(cat=None):
    """docs/hardware_catalog.md 的內容(由 tools/build_hw_doc.py 寫入;測試比對一致)。"""
    cat = cat or load()
    src = next(iter(cat.sources.values()))
    L = [f"# 硬體型錄:{cat.title}", "",
         "> 本檔由 `plc_st/hardware/s7_1200.json` 產生(`python tools/build_hw_doc.py`),請勿手動修改。",
         f"> 數字摘自 [{src['title']} {src['edition']}({src['doc']})]({src['url']}),表號見每列「來源」;"
         f"**全部尚未在實機上確認(待實機)**。",
         f"> {cat.data['notice']}", "",
         "用途:E11「S7-1200 機型與模組」的資料基礎。H2 機架組態依此配置位址並與點位表交叉檢查,H3 機架視圖依此畫出模組與通道燈號。"
         "指令列:`plc-st hw list`、`plc-st hw show \"CPU 1214C DC/DC/DC\"`、`plc-st hw show \"SM 1231 AI4\" --slot 3`。", "",
         "## CPU", "",
         "| 型號 | 訂貨號 | DI | DQ | AI | AQ | 擴充模組 SM | 訊號板 | 通訊模組 | 5 V 匯流排可供 | 24 V 感測器電源 | 寬 × 高 × 深 mm | 來源 |",
         "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|"]
    for c in cat.cpus:
        L.append(f"| {c['id']} | {c['order_no']} | " + " | ".join(str(c["io"].get(k, 0)) for k in KINDS)
                 + f" | {c['max_sm']} | {c['max_sb']} | {c['max_cm']} | {c['bus_ma']} mA | {c['sensor_ma']} mA | "
                 + " × ".join(map(str, c["size_mm"])) + f" | {c['ref']} |")
    notes = [c for c in cat.data["cpus"] if c.get("note")]
    L.append("")
    for c in notes:
        L.append(f"- {c['family']}:{c['note']}。")
    L += ["- CPU 內建類比輸入為 0–10 V(原始值 0…27648),CPU 1215C / 1217C 內建類比輸出為 0–20 mA(原始值 0…27648)。", ""]
    for t, title in (("sm", "擴充模組 SM(CPU 右側插槽 2–9)"), ("sb", "訊號板 SB(裝在 CPU 正面)")):
        L += [f"## {title}", "",
              "| 代號 | 名稱 | 訂貨號 | I/O | 佔用位址 | 類比量程 | 5 V 匯流排耗電 | 寬 mm | 來源 |",
              "|---|---|---|---|---|---|---:|---:|---|"]
        for m in cat.of_type(t):
            rg = "; ".join(f"{k}:" + " / ".join(m["ranges"][k]) for k in m.get("ranges", {}))
            if m.get("range_group"):
                rg += f"(每 {m['range_group']} 通道一組)"
            order = m["order_no"] + "".join(f"(舊 {x})" for x in m.get("alt_order_nos", []))
            note = f"<br>{m['note']}" if m.get("note") else ""
            L.append(f"| {m['id']} | {m['name']}{note} | {order} | {_io_text(m['io'])} | {_bytes_text(m)} | "
                     f"{rg or '—'} | {m['bus_ma']} mA | {m['size_mm'][0]} | {m['ref']} |")
        L.append("")
    L += ["## 預設位址", "",
          f"每個位置預留數位 {cat.reserve['digital']} 位元組、類比 {cat.reserve['analog']} 位元組;"
          f"程序映像區 I / Q 各 {cat.data['process_image_bytes']} 位元組。",
          "", "| 位置 | 數位起始 | 類比起始 | 依據(數位 / 類比) | 手冊出處 |", "|---|---|---|---|---|"]
    for pl in ["cpu", "sb"] + cat.slots:
        pos = cat.positions[pl]
        L.append(f"| {pos['label']} | %I{pos['digital']}.0 / %Q{pos['digital']}.0 | %IW{pos['analog']} / %QW{pos['analog']} | "
                 f"{pos['basis']['digital']} / {pos['basis']['analog']} | {pos.get('ref', '—')} |")
    L.append("")
    L += [f"- {x}" for x in cat.data["address_notes"]]
    L += ["", "範例(CPU 1214C):DI 14 點 %I0.0–%I1.5、DQ 10 點 %Q0.0–%Q1.1、AI 2 點 %IW64–%IW66;"
          "插槽 2 的 SM 1221 DI16 為 %I8.0–%I9.7;插槽 3 的 SM 1231 AI4 為 %IW112–%IW118(推定)。", ""]
    L += ["## 類比值表示", "",
          f"S7 類比值以 {RAW_RATED} 為額定滿刻度:電壓 -{RAW_RATED}…{RAW_RATED}、電流 0…{RAW_RATED}。"
          "工程值 = 額定範圍線性換算(測試確認表中每個上衝 / 下衝工程值都等於線性換算結果,誤差 ≤ 0.005)。", ""]
    for d, title in (("in", "輸入"), ("out", "輸出")):
        L += [f"### {title}", "", "| 量程 | 額定範圍(原始值 = 工程值) | 上衝 | 下衝 | 上溢 | 下溢 | 說明 | 來源 |",
              "|---|---|---|---|---|---|---|---|"]
        for nm, r in cat.ranges[d].items():
            u = r["under"]
            L.append(f"| {nm} | {r['raw'][0]}…{r['raw'][1]} = {_num_text(r['eng'][0])}…{_num_text(r['eng'][1])} {r['unit']} | "
                     f"到 {r['over']['max']}({_num_text(r['over']['eng'])} {r['unit']}) | "
                     + (f"到 {u['min']}({_num_text(u['eng'])} {r['unit']})" if u else "—") + " | "
                     + f"{r['overflow'][0]}…{r['overflow'][1]} | "
                     + (f"{r['underflow'][0]}…{r['underflow'][1]}" if r["underflow"] else "—")
                     + f" | {r.get('note', '')} | {r['ref']} |")
        L.append("")
    L += ["## 待實機確認", "",
          "- 插槽 3–9 與插槽 2 類比模組的預設位址(推定)。",
          "- 實驗室實際的 CPU 版本、韌體與擴充模組型號(使用者尚未提供;原型為 CPU 1214C DC/DC/DC + SM 1221 DI16 / SM 1222 DQ16 / "
          "SM 1231 AI4,另加 SM 1232 AQ2)。",
          "- 本表依 03/2014 版手冊(CPU 韌體 V4.0);實驗室若為較新韌體,點數、訂貨號與預設位址請以 TIA Portal 的硬體目錄與裝置總覽為準。", ""]
    return "\n".join(L)
