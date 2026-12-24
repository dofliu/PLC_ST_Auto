// 第 11 章 文件檢索(手冊 11)
const { split } = require('./_h.js');
const clear = async t => { await t.pg.click('#tab_rag button:has-text("清空")'); await t.until(() => /已清空/.test(document.getElementById('ragst').textContent)); };
// 索引存在伺服器、所有瀏覽器共用 → 同一章的案例依序執行
module.exports = { area: '廠內文件檢索(RAG)', order: 11, serial: true, cases: [
  { id: 'AT-11.1', title: '範例廠內 SOP:載入、查詢命中正確段落', ref: '手冊 11',
    steps: ['「文件」頁 →「載入範例廠內 SOP」', '查詢「堵料光電遮斷多久要停機?」'], expect: ['2 份文件加入索引', '第一筆命中包含「5 秒」的規定'],
    run: async t => {
      await split(t, 34); await t.tab('rag'); await clear(t); await t.pg.click('#ragsamplebtn'); await t.until(() => /已載入範例|已在索引/.test(document.getElementById('ragst').textContent)); await t.until(() => /\[SOP-/.test(document.getElementById('ragout').textContent)); await t.pg.evaluate(() => { document.getElementById('ragout').textContent = ''; }); /* 載入後會自動先查一次 */ await t.pg.fill('#ragq', '堵料光電遮斷多久要停機?'); await t.pg.click('button:has-text("搜尋")'); await t.until(() => /堵料/.test(document.getElementById('ragout').textContent));
      const r = await t.text('#ragout'), first = r.split('---')[0]; t.check('兩份文件', (await t.text('#ragdocs')).match(/個片段/g).length >= 3); t.check('第一筆提到堵料與 5 秒', /堵料/.test(first) && /5\s*(秒|s)/.test(first)); t.actual(first.replace(/\s+/g, ' ').slice(0, 200)); await t.shot('11_1_rag', { marks: [['#ragdocs', '已索引的文件'], ['#ragout', '檢索結果與來源、相似度']], caption: '文件檢索' });
    } },
  { id: 'AT-11.2', title: '上傳 Markdown、Word、Big5 文字檔;損壞的檔案說明原因', ref: '手冊 11',
    steps: ['一次選 4 個檔案上傳(其中一個損壞)', '查詢只出現在 Word 檔的內容'], expect: ['3 份加入、1 份說明原因', '查得到 Word 檔內容'],
    run: async t => {
      await split(t, 34); await t.tab('rag'); await clear(t); const py = require('child_process').spawnSync(process.env.PYTHON || 'python', ['-c', `import zipfile,sys
z=zipfile.ZipFile(sys.argv[1],'w');z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>軸承溫度高於 75 度時,循環水泵必須立即停機。</w:t></w:r></w:p></w:body></w:document>');z.close()`, t.tmp + '/bearing.docx']); t.check('測試用 Word 檔已建立', py.status === 0);
      const F = (name, buffer) => ({ name, mimeType: 'application/octet-stream', buffer }), f = [F('泵浦.md', Buffer.from('# 泵浦\n啟動前警報喇叭先響 3 秒。')), F('軸承溫度.docx', require('fs').readFileSync(t.tmp + '/bearing.docx')), F('big5.txt', Buffer.from('\xc4\xb5\xb3\xf8\xb3\xe2\xa5z', 'latin1')), F('損壞.docx', Buffer.from('not a zip'))]; await t.pg.setInputFiles('#ragfile', f); await t.pg.click('button:has-text("加入索引")'); await t.until(() => /沒有加入/.test(document.getElementById('ragst').textContent)); const st = (await t.text('#ragst')).trim();
      t.check('3 份加入、1 份說明', st.includes('索引共 3 個片段') && st.includes('損壞.docx')); await t.pg.fill('#ragq', '軸承溫度幾度要停機'); await t.pg.click('button:has-text("搜尋")'); await t.until(() => /75/.test(document.getElementById('ragout').textContent)); const r = await t.text('#ragout'); t.check('命中 Word 檔內容', r.includes('軸承溫度.docx') && r.includes('75 度')); t.actual(`${st.slice(0, 150)};命中:${r.replace(/\s+/g, ' ').slice(0, 90)}`);
      await t.shot('11_2_upload', { marks: [['#ragst', '哪一份沒有加入、為什麼'], ['#ragdocs', '成功加入的文件'], ['#ragout', 'Word 檔內容可檢索']], caption: '上傳文件' }); await clear(t);
    } },
] };
