// GTA 6 100% 全收集导航 —— 零依赖静态服务器（本机双击使用 / 部署到服务器都可以）
//
// 本机：  node server.js                       → http://127.0.0.1:8765/ 并自动打开浏览器
// 服务器：HOST=0.0.0.0 PORT=8765 node server.js  → 对外提供服务（不会尝试打开浏览器）
//        也可用参数：node server.js --host 0.0.0.0 --port 80 --no-open
//
// 特性：gzip 压缩（文本类文件，首次请求后缓存在内存）、ETag/304 协商缓存、HEAD 请求、
//       只暴露页面需要的文件（tools/、_backup*、隐藏文件、服务器脚本一律 404）。
//
// 进度云同步：/api/sync/<同步码>，进度按同步码存成 DATA_DIR 下的 JSON 文件（默认 ./data）。
//   DATA_DIR=/data node server.js   指定存放目录；SYNC=0 关闭同步接口（页面会自动隐藏同步按钮）。
const http = require('http');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const cp = require('child_process');

const argv = process.argv.slice(2);
const arg = (name, def) => { const i = argv.indexOf('--' + name); return i >= 0 && argv[i + 1] ? argv[i + 1] : def; };
const PORT = Number(arg('port', process.env.PORT || 8765));
const HOST = arg('host', process.env.HOST || '127.0.0.1');
const IS_LOCAL = HOST === '127.0.0.1' || HOST === 'localhost';
const NO_OPEN = argv.includes('--no-open') || !IS_LOCAL || !!process.env.NO_OPEN;
const ROOT = __dirname;
const ENTRY = 'index.html';
const URL_TO_OPEN = `http://${IS_LOCAL ? '127.0.0.1' : HOST}:${PORT}/`;
const SYNC_ON = !/^(0|off|false|no)$/i.test(process.env.SYNC || '');
const DATA_DIR = path.resolve(ROOT, process.env.DATA_DIR || arg('data', 'data'));
const SYNC_MAX_BYTES = 1 << 20; // one progress document is ~50 KB; refuse anything absurd

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.json': 'application/json; charset=utf-8',
  '.webmanifest': 'application/manifest+json; charset=utf-8',
  '.ico': 'image/x-icon',
  '.txt': 'text/plain; charset=utf-8'
};
const COMPRESSIBLE = new Set(['.html', '.js', '.css', '.json', '.svg', '.webmanifest', '.txt']);
// Never served, even though they live in the folder
const DENY = [/^tools(\/|$)/i, /^_backup/i, /(^|\/)\./, /^server\.(js|ps1)$/i, /\.(bat|py|md)$/i, /^node_modules(\/|$)/i, /^data(\/|$)/i, /^deploy(\/|$)/i];

const gzCache = new Map(); // abs path -> { etag, buf }

function openBrowser() {
  if (NO_OPEN) return;
  cp.spawn('rundll32', ['url.dll,FileProtocolHandler', URL_TO_OPEN], { detached: true, stdio: 'ignore' }).unref();
}

function send(res, code, text) {
  res.writeHead(code, { 'Content-Type': 'text/plain; charset=utf-8' });
  res.end(text);
}

