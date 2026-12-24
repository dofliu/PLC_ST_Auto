(* ASSUMPTIONS:
   - start_pb: NO momentary pushbutton, TRUE = pressed, FALSE = released.
   - stop_ok: NC momentary pushbutton, TRUE = healthy (not pressed), FALSE = pressed or wire break.
   - estop_ok: NC safety circuit, TRUE = healthy (not tripped), FALSE = pressed or wire break.
   - reset_pb: NO momentary pushbutton, TRUE = pressed, FALSE = released.
   - door_closed: NO limit switch, TRUE = door fully closed, FALSE = door open or wire break.
   - temp: Analog transmitter pre-scaled to engineering units REAL in °C.
   - press: Analog transmitter pre-scaled to engineering units REAL in bar gauge.
   - steam_valve: Digital output, TRUE = open (energized), FALSE = closed (spring-return fail-safe).
   - water_valve: Digital output, TRUE = open (energized), FALSE = closed.
   - vent_valve: Digital output, TRUE = open (energized to vent), FALSE = closed.
   - door_lock: Digital output, TRUE = lock engaged (energized), FALSE = unlocked.
   - run_lamp / done_lamp / alarm_lamp: Digital outputs, TRUE = illuminated, FALSE = dark.
   - Program execution: Runs periodically in a 100 ms cyclic task.
   - was_running: RETAIN flag remembers whether a cycle was active before power failure.
*)

TYPE
  RetortState : (
    IDLE,
    COMEUP,
    HOLD,
    COOL,
    VENT,
    DONE,
    ALARM
  );
END_TYPE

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
  was_running : BOOL := FALSE; (* 運轉中斷電判定旗標 *)
END_VAR
VAR
  state : RetortState := IDLE;
  first_scan : BOOL := TRUE;
  start_prev : BOOL := FALSE;
  start_pulse : BOOL := FALSE;
  reset_prev : BOOL := FALSE;
  reset_pulse : BOOL := FALSE;
  is_running : BOOL := FALSE;
  hold_accum_ms : DINT := 0;
  ton_comeup : TON;
END_VAR

(* 1. 上電重啟檢查 (斷電食品安全保護) *)
IF first_scan THEN
  first_scan := FALSE;
  IF was_running THEN
    state := ALARM;
  ELSE
    state := IDLE;
  END_IF;
END_IF;

(* 2. 按鈕單擊邊緣觸發 *)
start_pulse := start_pb AND NOT start_prev;
start_prev := start_pb;

reset_pulse := reset_pb AND NOT reset_prev;
reset_prev := reset_pb;

(* 3. 計時器更新 (必須在條件分支外每週期無條件調用) *)
ton_comeup(IN := (state = COMEUP), PT := 1200000);

(* 4. 運轉中安全連鎖即時檢查 (同一個掃描週期立即進入 ALARM) *)
is_running := (state = COMEUP) OR (state = HOLD) OR (state = COOL) OR (state = VENT);

IF is_running AND (NOT estop_ok OR NOT stop_ok OR NOT door_closed) THEN
  state := ALARM;
END_IF;

(* 5. 殺菌釜主狀態機 *)
CASE state OF
  IDLE:
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := FALSE;
    IF start_pulse AND door_closed AND estop_ok AND stop_ok AND (press < 0.1) THEN
      hold_s := 0;
      hold_accum_ms := 0;
      state := COMEUP;
    END_IF;

  COMEUP:
    steam_valve := TRUE;
    water_valve := FALSE;
    vent_valve := FALSE;
    IF temp >= 121.0 THEN
      state := HOLD;
    ELSIF ton_comeup.Q THEN
      state := ALARM;
    END_IF;

  HOLD:
    water_valve := FALSE;
    vent_valve := FALSE;

    (* 蒸汽閥兩點溫度控制 *)
    IF temp < 121.5 THEN
      steam_valve := TRUE;
    ELSIF temp > 123.0 THEN
      steam_valve := FALSE;
    END_IF;

    (* 有效殺菌時間累計 (100 ms 任務每 10 次掃描為 1 秒,避免計時器自動重設的掃描週期誤差) *)
    IF temp >= 121.0 THEN
      hold_accum_ms := hold_accum_ms + 100;
      IF hold_accum_ms >= 1000 THEN
        hold_s := hold_s + 1;
        hold_accum_ms := hold_accum_ms - 1000;
      END_IF;
    END_IF;

    IF hold_s >= 900 THEN
      steam_valve := FALSE;
      state := COOL;
    END_IF;

  COOL:
    steam_valve := FALSE;
    water_valve := TRUE;
    vent_valve := FALSE;
    IF temp <= 40.0 THEN
      water_valve := FALSE;
      state := VENT;
    END_IF;

  VENT:
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := TRUE;
    IF press < 0.1 THEN
      vent_valve := FALSE;
      state := DONE;
    END_IF;

  DONE:
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := FALSE;
    IF reset_pulse THEN
      state := IDLE;
    END_IF;

  ALARM:
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := TRUE;
    IF reset_pulse AND (press < 0.1) AND estop_ok AND stop_ok AND door_closed THEN
      vent_valve := FALSE;
      state := IDLE;
    END_IF;
END_CASE;

(* 6. 釜門鎖與指示燈輸出控制 *)
door_lock := (state = COMEUP) OR (state = HOLD) OR (state = COOL) OR (state = VENT) OR (press >= 0.1);
run_lamp := (state = COMEUP) OR (state = HOLD) OR (state = COOL) OR (state = VENT);
done_lamp := (state = DONE);
alarm_lamp := (state = ALARM);

(* 7. 斷電保持旗標更新 (僅在運轉階段維持 TRUE) *)
was_running := (state = COMEUP) OR (state = HOLD) OR (state = COOL) OR (state = VENT);

END_PROGRAM
