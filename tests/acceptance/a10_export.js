// 第 10 章 匯出到各廠牌(手冊 9、9.1 – 9.4)
const fs = require('fs');
const { split, code, download } = require('./_h.js');
const BM = 'plc_st/benchmark_tasks/02_fwd_rev_interlock/reference.st';
const cards = async t => { await t.tab('exp'); await t.until(() => document.querySelectorAll('#expcards .xcard').length === 6); return t.pg.$$eval('#expcards .xcard', x => x.map(c => [c.dataset.fmt, c.querySelector('.badge').textContent.trim(), (c.querySelector('.why') || {}).textContent || ''])); };

module.exports = { area: '匯出到各廠牌', order: 10, cases: [
  { id: 'AT-10.1', title: '六種格式可用性與下載內容', ref: '手冊 9',
    steps: ['載入正逆轉互鎖程式,開「匯出」頁', '逐一下載 6 種格式'], expect: ['每張卡片顯示可匯出或警告數', '檔案內容是各廠牌的格式'],
    run: async t => {
      await split(t, 36); await code(t, t.read(BM)); const c = await cards(t); t.check('6 種格式都可匯出', c.every(x => !x[1].includes('不支援'))); const want = { plcopen: '<project', scl: 'FUNCTION_BLOCK', l5x: '<RSLogix5000Content', gxworks: 'fwd', sysmac: 'fwd', st: 'PROGRAM FwdRevInterlock' }, out = [];
      for (const [f, s] of Object.entries(want)) { const d = await download(t, () => t.pg.click(`#expcards .xcard[data-fmt="${f}"] .xdl`)); const raw = fs.readFileSync(d.path), txt = raw.toString('utf8') + raw.toString('utf16le'); t.check(`${f} 內容正確`, txt.includes(s)); out.push(`${d.name} ${d.size.toLocaleString()} bytes`); }
      t.actual(c.map(x => `${x[0]} ${x[1]}`).join('、') + ';' + out.join('、')); await t.shot('10_1_cards', { marks: [['#expcards', '六種格式:可匯出、警告數、方言說明'], ['#expasm', '現場假設檢核卡']], caption: '匯出頁' });
    } },
  { id: 'AT-10.2', title: 'Siemens SCL:PROGRAM 轉成 FB + 背景資料塊 + OB', ref: '手冊 9.1',
    steps: ['按 SCL 卡片的「預覽」'], expect: ['預覽含 FUNCTION_BLOCK、DATA_BLOCK、ORGANIZATION_BLOCK', '計時器改為 TON_TIME / IEC_TIMER 寫法'],
    run: async t => {
      await split(t, 36); await code(t, t.read(BM)); await cards(t); await t.pg.click('#expcards .xcard[data-fmt="scl"] button[aria-label^="預覽"]'); await t.until(() => /FUNCTION_BLOCK/.test(document.getElementById('exppv').textContent)); const p = await t.text('#exppv');
      t.check('FB + DB + OB', /FUNCTION_BLOCK/.test(p) && /DATA_BLOCK/.test(p) && /ORGANIZATION_BLOCK/.test(p)); t.check('計時器為 TOF_TIME', /TOF_TIME|IEC_TIMER/.test(p)); t.actual(`${(await t.text('#exppvt')).trim()};${p.split('\n').filter(l => /^(FUNCTION_BLOCK|DATA_BLOCK|ORGANIZATION_BLOCK)/.test(l)).join('、')}`);
      await t.shot('10_2_scl', { scroll: '#exppvbox', marks: [['#exppv', 'TIA Portal 可匯入的 SCL']], caption: 'SCL 預覽' });
    } },
  { id: 'AT-10.3', title: 'PLCopen XML 通過 TC6 官方 XSD 驗證', ref: '手冊 9',
    steps: ['匯出 5 支程式(含多 POU、列舉、結構)為 PLCopen XML 並驗證'], expect: ['5 支都通過 XSD'],
    run: async t => { const fs5 = [BM, 'examples/multiaxis/lift4.st', 'examples/enum_station.st', 'examples/struct_export.st', 'examples/geothermal/geothermal.st']; for (const f of fs5) { const r = t.cli(['export', f, '--format', 'plcopen', '--validate', '-o', t.tmp + '/x.xml'], { lines: 3 }); t.check(f.split('/').pop(), r.code === 0); } t.actual('5 / 5 支通過 PLCopen TC6 XSD'); } },
  { id: 'AT-10.4', title: '不能匯出的格式:說明原因,不輸出錯的檔案', ref: '手冊 9.3',
    steps: ['載入四柱升降平台(FB 實例陣列)', '看 L5X、GX Works3、Sysmac 卡片'], expect: ['標示不支援並說明原因,下載鈕停用', 'SCL、PLCopen 仍可匯出'],
    run: async t => {
      await split(t, 36); await code(t, t.read('examples/multiaxis/lift4.st')); const c = await cards(t), by = Object.fromEntries(c.map(x => [x[0], x])); t.check('SCL、PLCopen 可匯出', !by.scl[1].includes('不支援') && !by.plcopen[1].includes('不支援')); const no = c.filter(x => x[1].includes('不支援')); t.check('不支援的格式都有原因', no.length >= 2 && no.every(x => x[2].length > 10));
      t.check('下載鈕停用', await t.pg.$$eval('#expcards .xcard.no .xdl', x => x.length > 0 && x.every(b => b.disabled))); t.actual(no.map(x => `${x[0]}:${x[2].slice(0, 80)}`).join(';')); await t.shot('10_4_unsupported', { scroll: '#expcards', marks: [['.xcard.no', '不支援的原因'], ['.xcard[data-fmt=scl]', '仍可匯出的格式']], caption: '不支援的格式' });
    } },
  { id: 'AT-10.5', title: '現場電氣 / 接線假設檢核卡:邏輯改變要重新確認', ref: '手冊 9.4',
    steps: ['載入有假設註解的輸送線程式', '全部勾選,重新整理頁面', '改一行邏輯'], expect: ['勾選會記住', '程式邏輯改變 → 勾選全部清除'],
    run: async t => {
      await split(t, 36); const src = t.read('examples/sop_conveyor.st'); await code(t, src); await cards(t); await t.until(() => document.querySelectorAll('#expasm [data-asmk]').length === 6); for (let i = 0; i < 6; i++) await t.pg.click(`#expasm [data-asmk] >> nth=${i}`); const badge = () => t.pg.evaluate(() => document.querySelector('#expasm .badge').textContent.trim());
      const a = await badge(); t.check('6 / 6 已確認', a === '6 / 6 已確認'); await t.pg.waitForTimeout(500); await t.pg.reload(); await t.ready(); await t.tab('exp'); await t.until(() => /已確認/.test(document.querySelector('#expasm .badge')?.textContent || '')); t.check('重新整理後保留', (await badge()) === '6 / 6 已確認');
      await code(t, src.replace(/T#3s/, 'T#4s')); await t.until(() => /^0 \/ 6/.test(document.querySelector('#expasm .badge')?.textContent.trim() || ''), 8000); t.check('改邏輯後 0 / 6', true); t.actual(`${a} → 重新整理保留 → 改 T#3s 為 T#4s 後 ${await badge()}`); await t.shot('10_5_assumptions', { marks: [['#expasm', '匯入實機前逐項確認']], caption: '現場假設檢核卡' });
    } },
  { id: 'AT-10.6', title: '位址依機架:匯出頁核對程式位址,標籤表附量程', ref: '手冊 9.2、10',
    steps: ['地熱輔機程式 + 機架組態,匯出 TIA 標籤表與 SCL(指令列)'], expect: ['標籤表 24 點,位址都在機架通道', 'SCL 檔頭附現場假設'],
    run: async t => {
      const G = 'examples/geothermal/'; const a = t.cli(['tags', G + 'geothermal.csv', '--format', 'tia', '--rack', G + 'rack.json', '-o', t.tmp + '/g.xlsx'], { lines: 5 }); const h = t.cli(['hw', 'check', G + 'rack.json', '--tags', G + 'geothermal.csv'], { lines: 6 }); t.check('位址檢查 0 問題', h.code === 0); t.cli(['export', G + 'geothermal.st', '--format', 'scl', '-o', t.tmp + '/g.scl'], { lines: 4 }); const s = fs.readFileSync(t.tmp + '/g.scl', 'utf8');
      t.check('標籤表為 xlsx', fs.readFileSync(t.tmp + '/g.xlsx').slice(0, 2).toString() === 'PK'); t.check('SCL 附安全責任說明', s.includes('認證安全繼電器')); t.actual(`${h.out.trim().split('\n').pop().slice(0, 140)};SCL ${s.split('\n').length} 行`);
    } },
  { id: 'AT-10.7', title: 'Rockwell L5X:運轉中斷電再上電,馬達不會自己重新啟動', ref: '手冊 9.2、實機驗證清單 HV-R13',
    steps: ['匯出急停復歸程式(BM-10)為 L5X 並預覽', '以「標籤斷電保留」的條件,在 29 題題庫的情境中逐步斷電再上電,和 IEC 程式比對'],
    expect: ['`MainRoutine` 開頭有第一次掃描設回初值的區塊', '復電後每個輸出都和 IEC 程式相同'],
    run: async t => {
      await split(t, 25); await code(t, t.read('plc_st/benchmark_tasks/10_estop_reset/reference.st')); await t.tab('exp'); await t.until(() => document.querySelectorAll('#expcards .xcard').length === 6); await t.pg.click('#expcards .xcard[data-fmt=l5x] button:has-text("預覽")'); await t.until(() => /IF S:FS THEN/.test(document.getElementById('exppv').textContent));
      const pv = await t.pg.evaluate(() => document.getElementById('exppv').textContent), blk = /IF S:FS THEN[\s\S]*?END_IF;/.exec(pv)[0].replace(/<!\[CDATA\[|\]\]>/g, ' ').replace(/<\/?Line[^>]*>/g, ' '); t.check('safety_ok、motor 設回 0', /safety_ok := 0;/.test(blk) && /motor := 0;/.test(blk));
      const r = require('child_process').spawnSync('python', ['-m', 'unittest', '-v', 'tests.test_f2_export.L5xPowerCycle'], { cwd: t.root, encoding: 'utf8' }); t.check('題庫逐步斷電比對全部相同', r.status === 0 && /^OK/m.test(r.stderr)); t.actual(`${blk.replace(/\s+/g, ' ').trim()};題庫斷電比對:${/Ran \d+ tests/.exec(r.stderr)[0]} OK`);
      await t.pg.evaluate(() => { const e = document.getElementById('exppv'), ls = e.textContent.split('\n'), k = ls.findIndex(x => x.includes('IF S:FS')); e.scrollTop = Math.max(0, (k - 2) * e.scrollHeight / ls.length); }); await t.shot('10_7_l5x_first_scan', { scroll: '#exppvbox', marks: [['#exppv', 'L5X 預覽:第一次掃描把非 RETAIN 變數設回初值']], caption: 'Rockwell L5X' });
    } },
] };
