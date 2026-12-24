(* ASSUMPTIONS (control spec EmergencyStopAndPanel; confirm on site):
   - auto_enable(%I0.0):NO 接點,TRUE = 自動,斷線時讀到 FALSE
   - alarm_reset(%I0.1):NO 接點,TRUE = 按下,斷線時讀到 FALSE
   - estop_ok(%I0.2):NC 接點,TRUE = 急停迴路正常,斷線時讀到 FALSE,由安全迴路硬體處理(hardwired),程式只能讀取 / 備援
   - PumpAlarm:TRUE = 抽水站警報
   - DosingAlarm:TRUE = 加藥警報
   - RunEnable:TRUE = 可以自動運轉
   - 安全責任「emergency_stop_hardwired」:認證安全繼電器(點位 estop_ok);主控 PLC 程式只算功能層備援,不可取代
   - 控制規格 EmergencyStopAndPanel 雜湊 4d5efef37477f55a:示範工程師 2026-12-24 簽核
*)
(* ASSUMPTIONS (control spec CollectionPumpStation; confirm on site):
   - RunEnable:TRUE = 可以自動運轉
   - collection_level_low(%I0.3):NO 接點,TRUE = 水位在低浮球以上,斷線時讀到 FALSE
   - collection_level_high(%I0.4):NO 接點,TRUE = 水位到達高浮球,斷線時讀到 FALSE
   - overhigh_ok(%I0.5):NC 接點,TRUE = 未到過高水位,斷線時讀到 FALSE
   - pump1_ok(%I0.6):NC 接點,TRUE = 未跳脫,斷線時讀到 FALSE,本程式為功能層備援(非安全等級)
   - pump2_ok(%I0.7):NC 接點,TRUE = 未跳脫,斷線時讀到 FALSE,本程式為功能層備援(非安全等級)
   - alarm_reset(%I0.1):NO 接點,TRUE = 按下,斷線時讀到 FALSE
   - PumpAlarm:TRUE = 過高水位或泵跳脫(保持到復歸)
   - 控制規格 CollectionPumpStation 雜湊 4d5efef37477f55a:示範工程師 2026-12-24 簽核
*)
(* ASSUMPTIONS (control spec NeutralizationAndDosing; confirm on site):
   - RunEnable:TRUE = 可以自動運轉
   - ph_ai(%IW96):斷線時讀到 -32768
   - alarm_reset(%I0.1):NO 接點,TRUE = 按下,斷線時讀到 FALSE
   - DosingAlarm:TRUE = 加藥逾時或 pH 訊號故障(保持到復歸)
   - 控制規格 NeutralizationAndDosing 雜湊 4d5efef37477f55a:示範工程師 2026-12-24 簽核
*)
(* ASSUMPTIONS (control spec DischargeValveControl; confirm on site):
   - RunEnable:TRUE = 可以自動運轉
   - ph_ai(%IW96):斷線時讀到 -32768
   - 控制規格 DischargeValveControl 雜湊 4d5efef37477f55a:示範工程師 2026-12-24 簽核
*)
(* FB_NeutralizationAndDosing:中和槽加酸 / 加鹼,依 03_final.spec.json。 *)
TYPE E_Dose : (JUDGE, ACID, BASE, MIXING, LOCKED); END_TYPE

(* FB_EmergencyStopAndPanel:控制盤,依 03_final.spec.json 的單元 EmergencyStopAndPanel。急停由安全繼電器硬線執行,這裡是功能層備援。 *)
FUNCTION_BLOCK FB_EmergencyStopAndPanel
VAR_INPUT
  auto_enable : BOOL;       (* NO,TRUE = 自動 *)
  alarm_reset : BOOL;       (* NO,TRUE = 按下 *)
  estop_ok : BOOL;          (* NC,TRUE = 急停迴路正常 *)
  PumpAlarm : BOOL;
  DosingAlarm : BOOL;
END_VAR
VAR_OUTPUT
  RunEnable : BOOL;
  run_lamp : BOOL;
  alarm_lamp : BOOL;
END_VAR
VAR
  estopLatch : BOOL;        (* 急停發生過,等人員復歸 *)
END_VAR

IF NOT estop_ok THEN
  estopLatch := TRUE;
ELSIF alarm_reset THEN
  estopLatch := FALSE;
END_IF;
RunEnable := auto_enable AND estop_ok AND NOT estopLatch;
run_lamp := RunEnable;
alarm_lamp := estopLatch OR PumpAlarm OR DosingAlarm;
END_FUNCTION_BLOCK

(* FB_CollectionPumpStation:收集池兩台抽水泵輪流用,依 03_final.spec.json。 *)
FUNCTION_BLOCK FB_CollectionPumpStation
VAR_INPUT
  RunEnable : BOOL;
  collection_level_low : BOOL;    (* NO,TRUE = 水位在低浮球以上 *)
  collection_level_high : BOOL;   (* NO,TRUE = 到達高浮球 *)
  overhigh_ok : BOOL;             (* NC,TRUE = 未到過高水位 *)
  pump1_ok : BOOL;                (* NC,TRUE = 未跳脫 *)
  pump2_ok : BOOL;
  alarm_reset : BOOL;
END_VAR
VAR_OUTPUT
  pump1_run_cmd : BOOL;
  pump2_run_cmd : BOOL;
  PumpAlarm : BOOL;
