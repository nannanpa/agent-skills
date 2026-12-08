// ⚠️ 探路遗留 · 失败方案，仅留作参考；勿运行、勿当现行版。
// 现行版：xhs_login_sms.js（发码→等用户口述验证码→填码→登录→读，同会话走完）。
// 详见 scripts/README.md「探路遗留」表。
// 用已收到的短信验证码登录小红书并读笔记验证（不重新发码）
const fs = require('fs');
const { chromium, PROFILE } = require('./_deps.js');
const PHONE = process.argv[2], CODE = process.argv[3], NOTE = process.argv[4];
const EDGE = '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge';
if (!PHONE || !CODE || !NOTE) { console.error('usage: node xhs_submit_code.js <phone> <code> <noteUrl>'); process.exit(1); }
async function clickFirst(page, sels) {
  for (const s of sels) { try { const el = page.locator(s).first(); if (await el.isVisible({ timeout: 1200 })) { await el.click({ timeout: 3000 }); return s; } } catch (e) {} }
  return null;
}
(async () => {
  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: false, executablePath: EDGE, viewport: { width: 1280, height: 900 }, locale: 'zh-CN',
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled'],
  });
  const page = ctx.pages()[0] || await ctx.newPage();
  await page.goto('https://www.xiaohongshu.com/login', { waitUntil: 'domcontentloaded', timeout: 30000 }).catch(e => console.log('goto warn:', e.message));
  await page.waitForTimeout(4000);
  console.log('PHONE_TAB', await clickFirst(page, ['text=手机号登录', 'span:has-text("手机号登录")']));
  await page.waitForTimeout(800);
  for (const s of ['input[placeholder*="手机号"]', 'input[type="tel"]']) { try { const el = page.locator(s).first(); if (await el.isVisible({ timeout: 1200 })) { await el.fill(PHONE); console.log('PHONE_OK'); break; } } catch (e) {} }
  await page.waitForTimeout(400);
  // 勾协议（自定义控件，input checkbox 匹配不到，要点文本节点）
  try {
    const cb = page.locator('input[type="checkbox"]').first();
    if (await cb.isVisible({ timeout: 600 })) { await cb.check({ force: true }); console.log('AGREEMENT input'); }
  } catch (e) {}
  try { const el = page.locator('text=我已阅读并同意').first(); if (await el.isVisible({ timeout: 800 })) { await el.click({ force: true }); console.log('AGREEMENT text'); } } catch (e) {}
  let codeOk = false;
  for (const s of ['input[placeholder*="验证码"]', 'input[placeholder*="code"]', 'input[type="text"] >> nth=-1']) {
    try { const el = page.locator(s).first(); if (await el.isVisible({ timeout: 1200 })) { await el.fill(CODE); console.log('CODE_OK', s); codeOk = true; break; } } catch (e) {}
  }
  if (!codeOk) { console.log('CODE_INPUT_NOT_FOUND'); await page.screenshot({ path: '/tmp/xhs_code_state.png' }); }
  await page.waitForTimeout(500);
  console.log('LOGIN_CLICK', await clickFirst(page, ['button:has-text("登录")', 'text=登录']));
  await page.waitForTimeout(6000);
  await page.goto(NOTE, { waitUntil: 'domcontentloaded', timeout: 30000 }).catch(e => console.log('note goto warn:', e.message));
  await page.waitForTimeout(7000);
  const txt = (await page.evaluate(() => document.body ? document.body.innerText : '')).trim();
  const wall = /登录后推荐更懂你的笔记|手机号登录|获取验证码|安全限制|300012|当前网络存在风险/.test(txt);
  console.log('NOTE_READABLE', !wall, 'LEN', txt.length);
  console.log('--- 正文前 1500 字 ---');
  console.log(txt.slice(0, 1500));
  fs.writeFileSync('/tmp/xhs_note_final.txt', txt);
  await ctx.close();
  console.log('DONE');
})().catch(e => { console.error('FATAL', e.message); process.exit(1); });
