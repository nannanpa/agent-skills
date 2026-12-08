// 通用正文抓取（site-fetch-distill 第 4 层：真浏览器渲染后取 innerText）
// 用法: node grab_page_text.js <url> [输出文件] [等待毫秒]
// 依赖: playwright-core + 本机 Chrome/Edge
const fs = require('fs');
const { chromium } = require('./_deps.js');

const url = process.argv[2];
const out = process.argv[3];
const wait = parseInt(process.argv[4] || '3500', 10);
if (!url) { console.error('usage: node grab_page_text.js <url> [outfile] [wait_ms]'); process.exit(1); }

const CANDIDATES = [
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
];
const exe = CANDIDATES.find(p => fs.existsSync(p));
if (!exe) { console.error('no Chrome/Edge found'); process.exit(3); }

(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: exe, args: ['--no-sandbox', '--disable-blink-features=AutomationControlled'] });
  const ctx = await browser.newContext({
    userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    viewport: { width: 1366, height: 900 }, locale: 'zh-CN',
  });
  const page = await ctx.newPage();
  try { await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 }); } catch (e) { console.error('goto warn:', e.message); }
  await page.waitForTimeout(wait);
  const title = await page.title();
  const text = (await page.evaluate(() => document.body ? document.body.innerText : '')).trim();
  const lines = text.split('\n').filter(s => s.trim());
  console.log(JSON.stringify({ url, title, chars: text.length, lines: lines.length, head: text.slice(0, 400) }, null, 2));
  if (out) { fs.writeFileSync(out, text); console.log('saved', out); }
  await browser.close();
})();
