// 用已保存的小红书会话读笔记（site-fetch-distill 登录态复用）
// 用法: node xhs_read.js <笔记URL或ID> [输出文件]
const fs = require('fs');
const { chromium, PROFILE } = require('./_deps.js');

const arg = process.argv[2];
const out = process.argv[3];
if (!arg) { console.error('usage: node xhs_read.js <url|note_id> [out]'); process.exit(1); }
const url = /^https?:/.test(arg) ? arg : `https://www.xiaohongshu.com/explore/${arg}`;

const CANDIDATES = [
  '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
];
const exe = CANDIDATES.find(p => fs.existsSync(p));

(async () => {
  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: false, executablePath: exe, viewport: { width: 1280, height: 900 }, locale: 'zh-CN',
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled'],
  });
  const page = ctx.pages()[0] || await ctx.newPage();
  try { await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 30000 }); } catch (e) { console.error('goto warn:', e.message); }
  await page.waitForTimeout(6000);
  const title = await page.title();
  const text = (await page.evaluate(() => document.body ? document.body.innerText : '')).trim();
  const isLoginWall = /登录后推荐更懂你的笔记|手机号登录|获取验证码|安全限制|300012|当前网络存在风险/.test(text);
  console.log(JSON.stringify({
    title, logged_in_wall: isLoginWall, chars: text.length,
    head: text.slice(0, 600),
  }, null, 2));
  if (out && !isLoginWall) { fs.writeFileSync(out, text); console.log('saved', out); }
  await ctx.close();
})();
