PROGRAM MixingTank
VAR_INPUT
  start : BOOL;
  stop : BOOL;
  ls_low : BOOL;
  ls_high : BOOL;
  temp : INT;
END_VAR
VAR_OUTPUT
  inlet : BOOL;
  agitator : BOOL;
  heater : BOOL;
  drain : BOOL;
  busy : BOOL;
  batch_count : INT;
END_VAR
VAR CONSTANT
  batches : INT := 2;
END_VAR
VAR
  seq_step : INT;          (* 0 待機 1 進液 2 加熱攪拌 3 排液 *)
  start_edge : R_TRIG;
  mix_t : TON;
  drain_t : TON;
END_VAR

start_edge(CLK := start);
mix_t(IN := seq_step = 2, PT := T#5s);
drain_t(IN := seq_step = 3 AND NOT ls_low, PT := T#2s);

IF stop THEN
  seq_step := 0;
ELSE
  CASE seq_step OF
    0:
      IF start_edge.Q THEN
        batch_count := 0;
        seq_step := 1;
      END_IF;
    1:
      IF ls_high THEN
        seq_step := 2;
      END_IF;
    2:
      IF mix_t.Q AND temp >= 600 THEN
        seq_step := 3;
      END_IF;
    3:
      IF drain_t.Q THEN
        batch_count := batch_count + 1;
        IF batch_count >= batches THEN
          seq_step := 0;
        ELSE
          seq_step := 1;
        END_IF;
      END_IF;
  END_CASE;
END_IF;

inlet := seq_step = 1 AND NOT ls_high;
agitator := seq_step = 2;
heater := seq_step = 2 AND temp < 600 AND ls_low;
drain := seq_step = 3;
busy := seq_step <> 0;
END_PROGRAM
