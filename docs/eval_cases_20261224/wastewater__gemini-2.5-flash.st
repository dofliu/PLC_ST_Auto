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
   - auto_enable: NO contact, TRUE = auto mode, reads FALSE on wire break.
   - alarm_reset: NO contact, TRUE = button pressed, reads FALSE on wire break.
   - estop_ok: NC contact, TRUE = emergency stop circuit OK, reads FALSE on wire break (hardwired safety relay).
   - PumpAlarm: TRUE = pump station alarm active.
   - DosingAlarm: TRUE = dosing alarm active.
   - E-stop trip latches the system; clearing the E-stop condition and pressing alarm_reset clears the latch.
*)

FUNCTION_BLOCK FB_EmergencyStopAndPanel
VAR_INPUT
  auto_enable : BOOL;  // 控制盤自動開關 [NO; TRUE=自動; 斷線=FALSE]
  alarm_reset : BOOL;  // 警報復歸按鈕 [NO; TRUE=按下; 斷線=FALSE]
  estop_ok : BOOL;  // 急停安全繼電器輔助接點 [NC; TRUE=急停迴路正常; 斷線=FALSE; 安全=hardwired]
  PumpAlarm : BOOL;  // 抽水站警報 [TRUE=抽水站警報]
  DosingAlarm : BOOL;  // 加藥警報 [TRUE=加藥警報]
END_VAR
VAR_OUTPUT
  run_lamp : BOOL;  // 運轉燈
  alarm_lamp : BOOL;  // 警報燈
  RunEnable : BOOL;  // 運轉允許 [TRUE=可以自動運轉]
END_VAR
VAR
  estop_latched : BOOL;
  r_trig_reset : R_TRIG;
END_VAR

  // Edge detection for alarm reset button
  r_trig_reset(CLK := alarm_reset);

  // Latched E-stop trip logic
  IF NOT estop_ok THEN
    estop_latched := TRUE;
  ELSIF r_trig_reset.Q AND estop_ok THEN
    estop_latched := FALSE;
  END_IF;

  // RunEnable logic: requires estop OK, no E-stop latch, and auto_enable
  IF NOT estop_ok OR estop_latched THEN
    RunEnable := FALSE;
  ELSE
    RunEnable := auto_enable;
  END_IF;

  // Lamp outputs
  run_lamp := RunEnable;
  alarm_lamp := estop_latched OR PumpAlarm OR DosingAlarm;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - auto_enable: NO contact, TRUE = auto mode, reads FALSE on wire break.
   - alarm_reset: NO contact, TRUE = button pressed, reads FALSE on wire break.
   - estop_ok: NC contact, TRUE = emergency stop circuit OK, reads FALSE on wire break (hardwired safety relay).
   - collection_level_low: NO contact, TRUE = water level is above low float, reads FALSE on wire break.
   - collection_level_high: NO contact, TRUE = water level has reached high float, reads FALSE on wire break.
   - overhigh_ok: NC contact, TRUE = water level is below overhigh level, reads FALSE on wire break (unsafe on break).
   - pump1_ok: NC contact, TRUE = pump 1 not tripped, reads FALSE on wire break.
   - pump2_ok: NC contact, TRUE = pump 2 not tripped, reads FALSE on wire break.
*)

FUNCTION_BLOCK FB_CollectionPumpStation
VAR_INPUT
  RunEnable : BOOL;  // 運轉允許(控制盤單元) [TRUE=可以自動運轉]
  collection_level_low : BOOL;  // 收集池低水位浮球 [NO; TRUE=水位在低浮球以上; 斷線=FALSE]
  collection_level_high : BOOL;  // 收集池高水位浮球 [NO; TRUE=水位到達高浮球; 斷線=FALSE]
  overhigh_ok : BOOL;  // 收集池過高水位浮球(常閉) [NC; TRUE=未到過高水位; 斷線=FALSE]
  pump1_ok : BOOL;  // 抽水泵 1 熱繼電器(95-96) [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup]
  pump2_ok : BOOL;  // 抽水泵 2 熱繼電器(95-96) [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup]
  alarm_reset : BOOL;  // 警報復歸按鈕 [NO; TRUE=按下; 斷線=FALSE]
