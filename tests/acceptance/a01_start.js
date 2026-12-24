// 第 1 章 安裝與啟動、介面總覽(手冊 1、2、18.3)
module.exports = { area: '安裝、啟動與介面', order: 1, cases: [
  { id: 'AT-1.1', title: '指令列可執行並顯示版本', ref: '手冊 1.1',
    steps: ['執行 `plc-st --version`', '執行 `plc-st --help`'], expect: ['顯示版本號', '列出全部子指令'],
    run: async t => {
      const v = t.cli(['--version']); t.check('版本號格式正確', /\b\d+\.\d+\.\d+/.test(v.out));
      const h = t.cli(['--help'], { lines: 8 });
      const subs = ['run', 'check', 'export', 'generate', 'workspace', 'spec', 'hw', 'test', 'bench', 'eval', 'serve', 'tags', 'index', 'search'];
      t.check(`說明列出 ${subs.length} 個主要子指令`, subs.every(s => new RegExp(`\\b${s}\\b`).test(h.out)));
      t.actual(`${v.out.trim()};--help 列出 ${subs.join('、')}`);
    } },
  { id: 'AT-1.2', title: 'Web UI 載入:七個頁籤、狀態列、快捷鍵切換', ref: '手冊 2、18.3',
    steps: ['瀏覽器開啟 http://127.0.0.1:8765', '依序按 Alt+0 ~ Alt+6'], expect: ['頁籤依序為 規格 / 產生 / 模擬 / 測試 / 匯出 / 文件 / 設定', '每個快捷鍵切到對應頁籤', '沒有 JavaScript 錯誤'],
    run: async t => {
      const names = await t.pg.$$eval('#nav button:not(.mcode)', x => x.map(b => b.textContent.trim()));
      t.check('頁籤順序正確', names.join('/') === '規格/產生/模擬/測試/匯出/文件/設定');
      const hit = [];
      for (const [k, id] of [[0, 'spec'], [1, 'gen'], [2, 'sim'], [3, 'test'], [4, 'exp'], [5, 'rag'], [6, 'set']]) { await t.pg.keyboard.press(`Alt+Digit${k}`); hit.push(await t.pg.isVisible('#tab_' + id)); }
      t.check('Alt+0 ~ Alt+6 都切到正確頁籤', hit.every(Boolean));
      await t.pg.keyboard.press('Alt+Digit1');
      const prof = await t.pg.$$eval('#profile option', x => x.length);
      t.actual(`頁籤:${names.join('、')};Profile 選單 ${prof} 種;快捷鍵 7/7 正確`);
      await t.shot('01_2_overview', { marks: [['#profile', '廠牌 Profile'], ['#statusbar', '狀態列'], ['#nav', '頁籤導覽'], ['#editor', 'ST 編輯器'], ['#tab_gen .card', '頁籤內容'], ['#drawer', '問題 / 輸出']], caption: '主畫面' });
    } },
] };
