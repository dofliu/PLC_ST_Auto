PROGRAM CylinderSequence
VAR_INPUT
  start : BOOL;
  cont : BOOL;
  reset : BOOL;
  a0 : BOOL;
  a1 : BOOL;
  b0 : BOOL;
  b1 : BOOL;
END_VAR
VAR_OUTPUT
  ya : BOOL;
  yb : BOOL;
  seq_step : INT;
  fault : BOOL;
END_VAR
VAR
  start_edge : R_TRIG;
  step_t : TON;
  last_step : INT;
END_VAR

start_edge(CLK := start);

(* 每換一步就重新計時 *)
IF seq_step <> last_step THEN
  step_t(IN := FALSE);
  last_step := seq_step;
END_IF;
step_t(IN := seq_step <> 0 AND NOT fault, PT := T#3s);
IF step_t.Q THEN
  fault := TRUE;
END_IF;

IF reset THEN
  fault := FALSE;
  seq_step := 0;
ELSIF NOT fault THEN
  CASE seq_step OF
    0:
      IF start_edge.Q AND a0 AND b0 THEN
        seq_step := 1;
      END_IF;
    1:
      IF a1 THEN
        seq_step := 2;
      END_IF;
    2:
      IF b1 THEN
        seq_step := 3;
      END_IF;
    3:
      IF b0 THEN
        seq_step := 4;
      END_IF;
    4:
      IF a0 THEN
        IF cont THEN
          seq_step := 1;
        ELSE
          seq_step := 0;
        END_IF;
      END_IF;
  END_CASE;
END_IF;

ya := seq_step = 1 OR seq_step = 2 OR seq_step = 3;
yb := seq_step = 2;
END_PROGRAM
