import { chromium } from 'playwright';
import fs from 'node:fs';
const out = 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe';
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const logs = [], failures = [];
page.on('console', m => { if (m.type() === 'error') logs.push(m.text().slice(0, 300)); });
page.on('requestfailed', r => failures.push(r.url().slice(0, 200) + ' :: ' + (r.failure()?.errorText || '')));
for (const path of ['/dashboard', '/login']) {
  await page.goto('http://127.0.0.1:3000' + path, { waitUntil: 'networkidle', timeout: 60000 }).catch(e => logs.push('goto ' + path + ': ' + e.message));
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${out}${path.replace('/', '_')}.png`, fullPage: false });
  console.log('==== ' + path + ' ====');
  console.log('url:', page.url());
  console.log('title:', await page.title());
  console.log('bodyText:', (await page.locator('body').innerText().catch(() => '')).slice(0, 400).replace(/\n/g, ' | '));
}
console.log('consoleErrors:', JSON.stringify(logs, null, 2));
console.log('requestFailures:', JSON.stringify(failures, null, 2));
await browser.close();
