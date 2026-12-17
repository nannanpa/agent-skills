// 小红书手机号验证码登录 → 读笔记验证（site-fetch-distill）
// 用法: node xhs_login_sms.js <手机号> <笔记URL>
// 流程: 自动填号+发码 → 截图 → 轮询 /tmp/xhs_code.txt 取验证码 → 填入登录 → 读笔记
const fs = require('fs');
const { chromium, PROFILE, findBrowser, guiUnavailable } = require('./_deps.js');

const PHONE = process.argv[2];
const NOTE = process.argv[3];
const CODE_FILE = '/tmp/xhs_code.txt';
const EDGE = findBrowser(true);
if (!EDGE) { console.error('未找到本机 Edge/Chrome（可设 EDGE_PATH 或 BROWSER_PATH），无法启动'); process.exit(3); }
if (guiUnavailable()) { console.error('NO_GUI 小红书登录需前台有头浏览器，当前无图形界面（Linux 无 DISPLAY）；请在有桌面的机器运行，或直接提供笔记原文'); process.exit(7); }
if (!PHONE || !NOTE) { console.error('usage: node xhs_login_sms.js <phone> <noteUrl>'); process.exit(1); }
try { fs.unlinkSync(CODE_FILE); } catch (e) {}

async function clickFirst(page, selectors) {
  for (const sel of selectors) {
    try {
      const el = page.locator(sel).first();
      if (await el.isVisible({ timeout: 1500 })) { await el.click({ timeout: 3000 }); return sel; }
    } catch (e) {}
  }
  return null;
}

(async () => {
  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: false, executablePath: EDGE, viewport: { width: 1280, height: 900 }, locale: 'zh-CN',
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled'],
  });
  const page = ctx.pages()[0] || await ctx.newPage();
  try { await page.goto('https://www.xiaohongshu.com/login', { waitUntil: 'domcontentloaded', timeout: 30000 }); } catch (e) { console.log('goto warn:', e.message); }
  await page.waitForTimeout(5000);

  // 切到「手机号登录」标签（当前默认是扫码）
  const tab = await clickFirst(page, ['text=手机号登录', 'span:has-text("手机号登录")', 'div:has-text("手机号登录") >> nth=-1']);
  console.log('PHONE_TAB', tab || 'not-found(default-maybe-visible)');
  await page.waitForTimeout(1000);

  // 填手机号
  const phoneSel = await (async () => {
    for (const sel of ['input[placeholder*="手机号"]', 'input[type="tel"]', 'input[placeholder*="手机"]']) {
      try { const el = page.locator(sel).first(); if (await el.isVisible({ timeout: 1500 })) { await el.fill(PHONE); return sel; } } catch (e) {}
    }
    return null;
  })();
  console.log('PHONE_INPUT', phoneSel || 'NOT-FOUND');

  // 勾选用户协议：小红书是自定义控件，输入框未必是 <input checkbox>
  try {
    const cb = page.locator('input[type="checkbox"]').first();
    if (await cb.isVisible({ timeout: 800 })) { await cb.check({ force: true }); console.log('AGREEMENT_CHECKED input'); }
  } catch (e) {}
  // 自定义复选：点协议文字左侧那个方框
  for (const sel of [
    'xpath=//span[contains(text(),"我已阅读并同意")]/preceding::*[self::div or self::span][1]',
    '[class*="agree"] [class*="check"]',
    '[class*="checkbox"]',
    'text=我已阅读并同意',
  ]) {
    try {
      const el = page.locator(sel).first();
      if (await el.isVisible({ timeout: 800 })) { await el.click({ force: true }); console.log('AGREEMENT_CHECKED', sel); break; }
    } catch (e) {}
  }

  // 点「获取验证码」
  const sendSel = await clickFirst(page, ['text=获取验证码', 'button:has-text("获取验证码")', 'span:has-text("获取验证码")']);
  console.log('SEND_CODE', sendSel || 'NOT-FOUND');
  await page.waitForTimeout(2000);
  await page.screenshot({ path: '/tmp/xhs_sms_sent.png' });
  console.log('SMS_SENT_SCREENSHOT /tmp/xhs_sms_sent.png');

  // 轮询验证码文件（外部写入）
  let code = null;
  for (let i = 0; i < 300; i++) {
    if (fs.existsSync(CODE_FILE)) {
      const v = fs.readFileSync(CODE_FILE, 'utf8').trim();
      if (v.length >= 4) { code = v; break; }
    }
    await new Promise(r => setTimeout(r, 1000));
  }
  if (!code) { console.log('CODE_TIMEOUT'); await ctx.close(); process.exit(2); }
  console.log('CODE_RECEIVED len=' + code.length);

  // 填验证码
  const codeSel = await (async () => {
    for (const sel of ['input[placeholder*="验证码"]', 'input[placeholder*="code"]', 'input[type="text"] >> nth=-1']) {
      try { const el = page.locator(sel).first(); if (await el.isVisible({ timeout: 1500 })) { await el.fill(code); return sel; } } catch (e) {}
    }
    return null;
  })();
  console.log('CODE_INPUT', codeSel || 'NOT-FOUND');
  await page.waitForTimeout(500);

  // 点「登录」
  const loginSel = await clickFirst(page, ['button:has-text("登录")', 'text=登录', 'div:has-text("登录") >> nth=-1']);
  console.log('LOGIN_CLICK', loginSel || 'NOT-FOUND');
  await page.waitForTimeout(6000);

  // 真登录判据：直接读目标笔记
  await page.goto(NOTE, { waitUntil: 'domcontentloaded', timeout: 30000 }).catch(e => console.log('note goto warn:', e.message));
  await page.waitForTimeout(6000);
  const txt = (await page.evaluate(() => document.body ? document.body.innerText : '')).trim();
  const wall = /登录后推荐更懂你的笔记|手机号登录|获取验证码|安全限制|300012|当前网络存在风险/.test(txt);
  console.log('NOTE_READABLE', !wall, 'LEN', txt.length);
  console.log('--- 正文前 1200 字 ---');
  console.log(txt.slice(0, 1200));
  fs.writeFileSync('/tmp/xhs_note_sms.txt', txt);
  await ctx.close();
  console.log('DONE');
})().catch(e => { console.error('FATAL', e.message); process.exit(1); });
