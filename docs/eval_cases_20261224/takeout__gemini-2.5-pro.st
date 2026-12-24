(* ASSUMPTIONS:
   - auto_on: NO selector switch (TRUE = Auto mode enabled, FALSE = Stop/Manual).
   - mold_open: NO dry contact from IMM (TRUE = mold fully open, FALSE = mold closed or moving).
   - estop_ok: NC safety contact (TRUE = healthy / normal, FALSE = E-stop pressed or circuit broken).
   - reset_pb: NO momentary push button (TRUE = pressed).
   - ls_up, ls_down, ls_in, ls_out: NO limit switches / magnetic sensors (TRUE = arm at position).
   - vac_ok: NO vacuum switch (TRUE = part held with sufficient vacuum).
   - sv_down: Single-solenoid pneumatic valve (TRUE = descend, FALSE = ascend/spring return).
   - sv_out: Single-solenoid pneumatic valve (TRUE = traverse to conveyor, FALSE = traverse to mold).
   - sv_vacuum: Vacuum generator solenoid (TRUE = vacuum ON).
   - sv_blow: Part release blow solenoid (TRUE = blow air ON).
   - mold_close_ok: Safety interlock to IMM (TRUE = mold close permitted).
   - alarm_lamp: Indicator lamp (TRUE = lit during fault/alarm).
*)

TYPE E_ArmState :
  (
    ST_STANDBY,
    ST_DESCEND,
    ST_VAC_ON,
    ST_RETRY_UP,
    ST_FAIL_UP,
    ST_ASCEND,
    ST_TRAVERSE_OUT,
    ST_RELEASE,
    ST_TRAVERSE_IN,
    ST_ALARM,
    ST_RECOVER_UP,
    ST_RECOVER_IN
  );
END_TYPE

