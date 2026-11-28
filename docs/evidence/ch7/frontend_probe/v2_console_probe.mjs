import { chromium } from 'playwright';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0,200)); });
for (const p of ['/', '/login', '/dashboard']) {
  await page.goto('http://127.0.0.1:3002' + p, { waitUntil: 'networkidle', timeout: 45000 }).catch(e => errors.push('goto '+p));
  console.log(p, '->', page.url(), '|', (await page.locator('body').innerText()).slice(0,160).replace(/\n/g,' | '));
}
console.log('errors:', JSON.stringify(errors));
await page.screenshot({ path: 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe/08_v2_console.png' });
await browser.close();
