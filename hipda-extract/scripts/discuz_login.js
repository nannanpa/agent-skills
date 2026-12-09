// HiPDA 论坛登录：前台 Edge + 安全提问，同会话填完（避开手机浏览器 session 被清的坑）
// 用法: node discuz_login.js <用户名> <密码> <安全提问问题名> <答案> <目标URL> [输出文件]
// 凭据只在命令行传入，不写进技能文件；登录态保存在 profile 供后续脚本复用
const fs = require('fs');
const { loadPlaywright, PROFILE, EDGE, assertEnv } = require('./_env');
const { chromium } = loadPlaywright();

const [username, password, questionName, answer, targetUrl, outFile] = process.argv.slice(2);
if (!username || !password || !questionName || !answer || !targetUrl) {
  console.error('用法: node discuz_login.js <用户名> <密码> <问题名> <答案> <目标URL> [输出文件]');
  process.exit(2);
}
// Discuz 7.x 固定 7 问，questionid 从 1 起
const QIDS = {
  '母亲的名字': '1', '爷爷的名字': '2', '父亲出生的城市': '3',
  '您其中一位老师的名字': '4', '您个人计算机的型号': '5',
  '您最喜欢的餐馆名称': '6', '驾驶执照的最后四位数字': '7'
};
const qid = QIDS[questionName];
if (!qid) { console.error('未知问题名，可选:', Object.keys(QIDS).join(' / ')); process.exit(2); }

(async () => {
  assertEnv();
  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: false,
    executablePath: EDGE,
    viewport: { width: 1280, height: 900 }, locale: 'zh-CN',
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled']
  });
  const page = ctx.pages()[0] || await ctx.newPage();
  await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(e => console.log('goto warn', e.message));
  await page.waitForTimeout(1500);

  const needLogin = await page.evaluate(() => /您还未登录|无权访问该版块/.test(document.body.innerText));
  if (needLogin) {
    await page.fill('input[name=username]', username);
    await page.fill('input[name=password]', password);
    await page.selectOption('select[name=questionid]', qid);
    await page.fill('input[name=answer]', answer);
    const cb = page.locator('input[name=cookietime]');
    if (await cb.count() && !(await cb.isChecked())) await cb.check();
    console.log('FILLING: qid=' + qid + ' (' + questionName + ')');
    await Promise.all([
      page.waitForNavigation({ waitUntil: 'domcontentloaded', timeout: 20000 }).catch(() => {}),
      page.locator('input[type=submit], button[type=submit], #loginbtn, .loginbtn').first().click().catch(e => console.log('click warn', e.message))
    ]);
    await page.waitForTimeout(1800);
    const body = await page.evaluate(() => document.body.innerText.slice(0, 600));
    console.log('AFTER_LOGIN:', body.replace(/\s+/g, ' ').slice(0, 200));
    if (/您还未登录|无权访问该版块/.test(body) || /安全提问.*(错误|不正确)|回答错误|答案错误|密码错误/.test(body)) {
      console.log('LOGIN_FAILED');
      await page.screenshot({ path: '/tmp/4d4y_login_fail.png' });
      await ctx.close(); process.exit(1);
    }
    console.log('LOGIN_OK');
  } else {
    console.log('ALREADY_LOGGED_IN');
  }

  await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(() => {});
  await page.waitForTimeout(1800);
  const result = await page.evaluate(() => ({
    url: location.href, title: document.title, len: document.body.innerText.length,
    wall: /您还未登录|无权访问该版块/.test(document.body.innerText),
    body: document.body.innerText
  }));
  console.log('RESULT:', JSON.stringify({ url: result.url, title: result.title, len: result.len, wall: result.wall }));
  const out = outFile || '/tmp/4d4y_note.txt';
  fs.writeFileSync(out, result.body, 'utf8');
  console.log('SAVED:', out, result.len + ' chars');
  await ctx.close();
})().catch(e => { console.error('FATAL', e.message); process.exit(1); });
