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
