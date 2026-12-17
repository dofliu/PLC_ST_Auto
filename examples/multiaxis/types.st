(* E12 多軸綜合範例:四柱同步升降平台的狀態列舉(多 POU 工作區的 TYPE 檔,自行撰寫的匿名設備)。
   E_AxisState = 單一立柱軸 FB_Axis 的狀態;E_Seq = 主程式 Lift4 的順序狀態。 *)
TYPE
  E_AxisState : (LOCKED := 0, UNLOCKING := 10, SERVO_ON := 20, BRAKE_OPEN := 30, READY := 40,
                 MOVING := 50, BRAKE_CLOSE := 60, LOCKING := 70, FAULT := 90);
  E_Seq : (IDLE := 0, POWER_UP := 10, TRAVEL := 20, POWER_DOWN := 30, ALARM := 90);
END_TYPE
