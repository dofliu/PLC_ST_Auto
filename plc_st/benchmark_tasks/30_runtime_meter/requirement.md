設備運轉時數表與保養提醒(PROGRAM),每 100 ms 掃描一次。

- `running` 為設備運轉回授。運轉期間以秒為單位累計:`total_s`(總運轉秒數)與 `svc_s`(距上次保養的運轉秒數)都加 1。
- **不得遺失未滿 1 秒的運轉時間**:設備短暫運轉後停止,未滿 1 秒的部分要保留,下次運轉時接續累計
  (例如運轉 0.6 s、停、再運轉 0.6 s → 合計 1.2 s,秒數加 1)。只要求以掃描週期取樣的精度;斷電時允許遺失未滿 1 秒的部分。
  連續運轉很長時間(數小時以上)也必須持續正確累計(注意計時器的 PT 上限)。
- `starts`:啟動次數(`running` 上升緣)加 1。
- `total_s`、`svc_s`、`starts` 斷電保持(RETAIN)。
- `run_h` = `total_s` 換算的整數小時(無條件捨去)。
- 保養:`svc_interval`(秒,由 HMI 設定)大於 0 且 `svc_s` ≥ `svc_interval` 時 `svc_due` = TRUE;
  `svc_left` = 距離保養的剩餘秒數(不小於 0)。按 `svc_ack`(上升緣)時 `svc_s` 歸零,`total_s` 不變。
- 安全/一致性:`svc_s` 不得大於 `total_s`;`svc_due` 必須與 `svc_s`、`svc_interval` 一致。
