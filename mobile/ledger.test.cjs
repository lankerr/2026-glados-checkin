const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const script = fs.readFileSync(require.resolve('./glados-ledger.js'), 'utf8');
const now = Date.parse('2026-11-18T16:00:00Z'); // midnight UTC+8
const account = {enabled:'1', cookie:'synthetic_private_cookie', ua:'synthetic_private_ua'};
const row = (change, business = 'checkin', time = now) => ({business, change, time});

async function run(client, settings, {status = 200, body = '', error = false, timeout = false} = {}) {
  const requests = [], messages = [], reads = [];
  let done = 0, timer;
  const notify = (...args) => messages.push(args.join(' '));
  const read = key => {
    reads.push(key);
    return settings[key.replace(/^glados\.ledger\./, '')];
  };
  const runtime = client === 'Surge' ? {
    $notification:{post:notify}, $persistentStore:{read},
    $httpClient:{get(options, callback) {
      requests.push(options);
      callback(error ? 'private' : null, {status}, body);
    }},
  } : {
    $notify:notify, $prefs:{valueForKey:read}, setTimeout(fn) { timer = fn; },
    $task:{async fetch(options) {
      requests.push(options);
      if (timeout) timer();
      if (error) throw Error('private');
      return {statusCode:status, body};
    }},
  };
  vm.runInNewContext(script, {...runtime, Date:{now:() => now}, $done:() => done++});
  await new Promise(resolve => setImmediate(resolve));
  if (timer) timer();
  assert.equal(done, 1);
  assert.equal(messages.length, 1);
  assert.doesNotMatch(messages[0], /private/);
  return {requests, reads, message:messages[0]};
}

for (const client of ['Surge', 'Quantumult X']) {
  test(client + ' defaults to a local reminder and rejects partial or multiline configuration', async () => {
    const local = await run(client, {});
    assert.deepEqual(local.reads, ['glados.ledger.enabled']);
    assert.match(local.message, /仅本机提醒/);
    assert.equal(local.requests.length, 0);
    for (const config of [{enabled:'1'}, {...account, cookie:' '}, {...account, ua:'bad\r\nprivate'}]) {
      const result = await run(client, config);
      assert.equal(result.requests.length, 0);
      assert.match(result.message, /未发送请求/);
    }
  });
  test(client + ' uses one fixed GET and recognizes credits, debits and pending days', async () => {
    for (const [list, expected] of [
      [[row('0.5', ' SYSTEM:CHECKIN ', now / 1000)], /已有签到入账/],
      [[row(2),row(-1,'check-in')], /有扣分/],
      [[row(-1,'check_in'),row(2)], /有扣分/],
      [[row(-500,'exchange'), row(0), row('bad'), row(8,'checkin',now-1), row(-1,'checkin',now+1)], /待确认/],
      [[...Array(10).fill(null),row(1)], /待确认/],
    ]) {
      const body = JSON.stringify({code:'0', points:'100', list, email:'private'});
      const {requests, message} = await run(client, account, {body});
      assert.match(message, expected);
      assert.equal(requests.length, 1);
      const [req] = requests;
      assert.equal(req.url, 'https://glados.cloud/api/user/points');
      assert.equal(req.headers.Cookie, account.cookie);
      assert.equal(req.headers['User-Agent'], account.ua);
      if (client === 'Surge') assert.equal(req['auto-redirect'], false);
      else {
        assert.equal(req.method, 'GET');
        assert.equal(req.opts.redirection, false);
      }
      assert.equal((req.opts || req)['auto-cookie'], false);
    }
  });
  test(client + ' stops on denial, redirects, invalid data or network errors without leaking details', async () => {
    for (const response of [{status:403}, {status:302}, {error:true}, {body:'<html>private</html>'},
      {body:'{"code":false,"points":1}'}, {body:'{"points":null}'}]) {
      const result = await run(client, account, response);
      assert.equal(result.requests.length, 1);
      assert.match(result.message, /访问受限|读取失败/);
    }
  });
}
test('Quantumult X ignores a late response after timeout', async () => {
  const body = JSON.stringify({points:9, history:[row(2)]});
  const {message} = await run('Quantumult X', account, {body, timeout:true});
  assert.match(message, /读取失败/);
});
