(* ASSUMPTIONS:
   - CO 濃度計為 4–20 mA 變送器,經類比輸入模組轉成 co_raw(INT):0…27648 對應 0…300 ppm;co_raw 為 -32768 代表斷線。
   - 感測器故障判定:co_raw < -1000 或 co_raw > 28000。-1000…0 的值視為 0 ppm。
   - auto_mode 為自動模式選擇開關(NO),TRUE = 自動;斷線時 FALSE(視為手動,風機需求 0)。
   - fire_ok 為火警受信總機常閉接點,TRUE = 沒有火警;FALSE = 火警或斷線(斷線時視為火警,故障安全)。
   - reset_pb 為復歸按鈕(NO),TRUE = 按下;斷線時 FALSE。復歸以 reset_pb 的上升緣判定,操作員須在 fire_ok 已恢復為 TRUE 之後才按下復歸(火警期間按下不會解除)。
   - 風機馬達保護接點 fanN_ok 為常閉接點,TRUE = 未跳脫;FALSE = 跳脫或斷線(故障安全),該風機立即停止並略過。
   - fanN 為接觸器輸出,TRUE = 運轉指令;接觸器回授未接入本程式。
   - 任兩台風機啟動間隔至少 5 秒:啟動後 gap_busy 鎖住 5 秒(TON),計時結束後先保留一個掃描週期才允許下一台啟動,確保計時器已確實重置;每個掃描週期最多啟動一台。
   - 風機 1 → 2 → 3 順序選用;需求減少時由編號大的風機先停止。
   - 停止為即時動作,不考慮風機減速或停止後的再啟動冷卻時間。
   - 感測器故障時 co_ppm = 0.0,因此 co_alarm 會熄滅;故障期間自動需求固定 2 台,濃度回差狀態保留故障前的值。
   - 火警時需求固定 3 台,不論 auto_mode 為何。
   - 程式於 100 ms 循環任務中執行,計時器 PT 以此週期為基準。
*)
PROGRAM TunnelVent
VAR_OUTPUT
  sensor_fault : BOOL; (* CO 濃度計故障 *)
  co_ppm : REAL; (* CO 濃度 ppm *)
