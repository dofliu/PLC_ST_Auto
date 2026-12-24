"""人的回答文字 → 規格欄位(確定性,不經 LLM)。E15 的 `spec refine` 與「規格」頁待確認問題使用。

原則(F2 功能測試發現舊規則會寫錯:`T#10m` → 10 秒、`1,500` → 1、「不是 NC,是 NO」→ NC、「是錯的」→ 互鎖已確認):
**看得懂、而且只有一種解讀才寫回**;有歧義(範圍、多個數字、「A 或 B」)、看起來還沒定案(「待現場確認」「確認後再回覆」)、
或看不懂 → 不寫,欄位維持 TBD,並用一句話說明原因與建議寫法。寧可多問一次,也不要把急停極性或互鎖寫錯。

每個 parse_xxx(文字, …) 回傳 (寫回的欄位 dict, 說明 list);說明不為空 = 有內容沒有採用。
"""
import re
import unicodedata

from .lexer import STError

_PENDING = re.compile(r"待(?:現場|業主|廠商|客戶)?(?:確認|定|查|補|議|討論)|不確定|未定|尚未|還沒|不知道|不清楚|再(?:確認|回覆|查|議|討論|說)|請(?:問|示|教)"
                      r"|確認中|確認後|\bTB[DC]\b|\bN/?A\b|no idea|not sure|unknown|don'?t know|to be (?:confirmed|decided)|\?\s*$", re.I)
_CORRECT = re.compile(r"(?:改成|改為|改用|改到|改|而是|應該是|應為|應是|更正為|instead)\s*")
_NUM = r"[-+]?(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)?(?:(?<=\d)\.\d+|(?<![\d.])\.\d+)?(?:(?<=\d)[eE][-+]?\d+)?"
_NUMBER = re.compile(r"(?<![A-Za-z0-9_.#%$])(" + _NUM + r")")      # 不用 \w:中文字也算 \w,「低於20%」會漏掉
_CN = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_UNIT = (r"%|°[CF]|度[CF]?|攝氏度?|barg?|mbar|kPa|MPa|Pa|psi|kg/cm2|rpm|kHz|Hz|mm/s|m/s|mm|cm|km|m3/h|m3/min|L/min|LPM|L/h|mL|L|m|kWh|kW|MW|W|kg|mA|mV|kV"
         r"|A|V|ppm|pH|NTU|公尺|公分|公釐|公升|公斤|公克|公噸|噸|kN|N|g|t|K|次|台|轉|毫秒|秒鐘?|分鐘?|小時|msec|ms|sec|min|s|h")
_UNIT_AFTER = re.compile(r"\s*(" + _UNIT + r")(?![A-Za-z0-9])")
_DUR = re.compile(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)\s*(毫秒|msec|ms|小時|hours?|hrs?|h|分鐘|分|minutes?|mins?|m|秒鐘|秒|seconds?|secs?|s|天|日|days?|d)(?![A-Za-z])", re.I)
_DUR_S = {"毫": 0.001, "ms": 0.001, "小": 3600, "h": 3600, "分": 60, "m": 60, "秒": 1, "s": 1, "天": 86400, "日": 86400, "d": 86400}
_YES = re.compile(r"^(?:確認|確定|同意|正確|是|是的|對|對的|沒錯|沒問題|可以|好|ok|okay|yes|y|confirm(?:ed)?|agree(?:d)?|correct|right)(?:無誤)?[。.!!\s]*$", re.I)


def normalize(text):
    """全形 → 半形、各種負號 → `-`、中文數字(後面接單位時)→ 阿拉伯數字。"""
    s = unicodedata.normalize("NFKC", str(text or "")).replace("\u2212", "-").replace("\u2010", "-").replace("\u2011", "-").strip()
    s = re.sub(r"百分之\s*([零〇一二兩三四五六七八九十百]+|\d+(?:\.\d+)?)", lambda m: _cn(m.group(1)) + "%", s)
    s = re.sub(r"(?<![第零〇一二兩三四五六七八九十百千])([零〇一二兩三四五六七八九十百千]+)(?=\s*(?:%|成|度|°|毫秒|秒|分|小時|天|rpm|bar|公[尺分釐升斤噸]|$))", lambda m: _cn(m.group(1)), s)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*個?(小時|分鐘|分|天)半", lambda m: _fmt(float(m.group(1)) + 0.5) + m.group(2), s)
    s = re.sub(r"半\s*個?(小時|分鐘|天)", r"0.5\1", s)
    s = re.sub(r"(?:負|零下)\s*(?=\d)", "-", s)
    return re.sub(r"(\d+(?:\.\d+)?)\s*成(?![\u4e00-\u9fff])", lambda m: _fmt(float(m.group(1)) * 10) + "%", s)


