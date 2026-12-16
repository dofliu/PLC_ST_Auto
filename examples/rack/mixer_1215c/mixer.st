(* E11 H6 手冊範例:加熱攪拌槽,位址依 examples/rack/mixer_1215c/rack.json(CPU 1215C DC/DC/DC + 訊號板 SB 1231 AI1 +
   插槽 2 SM 1223 DI8/DQ8)配置,宣告由 plc-st tags examples/rack/mixer_1215c/mixer.csv 產生。
   plc-st check examples/rack/mixer_1215c/mixer.st --rack examples/rack/mixer_1215c/rack.json → 0 個 hw: 警告。
   ASSUMPTIONS:
   - I_StopOk 為常閉停止按鈕(未按 = TRUE),I_EStopOk 來自安全繼電器輔助接點(急停迴路正常 = TRUE)
   - AI_Temp 為 CPU 內建 AI0 的 0–10 V 槽溫傳送器(原始值 0…27648 = 0…150 °C);AI_Flow 為訊號板 SB 1231 AI1 的 0–20 mA 流量計(0…27648 = 0…20 m³/h)
   - AQ_Speed 為 CPU 內建 AQ0 的 0–20 mA 變頻器速度命令(0…27648 = 0…1500 rpm)
   - 本程式不是安全等級控制邏輯,急停與加熱器過溫保護必須由硬體安全迴路 / 獨立過溫保護器切斷 *)
PROGRAM MixerHeat
VAR
  I_StartPB AT %I0.0 : BOOL; (* 啟動按鈕(常開) *)
  I_StopOk AT %I0.1 : BOOL; (* 停止按鈕(常閉:未按 = TRUE) *)
  I_EStopOk AT %I0.2 : BOOL; (* 急停迴路正常(安全繼電器輔助接點) *)
  I_AgitatorFb AT %I0.3 : BOOL; (* 攪拌馬達接觸器回授 *)
  I_LidClosed AT %I8.0 : BOOL; (* 槽蓋關閉(極限開關) *)
  Q_Agitator AT %Q0.0 : BOOL; (* 攪拌馬達接觸器 *)
  Q_Heater AT %Q8.0 : BOOL; (* 加熱器固態繼電器 *)
  Q_AlarmLamp AT %Q8.1 : BOOL; (* 警報燈 *)
  AI_Temp AT %IW64 : INT; (* 槽溫 0–10 V 原始值(CPU 內建 AI0) *)
  AI_Flow AT %IW80 : INT; (* 循環流量 0–20 mA 原始值(訊號板 SB 1231 AI1) *)
  AQ_Speed AT %QW64 : INT; (* 攪拌速度命令 0–20 mA 原始值(CPU 內建 AQ0) *)
  temp_c : REAL; (* 槽溫 °C(換算後) *)
  flow_m3h : REAL; (* 循環流量 m³/h(換算後) *)
  run : BOOL;
  heat_req : BOOL;
  ai_fault : BOOL; (* 類比故障:槽溫上溢、流量上溢 / 下溢 *)
  trip : BOOL; (* 類比故障或過溫 → 停機並警報 *)
  fb_timer : TON;
END_VAR
VAR CONSTANT
  TEMP_SP : REAL := 60.0; (* 加熱設定 °C *)
  TEMP_HYST : REAL := 2.0; (* 回差 °C *)
  TEMP_TRIP : REAL := 90.0; (* 過溫跳脫 °C *)
  FLOW_MIN : REAL := 2.0; (* 加熱需要的最低循環流量 m³/h *)
  SPEED_RPM : REAL := 900.0; (* 攪拌速度 rpm(0–20 mA = 0…1500 rpm) *)
END_VAR

(* CPU 內建 AI0 0–10 V:超過 11.759 V 為上溢 32767(不支援負值);SB 1231 AI1 0–20 mA:上溢 32767、低於 -3.52 mA 下溢 -32768
   (0–20 mA 量程沒有斷線偵測:0 mA 仍是合法讀值) *)
ai_fault := AI_Temp > 32511 OR AI_Flow > 32511 OR AI_Flow < -4864;
temp_c := INT_TO_REAL(AI_Temp) / 27648.0 * 150.0;
flow_m3h := INT_TO_REAL(AI_Flow) / 27648.0 * 20.0;
trip := ai_fault OR temp_c >= TEMP_TRIP;

IF NOT I_EStopOk OR NOT I_StopOk OR NOT I_LidClosed OR Q_AlarmLamp OR trip THEN
  run := FALSE;
ELSIF I_StartPB THEN
  run := TRUE;
END_IF;
Q_Agitator := run;

(* 攪拌命令 3 s 後仍無接觸器回授、類比故障或過溫 → 警報並停機(栓鎖;排除後按啟動鈕確認解除,再按一次啟動) *)
fb_timer(IN := Q_Agitator AND NOT I_AgitatorFb, PT := T#3s);
IF fb_timer.Q OR trip THEN
  Q_AlarmLamp := TRUE;
ELSIF I_StartPB THEN
  Q_AlarmLamp := FALSE;
END_IF;

(* 加熱:運轉中、攪拌有回授、循環流量足夠才加熱;設定 60 °C、回差 2 °C(58 °C 以下開始加熱) *)
IF NOT run OR NOT I_AgitatorFb OR flow_m3h < FLOW_MIN OR temp_c >= TEMP_SP THEN
  heat_req := FALSE;
ELSIF temp_c <= TEMP_SP - TEMP_HYST THEN
  heat_req := TRUE;
END_IF;
Q_Heater := heat_req;

IF Q_Agitator THEN
  AQ_Speed := REAL_TO_INT(SPEED_RPM / 1500.0 * 27648.0);
ELSE
  AQ_Speed := 0;
END_IF;
END_PROGRAM
