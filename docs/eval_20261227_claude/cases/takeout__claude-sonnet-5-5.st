(* ASSUMPTIONS:
   - estop_ok is an NC contact: TRUE = E-stop released, FALSE = E-stop pressed or wire break (fail-safe); no default TRUE.
   - reset_pb, auto_on, mold_open are NO contacts: TRUE = pressed / auto / mold fully open; wire break reads FALSE.
   - ls_up, ls_down, ls_in, ls_out, vac_ok are PNP sensors / NO contacts: TRUE = detected; wire break reads FALSE.
   - sv_down and sv_out are single-acting valves: TRUE = down / to conveyor side, FALSE = up / to mold side.
   - Control power-up starts in IDLE; a new cycle only starts with the arm at standby (ls_up AND ls_in).
   - If the arm is not at standby at power-up, the operator must bring it home manually or trigger an alarm and reset.
   - A cycle starts when auto_on, mold_open, ls_up, ls_in are TRUE and this mold opening has not been picked yet.
   - "Picked this opening" is set at the start of the cycle and cleared when mold_open goes FALSE.
   - Each cylinder movement has a 4 s timeout; vacuum confirmation has 1.5 s; blow-off lasts 0.5 s.
   - One vacuum retry per cycle (rise to ls_up, descend again); a second failure rises to ls_up and then raises the alarm.
   - In an alarm the down, traverse and vacuum commands are held; blow-off is switched off.
   - The alarm lamp is steady ON during the alarm and goes off after reset.
   - Reset (rising edge, estop_ok = TRUE) first rises, then traverses back to the mold side, then switches vacuum off; no count.
   - part_count is incremented only when a normal cycle completes (arm back at ls_in) and is saturated at 32767.
   - mold_close_ok = estop_ok AND ls_up AND NOT sv_down, evaluated from the final outputs of the scan.
   - Program runs in a 50 ms cyclic task.
*)
TYPE E_ArmState :
(
  ARM_IDLE,
  ARM_DESCEND,
  ARM_VAC_WAIT,
  ARM_RISE_LOAD,
  ARM_MOVE_OUT,
  ARM_RELEASE,
  ARM_MOVE_BACK,
  ARM_RETRY_RISE,
  ARM_FAIL_RISE,
  ARM_ALARM,
  ARM_RECOVER_UP,
  ARM_RECOVER_BACK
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
  state : E_ArmState := ARM_IDLE;
  statePrev : E_ArmState := ARM_IDLE;
  stateChanged : BOOL;
  moveState : BOOL;
  pickedThisOpen : BOOL := FALSE;
  retryDone : BOOL := FALSE;
  rtReset : R_TRIG;
  tmrMove : TON;
  tmrVac : TON;
  tmrBlow : TON;
END_VAR
VAR CONSTANT
  MOVE_TIMEOUT : TIME := T#4s;
  VAC_TIMEOUT : TIME := T#1500ms;
  BLOW_TIME : TIME := T#500ms;
END_VAR

(* ---- scan start: edge, change detection, timers ---- *)
rtReset(CLK := reset_pb);
stateChanged := (state <> statePrev);
statePrev := state;

moveState := (state = ARM_DESCEND) OR (state = ARM_RISE_LOAD)
          OR (state = ARM_MOVE_OUT) OR (state = ARM_MOVE_BACK)
          OR (state = ARM_RETRY_RISE) OR (state = ARM_FAIL_RISE)
          OR (state = ARM_RECOVER_UP) OR (state = ARM_RECOVER_BACK);

tmrMove(IN := moveState AND NOT stateChanged, PT := MOVE_TIMEOUT);
tmrVac(IN := (state = ARM_VAC_WAIT), PT := VAC_TIMEOUT);
tmrBlow(IN := (state = ARM_RELEASE), PT := BLOW_TIME);

(* mold opening bookkeeping: one pick per opening *)
IF NOT mold_open THEN
  pickedThisOpen := FALSE;
END_IF;

(* ---- emergency stop: alarm before the state machine ---- *)
IF (NOT estop_ok) AND (state <> ARM_ALARM) THEN
  state := ARM_ALARM;
END_IF;

(* ---- state transitions ---- *)
CASE state OF
  ARM_IDLE:
    IF auto_on AND mold_open AND (NOT pickedThisOpen) AND ls_up AND ls_in THEN
      pickedThisOpen := TRUE;
      retryDone := FALSE;
      state := ARM_DESCEND;
    END_IF;

  ARM_DESCEND:
    IF ls_down THEN
      state := ARM_VAC_WAIT;
    ELSIF tmrMove.Q THEN
      state := ARM_ALARM;
    END_IF;

  ARM_VAC_WAIT:
    IF vac_ok THEN
      state := ARM_RISE_LOAD;
    ELSIF tmrVac.Q THEN
      IF NOT retryDone THEN
        retryDone := TRUE;
        state := ARM_RETRY_RISE;
      ELSE
        state := ARM_FAIL_RISE;
      END_IF;
    END_IF;

  ARM_RISE_LOAD:
    IF ls_up THEN
      state := ARM_MOVE_OUT;
    ELSIF tmrMove.Q THEN
      state := ARM_ALARM;
    END_IF;

  ARM_MOVE_OUT:
    IF ls_out THEN
      state := ARM_RELEASE;
    ELSIF tmrMove.Q THEN
      state := ARM_ALARM;
    END_IF;

  ARM_RELEASE:
    IF tmrBlow.Q THEN
      state := ARM_MOVE_BACK;
    END_IF;

  ARM_MOVE_BACK:
    IF ls_in THEN
      IF part_count < 32767 THEN
        part_count := part_count + 1;
      END_IF;
      state := ARM_IDLE;
    ELSIF tmrMove.Q THEN
      state := ARM_ALARM;
    END_IF;

  ARM_RETRY_RISE:
    IF ls_up THEN
      state := ARM_DESCEND;
    ELSIF tmrMove.Q THEN
      state := ARM_ALARM;
    END_IF;

  ARM_FAIL_RISE:
    IF ls_up THEN
      state := ARM_ALARM;
    ELSIF tmrMove.Q THEN
      state := ARM_ALARM;
    END_IF;

  ARM_ALARM:
    IF rtReset.Q AND estop_ok THEN
      state := ARM_RECOVER_UP;
    END_IF;

  ARM_RECOVER_UP:
    IF ls_up THEN
      state := ARM_RECOVER_BACK;
    ELSIF tmrMove.Q THEN
      state := ARM_ALARM;
    END_IF;

  ARM_RECOVER_BACK:
    IF ls_in THEN
      state := ARM_IDLE;
    ELSIF tmrMove.Q THEN
      state := ARM_ALARM;
    END_IF;
END_CASE;

(* ---- outputs from the final state of this scan ---- *)
CASE state OF
  ARM_IDLE:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_vacuum := FALSE;
    sv_blow := FALSE;

  ARM_DESCEND:
    sv_down := TRUE;
    sv_out := FALSE;
    sv_vacuum := FALSE;
    sv_blow := FALSE;

  ARM_VAC_WAIT:
    sv_down := TRUE;
    sv_out := FALSE;
    sv_vacuum := TRUE;
    sv_blow := FALSE;

  ARM_RISE_LOAD:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_vacuum := TRUE;
    sv_blow := FALSE;

  ARM_MOVE_OUT:
    sv_down := FALSE;
    sv_out := TRUE;
    sv_vacuum := TRUE;
    sv_blow := FALSE;

  ARM_RELEASE:
    sv_down := FALSE;
    sv_out := TRUE;
    sv_vacuum := FALSE;
    sv_blow := TRUE;

  ARM_MOVE_BACK:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_vacuum := FALSE;
    sv_blow := FALSE;

  ARM_RETRY_RISE, ARM_FAIL_RISE:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_vacuum := FALSE;
    sv_blow := FALSE;

  ARM_ALARM:
    (* hold down / traverse / vacuum commands *)
    sv_blow := FALSE;

  ARM_RECOVER_UP:
    sv_down := FALSE;
    sv_blow := FALSE;

  ARM_RECOVER_BACK:
    sv_down := FALSE;
    sv_out := FALSE;
    sv_blow := FALSE;
END_CASE;

alarm_lamp := (state = ARM_ALARM);
mold_close_ok := estop_ok AND ls_up AND (NOT sv_down);

END_PROGRAM