def _cn(t):
    """「八十」→ 80、「一百二十」→ 120;一般數字原樣。"""
    if re.fullmatch(r"\d+(?:\.\d+)?", t):
        return t
    total, cur = 0, 0
    for ch in t:
        if ch in _CN:
            cur = cur * 10 + _CN[ch] if cur and ch not in "十百千" else _CN[ch]
        else:
            total += (cur or 1) * {"十": 10, "百": 100, "千": 1000}[ch]
            cur = 0
    return str(total + cur)


def _fmt(v):
    return f"{v:.10g}"


def _num(s):
    v = float(s.replace(",", ""))
    return int(v) if v.is_integer() and abs(v) < 1e15 else v


def _latest(s):
    """「不是 70,改成 80」「原本 NC,改為 NO」:只看最後一次更正之後的內容;沒有更正語氣 → 原文。"""
    ms = list(_CORRECT.finditer(s))
    if ms and s[ms[-1].end():].strip():
        return s[ms[-1].end():].strip()
    m = re.search(r"不是[^,;。]*[,;。\s]+(?:是|為)\s*(.+)$", s)
    return m.group(1).strip() if m else s


def _drop_negated(s, pat):
    """去掉被否定的項目(「不是 NC」「沒有安全繼電器」「not hardwired」),留下真正的主張。"""
    return re.sub(r"(?:不是|不用|不需要|不|並非|非|沒有|無|not|no)\s*(?:" + pat + r")", " ", s, flags=re.I)


def _pending(s):
    return ["看起來還沒有定案,維持 TBD(定案後再回答)"] if _PENDING.search(s) else []


def _strip_ordinals(s):
    return re.sub(r"第\s*\d+\s*(?:[段頁章節項點號台組級版次條列行圖表])?|(?<=[圖表頁])\s*\d+(?:[-.]\d+)*", " ", s)


# 硬體型號與標準編號(CPU 1214C、SM 1231、S7-1200、1756-L83E、IEC 61131-3)不是數值來源(PR #119 審查:LEVEL_LOW = 1214 mm 引用「CPU 1214C」)。
# 寧可少遮:後面接單位的(「PS 500 kPa」)、不到三位數的(「CP 3 bar」)都當成數值。
_MORE_UNITS = (r"mmH2O|mmHg|mmAq|cmH2O|inH2O|inch|in|ft|lbs?|HP|kVA|VA|VAC|VDC|Nm|N\.m|kΩ|Ω|[mM]?ohm|bpm|pcs|pc|cc|cP|cSt|m2|m3|cm2|mm2|kJ|J"
               r"|dB|dBA|lux|lx|mS/cm|uS/cm|mS|uS|mg/L|mg|um|uA|tons?|x|st|nd|rd|th")
_ANY_UNIT = r"(?:" + _UNIT + r"|" + _MORE_UNITS + r")"
_MODEL = re.compile(r"(?<![A-Za-z0-9])(?:(?:CPU|SM|SB|CM|CP|CB|IM|PS|ET|FX|IEC|ISO|EN|UL|CNS|IEEE|NFPA|RS)[\s-]*|(?:型號|型式|料號)\s*:?\s*|[Mm]odel\s*|[Pp]art\s*[Nn]o\.?\s*)"
                    r"(?!\d+(?:\.\d+)?\s*" + _ANY_UNIT + r"(?![A-Za-z0-9]))\d{3,}[A-Za-z0-9]*(?:[-/.][A-Za-z0-9]+)*"
                    r"|(?<![A-Za-z0-9.])\d+-[A-Za-z]+\d[A-Za-z0-9]*(?:-[A-Za-z0-9]+)*")
