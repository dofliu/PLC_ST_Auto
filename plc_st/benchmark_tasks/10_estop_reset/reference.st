PROGRAM EstopReset
VAR_INPUT
  estop_ok : BOOL;     (* 常閉:TRUE = 正常 *)
  door_closed : BOOL;
  reset : BOOL;
  start : BOOL;
  stop : BOOL;
END_VAR
VAR_OUTPUT
  safety_ok : BOOL;
  motor : BOOL;
  estop_lamp : BOOL;
END_VAR
VAR
  reset_edge : R_TRIG;
  half : TON;
  flash : BOOL;
END_VAR

reset_edge(CLK := reset);
IF NOT estop_ok THEN
  safety_ok := FALSE;
ELSIF reset_edge.Q THEN
  safety_ok := TRUE;
END_IF;

IF NOT safety_ok OR NOT door_closed OR stop THEN
  motor := FALSE;
ELSIF start THEN
  motor := TRUE;
END_IF;

half(IN := NOT half.Q, PT := T#500ms);
IF half.Q THEN
  flash := NOT flash;
  half(IN := FALSE);
END_IF;

IF safety_ok THEN
  estop_lamp := FALSE;
ELSIF NOT estop_ok THEN
  estop_lamp := TRUE;
ELSE
  estop_lamp := flash;
END_IF;
END_PROGRAM
