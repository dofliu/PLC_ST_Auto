(* 實機驗證 HV-P1(matiec 缺陷 M-D5):TIME 加總剛好整秒時比較結果是否正確?
   matiec 的 __normalize_timespec 以 tv_nsec > 1000000000 判斷進位,剛好 1 秒時不進位,
   因此 OpenPLC Runtime(以 matiec 編譯)預期 ge_1s = FALSE、eq_1s = FALSE。
   虛擬 PLC 與其他平台:ge_1s = TRUE、eq_1s = TRUE、diff_ok = TRUE(減法各實作都正確)。 *)
PROGRAM MD5_TimeSum
VAR
    half : TIME := T#500ms;
    total : TIME;
    ge_1s : BOOL;
    eq_1s : BOOL;
    diff_ok : BOOL;
END_VAR
total := half + half;
ge_1s := total >= T#1s;
eq_1s := total = T#1s;
diff_ok := (T#1500ms - half) = T#1s;
END_PROGRAM
