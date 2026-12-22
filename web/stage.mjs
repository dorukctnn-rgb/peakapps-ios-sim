// Shared headless driver: serves a web export on localhost, opens pages sealed to it, seeds localStorage once.
import { createServer } from 'node:http';
import { existsSync, readFileSync, statSync } from 'node:fs';
import { createRequire } from 'node:module';
import { extname, join, normalize } from 'node:path';

const { chromium } = createRequire(join(process.env.PW_DIR, 'x.js'))('playwright-core');
const MIME = { html: 'text/html', js: 'text/javascript', css: 'text/css', png: 'image/png', jpg: 'image/jpeg', svg: 'image/svg+xml', ttf: 'font/ttf', otf: 'font/otf', json: 'application/json', wasm: 'application/wasm', mp3: 'audio/mpeg', m4a: 'audio/mp4', mp4: 'video/mp4' };

/** dist: web export folder; out: folder for pictures; allow: regex of outside addresses that may load. */
export async function stage(dist, out, allow = '') {
  const host = createServer((req, res) => {
    let p = normalize(join(dist, decodeURIComponent(new URL(req.url, 'http://x').pathname)));
    if (!existsSync(p) || statSync(p).isDirectory()) p = existsSync(p + '.html') ? p + '.html' : join(dist, 'index.html');
    res.writeHead(200, { 'content-type': MIME[extname(p).slice(1)] ?? 'application/octet-stream' }).end(readFileSync(p));
  });
  const port = await new Promise((r) => host.listen(0, '127.0.0.1', () => r(host.address().port)));
  const base = `http://127.0.0.1:${port}`, ok = allow ? new RegExp(allow) : null;
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROME_SHELL, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  async function open(path, { lang, w, h, storage = {} }) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, locale: lang, hasTouch: true, deviceScaleFactor: 2 });
    await ctx.route((u) => !u.href.startsWith(base) && !(ok && ok.test(u.href)), (r) => r.abort());
    await ctx.addInitScript((s) => { if (!sessionStorage.getItem('__seeded')) { for (const [k, v] of Object.entries(s)) localStorage.setItem(k, v); sessionStorage.setItem('__seeded', '1'); } }, storage);
    const page = await ctx.newPage(), errors = [];
    page.on('pageerror', (e) => errors.push(String(e).slice(0, 200)));
    await page.goto(base + path);
    await page.waitForTimeout(6000);
    return { page, errors, shot: (name) => page.screenshot({ path: join(out, `${name}.png`) }), close: () => ctx.close() };
  }
  return { open, done: async () => { await browser.close(); host.close(); } };
}
