電熱爐溫度 ON/OFF 控制(PROGRAM)。

- `temp` 為實際溫度、`sp` 為設定溫度,單位皆為 0.1 °C。
- `enable` 為 TRUE 時控制:`temp` ≤ `sp` − 10 時 `heater` 開;`temp` ≥ `sp` + 10 時關;兩者之間保持原狀態(回差 ±1.0 °C)。
- 超溫保護:`temp` ≥ `sp` + 50 或 `temp` ≥ `max_temp` 時 `over_temp` 立即為 TRUE 並**栓鎖**,加熱器立即關閉;
  溫度下降後仍保持,只有在 `temp` < `sp` 時按 `reset` 才能解除。
- `enable` 為 FALSE 或 `over_temp` 時加熱器一律關閉。
- `ready`:`enable` 且未超溫且 |`temp` − `sp`| ≤ 10 時為 TRUE。