END_VAR
VAR_OUTPUT
  pump1_run_cmd : BOOL;  // 抽水泵 1 接觸器
  pump2_run_cmd : BOOL;  // 抽水泵 2 接觸器
  PumpAlarm : BOOL;  // 抽水站警報 [TRUE=過高水位或泵跳脫(保持到復歸)]
END_VAR
VAR
  next_pump : INT := 1;  // 1 = next is pump 1, 2 = next is pump 2
  r_trig_start : R_TRIG;
  r_trig_reset : R_TRIG;
  running_prev : BOOL := FALSE;
  pump1_running : BOOL := FALSE;
  pump2_running : BOOL := FALSE;
  overhigh_latch : BOOL := FALSE;
  pump_trip_latch : BOOL := FALSE;
END_VAR

(* Edge detectors *)
r_trig_start(CLK := RunEnable AND collection_level_high);
r_trig_reset(CLK := alarm_reset);

(* Overhigh condition detection and latching *)
IF NOT overhigh_ok THEN
  overhigh_latch := TRUE;
END_IF;

(* Pump trip detection and latching *)
IF NOT pump1_ok OR NOT pump2_ok THEN
  pump_trip_latch := TRUE;
END_IF;

(* Alarm generation *)
PumpAlarm := overhigh_latch OR pump_trip_latch;

(* Alarm reset logic *)
IF r_trig_reset.Q AND overhigh_ok AND pump1_ok AND pump2_ok THEN
  overhigh_latch := FALSE;
  pump_trip_latch := FALSE;
  PumpAlarm := FALSE;
END_IF;

(* Alternating pump logic on transition from stopped to starting *)
running_prev := pump1_running OR pump2_running;
IF r_trig_start.Q AND NOT running_prev THEN
  IF next_pump = 1 THEN
    pump1_running := TRUE;
    pump2_running := FALSE;
    next_pump := 2;
  ELSE
    pump1_running := FALSE;
    pump2_running := TRUE;
    next_pump := 1;
  END_IF;
END_IF;

(* Overhigh level forces both pumps to run *)
IF RunEnable AND NOT overhigh_ok THEN
  pump1_running := TRUE;
  pump2_running := TRUE;
END_IF;

(* Single pump operation fault handling: immediate switchover on trip *)
IF pump1_running AND NOT pump2_running AND NOT pump1_ok THEN
  pump1_running := FALSE;
  pump2_running := TRUE;
END_IF;

IF pump2_running AND NOT pump1_running AND NOT pump2_ok THEN
  pump2_running := FALSE;
  pump1_running := TRUE;
END_IF;

(* Stop conditions: level drops below low float, or RunEnable lost *)
IF NOT RunEnable OR NOT collection_level_low THEN
  pump1_running := FALSE;
  pump2_running := FALSE;
END_IF;

(* Apply pump OK interlocks to commands *)
pump1_run_cmd := pump1_running AND pump1_ok AND RunEnable;
pump2_run_cmd := pump2_running AND pump2_ok AND RunEnable;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - alarm_reset: NO contact, TRUE = button pressed, reads FALSE on wire break.
   - ph_ai: raw analog input, reads -32768 on wire break, range 0..27648 = 0..14 pH, < -4864 or > 32511 indicates signal fault.
   - RunEnable: received from control panel / previous unit, TRUE = automatic run permitted.
   - no_simultaneous_acid_and_base: acid pump and base pump must never run at the same time.
   - no_dosing_on_ph_signal_break: dosing must be inhibited if pH signal is faulty.
   - dosing_needs_enable: dosing requires RunEnable, but mixer runs independently of faults/alarms when RunEnable is true.
