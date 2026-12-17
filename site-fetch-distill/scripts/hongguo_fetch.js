// 红果短剧提取：分享短链 302 → SSR 落地页内嵌 pageData（整剧字段＋MP4 直链）
// 用法: node hongguo_fetch.js <novelquickapp.com/s/<code>短链或完整URL> [输出JSON]
// 第 1 层即可，无需浏览器/登录。实测 2026-12-08：真人短剧 video-pugc-share 与
// 漫剧 video-animation-share 两种落地页都通，整剧字段＋MP4 直出。
// 字段真源：落地页 <script data-fn-name="r" data-fn-args="..."> 里的 pageData（HTML 实体编码 JSON）。
// 取页失败自动重试 3 次；解析后做产物非空校验，失败不写文件（2026-12-17）。
const https = require('https');
const fs = require('fs');
const arg = process.argv[2];
const out = process.argv[3] || '/tmp/hongguo_fetch.json';
if (!arg) { console.error('usage: node hongguo_fetch.js <share-url> [out.json]'); process.exit(1); }
const UA_MOBILE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1';

function get(url, redirects = 0) {
  return new Promise((resolve, reject) => {
    const req = https.get(url, { headers: { 'User-Agent': UA_MOBILE } }, res => {
      if ([301, 302, 303, 307, 308].includes(res.statusCode) && res.headers.location && redirects < 6) {
        res.resume();
        const next = new URL(res.headers.location, url).href;
        console.log('REDIRECT', res.statusCode, '->', next.split('?')[0]);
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

// HTML 实体解码（落地页把 pageData 整段 JSON 编码进了 data-fn-args 属性）
function decodeEntities(s) {
  return s
    .replace(/&#x([0-9a-f]+);/gi, (_, h) => String.fromCodePoint(parseInt(h, 16)))
    .replace(/&#(\d+);/g, (_, d) => String.fromCodePoint(parseInt(d, 10)))
    .replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>').replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&');
}
const meta = (body, name) => {
  const m = body.match(new RegExp('<meta[^>]+(?:name|property)="' + name + '"[^>]+content="([^"]*)"', 'i'));
  return m ? decodeEntities(m[1]) : '';
};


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
  if (!/^https?:/.test(url)) url = 'https://' + url;
  let r;
  try { r = await getWithRetry(url); }
  catch (e) { console.error('CODE_RETRY_EXHAUSTED ' + e.message + ' 取页重试 3 次仍失败，不写产物'); process.exit(5); }
  console.log('FETCH', r.status, r.body.length, 'bytes |', r.finalUrl.split('?')[0]);
  const body = r.body;

  // pageData：data-fn-name="r" 的 data-fn-args（属性顺序可能变，故先定位标签再取属性）
  const tag = body.match(/<script[^>]*data-fn-name="r"[^>]*>/i);
  let pd = {};
  if (tag) {
    const am = tag[0].match(/data-fn-args="([^"]*)"/i);
    if (am) {
      try {
        const arr = JSON.parse(decodeEntities(am[1]));
        pd = (arr[2] && typeof arr[2] === 'object') ? arr[2] : {};
      } catch (e) { console.error('WARN pageData parse failed:', e.message); }
    }
  }
  if (!pd.series_data) console.error('WARN no series_data; page shape may have changed');

  const sd = pd.series_data || {};
  const pu = pd.pugc_data || {};
  const ogUrl = meta(body, 'og:url');
  const result = {
    source_url: arg,
    final_url: r.finalUrl,
    page_type: r.finalUrl.includes('video-animation-share') ? '漫剧(animation)' :
               r.finalUrl.includes('video-pugc-share') ? '真人短剧(pugc)' : 'unknown',
    video_id: (r.finalUrl.match(/video_id=(\d+)/) || [])[1] || '',
    title: sd.title || '',
    series_intro: sd.series_intro || meta(body, 'description'),
    category: sd.category || (sd.category_list || []).join('/'),
    serial_count: sd.serial_count || (function(){ var m = String((pu.text || [])[2] || '').match(/(\d+)\s*集/); return m ? parseInt(m[1], 10) : ''; })(),
    serial_count_text: sd.serial_count ? '' : ((pu.text || [])[2] || ''),
    play_cnt: sd.series_play_cnt || '',
    like_cnt: sd.like_count || '',
    comment_cnt: sd.comment_count || '',
    collection_cnt: sd.collection_count || '',
    popularity: sd.popularity || '',
    video_meta: sd.video_meta || {},
    author: pu.author ? { nickname: pu.author.nickname, user_id: pu.author.user_id } : null,
    pugc_text: pu.text || [],
    chapter_ids: pd.chapter_ids || [],
    play_url: sd.play_url ? decodeEntities(sd.play_url) : '',
    og_page_url: ogUrl,   // og:url 是页面自身 URL，非媒体直链；媒体直链只看 play_url
    cover: sd.series_cover || meta(body, 'og:image'),
    recommend_count: (pd.recommend_series || []).length,
  };
  // 产物非空校验：页面过短或关键字段全空视为解析失败，不落盘（避免拿空 JSON 去提炼）。
  if (body.length < 1000 || (!result.title && !result.play_url && !result.series_intro)) {
    console.error('CODE_EMPTY_RESULT 页面过短或关键字段全空（body=' + body.length + 'B），不写产物'); process.exit(6);
  }
  fs.writeFileSync(out, JSON.stringify(result, null, 2));
  console.log('TITLE:', result.title, '| TYPE:', result.page_type);
  console.log('AUTHOR:', result.author ? result.author.nickname : '(无 author 字段，漫剧常见)');
  console.log('PLAY:', result.play_cnt, 'LIKE:', result.like_cnt, 'COLLECT:', result.collection_cnt);
  console.log('PLAY_URL:', result.play_url ? result.play_url.slice(0, 90) + '...' : '(none)');
  console.log('SAVED', out);
})().catch(e => { console.error('FATAL', e.message); process.exit(1); });
