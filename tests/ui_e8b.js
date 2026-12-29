// E8b UI 測試(U17 多 POU 工作區 UI):
//  「產生」頁「多 POU 工作區」模式:POU 分頁(新增 / 改名 / 刪除 / 上下移動,PROGRAM 固定最後)、每個分頁的需求 / 程式碼 / 單元情境、
//  「逐一產生 / 驗證」(既有程式碼只驗證;需求 → LLM 串流產生,時間軸顯示目前 POU 與修正輪;失敗即停在該分頁)、
//  分頁狀態徽章、變更後重新驗證、合併預覽 → 編輯器 → 測試 / 匯出、記住工作區、載入範例(儲槽轉送站)。
//  PR #93 審查修正:重新產生已驗證的 POU 時後面的 POU 失效(含停止)、驗證中按「停止」不自動合併、
//  已刪除 POU 的時間軸「套用」不覆蓋編輯器、取消「記住程式碼草稿」立即清掉已存的工作區。
// LLM 以本機假 OpenAI 相容端點(127.0.0.1:8797)取代:回覆固定、不需金鑰、不產生費用(不是 LLM 評測)。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e8b.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const http = require('http');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e8b') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const STUB_PORT = +(process.env.STUB_PORT || 8797);
fs.mkdirSync(S, { recursive: true });
const ROOT = path.resolve(__dirname, '..');
const rd = f => fs.readFileSync(path.join(ROOT, 'examples', 'workspace', f), 'utf8');
const VALVE = rd('fb_valve.st'), MAIN = rd('main.st');
const VALVE_BAD = VALVE.replace('qOpen := cmdOpen AND NOT alarm;', 'qOpen := cmdOpen;');  // 警報時仍開閥 → 單元情境抓到
const VALVE_REWRITE = VALVE.replace('travelTime : TIME := T#5s;', 'travelTime : TIME := T#9s;');  // 主程式回答裡重寫已驗證 FB(應被丟掉)
if (VALVE_BAD === VALVE || VALVE_REWRITE === VALVE) throw new Error('example FB changed; update ui_e8b.js');

let fbCalls = 0, mode = 'normal';
const reqs = [];  // 每次呼叫:{target, system, user}
const stub = http.createServer((req, res) => {
  let body = ''; req.on('data', c => body += c);
  req.on('end', () => {
    let p = {}; try { p = JSON.parse(body); } catch (e) {}
    const msgs = p.messages || [], system = (msgs[0] || {}).content || '', user = (msgs[msgs.length - 1] || {}).content || '';
    const target = /complete FUNCTION_BLOCK FB_Valve/.test(system) ? 'fb' : /complete PROGRAM Main/.test(system) ? 'main' : 'other';
    reqs.push({ target, system, user });
    let code = 'PROGRAM X\nEND_PROGRAM';
    if (target === 'fb') { fbCalls++; code = fbCalls === 1 ? VALVE_BAD : VALVE; }
    else if (target === 'main') code = VALVE_REWRITE + '\n' + MAIN;
    const send = () => { if (res.destroyed) return; res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ choices: [{ message: { content: '```st\n' + code + '\n```' }, finish_reason: 'stop' }], usage: { prompt_tokens: 1000, completion_tokens: 200 } })); };
    if (mode === 'slow') setTimeout(send, 4000); else send();
  });
});

