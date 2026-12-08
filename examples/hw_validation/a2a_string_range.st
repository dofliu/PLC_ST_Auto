(* 實機驗證 HV-A2(A2a):字串函式的位置超出範圍時各平台怎麼處理?
   in_range 是對照組(各平台都應得 'BC')。out_mid 的起始位置 5 超出 'ABC' 長度。
   虛擬 PLC:執行期錯誤「string position P=5 out of range 1..3」並停止(刻意比實機嚴格,讓問題在模擬就浮現)
   CODESYS:回傳空字串 '';TIA Portal:回傳空字串並令 ENO = FALSE(依手冊,待確認) *)
PROGRAM A2a_StringRange
VAR
    src : STRING := 'ABC';
    in_range : STRING;
    out_mid : STRING;
END_VAR
in_range := MID(src, 2, 2);
out_mid := MID(src, 2, 5);
END_PROGRAM
