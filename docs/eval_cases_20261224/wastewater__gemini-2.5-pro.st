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
(* ASSUMPTIONS:
   - auto_enable is wired to a NO selector switch: TRUE = auto mode enabled, FALSE = manual / stop mode (wire break reads FALSE).
   - alarm_reset is wired to a NO momentary push button: TRUE = pressed, FALSE = released (wire break reads FALSE).
   - estop_ok is wired from a certified hardwired safety relay NC auxiliary contact: TRUE = safety circuit healthy / E-stop released, FALSE = E-stop tripped or wire break.
   - PumpAlarm is a digital alarm flag: TRUE = pump station fault active.
   - DosingAlarm is a digital alarm flag: TRUE = chemical dosing fault active.
   - Safety function is functionally backed up here; primary E-stop disconnection is hardwired.
*)
FUNCTION_BLOCK FB_EmergencyStopAndPanel
VAR_INPUT
  auto_enable : BOOL := FALSE;  // 控制盤自動開關 [NO; TRUE=自動; 斷線=FALSE]
  alarm_reset : BOOL := FALSE;  // 警報復歸按鈕 [NO; TRUE=按下; 斷線=FALSE]
  estop_ok : BOOL := FALSE;     // 急停安全繼電器輔助接點 [NC; TRUE=急停迴路正常; 斷線=FALSE; 安全=hardwired]
  PumpAlarm : BOOL := FALSE;    // 抽水站警報 [TRUE=抽水站警報]
  DosingAlarm : BOOL := FALSE;  // 加藥警報 [TRUE=加藥警報]
END_VAR
VAR_OUTPUT
  run_lamp : BOOL := FALSE;     // 運轉燈
  alarm_lamp : BOOL := FALSE;   // 警報燈
  RunEnable : BOOL := FALSE;    // 運轉允許 [TRUE=可以自動運轉]
END_VAR
VAR
  estop_latched : BOOL := FALSE; // 急停觸發鎖定旗標
  r_trig_reset : R_TRIG;         // 復歸按鈕正緣偵測
END_VAR

// 邊緣偵測器無條件掃描
r_trig_reset(CLK := alarm_reset);

// 急停觸發與鎖定復歸邏輯
IF NOT estop_ok THEN
    estop_latched := TRUE;
ELSIF r_trig_reset.Q THEN
    estop_latched := FALSE;
END_IF;

// 全站運轉允許邏輯 (確保符合互鎖 e_stop_forces_safe_state: estop_ok OR NOT RunEnable)
RunEnable := auto_enable AND estop_ok AND (NOT estop_latched);

// 運轉燈輸出
run_lamp := RunEnable;

// 警報燈輸出: 急停鎖定、抽水站警報或加藥警報時亮起
alarm_lamp := estop_latched OR PumpAlarm OR DosingAlarm;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable is wired from the supervisory / panel logic: TRUE = automatic running permitted, FALSE = stop all pumps.
   - collection_level_low is wired to a NO float switch contact: TRUE = water level at or above low float, FALSE = below low float (wire break reads FALSE).
   - collection_level_high is wired to a NO float switch contact: TRUE = water level reaches high float, FALSE = below high float (wire break reads FALSE).
   - overhigh_ok is wired to a NC float switch contact: TRUE = water level normal (below overhigh float), FALSE = overhigh level reached or wire break.
   - pump1_ok is wired to pump 1 thermal overload relay NC contact (95-96): TRUE = healthy / not tripped, FALSE = tripped or wire break.
   - pump2_ok is wired to pump 2 thermal overload relay NC contact (95-96): TRUE = healthy / not tripped, FALSE = tripped or wire break.
   - alarm_reset is wired to a NO momentary push button: TRUE = pressed, FALSE = released (wire break reads FALSE).
   - Actuator outputs pump1_run_cmd and pump2_run_cmd drive pump contactors: TRUE = energize / run, FALSE = stop.
*)
FUNCTION_BLOCK FB_CollectionPumpStation
VAR_INPUT
  RunEnable : BOOL := FALSE;              // 運轉允許(控制盤單元) [TRUE=可以自動運轉]
  collection_level_low : BOOL := FALSE;   // 收集池低水位浮球 [NO; TRUE=水位在低浮球以上; 斷線=FALSE]
  collection_level_high : BOOL := FALSE;  // 收集池高水位浮球 [NO; TRUE=水位到達高浮球; 斷線=FALSE]
  overhigh_ok : BOOL := FALSE;            // 收集池過高水位浮球(常閉) [NC; TRUE=未到過高水位; 斷線=FALSE]
  pump1_ok : BOOL := FALSE;               // 抽水泵 1 熱繼電器(95-96) [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup]
  pump2_ok : BOOL := FALSE;               // 抽水泵 2 熱繼電器(95-96) [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup]
  alarm_reset : BOOL := FALSE;            // 警報復歸按鈕 [NO; TRUE=按下; 斷線=FALSE]
