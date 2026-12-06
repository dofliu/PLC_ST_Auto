PROGRAM WeightGrading
VAR_INPUT
  at_scale : BOOL;
  weight : INT;
  run : BOOL;
  reset_cnt : BOOL;
END_VAR
VAR_OUTPUT
  gate_ok : BOOL;
  gate_reject : BOOL;
  n_ok : INT;
  n_under : INT;
  n_over : INT;
  last_class : INT;
END_VAR
VAR CONSTANT
  lo_limit : INT := 480;
  hi_limit : INT := 520;
END_VAR
VAR
  settle : TON;      (* 穩定延時 *)
  judged : BOOL;     (* 這一件已判定 *)
  ok_trig : BOOL;
  rej_trig : BOOL;
  ok_pulse : TP;
  rej_pulse : TP;
END_VAR

settle(IN := at_scale AND run AND NOT judged, PT := T#300ms);
ok_trig := FALSE;
rej_trig := FALSE;
IF settle.Q THEN
  judged := TRUE;
  IF weight < lo_limit THEN
    n_under := n_under + 1;
    last_class := 2;
    rej_trig := TRUE;
  ELSIF weight > hi_limit THEN
    n_over := n_over + 1;
    last_class := 3;
    rej_trig := TRUE;
  ELSE
    n_ok := n_ok + 1;
    last_class := 1;
    ok_trig := TRUE;
  END_IF;
END_IF;
IF NOT at_scale THEN
  judged := FALSE;
END_IF;

IF reset_cnt THEN
  n_ok := 0;
  n_under := 0;
  n_over := 0;
  last_class := 0;
END_IF;

ok_pulse(IN := ok_trig, PT := T#500ms);
rej_pulse(IN := rej_trig, PT := T#500ms);
gate_ok := ok_pulse.Q AND last_class = 1;
gate_reject := rej_pulse.Q AND last_class >= 2;
END_PROGRAM
