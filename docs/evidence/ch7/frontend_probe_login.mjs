import { chromium } from 'playwright';
const PW = process.env.DEMO_PW;
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const api = [];
page.on('response', async r => {
  if (r.url().includes('/api/')) {
    let body = ''; try { body = (await r.text()).slice(0, 200); } catch {}
    api.push(`${r.status()} ${r.request().method()} ${r.url()} :: ${body}`);
  }
});
page.on('requestfailed', r => api.push('FAILED ' + r.url().slice(0, 160) + ' :: ' + (r.failure()?.errorText || '')));
await page.goto('http://127.0.0.1:3000/login', { waitUntil: 'domcontentloaded', timeout: 60000 });
await page.waitForSelector('input[type="password"]', { state: 'visible', timeout: 30000 });
await page.locator('input[type="text"]').first().fill('admin');
await page.locator('input[type="password"]').first().fill(PW);
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(6000);
console.log('url:', page.url());
console.log('api calls:\n' + api.join('\n'));
const store = await page.evaluate(() => ({ token: (localStorage.getItem('uav_auth_token_v1') || '').slice(0, 80), user: localStorage.getItem('uav_auth_user') }));
console.log('localStorage:', JSON.stringify(store));
await page.screenshot({ path: 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe/05_login_result.png' });
await browser.close();
