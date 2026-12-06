// Only this self-contained function is injected into the selected site's top frame.
async function readOfficialIndex(origin) {
  if (location.origin !== origin || !['/console/network','/console/checkin'].includes(location.pathname.replace(/\/$/, ''))) return { error: 'indexTab' };
  try {
    const r = await fetch(origin + '/api/user/network-insight', {
      credentials: 'same-origin', redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(7000)
    });
    if (r.status === 401 || r.status === 403) return { error: 'access' };
    if (!r.ok) return { error: 'unavailable' };
    const payload = await r.json();
    if ([-2,'-2',1,'1'].includes(payload?.code)) return { error: 'login' };
    if (![0,'0'].includes(payload?.code) || payload.data?.ready !== true) return { error: 'indexMissing' };
    const { current, updatedAt } = payload.data;
    if (!Number.isFinite(current?.score) || current.score < 0 || !Number.isFinite(updatedAt) ||
        updatedAt > Date.now() || updatedAt < Date.now() - 86400000) return { error: 'indexMissing' };
    return { score: current.score, updatedAt };
  } catch { return { error: 'unavailable' }; }
}

function indexNotice(settings, reading, now) {
  const today = Ledger.day(now);
  if (!settings.enabled || settings.sent === today || settings.confirmed === today) return null;
  if (!reading.error && Number.isFinite(reading.score) && reading.score < settings.threshold) return 'indexReached';
  if (now >= Date.parse(today + 'T21:00:00+08:00')) return 'indexDeadline';
  return null;
}
