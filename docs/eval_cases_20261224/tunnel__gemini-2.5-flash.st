(* ASSUMPTIONS:
     - auto_mode: NO push button / switch, TRUE = Automatic mode, FALSE = Manual mode.
     - fire_ok: NC contact, TRUE = Normal (no fire), FALSE = Fire active or broken wire (fail-safe).
     - reset_pb: NO push button, TRUE = Pressed, FALSE = Released.
     - fan1_ok, fan2_ok, fan3_ok: NC contacts, TRUE = Motor healthy (no trip), FALSE = Tripped or broken wire (fail-safe).
     - co_raw: 4-20 mA analog input mapped to S7 INT (0-27648 counts range for 0-300 ppm, values < -1000 or > 28000 indicate sensor fault).
     - Fan staging sequence: fan1 -> fan2 -> fan3.
     - Fan staggering delay: at least 5 seconds between any two fan starts, max 1 fan start per scan.
*)

PROGRAM TunnelVent
VAR_OUTPUT
  sensor_fault : BOOL; (* CO 濃度計故障 *)
  co_ppm : REAL; (* CO 濃度 ppm *)
END_VAR
VAR
  co_raw AT %IW96 : INT; (* CO 濃度計原始值(4-20 mA = 0–300 ppm) [斷線=-32768] *)
  auto_mode AT %I0.0 : BOOL; (* 自動模式選擇開關 [NO; TRUE=自動; 斷線=FALSE] *)
  fire_ok AT %I0.1 : BOOL; (* 火警受信總機接點 [NC; TRUE=沒有火警; 斷線=FALSE; 安全=backup] *)
  reset_pb AT %I0.2 : BOOL; (* 復歸按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  fan1_ok AT %I0.3 : BOOL; (* 風機 1 馬達保護 [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  fan2_ok AT %I0.4 : BOOL; (* 風機 2 馬達保護 [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  fan3_ok AT %I0.5 : BOOL; (* 風機 3 馬達保護 [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  fan1 AT %Q0.0 : BOOL; (* 風機 1 接觸器 *)
  fan2 AT %Q0.1 : BOOL; (* 風機 2 接觸器 *)
  fan3 AT %Q0.2 : BOOL; (* 風機 3 接觸器 *)
  co_alarm AT %Q0.3 : BOOL; (* CO 過高警報 *)
  fault_lamp AT %Q0.4 : BOOL; (* 設備故障燈 *)
  fire_mode AT %Q0.5 : BOOL; (* 火警排煙模式燈 *)
END_VAR
VAR
  fire_latched : BOOL;
  required_fans : INT;
  start_timer : TON;
  alarm_timer : TON;
  r_trig_reset : R_TRIG;
  r_trig_start1 : R_TRIG;
  r_trig_start2 : R_TRIG;
  r_trig_start3 : R_TRIG;
  started_this_scan : BOOL;
  can_start : BOOL;
  f1_desired : BOOL;
  f2_desired : BOOL;
  f3_desired : BOOL;
  available_slots : INT;
  edge_trigger_start : BOOL;
END_VAR

(* 1. CO Raw to PPM and Sensor Fault Detection *)
IF co_raw < -1000 OR co_raw > 28000 THEN
  sensor_fault := TRUE;
  co_ppm := 0.0;
ELSE
  sensor_fault := FALSE;
  co_ppm := INT_TO_REAL(co_raw) * 300.0 / 27648.0;
  IF co_ppm < 0.0 THEN
    co_ppm := 0.0;
  END_IF;
END_IF;

(* 3. Fire Latching Logic *)
r_trig_reset(CLK := reset_pb);
IF NOT fire_ok THEN
  fire_latched := TRUE;
ELSIF fire_latched AND fire_ok AND r_trig_reset.Q THEN
  fire_latched := FALSE;
END_IF;

fire_mode := fire_latched;

(* 2 & 4 & 5. Required Fans Calculation with Hysteresis *)
IF fire_latched THEN
  required_fans := 3;
ELSIF NOT auto_mode THEN
  required_fans := 0;
ELSIF sensor_fault THEN
  required_fans := 2;
ELSE
  IF required_fans = 0 THEN
    IF co_ppm >= 150.0 THEN
      required_fans := 3;
    ELSIF co_ppm >= 100.0 THEN
      required_fans := 2;
    ELSIF co_ppm >= 50.0 THEN
      required_fans := 1;
    END_IF;
  ELSIF required_fans = 1 THEN
    IF co_ppm >= 150.0 THEN
      required_fans := 3;
    ELSIF co_ppm >= 100.0 THEN
      required_fans := 2;
    ELSIF co_ppm < 40.0 THEN
      required_fans := 0;
    END_IF;
  ELSIF required_fans = 2 THEN
    IF co_ppm >= 150.0 THEN
      required_fans := 3;
    ELSIF co_ppm < 90.0 THEN
      required_fans := 1;
    END_IF;
  ELSIF required_fans = 3 THEN
    IF co_ppm < 140.0 THEN
      required_fans := 2;
    END_IF;
  END_IF;
END_IF;

(* Determine desired assignment based on required fans and available motor protections (fan1 -> fan2 -> fan3) *)
f1_desired := FALSE;
f2_desired := FALSE;
f3_desired := FALSE;

available_slots := required_fans;

IF available_slots > 0 AND fan1_ok THEN
  f1_desired := TRUE;
  available_slots := available_slots - 1;
END_IF;

IF available_slots > 0 AND fan2_ok THEN
  f2_desired := TRUE;
  available_slots := available_slots - 1;
END_IF;

IF available_slots > 0 AND fan3_ok THEN
  f3_desired := TRUE;
  available_slots := available_slots - 1;
END_IF;

(* 6. Staggered Start Logic (Max 1 start per scan, at least 5s interval) *)
r_trig_start1(CLK := (fan1 AND NOT (f1_desired AND fan1)));
r_trig_start2(CLK := (fan2 AND NOT (f2_desired and fan2)));
r_trig_start3(CLK := (fan3 AND NOT (f3_desired and fan3)));

edge_trigger_start := (f1_desired AND NOT fan1 AND fan1_ok) OR 
                      (f2_desired AND NOT fan2 AND fan2_ok) OR 
                      (f3_desired AND NOT fan3 AND fan3_ok);

start_timer(IN := edge_trigger_start, PT := T#5s);
can_start := NOT start_timer.IN OR start_timer.Q;
started_this_scan := FALSE;

(* Fan 1 control *)
IF f1_desired AND NOT fan1 AND fan1_ok THEN
  IF NOT started_this_scan AND can_start THEN
    fan1 := TRUE;
    started_this_scan := TRUE;
  END_IF;
ELSIF NOT f1_desired OR NOT fan1_ok THEN
  fan1 := FALSE;
END_IF;

(* Fan 2 control *)
IF f2_desired AND NOT fan2 AND fan2_ok THEN
  IF NOT started_this_scan AND can_start THEN
    fan2 := TRUE;
    started_this_scan := TRUE;
  END_IF;
ELSIF NOT f2_desired OR NOT fan2_ok THEN
  fan2 := FALSE;
END_IF;

(* Fan 3 control *)
IF f3_desired AND NOT fan3 AND fan3_ok THEN
  IF NOT started_this_scan AND can_start THEN
    fan3 := TRUE;
    started_this_scan := TRUE;
  END_IF;
ELSIF NOT f3_desired OR NOT fan3_ok THEN
    fan3 := FALSE;
END_IF;

(* 7. CO Alarm Logic *)
alarm_timer(IN := (co_ppm >= 150.0), PT := T#10s);
IF alarm_timer.Q THEN
  co_alarm := TRUE;
ELSIF co_ppm < 140.0 THEN
  co_alarm := FALSE;
END_IF;

(* 8. Fault Lamp Logic *)
fault_lamp := sensor_fault OR NOT fan1_ok OR NOT fan2_ok OR NOT fan3_ok;

END_PROGRAM
