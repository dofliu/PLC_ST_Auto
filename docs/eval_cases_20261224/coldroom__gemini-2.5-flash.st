(* ASSUMPTIONS:
     - door_open: NO contact, TRUE = door is open, FALSE = closed or disconnected (fail-safe).
     - hp_ok: NC contact, TRUE = pressure normal, FALSE = fault or disconnected (fail-safe).
     - reset_pb: NO contact, TRUE = pressed, FALSE = released or disconnected.
     - room_temp and evap_temp: already scaled to degrees Celsius (REAL).
     - compressor, evap_fan, heater, defrosting, defrost_fault, hp_alarm, door_alarm: standard digital outputs.
     - defrost_count: RETAIN INT to count completed defrost cycles.
*)

PROGRAM ColdRoom
VAR_INPUT
  room_temp : REAL; (* 庫溫 °C *)
  evap_temp : REAL; (* 蒸發器溫度 °C *)
  door_open : BOOL; (* 庫門開啟 [NO; TRUE=門打開; 斷線=FALSE] *)
  hp_ok : BOOL; (* 壓縮機高壓開關 [NC; TRUE=壓力正常; 斷線=FALSE; 安全=backup] *)
  reset_pb : BOOL; (* 復歸按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
END_VAR
VAR_OUTPUT
  compressor : BOOL; (* 壓縮機接觸器 *)
  evap_fan : BOOL; (* 蒸發器風扇 *)
  heater : BOOL; (* 除霜電熱器 *)
  defrosting : BOOL; (* 除霜中 *)
  defrost_fault : BOOL; (* 除霜逾時 *)
  hp_alarm : BOOL; (* 高壓警報(保持) *)
  door_alarm : BOOL; (* 庫門開啟過久 *)
END_VAR
VAR RETAIN
  defrost_count : INT := 0; (* 完成的除霜次數(斷電保持) *)
  accum_run_sec : UDINT := 0; (* 壓縮機累計運轉秒數(斷電保持) *)
  first_run : BOOL := TRUE;
END_VAR
VAR
  (* State machine for defrost *)
  defrost_state : INT := 0; (* 0: Idle, 10: Pre-delay (10s), 20: Heating, 30: Drip (2 min) *)

  (* Timers and edges *)
  t_min_off : TON; (* Minimum off time 3 min *)
  t_min_on : TON; (* Minimum on time 5 min *)
  t_fan_delay : TON; (* Fan delay 3 min *)
  t_defrost_prep : TON; (* Pre-delay 10s *)
  t_defrost_heat : TON; (* Heating timeout 20 min *)
  t_defrost_drip : TON; (* Drip time 2 min *)
  t_door_alarm : TON; (* Door open alarm 10 min *)
  
  t_sec_pulse : TON; (* 1 second precise pulse generator *)
  
  r_trig_reset : R_TRIG;
  r_trig_sec : R_TRIG;

  (* Internal logic *)
  req_cooling : BOOL;
  comp_running_internal : BOOL;
  can_start : BOOL;
  can_stop : BOOL;
  defrost_trigger : BOOL;
  hp_fault_edge : F_TRIG;
END_VAR

(* 1. Edge detectors and standard timers *)
r_trig_reset(CLK := reset_pb);

(* 1-second pulse generator for accurate runtime accumulation *)
t_sec_pulse(IN := NOT t_sec_pulse.Q, PT := T#1S);
r_trig_sec(CLK := t_sec_pulse.Q);

(* High pressure fault detection: HP_OK going FALSE *)
hp_fault_edge(CLK := hp_ok);

(* Timers for anti-short cycle and run limits *)
t_min_off(IN := NOT comp_running_internal, PT := T#3M);
t_min_on(IN := comp_running_internal, PT := T#5M);
t_fan_delay(IN := comp_running_internal, PT := T#3M);

(* Door alarm timer *)
t_door_alarm(IN := door_open, PT := T#10M);
door_alarm := t_door_alarm.Q;

(* High Pressure Alarm & Fault handling *)
IF NOT hp_ok OR hp_fault_edge.Q THEN
  hp_alarm := TRUE;
END_IF;

IF r_trig_reset.Q AND hp_ok THEN
  hp_alarm := FALSE;
  defrost_fault := FALSE;
END_IF;

(* 2. Room temperature control logic *)
IF room_temp >= -17.0 THEN
  req_cooling := TRUE;
ELSIF room_temp <= -19.0 THEN
  req_cooling := FALSE;
END_IF;

(* Anti-short cycle conditions *)
IF first_run THEN
  first_run := FALSE;
  can_start := FALSE;
ELSE
  can_start := t_min_off.Q;
END_IF;

can_stop := t_min_on.Q;

(* 3. Defrost trigger and state machine *)
(* Accumulate compressor run time in seconds *)
IF r_trig_sec.Q AND comp_running_internal THEN
  accum_run_sec := accum_run_sec + 1;
END_IF;

(* 6 hours = 21600 seconds *)
defrost_trigger := (accum_run_sec >= 21600) AND (defrost_state = 0) AND comp_running_internal;

(* Defrost Timers *)
t_defrost_prep(IN := (defrost_state = 10), PT := T#10S);
t_defrost_heat(IN := (defrost_state = 20), PT := T#20M);
t_defrost_drip(IN := (defrost_state = 30), PT := T#2M);

CASE defrost_state OF
  0: (* Idle *)
    defrosting := FALSE;
    heater := FALSE;
    IF defrost_trigger THEN
      accum_run_sec := 0; (* Reset accumulator *)
      defrost_state := 10;
    END_IF;

  10: (* Step a: Stop compressor and fan, wait 10s *)
    defrosting := TRUE;
    heater := FALSE;
    IF t_defrost_prep.Q THEN
      defrost_state := 20;
    END_IF;

  20: (* Step b: Heater on until evap_temp >= 8.0 C or timeout 20 min *)
    defrosting := TRUE;
    heater := TRUE;
    IF evap_temp >= 8.0 THEN
      heater := FALSE;
      defrost_count := defrost_count + 1;
      defrost_state := 30;
    ELSIF t_defrost_heat.Q THEN
      heater := FALSE;
      defrost_fault := TRUE;
      defrost_count := defrost_count + 1;
      defrost_state := 30;
    END_IF;

  30: (* Step c: Drip time 2 min *)
    defrosting := TRUE;
    heater := FALSE;
    IF t_defrost_drip.Q THEN
      defrosting := FALSE;
      defrost_state := 0; (* Return to normal control *)
    END_IF;
END_CASE;

(* Compressor determination *)
IF hp_alarm OR defrosting THEN
  comp_running_internal := FALSE;
ELSE
  IF comp_running_internal THEN
    (* Currently running: stop if room cool and min run time elapsed, or cooling no longer requested *)
    IF NOT req_cooling AND can_stop THEN
      comp_running_internal := FALSE;
    END_IF;
  ELSE
    (* Currently stopped: start if cooling requested and min off time elapsed *)
    IF req_cooling AND can_start THEN
      comp_running_internal := TRUE;
    END_IF;
  END_IF;
END_IF;

compressor := comp_running_internal;

(* 4. Evaporator fan control *)
IF NOT comp_running_internal OR door_open OR defrosting THEN
  evap_fan := FALSE;
ELSE
  IF (evap_temp <= -10.0) OR t_fan_delay.Q THEN
    evap_fan := TRUE;
  ELSE
    evap_fan := FALSE;
  END_IF;
END_IF;

(* 5. Safety Interlocks: Heater & Compressor, Heater & Evap Fan mutual exclusion *)
IF heater THEN
  compressor := FALSE;
  comp_running_internal := FALSE;
  evap_fan := FALSE;
END_IF;

(* Hard override for HP alarm *)
IF hp_alarm THEN
  compressor := FALSE;
  comp_running_internal := FALSE;
END_IF;

END_PROGRAM
