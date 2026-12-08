// 快手作品提取：短链 302 → 移动分享页 SSR（文案/作者/互动数/MP4 直出）
// 用法: node kuaishou_fetch.js <v.kuaishou.com短链或完整分享URL> [输出JSON]
// 第 1 层即可，无需浏览器/登录。实测 2026-12-05。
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

(async () => {
  let url = arg;
  // v.kuaishou.com/<code> 补 https
  if (!/^https?:/.test(url)) url = 'https://' + url;
  const r = await get(url);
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
  fs.writeFileSync(out, JSON.stringify(result, null, 2));
  console.log('CAPTION:', caption);
  console.log('AUTHOR:', result.author, '| VIEWS:', result.view_count, '| LIKES:', result.like_count);
  console.log('MP4_COUNT:', mp4s.length);
  console.log('SAVED', out);
})().catch(e => { console.error('FATAL', e.message); process.exit(1); });
