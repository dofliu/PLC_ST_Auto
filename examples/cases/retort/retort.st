(* 食品殺菌釜批次控制(自行撰寫的示範案例)。
   ASSUMPTIONS:
   - estop_ok、stop_ok 為常閉接點,斷線 = 按下
   - 本程式不是安全等級控制;釜門聯鎖與壓力安全閥由獨立的機械 / 硬線迴路負責 *)
TYPE E_Retort : (IDLE, COMEUP, HOLD, COOL, VENT, DONE, ALARM); END_TYPE

PROGRAM Retort
VAR_INPUT
  start_pb : BOOL;
  stop_ok : BOOL;
  estop_ok : BOOL;
  reset_pb : BOOL;
  door_closed : BOOL;
  temp : REAL;
  press : REAL;
END_VAR
VAR_OUTPUT
  steam_valve : BOOL;
  water_valve : BOOL;
  vent_valve : BOOL;
  door_lock : BOOL;
  run_lamp : BOOL;
  done_lamp : BOOL;
  alarm_lamp : BOOL;
END_VAR
VAR RETAIN
  hold_s : DINT := 0;
  batchOn : BOOL := FALSE;        (* 批次進行中:斷電後用來判斷批次中斷 *)
END_VAR
VAR
  st : E_Retort;
  booted : BOOL := FALSE;
  running : BOOL;
  healthy : BOOL;
  comeupTmr : TON;
  holdTmr : TON;                  (* 殺菌階段的時鐘:一直走,每個週期只看 ET 增加多少 *)
  nowMs : DINT;
  lastMs : DINT;
  accMs : DINT;                   (* 達標時間累計(毫秒):暫停時不可捨去不足一秒的部分 *)
  counting : BOOL;
END_VAR
VAR CONSTANT
  T_STERILE : REAL := 121.0;
  HOLD_TARGET : DINT := 900;
  P_SAFE : REAL := 0.1;
END_VAR

IF NOT booted THEN
  booted := TRUE;
  IF batchOn THEN
    st := E_Retort#ALARM;
  END_IF;
END_IF;

healthy := estop_ok AND stop_ok AND door_closed;
running := st = E_Retort#COMEUP OR st = E_Retort#HOLD OR st = E_Retort#COOL OR st = E_Retort#VENT;
IF running AND NOT healthy THEN
  st := E_Retort#ALARM;
END_IF;

comeupTmr(IN := st = E_Retort#COMEUP, PT := T#20m);
counting := st = E_Retort#HOLD AND temp >= T_STERILE;
holdTmr(IN := st = E_Retort#HOLD, PT := T#20d);
nowMs := TIME_TO_DINT(holdTmr.ET);

CASE st OF
  E_Retort#IDLE:
    IF start_pb AND healthy AND press < P_SAFE THEN
      hold_s := 0;
      accMs := 0;
      steam_valve := TRUE;
      st := E_Retort#COMEUP;
    END_IF;
  E_Retort#COMEUP:
    steam_valve := TRUE;
    IF temp >= T_STERILE THEN
      st := E_Retort#HOLD;
    ELSIF comeupTmr.Q THEN
      st := E_Retort#ALARM;
    END_IF;
  E_Retort#HOLD:
    IF temp < 121.5 THEN
      steam_valve := TRUE;
    ELSIF temp > 123.0 THEN
      steam_valve := FALSE;
    END_IF;
    IF counting THEN
      accMs := accMs + (nowMs - lastMs);
      hold_s := accMs / 1000;
    END_IF;
    IF hold_s >= HOLD_TARGET THEN
      st := E_Retort#COOL;
    END_IF;
  E_Retort#COOL:
    IF temp <= 40.0 THEN
      st := E_Retort#VENT;
    END_IF;
  E_Retort#VENT:
    IF press < P_SAFE THEN
      st := E_Retort#DONE;
    END_IF;
  E_Retort#DONE:
    IF reset_pb THEN
      st := E_Retort#IDLE;
    END_IF;
  E_Retort#ALARM:
    IF reset_pb AND healthy AND press < P_SAFE THEN
      st := E_Retort#IDLE;
    END_IF;
END_CASE;

lastMs := nowMs;
running := st = E_Retort#COMEUP OR st = E_Retort#HOLD OR st = E_Retort#COOL OR st = E_Retort#VENT;
batchOn := running;
IF NOT (st = E_Retort#COMEUP OR st = E_Retort#HOLD) THEN
  steam_valve := FALSE;
END_IF;
water_valve := st = E_Retort#COOL;
vent_valve := st = E_Retort#VENT OR st = E_Retort#ALARM;
door_lock := running OR press >= P_SAFE;
run_lamp := running;
done_lamp := st = E_Retort#DONE;
alarm_lamp := st = E_Retort#ALARM;
END_PROGRAM
