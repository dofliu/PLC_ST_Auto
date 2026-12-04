PROGRAM StarDelta
VAR_INPUT
  start : BOOL;
  stop : BOOL;
  overload : BOOL;
END_VAR
VAR_OUTPUT
  km_main : BOOL;
  km_star : BOOL;
  km_delta : BOOL;
  running : BOOL;
END_VAR
VAR
  t_star : TON;   (* 星形運轉時間 *)
  t_gap : TON;    (* Y→Δ 切換空檔 *)
END_VAR

IF stop OR overload THEN
  km_main := FALSE;
ELSIF start THEN
  km_main := TRUE;
END_IF;

t_star(IN := km_main, PT := T#5s);
t_gap(IN := t_star.Q, PT := T#300ms);

km_star := km_main AND NOT t_star.Q;
km_delta := km_main AND t_gap.Q AND NOT km_star;
running := km_delta;
END_PROGRAM
