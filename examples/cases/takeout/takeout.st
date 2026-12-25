(* 射出機取出手臂自動循環,依 SOP-IM-07(自行撰寫的示範案例)。
   ASSUMPTIONS:
   - estop_ok 為常閉接點,斷線 = 急停
   - 電磁閥為單動,失電時手臂上升、回模具側;人員防護由安全門的硬線迴路負責 *)
TYPE E_Arm : (READY, DOWN, SUCK, UP, MOVE_OUT, DROP, MOVE_BACK, RETRY_UP, FAIL_UP, ALARM, HOME_UP, HOME_BACK); END_TYPE

PROGRAM TakeOut
VAR_INPUT
  auto_on : BOOL;
  mold_open : BOOL;
  estop_ok : BOOL;
  reset_pb : BOOL;
  ls_up : BOOL;
  ls_down : BOOL;
  ls_in : BOOL;
  ls_out : BOOL;
  vac_ok : BOOL;
END_VAR
VAR_OUTPUT
  sv_down : BOOL;
  sv_out : BOOL;
  sv_vacuum : BOOL;
  sv_blow : BOOL;
  mold_close_ok : BOOL;
  alarm_lamp : BOOL;
END_VAR
VAR RETAIN
  part_count : INT := 0;
END_VAR
VAR
  st : E_Arm := E_Arm#HOME_UP;    (* 上電後先回待機位置 *)
  stLast : E_Arm := E_Arm#HOME_UP;
  taken : BOOL;                   (* 這次開模已經取過 *)
  retried : BOOL;
  recovering : BOOL;              (* 警報復歸後的回待機;上電後第一次回待機不算 *)
  moving : BOOL;
  tMove : TON;                    (* 動作逾時 4 s *)
  tVac : TON;                     (* 真空確認 1.5 s *)
  tBlow : TON;                    (* 吹氣 0.5 s *)
END_VAR

moving := st = E_Arm#DOWN OR st = E_Arm#UP OR st = E_Arm#MOVE_OUT OR st = E_Arm#MOVE_BACK OR st = E_Arm#RETRY_UP
  OR st = E_Arm#FAIL_UP OR st = E_Arm#HOME_UP OR st = E_Arm#HOME_BACK;
(* 狀態剛換的那一個週期 IN = FALSE → 每一個動作重新計時 *)
tMove(IN := moving AND st = stLast, PT := T#4s);
tVac(IN := st = E_Arm#SUCK, PT := T#1500ms);
tBlow(IN := st = E_Arm#DROP, PT := T#500ms);
stLast := st;

IF NOT mold_open THEN
  taken := FALSE;
END_IF;

IF NOT estop_ok OR (moving AND tMove.Q) THEN
  st := E_Arm#ALARM;
END_IF;

CASE st OF
  E_Arm#READY:
    IF auto_on AND mold_open AND NOT taken AND ls_up AND ls_in THEN
      retried := FALSE;
      sv_down := TRUE;
      st := E_Arm#DOWN;
    END_IF;
  E_Arm#DOWN:
    IF ls_down THEN
      sv_vacuum := TRUE;
      st := E_Arm#SUCK;
    END_IF;
  E_Arm#SUCK:
    IF vac_ok THEN
      sv_down := FALSE;
      st := E_Arm#UP;
    ELSIF tVac.Q THEN
      sv_vacuum := FALSE;
      sv_down := FALSE;
      IF retried THEN
        st := E_Arm#FAIL_UP;
      ELSE
        retried := TRUE;
        st := E_Arm#RETRY_UP;
      END_IF;
    END_IF;
  E_Arm#RETRY_UP:
    IF ls_up THEN
      sv_down := TRUE;
      st := E_Arm#DOWN;
    END_IF;
  E_Arm#FAIL_UP:
    IF ls_up THEN
      st := E_Arm#ALARM;
    END_IF;
  E_Arm#UP:
    IF ls_up THEN
      sv_out := TRUE;
      st := E_Arm#MOVE_OUT;
    END_IF;
  E_Arm#MOVE_OUT:
    IF ls_out THEN
      sv_vacuum := FALSE;
      sv_blow := TRUE;
      st := E_Arm#DROP;
    END_IF;
  E_Arm#DROP:
    IF tBlow.Q THEN
      sv_blow := FALSE;
      sv_out := FALSE;
      st := E_Arm#MOVE_BACK;
    END_IF;
  E_Arm#MOVE_BACK:
    IF ls_in THEN
      part_count := part_count + 1;
      taken := TRUE;
      st := E_Arm#READY;
    END_IF;
  E_Arm#ALARM:                    (* 電磁閥命令維持不變:停在當下位置,真空不放 *)
    sv_blow := FALSE;
    IF reset_pb AND estop_ok THEN
      sv_down := FALSE;
      recovering := TRUE;
      st := E_Arm#HOME_UP;
    END_IF;
  E_Arm#HOME_UP:
    IF ls_up THEN
      sv_out := FALSE;
      st := E_Arm#HOME_BACK;
    END_IF;
  E_Arm#HOME_BACK:
    IF ls_in THEN
      sv_vacuum := FALSE;
      IF recovering THEN
        taken := mold_open;       (* 警報復歸後這次開模不再取;上電時模具已經開著、還沒取過 → 切到自動要取 *)
        recovering := FALSE;
      END_IF;
      st := E_Arm#READY;
    END_IF;
END_CASE;

alarm_lamp := st = E_Arm#ALARM OR st = E_Arm#FAIL_UP;
mold_close_ok := estop_ok AND ls_up AND NOT sv_down;
END_PROGRAM
