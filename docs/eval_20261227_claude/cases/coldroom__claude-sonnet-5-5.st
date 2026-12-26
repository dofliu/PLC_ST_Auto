(* ASSUMPTIONS:
   - room_temp and evap_temp are already scaled to °C (REAL); a sensor fault is not detected here.
   - door_open is NO: TRUE = door open, a broken wire reads FALSE (= door closed).
   - hp_ok is the NC high-pressure switch: TRUE = pressure OK, FALSE = tripped or wire broken (fail-safe, the compressor stops).
   - reset_pb is NO: TRUE = pressed, a broken wire reads FALSE. The reset is level-sensitive.
   - Cyclic task is 500 ms. Cumulative compressor run time is added as 500 ms per scan in which the compressor is ON, so there is no timer-reset error.
   - Cumulative run time (run_accum_ms) is RETAIN and survives power loss.
   - Compressor off-time (3 min) is also counted from PLC power-up, because the compressor is OFF at start.
   - A defrost that has just started resets the cumulative run time to 0. If the retained value is already >= 6 h after power-up, defrost starts the moment the compressor runs.
   - defrost_count is incremented at the end of the drip phase for every completed defrost sequence, including one that ended by the 20 min timeout.
   - Defrost continues even if hp_ok drops during defrost. The compressor is off then anyway, and hp_alarm blocks restart.
   - The evaporator fan runs only in normal mode, with the compressor ON, the door closed, and the fan-release condition met.
   - Fan release (evap_temp <= -10 or 3 min run) is latched until the compressor stops.
   - Door open for more than 10 min continuously gives door_alarm, which clears when the door closes.
   - defrost_fault is cleared by reset_pb. If a new fault occurs in the same scan, the fault wins.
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
  run_accum_ms : DINT := 0; (* 壓縮機累計運轉時間 ms(斷電保持) *)
END_VAR
VAR CONSTANT
  SCAN_MS : DINT := 500;
  DEFROST_INTERVAL_MS : DINT := 21600000; (* 6 h *)
  T_ON_HI : REAL := -17.0;
  T_OFF_LO : REAL := -19.0;
  T_FAN_OK : REAL := -10.0;
  T_DEFROST_END : REAL := 8.0;
END_VAR
VAR
  state_no : INT := 0; (* 0 normal, 10 pre-wait, 20 heating, 30 drip *)
  comp_cmd : BOOL := FALSE;
  need_cool : BOOL := FALSE;
  fan_ready : BOOL := FALSE;
  allowed : BOOL := FALSE;
  tOff : TON;
  tRun : TON;
  tFan : TON;
  tDelay : TON;
  tHeat : TON;
  tDrip : TON;
  tDoor : TON;
END_VAR

(* ---- timers, called once per scan ---- *)
tOff(IN := NOT comp_cmd, PT := T#3m);
tRun(IN := comp_cmd, PT := T#5m);
tFan(IN := comp_cmd, PT := T#3m);
tDelay(IN := state_no = 10, PT := T#10s);
tHeat(IN := state_no = 20, PT := T#20m);
tDrip(IN := state_no = 30, PT := T#2m);
tDoor(IN := door_open, PT := T#10m);

(* ---- high pressure alarm (latched) ---- *)
IF NOT hp_ok THEN
  hp_alarm := TRUE;
ELSIF reset_pb THEN
  hp_alarm := FALSE;
END_IF;

(* ---- defrost fault reset ---- *)
IF reset_pb THEN
  defrost_fault := FALSE;
END_IF;

(* ---- defrost state machine ---- *)
CASE state_no OF
  0:
    IF (run_accum_ms >= DEFROST_INTERVAL_MS) AND comp_cmd AND hp_ok AND NOT hp_alarm THEN
      state_no := 10;
      run_accum_ms := 0;
    END_IF;
  10:
    IF tDelay.Q THEN
      state_no := 20;
    END_IF;
  20:
    IF evap_temp >= T_DEFROST_END THEN
      state_no := 30;
    ELSIF tHeat.Q THEN
      defrost_fault := TRUE;
      state_no := 30;
    END_IF;
  30:
    IF tDrip.Q THEN
      IF defrost_count < 32767 THEN
        defrost_count := defrost_count + 1;
      END_IF;
      state_no := 0;
    END_IF;
ELSE
  state_no := 0;
END_CASE;

(* ---- room temperature hysteresis ---- *)
IF room_temp >= T_ON_HI THEN
  need_cool := TRUE;
ELSIF room_temp <= T_OFF_LO THEN
  need_cool := FALSE;
END_IF;

(* ---- compressor ---- *)
allowed := (state_no = 0) AND hp_ok AND NOT hp_alarm;
IF NOT allowed THEN
  comp_cmd := FALSE;
ELSIF comp_cmd THEN
  IF (NOT need_cool) AND tRun.Q THEN
    comp_cmd := FALSE;
  END_IF;
ELSE
  IF need_cool AND tOff.Q THEN
    comp_cmd := TRUE;
  END_IF;
END_IF;

(* ---- cumulative run time ---- *)
IF comp_cmd THEN
  IF run_accum_ms < DEFROST_INTERVAL_MS THEN
    run_accum_ms := run_accum_ms + SCAN_MS;
  END_IF;
END_IF;

(* ---- evaporator fan ---- *)
IF NOT comp_cmd THEN
  fan_ready := FALSE;
ELSIF (evap_temp <= T_FAN_OK) OR tFan.Q THEN
  fan_ready := TRUE;
END_IF;

(* ---- outputs ---- *)
compressor := comp_cmd;
heater := (state_no = 20) AND NOT comp_cmd;
evap_fan := fan_ready AND comp_cmd AND (state_no = 0) AND NOT door_open AND NOT heater;
defrosting := state_no <> 0;
door_alarm := tDoor.Q;

END_PROGRAM
