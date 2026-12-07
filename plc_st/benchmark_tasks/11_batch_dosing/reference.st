PROGRAM BatchDosing
VAR_INPUT
  start : BOOL;
  stop : BOOL;
  weight : INT;
END_VAR
VAR_OUTPUT
  valve_a : BOOL;
  valve_b : BOOL;
  mixer : BOOL;
  discharge : BOOL;
  done_lamp : BOOL;
  seq_step : INT;
END_VAR
VAR CONSTANT
  target_a : INT := 300;
  target_b : INT := 500;
  empty_level : INT := 5;
END_VAR
VAR
  start_edge : R_TRIG;
  mix_timer : TON;
END_VAR

start_edge(CLK := start);
mix_timer(IN := seq_step = 3, PT := T#5s);

IF stop THEN
  seq_step := 0;
ELSE
  CASE seq_step OF
    0, 5:
      IF start_edge.Q AND weight <= empty_level THEN
        seq_step := 1;
      END_IF;
    1:
      IF weight >= target_a THEN
        seq_step := 2;
      END_IF;
    2:
      IF weight >= target_b THEN
        seq_step := 3;
      END_IF;
    3:
      IF mix_timer.Q THEN
        seq_step := 4;
      END_IF;
    4:
      IF weight <= empty_level THEN
        seq_step := 5;
      END_IF;
  END_CASE;
END_IF;

(* 閥門輸出再以重量把關:兩次掃描之間重量跳過目標時(例如 A 料進太快直接超過 B 目標)也不會多開一個週期 *)
valve_a := seq_step = 1 AND weight < target_a;
valve_b := seq_step = 2 AND weight < target_b;
mixer := seq_step = 3;
discharge := seq_step = 4;
done_lamp := seq_step = 5;
END_PROGRAM
