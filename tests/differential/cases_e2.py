"""交叉驗證案例(階段 E):E2a 列舉型別。
matiec 依 IEC 61131-3 第 2 版,列舉不能指定整數值(`(IDLE := 0, RUN := 10)` 為第 3 版寫法)、不支援 CODESYS 的
`E.RUN` 限定寫法,所以這裡用 `(A, B, C)` 與 `E#B`;觀察列舉變數時比對的是成員序號(兩邊都從 0 起算)。"""

CASES = [
    dict(name="enum_state_machine",
         st="""TYPE E_Step : (IDLE, CLAMP, WORK, UNCLAMP, FAULT); END_TYPE
PROGRAM main
VAR_INPUT I_Start : BOOL; I_Clamped : BOOL; I_Done : BOOL; I_Fault : BOOL; I_Reset : BOOL; END_VAR
VAR_OUTPUT Q_Clamp : BOOL; Q_Work : BOOL; END_VAR
VAR seq : E_Step; last : E_Step := E_Step#IDLE; END_VAR
IF I_Fault THEN
  seq := E_Step#FAULT;
END_IF;
CASE seq OF
  IDLE:
    IF I_Start THEN seq := CLAMP; END_IF;
  E_Step#CLAMP:
    Q_Clamp := TRUE;
    IF I_Clamped THEN seq := WORK; END_IF;
  WORK:
    Q_Work := TRUE;
    IF I_Done THEN Q_Work := FALSE; seq := UNCLAMP; END_IF;
  UNCLAMP:
    Q_Clamp := FALSE;
    IF NOT I_Clamped THEN seq := IDLE; END_IF;
  FAULT:
    Q_Clamp := FALSE;
    Q_Work := FALSE;
    IF I_Reset AND NOT I_Fault THEN seq := IDLE; END_IF;
END_CASE;
last := seq;
END_PROGRAM""",
         cycles=[{}, {"I_Start": True}, {}, {"I_Start": False, "I_Clamped": True}, {"I_Done": True},
                 {"I_Fault": True}, {"I_Fault": False, "I_Reset": True}, {"I_Reset": False, "I_Start": True},
                 {}, {}, {"I_Clamped": False}, {}],
         observe=["Q_Clamp", "Q_Work", "seq", "last"]),
    dict(name="enum_default_fb_function",
         st="""TYPE E_Mode : (OFF, MAN, AUTO) := MAN; END_TYPE
TYPE E_Lvl : (L_LOW, L_MID, L_HIGH); END_TYPE
FUNCTION Classify : E_Lvl
VAR_INPUT x : INT; END_VAR
IF x < 10 THEN Classify := L_LOW; ELSIF x < 20 THEN Classify := E_Lvl#L_MID; ELSE Classify := L_HIGH; END_IF;
END_FUNCTION
FUNCTION_BLOCK FB_Pump
VAR_INPUT mode : E_Mode; lvl : E_Lvl; manOn : BOOL; END_VAR
VAR_OUTPUT run : BOOL; shown : E_Mode; END_VAR
CASE mode OF
  OFF: run := FALSE;
  MAN: run := manOn;
  AUTO: run := lvl = L_HIGH OR (run AND lvl <> L_LOW);
END_CASE;
shown := mode;
END_FUNCTION_BLOCK
PROGRAM main
VAR_INPUT level : INT; swAuto : BOOL; swOff : BOOL; manOn : BOOL; END_VAR
VAR_OUTPUT run : BOOL; isAuto : BOOL; END_VAR
VAR m : E_Mode; l : E_Lvl; p : FB_Pump; dflt : E_Mode; END_VAR
IF swOff THEN m := OFF; ELSIF swAuto THEN m := AUTO; ELSE m := E_Mode#MAN; END_IF;
l := Classify(level);
p(mode := m, lvl := l, manOn := manOn);
run := p.run;
isAuto := p.shown = AUTO;
END_PROGRAM""",
         cycles=[{"level": 5}, {"manOn": True}, {"manOn": False, "swAuto": True, "level": 25}, {"level": 15},
                 {"level": 3}, {"level": 12}, {"swOff": True, "level": 30}, {"swOff": False}],
         observe=["run", "isAuto", "m", "l", "dflt"]),
]


