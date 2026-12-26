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
   - auto_enable: NO contact, TRUE = auto selected, reads FALSE on wire break (RunEnable drops)
   - alarm_reset: NO contact, TRUE = pressed, reads FALSE on wire break (no reset possible); a rising edge is evaluated
   - estop_ok: NC contact from the safety relay auxiliary contact, TRUE = E-stop circuit healthy, FALSE = E-stop pressed or wire break
   - The emergency stop itself is implemented by a certified hardwired safety relay; this program is only a functional backup and never replaces it
   - E-stop lock: set in the same scan in which estop_ok = FALSE; cleared only by a new alarm_reset rising edge while estop_ok = TRUE
   - alarm_reset also clears the E-stop lock; alarms whose cause is still present (PumpAlarm, DosingAlarm) reappear immediately
   - PumpAlarm and DosingAlarm: TRUE = alarm active; any hold-until-reset behaviour is handled in the unit that generates the alarm
   - run_lamp follows RunEnable (auto switch on, E-stop healthy and no E-stop lock)
   - After a controller restart the E-stop lock starts FALSE; if estop_ok = FALSE it is set again in the first scan
*)
FUNCTION_BLOCK FB_EmergencyStopAndPanel
VAR_INPUT
  auto_enable : BOOL;  (* control panel auto switch [NO; TRUE=auto; wire break=FALSE] *)
  alarm_reset : BOOL;  (* alarm reset push button [NO; TRUE=pressed; wire break=FALSE] *)
  estop_ok : BOOL;     (* E-stop safety relay aux contact [NC; TRUE=circuit healthy; wire break=FALSE] *)
  PumpAlarm : BOOL;    (* pump station alarm *)
  DosingAlarm : BOOL;  (* dosing alarm *)
END_VAR
VAR_OUTPUT
  run_lamp : BOOL;     (* run lamp *)
  alarm_lamp : BOOL;   (* alarm lamp *)
  RunEnable : BOOL;    (* run permission *)
END_VAR
VAR
  r_trig_reset : R_TRIG;
  estop_latched : BOOL := FALSE;
END_VAR

r_trig_reset(CLK := alarm_reset);

IF NOT estop_ok THEN
  estop_latched := TRUE;
ELSIF r_trig_reset.Q THEN
  estop_latched := FALSE;
END_IF;

RunEnable := auto_enable AND estop_ok AND (NOT estop_latched);

run_lamp := RunEnable;
alarm_lamp := estop_latched OR PumpAlarm OR DosingAlarm;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable: supplied by FB_EmergencyStopAndPanel; TRUE = automatic operation allowed; FALSE stops both pumps and clears the pump demand
   - collection_level_low: NO float switch, TRUE = water above the low float, reads FALSE on wire break (wire break = stop)
   - collection_level_high: NO float switch, TRUE = water reached the high float, reads FALSE on wire break (no start)
   - overhigh_ok: NC float switch, TRUE = water below the overhigh level, FALSE = overhigh or wire break (treated as overhigh)
   - pump1_ok / pump2_ok: NC thermal relay contact (95-96), TRUE = not tripped, FALSE = tripped or wire break; safety level backup only
   - A tripped pump becomes usable again after the thermal relay is reset manually in the panel (pumpN_ok = TRUE again)
   - alarm_reset: NO push button, TRUE = pressed, reads FALSE on wire break; a rising edge is evaluated
   - pump1_run_cmd / pump2_run_cmd: TRUE = contactor energised; there is no run feedback
   - Pump alternation: on every change from both stopped to running the turn passes to the other pump (first start uses pump 1)
   - Start condition: high float reached (or overhigh) while the low float is also made; running continues until the low float drops
   - Overhigh: both pumps run until the water falls below the low float; PumpAlarm is latched until alarm_reset
   - Trip of the pump whose turn it is: it stops in the same scan, the other pump takes over if its pumpN_ok = TRUE; PumpAlarm is latched
   - PumpAlarm is cleared only by an alarm_reset rising edge while overhigh_ok = TRUE and both pumpN_ok = TRUE
   - After a controller restart the pump demand and the alarm latch start FALSE; pump 1 has the next turn
