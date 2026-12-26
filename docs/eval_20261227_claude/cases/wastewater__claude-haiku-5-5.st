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
   - auto_enable: NO contact, TRUE = automatic mode, wire break reads FALSE (no safety function, safety level none)
   - alarm_reset: NO contact, TRUE = button pressed, wire break reads FALSE (no safety function, safety level none)
   - estop_ok: NC contact, TRUE = E-stop circuit healthy, wire break reads FALSE, FALSE = stop/trip (safety level hardwired)
   - Emergency stop is implemented by a certified hardwired safety relay; this FB is only a functional backup and never replaces it
   - estop_ok is evaluated every scan; a FALSE value immediately forces RunEnable = FALSE and sets the latched lock in the same scan
   - Lock is held in a RETAIN variable and survives power loss; it is released only by a rising edge on alarm_reset while estop_ok = TRUE
   - If the cause of an alarm is still present when alarm_reset is pressed, the alarm reappears immediately (reset clears alarms and lock only)
   - PumpAlarm and DosingAlarm are TRUE when the respective unit is in alarm; they are held/cleared by their own units, not by this FB
   - alarm_lamp follows the lock and the unit alarms; run_lamp follows RunEnable (automatic mode and E-stop healthy)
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
VAR RETAIN
  estop_lock : BOOL;  // 急停鎖定(斷電保持),急停時置位,復歸時清除
END_VAR
VAR
  rTrigReset : R_TRIG;  // 警報復歸按鈕上升緣
END_VAR

// Edge detector called once per scan outside any IF
rTrigReset(CLK := alarm_reset);

// Latch the lock: E-stop loss (NOT estop_ok) has priority and sets the lock
IF NOT estop_ok THEN
  estop_lock := TRUE;
ELSIF rTrigReset.Q AND estop_lock THEN
  // Reset only after E-stop circuit is healthy again and a new press of alarm_reset occurs
  estop_lock := FALSE;
END_IF;

// Run permission: automatic mode, E-stop healthy and no E-stop lock
// estop_ok is included explicitly so RunEnable can never be TRUE while estop_ok = FALSE
RunEnable := auto_enable AND estop_ok AND NOT estop_lock;

// Run lamp follows RunEnable
run_lamp := RunEnable;

// Alarm lamp: E-stop lock or any unit alarm
alarm_lamp := estop_lock OR PumpAlarm OR DosingAlarm;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - collection_level_low: NO contact, TRUE = level above low float; wire break reads FALSE, which is treated as level below low (stop)
   - collection_level_high: NO contact, TRUE = level has reached high float; wire break reads FALSE (no start from this input)
   - overhigh_ok: NC contact, TRUE = not at overhigh level; wire break reads FALSE and is treated as overhigh (both pumps run, alarm latched)
   - pump1_ok / pump2_ok: NC contacts from thermal relay 95-96, TRUE = not tripped; wire break reads FALSE and is treated as tripped; safety level backup
   - A tripped pump is not selected again until its thermal relay is manually reset in the panel (pump_ok returns TRUE)
   - No run feedback is used; pump commands are taken as running for trip detection (command TRUE and ok FALSE = trip)
   - RunEnable comes from the control panel unit (FB_EmergencyStopAndPanel); FALSE stops all pumps in the same scan; this FB is not a safety function
   - Alternation: each transition from all-stopped to running selects the other pump than the last one started; the first start after commissioning uses pump 1
   - If the duty pump trips while running, its command is removed in the same scan and the other pump is started in the same scan if its ok input is TRUE
   - Overhigh (overhigh_ok = FALSE) starts and runs both pumps until collection_level_low = FALSE; the overhigh run is latched in flood_run (not retained) so that it continues after the level drops below the high float
   - The overhigh alarm is latched; PumpAlarm is latched by overhigh or by a trip of a running pump; it is cleared only by a rising edge of alarm_reset while overhigh_ok, pump1_ok and pump2_ok are all TRUE
   - Alarm latch and alternation memory are held in VAR RETAIN (assumed to survive power loss); the run request and flood_run are not retained, so after power loss the pumps restart only if the level condition is present
   - No timers are used, so there is no dead time; all sensor and feedback inputs are discrete (no analog range or units)
   - Requirement ambiguity: the trip alarm is set only for a pump that was commanded to run in the previous scan; a stopped pump that fails its ok input does not raise the alarm, it only becomes unavailable
