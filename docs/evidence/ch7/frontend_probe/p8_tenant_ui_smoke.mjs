import { chromium } from 'playwright';
import fs from 'fs';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const headers = [];
page.on('request', req => {
  const h = req.headers();
  if (req.url().includes('/api/') && h['x-tenant-id']) headers.push({ url: req.url(), tenant: h['x-tenant-id'] });
});
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill(process.env.TENANT_USER);
await page.locator('input[type="password"]').first().fill(process.env.TENANT_PW);
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(5000);
console.log('login_url:', page.url());
const pages = [
  ['dashboard','/dashboard'], ['weather','/weather'], ['observation','/observation'], ['experiments','/research/experiments']
];
const outDir = 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe';
fs.mkdirSync(outDir, { recursive: true });
const results = [];
for (const [name, path] of pages) {
  await page.goto('http://localhost:3002' + path, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await page.waitForTimeout(3500);
  const body = await page.locator('body').innerText();
  const errs = [];
  for (const s of ['服务器内部错误','无权限访问该资源','没有权限执行此操作','请求失败']) if (body.includes(s)) errs.push(s);
  const shot = `${outDir}/p8_tenant_${name}.png`;
  await page.screenshot({ path: shot, fullPage: true });
  results.push({ name, path, url: page.url(), errors: errs, text: body.replace(/\n+/g,' | ').slice(0,180), screenshot: shot });
  console.log(`${name}: url=${page.url()} errors=${errs.join(',') || 'none'}`);
}
const out = { user: process.env.TENANT_USER, tenantHeaders: headers.slice(0,10), pages: results };
fs.writeFileSync(`${outDir}/p8_tenant_ui_smoke.json`, JSON.stringify(out, null, 2));
console.log('tenant_header_count:', headers.length, 'sample:', JSON.stringify(headers.slice(0,3)));
await browser.close();