*)
FUNCTION_BLOCK FB_CollectionPumpStation
VAR_INPUT
  RunEnable : BOOL;              (* run permission [TRUE = automatic run allowed] *)
  collection_level_low : BOOL;   (* low float [NO; TRUE = level above low float; wire break = FALSE] *)
  collection_level_high : BOOL;  (* high float [NO; TRUE = level reached high float; wire break = FALSE] *)
  overhigh_ok : BOOL;            (* overhigh float [NC; TRUE = not overhigh; wire break = FALSE] *)
  pump1_ok : BOOL;               (* pump 1 thermal relay [NC; TRUE = not tripped; wire break = FALSE] *)
  pump2_ok : BOOL;               (* pump 2 thermal relay [NC; TRUE = not tripped; wire break = FALSE] *)
  alarm_reset : BOOL;            (* alarm reset button [NO; TRUE = pressed; wire break = FALSE] *)
END_VAR
VAR_OUTPUT
  pump1_run_cmd : BOOL;          (* pump 1 contactor *)
  pump2_run_cmd : BOOL;          (* pump 2 contactor *)
  PumpAlarm : BOOL;              (* pump station alarm, latched until reset *)
END_VAR
VAR
  r_trig_reset : R_TRIG;
  demand : BOOL := FALSE;        (* pumping cycle active *)
  both_mode : BOOL := FALSE;     (* overhigh: both pumps run *)
  active_pump : INT := 1;        (* pump in duty: 1 or 2 *)
  next_pump : INT := 1;          (* pump for the next start *)
  overhigh_now : BOOL := FALSE;
  start_req : BOOL := FALSE;
  trip_now : BOOL := FALSE;
  alarm_latch : BOOL := FALSE;
END_VAR

r_trig_reset(CLK := alarm_reset);

overhigh_now := NOT overhigh_ok;
trip_now := FALSE;

IF NOT RunEnable THEN
  demand := FALSE;
  both_mode := FALSE;
ELSE
  (* stop: level below the low float *)
  IF NOT collection_level_low THEN
    demand := FALSE;
    both_mode := FALSE;
  END_IF;

  (* start from stopped: alternate the pump *)
  start_req := (collection_level_high OR overhigh_now)
               AND (collection_level_low OR overhigh_now)
               AND NOT demand;
  IF start_req THEN
    demand := TRUE;
    active_pump := next_pump;
    next_pump := 3 - next_pump;
  END_IF;

  (* overhigh: both pumps until the level drops below the low float *)
  IF overhigh_now THEN
    both_mode := TRUE;
  END_IF;

  (* trip of the pump in duty: change over in the same scan *)
  IF demand THEN
    IF active_pump = 1 AND NOT pump1_ok THEN
      trip_now := TRUE;
      IF pump2_ok THEN
        active_pump := 2;
      END_IF;
    ELSIF active_pump = 2 AND NOT pump2_ok THEN
      trip_now := TRUE;
      IF pump1_ok THEN
        active_pump := 1;
      END_IF;
    END_IF;
  END_IF;
END_IF;

(* alarm latch: reset only when the causes are gone, then set again if still present *)
IF r_trig_reset.Q AND overhigh_ok AND pump1_ok AND pump2_ok THEN
  alarm_latch := FALSE;
END_IF;
IF overhigh_now OR trip_now THEN
  alarm_latch := TRUE;
END_IF;
PumpAlarm := alarm_latch;

