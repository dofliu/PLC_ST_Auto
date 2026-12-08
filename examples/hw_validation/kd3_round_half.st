(* 實機驗證 HV-K3(KD3):REAL_TO_INT 遇到剛好 .5 時怎麼捨入?
   虛擬 PLC(遠離零):pos_25 = 3、neg_25 = -3、pos_35 = 4、pos_24 = 2、pos_26 = 3
   matiec(銀行家捨入,四捨六入五成雙):pos_25 = 2、neg_25 = -2、pos_35 = 4、pos_24 = 2、pos_26 = 3
   若結果是 2 / -2 / 3 / 2 / 2,代表該平台是無條件捨去(TRUNC),請一併記錄。 *)
PROGRAM KD3_RoundHalf
VAR
    a : REAL := 2.5;
    b : REAL := -2.5;
    c : REAL := 3.5;
    d : REAL := 2.4;
    e : REAL := 2.6;
    pos_25 : INT;
    neg_25 : INT;
    pos_35 : INT;
    pos_24 : INT;
    pos_26 : INT;
END_VAR
pos_25 := REAL_TO_INT(a);
neg_25 := REAL_TO_INT(b);
pos_35 := REAL_TO_INT(c);
pos_24 := REAL_TO_INT(d);
pos_26 := REAL_TO_INT(e);
END_PROGRAM
