PROGRAM CompressorLeadLag
VAR_INPUT
  enable : BOOL;
  pressure : INT;
  fault1 : BOOL;
  fault2 : BOOL;
END_VAR
VAR_OUTPUT
  c1 : BOOL;
  c2 : BOOL;
  lead : INT := 1;
  alarm : BOOL;
END_VAR
VAR
  lead_run : BOOL;
  lag_run : BOOL;
END_VAR

(* 主機故障時由健康的一台接手 *)
IF lead = 1 AND fault1 AND NOT fault2 THEN
  lead := 2;
ELSIF lead = 2 AND fault2 AND NOT fault1 THEN
  lead := 1;
END_IF;

IF NOT enable OR pressure >= 700 THEN
  IF lead_run THEN
    lead_run := FALSE;
    IF lead = 1 AND NOT fault2 THEN
      lead := 2;
    ELSIF lead = 2 AND NOT fault1 THEN
      lead := 1;
    END_IF;
  END_IF;
ELSIF pressure <= 600 THEN
  lead_run := TRUE;
END_IF;

IF NOT enable OR NOT lead_run OR pressure >= 650 THEN
  lag_run := FALSE;
ELSIF pressure <= 550 THEN
  lag_run := TRUE;
END_IF;

c1 := ((lead = 1 AND lead_run) OR (lead = 2 AND lag_run)) AND NOT fault1;
c2 := ((lead = 2 AND lead_run) OR (lead = 1 AND lag_run)) AND NOT fault2;
alarm := fault1 AND fault2;
END_PROGRAM
