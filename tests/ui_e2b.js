// E2b UI 測試:列舉型別的方言提示與全格式匯出(U15)— examples/enum_station.st 靜態檢查、S7-1200 方言提示、
// 匯出頁 6 種格式全部可匯出、SCL / L5X / GX 預覽為整數字面量 + 名稱註解、PLCopen <enum>、Sysmac 列舉表、
// Sysmac 同名成員明確拒絕、情境測試 10/10、下載的 SCL 檔內容。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e2b.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const R = path.resolve(__dirname, '..') + '/';
const S = path.resolve(process.argv[2] || 'docs/screenshots/e2b') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });
const SRC = fs.readFileSync(R + 'examples/enum_station.st', 'utf8');
const SCN = fs.readFileSync(R + 'examples/enum_station.scenario.json', 'utf8');

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.waitForTimeout(150); await pg.screenshot({ path: S + f }); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  const check = async (code, profile) => {
    await T('gen'); await pg.fill('#code', code);
    if (profile) await pg.selectOption('#profile', profile);
    await pg.evaluate(() => { document.getElementById('st_chk').textContent = ''; });
    await pg.click('button:has-text("靜態檢查")');
    await pg.waitForFunction("/檢查 \\d+ 錯/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
    if (await pg.isHidden('#chkout')) await pg.click('#drawer [role=button]');
    return pg.innerText('#chkout');
  };

  // ---- 1. 靜態檢查:IEC 0 錯 0 警告;S7-1200 列出兩個列舉的方言提示 ----
  await check(SRC, 'iec');
  const st0 = await pg.innerText('#st_chk');
  ok('E2bUI-01 範例 enum_station.st(IEC)靜態檢查 0 錯 0 警告', /檢查 0 錯 · 0 警告|檢查 0 錯\s*0 警告|0 錯.*0 警告/.test(st0), st0);
  const o1 = await check(SRC, 'siemens-s7-1200');
  ok('E2bUI-02 S7-1200 Profile:E_Mode、E_Seq 各一則「TIA Portal 沒有使用者列舉型別 → SCL 匯出寫成整數字面量」提示',
     (o1.match(/enumeration E_(Mode|Seq): TIA Portal has no user-defined enumeration types/g) || []).length === 2 && !/error/.test(o1),
     o1.replace(/\n/g, ' | ').slice(0, 220));
  await shot('01_check_s7_1200_enum_hint.png');

  // ---- 2. 匯出頁:6 種格式全部可匯出(E2a 時 5 種明確拒絕)----
  await pg.selectOption('#profile', 'iec');
  await T('exp');
  await pg.waitForSelector('#expcards .xcard[data-fmt=plcopen]'); await pg.waitForTimeout(900);
  const card = f => pg.evaluate(f => { const c = document.querySelector(`#expcards .xcard[data-fmt=${f}]`); return { ok: c.classList.contains('ok'), text: c.innerText }; }, f);
  const fmts = ['plcopen', 'scl', 'l5x', 'gxworks', 'sysmac', 'st'];
  const cs = await Promise.all(fmts.map(card));
  ok('E2bUI-03 匯出卡片:6 種格式全部可匯出', cs.every(c => c.ok), cs.map((c, i) => fmts[i] + ':' + c.ok).join(' '));
  await pg.evaluate(() => { const d = document.querySelector('#expcards .xcard[data-fmt=scl] details'); if (d) d.open = true; });
  const scard = await card('scl');
  ok('E2bUI-04 Siemens SCL 卡片的方言警告含列舉提示', /enumeration E_Seq: TIA Portal/.test(scard.text), scard.text.replace(/\n/g, ' ').slice(0, 160));
  const preview = async f => {
    await pg.locator(`#expcards .xcard[data-fmt=${f}] button`, { hasText: '預覽' }).first().click();
    await pg.waitForSelector('#exppvbox:not([hidden])');
    await pg.waitForFunction(f => document.querySelector(`#expcards .xcard[data-fmt=${f}]`).classList.contains('sel'), f);
    await pg.waitForTimeout(250); return pg.innerText('#exppv');
  };
  const scrollTo = async needle => pg.evaluate(t => { const p = document.getElementById('exppv'); const i = p.textContent.indexOf(t); const n = p.firstChild; if (i > 0 && n && n.nodeType === 3) { const r = document.createRange(); r.setStart(n, i); r.collapse(true); p.scrollTop += r.getBoundingClientRect().top - p.getBoundingClientRect().top - 20; } }, needle);

  // ---- 3. 各格式預覽 ----
  const scl = await preview('scl');
  ok('E2bUI-05 SCL 預覽:檔頭列出對照表、seq : INT、I_Mode 補初值 1(MANUAL)、CASE 標籤為數值 + 名稱註解',
     scl.includes('//   E_Seq (INT): IDLE=0, INDEX=10, SETTLE=20, PRESS=30, LIFT=40, ALARM=90') && /seq : INT;/.test(scl)
     && scl.includes('I_Mode : INT := 1 (*E_Mode#MANUAL*);') && scl.includes('  0 (*E_Seq#IDLE*):') && scl.includes('seq := 90 (*E_Seq#ALARM*);')
     && !/E_Seq :/.test(scl), scl.split('\n').slice(0, 3).join(' | ').slice(0, 200));
  await pg.locator('#exppvbox').scrollIntoViewIfNeeded(); await scrollTo('CASE seq OF');
  await shot('02_export_scl_enum_literals.png');
  const xml = await preview('plcopen');
  ok('E2bUI-06 PLCopen 預覽:<enum><values> 具名值與 INT 基底、變數型別 <derived name="E_Seq"/>',
     xml.includes('<dataType name="E_Seq"><baseType><enum><values><value name="IDLE" value="0"/>') && xml.includes('<value name="ALARM" value="90"/></values><baseType><INT/></baseType></enum>')
     && xml.includes('<derived name="E_Seq"/>'), '');
  await pg.locator('#exppvbox').scrollIntoViewIfNeeded();
  await shot('03_export_plcopen_enum.png');
  const sm = await preview('sysmac');
  ok('E2bUI-07 Sysmac 預覽:Enumerations 表、變數型別 E_Seq / 初值 IDLE、本體以成員名稱引用',
     sm.includes('Enumeration\tEnumerator\tValue') && sm.includes('E_Seq\tALARM\t90') && sm.includes('seq\tE_Seq\tIDLE\tInternal')
     && sm.includes('IF I_Mode = AUTO AND I_Start AND I_PressUp THEN') && !sm.includes('E_Seq#'), '');
  await pg.locator('#exppvbox').scrollIntoViewIfNeeded(); await scrollTo('(* === Data Types / Enumerations');
  await shot('04_export_sysmac_enum_table.png');
  const l5x = await preview('l5x');
  ok('E2bUI-08 L5X 預覽:seq 標籤 DataType INT、I_Mode 初值 1、MainRoutine 開頭為對照表註解',
     /<Tag Name="seq" TagType="Base" DataType="INT"/.test(l5x) && l5x.includes('<Tag Name="I_Mode" TagType="Base" DataType="INT" Usage="Input"')
     && l5x.includes('Value="1"/>') && l5x.includes('<![CDATA[//   E_Mode (INT): MANUAL=1, AUTO=2]]>'), '');
  const gx = await preview('gxworks');
  ok('E2bUI-09 GX Works3 預覽:標籤 Word [Signed]、I_Mode 初值 1、本體為整數字面量',
     gx.includes('VAR_GLOBAL\tI_Mode\tWord [Signed]\t1') && gx.includes('VAR\tseq\tWord [Signed]\t') && gx.includes('Q_Alarm := seq = 90 (*E_Seq#ALARM*);'), '');

  // 編輯器語法上色:`E_Seq#ALARM` 整個是常數(原本 `#A` 被當成 16 進位數字,只上色到 E_Seq#A)
  await T('gen');
  const hl = await pg.evaluate(() => [...document.querySelectorAll('#hl .t-num')].map(e => e.textContent));
  ok('E2bUI-14 編輯器上色:E_Seq#ALARM、E_Mode#AUTO 整段為常數,16#/T# 不受影響', hl.includes('E_Seq#ALARM') && hl.includes('E_Mode#AUTO')
     && hl.includes('T#200ms') && !hl.includes('E_Seq#A'), hl.slice(0, 8).join(' '));
  await T('exp');

  // ---- 4. 下載 SCL:內容與預覽相同 ----
  const [dl] = await Promise.all([pg.waitForEvent('download'), pg.locator('#expcards .xcard[data-fmt=scl] button.xdl').click()]);
  const fn = S + '_download.scl'; await dl.saveAs(fn); const dtext = fs.readFileSync(fn, 'utf8'); fs.unlinkSync(fn);
  ok('E2bUI-10 下載 program.scl:與預覽同內容(含 ORGANIZATION_BLOCK 與對照表)', dl.suggestedFilename() === 'program.scl'
     && dtext.includes('ORGANIZATION_BLOCK "IndexStation"') && dtext.includes('//   E_Mode (INT): MANUAL=1, AUTO=2'), dl.suggestedFilename());

  // ---- 5. Sysmac:不同列舉同名成員 → 卡片明確拒絕;其他格式照常 ----
  const dup = "TYPE E_A : (STOP, GO); END_TYPE\nTYPE E_B : (STOP, HALT); END_TYPE\nPROGRAM P\nVAR a : E_A; b : E_B; END_VAR\na := E_A#GO;\nb := E_B#STOP;\nEND_PROGRAM\n";
  await pg.fill('#code', dup); await pg.waitForTimeout(1600);
  await pg.evaluate(() => { const d = document.querySelector('#expcards .xcard[data-fmt=sysmac] details'); if (d) d.open = true; });
  const c5 = await card('sysmac'), c5s = await card('scl');
  ok('E2bUI-11 同名成員 STOP:Sysmac 卡片「✘ 不支援」並說明需改名,SCL 仍可匯出',
     !c5.ok && /bare name/.test(c5.text) && /STOP exists in both E_A and E_B/.test(c5.text) && c5s.ok, c5.text.replace(/\n/g, ' ').slice(0, 200));
  await pg.locator('#expcards .xcard[data-fmt=sysmac]').scrollIntoViewIfNeeded();
  await shot('05_export_sysmac_duplicate.png');

  // ---- 6. 情境測試:範例情境 10/10 ----
  await pg.fill('#code', SRC);
  await T('test');
  await pg.click('#scnmode_j'); await pg.fill('#scn', SCN);
  await pg.click('#scnmode_t'); await pg.waitForTimeout(200);
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const out = await pg.innerText('#tstout');
  ok('E2bUI-12 範例情境(模式預設 MANUAL、加壓逾時、急停)10 步全部通過', /^PASS · 10\/10/.test(out.trim()), out.slice(0, 120));
  await shot('06_scenario_enum_station.png');

  ok('E2bUI-13 全程無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
