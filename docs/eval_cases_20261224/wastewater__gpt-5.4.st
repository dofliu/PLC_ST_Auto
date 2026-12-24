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
FUNCTION_BLOCK FB_EmergencyStopAndPanel
(* ASSUMPTIONS:
   - auto_enable is a NO switch; TRUE means panel auto mode selected; wire break reads FALSE.
   - alarm_reset is a NO push button; TRUE means pressed; wire break reads FALSE.
   - estop_ok is an auxiliary contact from a certified hardwired safety relay; TRUE means E-stop circuit healthy; FALSE means E-stop active or wire break.
   - The hardwired E-stop safety function is implemented outside this program; this logic only adds a functional backup latch for RunEnable.
   - run_lamp follows RunEnable exactly as specified.
   - alarm_lamp turns ON when E-stop lockout, PumpAlarm, or DosingAlarm is TRUE; alarm memory for process units is handled in those units.
  *)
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
    estop_lockout : BOOL := FALSE;
    r_trig_alarm_reset : R_TRIG;
END_VAR

r_trig_alarm_reset(CLK := alarm_reset);

IF NOT estop_ok THEN
    estop_lockout := TRUE;
ELSIF r_trig_alarm_reset.Q THEN
    estop_lockout := FALSE;
END_IF;

RunEnable := auto_enable AND estop_ok AND NOT estop_lockout;
run_lamp := RunEnable;
alarm_lamp := estop_lockout OR PumpAlarm OR DosingAlarm;

END_FUNCTION_BLOCK

FUNCTION_BLOCK FB_CollectionPumpStation
(* ASSUMPTIONS:
   - RunEnable is a NO automatic-enable signal; TRUE means automatic operation permitted, FALSE on wire break, and when FALSE all pumps stop.
   - collection_level_low is a NO level switch; TRUE means water level is at or above the low float, FALSE means below low float or wire break.
   - collection_level_high is a NO level switch; TRUE means water level has reached the high float, FALSE on wire break.
   - overhigh_ok is an NC level switch; TRUE means not at overhigh level, FALSE means overhigh level active or wire break.
   - pump1_ok is an NC trip feedback; TRUE means pump 1 not tripped, FALSE means tripped or wire break, and the pump command must stop immediately when FALSE.
   - pump2_ok is an NC trip feedback; TRUE means pump 2 not tripped, FALSE means tripped or wire break, and the pump command must stop immediately when FALSE.
   - alarm_reset is a NO push button; TRUE means pressed, FALSE on wire break.
   - There is no pump run feedback; commands are issued open-loop from this function block.
   - Duty alternation changes on each transition from all pumps stopped to any pump commanded to run; first start uses pump 1.
   - At overhigh level both pumps are commanded to run if healthy and enabled; after overhigh level clears, if both pumps had been forced on they continue pumping together until level falls below the low float or RunEnable is lost.
   - PumpAlarm latches on overhigh level or any pump trip, and clears only when alarm_reset is pressed while overhigh and both trip conditions are absent.
*)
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
    overhigh_active : BOOL;
    pump1_trip_active : BOOL;
    pump2_trip_active : BOOL;
    stop_request : BOOL;
    start_request : BOOL;
    any_run_cmd_prev : BOOL;
    reset_permitted : BOOL;
    run_request_p1 : BOOL;
    run_request_p2 : BOOL;
    r_trig_start : R_TRIG;
END_VAR
VAR RETAIN
    next_lead_is_1 : BOOL := TRUE;
    active_pump1_normal : BOOL := FALSE;
    active_pump2_normal : BOOL := FALSE;
    dual_run_latched : BOOL := FALSE;
    pump_alarm_latched : BOOL := FALSE;
END_VAR

overhigh_active := NOT overhigh_ok;
pump1_trip_active := NOT pump1_ok;
pump2_trip_active := NOT pump2_ok;

stop_request := (NOT RunEnable) OR (NOT collection_level_low);
start_request := RunEnable AND collection_level_low AND (collection_level_high OR overhigh_active);

any_run_cmd_prev := pump1_run_cmd OR pump2_run_cmd;
r_trig_start(CLK := (NOT any_run_cmd_prev) AND start_request);

