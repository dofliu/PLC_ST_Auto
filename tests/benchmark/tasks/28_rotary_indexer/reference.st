PROGRAM RotaryIndexer
VAR_INPUT
  start : BOOL;
  stop : BOOL;
  index_sw : BOOL;
  clamped : BOOL;
  reset : BOOL;
END_VAR
VAR_OUTPUT
  motor : BOOL;
  clamp : BOOL;
  drill : BOOL;
  station : INT;
  fault : BOOL;
END_VAR
VAR
  state : INT;        (* 0 待機 1 離開工位 2 尋找工位 3 夾緊 4 加工 5 鬆開 9 故障 *)
  start_edge : R_TRIG;
  reset_edge : R_TRIG;
  stop_req : BOOL;
  idx_t : TON;        (* 轉位逾時 3 s *)
  cl_t : TON;         (* 夾緊/鬆開逾時 2 s *)
  drill_t : TON;      (* 加工 1 s *)
END_VAR

start_edge(CLK := start);
reset_edge(CLK := reset);
idx_t(IN := state = 1 OR state = 2, PT := T#3s);
cl_t(IN := state = 3 OR state = 5, PT := T#2s);
drill_t(IN := state = 4, PT := T#1s);

IF stop THEN
  stop_req := TRUE;
END_IF;
IF (idx_t.Q OR cl_t.Q) AND state <> 9 THEN
  state := 9;
  fault := TRUE;
END_IF;

CASE state OF
  0:
    motor := FALSE;
    clamp := FALSE;
    drill := FALSE;
    IF start_edge.Q THEN
      stop_req := FALSE;
      state := 1;
    END_IF;
  1:
    motor := TRUE;
    IF NOT index_sw THEN
      state := 2;
    END_IF;
  2:
    motor := TRUE;
    IF index_sw THEN
      motor := FALSE;
      station := (station + 1) MOD 8;
      state := 3;
    END_IF;
  3:
    clamp := TRUE;
    IF clamped THEN
      state := 4;
    END_IF;
  4:
    drill := TRUE;
    IF drill_t.Q THEN
      drill := FALSE;
      state := 5;
    END_IF;
  5:
    clamp := FALSE;
    IF NOT clamped THEN
      IF stop_req THEN
        state := 0;
      ELSE
        state := 1;
      END_IF;
    END_IF;
  9:
    motor := FALSE;
    drill := FALSE;   (* 夾緊閥保持故障當時狀態 *)
    IF reset_edge.Q THEN
      fault := FALSE;
      clamp := FALSE;
      state := 0;
    END_IF;
END_CASE;
END_PROGRAM
