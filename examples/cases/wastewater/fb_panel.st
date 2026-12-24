(* FB_EmergencyStopAndPanel:控制盤,依 03_final.spec.json 的單元 EmergencyStopAndPanel。急停由安全繼電器硬線執行,這裡是功能層備援。 *)
FUNCTION_BLOCK FB_EmergencyStopAndPanel
VAR_INPUT
  auto_enable : BOOL;       (* NO,TRUE = 自動 *)
  alarm_reset : BOOL;       (* NO,TRUE = 按下 *)
  estop_ok : BOOL;          (* NC,TRUE = 急停迴路正常 *)
  PumpAlarm : BOOL;
  DosingAlarm : BOOL;
END_VAR
VAR_OUTPUT
  RunEnable : BOOL;
  run_lamp : BOOL;
  alarm_lamp : BOOL;
END_VAR
VAR
  estopLatch : BOOL;        (* 急停發生過,等人員復歸 *)
END_VAR

IF NOT estop_ok THEN
  estopLatch := TRUE;
ELSIF alarm_reset THEN
  estopLatch := FALSE;
END_IF;
RunEnable := auto_enable AND estop_ok AND NOT estopLatch;
run_lamp := RunEnable;
alarm_lamp := estopLatch OR PumpAlarm OR DosingAlarm;
END_FUNCTION_BLOCK