(* outputs: only with RunEnable and healthy pump *)
pump1_run_cmd := RunEnable AND demand AND pump1_ok AND (both_mode OR active_pump = 1);
pump2_run_cmd := RunEnable AND demand AND pump2_ok AND (both_mode OR active_pump = 2);

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable: supplied by FB_EmergencyStopAndPanel; TRUE = automatic operation allowed; FALSE stops both dosing pumps and the mixer in the same scan
   - alarm_reset: NO push button, TRUE = pressed, reads FALSE on wire break (no reset possible); a rising edge is evaluated
   - ph_ai: 4-20 mA analog input, raw 0..27648 = 0..14 pH; raw < -4864 (wire break, -32768) or raw > 32511 (over range) is treated as a sensor fault
   - There is no separate ph_signal_break contact; the sensor fault is derived only from the raw value
   - acid_pump_run_cmd / base_pump_run_cmd / mixer_run_cmd: TRUE = contactor energised; there is no run feedback
   - The mixer runs continuously while RunEnable = TRUE (also during an alarm); it stops only when RunEnable = FALSE
   - pH below PH_LOW_LIMIT doses base, pH above PH_HIGH_LIMIT doses acid; hysteresis 0; pH exactly on a limit counts as in range
   - One dosing pulse lasts DOSING_PULSE_TIME, then dosing stops for MIXING_DELAY_TIME; only after that pH is judged again (in range = no further dosing)
   - No extra dead time between acid and base is needed because every pulse is followed by the mixing wait
   - The overtime timer DOSING_MAX_TIME runs while pH is continuously out of range with a healthy signal and RunEnable = TRUE; it restarts when pH is back in range, RunEnable drops, or the alarm is reset
   - DosingAlarm (overtime or sensor fault) is latched and blocks dosing until alarm_reset rising edge while the pH signal is healthy; after the reset the overtime timing restarts
   - The alarm reset is accepted independently of RunEnable
   - After a controller restart the alarm latch and the dosing sequence start FALSE / idle (no RETAIN); an existing cause re-triggers the alarm immediately
   - Safety level of this unit: none (process function only, no safety function)
*)
FUNCTION_BLOCK FB_NeutralizationAndDosing
VAR_INPUT
  RunEnable : BOOL;   (* run permission [TRUE = automatic run allowed] *)
  ph_ai : INT;        (* pH 4-20 mA, raw 0..27648 = 0..14 pH [wire break = -32768] *)
  alarm_reset : BOOL; (* alarm reset push button [NO; TRUE = pressed; wire break = FALSE] *)
END_VAR
VAR_OUTPUT
  acid_pump_run_cmd : BOOL; (* acid pump start command *)
  base_pump_run_cmd : BOOL; (* base pump start command *)
  mixer_run_cmd : BOOL;     (* mixer start command *)
  DosingAlarm : BOOL;       (* dosing alarm [TRUE = overtime or pH signal fault, latched] *)
END_VAR
VAR CONSTANT
  PH_LOW_LIMIT : REAL := 6.0;
  PH_HIGH_LIMIT : REAL := 9.0;
  DOSING_PULSE_TIME : TIME := T#3s;
  MIXING_DELAY_TIME : TIME := T#20s;
  DOSING_MAX_TIME : TIME := T#1800s;
  RAW_FAULT_LOW : INT := -4864;
  RAW_FAULT_HIGH : INT := 32511;
END_VAR
VAR
  tPulse : TON;
  tMix : TON;
  tOver : TON;
  r_trig_reset : R_TRIG;
  ph_value : REAL;
  sensor_fault : BOOL;
  out_of_range : BOOL;
  alarm_latch : BOOL;
  dosing_allowed : BOOL;
  seq_state : INT; (* 0 idle, 10 base pulse, 20 acid pulse, 30 mixing wait *)
END_VAR

sensor_fault := (ph_ai < RAW_FAULT_LOW) OR (ph_ai > RAW_FAULT_HIGH);
ph_value := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
out_of_range := (ph_value < PH_LOW_LIMIT) OR (ph_value > PH_HIGH_LIMIT);

(* timers and edge detector: called once per scan *)
tPulse(IN := (seq_state = 10) OR (seq_state = 20), PT := DOSING_PULSE_TIME);
tMix(IN := seq_state = 30, PT := MIXING_DELAY_TIME);
tOver(IN := out_of_range AND (NOT sensor_fault) AND RunEnable AND (NOT alarm_latch), PT := DOSING_MAX_TIME);
r_trig_reset(CLK := alarm_reset);

(* alarm latch: reset first, set has priority *)
IF r_trig_reset.Q AND (NOT sensor_fault) THEN
  alarm_latch := FALSE;
END_IF;
IF sensor_fault OR tOver.Q THEN
  alarm_latch := TRUE;
