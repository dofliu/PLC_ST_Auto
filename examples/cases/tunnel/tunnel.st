(* 公路隧道通風:三台噴流風機依 CO 濃度分段啟動,火警時全部啟動(自行撰寫的示範案例)。
   ASSUMPTIONS:
   - fire_ok、fanN_ok 為常閉接點,斷線 = 火警 / 跳脫
   - 本程式不是安全等級控制;火警排煙的認證功能由消防系統負責 *)
PROGRAM TunnelVent
VAR_INPUT
  co_raw AT %IW96 : INT;
  auto_mode AT %I0.0 : BOOL;
  fire_ok AT %I0.1 : BOOL;
  reset_pb AT %I0.2 : BOOL;
  fan1_ok AT %I0.3 : BOOL;
  fan2_ok AT %I0.4 : BOOL;
  fan3_ok AT %I0.5 : BOOL;
END_VAR
VAR_OUTPUT
  fan1 AT %Q0.0 : BOOL;
  fan2 AT %Q0.1 : BOOL;
  fan3 AT %Q0.2 : BOOL;
  co_alarm AT %Q0.3 : BOOL;
  fault_lamp AT %Q0.4 : BOOL;
  fire_mode AT %Q0.5 : BOOL;
  sensor_fault : BOOL;
  co_ppm : REAL;
END_VAR
VAR
  stage : INT;                    (* 依濃度的台數(含回差) *)
  demand : INT;
  count : INT;
  i : INT;
  ok : ARRAY[1..3] OF BOOL;
  run : ARRAY[1..3] OF BOOL;
  want : BOOL;
  started : BOOL;                 (* 這個週期有風機啟動 *)
  tStagger : TOF;                 (* 啟動後 5 秒內 Q = TRUE:不可再啟動 *)
  tAlarm : TON;
END_VAR

sensor_fault := co_raw < -1000 OR co_raw > 28000;
IF sensor_fault THEN
  co_ppm := 0.0;
ELSE
  co_ppm := INT_TO_REAL(co_raw) * 300.0 / 27648.0;
END_IF;

(* 升:50 / 100 / 150;降:40 / 90 / 140 *)
IF co_ppm >= 150.0 THEN
  stage := 3;
ELSIF co_ppm >= 140.0 THEN
  stage := MAX(stage, 2);
ELSIF co_ppm >= 100.0 THEN
  stage := 2;
ELSIF co_ppm >= 90.0 THEN
  stage := LIMIT(1, stage, 2);
ELSIF co_ppm >= 50.0 THEN
  stage := 1;
ELSIF co_ppm >= 40.0 THEN
  stage := LIMIT(0, stage, 1);
ELSE
  stage := 0;
END_IF;

IF NOT fire_ok THEN
  fire_mode := TRUE;
ELSIF reset_pb THEN
  fire_mode := FALSE;
END_IF;

IF fire_mode THEN
  demand := 3;
ELSIF NOT auto_mode THEN
  demand := 0;
ELSIF sensor_fault THEN
  demand := 2;
ELSE
  demand := stage;
END_IF;

ok[1] := fan1_ok;
ok[2] := fan2_ok;
ok[3] := fan3_ok;
count := 0;
started := FALSE;
FOR i := 1 TO 3 DO
  want := ok[i] AND count < demand;
  IF want THEN
    count := count + 1;
    IF NOT run[i] AND NOT tStagger.Q AND NOT started THEN
      run[i] := TRUE;
      started := TRUE;
    END_IF;
  ELSE
    run[i] := FALSE;
  END_IF;
END_FOR;
tStagger(IN := started, PT := T#5s);
fan1 := run[1];
fan2 := run[2];
fan3 := run[3];

tAlarm(IN := co_ppm >= 150.0, PT := T#10s);
IF tAlarm.Q THEN
  co_alarm := TRUE;
ELSIF co_ppm < 140.0 THEN
  co_alarm := FALSE;
END_IF;
fault_lamp := sensor_fault OR NOT fan1_ok OR NOT fan2_ok OR NOT fan3_ok;
END_PROGRAM
