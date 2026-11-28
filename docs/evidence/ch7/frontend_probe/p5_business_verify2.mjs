import { chromium } from 'playwright';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const log = [];
page.on('response', async r => {
  if (/\/api\/(v1\/weather|v1\/risk|v1\/airspaces|v1\/flight-plans)/.test(r.url())) {
    let b=''; try { b=(await r.text()).slice(0,130); } catch {}
    log.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname} :: ${b}`);
  }
});
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(4000);
// weather single point
await page.goto('http://localhost:3002/weather', { waitUntil: 'networkidle', timeout: 45000 });
await page.waitForTimeout(1500);
const btn = page.locator('button').filter({ hasText: /查\s*询/ }).first();
await btn.click();
await page.waitForTimeout(6000);
const weatherText = (await page.locator('body').innerText()).replace(/\n/g,' | ');
console.log('weather:', weatherText.slice(0, 420));
// risk assess button
await page.goto('http://localhost:3002/risk', { waitUntil: 'networkidle', timeout: 45000 });
await page.waitForTimeout(1500);
const ab = page.locator('button').filter({ hasText: /发起评估/ }).first();
console.log('assess buttons:', await page.locator('button').filter({ hasText: /发起评估/ }).count());
if (await ab.count()) { await ab.click(); await page.waitForTimeout(6000); }
console.log('risk:', (await page.locator('body').innerText()).replace(/\n/g,' | ').slice(0, 320));
await page.screenshot({ path: 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe/17_weather_risk_ok.png' });
console.log('LOG:'); console.log(log.join('\n'));
await browser.close();
