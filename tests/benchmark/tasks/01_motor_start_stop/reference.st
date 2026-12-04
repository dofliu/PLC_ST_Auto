PROGRAM MotorStartStop
VAR_INPUT
  start : BOOL;      (* 啟動按鈕 *)
  stop : BOOL;       (* 停止按鈕 *)
  overload : BOOL;   (* 過載熱繼電器,跳脫 TRUE *)
  reset : BOOL;      (* 故障復歸 *)
END_VAR
VAR_OUTPUT
  motor : BOOL;
  fault_lamp : BOOL;
END_VAR

(* 故障栓鎖:過載時設定,過載解除後才能復歸 *)
IF overload THEN
  fault_lamp := TRUE;
ELSIF reset THEN
  fault_lamp := FALSE;
END_IF;

(* 停止、故障優先於啟動 *)
IF stop OR fault_lamp THEN
  motor := FALSE;
ELSIF start THEN
  motor := TRUE;
END_IF;
END_PROGRAM
