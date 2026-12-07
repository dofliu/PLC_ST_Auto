# 測試報告 D1:打包(`pip install .` → `plc-st`)+ Docker 映像

日期:2026-12-07

## 內容
| 項目 | 說明 |
|---|---|
| `pyproject.toml` | 套件名 `plc-st-auto`,版本取自 `plc_st.__version__`(目前 `1.0.0rc1`,D4 發布時改 `1.0.0`);`requires-python >=3.10`;**核心零相依**(LLM、向量嵌入都走 urllib);`[xsd]` extra 安裝 lxml。console script `plc-st = plc_st.cli:main`。`packages = ["plc_st"]` + `include-package-data = false`,資料檔只依 `package-data` 明確列出(`web/*.html`、`schemas/*.xsd`、`schemas/*.md`、題庫 4 種副檔名) |
| 題庫隨套件安裝 | `tests/benchmark/tasks/`(30 題 × 5 檔)搬到 `plc_st/benchmark_tasks/`。原位置在套件外,安裝版的 `plc-st bench`、`eval --suite bench` 會找不到題目。`benchmark.TASK_DIR` 改指向套件內;UI E2E(`ui_c1–c3.js`)、交叉驗證 `cases_bench.py`、README 同步更新 |
| `serve --host` | 預設仍是 `127.0.0.1`。改成非本機位址(例:Docker 內的 `0.0.0.0`)時印出警告:Web UI 沒有登入驗證;伺服器環境變數若設了 LLM API 金鑰,連得到的人都能用它呼叫 LLM。`--port 0` 時印出實際埠號 |
| 版本資訊 | `plc-st --version`;`GET /api/version` 回傳 `{version, python}`;Web UI 設定頁新增「關於」卡片顯示版本(回報問題用)。指令說明的程式名稱:安裝版顯示 `plc-st`,原始碼執行顯示 `python -m plc_st` |
| Dockerfile | 多階段:第一階段 `pip wheel`,第二階段安裝 wheel + `[xsd]`;非 root 使用者(uid 10001)、`WORKDIR /work`、`EXPOSE 8765`、`HEALTHCHECK`(打 `/api/profiles`)、範例放 `/opt/plc-st/examples`;`CMD plc-st serve --host 0.0.0.0 --port 8765`。`ARG PYTHON_IMAGE` 可換基底映像。檔頭註解建議 `-p 127.0.0.1:8765:8765` |
| `.dockerignore` | 排除 `.git`、`.github`、`docs`、`tests`、`tools`、`prototypes`、`promo`、`eval_out` 與建置產物 |
| `tools/check_install.py` | `--bin <venv>/bin/plc-st`:在**暫存資料夾(repo 外)**執行安裝版,檢查 13 項:載入的是 site-packages 版本、`--version`、`check`/`run`/`test`、`export --validate`(套件內 TC6 XSD)、`bench`(套件內題庫)、`eval --provider mock --suite bench`(只確認題庫能載入 eval;mock 不是 LLM 評測)、`serve` 的 `/`、`/api/version`、`/api/profiles`、`/api/check`、`/api/run`。`--url`:只檢查執行中的服務(5 項,Docker 用) |
| CI `package` job | `python -m build` → 乾淨 venv 安裝 wheel → `check_install --bin` → `docker build` + `docker run` → `check_install --url` → 容器內 `plc-st bench`、`plc-st test` → 上傳 `dist` artifact(D4 Release 可直接使用)。`ui-e2e` job 加跑 `tests/ui_d1.js` |

