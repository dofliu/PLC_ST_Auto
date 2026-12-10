(* 列舉型別範例(E2a / E2b):分度轉盤加壓工站,自行撰寫的匿名範例。
   狀態與模式以列舉型別表示,寫錯狀態值時檢查器會報錯。匯出:
   PLCopen = <enum> 資料型別、Sysmac = 列舉表 + 成員名稱、
   SCL / L5X / GX Works3(沒有列舉型別)= 基底整數 + 數值字面量,名稱留在註解。 *)
TYPE
  E_Mode : (MANUAL := 1, AUTO := 2);      (* 第一個成員不是 0:未給初值的變數 = MANUAL(1) *)
  E_Seq : (IDLE := 0, INDEX := 10, SETTLE := 20, PRESS := 30, LIFT := 40, ALARM := 90);
END_TYPE
PROGRAM IndexStation
VAR_INPUT
  I_Mode : E_Mode;        (* 模式選擇 *)
  I_Start : BOOL;
  I_InPos : BOOL;         (* 分度到位 *)
  I_PressDown : BOOL;     (* 壓頭下限 *)
  I_PressUp : BOOL;       (* 壓頭上限 *)
  I_EStopOk : BOOL;       (* 急停迴路正常;斷線 = FALSE = 停止 *)
  I_Reset : BOOL;
END_VAR
VAR_OUTPUT
  Q_Index : BOOL;
  Q_Press : BOOL;
  Q_Alarm : BOOL;
END_VAR
VAR
  seq : E_Seq;
  tSettle : TON;          (* 到位後穩定時間 *)
  tPressTmo : TON;        (* 加壓逾時 *)
  done : INT;             (* 完成件數 *)
END_VAR
(* 計時器在分支外每週期呼叫(安全 lint U12) *)
tSettle(IN := seq = E_Seq#SETTLE, PT := T#200ms);
tPressTmo(IN := seq = E_Seq#PRESS, PT := T#3s);
IF NOT I_EStopOk THEN
  seq := E_Seq#ALARM;
END_IF;
CASE seq OF
  E_Seq#IDLE:
    IF I_Mode = E_Mode#AUTO AND I_Start AND I_PressUp THEN
      seq := E_Seq#INDEX;
    END_IF;
  E_Seq#INDEX:
    IF I_InPos THEN
      seq := E_Seq#SETTLE;
    END_IF;
  E_Seq#SETTLE:
    IF tSettle.Q THEN
      seq := E_Seq#PRESS;
    END_IF;
  E_Seq#PRESS:
    IF I_PressDown THEN
      seq := E_Seq#LIFT;
    ELSIF tPressTmo.Q THEN
      seq := E_Seq#ALARM;
    END_IF;
  E_Seq#LIFT:
    IF I_PressUp THEN
      done := done + 1;
      seq := E_Seq#IDLE;
    END_IF;
  E_Seq#ALARM:
    IF I_Reset AND I_EStopOk AND I_PressUp THEN
      seq := E_Seq#IDLE;
    END_IF;
END_CASE;
Q_Index := seq = E_Seq#INDEX;
Q_Press := seq = E_Seq#PRESS;
Q_Alarm := seq = E_Seq#ALARM;
END_PROGRAM
