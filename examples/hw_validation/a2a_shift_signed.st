(* 實機驗證 HV-A1(A2a):有號整數 SHR 是算術右移(補符號位元)還是邏輯右移(補 0)?
   另外確認 BYTE 位移/旋轉依 8 位元寬度截斷。
   虛擬 PLC(算術右移,同 CODESYS / TwinCAT):shr_neg = -4、shl_byte = 2、rol_byte = 3、ror_byte = 96
   邏輯右移的平台:shr_neg = 16380(16#3FFC);BYTE 結果各平台應相同。 *)
PROGRAM A2a_ShiftSigned
VAR
    neg : INT := -16;
    bv : BYTE := 16#81;
    shr_neg : INT;
    shl_byte : BYTE;
    rol_byte : BYTE;
    ror_byte : BYTE;
END_VAR
shr_neg := SHR(IN := neg, N := 2);
shl_byte := SHL(IN := bv, N := 1);
rol_byte := ROL(IN := bv, N := 1);
ror_byte := ROR(IN := bv, N := 2);
END_PROGRAM
