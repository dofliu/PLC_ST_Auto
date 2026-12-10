(* 功能塊實例陣列範例(E3a):四軸定位,自行撰寫的匿名範例。
   ax : ARRAY[1..4] OF FB_Axis 每個元素是獨立的 FB 實例(各自的計時器與故障栓鎖),
   FOR 迴圈每個掃描週期呼叫全部四軸(計時器不寫在 IF/CASE 分支內,符合 U12 安全規則)。
   移動時間以 FB 內的計時器模擬(實機改接到位感測器);情境以 ax[3].MoveTime 強制模擬第 3 軸卡住,
   看門狗逾時 → 故障 → 全部停止,復歸後恢復。
   I/O 面板與波形會自動列出每軸的輸出 ax[1].Busy / ax[1].InPos / ax[1].Fault。 *)
FUNCTION_BLOCK FB_Axis
VAR_INPUT
  Enable : BOOL;
  MoveReq : BOOL;
  MoveTime : TIME := T#300ms;   (* 模擬移動所需時間 *)
  Timeout : TIME := T#1s;       (* 看門狗:超過仍未到位 = 故障 *)
  Reset : BOOL;
END_VAR
VAR_OUTPUT
  Busy : BOOL;
  InPos : BOOL;
  Fault : BOOL;
END_VAR
VAR
  tMove : TON;
  tWatch : TON;
END_VAR
tMove(IN := Enable AND MoveReq AND NOT Fault, PT := MoveTime);
tWatch(IN := Enable AND MoveReq AND NOT tMove.Q AND NOT Fault, PT := Timeout);
IF tWatch.Q THEN
  Fault := TRUE;
END_IF;
IF Reset AND NOT MoveReq THEN
  Fault := FALSE;
END_IF;
Busy := Enable AND MoveReq AND NOT tMove.Q AND NOT Fault;
InPos := tMove.Q;
END_FUNCTION_BLOCK

PROGRAM MultiAxis
VAR_INPUT
  I_Start : BOOL;
  I_Stop : BOOL;
  I_Reset : BOOL;
END_VAR
VAR_OUTPUT
  Q_AllInPos : BOOL;
  Q_Busy : BOOL;
  Q_Fault : BOOL;
END_VAR
VAR
  run : BOOL;
  ax : ARRAY[1..4] OF FB_Axis;
  i : INT;
  nInPos : INT;
END_VAR
IF I_Start AND NOT Q_Fault THEN
  run := TRUE;
END_IF;
IF I_Stop OR Q_Fault THEN
  run := FALSE;
END_IF;
nInPos := 0;
Q_Busy := FALSE;
Q_Fault := FALSE;
FOR i := 1 TO 4 DO
  ax[i](Enable := TRUE, MoveReq := run, Reset := I_Reset);
  IF ax[i].InPos THEN
    nInPos := nInPos + 1;
  END_IF;
  Q_Busy := Q_Busy OR ax[i].Busy;
  Q_Fault := Q_Fault OR ax[i].Fault;
END_FOR;
Q_AllInPos := nInPos = 4;
END_PROGRAM
