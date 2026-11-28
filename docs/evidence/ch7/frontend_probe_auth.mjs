import { chromium } from 'playwright';
import fs from 'node:fs';
const PW = process.env.DEMO_PW;
const out = 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe';
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [], failures = [];
page.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0, 250)); });
page.on('requestfailed', r => failures.push(r.url().slice(0, 160) + ' :: ' + (r.failure()?.errorText || '')));
await page.goto('http://127.0.0.1:3000/login', { waitUntil: 'networkidle', timeout: 60000 });
const inputs = page.locator('input');
const n = await inputs.count();
console.log('inputs:', n);
for (let i = 0; i < n; i++) {
  const t = await inputs.nth(i).getAttribute('type');
  const p = await inputs.nth(i).getAttribute('placeholder');
  console.log(i, t, p);
}
// fill username/password
await page.locator('input').nth(0).fill('admin').catch(() => {});
await page.locator('input[type="password"]').first().fill(PW);
await page.getByRole('button', { name: /登\s*录/ }).click().catch(async () => { await page.locator('button').first().click(); });
await page.waitForTimeout(4000);
console.log('after login url:', page.url());
await page.screenshot({ path: `${out}/03_after_login.png` });
console.log('body:', (await page.locator('body').innerText().catch(() => '')).slice(0, 300).replace(/\n/g, ' | '));
// go dashboard
await page.goto('http://127.0.0.1:3000/dashboard', { waitUntil: 'networkidle', timeout: 60000 }).catch(e => errors.push('dash: ' + e.message));
await page.waitForTimeout(2000);
await page.screenshot({ path: `${out}/04_dashboard_auth.png`, fullPage: false });
console.log('dashboard url:', page.url());
console.log('dashboard body:', (await page.locator('body').innerText().catch(() => '')).slice(0, 500).replace(/\n/g, ' | '));
console.log('errors:', JSON.stringify(errors));
console.log('failures:', JSON.stringify(failures));
await browser.close();
