PROGRAM WaterTank
VAR_INPUT
  level : INT;      (* 0.1 % *)
  auto_on : BOOL;
END_VAR
VAR_OUTPUT
  pump : BOOL;
  alarm_high : BOOL;
  alarm_low : BOOL;
  sensor_fault : BOOL;
END_VAR

sensor_fault := level < 0 OR level > 1000;

IF NOT sensor_fault THEN
  IF level >= 950 THEN
    alarm_high := TRUE;
  ELSIF level < 900 THEN
    alarm_high := FALSE;
  END_IF;
  IF level <= 100 THEN
    alarm_low := TRUE;
  ELSIF level > 150 THEN
    alarm_low := FALSE;
  END_IF;
END_IF;

IF NOT auto_on OR sensor_fault OR alarm_high THEN
  pump := FALSE;
ELSIF level < 300 THEN
  pump := TRUE;
ELSIF level > 800 THEN
  pump := FALSE;
END_IF;
END_PROGRAM
