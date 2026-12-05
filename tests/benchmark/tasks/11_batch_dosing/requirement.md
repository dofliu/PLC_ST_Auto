秤重式雙料批次配料(PROGRAM),每 100 ms 掃描一次。

- 秤重訊號 `weight`(單位 0.1 kg)。狀態以 `seq_step` 輸出:0 待機、1 加 A 料、2 加 B 料、3 攪拌、4 排料、5 完成。
- 待機(0)或完成(5)時按 `start`(**上升緣**)且槽已排空(`weight` ≤ `empty_level`)才開始;槽內有料時不得啟動。
- 1 加 A 料:開 `valve_a`,`weight` ≥ `target_a` 時**同一掃描週期**關閉並進入 2。
- 2 加 B 料:開 `valve_b`,`weight` ≥ `target_b` 時同一週期關閉並進入 3。
- 3 攪拌:`mixer` 運轉 5 秒後進入 4。
- 4 排料:開 `discharge`,`weight` ≤ `empty_level` 時進入 5;5 完成時 `done_lamp` 亮,直到下一次啟動。
- `stop` 優先:按下時立即回到 0 且所有輸出關閉;放開後**不得**因 `start` 仍被按住而自行啟動。
- A、B 閥不得同時開啟;排料時不得加料。
