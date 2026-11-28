import { chromium } from 'playwright';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const missing = new Set();
page.on('response', r => { if (r.status() === 404) missing.add(r.url().replace('http://localhost:3002','')); });
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(4000);
for (const p of ['/dashboard','/planning','/weather','/risk','/research/sandbox','/api-ops/dashboard','/system/users']) {
  await page.goto('http://localhost:3002' + p, { waitUntil: 'networkidle', timeout: 30000 }).catch(()=>{});
  await page.waitForTimeout(800);
}
console.log('404 urls:', JSON.stringify([...missing]));
await browser.close();