(async () => {
  await new Promise(r => stub.listen(STUB_PORT, '127.0.0.1', r));
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  pg.on('dialog', d => d.accept());
  const res = []; const ok = (nm, c, d = '') => { res.push({ name: nm, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + nm + (d ? '  [' + d + ']' : '')); };
  const shot = async (f, p = pg, sel, block = 'center') => {  // sel:截圖前把這個元素捲進畫面
    await p.evaluate(([s, bl]) => { document.getElementById('toasts').innerHTML = ''; if (s) document.querySelector(s).scrollIntoView({ block: bl }); }, [sel || '', block]);
    await p.waitForTimeout(150); await p.screenshot({ path: S + f }); };
  const T = async (t, p = pg) => { await p.click(`#nav button[data-t=${t}]`); };
  const ready = (p = pg) => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const tabs = (p = pg) => p.evaluate(() => [...document.querySelectorAll('#wstabs button')].map(b => b.querySelector('.k').textContent + ' ' + b.querySelector('.nm').textContent + ' ' + b.querySelector('.stt').firstChild.textContent));
  const genDone = (p = pg, t = 20000) => p.waitForFunction("document.getElementById('genstop').hidden && /✔|✘|已停止/.test(document.getElementById('genst').textContent)", null, { timeout: t });
  const toasts = (p = pg) => p.evaluate(() => [...document.querySelectorAll('#toasts .toast')].map(t => t.textContent).join(' | '));
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();

  // ---- 1. 模式切換 ----
  ok('E8BUI-01 預設單一程式模式:工作區隱藏、按鈕「產生 ST」', await pg.isHidden('#wsbox') && await pg.isVisible('#req') && (await pg.innerText('#genbtn')).includes('產生 ST') && (await pg.getAttribute('#genmode_s', 'aria-pressed')) === 'true');
  const req0 = await pg.inputValue('#req');
  await pg.click('#genmode_w');
  ok('E8BUI-02 切到多 POU 工作區:需求欄與「以測試頁情境驗證」隱藏、按鈕「逐一產生 / 驗證」、預設 PROGRAM Main 帶入原需求、點位表標示只給 PROGRAM',
     await pg.isVisible('#wsbox') && await pg.isHidden('#req') && await pg.isHidden('#usescnw') && (await pg.innerText('#genbtn')).includes('逐一產生 / 驗證')
     && JSON.stringify(await tabs()) === JSON.stringify(['PRG Main ○']) && (await pg.inputValue('#wsreq')) === req0 && await pg.isVisible('#wstaghint'), JSON.stringify(await tabs()));

  // ---- 2. 載入範例 → 逐一驗證(既有程式碼,不需 LLM)→ 合併 ----
  await pg.click('#wsexbtn'); await pg.waitForFunction("document.querySelectorAll('#wstabs button').length===3");
  ok('E8BUI-03 載入範例:TYPE / FB / PRG 三個分頁皆未驗證、Profile 改為 siemens-s7-1200、FB 為「使用既有程式碼」且單元情境 8 步',
     JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ○', 'FB FB_Valve ○', 'PRG Main ○']) && (await pg.inputValue('#profile')) === 'siemens-s7-1200', JSON.stringify(await tabs()));
  await pg.click('#wst1');
  ok('E8BUI-04 FB 分頁:程式碼、需求、單元情境 8 步、參數晶片(只列 FB 介面)', (await pg.inputValue('#wscode')).includes('FUNCTION_BLOCK FB_Valve') && (await pg.innerText('#wsscnn')) === '8 步'
     && (await pg.getAttribute('#wssrc button[data-src=code]', 'aria-pressed')) === 'true' && await pg.isHidden('#wsreqw')
     && (await pg.locator('#wsvars button').allInnerTexts()).join(',') === 'cmdOpen,fbOpened,fbClosed,reset,travelTime,qOpen,isOpen,isClosed,alarm', (await pg.locator('#wsvars button').allInnerTexts()).join(','));
  await shot('01_ws_example.png', pg, '#wsbox', 'start');
  await pg.click('#genbtn'); await genDone();
  const g1 = await pg.innerText('#genst'), code1 = await pg.inputValue('#code');
  ok('E8BUI-05 逐一產生 / 驗證:三個 POU 皆 ✔、合併 86 行放進編輯器(TYPE → FB → PROGRAM)',
     JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ✔', 'PRG Main ✔']) && g1.includes('工作區完成') && g1.includes('合併 86 行')
     && code1.indexOf('TYPE') < code1.indexOf('FUNCTION_BLOCK FB_Valve') && code1.indexOf('FUNCTION_BLOCK FB_Valve') < code1.indexOf('PROGRAM Main'), g1);
  const mg = await pg.innerText('#wsmerge');
  ok('E8BUI-06 合併預覽:check 結果、POU 位置晶片、主程式整合情境已放到「測試」頁', mg.includes('已合併 86 行') && mg.includes('check 0 錯') && mg.includes('PRG Main · 第 37 行') && mg.includes('整合情境已放到「測試」頁'), mg.replace(/\n/g, ' '));
  await pg.click('#wst2');
  ok('E8BUI-07 主程式分頁結果:整合情境 PASS 6/6、CASE 4/4;時間軸標頭顯示 POU 3/3 與「驗證通過」',
     (await pg.innerText('#wsres')).includes('整合情境 PASS 6/6') && (await pg.innerText('#wsres')).includes('CASE 4/4') && (await pg.innerText('#tlpou')) === 'POU 3/3 · PROGRAM Main' && (await pg.innerText('#gentl .tlhead')).includes('驗證通過'));
  await pg.waitForFunction("document.getElementById('st_chk').textContent.includes('0 錯')");
  await shot('02_ws_done.png', pg, '#wsmerge');
  await pg.click('#wsmerge button[data-line="37"]');
  ok('E8BUI-08 點 POU 位置晶片跳到編輯器該行', (await pg.innerText('#curpos')).startsWith('行 37'), await pg.innerText('#curpos'));
  await T('test'); await pg.click('#tstbtn'); await pg.waitForFunction(() => /^(PASS|FAIL)/.test(document.getElementById('tstout').textContent), null, { timeout: 10000 }).catch(() => {});  // 工作區驗證後狀態列已是「通過」(QA4):要等這次執行的結果
  ok('E8BUI-09 「測試」頁用合併後的程式跑主程式整合情境:PASS 6/6、CASE 100%', (await pg.innerText('#st_tst')).includes('PASS 6/6') && (await pg.innerText('#st_tst')).includes('CASE 100%'), await pg.innerText('#st_tst'));
  await shot('05_ws_test_page.png');
  await T('exp'); await pg.waitForFunction("document.querySelectorAll('#expcards .xcard').length>3");
  const scl = await pg.locator('.xcard[data-fmt=scl] .badge').innerText(), xml = await pg.locator('.xcard[data-fmt=plcopen] .badge').innerText();
  ok('E8BUI-10 「匯出」頁:合併後的程式可匯出 PLCopen / SCL', !scl.includes('不支援') && !xml.includes('不支援'), scl + ' / ' + xml);
  await T('gen');

  // ---- 3. 變更 → 重新驗證;單元情境抓到錯誤;失敗即停止 ----
  await pg.click('#wst1');
  await pg.fill('#wscode', VALVE_BAD);
  ok('E8BUI-11 修改 FB 程式碼:FB 與後面的 Main 變回未驗證、TYPE 維持 ✔、合併預覽提示已變更',
     JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ○', 'PRG Main ○']) && await pg.isVisible('#wsstale'), JSON.stringify(await tabs()));
  await pg.click('#wst2'); await pg.click('#wsone');
  ok('E8BUI-12 前面的 POU 未驗證時「驗證此 POU」被擋並提示', (await toasts()).includes('請先驗證前面的 POU') && (await tabs())[2] === 'PRG Main ○', await toasts());
  await pg.click('#genbtn'); await genDone();
  const iss = await pg.innerText('#wsiss'), g2 = await pg.innerText('#genst');
  ok('E8BUI-13 逐一產生:FB 單元情境 FAIL → 停在 FB 分頁、列出不符步驟,Main 未處理', JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ✘', 'PRG Main ○'])
     && (await pg.getAttribute('#wst1', 'aria-selected')) === 'true' && (await pg.innerText('#wsres')).includes('單元情境 FAIL') && iss.includes('scenario step') && iss.includes('qOpen') && g2.includes('後續 POU 未處理'), g2);
  await shot('03_ws_fail.png', pg, '#wsres');
  await pg.fill('#wscode', VALVE); await pg.click('#wsone');
  await pg.waitForFunction("document.querySelector('#wst1 .stt').textContent.startsWith('✔')");
  ok('E8BUI-14 修正後「驗證此 POU」只處理 FB:✔ 且單元情境 PASS 8/8', (await tabs())[1] === 'FB FB_Valve ✔' && (await tabs())[2] === 'PRG Main ○' && (await pg.innerText('#wsres')).includes('PASS 8/8'));

  // ---- 4. LLM 逐一產生(假端點):FB 修正輪、已驗證 POU 只給介面、重寫 FB 被丟掉、點位表只給 PROGRAM ----
  await T('set'); await pg.selectOption('#prov', 'openai'); await pg.fill('#model', 'gpt-test'); await pg.fill('#key', 'sk-test-not-real');
  await pg.fill('#base', `http://127.0.0.1:${STUB_PORT}/v1`); await pg.fill('#rounds', '2'); await T('gen');
  await pg.fill('#tags', 'name,type,direction\nstart,BOOL,IN\nstopReq,BOOL,IN');
  await pg.click('#wst1'); await pg.click('#wssrc button[data-src=llm]');
  ok('E8BUI-15 FB 改為「由 LLM 依需求產生」:顯示範例附的需求、按鈕改為「產生此 POU」', await pg.isVisible('#wsreqw') && (await pg.inputValue('#wsreq')).startsWith('Motorised valve') && (await pg.innerText('#wsone')).includes('產生此 POU') && (await tabs())[1] === 'FB FB_Valve ○');
  await pg.click('#wst2'); await pg.click('#wssrc button[data-src=llm]');
  fbCalls = 0; reqs.length = 0;
  await pg.click('#genbtn');
  await genDone();  // 假端點立即回覆,FB(2 輪)與 Main 很快完成;FB 的時間軸在 E8BUI-19 點分頁檢查
  const fbReqs = reqs.filter(r => r.target === 'fb'), mainReq = reqs.find(r => r.target === 'main');
  ok('E8BUI-16 FB 由 LLM 產生:初稿單元情境不符 → 修正 1 輪通過;修正 prompt 含不符步驟;FB 請求有已驗證的 TYPE、沒有點位表',
     fbReqs.length === 2 && fbReqs[1].user.includes('scenario step') && fbReqs[0].user.includes('E_Tank') && !fbReqs[0].user.includes('Tag table') && fbReqs[0].system.includes('Output exactly one complete FUNCTION_BLOCK FB_Valve'), `fb calls=${fbReqs.length}`);
  ok('E8BUI-17 Main 請求:已驗證 FB 只給介面(有 travelTime、沒有內部變數 tTravel)、點位表只給 PROGRAM',
     !!mainReq && mainReq.user.includes('Verified POUs') && mainReq.user.includes('travelTime') && !mainReq.user.includes('tTravel') && mainReq.user.includes('Tag table') && mainReq.user.includes('stopReq'), mainReq ? mainReq.user.slice(0, 120) : 'no main call');
  const code2 = await pg.inputValue('#code');
  ok('E8BUI-18 全部 ✔ 並合併:主程式回答裡重寫的 FB 被丟掉(保留已驗證版本 T#5s、只有一個 FB_Valve)、Main 結果帶警告',
     JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ✔', 'PRG Main ✔']) && (code2.match(/FUNCTION_BLOCK FB_Valve/g) || []).length === 1 && code2.includes('T#5s') && !code2.includes('T#9s')
     && (await pg.innerText('#wsiss')).includes('redefined verified FUNCTION_BLOCK FB_Valve'), (await pg.innerText('#genst')));
  await pg.click('#wst1');
  const tl = await pg.innerText('#gentl');
  ok('E8BUI-19 點 FB 分頁顯示它自己的時間軸:POU 2/3 徽章、初稿 ✘ → 第 1 輪修正 ✔、tokens', (await pg.innerText('#tlpou')) === 'POU 2/3 · FUNCTION_BLOCK FB_Valve' && (await pg.locator('#gentl li').count()) === 2
     && tl.includes('第 1 輪修正') && tl.includes('經 1 輪修正後通過') && tl.includes('tokens 輸入 2,000'), tl.replace(/\n/g, ' ').slice(0, 200));
  await shot('04_ws_llm_timeline.png', pg, '#gentl');
  await pg.locator('#gentl li[data-k="0"] button', { hasText: '套用' }).click();
  ok('E8BUI-20 時間軸「套用」初稿:放進 FB 分頁(不是編輯器)、改為使用既有程式碼、FB 與 Main 需重新驗證',
     (await pg.inputValue('#wscode')).includes('qOpen := cmdOpen;') && !(await pg.inputValue('#code')).includes('qOpen := cmdOpen;') && (await pg.getAttribute('#wssrc button[data-src=code]', 'aria-pressed')) === 'true'
     && JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ○', 'PRG Main ○']));
  // 停止:LLM 回應很慢時按「停止」→ 已停止,已驗證的 TYPE 保留,FB 回到未驗證
  await pg.click('#wssrc button[data-src=llm]'); mode = 'slow'; fbCalls = 1;
  await pg.click('#genbtn');
  await pg.waitForFunction("document.querySelector('#gentl li.pend')&&!document.getElementById('genstop').hidden", null, { timeout: 10000 });
  await pg.click('#genstop'); await genDone();
  ok('E8BUI-21 產生中按「停止」:已停止、TYPE 維持 ✔、FB 回到未驗證、編輯欄恢復可編輯', (await pg.innerText('#genst')).includes('已停止') && JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ○', 'PRG Main ○'])
     && !(await pg.isDisabled('#wscode')), JSON.stringify(await tabs()));
  mode = 'normal';
  await pg.waitForTimeout(4200);  // 讓慢回應的連線結束

  // ---- 5. 分頁管理:新增 / 改名檢查 / 上下移動 / PROGRAM 固定最後 / 刪除 ----
  await pg.selectOption('#wsaddk', 'fb'); await pg.click('#wsaddbtn');
  ok('E8BUI-22 新增 FB:插在 PROGRAM 之前、預設名稱 FB_New、名稱欄取得焦點、PROGRAM 選項停用', JSON.stringify((await tabs()).map(t => t.replace(/ [○✔✘]$/, ''))) === JSON.stringify(['TYPE E_Tank', 'FB FB_Valve', 'FB FB_New', 'PRG Main'])
     && (await pg.evaluate(() => document.activeElement.id)) === 'wsname' && await pg.isDisabled('#wsaddk option[value=program]'), JSON.stringify(await tabs()));
  await pg.fill('#wsname', '1bad');
  const e1 = await pg.innerText('#wsnameerr'); await pg.fill('#wsname', 'fb_valve'); const e2 = await pg.innerText('#wsnameerr');
  await pg.click('#genbtn');
  ok('E8BUI-23 名稱檢查:非識別字、與其他 POU 重複(不分大小寫)即時提示;逐一產生被擋', e1.includes('識別字') && e2.includes('重複') && (await toasts()).includes('重複') && await pg.isHidden('#genstop'), e1 + ' / ' + e2);
  await pg.fill('#wsname', 'FB_Pump');
  await pg.click('#wsup');
  const afterUp = (await tabs()).map(t => t.split(' ')[1]);
  const progDis = await pg.evaluate(() => { wsSel(ws.pous.length - 1); return [document.getElementById('wsup').disabled, document.getElementById('wsdown').disabled]; });
  await pg.selectOption('#wskind', 'program').catch(() => {});
  await pg.evaluate(() => wsSel(1)); await pg.selectOption('#wskind', 'program');
  ok('E8BUI-24 上移 FB_Pump、PROGRAM 的上下移鈕停用、第二個 PROGRAM 被拒絕', JSON.stringify(afterUp) === JSON.stringify(['E_Tank', 'FB_Pump', 'FB_Valve', 'Main']) && progDis[0] && progDis[1]
     && (await toasts()).includes('只能有一個 PROGRAM') && (await pg.inputValue('#wskind')) === 'fb', JSON.stringify(afterUp));
  await pg.click('#wsdel');
  ok('E8BUI-25 刪除 FB_Pump', JSON.stringify((await tabs()).map(t => t.split(' ')[1])) === JSON.stringify(['E_Tank', 'FB_Valve', 'Main']));
  // 情境 JSON 格式錯誤 → 徽章、逐一產生被擋並跳到該分頁
  await pg.click('#wst1'); await pg.click('#wssrc button[data-src=code]'); await pg.fill('#wscode', VALVE);
  await pg.evaluate(() => { document.getElementById('wsscnbox').open = true; });
  const scnOk = await pg.inputValue('#wsscn');
  await pg.fill('#wsscn', '{"steps": [');
  await pg.click('#wst0'); await pg.click('#genbtn');
  ok('E8BUI-26 情境 JSON 格式錯誤:徽章「✘ JSON 格式錯誤」、逐一產生被擋並切到該分頁', (await pg.innerText('#wsscnn')).includes('JSON 格式錯誤') && (await pg.getAttribute('#wst1', 'aria-selected')) === 'true' && (await pg.innerText('#genst')).includes('情境 JSON 格式錯誤'), await pg.innerText('#genst'));
  await pg.fill('#wsscn', '');
  await pg.click('#wsvars button[data-v="cmdOpen"]');
  const ins = await pg.inputValue('#wsscn');
  await T('test'); await pg.click('#scnmode_j'); await pg.fill('#scn', scnOk); await T('gen');
  await pg.click('#wst1'); await pg.click('#wsscncopy');
  ok('E8BUI-27 參數晶片插入 "cmdOpen";「從「測試」頁複製」把測試頁情境帶進 FB 單元情境', ins === '"cmdOpen"' && (await pg.inputValue('#wsscn')) === scnOk.trim() && (await pg.innerText('#wsscnn')) === '8 步', ins);
  await pg.click('#wst2'); await pg.click('#wssrc button[data-src=code]'); await pg.fill('#wscode', MAIN);
  await pg.click('#genbtn'); await genDone();
  ok('E8BUI-28 再次逐一產生(全部既有程式碼):3 個 ✔ 並重新合併(預覽不再提示已變更)', JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ✔', 'PRG Main ✔']) && await pg.isHidden('#wsstale') && (await pg.innerText('#genst')).includes('工作區完成'));

  // ---- 6. Profile 變更、記住工作區、切回單一程式 ----
  await pg.selectOption('#profile', 'iec');
  ok('E8BUI-29 變更 Profile:已驗證的 POU 全部需要重新驗證', JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ○', 'FB FB_Valve ○', 'PRG Main ○']) && (await toasts()).includes('Profile 已變更'));
  await pg.click('#genbtn'); await genDone();
  await pg.waitForTimeout(400);
  await pg.reload(); await ready();
  ok('E8BUI-30 重新整理後還原:工作區模式、3 個分頁與驗證狀態、FB 程式碼與單元情境', (await pg.getAttribute('#genmode_w', 'aria-pressed')) === 'true' && JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ✔', 'PRG Main ✔'])
     && await pg.evaluate(() => { wsSel(1); return document.getElementById('wscode').value.includes('FUNCTION_BLOCK FB_Valve') && document.getElementById('wsscnn').textContent === '8 步'; }), JSON.stringify(await tabs()));
  await pg.click('#genmode_s');
  ok('E8BUI-31 切回單一程式:需求欄與情境驗證勾選恢復、按鈕「產生 ST」', await pg.isVisible('#req') && await pg.isVisible('#usescnw') && await pg.isHidden('#wsbox') && (await pg.innerText('#genbtn')).includes('產生 ST'));
  await T('set'); await pg.selectOption('#prov', 'mock'); await T('gen');
  await pg.click('#genbtn'); await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(')", null, { timeout: 15000 });
  ok('E8BUI-32 單一程式產生照舊(mock):程式碼放進編輯器、時間軸沒有 POU 徽章', (await pg.inputValue('#code')).includes('END_PROGRAM') && (await pg.locator('#tlpou').count()) === 0);
  await pg.click('#genmode_w');

  // ---- 8. PR #93 審查修正 ----
  await T('set'); await pg.selectOption('#prov', 'openai'); await pg.fill('#key', 'sk-test-not-real'); await T('gen');
  await pg.evaluate(() => wsSel(1)); await pg.click('#wssrc button[data-src=llm]');
  fbCalls = 1; mode = 'normal';
  await pg.click('#genbtn'); await genDone();
  const allOk = JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ✔', 'PRG Main ✔']);
  const codeR1 = await pg.inputValue('#code');
  await pg.waitForFunction("document.getElementById('st_chk').textContent.includes('0 錯')");  // 合併後的自動檢查完成(截圖不留舊狀態)
  mode = 'slow';
  await pg.evaluate(() => wsSel(1)); await pg.click('#wsone');  // 重新產生已驗證的 FB
  await pg.waitForFunction("document.querySelector('#gentl li.pend')", null, { timeout: 10000 });
  const during = await tabs();
  await pg.waitForTimeout(600);  // 串流 start 事件會把時間軸捲進畫面;等它處理完再捲到分頁列截圖
  await shot('08_ws_regen_invalidates.png', pg, '#wsbox', 'start');
  await genDone();
  const afterRegen = await tabs();
  ok('E8BUI-33 重新產生已驗證的 FB:一開始 Main 就變回未驗證,FB 通過後 Main 仍需重新驗證(不沿用舊的整合情境結果)、編輯器不變',
     allOk && during[1] === 'FB FB_Valve ⟳' && during[2] === 'PRG Main ○' && afterRegen[1] === 'FB FB_Valve ✔' && afterRegen[2] === 'PRG Main ○' && (await pg.inputValue('#code')) === codeR1,
     JSON.stringify({ allOk, during, afterRegen }));
  await pg.click('#wsone'); await pg.waitForFunction("document.querySelector('#gentl li.pend')", null, { timeout: 10000 });
  await pg.click('#genstop'); await genDone();
  ok('E8BUI-34 重新產生途中按「停止」:FB 與 Main 都維持未驗證', JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ○', 'PRG Main ○']), JSON.stringify(await tabs()));
  await pg.waitForTimeout(4200); mode = 'normal';
  // 驗證最後一個 POU 期間按「停止」(以 route 延遲 /api/workspace/verify 的回應)
  await pg.click('#wssrc button[data-src=code]'); await pg.click('#wsone');
  await pg.waitForFunction("document.querySelector('#wst1 .stt').textContent.startsWith('✔')");
  let delayed = 0;
  await pg.route('**/api/workspace/verify', async route => { delayed++; await new Promise(r => setTimeout(r, 2500)); try { await route.continue(); } catch (e) {} });
  const codeR3 = await pg.inputValue('#code');
  await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('驗證中')", null, { timeout: 10000 });
  await pg.click('#genstop'); await genDone();
  await pg.waitForTimeout(3000);  // 修正前:延遲的回應到了之後仍會自動合併、覆蓋編輯器
  await pg.evaluate(() => wsSel(2));
  ok('E8BUI-35 驗證最後一個 POU 時按「停止」:不自動合併、編輯器不變、Main 維持未驗證,時間軸標示「已停止」(不顯示上一次的驗證通過)',
     (await pg.innerText('#genst')).includes('已停止') && (await pg.inputValue('#code')) === codeR3 && (await tabs())[2] === 'PRG Main ○' && delayed === 1
     && (await pg.innerText('#gentl .tlhead')).includes('已停止') && !(await pg.innerText('#gentl .tlhead')).includes('驗證通過'), `${await pg.innerText('#genst')} delayed=${delayed}`);
  await shot('09_ws_stop_no_merge.png', pg, '#genbtn');
  await pg.unroute('**/api/workspace/verify');
  await pg.click('#genbtn'); await genDone();
  ok('E8BUI-36 再按「逐一產生 / 驗證」:從第一個未驗證的 POU(Main)起重跑並合併', JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ✔', 'FB FB_Valve ✔', 'PRG Main ✔'])
     && (await pg.innerText('#genst')).includes('本次處理 1 個') && (await pg.innerText('#genst')).includes('工作區完成'), await pg.innerText('#genst'));
  // 已刪除 POU 的時間軸
  await pg.selectOption('#wsaddk', 'fb'); await pg.click('#wsaddbtn');
  await pg.click('#wssrc button[data-src=code]');
  await pg.fill('#wscode', 'FUNCTION_BLOCK FB_New\nVAR_INPUT s : BOOL; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\nq := s;\nEND_FUNCTION_BLOCK\n');
  await pg.click('#wsone'); await pg.waitForFunction("document.querySelector('#wst2 .stt').textContent.startsWith('✔')");
  const codeR4 = await pg.inputValue('#code');
  await pg.click('#wsdel');
  await pg.locator('#gentl li[data-k="0"] button', { hasText: '套用' }).click();
  ok('E8BUI-37 刪除 POU 後按它時間軸的「套用」:提示 POU 已刪除,編輯器不被覆蓋', (await toasts()).includes('已刪除,無法套用') && (await pg.inputValue('#code')) === codeR4
     && JSON.stringify((await tabs()).map(t => t.split(' ')[1])) === JSON.stringify(['E_Tank', 'FB_Valve', 'Main']), await toasts());
  await pg.evaluate(() => wsSel(1)); await pg.click('#genmode_s');
  await pg.locator('#gentl li[data-k="0"] button', { hasText: '套用' }).click();
  ok('E8BUI-38 單一程式模式下按工作區時間軸的「套用」:提示切回工作區,編輯器不變', (await toasts()).includes('請切回「多 POU 工作區」') && (await pg.inputValue('#code')) === codeR4, await toasts());
  await pg.click('#genmode_w');
  // 取消「記住程式碼草稿」
  await pg.waitForTimeout(400);
  const savedBefore = await pg.evaluate(() => JSON.parse(localStorage.getItem('plcst.ws') || '{}'));
  await T('set'); await pg.uncheck('#keepcode');
  const savedAfter = await pg.evaluate(() => JSON.parse(localStorage.getItem('plcst.ws') || '{}'));
  await pg.reload(); await ready();
  ok('E8BUI-39 取消「記住程式碼草稿」:立即清掉已存的工作區內容(只留模式),重新整理不還原', Array.isArray(savedBefore.pous) && savedBefore.pous.length === 3 && !('pous' in savedAfter) && savedAfter.on === true
     && (await pg.getAttribute('#genmode_w', 'aria-pressed')) === 'true' && JSON.stringify(await tabs()) === JSON.stringify(['PRG Main ○']), JSON.stringify({ savedAfter, tabs: await tabs() }));
  await T('set'); await pg.check('#keepcode'); await T('gen');
  await pg.click('#wsexbtn'); await pg.waitForFunction("document.querySelectorAll('#wstabs button').length===3");

  // ---- 7. 暗色主題、手機版 ----
  await pg.evaluate(() => setTheme('dark')); await pg.evaluate(() => wsSel(1));
  await shot('07_ws_dark.png', pg, '#wsbox', 'start');
  await pg.evaluate(() => setTheme('auto'));
  const mctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push(String(e))); mp.on('dialog', d => d.accept());
  await mp.goto(URL0); await ready(mp);
  await mp.click('#genmode_w'); await mp.click('#wsexbtn'); await mp.waitForFunction("document.querySelectorAll('#wstabs button').length===3");
  await mp.click('#wst1');
  const ov = await mp.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, tabsR: Math.max(...[...document.querySelectorAll('#wstabs button')].map(b => b.getBoundingClientRect().right)) }));
  ok('E8BUI-40 手機版(390 px):分頁與表單在畫面內、頁面不水平捲動', ov.sw <= ov.cw + 1 && ov.tabsR <= ov.cw, JSON.stringify(ov));
  await shot('06_ws_mobile.png', mp, '#wsbox', 'start');
  await mctx.close();

  ok('E8BUI-41 全程無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close(); stub.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
