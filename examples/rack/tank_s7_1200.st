(* E11 H2 示範:液位槽進料控制,位址依 examples/rack/s7_1200_demo.json(CPU 1214C + SM 1221 DI16 / SM 1222 DQ16 /
   SM 1231 AI4 / SM 1232 AQ2)配置,宣告由 plc-st tags examples/rack/tank_s7_1200.csv 產生。
   plc-st check examples/rack/tank_s7_1200.st --rack examples/rack/s7_1200_demo.json → 0 個 hw: 警告。
   ASSUMPTIONS:
   - I_StopOk 為常閉停止按鈕(未按 = TRUE),I_EStopOk 來自安全繼電器輔助接點(急停迴路正常 = TRUE)
   - AI_Level 為 SM 1231 AI4 通道 0 的 4–20 mA 量程(原始值 0…27648 = 0…100 %)
   - 本程式不是安全等級控制邏輯,急停必須由硬體安全迴路切斷 *)
PROGRAM TankFill
VAR
  I_StartPB AT %I0.0 : BOOL; (* 啟動按鈕(常開) *)
  I_StopOk AT %I0.1 : BOOL; (* 停止按鈕(常閉:未按 = TRUE) *)
  I_EStopOk AT %I0.2 : BOOL; (* 急停迴路正常(安全繼電器輔助接點) *)
  I_LevelHigh AT %I8.0 : BOOL; (* 高液位開關 *)
  I_LevelLow AT %I8.1 : BOOL; (* 低液位開關 *)
  I_PumpFb AT %I8.2 : BOOL; (* 泵浦接觸器回授 *)
  Q_Pump AT %Q0.0 : BOOL; (* 進料泵浦接觸器 *)
  Q_Valve AT %Q0.1 : BOOL; (* 出料閥 *)
  Q_AlarmLamp AT %Q12.0 : BOOL; (* 警報燈 *)
  AI_Level AT %IW128 : INT; (* 液位傳送器 4–20 mA 原始值(0…27648) *)
  AI_Temp AT %IW64 : INT; (* 溫度傳送器 0–10 V 原始值(CPU 內建 AI0) *)
  AQ_ValvePos AT %QW144 : INT; (* 比例閥開度 4–20 mA 原始值 *)
  level_pct : REAL; (* 液位 %(換算後) *)
  run : BOOL;
  filling : BOOL;
  fb_timer : TON;
  ai_fault : BOOL; (* 液位傳送器故障:斷線或超量程(E11 H4) *)
END_VAR

(* 液位傳送器 4–20 mA:斷線(低於 1.185 mA → 原始值 -32768)或超量程(高於 22.81 mA → 32767)→ 同一個掃描週期停機並警報 *)
ai_fault := AI_Level < -4864 OR AI_Level > 32511;

IF NOT I_EStopOk OR NOT I_StopOk OR Q_AlarmLamp OR ai_fault THEN
  run := FALSE;
ELSIF I_StartPB THEN
  run := TRUE;
END_IF;

(* 低液位開始補水、高液位停止(回差) *)
IF NOT run OR I_LevelHigh THEN
  filling := FALSE;
ELSIF I_LevelLow THEN
  filling := TRUE;
END_IF;
Q_Pump := run AND filling;

(* 泵浦命令 3 s 後仍無接觸器回授或液位傳送器故障 → 警報並停機(栓鎖;故障排除後按啟動鈕確認解除,再按一次啟動) *)
fb_timer(IN := Q_Pump AND NOT I_PumpFb, PT := T#3s);
IF fb_timer.Q OR ai_fault THEN
  Q_AlarmLamp := TRUE;
ELSIF I_StartPB THEN
  Q_AlarmLamp := FALSE;
END_IF;

level_pct := INT_TO_REAL(AI_Level) / 27648.0 * 100.0;
Q_Valve := run AND level_pct > 20.0;
IF Q_Valve THEN
  AQ_ValvePos := REAL_TO_INT(LIMIT(0.0, level_pct, 100.0) / 100.0 * 27648.0);
ELSE
  AQ_ValvePos := 0;
END_IF;
END_PROGRAM
