// ⚠️ 探路遗留 · 失败方案，仅留作参考；勿运行、勿当现行版。
// 现行版：xhs_login_sms.js（发码→等用户口述验证码→填码→登录→读，同会话走完）。
// 详见 scripts/README.md「探路遗留」表。
// 小红书扫码登录（前台版：窗口有真实画面，会弹系统通知，3 分钟内等扫码，随后立刻读一条笔记验证）
const fs = require('fs');
const { execSync } = require('child_process');
const { chromium, PROFILE } = require('./_deps.js');

fs.mkdirSync(PROFILE, { recursive: true });
const EDGE = '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge';
const NOTE = 'https://www.xiaohongshu.com/explore/6ae5fe31000000001200d7e4?xsec_token=CBdvSYjYtUP40Bkpfbit37a77Se_PS0PGsCNMNWSaLy6w=&xsec_source=pc_share';

(async () => {
  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: false, executablePath: EDGE,
    viewport: { width: 1100, height: 900 }, locale: 'zh-CN',
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled'],
  });
  const page = ctx.pages()[0] || await ctx.newPage();
  await page.goto('https://www.xiaohongshu.com/login', { waitUntil: 'domcontentloaded', timeout: 30000 });
  await page.waitForTimeout(9000);
  await page.screenshot({ path: '/tmp/xhs_login_qr.png' });
  console.log('窗口已开，二维码已截图 /tmp/xhs_login_qr.png');
  try {
    execSync(`osascript -e 'display notification "请在小红书窗口里扫码登录，3 分钟内有效" with title "site-fetch-distill"'`);
  } catch (e) {}

  let logged = false;
  for (let i = 0; i < 60; i++) {
    const cs = await ctx.cookies();
    if (cs.some(c => (c.name === 'customer-sso-sid' || c.name === 'access-token-creator.xiaohongshu.com') && c.value)) {
      logged = true; console.log('LOGIN cookie detected:', i * 3 + '+s'); break;
    }
    await new Promise(r => setTimeout(r, 3000));
  }
  if (!logged) console.log('未检测到登录 cookie，仍尝试读笔记…');

  await page.goto(NOTE, { waitUntil: 'domcontentloaded', timeout: 30000 }).catch(e => console.log('note goto warn:', e.message));
  await page.waitForTimeout(8000);
  const txt = (await page.evaluate(() => document.body ? document.body.innerText : '')).trim();
  const wall = /登录后推荐更懂你的笔记|手机号登录|安全限制/.test(txt);
  console.log('NOTE_READABLE', !wall, 'LEN', txt.length);
  console.log('--- 正文前 1500 字 ---');
  console.log(txt.slice(0, 1500));
  fs.writeFileSync('/tmp/xhs_note.txt', txt);
  await ctx.close();
  console.log('DONE');
})();