END_IF;

dosing_allowed := RunEnable AND (NOT sensor_fault) AND (NOT alarm_latch);

IF NOT dosing_allowed THEN
  seq_state := 0;
ELSE
  CASE seq_state OF
    0:
      IF ph_value < PH_LOW_LIMIT THEN
        seq_state := 10;
      ELSIF ph_value > PH_HIGH_LIMIT THEN
        seq_state := 20;
      END_IF;
    10:
      IF tPulse.Q THEN
        seq_state := 30;
      END_IF;
    20:
      IF tPulse.Q THEN
        seq_state := 30;
      END_IF;
    30:
      IF tMix.Q THEN
        seq_state := 0;
      END_IF;
  ELSE
    seq_state := 0;
  END_CASE;
END_IF;

base_pump_run_cmd := (seq_state = 10) AND dosing_allowed;
acid_pump_run_cmd := (seq_state = 20) AND dosing_allowed;
mixer_run_cmd := RunEnable;
DosingAlarm := alarm_latch;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable: supplied by the panel unit (FB_EmergencyStopAndPanel); TRUE = automatic operation allowed; FALSE closes the discharge valve in the same scan
   - ph_ai: 4-20 mA analog input, raw 0..27648 = 0..14 pH; raw < -4864 (wire break reads -32768) or raw > 32511 (over range) is treated as a sensor fault
   - There is no separate ph_signal_break contact; the sensor fault is derived only from the raw value
   - discharge_valve_cmd: TRUE = open command; the valve is spring-closed when de-energised (fail-closed); there is no position feedback
   - pH limits PH_DISCHARGE_LOW and PH_DISCHARGE_HIGH are inclusive (pH exactly on a limit counts as in range); hysteresis 0
   - The pH is converted to engineering units with REAL arithmetic before comparing; the REAL check is at least as strict as the raw interlock limits 11849..17774
   - The pH must be continuously in range with a healthy signal and RunEnable = TRUE for PH_IN_RANGE_CONFIRM_TIME before the valve opens; no debounce or filtering
   - Any out-of-range value, sensor fault or loss of RunEnable closes the valve in the same scan and restarts the confirm timing
   - After the valve has closed it opens again only after a new continuous confirm time
   - After a controller restart the valve is closed and the confirm timing starts from zero (no RETAIN)
   - Safety level of this unit: none (process function only, no safety function)
*)
FUNCTION_BLOCK FB_DischargeValveControl
VAR_INPUT
  RunEnable : BOOL := FALSE;  (* run permission [TRUE = automatic run allowed] *)
  ph_ai : INT;                (* pH 4-20 mA, raw 0..27648 = 0..14 pH [wire break = -32768] *)
END_VAR
VAR_OUTPUT
  discharge_valve_cmd : BOOL; (* discharge valve open command [TRUE = open] *)
END_VAR
VAR CONSTANT
  PH_DISCHARGE_LOW : REAL := 6.0;            (* lower discharge limit [pH] *)
  PH_DISCHARGE_HIGH : REAL := 9.0;           (* upper discharge limit [pH] *)
  PH_IN_RANGE_CONFIRM_TIME : TIME := T#60s;  (* continuous in-range confirm time *)
  PH_RAW_MIN_VALID : INT := -4864;           (* below = sensor fault *)
  PH_RAW_MAX_VALID : INT := 32511;           (* above = sensor fault *)
END_VAR
VAR
  tmr_in_range : TON;
  ph_value : REAL;
  sensor_fault : BOOL;
  in_range : BOOL;
END_VAR

sensor_fault := (ph_ai < PH_RAW_MIN_VALID) OR (ph_ai > PH_RAW_MAX_VALID);
ph_value := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;

in_range := RunEnable
            AND (NOT sensor_fault)
            AND (ph_value >= PH_DISCHARGE_LOW)
            AND (ph_value <= PH_DISCHARGE_HIGH);

tmr_in_range(IN := in_range, PT := PH_IN_RANGE_CONFIRM_TIME);

discharge_valve_cmd := in_range AND tmr_in_range.Q;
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
