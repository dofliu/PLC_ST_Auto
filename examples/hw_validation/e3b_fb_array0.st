(* 實機驗證 HV-R11 / HV-S10(E3b):自訂 FB 實例陣列 —— 每個元素是獨立實例,各自保存狀態。
   陣列下界為 0,所以 L5X(Add-On Instruction 標籤陣列,呼叫 FB_Cnt(ax[i]))、SCL(多重背景陣列)、PLCopen 都能匯出。
   程式自己產生 10 次致能:第 i 個元素從第 i + 1 次掃描起才致能,10 次後停止,結果之後保持不變。
   下載後冷啟動(或 Reset cold)再 RUN,讀取四個輸出。
   預期(所有支援 FB 實例陣列的實作):q_sum = 34(10 + 9 + 8 + 7)、q_first = 10、q_last = 7、q_done = TRUE
   若 q_first = q_last:各元素共用同一個實例(平台不支援實例陣列,或呼叫被改寫錯誤)。 *)
FUNCTION_BLOCK FB_Cnt
VAR_INPUT
    Go : BOOL;
END_VAR
VAR_OUTPUT
    Cnt : INT;
    Done : BOOL;
END_VAR
IF Go THEN
    Cnt := Cnt + 1;
END_IF;
Done := Cnt >= 5;
END_FUNCTION_BLOCK

PROGRAM E3B_FbArray0
VAR_OUTPUT
    q_sum : INT;
    q_first : INT;
    q_last : INT;
    q_done : BOOL;
END_VAR
VAR
    scans : INT := 0;
    run : BOOL;
    ax : ARRAY[0..3] OF FB_Cnt;
    i : INT;
    nDone : INT;
END_VAR
run := scans < 10;
IF run THEN
    scans := scans + 1;
END_IF;
q_sum := 0;
nDone := 0;
FOR i := 0 TO 3 DO
    ax[i](Go := run AND scans > i);
    q_sum := q_sum + ax[i].Cnt;
    IF ax[i].Done THEN
        nDone := nDone + 1;
    END_IF;
END_FOR;
q_first := ax[0].Cnt;
q_last := ax[3].Cnt;
q_done := nDone = 4;
END_PROGRAM
