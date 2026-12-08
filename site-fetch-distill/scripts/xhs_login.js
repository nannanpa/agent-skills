// ⚠️ 探路遗留 · 失败方案，仅留作参考；勿运行、勿当现行版。
// 现行版：xhs_login_sms.js（发码→等用户口述验证码→填码→登录→读，同会话走完）。
// 详见 scripts/README.md「探路遗留」表。
// 小红书专用登录会话（独立 profile，供 site-fetch-distill 复用）
// 用法: node xhs_login.js
// 行为: 开有界面窗口 → 打开小红书 → 轮询 cookie 直到登录成功 → 保存 profile 后关闭
const fs = require('fs');
const { chromium, PROFILE } = require('./_deps.js');

fs.mkdirSync(PROFILE, { recursive: true });

const CANDIDATES = [
  '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
];
const exe = CANDIDATES.find(p => fs.existsSync(p));
if (!exe) { console.error('no browser'); process.exit(3); }

(async () => {
  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: false,
    executablePath: exe,
    viewport: { width: 1200, height: 900 },
    locale: 'zh-CN',
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled'],
  });
  const page = ctx.pages()[0] || await ctx.newPage();
  try { await page.goto('https://www.xiaohongshu.com/explore', { waitUntil: 'domcontentloaded', timeout: 30000 }); } catch (e) { console.log('goto warn:', e.message); }
  console.log('WINDOW_OPEN — 请在弹出的窗口扫码登录（最多等 15 分钟，判据=出现「创作中心」）');

  // 判据修正（2026-12-05）：游客也会拿到 web_session，不能用 cookie 判登录。
  // 改用页面特征：出现「创作中心」或右上角头像，且不再出现「扫码登录/手机号登录」。
  let logged = false;
  for (let i = 0; i < 300; i++) {
    try {
      const html = await page.content();
      const hasCreator = html.includes('创作中心') || html.includes('发布笔记');
      const hasLoginBtn = html.includes('扫码登录') || html.includes('手机号登录');
      if (hasCreator && !hasLoginBtn) { console.log('LOGIN_DETECTED 页面出现「创作中心」，确认为真登录'); logged = true; break; }
    } catch (e) {}
    await new Promise(r => setTimeout(r, 3000));
  }
  if (logged) {
    console.log('已登录，3 秒后关闭窗口并保存会话');
    await new Promise(r => setTimeout(r, 3000));
    console.log('PROFILE_SAVED ' + PROFILE);
  } else {
    console.log('TIMEOUT — 未检测到登录，窗口关闭（profile 仍保留，可重跑）');
  }
  await ctx.close();
})();