*)
FUNCTION_BLOCK FB_NeutralizationAndDosing
VAR_INPUT
  RunEnable : BOOL;  // 運轉允許(控制盤單元) [TRUE=可以自動運轉]
  ph_ai : INT;  // pH 計 4-20 mA,pH 0–14 = 原始值 0…27648 [斷線=-32768]
  alarm_reset : BOOL;  // 警報復歸按鈕 [NO; TRUE=按下; 斷線=FALSE]
END_VAR
VAR_OUTPUT
  acid_pump_run_cmd : BOOL;  // 加酸泵啟動命令
  base_pump_run_cmd : BOOL;  // 加鹼泵啟動命令
  mixer_run_cmd : BOOL;  // 攪拌機啟動命令
  DosingAlarm : BOOL;  // 加藥警報 [TRUE=加藥逾時或 pH 訊號故障(保持到復歸)]
END_VAR
VAR
  state : INT;  // 0: Idle/Check, 1: Acid Dosing, 2: Acid Mixing Wait, 3: Base Dosing, 4: Base Mixing Wait, 99: Fault/Alarm
  ph_value : REAL;
  signal_fault : BOOL;
  timer_pulse : TON;
  timer_delay : TON;
  timer_max : TON;
  r_trig_reset : R_TRIG;
  no_simultaneous_acid_and_base : BOOL;
  no_dosing_on_ph_signal_break : BOOL;
  dosing_needs_enable : BOOL;
END_VAR
VAR CONSTANT
  PH_LOW_LIMIT : REAL := 6.0;
  PH_HIGH_LIMIT : REAL := 9.0;
  DOSING_PULSE_TIME : TIME := T#3s;
  MIXING_DELAY_TIME : TIME := T#20s;
  DOSING_MAX_TIME : TIME := T#1800s;
END_VAR

  // Analog conversion and signal fault detection
  ph_value := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
  signal_fault := (ph_ai < -4864) OR (ph_ai > 32511);

  // Edge detection for alarm reset
  r_trig_reset(CLK := alarm_reset);

  // Timers execution (outside case branches)
  timer_pulse(IN := (state = 1) OR (state = 3), PT := DOSING_PULSE_TIME);
  timer_delay(IN := (state = 2) OR (state = 4), PT := MIXING_DELAY_TIME);
  timer_max(IN := ((state = 1) OR (state = 2) OR (state = 3) OR (state = 4)) AND NOT signal_fault, PT := DOSING_MAX_TIME);

  // Alarm and fault handling
  IF signal_fault OR timer_max.Q THEN
    DosingAlarm := TRUE;
    state := 99;
  ELSIF DosingAlarm AND r_trig_reset.Q AND NOT signal_fault THEN
    DosingAlarm := FALSE;
    state := 0;
  END_IF;

  // Mixer control: RunEnable = TRUE 時 mixer_run_cmd 一直運轉 (regardless of DosingAlarm/fault state)
  mixer_run_cmd := RunEnable;

  // State machine for neutralization and dosing
  IF NOT RunEnable OR DosingAlarm THEN
    acid_pump_run_cmd := FALSE;
    base_pump_run_cmd := FALSE;
    IF NOT DosingAlarm THEN
      state := 0;
    END_IF;
  ELSE
    CASE state OF
      0:
        acid_pump_run_cmd := FALSE;
        base_pump_run_cmd := FALSE;
        IF ph_value > PH_HIGH_LIMIT THEN
          state := 1;
        ELSIF ph_value < PH_LOW_LIMIT THEN
          state := 3;
        END_IF;

      1:  // Acid dosing pulse
        acid_pump_run_cmd := TRUE;
        base_pump_run_cmd := FALSE;
        IF timer_pulse.Q THEN
          acid_pump_run_cmd := FALSE;
          state := 2;
        END_IF;

      2:  // Acid mixing wait
        acid_pump_run_cmd := FALSE;
        base_pump_run_cmd := FALSE;
        IF timer_delay.Q THEN
          IF ph_value > PH_HIGH_LIMIT THEN
            state := 1;
          ELSIF ph_value < PH_LOW_LIMIT THEN
            state := 3;
          ELSE
            state := 0;
          END_IF;
        END_IF;

      3:  // Base dosing pulse
        acid_pump_run_cmd := FALSE;
        base_pump_run_cmd := TRUE;
        IF timer_pulse.Q THEN
          base_pump_run_cmd := FALSE;
          state := 4;
        END_IF;

      4:  // Base mixing wait
        acid_pump_run_cmd := FALSE;
        base_pump_run_cmd := FALSE;
        IF timer_delay.Q THEN
          IF ph_value < PH_LOW_LIMIT THEN
            state := 3;
          ELSIF ph_value > PH_HIGH_LIMIT THEN
            state := 1;
          ELSE
            state := 0;
          END_IF;
        END_IF;

      99:
        acid_pump_run_cmd := FALSE;
        base_pump_run_cmd := FALSE;

    END_CASE;
  END_IF;

  // Interlocks checked every scan
  no_simultaneous_acid_and_base := NOT (acid_pump_run_cmd AND base_pump_run_cmd);
  no_dosing_on_ph_signal_break := NOT ((acid_pump_run_cmd OR base_pump_run_cmd) AND signal_fault);
  dosing_needs_enable := RunEnable OR NOT (acid_pump_run_cmd OR base_pump_run_cmd);

  IF NOT no_simultaneous_acid_and_base OR NOT no_dosing_on_ph_signal_break OR NOT dosing_needs_enable THEN
    acid_pump_run_cmd := FALSE;
    base_pump_run_cmd := FALSE;
    DosingAlarm := TRUE;
    state := 99;
  END_IF;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable: received from control panel / previous unit, TRUE = automatic run permitted.
   - ph_ai: raw analog input, reads -32768 on wire break, range 0..27648 = 0..14 pH, < -4864 or > 32511 indicates signal fault.
   - discharge_valve_cmd: TRUE = open discharge valve (spring-return closed on power loss).
