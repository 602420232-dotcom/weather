// 条 4 压测脚本：POST /api/planning/full，统计时延/成功率
// 用法：SECURITY_USER_PASSWORD=xxx node docs/evidence/ch7/perf/load_test.mjs --drones 10 --tasks 200 --concurrency 1 --repeat 1
import fs from 'node:fs';
import path from 'node:path';

const arg = (k, d) => {
  const i = process.argv.indexOf(`--${k}`);
  return i > 0 ? Number(process.argv[i + 1]) : d;
};
const GW = process.env.GW || 'http://127.0.0.1:8088';
const PW = process.env.SECURITY_USER_PASSWORD;
const DRONES = arg('drones', 10);
const TASKS = arg('tasks', 200);
const CONCURRENCY = arg('concurrency', 1);
const REPEAT = arg('repeat', 1);
const OUT = path.resolve('docs/evidence/ch7/perf');

const rnd = (n) => Math.round(Math.random() * n * 10) / 10;
const drones = Array.from({ length: DRONES }, (_, i) => ({
  id: `D${i + 1}`, max_payload: 5.0, max_endurance: 1200.0, max_speed: 15.0
}));
const tasks = Array.from({ length: TASKS }, (_, i) => ({
  id: `T${i + 1}`, location: [rnd(3000), rnd(3000)],
  demand: 1 + rnd(3), start_time: 0.0, end_time: 7200.0
}));
const body = JSON.stringify({ algorithm: 'full', drones, tasks, weatherData: {}, constraints: {}, obstacles: [], noFlyZones: [] });

const login = await fetch(`${GW}/api/auth/login`, {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ username: 'admin', password: PW })
}).then(r => r.json());
if (!login.token) throw new Error('login failed: ' + JSON.stringify(login));
const token = login.token;

async function one() {
  const t0 = Date.now();
  try {
    const r = await fetch(`${GW}/api/planning/full`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body
    });
    const txt = await r.text();
    let ok = false;
    try { ok = JSON.parse(txt).success === true; } catch {}
    return { ms: Date.now() - t0, status: r.status, ok, bytes: txt.length, error: ok ? null : txt.slice(0, 300) };
  } catch (e) {
    return { ms: Date.now() - t0, status: 0, ok: false, error: String(e).slice(0, 300) };
  }
}

const runs = [];
for (let rep = 0; rep < REPEAT; rep++) {
  const batch = await Promise.all(Array.from({ length: CONCURRENCY }, one));
  runs.push(...batch);
  const ok = batch.filter(x => x.ok).length;
  console.log(`rep ${rep + 1}: ${ok}/${batch.length} ok, ms=[${batch.map(x => x.ms).join(', ')}]`);
}
const sorted = runs.map(r => r.ms).sort((a, b) => a - b);
const pct = (p) => sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))];
const summary = {
  endpoint: 'POST /api/planning/full', drones: DRONES, tasks: TASKS,
  concurrency: CONCURRENCY, repeat: REPEAT,
  n: runs.length, success: runs.filter(r => r.ok).length,
  successRate: runs.filter(r => r.ok).length / runs.length,
  p50ms: pct(0.5), p95ms: pct(0.95), maxMs: sorted[sorted.length - 1],
  runs
};
fs.mkdirSync(OUT, { recursive: true });
const file = path.join(OUT, `run_${DRONES}x${TASKS}_c${CONCURRENCY}_${Date.now()}.json`);
fs.writeFileSync(file, JSON.stringify(summary, null, 2));
console.log(JSON.stringify({ ...summary, runs: undefined }, null, 2));
console.log('saved:', file);
