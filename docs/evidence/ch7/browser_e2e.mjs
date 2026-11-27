import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const BASE = 'http://127.0.0.1:3000';
const PW = process.env.SECURITY_USER_PASSWORD;
const NC = 'D:/weather/_platform_data/wrf/demo.nc';
const OUT = path.resolve('docs/evidence/ch7/browser_e2e');
fs.mkdirSync(OUT, { recursive: true });
const log = (...a) => console.log(new Date().toISOString().slice(11,19), ...a);

const res = await fetch(`${BASE}/api/auth/login`, {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ username: 'admin', password: PW })
});
const j = await res.json();
if (!j.token) throw new Error('login failed: ' + JSON.stringify(j));
log('login via nginx 3000 ok, token', j.token.length, 'chars');

let browser;
try {
  browser = await chromium.launch({ headless: true, channel: 'msedge' });
} catch (e) {
  log('msedge failed, fallback to cached chromium:', e.message.slice(0, 80));
  browser = await chromium.launch({ headless: true, executablePath: 'C:/Users/Dithiothreitol/AppData/Local/ms-playwright/chromium-1228/chrome-win64/chrome.exe' });
}
const page = await browser.newPage({ viewport: { width: 1500, height: 950 } });
page.on('console', m => { if (m.type() === 'error') log('console error:', m.text().slice(0, 200)); });
page.on('response', async r => {
  if (r.url().includes('/api/') && r.status() >= 400) {
    let b = ''; try { b = (await r.text()).slice(0, 200); } catch {}
    log('API', r.status(), r.url().replace(BASE, ''), b);
  }
});
const jwtPayload = JSON.parse(Buffer.from(j.token.split('.')[1], 'base64url').toString('utf8'));
await page.addInitScript(({ t, p, u }) => {
  localStorage.setItem('uav_auth_token_v1', JSON.stringify({ token: t, payload: p, expiresAt: (p.exp || 0) * 1000 }));
  localStorage.setItem('uav_auth_user', JSON.stringify(u));
}, { t: j.token, p: jwtPayload, u: { username: 'admin', role: 'admin', displayName: '管理员', id: 'U001' } });

await page.goto(`${BASE}/netcdf-preview`, { waitUntil: 'networkidle', timeout: 60000 });
await page.waitForTimeout(1500);
await page.screenshot({ path: path.join(OUT, '01_preview.png'), fullPage: true });
log('page title:', await page.title(), '| url:', page.url());

await page.getByPlaceholder('例如：T2 / T / U').fill('T');
await page.locator('input[type=file]').setInputFiles(NC);
log('file selected');
await page.getByRole('button', { name: '开始', exact: true }).click();
log('upload started');

const deadline = Date.now() + 240000;
let ok = false;
while (Date.now() < deadline) {
  const txt = await page.locator('body').innerText();
  if (txt.includes('已加载文件')) { ok = true; break; }
  if (txt.includes('上传失败') || txt.includes('解析失败')) break;
  await page.waitForTimeout(2000);
}
await page.waitForTimeout(1500);
await page.screenshot({ path: path.join(OUT, '02_result.png'), fullPage: true });
const bodyText = await page.locator('body').innerText();
fs.writeFileSync(path.join(OUT, 'page_text.txt'), bodyText);

const nums = bodyText.match(/-?\d+(\.\d+)?\s*(°C|m\/s|m|%)/g)?.slice(0, 20) ?? [];
const result = {
  base: BASE, url: page.url(), title: await page.title(),
  realDataLoaded: ok,
  hasDemoMode: bodyText.includes('演示模式'),
  sampleValues: nums,
  alerts: await page.locator('.demo-alert').allInnerTexts(),
  capturedAt: new Date().toISOString()
};
fs.writeFileSync(path.join(OUT, 'result.json'), JSON.stringify(result, null, 2));
log('realDataLoaded =', ok, '| hasDemoMode =', result.hasDemoMode);
log('sample:', nums.slice(0, 8).join(' | '));
await browser.close();
process.exit(ok ? 0 : 2);



