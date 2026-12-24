"""交叉驗證案例(F2 完整功能測試發現的語意缺陷,修正後與 matiec 逐週期一致)。

計時器(同一週期呼叫兩次、隔很多週期才呼叫)、FB 宣告初值、位置引數、具名引數不照順序、轉換函式用在運算式、
64 位元除法、`**` 結合方向、整個 STRUCT 當引數、CONTINUE、`&`、RIGHT 長度超過字串。"""


def P(v, b, pre=""):
    return f"{pre}PROGRAM P\nVAR_OUTPUT\n{v}\nEND_VAR\n{b}\nEND_PROGRAM\n"


_LIM = ("FUNCTION_BLOCK FB_L\nVAR_INPUT v : INT; hi : INT := 10; END_VAR\nVAR_OUTPUT o : INT; END_VAR\n"
        "IF v > hi THEN o := hi; ELSE o := v; END_IF;\nEND_FUNCTION_BLOCK\n")
_AX = "TYPE S_Ax : STRUCT p : INT; go : BOOL; END_STRUCT; END_TYPE\n"
_SKIP = "n := n + 1;\nrun := (n <= 3) OR (n >= 15 AND n <= 22) OR n >= 30;\nx := n <= 16;\n"

CASES = [
    dict(name="f2_timer_called_twice_per_scan", scan_ms=100, cycles=[{}] * 14,
         st=P("a : TON; b : TOF; c : TP; x : BOOL; n : INT; qa : BOOL; qb : BOOL; qc : BOOL; ea : TIME; eb : TIME; ec : TIME;",
              "n := n + 1;\nx := n > 1 AND n < 6;\na(IN := n > 1, PT := T#1s);\na(IN := n > 1, PT := T#1s);\nb(IN := x, PT := T#400ms);\n"
              "b(IN := x, PT := T#400ms);\nc(IN := x, PT := T#500ms);\nc(IN := x, PT := T#500ms);\n"
              "qa := a.Q; qb := b.Q; qc := c.Q; ea := a.ET; eb := b.ET; ec := c.ET;"),
         observe=["qa", "qb", "qc", "ea", "eb", "ec"]),
    dict(name="f2_timer_skipped_then_resumed", scan_ms=100, cycles=[{}] * 40,
         st=P("run : BOOL; x : BOOL; n : INT; a : TON; b : TOF; c : TP; qa : BOOL; qb : BOOL; qc : BOOL; ea : TIME; eb : TIME; ec : TIME;",
              _SKIP + "IF run THEN\n  a(IN := TRUE, PT := T#1s);\n  b(IN := x, PT := T#500ms);\n  c(IN := TRUE, PT := T#1s);\nEND_IF;\n"
              "qa := a.Q; qb := b.Q; qc := c.Q; ea := a.ET; eb := b.ET; ec := c.ET;"),
         observe=["qa", "qb", "qc", "ea", "eb", "ec"]),
    dict(name="f2_fb_initial_values", scan_ms=100, cycles=[{}] * 6,
         st=P("t : TON := (PT := T#300ms); f : FB_L := (hi := 50); q : BOOL; y : INT;", "t(IN := TRUE);\nq := t.Q;\nf(v := 30);\ny := f.o;", _LIM),
         observe=["q", "y"]),
    dict(name="f2_fb_positional_arguments", scan_ms=100, cycles=[{}] * 5,
         st=P("t : TON; f : FB_L; q : BOOL; y : INT;", "t(TRUE, T#200ms);\nq := t.Q;\nf(30, 50);\ny := f.o;", _LIM), observe=["q", "y"]),
    dict(name="f2_named_arguments_any_order", cycles=[{}],
         st=P("x : INT := 50; y : INT; w : WORD := 5; z : WORD; g : BOOL := TRUE; k : INT; s : STRING := 'abc'; t : STRING; m : INT;",
              "y := LIMIT(IN := x, MN := 0, MX := 10);\nz := SHL(N := 1, IN := w);\nk := SEL(IN0 := 1, IN1 := 2, G := g);\n"
              "t := LEFT(L := 2, IN := s);\nm := MUX(IN0 := 10, IN1 := 20, K := 1);"), observe=["y", "z", "k", "t", "m"]),
    dict(name="f2_conversion_inside_expression", cycles=[{}],
         st=P("w : WORD := 16#FFFF; d : DINT := 70000; brk : BOOL; a : REAL; b : REAL; c : BOOL;",
              "brk := WORD_TO_INT(w) < 0;\na := INT_TO_REAL(WORD_TO_INT(w));\nb := INT_TO_REAL(DINT_TO_INT(d));\nc := DINT_TO_INT(d) > 5000;"),
         observe=["brk", "a", "b", "c"]),
    dict(name="f2_lint_division", cycles=[{}],
         st=P("a : LINT := 7521422456610761987; b : LINT := 9223372036854775807; q : LINT; m : LINT; r : LINT; n : LINT;",
              "q := a / 60;\nm := a MOD 60;\nr := b / 1;\nn := (0 - a) / 7;"), observe=["q", "m", "r", "n"]),
    dict(name="f2_power_left_to_right", cycles=[{}],
         st=P("a : REAL := 2.0; b : REAL := 3.0; r : REAL;", "r := a ** b ** a;"), observe=["r"]),
    dict(name="f2_string_right_longer_than_text", cycles=[{}],
         st=P("s : STRING := 'abc'; r0 : STRING; r2 : STRING; r4 : STRING; r9 : STRING;",
              "r0 := RIGHT(s, 0);\nr2 := RIGHT(s, 2);\nr4 := RIGHT(s, 4);\nr9 := RIGHT(s, 9);"), observe=["r0", "r2", "r4", "r9"]),
    dict(name="f2_struct_arguments", cycles=[{}, {}, {}],
         st=P("a : S_Ax; f : FB_S; y : INT; z : INT; k : INT;",
              "a.p := a.p + 7;\nf(cmd := a);\ny := f.o;\nz := FC_S(a);\nk := a.p;",
              _AX + "FUNCTION FC_S : INT\nVAR_INPUT cmd : S_Ax; END_VAR\nFC_S := cmd.p * 2;\nEND_FUNCTION\n"
              "FUNCTION_BLOCK FB_S\nVAR_INPUT cmd : S_Ax; END_VAR\nVAR_OUTPUT o : INT; END_VAR\no := o + cmd.p;\ncmd.p := 0;\nEND_FUNCTION_BLOCK\n"),
         observe=["y", "z", "k"]),
    dict(name="f2_continue_and_ampersand", cycles=[{}],
         st=P("i : INT; k : INT; j : INT; a : BOOL := TRUE; b : BOOL := TRUE; q : BOOL; n : INT;",
              "FOR i := 1 TO 5 DO\n  IF i = 3 THEN CONTINUE; END_IF;\n  k := k + i;\nEND_FOR;\n"
              "j := 0;\nWHILE j < 6 DO\n  j := j + 1;\n  IF j MOD 2 = 0 THEN CONTINUE; END_IF;\n  k := k + 100;\nEND_WHILE;\nq := a & b;\nn := int#5;"),
         observe=["k", "q", "n"]),
    dict(name="f2_time_times_real", cycles=[{}],
         st=P("t1 : TIME; t2 : TIME; f : REAL := 1.5; b : BOOL;", "t1 := T#10s * f;\nt2 := T#12s / f;\nb := 1;"), observe=["t1", "t2", "b"]),
]
