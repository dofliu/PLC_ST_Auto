(* 夾持移載站:列舉狀態 + RETAIN 狀態保存 + 斷電再上電後先由 RESUME 回到安全位置(E4 CASE 狀態覆蓋率範例)。
   只從 IDLE 出發的情境即使全部 PASS,也走不到 RESUME(斷電再上電)與 ALARM(逾時 / 急停)兩個狀態;
   情境 examples/clamp_resume.scenario.json 以 "restart": "warm" 與逾時步驟補齊,
   `plc-st test examples/clamp_resume.st examples/clamp_resume.scenario.json --require-coverage` 為 7/7 = 100%。
   非安全等級控制邏輯:急停必須由安全繼電器 / 安全 PLC 實作,I_EStopOk 在此只作為功能層備援。 *)
TYPE E_Clamp : (IDLE := 0, CLAMP := 10, LIFT := 20, MOVE := 30, RELEASE := 40, RESUME := 110, ALARM := 900); END_TYPE

PROGRAM clamp_resume
VAR_INPUT
  I_Start : BOOL;
  I_Reset : BOOL;
  I_EStopOk : BOOL;       (* 安全迴路正常 = TRUE;預設 FALSE,斷線即停 *)
  I_Clamped : BOOL;
  I_LiftUp : BOOL;
  I_AtPlace : BOOL;
END_VAR
VAR_OUTPUT
  Q_Clamp : BOOL;
  Q_Lift : BOOL;
  Q_Move : BOOL;
  Q_Alarm : BOOL;
END_VAR
VAR RETAIN
  st : E_Clamp;           (* 斷電保持:再上電時知道停在哪一步 *)
END_VAR
VAR
  powerUp : BOOL := TRUE; (* 非 RETAIN:每次上電第一個掃描週期為 TRUE *)
  stPrev : E_Clamp;
  tStep : TON;            (* 每個步驟的逾時監視;在分支外每週期呼叫(U12) *)
END_VAR

IF powerUp THEN
  powerUp := FALSE;
  IF st <> E_Clamp#IDLE AND st <> E_Clamp#ALARM THEN
    st := E_Clamp#RESUME; (* 停在動作中途:先回到安全位置,不直接續跑 *)
  END_IF;
END_IF;

tStep(IN := st = stPrev AND st <> E_Clamp#IDLE AND st <> E_Clamp#ALARM, PT := T#5s);
stPrev := st;

IF NOT I_EStopOk THEN
  st := E_Clamp#ALARM;
END_IF;

CASE st OF
  E_Clamp#IDLE:
    IF I_Start AND I_EStopOk THEN
      st := E_Clamp#CLAMP;
    END_IF;
  E_Clamp#CLAMP:
    IF I_Clamped THEN
      st := E_Clamp#LIFT;
    ELSIF tStep.Q THEN
      st := E_Clamp#ALARM;
    END_IF;
  E_Clamp#LIFT:
    IF I_LiftUp THEN
      st := E_Clamp#MOVE;
    ELSIF tStep.Q THEN
      st := E_Clamp#ALARM;
    END_IF;
  E_Clamp#MOVE:
    IF I_AtPlace THEN
      st := E_Clamp#RELEASE;
    ELSIF tStep.Q THEN
      st := E_Clamp#ALARM;
    END_IF;
  E_Clamp#RELEASE:
    IF NOT I_Clamped AND NOT I_LiftUp THEN
      st := E_Clamp#IDLE;
    ELSIF tStep.Q THEN
      st := E_Clamp#ALARM;
    END_IF;
  E_Clamp#RESUME:         (* 放下、打開夾爪,確認回到原點才回 IDLE *)
    IF NOT I_LiftUp AND NOT I_Clamped THEN
      st := E_Clamp#IDLE;
    ELSIF tStep.Q THEN
      st := E_Clamp#ALARM;
    END_IF;
  E_Clamp#ALARM:
    IF I_Reset AND I_EStopOk AND NOT I_Start THEN
      st := E_Clamp#RESUME;
    END_IF;
END_CASE;

Q_Clamp := st = E_Clamp#CLAMP OR st = E_Clamp#LIFT OR st = E_Clamp#MOVE;
Q_Lift := st = E_Clamp#LIFT OR st = E_Clamp#MOVE;
Q_Move := st = E_Clamp#MOVE;
Q_Alarm := st = E_Clamp#ALARM;
END_PROGRAM
