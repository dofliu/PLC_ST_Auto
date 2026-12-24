(* ASSUMPTIONS:
   - room_temp, evap_temp: Analog sensor inputs scaled to °C (REAL).
   - door_open: NO switch contact; TRUE indicates door is open, FALSE indicates door is closed or wire broken.
   - hp_ok: NC high-pressure switch contact; TRUE indicates pressure is normal, FALSE indicates high pressure trip or wire broken (fail-safe).
   - reset_pb: NO momentary push button; TRUE indicates button is pressed.
   - compressor, evap_fan, heater: Digital outputs connected to contactor coils; TRUE indicates energized/running.
   - Program executes in a cyclic task configured with a 500 ms cycle time.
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
  comp_run_ms : UDINT := 0; (* 壓縮機累計運轉時間(毫秒, 斷電保持) *)
END_VAR
VAR
  cooling_demand : BOOL := FALSE;
  defrost_step : INT := 0; (* 0: IDLE, 10: PRE_WAIT, 20: HEATING, 30: DRIP *)

  ton_min_off : TON; (* 壓縮機停機保護: 至少停 3 分鐘 (含上電) *)
  ton_min_on : TON; (* 壓縮機運轉保護: 至少開 5 分鐘 *)
  ton_fan_delay : TON; (* 壓縮機啟動後風扇延遲: 3 分鐘 *)
  ton_door_alarm : TON; (* 門開啟逾時警報: 10 分鐘 *)
  t_defrost_wait : TON; (* 除霜前置等待: 10 秒 *)
  t_defrost_heat : TON; (* 除霜電熱加熱逾時: 20 分鐘 *)
  t_defrost_drip : TON; (* 除霜滴水時間: 2 分鐘 *)
END_VAR
VAR CONSTANT
  TASK_CYCLE_MS : UDINT := 500; (* 任務週期 500 ms *)
  DEFROST_INTERVAL_MS : UDINT := 21600000; (* 6 小時 = 21,600,000 ms *)
END_VAR

(* 1. Call all timer instances once per scan outside conditional blocks *)
ton_min_off(IN := NOT compressor, PT := T#3m);
ton_min_on(IN := compressor, PT := T#5m);
ton_fan_delay(IN := compressor, PT := T#3m);
ton_door_alarm(IN := door_open, PT := T#10m);
t_defrost_wait(IN := (defrost_step = 10), PT := T#10s);
t_defrost_heat(IN := (defrost_step = 20), PT := T#20m);
t_defrost_drip(IN := (defrost_step = 30), PT := T#2m);

(* 2. High-pressure switch fault and latching alarm *)
IF NOT hp_ok THEN
    hp_alarm := TRUE;
END_IF;

IF hp_alarm AND hp_ok AND reset_pb THEN
    hp_alarm := FALSE;
END_IF;

(* 3. Reset defrost fault on pushbutton press *)
IF reset_pb THEN
    defrost_fault := FALSE;
END_IF;

(* 4. Room temperature cooling demand hysteresis (-17 °C ON, -19 °C OFF) *)
IF room_temp >= -17.0 THEN
    cooling_demand := TRUE;
ELSIF room_temp <= -19.0 THEN
    cooling_demand := FALSE;
END_IF;

(* 5. Runtime accumulation and defrost trigger during compressor operation *)
IF compressor AND (defrost_step = 0) THEN
    comp_run_ms := comp_run_ms + TASK_CYCLE_MS;
    IF comp_run_ms >= DEFROST_INTERVAL_MS THEN
        comp_run_ms := 0;
        compressor := FALSE;
        defrost_step := 10; (* Start defrost sequence immediately *)
    END_IF;
END_IF;

(* 6. Defrost state machine *)
CASE defrost_step OF
    0: (* Normal operation / Idle *)
        defrosting := FALSE;

    10: (* Step a: Compressor & fan stopped, wait 10 seconds *)
        defrosting := TRUE;
        IF t_defrost_wait.Q THEN
            defrost_step := 20;
        END_IF;

    20: (* Step b: Electric heater ON until evap_temp >= 8.0 °C or 20 minutes elapsed *)
        defrosting := TRUE;
        IF t_defrost_heat.Q THEN
            defrost_fault := TRUE;
            defrost_step := 30;
        ELSIF evap_temp >= 8.0 THEN
            defrost_step := 30;
        END_IF;

    30: (* Step c: Heater OFF, dripping wait 2 minutes (all stopped) *)
        defrosting := TRUE;
        IF t_defrost_drip.Q THEN
            defrost_count := defrost_count + 1;
            defrost_step := 0;
            defrosting := FALSE;
        END_IF;
ELSE
    defrost_step := 0;
    defrosting := FALSE;
END_CASE;

(* 7. Compressor control *)
IF NOT hp_ok OR hp_alarm OR (defrost_step <> 0) THEN
    (* Immediate stop: High pressure trip, latched HP alarm, or defrost active *)
    compressor := FALSE;
ELSIF NOT compressor THEN
    (* Compressor stopped: start permitted only if min 3m off satisfied and demand exists *)
    IF cooling_demand AND ton_min_off.Q THEN
        compressor := TRUE;
    END_IF;
ELSE
    (* Compressor running: stop due to temperature requires min 5m runtime satisfied *)
    IF (NOT cooling_demand) AND ton_min_on.Q THEN
        compressor := FALSE;
    END_IF;
END_IF;

(* 8. Evaporator fan control *)
(* Runs when compressor is ON, evap_temp <= -10 °C or 3m delay elapsed; stops on door open or defrost *)
IF compressor AND (evap_temp <= -10.0 OR ton_fan_delay.Q) AND NOT door_open AND (defrost_step = 0) THEN
    evap_fan := TRUE;
ELSE
    evap_fan := FALSE;
END_IF;

(* 9. Defrost heater control *)
(* Active only in defrost heating step 20 *)
IF (defrost_step = 20) THEN
    heater := TRUE;
ELSE
    heater := FALSE;
END_IF;

(* 10. Hardware interlock enforcement: heater cannot co-exist with compressor or fan *)
IF heater THEN
    compressor := FALSE;
    evap_fan := FALSE;
END_IF;

(* 11. Door alarm (continuous open > 10 min, clears immediately on door close) *)
door_alarm := ton_door_alarm.Q;

END_PROGRAM