IF overhigh_active OR pump1_trip_active OR pump2_trip_active THEN
    pump_alarm_latched := TRUE;
END_IF;

reset_permitted := alarm_reset AND overhigh_ok AND pump1_ok AND pump2_ok;
IF reset_permitted THEN
    pump_alarm_latched := FALSE;
END_IF;

IF stop_request THEN
    active_pump1_normal := FALSE;
    active_pump2_normal := FALSE;
    dual_run_latched := FALSE;
ELSE
    IF overhigh_active THEN
        dual_run_latched := TRUE;
        active_pump1_normal := FALSE;
        active_pump2_normal := FALSE;
    ELSE
        IF dual_run_latched THEN
            active_pump1_normal := FALSE;
            active_pump2_normal := FALSE;
        ELSE
            IF r_trig_start.Q THEN
                IF next_lead_is_1 THEN
                    active_pump1_normal := TRUE;
                    active_pump2_normal := FALSE;
                ELSE
                    active_pump1_normal := FALSE;
                    active_pump2_normal := TRUE;
                END_IF;
                next_lead_is_1 := NOT next_lead_is_1;
            END_IF;

            IF active_pump1_normal AND pump1_trip_active THEN
                active_pump1_normal := FALSE;
                active_pump2_normal := TRUE;
            ELSIF active_pump2_normal AND pump2_trip_active THEN
                active_pump2_normal := FALSE;
                active_pump1_normal := TRUE;
            END_IF;
        END_IF;
    END_IF;
END_IF;

run_request_p1 := FALSE;
run_request_p2 := FALSE;

IF RunEnable AND collection_level_low THEN
    IF dual_run_latched THEN
        run_request_p1 := TRUE;
        run_request_p2 := TRUE;
    ELSE
        run_request_p1 := active_pump1_normal;
        run_request_p2 := active_pump2_normal;
    END_IF;
END_IF;

pump1_run_cmd := run_request_p1 AND pump1_ok;
pump2_run_cmd := run_request_p2 AND pump2_ok;
PumpAlarm := pump_alarm_latched;

END_FUNCTION_BLOCK

FUNCTION_BLOCK FB_NeutralizationAndDosing
(* ASSUMPTIONS:
   - RunEnable = TRUE means automatic operation is permitted; FALSE means all dosing and mixer outputs must stop.
   - alarm_reset is a NO push button; TRUE means pressed, and wire break reads FALSE.
   - ph_ai is a raw analog input where 0..27648 = 0..14 pH, and engineering units are calculated before comparison with setpoints.
   - ph_ai < -4864 means wire break / underrange fault, and ph_ai > 32511 means overrange fault; both are treated as pH signal fault.
   - acid_pump_run_cmd TRUE commands the acid dosing pump to run, and base_pump_run_cmd TRUE commands the base dosing pump to run.
   - mixer_run_cmd TRUE commands the mixer to run continuously whenever RunEnable = TRUE.
   - no extra acid/base changeover dead time is required beyond the specified 20 s mixing delay after each 3 s dosing pulse.
   - DosingAlarm is a latched process alarm for dosing timeout or pH signal fault; it resets only when alarm_reset is pressed and the pH signal is normal.
*)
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
    ph_low_req : BOOL;
    ph_high_req : BOOL;
    timeout_monitor_active : BOOL;
    reset_request_valid : BOOL;
    state : INT;
    t_dose_pulse : TON;
    t_mixing_delay : TON;
    t_dosing_max : TON;
END_VAR

ph_value := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
ph_signal_fault := (ph_ai < -4864) OR (ph_ai > 32511);
ph_low_req := ph_value < PH_LOW_LIMIT;
ph_high_req := ph_value > PH_HIGH_LIMIT;
reset_request_valid := alarm_reset AND (NOT ph_signal_fault);
timeout_monitor_active := RunEnable AND (NOT ph_signal_fault) AND (ph_low_req OR ph_high_req) AND (NOT DosingAlarm);

