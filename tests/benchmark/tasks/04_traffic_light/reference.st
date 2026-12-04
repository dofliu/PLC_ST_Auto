PROGRAM TrafficLight
VAR_INPUT
  run : BOOL;
END_VAR
VAR_OUTPUT
  ns_red : BOOL;
  ns_yellow : BOOL;
  ns_green : BOOL;
  ew_red : BOOL;
  ew_yellow : BOOL;
  ew_green : BOOL;
  phase : INT;
END_VAR
VAR
  step_t : TON;      (* 每個步驟的計時 *)
  blink_t : TON;     (* 夜間閃爍半週期 *)
  blink : BOOL;
  dur : TIME;
END_VAR

IF NOT run THEN
  phase := 0;
  step_t(IN := FALSE);
  blink_t(IN := NOT blink_t.Q, PT := T#500ms);
  IF blink_t.Q THEN
    blink := NOT blink;
    blink_t(IN := FALSE);
  END_IF;
ELSE
  IF phase = 0 THEN
    phase := 1;
    blink := FALSE;
  END_IF;
  CASE phase OF
    1, 4: dur := T#5s;
    2, 5: dur := T#2s;
  ELSE
    dur := T#1s;
  END_CASE;
  step_t(IN := TRUE, PT := dur);
  IF step_t.Q THEN
    phase := phase + 1;
    IF phase > 6 THEN
      phase := 1;
    END_IF;
    step_t(IN := FALSE);
  END_IF;
END_IF;

ns_green := phase = 1;
ns_yellow := phase = 2 OR (phase = 0 AND blink);
ns_red := phase >= 3;
ew_green := phase = 4;
ew_yellow := phase = 5 OR (phase = 0 AND blink);
ew_red := phase = 1 OR phase = 2 OR phase = 3 OR phase = 6;
END_PROGRAM
