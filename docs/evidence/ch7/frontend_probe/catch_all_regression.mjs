import { chromium } from 'playwright';
import fs from 'node:fs';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const consoleErrors = [];
page.on('console', m => { if (m.type() === 'error' && !/vite\.svg/.test(m.text())) consoleErrors.push(m.text().slice(0,120)); });
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(4500);
const routes = [
  '/dashboard','/weather','/planning','/assimilation','/risk','/observation','/utm','/algorithms','/manual',
  '/research/sandbox','/research/algorithm-lab','/research/experiments','/research/reports',
  '/research/wrf-analysis','/research/pbl-analysis','/research/cu-analysis',
  '/api-ops/dashboard','/api-ops/usage','/api-ops/alerts','/api-ops/utm-env',
  '/system/tenants','/system/api-keys','/system/users','/system/roles','/system/database','/system/weather-source',
];
const removed = ['/api-ops/tenants','/api-ops/api-keys','/api-ops/health'];
const unknown = ['/no-such-page','/a/b/c/d','/system/nope'];
const results = [];
async function visit(path, expectCatchAll=false) {
  const resp = await page.goto('http://localhost:3002' + path, { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(() => null);
  await page.waitForTimeout(900);
  const url = page.url();
  const ok = expectCatchAll ? url.endsWith('/dashboard') : (!url.includes('/login') && (resp?.status() === 200));
  results.push({ path, http: resp?.status() ?? null, finalUrl: url, pass: ok, expectCatchAll });
}
for (const r of routes) await visit(r);
for (const r of removed) await visit(r, true);
for (const r of unknown) await visit(r, true);
await page.screenshot({ path: 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe/18_route_regression.png' });
const failed = results.filter(r => !r.pass);
console.log('total:', results.length, 'passed:', results.length - failed.length, 'failed:', failed.length);
console.log(JSON.stringify(failed, null, 1));
console.log('consoleErrors:', JSON.stringify(consoleErrors.slice(0,5)));
fs.writeFileSync('D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/perf/catch_all_regression_20261128.json', JSON.stringify({ results, failed, consoleErrors: consoleErrors.slice(0,10) }, null, 2));
await browser.close();
