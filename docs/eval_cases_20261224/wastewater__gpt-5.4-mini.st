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
   - auto_enable is a NO panel selector; TRUE means AUTO selected, FALSE means MANUAL or wire break.
   - alarm_reset is a NO pushbutton; TRUE means pressed, FALSE means released or wire break.
   - estop_ok is a NC auxiliary contact from a certified safety relay; TRUE means emergency stop loop healthy, FALSE means E-stop active or wire break.
   - A FALSE estop_ok is treated as a stop request; RunEnable must drop in the same scan.
   - Alarm reset is allowed to clear the E-stop lockout only after estop_ok has returned TRUE; if a fault remains, the lockout/alarm reappears immediately.
   - PumpAlarm and DosingAlarm are active-high logic signals from their respective units; TRUE means alarm present.
   - run_lamp follows RunEnable directly.
   - alarm_lamp indicates E-stop lockout or any unit alarm condition, and does not implement any hidden latching beyond the E-stop lockout.
*)

FUNCTION_BLOCK FB_EmergencyStopAndPanel
VAR_INPUT
    auto_enable : BOOL;
    alarm_reset : BOOL;
    estop_ok : BOOL;
    PumpAlarm : BOOL;
    DosingAlarm : BOOL;
END_VAR
VAR_OUTPUT
    run_lamp : BOOL;
    alarm_lamp : BOOL;
    RunEnable : BOOL;
END_VAR
VAR
    estop_lockout : BOOL;
    alarm_any : BOOL;
    rtrig_alarm_reset : R_TRIG;
END_VAR

rtrig_alarm_reset(CLK := alarm_reset);
alarm_any := PumpAlarm OR DosingAlarm;

IF NOT estop_ok THEN
    estop_lockout := TRUE;
END_IF;

IF rtrig_alarm_reset.Q AND estop_ok THEN
    estop_lockout := FALSE;
END_IF;

RunEnable := auto_enable AND estop_ok AND NOT estop_lockout;
run_lamp := RunEnable;
alarm_lamp := estop_lockout OR alarm_any;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable is a permissive from the control panel; TRUE means automatic operation is allowed, FALSE means stop.
   - collection_level_low and collection_level_high are NO float contacts; TRUE means the corresponding level is reached/above, FALSE means below level or wire break.
   - overhigh_ok is an NC float contact; TRUE means overhigh condition is not present, FALSE means overhigh level or wire break.
   - pump1_ok and pump2_ok are NC thermal-overload feedback contacts; TRUE means the respective pump is healthy, FALSE means tripped or wire break.
   - alarm_reset is a NO pushbutton; TRUE means pressed, FALSE means released or wire break.
   - A FALSE RunEnable stops all pumps immediately.
   - In overhigh condition, both pumps are commanded on until collection_level_low becomes FALSE; PumpAlarm latches and requires a valid reset.
   - A pump trip causes the running pump to drop in the same scan and the alternate pump to be used if demand remains and it is healthy.
   - Alternation occurs only when transitioning from stopped to started; the first start after power-up uses pump 1.
   - No run feedback is available; only overload trip feedback is used.
*)
FUNCTION_BLOCK FB_CollectionPumpStation
VAR_INPUT
    RunEnable : BOOL;
    collection_level_low : BOOL;
    collection_level_high : BOOL;
    overhigh_ok : BOOL;
    pump1_ok : BOOL;
    pump2_ok : BOOL;
    alarm_reset : BOOL;
END_VAR
VAR_OUTPUT
    pump1_run_cmd : BOOL;
    pump2_run_cmd : BOOL;
    PumpAlarm : BOOL;
END_VAR
VAR
    prev_run_request : BOOL := FALSE;
    next_start_pump1 : BOOL := TRUE;
    active_pump : USINT := 0;
    demand_now : BOOL;
    overhigh_now : BOOL;
    clear_alarm_request : BOOL;
    pump1_available : BOOL;
    pump2_available : BOOL;
    pump1_trip_now : BOOL;
    pump2_trip_now : BOOL;
    need_start_cycle : BOOL;
    start_pump1_this_scan : BOOL;
    start_pump2_this_scan : BOOL;
    keep_alarm : BOOL;
    no_alarm_conditions : BOOL;
END_VAR

