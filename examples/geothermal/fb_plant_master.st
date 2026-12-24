(* FB_PlantMaster:起停順序與控制盤(E17 匿名示範,依 03_final.spec.json 的單元 PlantMaster)。
   啟動:循環水泵建壓 → 開主汽閥 → 開到位後運轉;停機相反:先關主汽閥,關到位才停泵。
   急停、硬線高壓、分離器跳脫、循環水泵要求停機 → 同一個掃描週期關主汽閥並鎖定;
   原因消失而且按復歸才回到停機狀態,要再按啟動才會運轉(不會自己重新啟動)。
   急停與高壓跳脫由安全繼電器以硬線執行,這裡只是功能層備援。 *)
TYPE E_Plant : (IDLE, START_PUMPS, OPEN_VALVE, RUNNING, CLOSE_VALVE, LOCKOUT); END_TYPE

FUNCTION_BLOCK FB_PlantMaster
VAR_INPUT
  StartPB : BOOL;                           (* NO,TRUE = 按下 *)
  StopPB : BOOL;                            (* NC,FALSE = 按下或斷線 *)
  AlarmResetPB : BOOL;                      (* NO,TRUE = 按下 *)
  EStopOK : BOOL;                           (* 安全繼電器輔助接點,TRUE = 急停迴路正常 *)
  HighPressureRelayOK : BOOL;               (* 安全繼電器輔助接點,TRUE = 壓力正常 *)
  SteamValveOpened : BOOL;
  SteamValveClosed : BOOL;
  SeparatorTrip : BOOL;
  SeparatorAlarm : BOOL;
  PumpsPressurized : BOOL;
  PlantShutdownRequest : BOOL;
  CoolingWaterPumpAlarm : BOOL;
  CoolingTowerAlarm : BOOL;
END_VAR
VAR_OUTPUT
  MainSteamValveCmd : BOOL;                 (* 主汽閥(失電由彈簧關閉) *)
  CoolingWaterPumpSetRunEnable : BOOL;
  CoolingTowerRunEnable : BOOL;
  RunLamp : BOOL;
  AlarmLamp : BOOL;
END_VAR
VAR
  State : E_Plant;
  stLast : E_Plant;
  startEdge : R_TRIG;                       (* 只看按下的瞬間:按住不放不會在復歸後自己啟動 *)
  tValve : TON;                             (* 主汽閥行程看門狗 *)
  valveFault : BOOL;
  tripNow : BOOL;
  stopAllLatch : BOOL;                      (* 急停 / 泵要求停機發生過:解除後也不再送出泵與風扇命令,直到人工復歸 *)
END_VAR
VAR CONSTANT
  STEAM_VALVE_TIMEOUT : TIME := T#15s;      (* 主汽閥行程約 5 秒 *)
END_VAR

startEdge(CLK := StartPB);
tripNow := NOT EStopOK OR NOT HighPressureRelayOK OR SeparatorTrip OR PlantShutdownRequest;

(* 看門狗在 CASE 外每週期呼叫;狀態改變的那一週期 IN 為 FALSE → 每個行程重新計時 *)
tValve(IN := State = stLast AND (State = E_Plant#OPEN_VALVE OR State = E_Plant#CLOSE_VALVE), PT := STEAM_VALVE_TIMEOUT);
stLast := State;

IF tripNow THEN
  State := E_Plant#LOCKOUT;
END_IF;
IF NOT EStopOK OR PlantShutdownRequest THEN
  stopAllLatch := TRUE;
END_IF;

CASE State OF
  E_Plant#IDLE:
    IF AlarmResetPB THEN
      valveFault := FALSE;
    END_IF;
    IF startEdge.Q AND StopPB THEN
      State := E_Plant#START_PUMPS;
    END_IF;
  E_Plant#START_PUMPS:
    IF NOT StopPB THEN
      State := E_Plant#CLOSE_VALVE;
    ELSIF PumpsPressurized THEN
      State := E_Plant#OPEN_VALVE;
    END_IF;
  E_Plant#OPEN_VALVE:
    IF NOT StopPB THEN
      State := E_Plant#CLOSE_VALVE;
    ELSIF SteamValveOpened THEN
      State := E_Plant#RUNNING;
    ELSIF tValve.Q THEN
      valveFault := TRUE;
      State := E_Plant#LOCKOUT;
    END_IF;
  E_Plant#RUNNING:
    IF NOT StopPB THEN
      State := E_Plant#CLOSE_VALVE;
    ELSIF NOT SteamValveOpened THEN
      State := E_Plant#OPEN_VALVE;          (* 運轉中離開開到位:重新等待,逾時才算閥故障 *)
    END_IF;
  E_Plant#CLOSE_VALVE:
    IF SteamValveClosed THEN
      State := E_Plant#IDLE;
    ELSIF tValve.Q THEN
      valveFault := TRUE;                   (* 關不到位:警報,泵繼續運轉,蒸汽還可能通過 *)
    END_IF;
  E_Plant#LOCKOUT:
    IF AlarmResetPB AND NOT tripNow AND SteamValveClosed THEN
      valveFault := FALSE;
      stopAllLatch := FALSE;
      State := E_Plant#IDLE;
    END_IF;
END_CASE;

MainSteamValveCmd := State = E_Plant#OPEN_VALVE OR State = E_Plant#RUNNING;
(* 關閥與鎖定期間:泵運轉到主汽閥關到位;急停或泵本身要求停機則立即停,
   而且訊號恢復後(主汽閥還沒關到位)也不會自己再啟動 *)
CoolingWaterPumpSetRunEnable := State = E_Plant#START_PUMPS OR State = E_Plant#OPEN_VALVE OR State = E_Plant#RUNNING
  OR ((State = E_Plant#CLOSE_VALVE OR State = E_Plant#LOCKOUT) AND NOT SteamValveClosed AND NOT stopAllLatch);
CoolingTowerRunEnable := CoolingWaterPumpSetRunEnable;
RunLamp := State = E_Plant#RUNNING;
AlarmLamp := SeparatorAlarm OR CoolingWaterPumpAlarm OR CoolingTowerAlarm OR valveFault OR State = E_Plant#LOCKOUT;
END_FUNCTION_BLOCK
