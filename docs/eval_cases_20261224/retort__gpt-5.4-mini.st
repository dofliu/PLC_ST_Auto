(* ASSUMPTIONS:
   - start_pb and reset_pb are NO pushbuttons; TRUE means pressed, FALSE means released or wire break.
   - stop_ok and estop_ok are NC safety contacts; TRUE means healthy/closed, FALSE means pressed, tripped, or wire break.
   - door_closed is a NO door-closed limit switch; TRUE means the door is fully closed, FALSE means open or wire break.
   - temp is already scaled to degrees C by the analog module.
   - press is already scaled to bar by the analog module.
   - steam_valve, water_valve, vent_valve, door_lock, run_lamp, done_lamp, and alarm_lamp are TRUE when commanded ON.
   - The door lock is fail-safe commanded ON whenever press is at or above 0.1 bar, and during COMEUP, HOLD, COOL, and VENT.
   - The program scans every 100 ms.
   - Power-up while in COMEUP, HOLD, COOL, or VENT is treated as an alarm condition and the batch remains rejected.
   - hold_s is retained across power loss for quality traceability, but the batch state itself is not retained.
   - hold_s is accumulated by counting completed 1-second intervals from the 100 ms scan task.
   - During ALARM after power-up failure in an operating state, vent_valve stays open for safe depressurization until reset conditions are satisfied.
*)

TYPE eRetortState : (IDLE, COMEUP, HOLD, COOL, VENT, DONE, ALARM);
END_TYPE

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

  hold_s : DINT := 0;

  state : eRetortState := IDLE;
  next_state : eRetortState := IDLE;

  start_prev : BOOL := FALSE;
  reset_prev : BOOL := FALSE;
  start_pulse : BOOL := FALSE;
  reset_pulse : BOOL := FALSE;

  first_scan_done : BOOL := FALSE;
  startup_scan : BOOL := FALSE;
  powerup_fault : BOOL := FALSE;
  alarm_latched : BOOL := FALSE;
  reject_batch : BOOL := FALSE;

  safe_all : BOOL := FALSE;
  running_state : BOOL := FALSE;
  press_ge_0_1 : BOOL := FALSE;
  press_lt_0_1 : BOOL := FALSE;

  temp_ge_121 : BOOL := FALSE;
  temp_lt_121_5 : BOOL := FALSE;
  temp_gt_123 : BOOL := FALSE;
  temp_le_40 : BOOL := FALSE;

  hold_second_enable : BOOL := FALSE;
  hold_second_prev : BOOL := FALSE;
  hold_second_pulse : BOOL := FALSE;
  hold_scan_count : DINT := 0;

  comeup_elapsed_ms : DINT := 0;
  comeup_timeout_ms : DINT := 1200000;
END_VAR

start_pulse := start_pb AND NOT start_prev;
start_prev := start_pb;

reset_pulse := reset_pb AND NOT reset_prev;
reset_prev := reset_pb;

startup_scan := NOT first_scan_done;
first_scan_done := TRUE;

safe_all := estop_ok AND stop_ok AND door_closed;
running_state := (state = COMEUP) OR (state = HOLD) OR (state = COOL) OR (state = VENT);
press_ge_0_1 := (press >= 0.1);
press_lt_0_1 := (press < 0.1);

temp_ge_121 := (temp >= 121.0);
temp_lt_121_5 := (temp < 121.5);
temp_gt_123 := (temp > 123.0);
temp_le_40 := (temp <= 40.0);

hold_second_enable := (state = HOLD) AND temp_ge_121;
hold_second_pulse := hold_second_enable AND NOT hold_second_prev;
hold_second_prev := hold_second_enable;

IF hold_second_pulse THEN
  hold_scan_count := hold_scan_count + 1;
  IF hold_scan_count >= 10 THEN
    hold_scan_count := 0;
    hold_s := hold_s + 1;
  END_IF;
ELSIF NOT hold_second_enable THEN
  hold_scan_count := 0;
END_IF;

IF startup_scan AND running_state THEN
  powerup_fault := TRUE;
  alarm_latched := TRUE;
  reject_batch := TRUE;
  state := ALARM;
