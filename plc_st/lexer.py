"""ST lexer. Identifiers/keywords are case-insensitive; times are ms ints."""
import re

class STError(Exception):
    pass

KEYWORDS = {
    "PROGRAM", "END_PROGRAM", "VAR", "VAR_INPUT", "VAR_OUTPUT", "VAR_IN_OUT", "VAR_TEMP", "VAR_GLOBAL", "VAR_EXTERNAL",
    "END_VAR", "IF", "THEN", "ELSIF", "ELSE", "END_IF", "CASE", "OF", "END_CASE",
    "FOR", "TO", "BY", "DO", "END_FOR", "WHILE", "END_WHILE", "REPEAT", "UNTIL",
    "END_REPEAT", "EXIT", "CONTINUE", "AND", "OR", "XOR", "NOT", "MOD", "TRUE", "FALSE",
    "RETAIN", "CONSTANT", "NON_RETAIN", "PERSISTENT", "ARRAY", "FUNCTION", "END_FUNCTION",
    "FUNCTION_BLOCK", "END_FUNCTION_BLOCK", "RETURN", "TYPE", "END_TYPE", "STRUCT", "END_STRUCT",
}

_TIME_UNITS = {"d": 86400000, "h": 3600000, "m": 60000, "s": 1000, "ms": 1, "us": 0.001, "ns": 0.000001}
DAY_MS = 86400000
# 日期時間型別別名 → 標準短名(型別名稱與字面值前綴共用)
TYPE_ALIASES = {"TIME_OF_DAY": "TOD", "DATE_AND_TIME": "DT"}
# 持續時間本體:單位大小寫皆可(IEC 61131-3:T#5S = T#5s)、數字可含底線分隔(T#1_500ms)
_TBODY = r"(?:-?\d[\d_]*(?:\.\d[\d_]*)?(?i:ms|us|ns|d|h|m|s)_?)+"
_TOKEN = re.compile(r"""
    (?P<ws>[\s\ufeff]+)
  | (?P<bcomment>\(\*.*?\*\))
  | (?P<lcomment>//[^\n]*)
  | (?P<dt>(?i:DATE_AND_TIME|DT)\#\d{4}-\d{1,2}-\d{1,2}-\d{1,2}:\d{1,2}(?::\d{1,2}(?:\.\d+)?)?)
  | (?P<tod>(?i:TIME_OF_DAY|TOD)\#\d{1,2}:\d{1,2}(?::\d{1,2}(?:\.\d+)?)?)
  | (?P<date>(?i:DATE|D)\#\d{4}-\d{1,2}-\d{1,2})
  | (?P<ltime>(?i:LTIME|LT)\#""" + _TBODY + r""")
  | (?P<time>(?i:TIME|T)\#""" + _TBODY + r""")
  | (?P<typed>(?i:SINT|USINT|UINT|UDINT|ULINT|DINT|LINT|INT|LREAL|REAL|BOOL|BYTE|WORD|DWORD|LWORD)\#
      (?:(?i:TRUE|FALSE)|(?:2|8|16)\#[0-9A-Fa-f_]+|-?\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][+-]?\d+)?)(?![A-Za-z_0-9]))
  | (?P<based>(?:2|8|16)\#[0-9A-Fa-f][0-9A-Fa-f_]*)
  | (?P<enumlit>[A-Za-z_][A-Za-z_0-9]*\#[A-Za-z_][A-Za-z_0-9]*)
  | (?P<real>\d[\d_]*\.\d[\d_]*(?:[eE][+-]?\d+)?)
  | (?P<int>\d[\d_]*)
  | (?P<addr>%[A-Za-z]{1,2}\d+(?:\.\d+)*)
  | (?P<str>'(?:\$.|[^'$])*')
  | (?P<wstr>"(?:\$.|[^"$])*")
  | (?P<id>[A-Za-z_][A-Za-z_0-9]*)
  | (?P<op>:=|=>|<>|<=|>=|\*\*|\.\.|[-+*/=<>():;,.\[\]&])
""", re.X | re.S)


def parse_time(text):
    body = text.split("#", 1)[1].replace("_", "")
    sign = -1 if body.startswith("-") else 1  # T#-22h30m:負號作用於整個時間(IEC),不是只有第一段
    body = body.lstrip("-")
    total = 0.0
    for num, unit in re.findall(r"(-?\d+(?:\.\d+)?)(ms|us|ns|d|h|m|s)", body, re.I):
        unit = unit.lower()
        total += float(num) * _TIME_UNITS[unit]
    return sign * int(round(total))


def _tod_ms(text, line=0):
    """hh:mm[:ss[.fff]] → 當日毫秒。"""
    parts = text.split(":")
    h, m = int(parts[0]), int(parts[1])
    sec = float(parts[2]) if len(parts) > 2 else 0.0
    if not (0 <= h < 24 and 0 <= m < 60 and 0 <= sec < 60):
        raise STError(f"line {line}: invalid time of day {text}")
    return h * 3600000 + m * 60000 + int(round(sec * 1000))


