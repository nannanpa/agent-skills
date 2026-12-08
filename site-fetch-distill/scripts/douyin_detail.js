// 抖音 aweme detail 抓取（site-fetch-distill 通路 C）
// 用法: node douyin_detail.js <aweme_id> [输出目录]
// 说明: 真浏览器执行页面 JS，只监听页面自己发出的 aweme/detail 请求；不构造请求、不逆向签名。
const fs = require('fs');
const path = require('path');
const { chromium } = require('./_deps.js');

const id = process.argv[2];
const outdir = process.argv[3] || process.cwd();
if (!id || !/^\d+$/.test(id)) { console.error('usage: node douyin_detail.js <numeric_aweme_id> [outdir]'); process.exit(1); }

// 浏览器候选：本机 Chrome → Edge → 报错
const CANDIDATES = [
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
];
const exe = CANDIDATES.find(p => fs.existsSync(p));
if (!exe) { console.error('未找到本机 Chrome/Edge，无法启动'); process.exit(3); }

(async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: exe,
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled'],
  });
  const ctx = await browser.newContext({
    userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0',
    viewport: { width: 1280, height: 900 },
  });
  const page = await ctx.newPage();
  let detail = null;
  page.on('response', async (r) => {
    if (r.url().includes('aweme/v1/web/aweme/detail/')) {
      try { detail = await r.json(); } catch (e) { /* 非 JSON 跳过 */ }
    }
  });
  try { await page.goto(`https://www.douyin.com/video/${id}`, { waitUntil: 'domcontentloaded', timeout: 45000 }); }
  catch (e) { console.error('goto warn:', e.message); }
  for (let i = 0; i < 40 && !detail; i++) await page.waitForTimeout(800);
  await browser.close();

  if (!detail || !detail.aweme_detail) {
    console.error('NO_DETAIL：未捕获到 detail 接口（可能被验证页拦截，或页面改版）');
    process.exit(2);
  }
  const out = path.join(outdir, 'aweme_detail.json');
  fs.writeFileSync(out, JSON.stringify(detail, null, 2));
  const a = detail.aweme_detail;
  console.log(JSON.stringify({
    desc: a.desc,
    author: a.author && a.author.nickname,
    duration_sec: a.video ? +(a.video.duration / 1000).toFixed(1) : null,
    statistics: a.statistics,
    play_urls: a.video && a.video.play_addr ? a.video.play_addr.url_list : [],
    saved: out,
  }, null, 2));
})();
