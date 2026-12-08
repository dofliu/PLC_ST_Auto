(* 實機驗證 HV-K11(C1/M30):TON 的 Q 在 IN 上升緣後第幾次掃描成立?題庫參考解的時序以此為準。
   請把工作(Task)設成固定週期 10 ms 執行。PT = T#50ms;程式第 1 次掃描把 IN 設為 TRUE,
   數到 Q 成立為止的掃描次數存在 q_scan。tof_q0 為 TOF 在 IN 一開始就是 FALSE 時第一次掃描的 Q。
   虛擬 PLC(scan 10 ms):q_scan = 6、tof_q0 = FALSE(IN 上升的第 1 次掃描 ET 為 0,第 6 次掃描 ET 達 50 ms)
   實機依系統時間計時,q_scan 可能差 ±1(5 或 7)。若差 2 以上,題庫情境的週期期望值需調整。 *)
PROGRAM C1_TonCycles
VAR
    scans : INT := 0;
    q_scan : INT := 0;
    t1 : TON;
    t2 : TOF;
    tof_q0 : BOOL;
END_VAR
scans := scans + 1;
t1(IN := TRUE, PT := T#50ms);
t2(IN := FALSE, PT := T#50ms);
IF scans = 1 THEN
    tof_q0 := t2.Q;
END_IF;
IF t1.Q AND q_scan = 0 THEN
    q_scan := scans;
END_IF;
IF scans > 1000 THEN
    scans := 1000;
END_IF;
END_PROGRAM