def _date_ms(text, line=0):
    """yyyy-mm-dd → 1970-01-01 起算的毫秒(UTC,整日)。"""
    import datetime
    try:
        y, mo, d = (int(x) for x in text.split("-"))
        days = datetime.date(y, mo, d).toordinal() - datetime.date(1970, 1, 1).toordinal()
    except ValueError:
        raise STError(f"line {line}: invalid date {text}") from None
    return days * DAY_MS


def parse_datetime(kind, text, line=0):
    """D# / TOD# / DT# 字面值 → 毫秒整數(DATE、DT 自 1970-01-01 起算;TOD 自午夜起算)。"""
    body = text.split("#", 1)[1]
    if kind == "date":
        return _date_ms(body, line)
    if kind == "tod":
        return _tod_ms(body, line)
    m = re.fullmatch(r"(\d+-\d+-\d+)-(.+)", body)
    return _date_ms(m.group(1), line) + _tod_ms(m.group(2), line)


def _based(text):
    base, digits = text.split("#", 1)
    return int(digits.replace("_", ""), int(base))


def _num(text, real=False):
    """數值字面量文字(整數/實數/進位 16#FF)轉成 int 或 float。"""
    t = text.replace("_", "")
    if "#" in t:
        v = _based(t)
        return float(v) if real else v
    if real or "." in t or "e" in t.lower():
        return float(t)
    return int(t)


_ESC = {"$": "$", "'": "'", '"': '"', "L": "\n", "N": "\n", "P": "\f", "R": "\r", "T": "\t"}


def _unescape(body, line=0):
    """IEC 字串跳脫:$$ $' $L $N $P $R $T 與 $HH(十六進位字元)。"""
    out, i = [], 0
    while i < len(body):
        c = body[i]
        if c != "$":
            out.append(c)
            i += 1
            continue
        nxt = body[i + 1:i + 2]
        if nxt.upper() in _ESC:
            out.append(_ESC[nxt.upper()])
            i += 2
        elif re.fullmatch(r"[0-9A-Fa-f]{2}", body[i + 1:i + 3]):
            out.append(chr(int(body[i + 1:i + 3], 16)))
            i += 3
        else:
            raise STError(f"line {line}: invalid string escape ${nxt}")
    return "".join(out)


def scan(src):
    """原文層級的 token(E2b:匯出時改寫列舉引用用):[(kind, text, start, end)],略過空白與註解。
    與 tokenize() 同一套規則(字串、時間字面量、`E#X` 不會被拆開);kind 為 _TOKEN 的群組名稱,
    識別字是關鍵字時為 'kw';text 保留原文大小寫。"""
    out, pos, line = [], 0, 1
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m:
            raise STError(f"line {line}: unexpected character {src[pos]!r}")
        kind, text = m.lastgroup, m.group()
        if kind not in ("ws", "bcomment", "lcomment"):
            if kind == "id" and text.upper() in KEYWORDS:
                kind = "kw"
            out.append((kind, text, m.start(), m.end()))
        line += text.count("\n")
        pos = m.end()
    return out


def tokenize(src):
    toks, pos, line = [], 0, 1
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m:
            raise STError(f"line {line}: unexpected character {src[pos]!r}")
        kind, text = m.lastgroup, m.group()
        if kind == "id":
            up = text.upper()
            if up in KEYWORDS:
                toks.append(("kw", up, line))
            else:
                toks.append(("id", text, line))
        elif kind == "int":
            toks.append(("num", _num(text), line))
        elif kind == "based":
            toks.append(("num", _based(text), line))
        elif kind == "real":
            toks.append(("num", _num(text), line))
        elif kind == "typed":
            prefix, val = text.split("#", 1)
            if prefix.upper() == "BOOL" and val in ("0", "1"):
                toks.append(("kw", "TRUE" if val == "1" else "FALSE", line))
            elif val.upper() in ("TRUE", "FALSE"):
                toks.append(("kw", val.upper(), line))
            else:
                toks.append(("num", _num(val, real=prefix.upper() in ("REAL", "LREAL")), line))
        elif kind == "time":
            toks.append(("time", parse_time(text), line))
        elif kind == "ltime":
            toks.append(("dtlit", ("LTIME", parse_time(text)), line))
        elif kind in ("date", "tod", "dt"):
            toks.append(("dtlit", (kind.upper(), parse_datetime(kind, text, line)), line))
        elif kind == "wstr":
            toks.append(("str", _unescape(text[1:-1], line), line))
        elif kind == "str":
            toks.append(("str", _unescape(text[1:-1], line), line))
        elif kind == "op":
            toks.append(("kw", "AND", line) if text == "&" else ("op", text, line))
        elif kind == "addr":
            toks.append(("addr", text.upper(), line))
        elif kind == "enumlit":  # E_State#RUN:列舉型別限定的值(E2a)
            t, v = text.split("#", 1)
            toks.append(("enum", (t, v), line))
        line += text.count("\n")
        pos = m.end()
    toks.append(("eof", None, line))
    return toks