*)
FUNCTION_BLOCK FB_CollectionPumpStation
VAR_INPUT
  RunEnable : BOOL;  // run enable from control panel unit [TRUE = automatic run allowed]
  collection_level_low : BOOL;  // collection low float [NO; TRUE = level above low float; wire break = FALSE]
  collection_level_high : BOOL;  // collection high float [NO; TRUE = level reached high float; wire break = FALSE]
  overhigh_ok : BOOL;  // collection overhigh float [NC; TRUE = not at overhigh; wire break = FALSE]
  pump1_ok : BOOL;  // pump 1 thermal relay 95-96 [NC; TRUE = not tripped; wire break = FALSE; safety = backup]
  pump2_ok : BOOL;  // pump 2 thermal relay 95-96 [NC; TRUE = not tripped; wire break = FALSE; safety = backup]
  alarm_reset : BOOL;  // alarm reset button [NO; TRUE = pressed; wire break = FALSE]
END_VAR
VAR_OUTPUT
  pump1_run_cmd : BOOL;  // pump 1 contactor
  pump2_run_cmd : BOOL;  // pump 2 contactor
  PumpAlarm : BOOL;  // station alarm [TRUE = overhigh or pump trip, held until reset]
END_VAR
VAR
  run_req : BOOL := FALSE;  // pumping cycle active (not retained)
  start_cond : BOOL := FALSE;
  stop_cond : BOOL := FALSE;
  overhigh : BOOL := FALSE;
  flood_run : BOOL := FALSE;  // both pumps run until level below low float (not retained)
  r_trig_run : R_TRIG;
  r_trig_reset : R_TRIG;
  active_pump : INT := 1;  // duty pump when only one pump runs (1 or 2)
END_VAR
VAR RETAIN
  last_started : INT := 2;  // pump started at the last start from all-stopped
  alarm_latch : BOOL := FALSE;  // latched station alarm
END_VAR

// ---- Level and run request (computed every scan) ----
overhigh := NOT overhigh_ok;
start_cond := collection_level_high OR overhigh;
stop_cond := NOT collection_level_low;

// Overhigh latches the both-pump run; only low level (or loss of RunEnable) ends it
IF stop_cond OR NOT RunEnable THEN
  flood_run := FALSE;
ELSIF overhigh THEN
  flood_run := TRUE;
END_IF;

run_req := RunEnable AND (run_req OR start_cond OR flood_run) AND NOT stop_cond;

// ---- Edge detectors: called once per scan outside IF ----
r_trig_run(CLK := run_req);
r_trig_reset(CLK := alarm_reset);

// ---- Alternation: change pump on each start from all-stopped ----
IF r_trig_run.Q THEN
  IF last_started = 1 THEN
    active_pump := 2;
  ELSE
    active_pump := 1;
  END_IF;
  last_started := active_pump;
END_IF;

// ---- Duty pump tripped: switch to the other pump in the same scan ----
IF run_req AND (active_pump = 1) AND NOT pump1_ok THEN
  IF pump2_ok THEN
    active_pump := 2;
    last_started := 2;
  END_IF;
ELSIF run_req AND (active_pump = 2) AND NOT pump2_ok THEN
  IF pump1_ok THEN
    active_pump := 1;
    last_started := 1;
  END_IF;
END_IF;

// ---- Alarm latch: set by overhigh or by trip of a running pump ----
IF overhigh OR (pump1_run_cmd AND NOT pump1_ok) OR (pump2_run_cmd AND NOT pump2_ok) THEN
  alarm_latch := TRUE;
END_IF;

// ---- Alarm reset: only when overhigh and both pump trips are gone ----
IF r_trig_reset.Q AND overhigh_ok AND pump1_ok AND pump2_ok THEN
  alarm_latch := FALSE;
END_IF;

