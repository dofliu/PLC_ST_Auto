(* FB_DischargeValveControl:pH 連續合格 60 秒才開放流閥,依 03_final.spec.json。閥失電由彈簧關閉。 *)
FUNCTION_BLOCK FB_DischargeValveControl
VAR_INPUT
  RunEnable : BOOL;
  ph_ai : INT;                    (* 4-20 mA:pH 0–14 = 0…27648 *)
END_VAR
VAR_OUTPUT
  discharge_valve_cmd : BOOL;
END_VAR
VAR
  ph : REAL;
  inRange : BOOL;
  tOk : TON;
END_VAR
VAR CONSTANT
  PH_DISCHARGE_LOW : REAL := 6.0;
  PH_DISCHARGE_HIGH : REAL := 9.0;
  PH_IN_RANGE_CONFIRM_TIME : TIME := T#60s;
END_VAR

ph := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
inRange := RunEnable AND ph >= PH_DISCHARGE_LOW AND ph <= PH_DISCHARGE_HIGH;   (* 斷線與超量程一定在範圍外 *)
tOk(IN := inRange, PT := PH_IN_RANGE_CONFIRM_TIME);
discharge_valve_cmd := tOk.Q;
END_FUNCTION_BLOCK
