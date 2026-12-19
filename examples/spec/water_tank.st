(* 控制規格範例(E13):題庫 BM-05 水塔供水改寫,加入急停常閉接點、手動停止鈕與溢流浮球開關。
   規格:water_tank.spec.json(plc-st spec check / plc-st check --spec)。 *)
PROGRAM WaterTank
VAR_INPUT
  level : INT;          (* 液位 0.1 %(0 = 空、1000 = 滿) *)
  auto_on : BOOL;       (* 自動運轉選擇開關 *)
  estop_ok : BOOL;      (* 急停常閉接點:TRUE = 正常,FALSE = 按下或斷線 *)
  stop_pb : BOOL;       (* 停止按鈕 NO:TRUE = 按下 *)
  overflow_ok : BOOL;   (* 溢流浮球 NC:TRUE = 未溢流 *)
END_VAR
VAR_OUTPUT
  pump : BOOL;
  alarm_high : BOOL;
  alarm_low : BOOL;
  sensor_fault : BOOL;
END_VAR
VAR CONSTANT
  LEVEL_ON : INT := 300;        (* 低於此值啟動泵浦 *)
  LEVEL_OFF : INT := 800;       (* 高於此值停止泵浦 *)
  ALARM_HIGH_SP : INT := 950;
  ALARM_HIGH_HYS : INT := 50;
  ALARM_LOW_SP : INT := 100;
  ALARM_LOW_HYS : INT := 50;
  FILL_TIMEOUT : TIME := T#10m; (* 泵浦運轉後液位仍未離開低液位警報 → 判定供水異常 *)
END_VAR
VAR
  fill_timer : TON;
  fill_fault : BOOL;
END_VAR

sensor_fault := level < 0 OR level > 1000;

IF NOT sensor_fault THEN
  IF level >= ALARM_HIGH_SP THEN
    alarm_high := TRUE;
  ELSIF level < ALARM_HIGH_SP - ALARM_HIGH_HYS THEN
    alarm_high := FALSE;
  END_IF;
  IF level <= ALARM_LOW_SP THEN
    alarm_low := TRUE;
  ELSIF level > ALARM_LOW_SP + ALARM_LOW_HYS THEN
    alarm_low := FALSE;
  END_IF;
END_IF;

fill_timer(IN := pump AND alarm_low, PT := FILL_TIMEOUT);
IF fill_timer.Q THEN
  fill_fault := TRUE;
ELSIF NOT auto_on THEN
  fill_fault := FALSE;   (* 切回手動即復歸 *)
END_IF;

IF NOT estop_ok OR stop_pb OR NOT overflow_ok OR NOT auto_on OR sensor_fault OR alarm_high OR fill_fault THEN
  pump := FALSE;
ELSIF level < LEVEL_ON THEN
  pump := TRUE;
ELSIF level > LEVEL_OFF THEN
  pump := FALSE;
END_IF;
END_PROGRAM
