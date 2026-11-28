import { chromium } from 'playwright';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const api = [];
page.on('response', async r => {
  if (/\/api\//.test(r.url())) {
    let body=''; try { body=(await r.text()).slice(0,180); } catch {}
    api.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname} :: ${body}`);
  }
});
page.on('console', m => { if (m.type()==='error') api.push('CONSOLE ' + m.text().slice(0,150)); });
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(5000);
console.log('login url:', page.url());
for (const p of ['/planning', '/weather', '/risk']) {
  api.push('===== ' + p + ' =====');
  await page.goto('http://localhost:3002' + p, { waitUntil: 'networkidle', timeout: 45000 });
  await page.waitForTimeout(3000);
  const body = await page.locator('body').innerText();
  console.log(p, '->', page.url(), '|', body.replace(/\n/g,' | ').slice(0, 220));
}
console.log('--- api log ---');
console.log(api.slice(-40).join('\n'));
await browser.close();
