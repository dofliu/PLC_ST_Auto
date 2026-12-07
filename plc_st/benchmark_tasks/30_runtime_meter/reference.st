PROGRAM RuntimeMeter
VAR_INPUT
  running : BOOL;
  svc_ack : BOOL;
  svc_interval : DINT;
END_VAR
VAR_OUTPUT
  run_h : DINT;
  svc_due : BOOL;
  svc_left : DINT;
END_VAR
VAR RETAIN
  total_s : DINT := 0;
  svc_s : DINT := 0;
  starts : DINT := 0;
END_VAR
VAR
  run_t : TON;        (* 只用 ET 量測運轉時間 *)
  last_et : TIME;     (* 上一週期的 ET *)
  frac : TIME;        (* 未滿 1 秒的累計 *)
  run_edge : R_TRIG;
  ack_edge : R_TRIG;
END_VAR

run_edge(CLK := running);
IF run_edge.Q THEN
  starts := starts + 1;
END_IF;

run_t(IN := running, PT := T#1m);
IF running THEN
  frac := frac + (run_t.ET - last_et);
  last_et := run_t.ET;
  IF run_t.Q THEN
    (* ET 到 PT 會停住:同一週期重新起算,避免長時間運轉漏算 *)
    run_t(IN := FALSE);
    run_t(IN := TRUE, PT := T#1m);
    last_et := T#0s;
  END_IF;
ELSE
  last_et := T#0s;   (* frac 保留,下次運轉接續 *)
END_IF;
WHILE frac >= T#1s DO
  frac := frac - T#1s;
  total_s := total_s + 1;
  svc_s := svc_s + 1;
END_WHILE;

ack_edge(CLK := svc_ack);
IF ack_edge.Q THEN
  svc_s := 0;
END_IF;

run_h := total_s / 3600;
svc_due := svc_interval > 0 AND svc_s >= svc_interval;
svc_left := MAX(svc_interval - svc_s, 0);
END_PROGRAM