*)
FUNCTION_BLOCK FB_DischargeValveControl
VAR_INPUT
  RunEnable : BOOL;  // 運轉允許(控制盤單元) [TRUE=可以自動運轉]
  ph_ai : INT;  // pH 計 4-20 mA,pH 0–14 = 原始值 0…27648 [斷線=-32768]
END_VAR
VAR_OUTPUT
  discharge_valve_cmd : BOOL;  // 放流閥開啟命令
END_VAR
VAR
  ph_in_range : BOOL;
  ph_signal_ok : BOOL;
  timer_in_range : TON;
  ph_value : REAL;
END_VAR
VAR CONSTANT
  PH_DISCHARGE_LOW : REAL := 6.0;
  PH_DISCHARGE_HIGH : REAL := 9.0;
  PH_IN_RANGE_CONFIRM_TIME : TIME := T#60s;
END_VAR

  // Convert raw analog input to engineering units (pH)
  ph_value := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;

  // Check if pH signal is valid (not broken or out of range)
  ph_signal_ok := (ph_ai >= -4864) AND (ph_ai <= 32511);

  // Check if pH is within allowable discharge range
  ph_in_range := ph_signal_ok AND (ph_value >= PH_DISCHARGE_LOW) AND (ph_value <= PH_DISCHARGE_HIGH);

  // Timer for continuous valid pH range confirmation
  timer_in_range(IN := RunEnable AND ph_in_range, PT := PH_IN_RANGE_CONFIRM_TIME);

  // Valve control logic:
  // Opens only when RunEnable is true and pH is continuously in range for the confirm time.
  // Closes immediately if out of range, signal fault, or RunEnable is lost.
  IF RunEnable AND ph_signal_ok AND timer_in_range.Q THEN
    discharge_valve_cmd := TRUE;
  ELSE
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
