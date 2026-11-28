import { chromium } from 'playwright';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
let current = '';
const errs = [];
page.on('console', m => { if (m.type() === 'error' && /ErrorBoundary|TypeError|undefined/.test(m.text())) errs.push(current + ' :: ' + m.text().slice(0,220)); });
page.on('pageerror', e => errs.push(current + ' :: PAGEERROR ' + e.message.slice(0,200)));
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(4000);
for (const p of ['/dashboard','/weather','/planning','/assimilation','/risk','/observation','/utm','/algorithms','/manual','/research/sandbox','/research/experiments','/api-ops/dashboard','/api-ops/alerts','/system/users','/system/roles','/system/database']) {
  current = p;
  await page.goto('http://localhost:3002' + p, { waitUntil: 'networkidle', timeout: 30000 }).catch(()=>{});
  await page.waitForTimeout(1200);
}
console.log(JSON.stringify(errs, null, 1).slice(0, 3000));
await browser.close();
