(* ASSUMPTIONS:
   - start_pb is a NO push button; TRUE means pressed.
   - stop_ok is a NC stop push button; TRUE means healthy/not pressed, FALSE means pressed or wire break.
   - estop_ok is a NC E-stop/safety backup signal; TRUE means healthy/not pressed, FALSE means pressed or wire break.
   - reset_pb is a NO push button; TRUE means pressed.
   - door_closed is a NO door-closed limit switch; TRUE means door closed, FALSE means door open or wire break.
   - temp is already scaled in degrees Celsius.
   - press is already scaled in bar.
   - steam_valve, water_valve, vent_valve, door_lock, run_lamp, done_lamp, and alarm_lamp are energize-to-actuate outputs; TRUE commands the device ON/locked.
   - No separate actuator or door-lock feedback is provided; outputs are commanded only from state and pressure conditions.
   - The program runs in a 100 ms periodic task.
   - Pressure below 0.1 bar is treated as depressurized/safe for cycle start, vent completion, and alarm reset.
   - If power is lost during COMEUP, HOLD, COOL, or VENT, the retained in-process flag forces ALARM on the next power-up.
   - If power is lost during IDLE or DONE, the next power-up starts in IDLE.
*)
PROGRAM Retort
VAR_INPUT
  start_pb : BOOL; (* 啟動按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  stop_ok : BOOL; (* 停止按鈕 [NC; TRUE=未按下; 斷線=FALSE] *)
  estop_ok : BOOL; (* 急停迴路 [NC; TRUE=急停未按下; 斷線=FALSE; 安全=backup] *)
  reset_pb : BOOL; (* 復歸按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  door_closed : BOOL; (* 釜門關閉極限開關 [NO; TRUE=已關閉; 斷線=FALSE; 安全=backup] *)
  temp : REAL; (* 釜內溫度 °C(類比模組已換算) *)
  press : REAL; (* 釜內壓力 bar(類比模組已換算) *)
END_VAR

VAR_OUTPUT
  steam_valve : BOOL; (* 蒸汽閥 *)
  water_valve : BOOL; (* 冷卻水閥 *)
  vent_valve : BOOL; (* 洩壓閥 *)
  door_lock : BOOL; (* 釜門鎖 *)
  run_lamp : BOOL; (* 運轉燈 *)
  done_lamp : BOOL; (* 完成燈 *)
  alarm_lamp : BOOL; (* 警報燈 *)
END_VAR

VAR RETAIN
  hold_s : DINT := 0; (* 有效殺菌時間(秒) *)
  retain_in_process : BOOL := FALSE;
END_VAR

VAR CONSTANT
  STATE_IDLE : DINT := 0;
  STATE_COMEUP : DINT := 10;
  STATE_HOLD : DINT := 20;
  STATE_COOL : DINT := 30;
  STATE_VENT : DINT := 40;
  STATE_DONE : DINT := 50;
  STATE_ALARM : DINT := 99;

  COMEUP_TIMEOUT_MS : DINT := 1200000;
  HOLD_TARGET_S : DINT := 900;
  PRESS_SAFE_X10 : DINT := 1;        (* 0.1 bar *)
  TEMP_HOLD_MIN_X10 : DINT := 1210;  (* 121.0 C *)
  TEMP_STEAM_ON_X10 : DINT := 1215;  (* 121.5 C *)
  TEMP_STEAM_OFF_X10 : DINT := 1230; (* 123.0 C *)
  TEMP_COOL_DONE_X10 : DINT := 400;  (* 40.0 C *)
  TASK_PERIOD_MS : DINT := 100;
END_VAR

VAR
  state : DINT := 0;
  next_state : DINT := 0;
  first_scan_done : BOOL := FALSE;

  start_prev : BOOL := FALSE;
  reset_prev : BOOL := FALSE;
  start_pulse : BOOL := FALSE;
  reset_pulse : BOOL := FALSE;

  t_comeup : TON;

  running_state : BOOL := FALSE;
  safety_ok : BOOL := FALSE;
  pressure_safe : BOOL := FALSE;
  hold_temp_ok : BOOL := FALSE;

  temp_x10 : DINT := 0;
  press_x10 : DINT := 0;

  steam_cmd_hold : BOOL := FALSE;

  hold_ms_accum : DINT := 0;
  hold_add_s : DINT := 0;
END_VAR

start_pulse := start_pb AND NOT start_prev;
reset_pulse := reset_pb AND NOT reset_prev;
start_prev := start_pb;
reset_prev := reset_pb;

temp_x10 := REAL_TO_DINT(temp * 10.0);
press_x10 := REAL_TO_DINT(press * 10.0);

IF NOT first_scan_done THEN
  IF retain_in_process THEN
    state := STATE_ALARM;
  ELSE
    state := STATE_IDLE;
  END_IF;
  steam_cmd_hold := FALSE;
  hold_ms_accum := 0;
  first_scan_done := TRUE;
END_IF;

running_state := (state = STATE_COMEUP) OR (state = STATE_HOLD) OR (state = STATE_COOL) OR (state = STATE_VENT);
safety_ok := estop_ok AND stop_ok AND door_closed;
pressure_safe := press_x10 < PRESS_SAFE_X10;
hold_temp_ok := temp_x10 >= TEMP_HOLD_MIN_X10;

t_comeup(IN := state = STATE_COMEUP, PT := COMEUP_TIMEOUT_MS);

IF state = STATE_HOLD THEN
  IF temp_x10 < TEMP_STEAM_ON_X10 THEN
    steam_cmd_hold := TRUE;
  ELSIF temp_x10 > TEMP_STEAM_OFF_X10 THEN
    steam_cmd_hold := FALSE;
  END_IF;
ELSE
  steam_cmd_hold := FALSE;
END_IF;

hold_add_s := 0;
IF (state = STATE_HOLD) AND hold_temp_ok THEN
  hold_ms_accum := hold_ms_accum + TASK_PERIOD_MS;
  IF hold_ms_accum >= 1000 THEN
    hold_add_s := hold_ms_accum / 1000;
    hold_ms_accum := hold_ms_accum - (hold_add_s * 1000);
    hold_s := hold_s + hold_add_s;
  END_IF;
END_IF;

next_state := state;

IF running_state AND (NOT safety_ok) THEN
  next_state := STATE_ALARM;
ELSE
  CASE state OF
    STATE_IDLE:
      IF start_pulse AND door_closed AND estop_ok AND stop_ok AND pressure_safe THEN
        next_state := STATE_COMEUP;
      END_IF;

    STATE_COMEUP:
      IF temp_x10 >= TEMP_HOLD_MIN_X10 THEN
        next_state := STATE_HOLD;
      ELSIF t_comeup.Q THEN
        next_state := STATE_ALARM;
      END_IF;

    STATE_HOLD:
      IF hold_s >= HOLD_TARGET_S THEN
        next_state := STATE_COOL;
      END_IF;

    STATE_COOL:
      IF temp_x10 <= TEMP_COOL_DONE_X10 THEN
        next_state := STATE_VENT;
      END_IF;

    STATE_VENT:
      IF pressure_safe THEN
        next_state := STATE_DONE;
      END_IF;

    STATE_DONE:
      IF reset_pulse THEN
        next_state := STATE_IDLE;
      END_IF;

    STATE_ALARM:
      IF pressure_safe AND estop_ok AND stop_ok AND door_closed AND reset_pulse THEN
        next_state := STATE_IDLE;
      END_IF;

    ELSE
      next_state := STATE_ALARM;
  END_CASE;
END_IF;

IF (state = STATE_IDLE) AND (next_state = STATE_COMEUP) THEN
  hold_s := 0;
  hold_ms_accum := 0;
END_IF;

steam_valve := FALSE;
water_valve := FALSE;
vent_valve := FALSE;
run_lamp := FALSE;
done_lamp := FALSE;
alarm_lamp := FALSE;

CASE next_state OF
  STATE_IDLE:
    ;

  STATE_COMEUP:
    steam_valve := TRUE;
    run_lamp := TRUE;

  STATE_HOLD:
    steam_valve := steam_cmd_hold;
    run_lamp := TRUE;

  STATE_COOL:
    water_valve := TRUE;
    run_lamp := TRUE;

  STATE_VENT:
    vent_valve := TRUE;
    run_lamp := TRUE;

  STATE_DONE:
    done_lamp := TRUE;

  STATE_ALARM:
    vent_valve := TRUE;
    alarm_lamp := TRUE;

  ELSE
    vent_valve := TRUE;
    alarm_lamp := TRUE;
END_CASE;

door_lock := (next_state = STATE_COMEUP) OR (next_state = STATE_HOLD) OR (next_state = STATE_COOL) OR (next_state = STATE_VENT) OR (press_x10 >= PRESS_SAFE_X10);

state := next_state;

retain_in_process := (state = STATE_COMEUP) OR (state = STATE_HOLD) OR (state = STATE_COOL) OR (state = STATE_VENT);
END_PROGRAM
