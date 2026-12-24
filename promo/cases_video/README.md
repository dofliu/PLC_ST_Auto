# 「五個實際案例」影片

真實操作 Web UI 錄下的約四分鐘影片,沿用 `promo/test_video/` 的錄影與合成工具。MP4 不進 repo。

- `record.js`:場景腳本。✔ 都是檢查過畫面狀態才記錄;LLM 沒寫對時字幕照實說明。
- `cards.json`:片頭、回歸結果、結果表、缺陷清單、片尾的文字。數字來自 `docs/test_report_v1.0.md` 與 `docs/test_report_cases.md`。
- `order.json`:場景與卡片的順序。

```
export NODE_PATH=$(npm root -g) OUT=/tmp/cases_video
python -m plc_st serve --port 8765 &                      # 需要 OPENAI_API_KEY、GEMINI_API_KEY
node promo/cases_video/record.js $OUT                     # 只重錄一段:--only c3
cp promo/cases_video/order.json $OUT/
python promo/test_video/compose.py $OUT --states --out x.mp4
CARDS=promo/cases_video/cards.json node promo/test_video/cards.js $OUT
python promo/test_video/compose.py $OUT --out cases_video.mp4 --jobs 3
```

需要 Xvfb、ffmpeg、Playwright(Chromium)、numpy、Pillow。`c4g` 要在同一個伺服器先錄 `c4`(建立 SOP 索引)。
