// 快手作品提取：短链 302 → 移动分享页 SSR（文案/作者/互动数/MP4 直出）
// 用法: node kuaishou_fetch.js <v.kuaishou.com短链或完整分享URL> [输出JSON]
// 第 1 层即可，无需浏览器/登录。实测 2026-12-05。
// 取页失败自动重试 3 次；解析后做产物非空校验，失败不写文件（2026-12-17）。
const https = require('https');
const fs = require('fs');
const arg = process.argv[2];
const out = process.argv[3] || '/tmp/ks_fetch.json';
if (!arg) { console.error('usage: node kuaishou_fetch.js <share-url> [out.json]'); process.exit(1); }
const UA_MOBILE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1';

function get(url, redirects = 0) {
  return new Promise((resolve, reject) => {
    const req = https.get(url, { headers: { 'User-Agent': UA_MOBILE } }, res => {
      if ([301, 302, 303, 307, 308].includes(res.statusCode) && res.headers.location && redirects < 6) {
        res.resume();
        const next = new URL(res.headers.location, url).href;
        console.log('REDIRECT', res.statusCode, '->', next.slice(0, 100));
        return resolve(get(next, redirects + 1));
      }
      let buf = '';
      res.setEncoding('utf8');
      res.on('data', c => buf += c);
      res.on('end', () => resolve({ status: res.statusCode, body: buf, finalUrl: url }));
    });
    req.on('error', reject);
    req.setTimeout(30000, () => req.destroy(new Error('timeout')));
  });
}


// 取页重试：网络错误/超时/非 2xx 最多尝试 3 次（退避 600ms、1200ms）；重定向不占重试次数。
// 重试耗尽打印 CODE_RETRY_EXHAUSTED 并非零退出，绝不写空产物。
async function getWithRetry(url) {
  let last;
  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      const r = await get(url);
      if (r.status >= 200 && r.status < 300) return r;
      last = new Error('HTTP_' + r.status);
      console.error('RETRY attempt=' + attempt + '/3 status=' + r.status);
    } catch (e) {
      last = e;
      console.error('RETRY attempt=' + attempt + '/3 error=' + e.message);
    }
    if (attempt < 3) await new Promise(ok => setTimeout(ok, 600 * attempt));
  }
  throw last;
}

(async () => {
  let url = arg;
  // v.kuaishou.com/<code> 补 https
  if (!/^https?:/.test(url)) url = 'https://' + url;
  let r;
  try { r = await getWithRetry(url); }
  catch (e) { console.error('CODE_RETRY_EXHAUSTED ' + e.message + ' 取页重试 3 次仍失败，不写产物'); process.exit(5); }
  console.log('FETCH', r.status, r.body.length, 'bytes |', r.finalUrl.slice(0, 120));
  const body = r.body;
  // 文案（JSON 字符串，需反转义）
  let caption = '';
  const m = body.match(/"caption":"((?:[^"\\]|\\.)*)"/);
  if (m) { try { caption = JSON.parse('"' + m[1] + '"'); } catch (e) { caption = m[1]; } }
  const pick = pat => { const x = body.match(pat); return x ? x[1] : ''; };
  const mp4s = [...new Set([...body.matchAll(/https:\/\/[^"\s\\]+?\.mp4\?[^"\s\\]+/g)].map(x => x[0].replace(/\\u002F/g, '/').replace(/\\\//g, '/')))];
  const result = {
    source_url: arg, final_url: r.finalUrl,
    photo_id: pick(/photoId=([A-Za-z0-9_]+)/) || pick(/"photoId":"?([A-Za-z0-9_]+)/),
    caption, author: pick(/"userName":"([^"]{1,60})"/),
    view_count: pick(/"viewCount":(\d+)/), like_count: pick(/"likeCount":(\d+)/),
    mp4_urls: mp4s, mp4_count: mp4s.length,
  };
  // 产物非空校验：页面过短或关键字段全空视为解析失败，不落盘。
  if (body.length < 1000 || (!result.caption && !result.photo_id && mp4s.length === 0)) {
    console.error('CODE_EMPTY_RESULT 页面过短或关键字段全空（body=' + body.length + 'B），不写产物'); process.exit(6);
  }
  fs.writeFileSync(out, JSON.stringify(result, null, 2));
  console.log('CAPTION:', caption);
  console.log('AUTHOR:', result.author, '| VIEWS:', result.view_count, '| LIKES:', result.like_count);
  console.log('MP4_COUNT:', mp4s.length);
  console.log('SAVED', out);
})().catch(e => { console.error('FATAL', e.message); process.exit(1); });
