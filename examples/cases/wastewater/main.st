(* WasteWater:由控制規格「小型食品加工廠廢水處理站」自動產生的接線程式(不經 LLM)。
   每個單元一個 FUNCTION_BLOCK,以同名參數接線;實體位址只在這裡宣告。控制邏輯請寫在各 FB,不要寫在主程式。
   以下單元間訊號互相依賴,接收端會晚一個掃描週期:PumpAlarm(CollectionPumpStation → EmergencyStopAndPanel)、DosingAlarm(NeutralizationAndDosing → EmergencyStopAndPanel)
*)
PROGRAM WasteWater
VAR
  auto_enable AT %I0.0 : BOOL; (* 控制盤自動開關 [NO; TRUE=自動; 斷線=FALSE] *)
  alarm_reset AT %I0.1 : BOOL; (* 警報復歸按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  estop_ok AT %I0.2 : BOOL; (* 急停安全繼電器輔助接點 [NC; TRUE=急停迴路正常; 斷線=FALSE; 安全=hardwired] *)
  run_lamp AT %Q0.0 : BOOL; (* 運轉燈 *)
  alarm_lamp AT %Q0.1 : BOOL; (* 警報燈 *)
  collection_level_low AT %I0.3 : BOOL; (* 收集池低水位浮球 [NO; TRUE=水位在低浮球以上; 斷線=FALSE] *)
  collection_level_high AT %I0.4 : BOOL; (* 收集池高水位浮球 [NO; TRUE=水位到達高浮球; 斷線=FALSE] *)
  overhigh_ok AT %I0.5 : BOOL; (* 收集池過高水位浮球(常閉) [NC; TRUE=未到過高水位; 斷線=FALSE] *)
  pump1_ok AT %I0.6 : BOOL; (* 抽水泵 1 熱繼電器(95-96) [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  pump2_ok AT %I0.7 : BOOL; (* 抽水泵 2 熱繼電器(95-96) [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  pump1_run_cmd AT %Q0.2 : BOOL; (* 抽水泵 1 接觸器 *)
  pump2_run_cmd AT %Q0.3 : BOOL; (* 抽水泵 2 接觸器 *)
  ph_ai AT %IW96 : INT; (* pH 計 4-20 mA,pH 0–14 = 原始值 0…27648 [斷線=-32768] *)
  acid_pump_run_cmd AT %Q0.4 : BOOL; (* 加酸泵啟動命令 *)
  base_pump_run_cmd AT %Q0.5 : BOOL; (* 加鹼泵啟動命令 *)
  mixer_run_cmd AT %Q0.6 : BOOL; (* 攪拌機啟動命令 *)
  discharge_valve_cmd AT %Q0.7 : BOOL; (* 放流閥開啟命令 *)
END_VAR
VAR
  PumpAlarm : BOOL; (* 單元間訊號:CollectionPumpStation → EmergencyStopAndPanel;抽水站警報 *)
  DosingAlarm : BOOL; (* 單元間訊號:NeutralizationAndDosing → EmergencyStopAndPanel;加藥警報 *)
  RunEnable : BOOL; (* 單元間訊號:EmergencyStopAndPanel → CollectionPumpStation、NeutralizationAndDosing、DischargeValveControl;運轉允許 *)
  u_EmergencyStopAndPanel : FB_EmergencyStopAndPanel;
  u_CollectionPumpStation : FB_CollectionPumpStation;
  u_NeutralizationAndDosing : FB_NeutralizationAndDosing;
  u_DischargeValveControl : FB_DischargeValveControl;
END_VAR

(* EmergencyStopAndPanel:控制盤:自動開關、急停、復歸、運轉燈與警報燈;產生全站的運轉允許 RunEnable。 *)
u_EmergencyStopAndPanel(
  auto_enable := auto_enable,
  alarm_reset := alarm_reset,
  estop_ok := estop_ok,
  run_lamp => run_lamp,
  alarm_lamp => alarm_lamp,
  PumpAlarm := PumpAlarm,
  DosingAlarm := DosingAlarm,
  RunEnable => RunEnable);

(* CollectionPumpStation:收集池抽水:低、高、過高三個浮球,兩台泵輪流用。沒有 RunEnable 時全部停止。 *)
u_CollectionPumpStation(
  RunEnable := RunEnable,
  collection_level_low := collection_level_low,
  collection_level_high := collection_level_high,
  overhigh_ok := overhigh_ok,
  pump1_ok := pump1_ok,
  pump2_ok := pump2_ok,
  pump1_run_cmd => pump1_run_cmd,
  pump2_run_cmd => pump2_run_cmd,
  alarm_reset := alarm_reset,
  PumpAlarm => PumpAlarm);

(* NeutralizationAndDosing:中和槽加藥:pH 低於下限加鹼、高於上限加酸;一次加 3 秒,停 20 秒再判斷。沒有 RunEnable 時全部停止。 *)
u_NeutralizationAndDosing(
  RunEnable := RunEnable,
  ph_ai := ph_ai,
  acid_pump_run_cmd => acid_pump_run_cmd,
  base_pump_run_cmd => base_pump_run_cmd,
  mixer_run_cmd => mixer_run_cmd,
  alarm_reset := alarm_reset,
  DosingAlarm => DosingAlarm);

(* DischargeValveControl:放流閥:pH 連續合格 60 秒才開,一超出範圍馬上關。沒有 RunEnable 時關閉。 *)
u_DischargeValveControl(RunEnable := RunEnable, ph_ai := ph_ai, discharge_valve_cmd => discharge_valve_cmd);
END_PROGRAM
