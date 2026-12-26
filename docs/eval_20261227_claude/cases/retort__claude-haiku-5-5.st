(* ASSUMPTIONS:
   - start_pb、reset_pb 為 NO 按鈕,TRUE=按下;斷線=FALSE。啟動與復歸皆以上升緣作用(每次按下只觸發一次)。
   - stop_ok 為 NC 停止按鈕,TRUE=未按下;斷線=FALSE。斷線時視同停止,運轉中會進入 ALARM。
   - estop_ok 為 NC 急停迴路,TRUE=急停未按下;斷線=FALSE。安全迴路由 backup 獨立執行,程式內以 FALSE 為故障安全預設。
   - door_closed 為 NO 釜門關閉極限開關,TRUE=已關閉;斷線=FALSE。安全迴路由 backup 獨立執行。
   - 溫度 temp 單位 °C、壓力 press 單位 bar,皆由類比模組換算為 REAL,且斷線或超範圍不在本程式內另行偵測。
   - 本程式以 Logix 不支援的列舉 TYPE 改用 INT 常數編碼狀態(0=IDLE,1=COMEUP,2=HOLD,3=COOL,4=VENT,5=DONE,6=ALARM),CASE 以整數字面值判斷。
   - 循環任務固定為 100 ms;hold_s 以掃描次數累計(每掃描 +100 ms),與實際時間誤差為 0,不使用每秒重設的計時器。
   - 蒸汽閥、冷卻水閥、洩壓閥、門鎖、燈號皆為直接驅動之數位輸出,閥門回授未在程式中檢查。
   - 斷電後重新上電時,運轉中狀態(COMEUP、HOLD、COOL、VENT)強制轉入 ALARM;DONE 轉為 IDLE;ALARM 與 IDLE 保持原狀態。state_no 與 hold_s 皆為 RETAIN。
   - ALARM 的復歸需在 estop_ok、stop_ok、door_closed 恢復且 press < 0.1 bar 之後,再按一次 reset_pb(上升緣)。
   - COMEUP 的 20 分鐘逾時計時器 tComeUp 為 TON(PT=1200000 ms),僅在 COMEUP 狀態內計時,離開狀態即重置。
   - 蒸汽閥於 HOLD 採兩點控制並保持中間區原狀;冷卻水閥於 COOL 開啟,於 VENT 關閉。
*)
PROGRAM Retort
VAR_INPUT
  start_pb : BOOL; (* 啟動按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  stop_ok : BOOL; (* 停止按鈕 [NC; TRUE=未按下; 斷線=FALSE] *)
  estop_ok : BOOL; (* 急停迴路 [NC; TRUE=急停未按下; 斷線=FALSE; 安全=backup] *)
  reset_pb : BOOL; (* 復歸按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
  door_closed : BOOL; (* 釜門關閉極限開關 [NO; TRUE=已關閉; 斷線=FALSE; 安全=backup] *)
  temp : REAL; (* 釜內溫度 °C(類比模組已換算) *)
  press : REAL; (* 釜內壓力 bar(類比模組已換算) *)
END_VAR
VAR_OUTPUT
  steam_valve : BOOL; (* 蒸汽閥 *)
  water_valve : BOOL; (* 冷卻水閥 *)
  vent_valve : BOOL; (* 洩壓閥 *)
  door_lock : BOOL; (* 釜門鎖 *)
  run_lamp : BOOL; (* 運轉燈 *)
  done_lamp : BOOL; (* 完成燈 *)
  alarm_lamp : BOOL; (* 警報燈 *)
END_VAR
VAR RETAIN
  hold_s : DINT := 0; (* 有效殺菌時間(秒) *)
END_VAR
VAR RETAIN
  state_no : INT := 0; (* 0=IDLE 1=COMEUP 2=HOLD 3=COOL 4=VENT 5=DONE 6=ALARM *)
END_VAR
VAR
  init_done : BOOL; (* 首次掃描旗標(上電後為 FALSE) *)
  start_prev : BOOL; (* 啟動按鈕前一掃描狀態 *)
  reset_prev : BOOL; (* 復歸按鈕前一掃描狀態 *)
  start_pulse : BOOL; (* 啟動上升緣 *)
  reset_pulse : BOOL; (* 復歸上升緣 *)
  safe_ok : BOOL; (* 急停、停止、門關閉皆正常 *)
  running : BOOL; (* 運轉中狀態 *)
  hold_ms : DINT; (* 殺菌時間毫秒累計餘數 *)
  tComeUp : TON; (* 升溫逾時計時器 *)
END_VAR
VAR CONSTANT
  SCAN_MS : DINT := 100; (* 循環任務週期 ms *)
  COMEUP_LIMIT_MS : DINT := 1200000; (* 升溫逾時 20 分鐘 *)
  HOLD_TARGET_S : DINT := 900; (* 有效殺菌時間目標 秒 *)
  TEMP_HOLD_START : REAL := 121.0; (* 進入殺菌門檻 °C *)
  TEMP_HOLD_ACC : REAL := 121.0; (* 殺菌時間累計門檻 °C *)
  TEMP_STEAM_ON : REAL := 121.5; (* 蒸汽開啟門檻 °C *)
  TEMP_STEAM_OFF : REAL := 123.0; (* 蒸汽關閉門檻 °C *)
  TEMP_COOL_END : REAL := 40.0; (* 冷卻結束溫度 °C *)
  PRESS_SAFE : REAL := 0.1; (* 安全壓力 bar *)
END_VAR

(* 上升緣(邏輯實作) *)
start_pulse := start_pb AND NOT start_prev;
start_prev := start_pb;
reset_pulse := reset_pb AND NOT reset_prev;
reset_prev := reset_pb;

(* 安全條件與運轉中判斷 *)
safe_ok := estop_ok AND stop_ok AND door_closed;
running := (state_no = 1) OR (state_no = 2) OR (state_no = 3) OR (state_no = 4);

(* 計時器每掃描呼叫一次,於 COMEUP 外重置 *)
tComeUp(IN := (state_no = 1), PT := COMEUP_LIMIT_MS);

(* 上電首次掃描:運轉中斷電 -> ALARM;完成 -> IDLE *)
IF NOT init_done THEN
  init_done := TRUE;
  IF running THEN
    state_no := 6;
  ELSIF state_no = 5 THEN
    state_no := 0;
  END_IF;
  hold_ms := 0;
END_IF;

(* 運轉中任一安全條件喪失 -> 同一掃描進入 ALARM *)
IF running AND NOT safe_ok THEN
  state_no := 6;
END_IF;

CASE state_no OF
  0: (* IDLE 待機 *)
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := FALSE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;
    IF start_pulse AND safe_ok AND (press < PRESS_SAFE) THEN
      hold_s := 0;
      hold_ms := 0;
      state_no := 1;
    END_IF;

  1: (* COMEUP 升溫 *)
    steam_valve := TRUE;
    water_valve := FALSE;
    vent_valve := FALSE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;
    IF temp >= TEMP_HOLD_START THEN
      state_no := 2;
    ELSIF tComeUp.Q THEN
      state_no := 6;
    END_IF;

  2: (* HOLD 殺菌 *)
    (* 蒸汽兩點控制:<121.5 開,>123.0 關,中間保持 *)
    IF temp < TEMP_STEAM_ON THEN
      steam_valve := TRUE;
    ELSIF temp > TEMP_STEAM_OFF THEN
      steam_valve := FALSE;
    END_IF;
    water_valve := FALSE;
    vent_valve := FALSE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;
    (* 僅在溫度 >= 121.0 時累計,低於時暫停(不歸零) *)
    IF temp >= TEMP_HOLD_ACC THEN
      hold_ms := hold_ms + SCAN_MS;
      IF hold_ms >= 1000 THEN
        hold_ms := hold_ms - 1000;
        hold_s := hold_s + 1;
      END_IF;
    END_IF;
    IF hold_s >= HOLD_TARGET_S THEN
      state_no := 3;
    END_IF;

  3: (* COOL 冷卻 *)
    steam_valve := FALSE;
    water_valve := TRUE;
    vent_valve := FALSE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;
    IF temp <= TEMP_COOL_END THEN
      state_no := 4;
    END_IF;

  4: (* VENT 洩壓 *)
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := TRUE;
    done_lamp := FALSE;
    alarm_lamp := FALSE;
    IF press < PRESS_SAFE THEN
      state_no := 5;
    END_IF;

  5: (* DONE 完成 *)
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := FALSE;
    done_lamp := TRUE;
    alarm_lamp := FALSE;
    IF reset_pulse THEN
      state_no := 0;
    END_IF;

  6: (* ALARM 異常 *)
    steam_valve := FALSE;
    water_valve := FALSE;
    vent_valve := TRUE;
    done_lamp := FALSE;
    alarm_lamp := TRUE;
    IF (press < PRESS_SAFE) AND safe_ok AND reset_pulse THEN
      state_no := 0;
    END_IF;

  ELSE
    state_no := 6;
END_CASE;

(* 門鎖:COMEUP/HOLD/COOL/VENT 或壓力 >= 0.1 bar 時鎖住 *)
door_lock := (state_no = 1) OR (state_no = 2) OR (state_no = 3) OR (state_no = 4) OR (press >= PRESS_SAFE);

(* 運轉燈:COMEUP/HOLD/COOL/VENT *)
run_lamp := (state_no = 1) OR (state_no = 2) OR (state_no = 3) OR (state_no = 4);
END_PROGRAM
