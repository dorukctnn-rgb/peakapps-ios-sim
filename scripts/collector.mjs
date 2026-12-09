#!/usr/bin/env node
// Collector: a tiny local HTTP server that runs next to Maestro on the Mac. A flow calls
//   GET http://127.0.0.1:<port>/snap?name=<state name>
// (common/snap.js) and the collector writes, for that exact moment,
//   <out>/NNN-<name>.jpg    screenshot of the simulator (xcrun simctl io screenshot)
//   <out>/NNN-<name>.json   view hierarchy: Maestro's own XCTest driver, POST /viewHierarchy on 127.0.0.1:<driver port>
//                           (same data `maestro hierarchy` prints: axElement tree with frame, label, identifier, type)
// Nothing here touches Maestro's session, so there is no second driver install per state.
//
//   node collector.mjs --udid <udid> --out <dir> --bundle <bundle id> [--port 9099] [--driver 22087] [--settle 450]
// Test mode on a machine without Xcode:  SIM_FAKE=1  (the screenshot is a blank file, the driver may be a mock).
import { spawn } from 'node:child_process';
import { appendFileSync, mkdirSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { join } from 'node:path';

const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : fallback;
};
const udid = opt('udid');
const out = opt('out');
const bundle = opt('bundle');
const port = Number(opt('port', '9099'));
const driverPort = Number(opt('driver', '22087'));
const settle = Number(opt('settle', '450'));
if (!udid || !out || !bundle) {
  console.error('usage: collector.mjs --udid <udid> --out <dir> --bundle <id> [--port 9099] [--driver 22087] [--settle 450]');
  process.exit(2);
}
mkdirSync(out, { recursive: true });
const logFile = join(out, 'collector.log');
const log = (msg) => appendFileSync(logFile, `${new Date().toISOString()} ${msg}\n`);

let seq = 0;
let chain = Promise.resolve(); // one snapshot at a time

const safe = (name) => String(name || 'state').replace(/[^A-Za-z0-9._-]+/g, '_').slice(0, 80);

function run(cmd, cmdArgs) {
  return new Promise((resolve) => {
    const p = spawn(cmd, cmdArgs, { stdio: ['ignore', 'pipe', 'pipe'] });
    let err = '';
    p.stderr.on('data', (d) => (err += d));
    p.on('error', (e) => resolve({ ok: false, err: String(e) }));
    p.on('close', (code) => resolve({ ok: code === 0, err: err.trim() }));
  });
}

async function screenshot(file) {
  if (process.env.SIM_FAKE === '1') {
    writeFileSync(file, '');
    return { ok: true };
  }
  return run('xcrun', ['simctl', 'io', udid, 'screenshot', '--type=jpeg', file]);
}

async function hierarchy(file) {
  try {
    const res = await fetch(`http://127.0.0.1:${driverPort}/viewHierarchy`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ appIds: [bundle], excludeKeyboardElements: false }),
      signal: AbortSignal.timeout(30000),
    });
    const text = await res.text();
    if (!res.ok) throw new Error(`driver HTTP ${res.status}: ${text.slice(0, 200)}`);
    JSON.parse(text); // must be JSON
    writeFileSync(file, text);
    return { ok: true };
  } catch (e) {
    writeFileSync(file, JSON.stringify({ error: String(e) }));
    return { ok: false, err: String(e) };
  }
}

async function snap(name, wait) {
  seq += 1;
  const stem = `${String(seq).padStart(3, '0')}-${safe(name)}`;
  await new Promise((r) => setTimeout(r, wait));
  const [shot, tree] = await Promise.all([screenshot(join(out, `${stem}.jpg`)), hierarchy(join(out, `${stem}.json`))]);
  log(`snap ${stem}: screenshot ${shot.ok ? 'ok' : `FAILED ${shot.err}`}; hierarchy ${tree.ok ? 'ok' : `FAILED ${tree.err}`}`);
  return { stem, screenshot: shot.ok, hierarchy: tree.ok };
}

// ---- screen recording for App Store preview videos (flows call /rec/start?name=x ... /rec/stop) -----------------------
//   xcrun simctl io <udid> recordVideo --codec h264 --force <rec-out>/<name>.mp4     (no touch indicators are drawn)
// The recorder is stopped with SIGINT, which is what makes simctl finish the mp4.
const recOut = opt('rec-out', join(out, '..', 'rec'));
let recorder = null;

function recStart(name) {
  return new Promise((resolve) => {
    if (recorder) {
      resolve({ ok: false, err: 'a recording is already running' });
      return;
    }
    mkdirSync(recOut, { recursive: true });
    const file = join(recOut, `${safe(name)}.mp4`);
    const p = spawn('xcrun', ['simctl', 'io', udid, 'recordVideo', '--codec', 'h264', '--force', file], { stdio: ['ignore', 'pipe', 'pipe'] });
    let text = '';
    let done = false;
    const finish = (r) => {
      if (done) return;
      done = true;
      resolve(r);
    };
    const onData = (d) => {
      text += d;
      if (/Recording started/i.test(text)) finish({ ok: true, file });
    };
    p.stdout.on('data', onData);
    p.stderr.on('data', onData);
    p.on('error', (e) => finish({ ok: false, err: String(e) }));
    p.on('close', (code) => {
      if (recorder?.p === p) recorder = null;
      finish({ ok: false, err: `recorder exited ${code}: ${text.trim().slice(0, 200)}` });
    });
    recorder = { p, file };
    setTimeout(() => finish({ ok: true, file, note: 'no "Recording started" line yet, assuming it runs' }), 8000);
  });
}

function recStop() {
  return new Promise((resolve) => {
    if (!recorder) {
      resolve({ ok: false, err: 'no recording is running' });
      return;
    }
    const { p, file } = recorder;
    const timer = setTimeout(() => p.kill('SIGKILL'), 25000);
    p.on('close', () => {
      clearTimeout(timer);
      recorder = null;
      resolve({ ok: true, file });
    });
    p.kill('SIGINT');
  });
}

const server = createServer((req, res) => {
  const url = new URL(req.url ?? '/', 'http://127.0.0.1');
  if (url.pathname === '/ping') {
    res.writeHead(200).end('pong');
    return;
  }
  if (url.pathname === '/rec/start' || url.pathname === '/rec/stop') {
    const task = url.pathname === '/rec/start' ? recStart(url.searchParams.get('name') ?? 'preview') : recStop();
    task.then((r) => {
      log(`${url.pathname}: ${JSON.stringify(r)}`);
      res.writeHead(r.ok ? 200 : 500, { 'content-type': 'application/json' }).end(JSON.stringify(r));
    });
    return;
  }
  if (url.pathname === '/snap') {
    const name = url.searchParams.get('name') ?? 'state';
    const wait = Number(url.searchParams.get('wait') ?? settle);
    chain = chain.then(() => snap(name, wait)).then(
      (r) => {
        res.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify(r));
      },
      (e) => {
        log(`snap ${name} crashed: ${e}`);
        res.writeHead(500).end(String(e));
      },
    );
    return;
  }
  res.writeHead(404).end('not found');
});
server.listen(port, '127.0.0.1', () => log(`collector up on ${port}, driver ${driverPort}, device ${udid}, bundle ${bundle}`));
process.on('SIGTERM', () => server.close(() => process.exit(0)));
process.on('SIGINT', () => server.close(() => process.exit(0)));
