PROGRAM CarWash
VAR_INPUT
  start : BOOL;
  car_present : BOOL;
  estop : BOOL;
END_VAR
VAR_OUTPUT
  water : BOOL;
  soap : BOOL;
  brush : BOOL;
  dryer : BOOL;
  busy : BOOL;
  abort_lamp : BOOL;
  stage : INT;
END_VAR
VAR
  start_edge : R_TRIG;
  stage_t : TON;
  last_stage : INT;
  pt : TIME;
END_VAR

start_edge(CLK := start);

IF stage <> last_stage THEN
  stage_t(IN := FALSE);
  last_stage := stage;
END_IF;
CASE stage OF
  1: pt := T#3s;
  2: pt := T#4s;
  3: pt := T#5s;
  4: pt := T#3s;
  5: pt := T#4s;
ELSE
  pt := T#0s;
END_CASE;
stage_t(IN := stage <> 0, PT := pt);

IF estop OR (stage <> 0 AND NOT car_present) THEN
  stage := 0;
  abort_lamp := TRUE;
ELSIF stage = 0 THEN
  IF start_edge.Q AND car_present THEN
    stage := 1;
    abort_lamp := FALSE;
  END_IF;
ELSIF stage_t.Q THEN
  stage := stage + 1;
  IF stage > 5 THEN
    stage := 0;
  END_IF;
END_IF;

water := stage = 1 OR stage = 3 OR stage = 4;
soap := stage = 2;
brush := stage = 3;
dryer := stage = 5;
busy := stage <> 0;
END_PROGRAM
