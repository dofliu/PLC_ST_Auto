PROGRAM TwoSpeedConveyor
VAR_INPUT
  start : BOOL;
  stop : BOOL;
  high_sel : BOOL;
  ol : BOOL;
END_VAR
VAR_OUTPUT
  k_low : BOOL;
  k_high : BOOL;
  running : BOOL;
END_VAR
VAR
  state : INT;      (* 0 停止 1 低速 2 換高空檔 3 高速 4 換低空檔 *)
  low_t : TON;      (* 低速連續運轉 2 s *)
  gap_t : TON;      (* 換速空檔 300 ms *)
  start_e : R_TRIG; (* 全停後須重新按 start:放開停止時仍按著不會自行起動 *)
END_VAR

low_t(IN := state = 1, PT := T#2s);
gap_t(IN := state = 2 OR state = 4, PT := T#300ms);
start_e(CLK := start);

IF stop OR ol THEN
  state := 0;
ELSE
  CASE state OF
    0:
      IF start_e.Q THEN
        state := 1;
      END_IF;
    1:
      IF high_sel AND low_t.Q THEN
        state := 2;
      END_IF;
    2:
      IF gap_t.Q THEN
        IF high_sel THEN
          state := 3;
        ELSE
          state := 1;
        END_IF;
      END_IF;
    3:
      IF NOT high_sel THEN
        state := 4;
      END_IF;
    4:
      IF gap_t.Q THEN
        state := 1;
      END_IF;
  END_CASE;
END_IF;

k_low := state = 1;
k_high := state = 3;
running := state <> 0;
END_PROGRAM