_HYPHEN_ID = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]*)-\d[A-Za-z0-9]*(?:[-.][A-Za-z0-9]+)*")        # S7-1200、VLT-5000、ISA-18.2、SOP-CV-02
_SUFFIX = re.compile(_ANY_UNIT + r"(?![A-Za-z0-9])", re.I)                 # `50Kg`、`20BAR`:現場寫法大小寫不一


def mask_models(s):
    """硬體型號 / 標準編號換成等長的空白(位置不變)。"""
    s = _MODEL.sub(lambda m: " " * len(m.group(0)), s)
    unit = lambda t: re.fullmatch(_ANY_UNIT + r"|[CFK]", t)  # noqa: E731  「0 V-10 V」的 V 是單位,不是編號開頭
    return _HYPHEN_ID.sub(lambda m: m.group(0) if unit(m.group(1)) else " " * len(m.group(0)), s)


def _glued_id(s, a, b):
    """數字後面緊接的英文字母不是單位(`1214C`、`83E`、`2in1`)→ 是識別字的一部分。溫度簡寫 C / F / K 只接受三位數以內(`32C`)。"""
    if not re.match(r"[A-Za-z]", s[b:b + 1]):
        return False
    if _SUFFIX.match(s, b) or _DUR.match(s, a):
        return False
    return not (re.match(r"[CFK](?![A-Za-z0-9])", s[b:]) and len(re.match(r"[-+]?(\d*)", s[a:]).group(1)) <= 3)


def _numbers(s):
    """[(數值, 起點, 終點)];識別字內的數字(LEVEL2、%I0.1)、硬體型號與標準編號(CPU 1214C、S7-1200)不算。"""
    out, s = [], mask_models(s)
    for m in _NUMBER.finditer(s):
        t = m.group(1)
        if re.search(r"\d", t) and not _glued_id(s, m.start(1), m.end(1)):
            out.append((_num(t), m.start(1), m.end(1)))
    return out


def _is_range(s):
    return re.search(r"\d\s*(?:%|°[CF]|度|[A-Za-z]{0,4}|秒|分鐘?|小時)?\s*(?:~|\u2013|\u2014|到|至|\bto\b|(?<=[\d%])-(?=\s*\d))\s*\d", s, re.I) is not None


_REMARK = re.compile(r"\(([^()]*)\)")


def _drop_remarks(s, hyst=None):
    """去掉括號裡的補充說明 —— 只有在說明裡的數字都與答案一致(就是同一個數值,或數值 ± 回差)時才去掉(E17):
    「60 %,回差 20(降到 40 % 關排水閥)」是同一件事;「85 %(現場改成 90 %)」「0.8 (即 80%)」不一致 → 原樣保留,由後面判為有歧義。"""
    main = _REMARK.sub(" ", s)
    vals = {n[0] for n in _numbers(main)}
    if main == s or len(vals) != 1:
        return s
    v = next(iter(vals))
    ok = [v] + ([v - hyst, v + hyst] if hyst else [])
    same = all(any(abs(n[0] - o) < 1e-9 for o in ok) for r in _REMARK.findall(s) for n in _numbers(r))
    return main if same else s


def _norm_unit(u):
    t = str(u or "").strip().lower()
    return {"度": "°c", "度c": "°c", "攝氏": "°c", "攝氏度": "°c", "°": "°c", "℃": "°c", "c": "°c", "percent": "%", "l/min": "lpm", "秒": "s", "秒鐘": "s", "sec": "s",
            "分": "min", "分鐘": "min", "小時": "h", "毫秒": "ms", "msec": "ms"}.get(t, t)


