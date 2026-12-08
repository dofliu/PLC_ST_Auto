(* 實機驗證 HV-K6(KD6):DINT_TO_TIME / TIME_TO_DINT 的整數單位是毫秒還是秒?
   IEC 61131-3 第 3 版沒有定義,屬實作定義;LLM 產生的程式常寫 DINT_TO_TIME(毫秒數)。
   虛擬 PLC(同 CODESYS / TwinCAT / Siemens,毫秒):t_out = T#1s500ms、ms_out = 2000、unit_is_ms = TRUE
   matiec(秒):t_out = T#25m、ms_out = 2、unit_is_ms = FALSE *)
PROGRAM KD6_DintToTime
VAR
    raw : DINT := 1500;
    t_out : TIME;
    ms_out : DINT;
    unit_is_ms : BOOL;
END_VAR
t_out := DINT_TO_TIME(raw);
ms_out := TIME_TO_DINT(T#2s);
unit_is_ms := t_out = T#1500ms;
END_PROGRAM