// ---- Outputs ----
PumpAlarm := alarm_latch;
pump1_run_cmd := RunEnable AND run_req AND pump1_ok AND (flood_run OR (active_pump = 1));
pump2_run_cmd := RunEnable AND run_req AND pump2_ok AND (flood_run OR (active_pump = 2));
END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable comes from FB_EmergencyStopAndPanel; FALSE stops the mixer and both dosing pumps in the same scan. This FB is not a safety function.
   - mixer_run_cmd follows RunEnable only (runs continuously while RunEnable = TRUE); it is not stopped by a pH signal fault.
   - ph_ai is a raw analog module value (0..27648 = 0..14 pH). Engineering value: INT_TO_REAL(ph_ai) * 14.0 / 27648.0.
   - Signal fault: ph_ai < -4864 (wire break, reads -32768) or ph_ai > 32511 (over-range). Both are treated as sensor fault.
   - A signal fault stops dosing in the same scan and sets DosingAlarm, which is held until alarm_reset is pressed while the signal is healthy.
   - alarm_reset: NO contact, TRUE = pressed, wire break reads FALSE; rising edge is used (R_TRIG).
   - Dosing sequence: pH < PH_LOW_LIMIT starts base pump (alkali) for DOSING_PULSE_TIME; pH > PH_HIGH_LIMIT starts acid pump for DOSING_PULSE_TIME. Then the system waits MIXING_DELAY_TIME and re-judges. No dosing is started while pH is inside 6.0..9.0 at judgement time.
   - Setpoints are 6.0 pH and 9.0 pH with zero hysteresis; no deadband or minimum switch-over wait is required because the mixing wait always separates acid and base pulses.
   - Out-of-range timer (DOSING_MAX_TIME) counts only continuous out-of-range time; it restarts when pH returns to the range, and it is paused while RunEnable is FALSE, a fault is present, or the alarm is latched.
   - Timeout (out of range longer than DOSING_MAX_TIME) stops dosing and latches DosingAlarm until manual reset (alarm_reset rising edge with a healthy signal). After release, the timing restarts.
   - DosingAlarm latch is held in VAR RETAIN (assumed to survive power loss); the dosing state machine is not retained and restarts in idle after power loss.
   - No analog range or units other than the raw-to-pH scaling above; all timers are TON with no additional dead time.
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
VAR CONSTANT
  PH_LOW_LIMIT : REAL := 6.0;  // [pH] 低於此值加鹼, 回差 0
  PH_HIGH_LIMIT : REAL := 9.0;  // [pH] 高於此值加酸, 回差 0
  DOSING_PULSE_TIME : TIME := T#3s;  // 一次加藥時間
  MIXING_DELAY_TIME : TIME := T#20s;  // 加藥後等待混合時間
  DOSING_MAX_TIME : TIME := T#1800s;  // 加藥累積最長允許時間
  PH_RAW_LOW_FAULT : INT := -4864;  // 斷線門檻(原始值)
  PH_RAW_HIGH_FAULT : INT := 32511;  // 超量程門檻(原始值)
END_VAR
VAR
  state : INT := 0;  // 0=判斷, 10=加鹼, 20=加酸, 30=混合等待
  ph_val : REAL := 0.0;  // 換算後 pH 值
  sig_fault : BOOL := FALSE;  // pH 訊號故障
  out_of_range : BOOL := FALSE;  // pH 不在 PH_LOW_LIMIT..PH_HIGH_LIMIT
  dose_ok : BOOL := FALSE;  // 允許加藥
  rReset : R_TRIG;  // alarm_reset 上升緣
  tOut : TON;  // 連續超出範圍計時
  tPulse : TON;  // 單次加藥計時
  tMix : TON;  // 混合等待計時
END_VAR
VAR RETAIN
  alarm_latch : BOOL := FALSE;  // 加藥警報鎖定(斷電保持)
END_VAR

(* Analog conversion and signal checks *)
ph_val := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
sig_fault := (ph_ai < PH_RAW_LOW_FAULT) OR (ph_ai > PH_RAW_HIGH_FAULT);
out_of_range := (ph_val < PH_LOW_LIMIT) OR (ph_val > PH_HIGH_LIMIT);

(* Edge detection and timers: called once per scan, outside IF/CASE *)
rReset(CLK := alarm_reset);
tOut(IN := out_of_range AND RunEnable AND NOT sig_fault AND NOT alarm_latch,
     PT := DOSING_MAX_TIME);

(* Alarm latch: set by timeout or signal fault, released by reset with healthy signal *)
IF rReset.Q AND NOT sig_fault THEN
  alarm_latch := FALSE;
END_IF;
IF tOut.Q OR sig_fault THEN
  alarm_latch := TRUE;
END_IF;

(* Dosing permission after the alarm update in this scan *)
dose_ok := RunEnable AND NOT sig_fault AND NOT alarm_latch;

