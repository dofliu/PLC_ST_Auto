(* ASSUMPTIONS:
   - auto_on, mold_open, reset_pb are NO contacts: TRUE = switch on / mold fully open / button pressed. A broken wire reads FALSE (no auto start, no reset).
   - estop_ok is an NC emergency-stop loop: TRUE = not pressed and loop intact. FALSE (pressed, wire break, or power-up before the loop is closed) raises the alarm. Reset is accepted only while estop_ok = TRUE.
   - The emergency-stop hardware circuit cuts the solenoid valve power independently. This program only holds commands during alarm, as SOP-IM-07 section 5 requires.
   - ls_up, ls_down, ls_in, ls_out are NO position sensors (PNP, TRUE = detected). A broken sensor reads FALSE, which blocks the cycle start and the mold-close permission (fail-safe).
   - vac_ok is a NO vacuum switch (TRUE = part held). It is checked only during the 1.5 s confirmation window, not monitored after confirmation (not specified in SOP).
   - Each single-acting cylinder move (down, up, out, back, recovery) must reach its end sensor within 4 s. Vacuum confirmation within 1.5 s after vacuum ON. Blow 0.5 s after vacuum OFF.
   - Timers start one scan (50 ms) after the state is entered, so timing tolerance is one scan.
   - Cycle starts only from standby (ls_up AND ls_in) with auto_on, mold_open, estop_ok and no previous pick since the mold last closed.
   - mold_close_ok is TRUE only when estop_ok AND ls_up AND no down command, as SOP-IM-07 section 6 states. It is not restricted to IDLE, so it is also TRUE while the arm is at the upper limit during the horizontal move.
   - After a fault, the pick flag stays set, so no new pick starts until the mold closes and reopens. Recovery does not count a part.
   - part_count is incremented once, on arrival at ls_in in ST_MOVE_IN after the blow, and only when the cycle flag pickDone is set by a started pick. The flag is cleared by the count or by the alarm, so a recovery return never counts.
   - Second vacuum failure: the arm rises to ls_up with vacuum OFF, then stops in ALARM.
   - In ALARM the down, out and vacuum commands are held at their current values. The blow command is turned OFF.
   - Power-up starts in IDLE with the RETAIN counter kept. If estop_ok is FALSE at power-up, the program enters ALARM and needs reset.
   - Scan time is 50 ms.
   - Change in this revision: the blow-complete flag cycleBlowed is set in ST_BLOW and the count happens in ST_MOVE_IN when ls_in is seen and the pick is still pending (pickDone). Scenario-relevant fix: pickDone is no longer cleared by the BLOW or MOVE_OUT path, and the count no longer depends on the MOVE_IN first-scan timing.
*)

