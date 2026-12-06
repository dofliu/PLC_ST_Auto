PROGRAM RatioDosing
VAR_INPUT
  enable : BOOL;
  flow_pulse : BOOL;
  tank_low : BOOL;
END_VAR
VAR_OUTPUT
  dose : BOOL;
  water_l : DINT;
  strokes : DINT;
  low_alarm : BOOL;
END_VAR
VAR CONSTANT
  ratio : INT := 4;
  litre_per_pulse : DINT := 10;
END_VAR
VAR
  pulse_trig : R_TRIG;
  low_t : TON;       (* 低液位持續 2 s *)
  stroke_t : TP;     (* 衝程 200 ms *)
  pulses : INT;      (* 比例計數 *)
  fire : BOOL;
END_VAR

pulse_trig(CLK := flow_pulse);
low_t(IN := tank_low, PT := T#2s);
low_alarm := low_t.Q;

fire := FALSE;
IF pulse_trig.Q THEN
  water_l := water_l + litre_per_pulse;
  IF enable AND NOT low_alarm THEN
    pulses := pulses + 1;
    IF pulses >= ratio THEN
      pulses := 0;
      strokes := strokes + 1;
      fire := TRUE;
    END_IF;
  END_IF;
END_IF;
IF NOT enable OR low_alarm THEN
  pulses := 0;
END_IF;

stroke_t(IN := fire, PT := T#200ms);
dose := stroke_t.Q AND enable AND NOT low_alarm;
END_PROGRAM
