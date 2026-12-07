PROGRAM FurnaceTemp
VAR_INPUT
  enable : BOOL;
  temp : INT;
  sp : INT;
  reset : BOOL;
END_VAR
VAR_OUTPUT
  heater : BOOL;
  over_temp : BOOL;
  ready : BOOL;
END_VAR
VAR CONSTANT
  max_temp : INT := 2000;
END_VAR

IF temp >= sp + 50 OR temp >= max_temp THEN
  over_temp := TRUE;
ELSIF reset AND temp < sp THEN
  over_temp := FALSE;
END_IF;

IF NOT enable OR over_temp THEN
  heater := FALSE;
ELSIF temp <= sp - 10 THEN
  heater := TRUE;
ELSIF temp >= sp + 10 THEN
  heater := FALSE;
END_IF;

ready := enable AND NOT over_temp AND ABS(temp - sp) <= 10;
END_PROGRAM
