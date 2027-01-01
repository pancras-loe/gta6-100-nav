// CI sanity check (no dependencies): node deploy/check.mjs
//  1. every local file index.html references exists
//  2. every .js file and the inline <script> parse
//  3. every script index.html loads is also copied by the Dockerfile
import { readFileSync, existsSync, writeFileSync, mkdtempSync, readdirSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { tmpdir } from 'node:os';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const html = readFileSync(join(root, 'index.html'), 'utf8');
const docker = readFileSync(join(root, 'Dockerfile'), 'utf8');
let bad = 0;
const fail = msg => { console.error('✗ ' + msg); bad++; };

const refs = [...html.matchAll(/(?:src|href)="([^"#?]+)"/g)].map(m => m[1]).filter(u => !/^(https?:|data:|mailto:|\/\/)/.test(u) && !u.includes("${"));
for (const r of new Set(refs)) if (!existsSync(join(root, r))) fail(`index.html references missing file: ${r}`);

const scripts = [...html.matchAll(/<script[^>]*\bsrc="([^"]+)"/g)].map(m => m[1]).filter(u => !/^https?:/.test(u));
for (const s of scripts) if (!docker.includes(s)) fail(`Dockerfile does not COPY ${s}`);
if (!docker.includes('manifest.webmanifest')) fail('Dockerfile does not COPY manifest.webmanifest');

const tmp = mkdtempSync(join(tmpdir(), 'chk-'));
const inline = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
inline.forEach((code, i) => writeFileSync(join(tmp, `inline${i}.js`), code));
const jsFiles = [...readdirSync(root).filter(f => f.endsWith('.js')).map(f => join(root, f)), ...inline.map((_, i) => join(tmp, `inline${i}.js`))];
for (const f of jsFiles) {
  try { execFileSync(process.execPath, ['--check', f], { stdio: 'pipe' }); }
  catch (e) { fail(`syntax error in ${f}\n${e.stderr}`); }
}

console.log(`checked ${new Set(refs).size} references, ${scripts.length} scripts, ${jsFiles.length} js files`);
if (bad) { console.error(`${bad} problem(s)`); process.exit(1); }
console.log('✓ all good');
