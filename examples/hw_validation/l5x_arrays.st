(* 實機驗證 HV-R2(M29)/ HV-R4(M36):Studio 5000 匯入 L5X 的陣列相關寫法。
   - m 是二維陣列:匯出為 Tag 屬性 Dimensions="2 3"(空白分隔),請確認 Studio 5000 是否接受(或要求逗號 "2,3")。
   - 陣列整體賦值 m_copy := m、snap := hist 匯出時改寫為 COP(來源[0..], 目的[0..], 元素數)。
   - ShiftReg 轉成 Add-On Instruction,buf 是陣列 InOut 參數(Dimensions="5"、Usage="InOut")。
   程式自行產生資料,不需要接線;5 次掃描以後讀取:
   虛擬 PLC:m_sum = 7、snap0 = 50、snap4 = 10、hist_len_ok = TRUE *)
FUNCTION_BLOCK ShiftReg
VAR_INPUT
    nv : INT;
END_VAR
VAR_IN_OUT
    buf : ARRAY[0..4] OF INT;
END_VAR
VAR
    i : INT;
END_VAR
FOR i := 4 TO 1 BY -1 DO
    buf[i] := buf[i - 1];
END_FOR;
buf[0] := nv;
END_FUNCTION_BLOCK

PROGRAM Main
VAR
    scans : INT := 0;
    m : ARRAY[0..1, 0..2] OF INT := [1, 2, 3, 4, 5, 6];
    m_copy : ARRAY[0..1, 0..2] OF INT;
    hist : ARRAY[0..4] OF INT;
    snap : ARRAY[0..4] OF INT;
    sh : ShiftReg;
    m_sum : INT;
    snap0 : INT;
    snap4 : INT;
    hist_len_ok : BOOL;
END_VAR
IF scans < 5 THEN
    scans := scans + 1;
    sh(nv := scans * 10, buf := hist);
END_IF;
snap := hist;
m_copy := m;
m_sum := m_copy[0, 0] + m_copy[1, 2];
snap0 := snap[0];
snap4 := snap[4];
hist_len_ok := (snap[1] = 40) AND (snap[3] = 20);
END_PROGRAM