tPulse(IN := dose_ok AND ((state = 10) OR (state = 20)),
       PT := DOSING_PULSE_TIME);
tMix(IN := dose_ok AND (state = 30),
     PT := MIXING_DELAY_TIME);

(* Sequence control *)
IF NOT dose_ok THEN
  state := 0;
ELSE
  CASE state OF
    0:
      IF ph_val < PH_LOW_LIMIT THEN
        state := 10;
      ELSIF ph_val > PH_HIGH_LIMIT THEN
        state := 20;
      END_IF;
    10:
      IF tPulse.Q THEN
        state := 30;
      END_IF;
    20:
      IF tPulse.Q THEN
        state := 30;
      END_IF;
    30:
      IF tMix.Q THEN
        state := 0;
      END_IF;
    ELSE
      state := 0;
  END_CASE;
END_IF;

(* Outputs *)
base_pump_run_cmd := dose_ok AND (state = 10);
acid_pump_run_cmd := dose_ok AND (state = 20);
mixer_run_cmd := RunEnable;
DosingAlarm := alarm_latch;
END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - ph_ai is a raw analog module value (0..27648 = 0..14 pH). Engineering value: INT_TO_REAL(ph_ai) * 14.0 / 27648.0.
   - Signal fault: ph_ai < -4864 (wire break reads -32768) or ph_ai > 32511 (over-range). Both are treated as sensor fault.
   - Raw limits used in the interlocks correspond to 6.0 pH (11849) and 9.0 pH (17774) with the scaling above.
   - RunEnable comes from FB_EmergencyStopAndPanel (control panel unit). FALSE closes the discharge valve in the same scan. This FB is not a safety function (safety level none).
   - The discharge valve is spring-closed (fail-closed): de-energised = closed. discharge_valve_cmd TRUE = open command.
   - Setpoints PH_DISCHARGE_LOW = 6.0 pH and PH_DISCHARGE_HIGH = 9.0 pH, both inclusive, with zero hysteresis. No debounce or sampling filter.
   - Confirmation time PH_IN_RANGE_CONFIRM_TIME = T#60s: pH must stay continuously in range for 60 s before the valve opens.
   - Leaving the range, a signal fault, or loss of RunEnable closes the valve in the same scan and restarts the 60 s timing from zero.
   - No alarm latch and no RETAIN data: after power loss the timer restarts and the valve stays closed until 60 s of continuous valid pH are seen.
   - No analog units other than the raw-to-pH scaling above.
*)
FUNCTION_BLOCK FB_DischargeValveControl
VAR_INPUT
  RunEnable : BOOL;  // 運轉允許(控制盤單元) [TRUE=可以自動運轉]
  ph_ai : INT;  // pH 計 4-20 mA,pH 0–14 = 原始值 0…27648 [斷線=-32768]
END_VAR
VAR_OUTPUT
  discharge_valve_cmd : BOOL;  // 放流閥開啟命令
END_VAR
VAR CONSTANT
  PH_DISCHARGE_LOW : REAL := 6.0;  // 允許放流下限 [pH], hysteresis 0
  PH_DISCHARGE_HIGH : REAL := 9.0;  // 允許放流上限 [pH], hysteresis 0
  PH_IN_RANGE_CONFIRM_TIME : TIME := T#60s;  // pH 連續在允許範圍內的確認時間
END_VAR
VAR
  tConfirm : TON;  // continuous in-range confirmation timer
  ph_value : REAL;  // engineering value [pH]
  in_range : BOOL;  // pH inside PH_DISCHARGE_LOW..PH_DISCHARGE_HIGH (inclusive)
  signal_fault : BOOL;  // pH signal wire break or over-range
  permit : BOOL;  // all conditions for opening the valve are met this scan
END_VAR

// Engineering conversion and checks (every scan)
ph_value := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
signal_fault := (ph_ai < -4864) OR (ph_ai > 32511);
in_range := (ph_value >= PH_DISCHARGE_LOW) AND (ph_value <= PH_DISCHARGE_HIGH);
permit := RunEnable AND in_range AND NOT signal_fault;

// Timer called once per scan, outside any IF/CASE
tConfirm(IN := permit, PT := PH_IN_RANGE_CONFIRM_TIME);

// Valve command: open only after 60 s continuous permit; any loss closes in the same scan
discharge_valve_cmd := tConfirm.Q AND permit;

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
