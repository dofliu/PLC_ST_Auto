(* ASSUMPTIONS:
   - 庫溫、蒸發器溫度已換算為 °C (REAL);感測器斷線時數值無效,本程式不做斷線判斷。
   - 任務週期固定為 500 ms(CYCLE_S = 0.5 s),累計運轉時間以每掃描加 0.5 s 計算,不使用每秒自動重設的計時器,誤差為 0。
   - 庫門開關 door_open:NO 接點,TRUE = 門打開,斷線視為 FALSE(門關)。
   - 壓縮機高壓開關 hp_ok:NC 接點,TRUE = 壓力正常,FALSE(跳脫或斷線)= 壓縮機立即停止並鎖定 hp_alarm,斷線視為故障(fail-safe)。
   - 復歸按鈕 reset_pb:NO 接點,TRUE = 按下,以上升緣清除 hp_alarm(需 hp_ok 已恢復)與 defrost_fault。
   - 未設急停迴路輸入;程式不包含急停/安全迴路,安全停機須由硬體接觸器迴路實現。
   - 壓縮機接觸器與電熱器、風扇輸出為 TRUE 時動作,無回授確認(無接觸器輔助接點檢查)。
   - 除霜加熱 20 分鐘逾時仍未達 8.0 °C 時,defrost_fault = TRUE 並繼續進入滴水步驟;defrost_count 於每次完成整個除霜程序(含滴水)時加 1,包括有 defrost_fault 的除霜。
   - 壓縮機停止後的 3 分鐘最小停機時間於 PLC 上電後由計時器重新計算(上電視為停機狀態)。
   - 除霜(a)~(c)期間與除霜結束後的停機時間都計入壓縮機停機 3 分鐘計時。
   - 高壓跳脫與開始除霜不受 5 分鐘最小運轉限制;僅庫溫到達停機受 5 分鐘限制。
   - 6 小時累計運轉時間(斷電保持)於壓縮機運轉中達到門檻時立即開始除霜並歸零。
   - 蒸發器風扇於壓縮機運轉且(蒸發器溫度 ≤ -10.0 °C 或 壓縮機已運轉 3 分鐘)且庫門關閉時運轉。
*)
PROGRAM ColdRoom
VAR_INPUT
  room_temp : REAL; (* 庫溫 °C *)
  evap_temp : REAL; (* 蒸發器溫度 °C *)
  door_open : BOOL; (* 庫門開啟 [NO; TRUE=門打開; 斷線=FALSE] *)
  hp_ok : BOOL; (* 壓縮機高壓開關 [NC; TRUE=壓力正常; 斷線=FALSE; 安全=backup] *)
  reset_pb : BOOL; (* 復歸按鈕 [NO; TRUE=按下; 斷線=FALSE] *)
END_VAR
VAR_OUTPUT
  compressor : BOOL; (* 壓縮機接觸器 *)
  evap_fan : BOOL; (* 蒸發器風扇 *)
  heater : BOOL; (* 除霜電熱器 *)
  defrosting : BOOL; (* 除霜中 *)
  defrost_fault : BOOL; (* 除霜逾時 *)
  hp_alarm : BOOL; (* 高壓警報(保持) *)
  door_alarm : BOOL; (* 庫門開啟過久 *)
END_VAR
VAR RETAIN
  defrost_count : INT := 0; (* 完成的除霜次數(斷電保持) *)
END_VAR
VAR RETAIN
  run_total_s : REAL := 0.0; (* 壓縮機累計運轉時間 s(斷電保持) *)
END_VAR
VAR CONSTANT
  cool_on_c : REAL := -17.0; (* 開始製冷門檻 °C *)
  cool_off_c : REAL := -19.0; (* 停止製冷門檻 °C *)
  fan_on_c : REAL := -10.0; (* 風扇啟動蒸發器溫度 °C *)
  def_end_c : REAL := 8.0; (* 除霜結束蒸發器溫度 °C *)
  cycle_s : REAL := 0.5; (* 任務週期 s *)
  defrost_interval_s : REAL := 21600.0; (* 除霜累計運轉門檻 s (6 h) *)
