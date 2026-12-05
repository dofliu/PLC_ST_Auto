PROGRAM PackingCounter
VAR_INPUT
  product : BOOL;
  box_ready : BOOL;
  reset : BOOL;
END_VAR
VAR_OUTPUT
  conveyor : BOOL;
  pusher : BOOL;
  count : INT;
END_VAR
VAR CONSTANT
  per_box : INT := 6;
END_VAR
VAR RETAIN
  boxes : INT := 0;
END_VAR
VAR
  p_edge : R_TRIG;
  push_t : TP;
  push_end : F_TRIG;
END_VAR

p_edge(CLK := product);
IF reset THEN
  count := 0;
  boxes := 0;
ELSIF p_edge.Q AND count < per_box THEN
  count := count + 1;
END_IF;

push_t(IN := count >= per_box, PT := T#1s);
push_end(CLK := push_t.Q);
IF push_end.Q THEN
  count := 0;
  boxes := boxes + 1;
END_IF;

pusher := push_t.Q;
conveyor := box_ready AND count < per_box AND NOT pusher;
END_PROGRAM
