(* ASSUMPTIONS:
   - `auto_mode`, `reset_pb`, `fire_ok`, and `fanN_ok` are hardwired NO/NC contacts as described in the tag comments; TRUE means the stated normal/healthy condition, FALSE means inactive/tripped/open circuit.
   - `fire_ok` is a fail-safe NC fire input: TRUE = no fire and wiring healthy; FALSE = fire condition or wire break.
   - `co_raw` is a signed integer analog count where 0..27648 corresponds to 0..300 ppm; counts outside [-1000, 28000] are treated as sensor fault.
   - The CO transmitter is treated as linear to the raw count range above; no extra filtering or linearization is applied.
   - Fan outputs drive contactors directly; there is no separate run feedback, only the permissive/protection inputs `fan1_ok`, `fan2_ok`, `fan3_ok`.
   - A fan with `fanN_ok = FALSE` is de-energized immediately and is unavailable for selection until its input returns TRUE.
   - To avoid simultaneous starts, only one new fan may be energized per PLC scan, and at least 5 seconds must elapse between energizing any two fans; a fan already running before the current scan is not considered a new start.
   - On demand reduction, higher-numbered fans are stopped first immediately.
   - The program executes in a 100 ms cyclic task; timing tolerances are based on that scan rate.
*)
PROGRAM TunnelVent
VAR_OUTPUT
  sensor_fault : BOOL;
  co_ppm : REAL;
END_VAR
VAR
  co_raw AT %IW96 : INT;
  auto_mode AT %I0.0 : BOOL;
  fire_ok AT %I0.1 : BOOL;
  reset_pb AT %I0.2 : BOOL;
  fan1_ok AT %I0.3 : BOOL;
  fan2_ok AT %I0.4 : BOOL;
  fan3_ok AT %I0.5 : BOOL;
  fan1 AT %Q0.0 : BOOL;
  fan2 AT %Q0.1 : BOOL;
  fan3 AT %Q0.2 : BOOL;
  co_alarm AT %Q0.3 : BOOL;
  fault_lamp AT %Q0.4 : BOOL;
  fire_mode AT %Q0.5 : BOOL;

  c_co_scale_num : REAL := 300.0;
  c_co_scale_den : REAL := 27648.0;
  c_start_spacing : TIME := T#5s;
  c_alarm_delay : TIME := T#10s;

  sensor_fault_local : BOOL;
  fire_latched : BOOL;
  demand_count : INT;
  run1 : BOOL;
  run2 : BOOL;
  run3 : BOOL;
  fan1_ok_local : BOOL;
  fan2_ok_local : BOOL;
  fan3_ok_local : BOOL;
  reset_edge : R_TRIG;
  start_spacing_timer : TON;
  co_alarm_timer : TON;
  spacing_done : BOOL;
  co_is_high : BOOL;
  co_is_alarm_reset : BOOL;
  running_count : INT;
  stop_done : BOOL;
  start_done : BOOL;
  start_candidate : INT;
  can_start_now : BOOL;
END_VAR

sensor_fault_local := FALSE;
IF (co_raw < -1000) OR (co_raw > 28000) THEN
  sensor_fault_local := TRUE;
END_IF;

IF sensor_fault_local THEN
  co_ppm := 0.0;
ELSE
  co_ppm := INT_TO_REAL(co_raw) * c_co_scale_num / c_co_scale_den;
END_IF;

sensor_fault := sensor_fault_local;

reset_edge(CLK := reset_pb);
start_spacing_timer(IN := (run1 OR run2 OR run3), PT := c_start_spacing);
co_is_high := (co_ppm >= 150.0) AND (NOT sensor_fault_local);
co_alarm_timer(IN := co_is_high, PT := c_alarm_delay);

spacing_done := start_spacing_timer.Q;
can_start_now := FALSE;
IF spacing_done OR ((NOT run1) AND (NOT run2) AND (NOT run3)) THEN
  can_start_now := TRUE;
END_IF;

