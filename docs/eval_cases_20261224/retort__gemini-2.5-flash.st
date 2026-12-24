(* ASSUMPTIONS:
   - start_pb: NO push button, TRUE = pressed, FALSE = released or broken wire.
   - stop_ok: NC push button, TRUE = not pressed, FALSE = pressed or broken wire.
   - estop_ok: NC safety circuit, TRUE = no E-stop, FALSE = E-stop pressed or broken wire.
   - reset_pb: NO push button, TRUE = pressed, FALSE = released or broken wire.
   - door_closed: NO limit switch, TRUE = door closed, FALSE = door open or broken wire.
   - temp: Process temperature in °C, scaled directly by analog input module.
   - press: Process pressure in bar, scaled directly by analog input module.
   - steam_valve: Solenoid valve, TRUE = open (energized), FALSE = closed.
   - water_valve: Solenoid valve, TRUE = open (energized), FALSE = closed.
   - vent_valve: Solenoid valve, TRUE = open (energized), FALSE = closed.
   - door_lock: Solenoid lock, TRUE = locked, FALSE = unlocked.
   - run_lamp: Indicator lamp, TRUE = ON.
   - done_lamp: Indicator lamp, TRUE = ON.
   - alarm_lamp: Indicator lamp, TRUE = ON.
*)

PROGRAM Retort
VAR
  start_pb : BOOL;
  stop_ok : BOOL;
  estop_ok : BOOL;
  reset_pb : BOOL;
  door_closed : BOOL;
  temp : REAL;
  press : REAL;

  steam_valve : BOOL;
  water_valve : BOOL;
  vent_valve : BOOL;
  door_lock : BOOL;
  run_lamp : BOOL;
  done_lamp : BOOL;
  alarm_lamp : BOOL;

  state : DINT := 0;

  timer_comeup : TON;
  timer_one_sec : TON;

  comeup_timeout_ms : DINT := 1200000; (* 20 minutes in ms *)
  sec_pulse : BOOL;
  sec_pulse_prev : BOOL;

  first_scan : BOOL := TRUE;
  power_fail_active : BOOL := FALSE;

  STATE_IDLE : DINT := 0;
  STATE_COMEUP : DINT := 10;
  STATE_HOLD : DINT := 20;
  STATE_COOL : DINT := 30;
  STATE_VENT : DINT := 40;
  STATE_DONE : DINT := 50;
  STATE_ALARM : DINT := 60;
END_VAR
VAR RETAIN
  hold_s : DINT := 0;
END_VAR

(* Timer instances called outside IF/CASE branches *)
timer_comeup(IN := (state = STATE_COMEUP), PT := comeup_timeout_ms);
timer_one_sec(IN := (state = STATE_HOLD) AND (temp >= 121.0), PT := 1000);

(* Exact 1-second pulse generation without falling behind *)
sec_pulse := timer_one_sec.Q;
IF sec_pulse AND NOT sec_pulse_prev THEN
  IF hold_s < 900 THEN
    hold_s := hold_s + 1;
  END_IF;
END_IF;
IF NOT sec_pulse THEN
  timer_one_sec(IN := FALSE, PT := 1000);
END_IF;
sec_pulse_prev := sec_pulse;

(* Power-fail detection on first scan *)
IF first_scan THEN
  IF (state = STATE_COMEUP) OR (state = STATE_HOLD) OR (state = STATE_COOL) OR (state = STATE_VENT) THEN
    power_fail_active := TRUE;
    state := STATE_ALARM;
  END_IF;
  first_scan := FALSE;
END_IF;

(* Safety / E-stop interlock during running states *)
IF (state = STATE_COMEUP) OR (state = STATE_HOLD) OR (state = STATE_COOL) OR (state = STATE_VENT) THEN
  IF NOT estop_ok OR NOT stop_ok OR NOT door_closed THEN
    state := STATE_ALARM;
  END_IF;
END_IF;

(* State Machine *)
CASE state OF
  0: (* IDLE *)
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := FALSE;
    run_lamp := FALSE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;

    IF start_pb AND door_closed AND estop_ok AND stop_ok AND (press < 0.1) THEN
      hold_s := 0;
      state := STATE_COMEUP;
    END_IF;

  10: (* COMEUP *)
    steam_valve := TRUE;
    water_valve := FALSE;
    vent_valve := FALSE;
    run_lamp := TRUE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;

    IF temp >= 121.0 THEN
      state := STATE_HOLD;
    ELSIF timer_comeup.Q THEN
      state := STATE_ALARM;
    END_IF;

  20: (* HOLD *)
    run_lamp := TRUE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;

    IF temp < 121.5 THEN
      steam_valve := TRUE;
    ELSIF temp > 123.0 THEN
      steam_valve := FALSE;
    END_IF;
    water_valve := FALSE;
    vent_valve := FALSE;

    IF hold_s >= 900 THEN
      state := STATE_COOL;
    END_IF;

  30: (* COOL *)
    steam_valve := FALSE;
    water_valve := TRUE;
    vent_valve := FALSE;
    run_lamp := TRUE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;

    IF temp <= 40.0 THEN
      state := STATE_VENT;
    END_IF;

  40: (* VENT *)
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := TRUE;
    run_lamp := TRUE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;

    IF press < 0.1 THEN
      state := STATE_DONE;
    END_IF;

  50: (* DONE *)
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := FALSE;
    run_lamp := FALSE;
    done_lamp := TRUE;
    alarm_lamp := FALSE;

    IF reset_pb THEN
      state := STATE_IDLE;
    END_IF;

  60: (* ALARM *)
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := TRUE;
    run_lamp := FALSE;
    done_lamp := FALSE;
    alarm_lamp := TRUE;

    IF (press < 0.1) AND estop_ok AND stop_ok AND door_closed AND reset_pb THEN
      power_fail_active := FALSE;
      state := STATE_IDLE;
    END_IF;

  ELSE
    state := STATE_IDLE;
END_CASE;

(* Door Lock Output Control *)
IF (state = STATE_COMEUP) OR (state = STATE_HOLD) OR (state = STATE_COOL) OR (state = STATE_VENT) OR (press >= 0.1) THEN
  door_lock := TRUE;
ELSE
  door_lock := FALSE;
END_IF;

END_PROGRAM
