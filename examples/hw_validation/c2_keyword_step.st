(* 實機驗證 HV-K10(C2 可攜性):以 IEC 關鍵字 / 常見 FB 名稱當變數名稱,目標編譯器接不接受?
   step 是 IEC 61131-3 SFC 關鍵字(STEP),matiec / OpenPLC 編譯失敗;虛擬 PLC 執行正常但 check 會警告。
   虛擬 PLC:3 次掃描後 step = 3
   預期:CODESYS / TIA 可能接受也可能拒絕 —— 請記錄編譯器訊息。 *)
PROGRAM C2_KeywordStep
VAR
    step : INT := 0;
END_VAR
IF step < 100 THEN
    step := step + 1;
END_IF;
END_PROGRAM