IF fire_latched = FALSE THEN
  IF fire_ok = FALSE THEN
    fire_latched := TRUE;
  END_IF;
ELSE
  IF fire_ok AND reset_edge.Q THEN
    fire_latched := FALSE;
  END_IF;
END_IF;

fire_mode := fire_latched;

IF fire_latched THEN
  demand_count := 3;
ELSIF sensor_fault_local THEN
  demand_count := 2;
ELSIF auto_mode THEN
  IF co_ppm >= 150.0 THEN
    demand_count := 3;
  ELSIF co_ppm >= 100.0 THEN
    demand_count := 2;
  ELSIF co_ppm >= 50.0 THEN
    demand_count := 1;
  ELSE
    demand_count := 0;
  END_IF;
ELSE
  demand_count := 0;
END_IF;

fan1_ok_local := fan1_ok;
fan2_ok_local := fan2_ok;
fan3_ok_local := fan3_ok;

IF run1 AND (NOT fan1_ok_local) THEN
  run1 := FALSE;
END_IF;
IF run2 AND (NOT fan2_ok_local) THEN
  run2 := FALSE;
END_IF;
IF run3 AND (NOT fan3_ok_local) THEN
  run3 := FALSE;
END_IF;

running_count := 0;
IF run1 AND fan1_ok_local THEN
  running_count := running_count + 1;
END_IF;
IF run2 AND fan2_ok_local THEN
  running_count := running_count + 1;
END_IF;
IF run3 AND fan3_ok_local THEN
  running_count := running_count + 1;
END_IF;

stop_done := FALSE;
IF running_count > demand_count THEN
  IF run3 THEN
    run3 := FALSE;
    running_count := running_count - 1;
    stop_done := TRUE;
  END_IF;
END_IF;
IF (NOT stop_done) AND (running_count > demand_count) THEN
  IF run2 THEN
    run2 := FALSE;
    running_count := running_count - 1;
    stop_done := TRUE;
  END_IF;
END_IF;
IF (NOT stop_done) AND (running_count > demand_count) THEN
  IF run1 THEN
    run1 := FALSE;
    running_count := running_count - 1;
    stop_done := TRUE;
  END_IF;
END_IF;

start_candidate := 0;
start_done := FALSE;

IF running_count < demand_count THEN
  IF (run1 = FALSE) AND fan1_ok_local THEN
    start_candidate := 1;
  ELSIF (run2 = FALSE) AND fan2_ok_local THEN
    start_candidate := 2;
  ELSIF (run3 = FALSE) AND fan3_ok_local THEN
    start_candidate := 3;
  END_IF;

  IF can_start_now THEN
    IF start_candidate = 1 THEN
      run1 := TRUE;
      start_done := TRUE;
    ELSIF start_candidate = 2 THEN
      run2 := TRUE;
      start_done := TRUE;
    ELSIF start_candidate = 3 THEN
      run3 := TRUE;
      start_done := TRUE;
    END_IF;
  END_IF;
END_IF;

IF running_count = 0 THEN
  IF demand_count > 0 THEN
    IF (run1 = FALSE) AND fan1_ok_local THEN
      run1 := TRUE;
    ELSIF (run2 = FALSE) AND fan2_ok_local THEN
      run2 := TRUE;
    ELSIF (run3 = FALSE) AND fan3_ok_local THEN
      run3 := TRUE;
    END_IF;
  END_IF;
END_IF;

fan1 := run1 AND fan1_ok_local;
fan2 := run2 AND fan2_ok_local;
fan3 := run3 AND fan3_ok_local;

co_is_alarm_reset := (co_ppm < 140.0) AND (NOT co_is_high);
IF co_is_alarm_reset THEN
  co_alarm := FALSE;
ELSIF co_alarm_timer.Q THEN
  co_alarm := TRUE;
END_IF;

fault_lamp := sensor_fault_local OR (NOT fan1_ok_local) OR (NOT fan2_ok_local) OR (NOT fan3_ok_local);

END_PROGRAM
