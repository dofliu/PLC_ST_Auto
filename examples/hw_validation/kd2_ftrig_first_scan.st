(* 實機驗證 HV-K2(KD2):F_TRIG 在第一次掃描、CLK 一開始就是 FALSE 時,Q 會不會輸出一次 TRUE?
   (R_TRIG 對照:CLK 一開始就是 TRUE 時第一次掃描 Q = TRUE,各實作一致。)
   ft_fired / rt_fired 是栓鎖:只要曾經輸出過 TRUE 就保持 TRUE。下載後冷啟動(或 Reset cold)再 RUN,讀取四個輸出。
   虛擬 PLC(避免開機誤觸發):ft_first = FALSE、ft_fired = FALSE、rt_first = TRUE、rt_fired = TRUE
   matiec(IEC 文字 M 初值 FALSE):ft_first = TRUE、ft_fired = TRUE、rt_first = TRUE、rt_fired = TRUE *)
PROGRAM KD2_FtrigFirstScan
VAR
    scans : INT := 0;
    ft : F_TRIG;
    rt : R_TRIG;
    ft_first : BOOL;
    ft_fired : BOOL;
    rt_first : BOOL;
    rt_fired : BOOL;
END_VAR
ft(CLK := FALSE);
rt(CLK := TRUE);
IF scans = 0 THEN
    ft_first := ft.Q;
    rt_first := rt.Q;
END_IF;
IF ft.Q THEN
    ft_fired := TRUE;
END_IF;
IF rt.Q THEN
    rt_fired := TRUE;
END_IF;
IF scans < 10 THEN
    scans := scans + 1;
END_IF;
END_PROGRAM
