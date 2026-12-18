const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { parse, day, nextReminder } = require('../core.js');
const now = Date.parse('2026-11-18T16:00:00Z');
const row = (business, change = 2, time = now) => ({ business, change, time });
function read(history) { return parse({ points: '10.50', history }, now); }
test('UTC+8 midnight is independent of host timezone', () => {
  assert.equal(day(now - 1), '2026-11-18');
  assert.equal(day(now), '2026-11-19');
  assert.equal(read([row('checkin', 4, now - 1)]).confirmed, false);
});
test('only a positive, explicitly labelled check-in dated today confirms a credit', () => {
  for (const entry of [row('refund'),row('compensation'),row('system:compensation'),row('promotion'),row('checkin refund'),row(''),row('checkin',0),row('checkin',-2), row('checkin', 2, now + 5000)]) {
    assert.equal(read([entry]).confirmed, false);
  }
  assert.equal(read([row('CHECK-IN', '0.5', now / 1000)]).confirmed, true);
  assert.equal(read([row('system:checkin', 11)]).confirmed, true);
});
test('check-in debits take priority regardless of order and do not include other transactions', () => {
  const debit = row(' CHECK_IN ', '-0.5');
  const credit = row('system:checkin', 9);
  for (const entries of [[debit], [debit, credit], [credit, debit]]) {
    const result = read(entries);
    assert.equal(result.debited, true);
    assert.equal(result.confirmed, false);
  }
  for (const other of [row('exchange', -500), row('refund', -1), row('checkin', -1, now - 1),
    row('checkin', -1, now + 1), row('checkin', '-0'), row('check-in', 'invalid')]) {
    assert.equal(read([other, credit]).debited, false);
    assert.equal(read([other, credit]).confirmed, true);
  }
});
test('retain evidence beyond the ten displayed entries; skip malformed amounts and times', () => {
  const entries = Array.from({ length: 12 }, () => row('promotion'));
  const result = read([null, row('checkin',''), row('checkin',3,'!'), ...entries, row('checkin')]);
  assert.equal(result.confirmed, true);
  assert.equal(result.rows.length, 10);
  assert.equal(result.points, 10.5);
});
test('unreadable server balances and application errors cannot look successful', () => {
  for (const value of [null,'',[],true,Infinity]) assert.equal(parse({ points:value },now), null);
  assert.equal(parse({ code:1, points:50 },now), null);
  assert.equal(parse({ points:0 },now).historyAvailable, false);
  assert.equal(parse({ points:0, list:[] },now).historyAvailable, true);
});
test('explicit string zero matches numeric success; other falsy or malformed codes fail', () => {
  for (const code of [0, '0']) assert.equal(parse({ points: 7, code }, now).points, 7);
  for (const code of [false, null, '', '00', ' 0', '403']) assert.equal(parse({ points: 7, code }, now), null);
});
test('the injected reader verifies identity on both sides of a string-coded ledger read', async () => {
  const source = fs.readFileSync(require.resolve('../reader.js'), 'utf8');
  const origin = 'https://example.invalid';
  const identity = code => ({ code, data: { email: 'test@example.invalid' } });
  async function run(replies) {
    const paths = [];
    const context = {
      URL, AbortSignal, location: { origin, pathname: '/console/checkin' },
      fetch: async url => {
        paths.push(new URL(url).pathname);
        return { status: 200, ok: true, json: async () => replies.shift() };
      },
    };
    const read = vm.runInNewContext(source + '\nreadOfficialLedger', context);
    return { result: await read(origin), paths };
  }
  const points = { points: 7, code: '0', history: [row('checkin')] };
  const { result, paths } = await run([identity('0'), points, identity(0)]);
  assert.deepEqual(paths, ['/api/user/status', '/api/user/points', '/api/user/status']);
  assert.equal(parse(result.ledger, now).confirmed, true);
  assert.equal((await run([identity(false)])).result.error, 'identity');
  assert.equal((await run([identity('403')])).result.error, 'login');
  assert.equal((await run([identity(-2)])).result.error, 'login');
  assert.equal((await run([identity(0), {code:'-2'}])).result.error, 'login');
  assert.equal((await run([identity(0), points, identity('1')])).result.error, 'login');
  const changed = { code: '0', data: { email: 'other@example.invalid' } };
  assert.equal((await run([identity('0'), points, changed])).result.error, 'switched');
});
test('one-shot reminders target the next Beijing 09:30, including after sleep', () => {
  const slot = Date.parse('2026-11-18T01:30:00Z');
  assert.equal(nextReminder(slot - 1), slot);
  assert.equal(nextReminder(slot), slot + 86400000);
  assert.equal(nextReminder(slot + 6 * 3600000), slot + 86400000);
});
// Exercise the same isolated-world reader and alarm decision loaded by both manifests.
const indexSource = fs.readFileSync(require.resolve('../index-watch.js'), 'utf8');
test('index uses strict threshold, one daily notification and Beijing 21:00 fallback', () => {
  const decide = vm.runInNewContext(indexSource + ';indexNotice', { Ledger:{day} });
  const prefs = {enabled:true, threshold:80};
  const cutoff = Date.parse('2026-12-06T21:00:00+08:00');
  assert.equal(decide(prefs,{score:80},cutoff-1),null);
  assert.equal(decide(prefs,{score:0},cutoff-1),'indexReached');
  assert.equal(decide(prefs,{error:'login'},cutoff),'indexDeadline');
  for (const extra of [{enabled:false},{sent:day(cutoff)},{confirmed:day(cutoff)}])
    assert.equal(decide({...prefs,...extra},{score:50},cutoff),null);
  assert.equal(decide({...prefs,sent:day(cutoff)},{score:72},cutoff+86400000),'indexReached');
});
test('index reader accepts only ready, fresh site data and a same-origin GET', async () => {
  const origin='https://glados.cloud';
  const current={score:0};
  const sample={ready:true,current,updatedAt:Date.now()-1000};
  async function read(data, code=0, status=200) {
    const reader=vm.runInNewContext(indexSource + ';readOfficialIndex', {
      location:{origin,pathname:'/console/network'},AbortSignal,fetch:async (url,opts) => {
        assert.equal(url,origin+'/api/user/network-insight');
        assert.equal(opts.method || 'GET','GET');
        assert.equal(opts.credentials,'same-origin');
        assert.equal(opts.redirect,'error');
        return {ok:status===200,status,json:async()=>({code,data})};
      }
    });
    return reader(origin);
  }
  assert.equal((await read(sample,'0')).score,0);
  assert.equal((await read(sample,-2)).error,'login');
  assert.equal((await read(sample,0,403)).error,'access');
  for (const patch of [{ready:false},{current:null},{current:{score:null}},{updatedAt:Date.now()-86401000}])
    assert.equal((await read({...sample,...patch})).error,'indexMissing');
});
