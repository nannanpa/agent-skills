// 用已保存的小红书会话读笔记（site-fetch-distill 登录态复用）
// 用法: node xhs_read.js <笔记URL或ID> [输出文件]
const fs = require('fs');
const { chromium, PROFILE, findBrowser, guiUnavailable } = require('./_deps.js');

const arg = process.argv[2];
const out = process.argv[3];
if (!arg) { console.error('usage: node xhs_read.js <url|note_id> [out]'); process.exit(1); }
const url = /^https?:/.test(arg) ? arg : `https://www.xiaohongshu.com/explore/${arg}`;

const exe = findBrowser(true);
if (!exe) { console.error('未找到本机 Edge/Chrome（可设 EDGE_PATH 或 BROWSER_PATH），无法启动'); process.exit(3); }
if (guiUnavailable()) { console.error('NO_GUI 小红书读取需前台有头浏览器，当前无图形界面（Linux 无 DISPLAY）；请在有桌面的机器运行，或直接提供笔记原文'); process.exit(7); }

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
