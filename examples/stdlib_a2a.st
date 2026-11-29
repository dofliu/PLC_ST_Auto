(* A2a:常用標準函式示範 —— 跑馬燈(BYTE ROL)、指撥開關 BCD 輸入 / 七段顯示 BCD 輸出、
   條碼字串解析(FIND / MID / CONCAT / STRING(n))、MUX 配方選擇 *)
PROGRAM StdlibDemo
VAR_INPUT
    run : BOOL;                         (* 跑馬燈啟動 *)
    thumb : WORD := 16#0123;            (* 指撥開關(BCD,3 位數) *)
    recipe : INT := 1;                  (* 配方編號 0..2 *)
END_VAR
VAR_OUTPUT
    lamps : BYTE := 16#01;              (* 8 顆指示燈 *)
    seg : WORD;                         (* 七段顯示器(BCD) *)
    speed : INT;                        (* 依配方的速度設定 *)
    lot : STRING(8);                    (* 條碼中的批號(最多 8 字元) *)
    label : STRING(20);
END_VAR
VAR
    tick : TON;
    preset : INT;
    code : STRING := 'PN=A17;LOT=2611290042;';
    p : INT;
END_VAR
tick(IN := run AND NOT tick.Q, PT := T#30ms);
IF tick.Q THEN
    lamps := ROL(lamps, 1);             (* 8 位元旋轉:16#80 → 16#01 *)
END_IF;
preset := BCD_TO_INT(thumb);            (* 16#0123 → 123 *)
seg := INT_TO_BCD(LIMIT(0, preset * 2, 9999));
speed := MUX(LIMIT(0, recipe, 2), 300, 900, 1500);
p := FIND(code, 'LOT=');
IF p > 0 THEN
    lot := MID(code, 10, p + 4);        (* 10 位數批號,STRING(8) 只保留前 8 字元 *)
END_IF;
label := CONCAT('LOT ', lot, ' / ', INT_TO_STRING(speed));
END_PROGRAM