END_VAR
VAR
  (* 狀態: 0=待機, 10=製冷, 20=除霜停機, 30=電熱器加熱, 40=滴水 *)
  state_no : INT := 0;
  cool_req : BOOL := FALSE; (* 製冷需求(遲滯) *)
  rise_reset : R_TRIG;
  t_off_min : TON; (* 壓縮機停機計時 3 min *)
  t_run5 : TON; (* 壓縮機最小運轉 5 min *)
  t_run3 : TON; (* 風扇延遲 3 min *)
  t_door : TON; (* 庫門開啟 10 min *)
  t_def_wait : TON; (* 除霜停機 10 s *)
  t_heat : TON; (* 除霜加熱上限 20 min *)
  t_drip : TON; (* 滴水 2 min *)
END_VAR

(* ---- 計時器與邊緣偵測(每掃描呼叫一次,不放在 IF/CASE 內) ---- *)
rise_reset(CLK := reset_pb);
t_off_min(IN := NOT (state_no = 10), PT := T#3m);
t_run5(IN := state_no = 10, PT := T#5m);
t_run3(IN := state_no = 10, PT := T#3m);
t_door(IN := door_open, PT := T#10m);
t_def_wait(IN := state_no = 20, PT := T#10s);
t_heat(IN := state_no = 30, PT := T#20m);
t_drip(IN := state_no = 40, PT := T#2m);

(* ---- 高壓警報鎖定:hp_ok 為 FALSE 立即置位,恢復後按 reset_pb 清除 ---- *)
IF NOT hp_ok THEN
  hp_alarm := TRUE;
ELSIF rise_reset.Q THEN
  hp_alarm := FALSE;
END_IF;

(* ---- 除霜逾時故障:按 reset_pb 清除 ---- *)
IF rise_reset.Q THEN
  defrost_fault := FALSE;
END_IF;

(* ---- 庫溫控制遲滯 ---- *)
IF room_temp >= cool_on_c THEN
  cool_req := TRUE;
ELSIF room_temp <= cool_off_c THEN
  cool_req := FALSE;
END_IF;

(* ---- 狀態機 ---- *)
CASE state_no OF
  0: (* 待機:停 3 分鐘後、無高壓鎖定、有製冷需求才啟動 *)
    IF cool_req AND t_off_min.Q AND hp_ok AND NOT hp_alarm THEN
      state_no := 10;
    END_IF;

  10: (* 製冷運轉 *)
    IF NOT hp_ok THEN
      state_no := 0; (* 高壓跳脫:同一掃描停機 *)
    ELSE
      run_total_s := run_total_s + cycle_s;
      IF run_total_s >= defrost_interval_s THEN
        run_total_s := 0.0; (* 運轉中開始除霜,累計歸零 *)
        state_no := 20;
      ELSIF (NOT cool_req) AND t_run5.Q THEN
        state_no := 0; (* 庫溫到達,已運轉至少 5 min *)
      END_IF;
    END_IF;

  20: (* 除霜a:壓縮機與風扇停止,等 10 s *)
    IF t_def_wait.Q THEN
      state_no := 30;
    END_IF;

  30: (* 除霜b:電熱器加熱,直到蒸發器 >= 8.0 °C 或 20 min *)
    IF evap_temp >= def_end_c THEN
      state_no := 40;
    ELSIF t_heat.Q THEN
      defrost_fault := TRUE; (* 逾時故障,不停機 *)
      state_no := 40;
    END_IF;

  40: (* 除霜c:電熱器關閉,滴水 2 min *)
    IF t_drip.Q THEN
      defrost_count := defrost_count + 1;
      state_no := 0; (* 回到庫溫控制,仍受停機 3 min 限制 *)
    END_IF;

  ELSE
    state_no := 0;
END_CASE;

(* ---- 輸出 ---- *)
compressor := (state_no = 10) AND hp_ok;
evap_fan := (state_no = 10) AND (NOT door_open) AND ((evap_temp <= fan_on_c) OR t_run3.Q);
heater := (state_no = 30);
defrosting := (state_no = 20) OR (state_no = 30) OR (state_no = 40);
door_alarm := t_door.Q;

END_PROGRAM
