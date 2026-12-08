PROGRAM ManualAuto
VAR_INPUT
  auto_mode : BOOL;
  man_start : BOOL;
  man_stop : BOOL;
  press_low : BOOL;
  motor_fault : BOOL;
END_VAR
VAR_OUTPUT
  pump : BOOL;
  auto_lamp : BOOL;
  man_lamp : BOOL;
END_VAR
VAR
  man_run : BOOL;        (* 手動自保持 *)
  auto_run : BOOL;       (* 自動運轉 *)
  min_run : TON;         (* 自動本次運轉時間 *)
  mode_edge : R_TRIG;
  mode_fall : F_TRIG;
END_VAR

auto_lamp := auto_mode;
man_lamp := NOT auto_mode;
mode_edge(CLK := auto_mode);
mode_fall(CLK := auto_mode);

IF mode_edge.Q OR mode_fall.Q OR motor_fault THEN
  man_run := FALSE;
  auto_run := FALSE;
END_IF;

IF NOT auto_mode AND NOT motor_fault THEN
  IF man_stop THEN
    man_run := FALSE;
  ELSIF man_start THEN
    man_run := TRUE;
  END_IF;
END_IF;

min_run(IN := auto_run, PT := T#3s);
IF auto_mode AND NOT motor_fault THEN
  IF press_low THEN
    auto_run := TRUE;
  ELSIF min_run.Q THEN
    auto_run := FALSE;
  END_IF;
ELSE
  auto_run := FALSE;
END_IF;

pump := NOT motor_fault AND ((auto_mode AND auto_run) OR (NOT auto_mode AND man_run));
END_PROGRAM
