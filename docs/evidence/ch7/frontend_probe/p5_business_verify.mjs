import { chromium } from 'playwright';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const log = [];
page.on('response', async r => {
  if (/\/api\//.test(r.url()) && !/demo-mode/.test(r.url())) {
    let b=''; try { b=(await r.text()).slice(0,120); } catch {}
    log.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname} :: ${b}`);
  }
});
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(4000);
const out = {};
// risk
await page.goto('http://localhost:3002/risk', { waitUntil: 'networkidle', timeout: 45000 });
await page.waitForTimeout(3000);
out.risk = (await page.locator('body').innerText()).replace(/\n/g,' | ').slice(0,200);
await page.screenshot({ path: 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe/15_risk_page.png' });
// weather: click 查询 button
await page.goto('http://localhost:3002/weather', { waitUntil: 'networkidle', timeout: 45000 });
await page.waitForTimeout(2000);
const qbtn = page.locator('button').filter({ hasText: /查\s*询/ }).first();
console.log('query buttons:', await page.locator('button').filter({ hasText: /查\s*询/ }).count());
if (await qbtn.count()) { await qbtn.click(); await page.waitForTimeout(6000); }
out.weather = (await page.locator('body').innerText()).replace(/\n/g,' | ').slice(0,260);
await page.screenshot({ path: 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe/16_weather_query.png' });
// observation / assimilation / utm
for (const p of ['/observation','/assimilation','/utm']) {
  await page.goto('http://localhost:3002' + p, { waitUntil: 'networkidle', timeout: 45000 });
  await page.waitForTimeout(2500);
}
console.log('pages done; log:');
console.log(log.join('\n'));
console.log('risk body:', out.risk);
console.log('weather body:', out.weather);
await browser.close();
