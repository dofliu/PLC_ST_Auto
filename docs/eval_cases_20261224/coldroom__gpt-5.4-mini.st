(* ASSUMPTIONS:
   - `door_open` is a NO door switch input; TRUE means the door is open, FALSE means the door is closed or the wire is broken.
   - `hp_ok` is a NC high-pressure switch input; TRUE means pressure is normal, FALSE means the switch is tripped or the wire is broken.
   - `reset_pb` is a NO pushbutton; TRUE means pressed, FALSE means released or the wire is broken.
   - Safety-related inputs are treated fail-safe: any broken wire reads FALSE and is interpreted as not safe / not requested.
   - The compressor and heater are interlocked in software so they are never TRUE at the same time.
   - The evaporator fan is stopped whenever the compressor is off, whenever the door is open, and whenever the heater is on.
   - The PLC task period is 500 ms, so accumulated compressor run time is updated in 1-second steps to keep timing error within the stated requirement.
   - `room_temp` and `evap_temp` are already scaled in degrees Celsius (REAL).
   - Power-loss retention is provided only for the required retained values.
*)

PROGRAM ColdRoom
VAR CONSTANT
  cCoolingOnTemp : REAL := -17.0;
  cCoolingOffTemp : REAL := -19.0;
  cFanStartTemp : REAL := -10.0;
  cDefrostStartRun_s : DINT := 21600;
  cMinOffTime : TIME := T#3m;
  cMinRunTime : TIME := T#5m;
  cPreDefrostTime : TIME := T#10s;
  cDefrostHeatTime : TIME := T#20m;
  cDripTime : TIME := T#2m;
  cDoorAlarmTime : TIME := T#10m;
END_VAR
VAR_INPUT
  room_temp : REAL;
  evap_temp : REAL;
  door_open : BOOL;
  hp_ok : BOOL;
  reset_pb : BOOL;
END_VAR
VAR_OUTPUT
  compressor : BOOL;
  evap_fan : BOOL;
  heater : BOOL;
  defrosting : BOOL;
  defrost_fault : BOOL;
  hp_alarm : BOOL;
  door_alarm : BOOL;
END_VAR
VAR RETAIN
  defrost_count : INT := 0;
  run_accum_s_retain : DINT := 0;
END_VAR
VAR
  state : INT := 0;
  cooling_request : BOOL;
  stop_request : BOOL;
  defrost_request : BOOL;
  fan_enable_request : BOOL;
  hp_trip : BOOL;
  sec_phase : BOOL := FALSE;
  sec_pulse : BOOL := FALSE;
  run_accum_s : DINT := 0;
  run_since_stop_s : DINT := 0;
  hp_alarm_latch : BOOL := FALSE;
  defrost_fault_latch : BOOL := FALSE;
  tMinOff : TON;
  tMinRun : TON;
  tPreDefrost : TON;
  tDefrostHeat : TON;
  tDrip : TON;
  tDoorAlarm : TON;
  tRunSecond : TON;
  tFanDelay : TON;
  rReset : R_TRIG;
END_VAR

rReset(CLK := reset_pb);
hp_trip := NOT hp_ok;

tRunSecond(IN := TRUE, PT := T#500ms);
sec_pulse := FALSE;
IF tRunSecond.Q THEN
  sec_phase := NOT sec_phase;
  sec_pulse := sec_phase;
END_IF;

tMinOff(IN := (state = 0), PT := cMinOffTime);
tMinRun(IN := (state = 1), PT := cMinRunTime);
tPreDefrost(IN := (state = 20), PT := cPreDefrostTime);
tDefrostHeat(IN := (state = 30), PT := cDefrostHeatTime);
tDrip(IN := (state = 40), PT := cDripTime);
tDoorAlarm(IN := door_open, PT := cDoorAlarmTime);
tFanDelay(IN := (state = 1) AND (evap_temp > cFanStartTemp), PT := cMinRunTime);

IF rReset.Q AND hp_ok THEN
  hp_alarm_latch := FALSE;
END_IF;

IF rReset.Q THEN
  defrost_fault_latch := FALSE;
END_IF;

IF hp_trip THEN
  hp_alarm_latch := TRUE;
END_IF;

run_accum_s := run_accum_s_retain;

cooling_request := FALSE;
IF room_temp >= cCoolingOnTemp THEN
  cooling_request := TRUE;
ELSIF room_temp <= cCoolingOffTemp THEN
  cooling_request := FALSE;
END_IF;

stop_request := (room_temp <= cCoolingOffTemp);
defrost_request := (run_accum_s >= cDefrostStartRun_s);

IF state = 0 THEN
  IF defrost_request AND tMinOff.Q AND NOT hp_alarm_latch AND NOT door_open THEN
    state := 20;
  ELSIF cooling_request AND tMinOff.Q AND NOT hp_alarm_latch AND NOT door_open THEN
    state := 1;
  END_IF;
ELSIF state = 1 THEN
  IF hp_trip THEN
    state := 0;
  ELSIF defrost_request THEN
    state := 20;
  ELSIF stop_request AND tMinRun.Q THEN
    state := 0;
  END_IF;
ELSIF state = 20 THEN
  IF tPreDefrost.Q THEN
    state := 30;
  END_IF;
ELSIF state = 30 THEN
  IF evap_temp >= 8.0 THEN
    state := 40;
  ELSIF tDefrostHeat.Q THEN
    defrost_fault_latch := TRUE;
    state := 40;
  END_IF;
ELSIF state = 40 THEN
  IF tDrip.Q THEN
    state := 0;
    defrost_count := defrost_count + 1;
    IF run_accum_s >= cDefrostStartRun_s THEN
      run_accum_s := 0;
    END_IF;
  END_IF;
END_IF;

IF sec_pulse THEN
  IF state = 1 THEN
    run_accum_s := run_accum_s + 1;
    run_since_stop_s := run_since_stop_s + 1;
  ELSE
    run_since_stop_s := 0;
  END_IF;
END_IF;

run_accum_s_retain := run_accum_s;

defrosting := (state = 20) OR (state = 30) OR (state = 40);
hp_alarm := hp_alarm_latch;
defrost_fault := defrost_fault_latch;
door_alarm := tDoorAlarm.Q;

compressor := FALSE;
heater := FALSE;
evap_fan := FALSE;

IF NOT hp_alarm_latch THEN
  IF state = 1 THEN
    compressor := TRUE;
  END_IF;
END_IF;

IF state = 30 THEN
  heater := TRUE;
END_IF;

fan_enable_request := FALSE;
IF state = 1 THEN
  IF (evap_temp <= cFanStartTemp) OR tFanDelay.Q THEN
    fan_enable_request := TRUE;
  END_IF;
END_IF;

IF state = 1 THEN
  evap_fan := fan_enable_request;
END_IF;

IF door_open THEN
  evap_fan := FALSE;
END_IF;

IF heater THEN
  compressor := FALSE;
  evap_fan := FALSE;
END_IF;

IF state = 20 OR state = 30 OR state = 40 THEN
  compressor := FALSE;
  evap_fan := FALSE;
END_IF;

END_PROGRAM