# E2b:匯出降轉(SCL / L5X / GX Works3 沒有列舉型別 → 基底整數 + 數值字面量)。
# 虛擬 PLC 執行原程式(IEC 第 3 版具名值、`E.X`、型別預設值、非 0 的第一個成員),
# matiec 編譯 lower_enums() 的輸出(純整數程式,matiec 可編譯),逐週期比對 → 證明降轉不改變行為。
# (VAR_TEMP 不放進案例:降轉會補 `tmp : INT := 10`,IEC 第 2 版 / matiec 不接受 VAR_TEMP 初值;
#  實際匯出時各格式都把 VAR_TEMP 初值移到本體開頭指派,見 tests/test_e2b.py)
import os as _os
import sys as _sys

_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))))
from plc_st.enumlower import lower_enums  # noqa: E402

_STATION = open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "examples",
                              "enum_station.st"), encoding="utf-8").read()
_LOWER_FB = """TYPE
  E_Mode : (MAN := 1, AUTO := 2, SERVICE := 5) DINT := AUTO;
  E_Step : (IDLE := 10, MOVE := 20, DWELL := 30, BACK := 40, ERR := -1);
  S_Axis : STRUCT stp : E_Step; mode : E_Mode; cnt : INT; END_STRUCT;
END_TYPE
FUNCTION NextStep : E_Step
VAR_INPUT s : E_Step; END_VAR
CASE s OF
  IDLE: NextStep := MOVE;
  E_Step#MOVE..E_Step#DWELL: NextStep := E_Step.BACK;
ELSE
  NextStep := IDLE;
END_CASE;
END_FUNCTION
FUNCTION_BLOCK FB_Axis
VAR_INPUT go : BOOL; mode : E_Mode; END_VAR
VAR_OUTPUT stp : E_Step; t : INT; END_VAR
VAR hist : ARRAY[0..2] OF E_Step; END_VAR
IF go AND mode <> MAN THEN
  stp := NextStep(stp);
  t := t + 1;
END_IF;
IF t > 5 THEN stp := E_Step#ERR; END_IF;
hist[t MOD 3] := stp;
END_FUNCTION_BLOCK
PROGRAM main
VAR_INPUT go : BOOL; svc : BOOL; END_VAR
VAR_OUTPUT st : E_Step; neg : INT; isErr : BOOL; d : DINT; END_VAR
VAR ax : FB_Axis; a : S_Axis; arr : ARRAY[1..3] OF E_Step; m : E_Mode; END_VAR
IF svc THEN m := SERVICE; END_IF;
ax(go := go, mode := m);
st := ax.stp;
arr[1] := st;
neg := 0 - ERR;
d := m;
isErr := st = E_Step#ERR;
a.stp := NextStep(a.stp);
END_PROGRAM"""

CASES += [
    # matiec 以 latin-1 讀檔:範例的中文註解換成 '?'(只影響註解)
    dict(name="enum_lowered_station", st=_STATION,
         matiec_st=lower_enums(_STATION, "num").encode("ascii", "replace").decode(),
         cycles=[{"I_EStopOk": True, "I_PressUp": True}, {"I_Start": True}, {"I_Mode": 2}, {},
                 {"I_Start": False, "I_InPos": True}] + [{}] * 22
                + [{"I_InPos": False, "I_PressUp": False, "I_PressDown": True}, {},
                   {"I_PressDown": False, "I_PressUp": True}, {}, {"I_EStopOk": False}, {},
                   {"I_EStopOk": True, "I_Reset": True}, {}],
         observe=["seq", "I_Mode", "Q_Index", "Q_Press", "Q_Alarm", "done"]),
    dict(name="enum_lowered_fb_function",
         st=_LOWER_FB, matiec_st=lower_enums(_LOWER_FB, "num"),
         cycles=[{}, {"go": True}, {}, {}, {}, {}, {}, {}, {"svc": True}, {}, {"go": False}, {}],
         observe=["st", "neg", "isErr", "d", "ax.t", "arr[1]", "m"]),
]