END_VAR
VAR
  co_raw AT %IW96 : INT; (* CO 濃度計原始值(4-20 mA = 0–300 ppm) [斷線=-32768] *)
  auto_mode AT %I0.0 : BOOL; (* 自動模式選擇開關 [NO; TRUE=自動; 斷線=FALSE] *)
  fire_ok AT %I0.1 : BOOL; (* 火警受信總機接點 [NC; TRUE=沒有火警; 斷線=FALSE; 安全=backup] *)
  reset_pb AT %I0.2 : BOOL; (* 復歸按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  fan1_ok AT %I0.3 : BOOL; (* 風機 1 馬達保護 [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  fan2_ok AT %I0.4 : BOOL; (* 風機 2 馬達保護 [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  fan3_ok AT %I0.5 : BOOL; (* 風機 3 馬達保護 [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  fan1 AT %Q0.0 : BOOL; (* 風機 1 接觸器 *)
  fan2 AT %Q0.1 : BOOL; (* 風機 2 接觸器 *)
  fan3 AT %Q0.2 : BOOL; (* 風機 3 接觸器 *)
  co_alarm AT %Q0.3 : BOOL; (* CO 過高警報 *)
  fault_lamp AT %Q0.4 : BOOL; (* 設備故障燈 *)
  fire_mode AT %Q0.5 : BOOL; (* 火警排煙模式燈 *)
END_VAR
VAR
  fire_active : BOOL := FALSE;
  r_trig_reset : R_TRIG;
  demand_hys : INT := 0; (* 自動模式濃度回差狀態 0..3 *)
  demand : INT := 0;     (* 目前需求台數 *)
  tCO : TON;             (* CO >= 150 ppm 連續 10 秒 *)
  tGap : TON;            (* 啟動間隔 5 秒 *)
  gap_busy : BOOL := FALSE;
  gap_release : BOOL := FALSE;
  start_done : BOOL := FALSE;
  okA : ARRAY[1..3] OF BOOL;
  runA : ARRAY[1..3] OF BOOL;
  wantA : ARRAY[1..3] OF BOOL;
  cmdA : ARRAY[1..3] OF BOOL;
  cnt : INT := 0;
  i : INT := 1;
END_VAR

(* 1. CO 換算與感測器故障判定 *)
IF co_raw < -1000 OR co_raw > 28000 THEN
  sensor_fault := TRUE;
  co_ppm := 0.0;
ELSE
  sensor_fault := FALSE;
  IF co_raw < 0 THEN
    co_ppm := 0.0;
  ELSE
    co_ppm := INT_TO_REAL(co_raw) * 300.0 / 27648.0;
  END_IF;
END_IF;

(* 2. 自動模式需求台數(含回差),感測器正常時更新 *)
IF NOT sensor_fault THEN
  IF co_ppm >= 150.0 THEN
    demand_hys := 3;
  ELSIF demand_hys = 3 AND co_ppm >= 140.0 THEN
    demand_hys := 3;
  ELSIF co_ppm >= 100.0 THEN
    demand_hys := 2;
  ELSIF demand_hys >= 2 AND co_ppm >= 90.0 THEN
    demand_hys := 2;
  ELSIF co_ppm >= 50.0 THEN
    demand_hys := 1;
  ELSIF demand_hys >= 1 AND co_ppm >= 40.0 THEN
    demand_hys := 1;
  ELSE
    demand_hys := 0;
  END_IF;
END_IF;

(* 3. 火警鎖定與復歸 *)
IF NOT fire_ok THEN
  fire_active := TRUE;
END_IF;
r_trig_reset(CLK := reset_pb);
IF fire_ok AND r_trig_reset.Q THEN
  fire_active := FALSE;
END_IF;

(* 4. 總需求台數 *)
IF fire_active THEN
  demand := 3;
ELSIF NOT auto_mode THEN
  demand := 0;
ELSIF sensor_fault THEN
  demand := 2;
ELSE
  demand := demand_hys;
END_IF;

(* 5. CO 過高警報: >=150 ppm 連續 10 秒點亮,低於 140 ppm 熄滅 *)
tCO(IN := co_ppm >= 150.0, PT := T#10S);
co_alarm := (co_alarm OR tCO.Q) AND NOT (co_ppm < 140.0);

(* 6. 風機選用與啟停 *)
okA[1] := fan1_ok;
okA[2] := fan2_ok;
okA[3] := fan3_ok;
runA[1] := fan1;
runA[2] := fan2;
runA[3] := fan3;

(* 啟動間隔計時: gap_busy 為 TRUE 期間計時;計時結束後解除,
   並保留一個掃描週期(gap_release)讓 tGap 的 IN 先確實落下而重置,
   避免 Q 殘留導致下一台被立即啟動 *)
tGap(IN := gap_busy, PT := T#5S);
gap_release := tGap.Q;
IF gap_release THEN
  gap_busy := FALSE;
END_IF;

(* 依序選取前 demand 台可用風機(馬達保護跳脫者略過) *)
cnt := 0;
FOR i := 1 TO 3 DO
  wantA[i] := okA[i] AND (cnt < demand);
  IF wantA[i] THEN
    cnt := cnt + 1;
  END_IF;
END_FOR;

(* 不需要或不可用者立即停止;每掃描最多啟動一台,且需間隔 5 秒 *)
start_done := FALSE;
FOR i := 1 TO 3 DO
  cmdA[i] := runA[i] AND wantA[i];
  IF wantA[i] AND NOT runA[i] AND NOT gap_busy AND NOT gap_release AND NOT start_done THEN
    cmdA[i] := TRUE;
    start_done := TRUE;
    gap_busy := TRUE;
  END_IF;
END_FOR;

fan1 := cmdA[1];
fan2 := cmdA[2];
fan3 := cmdA[3];

(* 7. 故障燈與火警排煙燈 *)
fault_lamp := sensor_fault OR NOT fan1_ok OR NOT fan2_ok OR NOT fan3_ok;
fire_mode := fire_active;
END_PROGRAM
