PROGRAM AlarmAck
VAR_INPUT
  alm1 : BOOL;
  alm2 : BOOL;
  ack : BOOL;
  lamp_test : BOOL;
END_VAR
VAR_OUTPUT
  horn : BOOL;
  lamp : BOOL;
  unacked1 : BOOL;
  unacked2 : BOOL;
END_VAR
VAR
  e1 : R_TRIG;
  e2 : R_TRIG;
  half : TON;       (* 閃爍半週期 0.5 s *)
  flash : BOOL;
END_VAR

e1(CLK := alm1);
e2(CLK := alm2);
IF e1.Q THEN unacked1 := TRUE; END_IF;
IF e2.Q THEN unacked2 := TRUE; END_IF;
IF ack THEN
  unacked1 := FALSE;
  unacked2 := FALSE;
END_IF;

horn := unacked1 OR unacked2;

half(IN := NOT half.Q, PT := T#500ms);
IF half.Q THEN
  flash := NOT flash;
  half(IN := FALSE);
END_IF;

IF lamp_test THEN
  lamp := TRUE;
ELSIF unacked1 OR unacked2 THEN
  lamp := flash;
ELSE
  lamp := alm1 OR alm2;
END_IF;
END_PROGRAM
