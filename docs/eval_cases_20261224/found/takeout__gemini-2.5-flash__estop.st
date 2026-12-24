(* ASSUMPTIONS:
   - auto_on: NO push switch / selector, TRUE = automatic mode selected.
   - mold_open: NO sensor / signal from injection machine, TRUE = mold fully open.
   - estop_ok: NC safety chain, FALSE = E-stop pressed or line power lost (fail-safe).
   - reset_pb: NO push button, TRUE = reset pressed.
   - ls_up, ls_down, ls_in, ls_out: NO proximity sensors, TRUE = actuator detected at position.
   - vac_ok: NO vacuum switch, TRUE = vacuum pressure confirmed.
   - sv_down: TRUE = solenoid energized (arm moves down), FALSE = de-energized (arm moves up).
   - sv_out: TRUE = solenoid energized (arm moves to conveyor), FALSE = de-energized (arm moves to mold).
   - sv_vacuum: TRUE = vacuum ON, FALSE = vacuum OFF.
   - sv_blow: TRUE = blow ON, FALSE = blow OFF.
   - alarm_lamp: TRUE = lamp ON / flashing, FALSE = OFF.
   - mold_close_ok: TRUE = safe for mold to close, FALSE = interlock active.
*)

TYPE E_TakeOutState :
(
  ST_IDLE := 0,
  ST_DOWN_TO_GRAB := 10,
  ST_WAIT_VACUUM := 20,
  ST_RETRY_DOWN := 25,
  ST_RETRY_WAIT_VAC := 28,
  ST_UP_TO_CLEAR := 30,
  ST_MOVE_TO_CONV := 40,
  ST_BLOW_PARTS := 50,
  ST_MOVE_BACK := 60,
  ST_RECOVERY_UP := 70,
  ST_RECOVERY_MOVE_BACK := 75,
  ST_ALARM := 999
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
  ls_out : BOOL; (* 輸送帶側位置 [NO; TRUE=輸送帶側; 斷線=FALSE] *)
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
  state : E_TakeOutState := E_TakeOutState#ST_IDLE;
  alarm_active : BOOL := FALSE;
  retry_done : BOOL := FALSE;
  molded_taken_this_open : BOOL := FALSE;

  sv_down_cmd : BOOL := FALSE;
  sv_out_cmd : BOOL := FALSE;
  sv_vacuum_cmd : BOOL := FALSE;
  sv_blow_cmd : BOOL := FALSE;

  rt_reset : R_TRIG;
  rt_mold_open : R_TRIG;
  tmr_step : TON;
  tmr_vac : TON;
  tmr_blow : TON;
  tmr_blink : TON;
  blink : BOOL := FALSE;
  
  chk_estop : BOOL := FALSE;
  time_out_active : BOOL := FALSE;
  active_step_timeout : TIME := T#4S;
  
  latched_sv_down : BOOL := FALSE;
  latched_sv_out : BOOL := FALSE;
  latched_sv_vac : BOOL := FALSE;
  latched_sv_blow : BOOL := FALSE;
  
  latched_ls_up : BOOL := FALSE;
  latched_ls_down : BOOL := FALSE;
  latched_ls_in : BOOL := FALSE;
  latched_ls_out : BOOL := FALSE;
  latched_vac_ok : BOOL := FALSE;
END_VAR

(* --- Edge triggers and timers called unconditionally --- *)
rt_reset(CLK := reset_pb);
rt_mold_open(CLK := mold_open);

tmr_step(IN := time_out_active, PT := active_step_timeout);
tmr_vac(IN := (state = E_TakeOutState#ST_WAIT_VACUUM) OR (state = E_TakeOutState#ST_RETRY_WAIT_VAC), PT := T#1500ms);
tmr_blow(IN := (state = E_TakeOutState#ST_BLOW_PARTS), PT := T#500ms);
tmr_blink(IN := NOT tmr_blink.Q, PT := T#500ms);

IF tmr_blink.Q THEN
    blink := NOT blink;
END_IF;

(* --- Safety and Fault Check --- *)
chk_estop := NOT estop_ok;

IF chk_estop AND NOT alarm_active THEN
    alarm_active := TRUE;
    latched_sv_down := sv_down_cmd;
    latched_sv_out := sv_out_cmd;
    latched_sv_vac := sv_vacuum_cmd;
    latched_sv_blow := sv_blow_cmd;
    latched_ls_up := ls_up;
    latched_ls_down := ls_down;
    latched_ls_in := ls_in;
    latched_ls_out := ls_out;
    latched_vac_ok := vac_ok;
    state := E_TakeOutState#ST_ALARM;
END_IF;

(* Mold open edge detection to reset once-per-mold flag *)
IF rt_mold_open.Q THEN
    molded_taken_this_open := FALSE;
END_IF;

(* --- Main State Machine --- *)
CASE state OF
    E_TakeOutState#ST_IDLE:
        sv_down_cmd := FALSE;
        sv_out_cmd := FALSE;
        sv_vacuum_cmd := FALSE;
        sv_blow_cmd := FALSE;
        time_out_active := FALSE;
        retry_done := FALSE;

        IF alarm_active THEN
            state := E_TakeOutState#ST_ALARM;
        ELSIF auto_on AND mold_open AND NOT molded_taken_this_open AND ls_up AND ls_in THEN
            molded_taken_this_open := TRUE;
            state := E_TakeOutState#ST_DOWN_TO_GRAB;
        END_IF;

    E_TakeOutState#ST_DOWN_TO_GRAB:
        sv_down_cmd := TRUE;
        sv_out_cmd := FALSE;
        sv_vacuum_cmd := FALSE;
        sv_blow_cmd := FALSE;
        active_step_timeout := T#4S;
        time_out_active := TRUE;

        IF alarm_active THEN
            state := E_TakeOutState#ST_ALARM;
        ELSIF ls_down THEN
            time_out_active := FALSE;
            state := E_TakeOutState#ST_WAIT_VACUUM;
        ELSIF tmr_step.Q THEN
            time_out_active := FALSE;
            alarm_active := TRUE;
            latched_sv_down := sv_down_cmd;
            latched_sv_out := sv_out_cmd;
            latched_sv_vac := sv_vacuum_cmd;
            latched_sv_blow := sv_blow_cmd;
            latched_ls_up := ls_up;
            latched_ls_down := ls_down;
            latched_ls_in := ls_in;
            latched_ls_out := ls_out;
            latched_vac_ok := vac_ok;
            state := E_TakeOutState#ST_ALARM;
        END_IF;

    E_TakeOutState#ST_WAIT_VACUUM:
        sv_down_cmd := TRUE;
        sv_out_cmd := FALSE;
        sv_vacuum_cmd := TRUE;
        sv_blow_cmd := FALSE;
        time_out_active := FALSE;

        IF alarm_active THEN
            state := E_TakeOutState#ST_ALARM;
        ELSIF vac_ok THEN
            state := E_TakeOutState#ST_UP_TO_CLEAR;
        ELSIF tmr_vac.Q THEN
            IF NOT retry_done THEN
                retry_done := TRUE;
                sv_vacuum_cmd := FALSE;
                sv_down_cmd := FALSE;
                state := E_TakeOutState#ST_RETRY_DOWN;
            ELSE
                alarm_active := TRUE;
                latched_sv_down := FALSE;
                latched_sv_out := sv_out_cmd;
                latched_sv_vac := FALSE;
                latched_sv_blow := sv_blow_cmd;
                latched_ls_up := TRUE;
                latched_ls_down := ls_down;
                latched_ls_in := ls_in;
                latched_ls_out := ls_out;
                latched_vac_ok := vac_ok;
                state := E_TakeOutState#ST_ALARM;
            END_IF;
        END_IF;

    E_TakeOutState#ST_RETRY_DOWN:
        sv_down_cmd := FALSE;
        sv_out_cmd := FALSE;
        sv_vacuum_cmd := FALSE;
        sv_blow_cmd := FALSE;
        active_step_timeout := T#4S;
        time_out_active := TRUE;

        IF alarm_active THEN
            state := E_TakeOutState#ST_ALARM;
        ELSIF ls_up THEN
            time_out_active := FALSE;
            sv_down_cmd := TRUE;
            sv_vacuum_cmd := TRUE;
            active_step_timeout := T#4S;
            time_out_active := TRUE;
            state := E_TakeOutState#ST_RETRY_WAIT_VAC;
        ELSIF tmr_step.Q THEN
            time_out_active := FALSE;
            alarm_active := TRUE;
            latched_sv_down := sv_down_cmd;
            latched_sv_out := sv_out_cmd;
            latched_sv_vac := sv_vacuum_cmd;
            latched_sv_blow := sv_blow_cmd;
            latched_ls_up := ls_up;
            latched_ls_down := ls_down;
            latched_ls_in := ls_in;
            latched_ls_out := ls_out;
            latched_vac_ok := vac_ok;
            state := E_TakeOutState#ST_ALARM;
        END_IF;

    E_TakeOutState#ST_RETRY_WAIT_VAC:
        sv_down_cmd := TRUE;
        sv_out_cmd := FALSE;
        sv_vacuum_cmd := TRUE;
        sv_blow_cmd := FALSE;
        time_out_active := FALSE;

        IF alarm_active THEN
            state := E_TakeOutState#ST_ALARM;
        ELSIF vac_ok AND ls_down THEN
            state := E_TakeOutState#ST_UP_TO_CLEAR;
        ELSIF tmr_vac.Q THEN
            alarm_active := TRUE;
            latched_sv_down := FALSE;
            latched_sv_out := sv_out_cmd;
            latched_sv_vac := FALSE;
            latched_sv_blow := sv_blow_cmd;
            latched_ls_up := TRUE;
            latched_ls_down := ls_down;
            latched_ls_in := ls_in;
            latched_ls_out := ls_out;
            latched_vac_ok := vac_ok;
            state := E_TakeOutState#ST_ALARM;
        END_IF;

    E_TakeOutState#ST_UP_TO_CLEAR:
        sv_down_cmd := FALSE;
        sv_out_cmd := FALSE;
        sv_vacuum_cmd := TRUE;
        sv_blow_cmd := FALSE;
        active_step_timeout := T#4S;
        time_out_active := TRUE;

        IF alarm_active THEN
            state := E_TakeOutState#ST_ALARM;
        ELSIF ls_up THEN
            time_out_active := FALSE;
            state := E_TakeOutState#ST_MOVE_TO_CONV;
        ELSIF tmr_step.Q THEN
            time_out_active := FALSE;
            alarm_active := TRUE;
            latched_sv_down := sv_down_cmd;
            latched_sv_out := sv_out_cmd;
            latched_sv_vac := sv_vacuum_cmd;
            latched_sv_blow := sv_blow_cmd;
            latched_ls_up := ls_up;
            latched_ls_down := ls_down;
            latched_ls_in := ls_in;
            latched_ls_out := ls_out;
            latched_vac_ok := vac_ok;
            state := E_TakeOutState#ST_ALARM;
        END_IF;

    E_TakeOutState#ST_MOVE_TO_CONV:
        sv_down_cmd := FALSE;
        sv_out_cmd := TRUE;
        sv_vacuum_cmd := TRUE;
        sv_blow_cmd := FALSE;
        active_step_timeout := T#4S;
        time_out_active := TRUE;

        IF alarm_active THEN
            state := E_TakeOutState#ST_ALARM;
        ELSIF ls_out THEN
            time_out_active := FALSE;
            state := E_TakeOutState#ST_BLOW_PARTS;
        ELSIF tmr_step.Q THEN
            time_out_active := FALSE;
            alarm_active := TRUE;
            latched_sv_down := sv_down_cmd;
            latched_sv_out := sv_out_cmd;
            latched_sv_vac := sv_vacuum_cmd;
            latched_sv_blow := sv_blow_cmd;
            latched_ls_up := ls_up;
            latched_ls_down := ls_down;
            latched_ls_in := ls_in;
            latched_ls_out := ls_out;
            latched_vac_ok := vac_ok;
            state := E_TakeOutState#ST_ALARM;
        END_IF;

    E_TakeOutState#ST_BLOW_PARTS:
        sv_down_cmd := FALSE;
        sv_out_cmd := TRUE;
        sv_vacuum_cmd := FALSE;
        sv_blow_cmd := TRUE;
        time_out_active := FALSE;

        IF alarm_active THEN
            state := E_TakeOutState#ST_ALARM;
        ELSIF tmr_blow.Q THEN
            part_count := part_count + 1;
            state := E_TakeOutState#ST_MOVE_BACK;
        END_IF;

    E_TakeOutState#ST_MOVE_BACK:
        sv_down_cmd := FALSE;
        sv_out_cmd := FALSE;
        sv_vacuum_cmd := FALSE;
        sv_blow_cmd := FALSE;
        active_step_timeout := T#4S;
        time_out_active := TRUE;

        IF alarm_active THEN
            state := E_TakeOutState#ST_ALARM;
        ELSIF ls_in THEN
            time_out_active := FALSE;
            state := E_TakeOutState#ST_IDLE;
        ELSIF tmr_step.Q THEN
            time_out_active := FALSE;
            alarm_active := TRUE;
            latched_sv_down := sv_down_cmd;
            latched_sv_out := sv_out_cmd;
            latched_sv_vac := sv_vacuum_cmd;
            latched_sv_blow := sv_blow_cmd;
            latched_ls_up := ls_up;
            latched_ls_down := ls_down;
            latched_ls_in := ls_in;
            latched_ls_out := ls_out;
            latched_vac_ok := vac_ok;
            state := E_TakeOutState#ST_ALARM;
        END_IF;

    E_TakeOutState#ST_RECOVERY_UP:
        sv_down_cmd := FALSE;
        sv_out_cmd := FALSE;
        sv_vacuum_cmd := TRUE;
        sv_blow_cmd := FALSE;
        active_step_timeout := T#4S;
        time_out_active := TRUE;

        IF ls_up THEN
            time_out_active := FALSE;
            state := E_TakeOutState#ST_RECOVERY_MOVE_BACK;
        ELSIF tmr_step.Q THEN
            time_out_active := FALSE;
        END_IF;

    E_TakeOutState#ST_RECOVERY_MOVE_BACK:
        sv_down_cmd := FALSE;
        sv_out_cmd := FALSE;
        sv_vacuum_cmd := TRUE;
        sv_blow_cmd := FALSE;
        active_step_timeout := T#4S;
        time_out_active := TRUE;

        IF ls_in THEN
            time_out_active := FALSE;
            sv_vacuum_cmd := FALSE;
            state := E_TakeOutState#ST_IDLE;
        ELSIF tmr_step.Q THEN
            time_out_active := FALSE;
        END_IF;

    E_TakeOutState#ST_ALARM:
        time_out_active := FALSE;
        sv_down_cmd := latched_sv_down;
        sv_out_cmd := latched_sv_out;
        sv_vacuum_cmd := latched_sv_vac;
        sv_blow_cmd := latched_sv_blow;

        IF rt_reset.Q AND estop_ok THEN
            alarm_active := FALSE;
            latched_sv_down := FALSE;
            latched_sv_out := FALSE;
            latched_sv_vac := FALSE;
            latched_sv_blow := FALSE;
            state := E_TakeOutState#ST_RECOVERY_UP;
        END_IF;
END_CASE;

(* --- Output Assignments --- *)
sv_down := sv_down_cmd;
sv_out := sv_out_cmd;
sv_vacuum := sv_vacuum_cmd;
sv_blow := sv_blow_cmd;
alarm_lamp := alarm_active;

(* Mold close interlock: only allowed when arm is at upper limit and no down command is active *)
mold_close_ok := ls_up AND NOT sv_down_cmd;

END_PROGRAM
