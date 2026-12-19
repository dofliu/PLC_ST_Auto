// D2 操作手冊 E2E:以題庫 BM-02 正逆轉互鎖,走完「需求 → 產生 → 檢查 → 模擬 → 情境測試 → 匯出」整個流程,
// 每一步留下 docs/user_manual.md 使用的截圖(docs/screenshots/D2/)。
// LLM 以本機假 OpenAI 相容端點(127.0.0.1:8798)回應固定內容:畫面可重現、不需金鑰、不產生費用;
// 初稿故意少宣告 TOF 實例(示範靜態檢查 → 修正),情境驗證那一輪故意少「停止後等待 2 秒」(示範情境 → 修正)。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_d2.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const http = require('http');
const path = require('path');
const R = path.resolve(__dirname, '..') + '/';
const S = path.resolve(process.argv[2] || 'docs/screenshots/D2') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const STUB_PORT = +(process.env.STUB_PORT || 8798);
const BM = R + 'plc_st/benchmark_tasks/02_fwd_rev_interlock/';
fs.mkdirSync(S, { recursive: true });

const REF = fs.readFileSync(BM + 'reference.st', 'utf8').trim();
const DRAFT_UNDECL = REF.replace('VAR\n  coast : TOF;   (* 停止後 2 s 減速等待 *)\nEND_VAR\n', '');       // 忘了宣告 TOF 實例
const DRAFT_NOWAIT = REF.replace('ELSIF NOT fwd AND NOT rev AND NOT wait_lamp THEN', 'ELSIF NOT fwd AND NOT rev THEN');  // 沒等 2 秒就可換向
if (DRAFT_UNDECL === REF || DRAFT_NOWAIT === REF) { console.error('BM-02 參考解格式變了,請更新 ui_d2.js 的初稿替換字串'); process.exit(2); }
const BAD_INTERLOCK = REF.replace('  ELSIF rev_btn AND NOT fwd_btn THEN\n    rev := TRUE;\n  END_IF;\nEND_IF;',
  '  END_IF;\nEND_IF;\nIF rev_btn AND NOT stop THEN rev := TRUE; END_IF;');

let mode = 'undecl'; const prompts = [];
const reply = code => '以下為依需求與點位表撰寫的 ST 程式:\n```st\n' + code + '\n```';
const stub = http.createServer((req, res) => {
  let body = ''; req.on('data', c => body += c);
  req.on('end', () => {
    const msgs = (JSON.parse(body || '{}').messages || []); const user = (msgs.find(m => m.role === 'user') || {}).content || '';
    prompts.push(user);
    const repair = user.includes('Your previous answer:');
    const code = repair ? REF : (mode === 'nowait' ? DRAFT_NOWAIT : DRAFT_UNDECL);
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ choices: [{ message: { content: reply(code) } }], usage: { prompt_tokens: Math.round(user.length / 3), completion_tokens: Math.round(code.length / 3) } }));
  });
});

