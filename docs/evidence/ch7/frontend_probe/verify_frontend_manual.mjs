import { chromium } from 'playwright';
import fs from 'node:fs';
const PW = process.env.DEMO_PW;
const out = 'D:/Developer/workplace/py/iteam/trae/docs/evidence/ch7/frontend_probe';
fs.mkdirSync(out, { recursive: true });
const checks = [];
async function status(url, method = 'GET') {
  const r = await fetch(url, { method, redirect: 'manual' });
  return r.status;
}
checks.push(['GET 3000/', await status('http://127.0.0.1:3000/')]);
checks.push(['GET 3000/login', await status('http://127.0.0.1:3000/login')]);
checks.push(['GET 3000/dashboard (no auth)', await status('http://127.0.0.1:3000/dashboard')]);
checks.push(['GET 8088/actuator/health', await status('http://127.0.0.1:8088/actuator/health')]);
checks.push(['GET 8080/ (backend API)', await status('http://127.0.0.1:8080/')]);
checks.push(['GET 8086/login (weather)', await status('http://127.0.0.1:8086/login')]);

const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0, 200)); });
await page.goto('http://127.0.0.1:3000/login', { waitUntil: 'domcontentloaded', timeout: 60000 });
await page.waitForSelector('input[type="password"]', { state: 'visible', timeout: 30000 });
await page.locator('input[type="text"]').first().fill('admin');
await page.locator('input[type="password"]').first().fill(PW);
await page.getByRole('button', { name: /登\s*录/ }).click();
await page.waitForTimeout(5000);
const body = await page.locator('body').innerText();
checks.push(['login -> url', page.url()]);
checks.push(['dashboard has 服务模块', body.includes('服务模块')]);
checks.push(['dashboard has 项目简介', body.includes('项目简介')]);
await page.screenshot({ path: `${out}/07_manual_verify_dashboard.png` });
const result = { checkedAt: new Date().toISOString(), checks, consoleErrors: errors };
fs.writeFileSync(`${out}/verify_frontend_manual.json`, JSON.stringify(result, null, 2));
console.log(JSON.stringify(result, null, 2));
await browser.close();
