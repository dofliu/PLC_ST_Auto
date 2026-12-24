(* ASSUMPTIONS (control spec Separator; confirm on site):
   - SeparatorLevel(%IW112):斷線時讀到 -32768
   - SeparatorPressure(%IW114):斷線時讀到 -32768
   - SteamValveOpened(%I0.0):NO 接點,TRUE = 已開到位,斷線時讀到 FALSE
   - AlarmResetPB(%I0.1):NO 接點,TRUE = 按下,斷線時讀到 FALSE
   - 安全責任「SeparatorProcessTrip」:本程式功能層備援(非安全等級)(點位 SeparatorLevel、SeparatorPressure、SeparatorTrip)
   - 控制規格 Separator 雜湊 0e886db297e1659f:示範工程師 2026-12-23 簽核
*)
(* ASSUMPTIONS (control spec PlantMaster; confirm on site):
   - StartPB(%I0.2):NO 接點,TRUE = 按下,斷線時讀到 FALSE
   - StopPB(%I0.3):NC 接點,TRUE = 未按下,斷線時讀到 FALSE
   - AlarmResetPB(%I0.1):NO 接點,TRUE = 按下,斷線時讀到 FALSE
   - EStopOK(%I0.4):NC 接點,TRUE = 急停迴路正常,斷線時讀到 FALSE,由安全迴路硬體處理(hardwired),程式只能讀取 / 備援
   - HighPressureRelayOK(%I0.5):NC 接點,TRUE = 壓力正常(高壓跳脫未動作),斷線時讀到 FALSE,由安全迴路硬體處理(hardwired),程式只能讀取 / 備援
   - SteamValveOpened(%I0.0):NO 接點,TRUE = 已開到位,斷線時讀到 FALSE
   - SteamValveClosed(%I0.6):NO 接點,TRUE = 已關到位,斷線時讀到 FALSE
   - 安全責任「EmergencyStop」:認證安全繼電器(點位 EStopOK、MainSteamValveCmd、CoolingWaterPumpSetRunEnable、CoolingTowerRunEnable);主控 PLC 程式只算功能層備援,不可取代
   - 安全責任「SeparatorHighPressureTrip」:認證安全繼電器(點位 HighPressureRelayOK、MainSteamValveCmd);主控 PLC 程式只算功能層備援,不可取代
   - 控制規格 PlantMaster 雜湊 0e886db297e1659f:示範工程師 2026-12-23 簽核
*)
(* ASSUMPTIONS (control spec CoolingWaterPumpSet; confirm on site):
   - Pump1OverloadOK(%I0.7):NC 接點,TRUE = 未跳脫,斷線時讀到 FALSE,本程式為功能層備援(非安全等級)
   - Pump2OverloadOK(%I1.0):NC 接點,TRUE = 未跳脫,斷線時讀到 FALSE,本程式為功能層備援(非安全等級)
   - Pump1PressureOK(%I1.1):NO 接點,TRUE = 已建壓,斷線時讀到 FALSE
   - Pump2PressureOK(%I1.2):NO 接點,TRUE = 已建壓,斷線時讀到 FALSE
   - TankPumpLevelOK(%I1.3):NC 接點,TRUE = 水位足夠可以運轉泵,斷線時讀到 FALSE,本程式為功能層備援(非安全等級)
   - AlarmResetPB(%I0.1):NO 接點,TRUE = 按下,斷線時讀到 FALSE
   - 控制規格 CoolingWaterPumpSet 雜湊 0e886db297e1659f:示範工程師 2026-12-23 簽核
*)
(* ASSUMPTIONS (control spec CoolingTower; confirm on site):
   - ReturnWaterTemperature(%IW116):斷線時讀到 -32768
   - TankRefillLevelOK(%I1.4):NC 接點,TRUE = 水位正常,斷線時讀到 FALSE
   - AlarmResetPB(%I0.1):NO 接點,TRUE = 按下,斷線時讀到 FALSE
   - 控制規格 CoolingTower 雜湊 0e886db297e1659f:示範工程師 2026-12-23 簽核
*)
(* FB_PlantMaster:起停順序與控制盤(E17 匿名示範,依 03_final.spec.json 的單元 PlantMaster)。
   啟動:循環水泵建壓 → 開主汽閥 → 開到位後運轉;停機相反:先關主汽閥,關到位才停泵。
   急停、硬線高壓、分離器跳脫、循環水泵要求停機 → 同一個掃描週期關主汽閥並鎖定;
   原因消失而且按復歸才回到停機狀態,要再按啟動才會運轉(不會自己重新啟動)。
   急停與高壓跳脫由安全繼電器以硬線執行,這裡只是功能層備援。 *)