overhigh_now := NOT overhigh_ok;
pump1_available := pump1_ok;
pump2_available := pump2_ok;
pump1_trip_now := pump1_run_cmd AND NOT pump1_ok;
pump2_trip_now := pump2_run_cmd AND NOT pump2_ok;
demand_now := RunEnable AND (collection_level_high OR overhigh_now OR pump1_run_cmd OR pump2_run_cmd);
clear_alarm_request := alarm_reset AND overhigh_ok AND pump1_ok AND pump2_ok;
need_start_cycle := RunEnable AND (collection_level_high OR overhigh_now) AND NOT (pump1_run_cmd OR pump2_run_cmd);

start_pump1_this_scan := FALSE;
start_pump2_this_scan := FALSE;

IF NOT RunEnable THEN
    pump1_run_cmd := FALSE;
    pump2_run_cmd := FALSE;
    active_pump := 0;
ELSIF overhigh_now THEN
    pump1_run_cmd := pump1_available;
    pump2_run_cmd := pump2_available;
    IF pump1_run_cmd AND NOT pump2_run_cmd THEN
        active_pump := 1;
    ELSIF pump2_run_cmd AND NOT pump1_run_cmd THEN
        active_pump := 2;
    ELSIF pump1_run_cmd AND pump2_run_cmd THEN
        active_pump := 0;
    END_IF;
ELSIF collection_level_low THEN
    IF pump1_run_cmd AND pump1_trip_now AND pump2_available THEN
        pump1_run_cmd := FALSE;
        pump2_run_cmd := TRUE;
        active_pump := 2;
    ELSIF pump2_run_cmd AND pump2_trip_now AND pump1_available THEN
        pump2_run_cmd := FALSE;
        pump1_run_cmd := TRUE;
        active_pump := 1;
    END_IF;
    IF NOT (pump1_run_cmd OR pump2_run_cmd) AND collection_level_high THEN
        IF next_start_pump1 AND pump1_available THEN
            start_pump1_this_scan := TRUE;
            active_pump := 1;
            next_start_pump1 := FALSE;
        ELSIF pump2_available THEN
            start_pump2_this_scan := TRUE;
            active_pump := 2;
            next_start_pump1 := TRUE;
        ELSIF pump1_available THEN
            start_pump1_this_scan := TRUE;
            active_pump := 1;
            next_start_pump1 := FALSE;
        END_IF;
    END_IF;
ELSE
    pump1_run_cmd := FALSE;
    pump2_run_cmd := FALSE;
    active_pump := 0;
END_IF;

IF start_pump1_this_scan THEN
    pump1_run_cmd := TRUE;
    pump2_run_cmd := FALSE;
END_IF;
IF start_pump2_this_scan THEN
    pump1_run_cmd := FALSE;
    pump2_run_cmd := TRUE;
END_IF;

IF pump1_trip_now THEN
    pump1_run_cmd := FALSE;
END_IF;
IF pump2_trip_now THEN
    pump2_run_cmd := FALSE;
END_IF;

IF (NOT pump1_run_cmd) AND (NOT pump2_run_cmd) AND RunEnable AND collection_level_high THEN
    IF next_start_pump1 AND pump1_available THEN
        pump1_run_cmd := TRUE;
        active_pump := 1;
        next_start_pump1 := FALSE;
    ELSIF pump2_available THEN
        pump2_run_cmd := TRUE;
        active_pump := 2;
        next_start_pump1 := TRUE;
    ELSIF pump1_available THEN
        pump1_run_cmd := TRUE;
        active_pump := 1;
        next_start_pump1 := FALSE;
    END_IF;
END_IF;

IF pump1_run_cmd OR pump2_run_cmd THEN
    prev_run_request := TRUE;
ELSE
    IF prev_run_request THEN
        IF active_pump = 1 THEN
            next_start_pump1 := FALSE;
        ELSIF active_pump = 2 THEN
            next_start_pump1 := TRUE;
        END_IF;
    END_IF;
    prev_run_request := FALSE;
END_IF;

keep_alarm := PumpAlarm;
no_alarm_conditions := overhigh_ok AND pump1_ok AND pump2_ok AND NOT pump1_trip_now AND NOT pump2_trip_now;

IF overhigh_now OR pump1_trip_now OR pump2_trip_now THEN
    PumpAlarm := TRUE;
ELSIF clear_alarm_request AND no_alarm_conditions THEN
    PumpAlarm := FALSE;
ELSE
    PumpAlarm := keep_alarm;
END_IF;

