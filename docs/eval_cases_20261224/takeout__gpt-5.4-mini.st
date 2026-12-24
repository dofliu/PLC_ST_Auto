(* ASSUMPTIONS:
   - auto_on is a NO switch; TRUE means automatic mode requested.
   - mold_open is a NO mold-open complete signal; TRUE means the mold is fully open.
   - estop_ok is a NC safety input; TRUE means the E-stop circuit is healthy, FALSE means E-stop or safety circuit open.
   - reset_pb is a NO pushbutton; TRUE only while pressed.
   - ls_up, ls_down, ls_in, ls_out, vac_ok are NO sensors; TRUE means the condition/position is detected.
   - sv_down = TRUE commands the arm to move down; sv_down = FALSE commands the arm to move up.
   - sv_out = TRUE commands motion to the conveyor side; sv_out = FALSE commands motion back to the mold side.
   - sv_vacuum = TRUE energizes vacuum; sv_blow = TRUE energizes blow-off.
   - When alarm occurs, the program preserves the last motion command outputs and the vacuum state unless the documented alarm-recovery sequence changes them.
   - The alarm lamp is steady ON during alarm.
   - The task period is 50 ms; timer accuracy is limited by scan time.
*)
TYPE E_TakeoutState :
(
    E_TakeoutState_IDLE := 0,
    E_TakeoutState_DOWN := 10,
    E_TakeoutState_VAC_CHECK := 20,
    E_TakeoutState_UP_AFTER_PICK := 30,
    E_TakeoutState_OUT := 40,
    E_TakeoutState_BLOW := 50,
    E_TakeoutState_RETURN_HOME := 60,
    E_TakeoutState_RETRY_UP := 70,
    E_TakeoutState_RETRY_DOWN := 80,
    E_TakeoutState_ALARM_RETURN_UP := 90,
    E_TakeoutState_ALARM_RETURN_IN := 100,
    E_TakeoutState_ALARM := 900
);
END_TYPE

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
  state : E_TakeoutState := E_TakeoutState_IDLE;
  alarm_active : BOOL := FALSE;
  vac_retry_done : BOOL := FALSE;
  hold_vacuum_alarm : BOOL := FALSE;
  return_after_alarm : BOOL := FALSE;
  alarm_motion_hold : BOOL := FALSE;
  fault_now : BOOL := FALSE;
  rt_reset : R_TRIG;
  rt_mold_open : R_TRIG;
  tmr_vac : TON;
  tmr_move : TON;
  tmr_blow : TON;
  reset_rise : BOOL := FALSE;
  mold_open_rise : BOOL := FALSE;
  count_pulse : BOOL := FALSE;
  motion_timeout : BOOL := FALSE;
  in_motion : BOOL := FALSE;
END_VAR

rt_reset(CLK := reset_pb);
rt_mold_open(CLK := mold_open);

reset_rise := rt_reset.Q;
mold_open_rise := rt_mold_open.Q;

fault_now := NOT estop_ok;

IF fault_now THEN
    alarm_active := TRUE;
END_IF;

IF mold_open_rise THEN
    vac_retry_done := FALSE;
END_IF;

IF alarm_active THEN
    state := E_TakeoutState_ALARM;
END_IF;

in_motion := FALSE;
IF (state = E_TakeoutState_DOWN) OR (state = E_TakeoutState_UP_AFTER_PICK) OR (state = E_TakeoutState_OUT) OR (state = E_TakeoutState_RETURN_HOME) OR (state = E_TakeoutState_RETRY_UP) OR (state = E_TakeoutState_RETRY_DOWN) OR (state = E_TakeoutState_ALARM_RETURN_UP) OR (state = E_TakeoutState_ALARM_RETURN_IN) THEN
    in_motion := TRUE;
END_IF;

