(* 實機驗證 HV-K1(KD1):CTD 遞減到 0 以下時 CV 停在 0,還是繼續遞減為負數?
   程式自行產生脈衝,不需要接線:第 1 次掃描 LD 載入 PV=2,第 2/4/6/8 次掃描各一個 CD 上升緣(共 4 個)。
   約 20 次掃描後讀取 cv_out / q_out。
   虛擬 PLC(依 IEC 文字 CV > PVmin):cv_out = -2、q_out = TRUE
   matiec / CODESYS 標準庫(停在 0):cv_out = 0、q_out = TRUE *)
PROGRAM KD1_CtdLowerBound
VAR
    scans : INT := 0;
    ld_pulse : BOOL;
    cd_pulse : BOOL;
    down : CTD;
    cv_out : INT;
    q_out : BOOL;
    finished : BOOL;
END_VAR
IF scans < 20 THEN
    scans := scans + 1;
END_IF;
ld_pulse := scans = 1;
cd_pulse := (scans >= 2) AND (scans <= 8) AND ((scans MOD 2) = 0);
down(CD := cd_pulse, LD := ld_pulse, PV := 2);
cv_out := down.CV;
q_out := down.Q;
finished := scans >= 20;
END_PROGRAM
