PROGRAM FwdRevInterlock
VAR_INPUT
  fwd_btn : BOOL;
  rev_btn : BOOL;
  stop : BOOL;
END_VAR
VAR_OUTPUT
  fwd : BOOL;
  rev : BOOL;
  wait_lamp : BOOL;
END_VAR
VAR
  coast : TOF;   (* 停止後 2 s 減速等待 *)
END_VAR

coast(IN := fwd OR rev, PT := T#2s);
wait_lamp := coast.Q AND NOT fwd AND NOT rev;

IF stop THEN
  fwd := FALSE;
  rev := FALSE;
ELSIF NOT fwd AND NOT rev AND NOT wait_lamp THEN
  (* 靜止且已過等待時間:只接受單一方向指令 *)
  IF fwd_btn AND NOT rev_btn THEN
    fwd := TRUE;
  ELSIF rev_btn AND NOT fwd_btn THEN
    rev := TRUE;
  END_IF;
END_IF;
END_PROGRAM