def parse_setpoint(text, unit="", need_hysteresis=False):
    """設定值(+ 回差、單位)。例:`20 %,回差 5`、`1,500 rpm`、`20 ± 5`、`不是 70,改成 80`、`20,沒有回差`。"""
    s, out = normalize(text), {}
    if _pending(s):
        return out, _pending(s)
    notes, hyst = [], None
    pm = re.search(r"(?:±|\+/-)\s*(\d+(?:\.\d+)?)\s*(?:%|[A-Za-z°]+)?", s)
    if pm:
        hyst, s = _num(pm.group(1)), s[:pm.start()] + " " + s[pm.end():]
    word = r"(?:回差|遲滯|磁滯|hysteresis|dead\s*band)"
    hm = re.search(word + r"\s*(?:值|量)?\s*(?:[:=]|為|是|約|大約|設|設定|取)*\s*([-+]?\d+(?:\.\d+)?)\s*(?:%|°[CF]|度|[A-Za-z/]+\d?)?", s, re.I)
    nm = re.search(r"(?:沒有|無|不需要?|不用|no)\s*" + word + r"|" + word + r"\s*(?:[:=]|為|是)?\s*(?:無|沒有|不需要|none)", s, re.I)
    if hm:
        hyst, s = _num(hm.group(1)), s[:hm.start()] + " " + s[hm.end():]
    elif nm:
        hyst, s = 0, s[:nm.start()] + " " + s[nm.end():]
    s = _drop_remarks(_strip_ordinals(_latest(s)), hyst)
    nums = _numbers(s)
    if _is_range(s):
        notes.append("回答是一個範圍,設定值只能有一個數值;請寫單一數值(例:80 %,回差 5)")
    elif not nums:
        if hyst is None:
            notes.append("回答中找不到數值;請寫數值與單位(例:80 %)")
    elif len({n[0] for n in nums}) > 1:
        notes.append(f"回答中有多個數字({'、'.join(_fmt(n[0]) for n in nums)}),無法判斷哪一個是設定值;請只寫一個數值")
    else:
        out["value"] = nums[0][0]
        for _, _, b in nums:
            um = _UNIT_AFTER.match(s, b)
            if um:
                got = um.group(1)
                if not str(unit or "").strip() or str(unit).strip().upper() == "TBD":
                    out["unit"] = got
                elif _norm_unit(got) != _norm_unit(unit):
                    out["unit"] = got                    # 數值與單位要成對:以人寫的為準,並提醒
                    notes.append(f"單位由 {unit} 改為 {got}(依回答);若要維持 {unit},請換算後重新回答")
                break
    if hyst is not None:
        if hyst < 0:
            notes.append("回差不可為負數")
        else:
            out["hysteresis"] = hyst
    elif need_hysteresis and "value" in out:
        notes.append("沒有回答回差(例:20 %,回差 5;不需要就寫「沒有回差」)")
    return out, notes


def parse_seconds(text):
    """時間 → 秒。例:`30 秒`、`1 分 30 秒`、`1.5 min`、`T#1m30s`、`00:01:30`、`500 ms`;只有數字 = 秒。"""
    s = normalize(text)
    if _pending(s):
        return {}, _pending(s)
    s = _strip_ordinals(_latest(s))
    main = _REMARK.sub(" ", s)
    if main != s and _DUR.search(main):                      # 括號裡是補充說明(「5 秒(運轉中連續 5 秒沒有壓力也算失敗)」)→ 時間相同才去掉
        got, notes = parse_seconds(main)
        if got and all(abs(_num(d.group(1)) * _dur_factor(d.group(2)) - got["seconds"]) < 1e-9 for r in _REMARK.findall(s) for d in _DUR.finditer(r)) \
                and not any(_numbers(_DUR.sub(" ", r)) for r in _REMARK.findall(s)):
            return got, notes
    if re.search(r"\d\s*(?:次|個)?\s*(?:掃描|週期|周期|scan|cycle)", s, re.I):
        return {}, ["回答是掃描週期數,逾時要用時間(例:30 秒)"]
    m = re.search(r"\b(?:T|TIME|LT|LTIME)#([\d.a-z_]+)", s, re.I)
    if m:
        s = re.sub(r"(?<=[a-z])(?=\d)", " ", m.group(1).replace("_", ""), flags=re.I)
    m = re.fullmatch(r"\D*?(\d{1,2}):(\d{2}):(\d{2})\D*", s)
    if m:
        return {"seconds": int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))}, []
    if re.search(r"\d:\d", s):
        return {}, ["「時:分」或「分:秒」無法判斷;請寫單位(例:1 分 30 秒)"]
    if _is_range(s):
        return {}, ["回答是一個範圍,逾時只能有一個數值(例:10 秒)"]
    ds = list(_DUR.finditer(s))
    if ds:
        rest = _DUR.sub(" ", s)
        gaps = [s[a.end():b.start()].strip(" 又零") for a, b in zip(ds, ds[1:])]
        k = [_dur_factor(d.group(2)) for d in ds]
        if any(gaps) or any(b >= a for a, b in zip(k, k[1:])) or _numbers(rest):
            return {}, ["回答中有多個時間或數字,無法判斷;請只寫一個時間(例:1 分 30 秒)"]
        v = sum(float(d.group(1)) * f for d, f in zip(ds, k))
        return {"seconds": _num(_fmt(v))}, []
    nums = _numbers(s)
    if len({n[0] for n in nums}) == 1:
        v = nums[0][0]
        return ({"seconds": v}, []) if v >= 0 else ({}, ["逾時不可為負數"])
    return {}, ["回答中有多個數字,無法判斷" if nums else "回答中找不到時間;請寫數值與單位(例:30 秒)。不需要這個逾時請在規格表格刪除"]