IF NOT RunEnable THEN
    pump1_run_cmd := FALSE;
    pump2_run_cmd := FALSE;
END_IF;

END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable is a NO permissive input; TRUE means automatic operation is allowed, FALSE means stop or wire break.
   - alarm_reset is a NO pushbutton; TRUE means pressed, FALSE means released or wire break.
   - ph_ai is a raw analog input; 0..27648 corresponds to 0..14 pH, and wire break is represented by -32768.
   - ph_ai values below -4864 or above 32511 are treated as pH signal faults.
   - A FALSE RunEnable stops all outputs immediately in the same scan.
   - The mixer runs whenever RunEnable is TRUE and no stop/fault condition requires it off.
   - Acid and base dosing are never commanded at the same time.
   - After each 3 s dosing pulse, the logic waits 20 s before re-evaluating pH.
   - The 30-minute dosing timeout is a latched alarm condition that requires a valid manual reset after the signal is normal.
   - DosingAlarm is active-high and remains set until alarm_reset is pressed while the pH signal is normal and no timeout/fault condition is present.
*)
FUNCTION_BLOCK FB_NeutralizationAndDosing
VAR_INPUT
    RunEnable : BOOL;
    ph_ai : INT;
    alarm_reset : BOOL;
END_VAR
VAR_OUTPUT
    acid_pump_run_cmd : BOOL;
    base_pump_run_cmd : BOOL;
    mixer_run_cmd : BOOL;
    DosingAlarm : BOOL;
END_VAR
VAR CONSTANT
    PH_LOW_LIMIT : REAL := 6.0;
    PH_HIGH_LIMIT : REAL := 9.0;
    DOSING_PULSE_TIME : TIME := T#3s;
    MIXING_DELAY_TIME : TIME := T#20s;
    DOSING_MAX_TIME : TIME := T#1800s;
END_VAR
VAR
    ph_value : REAL;
    ph_signal_fault : BOOL;
    r_trig_alarm_reset : R_TRIG;
    tPulse : TON;
    tMix : TON;
    tMax : TON;
    dosing_active : BOOL;
    mix_wait_active : BOOL;
    dose_request_base : BOOL;
    dose_request_acid : BOOL;
    alarm_latched : BOOL;
    dose_request : BOOL;
    prev_dosing_active : BOOL;
    prev_mix_wait_active : BOOL;
    prev_alarm_latched : BOOL;
    prev_ph_signal_fault : BOOL;
END_VAR

r_trig_alarm_reset(CLK := alarm_reset);
ph_value := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
ph_signal_fault := (ph_ai < -4864) OR (ph_ai > 32511);

prev_dosing_active := dosing_active;
prev_mix_wait_active := mix_wait_active;
prev_alarm_latched := alarm_latched;
prev_ph_signal_fault := ph_signal_fault;

IF NOT RunEnable THEN
    dosing_active := FALSE;
    mix_wait_active := FALSE;
    dose_request_base := FALSE;
    dose_request_acid := FALSE;
ELSIF ph_signal_fault THEN
    dosing_active := FALSE;
    mix_wait_active := FALSE;
    dose_request_base := FALSE;
    dose_request_acid := FALSE;
    alarm_latched := TRUE;
ELSIF alarm_latched THEN
    dosing_active := FALSE;
    mix_wait_active := FALSE;
    dose_request_base := FALSE;
    dose_request_acid := FALSE;
    IF r_trig_alarm_reset.Q THEN
        alarm_latched := FALSE;
    END_IF;
ELSIF ph_value < PH_LOW_LIMIT THEN
    dose_request_base := TRUE;
    dose_request_acid := FALSE;
ELSIF ph_value > PH_HIGH_LIMIT THEN
    dose_request_base := FALSE;
    dose_request_acid := TRUE;
ELSE
    dose_request_base := FALSE;
    dose_request_acid := FALSE;
END_IF;

IF NOT RunEnable THEN
    dosing_active := FALSE;
    mix_wait_active := FALSE;
ELSIF ph_signal_fault THEN
    dosing_active := FALSE;
    mix_wait_active := FALSE;
ELSIF alarm_latched THEN
    dosing_active := FALSE;
    mix_wait_active := FALSE;
ELSIF dose_request_base OR dose_request_acid THEN
    IF NOT prev_dosing_active AND NOT prev_mix_wait_active THEN
        dosing_active := TRUE;
        mix_wait_active := FALSE;
    END_IF;
