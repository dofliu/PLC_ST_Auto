// 第 2 章 控制規格:客戶需求 → AI 草稿 → 回答 → 表格 → 簽核 → 用規格產生(手冊 6.4、6.5、16)
const fs = require('fs');
const path = require('path');
const { cell, synced, split, spec, code, genDone, write } = require('./_h.js');
const GEO = path.join(__dirname, '..', '..', 'examples', 'geothermal') + '/';
const pct = t => t.text('#sppct');
const mockDraft = async t => { await t.tab('set'); await t.pg.selectOption('#prov', 'mock'); await t.tab('spec'); await t.until(() => document.querySelectorAll('#spreqsel option').length > 1);
  await t.pg.click('text=載入範例需求'); await t.until(() => document.getElementById('spreq').value.length > 50); await t.pg.click('#spdraftbtn'); await t.until(() => /草稿完成|✘/.test(document.getElementById('spst').textContent)); };

module.exports = { area: '控制規格(客戶需求 → 簽核)', order: 2, cases: [
  { id: 'AT-2.1', title: '客戶需求 → AI 規格草稿,沒有來源的內容改回 TBD', ref: '手冊 6.5、16.1',
    steps: ['「規格」頁選範例需求「小型地熱發電示範機組輔機」→「載入範例需求」', '載入 `gpt-5.4-mini` 對這份需求的真實草稿(內建,未修改)', '查看摘要、I/O 估算與「已改回 TBD」清單'],
    expect: ['需求文字與 repo 的檔案相同', '拆成 4 個單元、提出 37 個待確認問題', '接點極性、互鎖、安全責任沒有引用原文的 17 項改回 TBD,完整度約 50 %'],
    run: async t => {
      await split(t, 30); await t.tab('spec'); await t.until(() => document.querySelectorAll('#spreqsel option').length === 2);
      await t.pg.selectOption('#spreqsel', 'geothermal'); await t.pg.click('text=載入範例需求'); await t.until(() => document.getElementById('spreq').value.includes('汽水分離器'));
      t.check('需求文字 = examples/geothermal/request.txt', (await t.pg.inputValue('#spreq')).trim() === t.read('examples/geothermal/request.txt').trim());
      await spec(t, 'geothermal_draft', 4);
      const units = await t.pg.evaluate(() => sp.res.units.map(u => u.name)), sum = await t.text('#spsum'), q = await t.text('#spqn'), p = await pct(t);
      t.check('4 個單元', units.length === 4); t.check('37 題都還沒回答', q === '未回答 37 / 37'); t.check('17 項改回 TBD', sum.includes('已改回 TBD(17 項)')); t.check('完整度 50 % 左右', /^50%/.test(p));
      t.actual(`單元:${units.join('、')};${q};改回 TBD 17 項;完整度 ${p};${(sum.match(/DI \d+[^\n]*/) || [''])[0]}`);
      await t.shot('02_1_draft', { scroll: '#spsum', marks: [['#spsum', '單元拆分、控制功能、I/O 估算與改回 TBD 的項目']], caption: 'AI 草稿摘要' });
    } },
  { id: 'AT-2.2', title: '37 題回答寫回規格;不能寫成互鎖的條件不採用', ref: '手冊 16.1',
    steps: ['填入示範工程師的 37 個回答(`examples/geothermal/02_answers.txt`)', '按「帶入回答再整理」'],
    expect: ['回答寫回對應欄位,完整度提高到 99 % 以上', '「不會自己重新啟動」不是每個掃描週期都成立的條件 → 未採用並說明', '還有錯誤時不能產生'],
    run: async t => {
      await split(t, 30); await spec(t, 'geothermal_draft', 4);
      const ans = Object.fromEntries(fs.readFileSync(GEO + '02_answers.txt', 'utf8').split('\n').map(l => /^(Q\d+): (.*)$/.exec(l)).filter(Boolean).map(m => [m[1], m[2]]));
      await t.pg.evaluate(a => { for (const [q, x] of Object.entries(a)) { const e = document.getElementById('spq_' + q); e.value = x; e.dispatchEvent(new Event('input', { bubbles: true })); } }, ans);
      await t.shot('02_2_answers', { scroll: '#spqcard', marks: [['#spqcard .spq', '逐題回答'], ['#spqn', '未回答題數']], caption: '待確認問題' });
      await t.pg.click('#sprefbtn'); await t.until(() => /寫回|✘/.test(document.getElementById('sprefst').textContent), 20000);
      const st = (await t.text('#sprefst')).trim(), p = await pct(t);
      t.check('寫回 62 項', st.includes('寫回 62 項')); t.check('完整度 ≥ 99 %', parseFloat(p) >= 99); t.check('1 項未採用', st.includes('未採用 1 項'));
      const why = await t.text('#spapplied'); t.check('說明未採用的原因(Q36)', /Q36/.test(why));
      t.check('規格還有錯誤 → 用規格產生停用', await t.pg.evaluate(() => sp.res.check.errors > 0 && [...document.querySelectorAll('#spgenu button[data-g=gen]')].every(b => b.disabled)));
      t.actual(`${st};${(why.split('\n').find(l => l.includes('Q36')) || '').trim().slice(0, 160)}`);
      await t.shot('02_2_after', { scroll: '#spcheck', marks: [['#spcheck', '完整度與待補清單']], caption: '回答帶入後' });
    } },
  { id: 'AT-2.3', title: '表格直接補 TBD:來源自動標示、題目自動結案、非數字不寫入', ref: '手冊 6.5',
    steps: ['以離線示範草稿(mock)開始', '在「規格內容」按 LEVEL_HIGH 的 **TBD**', '輸入 85;再改成「85%」'],
    expect: ['切到編輯模式並聚焦該欄', '來源自動設為「使用者」,對應的問題自動結案,完整度上升', '「85%」標紅並說明,規格仍是 85'],
    run: async t => {
      await split(t, 30); await mockDraft(t); const p0 = await pct(t);
      await t.pg.click('#spview .tbdb[data-ed="0.setpoints.0.value"]'); await t.pg.keyboard.type('85'); await synced(t);
      const r = await t.pg.evaluate(() => sp.res.spec.units[0].setpoints[0]), p1 = await pct(t);
      t.check('寫入 85、來源 user', r.value === 85 && r.source === 'user'); t.check('題目結案:未回答 8 / 9', (await t.text('#spqn')) === '未回答 8 / 9'); t.check('完整度上升', parseFloat(p1) > parseFloat(p0));
      await t.shot('02_3_edit', { scroll: '#spview', marks: [[cell(0, 'setpoints', 0, 'value'), '直接輸入數值'], [cell(0, 'setpoints', 0, 'source'), '來源自動設為使用者']], caption: '規格表格編輯' });
      await t.pg.fill(cell(0, 'setpoints', 0, 'value'), '85%');
      const bad = await t.pg.evaluate(() => ({ m: document.getElementById('spedst').textContent, v: sp.res.spec.units[0].setpoints[0].value }));
      t.check('85% → 紅框說明,規格不變', bad.m.includes('不是數字') && bad.v === 85);
      t.actual(`完整度 ${p0} → ${p1};LEVEL_HIGH = ${r.value}(來源 ${r.source});輸入「85%」→ ${bad.m.trim().slice(0, 80)}`);
    } },
  { id: 'AT-2.4', title: '點位改名連動,合併單元時列出衝突', ref: '手冊 6.5',
    steps: ['把點位改名為 `estop_healthy`', '新增單元 AlarmLamp,放一個同名但型別不同的點位', '合併兩個單元'],
    expect: ['互鎖條件、安全功能一起改名,沒有新的錯誤', '型別衝突 → 不合併,說明哪個欄位衝突'],
    run: async t => {
      await split(t, 30); await mockDraft(t); await t.pg.click('#spmode_e');
      const old = await t.pg.inputValue(cell(0, 'io', 2, 'name')), out = await t.pg.evaluate(() => sp.res.spec.units[0].io.find(r => r.direction === 'OUT').name), u0 = await t.pg.evaluate(() => sp.res.spec.units[0].name);
      await t.pg.fill(cell(0, 'io', 2, 'name'), 'estop_healthy'); await t.pg.press(cell(0, 'io', 2, 'name'), 'Tab'); await synced(t);
      const r = await t.pg.evaluate(() => { const u = sp.res.spec.units[0]; return { ex: u.interlocks[0].expr, io: u.safety_functions[0].io, err: sp.res.check.errors }; });
      t.check('互鎖條件同步改名', r.ex.includes('estop_healthy')); t.check('安全功能同步改名', r.io.includes('estop_healthy')); t.check('沒有新的錯誤', r.err === 0);
      await t.pg.click('#spaddunit'); await t.until(() => sp.res.spec.units.length === 2); await t.pg.fill(cell(1, '', 0, 'uname'), 'AlarmLamp'); await t.pg.press(cell(1, '', 0, 'uname'), 'Tab');
      await t.pg.click('#spview [data-add="1.io"]'); await t.pg.keyboard.type(out); await t.pg.keyboard.press('Tab'); await t.pg.waitForTimeout(80);
      await t.pg.fill(cell(1, 'io', 0, 'type'), 'INT'); await t.pg.press(cell(1, 'io', 0, 'type'), 'Tab'); await t.pg.selectOption(cell(1, 'io', 0, 'direction'), 'IN'); await synced(t);
      await t.pg.selectOption('#spview select[data-merge="1"]', u0); await t.until(() => /衝突/.test(document.getElementById('spedst').textContent));
      const m = (await t.text('#spedst')).trim(); t.check('列出衝突、不合併', m.includes(out) && await t.pg.evaluate(() => sp.res.spec.units.length === 2));
      t.actual(`${old} → estop_healthy,互鎖變成「${r.ex}」;合併:${m.replace(/\n/g, ' ').slice(0, 170)}`);
      await t.shot('02_4_merge', { scroll: '#spedst', marks: [['#spedst', '合併衝突說明'], [cell(1, 'io', 0, 'type'), '同名點位、型別不同']], caption: '合併單元' });
    } },
  { id: 'AT-2.5', title: '簽核;內容一改變,簽核立即失效', ref: '手冊 6.5',
    steps: ['載入定稿規格(完整度 100 %)', '簽核人填「驗收工程師」→「簽核規格」', '把一個設定值改成別的數字', '按「復原」'],
    expect: ['顯示簽核人、日期與規格雜湊', '改變後立即顯示「簽核已失效」', '復原到簽核時的內容 → 恢復有效'],
    run: async t => {
      await split(t, 30); await spec(t, 'water_tank', 1); await t.pg.fill('#spby', '驗收工程師'); await t.pg.fill('#spdate', '2026-12-23');
      t.check('完整度 100 %', /^100%/.test(await pct(t))); await t.pg.click('#spsignbtn'); await t.until(() => sp.res.check.signoff.state === 'valid');
      const s1 = (await t.text('#spsignst')).trim(); t.check('簽核資訊正確', s1.includes('驗收工程師 於 2026-12-23 簽核'));
      await t.pg.click('#spmode_e'); const v0 = await t.pg.inputValue(cell(0, 'setpoints', 0, 'value')); await t.pg.fill(cell(0, 'setpoints', 0, 'value'), String(+v0 + 1)); await synced(t);
      const s2 = (await t.text('#spsignst')).trim(); t.check('修改後簽核失效', s2.includes('失效') && await t.pg.evaluate(() => sp.res.check.signoff.state === 'stale'));
      await t.shot('02_5_stale', { scroll: '#spsign', marks: [['#spsignst', '內容改變 → 簽核失效']], caption: '簽核' });
      await t.pg.click('#spundo'); await t.until(() => sp.res.check.signoff.state === 'valid'); t.check('復原後簽核恢復有效', true);
      t.actual(`${s1} → 改成 ${+v0 + 1} 後:${s2.replace(/\s+/g, ' ').slice(0, 100)} → 復原後有效`);
    } },
  { id: 'AT-2.6', title: '用規格產生單一程式:點位、需求、情境一次帶入,檔頭附極性與簽核', ref: '手冊 6.5',
    steps: ['載入「水塔供水」規格並簽核', '按「產生此單元」(離線示範 provider:mock)'],
    expect: ['「產生」頁顯示使用中的規格', '程式常數等於規格數值,檔頭附接線極性、安全責任與簽核', '產生後核對與規格一致'],
    run: async t => {
      await split(t, 38); await t.tab('set'); await t.pg.selectOption('#prov', 'mock'); await spec(t, 'water_tank', 1); await t.pg.fill('#spby', '驗收工程師'); await t.pg.fill('#spdate', '2026-12-23'); await t.pg.click('#spsignbtn'); await t.until(() => sp.res.check.signoff.state === 'valid');
      await t.pg.click('#spgenu button[data-g=gen]'); await genDone(t);
      const c = await t.pg.inputValue('#code'), u = await t.pg.evaluate(() => sp.res.spec.units[0]);
      t.check('使用控制規格已勾選', await t.pg.isChecked('#usespec')); t.check('檔頭附簽核', c.includes('驗收工程師 2026-12-23 簽核')); t.check('檔頭附接線極性', /NC 接點,TRUE = /.test(c));
      const ok = u.setpoints.every(s => new RegExp(`${s.name} : \\w+ := ${s.value}\\b`).test(c)); t.check(`${u.setpoints.length} 個設定值常數與規格相同`, ok);
      t.actual(`mock provider(離線示範,不是真實 LLM);${(await t.text('#genst')).trim()};${(await t.text('#usespecst')).trim()};常數 ${u.setpoints.map(s => s.name + ' = ' + s.value).join('、')}`);
      await t.shot('02_6_generated', { scroll: '#spuse', marks: [['#spuse', '使用中的規格'], ['#genasm', '現場極性與安全責任變成檢核清單'], ['#editor', '檔頭附規格的極性與簽核']], caption: '用規格產生' });
    } },
  { id: 'AT-2.7', title: '依單元建立多 POU 工作區:每個單元一個 FB,主程式自動接線', ref: '手冊 16.3',
    steps: ['載入地熱輔機定稿規格(4 單元、已簽核)', '按「依單元建立多 POU 工作區」'],
    expect: ['4 個 FUNCTION_BLOCK(由 LLM 依規格產生)+ 主程式(由規格自動產生)', '主程式把單元間的訊號接好'],
    run: async t => {
      await split(t, 30); await spec(t, 'geothermal', 4); await t.pg.click('#spwsbtn'); await t.until(() => ws.pous.length === 5 && document.getElementById('tab_gen').classList.contains('on'));
      const w = await t.pg.evaluate(() => ws.pous.map(p => [p.name, p.kind, p.src])), main = await t.pg.evaluate(() => ws.pous[4].code);
      t.check('4 個 FB 由 LLM 產生', w.slice(0, 4).every(x => x[1] === 'fb' && x[2] === 'llm')); t.check('主程式是產生好的程式碼', w[4][1] === 'program' && w[4][2] === 'code');
      const wires = [...main.matchAll(/(\w+) := (\w+)/g)].length; t.check('主程式宣告 4 個實例並接線', (main.match(/: FB_\w+;/g) || []).length === 4 && wires > 20);
      t.actual(`${w.map(x => x[0]).join('、')};主程式 ${main.split('\n').length} 列、${wires} 條輸入接線`);
      await t.pg.click('#wstabs button[data-i="4"]'); await t.shot('02_7_workspace', { scroll: '#wsbox', marks: [['#wstabs', '4 個 FB + 主程式'], ['#wscode', '自動產生的接線主程式']], caption: '依單元建立的工作區' });
    } },
  { id: 'AT-2.8', title: '程式與規格一致檢查:常數改錯、急停極性寫反都抓得到', ref: '手冊 6.4、16.4',
    steps: ['載入地熱輔機定稿規格,編輯器放參考程式', '「檢查編輯器程式」→ 一致', '把高高液位設定值改成 95 再檢查', '指令列:急停極性寫反的程式跑規格的互鎖與情境'],
    expect: ['參考程式符合規格', '指出哪個常數與規格不同', '急停寫反 → 情境不通過'],
    run: async t => {
      await split(t, 36); await spec(t, 'water_tank', 1); const src = t.read('examples/spec/water_tank.st'); await code(t, src);
      await t.pg.click('#spgenu button[data-g=chk]'); await t.pg.waitForSelector('#spchkres'); const a = (await t.text('#spchkres')).trim(); t.check('參考程式一致', a.includes('✔'));
      const s = await t.pg.evaluate(() => sp.res.spec.units[0].setpoints[2]); await code(t, src.replace(new RegExp(`(${s.name} : \\w+ := )${s.value}`), '$1' + (s.value + 10)));
      await t.pg.click('#spgenu button[data-g=chk]'); await t.until(() => /不一致/.test(document.getElementById('spchkres').textContent)); const b = (await t.text('#spgenout')).trim(); t.check(`指出 ${s.name} 與規格不同`, b.includes(s.name) && b.includes(String(s.value + 10)));
      await t.pg.evaluate(() => document.getElementById('spgen').scrollIntoView({ block: 'end' })); await t.pg.click('#spgenout button.iss'); await t.shot('02_8_mismatch', { marks: [['#spgenout', '與規格不同的常數'], ['#editor', '點一下跳到該行']], caption: '程式與規格不一致' });
      const bad = write(t, 'estop_reversed.st', t.read('examples/geothermal/geothermal.st').replace(/NOT EStopOK/g, 'EStopOK')); 
      const r = t.cli(['test', bad, 'examples/geothermal/geothermal.scenario.json', '--spec', 'examples/geothermal/03_final.spec.json'], { ok: false, lines: 8 }); t.check('急停極性寫反 → 情境不通過', r.code === 1);
      t.actual(`參考程式:${a.replace(/\s+/g, ' ').slice(0, 60)};改錯後:${b.replace(/\s+/g, ' ').slice(0, 150)};急停寫反:exit ${r.code}`);
    } },
  { id: 'AT-2.9', title: '指令列走完規格流程:草稿 → 回答 → 檢查 → 簽核 → 點位表 → 情境', ref: '手冊 6.4',
    steps: ['`spec refine` 帶入回答', '`spec check` 檢查定稿', '`spec sign` 簽核、`spec tags` 匯出點位表、`spec scenario` 產生情境骨架'],
    expect: ['每一步都有檔案輸出', '定稿完整度 100 %、0 錯誤', '點位表可再被 `plc-st tags` 讀取'],
    run: async t => {
      const f = n => path.join(t.tmp, n);
      t.cli(['spec', 'refine', 'examples/geothermal/01_draft.spec.json', '--answers', 'examples/geothermal/02_answers.txt', '-o', f('refined.json')], { lines: 6 });
      const c = t.cli(['spec', 'check', 'examples/geothermal/03_final.spec.json'], { lines: 8 }); t.check('定稿 100 %', c.out.includes('100.0%'));
      t.cli(['spec', 'sign', 'examples/spec/water_tank.spec.json', '--by', '驗收工程師', '--date', '2026-12-23', '-o', f('signed.json')], { lines: 4 }); t.check('簽核寫入檔案', JSON.parse(fs.readFileSync(f('signed.json'), 'utf8')).signoff.by === '驗收工程師');
      t.cli(['spec', 'tags', 'examples/geothermal/03_final.spec.json', '--unit', 'Separator', '-o', f('sep.csv')], { lines: 3 }); const v = t.cli(['tags', f('sep.csv')], { lines: 10 }); t.check('點位表 → VAR 宣告', /VAR/.test(v.out) && /%IW112/.test(v.out));
      t.cli(['spec', 'scenario', 'examples/geothermal/03_final.spec.json', '--unit', 'Separator', '-o', f('scn.json')], { show: false }); const s = JSON.parse(fs.readFileSync(f('scn.json'), 'utf8')); t.check('情境骨架附互鎖不變式', s.invariants.length > 0);
      t.actual(`${c.out.split('\n').find(l => l.includes('完整度')).trim()};情境骨架 ${s.steps.length} 步、${s.invariants.length} 條不變式`);
    } },
  { id: 'AT-2.10', title: '「JSON 編輯」改了還沒套用就簽核:先擋下,修改不會消失', ref: '手冊 6.5',
    steps: ['載入水塔範例,展開「JSON 編輯」把啟動液位 300 改成 310', '直接按「簽核規格」', '套用 JSON 後再簽核'], expect: ['第一次簽核被擋下並說明', '套用後簽核的是 310'],
    run: async t => {
      await split(t, 34); await spec(t, 'water_tank', 1); await t.pg.fill('#spby', '驗收工程師'); await t.pg.evaluate(() => { document.querySelector('.spjsonbox').open = true; }); const j = await t.pg.inputValue('#spjson'); await t.pg.fill('#spjson', j.replace('"value": 300', '"value": 310'));
      const before = await t.pg.evaluate(() => sp.res.hash); await t.pg.click('#spsignbtn'); await t.pg.waitForTimeout(400); t.check('沒有簽到舊內容', await t.pg.evaluate(h => sp.res.hash === h && !(sp.res.spec.signoff && sp.res.spec.signoff.by === '驗收工程師'), before)); t.check('修改還在', (await t.pg.inputValue('#spjson')).includes('310'));
      const m = await require('./_h.js').toasts(t); t.check('說明要先套用', m.includes('還沒有套用')); await t.pg.evaluate(() => { const j = document.getElementById('spjson'); j.scrollTop = j.scrollHeight * j.value.indexOf('"value": 310') / j.value.length - 80; }); await t.shot('02_10_json_dirty', { scroll: '#spjson', marks: [['#spjson', '改了還沒套用'], ['.spjsonbox .spbar', '先套用或放棄修改']], caption: 'JSON 未套用' });
      await t.pg.click('text=套用 JSON'); await t.until(() => sp.chk === sp.rev); await t.pg.waitForTimeout(300); await t.pg.click('#spsignbtn'); await t.until(() => sp.res.check.signoff.state === 'valid'); const v = await t.pg.evaluate(() => sp.res.spec.units[0].setpoints[0].value); t.check('簽核的是 310', v === 310); t.actual(m.slice(0, 120));
    } },
  { id: 'AT-2.11', title: '極性檢查:正確的警示燈與故障狀態不誤報,停止極性寫反會報', ref: '手冊 6.4',
    steps: ['以水塔規格檢查「急停時亮燈、急停恢復才離開故障狀態」的正確程式', '把停止條件寫反再檢查'], expect: ['正確程式 0 個極性錯誤', '寫反時指出哪個輸入、該怎麼寫'],
    run: async t => {
      const w = (n, d) => { const f = path.join(t.tmp, n); fs.writeFileSync(f, d); return f; }; const io = (name, direction, contact, safety) => ({ name, type: 'BOOL', direction, ...(contact ? { contact, active: contact === 'NC' ? '未按下' : '按下', safety } : {}) });
      const s = w('m.spec.json', JSON.stringify({ units: [{ name: 'M', io: [io('start', 'IN', 'NO', 'none'), io('stop', 'IN', 'NO', 'none'), io('estop_ok', 'IN', 'NC', 'hardwired'), io('motor', 'OUT'), io('lamp', 'OUT')] }] }));
      const p = b => `PROGRAM M\nVAR_INPUT start, stop, estop_ok : BOOL; END_VAR\nVAR_OUTPUT motor, lamp : BOOL; END_VAR\nVAR st : INT; END_VAR\n${b}\nEND_PROGRAM\n`;
      const good = w('good.st', p('IF NOT estop_ok THEN st := 99; ELSIF stop THEN st := 0; END_IF;\nCASE st OF\n  0: IF start THEN st := 10; END_IF;\n  10: ;\n  99: IF estop_ok THEN st := 0; END_IF;\nEND_CASE;\nmotor := st = 10;\nIF estop_ok THEN lamp := FALSE; ELSE lamp := TRUE; END_IF;')), bad = w('bad.st', p('motor := (start OR motor) AND NOT (NOT stop OR estop_ok);\nlamp := NOT estop_ok;'));
      const g = t.cli(['check', good, '--spec', s], { lines: 4 }), b = t.cli(['check', bad, '--spec', s], { ok: null, lines: 4 }); t.check('正確程式 0 錯誤', g.code === 0 && !g.out.includes('極性')); t.check('寫反:stop 與 estop_ok 都報', b.code === 1 && (b.out.match(/極性/g) || []).length === 2); t.actual(b.out.split('\n').find(l => l.includes('極性')).slice(0, 170));
    } },
] };