## 測試結果
| 測試 | 結果 |
|---|---|
| 單元測試 `python -m unittest discover -s tests`(Python 3.13) | **766 項通過**(新增 `tests/test_d1.py` 22 項;3 項 matiec 測試在未建置時略過) |
| 交叉驗證 `tests.test_differential`(建置 matiec 後) | 11 項通過(78 支程式,含從新位置載入的題庫 30 支) |
| 題庫 `python -m plc_st bench` / 範例 `tools/ci_examples.py` | 30/30;23 範例 + 3 情境,失敗 0 |
| wheel / sdist(`python -m build`) | 建置成功、**無 setuptools 警告**;wheel 180 個檔案(題庫 150、`index.html`、TC6 XSD、LICENSE、`entry_points.txt`) |
| 乾淨 venv `pip install ".[xsd]"` + `check_install --bin` | **13/13** |
| **Docker 映像**(本機實際 `docker build` + `docker run`) | 建置成功(199 MB);容器健康檢查 `healthy`;`check_install --url` **5/5**;容器內 `plc-st bench` **30/30**、`plc-st test` 範例 PASS;以 `-v $PWD/examples:/work --user` 掛載執行 `plc-st check` 通過;容器以 uid 10001 執行、lxml 6.2.1 |
| UI E2E 對 **Docker 容器** | `ui_d1.js` **8/8**、`ui_c1.js` 11/11、`ui_c2.js` 9/9、`ui_c3.js` 12/12 |
| UI E2E 對原始碼 `serve` | `ui_e2e.js` **130/130**、`ui_d1.js` 8/8、`ui_c1–c4.js` 11/9/12/11、`ui_a2a.js` 11/11、`ui_a2b.js` 11/11 |

> 雲端沙箱的 HTTPS 代理會重簽憑證,容器內的 pip 不信任它。本機驗證時另建一個只加入代理 CA 的測試基底映像,以
> `--build-arg PYTHON_IMAGE=<測試基底>` 建置;**repo 內的 Dockerfile 沒有任何代理設定**,CI(GitHub runner 直接連 PyPI)用原檔建置。

## UI E2E(`tests/ui_d1.js`,對 Docker 容器執行)
| # | 項目 | 結果 |
|---|---|---|
| D1-01 | 設定頁「關於」顯示 `v1.0.0rc1`(與 repo 的 `plc_st/__init__.py` 相同) | PASS |
| D1-02 | 顯示伺服器 Python 版本(容器內 3.12.16) | PASS |
| D1-03 | 題庫 BM-04 交通號誌參考解在測試頁情境 PASS(11/11 步驟、32 項檢查,含逐週期不變式) | PASS |
| D1-04 | 批次模擬 200 週期並繪製波形(0 週期 run、150 週期切夜間閃黃) | PASS |
| D1-05 | 匯出頁 BM-04 至少 5 種格式可匯出(實際 6) | PASS |
| D1-06 | 手機 390px 關於卡片可見 | PASS |
| D1-07 | 手機 390px 整頁無橫向捲動 | PASS |
| D1-08 | 全程無 JS 錯誤 | PASS |

截圖(`docs/screenshots/D1/`):

| 關於(版本) | 題庫情境 PASS |
|---|---|
| ![關於](screenshots/D1/01_about_version.png) | ![BM-04 情境](screenshots/D1/02_bm04_scenario_pass.png) |

| 批次模擬波形 | 匯出卡片 | 手機 |
|---|---|---|
| ![波形](screenshots/D1/03_bm04_sim_wave.png) | ![匯出](screenshots/D1/04_export_cards.png) | ![手機](screenshots/D1/05_mobile_about.png) |

## 安全考量
- `serve` 預設仍只綁 `127.0.0.1`。Web UI 沒有登入驗證,`/api/generate` 在請求沒帶 API Key 時會用伺服器環境變數的金鑰;
  因此對外綁定時一律印出警告,README 與 Dockerfile 說明都建議 `-p 127.0.0.1:8765:8765`。
- 容器以非 root 使用者執行;映像不含 `.git`、測試與文件。

## 已知限制
- 未發布到 PyPI(套件名 `plc-st-auto` 尚未註冊);D4 只在 GitHub Release 附 wheel/sdist。
- Docker 映像只在本機與 CI 建置,未推到任何 registry。
- Windows 上 `pip install .` 未實測(核心為純 Python,預期可用;`check_install.py` 已處理 `python.exe` 路徑)。