END_IF;

IF running_state AND ((NOT estop_ok) OR (NOT stop_ok) OR (NOT door_closed)) THEN
  alarm_latched := TRUE;
  reject_batch := TRUE;
  state := ALARM;
END_IF;

IF (state = IDLE) AND start_pulse AND safe_all AND press_lt_0_1 AND (NOT powerup_fault) THEN
  hold_s := 0;
  hold_scan_count := 0;
  alarm_latched := FALSE;
  reject_batch := FALSE;
  comeup_elapsed_ms := 0;
  state := COMEUP;
END_IF;

CASE state OF
  IDLE:
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := FALSE;
    door_lock := FALSE;
    run_lamp := FALSE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;
    comeup_elapsed_ms := 0;

    IF powerup_fault OR alarm_latched THEN
      alarm_lamp := TRUE;
      vent_valve := TRUE;
      state := ALARM;
    END_IF;

  COMEUP:
    steam_valve := TRUE;
    water_valve := FALSE;
    vent_valve := FALSE;
    door_lock := TRUE;
    run_lamp := TRUE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;

    IF (NOT safe_all) THEN
      alarm_latched := TRUE;
      reject_batch := TRUE;
      state := ALARM;
    ELSIF temp_ge_121 THEN
      state := HOLD;
    ELSIF comeup_elapsed_ms >= comeup_timeout_ms THEN
      alarm_latched := TRUE;
      reject_batch := TRUE;
      state := ALARM;
    ELSE
      comeup_elapsed_ms := comeup_elapsed_ms + 100;
    END_IF;

  HOLD:
    steam_valve := temp_lt_121_5;
    IF temp_gt_123 THEN
      steam_valve := FALSE;
    END_IF;
    water_valve := FALSE;
    vent_valve := FALSE;
    door_lock := TRUE;
    run_lamp := TRUE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;

    IF (NOT safe_all) THEN
      alarm_latched := TRUE;
      reject_batch := TRUE;
      state := ALARM;
    ELSIF hold_s >= 900 THEN
      state := COOL;
    END_IF;

  COOL:
    steam_valve := FALSE;
    water_valve := TRUE;
    vent_valve := FALSE;
    door_lock := TRUE;
    run_lamp := TRUE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;

    IF (NOT safe_all) THEN
      alarm_latched := TRUE;
      reject_batch := TRUE;
      state := ALARM;
    ELSIF temp_le_40 THEN
      state := VENT;
    END_IF;

  VENT:
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := TRUE;
    door_lock := TRUE;
    run_lamp := TRUE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;

    IF (NOT safe_all) THEN
      alarm_latched := TRUE;
      reject_batch := TRUE;
      state := ALARM;
    ELSIF press_lt_0_1 THEN
      state := DONE;
    END_IF;

  DONE:
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := FALSE;
    door_lock := FALSE;
    run_lamp := FALSE;
    done_lamp := TRUE;
    alarm_lamp := FALSE;

    IF reset_pulse THEN
      powerup_fault := FALSE;
      alarm_latched := FALSE;
      reject_batch := FALSE;
      state := IDLE;
    END_IF;

  ALARM:
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := TRUE;
    run_lamp := FALSE;
    done_lamp := FALSE;
    alarm_lamp := TRUE;

    IF ((NOT powerup_fault) AND press_lt_0_1 AND safe_all AND reset_pulse) THEN
      alarm_latched := FALSE;
      reject_batch := FALSE;
      state := IDLE;
    END_IF;

    IF reject_batch THEN
      door_lock := TRUE;
    ELSE
      door_lock := FALSE;
    END_IF;
END_CASE;

IF (state = ALARM) AND reject_batch THEN
  vent_valve := TRUE;
  alarm_lamp := TRUE;
END_IF;

IF press_ge_0_1 THEN
  door_lock := TRUE;
END_IF;

IF (state = IDLE) AND (NOT powerup_fault) AND (NOT alarm_latched) AND (NOT reject_batch) THEN
  done_lamp := FALSE;
END_IF;

IF startup_scan AND running_state THEN
  hold_s := hold_s;
END_IF;

END_PROGRAM
