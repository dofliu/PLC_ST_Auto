(* 實機驗證 HV-K9(KD9):兩個 INT 相乘的中間結果,在轉成 DINT 之前會不會先在 INT 範圍回繞?
   300 * 300 = 90000 超過 INT 上限 32767。
   虛擬 PLC(中間值不回繞,同 CODESYS 32 位元暫存器):wide = 90000、narrow = 24464
   matiec / 依 IEC 型別規則(INT * INT 結果為 INT):wide = 24464、narrow = 24464
   narrow 直接存回 INT,各實作都應為 24464(或依平台溢位設定報錯)。 *)
PROGRAM KD9_IntIntermediate
VAR
    a : INT := 300;
    b : INT := 300;
    wide : DINT;
    narrow : INT;
END_VAR
wide := INT_TO_DINT(a * b);
narrow := a * b;
END_PROGRAM