TYPE E_Plant : (IDLE, START_PUMPS, OPEN_VALVE, RUNNING, CLOSE_VALVE, LOCKOUT); END_TYPE

(* FB_CoolingWaterPumpSet:循環水泵一用一備(E17 匿名示範,依 03_final.spec.json 的單元 CoolingWaterPumpSet)。
   1 號為主泵;熱繼電器跳脫或連續 5 秒沒有壓力(啟動時與運轉中都算)→ 換 2 號泵並警報。
   兩台都不行、或水槽水位過低 → 停泵、警報並鎖定 PlantShutdownRequest,由 FB_PlantMaster 整組停機。
   換到 2 號後一直用 2 號,停機並復歸後下次啟動才回到 1 號。 *)
TYPE E_Pump : (OFF, PUMP1, PUMP2, FAILED); END_TYPE

(* FB_Separator:汽水分離器(E17 匿名示範,依 03_final.spec.json 的單元 Separator)。
   排水閥依液位啟停;高高液位、高壓或儀表訊號故障 → 同一個掃描週期輸出 SeparatorTrip 並鎖定,
   由主程式傳給 FB_PlantMaster 關閉主汽閥。低液位只警報,而且主汽閥開到位後才判斷。
   類比輸入是模組原始值(4-20 mA = 0…27648),在這裡換算成工程值再和設定值比較。 *)
FUNCTION_BLOCK FB_Separator
VAR_INPUT
  SeparatorLevel : INT;                     (* 液位 0–100 % *)
  SeparatorPressure : INT;                  (* 壓力 0–10 bar *)
  SteamValveOpened : BOOL;                  (* 主汽閥開到位 *)
  AlarmResetPB : BOOL;                      (* 警報復歸(NO,TRUE = 按下) *)
END_VAR
VAR_OUTPUT
  DrainValveCmd : BOOL;                     (* 排水閥(失電關閉) *)
  SeparatorTrip : BOOL;                     (* 跳脫,鎖定到復歸 *)
  SeparatorAlarm : BOOL;
END_VAR
VAR
  levelPct : REAL;
  pressBar : REAL;
  levelBad : BOOL;
  pressBad : BOOL;
  lowAlarm : BOOL;
END_VAR
VAR CONSTANT
  SEP_LEVEL_HIGH : REAL := 60.0;            (* %,開排水閥 *)
  SEP_LEVEL_HIGH_HYS : REAL := 20.0;
  SEP_LEVEL_LOW : REAL := 20.0;             (* %,低液位警報 *)
  SEP_LEVEL_LOW_HYS : REAL := 5.0;
  SEP_LEVEL_HIGH_HIGH : REAL := 85.0;       (* %,跳脫 *)
  SEP_LEVEL_HIGH_HIGH_HYS : REAL := 5.0;
  SEP_PRESSURE_HIGH : REAL := 8.0;          (* bar,跳脫;安全繼電器的壓力開關在 8.5 bar *)
  SEP_PRESSURE_HIGH_HYS : REAL := 0.5;
  RAW_FULL : REAL := 27648.0;               (* 4-20 mA 滿刻度原始值 *)
  RAW_BROKEN : INT := -4864;                (* 低於此值 = 斷線 *)
  RAW_OVER : INT := 32511;                  (* 高於此值 = 超量程 *)
END_VAR

levelBad := SeparatorLevel < RAW_BROKEN OR SeparatorLevel > RAW_OVER;
pressBad := SeparatorPressure < RAW_BROKEN OR SeparatorPressure > RAW_OVER;
levelPct := INT_TO_REAL(SeparatorLevel) * 100.0 / RAW_FULL;
pressBar := INT_TO_REAL(SeparatorPressure) * 10.0 / RAW_FULL;

(* 跳脫:條件成立的同一個週期就鎖定;兩個訊號都正常、都降到回差以下,而且按復歸才解除 *)
IF levelBad OR pressBad OR levelPct >= SEP_LEVEL_HIGH_HIGH OR pressBar >= SEP_PRESSURE_HIGH THEN
  SeparatorTrip := TRUE;
ELSIF AlarmResetPB AND levelPct < SEP_LEVEL_HIGH_HIGH - SEP_LEVEL_HIGH_HIGH_HYS
      AND pressBar < SEP_PRESSURE_HIGH - SEP_PRESSURE_HIGH_HYS THEN
  SeparatorTrip := FALSE;
