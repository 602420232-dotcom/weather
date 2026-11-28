import { chromium } from 'playwright';
const PW = process.env.DEMO_PW;
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const api = [];
page.on('response', async r => {
  if (/\/api\//.test(r.url())) {
    let body = ''; try { body = (await r.text()).slice(0, 220); } catch {}
    api.push(`${r.status()} ${r.request().method()} ${r.url()} :: ${body}`);
  }
});
page.on('requestfailed', r => api.push('FAILED ' + r.url() + ' :: ' + (r.failure()?.errorText || '')));
await page.goto('http://127.0.0.1:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill(PW);
await page.getByRole('button', { name: /登\s*录/ }).click().catch(() => page.locator('button').first().click());
await page.waitForTimeout(6000);
console.log('url:', page.url());
console.log('api:\n' + api.join('\n'));
console.log('ls:', JSON.stringify(await page.evaluate(() => Object.fromEntries(Object.entries(localStorage)))).slice(0, 500));
await browser.close();
