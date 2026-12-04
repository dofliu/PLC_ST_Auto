小型停車場(共 8 個車位)的車位計數與入口柵欄控制(PROGRAM)。

- 車位數以常數 `capacity`(= 8)宣告。
- 入口車輛感測器 `car_in` 每次上升緣代表進入一台車,出口感測器 `car_out` 每次上升緣代表離開一台車;
  按住不放只算一次。同一掃描週期兩者同時上升時數量不變。
- 在場車輛數 `occupied` 不得小於 0 或大於 `capacity`(感測器誤觸發時也要限制)。
- `free_spaces` = `capacity` − `occupied`;`full_lamp` 在車位已滿時亮。
- 入口有車請求進場 `entry_request` 且未滿時,入口柵欄 `gate_open` 開啟;已滿時不得開啟。
- `occupied` 必須斷電保持(RETAIN),上電後恢復斷電前的數量。
- `reset_count` 將 `occupied` 歸零(管理員盤點用)。
