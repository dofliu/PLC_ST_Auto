(* 儲槽轉送站的狀態列舉(E8a 多 POU 工作區範例:TYPE 也可以是獨立的 POU 檔) *)
TYPE
  E_Tank : (IDLE := 0, FILL := 10, DRAIN := 20, FAULT := 90);
END_TYPE