END_IF;

(* 排水:看不到液位時打開 *)
IF levelBad OR levelPct >= SEP_LEVEL_HIGH THEN
  DrainValveCmd := TRUE;
ELSIF levelPct <= SEP_LEVEL_HIGH - SEP_LEVEL_HIGH_HYS THEN
  DrainValveCmd := FALSE;
END_IF;

(* 低液位警報:停機時分離器本來就沒有水,主汽閥開到位後才判斷 *)
IF levelBad OR NOT SteamValveOpened THEN
  lowAlarm := FALSE;
ELSIF levelPct <= SEP_LEVEL_LOW THEN
  lowAlarm := TRUE;
ELSIF levelPct >= SEP_LEVEL_LOW + SEP_LEVEL_LOW_HYS THEN
  lowAlarm := FALSE;
END_IF;

SeparatorAlarm := SeparatorTrip OR lowAlarm;
END_FUNCTION_BLOCK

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

FUNCTION_BLOCK FB_CoolingWaterPumpSet
VAR_INPUT
  CoolingWaterPumpSetRunEnable : BOOL;      (* 運轉要求(FB_PlantMaster) *)
  Pump1OverloadOK : BOOL;                   (* 熱繼電器 95-96(NC),TRUE = 未跳脫 *)
  Pump2OverloadOK : BOOL;
  Pump1PressureOK : BOOL;                   (* 出口壓力開關(NO),TRUE = 已建壓 *)
  Pump2PressureOK : BOOL;
  TankPumpLevelOK : BOOL;                   (* 過低水位浮球(NC),TRUE = 水位足夠 *)
  AlarmResetPB : BOOL;
END_VAR
VAR_OUTPUT
  Pump1RunCmd : BOOL;
  Pump2RunCmd : BOOL;
  PumpsPressurized : BOOL;                  (* 運轉中的泵已建壓 *)
  CoolingWaterPumpAlarm : BOOL;
  PlantShutdownRequest : BOOL;              (* 要求整組停機,鎖定到復歸 *)
END_VAR
VAR
  Active : E_Pump;
  lastActive : E_Pump;
  tPress : TON;                             (* 連續沒有壓力的時間 *)
  pump1Failed : BOOL;
  pump2Failed : BOOL;
  tankLow : BOOL;
END_VAR
VAR CONSTANT
  PUMP_BUILD_PRESSURE_TIMEOUT : TIME := T#5s;
END_VAR

