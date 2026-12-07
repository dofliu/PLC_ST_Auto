PROGRAM Elevator3F
VAR_INPUT
  call1 : BOOL;
  call2 : BOOL;
  call3 : BOOL;
  at1 : BOOL;
  at2 : BOOL;
  at3 : BOOL;
END_VAR
VAR_OUTPUT
  up : BOOL;
  down : BOOL;
  door_open : BOOL;
  cur_floor : INT;
  lamp1 : BOOL;
  lamp2 : BOOL;
  lamp3 : BOOL;
END_VAR
VAR
  state : INT;     (* 0 停止門關 1 上行 2 下行 3 開門 *)
  req1 : BOOL;
  req2 : BOOL;
  req3 : BOOL;
  door_t : TON;
END_VAR

IF at1 THEN
  cur_floor := 1;
ELSIF at2 THEN
  cur_floor := 2;
ELSIF at3 THEN
  cur_floor := 3;
END_IF;

IF call1 THEN req1 := TRUE; END_IF;
IF call2 THEN req2 := TRUE; END_IF;
IF call3 THEN req3 := TRUE; END_IF;

door_t(IN := state = 3, PT := T#3s);

CASE state OF
  0:
    IF (at1 AND req1) OR (at2 AND req2) OR (at3 AND req3) THEN
      state := 3;
    ELSIF (cur_floor = 1 AND (req2 OR req3)) OR (cur_floor = 2 AND req3) THEN
      state := 1;
    ELSIF (cur_floor = 3 AND (req1 OR req2)) OR (cur_floor = 2 AND req1) THEN
      state := 2;
    END_IF;
  1:
    IF at3 OR (at2 AND req2) THEN
      state := 3;
    END_IF;
  2:
    IF at1 OR (at2 AND req2) THEN
      state := 3;
    END_IF;
  3:
    IF door_t.Q THEN
      state := 0;
    END_IF;
END_CASE;

IF state = 3 THEN
  IF at1 THEN req1 := FALSE; END_IF;
  IF at2 THEN req2 := FALSE; END_IF;
  IF at3 THEN req3 := FALSE; END_IF;
END_IF;

up := state = 1;
down := state = 2;
door_open := state = 3;
lamp1 := req1;
lamp2 := req2;
lamp3 := req3;
END_PROGRAM
