// HiPDA 索引归集：翻页抓 search.php 结果，从 DOM a[href] 提取 tid+标题+版块+作者+日期+回复数
// 用法: node discuz_harvest.js <UID>         <输出.json> [最大页数，默认 0=全部]  —— 单作者全量主题
//       node discuz_harvest.js new           <输出.json> [最大页数，默认 0=全部]  —— 全站最近 24 小时新帖（论坛「查看新帖」同款）
// 只做索引层，不读正文；正文用 discuz_read.js thread 按需读
// new 模式额外写一份 .md 列表（同 basename），供人工筛选
// 判据: 输出 threads 非空、tid 去重、THREADS_FOUND 与抓到条数同报
const fs = require('fs');
const { loadPlaywright, PROFILE, EDGE, assertEnv } = require('./_env');
const { chromium } = loadPlaywright();

const arg = process.argv[2];
const outFile = process.argv[3] || '/tmp/discuz_harvest.json';
const maxPages = Number(process.argv[4] || 0);
const BASE = 'https://www.4d4y.com/forum';
const isNew = arg === 'new';
const uid = isNew ? '' : arg;
// new：论坛官方「24 小时以内的新帖」按钮同款 srchfrom=86400，加 srchfid=all（全版块）＋orderby=dateline（按发帖时间倒序）
const startUrl = isNew
  ? `${BASE}/search.php?srchfrom=86400&srchfid=all&searchsubmit=yes&orderby=dateline`
  : `${BASE}/search.php?srchuid=${uid}&srchfid=all&srchfrom=0&searchsubmit=yes`;
if (!isNew && !/^\d+$/.test(uid || '')) { console.error('用法: node discuz_harvest.js <UID|new> <输出.json> [最大页数]'); process.exit(2); }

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
  await page.goto(startUrl, { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(e => console.log('goto warn', e.message));
  await page.waitForTimeout(1500);

  const all = [];
  let declared = 0, pagesDone = 0, seenPages = new Set();
  for (;;) {
    const r = await page.evaluate(() => {
      const body = document.body.innerText;
      const found = (body.match(/找到相关主题\s*(\d+)\s*个/) || [])[1] || '0';
      const rows = [];
      document.querySelectorAll('tr').forEach(tr => {
        // 同一 tid 可能有多个 a（图标链接 text 为空 + 标题链接有文字），取文字最长的那个
        const anchors = Array.from(tr.querySelectorAll('a[href*="viewthread.php?tid="]'));
        if (!anchors.length) return;
        const t = anchors.reduce((a, b) => ((b.innerText || '').length > (a.innerText || '').length ? b : a));
        const m = t.href.match(/[?&]tid=(\d+)/);
        if (!m) return;
        const forum = tr.querySelector('a[href*="forumdisplay.php?fid="]');
        const author = tr.querySelector('a[href*="space.php?uid="]');
        const text = (tr.innerText || '').replace(/\s+/g, ' ').trim();
        const date = (text.match(/\d{4}-\d{1,2}-\d{1,2}/) || [])[0] || '';
        const rc = (text.match(/(\d+)\s*\/\s*(\d+)/) || []);
        rows.push({
          tid: m[1],
          title: (t.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 150),
          href: `https://www.4d4y.com/forum/viewthread.php?tid=${m[1]}`,
          forum: (forum && forum.innerText || '').trim().slice(0, 60),
          author: (author && author.innerText || '').trim().slice(0, 40),
          date,
          replies: rc[1] || '', views: rc[2] || ''
        });
      });
      // 分页：优先取文字为「下一页」的链接；否则取 page=当前页+1
      const pager = Array.from(document.querySelectorAll('a[href*="searchid="][href*="page="]'))
        .map(a => ({ href: a.href, text: (a.innerText || '').trim(), page: Number((a.href.match(/[?&]page=(\d+)/) || [])[1] || 0) }))
        .filter(x => x.page > 0);
      const nx = pager.find(x => /下一页|next/i.test(x.text))
        || pager.find(x => x.page === 2 && !pager.some(y => y.text === '1'))
        || pager.reduce((a, b) => (b.page > a.page ? b : a), { href: '', page: 0 });
      return { found: Number(found), rows, next: nx.href, nextPage: nx.page, wall: /您还未登录|无权访问该版块/.test(body) };
    });
    if (r.wall) { console.log('LOGIN_WALL'); await ctx.close(); process.exit(1); }
    declared = r.found;
    pagesDone++;
    all.push(...r.rows);
    console.log('PAGE:', pagesDone, 'ROWS:', r.rows.length, 'NEXT:', r.nextPage);
    if (maxPages && pagesDone >= maxPages) break;
    if (!r.next || seenPages.has(r.next)) break;
    seenPages.add(r.next);
    await page.goto(r.next, { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(e => console.log('page warn', e.message));
    await page.waitForTimeout(900);
  }

  // 按 tid 去重
  const map = new Map();
  for (const t of all) if (!map.has(t.tid)) map.set(t.tid, t);
  const threads = Array.from(map.values());
  const now = new Date();
  const stamp = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
  fs.writeFileSync(outFile, JSON.stringify({
    mode: isNew ? 'new-24h' : 'author', uid, declared, pagesDone, unique: threads.length,
    fetchedAt: stamp, windowFrom: isNew ? '最近 24 小时（srchfrom=86400）' : '全部',
    threads
  }, null, 2), 'utf8');
  console.log('THREADS_FOUND:', declared, 'HARVESTED:', all.length, 'UNIQUE:', threads.length);
  console.log('SAVED:', outFile);

  // new 模式额外产出 Markdown 新帖列表，供人工筛选后交给技能提炼
  if (isNew) {
    const mdFile = outFile.replace(/\.json$/i, '') + '.md';
    const lines = [
      `# 4D4Y 24 小时新帖 · ${stamp}`,
      '',
      `- 抓取口径：全版块 srchfrom=86400（论坛「查看新帖」按钮同款），按发帖时间倒序`,
      `- 页面声明 ${declared} 条；去重后 ${threads.length} 条；翻页 ${pagesDone} 页`,
      `- 登录态：正常（无登录墙）｜二手材料：以下标题／时间来自论坛索引层，价值须读正文确认`,
      '',
      '## 新帖列表（人工筛选后，把有意义的链接交给本技能读帖提炼）',
      '',
      '| # | 标题 | 版块 | 作者 | 时间 | 回复/浏览 |',
      '|---|------|------|------|------|-----------|',
      ...threads.map((t, i) => `| ${i + 1} | [${String(t.title).replace(/\|/g, '\\|').slice(0, 80)}](${t.href}) | ${t.forum} | ${t.author} | ${t.date} | ${t.replies}/${t.views} |`)
    ];
    fs.writeFileSync(mdFile, lines.join('\n') + '\n', 'utf8');
    console.log('SAVED_MD:', mdFile);
  }
  await ctx.close();
})().catch(e => { console.error('FATAL', e.message); process.exit(1); });
