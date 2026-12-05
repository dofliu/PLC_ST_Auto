PROGRAM AutoDoor
VAR_INPUT
  sensor : BOOL;
  open_lim : BOOL;
  closed_lim : BOOL;
  lock : BOOL;
END_VAR
VAR_OUTPUT
  open_motor : BOOL;
  close_motor : BOOL;
END_VAR
VAR
  state : INT;    (* 0 關閉 1 開門中 2 全開保持 3 關門中 *)
  hold_t : TON;
END_VAR

hold_t(IN := state = 2 AND NOT sensor, PT := T#3s);

CASE state OF
  0:
    IF sensor AND NOT lock THEN
      state := 1;
    ELSIF NOT closed_lim THEN
      state := 3;
    END_IF;
  1:
    IF open_lim THEN
      state := 2;
    END_IF;
  2:
    IF hold_t.Q OR (lock AND NOT sensor) THEN
      state := 3;
    END_IF;
  3:
    IF sensor THEN
      state := 1;
    ELSIF closed_lim THEN
      state := 0;
    END_IF;
END_CASE;

open_motor := state = 1 AND NOT open_lim;
close_motor := state = 3 AND NOT closed_lim AND NOT sensor;
END_PROGRAM