def _dur_factor(u):
    u = u.lower()
    return _DUR_S["ms"] if u.startswith("ms") else _DUR_S[u[0]]


_NC = r"(?<![A-Za-z])N\.?C\.?(?![A-Za-z])|常[閉闭]|平常閉合|normally[- ]closed|(?<![A-Za-z])b\s*接點"
_NO = r"常[開开]|平常斷開|normally[- ]open|(?<![A-Za-z])a\s*接點"
_NO_CS = r"(?<![A-Za-z])N\.?O\.?(?![A-Za-z])"          # 大寫 NO 才算接點型式(小寫 no 多半是「不」)
_HARD = r"hard-?wired|硬線|硬接線|硬體迴路|安全繼電器|安全電驛|安全迴路|safety relay"
_BACK = r"(?<![A-Za-z])backup(?![A-Za-z])|備援"
_NONE = r"安全等級\s*(?:[:=]|為|是)?\s*(?:none|無|一般)|(?<![A-Za-z])none(?![A-Za-z])|非安全|與安全無關|一般(?:點位|用途|訊號|輸入|等級)|(?<![\u4e00-\u9fff])一般(?![\u4e00-\u9fffA-Za-z])"


def _pick(s, cands):
    """cands:[(值, 樣式)];去掉被否定的之後只剩一種 → 值;沒有 → None;兩種以上 → False(歧義)。"""
    hit = {v for v, p in cands if re.search(p, _drop_negated(s, p), re.I)}
    return hit.pop() if len(hit) == 1 else (None if not hit else False)


def parse_io(text):
    """輸入的接點型式 / TRUE 代表什麼 / 斷線讀值 / 安全等級。例:`NC,TRUE=未按下,斷線 FALSE,hardwired`。"""
    s, out, notes = normalize(text), {}, []
    if _pending(s):
        return out, _pending(s)
    wire = r"斷線|斷電|wire[- ]?break|broken wire|open[- ]circuit"
    parts = [p.strip() for p in re.split(r"[,;。、\n]|(?<!不是)(?<!非)(?<!不)\s+(?=斷線|hardwired|backup|none\b|TRUE\s*=|FALSE\s*=)", s) if p and p.strip()]
    cs = _latest(",".join(p for p in parts if not re.search(wire, p, re.I)))    # 斷線句的「不是 TRUE 而是 FALSE」與接點型式無關
    no_cs = bool(re.search(_NO_CS, re.sub(r"(?:不是|非|不用)\s*N\.?O\.?", " ", cs)))
    c = _pick(cs, [("NC", _NC), ("NO", _NO)])
    c = ("NO" if c is None else False if c == "NC" else c) if no_cs and not re.match(r"\s*NO?\s*[,!.]\s*it", cs, re.I) else c
    if c is False:
        notes.append("同時出現常開與常閉,無法判斷接點型式;請只寫 NC 或 NO")
    elif c:
        out["contact"] = c
    elif re.fullmatch(r"\s*no\s*[.。]?\s*", s):
        notes.append("小寫 no 可能是「不」也可能是常開接點;接點型式請寫 NC / NO 或常閉 / 常開")
    # 逐句處理:斷線句只給 fail_state,其他句才找「TRUE 代表什麼」
    for part in parts:
        if re.search(wire, part, re.I):
            t = re.sub(r"不是\s*(?:TRUE|FALSE|0|1)", " ", part, flags=re.I)
            vals = {{"TRUE": "TRUE", "1": "TRUE", "FALSE": "FALSE", "0": "FALSE"}[x.upper()] for x in re.findall(r"(?<![\w.])(TRUE|FALSE|0|1)(?![\w.])", t, re.I)}
            if len(vals) == 1:
                out["fail_state"] = vals.pop()
            else:
                notes.append("斷線時讀到的值看不懂;請寫「斷線 FALSE」或「斷線 TRUE」")
            continue
        m = re.search(r"\bTRUE\s*(?:=|代表|表示|:|為|是|means)\s*(.+)$", part, re.I)
        if m:
            out["active"] = m.group(1).strip()
            continue
        m = re.match(r"(.+?)\s*(?:時|的時候)?\s*(?:一般|通常|讀到)?\s*(?:為|是|=)\s*TRUE$", part, re.I)
        if m and not re.search(r"FALSE", part, re.I):
            out["active"] = m.group(1).strip()
    sf = _pick(cs, [("hardwired", _HARD), ("backup", _BACK), ("none", _NONE)])
    if sf is False:
        notes.append("安全等級有兩種以上的說法,無法判斷;請寫 none / backup / hardwired 其中一個")
    elif sf:
        out["safety"] = sf
    if not out and not notes:
        notes.append("看不懂這個回答;請寫接點型式、TRUE 代表什麼、斷線讀值、安全等級(例:NC,TRUE=未按下,斷線 FALSE,hardwired)")
    return out, notes


