PROGRAM StackLight
VAR_INPUT
  running : BOOL;
  warning : BOOL;
  fault : BOOL;
  ack : BOOL;
END_VAR
VAR_OUTPUT
  green : BOOL;
  yellow : BOOL;
  red : BOOL;
  buzzer : BOOL;
END_VAR
VAR
  fault_trig : R_TRIG;
  unacked : BOOL;
  buzz : BOOL;
  silence_t : TON;   (* 10 秒自動靜音 *)
  half : TON;        (* 閃爍半週期 0.5 s *)
  flash : BOOL;
END_VAR

fault_trig(CLK := fault);
IF fault_trig.Q THEN
  unacked := TRUE;
  buzz := TRUE;
END_IF;
IF ack OR NOT fault THEN
  unacked := FALSE;
  buzz := FALSE;
END_IF;
silence_t(IN := buzz, PT := T#10s);
IF silence_t.Q THEN
  buzz := FALSE;
END_IF;

half(IN := NOT half.Q, PT := T#500ms);
IF half.Q THEN
  flash := NOT flash;
  half(IN := FALSE);
END_IF;

green := FALSE;
yellow := FALSE;
red := FALSE;
IF fault THEN
  red := flash OR NOT unacked;
ELSIF warning THEN
  yellow := flash;
ELSIF running THEN
  green := TRUE;
ELSE
  yellow := TRUE;
END_IF;
buzzer := buzz;
END_PROGRAM
