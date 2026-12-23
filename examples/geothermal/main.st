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