def parse_responsibility(text):
    """安全責任:認證安全繼電器 / 安全 PLC / 主控 PLC 只做功能層備援。"""
    s = normalize(text)
    if _pending(s):
        return {}, _pending(s)
    s = _latest(s)
    relay, plc, back = (r"safety_relay|安全繼電器|安全電驛|safety relay"), (r"safety_plc|安全\s*PLC|safety plc|F-?CPU|fail-?safe\s*(?:CPU|PLC)"), (r"plc_backup|備援|(?<![A-Za-z])backup(?![A-Za-z])")
    got = _pick(s, [("safety_relay", relay), ("safety_plc", plc)])
    if got is False:
        return {}, ["同時提到安全繼電器與安全 PLC;請只寫負責實作的那一個"]
    if got:                                             # 「由安全繼電器實作,主控 PLC 只做備援」→ 責任在安全繼電器
        return {"responsibility": got}, []
    if re.search(back, _drop_negated(s, back), re.I):
        return {"responsibility": "plc_backup"}, []
    return {}, ["看不懂責任歸屬;請寫 safety_relay(安全繼電器)、safety_plc(安全 PLC)或 plc_backup(主控 PLC 只做備援)"]


def parse_interlock(text, known, outputs, parse_names):
    """互鎖:整句就是肯定 → confirm;`expr: …` 或直接寫一個 ST 布林運算式 → expr。
    帶條件的肯定(「是,但低液位時也要停泵」)不算確認。known:點位 + 常數名稱(小寫);outputs:輸出名稱(小寫)。"""
    s = normalize(text)
    if _YES.match(s):
        return {"confirm": True}, []
    if _pending(s):
        return {}, _pending(s)
    m = re.search(r"expr\s*[:=]\s*(.+)$", s, re.I | re.S)
    ex = (m.group(1) if m else s).strip().rstrip("。.;")
    if not m and not re.search(r"\b(?:AND|OR|NOT|XOR)\b|[<>=]", ex, re.I):
        return {}, ["不是單純的確認,也不是條件式;同意請只回答「確認」,要修改請寫「expr: 條件」(例:expr: NOT (pump AND low_level))"]
    try:
        names = parse_names(ex)
    except STError as e:
        return {}, [f"條件式看不懂({e});請寫 ST 布林運算式,例:expr: NOT (pump AND low_level)"]
    bad = sorted(names - known)
    if bad:
        return {}, [f"條件式引用了不存在的點位 / 常數:{', '.join(bad)}"]
    if not names & outputs:
        return {}, ["條件式沒有引用任何輸出:只有輸入的條件不是程式能保證的,無法當互鎖"]
    return {"expr": ex}, []
