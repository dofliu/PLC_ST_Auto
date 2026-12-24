(* FB_NeutralizationAndDosing:中和槽加酸 / 加鹼,依 03_final.spec.json。 *)
TYPE E_Dose : (JUDGE, ACID, BASE, MIXING, LOCKED); END_TYPE

FUNCTION_BLOCK FB_NeutralizationAndDosing
VAR_INPUT
  RunEnable : BOOL;
  ph_ai : INT;                    (* 4-20 mA:pH 0–14 = 0…27648 *)
  alarm_reset : BOOL;
END_VAR
VAR_OUTPUT
  acid_pump_run_cmd : BOOL;
  base_pump_run_cmd : BOOL;
  mixer_run_cmd : BOOL;
  DosingAlarm : BOOL;
END_VAR
VAR
  st : E_Dose;
  ph : REAL;
  signalOk : BOOL;
  outOfRange : BOOL;
  tPulse : TON;
  tMix : TON;
  tMax : TON;
END_VAR
VAR CONSTANT
  PH_LOW_LIMIT : REAL := 6.0;
  PH_HIGH_LIMIT : REAL := 9.0;
  DOSING_PULSE_TIME : TIME := T#3s;
  MIXING_DELAY_TIME : TIME := T#20s;
  DOSING_MAX_TIME : TIME := T#30m;
END_VAR

signalOk := ph_ai >= -4864 AND ph_ai <= 32511;
ph := INT_TO_REAL(ph_ai) * 14.0 / 27648.0;
outOfRange := ph < PH_LOW_LIMIT OR ph > PH_HIGH_LIMIT;

tPulse(IN := st = E_Dose#ACID OR st = E_Dose#BASE, PT := DOSING_PULSE_TIME);
tMix(IN := st = E_Dose#MIXING, PT := MIXING_DELAY_TIME);
tMax(IN := RunEnable AND signalOk AND outOfRange AND st <> E_Dose#LOCKED, PT := DOSING_MAX_TIME);

IF NOT signalOk OR tMax.Q THEN
  DosingAlarm := TRUE;
ELSIF alarm_reset THEN
  DosingAlarm := FALSE;
END_IF;

IF tMax.Q THEN
  st := E_Dose#LOCKED;
ELSIF st = E_Dose#LOCKED THEN
  IF NOT DosingAlarm THEN
    st := E_Dose#JUDGE;
  END_IF;
ELSIF NOT RunEnable OR NOT signalOk THEN
  st := E_Dose#JUDGE;
END_IF;

IF RunEnable AND signalOk THEN
  CASE st OF
    E_Dose#JUDGE:
      IF ph < PH_LOW_LIMIT THEN
        st := E_Dose#BASE;
      ELSIF ph > PH_HIGH_LIMIT THEN
        st := E_Dose#ACID;
      END_IF;
    E_Dose#ACID, E_Dose#BASE:
      IF tPulse.Q THEN
        st := E_Dose#MIXING;
      END_IF;
    E_Dose#MIXING:
      IF tMix.Q THEN
        st := E_Dose#JUDGE;
      END_IF;
    E_Dose#LOCKED:                 (* 等人員復歸:不加藥 *)
      acid_pump_run_cmd := FALSE;
  END_CASE;
END_IF;

acid_pump_run_cmd := st = E_Dose#ACID;
base_pump_run_cmd := st = E_Dose#BASE;
mixer_run_cmd := RunEnable;
END_FUNCTION_BLOCK