ELSE
    dosing_active := FALSE;
    IF prev_dosing_active THEN
        mix_wait_active := TRUE;
    END_IF;
END_IF;

tPulse(IN := dosing_active, PT := DOSING_PULSE_TIME);
tMix(IN := mix_wait_active, PT := MIXING_DELAY_TIME);
tMax(IN := ((ph_value < PH_LOW_LIMIT) OR (ph_value > PH_HIGH_LIMIT)) AND RunEnable AND NOT ph_signal_fault AND NOT alarm_latched, PT := DOSING_MAX_TIME);

IF NOT RunEnable THEN
    alarm_latched := FALSE;
ELSIF ph_signal_fault THEN
    alarm_latched := TRUE;
ELSIF tMax.Q THEN
    alarm_latched := TRUE;
END_IF;

IF dosing_active AND tPulse.Q THEN
    dosing_active := FALSE;
    mix_wait_active := TRUE;
END_IF;

IF mix_wait_active AND tMix.Q THEN
    mix_wait_active := FALSE;
END_IF;

IF alarm_latched THEN
    dose_request_base := FALSE;
    dose_request_acid := FALSE;
    dosing_active := FALSE;
    mix_wait_active := FALSE;
END_IF;

IF NOT RunEnable OR ph_signal_fault OR alarm_latched THEN
    acid_pump_run_cmd := FALSE;
    base_pump_run_cmd := FALSE;
ELSE
    acid_pump_run_cmd := dose_request_acid AND dosing_active AND NOT dose_request_base;
    base_pump_run_cmd := dose_request_base AND dosing_active AND NOT dose_request_acid;
END_IF;

mixer_run_cmd := RunEnable;

DosingAlarm := alarm_latched;

IF NOT RunEnable THEN
    acid_pump_run_cmd := FALSE;
    base_pump_run_cmd := FALSE;
    mixer_run_cmd := FALSE;
END_IF;

IF acid_pump_run_cmd AND base_pump_run_cmd THEN
    acid_pump_run_cmd := FALSE;
    base_pump_run_cmd := FALSE;
END_IF;

IF (acid_pump_run_cmd OR base_pump_run_cmd) AND ((ph_ai < -4864) OR (ph_ai > 32511)) THEN
    acid_pump_run_cmd := FALSE;
    base_pump_run_cmd := FALSE;
END_IF;

IF NOT RunEnable THEN
    mixer_run_cmd := FALSE;
END_IF;
END_FUNCTION_BLOCK

(* ASSUMPTIONS:
   - RunEnable is a NO permissive input; TRUE means discharge is allowed, FALSE means stop or wire break.
   - ph_ai is a raw analog input; 0..27648 corresponds to 0..14 pH.
   - ph_ai = -32768 indicates pH transmitter wire break or signal fault.
   - The discharge valve is fail-close on loss of power; commanded FALSE means closed.
   - pH is considered in range only when the raw value corresponds to 6.0 pH through 9.0 pH inclusive.
   - No filtering or debounce is applied; leaving range, signal fault, or RunEnable FALSE closes the valve in the same scan.
   - The 60 s confirmation timer resets immediately whenever the permissive is lost or pH leaves the allowed range.
*)
FUNCTION_BLOCK FB_DischargeValveControl
VAR_INPUT
    RunEnable : BOOL;
    ph_ai : INT;
END_VAR
VAR_OUTPUT
    discharge_valve_cmd : BOOL;
END_VAR
VAR CONSTANT
    PH_DISCHARGE_LOW : REAL := 6.0;
    PH_DISCHARGE_HIGH : REAL := 9.0;
    PH_IN_RANGE_CONFIRM_TIME : TIME := T#60s;
END_VAR
VAR
    ph_value : REAL;
    ph_in_range : BOOL;
    ph_signal_fault : BOOL;
    tConfirm : TON;
END_VAR

ph_value := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
ph_signal_fault := (ph_ai = -32768) OR (ph_ai < -4864) OR (ph_ai > 32511);
ph_in_range := (ph_value >= PH_DISCHARGE_LOW) AND (ph_value <= PH_DISCHARGE_HIGH);

tConfirm(IN := RunEnable AND ph_in_range AND NOT ph_signal_fault, PT := PH_IN_RANGE_CONFIRM_TIME);

discharge_valve_cmd := RunEnable AND ph_in_range AND NOT ph_signal_fault AND tConfirm.Q;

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