TYPE
  E_TakeState : (
    ST_IDLE,          (* 0  standby *)
    ST_MOVE_DOWN,     (* 1  arm down to lower limit *)
    ST_VAC_ON,        (* 2  vacuum on, wait vac_ok within 1.5 s *)
    ST_RISE_RETRY,    (* 3  vacuum failed: vacuum off, rise to upper limit *)
    ST_MOVE_UP,       (* 4  rise after successful pick *)
    ST_MOVE_OUT,      (* 5  horizontal move to conveyor side *)
    ST_BLOW,          (* 6  vacuum off, blow 0.5 s *)
    ST_MOVE_IN,       (* 7  horizontal move back to mold side, count *)
    ST_ALARM,         (* 8  alarm, commands held *)
    ST_RECOVER_UP,    (* 9  after reset: rise to upper limit *)
    ST_RECOVER_IN     (* 10 after reset: move back to mold side, then vacuum off *)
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
  state : E_TakeState := ST_IDLE;
  statePrev : E_TakeState := ST_IDLE;
  stateChanged : BOOL := FALSE;
  moving : BOOL := FALSE;
  faultNow : BOOL := FALSE;
  cmdDown : BOOL := FALSE;
  cmdOut : BOOL := FALSE;
  cmdVac : BOOL := FALSE;
  cmdBlow : BOOL := FALSE;
  taken : BOOL := FALSE;
  retried : BOOL := FALSE;
  pickDone : BOOL := FALSE;     (* a pick cycle started and not yet counted *)
  cycleBlowed : BOOL := FALSE;  (* blow finished in this pick, arm returning *)
  rtReset : R_TRIG;
  tMove : TON;
  tVac : TON;
  tBlow : TON;
END_VAR

(* ---- scan preamble: edges, timers, fault detection (outside CASE) ---- *)
rtReset(CLK := reset_pb);

stateChanged := state <> statePrev;
statePrev := state;

moving := (state = ST_MOVE_DOWN) OR (state = ST_MOVE_UP) OR (state = ST_RISE_RETRY)
          OR (state = ST_MOVE_OUT) OR (state = ST_MOVE_IN)
          OR (state = ST_RECOVER_UP) OR (state = ST_RECOVER_IN);

tMove(IN := moving AND NOT stateChanged, PT := T#4s);
tVac(IN := (state = ST_VAC_ON) AND NOT stateChanged, PT := T#1500ms);
tBlow(IN := (state = ST_BLOW) AND NOT stateChanged, PT := T#500ms);

(* Estop open or cylinder move timeout: go to ALARM before the CASE *)
faultNow := (NOT estop_ok) OR (moving AND tMove.Q);
IF faultNow THEN
    state := ST_ALARM;
END_IF;

(* Mold closed: allow the next pick after the mold opens again *)
IF NOT mold_open THEN
    taken := FALSE;
END_IF;

(* ---- sequence ---- *)
CASE state OF
    ST_IDLE:
        cmdDown := FALSE;
        cmdOut := FALSE;
        cmdVac := FALSE;
        cmdBlow := FALSE;
        cycleBlowed := FALSE;
        IF auto_on AND mold_open AND NOT taken AND ls_up AND ls_in AND estop_ok THEN
            taken := TRUE;
            retried := FALSE;
            pickDone := TRUE;
            state := ST_MOVE_DOWN;
        END_IF;

    ST_MOVE_DOWN:
        cmdDown := TRUE;
        IF ls_down THEN
            state := ST_VAC_ON;
        END_IF;

    ST_VAC_ON:
        cmdDown := TRUE;
        cmdVac := TRUE;
        IF vac_ok THEN
            state := ST_MOVE_UP;
        ELSIF tVac.Q THEN
            state := ST_RISE_RETRY;
        END_IF;

    ST_RISE_RETRY:
        cmdDown := FALSE;
        cmdVac := FALSE;
        IF ls_up THEN
            IF retried THEN
                state := ST_ALARM;
            ELSE
                retried := TRUE;
                state := ST_MOVE_DOWN;
            END_IF;
        END_IF;

    ST_MOVE_UP:
        cmdDown := FALSE;
        cmdVac := TRUE;
        IF ls_up THEN
            state := ST_MOVE_OUT;
        END_IF;

    ST_MOVE_OUT:
        cmdOut := TRUE;
        cmdVac := TRUE;
        IF ls_out THEN
            state := ST_BLOW;
        END_IF;

    ST_BLOW:
        cmdOut := TRUE;
        cmdVac := FALSE;
        cmdBlow := TRUE;
        IF tBlow.Q THEN
            cycleBlowed := TRUE;
            state := ST_MOVE_IN;
        END_IF;

    ST_MOVE_IN:
        (* return to mold side after blow; count once on arrival at ls_in *)
        cmdBlow := FALSE;
        cmdOut := FALSE;
        IF ls_in AND cycleBlowed THEN
            IF pickDone THEN
                part_count := part_count + 1;
                pickDone := FALSE;
            END_IF;
            cycleBlowed := FALSE;
            state := ST_IDLE;
        END_IF;

    ST_ALARM:
        (* down, out and vacuum commands are held; blow is turned off *)
        cmdBlow := FALSE;
        (* a fault during a pick is not counted; recovery never counts *)
        pickDone := FALSE;
        cycleBlowed := FALSE;
        IF rtReset.Q AND estop_ok THEN
            state := ST_RECOVER_UP;
        END_IF;

    ST_RECOVER_UP:
        (* rise first, vacuum held *)
        cmdDown := FALSE;
        cmdBlow := FALSE;
        IF ls_up THEN
            state := ST_RECOVER_IN;
        END_IF;

    ST_RECOVER_IN:
        (* move back to mold side; vacuum off only when in standby position; not counted *)
        cmdDown := FALSE;
        cmdOut := FALSE;
        cmdBlow := FALSE;
        IF ls_in THEN
            cmdVac := FALSE;
            state := ST_IDLE;
        END_IF;
END_CASE;

(* ---- outputs ---- *)
sv_down := cmdDown;
sv_out := cmdOut;
sv_vacuum := cmdVac;
sv_blow := cmdBlow;
mold_close_ok := estop_ok AND ls_up AND NOT cmdDown;
alarm_lamp := (state = ST_ALARM);
END_PROGRAM
