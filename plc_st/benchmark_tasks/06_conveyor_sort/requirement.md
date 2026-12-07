輸送帶分揀站(PROGRAM)。

- `run` 為 TRUE 時輸送帶馬達 `conveyor` 運轉,FALSE 時停止。
- 入口光電 `pe_entry` 偵測到工件(上升緣)時,同時讀取金屬感測器 `metal`,記錄這個工件是否為金屬件。
- 工件到達分揀口光電 `pe_divert`(上升緣)時,依**先進先出**順序取出最早登錄的工件:
  若為金屬件,推桿 `pusher` 動作 0.5 秒並將 `metal_count` 加 1;否則放行並將 `plain_count` 加 1。
- 入口與分揀口之間最多同時有 8 個工件;已滿時新的入口工件不登錄,並使 `overflow` 為 TRUE(栓鎖,`reset` 清除)。
- 分揀口偵測到工件但佇列是空的(未登錄工件)時也使 `overflow` 為 TRUE,不動作推桿。
- `run` 為 FALSE 時推桿立即收回,且不處理感測器訊號。
- `reset` 清除佇列、兩個計數與 `overflow`。
