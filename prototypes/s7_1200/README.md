# S7-1200 機架原型（v1.1 H 系列的先行驗證）

> 正式版(E11 H0,2026-12-15):參數化產生器 `tools/blender/`(型錄 40 個型號各自算圖,輸出 `plc_st/web/hw/s7_1200/`)。
> 燈號位置與本原型相同(`tests/test_e11_h0.py` 逐顆比對 68 顆)。本資料夾保留作為使用者檢視過的參考。

用 Blender（`bpy` 5.3，無頭模式 Cycles）以程式建模 S7-1200 風格機架：CPU 1214C、SM 1221 DI16、SM 1222 DQ16、SM 1231 AI4。外形尺寸依公開型錄，細部為示意，不含廠商商標。

| 檔案 | 說明 |
|---|---|
| `build_rack.py` | 建模和算圖。輸出四個檔案：`hero.png` 照片風格（含配電盤背板、DIN 導軌、線槽、配線）、`front_off.png`/`front_on.png` 介面用正視圖（全滅／全亮）、`leds.json` 68 顆 LED 的像素座標 |
| `make_traces.py` | 用虛擬 PLC 執行題庫參考解（BM-04 交通號誌、BM-17 洗車機）和情境輸入，逐掃描週期記錄 I/O，輸出 `traces.json` |
| `make_demo.py` + `demo_template.html` | 把算圖、LED 座標和軌跡組成單一檔案 `demo.html`（約 250 KB，圖片以 WebP 內嵌） |
| `demo.html` | 示範頁：以熄燈圖為底，只把亮的 LED 從亮燈圖貼上並加光暈。可暫停（RUN/STOP 燈轉黃）、單步、調速度，滑鼠移到燈號上會顯示通道和變數 |

重新產生：
```
pip install bpy==5.3.0          # Python 3.13；請放在獨立 venv
python build_rack.py render --samples 96      # 約 3.5 分鐘（4 核 CPU）
python make_traces.py render/traces.json
python make_demo.py render demo.html
```
`render/*.png` 不納入版本控制，只保留 `render/hero.webp`、`leds.json` 和 `traces.json`。
