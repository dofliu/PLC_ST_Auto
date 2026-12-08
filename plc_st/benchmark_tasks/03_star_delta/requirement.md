大型馬達的星-三角(Y-Δ)降壓啟動(PROGRAM)。

- 按 `start` 開始啟動:主接觸器 `km_main` 與星形接觸器 `km_star` 同時吸合。
- 星形運轉 5 秒後,`km_star` 斷開;再經過 0.3 秒切換空檔後 `km_delta` 吸合進入三角形運轉(`km_main` 持續吸合)。
- 星形與三角形接觸器**絕對不得同時吸合**;`km_delta` 只能在 `km_main` 吸合時吸合。
- 按 `stop` 或過載 `overload`(TRUE=跳脫)時三個接觸器全部立即斷開;下次啟動要從星形重新開始。
- `stop` 或 `overload` 存在時按 `start` 無效。
- 輸出 `running` 表示三角形運轉中(啟動完成)。
