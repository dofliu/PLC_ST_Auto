PROGRAM LightingSchedule
VAR_INPUT
  rtc_tod : TOD;
  workday : BOOL;
  lux_low : BOOL;
  manual : BOOL;
END_VAR
VAR_OUTPUT
  light_main : BOOL;
  light_night : BOOL;
END_VAR
VAR
  dark_on_t : TON;    (* 暗滿 60 s 成立 *)
  dark_off_t : TON;   (* 亮滿 60 s 解除 *)
  dark : BOOL;
  man_edge : R_TRIG;
  man_t : TOF;        (* 手動延長 30 分鐘,再按重新計時 *)
  in_work : BOOL;
END_VAR

dark_on_t(IN := lux_low AND NOT dark, PT := T#60s);
dark_off_t(IN := NOT lux_low AND dark, PT := T#60s);
IF dark_on_t.Q THEN
  dark := TRUE;
ELSIF dark_off_t.Q THEN
  dark := FALSE;
END_IF;

man_edge(CLK := manual);
man_t(IN := man_edge.Q, PT := T#30m);

in_work := workday AND rtc_tod >= TOD#07:30:00 AND rtc_tod < TOD#18:00:00;
light_main := (in_work AND dark) OR man_t.Q;
light_night := rtc_tod >= TOD#18:00:00 OR rtc_tod < TOD#06:00:00;
END_PROGRAM
