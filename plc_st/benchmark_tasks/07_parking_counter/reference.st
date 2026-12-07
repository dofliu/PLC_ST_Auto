PROGRAM ParkingCounter
VAR_INPUT
  car_in : BOOL;
  car_out : BOOL;
  entry_request : BOOL;
  reset_count : BOOL;
END_VAR
VAR_OUTPUT
  gate_open : BOOL;
  full_lamp : BOOL;
  free_spaces : INT;
END_VAR
VAR CONSTANT
  capacity : INT := 8;
END_VAR
VAR RETAIN
  occupied : INT := 0;
END_VAR
VAR
  in_edge : R_TRIG;
  out_edge : R_TRIG;
END_VAR

in_edge(CLK := car_in);
out_edge(CLK := car_out);

IF reset_count THEN
  occupied := 0;
ELSE
  IF in_edge.Q AND NOT out_edge.Q AND occupied < capacity THEN
    occupied := occupied + 1;
  ELSIF out_edge.Q AND NOT in_edge.Q AND occupied > 0 THEN
    occupied := occupied - 1;
  END_IF;
END_IF;

free_spaces := capacity - occupied;
full_lamp := occupied >= capacity;
gate_open := entry_request AND NOT full_lamp;
END_PROGRAM