END_VAR
VAR
  running : BOOL;                 (* 抽水中:高浮球啟動、低浮球停止 *)
  both : BOOL;                    (* 到過過高水位:兩台一起抽到低水位 *)
  useP2 : BOOL := TRUE;           (* 目前輪到 2 號(第一次啟動會先換成 1 號) *)
END_VAR

IF NOT RunEnable OR NOT collection_level_low AND overhigh_ok THEN
  running := FALSE;
  both := FALSE;
ELSIF collection_level_high OR NOT overhigh_ok THEN
  IF NOT running THEN
    useP2 := NOT useP2;
  END_IF;
  running := TRUE;
END_IF;
IF running AND NOT overhigh_ok THEN
  both := TRUE;
END_IF;

pump1_run_cmd := running AND pump1_ok AND (both OR NOT useP2 OR NOT pump2_ok);
pump2_run_cmd := running AND pump2_ok AND (both OR useP2 OR NOT pump1_ok);

IF NOT overhigh_ok OR NOT pump1_ok OR NOT pump2_ok THEN
  PumpAlarm := TRUE;
ELSIF alarm_reset THEN
  PumpAlarm := FALSE;
END_IF;
END_FUNCTION_BLOCK

FUNCTION_BLOCK FB_NeutralizationAndDosing
VAR_INPUT
  RunEnable : BOOL;
  ph_ai : INT;                    (* 4-20 mA:pH 0–14 = 0…27648 *)
  alarm_reset : BOOL;
END_VAR
VAR_OUTPUT
  acid_pump_run_cmd : BOOL;
  base_pump_run_cmd : BOOL;
  mixer_run_cmd : BOOL;
  DosingAlarm : BOOL;
END_VAR
VAR
  st : E_Dose;
  ph : REAL;
  signalOk : BOOL;
  outOfRange : BOOL;
  tPulse : TON;
  tMix : TON;
  tMax : TON;
END_VAR
VAR CONSTANT
  PH_LOW_LIMIT : REAL := 6.0;
  PH_HIGH_LIMIT : REAL := 9.0;
  DOSING_PULSE_TIME : TIME := T#3s;
  MIXING_DELAY_TIME : TIME := T#20s;
  DOSING_MAX_TIME : TIME := T#30m;
END_VAR

signalOk := ph_ai >= -4864 AND ph_ai <= 32511;
ph := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
outOfRange := ph < PH_LOW_LIMIT OR ph > PH_HIGH_LIMIT;

tPulse(IN := st = E_Dose#ACID OR st = E_Dose#BASE, PT := DOSING_PULSE_TIME);
tMix(IN := st = E_Dose#MIXING, PT := MIXING_DELAY_TIME);
tMax(IN := RunEnable AND signalOk AND outOfRange AND st <> E_Dose#LOCKED, PT := DOSING_MAX_TIME);

IF NOT signalOk OR tMax.Q THEN
  DosingAlarm := TRUE;
ELSIF alarm_reset THEN
  DosingAlarm := FALSE;
END_IF;

IF tMax.Q THEN
  st := E_Dose#LOCKED;
ELSIF st = E_Dose#LOCKED THEN
  IF NOT DosingAlarm THEN
    st := E_Dose#JUDGE;
  END_IF;
ELSIF NOT RunEnable OR NOT signalOk THEN
  st := E_Dose#JUDGE;
END_IF;

IF RunEnable AND signalOk THEN
  CASE st OF
    E_Dose#JUDGE:
      IF ph < PH_LOW_LIMIT THEN
        st := E_Dose#BASE;
      ELSIF ph > PH_HIGH_LIMIT THEN
        st := E_Dose#ACID;
      END_IF;
    E_Dose#ACID, E_Dose#BASE:
      IF tPulse.Q THEN
        st := E_Dose#MIXING;
      END_IF;
    E_Dose#MIXING:
      IF tMix.Q THEN
        st := E_Dose#JUDGE;
      END_IF;
    E_Dose#LOCKED:                 (* 等人員復歸:不加藥 *)
      acid_pump_run_cmd := FALSE;
  END_CASE;
END_IF;

acid_pump_run_cmd := st = E_Dose#ACID;
base_pump_run_cmd := st = E_Dose#BASE;
mixer_run_cmd := RunEnable;
END_FUNCTION_BLOCK

(* FB_DischargeValveControl:pH 連續合格 60 秒才開放流閥,依 03_final.spec.json。閥失電由彈簧關閉。 *)
FUNCTION_BLOCK FB_DischargeValveControl
VAR_INPUT
  RunEnable : BOOL;
  ph_ai : INT;                    (* 4-20 mA:pH 0–14 = 0…27648 *)
END_VAR
VAR_OUTPUT
  discharge_valve_cmd : BOOL;
END_VAR
VAR
  ph : REAL;
  inRange : BOOL;
  tOk : TON;
END_VAR
VAR CONSTANT
  PH_DISCHARGE_LOW : REAL := 6.0;
  PH_DISCHARGE_HIGH : REAL := 9.0;
  PH_IN_RANGE_CONFIRM_TIME : TIME := T#60s;
END_VAR

ph := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
inRange := RunEnable AND ph >= PH_DISCHARGE_LOW AND ph <= PH_DISCHARGE_HIGH;   (* 斷線與超量程一定在範圍外 *)
tOk(IN := inRange, PT := PH_IN_RANGE_CONFIRM_TIME);
discharge_valve_cmd := tOk.Q;
END_FUNCTION_BLOCK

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