PROGRAM TakeOut
VAR_INPUT
  auto_on : BOOL; (* 自動運轉開關 [NO; TRUE=自動; 斷線=FALSE] *)
  mold_open : BOOL; (* 模具開啟完成(射出機信號) [NO; TRUE=模具全開; 斷線=FALSE] *)
  estop_ok : BOOL; (* 急停迴路 [NC; TRUE=急停未按下; 斷線=FALSE; 安全=backup] *)
  reset_pb : BOOL; (* 復歸按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  ls_up : BOOL; (* 手臂上限 [NO; TRUE=在上限; 斷線=FALSE; 安全=backup] *)
  ls_down : BOOL; (* 手臂下限 [NO; TRUE=在下限; 斷線=FALSE] *)
  ls_in : BOOL; (* 模具側位置 [NO; TRUE=在模具側; 斷線=FALSE] *)
  ls_out : BOOL; (* 輸送帶側位置 [NO; TRUE=在輸送帶側; 斷線=FALSE] *)
  vac_ok : BOOL; (* 真空確認 [NO; TRUE=已吸住; 斷線=FALSE] *)
END_VAR

VAR_OUTPUT
  sv_down : BOOL; (* 下降電磁閥 *)
  sv_out : BOOL; (* 橫移電磁閥 *)
  sv_vacuum : BOOL; (* 真空電磁閥 *)
  sv_blow : BOOL; (* 吹氣電磁閥 *)
  mold_close_ok : BOOL; (* 允許合模 *)
  alarm_lamp : BOOL; (* 警報燈 *)
END_VAR

VAR RETAIN
  part_count : INT := 0; (* 取出次數(斷電保持) *)
END_VAR

VAR
  state : E_ArmState := E_ArmState#ST_STANDBY;
  retryDone : BOOL := FALSE;
  moldServiced : BOOL := FALSE;

  rtResetPB : R_TRIG;
  tmrVac : TON;
  tmrBlow : TON;
  tmrDescend : TON;
  tmrAscend : TON;
  tmrTraverseOut : TON;
  tmrTraverseIn : TON;
  tmrRetryUp : TON;
  tmrFailUp : TON;
  tmrRecoverUp : TON;
  tmrRecoverIn : TON;
END_VAR

VAR CONSTANT
  T_MOTION_TIMEOUT : TIME := T#4s;
  T_VAC_CONFIRM : TIME := T#1500ms;
  T_BLOW_DURATION : TIME := T#500ms;
END_VAR

(* Edge detectors *)
rtResetPB(CLK := reset_pb);

(* IMM cycle management: mold closed resets service flag for the next opening *)
IF NOT mold_open THEN
  moldServiced := FALSE;
END_IF;

(* Immediate E-Stop supervision: latches into ST_ALARM *)
IF NOT estop_ok THEN
  alarm_lamp := TRUE;
  sv_blow := FALSE;
  state := E_ArmState#ST_ALARM;
END_IF;

(* Timer calls outside IF/CASE branches *)
tmrDescend(IN := (state = E_ArmState#ST_DESCEND), PT := T_MOTION_TIMEOUT);
tmrAscend(IN := (state = E_ArmState#ST_ASCEND), PT := T_MOTION_TIMEOUT);
tmrTraverseOut(IN := (state = E_ArmState#ST_TRAVERSE_OUT), PT := T_MOTION_TIMEOUT);
tmrTraverseIn(IN := (state = E_ArmState#ST_TRAVERSE_IN), PT := T_MOTION_TIMEOUT);
tmrRetryUp(IN := (state = E_ArmState#ST_RETRY_UP), PT := T_MOTION_TIMEOUT);
tmrFailUp(IN := (state = E_ArmState#ST_FAIL_UP), PT := T_MOTION_TIMEOUT);
tmrRecoverUp(IN := (state = E_ArmState#ST_RECOVER_UP), PT := T_MOTION_TIMEOUT);
tmrRecoverIn(IN := (state = E_ArmState#ST_RECOVER_IN), PT := T_MOTION_TIMEOUT);
tmrVac(IN := (state = E_ArmState#ST_VAC_ON), PT := T_VAC_CONFIRM);
tmrBlow(IN := (state = E_ArmState#ST_RELEASE), PT := T_BLOW_DURATION);

(* Arm Control State Machine *)
CASE state OF
  E_ArmState#ST_STANDBY:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_vacuum := FALSE;
    sv_blow := FALSE;
    IF auto_on AND mold_open AND (NOT moldServiced) AND ls_up AND ls_in AND estop_ok THEN
      moldServiced := TRUE;
      retryDone := FALSE;
      sv_down := TRUE;
      state := E_ArmState#ST_DESCEND;
    ELSIF rtResetPB.Q AND estop_ok AND (NOT ls_up OR NOT ls_in) THEN
      sv_down := FALSE;
      IF ls_up THEN
        sv_out := FALSE;
        state := E_ArmState#ST_RECOVER_IN;
      ELSE
        state := E_ArmState#ST_RECOVER_UP;
      END_IF;
    END_IF;

  E_ArmState#ST_DESCEND:
    sv_down := TRUE;
    sv_out := FALSE;
    sv_vacuum := FALSE;
    sv_blow := FALSE;
    IF ls_down THEN
      sv_vacuum := TRUE;
      state := E_ArmState#ST_VAC_ON;
    ELSIF tmrDescend.Q THEN
      alarm_lamp := TRUE;
      state := E_ArmState#ST_ALARM;
    END_IF;

  E_ArmState#ST_VAC_ON:
    sv_down := TRUE;
    sv_out := FALSE;
    sv_vacuum := TRUE;
    sv_blow := FALSE;
    IF vac_ok THEN
      sv_down := FALSE;
      state := E_ArmState#ST_ASCEND;
    ELSIF tmrVac.Q THEN
      sv_vacuum := FALSE;
      sv_down := FALSE;
      IF NOT retryDone THEN
        retryDone := TRUE;
        state := E_ArmState#ST_RETRY_UP;
      ELSE
        state := E_ArmState#ST_FAIL_UP;
      END_IF;
    END_IF;

  E_ArmState#ST_RETRY_UP:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_vacuum := FALSE;
    sv_blow := FALSE;
    IF ls_up THEN
      sv_down := TRUE;
      state := E_ArmState#ST_DESCEND;
    ELSIF tmrRetryUp.Q THEN
      alarm_lamp := TRUE;
      state := E_ArmState#ST_ALARM;
    END_IF;

  E_ArmState#ST_FAIL_UP:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_vacuum := FALSE;
    sv_blow := FALSE;
    IF ls_up THEN
      alarm_lamp := TRUE;
      state := E_ArmState#ST_ALARM;
    ELSIF tmrFailUp.Q THEN
      alarm_lamp := TRUE;
      state := E_ArmState#ST_ALARM;
    END_IF;

  E_ArmState#ST_ASCEND:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_vacuum := TRUE;
    sv_blow := FALSE;
    IF ls_up THEN
      sv_out := TRUE;
      state := E_ArmState#ST_TRAVERSE_OUT;
    ELSIF tmrAscend.Q THEN
      alarm_lamp := TRUE;
      state := E_ArmState#ST_ALARM;
    END_IF;

  E_ArmState#ST_TRAVERSE_OUT:
    sv_down := FALSE;
    sv_out := TRUE;
    sv_vacuum := TRUE;
    sv_blow := FALSE;
    IF ls_out THEN
      sv_vacuum := FALSE;
      sv_blow := TRUE;
      state := E_ArmState#ST_RELEASE;
    ELSIF tmrTraverseOut.Q THEN
      alarm_lamp := TRUE;
      state := E_ArmState#ST_ALARM;
    END_IF;

  E_ArmState#ST_RELEASE:
    sv_down := FALSE;
    sv_out := TRUE;
    sv_vacuum := FALSE;
    sv_blow := TRUE;
    IF tmrBlow.Q THEN
      sv_blow := FALSE;
      sv_out := FALSE;
      state := E_ArmState#ST_TRAVERSE_IN;
    END_IF;

  E_ArmState#ST_TRAVERSE_IN:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_vacuum := FALSE;
    sv_blow := FALSE;
    IF ls_in THEN
      part_count := part_count + 1;
      retryDone := FALSE;
      state := E_ArmState#ST_STANDBY;
    ELSIF tmrTraverseIn.Q THEN
      alarm_lamp := TRUE;
      state := E_ArmState#ST_ALARM;
    END_IF;

  E_ArmState#ST_ALARM:
    alarm_lamp := TRUE;
    sv_blow := FALSE;
    IF rtResetPB.Q AND estop_ok THEN
      alarm_lamp := FALSE;
      sv_down := FALSE;
      IF ls_up THEN
        sv_out := FALSE;
        IF ls_in THEN
          sv_vacuum := FALSE;
          retryDone := FALSE;
          state := E_ArmState#ST_STANDBY;
        ELSE
          state := E_ArmState#ST_RECOVER_IN;
        END_IF;
      ELSE
        state := E_ArmState#ST_RECOVER_UP;
      END_IF;
    END_IF;

  E_ArmState#ST_RECOVER_UP:
    sv_down := FALSE;
    sv_blow := FALSE;
    IF ls_up THEN
      sv_out := FALSE;
      IF ls_in THEN
        sv_vacuum := FALSE;
        retryDone := FALSE;
        state := E_ArmState#ST_STANDBY;
      ELSE
        state := E_ArmState#ST_RECOVER_IN;
      END_IF;
    ELSIF tmrRecoverUp.Q THEN
      alarm_lamp := TRUE;
      state := E_ArmState#ST_ALARM;
    END_IF;

  E_ArmState#ST_RECOVER_IN:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_blow := FALSE;
    IF ls_in THEN
      sv_vacuum := FALSE;
      retryDone := FALSE;
      state := E_ArmState#ST_STANDBY;
    ELSIF tmrRecoverIn.Q THEN
      alarm_lamp := TRUE;
      state := E_ArmState#ST_ALARM;
    END_IF;
END_CASE;

(* IMM Interlock: Permit mold close only when arm is up, not descending, and E-stop normal *)
mold_close_ok := estop_ok AND ls_up AND NOT sv_down;

END_PROGRAM
