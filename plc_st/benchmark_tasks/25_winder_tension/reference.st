PROGRAM WinderTension
VAR_INPUT
  run : BOOL;
  tension : INT;
  reset : BOOL;
END_VAR
VAR_OUTPUT
  motor : BOOL;
  speed : INT;
  break_alarm : BOOL;
END_VAR
VAR CONSTANT
  t_low : INT := 450;
  t_high : INT := 550;
  v_start : INT := 300;
  v_step : INT := 10;
  v_min : INT := 100;
  v_max : INT := 1000;
END_VAR
VAR
  brk_t : TON;   (* 張力過低持續 1 s *)
END_VAR

IF NOT run AND reset THEN
  break_alarm := FALSE;
END_IF;
brk_t(IN := run AND NOT break_alarm AND tension < 50, PT := T#1s);
IF brk_t.Q THEN
  break_alarm := TRUE;
END_IF;

IF run AND NOT break_alarm THEN
  IF NOT motor THEN
    speed := v_start;
  ELSIF tension > t_high THEN
    speed := MAX(speed - v_step, v_min);
  ELSIF tension < t_low THEN
    speed := MIN(speed + v_step, v_max);
  END_IF;
  motor := TRUE;
ELSE
  motor := FALSE;
  speed := 0;
END_IF;
END_PROGRAM