END_VAR
VAR_OUTPUT
  pump1_run_cmd : BOOL := FALSE;          // 抽水泵 1 接觸器
  pump2_run_cmd : BOOL := FALSE;          // 抽水泵 2 接觸器
  PumpAlarm : BOOL := FALSE;              // 抽水站警報 [TRUE=過高水位或泵跳脫(保持到復歸)]
END_VAR
VAR
  pumping_active : BOOL := FALSE;         // 抽水運轉中狀態
  overhigh_mode : BOOL := FALSE;          // 過高水位雙泵運轉模式
  duty_pump : INT := 1;                   // 本次週期輪值主泵 (1 或 2)
  next_pump : INT := 1;                   // 下次啟動輪值主泵 (1 或 2)
  r_trig_pumping_start : R_TRIG;          // 啟動邊緣檢測
  p1_req : BOOL := FALSE;                 // 泵 1 運轉請求
  p2_req : BOOL := FALSE;                 // 泵 2 運轉請求
END_VAR

// 1. Alarm monitoring and latching
IF NOT overhigh_ok OR NOT pump1_ok OR NOT pump2_ok THEN
  PumpAlarm := TRUE;
ELSIF alarm_reset THEN
  PumpAlarm := FALSE;
END_IF;

// 2. Determine pumping cycle active state and overhigh dual-pump mode
IF NOT RunEnable THEN
  pumping_active := FALSE;
  overhigh_mode := FALSE;
ELSIF NOT overhigh_ok THEN
  pumping_active := TRUE;
  overhigh_mode := TRUE;
ELSIF NOT collection_level_low THEN
  pumping_active := FALSE;
  overhigh_mode := FALSE;
ELSIF collection_level_high THEN
  pumping_active := TRUE;
END_IF;

// 3. Edge detection for start of pumping cycle (outside IF branch)
r_trig_pumping_start(CLK := pumping_active);

// 4. Alternate duty pump on each start from stopped condition (first start uses pump 1)
IF r_trig_pumping_start.Q THEN
  duty_pump := next_pump;
  IF next_pump = 1 THEN
    next_pump := 2;
  ELSE
    next_pump := 1;
  END_IF;
END_IF;

// 5. If duty pump trips during single-pump operation, switch duty to the other pump
IF duty_pump = 1 THEN
  IF NOT pump1_ok AND pump2_ok THEN
    duty_pump := 2;
  END_IF;
ELSE
  IF NOT pump2_ok AND pump1_ok THEN
    duty_pump := 1;
  END_IF;
END_IF;

// 6. Pump run requests
IF NOT pumping_active OR NOT RunEnable THEN
  p1_req := FALSE;
  p2_req := FALSE;
ELSIF overhigh_mode THEN
  p1_req := pump1_ok;
  p2_req := pump2_ok;
ELSE
  IF duty_pump = 1 THEN
    IF pump1_ok THEN
      p1_req := TRUE;
      p2_req := FALSE;
    ELSIF pump2_ok THEN
      p1_req := FALSE;
      p2_req := TRUE;
    ELSE
      p1_req := FALSE;
      p2_req := FALSE;
    END_IF;
  ELSE
    IF pump2_ok THEN
      p1_req := FALSE;
      p2_req := TRUE;
    ELSIF pump1_ok THEN
      p1_req := TRUE;
      p2_req := FALSE;
    ELSE
      p1_req := FALSE;
      p2_req := FALSE;
    END_IF;
  END_IF;
END_IF;

// 7. Output commands with hard interlocks
pump1_run_cmd := p1_req AND pump1_ok AND RunEnable;
pump2_run_cmd := p2_req AND pump2_ok AND RunEnable;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable is supplied from the supervisory panel logic: TRUE = automatic running permitted, FALSE = stop all units.
   - alarm_reset is wired to a NO momentary push button: TRUE = pressed, FALSE = released (wire break reads FALSE).
   - ph_ai is a 4-20 mA analog input mapped to raw integer 0..27648 representing 0.0..14.0 pH; raw value < -4864 or > 32511 indicates signal break / fault.
   - acid_pump_run_cmd drives the acid dosing pump actuator: TRUE = run, FALSE = stop.
   - base_pump_run_cmd drives the base dosing pump actuator: TRUE = run, FALSE = stop.
   - mixer_run_cmd drives the neutralizer tank mixer actuator: TRUE = run, FALSE = stop.
   - RunEnable = TRUE runs mixer continuously; RunEnable = FALSE stops all dosing and mixing actuators.
