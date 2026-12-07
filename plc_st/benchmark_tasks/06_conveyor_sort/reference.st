PROGRAM ConveyorSort
VAR_INPUT
  run : BOOL;
  pe_entry : BOOL;
  metal : BOOL;
  pe_divert : BOOL;
  reset : BOOL;
END_VAR
VAR_OUTPUT
  conveyor : BOOL;
  pusher : BOOL;
  metal_count : INT;
  plain_count : INT;
  overflow : BOOL;
END_VAR
VAR
  queue : ARRAY[0..7] OF BOOL;   (* 環狀佇列:TRUE = 金屬件 *)
  head : INT;                    (* 最早的工件 *)
  n : INT;                       (* 佇列中工件數 *)
  entry_edge : R_TRIG;
  divert_edge : R_TRIG;
  push_pulse : TP;
  push_req : BOOL;
END_VAR

conveyor := run;
entry_edge(CLK := pe_entry AND run);
divert_edge(CLK := pe_divert AND run);
push_req := FALSE;

IF reset THEN
  head := 0;
  n := 0;
  metal_count := 0;
  plain_count := 0;
  overflow := FALSE;
ELSIF run THEN
  IF entry_edge.Q THEN
    IF n < 8 THEN
      queue[(head + n) MOD 8] := metal;
      n := n + 1;
    ELSE
      overflow := TRUE;
    END_IF;
  END_IF;
  IF divert_edge.Q THEN
    IF n > 0 THEN
      IF queue[head] THEN
        push_req := TRUE;
        metal_count := metal_count + 1;
      ELSE
        plain_count := plain_count + 1;
      END_IF;
      head := (head + 1) MOD 8;
      n := n - 1;
    ELSE
      overflow := TRUE;
    END_IF;
  END_IF;
END_IF;

push_pulse(IN := push_req, PT := T#500ms);
pusher := push_pulse.Q AND run;
END_PROGRAM
