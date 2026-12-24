(* ASSUMPTIONS:
   - auto_on: NO push button / switch, TRUE = auto mode selected, FALSE = manual / stop after current cycle.
   - mold_open: NO sensor / signal, TRUE = mold is fully open, FALSE = mold closed or opening.
   - estop_ok: NC safety circuit, FALSE = E-stop pressed or power lost (fail-safe), TRUE = safe.
   - reset_pb: NO push button, TRUE = reset pressed, FALSE = released.
   - ls_up, ls_down, ls_in, ls_out, vac_ok: NO sensors, TRUE = detected, FALSE = not detected (fail-safe).
   - sv_down: TRUE = descend actuator command, FALSE = ascend command.
   - sv_out: TRUE = move to conveyor side, FALSE = move to mold side.
   - sv_vacuum: TRUE = vacuum ON, FALSE = vacuum OFF.
   - sv_blow: TRUE = blow ON, FALSE = blow OFF.
   - alarm_lamp: TRUE = lamp ON / blinking.
   - mold_close_ok: TRUE = safe to close mold, FALSE = interlocked.
*)

TYPE E_TakeOutState : (
    STATE_IDLE := 0,
    STATE_DESCEND := 10,
    STATE_VACUUM_WAIT := 20,
    STATE_ASCEND_TO_OUT := 30,
    STATE_MOVE_TO_CONV := 40,
    STATE_BLOW_WAIT := 50,
    STATE_MOVE_TO_MOLD := 60,
    STATE_RETRY_DESCEND := 70,
    STATE_RETRY_VAC_WAIT := 80,
    STATE_RETRY_ASCEND := 90,
    STATE_RETRY_FINAL_ASCEND := 95,
    STATE_RECOVERY_ASCEND := 100,
    STATE_RECOVERY_MOVE_MOLD := 110,
    STATE_ALARM := 999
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
    state : E_TakeOutState := E_TakeOutState.STATE_IDLE;
    prev_state : E_TakeOutState := E_TakeOutState.STATE_IDLE;
    
    rt_reset : R_TRIG;
    
    tmr_step : TON;
    tmr_vac : TON;
    tmr_blow : TON;
    tmr_blink : TON;
    
    alarm_active : BOOL := FALSE;
    blink : BOOL := FALSE;
    
    latched_sv_down : BOOL := FALSE;
    latched_sv_out : BOOL := FALSE;
    latched_sv_vacuum : BOOL := FALSE;
    
    mold_already_picked : BOOL := FALSE;
    ft_mold_open : F_TRIG;
    
    runtime_sv_down : BOOL := FALSE;
    runtime_sv_out : BOOL := FALSE;
    runtime_sv_vacuum : BOOL := FALSE;
    runtime_sv_blow : BOOL := FALSE;
    runtime_alarm_lamp : BOOL := FALSE;
    runtime_mold_close_ok : BOOL := FALSE;
END_VAR

(* Edge detectors *)
rt_reset(CLK := reset_pb);

(* Timers called unconditionally *)
tmr_step(IN := (state = E_TakeOutState.STATE_DESCEND) OR 
               (state = E_TakeOutState.STATE_ASCEND_TO_OUT) OR 
               (state = E_TakeOutState.STATE_MOVE_TO_CONV) OR 
               (state = E_TakeOutState.STATE_MOVE_TO_MOLD) OR
               (state = E_TakeOutState.STATE_RETRY_DESCEND) OR
               (state = E_TakeOutState.STATE_RETRY_ASCEND) OR
               (state = E_TakeOutState.STATE_RETRY_FINAL_ASCEND) OR
               (state = E_TakeOutState.STATE_RECOVERY_ASCEND) OR
               (state = E_TakeOutState.STATE_RECOVERY_MOVE_MOLD), 
         PT := T#4S);

tmr_vac(IN := (state = E_TakeOutState.STATE_VACUUM_WAIT) OR 
              (state = E_TakeOutState.STATE_RETRY_VAC_WAIT), 
        PT := T#1500MS);

tmr_blow(IN := (state = E_TakeOutState.STATE_BLOW_WAIT), 
         PT := T#500MS);

tmr_blink(IN := NOT tmr_blink.Q, PT := T#500MS);

(* Blink generator *)
IF tmr_blink.Q THEN
    blink := NOT blink;
END_IF;

(* Mold open edge detection to reset pick status per mold cycle *)
ft_mold_open(CLK := mold_open);
IF ft_mold_open.Q THEN
    mold_already_picked := FALSE;
END_IF;

(* Safety and Alarm triggering *)
IF NOT estop_ok THEN
    IF state <> E_TakeOutState.STATE_ALARM THEN
        prev_state := state;
        latched_sv_down := runtime_sv_down;
        latched_sv_out := runtime_sv_out;
        latched_sv_vacuum := runtime_sv_vacuum;
        state := E_TakeOutState.STATE_ALARM;
    END_IF;
    alarm_active := TRUE;
ELSIF alarm_active AND rt_reset.Q THEN
    (* Clear alarm, go to recovery sequence *)
    alarm_active := FALSE;
    state := E_TakeOutState.STATE_RECOVERY_ASCEND;
END_IF;

(* Main State Machine *)
CASE state OF
    E_TakeOutState.STATE_IDLE:
        runtime_sv_down := FALSE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := FALSE;
        runtime_sv_blow := FALSE;
        
        IF auto_on AND mold_open AND ls_up AND ls_in AND NOT mold_already_picked THEN
            state := E_TakeOutState.STATE_DESCEND;
        END_IF;

    E_TakeOutState.STATE_DESCEND:
        runtime_sv_down := TRUE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := FALSE;
        runtime_sv_blow := FALSE;
        
        IF ls_down THEN
            state := E_TakeOutState.STATE_VACUUM_WAIT;
        ELSIF tmr_step.Q THEN
            prev_state := state;
            latched_sv_down := runtime_sv_down;
            latched_sv_out := runtime_sv_out;
            latched_sv_vacuum := runtime_sv_vacuum;
            alarm_active := TRUE;
            state := E_TakeOutState.STATE_ALARM;
        END_IF;

    E_TakeOutState.STATE_VACUUM_WAIT:
        runtime_sv_down := TRUE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := TRUE;
        runtime_sv_blow := FALSE;
        
        IF vac_ok THEN
            state := E_TakeOutState.STATE_ASCEND_TO_OUT;
        ELSIF tmr_vac.Q THEN
            (* Vacuum fail: turn off vacuum, ascend, then retry once *)
            runtime_sv_vacuum := FALSE;
            state := E_TakeOutState.STATE_RETRY_ASCEND;
        END_IF;

    E_TakeOutState.STATE_ASCEND_TO_OUT:
        runtime_sv_down := FALSE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := TRUE;
        runtime_sv_blow := FALSE;
        
        IF ls_up THEN
            state := E_TakeOutState.STATE_MOVE_TO_CONV;
        ELSIF tmr_step.Q THEN
            prev_state := state;
            latched_sv_down := runtime_sv_down;
            latched_sv_out := runtime_sv_out;
            latched_sv_vacuum := runtime_sv_vacuum;
            alarm_active := TRUE;
            state := E_TakeOutState.STATE_ALARM;
        END_IF;

    E_TakeOutState.STATE_MOVE_TO_CONV:
        runtime_sv_down := FALSE;
        runtime_sv_out := TRUE;
        runtime_sv_vacuum := TRUE;
        runtime_sv_blow := FALSE;
        
        IF ls_out THEN
            state := E_TakeOutState.STATE_BLOW_WAIT;
        ELSIF tmr_step.Q THEN
            prev_state := state;
            latched_sv_down := runtime_sv_down;
            latched_sv_out := runtime_sv_out;
            latched_sv_vacuum := runtime_sv_vacuum;
            alarm_active := TRUE;
            state := E_TakeOutState.STATE_ALARM;
        END_IF;

    E_TakeOutState.STATE_BLOW_WAIT:
        runtime_sv_down := FALSE;
        runtime_sv_out := TRUE;
        runtime_sv_vacuum := FALSE;
        runtime_sv_blow := TRUE;
        
        IF tmr_blow.Q THEN
            runtime_sv_blow := FALSE;
            state := E_TakeOutState.STATE_MOVE_TO_MOLD;
        END_IF;

    E_TakeOutState.STATE_MOVE_TO_MOLD:
        runtime_sv_down := FALSE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := FALSE;
        runtime_sv_blow := FALSE;
        
        IF ls_in THEN
            part_count := part_count + 1;
            mold_already_picked := TRUE;
            
            IF auto_on THEN
                state := E_TakeOutState.STATE_IDLE;
            ELSE
                state := E_TakeOutState.STATE_IDLE;
            END_IF;
        ELSIF tmr_step.Q THEN
            prev_state := state;
            latched_sv_down := runtime_sv_down;
            latched_sv_out := runtime_sv_out;
            latched_sv_vacuum := runtime_sv_vacuum;
            alarm_active := TRUE;
            state := E_TakeOutState.STATE_ALARM;
        END_IF;

    E_TakeOutState.STATE_RETRY_ASCEND:
        runtime_sv_down := FALSE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := FALSE;
        runtime_sv_blow := FALSE;
        
        IF ls_up THEN
            state := E_TakeOutState.STATE_RETRY_DESCEND;
        ELSIF tmr_step.Q THEN
            prev_state := state;
            latched_sv_down := runtime_sv_down;
            latched_sv_out := runtime_sv_out;
            latched_sv_vacuum := runtime_sv_vacuum;
            alarm_active := TRUE;
            state := E_TakeOutState.STATE_ALARM;
        END_IF;

    E_TakeOutState.STATE_RETRY_DESCEND:
        runtime_sv_down := TRUE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := FALSE;
        runtime_sv_blow := FALSE;
        
        IF ls_down THEN
            state := E_TakeOutState.STATE_RETRY_VAC_WAIT;
        ELSIF tmr_step.Q THEN
            prev_state := state;
            latched_sv_down := runtime_sv_down;
            latched_sv_out := runtime_sv_out;
            latched_sv_vacuum := runtime_sv_vacuum;
            alarm_active := TRUE;
            state := E_TakeOutState.STATE_ALARM;
        END_IF;

    E_TakeOutState.STATE_RETRY_VAC_WAIT:
        runtime_sv_down := TRUE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := TRUE;
        runtime_sv_blow := FALSE;
        
        IF vac_ok THEN
            state := E_TakeOutState.STATE_ASCEND_TO_OUT;
        ELSIF tmr_vac.Q THEN
            (* Retry still failed -> alarm, ascend to upper first *)
            runtime_sv_vacuum := FALSE;
            state := E_TakeOutState.STATE_RETRY_FINAL_ASCEND;
        END_IF;

    E_TakeOutState.STATE_RETRY_FINAL_ASCEND:
        runtime_sv_down := FALSE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := FALSE;
        runtime_sv_blow := FALSE;
        
        IF ls_up THEN
            latched_sv_down := runtime_sv_down;
            latched_sv_out := runtime_sv_out;
            latched_sv_vacuum := runtime_sv_vacuum;
            alarm_active := TRUE;
            state := E_TakeOutState.STATE_ALARM;
        ELSIF tmr_step.Q THEN
            prev_state := state;
            latched_sv_down := runtime_sv_down;
            latched_sv_out := runtime_sv_out;
            latched_sv_vacuum := runtime_sv_vacuum;
            alarm_active := TRUE;
            state := E_TakeOutState.STATE_ALARM;
        END_IF;

    E_TakeOutState.STATE_RECOVERY_ASCEND:
        runtime_sv_down := FALSE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := latched_sv_vacuum;
        runtime_sv_blow := FALSE;
        
        IF ls_up THEN
            state := E_TakeOutState.STATE_RECOVERY_MOVE_MOLD;
        ELSIF tmr_step.Q THEN
            state := E_TakeOutState.STATE_ALARM;
        END_IF;

    E_TakeOutState.STATE_RECOVERY_MOVE_MOLD:
        runtime_sv_down := FALSE;
        runtime_sv_out := FALSE;
        runtime_sv_vacuum := latched_sv_vacuum;
        runtime_sv_blow := FALSE;
        
        IF ls_in THEN
            runtime_sv_vacuum := FALSE;
            state := E_TakeOutState.STATE_IDLE;
        ELSIF tmr_step.Q THEN
            state := E_TakeOutState.STATE_ALARM;
        END_IF;

    E_TakeOutState.STATE_ALARM:
        runtime_sv_down := latched_sv_down;
        runtime_sv_out := latched_sv_out;
        runtime_sv_vacuum := latched_sv_vacuum;
        runtime_sv_blow := FALSE;
        
        (* Stay in alarm until reset_pb is pressed (handled above) *)

END_CASE;

(* Final Outputs assignment *)
sv_down := runtime_sv_down;
sv_out := runtime_sv_out;
sv_vacuum := runtime_sv_vacuum;
sv_blow := runtime_sv_blow;
alarm_lamp := alarm_active AND blink;

(* Interlock: mold_close_ok is TRUE only when arm is at ls_up and no descend command *)
mold_close_ok := ls_up AND NOT sv_down;

END_PROGRAM
