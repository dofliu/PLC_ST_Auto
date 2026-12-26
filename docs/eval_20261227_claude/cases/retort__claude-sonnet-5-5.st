(* ASSUMPTIONS:
   - start_pb and reset_pb are NO push buttons: TRUE = pressed, a broken wire reads FALSE (no action).
   - stop_ok and estop_ok are NC circuits: TRUE = healthy / not pressed, FALSE = pressed or wire broken (fail-safe, leads to ALARM while running).
   - door_closed is an NO limit switch: TRUE = door closed, FALSE = open or wire broken (treated as open, fail-safe).
   - temp (degC) and press (bar) are already scaled by the analog module; a valid signal is assumed.
   - The program runs in a fixed 100 ms periodic task. Time is accumulated as a multiple of the 100 ms scan, not with auto-reset timers, so hold_s has no per-second drift.
   - Logix has no TIME type, so durations are DINT milliseconds and no timer instances are used.
   - State names are DINT constants (instead of an enumerated type) so the export stays Logix-compatible.
   - The state is held in a RETAIN variable. On power-up a running state (COMEUP/HOLD/COOL/VENT) or an unknown value goes to ALARM (batch rejected). IDLE or DONE goes to IDLE. ALARM stays ALARM.
   - hold_s is RETAIN, cleared only when a new batch starts, and kept after the batch ends.
   - Sterilization accumulates only in HOLD while temp >= 121.0 degC.
   - The safety checks (estop_ok, stop_ok, door_closed) are evaluated before the state logic, so ALARM is entered in the same scan.
   - A start request needs a rising edge of start_pb; reset_pb is also edge-detected.
   - door_lock is energized in running states or whenever press >= 0.1 bar, in any state.
   - Outputs are energized with TRUE.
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
END_VAR
VAR RETAIN
  state : DINT := 0; (* 批次狀態,斷電保持 *)
END_VAR
VAR CONSTANT
  ST_IDLE   : DINT := 0;
  ST_COMEUP : DINT := 10;
  ST_HOLD   : DINT := 20;
  ST_COOL   : DINT := 30;
  ST_VENT   : DINT := 40;
  ST_DONE   : DINT := 50;
  ST_ALARM  : DINT := 90;
  SCAN_MS        : DINT := 100;
  COMEUP_MAX_MS  : DINT := 1200000;
  HOLD_TARGET_S  : DINT := 900;
  T_HOLD_MIN     : REAL := 121.0;
  T_STEAM_ON     : REAL := 121.5;
  T_STEAM_OFF    : REAL := 123.0;
  T_COOL_END     : REAL := 40.0;
  P_SAFE         : REAL := 0.1;
END_VAR
VAR
  first_scan : BOOL := TRUE;
  start_prev : BOOL := FALSE;
  reset_prev : BOOL := FALSE;
  start_pulse : BOOL;
  reset_pulse : BOOL;
  running : BOOL;
  fault : BOOL;
  steam_cmd : BOOL := FALSE;
  comeup_ms : DINT := 0;
  hold_ms : DINT := 0;
END_VAR

(* edge detection *)
start_pulse := start_pb AND NOT start_prev;
start_prev := start_pb;
reset_pulse := reset_pb AND NOT reset_prev;
reset_prev := reset_pb;

(* power-up handling *)
IF first_scan THEN
  first_scan := FALSE;
  IF state = ST_IDLE OR state = ST_DONE THEN
    state := ST_IDLE;
  ELSE
    state := ST_ALARM;   (* running at power loss, ALARM, or unknown value *)
  END_IF;
  comeup_ms := 0;
  hold_ms := 0;
END_IF;

(* safety check for running states, same scan *)
running := (state = ST_COMEUP) OR (state = ST_HOLD) OR (state = ST_COOL) OR (state = ST_VENT);
fault := (NOT estop_ok) OR (NOT stop_ok) OR (NOT door_closed);
IF running AND fault THEN
  state := ST_ALARM;
END_IF;

CASE state OF
  0: (* IDLE *)
    comeup_ms := 0;
    IF start_pulse AND door_closed AND estop_ok AND stop_ok AND (press < P_SAFE) THEN
      hold_s := 0;
      hold_ms := 0;
      comeup_ms := 0;
      state := ST_COMEUP;
    END_IF;

  10: (* COMEUP *)
    comeup_ms := comeup_ms + SCAN_MS;
    IF temp >= T_HOLD_MIN THEN
      state := ST_HOLD;
    ELSIF comeup_ms >= COMEUP_MAX_MS THEN
      state := ST_ALARM;
    END_IF;

  20: (* HOLD *)
    IF temp >= T_HOLD_MIN THEN
      hold_ms := hold_ms + SCAN_MS;
      IF hold_ms >= 1000 THEN
        hold_ms := hold_ms - 1000;
        hold_s := hold_s + 1;
      END_IF;
    END_IF;
    IF hold_s >= HOLD_TARGET_S THEN
      state := ST_COOL;
    END_IF;

  30: (* COOL *)
    IF temp <= T_COOL_END THEN
      state := ST_VENT;
    END_IF;

  40: (* VENT *)
    IF press < P_SAFE THEN
      state := ST_DONE;
    END_IF;

  50: (* DONE *)
    IF reset_pulse THEN
      state := ST_IDLE;
    END_IF;

  90: (* ALARM *)
    IF (press < P_SAFE) AND estop_ok AND stop_ok AND door_closed AND reset_pulse THEN
      state := ST_IDLE;
    END_IF;

ELSE
  state := ST_ALARM;
END_CASE;

IF state <> ST_COMEUP THEN
  comeup_ms := 0;
END_IF;

(* steam two-point control *)
IF state = ST_COMEUP THEN
  steam_cmd := TRUE;
ELSIF state = ST_HOLD THEN
  IF temp < T_STEAM_ON THEN
    steam_cmd := TRUE;
  ELSIF temp > T_STEAM_OFF THEN
    steam_cmd := FALSE;
  END_IF;
ELSE
  steam_cmd := FALSE;
END_IF;

(* outputs *)
running := (state = ST_COMEUP) OR (state = ST_HOLD) OR (state = ST_COOL) OR (state = ST_VENT);
steam_valve := steam_cmd;
water_valve := (state = ST_COOL);
vent_valve := (state = ST_VENT) OR (state = ST_ALARM);
door_lock := running OR (press >= P_SAFE);
run_lamp := running;
done_lamp := (state = ST_DONE);
alarm_lamp := (state = ST_ALARM);

END_PROGRAM
