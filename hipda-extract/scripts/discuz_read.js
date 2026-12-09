// HiPDA撷萃 · 读帖（现域名 4d4y.com）：复用已登录 Edge profile，读帖子正文或作者发帖列表
// 前置：profile 需已有登录态（首次用 discuz_login.js 或 Edge 自动填充登录一次）
// 用法:
//   帖子正文: node discuz_read.js thread <URL> [输出.txt]
//   作者列表: node discuz_read.js author <UID> [输出.txt]
//   页面外链: node discuz_read.js links <URL> [输出.json]  （从 a[href] 取真实地址，补 innerText 拿不到的锚点）
// 注意：4D4Y 是 GBK，但浏览器已解码，innerText 直接是 UTF-8
const fs = require('fs');
const { loadPlaywright, PROFILE, EDGE, assertEnv } = require('./_env');
const { chromium } = loadPlaywright();

const mode = (process.argv[2] || 'thread').toLowerCase();
const arg = process.argv[3];
const outFile = process.argv[4];
const BASE = 'https://www.4d4y.com/forum';
if (!arg) { console.error('用法: node discuz_read.js thread <URL> | author <UID> | links <URL>'); process.exit(2); }
const url = mode === 'author'
  ? `${BASE}/search.php?srchuid=${arg}&srchfid=all&srchfrom=0&searchsubmit=yes`
  : arg;

(async () => {
  assertEnv();
  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: false,
    executablePath: EDGE,
    viewport: { width: 1280, height: 900 }, locale: 'zh-CN',
    ignoreDefaultArgs: ['--use-mock-keychain', '--password-store=basic'],
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled']
  });
  const page = ctx.pages()[0] || await ctx.newPage();
  await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(e => console.log('goto warn', e.message));
  await page.waitForTimeout(1800);
  const r = await page.evaluate((withLinks) => {
    const body = document.body.innerText;
    const result = {
      url: location.href, title: document.title,
      len: body.length, body,
      wall: /您还未登录|无权访问该版块/.test(body)
    };
    if (withLinks) {
      result.links = Array.from(document.querySelectorAll('a[href]')).map(a => ({
        text: (a.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 120),
        href: a.href,
        title: a.title || ''
      }));
    }
    return result;
  }, mode === 'links');
  console.log('RESULT:', JSON.stringify({ url: r.url, title: r.title, len: r.len, wall: r.wall }));
  if (r.wall) {
    console.log('LOGIN_WALL: 需先在 profile 登录一次（discuz_login.js 或 Edge 自动填充）');
    await ctx.close(); process.exit(1);
  }
  const out = outFile || (mode === 'author' ? '/tmp/discuz_author.txt'
    : mode === 'links' ? '/tmp/discuz_links.json' : '/tmp/discuz_thread.txt');
  if (mode === 'links') {
    const external = r.links.filter(l => /^https?:/i.test(l.href)
      && !/(4d4y\.com|hi-pda\.com)/.test(l.href));
    fs.writeFileSync(out, JSON.stringify({ url: r.url, title: r.title, total: r.links.length, links: r.links }, null, 2), 'utf8');
    console.log('LINKS_TOTAL:', r.links.length, 'EXTERNAL:', external.length);
    console.log('LINKS_EXTERNAL:', JSON.stringify(external, null, 2));
    console.log('SAVED:', out);
  } else {
    fs.writeFileSync(out, r.body, 'utf8');
    console.log('SAVED:', out);
    if (mode === 'thread') {
      const floors = (r.body.match(/^\d+#$/gm) || []).length;
      console.log('FLOORS:', floors);
    } else {
      const found = (r.body.match(/找到相关主题\s*(\d+)\s*个/) || [])[1];
      console.log('THREADS_FOUND:', found || 'unknown');
    }
  }
  await ctx.close();
})().catch(e => { console.error('FATAL', e.message); process.exit(1); });
