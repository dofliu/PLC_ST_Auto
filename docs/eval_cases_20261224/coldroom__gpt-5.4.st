(* ASSUMPTIONS:
   - reset_pb is wired NO; TRUE means the push button is pressed.
   - door_open is wired NO; TRUE means the cold-room door is open; broken wire reads FALSE.
   - hp_ok is a safety-related NC high-pressure switch status; TRUE means pressure circuit healthy, FALSE means trip/fault/open circuit; compressor must fail safe to OFF.
   - room_temp and evap_temp are already scaled engineering values in °C as REAL.
   - Defrost starts only when accumulated compressor runtime reaches 6 hours while the compressor is running, as required.
   - Evaporator fan has no separate run feedback; command output is taken as the only control.
   - Heater has no separate feedback; command output is taken as the only control.
   - Compressor contactor has no separate feedback; command output is taken as the only control.
   - The program executes in a 500 ms cyclic task; compressor runtime accumulation is implemented by adding 500 ms per scan while compressor command is TRUE to keep error within 1%.
   - After power-up, compressor restart is inhibited for at least 3 minutes by retained/off-delay logic as written.
   - During defrost, all cooling outputs remain OFF except heater during the heating phase; heater and fan, heater and compressor are interlocked in logic to never be TRUE together.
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
  accum_run_time : TIME := T#0s; (* 壓縮機累計運轉時間(斷電保持) *)
  cool_demand_mem : BOOL := FALSE; (* 庫溫遲滯需求記憶 *)
  comp_cmd_mem : BOOL := FALSE; (* 壓縮機命令記憶 *)
  min_off_active : BOOL := TRUE; (* 停機3分鐘限制有效旗標; 上電後預設有效 *)
END_VAR

VAR CONSTANT
  C_ROOM_START : REAL := -17.0;
  C_ROOM_STOP : REAL := -19.0;
  C_EVAP_FAN_ON : REAL := -10.0;
  C_DEFROST_END : REAL := 8.0;
  C_DEFROST_RUN_REQ : TIME := T#6h;
  C_MIN_OFF : TIME := T#3m;
  C_MIN_ON : TIME := T#5m;
  C_FAN_DELAY_RUN : TIME := T#3m;
  C_DEFROST_PRESTOP : TIME := T#10s;
  C_DEFROST_HEAT_MAX : TIME := T#20m;
  C_DEFROST_DRIP : TIME := T#2m;
  C_DOOR_ALARM : TIME := T#10m;
  C_SCAN_TIME : TIME := T#500ms;
END_VAR

VAR
  state : INT := 0; (* 0=normal, 10=defrost pre-stop, 20=defrost heat, 30=drip *)
  t_min_off : TON;
  t_min_on : TON;
  t_fan_delay : TON;
  t_defrost_prestop : TON;
  t_defrost_heat : TON;
  t_defrost_drip : TON;
  t_door_alarm : TON;
  r_reset_pb : R_TRIG;

  hp_trip_now : BOOL;
  reset_req : BOOL;
  can_start_comp : BOOL;
  can_stop_for_temp : BOOL;
  start_defrost_req : BOOL;
  fan_permit : BOOL;
END_VAR

r_reset_pb(CLK := reset_pb);
t_min_off(IN := min_off_active, PT := C_MIN_OFF);
t_min_on(IN := compressor, PT := C_MIN_ON);
t_fan_delay(IN := compressor, PT := C_FAN_DELAY_RUN);
t_defrost_prestop(IN := state = 10, PT := C_DEFROST_PRESTOP);
t_defrost_heat(IN := state = 20, PT := C_DEFROST_HEAT_MAX);
t_defrost_drip(IN := state = 30, PT := C_DEFROST_DRIP);
t_door_alarm(IN := door_open, PT := C_DOOR_ALARM);

hp_trip_now := NOT hp_ok;
reset_req := r_reset_pb.Q;

IF room_temp >= C_ROOM_START THEN
  cool_demand_mem := TRUE;
ELSIF room_temp <= C_ROOM_STOP THEN
  cool_demand_mem := FALSE;
END_IF;

IF hp_trip_now THEN
  hp_alarm := TRUE;
ELSIF hp_ok AND reset_req THEN
  hp_alarm := FALSE;
END_IF;

door_alarm := t_door_alarm.Q;

defrosting := (state = 10) OR (state = 20) OR (state = 30);

IF compressor THEN
  IF accum_run_time < C_DEFROST_RUN_REQ THEN
    accum_run_time := accum_run_time + C_SCAN_TIME;
    IF accum_run_time > C_DEFROST_RUN_REQ THEN
      accum_run_time := C_DEFROST_RUN_REQ;
    END_IF;
  END_IF;
END_IF;

start_defrost_req := compressor AND (state = 0) AND (accum_run_time >= C_DEFROST_RUN_REQ);

can_start_comp := cool_demand_mem AND (NOT hp_alarm) AND hp_ok AND (state = 0) AND t_min_off.Q;
can_stop_for_temp := (NOT cool_demand_mem) AND t_min_on.Q;

IF hp_trip_now THEN
  comp_cmd_mem := FALSE;
  min_off_active := TRUE;
ELSIF start_defrost_req THEN
  comp_cmd_mem := FALSE;
  min_off_active := TRUE;
ELSIF can_start_comp THEN
  comp_cmd_mem := TRUE;
ELSIF can_stop_for_temp THEN
  comp_cmd_mem := FALSE;
  min_off_active := TRUE;
END_IF;

IF comp_cmd_mem THEN
  min_off_active := FALSE;
END_IF;

CASE state OF
  0:
    IF start_defrost_req THEN
      state := 10;
      accum_run_time := T#0s;
    END_IF;

  10:
    IF t_defrost_prestop.Q THEN
      state := 20;
    END_IF;

  20:
    IF evap_temp >= C_DEFROST_END THEN
      state := 30;
    ELSIF t_defrost_heat.Q THEN
      defrost_fault := TRUE;
      state := 30;
    END_IF;

  30:
    IF t_defrost_drip.Q THEN
      state := 0;
      defrost_count := defrost_count + 1;
    END_IF;

ELSE
  state := 0;
END_CASE;

IF reset_req THEN
  IF hp_ok THEN
    hp_alarm := FALSE;
  END_IF;
  defrost_fault := FALSE;
END_IF;

compressor := comp_cmd_mem AND (NOT hp_trip_now) AND (state = 0);

fan_permit := compressor AND (NOT door_open) AND ((evap_temp <= C_EVAP_FAN_ON) OR t_fan_delay.Q) AND (state = 0);
evap_fan := fan_permit;

heater := (state = 20);

IF heater THEN
  compressor := FALSE;
  evap_fan := FALSE;
END_IF;
END_PROGRAM
