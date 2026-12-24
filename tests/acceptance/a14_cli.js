// 第 14 章 指令列與題庫(手冊 13、14)
const fs = require('fs');
const { write, csvTags } = require('./_h.js');
module.exports = { area: '指令列與實務題庫', order: 14, cases: [
  { id: 'AT-14.1', title: '從需求到匯出:一條龍指令列流程', ref: '手冊 13',
    steps: ['`tags` 轉 VAR', '`generate`(mock)', '`check` → `test` → `export`'], expect: ['每一步 exit 0,最後得到 SCL'],
    run: async t => {
      const c = write(t, 'p.csv', 'name,type,direction,init,comment\nstart,BOOL,IN,,啟動\nstop,BOOL,IN,,停止\nmotor,BOOL,OUT,,馬達\n'), s = write(t, 's.json', JSON.stringify({ steps: [{ name: '啟動', set: { start: true }, cycles: 2, expect: { motor: true } }, { name: '停止', set: { start: false, stop: true }, cycles: 1, expect: { motor: false } }] }));
      t.cli(['generate', '按 start 啟動 motor 並自保持,按 stop 停止', '--tags', c, '--provider', 'mock', '--scenario', s, '-o', t.tmp + '/m.st'], { lines: 4 }); t.cli(['check', t.tmp + '/m.st'], { lines: 3 }); const r = t.cli(['test', t.tmp + '/m.st', s], { lines: 4 }); t.cli(['export', t.tmp + '/m.st', '--format', 'scl', '-o', t.tmp + '/m.scl'], { lines: 3 }); t.check('情境通過', r.out.includes('PASS')); t.check('SCL 有內容', fs.readFileSync(t.tmp + '/m.scl', 'utf8').includes('ORGANIZATION_BLOCK')); t.actual('generate(mock,離線示範)→ check → test PASS → export SCL,全部 exit 0');
    } },
  { id: 'AT-14.2', title: '`run`:輸入事件與週期記錄', ref: '手冊 13', steps: ['執行 60 週期,指定輸入事件並輸出 CSV'], expect: ['CSV 每列一個週期,數值正確;型別不符的值被拒絕'],
    run: async t => { t.cli(['run', 'examples/motor.st', '--cycles', '60', '--at', '2:start=TRUE', '--at', '40:start=FALSE', '--trace', t.tmp + '/r.csv'], { lines: 4 }); const l = fs.readFileSync(t.tmp + '/r.csv', 'utf8').trim().split('\n'); t.check('61 列(含表頭)', l.length === 61); const k = l[0].split(',').indexOf('motor'); t.check('第 3 週期 motor = True', l[3].split(',')[k] === 'True' && l[2].split(',')[k] === 'False'); const e = t.cli(['run', 'examples/motor.st', '--cycles', '1', '--set', 'start=on'], { ok: false, lines: 3 }); t.check('start=on 被拒絕並說明', e.out.includes("cannot set it to 'on'")); t.actual(`${l[0]};第 3 週期 ${l[3]};${e.out.trim()}`); } },
  { id: 'AT-14.3', title: '實務工控題庫 30 題:參考解全部通過', ref: '手冊 14', steps: ['`plc-st bench`'], expect: ['30 / 30 通過(點位一致、檢查、情境含逐週期互鎖、≥ 3 種廠牌匯出)'],
    run: async t => { const r = t.cli(['bench'], { lines: 8 }); t.check('30 題通過、失敗 0', r.out.includes('30 題;通過 30,失敗 0')); t.actual(r.out.trim().split('\n').pop()); } },
  { id: 'AT-14.4', title: '評測工具流程(mock)與現場假設清單', ref: '手冊 13、14', steps: ['`plc-st eval --provider mock` 跑一題', '`plc-st assumptions` 列出現場假設'], expect: ['產生報告檔(mock 只驗證流程,不算評測結果)', '列出 6 項假設與行號'],
    run: async t => { const r = t.cli(['eval', '--provider', 'mock', '--model', 'demo', '--cases', 'TC-01', '--out', t.tmp + '/e.md'], { ok: null, lines: 6 }); t.check('報告檔已產生', fs.existsSync(t.tmp + '/e.md')); const a = t.cli(['assumptions', 'examples/sop_conveyor.st'], { lines: 9 }); t.check('6 項假設', /6/.test(a.out)); t.actual(`eval 流程完成(mock provider 只驗證流程);${a.out.trim().split('\n')[0]}`); } },
  { id: 'AT-14.5', title: '錯誤輸入:說明清楚、exit 1,沒有 Python 錯誤堆疊', ref: '手冊 17', steps: ['不存在的檔案、壞掉的 JSON、資料夾當檔案、二進位檔、未知 Profile'], expect: ['都以 error: 開頭說明,沒有 Traceback'],
    run: async t => {
      const j = write(t, 'bad.json', '{"steps": ['), b = write(t, 'pic.csv', Buffer.from([0x89, 0x50, 0x4e, 0x47, 0, 0, 0])), out = []; for (const a of [['check', 'no_such_file.st'], ['test', 'examples/motor.st', j], ['check', 'examples'], ['tags', b], ['check', 'examples/motor.st', '--profile', 'abb'], ['hw', 'check', j], ['spec', 'check', j]]) { const r = t.cli(a, { ok: false, lines: 3 }); t.check(a.slice(0, 2).join(' '), !r.out.includes('Traceback') && /error|錯誤|找不到|invalid/i.test(r.out)); out.push(r.out.trim().split('\n').pop().slice(0, 70)); } t.actual(out.join(' / '));
    } },
] };
