(* ASSUMPTIONS:
   - auto_mode and reset_pb are NO contacts; TRUE means switch selected / button pressed.
   - fire_ok, fan1_ok, fan2_ok, fan3_ok are NC safety-related contacts; TRUE means healthy/normal, FALSE means fire/trip/or broken wire.
   - CO transmitter raw input co_raw uses 0..27648 counts for 0..300 ppm; values below -1000 or above 28000 are treated as sensor fault as required.
   - fire_ok FALSE means fire demand or wiring fault; fire mode is fail-safe and latched until fire_ok returns TRUE and reset_pb is pressed.
   - fan1, fan2, fan3 outputs command contactors directly; no separate run feedback is available beyond motor protection contacts.
   - To satisfy start staggering, only one additional fan is allowed to start per scan, and any new start after a previous start must be delayed by at least 5 s.
   - Demand reduction or motor protection trip stops excess/unavailable fans immediately, with higher-numbered fans stopped first.
   - The program executes in a 100 ms cyclic task as stated.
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

    r_trig_reset : R_TRIG;
    t_start_gap : TON;
    t_co_high : TON;

    fire_latched : BOOL;
    demand_count : INT;
    prev_demand_count : INT;

    avail1 : BOOL;
    avail2 : BOOL;
    avail3 : BOOL;
    available_count : INT;

    sel1 : BOOL;
    sel2 : BOOL;
    sel3 : BOOL;

    fan1_next : BOOL;
    fan2_next : BOOL;
    fan3_next : BOOL;

    start_request1 : BOOL;
    start_request2 : BOOL;
    start_request3 : BOOL;
    any_fan_running : BOOL;
    can_start_now : BOOL;
    start_pulse : BOOL;
END_VAR
VAR CONSTANT
    CO_SCALE_MAX_RAW : REAL := 27648.0;
    CO_SCALE_MAX_PPM : REAL := 300.0;
    START_GAP : TIME := T#5s;
    CO_ALARM_DELAY : TIME := T#10s;
END_VAR

r_trig_reset(CLK := reset_pb);
t_start_gap(IN := any_fan_running, PT := START_GAP);
t_co_high(IN := (NOT sensor_fault) AND (co_ppm >= 150.0), PT := CO_ALARM_DELAY);

IF (co_raw < -1000) OR (co_raw > 28000) THEN
    sensor_fault := TRUE;
    co_ppm := 0.0;
ELSE
    sensor_fault := FALSE;
    co_ppm := INT_TO_REAL(co_raw) * CO_SCALE_MAX_PPM / CO_SCALE_MAX_RAW;
END_IF;

IF NOT fire_ok THEN
    fire_latched := TRUE;
ELSIF fire_latched AND fire_ok AND r_trig_reset.Q THEN
    fire_latched := FALSE;
END_IF;

fire_mode := fire_latched;

prev_demand_count := demand_count;

IF fire_latched THEN
    demand_count := 3;
ELSIF NOT auto_mode THEN
    demand_count := 0;
ELSIF sensor_fault THEN
    demand_count := 2;
ELSE
    CASE prev_demand_count OF
        0:
            IF co_ppm >= 150.0 THEN
                demand_count := 3;
            ELSIF co_ppm >= 100.0 THEN
                demand_count := 2;
            ELSIF co_ppm >= 50.0 THEN
                demand_count := 1;
            ELSE
                demand_count := 0;
            END_IF;
        1:
            IF co_ppm >= 150.0 THEN
                demand_count := 3;
            ELSIF co_ppm >= 100.0 THEN
                demand_count := 2;
            ELSIF co_ppm < 40.0 THEN
                demand_count := 0;
            ELSE
                demand_count := 1;
            END_IF;
        2:
            IF co_ppm >= 150.0 THEN
                demand_count := 3;
            ELSIF co_ppm < 90.0 THEN
                demand_count := 1;
            ELSE
                demand_count := 2;
            END_IF;
        ELSE
            IF co_ppm < 140.0 THEN
                demand_count := 2;
            ELSE
                demand_count := 3;
            END_IF;
    END_CASE;
END_IF;

avail1 := fan1_ok;
avail2 := fan2_ok;
avail3 := fan3_ok;

available_count := 0;
IF avail1 THEN
    available_count := available_count + 1;
END_IF;
IF avail2 THEN
    available_count := available_count + 1;
END_IF;
IF avail3 THEN
    available_count := available_count + 1;
END_IF;

sel1 := FALSE;
sel2 := FALSE;
sel3 := FALSE;

IF demand_count >= 1 THEN
    IF avail1 THEN
        sel1 := TRUE;
    ELSIF avail2 THEN
        sel2 := TRUE;
    ELSIF avail3 THEN
        sel3 := TRUE;
    END_IF;
END_IF;

IF demand_count >= 2 THEN
    IF avail1 AND (NOT sel1) THEN
        sel1 := TRUE;
    ELSIF avail2 AND (NOT sel2) THEN
        sel2 := TRUE;
    ELSIF avail3 AND (NOT sel3) THEN
        sel3 := TRUE;
    END_IF;
END_IF;

IF demand_count >= 3 THEN
    IF avail1 AND (NOT sel1) THEN
        sel1 := TRUE;
    ELSIF avail2 AND (NOT sel2) THEN
        sel2 := TRUE;
    ELSIF avail3 AND (NOT sel3) THEN
        sel3 := TRUE;
    END_IF;
END_IF;

fan1_next := fan1;
fan2_next := fan2;
fan3_next := fan3;

IF NOT avail1 THEN
    fan1_next := FALSE;
END_IF;
IF NOT avail2 THEN
    fan2_next := FALSE;
END_IF;
IF NOT avail3 THEN
    fan3_next := FALSE;
END_IF;

IF NOT sel3 THEN
    fan3_next := FALSE;
END_IF;
IF NOT sel2 THEN
    fan2_next := FALSE;
END_IF;
IF NOT sel1 THEN
    fan1_next := FALSE;
END_IF;

any_fan_running := fan1 OR fan2 OR fan3;
can_start_now := (NOT any_fan_running) OR t_start_gap.Q;

start_request1 := sel1 AND avail1 AND (NOT fan1_next);
start_request2 := sel2 AND avail2 AND (NOT fan2_next);
start_request3 := sel3 AND avail3 AND (NOT fan3_next);

start_pulse := FALSE;

IF can_start_now THEN
    IF start_request1 THEN
        fan1_next := TRUE;
        start_pulse := TRUE;
    ELSIF start_request2 THEN
        fan2_next := TRUE;
        start_pulse := TRUE;
    ELSIF start_request3 THEN
        fan3_next := TRUE;
        start_pulse := TRUE;
    END_IF;
END_IF;

IF co_ppm < 140.0 THEN
    co_alarm := FALSE;
ELSIF t_co_high.Q THEN
    co_alarm := TRUE;
END_IF;

fan1 := fan1_next AND avail1;
fan2 := fan2_next AND avail2;
fan3 := fan3_next AND avail3;

IF start_pulse THEN
    any_fan_running := TRUE;
ELSE
    any_fan_running := fan1 OR fan2 OR fan3;
END_IF;

fault_lamp := sensor_fault OR (NOT fan1_ok) OR (NOT fan2_ok) OR (NOT fan3_ok);
END_PROGRAM