// ==================== progress sync ====================
// GET  /api/sync            -> { ok: true }                       (the page probes this to show the sync button)
// GET  /api/sync/<code>     -> { rev, data, updated } | 404 { rev: 0 }
// PUT  /api/sync/<code>     body { base, data }: saved only if base === current rev
//                           -> 200 { rev, updated } | 409 { rev, data, updated } (client merges and retries)
const CODE_RE = /^[a-z0-9]{12,40}$/;
function sendJson(res, code, obj) {
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' });
  res.end(JSON.stringify(obj));
}
function readDoc(fp) {
  try { return JSON.parse(fs.readFileSync(fp, 'utf8')); } catch (e) { return null; }
}
function handleSync(req, res, sub) {
  if (!sub) return req.method === 'GET' ? sendJson(res, 200, { ok: true }) : sendJson(res, 405, { error: 'method' });
  const code = sub.toLowerCase();
  if (!CODE_RE.test(code)) return sendJson(res, 400, { error: 'bad code' });
  const fp = path.join(DATA_DIR, code + '.json');
  if (req.method === 'GET') {
    const doc = readDoc(fp);
    return doc ? sendJson(res, 200, doc) : sendJson(res, 404, { rev: 0 });
  }
  if (req.method !== 'PUT' && req.method !== 'POST') return sendJson(res, 405, { error: 'method' });
  const chunks = []; let size = 0, tooBig = false;
  req.on('data', c => { size += c.length; if (size > SYNC_MAX_BYTES) tooBig = true; else chunks.push(c); });
  req.on('end', () => {
    if (tooBig) return sendJson(res, 413, { error: 'too large' });
    let body;
    try { body = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch (e) { return sendJson(res, 400, { error: 'bad json' }); }
    if (!body || typeof body.data !== 'object' || body.data === null || Array.isArray(body.data)) return sendJson(res, 400, { error: 'bad data' });
    // Node handles one request at a time here (all fs calls below are synchronous), so check-and-write is atomic
    const cur = readDoc(fp);
    const rev = cur ? cur.rev : 0;
    if (Number(body.base) !== rev) return sendJson(res, 409, cur || { rev: 0, data: {} });
    const doc = { rev: rev + 1, updated: Date.now(), data: body.data };
    try {
      fs.mkdirSync(DATA_DIR, { recursive: true });
      const tmp = fp + '.' + process.pid + '.tmp';
      fs.writeFileSync(tmp, JSON.stringify(doc));
      fs.renameSync(tmp, fp);
    } catch (e) {
      console.error('sync write failed:', e.message);
      return sendJson(res, 500, { error: 'write failed' });
    }
    sendJson(res, 200, { rev: doc.rev, updated: doc.updated });
  });
  req.on('error', () => {});
}

const server = http.createServer((req, res) => {
  try {
    const rawPath = (req.url || '/').split(/[?#]/)[0];
    const api = /^\/api\/sync(?:\/([^/]*))?\/?$/.exec(rawPath);
    if (api && SYNC_ON) return handleSync(req, res, api[1] || '');
    if (rawPath === '/healthz') return send(res, 200, 'ok\n');
    if (req.method !== 'GET' && req.method !== 'HEAD') return send(res, 405, '405 Method Not Allowed');
    let decPath;
    try { decPath = decodeURIComponent(rawPath); } catch (e) { return send(res, 400, '400 Bad Request'); }
    const rel = (decPath === '/' || decPath === '') ? ENTRY : decPath.replace(/^\/+/, '');
    const relNorm = rel.replace(/\\/g, '/');
    const fp = path.resolve(ROOT, rel);
    if ((fp !== ROOT && !fp.startsWith(ROOT + path.sep)) || DENY.some(r => r.test(relNorm))) return send(res, 404, '404 Not Found');
    let st;
    try { st = fs.statSync(fp); } catch (e) { return send(res, 404, '404 Not Found: ' + rel); }
    if (st.isDirectory()) return send(res, 404, '404 Not Found: ' + rel);

    const ext = path.extname(fp).toLowerCase();
    const etag = `"${st.size.toString(16)}-${Math.floor(st.mtimeMs).toString(16)}"`;
    const headers = {
      'Content-Type': MIME[ext] || 'application/octet-stream',
      'Referrer-Policy': 'no-referrer',
      'X-Content-Type-Options': 'nosniff',
      // Filenames are not versioned: let browsers keep a copy but always revalidate (cheap 304)
      'Cache-Control': 'no-cache',
      'ETag': etag,
      'Last-Modified': st.mtime.toUTCString(),
      'Vary': 'Accept-Encoding'
    };
    if (req.headers['if-none-match'] === etag) { res.writeHead(304, headers); return res.end(); }

    const wantsGzip = /\bgzip\b/.test(req.headers['accept-encoding'] || '');
    if (COMPRESSIBLE.has(ext) && wantsGzip && st.size > 1024) {
      let c = gzCache.get(fp);
      if (!c || c.etag !== etag) {
        c = { etag, buf: zlib.gzipSync(fs.readFileSync(fp), { level: 9 }) };
        gzCache.set(fp, c);
      }
      headers['Content-Encoding'] = 'gzip';
      headers['Content-Length'] = c.buf.length;
      res.writeHead(200, headers);
      return res.end(req.method === 'HEAD' ? undefined : c.buf);
    }
    headers['Content-Length'] = st.size;
    res.writeHead(200, headers);
    if (req.method === 'HEAD') return res.end();
    fs.createReadStream(fp).pipe(res);
  } catch (err) {
    send(res, 500, '500 Server Error');
  }
});

server.on('error', err => {
  if (err.code === 'EADDRINUSE') {
    console.log('Server already running at ' + URL_TO_OPEN);
    openBrowser();
    process.exit(0);
  }
  console.error('Server failed:', err);
  process.exit(1);
});

server.listen(PORT, HOST, () => {
  console.log('====================================================');
  console.log('  GTA 6 100% HD Street-Nav Server is READY! (Node)');
  console.log('  URL: ' + URL_TO_OPEN + (IS_LOCAL ? '' : '  (listening on ' + HOST + ')'));
  console.log(IS_LOCAL ? '  Keep this window minimized while playing.' : '  Serving to the network. Press Ctrl+C to stop.');
  console.log('  Progress sync: ' + (SYNC_ON ? 'on, data in ' + DATA_DIR : 'off'));
  console.log('====================================================');
  openBrowser();
});
