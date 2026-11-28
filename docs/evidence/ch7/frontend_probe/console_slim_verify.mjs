import { chromium } from 'playwright';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0,150)); });
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(6000);
console.log('url:', page.url());
const menus = await page.locator('.menu-title, .el-menu-item').allInnerTexts();
console.log('menus:', JSON.stringify(menus.filter(t => t.trim())));
for (const p of ['/api-ops/tenants', '/api-ops/api-keys', '/api-ops/health']) {
  await page.goto('http://localhost:3002' + p, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await page.waitForTimeout(1200);
  console.log(p, '->', page.url());
}
await page.goto('http://localhost:3002/api-ops/dashboard', { waitUntil: 'networkidle', timeout: 30000 });
await page.waitForTimeout(1000);
await page.screenshot({ path: 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe/13_console_slim.png' });
console.log('errors:', JSON.stringify(errors));
await browser.close();
