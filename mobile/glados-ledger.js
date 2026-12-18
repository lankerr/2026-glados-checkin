// Local scheduled task for Surge / Quantumult X. No account or network by default.
// See docs/mobile-ledger.md. Keep personal settings out of this file.
(function () {
  'use strict';
  const qx = typeof $task !== 'undefined' && typeof $notify === 'function';
  const failed = '流水读取失败，请到官网核对。';
  let finished = false;

  function finish(text) {
    if (finished) return;
    finished = true;
    try {
      if (qx) $notify('GLaDOS', '', text);
      else $notification.post('GLaDOS', '', text);
    } finally {
      $done();
    }
  }

  function read(key) {
    const name = 'glados.ledger.' + key;
    return qx ? $prefs.valueForKey(name) : $persistentStore.read(name);
  }

  function number(value) {
    if (typeof value !== 'number' &&
        !(typeof value === 'string' && /^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(value.trim()))) return null;
    return Number.isFinite(Number(value)) ? Number(value) : null;
  }

  function verdict(data, now) {
    if (!data || ![undefined, 0, '0'].includes(data.code) || number(data.points) === null) return failed;
    const entries = Array.isArray(data.history) ? data.history : data.list;
    const day = ms => Math.floor((ms + 8 * 3600000) / 86400000);
    let credited = false;
    for (const entry of Array.isArray(entries) ? entries.slice(0, 10) : []) {
      if (!entry || typeof entry.business !== 'string' ||
          !['checkin', 'system:checkin', 'check-in', 'check_in'].includes(entry.business.trim().toLowerCase())) continue;
      const time = number(entry.time);
      if (time === null) continue;
      const at = time < 1e11 ? time * 1000 : time;
      if (at > now || day(at) !== day(now)) continue;
      const change = number(entry.change);
      if (change < 0) return '今日签到流水有扣分，请暂停重复提交并到官网核对。';
      if (change > 0) credited = true;
    }
    return credited ? '官网今日已有签到入账。' : '今日签到待确认，请核对官网完整流水。';
  }

  function result(status, body) {
    if (finished) return;
    if (status === 401 || status === 403) return finish('访问受限，请在官网检查登录或验证提示。');
    if (status !== 200) return finish(failed);
    try {
      finish(verdict(JSON.parse(body), Date.now()));
    } catch (_) {
      finish(failed);
    }
  }

  try {
    if (read('enabled') !== '1') return finish('请到 GLaDOS 官网核对今日签到。仅本机提醒，未查询账号。');
    const cookie = read('cookie');
    const ua = read('ua');
    if (![cookie, ua].every(v => typeof v === 'string' && v.trim() && !/[\r\n]/.test(v))) {
      return finish('本机查账配置不完整，未发送请求。');
    }
    const url = 'https://glados.cloud/api/user/points';
    const headers = {Cookie: cookie.trim(), 'User-Agent': ua.trim(), Accept: 'application/json'};
    if (qx) {
      setTimeout(() => finish(failed), 8000);
      $task.fetch({url, method: 'GET', headers, opts: {redirection: false, 'auto-cookie': false}})
        .then(r => result(r.statusCode, r.body), () => finish(failed));
    } else {
      $httpClient.get({url, headers, timeout: 8, 'auto-redirect': false, 'auto-cookie': false},
        (error, response, body) => error || !response ? finish(failed) : result(response.status, body));
    }
  } catch (_) {
    finish(failed);
  }
})();
