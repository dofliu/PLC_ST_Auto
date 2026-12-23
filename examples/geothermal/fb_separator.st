(* FB_Separator:汽水分離器(E17 匿名示範,依 03_final.spec.json 的單元 Separator)。
   排水閥依液位啟停;高高液位、高壓或儀表訊號故障 → 同一個掃描週期輸出 SeparatorTrip 並鎖定,
   由主程式傳給 FB_PlantMaster 關閉主汽閥。低液位只警報,而且主汽閥開到位後才判斷。
   類比輸入是模組原始值(4-20 mA = 0…27648),在這裡換算成工程值再和設定值比較。 *)
FUNCTION_BLOCK FB_Separator
VAR_INPUT
  SeparatorLevel : INT;                     (* 液位 0–100 % *)
  SeparatorPressure : INT;                  (* 壓力 0–10 bar *)
  SteamValveOpened : BOOL;                  (* 主汽閥開到位 *)
  AlarmResetPB : BOOL;                      (* 警報復歸(NO,TRUE = 按下) *)
END_VAR
VAR_OUTPUT
  DrainValveCmd : BOOL;                     (* 排水閥(失電關閉) *)
  SeparatorTrip : BOOL;                     (* 跳脫,鎖定到復歸 *)
  SeparatorAlarm : BOOL;
END_VAR
VAR
  levelPct : REAL;
  pressBar : REAL;
  levelBad : BOOL;
  pressBad : BOOL;
  lowAlarm : BOOL;
END_VAR
VAR CONSTANT
  SEP_LEVEL_HIGH : REAL := 60.0;            (* %,開排水閥 *)
  SEP_LEVEL_HIGH_HYS : REAL := 20.0;
  SEP_LEVEL_LOW : REAL := 20.0;             (* %,低液位警報 *)
  SEP_LEVEL_LOW_HYS : REAL := 5.0;
  SEP_LEVEL_HIGH_HIGH : REAL := 85.0;       (* %,跳脫 *)
  SEP_LEVEL_HIGH_HIGH_HYS : REAL := 5.0;
  SEP_PRESSURE_HIGH : REAL := 8.0;          (* bar,跳脫;安全繼電器的壓力開關在 8.5 bar *)
  SEP_PRESSURE_HIGH_HYS : REAL := 0.5;
  RAW_FULL : REAL := 27648.0;               (* 4-20 mA 滿刻度原始值 *)
  RAW_BROKEN : INT := -4864;                (* 低於此值 = 斷線 *)
  RAW_OVER : INT := 32511;                  (* 高於此值 = 超量程 *)
END_VAR

levelBad := SeparatorLevel < RAW_BROKEN OR SeparatorLevel > RAW_OVER;
pressBad := SeparatorPressure < RAW_BROKEN OR SeparatorPressure > RAW_OVER;
levelPct := INT_TO_REAL(SeparatorLevel) * 100.0 / RAW_FULL;
pressBar := INT_TO_REAL(SeparatorPressure) * 10.0 / RAW_FULL;

(* 跳脫:條件成立的同一個週期就鎖定;兩個訊號都正常、都降到回差以下,而且按復歸才解除 *)
IF levelBad OR pressBad OR levelPct >= SEP_LEVEL_HIGH_HIGH OR pressBar >= SEP_PRESSURE_HIGH THEN
  SeparatorTrip := TRUE;
ELSIF AlarmResetPB AND levelPct < SEP_LEVEL_HIGH_HIGH - SEP_LEVEL_HIGH_HIGH_HYS
      AND pressBar < SEP_PRESSURE_HIGH - SEP_PRESSURE_HIGH_HYS THEN
  SeparatorTrip := FALSE;
END_IF;

(* 排水:看不到液位時打開 *)
IF levelBad OR levelPct >= SEP_LEVEL_HIGH THEN
  DrainValveCmd := TRUE;
ELSIF levelPct <= SEP_LEVEL_HIGH - SEP_LEVEL_HIGH_HYS THEN
  DrainValveCmd := FALSE;
END_IF;

(* 低液位警報:停機時分離器本來就沒有水,主汽閥開到位後才判斷 *)
IF levelBad OR NOT SteamValveOpened THEN
  lowAlarm := FALSE;
ELSIF levelPct <= SEP_LEVEL_LOW THEN
  lowAlarm := TRUE;
ELSIF levelPct >= SEP_LEVEL_LOW + SEP_LEVEL_LOW_HYS THEN
  lowAlarm := FALSE;
END_IF;

SeparatorAlarm := SeparatorTrip OR lowAlarm;
END_FUNCTION_BLOCK