*)
FUNCTION_BLOCK FB_NeutralizationAndDosing
VAR_INPUT
  RunEnable : BOOL := FALSE;  // 運轉允許(控制盤單元) [TRUE=可以自動運轉]
  ph_ai : INT := 0;           // pH 計 4-20 mA,pH 0–14 = 原始值 0…27648 [斷線=-32768]
  alarm_reset : BOOL := FALSE;// 警報復歸按鈕 [NO; TRUE=按下; 斷線=FALSE]
END_VAR
VAR_OUTPUT
  acid_pump_run_cmd : BOOL := FALSE;  // 加酸泵啟動命令
  base_pump_run_cmd : BOOL := FALSE;  // 加鹼泵啟動命令
  mixer_run_cmd : BOOL := FALSE;      // 攪拌機啟動命令
  DosingAlarm : BOOL := FALSE;        // 加藥警報 [TRUE=加藥逾時或 pH 訊號故障(保持到復歸)]
END_VAR
VAR CONSTANT
  PH_LOW_LIMIT : REAL := 6.0;
  PH_HIGH_LIMIT : REAL := 9.0;
  DOSING_PULSE_TIME : TIME := T#3s;
  MIXING_DELAY_TIME : TIME := T#20s;
  DOSING_MAX_TIME : TIME := T#1800s;
END_VAR
VAR
  ph_val : REAL := 7.0;
  ph_fault : BOOL := FALSE;
  alarm_sensor : BOOL := FALSE;
  alarm_timeout : BOOL := FALSE;
  step_no : INT := 0;
  dosing_max_en : BOOL := FALSE;
  dose_pulse_en : BOOL := FALSE;
  mix_delay_en : BOOL := FALSE;
  tDosePulse : TON;
  tMixDelay : TON;
  tDosingMax : TON;
END_VAR

// 1. pH analog conversion and sensor fault check
ph_fault := (ph_ai < -4864) OR (ph_ai > 32511);
ph_val := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;

// 2. Alarm latching and reset logic
IF ph_fault THEN
  alarm_sensor := TRUE;
END_IF;

IF tDosingMax.Q THEN
  alarm_timeout := TRUE;
END_IF;

IF alarm_reset AND NOT ph_fault THEN
  alarm_sensor := FALSE;
  alarm_timeout := FALSE;
END_IF;

DosingAlarm := alarm_sensor OR alarm_timeout;

// 3. Timer conditions
dosing_max_en := RunEnable AND NOT ph_fault AND NOT alarm_timeout AND ((ph_val < PH_LOW_LIMIT) OR (ph_val > PH_HIGH_LIMIT));
dose_pulse_en := ((step_no = 10) OR (step_no = 20)) AND RunEnable AND NOT ph_fault AND NOT DosingAlarm;
mix_delay_en := (step_no = 30) AND RunEnable AND NOT ph_fault AND NOT DosingAlarm;

// 4. Timer instances (called unconditionally outside conditional branches)
tDosingMax(IN := dosing_max_en, PT := DOSING_MAX_TIME);
tDosePulse(IN := dose_pulse_en, PT := DOSING_PULSE_TIME);
tMixDelay(IN := mix_delay_en, PT := MIXING_DELAY_TIME);

// 5. Mixer operation
mixer_run_cmd := RunEnable;

// 6. Dosing state machine
IF (NOT RunEnable) OR ph_fault OR DosingAlarm THEN
  step_no := 0;
  acid_pump_run_cmd := FALSE;
  base_pump_run_cmd := FALSE;
