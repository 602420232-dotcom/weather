import { chromium } from 'playwright';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
let current=''; const errs=[];
page.on('console', m => { if (m.type()==='error' && /ErrorBoundary|TypeError/.test(m.text())) errs.push(current+' :: '+m.text().slice(0,180)); });
await page.goto('http://localhost:3002/login', { waitUntil: 'networkidle', timeout: 45000 });
await page.locator('input').first().fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(4000);
for (const p of ['/system/roles','/system/users','/system/database','/utm']) {
  current=p;
  await page.goto('http://localhost:3002'+p, { waitUntil:'networkidle', timeout:30000 }).catch(()=>{});
  await page.waitForTimeout(1500);
}
console.log('errors:', JSON.stringify(errs));
await page.screenshot({ path:'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe/19_system_roles.png' });
await browser.close();