tmr_vac(IN := (state = E_TakeoutState_VAC_CHECK), PT := T#1s500ms);
tmr_move(IN := in_motion, PT := T#4s);
tmr_blow(IN := (state = E_TakeoutState_BLOW), PT := T#500ms);

motion_timeout := tmr_move.Q;

count_pulse := FALSE;

CASE state OF
    E_TakeoutState_IDLE:
        IF auto_on AND mold_open AND ls_up AND ls_in AND (NOT alarm_active) THEN
            state := E_TakeoutState_DOWN;
        END_IF;

    E_TakeoutState_DOWN:
        IF ls_down THEN
            state := E_TakeoutState_VAC_CHECK;
        ELSIF motion_timeout THEN
            alarm_active := TRUE;
            state := E_TakeoutState_ALARM;
        END_IF;

    E_TakeoutState_VAC_CHECK:
        IF vac_ok THEN
            state := E_TakeoutState_UP_AFTER_PICK;
        ELSIF tmr_vac.Q THEN
            IF NOT vac_retry_done THEN
                vac_retry_done := TRUE;
                state := E_TakeoutState_RETRY_UP;
            ELSE
                alarm_active := TRUE;
                hold_vacuum_alarm := FALSE;
                state := E_TakeoutState_ALARM;
            END_IF;
        END_IF;

    E_TakeoutState_UP_AFTER_PICK:
        IF ls_up THEN
            state := E_TakeoutState_OUT;
        ELSIF motion_timeout THEN
            alarm_active := TRUE;
            state := E_TakeoutState_ALARM;
        END_IF;

    E_TakeoutState_OUT:
        IF ls_out THEN
            state := E_TakeoutState_BLOW;
        ELSIF motion_timeout THEN
            alarm_active := TRUE;
            state := E_TakeoutState_ALARM;
        END_IF;

    E_TakeoutState_BLOW:
        IF tmr_blow.Q THEN
            state := E_TakeoutState_RETURN_HOME;
        END_IF;

    E_TakeoutState_RETURN_HOME:
        IF ls_in THEN
            count_pulse := TRUE;
            vac_retry_done := FALSE;
            state := E_TakeoutState_IDLE;
        ELSIF motion_timeout THEN
            alarm_active := TRUE;
            state := E_TakeoutState_ALARM;
        END_IF;

    E_TakeoutState_RETRY_UP:
        IF ls_up THEN
            state := E_TakeoutState_RETRY_DOWN;
        ELSIF motion_timeout THEN
            alarm_active := TRUE;
            state := E_TakeoutState_ALARM;
        END_IF;

    E_TakeoutState_RETRY_DOWN:
        IF ls_down THEN
            state := E_TakeoutState_VAC_CHECK;
        ELSIF motion_timeout THEN
            alarm_active := TRUE;
            state := E_TakeoutState_ALARM;
        END_IF;

    E_TakeoutState_ALARM_RETURN_UP:
        IF ls_up THEN
            state := E_TakeoutState_ALARM_RETURN_IN;
        ELSIF motion_timeout THEN
            alarm_active := TRUE;
            state := E_TakeoutState_ALARM;
        END_IF;

    E_TakeoutState_ALARM_RETURN_IN:
        IF ls_in THEN
            alarm_active := FALSE;
            hold_vacuum_alarm := FALSE;
            return_after_alarm := FALSE;
            state := E_TakeoutState_IDLE;
        ELSIF motion_timeout THEN
            alarm_active := TRUE;
            state := E_TakeoutState_ALARM;
        END_IF;

    E_TakeoutState_ALARM:
        IF reset_rise AND estop_ok THEN
            IF ls_up AND ls_in THEN
                alarm_active := FALSE;
                hold_vacuum_alarm := FALSE;
                return_after_alarm := FALSE;
                vac_retry_done := FALSE;
                state := E_TakeoutState_IDLE;
            ELSIF ls_up THEN
                alarm_active := FALSE;
                hold_vacuum_alarm := TRUE;
                return_after_alarm := TRUE;
                state := E_TakeoutState_ALARM_RETURN_IN;
            END_IF;
        END_IF;

END_CASE;

IF count_pulse THEN
    part_count := part_count + 1;
END_IF;

IF alarm_active THEN
    alarm_lamp := TRUE;
ELSE
    alarm_lamp := FALSE;
END_IF;

IF alarm_active THEN
    sv_blow := FALSE;
    IF state = E_TakeoutState_ALARM THEN
        IF hold_vacuum_alarm THEN
            sv_vacuum := TRUE;
        ELSE
            sv_vacuum := FALSE;
        END_IF;
    ELSE
        IF return_after_alarm THEN
            sv_vacuum := TRUE;
        ELSE
            sv_vacuum := TRUE;
        END_IF;
    END_IF;
ELSE
    CASE state OF
        E_TakeoutState_IDLE:
            sv_down := FALSE;
            sv_out := FALSE;
            sv_blow := FALSE;
            sv_vacuum := FALSE;

        E_TakeoutState_DOWN:
            sv_down := TRUE;
            sv_out := FALSE;
            sv_blow := FALSE;
            sv_vacuum := FALSE;

        E_TakeoutState_VAC_CHECK:
            sv_down := TRUE;
            sv_out := FALSE;
            sv_blow := FALSE;
            sv_vacuum := TRUE;

        E_TakeoutState_UP_AFTER_PICK:
            sv_down := FALSE;
            sv_out := FALSE;
            sv_blow := FALSE;
            sv_vacuum := TRUE;

        E_TakeoutState_OUT:
            sv_down := FALSE;
            sv_out := TRUE;
            sv_blow := FALSE;
            sv_vacuum := TRUE;

        E_TakeoutState_BLOW:
            sv_down := FALSE;
            sv_out := TRUE;
            sv_blow := TRUE;
            sv_vacuum := FALSE;

        E_TakeoutState_RETURN_HOME:
            sv_down := FALSE;
            sv_out := FALSE;
            sv_blow := FALSE;
            sv_vacuum := FALSE;

        E_TakeoutState_RETRY_UP:
            sv_down := FALSE;
            sv_out := FALSE;
            sv_blow := FALSE;
            sv_vacuum := FALSE;

        E_TakeoutState_RETRY_DOWN:
            sv_down := TRUE;
            sv_out := FALSE;
            sv_blow := FALSE;
            sv_vacuum := FALSE;

        E_TakeoutState_ALARM_RETURN_UP:
            sv_down := FALSE;
            sv_out := FALSE;
            sv_blow := FALSE;
            sv_vacuum := TRUE;

        E_TakeoutState_ALARM_RETURN_IN:
            sv_down := FALSE;
            sv_out := FALSE;
            sv_blow := FALSE;
            sv_vacuum := TRUE;

        E_TakeoutState_ALARM:
            sv_down := sv_down;
            sv_out := sv_out;
            sv_blow := FALSE;
            sv_vacuum := sv_vacuum;

    END_CASE;
END_IF;

IF alarm_active THEN
    IF state = E_TakeoutState_ALARM THEN
        IF hold_vacuum_alarm THEN
            sv_vacuum := TRUE;
        END_IF;
    END_IF;
END_IF;

mold_close_ok := estop_ok AND ls_up AND (NOT sv_down) AND (NOT alarm_active);

END_PROGRAM
