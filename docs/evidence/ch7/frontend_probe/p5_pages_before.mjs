import { chromium } from 'playwright';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const api = [];
page.on('response', async r => {
  if (/\/api\//.test(r.url())) {
    let body = ''; try { body = (await r.text()).slice(0, 160); } catch {}
    api.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname} :: ${body}`);
  }
});
page.on('console', m => { if (m.type() === 'error') api.push('CONSOLE_ERROR ' + m.text().slice(0, 160)); });
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(5000);
for (const p of ['/planning', '/weather', '/risk']) {
  api.push('===== ' + p + ' =====');
  await page.goto('http://localhost:3002' + p, { waitUntil: 'networkidle', timeout: 45000 });
  await page.waitForTimeout(2500);
  const body = await page.locator('body').innerText();
  console.log(p, 'url=', page.url(), 'text=', body.replace(/\n/g, ' | ').slice(0, 260));
}
console.log(JSON.stringify(api, null, 1).slice(0, 4000));
await browser.close();
