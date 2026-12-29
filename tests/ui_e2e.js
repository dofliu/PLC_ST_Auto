const { chromium } = require('playwright');
const fs = require('fs');
// Web UI 端到端測試(Node Playwright)。先啟動 `python -m plc_st serve --port 8765`,再於 repo 根目錄執行:
//   NODE_PATH=$(npm root -g) node tests/ui_e2e.js [截圖資料夾]
// 環境變數 PLC_URL 可改伺服器位址。結果印到 stdout,全部通過時 exit 0。
const path = require('path');
const R = path.resolve(__dirname, '..') + '/';
const S = path.resolve(process.argv[2] || 'docs/screenshots/e2e') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });
const SS3 = path.resolve(process.env.UI3_SHOTS || S) + '/'; fs.mkdirSync(SS3, { recursive: true });
const SS4 = path.resolve(process.env.UI4_SHOTS || S) + '/'; fs.mkdirSync(SS4, { recursive: true });
const SS6 = path.resolve(process.env.UI6_SHOTS || S) + '/'; fs.mkdirSync(SS6, { recursive: true });
const SS5 = path.resolve(process.env.UI5_SHOTS || S) + '/'; fs.mkdirSync(SS5, { recursive: true });
const wv_x = (bx, idx, n) => 132 + (idx + 0.5) * (bx.width - 142) / n;
(async () => {
  const b = await chromium.launch();
  const pg = await b.newPage({ viewport: { width: 1280, height: 1000 }, deviceScaleFactor: 2, acceptDownloads: true });
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ n, pass: !!c, d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const card = async (h, file) => { await pg.screenshot({ path: S + file }); };
  const t0 = Date.now();
  await pg.goto(URL0);
  await pg.setViewportSize({ width: 1280, height: 800 });
  await pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const nprof = await pg.locator('#profile option').count();
  ok('01 頁面載入 + 廠牌 profile 清單', nprof === 9, nprof + ' profiles, ' + (Date.now() - t0) + 'ms');
  // 1. 點位表 -> VAR
  await pg.fill('#tags', fs.readFileSync(R + 'examples/points.csv', 'utf8')).catch(() => {});
  const hasCsv = await pg.locator('#tags').count();
  if (hasCsv) { await pg.click('text=點位表 → VAR 宣告'); await pg.waitForTimeout(800); }
  ok('02 點位表 CSV → VAR 宣告', hasCsv && (await pg.inputValue('#code')).includes('VAR_INPUT'));
  await card('1. 需求輸入', '01_input.png').catch(e => console.log('shot', e.message));
  // 2. LLM 無金鑰 -> 錯誤需顯示
  await T('set'); await card('', '02_llm.png'); await T('gen');
  await pg.click('text=產生 ST');
  await pg.waitForFunction("document.getElementById('genout').className=='er'", null, { timeout: 30000 });
  ok('03 LLM 產生(無 API key)顯示錯誤而非當機', true, (await pg.innerText('#genout')).slice(0, 80));
  await card('2. LLM 設定', '02_llm.png').catch(() => {});
  // 3. RAG
  await T('rag');
  await pg.setInputFiles('#ragfile', { name: 'ton.md', mimeType: 'text/markdown', buffer: Buffer.from('TON on-delay timer PT preset Q output 計時器') });
  await pg.click('text=加入索引');
  await pg.waitForFunction("document.getElementById('ragst').textContent.includes('片段')");
  await pg.fill('#ragq', 'TON timer'); await pg.click('text=搜尋');
  await pg.waitForSelector('#ragout:not([hidden])');
  ok('04 RAG 上傳文件 + 檢索', (await pg.innerText('#ragout')).includes('ton.md'));
  await card('3. RAG', '03_rag.png').catch(() => {});
  // 4. check: error then clean
  await T('gen');
  await pg.fill('#code', 'PROGRAM X\nVAR a:INT; END_VAR\nb := 1;\nEND_PROGRAM');
  await pg.click('text=靜態檢查');
  await pg.waitForFunction("document.getElementById('chkout').textContent.includes('error')");
  ok('05 靜態檢查抓到未宣告變數', (await pg.innerText('#chkout')).includes('b'));
  await card('4. ST 程式碼', '04_check_error.png').catch(() => {});
  const motor = fs.readFileSync(R + 'examples/motor.st', 'utf8');
  await pg.fill('#code', motor);
  await pg.click('text=靜態檢查'); await pg.waitForFunction("document.getElementById('chkout').textContent.includes('無問題')");
  ok('06 motor.st 靜態檢查無問題', true);
  // 5. exports
  await T('exp');
  const fmts = { plcopen: ['program.xml', '<pou'], scl: ['.scl', 'ORGANIZATION_BLOCK'], l5x: ['.L5X', '<Routine'], gxworks: ['.txt', 'Label Name'], sysmac: ['.txt', 'Data Type'] };
  for (const [f, [ext, needle]] of Object.entries(fmts)) {
    await pg.waitForSelector(`.xcard[data-fmt=${f}] .xdl:not([disabled])`);
    const [d] = await Promise.all([pg.waitForEvent('download'), pg.click(`.xcard[data-fmt=${f}] .xdl`)]);
    const txt = fs.readFileSync(await d.path(), 'utf8');
    ok('07 匯出 ' + f, d.suggestedFilename().endsWith(ext) && txt.includes(needle), d.suggestedFilename() + ' ' + txt.length + ' chars');
  }
  // 6. virtual PLC
  await T('sim');
  await pg.evaluate(() => { document.getElementById('batchbox').open = true; });
  await pg.fill('#events', '2:start=true\n40:start=false');
  const t1 = Date.now();
  await pg.click('text=執行並繪製波形');
  await pg.waitForFunction("document.getElementById('runst').textContent.includes('週期')");
  ok('08 虛擬 PLC 執行 80 週期', (await pg.innerText('#runst')).includes('80'), (Date.now() - t1) + 'ms');
  ok('09 波形圖有繪製', await pg.evaluate("[...document.getElementById('wave').getContext('2d').getImageData(0,0,document.getElementById('wave').width,document.getElementById('wave').height).data].some(v=>v>0)"));
  await card('5. 虛擬 PLC', '05_vplc.png').catch(() => {});
  // 7. scenario
  await T('test');
  await pg.click('text=執行情境'); await pg.waitForSelector('#tstout:not([hidden])');
  ok('10 情境測試 PASS', (await pg.innerText('#tstout')).trim().startsWith('PASS'), await pg.innerText('#tstout'));
  await pg.click('#scnmode_j');
  await pg.fill('#scn', '{"scan_ms":100,"steps":[{"name":"wrong","set":{"start":true},"ms":600,"expect":{"motor":false}}]}').catch(() => {});
  if (await pg.locator('#scn').count()) {
    await pg.click('text=執行情境'); await pg.waitForTimeout(800);
    ok('11 情境測試能偵測錯誤預期(FAIL)', (await pg.innerText('#tstout')).includes('FAIL'), (await pg.innerText('#tstout')).slice(0, 80));
    await card('6. 情境測試', '06_scenario_fail.png').catch(() => {});
    await pg.click('#scnmode_t');
  }
  // 8. profiles: strict overflow
  await T('sim');
  await pg.fill('#code', 'PROGRAM P\nVAR x : INT := 32767; END_VAR\nx := x + 1;\nEND_PROGRAM');
  await pg.fill('#events', '');
  for (const [p, exp] of [['iec', '週期'], ['strict', 'overflow'], ['saturate', '週期']]) {
    await pg.selectOption('#profile', p);
    await pg.click('text=執行並繪製波形'); await pg.waitForTimeout(700);
    ok('12 profile ' + p + ' 溢位行為', (await pg.innerText('#runst')).includes(exp), (await pg.innerText('#runst')).slice(0, 70));
  }
  ok('12b 錯誤後再成功,狀態不再顯示紅色', (await pg.getAttribute('#runst', 'class')) !== 'er', 'class=' + await pg.getAttribute('#runst', 'class'));
  // 9. advanced ST in UI
  await pg.selectOption('#profile', 'iec');
  for (const ex of ['struct_arrfield.st', 'review_m29.st', 'matrix.st']) {
    await pg.fill('#code', fs.readFileSync(R + 'examples/' + ex, 'utf8'));
    await pg.click('text=執行並繪製波形');
    await pg.waitForFunction("document.getElementById('runst').textContent.includes('週期') || document.getElementById('runst').textContent.includes('Error')");
    ok('13 範例 ' + ex + ' 於 UI 執行', (await pg.innerText('#runst')).includes('週期'));
  }
  await pg.screenshot({ path: S + '00_full_page.png', fullPage: true });
  // 10. no-scroll layout + status bar
  const noscroll = await pg.evaluate('document.documentElement.scrollHeight <= window.innerHeight && document.body.scrollHeight <= window.innerHeight');
  ok('13b 1280x800 整頁無垂直捲動', noscroll);
  for (const [w, h] of [[1920, 1080], [1280, 800]]) { await pg.setViewportSize({ width: w, height: h }); ok('13c ' + w + 'x' + h + ' 無垂直捲動', await pg.evaluate('document.documentElement.scrollHeight <= window.innerHeight')); }
  ok('13d 狀態列顯示檢查/模擬結果;情境測完後換了別的程式 → 已過期(QA4 之前仍顯示舊的 PASS / FAIL)', /情境結果已過期/.test(await pg.innerText('#st_tst')) && /模擬/.test(await pg.innerText('#st_run')) && /檢查/.test(await pg.innerText('#st_chk')), (await pg.innerText('#statusbar')).replace(/\n/g, ' | '));
  for (const t of ['gen','sim','test','exp','rag','set']) { await T(t); await pg.waitForTimeout(250); await pg.screenshot({ path: S + 'tab_' + t + '.png' }); }
  // UI2: 視覺系統 — 主題切換、WCAG AA 對比、toast、亮/暗截圖
  const lum = h => { const c = h.replace('#', '').match(/../g).map(x => parseInt(x, 16) / 255).map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const PAIRS = [['--fg', '--bg'], ['--fg', '--surface'], ['--fg', '--surface-2'], ['--fg-muted', '--surface'], ['--fg-muted', '--surface-2'], ['--fg-muted', '--bg'],
    ['--ac', '--surface'], ['--ac', '--ac-bg'], ['--ac-fg', '--ac'], ['--ac-fg', '--ac-hover'], ['--ok', '--ok-bg'], ['--er', '--er-bg'], ['--wn', '--wn-bg'], ['--ok', '--surface'], ['--er', '--surface'], ['--wn', '--surface'], ['--ok', '--surface-2'], ['--er', '--surface-2']];
  await pg.setViewportSize({ width: 1280, height: 800 });
  for (const th of ['light', 'dark']) {
    await pg.evaluate(t => setTheme(t), th);
    const vals = await pg.evaluate(ps => { const cs = getComputedStyle(document.documentElement); const o = {}; ps.flat().forEach(n => o[n] = cs.getPropertyValue(n).trim()); return o; }, PAIRS);
    const bad = PAIRS.map(([f, bg]) => [f + '/' + bg, ratio(vals[f], vals[bg])]).filter(([, r]) => r < 4.5);
    const min = Math.min(...PAIRS.map(([f, bg]) => ratio(vals[f], vals[bg])));
    ok('16 ' + th + ' 主題文字對比 ≥ 4.5:1 (WCAG AA)', bad.length === 0, 'min ' + min.toFixed(2) + (bad.length ? ' bad: ' + bad.map(([n, r]) => n + '=' + r.toFixed(2)).join(',') : ''));
    const bodyBg = await pg.evaluate(() => getComputedStyle(document.body).backgroundColor);
    ok('17 ' + th + ' 主題套用到 body 背景', th === 'dark' ? bodyBg === 'rgb(14, 18, 24)' : bodyBg === 'rgb(243, 245, 248)', bodyBg);
    await T('sim'); await pg.click('text=執行並繪製波形'); await pg.waitForTimeout(500);
    await T('gen'); await pg.fill('#code', motor); await pg.click('text=靜態檢查');
    await pg.waitForSelector('.toast.ok');
    if (th === 'light') ok('18 操作完成顯示 toast', (await pg.innerText('#toasts')).includes('檢查通過'), await pg.innerText('#toasts'));
    for (const t of ['gen', 'sim', 'test', 'exp', 'rag', 'set']) { await T(t); await pg.waitForTimeout(250); await pg.screenshot({ path: S + th + '_' + t + '.png' }); }
  }
  // 主題按鈕循環 auto → light → dark 並記住
  await pg.evaluate(() => setTheme('auto'));
  await pg.click('#themebtn'); const t1th = await pg.evaluate(() => document.documentElement.dataset.theme);
  await pg.click('#themebtn'); const t2th = await pg.evaluate(() => document.documentElement.dataset.theme);
  await pg.reload(); await pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const kept = await pg.evaluate(() => document.documentElement.dataset.theme);
  ok('19 主題按鈕 auto→light→dark 且重新整理後保留', t1th === 'light' && t2th === 'dark' && kept === 'dark', [t1th, t2th, kept].join('→'));
  ok('20 localStorage 只用 plcst. 前綴,不含 API key', await pg.evaluate(() => { document.getElementById('key').value = 'SECRET-K'; document.getElementById('key').dispatchEvent(new Event('input', { bubbles: true })); document.getElementById('prov').dispatchEvent(new Event('change', { bubbles: true }));
    return Object.keys(localStorage).every(k => k.startsWith('plcst.')) && !Object.values(localStorage).some(v => v.includes('SECRET-K')); }));
  await pg.evaluate(() => { document.getElementById('key').value = ''; });
  await pg.evaluate(() => setTheme('auto'));
  // 按鈕載入狀態:執行中顯示 busy 並 disabled
  await T('sim'); await pg.fill('#cycles', '3000');
  const busySeen = await pg.evaluate(() => { const b = document.getElementById('batchbtn'); b.click(); return b.classList.contains('busy') && b.disabled; });
  await pg.waitForFunction("!document.getElementById('batchbtn').disabled");
  ok('21 執行中按鈕顯示載入狀態,完成後恢復', busySeen);
  ok('22 波形繪製後空狀態提示隱藏', await pg.evaluate(() => getComputedStyle(document.getElementById('waveempty')).display === 'none'));
  await pg.fill('#cycles', '80');
  // UI4: 模擬儀表板 — 執行/暫停/單步/重設、I/O 開關與燈號、波形縮放/游標/STRING/標籤
  await T('gen'); await pg.fill('#code', motor); await T('sim');
  await pg.evaluate(() => { document.getElementById('batchbox').open = true; });
  await pg.click('#sim_reset'); await pg.waitForFunction("document.getElementById('simmode').textContent=='暫停'");
  const io0 = await pg.evaluate(() => [document.querySelectorAll('#io .sw').length, document.querySelectorAll('#io .lamp').length, document.querySelectorAll('#io .val').length, document.getElementById('simclk').textContent, document.getElementById('simmode').textContent]);
  ok('31 重設後建立 I/O 面板:2 個輸入開關、1 個輸出燈號、1 個數值', io0[0] === 2 && io0[1] === 1 && io0[2] === 1 && io0[3].includes('週期 0') && io0[4] === '暫停', JSON.stringify(io0));
  await pg.click('.sw[aria-label=start]');
  ok('32 暫停中切換輸入:標示為待套用(下一掃描才生效)', await pg.evaluate(() => document.querySelector('.sw[aria-label=start]').classList.contains('pend') && !document.querySelector('.lamp').classList.contains('on')));
  await pg.click('#sim_step'); await pg.waitForFunction("document.getElementById('simclk').textContent.includes('週期 1 ')");
  ok('32b 單步後輸出燈號亮、待套用標記清除', await pg.evaluate(() => document.querySelector('.lamp').classList.contains('on') && !document.querySelector('#io .pend')));
  await pg.screenshot({ path: SS4 + 'sim_step_lamp_on.png' });
  await pg.click('#sim_run'); await pg.waitForTimeout(1200);
  const runSt = await pg.evaluate(() => [document.getElementById('simmode').textContent, document.getElementById('sim_pause').disabled, document.getElementById('sim_step').disabled, +document.getElementById('simclk').textContent.match(/週期 (\d+)/)[1]]);
  ok('33 連續執行:狀態「執行中」、暫停可按、單步停用、週期持續增加', runSt[0] === '執行中' && !runSt[1] && runSt[2] && runSt[3] > 30, JSON.stringify(runSt));
  ok('33b 狀態列顯示模擬週期', /模擬 週期 \d+/.test(await pg.innerText('#st_run')), await pg.innerText('#st_run'));
  await pg.screenshot({ path: SS4 + 'sim_running.png' });
  await pg.click('#sim_pause'); await pg.waitForTimeout(150);
  const c1 = await pg.innerText('#simclk'); await pg.waitForTimeout(500);
  ok('34 暫停後週期不再增加', c1 === await pg.innerText('#simclk') && await pg.innerText('#simmode') === '暫停', c1);
  ok('34b 執行中波形跟隨最新週期', await pg.evaluate(() => { const n = lastWave.rows.length, [i0, sp] = wvRange(n); return i0 + sp === n; }));
  const cntBefore = await pg.evaluate(() => +document.querySelector('#io .val').textContent);
  ok('34c TON 計時後內部計數 cnt 增加', cntBefore > 0, 'cnt=' + cntBefore);
  await pg.click('.sw[aria-label=stop]'); await pg.keyboard.press('Alt+s'); await pg.waitForTimeout(400);
  ok('35 Alt+S 單步:stop 生效後燈號熄滅', await pg.evaluate(() => !document.querySelector('.lamp').classList.contains('on')));
  // 縮放 / 平移 / 游標
  const sp0 = await pg.evaluate(() => wv.span);
  await pg.click('[aria-label=放大]'); const sp1 = await pg.evaluate(() => wv.span);
  // 先把波形捲進畫面再取座標(原本依前面頁籤留下的捲動位置,畫布可能剛好在視窗底下,滑鼠座標落在視窗外 → 偶發失敗)
  await pg.locator('#wave').scrollIntoViewIfNeeded();
  const box = await pg.locator('#wave').boundingBox();
  await pg.mouse.move(box.x + box.width * 0.6, box.y + 20); await pg.mouse.wheel(0, 200); await pg.waitForTimeout(100);
  const sp2 = await pg.evaluate(() => wv.span);
  ok('36 放大按鈕與滾輪縮放改變可視範圍', sp1 < sp0 && sp2 > sp1, [sp0, sp1, sp2].join('→'));
  await pg.mouse.move(box.x + box.width * 0.5, box.y + 20); await pg.waitForTimeout(100);
  ok('37 游標讀值顯示週期與時間', /游標 週期 \d+ · \d+ ms/.test(await pg.innerText('#wavecur')), await pg.innerText('#wavecur'));
  const i0a = await pg.evaluate(() => wv.i0);
  await pg.mouse.down(); await pg.mouse.move(box.x + box.width * 0.8, box.y + 20, { steps: 4 }); await pg.mouse.up();
  ok('37b 拖曳平移', await pg.evaluate(() => wv.i0) !== i0a || i0a === 0, i0a + '→' + await pg.evaluate(() => wv.i0));
  await pg.dblclick('#wave'); ok('37c 雙擊全覽', await pg.evaluate(() => wv.i0 === 0 && wv.span === lastWave.rows.length));
  await pg.screenshot({ path: SS4 + 'wave_cursor.png' });
  // STRING 與長名稱:文字帶、無 NaN、標籤不重疊
  const strProg = "PROGRAM S\nVAR_INPUT go : BOOL; END_VAR\nVAR_OUTPUT msg : STRING; very_long_variable_name_for_label_test : INT; ratio : REAL; END_VAR\nVAR n : INT; END_VAR\nn := n + 1;\nIF go THEN msg := 'RUNNING'; ELSE msg := 'IDLE'; END_IF;\nvery_long_variable_name_for_label_test := n MOD 7;\nratio := INT_TO_REAL(n) / 3.0;\nEND_PROGRAM";
  await pg.fill('#code', strProg);
  await pg.evaluate(() => { window.__txt = []; const f = CanvasRenderingContext2D.prototype.fillText; CanvasRenderingContext2D.prototype.fillText = function (t, ...a) { window.__txt.push(String(t)); return f.call(this, t, ...a); }; });
  await pg.fill('#events', '10:go=true\n30:go=false'); await pg.fill('#cycles', '40');
  await pg.click('#batchbtn'); await pg.waitForFunction("document.getElementById('simmode').textContent=='批次回放'");
  const lanes = await pg.evaluate(() => wv.lanes.map(l => ({ nm: l.nm, kind: l.kind, y: l.y, h: l.h })));
  ok('38 STRING 以文字帶顯示,內容可讀、沒有 NaN', lanes.find(l => l.nm === 'msg').kind === 'str' && await pg.evaluate(() => __txt.includes("'RUNNING'") && __txt.includes("'IDLE'") && !__txt.some(t => t.includes('NaN'))));
  ok('38b 每個變數一條不重疊的軌道', lanes.every((l, i) => i === 0 || l.y >= lanes[i - 1].y + lanes[i - 1].h), lanes.map(l => l.nm + ':' + l.y).join(' '));
  ok('38c 長變數名截斷不壓到波形區', await pg.evaluate(() => { const g = document.getElementById('wave').getContext('2d'); g.font = '600 12px ' + getComputedStyle(document.documentElement).getPropertyValue('--font-code'); return __txt.filter(t => t.startsWith('very_long')).every(t => t.endsWith('…') && g.measureText(t).width <= wv.LM - 12); }));
  ok('38d 數值軌顯示範圍', await pg.evaluate(() => __txt.some(t => /^0…6$/.test(t))));
  const bx2 = await pg.locator('#wave').boundingBox();
  await pg.mouse.move(bx2.x + wv_x(bx2, 20, 40), bx2.y + 20); await pg.waitForTimeout(150);
  ok('39 批次回放:游標移到週期 21,I/O 面板顯示該週期值', await pg.evaluate(() => document.querySelector('.sw[aria-label=go]').getAttribute('aria-checked') === 'true' && document.querySelector('.sw').disabled), await pg.innerText('#wavecur'));
  await pg.screenshot({ path: SS4 + 'wave_string_lanes.png' });
  await pg.evaluate(() => setTheme('dark')); await pg.waitForTimeout(150); await pg.screenshot({ path: SS4 + 'dark_sim.png' });
  await pg.evaluate(() => setTheme('auto'));
  // 互動模擬執行期錯誤:停止並標記行號
  await pg.fill('#code', 'PROGRAM E\nVAR a : ARRAY[1..3] OF INT; i : INT; END_VAR\ni := i + 1;\na[i] := i;\nEND_PROGRAM');
  await pg.click('#sim_run'); await pg.waitForFunction("document.getElementById('simmode').textContent=='錯誤'", null, { timeout: 5000 });
  ok('40 互動模擬執行期錯誤:停止、狀態「錯誤」、標記第 4 行', await pg.evaluate(() => !sim.run && document.querySelectorAll('#gutter div')[3].classList.contains('er')));
  await pg.screenshot({ path: SS4 + 'sim_runtime_error.png' });
  await pg.evaluate(() => { document.getElementById('chkout').hidden = true; });
  await pg.fill('#events', '2:start=true\n40:start=false\n60:stop=true'); await pg.fill('#cycles', '80');
  // UI3: 程式碼編輯器 — 行號、語法色彩、即時檢查標記、點問題跳行、快捷鍵、捲動同步
  await T('gen'); await pg.fill('#code', motor); await pg.waitForTimeout(300);
  const nl = motor.split('\n').length;
  ok('23 行號數量 = 程式行數', await pg.locator('#gutter div').count() - 1 === nl, nl + ' lines');
  ok('23b ST 語法色彩(關鍵字/型別/FB/時間常數/註解)', await pg.evaluate(() => ['kw', 'ty', 'fb', 'num'].every(c => document.querySelector('#hl .t-' + c))));
  ok('23c 上色層與輸入框字型/行高/內距一致(游標不會錯位)', await pg.evaluate(() => { const a = getComputedStyle(document.getElementById('hl')), b = getComputedStyle(document.getElementById('code'));
    return ['fontFamily', 'fontSize', 'lineHeight', 'paddingTop', 'paddingLeft', 'whiteSpace', 'letterSpacing'].every(k => a[k] === b[k]); }));
  const bad = 'PROGRAM X\nVAR a : INT; END_VAR\na := 1;\nb := a + 1;\nEND_PROGRAM';
  const nToast = await pg.locator('.toast').count();
  await pg.fill('#code', bad);
  await pg.waitForFunction("document.querySelector('#gutter div:nth-child(4)').classList.contains('er')", null, { timeout: 4000 });
  ok('24 輸入後自動檢查,錯誤行(第 4 行)標記在行號與程式行', await pg.evaluate(() => document.querySelectorAll('#hl .l')[3].classList.contains('er') && document.querySelectorAll('#gutter .er').length === 1));
  ok('24b 自動檢查不跳 toast、不自動展開問題抽屜', (await pg.locator('.toast').count()) <= nToast && await pg.evaluate(() => document.getElementById('chkout').hidden));
  ok('24c 狀態列與抽屜摘要同步更新', /1 錯/.test(await pg.innerText('#st_chk')) && /1 錯誤/.test(await pg.innerText('#drawerinfo')));
  await pg.screenshot({ path: SS3 + 'editor_error_marked.png' });
  await pg.click('#drawer>div'); await pg.click('#chkout .iss[data-line="4"]');
  const sel = await pg.evaluate(() => { const t = document.getElementById('code'); return [document.activeElement === t, t.value.slice(t.selectionStart, t.selectionEnd)]; });
  ok('25 點擊問題跳到該行並選取', sel[0] && sel[1] === 'b := a + 1;', JSON.stringify(sel));
  ok('25b 游標位置顯示行 4', (await pg.innerText('#curpos')).includes('行 4'), await pg.innerText('#curpos'));
  await pg.screenshot({ path: SS3 + 'editor_jump_to_issue.png' });
  await pg.fill('#code', 'PROGRAM X\nVAR a : INT; END_VAR\nIF a > 1 THEN\n  a := 0;\nEND_PROGRAM');
  await pg.waitForFunction("document.querySelector('#gutter div:nth-child(5)').classList.contains('er')", null, { timeout: 4000 });
  ok('26 語法錯誤也有行號並標記(第 5 行)', (await pg.innerText('#chkout')).includes('line 5'));
  // 快捷鍵:Tab 縮排、Enter 自動縮排、Ctrl+/ 註解、Ctrl+Enter 執行
  await pg.fill('#code', 'PROGRAM K\nVAR a : INT; END_VAR\nIF a = 0 THEN\nEND_PROGRAM');
  await pg.evaluate(() => { const t = document.getElementById('code'); const i = t.value.indexOf('THEN') + 4; t.focus(); t.setSelectionRange(i, i); });
  await pg.keyboard.press('Enter'); await pg.keyboard.type('a := 1;');
  ok('27 THEN 後 Enter 自動縮排 4 格', (await pg.inputValue('#code')).includes('THEN\n    a := 1;'), JSON.stringify((await pg.inputValue('#code')).split('\n')[3]));
  await pg.keyboard.press('Control+/');
  ok('27b Ctrl+/ 註解目前行', (await pg.inputValue('#code')).includes('    // a := 1;'));
  await pg.keyboard.press('Control+/');
  ok('27c 再按 Ctrl+/ 取消註解', (await pg.inputValue('#code')).includes('    a := 1;') && !(await pg.inputValue('#code')).includes('//'));
  await pg.keyboard.press('Tab');
  ok('27d Tab 縮排並保留焦點在編輯器', (await pg.inputValue('#code')).includes('        a := 1;') && await pg.evaluate(() => document.activeElement.id === 'code'));
  await pg.keyboard.press('Shift+Tab');
  ok('27e Shift+Tab 取消縮排', (await pg.inputValue('#code')).includes('\n    a := 1;'));
  await pg.keyboard.press('Control+z');
  ok('27f Ctrl+Z 可復原編輯器操作', (await pg.inputValue('#code')).includes('        a := 1;'));
  await pg.keyboard.press('Escape'); await pg.keyboard.press('Tab');
  ok('27g Esc 後 Tab 可離開編輯器(鍵盤不受困)', await pg.evaluate(() => document.activeElement.id !== 'code'));
  await pg.fill('#code', motor); await pg.focus('#code');
  await pg.evaluate(() => { document.getElementById('runst').textContent = ''; });
  await pg.keyboard.press('Control+Enter');
  await pg.waitForFunction("document.getElementById('runst').textContent.includes('週期')");
  ok('28 Ctrl+Enter 切到模擬頁並執行', await pg.evaluate(() => document.getElementById('tab_sim').classList.contains('on')));
  // 長程式:跳到第 180 行後,上色層與行號跟著捲動
  await T('gen');
  const long = 'PROGRAM L\nVAR i : INT; END_VAR\n' + Array.from({ length: 200 }, (_, k) => 'i := i + ' + k + '; (* line ' + (k + 3) + ' *)').join('\n') + '\nEND_PROGRAM';
  await pg.fill('#code', long); await pg.evaluate(() => jumpTo(180));
  const sc = await pg.evaluate(() => [document.getElementById('code').scrollTop, document.getElementById('hl').scrollTop, document.getElementById('gutter').scrollTop]);
  ok('29 長程式跳行後捲動同步(輸入框/上色層/行號)', sc[0] > 0 && sc[0] === sc[1] && sc[1] === sc[2], sc.join(','));
  const vis = await pg.evaluate(() => { const g = document.querySelectorAll('#gutter div')[179].getBoundingClientRect(), e = document.getElementById('editor').getBoundingClientRect(); return g.top >= e.top && g.bottom <= e.bottom; });
  ok('29b 第 180 行在可視範圍', vis);
  await pg.screenshot({ path: SS3 + 'editor_long_jump.png' });
  // 程式化載入(點位表 → VAR)也會重繪
  await pg.fill('#tags', fs.readFileSync(R + 'examples/points.csv', 'utf8'));
  await pg.click('text=點位表 → VAR 宣告'); await pg.waitForTimeout(600);
  ok('30 程式由點位表產生後行號/上色重繪', await pg.evaluate(() => document.querySelectorAll('#gutter div').length - 1 === document.getElementById('code').value.split('\n').length));
  await pg.fill('#code', bad); await pg.waitForFunction("document.querySelector('#gutter .er')", null, { timeout: 4000 });
  for (const th of ['light', 'dark']) { await pg.evaluate(t => setTheme(t), th); await pg.waitForTimeout(150); await pg.screenshot({ path: SS3 + th + '_editor.png' }); }
  await pg.evaluate(() => setTheme('auto')); await pg.fill('#code', motor);

  // ===== UI6 情境表格編輯器 + 匯出卡片 =====
  await pg.fill('#code', motor); await T('test');
  if (await pg.isVisible('#scnview_j')) await pg.click('#scnmode_t');
  await pg.evaluate(() => { scn.rows = []; scnToJson(); scnRender(); });
  await pg.waitForSelector('#scnvars button[data-v=start]');
  ok('41 變數晶片:由程式擷取輸入/輸出(start 藍、motor 綠)', await pg.evaluate(() => document.querySelector('#scnvars button[data-v=start]').classList.contains('in') && document.querySelector('#scnvars button[data-v=motor]').classList.contains('out')));
  // 不寫 JSON:按新增步驟、填表格、點變數晶片
  await pg.click('.scnfoot button');
  await pg.click('#scnvars button[data-v=start]');
  await pg.fill('#scnbody input[data-i="0"][data-k=name]', 'run');
  await pg.fill('#scnbody input[data-i="0"][data-k=n]', '600');
  await pg.click('#scnbody input[data-i="0"][data-k=expect]');
  await pg.click('#scnvars button[data-v=motor]');
  await pg.click('.scnfoot button');
  await pg.fill('#scnbody input[data-i="1"][data-k=name]', 'halt');
  await pg.fill('#scnbody input[data-i="1"][data-k=set]', 'start=FALSE; stop=TRUE');
  await pg.fill('#scnbody input[data-i="1"][data-k=n]', '1');
  await pg.selectOption('#scnbody select[data-i="1"]', 'cyc');
  await pg.fill('#scnbody input[data-i="1"][data-k=expect]', 'motor=FALSE; cnt=0');
  const sj = JSON.parse(await pg.inputValue('#scn'));
  ok('42 表格編輯即時同步成 JSON', sj.steps.length === 2 && sj.steps[0].set.start === true && sj.steps[0].ms === 600 && sj.steps[0].expect.motor === true && sj.steps[1].cycles === 1 && sj.steps[1].expect.cnt === 0, JSON.stringify(sj.steps));
  await pg.click('#tstbtn'); await pg.waitForSelector('#scnbody tr.pass, #scnbody tr.fail');
  const rcls = await pg.evaluate(() => [...document.querySelectorAll('#scnbody tr.main')].map(r => r.className.replace('main ', '')));
  ok('43 不寫 JSON 跑出逐步結果:步驟 1 通過、步驟 2 失敗(cnt 實際值 ≠ 0)', rcls[0] === 'pass' && rcls[1] === 'fail' && (await pg.innerText('#scnbody tr.rrow >> nth=1')).includes('預期 0'), rcls.join(',') + ' | ' + (await pg.innerText('#scnbody tr.rrow >> nth=1')).replace(/\n/g, ' '));
  ok('43b 狀態列顯示情境 FAIL', /FAIL/.test(await pg.innerText('#st_tst')));
  await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: SS6 + 'scenario_table_fail.png' });
  await pg.fill('#scnbody input[data-i="1"][data-k=expect]', 'motor=FALSE');
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.startsWith('PASS')");
  ok('44 修正預期後全部通過(2/2)', (await pg.innerText('#tstout')).includes('2/2') && await pg.evaluate(() => [...document.querySelectorAll('#scnbody tr.main')].every(r => r.classList.contains('pass'))), await pg.innerText('#tstout'));
  await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: SS6 + 'scenario_table_pass.png' });
  // 格式錯誤欄位:紅框、不送出
  await pg.fill('#scnbody input[data-i="1"][data-k=expect]', 'motor FALSE');
  ok('45 格式錯誤欄位標紅框並說明', await pg.evaluate(() => { const e = document.querySelector('#scnbody input[data-i="1"][data-k=expect]'); return e.classList.contains('bad') && e.title.includes('缺少 ='); }));
  await pg.click('#tstbtn'); await pg.waitForTimeout(300);
  ok('45b 有格式錯誤時不執行並提示', (await pg.innerText('#toasts')).includes('格式錯誤'));
  await pg.fill('#scnbody input[data-i="1"][data-k=expect]', 'motor=FALSE');
  // 上移/刪除
  await pg.click('#scnbody button[data-act=up][data-i="1"]');
  ok('46 上移步驟', JSON.parse(await pg.inputValue('#scn')).steps.map(x => x.name).join() === 'halt,run');
  await pg.click('#scnbody button[data-act=del][data-i="0"]');
  ok('46b 刪除步驟', JSON.parse(await pg.inputValue('#scn')).steps.map(x => x.name).join() === 'run');
  // JSON ⇄ 表格
  await pg.click('#scnmode_j');
  await pg.fill('#scn', '{"scan_ms": 50, "steps": [{"name": "j1", "set": {"start": true}, "cycles": 3, "expect": {"motor": true}}]}');
  await pg.click('#scnmode_t');
  ok('47 JSON 切回表格:步驟與掃描週期帶入', await pg.inputValue('#scnbody input[data-i="0"][data-k=name]') === 'j1' && await pg.inputValue('#scnscan') === '50' && await pg.inputValue('#scnbody select[data-i="0"]') === 'cyc');
  await pg.click('#scnmode_j'); await pg.fill('#scn', '{"steps": [');
  await pg.click('#scnmode_t');
  ok('47b JSON 格式錯誤時留在 JSON 模式並提示', await pg.isVisible('#scnview_j') && (await pg.innerText('#toasts')).includes('JSON'));
  await pg.fill('#scn', '{"scan_ms": 100, "steps": [{"name": "s", "cycles": 1}, {"name": "bad", "expect": {"nope": true}}]}');
  await pg.click('#scnmode_t');
  await pg.click('#tstbtn'); await pg.waitForSelector('#scnbody tr.err');
  ok('48 執行期錯誤標在出錯的步驟列(第 2 步 unknown variable)', await pg.evaluate(() => document.querySelectorAll('#scnbody tr.main')[1].classList.contains('err')) && (await pg.innerText('#scnbody tr.rrow.err')).includes('nope'));
  // 匯出卡片
  await T('exp'); await pg.waitForSelector('.xcard[data-fmt=l5x]');
  const cards = await pg.evaluate(() => [...document.querySelectorAll('.xcard')].map(c => c.dataset.fmt + ':' + c.className.split(' ')[1]));
  ok('49 匯出卡片 6 種格式皆可匯出(motor.st)', cards.length === 6 && cards.every(c => c.endsWith(':ok')), cards.join(' '));
  ok('49b Rockwell 卡片顯示方言警告數', (await pg.innerText('.xcard[data-fmt=l5x] .badge')).includes('警告'));
  await pg.click('.xcard[data-fmt=l5x] summary');
  await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: SS6 + 'export_cards.png' });
  await pg.click('.xcard[data-fmt=l5x] .iss[data-line="4"]');
  ok('49c 點方言警告跳到程式第 4 行', await pg.evaluate(() => ed.cur === 4));
  await pg.click('.xcard[data-fmt=scl] button:has-text("預覽")');
  await pg.waitForFunction("document.getElementById('exppv').textContent.includes('ORGANIZATION_BLOCK')", null, { timeout: 4000 }).catch(() => {});
  ok('50 預覽 SCL 內容', (await pg.innerText('#exppv')).includes('ORGANIZATION_BLOCK'), (await pg.innerText('#exppvt')));
  await pg.fill('#code', fs.readFileSync(R + 'examples/aoi_l5x.st', 'utf8'));  // M42:STRUCT 已可匯出 GX,改用 FUNCTION_BLOCK 範例
  await pg.waitForFunction("document.querySelector('.xcard[data-fmt=gxworks]') && document.querySelector('.xcard[data-fmt=gxworks]').classList.contains('no')", null, { timeout: 4000 });
  ok('51 程式改變後卡片自動更新:GX Works3 不支援 FUNCTION_BLOCK 並說明原因、下載停用', (await pg.innerText('.xcard[data-fmt=gxworks] .why')).includes('FUNCTION_BLOCK') && await pg.isDisabled('.xcard[data-fmt=gxworks] .xdl') && await pg.evaluate(() => document.querySelector('.xcard[data-fmt=l5x]').classList.contains('ok')));
  await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: SS6 + 'export_unsupported.png' });
  await pg.evaluate(() => setTheme('dark')); await pg.waitForTimeout(150); await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: SS6 + 'dark_export.png' });
  // ===== M33 自訂 FUNCTION / FUNCTION_BLOCK 匯出 =====
  {
    const SSM = path.resolve(process.env.M33_SHOTS || S) + '/'; fs.mkdirSync(SSM, { recursive: true });
    const clr = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
    await pg.evaluate(() => setTheme('light'));
    await pg.fill('#code', fs.readFileSync(R + 'examples/userpou_export.st', 'utf8'));
    await pg.waitForFunction("document.querySelector('.xcard[data-fmt=l5x]') && document.querySelector('.xcard[data-fmt=l5x]').classList.contains('no')", null, { timeout: 4000 });
    const st = await pg.evaluate(() => Object.fromEntries([...document.querySelectorAll('.xcard')].map(c => [c.dataset.fmt, c.className.split(' ')[1]])));
    ok('84 自訂 POU:PLCopen / SCL / ST 可匯出,L5X / GX Works3 / Sysmac 標示不支援', st.plcopen === 'ok' && st.scl === 'ok' && st.st === 'ok' && st.l5x === 'no' && st.gxworks === 'no' && st.sysmac === 'no', JSON.stringify(st));
    ok('85 L5X 卡片說明原因(Add-On Instruction)且下載停用', (await pg.innerText('.xcard[data-fmt=l5x] .why')).includes('Add-On Instruction') && await pg.isDisabled('.xcard[data-fmt=l5x] .xdl'));
    await pg.click('.xcard[data-fmt=scl] button:has-text("預覽")');
    await pg.waitForFunction("document.getElementById('exppv').textContent.includes('FUNCTION_BLOCK \"Latch\"')", null, { timeout: 4000 }).catch(() => {});
    const pv = await pg.innerText('#exppv');
    ok('86 SCL 預覽:FC / FB / OB、位置引數改具名、Temp 初值移入本體', pv.includes('FUNCTION "Scale" : REAL') && pv.includes('FUNCTION_BLOCK "Latch"') && pv.includes('ORGANIZATION_BLOCK "Main"') && pv.includes('"Scale"(raw := level_raw, hi := 200.0)') && pv.includes('VAR_TEMP') && pv.includes('k := 100.0;'));
    await clr(); await pg.screenshot({ path: SSM + 'export_cards_userpou.png' });
    await pg.locator('#exppv').screenshot({ path: SSM + 'scl_preview.png' }).catch(() => {});
    const [d1] = await Promise.all([pg.waitForEvent('download'), pg.click('.xcard[data-fmt=plcopen] .xdl')]);
    const x1 = fs.readFileSync(await d1.path(), 'utf8');
    ok('87 下載 PLCopen XML:4 個 pou(function×2、functionBlock、program)與 returnType', (x1.match(/<pou /g) || []).length === 4 && (x1.match(/pouType="function"/g) || []).length === 2 && x1.includes('pouType="functionBlock"') && x1.includes('<returnType><REAL/></returnType>'), d1.suggestedFilename() + ' ' + x1.length + ' chars');
    const [d2] = await Promise.all([pg.waitForEvent('download'), pg.click('.xcard[data-fmt=scl] .xdl')]);
    const x2 = fs.readFileSync(await d2.path(), 'utf8');
    ok('88 下載 SCL 與預覽一致', d2.suggestedFilename().endsWith('.scl') && x2.includes('END_FUNCTION_BLOCK') && x2.includes('l1 : "Latch";'), d2.suggestedFilename());
    await pg.click('.xcard[data-fmt=plcopen] button:has-text("預覽")');
    await pg.waitForFunction("document.getElementById('exppv').textContent.includes('functionBlock')", null, { timeout: 4000 }).catch(() => {});
    ok('89 PLCopen 預覽含 functionBlock', (await pg.innerText('#exppv')).includes('pouType="functionBlock"'));
    await clr(); await pg.screenshot({ path: SSM + 'plcopen_preview.png' });
    // 同一份程式在虛擬 PLC 上可執行(匯出前先驗證)
    await T('sim'); await pg.click('text=靜態檢查').catch(() => {});
    await pg.evaluate(() => setTheme('dark')); await pg.waitForTimeout(150);
    await T('exp'); await pg.waitForSelector('.xcard[data-fmt=scl].ok'); await clr(); await pg.screenshot({ path: SSM + 'dark_export_userpou.png' });
  }
  await pg.fill('#code', motor); await T('test'); await pg.click('#scnmode_j');
  await pg.fill('#scn', '{"scan_ms": 100, "steps": [\n {"name": "start", "set": {"start": true}, "ms": 600, "expect": {"motor": true, "t.Q": true}},\n {"name": "stop", "set": {"start": false, "stop": true}, "cycles": 1, "expect": {"motor": false}}\n]}');
  await pg.click('#scnmode_t'); await pg.click('#tstbtn'); await pg.waitForSelector('#scnbody tr.pass');
  await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: SS6 + 'dark_scenario.png' });
  await pg.evaluate(() => setTheme('auto'));
  const ns2 = await pg.evaluate('document.documentElement.scrollHeight <= window.innerHeight');
  ok('52 測試/匯出頁仍整頁無垂直捲動', ns2);
  // ===== UI5 點位表預覽 + 產生時間軸 + 修正輪差異(mock provider,離線) =====
  const clr = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  await T('gen');
  await pg.fill('#tags', fs.readFileSync(R + 'examples/points.csv', 'utf8'));
  await pg.waitForSelector('#tagpv table.tagpv');
  const tpv = await pg.innerText('#tagpv');
  ok('60 點位表即時預覽:4 列、依方向分組、可轉換', (await pg.locator('#tagpv tbody tr').count()) === 4 && tpv.includes('輸入 2') && tpv.includes('輸出 1') && tpv.includes('可轉成'), tpv.split('\n')[0]);
  await pg.fill('#tags', 'name,type,direction,comment\nstart,BOOL,IN,啟動\nStart,BOOL,IN,重複\n9bad,INT,OUT,\nlevel,,VAR,');
  await pg.waitForFunction("document.querySelectorAll('#tagpv tr.bad').length===3");
  ok('61 點位表錯誤逐列標紅(重複/非法名稱/缺型別)', (await pg.innerText('#tagpv')).includes('3 處錯誤'));
  await clr(); await pg.screenshot({ path: SS5 + 'tag_preview_errors.png' });
  await pg.setInputFiles('#tagsfile', R + 'examples/points.csv');
  await pg.waitForFunction("document.querySelectorAll('#tagpv tr.bad').length===0 && document.querySelectorAll('#tagpv tbody tr').length===4");
  ok('62 上傳點位表檔案也會更新預覽', true);
  await T('test'); await pg.click('#scnmode_j');
  await pg.fill('#scn', '{"scan_ms": 10, "steps": [{"name": "run", "set": {"start": true}, "cycles": 1, "expect": {"motor": true, "alarm_lamp": false}}]}');
  await pg.click('#scnmode_t');
  await T('set'); await pg.selectOption('#prov', 'mock'); await pg.fill('#key', ''); await T('gen');
  ok('63 狀態列顯示 LLM:mock', (await pg.innerText('#st_llm')).includes('mock'));
  await pg.click('text=產生 ST');
  // M40 起改為串流:等整個流程完成(沒有進行中列)再讀時間軸
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(') && !document.querySelector('#gentl li.pend')", null, { timeout: 15000 });
  const tl = await pg.innerText('#gentl');
  ok('64 時間軸:初稿 ✘ 1 錯 → 第 1 輪修正 ✔ 通過', (await pg.locator('#gentl li').count()) === 2 && tl.includes('初稿') && tl.includes('✘ 1 錯') && tl.includes('第 1 輪修正') && tl.includes('經 1 輪修正後通過'), tl.replace(/\n/g, ' ').slice(0, 120));
  ok('65 時間軸列出初稿錯誤訊息與行號', tl.includes('undeclared variable alarm_lamp') && /line \d+/.test(tl));
  const df = await pg.innerText('#gendiffh');
  ok('66 自動顯示最後一輪差異 +1 −0,新增行標綠', df.includes('+1') && df.includes('−0') && (await pg.locator('#gendiffb .dl.add').count()) === 1 && (await pg.innerText('#gendiffb .dl.add')).includes('alarm_lamp : BOOL'), df);
  ok('67 產生後編輯器是最終程式碼,無錯誤標記', (await pg.inputValue('#code')).includes('alarm_lamp : BOOL') && (await pg.locator('#gutter .er').count()) === 0);
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'start' })); await clr(); await pg.screenshot({ path: SS5 + 'timeline_diff.png' });
  await pg.click('#gentl li[data-k="0"] >> text=套用');
  await pg.waitForFunction("document.querySelectorAll('#gutter .er').length>0");
  ok('68 套用初稿:編輯器換成初稿並標出錯誤行', !(await pg.inputValue('#code')).includes('alarm_lamp : BOOL'));
  await pg.click('#gentl li[data-k="1"] >> text=差異');
  ok('69 點「差異」選取該輪', await pg.evaluate(() => document.querySelector('#gentl li[data-k="1"]').classList.contains('sel')));
  await pg.click('#gentl li[data-k="1"] >> text=套用');
  await pg.evaluate(() => setTheme('dark')); await pg.waitForTimeout(150); await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'start' })); await clr(); await pg.screenshot({ path: SS5 + 'dark_timeline.png' });
  await pg.evaluate(() => setTheme('auto'));
  await pg.uncheck('#usescn'); await T('test'); await pg.click('#scnmode_j'); await pg.fill('#scn', '{"steps": [{"cycles": 1, "expect": {"t.Q": true}}]}'); await pg.click('#scnmode_t'); await T('gen');
  await pg.click('text=產生 ST'); await pg.waitForFunction("document.querySelectorAll('#gentl li').length===2 && document.getElementById('gentl').textContent.includes('經 1 輪修正後通過')");
  ok('69b 取消「以情境驗證」時不送出測試頁情境', true);
  await pg.check('#usescn'); await pg.click('text=產生 ST'); await pg.waitForFunction("document.getElementById('gentl').textContent.includes('仍有')");
  ok('69c 勾選時情境錯誤(未知變數 t.Q)顯示在每一輪', (await pg.innerText('#gentl')).includes('scenario could not run'));
  await pg.uncheck('#usescn');
  await T('set'); await pg.fill('#rounds', '0'); await T('gen'); await pg.click('text=產生 ST');
  await pg.waitForFunction("document.querySelectorAll('#gentl li[data-k]').length===1 && !document.querySelector('#gentl li.pend')");  // M40:串流進行中列不算輪次
  ok('70 修正輪數 0:只有初稿、標示未通過、不顯示差異', (await pg.innerText('#gentl')).includes('仍有 1 個錯誤') && await pg.isHidden('#gendiff'));
  await pg.check('#usescn'); await T('set'); await pg.fill('#rounds', '3'); await pg.selectOption('#prov', 'ollama'); await T('gen');
  const ns5 = await pg.evaluate('document.documentElement.scrollHeight <= window.innerHeight');
  ok('71 產生頁整頁無垂直捲動', ns5);
  await pg.setViewportSize({ width: 390, height: 844 });
  await clr(); await pg.screenshot({ path: SS5 + 'mobile_timeline.png', fullPage: true });
  await pg.setViewportSize({ width: 1280, height: 800 });
  // ===== UI7 響應式 / 分欄 / 設定記憶 / 無障礙 =====
  const SS7 = path.resolve(process.env.UI7_SHOTS || S) + '/'; fs.mkdirSync(SS7, { recursive: true });
  await pg.setViewportSize({ width: 1280, height: 800 }); await T('gen');
  const cw = async () => (await pg.locator('#codepane').boundingBox()).width;
  const sb = await pg.locator('#split').boundingBox(), w0 = await cw();
  await pg.mouse.move(sb.x + 3, sb.y + sb.height / 2); await pg.mouse.down(); await pg.mouse.move(sb.x + 3 + 200, sb.y + sb.height / 2, { steps: 6 }); await pg.mouse.up();
  const w1 = await cw(), v1 = +(await pg.getAttribute('#split', 'aria-valuenow'));
  ok('72 拖曳分欄:程式碼欄變寬且 aria-valuenow 更新', w1 - w0 > 150 && v1 > 55, `${Math.round(w0)}→${Math.round(w1)}px, ${v1}%`);
  await pg.focus('#split'); await pg.keyboard.press('ArrowLeft'); const v2 = +(await pg.getAttribute('#split', 'aria-valuenow'));
  await pg.keyboard.press('End'); const v3 = +(await pg.getAttribute('#split', 'aria-valuenow'));
  await pg.mouse.move(0, 0); await pg.mouse.down(); await pg.mouse.move(-500, 0); await pg.mouse.up();
  const nsx = await pg.evaluate('document.documentElement.scrollWidth <= window.innerWidth && document.documentElement.scrollHeight <= window.innerHeight');
  ok('73 鍵盤調整分欄(←-2%、End=75%)且限制在範圍內、無整頁捲動', v2 === v1 - 2 && v3 === 75 && nsx, `${v2}, ${v3}`);
  await pg.screenshot({ path: SS7 + 'split_75.png' });
  await pg.dblclick('#split'); ok('74 雙擊分欄還原 50%', (await pg.getAttribute('#split', 'aria-valuenow')) === '50');
  // 設定記憶
  await pg.keyboard.press('ArrowRight'); await pg.keyboard.press('ArrowRight'); await pg.keyboard.press('ArrowRight');  // 56%
  await T('set'); await pg.selectOption('#prov', 'mock'); await pg.fill('#model', 'mem-model'); await pg.fill('#rounds', '2'); await pg.fill('#key', 'SECRET-MEM-KEY'); await pg.fill('#base', 'http://h:1');
  await pg.selectOption('#profile', 'rockwell');
  await pg.fill('#code', 'PROGRAM Mem\nVAR x : INT; END_VAR\nx := x + 1;\nEND_PROGRAM'); await T('sim'); await pg.fill('#cycles', '42'); await pg.waitForTimeout(500);
  await pg.reload(); await pg.waitForFunction("document.querySelectorAll('#profile option').length>3"); await pg.waitForTimeout(300);
  const restored = await pg.evaluate(() => ({ prov: prov.value, model: model.value, rounds: rounds.value, key: key.value, base: base.value, profile: profile.value, cycles: cycles.value, code: code.value, split: split.getAttribute('aria-valuenow'), tab: document.querySelector('.tab.on').id, pill: st_llm.textContent }));
  ok('75 重新整理後還原 provider/model/輪數/base/profile/週期/分欄/頁籤/程式碼草稿', restored.prov === 'mock' && restored.model === 'mem-model' && restored.rounds === '2' && restored.base === 'http://h:1' && restored.profile === 'rockwell' && restored.cycles === '42' && restored.code.startsWith('PROGRAM Mem') && restored.split === '56' && restored.tab === 'tab_sim' && restored.pill.includes('mock·mem-model'), JSON.stringify({ ...restored, code: restored.code.slice(0, 11) }));
  ok('76 API Key 不被記住,localStorage 中也找不到', restored.key === '' && await pg.evaluate(() => !Object.values(localStorage).some(v => v.includes('SECRET-MEM-KEY'))));
  await T('set'); await pg.uncheck('#keepcode'); await pg.waitForTimeout(100);
  const nocode = await pg.evaluate(() => localStorage.getItem('plcst.code') === null);
  await pg.check('#keepcode'); await pg.screenshot({ path: SS7 + 'settings_memory.png' });
  await pg.click('text=清除記憶'); await pg.reload(); await pg.waitForFunction("document.querySelectorAll('#profile option').length>3"); await pg.waitForTimeout(300);
  const cleared = await pg.evaluate(() => ({ prov: prov.value, rounds: rounds.value, code: code.value, split: split.getAttribute('aria-valuenow'), tab: document.querySelector('.tab.on').id, keys: Object.keys(localStorage) }));
  ok('77 取消「記住程式碼」即刪除草稿;「清除記憶」後回到預設(主題保留)', nocode && cleared.prov === 'ollama' && cleared.rounds === '3' && cleared.code.startsWith('PROGRAM Motor') && cleared.split === '50' && cleared.tab === 'tab_gen', JSON.stringify(cleared).slice(0, 160));
  // 無障礙稽核
  const a11y = await pg.evaluate(() => {
    const bad = [], ids = {}, dup = [];
    document.querySelectorAll('[id]').forEach(e => { if (ids[e.id]) dup.push(e.id); ids[e.id] = 1; });
    const nm = e => (e.getAttribute('aria-label') || (e.labels && e.labels[0] && e.labels[0].textContent) || (e.getAttribute('aria-labelledby') && document.getElementById(e.getAttribute('aria-labelledby'))?.textContent) || e.textContent || e.title || e.placeholder || '').trim();
    document.querySelectorAll('button,input,select,textarea,a[href],[role=button],[role=separator],[role=switch],[role=img],canvas').forEach(e => { if (e.type === 'hidden') return; if (!nm(e)) bad.push(e.outerHTML.slice(0, 60)); });
    return { bad, dup, lang: document.documentElement.lang };
  });
  ok('78 無障礙:所有互動元素都有可讀名稱、無重複 id、html lang', a11y.bad.length === 0 && a11y.dup.length === 0 && a11y.lang === 'zh-Hant', JSON.stringify(a11y).slice(0, 200));
  await pg.evaluate(() => document.activeElement.blur()); await pg.evaluate(() => window.scrollTo(0, 0));
  await pg.keyboard.press('Tab'); const skipF = await pg.evaluate(() => document.activeElement.className === 'skip' && document.activeElement.getBoundingClientRect().top >= 0);
  await pg.keyboard.press('Enter'); const skipT = await pg.evaluate(() => document.activeElement.id === 'code');
  await pg.focus('#drawer>div'); const ex0 = await pg.getAttribute('#drawer>div', 'aria-expanded'); await pg.keyboard.press('Enter'); const ex1 = await pg.getAttribute('#drawer>div', 'aria-expanded'); await pg.keyboard.press(' '); const ex2 = await pg.getAttribute('#drawer>div', 'aria-expanded');
  ok('79 鍵盤:第一個 Tab 是「跳到程式碼」、Enter 進入編輯器;問題抽屜可用 Enter/空白鍵開關且 aria-expanded 同步', skipF && skipT && ex0 === 'false' && ex1 === 'true' && ex2 === 'false', [skipF, skipT, ex0, ex1, ex2].join(','));
  // 手機:底部導覽
  await pg.setViewportSize({ width: 390, height: 844 }); await pg.reload(); await pg.waitForFunction("document.querySelectorAll('#profile option').length>3"); await pg.waitForTimeout(200);
  const mob = await pg.evaluate(() => { const n = document.getElementById('nav').getBoundingClientRect(), bs = [...document.querySelectorAll('#nav button')].filter(b => b.offsetParent);
    return { bottom: Math.round(innerHeight - n.bottom), h: Math.min(...bs.map(b => b.getBoundingClientRect().height)), nb: bs.length, code: !!document.getElementById('codepane').offsetParent, pane: !!document.getElementById('tabpane').offsetParent, sx: document.documentElement.scrollWidth - innerWidth, sy: document.documentElement.scrollHeight - innerHeight, split: !!document.getElementById('split').offsetParent }; });
  ok('80 手機 390px:底部導覽列 8 鍵(程式碼 + 7 個頁籤,≥44px)、預設顯示頁籤內容、無分欄把手、無整頁捲動', mob.bottom === 0 && mob.nb === 8 && mob.h >= 44 && !mob.code && mob.pane && !mob.split && mob.sx <= 0 && mob.sy <= 0, JSON.stringify(mob));
  await pg.screenshot({ path: SS7 + 'mobile_390_gen.png' });
  await pg.click('#nav button[data-t=code]');
  const mc = await pg.evaluate(() => ({ code: !!document.getElementById('codepane').offsetParent, pane: !!document.getElementById('tabpane').offsetParent, on: document.querySelector('#nav .mcode').classList.contains('on'), others: document.querySelectorAll('#nav button.on').length }));
  await pg.screenshot({ path: SS7 + 'mobile_390_code.png' });
  await pg.click('#nav button[data-t=sim]'); const ms = await pg.evaluate(() => !!document.getElementById('tabpane').offsetParent && !document.getElementById('codepane').offsetParent && document.getElementById('tab_sim').classList.contains('on'));
  ok('81 手機:「程式碼」鍵切到編輯器、再點頁籤切回內容', mc.code && !mc.pane && mc.on && mc.others === 1 && ms, JSON.stringify(mc));
  ok('81b 手機:切回頁籤後「程式碼」鍵不再標示為目前頁', await pg.evaluate(() => !document.querySelector('#nav .mcode').classList.contains('on') && document.querySelector('#nav .mcode').getAttribute('aria-current') === 'false'));
  await pg.evaluate(() => { document.getElementById('batchbtn').closest('details').open = true; }); await pg.click('#batchbtn'); await pg.waitForTimeout(500); await pg.screenshot({ path: SS7 + 'mobile_390_sim.png' });
  await pg.click('#nav button[data-t=gen]');
  await pg.evaluate(() => { code.value = 'PROGRAM X\nVAR a:INT; END_VAR\nb := 1;\nEND_PROGRAM'; }); await pg.evaluate(() => chk());
  await pg.waitForFunction("document.querySelector('#chkout .iss')"); await pg.evaluate(() => openDrawer(true));
  await pg.click('#chkout .iss'); const jumped = await pg.evaluate(() => !!document.getElementById('codepane').offsetParent && document.activeElement.id === 'code');
  ok('82 手機:點問題自動切到編輯器並定位', jumped);
  await pg.screenshot({ path: SS7 + 'mobile_390_jump.png' });
  await pg.evaluate(() => { openDrawer(); code.value = document.getElementById('code').defaultValue; }); await pg.click('#nav button[data-t=gen]');
  for (const [w, h, f] of [[768, 1024, 'tablet_768.png'], [1280, 800, 'desktop_1280.png'], [1920, 1080, 'desktop_1920.png'], [390, 844, 'mobile_390.png']]) {
    await pg.setViewportSize({ width: w, height: h }); await pg.waitForTimeout(250);
    const o = await pg.evaluate(() => [document.documentElement.scrollWidth - innerWidth, document.documentElement.scrollHeight - innerHeight]);
    ok(`83 ${w}×${h} 無水平/垂直整頁捲動`, o[0] <= 0 && o[1] <= 0, o.join(','));
    await pg.screenshot({ path: SS7 + f });
  }
  await pg.setViewportSize({ width: 1280, height: 800 });
  // 10. mobile width
  await pg.setViewportSize({ width: 390, height: 844 });
  const overflow = await pg.evaluate('document.documentElement.scrollWidth - window.innerWidth');
  ok('14 手機寬度 390px 無水平捲動', overflow <= 0, 'overflow ' + overflow + 'px');
  await pg.screenshot({ path: S + '07_mobile.png' });
  ok('15 全程無 JS 錯誤', errs.length === 0, errs.join(' | '));
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  console.log(res.filter(r => r.pass).length + '/' + res.length + ' PASS');
  await b.close();
  process.exit(res.every(r => r.pass) ? 0 : 1);
})().catch(e => { console.error('E2E CRASH', e.message); process.exit(2); });
