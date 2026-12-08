// ⚠️ 探路遗留 · 失败方案，仅留作参考；勿运行、勿当现行版。
// 现行版：xhs_login_sms.js（发码→等用户口述验证码→填码→登录→读，同会话走完）。
// 详见 scripts/README.md「探路遗留」表。
// 小红书扫码登录（二维码输出到图片，供对话中展示）
// 用法: node xhs_login_qr.js
// 行为: headless 打开登录页 → 截图二维码到 /tmp/xhs_login_qr.png → 保持运行轮询直到真登录
const fs = require('fs');
const { chromium, PROFILE } = require('./_deps.js');

const QROUT = '/tmp/xhs_login_qr.png';
fs.mkdirSync(PROFILE, { recursive: true });

const CANDIDATES = [
  '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
];
const exe = CANDIDATES.find(p => fs.existsSync(p));
if (!exe) { console.error('no browser'); process.exit(3); }

(async () => {
  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: false, executablePath: exe,
    viewport: { width: 1100, height: 900 }, locale: 'zh-CN',
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled'],
  });
  const page = ctx.pages()[0] || await ctx.newPage();
  try { await page.goto('https://www.xiaohongshu.com/login', { waitUntil: 'domcontentloaded', timeout: 30000 }); } catch (e) { console.log('goto warn:', e.message); }
  await page.waitForTimeout(9000);

  // 截图登录界面（含二维码）
  try {
    await page.screenshot({ path: QROUT, fullPage: false });
    console.log('QR_SAVED ' + QROUT);
  } catch (e) { console.log('screenshot fail:', e.message); }

  // 真登录判据：出现 SSO 会话类 cookie（游客只有 web_session/a1/webId）
  const LOGIN_COOKIES = ['customer-sso-sid', 'access-token-creator.xiaohongshu.com', 'x-user-id-creator.xiaohongshu.com', 'galaxy_creator_session_id'];
  let logged = false;
  for (let i = 0; i < 300; i++) {
    const cookies = await ctx.cookies();
    const hit = cookies.find(c => LOGIN_COOKIES.includes(c.name) && c.value);
    if (hit) { console.log('LOGIN_DETECTED cookie=' + hit.name); logged = true; break; }
    await new Promise(r => setTimeout(r, 2000));
  }
  if (logged) { console.log('已登录，保存会话'); await new Promise(r => setTimeout(r, 2000)); }
  else console.log('TIMEOUT 未检测到登录');
  console.log(logged ? 'PROFILE_SAVED ' + PROFILE : 'PROFILE_KEPT ' + PROFILE);
  await ctx.close();
})();
