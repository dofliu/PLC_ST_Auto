(* FB_CoolingWaterPumpSet:循環水泵一用一備(E17 匿名示範,依 03_final.spec.json 的單元 CoolingWaterPumpSet)。
   1 號為主泵;熱繼電器跳脫或連續 5 秒沒有壓力(啟動時與運轉中都算)→ 換 2 號泵並警報。
   兩台都不行、或水槽水位過低 → 停泵、警報並鎖定 PlantShutdownRequest,由 FB_PlantMaster 整組停機。
   換到 2 號後一直用 2 號,停機並復歸後下次啟動才回到 1 號。 *)
TYPE E_Pump : (OFF, PUMP1, PUMP2, FAILED); END_TYPE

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