t_dose_pulse(IN := ((state = 10) OR (state = 20)) AND RunEnable AND (NOT ph_signal_fault) AND (NOT DosingAlarm), PT := DOSING_PULSE_TIME);
t_mixing_delay(IN := (state = 30) AND RunEnable AND (NOT ph_signal_fault) AND (NOT DosingAlarm), PT := MIXING_DELAY_TIME);
t_dosing_max(IN := timeout_monitor_active, PT := DOSING_MAX_TIME);

IF reset_request_valid THEN
    DosingAlarm := FALSE;
END_IF;

IF ph_signal_fault THEN
    DosingAlarm := TRUE;
END_IF;

IF t_dosing_max.Q THEN
    DosingAlarm := TRUE;
END_IF;

IF NOT RunEnable THEN
    state := 0;
ELSIF ph_signal_fault THEN
    state := 0;
ELSIF DosingAlarm THEN
    state := 0;
ELSE
    CASE state OF
        0:
            IF ph_low_req AND (NOT ph_high_req) THEN
                state := 20;
            ELSIF ph_high_req AND (NOT ph_low_req) THEN
                state := 10;
            ELSE
                state := 0;
            END_IF;
        10:
            IF t_dose_pulse.Q THEN
                state := 30;
            END_IF;
        20:
            IF t_dose_pulse.Q THEN
                state := 30;
            END_IF;
        30:
            IF t_mixing_delay.Q THEN
                IF ph_low_req AND (NOT ph_high_req) THEN
                    state := 20;
                ELSIF ph_high_req AND (NOT ph_low_req) THEN
                    state := 10;
                ELSE
                    state := 0;
                END_IF;
            END_IF;
        ELSE
            state := 0;
    END_CASE;
END_IF;

acid_pump_run_cmd := RunEnable AND (NOT DosingAlarm) AND (NOT ph_signal_fault) AND (state = 10);
base_pump_run_cmd := RunEnable AND (NOT DosingAlarm) AND (NOT ph_signal_fault) AND (state = 20);
mixer_run_cmd := RunEnable;
END_FUNCTION_BLOCK

FUNCTION_BLOCK FB_DischargeValveControl
(* ASSUMPTIONS:
   - auto/run permit input RunEnable is from a NO selector/contact; TRUE means automatic operation permitted, FALSE means not permitted or open-circuit.
   - discharge valve actuator is de-energize-to-close (spring return closed); FALSE command closes the valve.
   - pH analog input ph_ai is a raw module value where 0..27648 corresponds to 0..14 pH.
   - pH signal wire break is indicated by raw value -32768; the program also treats any raw value outside the valid module range as invalid for discharge.
   - pH engineering value is calculated as INT_TO_REAL(ph_ai) * 14.0 / 27648.0 before comparison to pH setpoints.
   - in-range condition includes both limits exactly (>= low and <= high) with zero hysteresis and no filtering/debounce beyond the 60 s continuous confirmation timer.
   - if pH leaves range, signal is invalid, or RunEnable is FALSE, the discharge valve closes in the same scan and the confirmation timing restarts.
*)
VAR_INPUT
    RunEnable : BOOL;
    ph_ai : INT;
END_VAR

VAR_OUTPUT
    discharge_valve_cmd : BOOL;
END_VAR

VAR
    ph_value : REAL;
    ph_signal_valid : BOOL;
    ph_in_range : BOOL;
    t_ph_in_range_confirm : TON;
END_VAR

VAR CONSTANT
    PH_DISCHARGE_LOW : REAL := 6.0;
    PH_DISCHARGE_HIGH : REAL := 9.0;
    PH_IN_RANGE_CONFIRM_TIME : TIME := T#60s;
END_VAR

ph_value := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
ph_signal_valid := (ph_ai >= 0) AND (ph_ai <= 27648);
ph_in_range := ph_signal_valid AND (ph_value >= PH_DISCHARGE_LOW) AND (ph_value <= PH_DISCHARGE_HIGH);

t_ph_in_range_confirm(IN := RunEnable AND ph_in_range, PT := PH_IN_RANGE_CONFIRM_TIME);

discharge_valve_cmd := RunEnable AND ph_signal_valid AND ph_in_range AND t_ph_in_range_confirm.Q;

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