(* 換泵的那一週期重新計時;有壓力就歸零 *)
tPress(IN := Active = lastActive AND ((Active = E_Pump#PUMP1 AND NOT Pump1PressureOK) OR (Active = E_Pump#PUMP2 AND NOT Pump2PressureOK)),
       PT := PUMP_BUILD_PRESSURE_TIMEOUT);
lastActive := Active;

CASE Active OF
  E_Pump#OFF:
    IF AlarmResetPB THEN                    (* 停機後復歸:熱繼電器已復原的泵才解除 *)
      pump1Failed := NOT Pump1OverloadOK;
      pump2Failed := NOT Pump2OverloadOK;
    END_IF;
    IF CoolingWaterPumpSetRunEnable THEN
      IF NOT TankPumpLevelOK THEN
        tankLow := TRUE;
        Active := E_Pump#FAILED;
      ELSIF Pump1OverloadOK AND NOT pump1Failed THEN
        Active := E_Pump#PUMP1;
      ELSIF Pump2OverloadOK AND NOT pump2Failed THEN
        pump1Failed := TRUE;
        Active := E_Pump#PUMP2;
      ELSE
        pump1Failed := TRUE;
        pump2Failed := TRUE;
        Active := E_Pump#FAILED;
      END_IF;
    END_IF;
  E_Pump#PUMP1:
    IF NOT CoolingWaterPumpSetRunEnable THEN
      Active := E_Pump#OFF;
    ELSIF NOT TankPumpLevelOK THEN
      tankLow := TRUE;
      Active := E_Pump#FAILED;
    ELSIF NOT Pump1OverloadOK OR tPress.Q THEN
      pump1Failed := TRUE;
      IF Pump2OverloadOK AND NOT pump2Failed THEN
        Active := E_Pump#PUMP2;
      ELSE
        pump2Failed := TRUE;
        Active := E_Pump#FAILED;
      END_IF;
    END_IF;
  E_Pump#PUMP2:
    IF NOT CoolingWaterPumpSetRunEnable THEN
      Active := E_Pump#OFF;
    ELSIF NOT TankPumpLevelOK THEN
      tankLow := TRUE;
      Active := E_Pump#FAILED;
    ELSIF NOT Pump2OverloadOK OR tPress.Q THEN
      pump2Failed := TRUE;
      Active := E_Pump#FAILED;
    END_IF;
  E_Pump#FAILED:                            (* 原因排除(至少一台熱繼電器正常、水位足夠)並按復歸才解除 *)
    IF AlarmResetPB AND TankPumpLevelOK AND (Pump1OverloadOK OR Pump2OverloadOK) THEN
      tankLow := FALSE;
      pump1Failed := NOT Pump1OverloadOK;
      pump2Failed := NOT Pump2OverloadOK;
      Active := E_Pump#OFF;
    END_IF;
END_CASE;

Pump1RunCmd := Active = E_Pump#PUMP1;
Pump2RunCmd := Active = E_Pump#PUMP2;
PumpsPressurized := (Pump1RunCmd AND Pump1PressureOK) OR (Pump2RunCmd AND Pump2PressureOK);
PlantShutdownRequest := Active = E_Pump#FAILED;
CoolingWaterPumpAlarm := pump1Failed OR pump2Failed OR tankLow;
END_FUNCTION_BLOCK

(* FB_CoolingTower:冷卻水塔風扇與補水(E17 匿名示範,依 03_final.spec.json 的單元 CoolingTower)。
   風扇:回水高於 32 °C 啟動、低於 28 °C 停止,中間維持原狀態;沒有運轉允許一律停止。
   回水溫度計故障時保持風扇運轉(寧可過冷不可過熱)並警報。
   補水:低水位浮球動作時開補水閥,連續 10 分鐘補不上來 → 關閥、警報並鎖定,按復歸後重新補水。 *)
FUNCTION_BLOCK FB_CoolingTower
VAR_INPUT
  CoolingTowerRunEnable : BOOL;             (* 運轉允許(FB_PlantMaster) *)
  ReturnWaterTemperature : INT;             (* 4-20 mA,0–100 °C = 原始值 0…27648 *)
  TankRefillLevelOK : BOOL;                 (* 低水位浮球(NC),TRUE = 水位正常 *)
  AlarmResetPB : BOOL;
END_VAR
VAR_OUTPUT
  CoolingTowerFanCmd : BOOL;
  MakeupValveCmd : BOOL;                    (* 補水閥(失電關閉) *)
  CoolingTowerAlarm : BOOL;
END_VAR
VAR
  tempC : REAL;
  tempBad : BOOL;
  fanDemand : BOOL;
  tMakeup : TON;
  makeupFailed : BOOL;
END_VAR
VAR CONSTANT
  COOLING_FAN_START_TEMP : REAL := 32.0;    (* °C *)
  COOLING_FAN_STOP_TEMP : REAL := 28.0;     (* °C *)
  MAKEUP_TIMEOUT : TIME := T#10m;
  RAW_FULL : REAL := 27648.0;
  RAW_BROKEN : INT := -4864;
  RAW_OVER : INT := 32511;
END_VAR

tempBad := ReturnWaterTemperature < RAW_BROKEN OR ReturnWaterTemperature > RAW_OVER;
tempC := INT_TO_REAL(ReturnWaterTemperature) * 100.0 / RAW_FULL;

IF tempBad OR tempC > COOLING_FAN_START_TEMP THEN
  fanDemand := TRUE;
ELSIF tempC < COOLING_FAN_STOP_TEMP THEN
  fanDemand := FALSE;
END_IF;
CoolingTowerFanCmd := CoolingTowerRunEnable AND fanDemand;

tMakeup(IN := NOT TankRefillLevelOK AND NOT makeupFailed, PT := MAKEUP_TIMEOUT);
IF tMakeup.Q THEN
  makeupFailed := TRUE;
ELSIF AlarmResetPB THEN
  makeupFailed := FALSE;
END_IF;
MakeupValveCmd := NOT TankRefillLevelOK AND NOT makeupFailed;

CoolingTowerAlarm := makeupFailed OR tempBad;
END_FUNCTION_BLOCK

(* GeoAux:由控制規格「Geothermal Auxiliary Control Demo」自動產生的接線程式(不經 LLM)。
   每個單元一個 FUNCTION_BLOCK,以同名參數接線;實體位址只在這裡宣告。控制邏輯請寫在各 FB,不要寫在主程式。
   以下單元間訊號互相依賴,接收端會晚一個掃描週期:PumpsPressurized(CoolingWaterPumpSet → PlantMaster)、PlantShutdownRequest(CoolingWaterPumpSet → PlantMaster)、CoolingWaterPumpAlarm(CoolingWaterPumpSet → PlantMaster)、CoolingTowerAlarm(CoolingTower → PlantMaster)
*)
PROGRAM GeoAux
VAR
  SeparatorLevel AT %IW112 : INT; (* 分離器液位計 4-20 mA,0–100 % = 原始值 0…27648 [斷線=-32768] *)
  SeparatorPressure AT %IW114 : INT; (* 分離器壓力計 4-20 mA,0–10 bar = 原始值 0…27648 [斷線=-32768] *)
  DrainValveCmd AT %Q0.0 : BOOL; (* 排水閥開關命令 *)
  SteamValveOpened AT %I0.0 : BOOL; (* 主汽閥開到位極限開關 [NO; TRUE=已開到位; 斷線=FALSE] *)
  AlarmResetPB AT %I0.1 : BOOL; (* 警報復歸按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  StartPB AT %I0.2 : BOOL; (* 啟動按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  StopPB AT %I0.3 : BOOL; (* 停止按鈕 [NC; TRUE=未按下; 斷線=FALSE] *)
  EStopOK AT %I0.4 : BOOL; (* 急停安全繼電器輔助接點 [NC; TRUE=急停迴路正常; 斷線=FALSE; 安全=hardwired] *)
  HighPressureRelayOK AT %I0.5 : BOOL; (* 分離器高壓安全繼電器輔助接點(壓力開關 8.5 bar) [NC; TRUE=壓力正常(高壓跳脫未動作); 斷線=FALSE; 安全=hardwired] *)
  MainSteamValveCmd AT %Q0.1 : BOOL; (* 主汽閥命令，停機時先關閉 *)
  RunLamp AT %Q0.2 : BOOL; (* 運轉燈 *)
  AlarmLamp AT %Q0.3 : BOOL; (* 警報燈 *)
  SteamValveClosed AT %I0.6 : BOOL; (* 主汽閥關到位極限開關 [NO; TRUE=已關到位; 斷線=FALSE] *)
  Pump1RunCmd AT %Q0.4 : BOOL; (* 循環水泵1啟動命令 *)
  Pump2RunCmd AT %Q0.5 : BOOL; (* 循環水泵2啟動命令 *)
  Pump1OverloadOK AT %I0.7 : BOOL; (* 循環水泵 1 熱繼電器(95-96) [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  Pump2OverloadOK AT %I1.0 : BOOL; (* 循環水泵 2 熱繼電器(95-96) [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  Pump1PressureOK AT %I1.1 : BOOL; (* 循環水泵1建壓完成回授 [NO; TRUE=已建壓; 斷線=FALSE] *)
  Pump2PressureOK AT %I1.2 : BOOL; (* 循環水泵2建壓完成回授 [NO; TRUE=已建壓; 斷線=FALSE] *)
  TankPumpLevelOK AT %I1.3 : BOOL; (* 水槽過低水位浮球(泵保護,位置在補水浮球下方) [NC; TRUE=水位足夠可以運轉泵; 斷線=FALSE; 安全=backup] *)
  ReturnWaterTemperature AT %IW116 : INT; (* 回水溫度計 4-20 mA,0–100 °C = 原始值 0…27648 [斷線=-32768] *)
  TankRefillLevelOK AT %I1.4 : BOOL; (* 水槽低水位浮球(補水用) [NC; TRUE=水位正常; 斷線=FALSE] *)
  CoolingTowerFanCmd AT %Q0.6 : BOOL; (* 冷卻水塔風扇啟停命令 *)
  MakeupValveCmd AT %Q0.7 : BOOL; (* 補水閥開關命令 *)
END_VAR
VAR
  SeparatorAlarm : BOOL; (* 單元間訊號:Separator → PlantMaster;分離器警報 *)
  SeparatorTrip : BOOL; (* 單元間訊號:Separator → PlantMaster;分離器跳脫(高高液位 / 高壓 / 訊號故障),鎖定到復歸 *)
  CoolingWaterPumpSetRunEnable : BOOL; (* 單元間訊號:PlantMaster → CoolingWaterPumpSet;循環水泵群運轉允許 *)
  CoolingTowerRunEnable : BOOL; (* 單元間訊號:PlantMaster → CoolingTower;冷卻水塔運轉允許 *)
  PumpsPressurized : BOOL; (* 單元間訊號:CoolingWaterPumpSet → PlantMaster;運轉中的循環水泵已建壓 *)
  PlantShutdownRequest : BOOL; (* 單元間訊號:CoolingWaterPumpSet → PlantMaster;兩台泵都不行時送出停機要求 *)
  CoolingWaterPumpAlarm : BOOL; (* 單元間訊號:CoolingWaterPumpSet → PlantMaster;循環水泵群警報 *)
  CoolingTowerAlarm : BOOL; (* 單元間訊號:CoolingTower → PlantMaster;冷卻水塔警報 *)
  u_Separator : FB_Separator;
  u_PlantMaster : FB_PlantMaster;
  u_CoolingWaterPumpSet : FB_CoolingWaterPumpSet;
  u_CoolingTower : FB_CoolingTower;
END_VAR

(* Separator:汽水分離器:液位控制排水閥;高高液位、高壓或儀表訊號故障時輸出跳脫訊號(由 PlantMaster 關主汽閥),低液位警報。 *)
u_Separator(
  SeparatorLevel := SeparatorLevel,
  SeparatorPressure := SeparatorPressure,
  DrainValveCmd => DrainValveCmd,
  SeparatorAlarm => SeparatorAlarm,
  SeparatorTrip => SeparatorTrip,
  SteamValveOpened := SteamValveOpened,
  AlarmResetPB := AlarmResetPB);

(* PlantMaster:起停順序與控制盤:啟動時先循環水泵建壓再開主汽閥,停機相反;急停、跳脫與要求停機時關主汽閥並鎖定,由人員復歸後再按啟動。主汽閥只由這個單元驅動。 *)
u_PlantMaster(
  StartPB := StartPB,
  StopPB := StopPB,
  AlarmResetPB := AlarmResetPB,
  EStopOK := EStopOK,
  HighPressureRelayOK := HighPressureRelayOK,
  MainSteamValveCmd => MainSteamValveCmd,
  CoolingWaterPumpSetRunEnable => CoolingWaterPumpSetRunEnable,
  CoolingTowerRunEnable => CoolingTowerRunEnable,
  RunLamp => RunLamp,
  AlarmLamp => AlarmLamp,
  SteamValveOpened := SteamValveOpened,
  SteamValveClosed := SteamValveClosed,
  SeparatorTrip := SeparatorTrip,
  SeparatorAlarm := SeparatorAlarm,
  PumpsPressurized := PumpsPressurized,
  PlantShutdownRequest := PlantShutdownRequest,
  CoolingWaterPumpAlarm := CoolingWaterPumpAlarm,
  CoolingTowerAlarm := CoolingTowerAlarm);

(* CoolingWaterPumpSet:循環水泵兩台一用一備:1 號為主泵,跳脫或沒有建壓就換 2 號;兩台都不行或水槽水位過低時警報並要求停機。 *)
u_CoolingWaterPumpSet(
  CoolingWaterPumpSetRunEnable := CoolingWaterPumpSetRunEnable,
  Pump1RunCmd => Pump1RunCmd,
  Pump2RunCmd => Pump2RunCmd,
  Pump1OverloadOK := Pump1OverloadOK,
  Pump2OverloadOK := Pump2OverloadOK,
  Pump1PressureOK := Pump1PressureOK,
  Pump2PressureOK := Pump2PressureOK,
  TankPumpLevelOK := TankPumpLevelOK,
  CoolingWaterPumpAlarm => CoolingWaterPumpAlarm,
  PlantShutdownRequest => PlantShutdownRequest,
  AlarmResetPB := AlarmResetPB,
  PumpsPressurized => PumpsPressurized);

(* CoolingTower:冷卻水塔:風扇依回水溫度啟停(有運轉允許時),水槽低水位自動補水,補水逾時警報。 *)
u_CoolingTower(
  CoolingTowerRunEnable := CoolingTowerRunEnable,
  ReturnWaterTemperature := ReturnWaterTemperature,
  TankRefillLevelOK := TankRefillLevelOK,
  CoolingTowerFanCmd => CoolingTowerFanCmd,
  MakeupValveCmd => MakeupValveCmd,
  CoolingTowerAlarm => CoolingTowerAlarm,
  AlarmResetPB := AlarmResetPB);
END_PROGRAM
