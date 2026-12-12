(* 儲槽轉送站主程式:啟動 → 進料閥開到高液位 → 排放閥開到低液位 → 待機;任一閥逾時 → 故障,復歸回待機 *)
PROGRAM Main
VAR_INPUT
  start : BOOL;       (* 啟動一個循環 *)
  stopReq : BOOL;     (* 停止進料、直接排放 *)
  levelHigh : BOOL;
  levelLow : BOOL;
  inOpened : BOOL;
  inClosed : BOOL;
  outOpened : BOOL;
  outClosed : BOOL;
  reset : BOOL;
END_VAR
VAR_OUTPUT
  inletCoil : BOOL;
  outletCoil : BOOL;
  alarm : BOOL;
  state : E_Tank;
END_VAR
VAR
  inlet : FB_Valve;
  outlet : FB_Valve;
END_VAR
inlet(cmdOpen := state = E_Tank#FILL, fbOpened := inOpened, fbClosed := inClosed, reset := reset,
      qOpen => inletCoil);
outlet(cmdOpen := state = E_Tank#DRAIN, fbOpened := outOpened, fbClosed := outClosed, reset := reset,
       qOpen => outletCoil);
alarm := inlet.alarm OR outlet.alarm;
CASE state OF
  E_Tank#IDLE:
    IF start AND NOT stopReq AND NOT alarm THEN
      state := E_Tank#FILL;
    END_IF;
  E_Tank#FILL:
    IF alarm THEN
      state := E_Tank#FAULT;
    ELSIF levelHigh OR stopReq THEN
      state := E_Tank#DRAIN;
    END_IF;
  E_Tank#DRAIN:
    IF alarm THEN
      state := E_Tank#FAULT;
    ELSIF levelLow THEN
      state := E_Tank#IDLE;
    END_IF;
  E_Tank#FAULT:
    IF reset AND NOT alarm THEN
      state := E_Tank#IDLE;
    END_IF;
END_CASE;
END_PROGRAM
