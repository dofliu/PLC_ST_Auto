(* 電動閥:開閥命令 + 全開 / 全關極限開關回授 + 動作逾時警報(逾時後切斷開閥線圈,復歸需先回到定位) *)
FUNCTION_BLOCK FB_Valve
VAR_INPUT
  cmdOpen : BOOL;             (* TRUE = 要求開閥 *)
  fbOpened : BOOL;            (* 全開極限開關 *)
  fbClosed : BOOL;            (* 全關極限開關 *)
  reset : BOOL;               (* 警報復歸 *)
  travelTime : TIME := T#5s;  (* 允許的動作時間 *)
END_VAR
VAR_OUTPUT
  qOpen : BOOL;               (* 開閥線圈 *)
  isOpen : BOOL;
  isClosed : BOOL;
  alarm : BOOL;               (* 動作逾時(保持到復歸) *)
END_VAR
VAR
  tTravel : TON;
END_VAR
qOpen := cmdOpen AND NOT alarm;
isOpen := fbOpened AND NOT fbClosed;
isClosed := fbClosed AND NOT fbOpened;
(* 線圈狀態與極限開關不一致的時間超過 travelTime → 逾時 *)
tTravel(IN := (qOpen AND NOT isOpen) OR (NOT qOpen AND NOT isClosed), PT := travelTime);
IF tTravel.Q THEN
  alarm := TRUE;
ELSIF reset THEN
  alarm := FALSE;
END_IF;
END_FUNCTION_BLOCK
