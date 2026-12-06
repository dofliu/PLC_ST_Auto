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
  box_pending : BOOL;   (* 本次推箱尚未計入總箱數;reset 會取消 *)
END_VAR

p_edge(CLK := product);
IF reset THEN
  count := 0;
  boxes := 0;
  box_pending := FALSE;
ELSIF p_edge.Q AND count < per_box AND NOT pusher THEN
  count := count + 1;
  IF count >= per_box THEN
    box_pending := TRUE;
  END_IF;
END_IF;

push_t(IN := count >= per_box, PT := T#1s);
push_end(CLK := push_t.Q);
IF push_end.Q THEN
  (* 推箱途中按過 reset:推桿照常完成動作,但這一箱不再計入已清除的總箱數 *)
  IF box_pending THEN
    boxes := boxes + 1;
  END_IF;
  box_pending := FALSE;
  count := 0;
END_IF;

pusher := push_t.Q;
conveyor := box_ready AND count < per_box AND NOT pusher;
END_PROGRAM
