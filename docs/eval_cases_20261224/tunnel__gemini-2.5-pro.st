(* ASSUMPTIONS:
   - auto_mode: NO switch, TRUE = automatic mode, FALSE = manual / stop mode.
   - fire_ok: NC contact from fire control panel, TRUE = normal (no fire), FALSE = fire detected or wire break.
   - reset_pb: NO momentary push button, TRUE = pressed, FALSE = released.
   - fan1_ok, fan2_ok, fan3_ok: NC motor protection / thermal overload contacts, TRUE = healthy, FALSE = tripped / fault.
   - fan1, fan2, fan3: Digital outputs to motor contactors, TRUE = run command.
   - co_raw: 4-20 mA analog input on %IW96, 0..27648 maps to 0.0..300.0 ppm; < -1000 or > 28000 indicates sensor fault.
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

  fire_latched : BOOL := FALSE;
  auto_co_demand : INT := 0;
  target_demand : INT := 0;
  assigned_count : INT := 0;
  des1 : BOOL := FALSE;
  des2 : BOOL := FALSE;
  des3 : BOOL := FALSE;

  stagger_active : BOOL := FALSE;
  stagger_ready : BOOL := TRUE;
  ton_stagger : TON;
  ton_co_alarm : TON;
END_VAR

(* 1. CO 濃度換算與故障檢測 *)
IF (co_raw < -1000) OR (co_raw > 28000) THEN
  sensor_fault := TRUE;
  co_ppm := 0.0;
ELSE
  sensor_fault := FALSE;
  co_ppm := INT_TO_REAL(co_raw) * (300.0 / 27648.0);
  IF co_ppm < 0.0 THEN
    co_ppm := 0.0;
  ELSIF co_ppm > 300.0 THEN
    co_ppm := 300.0;
  END_IF;
END_IF;

(* 2. 火警保持與復歸邏輯 *)
IF NOT fire_ok THEN
  fire_latched := TRUE;
ELSIF fire_latched AND fire_ok AND reset_pb THEN
  fire_latched := FALSE;
END_IF;
fire_mode := fire_latched;

(* 3. 自動模式 CO 需求台數計算 (含 10 ppm 回差及感測器故障固定 2 台) *)
IF auto_mode THEN
  IF sensor_fault THEN
    auto_co_demand := 2;
  ELSE
    CASE auto_co_demand OF
      0:
        IF co_ppm >= 150.0 THEN
          auto_co_demand := 3;
        ELSIF co_ppm >= 100.0 THEN
          auto_co_demand := 2;
        ELSIF co_ppm >= 50.0 THEN
          auto_co_demand := 1;
        END_IF;
      1:
        IF co_ppm >= 150.0 THEN
          auto_co_demand := 3;
        ELSIF co_ppm >= 100.0 THEN
          auto_co_demand := 2;
        ELSIF co_ppm < 40.0 THEN
          auto_co_demand := 0;
        END_IF;
      2:
        IF co_ppm >= 150.0 THEN
          auto_co_demand := 3;
        ELSIF co_ppm < 40.0 THEN
          auto_co_demand := 0;
        ELSIF co_ppm < 90.0 THEN
          auto_co_demand := 1;
        END_IF;
      3:
        IF co_ppm < 40.0 THEN
          auto_co_demand := 0;
        ELSIF co_ppm < 90.0 THEN
          auto_co_demand := 1;
        ELSIF co_ppm < 140.0 THEN
          auto_co_demand := 2;
        END_IF;
      ELSE
        auto_co_demand := 0;
    END_CASE;
  END_IF;
ELSE
  auto_co_demand := 0;
END_IF;

(* 4. 總需求台數決定 *)
IF fire_latched THEN
  target_demand := 3;
ELSIF auto_mode THEN
  target_demand := auto_co_demand;
ELSE
  target_demand := 0;
END_IF;

(* 5. 風機依序指派 (fan1 -> fan2 -> fan3, 跳過保護跳脫者) *)
des1 := FALSE;
des2 := FALSE;
des3 := FALSE;
assigned_count := 0;

IF fan1_ok AND (assigned_count < target_demand) THEN
  des1 := TRUE;
  assigned_count := assigned_count + 1;
END_IF;

IF fan2_ok AND (assigned_count < target_demand) THEN
  des2 := TRUE;
  assigned_count := assigned_count + 1;
END_IF;

IF fan3_ok AND (assigned_count < target_demand) THEN
  des3 := TRUE;
  assigned_count := assigned_count + 1;
END_IF;

(* 6. 需求減少或跳脫時立即停止多餘風機 (編號大者先停) *)
IF NOT des3 THEN
  fan3 := FALSE;
END_IF;

IF NOT des2 THEN
  fan2 := FALSE;
END_IF;

IF NOT des1 THEN
  fan1 := FALSE;
END_IF;

(* 7. 定時器常態呼叫 *)
ton_stagger(IN := stagger_active, PT := T#5s);
IF ton_stagger.Q THEN
  stagger_active := FALSE;
ELSIF NOT stagger_active THEN
  stagger_ready := TRUE;
END_IF;

ton_co_alarm(IN := (co_ppm >= 150.0) AND NOT sensor_fault, PT := T#10s);
IF ton_co_alarm.Q THEN
  co_alarm := TRUE;
ELSIF co_ppm < 140.0 THEN
  co_alarm := FALSE;
END_IF;

(* 8. 順序啟動風機 (至少間隔 5 秒, 同一掃描週期最多啟動 1 台) *)
IF stagger_ready THEN
  IF des1 AND NOT fan1 THEN
    fan1 := TRUE;
    stagger_active := TRUE;
    stagger_ready := FALSE;
  ELSIF des2 AND NOT fan2 THEN
    fan2 := TRUE;
    stagger_active := TRUE;
    stagger_ready := FALSE;
  ELSIF des3 AND NOT fan3 THEN
    fan3 := TRUE;
    stagger_active := TRUE;
    stagger_ready := FALSE;
  END_IF;
END_IF;

(* 9. 故障指示燈 *)
fault_lamp := sensor_fault OR NOT fan1_ok OR NOT fan2_ok OR NOT fan3_ok;

END_PROGRAM
