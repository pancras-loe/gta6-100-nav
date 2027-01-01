// GTA 6 100% 全收集导航 —— 零依赖静态服务器（本机双击使用 / 部署到服务器都可以）
//
// 本机：  node server.js                       → http://127.0.0.1:8765/ 并自动打开浏览器
// 服务器：HOST=0.0.0.0 PORT=8765 node server.js  → 对外提供服务（不会尝试打开浏览器）
//        也可用参数：node server.js --host 0.0.0.0 --port 80 --no-open
//
// 特性：gzip 压缩（文本类文件，首次请求后缓存在内存）、ETag/304 协商缓存、HEAD 请求、
//       只暴露页面需要的文件（tools/、_backup*、隐藏文件、服务器脚本一律 404）。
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
const DENY = [/^tools(\/|$)/i, /^_backup/i, /(^|\/)\./, /^server\.(js|ps1)$/i, /\.(bat|py|md)$/i, /^node_modules(\/|$)/i];

const gzCache = new Map(); // abs path -> { etag, buf }

function openBrowser() {
  if (NO_OPEN) return;
  cp.spawn('rundll32', ['url.dll,FileProtocolHandler', URL_TO_OPEN], { detached: true, stdio: 'ignore' }).unref();
}

function send(res, code, text) {
  res.writeHead(code, { 'Content-Type': 'text/plain; charset=utf-8' });
  res.end(text);
}

const server = http.createServer((req, res) => {
  try {
    if (req.method !== 'GET' && req.method !== 'HEAD') return send(res, 405, '405 Method Not Allowed');
    const rawPath = (req.url || '/').split(/[?#]/)[0];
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
  console.log('====================================================');
  openBrowser();
});
