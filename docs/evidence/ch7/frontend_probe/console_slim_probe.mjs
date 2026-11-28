import { chromium } from 'playwright';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(6000);
const apiOps = await page.locator('.menu-item, .el-menu-item').allInnerTexts();
console.log('url:', page.url());
console.log('menus:', JSON.stringify(apiOps.filter(t => t.trim()).slice(0, 40)));
for (const p of ['/api-ops/tenants', '/api-ops/api-keys', '/api-ops/health']) {
  await page.goto('http://localhost:3002' + p, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await page.waitForTimeout(1200);
  console.log(p, '->', page.url());
}
await page.screenshot({ path: 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe/13_console_slim.png' });
await browser.close();
