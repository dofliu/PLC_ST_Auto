PROGRAM SumpPumps
VAR_INPUT
  ls_low : BOOL;
  ls_high : BOOL;
  ls_hh : BOOL;
  ol1 : BOOL;
  ol2 : BOOL;
END_VAR
VAR_OUTPUT
  p1 : BOOL;
  p2 : BOOL;
  next_pump : INT := 1;
  hh_alarm : BOOL;
END_VAR
VAR
  cycle_on : BOOL;   (* 抽水週期進行中 *)
  both : BOOL;       (* 高高液位:雙泵 *)
  want1 : BOOL;
  want2 : BOOL;
END_VAR

IF NOT ls_low THEN
  IF cycle_on THEN
    (* 週期結束 → 交替;另一台過載時不交替 *)
    IF next_pump = 1 AND NOT ol2 THEN
      next_pump := 2;
    ELSIF next_pump = 2 AND NOT ol1 THEN
      next_pump := 1;
    END_IF;
  END_IF;
  cycle_on := FALSE;
  both := FALSE;
  hh_alarm := FALSE;
ELSE
  IF ls_high OR ls_hh THEN
    cycle_on := TRUE;
  END_IF;
  IF ls_hh THEN
    both := TRUE;
    hh_alarm := TRUE;
  END_IF;
END_IF;

(* 主泵過載時由另一台接手 *)
want1 := cycle_on AND (next_pump = 1 OR both OR (next_pump = 2 AND ol2));
want2 := cycle_on AND (next_pump = 2 OR both OR (next_pump = 1 AND ol1));
p1 := want1 AND NOT ol1 AND ls_low;
p2 := want2 AND NOT ol2 AND ls_low;
END_PROGRAM
