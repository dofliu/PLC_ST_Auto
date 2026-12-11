(* 升降夾取站:放煞車 → 下降到底 → 夾取 → 上升到頂 → 鎖煞車(E7 設備回授模型範例)。
   警報復歸時若不在上極限,先回原點(HOME:放煞車上升到頂再鎖煞車)。
   每一步都要等現場回授(煞車放開確認、上下極限、夾爪夾緊),回授逾時進入 ALARM 並記錄是哪一步逾時。
   情境 `brake_lift.scenario.json` 以 4 條設備回授規則模擬現場(煞車 0.5 s、行程 3 s、夾爪 0.4 s),
   不必手寫數十個輸入事件;另以步驟停用規則模擬「煞車放不開」「夾爪感測器斷線」等故障。
   計時器在 CASE 分支外每週期呼叫(U12);狀態改變時看門狗 IN 為 FALSE 一個週期而重新計時。
   非安全等級控制邏輯:垂直軸防墜(煞車)與急停必須由安全煞車控制 / 安全繼電器實作,
   I_EStopOk 與這裡的煞車互鎖只算功能層備援。 *)
TYPE E_Lift : (IDLE := 0, RELEASE := 10, DOWN := 20, GRIP := 30, UP := 40, ENGAGE := 50, HOME := 60, ALARM := 900); END_TYPE

PROGRAM brake_lift
VAR_INPUT
  I_Start : BOOL;          (* 啟動(上升緣) *)
  I_Reset : BOOL;          (* 警報復歸 *)
  I_EStopOk : BOOL;        (* 安全迴路正常 = TRUE;預設 FALSE,斷線即停 *)
  I_BrakeReleased : BOOL;  (* 煞車放開確認 *)
  I_AtBottom : BOOL;       (* 下極限 *)
  I_AtTop : BOOL;          (* 上極限 *)
  I_Gripped : BOOL;        (* 夾爪夾緊確認 *)
END_VAR
VAR_OUTPUT
  Q_BrakeRelease : BOOL;   (* 放開煞車 *)
  Q_MotorDown : BOOL;      (* 馬達下降 *)
  Q_MotorUp : BOOL;        (* 馬達上升 *)
  Q_Grip : BOOL;           (* 夾爪夾緊 *)
  Q_Alarm : BOOL;          (* 警報燈 *)
END_VAR
VAR
  st : E_Lift;
  stLast : E_Lift;
  alarmAt : E_Lift;        (* 在哪一步逾時 / 急停 *)
  nDone : UDINT;           (* 完成次數(工件送到上極限才計) *)
  carrying : BOOL;         (* 夾著工件 *)
  rStart : R_TRIG;
  tWd : TON;               (* 回授看門狗 *)
  tmo : TIME;
END_VAR

rStart(CLK := I_Start);

(* 每一步等待回授的逾時時間 *)
IF st = E_Lift#RELEASE OR st = E_Lift#ENGAGE THEN
  tmo := T#2s;
ELSIF st = E_Lift#DOWN OR st = E_Lift#UP OR st = E_Lift#HOME THEN
  tmo := T#5s;
ELSIF st = E_Lift#GRIP THEN
  tmo := T#1s;
ELSE
  tmo := T#0s;
END_IF;
tWd(IN := st = stLast AND tmo > T#0s, PT := tmo);
stLast := st;

IF st <> E_Lift#IDLE AND st <> E_Lift#ALARM AND (NOT I_EStopOk OR tWd.Q) THEN
  alarmAt := st;
  st := E_Lift#ALARM;
END_IF;

CASE st OF
  E_Lift#IDLE:
    IF rStart.Q AND I_EStopOk AND I_AtTop THEN
      st := E_Lift#RELEASE;
    END_IF;
  E_Lift#RELEASE:
    IF I_BrakeReleased THEN
      st := E_Lift#DOWN;
    END_IF;
  E_Lift#DOWN:
    IF I_AtBottom THEN
      st := E_Lift#GRIP;
    END_IF;
  E_Lift#GRIP:
    IF I_Gripped THEN
      carrying := TRUE;
      st := E_Lift#UP;
    END_IF;
  E_Lift#UP:
    IF I_AtTop THEN
      st := E_Lift#ENGAGE;
    END_IF;
  E_Lift#ENGAGE:
    IF NOT I_BrakeReleased THEN
      IF carrying THEN
        nDone := nDone + 1;
      END_IF;
      carrying := FALSE;   (* 在上極限交出工件 *)
      st := E_Lift#IDLE;
    END_IF;
  E_Lift#HOME:
    IF I_AtTop THEN
      st := E_Lift#ENGAGE;
    END_IF;
  E_Lift#ALARM:
    IF I_Reset AND I_EStopOk THEN
      alarmAt := E_Lift#IDLE;
      IF I_AtTop THEN
        st := E_Lift#IDLE;
      ELSE
        st := E_Lift#HOME;
      END_IF;
    END_IF;
END_CASE;

Q_BrakeRelease := st = E_Lift#RELEASE OR st = E_Lift#DOWN OR st = E_Lift#GRIP OR st = E_Lift#UP OR st = E_Lift#HOME;
Q_MotorDown := st = E_Lift#DOWN AND I_BrakeReleased;   (* 煞車確認放開才驅動馬達 *)
Q_MotorUp := (st = E_Lift#UP OR st = E_Lift#HOME) AND I_BrakeReleased;
Q_Grip := st = E_Lift#GRIP OR carrying;                (* 警報時工件在空中:保持夾緊 *)
Q_Alarm := st = E_Lift#ALARM;
END_PROGRAM