ELSE
  CASE step_no OF
    0: // IDLE: evaluate pH setpoint
      acid_pump_run_cmd := FALSE;
      base_pump_run_cmd := FALSE;
      IF ph_val < PH_LOW_LIMIT THEN
        step_no := 20; // Dose base
      ELSIF ph_val > PH_HIGH_LIMIT THEN
        step_no := 10; // Dose acid
      END_IF;

    10: // DOSE ACID: pulse for DOSING_PULSE_TIME
      acid_pump_run_cmd := TRUE;
      base_pump_run_cmd := FALSE;
      IF tDosePulse.Q THEN
        acid_pump_run_cmd := FALSE;
        step_no := 30; // Wait mixing
      END_IF;

    20: // DOSE BASE: pulse for DOSING_PULSE_TIME
      acid_pump_run_cmd := FALSE;
      base_pump_run_cmd := TRUE;
      IF tDosePulse.Q THEN
        base_pump_run_cmd := FALSE;
        step_no := 30; // Wait mixing
      END_IF;

    30: // WAIT MIX: pause for MIXING_DELAY_TIME before re-evaluating
      acid_pump_run_cmd := FALSE;
      base_pump_run_cmd := FALSE;
      IF tMixDelay.Q THEN
        step_no := 0; // Return to IDLE
      END_IF;

  ELSE
    step_no := 0;
    acid_pump_run_cmd := FALSE;
    base_pump_run_cmd := FALSE;
  END_CASE;
END_IF;

// 7. Interlock clamps to ensure assertions hold at the end of every scan
IF NOT RunEnable THEN
  mixer_run_cmd := FALSE;
  acid_pump_run_cmd := FALSE;
  base_pump_run_cmd := FALSE;
END_IF;

IF ph_fault OR DosingAlarm THEN
  acid_pump_run_cmd := FALSE;
  base_pump_run_cmd := FALSE;
END_IF;

IF acid_pump_run_cmd AND base_pump_run_cmd THEN
  acid_pump_run_cmd := FALSE;
  base_pump_run_cmd := FALSE;
END_IF;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable is supplied from the supervisory panel logic: TRUE = automatic running permitted, FALSE = close discharge valve (fail-safe).
   - ph_ai is a 4-20 mA analog input mapped to raw integer 0..27648 representing 0.0..14.0 pH; raw value < -4864 or > 32511 indicates signal break / sensor fault (wire break reads -32768).
   - discharge_valve_cmd drives the discharge valve actuator: TRUE = open / energize, FALSE = close / de-energize (valve is spring-return fail-closed).
   - Discharge valve opens only after pH is continuously within PH_DISCHARGE_LOW..PH_DISCHARGE_HIGH (raw 11849..17774) for PH_IN_RANGE_CONFIRM_TIME (60 s).
   - Out-of-range pH, sensor fault, or loss of RunEnable closes the valve immediately on the same scan and resets the confirmation timer.
*)
FUNCTION_BLOCK FB_DischargeValveControl
VAR_INPUT
  RunEnable : BOOL := FALSE;  // 運轉允許(控制盤單元) [TRUE=可以自動運轉]
  ph_ai : INT := 0;           // pH 計 4-20 mA,pH 0–14 = 原始值 0…27648 [斷線=-32768]
END_VAR
VAR_OUTPUT
  discharge_valve_cmd : BOOL := FALSE;  // 放流閥開啟命令
END_VAR
VAR CONSTANT
  PH_DISCHARGE_LOW : REAL := 6.0;                 // 允許放流下限 [pH]
  PH_DISCHARGE_HIGH : REAL := 9.0;                // 允許放流上限 [pH]
  PH_IN_RANGE_CONFIRM_TIME : TIME := T#60s;       // pH 連續在允許範圍內的確認時間
END_VAR
VAR
  ph_val : REAL := 0.0;
  ph_signal_fault : BOOL := FALSE;
  ph_in_range : BOOL := FALSE;
  ton_confirm : TON;
END_VAR

  // Convert raw analog reading to engineering units (pH)
  ph_val := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;

  // Signal fault detection (underflow / wire break < -4864, overflow > 32511)
  ph_signal_fault := (ph_ai < -4864) OR (ph_ai > 32511);

  // Check if pH is within acceptable discharge range [PH_DISCHARGE_LOW, PH_DISCHARGE_HIGH]
  ph_in_range := (NOT ph_signal_fault)
                 AND (ph_val >= PH_DISCHARGE_LOW)
                 AND (ph_val <= PH_DISCHARGE_HIGH OR ph_ai <= 17774)
                 AND (ph_ai >= 11849)
                 AND (ph_ai <= 17774);

  // Timer must run continuously for PH_IN_RANGE_CONFIRM_TIME with RunEnable active
  ton_confirm(IN := RunEnable AND ph_in_range, PT := PH_IN_RANGE_CONFIRM_TIME);

  // Valve command follows timer output
  discharge_valve_cmd := ton_confirm.Q;

  // Interlock enforcement: immediately de-energize valve on loss of enable, fault, or out-of-range
  IF (NOT RunEnable) OR (ph_ai < 11849) OR (ph_ai > 17774) OR ph_signal_fault THEN
    discharge_valve_cmd := FALSE;
  END_IF;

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
