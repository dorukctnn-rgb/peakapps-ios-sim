// Runs a list of measurements against one web export of an app.
// usage: node run.mjs <app folder> <evidence folder> <commands.json>
// commands.json: [["pro", path, buyTestID, langs?, priceRegex?, localStorageJson?, allowRegex?],
//                 ["plan", path, langs, testIDs, tag?, localStorageJson?],
//                 ["walk", "KEY=VALUE"..., script inside the app repo, args...]]   ({OUT} in args = evidence folder)
// All details go to files in the evidence folder; stdout carries only counts (public log).
import { spawnSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, openSync, closeSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';

const [app, out, file] = process.argv.slice(2).map((x) => resolve(x));
const dist = join(app, 'dist-web'), jobs = JSON.parse(readFileSync(file, 'utf8')), rows = [];
const SIZES = (process.env.BOY || '375x667,360x740,390x844,430x932,820x1180').split(',').map((x) => x.split('x').map(Number));
mkdirSync(out, { recursive: true });

/** In every size, without scrolling: buy button + price inside the screen and not covered, a way to close, no text cut at the sides. */
const proCheck = ({ buy, price }) => {
  const H = innerHeight, W = innerWidth, re = new RegExp(price);
  const seen = (n) => { const b = n.getBoundingClientRect(); if (b.width < 2 || b.height < 2 || b.top < 0 || b.bottom > H + 0.5 || b.left < -0.5 || b.right > W + 0.5) return false; const e = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return !!e && (n === e || n.contains(e) || e.contains(n)); };
  const b = [...document.querySelectorAll(`[data-testid="${buy}"]`)].pop(), leaf = [...document.querySelectorAll('div,span')].filter((n) => !n.children.length && n.textContent.trim());
  const prices = leaf.filter((n) => re.test(n.textContent) && /[$€£₺¥₩]|US|\d[.,]\d\d/.test(n.textContent));
  const wide = leaf.filter((n) => { const q = n.getBoundingClientRect(); return q.width && (q.left < -1 || q.right > W + 1) && getComputedStyle(n).opacity !== '0'; }).map((n) => n.textContent.slice(0, 30));
  const q = b?.getBoundingClientRect();
  return { buy: !!b && seen(b), y: q ? [Math.round(q.top), Math.round(q.bottom), H] : null, label: b?.textContent.slice(0, 50), nPrice: prices.filter(seen).length, allPrice: prices.length, close: [...document.querySelectorAll('[data-testid*="close"],[data-testid*="later"]')].some(seen), wide };
};

/** Every listed testID fully inside the screen and not covered. */
const planCheck = (ids) => {
  const H = innerHeight, W = innerWidth, out = {};
  for (const id of ids) {
    const b = [...document.querySelectorAll(`[data-testid="${id}"]`)].pop();
    if (!b) { out[id] = 'YOK'; continue; }
    const q = b.getBoundingClientRect();
    const free = [[q.left + q.width / 2, q.top + 3], [q.left + q.width / 2, q.bottom - 3]].every(([x, y]) => { const e = document.elementFromPoint(x, y); return !!e && (b.contains(e) || e.contains(b)); });
    out[id] = q.width > 2 && q.top >= 0 && q.bottom <= H + 0.5 && q.left >= -4 && q.right <= W + 4 && free ? true : [Math.round(q.top), Math.round(q.bottom), H, free];
  }
  return out;
};

async function screens(n, kind, path, langs, storage, allow, judge) {
  const { stage } = await import('./stage.mjs');
  const pre = jobs.length > 1 ? `${n}-` : '', s = await stage(dist, out, allow);
  for (const lang of langs.split(',')) await Promise.all(SIZES.map(async ([w, h]) => {
    const row = { n, kind, name: `${kind} ${lang} ${w}x${h}` };
    let t;
    try {
      t = await s.open(path, { lang, w, h, storage: JSON.parse(storage || '{}') });
      Object.assign(row, await judge(t));
      row.errors = t.errors;
      await t.shot(`${pre}${kind}-${lang.slice(0, 2)}-${w}`);
    } catch (e) { row.ok = false; row.error = String(e).slice(0, 300); }
    await t?.close();
    rows.push(row);
  }));
  await s.done();
}

function walk(n, args) {
  const env = { ...process.env, DIST: dist, E2E_PORT: String(8100 + n) };
  while (/^[A-Z][A-Z0-9_]*=/.test(args[0] ?? '')) { const [k, ...v] = args.shift().split('='); env[k] = v.join('='); }
  const script = args.shift(), abs = resolve(app, script ?? '');
  if (!script || !abs.startsWith(app + '/') || !/\.(mjs|cjs|js)$/.test(script) || !existsSync(abs)) return void rows.push({ n, kind: 'walk', name: `walk ${script}`, ok: false, error: 'no such script in this commit' });
  const start = Date.now(), log = join(out, `${n}-walk.log`), fd = openSync(log, 'w');
  const r = spawnSync(process.execPath, [abs, ...args.map((a) => a.replaceAll('{OUT}', out))], { cwd: app, env, stdio: ['ignore', fd, fd], timeout: Number(process.env.WALK_MIN || 300) * 60_000 });
  closeSync(fd);
  // what the script wrote inside the app folder comes along too
  const skip = /^(node_modules|dist-web|dist|\.git|\.expo|C:)$/;
  const scan = (d) => { for (const e of readdirSync(d, { withFileTypes: true })) {
    const p = join(d, e.name);
    if (e.isSymbolicLink() || (d === app && skip.test(e.name))) continue;
    if (e.isDirectory()) scan(p);
    else if (/\.(png|jpg|json|txt|md|log)$/.test(e.name) && statSync(p).mtimeMs >= start) { const to = join(out, 'agac', relative(app, p)); mkdirSync(dirname(to), { recursive: true }); copyFileSync(p, to); }
  } };
  scan(app);
  rows.push({ n, kind: 'walk', name: `walk ${[script, ...args].join(' ')}`, ok: r.status === 0, exit: r.status ?? r.signal, seconds: Math.round((Date.now() - start) / 1000), tail: readFileSync(log, 'utf8').split('\n').slice(-12).join('\n') });
}

for (const [i, [kind, ...a]] of jobs.entries()) {
  const n = i + 1;
  if (kind === 'pro') {
    const [path, buy, langs = 'en-US,de-DE', price = '\\d[\\d.,]*\\d', ls = '{}', allow = ''] = a;
    await screens(n, 'olc', path, langs || 'en-US,de-DE', ls, allow, async (t) => { const r = await t.page.evaluate(proCheck, { buy, price: price || '\\d[\\d.,]*\\d' }); return { ok: r.buy && r.nPrice > 0 && r.close && !r.wide.length, ...r }; });
  } else if (kind === 'plan') {
    const [path, langs, ids, tag = 'plan', ls = '{}'] = a;
    await screens(n, tag.replace(/[^\w-]/g, ''), path, langs, ls, '', async (t) => { const r = await t.page.evaluate(planCheck, ids.split(',')); return { ok: Object.values(r).every((v) => v === true) && !t.errors.length, ids: r }; });
  } else walk(n, a);
  const mine = rows.filter((r) => r.n === n);
  console.log(`measurement ${n}: ${mine.filter((r) => r.ok).length}/${mine.length} passed`);
}
const good = rows.filter((r) => r.ok).length;
writeFileSync(join(out, 'sonuc.json'), JSON.stringify(rows, null, 1));
writeFileSync(join(out, 'sonuc.txt'), [...rows.map((r) => { const { n, kind, name, ok, tail, ...x } = r; return `${ok ? 'PASS' : 'FAIL'} ${jobs.length > 1 ? n + '. ' : ''}${name} ${JSON.stringify(x)}${tail ? '\n' + tail : ''}`; }), `GEÇTİ ${good}/${rows.length}`, ''].join('\n'));
process.exit(rows.length && good === rows.length ? 0 : 1);
