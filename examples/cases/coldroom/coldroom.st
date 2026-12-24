(* 冷凍庫壓縮機與除霜控制(自行撰寫的示範案例)。
   ASSUMPTIONS:
   - hp_ok 為常閉接點,斷線 = 高壓跳脫
   - 電熱器另有獨立的過溫保護器,不由本程式負責 *)
TYPE E_Defrost : (COOLING, WAIT_OFF, HEATING, DRIP); END_TYPE

PROGRAM ColdRoom
VAR_INPUT
  room_temp : REAL;
  evap_temp : REAL;
  door_open : BOOL;
  hp_ok : BOOL;
  reset_pb : BOOL;
END_VAR
VAR_OUTPUT
  compressor : BOOL;
  evap_fan : BOOL;
  heater : BOOL;
  defrosting : BOOL;
  defrost_fault : BOOL;
  hp_alarm : BOOL;
  door_alarm : BOOL;
END_VAR
VAR RETAIN
  defrost_count : INT := 0;
  runSec : DINT := 0;             (* 壓縮機累計運轉秒數 *)
END_VAR
VAR
  st : E_Defrost;
  callCool : BOOL;
  offTmr : TON;                   (* 壓縮機已停 3 分鐘 *)
  minRun : TON;                   (* 壓縮機已運轉 5 分鐘 *)
  fanTmr : TON;                   (* 壓縮機已運轉 3 分鐘 *)
  runTmr : TON;                   (* 這一次運轉的時間;直接讀 ET,累計不會每次少算一個掃描週期 *)
  runBase : DINT;                 (* 前面各次運轉的累計秒數 *)
  waitTmr : TON;
  heatTmr : TON;
  dripTmr : TON;
  doorTmr : TON;
  fanOn : BOOL;
END_VAR
VAR CONSTANT
  DEFROST_EVERY : DINT := 21600;  (* 6 小時 *)
END_VAR

(* 計時器都在 CASE 外每週期呼叫 *)
offTmr(IN := NOT compressor, PT := T#3m);
minRun(IN := compressor, PT := T#5m);
fanTmr(IN := compressor, PT := T#3m);
runTmr(IN := compressor, PT := T#24h);
IF compressor THEN
  runSec := runBase + TIME_TO_DINT(runTmr.ET) / 1000;
ELSE
  runBase := runSec;              (* 上電後第一個週期壓縮機一定停止 → 帶入斷電前的累計 *)
END_IF;
waitTmr(IN := st = E_Defrost#WAIT_OFF, PT := T#10s);
heatTmr(IN := st = E_Defrost#HEATING, PT := T#20m);
dripTmr(IN := st = E_Defrost#DRIP, PT := T#2m);
doorTmr(IN := door_open, PT := T#10m);
door_alarm := doorTmr.Q;

IF NOT hp_ok THEN
  hp_alarm := TRUE;
ELSIF reset_pb THEN
  hp_alarm := FALSE;
END_IF;
IF reset_pb THEN
  defrost_fault := FALSE;
END_IF;

IF room_temp >= -17.0 THEN
  callCool := TRUE;
ELSIF room_temp <= -19.0 THEN
  callCool := FALSE;
END_IF;

CASE st OF
  E_Defrost#COOLING:
    IF compressor AND runSec >= DEFROST_EVERY THEN
      runSec := 0;
      st := E_Defrost#WAIT_OFF;
    END_IF;
  E_Defrost#WAIT_OFF:
    IF waitTmr.Q THEN
      st := E_Defrost#HEATING;
    END_IF;
  E_Defrost#HEATING:
    IF evap_temp >= 8.0 THEN
      st := E_Defrost#DRIP;
    ELSIF heatTmr.Q THEN
      defrost_fault := TRUE;
      st := E_Defrost#DRIP;
    END_IF;
  E_Defrost#DRIP:
    IF dripTmr.Q THEN
      defrost_count := defrost_count + 1;
      st := E_Defrost#COOLING;
    END_IF;
END_CASE;

defrosting := st <> E_Defrost#COOLING;
heater := st = E_Defrost#HEATING;

IF hp_alarm OR defrosting THEN
  compressor := FALSE;
ELSIF compressor THEN
  IF NOT callCool AND minRun.Q THEN
    compressor := FALSE;
  END_IF;
ELSIF callCool AND offTmr.Q THEN
  compressor := TRUE;
END_IF;

IF NOT compressor THEN
  fanOn := FALSE;
ELSIF evap_temp <= -10.0 OR fanTmr.Q THEN
  fanOn := TRUE;
END_IF;
evap_fan := fanOn AND NOT door_open;
END_PROGRAM
