(* FB_CollectionPumpStation:收集池兩台抽水泵輪流用,依 03_final.spec.json。 *)
FUNCTION_BLOCK FB_CollectionPumpStation
VAR_INPUT
  RunEnable : BOOL;
  collection_level_low : BOOL;    (* NO,TRUE = 水位在低浮球以上 *)
  collection_level_high : BOOL;   (* NO,TRUE = 到達高浮球 *)
  overhigh_ok : BOOL;             (* NC,TRUE = 未到過高水位 *)
  pump1_ok : BOOL;                (* NC,TRUE = 未跳脫 *)
  pump2_ok : BOOL;
  alarm_reset : BOOL;
END_VAR
VAR_OUTPUT
  pump1_run_cmd : BOOL;
  pump2_run_cmd : BOOL;
  PumpAlarm : BOOL;
END_VAR
VAR
  running : BOOL;                 (* 抽水中:高浮球啟動、低浮球停止 *)
  both : BOOL;                    (* 到過過高水位:兩台一起抽到低水位 *)
  useP2 : BOOL := TRUE;           (* 目前輪到 2 號(第一次啟動會先換成 1 號) *)
END_VAR

IF NOT RunEnable OR NOT collection_level_low AND overhigh_ok THEN
  running := FALSE;
  both := FALSE;
ELSIF collection_level_high OR NOT overhigh_ok THEN
  IF NOT running THEN
    useP2 := NOT useP2;
  END_IF;
  running := TRUE;
END_IF;
IF running AND NOT overhigh_ok THEN
  both := TRUE;
END_IF;

pump1_run_cmd := running AND pump1_ok AND (both OR NOT useP2 OR NOT pump2_ok);
pump2_run_cmd := running AND pump2_ok AND (both OR useP2 OR NOT pump1_ok);

IF NOT overhigh_ok OR NOT pump1_ok OR NOT pump2_ok THEN
  PumpAlarm := TRUE;
ELSIF alarm_reset THEN
  PumpAlarm := FALSE;
END_IF;
END_FUNCTION_BLOCK
