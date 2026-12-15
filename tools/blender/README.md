# S7-1200 模組正視圖模型庫(E11 H0)

以 Blender 程序化建模、無頭 Cycles 算圖,為硬體型錄(`plc_st/hardware/s7_1200.json`)的**每一個型號**產生介面用的正視圖,
輸出到 `plc_st/web/hw/s7_1200/`(隨套件安裝,`plc-st serve` 以 `GET /hw/s7_1200/<檔名>` 提供;H3 機架視圖使用)。
做法沿用使用者已檢視的原型 `prototypes/s7_1200/`(材質、門蓋、燈窗、RJ45、「熄燈圖為底 + 亮的燈貼上」),改為**一次一個模組、左右不留白**,
介面可把模組圖直接並排成任意機架組態。

外觀為**自行建模的示意圖**:不是廠商產品照片、不含商標;寬度取型錄 `size_mm`,燈號與端子排列為示意(待實機)。

| 檔案 | 說明 |
|---|---|
| `s7_1200_models.py` | 外觀規格(純 Python,不需要 Blender):型號 → 寬度、燈號(種類 + 序號 + 主色 / 替代色)、燈窗、文字、端子標示、PROFINET 埠、CPU 上的訊號板位置;版面檢查;像素座標換算。直接執行會列出 40 個型號並檢查版面 |
| `render_models.py` | Blender 算圖(`bpy`):每個型號 `off` / `on` / `alt` 三張 PNG,並把 Blender 投影的 LED 外框與規格換算的像素座標比對(> 0.6 px 中止) |
| `build_models.py` | PNG → WebP 底圖 + 燈號精靈圖 + `index.json`(需要 Pillow);`--check` 不需要 Pillow / Blender,`tests/test_e11_h0.py` 也會跑 |

## 重新產生

```bash
python3.13 -m venv ~/bpyenv && ~/bpyenv/bin/pip install bpy==5.3.0 pillow   # 獨立 venv(bpy 5.3 需要 Python 3.13)
python3 tools/blender/s7_1200_models.py                                     # 版面檢查(40 個型號,0 個問題)
~/bpyenv/bin/python tools/blender/render_models.py /tmp/hw_render --samples 32 --rail   # 約 7 分鐘(4 核 CPU)
~/bpyenv/bin/python tools/blender/build_models.py /tmp/hw_render            # 寫入 plc_st/web/hw/s7_1200/
python3 tools/blender/build_models.py --check
```

只重算部分型號:`render_models.py … --only "SM 1231 AI4,SM 1232 AQ2"`(`render_meta.json` 會合併)。
算圖 PNG 不進版本控制;外觀規格改了(`spec_hash` 不同)而沒有重新算圖時,`--check` 與單元測試會失敗。

## index.json(每個型號一行標頭、每顆燈一行)

```jsonc
{
  "px_per_mm": 6, "margin_y_mm": 2, "led_pad_px": 2,
  "rail": {"img": "rail.webp", "w": 150, "h": 210, "y": 207.0, "repeat_x": true},   // DIN 導軌一段,放在模組後面
  "models": {
    "CPU 1214C DC/DC/DC": {
      "slug": "cpu-1214c-dc-dc-dc", "type": "cpu", "width_mm": 110, "w": 660, "h": 624,
      "off": "cpu-1214c-dc-dc-dc.off.webp",          // 底圖:所有燈熄滅
      "leds_img": "cpu-1214c-dc-dc-dc.leds.webp",    // 精靈圖 w × 2h:上半主色、下半替代色,燈以外全透明
      "sb_area": {"x": 312.0, "y": 255.0, "w": 228.0, "h": 108.0},   // 訊號板圖疊在這裡
      "leds": [{"id": "RUN", "kind": "status", "x": 49.2, "y": 181.2, "w": 15.6, "h": 9.6, "on": "g", "alt": "y", "label": "RUN/STOP"},
               {"id": "DI.0", "kind": "DI", "index": 0, "x": 364.2, "y": 169.2, ...}, ...]
    }
  }
}
```

- 通道燈的 `kind` + `index` 對應 H2 `rack.channels` 的 `kind` + `index`(同一個位置的模組);CPU 內建類比與類比訊號板沒有通道燈。
- 狀態燈:CPU `RUN`(主色綠 = RUN、替代色黃 = STOP)、`ERROR`(紅)、`MAINT`(黃)、每個 PROFINET 埠 `P1.LINK` / `P1.RXTX`
  (CPU 1215C / 1217C 另有 `P2.*`);SM `DIAG`(綠,替代色紅 = 模組故障);SM 類比通道替代色紅(斷線 / 超量程,H4)。
- 畫法(同原型):先畫底圖,亮的燈從精靈圖 `(x − pad, y − pad [+ h 若為替代色], w + 2·pad, h + 2·pad)` 貼到同一位置,再加光暈。
