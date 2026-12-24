(* ASSUMPTIONS:
   - auto_on、mold_open、reset_pb、ls_up、ls_down、ls_in、ls_out、vac_ok 均為常開(NO)訊號，TRUE 表示條件成立/按下/到位/檢出，斷線為 FALSE。
   - estop_ok 為常閉(NC)安全迴路，TRUE 表示急停未動作且回路正常，FALSE 表示急停或斷線；本程式僅做備援聯鎖，不取代安全回路。
   - 氣缸為單動控制：sv_down=TRUE 下降、FALSE 上升；sv_out=TRUE 橫移到輸送帶側、FALSE 回模具側；輸出維持即保持該方向指令。
   - ls_up/ls_down 為上下端到位回授，ls_in/ls_out 為橫移兩端到位回授；TRUE 表示到位。
   - vac_ok 為真空吸著確認，TRUE 表示已吸住；sv_vacuum=TRUE 抽真空，sv_blow=TRUE 吹氣脫料。
   - 吹氣放料時真空關閉且吹氣持續 0.5 s；吹氣結束後關閉吹氣。
   - 每個氣缸動作逾時 4 s 係自該動作命令開始起算；程式以目前動作狀態對應計時。
   - 真空失敗第一次時依文件先關真空、上升到上限後再下降重試一次；第二次仍失敗則警報，且先上升到上限才停。
   - 一般警報時停在當下位置：下降與橫移命令維持警報發生當下狀態；真空維持當時狀態；不自行移動。
   - 按復歸且 estop_ok 已恢復 TRUE 後，依「先上升、再橫移回模具側、到位後才關真空」順序回待機位置，該過程不計數。
   - mold_open=TRUE 表示模具全開；每次開模只允許取一次，取出完成後需等模具先關閉(訊號 FALSE)再下一次開啟才可再取。
   - 若切到自動時模具已開且本次開模尚未取過，只要手臂在待機位置即取本次。
*)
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
VAR CONSTANT
    stIdle : INT := 0;
    stWaitMoldClose : INT := 10;
    stLowering : INT := 20;
    stWaitVacuum : INT := 30;
    stRisingAfterPick : INT := 40;
    stMoveOut : INT := 50;
    stBlowOff : INT := 60;
    stReturnIn : INT := 70;
    stRetryRise : INT := 80;
    stRetryLower : INT := 90;
    stResetRise : INT := 100;
    stResetReturnIn : INT := 110;
    stAlarmHold : INT := 120;
    cVacTimeout : TIME := T#1500ms;
    cBlowTime : TIME := T#500ms;
    cMoveTimeout : TIME := T#4s;
END_VAR
VAR
    state : INT := 0;
    cycle_taken_this_open : BOOL := FALSE;
    retry_used : BOOL := FALSE;
    alarm_active : BOOL := FALSE;
    final_vacuum_fail : BOOL := FALSE;

    alarm_hold_down : BOOL := FALSE;
    alarm_hold_out : BOOL := FALSE;
    alarm_hold_vacuum : BOOL := FALSE;

    cmd_down : BOOL := FALSE;
    cmd_out : BOOL := FALSE;
    cmd_vacuum : BOOL := FALSE;
    cmd_blow : BOOL := FALSE;

    next_down : BOOL := FALSE;
    next_out : BOOL := FALSE;
    next_vacuum : BOOL := FALSE;
    next_blow : BOOL := FALSE;

    req_alarm_motion_timeout : BOOL := FALSE;
    req_alarm_vacuum_fail_final : BOOL := FALSE;
    reset_accepted : BOOL := FALSE;

    rtResetPb : R_TRIG;
    tmrVacuum : TON;
    tmrBlow : TON;
    tmrMove : TON;
END_VAR

rtResetPb(CLK := reset_pb);
tmrVacuum(IN := state = stWaitVacuum, PT := cVacTimeout);
tmrBlow(IN := state = stBlowOff, PT := cBlowTime);
tmrMove(
    IN := (state = stLowering) OR
          (state = stRisingAfterPick) OR
          (state = stMoveOut) OR
          (state = stReturnIn) OR
          (state = stRetryRise) OR
          (state = stRetryLower) OR
          (state = stResetRise) OR
          (state = stResetReturnIn),
    PT := cMoveTimeout
);

reset_accepted := rtResetPb.Q AND estop_ok;

IF NOT mold_open THEN
    cycle_taken_this_open := FALSE;
END_IF;

req_alarm_motion_timeout := FALSE;
req_alarm_vacuum_fail_final := FALSE;

next_down := FALSE;
next_out := FALSE;
next_vacuum := FALSE;
next_blow := FALSE;