(async () => {
  await new Promise(r => stub.listen(STUB_PORT, '127.0.0.1', r));
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const clr = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  const shot = async (f, keepToast) => { if (!keepToast) await clr(); await pg.waitForTimeout(200); await pg.screenshot({ path: S + f }); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); await pg.waitForTimeout(100); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const toastTxt = () => pg.evaluate(() => document.getElementById('toasts').innerText);
  const genDone = () => pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(') && !document.querySelector('#gentl li.pend')", null, { timeout: 20000 });
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();

  // ---- 1. 需求輸入:上傳需求文字檔與點位表 CSV,即時預覽 ----
  await pg.setInputFiles('#reqfile', BM + 'requirement.md');
  await pg.setInputFiles('#tagsfile', BM + 'points.csv');
  await pg.waitForFunction("document.querySelectorAll('#tagpv tbody tr').length===6", null, { timeout: 5000 });
  ok('D2-01 上傳需求檔:需求文字載入', (await pg.inputValue('#req')).includes('正逆轉'));
  const pv = await pg.innerText('#tagpv');
  ok('D2-02 上傳點位表:預覽 6 個點位(3 輸入、3 輸出)', /輸入\s*3/.test(pv) && /輸出\s*3/.test(pv), pv.replace(/\n/g, ' ').slice(0, 100));
  await pg.evaluate(() => document.getElementById('tab_gen').scrollTop = 0);
  await shot('01_requirement_tags.png');

  // ---- 2. LLM 設定(截圖時 Base URL 留空,截圖後才指向本機假端點) ----
  await T('set');
  await pg.selectOption('#prov', 'openai'); await pg.fill('#model', 'gpt-5.4-mini');
  await pg.fill('#key', 'sk-demo-not-a-real-key'); await pg.fill('#rounds', '3');
  await pg.waitForFunction("document.getElementById('ver').textContent!=='—'");
  ok('D2-03 設定頁「關於」顯示版本', /\d+\.\d+\.\d+/.test(await pg.innerText('#ver')), await pg.innerText('#ver'));
  await shot('02_llm_settings.png');
  // 之後的畫面來自本機固定回應端點,model 改名為 demo-fixed-reply,避免截圖被誤認為真實 gpt-5.4-mini 的輸出
  await pg.fill('#base', `http://127.0.0.1:${STUB_PORT}/v1`); await pg.fill('#model', 'demo-fixed-reply');

  // ---- 3. 產生:預設勾選的「以測試頁情境驗證」此時還是範例馬達情境 → D2-F1 自動略過,不浪費修正輪 ----
  await T('gen');
  ok('D2-04 預設勾選「以測試頁情境驗證並修正」', await pg.isChecked('#usescn'));
  mode = 'undecl'; prompts.length = 0;
  await pg.click('#genbtn'); await genDone();
  const tl = await pg.innerText('#gentl');
  ok('D2-05 時間軸:初稿 ✘(未宣告 coast)→ 第 1 輪修正 ✔ 通過', (await pg.locator('#gentl li[data-k]').count()) === 2 && tl.includes('初稿') && tl.includes('✘') && tl.includes('經 1 輪修正後通過'), tl.replace(/\n/g, ' ').slice(0, 140));
  ok('D2-06 LLM 收到需求與點位表(prompt 含 Tag table 與需求)', prompts.length === 2 && prompts[0].includes('Tag table (declare these exactly)') && prompts[0].includes('fwd_btn') && prompts[0].includes('正逆轉'));
  ok('D2-07 修正 prompt 帶靜態檢查錯誤(coast)', prompts[1].includes('Your previous answer:') && /coast/.test(prompts[1].split('Your previous answer:')[1] || ''));
  const gs = await pg.innerText('#genst');
  ok('D2-08 (D2-F1)情境變數不在點位表/需求文字:略過情境驗證並列出變數', gs.includes('已略過情境驗證') && /變數 start, motor 不在/.test(gs) && !prompts.some(p => /scenario (could not run|step)/.test(p)), gs);
  ok('D2-09 編輯器為修正後程式碼', (await pg.inputValue('#code')).includes('coast : TOF;'));
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'start' }));
  await shot('03_generate_timeline.png');

  // ---- 4. 靜態檢查 + 廠牌 profile 方言提示 ----
  await pg.selectOption('#profile', 'siemens-s7-1200');
  await pg.click('button:has-text("靜態檢查")');
  await pg.waitForFunction("/✔ 檢查 0 錯 \\/ 0 警告/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
  ok('D2-10 靜態檢查 0 錯 0 警告(Siemens S7-1200 profile)', true, await pg.innerText('#st_chk'));
  await pg.selectOption('#profile', 'rockwell');
  await pg.click('button:has-text("靜態檢查")');
  await pg.waitForFunction("/檢查 0 錯 \\/ 2 警告/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
  if (await pg.isHidden('#chkout')) await pg.click('#drawer [role=button]');
  const dw = await pg.innerText('#chkout');
  ok('D2-10b Rockwell profile:方言警告 TOF→TOFR、T# 常數(問題抽屜列出行號)', /TOFR/.test(dw) && /T# literal/.test(dw), dw.replace(/\n/g, ' | ').slice(0, 160));
  await shot('04_check_profile.png');
  if (await pg.isVisible('#chkout')) await pg.click('#drawer [role=button]');
  await pg.selectOption('#profile', 'iec');

  // ---- 5. 互動模擬:I/O 開關與燈號 ----
  await T('sim');
  await pg.fill('#scan', '100');
  await pg.click('#sim_step'); await pg.waitForSelector('#io .sw[aria-label=fwd_btn]');
  await pg.click('#io .sw[aria-label=fwd_btn]'); await pg.click('#sim_step'); await pg.waitForTimeout(200);
  const lamp = n => pg.evaluate(x => document.querySelector(`#io .lamp[aria-label=${x}]`).classList.contains('on'), n);
  ok('D2-11 按 fwd_btn 後 fwd 燈亮', await lamp('fwd'));
  await pg.click('#io .sw[aria-label=fwd_btn]'); await pg.click('#io .sw[aria-label=rev_btn]');
  for (let i = 0; i < 3; i++) { await pg.click('#sim_step'); await pg.waitForTimeout(80); }
  ok('D2-12 正轉中按 rev_btn:rev 不亮(互鎖)、fwd 保持', await lamp('fwd') && !(await lamp('rev')));
  await shot('05_sim_io.png');

  // ---- 6. 批次執行 + 波形 ----
  await pg.click('#batchbox summary');
  await pg.fill('#cycles', '60');
  await pg.fill('#events', '2:fwd_btn=true\n4:fwd_btn=false\n15:stop=true\n17:stop=false\n20:rev_btn=true\n50:rev_btn=false');
  await pg.click('#batchbtn');
  await pg.waitForFunction("lastWave && lastWave.rows.length>=60 && !document.getElementById('wavebox').hidden", null, { timeout: 8000 });
  const wv = await pg.evaluate(() => { const c = lastWave.columns, ix = n => c.indexOf(n); const rows = lastWave.rows;
    const first = (n, from) => { for (let i = from || 0; i < rows.length; i++) if (rows[i][ix(n)]) return rows[i][0]; return -1; };
    return { fwdOn: first('fwd'), revOn: first('rev'), waitOn: first('wait_lamp'), both: rows.some(r => r[ix('fwd')] && r[ix('rev')]) }; });
  ok('D2-13 波形:停止後 wait_lamp 亮、2 秒後 rev 才啟動、從未同時吸合', wv.fwdOn > 0 && wv.waitOn > 15 && wv.revOn >= wv.waitOn + 19 && !wv.both, JSON.stringify(wv));
  const bx = await pg.locator('#wave').boundingBox();
  await pg.mouse.move(bx.x + bx.width * 0.62, bx.y + bx.height * 0.5);
  await pg.evaluate(() => document.getElementById('wavebox').scrollIntoView({ block: 'center' }));
  await shot('06_sim_wave.png');

  // ---- 7. 情境測試:載入題庫情境(含逐週期互鎖不變式) ----
  await T('test');
  await pg.setInputFiles('#scnfile', BM + 'scenario.json');
  await pg.waitForFunction("document.querySelectorAll('#scnbody tr.main').length===14", null, { timeout: 5000 });
  ok('D2-14 載入情境 JSON:表格 14 步、全域不變式 2 條', /全域不變式 2 條/.test(await pg.innerText('#scninv')));
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const t1 = await pg.innerText('#tstout');
  ok('D2-15 參考解情境 PASS 14/14', t1.startsWith('PASS · 14/14'), t1);
  await shot('07_test_pass.png');
  const good = await pg.inputValue('#code');
  await pg.fill('#code', BAD_INTERLOCK); await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const t2 = await pg.innerText('#tstout');
  ok('D2-16 互鎖寫錯:FAIL 並指出「正逆轉互鎖 違反 @第 n 週期」', /正逆轉互鎖 違反 @第 \d+ 週期/.test(t2), t2.replace(/\n/g, ' | ').slice(0, 160));
  await pg.evaluate(() => { const r = document.querySelector('#scnbody tr.fail'); if (r) r.scrollIntoView({ block: 'center' }); });
  await shot('08_test_fail_interlock.png');

  // ---- 8. 情境已載入後再產生:情境不符也回饋 LLM 修正(M9) ----
  await pg.fill('#code', '');
  await T('gen'); mode = 'nowait'; prompts.length = 0;
  await pg.click('#genbtn'); await genDone();
  const tl2 = await pg.innerText('#gentl');
  ok('D2-17 情境驗證:初稿靜態檢查通過但情境失敗 → 第 1 輪修正通過', tl2.includes('經 1 輪修正後通過') && prompts.length === 2, tl2.replace(/\n/g, ' ').slice(0, 160));
  ok('D2-18 修正 prompt 帶情境失敗(等待中按逆轉)', /等待中按逆轉無效/.test(prompts[1] || ''));
  ok('D2-19 情境與點位表有交集時不略過', !(await pg.innerText('#genst')).includes('略過'));
  ok('D2-20 產生結果與參考解相同', (await pg.inputValue('#code')).trim() === good.trim());
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'start' }));
  await shot('09_generate_with_scenario.png');
  // 產生後回到測試頁再跑一次情境(狀態列從上一節的 FAIL 更新為 PASS)
  await T('test'); await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  ok('D2-20b 產生結果再跑情境 PASS,狀態列更新', (await pg.innerText('#tstout')).startsWith('PASS · 14/14') && /PASS 14\/14/.test(await pg.innerText('#st_tst')), await pg.innerText('#st_tst'));

  // ---- 9. 匯出:各廠牌卡片、預覽、下載 PLCopen XML ----
  await T('exp'); await pg.waitForSelector('.xcard[data-fmt=plcopen]');
  const cards = await pg.evaluate(() => [...document.querySelectorAll('.xcard')].map(c => c.dataset.fmt + ':' + (c.classList.contains('ok') ? 'ok' : 'no')));
  ok('D2-21 匯出卡片 6 種格式皆可匯出', cards.length === 6 && cards.every(c => c.endsWith(':ok')), cards.join(' '));
  await pg.click('.xcard[data-fmt=plcopen] button:has-text("預覽")');
  await pg.waitForFunction("document.getElementById('exppv').textContent.includes('FwdRevInterlock')", null, { timeout: 4000 });
  ok('D2-22 PLCopen 預覽含 POU FwdRevInterlock', (await pg.innerText('#exppv')).includes('pou name="FwdRevInterlock"'));
  await shot('10_export_cards.png');
  const [dl] = await Promise.all([pg.waitForEvent('download'), pg.click('.xcard[data-fmt=plcopen] .xdl')]);
  const xml = fs.readFileSync(await dl.path(), 'utf8');
  ok('D2-23 下載 program.xml(PLCopen TC6)', dl.suggestedFilename() === 'program.xml' && xml.includes('http://www.plcopen.org/xml/tc6_0201') && xml.includes('FwdRevInterlock'), dl.suggestedFilename());
  fs.writeFileSync(S + 'program.xml', xml);  // 供 XSD 驗證(test_report)
  const [dl2] = await Promise.all([pg.waitForEvent('download'), pg.click('.xcard[data-fmt=scl] .xdl')]);
  ok('D2-24 下載 Siemens SCL', /\.scl$/.test(dl2.suggestedFilename()) && fs.readFileSync(await dl2.path(), 'utf8').includes('ORGANIZATION_BLOCK'), dl2.suggestedFilename());

  // ---- 10. 點位表 → TIA Portal 變數表 ----
  await T('gen');
  await pg.selectOption('#tagfmt', 'tia');
  const [dl3] = await Promise.all([pg.waitForEvent('download'), pg.click('#tagexpbtn')]);
  const xb = fs.readFileSync(await dl3.path());
  ok('D2-25 點位表匯出 TIA .xlsx(zip 檔頭)', /\.xlsx$/.test(dl3.suggestedFilename()) && xb.slice(0, 2).toString() === 'PK', dl3.suggestedFilename());
  await pg.waitForFunction("document.getElementById('tagexpout').textContent.trim().length>0");
  const te = await pg.innerText('#tagexpout');
  ok('D2-26 標籤表提醒(自動配置位址)', /%I|%Q|自動/.test(te), te.replace(/\n/g, ' ').slice(0, 120));
  await pg.evaluate(() => document.getElementById('tagexpout').scrollIntoView({ block: 'center' }));
  await shot('11_tag_export.png');

  // ---- 11. RAG 文件庫 ----
  await T('rag');
  await pg.setInputFiles('#ragfile', R + 'examples/docs/ton_usage.md');
  await pg.click('button:has-text("加入索引")');
  await pg.waitForFunction("/索引共 \\d+ 個片段/.test(document.getElementById('ragst').textContent)", null, { timeout: 8000 });
  await pg.fill('#ragq', 'TON 計時器 PT');
  await pg.click('#tab_rag button:has-text("搜尋")');
  await pg.waitForFunction("!document.getElementById('ragout').hidden");
  ok('D2-27 RAG 加入文件並檢索到片段', (await pg.innerText('#ragout')).includes('ton_usage.md'));
  await shot('12_rag.png');
  await pg.click('#tab_rag button:has-text("清空")');

  // ---- 12. 手機版面 ----
  const m = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await m.newPage(); mp.on('pageerror', e => errs.push('mobile: ' + e));
  await mp.goto(URL0); await mp.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await mp.click('#nav button[data-t=code]'); await mp.fill('#code', good); await mp.click('#nav button[data-t=test]');
  await mp.setInputFiles('#scnfile', BM + 'scenario.json');
  await mp.waitForFunction("document.querySelectorAll('#scnbody tr.main').length===14");
  await mp.click('#tstbtn'); await mp.waitForFunction("document.getElementById('tstout').textContent.startsWith('PASS')");
  const hs = await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
  ok('D2-28 手機寬度:情境測試可執行、無整頁橫向捲動', hs);
  await mp.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await mp.waitForTimeout(200);
  await mp.screenshot({ path: S + '13_mobile_test.png' });
  await m.close();

  ok('D2-29 全程無 JS 錯誤', errs.length === 0, errs.join(' | '));
  const n = res.filter(r => r.pass).length;
  console.log(`${n}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  await b.close(); stub.close();
  process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });
