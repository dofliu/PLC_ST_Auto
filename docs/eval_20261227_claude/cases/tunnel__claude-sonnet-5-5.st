(* ASSUMPTIONS:
   - Programm läuft in einem zyklischen Task mit 100 ms (alle Zeiten werden über TON-Timer gebildet).
   - co_raw: 4-20 mA = 0..27648 = 0..300 ppm; Drahtbruch = -32768 (liegt unter -1000, wird als Sensorfehler erkannt).
   - Negative Werte zwischen -1000 und 0 werden als 0 ppm behandelt (Messrauschen).
   - auto_mode: Schalter NO, TRUE = Automatik, Drahtbruch = FALSE (= Handbetrieb, Bedarf 0).
   - fire_ok: NC-Kontakt der Brandmeldezentrale, TRUE = kein Brand, FALSE = Brand oder Drahtbruch (fail-safe: Brandfall).
   - reset_pb: Taster NO, TRUE = gedrückt; Rücksetzen mit steigender Flanke, nur wirksam wenn fire_ok = TRUE.
   - fan1_ok..fan3_ok: NC-Motorschutzkontakte, TRUE = nicht ausgelöst, FALSE = ausgelöst oder Drahtbruch (Ventilator sofort AUS).
   - fan1..fan3: Schützausgang, TRUE = Ventilator EIN; keine separate Schützrückmeldung vorhanden.
   - Der Brandzustand wird gespeichert (RETAIN) und bleibt über Spannungsausfall erhalten.
   - Bei Sensorfehler und Automatik: Bedarf 2 Ventilatoren; der Hysterese-Zustand wird währenddessen gehalten.
   - Bei Sensorfehler im Handbetrieb (ohne Brand) bleibt der Bedarf 0 (Anforderung 4).
   - Auswahl: die ersten N verfügbaren Ventilatoren in der Reihenfolge fan1, fan2, fan3 (ausgefallene werden übersprungen).
   - Startabstand: mindestens 5 s zwischen zwei Starts (durch Neustart des Timers um einen Zyklus verzögert, also bis ca. 5,1 s), max. ein Start pro Zyklus; der erste Start ist sofort möglich.
   - co_alarm: CO >= 150 ppm 10 s lang setzt, CO < 140 ppm löscht (bei Sensorfehler ist co_ppm = 0, also gelöscht).
*)
PROGRAM TunnelVent
VAR_OUTPUT
  sensor_fault : BOOL; (* CO 濃度計故障 *)
  co_ppm : REAL; (* CO 濃度 ppm *)
END_VAR
VAR
  co_raw AT %IW96 : INT; (* CO 濃度計原始值(4-20 mA = 0–300 ppm) [斷線=-32768] *)
  auto_mode AT %I0.0 : BOOL; (* 自動模式選擇開關 [NO; TRUE=自動; 斷線=FALSE] *)
  fire_ok AT %I0.1 : BOOL; (* 火警受信總機接點 [NC; TRUE=沒有火警; 斷線=FALSE; 安全=backup] *)
  reset_pb AT %I0.2 : BOOL; (* 復歸按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  fan1_ok AT %I0.3 : BOOL; (* 風機 1 馬達保護 [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  fan2_ok AT %I0.4 : BOOL; (* 風機 2 馬達保護 [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  fan3_ok AT %I0.5 : BOOL; (* 風機 3 馬達保護 [NC; TRUE=未跳脫; 斷線=FALSE; 安全=backup] *)
  fan1 AT %Q0.0 : BOOL; (* 風機 1 接觸器 *)
  fan2 AT %Q0.1 : BOOL; (* 風機 2 接觸器 *)
  fan3 AT %Q0.2 : BOOL; (* 風機 3 接觸器 *)
  co_alarm AT %Q0.3 : BOOL; (* CO 過高警報 *)
  fault_lamp AT %Q0.4 : BOOL; (* 設備故障燈 *)
  fire_mode AT %Q0.5 : BOOL; (* 火警排煙模式燈 *)
END_VAR
VAR RETAIN
  fire_latch : BOOL := FALSE;
END_VAR
VAR
  rReset : R_TRIG;
  tGap : TON;
  tAlarm : TON;
  gap_active : BOOL := FALSE;
  gap_restart : BOOL := FALSE;
  can_start : BOOL := FALSE;
  start_done : BOOL := FALSE;
  level : INT := 0;
  lvl_up : INT := 0;
  lvl_down : INT := 0;
  demand : INT := 0;
  cnt : INT := 0;
  i : INT := 0;
  fok : ARRAY[1..3] OF BOOL;
  want : ARRAY[1..3] OF BOOL;
  run : ARRAY[1..3] OF BOOL;
END_VAR

(* ---- Analog scaling and sensor supervision ---- *)
sensor_fault := (co_raw < -1000) OR (co_raw > 28000);
IF sensor_fault THEN
  co_ppm := 0.0;
ELSE
  co_ppm := INT_TO_REAL(co_raw) * 300.0 / 27648.0;
  IF co_ppm < 0.0 THEN
    co_ppm := 0.0;
  END_IF;
END_IF;

(* ---- Fire latch ---- *)
rReset(CLK := reset_pb);
IF NOT fire_ok THEN
  fire_latch := TRUE;
ELSIF rReset.Q THEN
  fire_latch := FALSE;
END_IF;
fire_mode := fire_latch;

(* ---- CO level with hysteresis ---- *)
IF NOT sensor_fault THEN
  lvl_up := 0;
  IF co_ppm >= 50.0 THEN lvl_up := 1; END_IF;
  IF co_ppm >= 100.0 THEN lvl_up := 2; END_IF;
  IF co_ppm >= 150.0 THEN lvl_up := 3; END_IF;
  lvl_down := 0;
  IF co_ppm >= 40.0 THEN lvl_down := 1; END_IF;
  IF co_ppm >= 90.0 THEN lvl_down := 2; END_IF;
  IF co_ppm >= 140.0 THEN lvl_down := 3; END_IF;
  IF lvl_up > level THEN
    level := lvl_up;
  ELSIF level > lvl_down THEN
    level := lvl_down;
  END_IF;
END_IF;

(* ---- Demand ---- *)
IF fire_latch THEN
  demand := 3;
ELSIF NOT auto_mode THEN
  demand := 0;
ELSIF sensor_fault THEN
  demand := 2;
ELSE
  demand := level;
END_IF;

(* ---- Fan selection: first N available fans ---- *)
fok[1] := fan1_ok;
fok[2] := fan2_ok;
fok[3] := fan3_ok;
cnt := 0;
FOR i := 1 TO 3 DO
  want[i] := FALSE;
  IF fok[i] AND (cnt < demand) THEN
    want[i] := TRUE;
    cnt := cnt + 1;
  END_IF;
END_FOR;

(* ---- Start spacing timer ---- *)
tGap(IN := gap_active AND NOT gap_restart, PT := T#5s);
can_start := (NOT gap_active) OR tGap.Q;
gap_restart := FALSE;
start_done := FALSE;

FOR i := 1 TO 3 DO
  IF want[i] THEN
    IF NOT run[i] THEN
      IF can_start AND NOT start_done THEN
        run[i] := TRUE;
        start_done := TRUE;
        gap_active := TRUE;
        gap_restart := TRUE;
      END_IF;
    END_IF;
  ELSE
    run[i] := FALSE;
  END_IF;
END_FOR;

fan1 := run[1];
fan2 := run[2];
fan3 := run[3];

(* ---- CO alarm ---- *)
tAlarm(IN := (NOT sensor_fault) AND (co_ppm >= 150.0), PT := T#10s);
IF tAlarm.Q THEN
  co_alarm := TRUE;
ELSIF co_ppm < 140.0 THEN
  co_alarm := FALSE;
END_IF;

(* ---- Fault lamp ---- *)
fault_lamp := sensor_fault OR (NOT fan1_ok) OR (NOT fan2_ok) OR (NOT fan3_ok);

END_PROGRAM
