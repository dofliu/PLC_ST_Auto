// 第 3 章 需求與點位表(手冊 5.1、5.2、9.2、18.1)
const fs = require('fs');
const { split, checked, download, write, csvTags } = require('./_h.js');

module.exports = { area: '需求輸入與點位表', order: 3, cases: [
  { id: 'AT-3.1', title: '貼上點位表立即預覽:統計、位址、接線極性', ref: '手冊 5.1、18.1',
    steps: ['「產生」頁貼上 6 點點位表(含 NC 停止鈕、急停、類比輸入)', '查看預覽', '按「點位表 → VAR 宣告」'],
    expect: ['依輸入 / 輸出統計點數,列出位址', '說明欄顯示接線極性(例 NC;TRUE = 急停未按下)', '編輯器出現有位址的 VAR 宣告'],
    run: async t => {
      await split(t, 34); await t.pg.selectOption('#profile', 'siemens-s7-1200'); await t.pg.fill('#tags', csvTags); await t.until(() => document.querySelectorAll('#tagpv tr').length > 6);
      const p = await t.text('#tagpv'); t.check('顯示極性', p.includes('TRUE=急停未按下')); t.check('沒有錯誤', p.includes('✔ 可轉成 VAR 宣告'));
      await t.pg.click('text=點位表 → VAR 宣告'); await t.until(() => document.getElementById('code').value.includes('estop_ok')); const c = await t.pg.inputValue('#code');
      t.check('6 個點位都有位址', (c.match(/ AT %/g) || []).length === 6); t.actual(`預覽:${p.split('\n').slice(0, 2).join(' ').slice(0, 120)};宣告例:${c.split('\n').find(l => l.includes('estop_ok')).trim().slice(0, 110)}`);
      await t.shot('03_1_preview', { scroll: '#tagpv', marks: [['#tagpv table', '每個點位的方向、位址與接線極性'], ['#editor', '轉成 VAR 宣告']], caption: '點位表預覽' });
    } },
  { id: 'AT-3.2', title: '錯誤的點位表:標示哪一列、為什麼,而且不呼叫 LLM', ref: '手冊 5.1',
    steps: ['貼上有重複名稱、不合法識別字與型別錯誤的點位表', '按「產生 ST」'], expect: ['錯誤列標紅並說明', '產生被擋下,沒有呼叫 LLM'],
    run: async t => {
      await split(t, 34); await t.tab('set'); await t.pg.selectOption('#prov', 'mock'); await t.tab('gen');
      await t.pg.fill('#tags', 'name,type,direction,init,comment,address\nstart,BOOL,IN,,啟動,%I0.0\nstart,BOOL,IN,,重複,%I0.1\n2nd pump,BOOL,OUT,,名稱不合法,%Q0.0\nspeed,INTT,OUT,,型別打錯,%QW64\n');
      await t.until(() => document.querySelectorAll('#tagpv tr.bad').length > 1); const n = await t.pg.$$eval('#tagpv tr.bad', x => x.map(r => r.innerText.replace(/\s+/g, ' ').trim()));
      let called = false; t.pg.on('request', r => { if (r.url().includes('/api/generate')) called = true; });
      const before = await t.pg.inputValue('#code'); await t.pg.click('#genbtn'); await t.pg.waitForTimeout(800);
      const warn = await t.text('#tagpv'); t.check('標出 2 列錯誤(重複、不合法名稱)', n.length === 2); t.check('型別打錯(INTT)提醒', warn.includes('INTT 不是標準 IEC 型別')); t.check('沒有送出產生請求', !called); t.check('編輯器內容不變', before === await t.pg.inputValue('#code'));
      t.actual(`標紅 ${n.length} 列:${n.join(' / ').slice(0, 220)}`);
      await t.shot('03_2_bad_tags', { scroll: '#tagpv', marks: [['#tagpv tr.bad', '錯誤的列與原因']], caption: '點位表錯誤' });
    } },
  { id: 'AT-3.3', title: '上傳 Excel 存出的 Big5 點位表,中文註解正確', ref: '手冊 5.1',
    steps: ['上傳以 Big5 編碼存檔的 CSV(繁體中文 Windows 的 Excel「CSV(逗號分隔)」)'], expect: ['中文註解正確顯示', '指令列讀同一個檔案結果相同'],
    run: async t => {
      await split(t, 34); const raw = Buffer.from('name,type,direction,init,comment,address\r\nstart,BOOL,IN,,\xb1\xd2\xb0\xca\xab\xf6\xb6s,%IX0.0\r\nmotor,BOOL,OUT,,\xb0\xa8\xb9F,%QX0.0\r\n', 'latin1'); const f = write(t, 'big5.csv', raw);
      await t.pg.setInputFiles('#tagsfile', f); await t.until(() => document.getElementById('tags').value.includes('start')); const v = await t.pg.inputValue('#tags');
      t.check('Web:啟動按鈕、馬達', v.includes('啟動按鈕') && v.includes('馬達')); const c = t.cli(['tags', f], { lines: 10 }); t.check('CLI 相同', c.out.includes('啟動按鈕') && c.out.includes('馬達')); t.actual('註解:啟動按鈕、馬達(Web 與指令列相同)');
    } },
  { id: 'AT-3.4', title: '五種廠牌的標籤表下載', ref: '手冊 9.2',
    steps: ['貼上點位表', '依序選 TIA Portal、Studio 5000、GX Works3、Sysmac Studio、CODESYS 並按「下載」'], expect: ['五個檔案都能下載,內容包含點位名稱與中文註解'],
    run: async t => {
      await split(t, 34); await t.pg.selectOption('#profile', 'siemens-s7-1200'); await t.pg.fill('#tags', csvTags); await t.until(() => document.querySelectorAll('#tagpv tr').length > 6); const out = [];
      for (const f of ['tia', 'logix', 'gxworks', 'sysmac', 'codesys']) {
        await t.pg.selectOption('#tagfmt', f); const d = await download(t, () => t.pg.click('#tagexpbtn')); const raw = fs.readFileSync(d.path);
        const ok = f === 'tia' ? raw.slice(0, 2).toString() === 'PK' : (raw.toString('utf8') + raw.toString('utf16le')).includes('pump_run'); t.check(`${d.name} 內容正確`, ok && d.size > 200); out.push(`${d.name}(${d.size.toLocaleString()} bytes)`);
      }
      t.actual(out.join('、')); await t.shot('03_4_tag_export', { scroll: '.tagexp', marks: [['#tagfmt', '目標廠牌'], ['#tagexpbtn', '下載'], ['#tagexpout', '提醒與對映說明']], caption: '標籤表匯出' });
    } },
  { id: 'AT-3.5', title: 'VAR 宣告放進程式後可直接通過檢查', ref: '手冊 5.1',
    steps: ['點位表 → VAR 宣告', '在宣告後補上一行自保持邏輯並檢查'], expect: ['0 錯誤'],
    run: async t => {
      const f = write(t, 'p.csv', csvTags), v = t.cli(['tags', f], { lines: 12 });
      const src = write(t, 'p.st', `PROGRAM Pump\n${v.stdout}\npump_run := (start_pb OR pump_run) AND stop_pb AND estop_ok;\nalarm_lamp := NOT estop_ok;\nEND_PROGRAM\n`);
      const c = t.cli(['check', src, '--profile', 'siemens-s7-1200'], { lines: 6 }); t.check('check exit 0', c.code === 0); t.actual(`check:${c.out.trim().split('\n').length} 則提醒、0 error`);
    } },
  { id: 'AT-3.6', title: '從 Excel 複製貼上點位表(TAB 分隔);少了表頭時說明', ref: '手冊 3、18.1',
    steps: ['貼上 TAB 分隔的表格(從 Excel 選取後複製的格式)', '再貼上沒有表頭的表格'], expect: ['自動辨識分隔符號,預覽與 CSV 相同', '說明第一列要寫欄位名稱'],
    run: async t => {
      await split(t, 34); await t.pg.fill('#tags', csvTags); await t.until(() => document.querySelectorAll('#tagpv tr').length > 6); const a = await t.text('#tagpv');
      await t.pg.fill('#tags', csvTags.replace(/,/g, '\t')); await t.pg.waitForTimeout(700); const b = await t.text('#tagpv'); t.check('TAB 分隔的預覽與 CSV 相同', a === b && b.includes('✔ 可轉成 VAR 宣告'));
      await t.shot('03_6_excel_paste', { scroll: '#tags', marks: [['#tags', '從 Excel 貼上(TAB 分隔)'], ['#tagpv', '預覽與 CSV 相同']], caption: '從 Excel 貼上' });
      const c = t.cli(['tags', write(t, 'x.tsv', csvTags.replace(/,/g, '\t'))], { lines: 4 }); t.check('指令列也能讀', c.code === 0 && c.out.includes('start_pb AT %I0.0'));
      await t.pg.fill('#tags', csvTags.split('\n').slice(1).join('\n')); await t.pg.waitForTimeout(700); const m = await t.text('#tagpv'); t.check('少了表頭時說明', m.includes('第一列必須是表頭')); t.actual(m.replace(/\s+/g, ' ').trim().slice(0, 150));
    } },
] };
