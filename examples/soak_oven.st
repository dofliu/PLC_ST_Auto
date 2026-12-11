(* 熱處理爐:升溫 → 保溫 2 h → 冷卻 30 min → 完成(E6 長時程模擬範例)。
   每個階段由計時器控制、時間長達數小時;以 100 ms 掃描週期逐週期模擬需要十幾萬個週期,
   E6 計時器快轉在「沒有輸入變化、只剩計時器在走」的區間直接跳到下一個計時器到期前,
   `plc-st test examples/soak_oven.st examples/soak_oven.scenario.json` 約 3.6 h 的情境不到 1 秒跑完,結果與 `--no-fast` 逐週期執行相同。
   計時器都在 CASE 分支外每週期呼叫(U12),IN 由目前狀態決定;升溫逾時 45 min 進入 ALARM。
   非安全等級控制邏輯:過溫保護與急停必須由獨立的安全溫控器 / 安全繼電器實作,I_EStopOk 在此只作為功能層備援。 *)
TYPE E_Oven : (IDLE := 0, HEAT := 10, SOAK := 20, COOL := 30, DONE := 40, ALARM := 900); END_TYPE

PROGRAM soak_oven
VAR_INPUT
  I_Start : BOOL;        (* 啟動按鈕(上升緣) *)
  I_Reset : BOOL;        (* 警報復歸 *)
  I_EStopOk : BOOL;      (* 安全迴路正常 = TRUE;預設 FALSE,斷線即停 *)
  I_TempReached : BOOL;  (* 爐溫到達設定值 *)
END_VAR
VAR_OUTPUT
  Q_Heater : BOOL;       (* 加熱器 *)
  Q_Fan : BOOL;          (* 冷卻風扇 *)
  Q_Done : BOOL;         (* 完成燈 *)
  Q_Alarm : BOOL;        (* 警報燈 *)
END_VAR
VAR CONSTANT
  T_HEAT_MAX : TIME := T#45m;   (* 升溫逾時 *)
  T_SOAK : TIME := T#2h;        (* 保溫時間 *)
  T_COOL : TIME := T#30m;       (* 冷卻時間 *)
END_VAR
VAR
  st : E_Oven;
  rStart : R_TRIG;
  tHeat : TON;
  tSoak : TON;
  tCool : TON;
END_VAR

rStart(CLK := I_Start);
tHeat(IN := st = E_Oven#HEAT, PT := T_HEAT_MAX);
tSoak(IN := st = E_Oven#SOAK, PT := T_SOAK);
tCool(IN := st = E_Oven#COOL, PT := T_COOL);

IF NOT I_EStopOk THEN
  st := E_Oven#ALARM;
END_IF;

CASE st OF
  E_Oven#IDLE, E_Oven#DONE:
    IF rStart.Q THEN
      st := E_Oven#HEAT;
    END_IF;
  E_Oven#HEAT:
    IF I_TempReached THEN
      st := E_Oven#SOAK;
    ELSIF tHeat.Q THEN
      st := E_Oven#ALARM;
    END_IF;
  E_Oven#SOAK:
    IF tSoak.Q THEN
      st := E_Oven#COOL;
    END_IF;
  E_Oven#COOL:
    IF tCool.Q THEN
      st := E_Oven#DONE;
    END_IF;
  E_Oven#ALARM:
    IF I_Reset AND I_EStopOk THEN
      st := E_Oven#IDLE;
    END_IF;
END_CASE;

Q_Heater := st = E_Oven#HEAT OR st = E_Oven#SOAK;
Q_Fan := st = E_Oven#COOL;
Q_Done := st = E_Oven#DONE;
Q_Alarm := st = E_Oven#ALARM;
END_PROGRAM
