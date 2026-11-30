(* A2b 範例:日期時間型別、型別化計數器與 LTON *)
PROGRAM DateTimeDemo
VAR
    start_tod : TOD := TOD#08:00:00;
    now_tod   : TIME_OF_DAY;
    today     : DATE := D#2026-11-30;
    stamp     : DT;
    shift_len : TIME := T#8h;
    elapsed   : TIME;
    long_t    : LTIME := LTIME#1500ms;
    msg       : STRING;
    run       : BOOL := TRUE;
    pulses    : CTU_DINT;
    delay     : LTON;
    done      : BOOL;
END_VAR
now_tod := ADD_TOD_TIME(start_tod, T#1h30m);
stamp := CONCAT_DATE_TOD(today, now_tod);
elapsed := SUB_TOD_TOD(now_tod, start_tod);
msg := TOD_TO_STRING(now_tod);
pulses(CU := run, PV := 100000);
delay(IN := run, PT := long_t);
done := delay.Q AND elapsed < shift_len;
END_PROGRAM
