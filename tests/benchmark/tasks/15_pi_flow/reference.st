PROGRAM FlowPI
VAR_INPUT
  auto : BOOL;
  sp : REAL;
  pv : REAL;
  man_out : REAL;
END_VAR
VAR_OUTPUT
  out : REAL;
  at_limit : BOOL;
END_VAR
VAR CONSTANT
  kp : REAL := 2.0;
  ti : REAL := 5.0;
  ts : REAL := 0.1;
END_VAR
VAR
  err : REAL;
  i_term : REAL;
  raw : REAL;
END_VAR

err := sp - pv;
IF auto THEN
  i_term := i_term + kp * err * ts / ti;
  raw := kp * err + i_term;
  out := LIMIT(0.0, raw, 100.0);
  IF raw <> out THEN
    i_term := out - kp * err;   (* 回算抗飽和 *)
  END_IF;
ELSE
  out := LIMIT(0.0, man_out, 100.0);
  i_term := out - kp * err;     (* 追蹤,切回自動無擾動 *)
END_IF;

at_limit := out <= 0.0 OR out >= 100.0;
END_PROGRAM
