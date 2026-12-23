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