CASE state OF
    0:
        retry_used := FALSE;
        final_vacuum_fail := FALSE;
        IF estop_ok AND (NOT alarm_active) AND auto_on AND mold_open AND (NOT cycle_taken_this_open) AND ls_up AND ls_in THEN
            state := stLowering;
        END_IF;

    10:
        IF NOT mold_open THEN
            state := stIdle;
        END_IF;

    20:
        next_down := TRUE;
        IF ls_down THEN
            state := stWaitVacuum;
        END_IF;

    30:
        next_down := TRUE;
        next_vacuum := TRUE;
        IF vac_ok THEN
            state := stRisingAfterPick;
        ELSIF tmrVacuum.Q THEN
            IF NOT retry_used THEN
                retry_used := TRUE;
                state := stRetryRise;
            ELSE
                final_vacuum_fail := TRUE;
                alarm_active := TRUE;
                state := stResetRise;
            END_IF;
        END_IF;

    40:
        next_vacuum := TRUE;
        IF ls_up THEN
            state := stMoveOut;
        END_IF;

    50:
        next_out := TRUE;
        next_vacuum := TRUE;
        IF ls_out THEN
            state := stBlowOff;
        ELSIF tmrMove.Q THEN
            req_alarm_motion_timeout := TRUE;
        END_IF;

    60:
        next_out := TRUE;
        next_blow := TRUE;
        IF tmrBlow.Q THEN
            state := stReturnIn;
        END_IF;

    70:
        IF ls_in THEN
            IF part_count < 32767 THEN
                part_count := part_count + 1;
            END_IF;
            cycle_taken_this_open := TRUE;
            retry_used := FALSE;
            final_vacuum_fail := FALSE;
            IF auto_on THEN
                state := stWaitMoldClose;
            ELSE
                state := stIdle;
            END_IF;
        ELSIF tmrMove.Q THEN
            req_alarm_motion_timeout := TRUE;
        END_IF;

    80:
        IF ls_up THEN
            state := stRetryLower;
        ELSIF tmrMove.Q THEN
            req_alarm_motion_timeout := TRUE;
        END_IF;

    90:
        next_down := TRUE;
        IF ls_down THEN
            state := stWaitVacuum;
        ELSIF tmrMove.Q THEN
            req_alarm_motion_timeout := TRUE;
        END_IF;

    100:
        next_vacuum := alarm_hold_vacuum;
        IF final_vacuum_fail THEN
            IF ls_up THEN
                state := stAlarmHold;
            ELSIF tmrMove.Q THEN
                req_alarm_motion_timeout := TRUE;
            END_IF;
        ELSE
            IF ls_up THEN
                state := stResetReturnIn;
            ELSIF tmrMove.Q THEN
                req_alarm_motion_timeout := TRUE;
            END_IF;
        END_IF;

    110:
        next_vacuum := alarm_hold_vacuum;
        IF ls_in THEN
            alarm_active := FALSE;
            alarm_hold_down := FALSE;
            alarm_hold_out := FALSE;
            alarm_hold_vacuum := FALSE;
            retry_used := FALSE;
            final_vacuum_fail := FALSE;
            state := stIdle;
        ELSIF tmrMove.Q THEN
            req_alarm_motion_timeout := TRUE;
        END_IF;

    120:
        next_down := alarm_hold_down;
        next_out := alarm_hold_out;
        next_vacuum := alarm_hold_vacuum;
        IF reset_accepted THEN
            alarm_active := FALSE;
            state := stResetRise;
        END_IF;

    ELSE
        state := stIdle;
END_CASE;

IF req_alarm_motion_timeout THEN
    alarm_active := TRUE;
    alarm_hold_down := next_down;
    alarm_hold_out := next_out;
    alarm_hold_vacuum := next_vacuum;
    state := stAlarmHold;
END_IF;

IF NOT estop_ok THEN
    alarm_active := TRUE;
    final_vacuum_fail := FALSE;
    alarm_hold_down := next_down;
    alarm_hold_out := next_out;
    alarm_hold_vacuum := next_vacuum;
    state := stAlarmHold;
END_IF;

cmd_down := next_down;
cmd_out := next_out;
cmd_vacuum := next_vacuum;
cmd_blow := next_blow;

IF state = stAlarmHold THEN
    cmd_down := alarm_hold_down;
    cmd_out := alarm_hold_out;
    cmd_vacuum := alarm_hold_vacuum;
    cmd_blow := FALSE;
END_IF;

IF state = stResetRise THEN
    cmd_down := FALSE;
    cmd_out := FALSE;
    cmd_vacuum := alarm_hold_vacuum;
    cmd_blow := FALSE;
END_IF;

IF state = stResetReturnIn THEN
    cmd_down := FALSE;
    cmd_out := FALSE;
    cmd_vacuum := alarm_hold_vacuum;
    cmd_blow := FALSE;
END_IF;

sv_down := cmd_down;
sv_out := cmd_out;
sv_vacuum := cmd_vacuum;
sv_blow := cmd_blow;

mold_close_ok := estop_ok AND (NOT alarm_active) AND ls_up AND (NOT sv_down);
alarm_lamp := alarm_active;
END_PROGRAM
