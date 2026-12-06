輸送線上的產品秤重分級(PROGRAM),每 100 ms 掃描一次。

- 產品到達秤台時光電 `at_scale` 為 TRUE,`weight` 為秤重值(g)。只有線路運轉(`run` = TRUE)時才秤重。
- **穩定延時**:產品剛到秤台時重量會衝擊晃動,必須在 `at_scale` 持續 TRUE 滿 300 ms 後,以**當時**的 `weight` 判定一次;
  同一件產品停在秤台上再久也只判定一次,`at_scale` 變 FALSE 後才能判定下一件。未滿 300 ms 就離開的產品不判定、不計數。
- **分級**(上下限包含在合格內):`weight` < `lo_limit`(480)為過輕、`weight` > `hi_limit`(520)為過重、其餘合格。
  - 合格:`n_ok` 加 1,`last_class` = 1,合格分流閘 `gate_ok` 動作 500 ms。
  - 過輕:`n_under` 加 1,`last_class` = 2;過重:`n_over` 加 1,`last_class` = 3;兩者剔除閘 `gate_reject` 動作 500 ms。
- `reset_cnt` 為 TRUE 時三個計數與 `last_class` 歸零。
- 安全:兩個分流閘不得同時動作;`gate_ok` 只能在最近一次判定為合格時動作,`gate_reject` 只能在最近一次判定為不合格時動作。
