// 进度云同步（可选）：服务器提供 /api/sync 时启用，纯静态托管时自动隐藏。
//
// 不需要账号：每份进度有一个随机「同步码」，在另一台设备输入同步码（或打开同步链接）即可关联。
// 两台设备都改过时按键做三方合并（以上次同步的版本为基准）：
// 只有一边改过的键用改过的值；两边都改过同一个键时，以后同步的那一边为准。
window.Sync = (() => {
  const STORE_KEY = 'gta6plat';
  const CODE_KEY = 'gta6sync_code';   // 同步码
  const BASE_KEY = 'gta6sync_base';   // { rev, data }：上次与服务器一致的版本，三方合并的基准
  const API = 'api/sync';             // 相对路径：反向代理到子目录也能用
  const ALPHABET = '23456789abcdefghjkmnpqrstuvwxyz'; // 去掉了 0/1/i/l/o 这些容易看错的字符

  let available = false, code = null, base = { rev: 0, data: {} };
  let getState = () => ({}), applyRemote = () => {}, onStatus = () => {};
  let pushTimer = 0, busy = null, dirty = false, lastOk = 0, lastErr = '';

  try { code = localStorage.getItem(CODE_KEY) || null; } catch (e) {}
  try { const b = JSON.parse(localStorage.getItem(BASE_KEY) || 'null'); if (b && typeof b.rev === 'number' && b.data) base = b; } catch (e) {}

  const clone = o => JSON.parse(JSON.stringify(o || {}));
  // Key order differs between devices after a merge, so compare with sorted keys
  const canon = v => Array.isArray(v) ? '[' + v.map(canon).join(',') + ']'
    : v && typeof v === 'object' ? '{' + Object.keys(v).filter(k => v[k] !== undefined).sort().map(k => JSON.stringify(k) + ':' + canon(v[k])).join(',') + '}'
    : JSON.stringify(v === undefined ? null : v);
  const same = (a, b) => canon(a) === canon(b);
  const normCode = s => String(s || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  const fmtCode = c => (c || '').replace(/(.{4})(?=.)/g, '$1-');
  const newCode = () => {
    const a = new Uint8Array(16); crypto.getRandomValues(a);
    return [...a].map(x => ALPHABET[x % ALPHABET.length]).join('');
  };
  const saveBase = () => { try { localStorage.setItem(BASE_KEY, JSON.stringify(base)); } catch (e) {} };
  const setStatus = (err) => { lastErr = err || ''; if (!err) lastOk = Date.now(); onStatus(); };

  // Three-way merge of two flat progress objects against their common ancestor
  function merge3(b, local, remote) {
    const out = {};
    const isObj = o => !!o && typeof o === 'object' && !Array.isArray(o);
    for (const k of new Set([...Object.keys(local), ...Object.keys(remote)])) {
      // nested maps (e.g. per-point access overrides) merge key by key too
      const v = isObj(local[k]) && isObj(remote[k]) ? merge3(isObj(b[k]) ? b[k] : {}, local[k], remote[k])
        : same(local[k], b[k]) ? remote[k] : local[k];
      if (v !== undefined) out[k] = v;
    }
    return out;
  }
  // First link of a device to an existing code: no common ancestor.
  // Collected points are kept from both sides; settings come from the server copy.
  function mergeFirst(local, remote) {
    const out = { ...local, ...remote };
    for (const k of Object.keys(local)) if (k[0] !== '_' && (local[k] === 1 || remote[k] === 1)) out[k] = 1;
    return out;
  }

  async function req(method, body, timeout = 8000, keepalive = false) {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), timeout);
    try {
      const r = await fetch(`${API}/${code}`, {
        method, signal: ctl.signal, keepalive, cache: 'no-store',
        headers: body ? { 'Content-Type': 'application/json' } : undefined,
        body: body ? JSON.stringify(body) : undefined
      });
      let j = null; try { j = await r.json(); } catch (e) {}
      return { status: r.status, body: j };
    } finally { clearTimeout(t); }
  }

  // Bring local state and server in line. Returns the merged state (or null when offline / not linked).
  async function syncOnce(local, { first = false, timeout = 8000 } = {}) {
    if (!available || !code) return null;
    if (base.rev === 0) first = true; // never synced with this code on this device
    for (let attempt = 0; attempt < 4; attempt++) {
      const g = await req('GET', null, timeout);
      let remote = { rev: 0, data: {} };
      if (g.status === 200 && g.body) remote = { rev: g.body.rev, data: g.body.data || {} };
      else if (g.status !== 404) throw new Error('HTTP ' + g.status);
      const merged = first && remote.rev > 0 ? mergeFirst(local, remote.data)
        : remote.rev === base.rev ? local : merge3(base.data, local, remote.data);
      if (same(merged, remote.data) && remote.rev > 0) {
        base = { rev: remote.rev, data: clone(merged) }; saveBase();
        return merged;
      }
      const p = await req('PUT', { base: remote.rev, data: merged }, timeout);
      if (p.status === 200 && p.body) {
        base = { rev: p.body.rev, data: clone(merged) }; saveBase();
        return merged;
      }
      if (p.status !== 409) throw new Error('HTTP ' + p.status);
      local = merged; first = false; base = remote; // someone else wrote in between: merge again
    }
    throw new Error('冲突过多，稍后再试');
  }

  // Run one sync for the live page state; only one at a time, coalescing further requests
  function run(opts) {
    if (busy) { dirty = true; return busy; }
    clearTimeout(pushTimer); pushTimer = 0;
    const local = clone(getState());
    busy = syncOnce(local, opts).then(merged => {
      if (merged) {
        setStatus('');
        // Only hand back what the server added; edits made while the request was in flight stay
        const now = getState();
        const next = same(now, local) ? merged : merge3(local, now, merged);
        if (!same(next, now)) applyRemote(next);
        if (!same(next, merged)) dirty = true;
      }
      return merged;
    }).catch(e => { setStatus(e.name === 'AbortError' ? '连接超时' : (e.message || '同步失败')); return null; })
      .finally(() => { busy = null; if (dirty) { dirty = false; schedule(300); } });
    return busy;
  }

  function schedule(ms = 1200) {
    if (!available || !code) return;
    clearTimeout(pushTimer);
    pushTimer = setTimeout(() => { pushTimer = 0; run(); }, ms);
  }

  async function probe(timeout) {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), timeout);
    try {
      const r = await fetch(API, { cache: 'no-store', signal: ctl.signal });
      const j = await r.json();
      available = !!(r.ok && j && j.ok);
    } catch (e) { available = false; }
    finally { clearTimeout(t); }
    return available;
  }

  function readLocal() { try { return JSON.parse(localStorage.getItem(STORE_KEY) || '{}') || {}; } catch (e) { return {}; } }
  function writeLocal(s) { try { localStorage.setItem(STORE_KEY, JSON.stringify(s)); } catch (e) {} }

  // Before the app starts: pull the latest progress into localStorage (short timeout, never blocks for long)
  async function boot(start) {
    let linkCode = null;
    const m = /(?:^#|&)sync=([A-Za-z0-9-]+)/.exec(location.hash);
    if (m) {
      linkCode = normCode(m[1]);
      history.replaceState(null, '', location.pathname + location.search);
    }
    try {
      if (await probe(2500)) {
        let first = false;
        if (linkCode && linkCode !== code && linkCode.length >= 12) {
          if (!code || confirm(`打开的链接带有另一个同步码：${fmtCode(linkCode)}\n\n改用这个同步码吗？两边已收集的点会合并。`)) {
            code = linkCode; first = true;
            base = { rev: 0, data: {} }; saveBase();
            try { localStorage.setItem(CODE_KEY, code); } catch (e) {}
          }
        }
        if (code) {
          const merged = await syncOnce(readLocal(), { first, timeout: 4000 }).catch(e => { setStatus(e.message || '同步失败'); return null; });
          if (merged) { writeLocal(merged); setStatus(''); }
        }
      }
    } catch (e) {}
    start();
    if (available) {
      document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') run(); else flush(); });
      window.addEventListener('online', () => run());
      window.addEventListener('pagehide', flush);
      setInterval(() => { if (document.visibilityState === 'visible') run(); }, 60000);
    }
  }

  // Page going away with unsent changes: fire one last write (keepalive lets it outlive the page)
  function flush() {
    if (!available || !code || !pushTimer) return;
    clearTimeout(pushTimer); pushTimer = 0;
    const s = getState();
    if (same(s, base.data)) return;
    req('PUT', { base: base.rev, data: s }, 5000, true).then(p => {
      if (p.status === 200 && p.body) { base = { rev: p.body.rev, data: clone(s) }; saveBase(); }
    }).catch(() => {});
  }

  return {
    boot,
    attach(opts) { getState = opts.getState; applyRemote = opts.applyRemote; onStatus = opts.onStatus || onStatus; },
    changed() { schedule(); },
    syncNow() { return run(); },
    same,
    get available() { return available; },
    get code() { return code; },
    get display() { return fmtCode(code); },
    get lastOk() { return lastOk; },
    get lastErr() { return lastErr; },
    get busy() { return !!busy; },
    link() { return code ? `${location.origin}${location.pathname}#sync=${fmtCode(code)}` : ''; },
    // Turn sync on with a new code and upload the current progress
    async enable() {
      code = newCode(); base = { rev: 0, data: {} }; saveBase();
      try { localStorage.setItem(CODE_KEY, code); } catch (e) {}
      return run();
    },
    // Link this device to an existing code (progress on both sides is merged)
    async join(input) {
      const c = normCode(input);
      if (c.length < 12) throw new Error('同步码不完整');
      const old = code, oldBase = base;
      code = c; base = { rev: 0, data: {} };
      const g = await req('GET', null).catch(() => ({ status: 0 }));
      if (g.status === 404) { code = old; base = oldBase; throw new Error('服务器上没有这个同步码'); }
      if (g.status !== 200) { code = old; base = oldBase; throw new Error('连接服务器失败'); }
      saveBase();
      try { localStorage.setItem(CODE_KEY, code); } catch (e) {}
      const local = clone(getState());
      const merged = await syncOnce(local, { first: true });
      setStatus('');
      if (!same(merged, getState())) applyRemote(merged);
      return merged;
    },
    // Stop syncing on this device (local progress and the server copy are both kept)
    disable() {
      clearTimeout(pushTimer); pushTimer = 0;
      code = null; base = { rev: 0, data: {} };
      try { localStorage.removeItem(CODE_KEY); localStorage.removeItem(BASE_KEY); } catch (e) {}
      onStatus();
    },
    // Replace progress wholesale (restore from a backup file): upload it as-is, overriding the server copy
    async replaceAll(s) {
      // A queued upload of the old progress would overwrite the restored copy when the page reloads
      if (busy) await busy;
      clearTimeout(pushTimer); pushTimer = 0; dirty = false;
      writeLocal(s);
      if (!available || !code) return;
      base = { rev: base.rev, data: {} }; // force local to win every key
      for (let i = 0; i < 3; i++) {
        const g = await req('GET', null).catch(() => null);
        const rev = g && g.status === 200 && g.body ? g.body.rev : 0;
        const p = await req('PUT', { base: rev, data: s }).catch(() => null);
        if (p && p.status === 200) { base = { rev: p.body.rev, data: clone(s) }; saveBase(); return; }
        if (!p || p.status !== 409) return;
      }
    }
  };
})();
