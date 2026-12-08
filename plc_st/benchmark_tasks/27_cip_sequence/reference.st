PROGRAM CipSequence
VAR_INPUT
  start : BOOL;
  abort : BOOL;
  temp : INT;
END_VAR
VAR_OUTPUT
  pump : BOOL;
  v_water : BOOL;
  v_caustic : BOOL;
  v_acid : BOOL;
  v_drain : BOOL;
  heater : BOOL;
  phase : INT;
  done : BOOL;
END_VAR
VAR
  start_edge : R_TRIG;
  t1 : TON;
  t3 : TON;
  t4 : TON;
  t5 : TON;
  t9 : TON;
  c_t : TON;          (* 鹼洗有效時間(溫度足夠的連續區段) *)
  c_in : BOOL;
  c_acc : TIME;       (* 先前區段累計 *)
  c_total : TIME;     (* 鹼洗有效時間總計 *)
END_VAR

start_edge(CLK := start);
t1(IN := phase = 1, PT := T#3s);
t3(IN := phase = 3, PT := T#3s);
t4(IN := phase = 4, PT := T#4s);
t5(IN := phase = 5, PT := T#3s);
t9(IN := phase = 9, PT := T#2s);

(* 鹼洗計時:溫度不足時暫停,不歸零 *)
c_in := phase = 2 AND temp >= 70;
c_t(IN := c_in, PT := T#1h);
IF c_in THEN
  c_total := c_acc + c_t.ET;
ELSE
  c_acc := c_total;
END_IF;

IF abort AND phase >= 1 AND phase <= 5 THEN
  phase := 9;
END_IF;

CASE phase OF
  0, 6:
    IF start_edge.Q THEN
      phase := 1;
    END_IF;
  1:
    IF t1.Q THEN
      phase := 2;
      c_acc := T#0s;
      c_total := T#0s;
    END_IF;
  2:
    IF c_total >= T#5s THEN
      phase := 3;
    END_IF;
  3:
    IF t3.Q THEN
      phase := 4;
    END_IF;
  4:
    IF t4.Q THEN
      phase := 5;
    END_IF;
  5:
    IF t5.Q THEN
      phase := 6;
    END_IF;
  9:
    IF t9.Q THEN
      phase := 0;
    END_IF;
END_CASE;

pump := phase >= 1 AND phase <= 5;
v_water := phase = 1 OR phase = 3 OR phase = 5;
v_caustic := phase = 2;
v_acid := phase = 4;
v_drain := phase = 9;
heater := phase = 2 AND temp < 75;
done := phase = 6;
END_PROGRAM
