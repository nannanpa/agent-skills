// draft 起草模式：把「素材 → 起草包」的确定性部分自动化，写作与配图由 AI 完成后填回
// 用法: node draft_compose.js <配置.json>
// 配置字段:
//   topic   : 主题名（用于日志匹配与文件命名）
//   logs    : 工作日志路径数组（一手素材，从中抽真实时间线）
//   repo    : GitHub 仓库 URL（可选，实抓核对，不靠口述）
//   out     : 起草包输出目录（必须新建或空，不覆盖已有成果）
//   images  : 期望配图主题数组（可选，默认生成线稿方向需求清单）
// 产出: 文案.md（骨架）／素材时间线.md／links.md／配图需求.md
// 边界: 不发帖、不保存、不提交；不编造版本号/数据；抓不到的一律标「未核」
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const cfgPath = process.argv[2];
if (!cfgPath) { console.error('用法: node draft_compose.js <配置.json>'); process.exit(2); }
const cfg = JSON.parse(fs.readFileSync(cfgPath, 'utf8'));
const { topic, logs = [], repo = '', out, images = [] } = cfg;
if (!topic || !out) { console.error('配置缺 topic 或 out'); process.exit(2); }
if (fs.existsSync(out) && fs.readdirSync(out).length) { console.error('输出目录非空，拒绝覆盖:', out); process.exit(2); }
fs.mkdirSync(out, { recursive: true });

const stamp = new Date().toISOString().replace('T', ' ').slice(0, 19) + ' UTC';

// ---- 1. 日志素材归集：按主题匹配标题行与内容行，记录来源文件＋行号 ----
const keyword = String(topic).toLowerCase().replace(/\s|-|_/g, '');
const hits = [];
for (const log of logs) {
  if (!fs.existsSync(log)) { console.log('LOG_MISS:', log); continue; }
  const lines = fs.readFileSync(log, 'utf8').split('\n');
  let section = '';
  lines.forEach((line, i) => {
    if (/^#{1,3}\s/.test(line)) section = line.replace(/^#+\s*/, '').trim();
    const norm = line.toLowerCase().replace(/\s|-|_/g, '');
    // 标题行本身不算素材（下方内容行已带 section 名）；只收正文行
    if (/^#{1,3}\s/.test(line)) return;
    if (norm.includes(keyword) || section.toLowerCase().replace(/\s|-|_/g, '').includes(keyword)) {
      const text = line.trim();
      if (text) hits.push({ file: log, line: i + 1, section, text });
    }
  });
}
// 去重（同一行只留一次），按文件+行号排序
const seen = new Set();
const materials = hits.filter(h => {
  const k = h.file + ':' + h.line;
  if (seen.has(k)) return false;
  seen.add(k); return true;
}).sort((a, b) => a.file.localeCompare(b.file) || a.line - b.line);

const timeline = [
  `# ${topic} · 素材时间线`,
  '',
  `> 归集时间：${stamp}｜来源：${logs.length} 份工作日志（一手素材）`,
  `> 命中条目：${materials.length} 条。以下原文如实摘录，未改写；写作时每条须可回指文件与行号。`,
  '',
  ...materials.map(h => `- [${path.basename(h.file)}:${h.line}]（${h.section}）${h.text}`),
  '',
  materials.length ? '' : '> 日志未命中该主题，写作时不得脑补开发过程，按需向用户补素材。',
  ''
].join('\n');
fs.writeFileSync(path.join(out, '素材时间线.md'), timeline, 'utf8');

// ---- 2. GitHub 实抓核对（curl 抓 HTML 元数据，不启浏览器、不碰论坛登录态）----
function checkRepo() {
  if (!repo) return { status: '未提供', url: '', title: '', desc: '', updated: '' };
  try {
    const html = execFileSync('curl', ['-sL', '--max-time', '20', '-A', 'Mozilla/5.0', repo],
      { encoding: 'utf8', maxBuffer: 8 * 1024 * 1024, timeout: 25000 });
    if (!html || html.length < 100) return { status: '未核（页面为空）', url: repo, title: '', desc: '', updated: '' };
    const pick = (re) => { const m = html.match(re); return m ? m[1].replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&') : ''; };
    return {
      status: '已核（curl 实抓页面元数据）', url: repo,
      title: pick(/<meta[^>]+property="og:title"[^>]+content="([^"]*)"/i) || pick(/<title>([^<]*)<\/title>/i),
      desc: pick(/<meta[^>]+name="description"[^>]+content="([^"]*)"/i),
      updated: pick(/<relative-time[^>]+datetime="([^"]*)"/i)
    };
  } catch (e) {
    return { status: '未核（抓取失败：' + String(e.message).slice(0, 80) + '）', url: repo, title: '', desc: '', updated: '' };
  }
}

const links = [
  '# 链接核对',
  '',
  `> 核对时间：${stamp}`,
  '> 二手材料：仓库页面为第三方来源，标注「未核」者不得作为必须级结论唯一支撑。',
  ''
].join('\n');
(() => {
  const r = checkRepo();
  const body = [
    links,
    `## 仓库：${r.url || '（未提供）'}`,
    '',
    `- 状态：${r.status}`,
    `- 标题：${r.title || '未核'}`,
    `- 描述：${r.desc || '未核'}`,
    `- 最近更新：${r.updated || '未核'}`,
    ''
  ].join('\n');
  fs.writeFileSync(path.join(out, 'links.md'), body, 'utf8');

  // ---- 3. 配图需求（线稿方向，不生成图片、不下载外链图）----
  const topics = images.length ? images : ['技能开发时间线', '关键卡点与转折', '成品结构示意'];
  const imgReq = [
    '# 配图需求',
    '',
    `> 生成时间：${stamp}`,
    '> 默认线稿方向（黑白线条／结构／明暗）——不依赖色彩辨识。图片由 AI 按需求生成，脚本不下载来源不明的图。',
    '> 每张图交付时须标注来源：AI 生成／用户截图／外链（外链须核版权）。',
    '',
    ...topics.map((t, i) => `## 图 ${i + 1}：${t}\n\n- 用途：待定（写作时填）\n- 风格：线稿／结构图\n- 来源：待定\n`)
  ].join('\n');
  fs.writeFileSync(path.join(out, '配图需求.md'), imgReq, 'utf8');

  // ---- 4. 文案骨架（故事性四段，留空位由 AI 填，不代写）----
  const draft = [
    `# ${topic} · 起草文案（骨架）`,
    '',
    `> 生成时间：${stamp}`,
    '> 这是骨架，不是成稿。四段按真实时间线写，不编造版本号与数据；写完过一遍去 AI 味。',
    '',
    '## 一、起因（为什么做）',
    '',
    '> 素材：见《素材时间线.md》，写作时回指具体日志行。',
    '',
    '## 二、卡点（遇到什么）',
    '',
    '> 素材：见《素材时间线.md》。',
    '',
    '## 三、转折（怎么解的）',
    '',
    '> 素材：见《素材时间线.md》。',
    '',
    '## 四、结果（做成了什么）',
    '',
    '> 素材：见《素材时间线.md》；仓库信息见《links.md》。',
    '',
    '## 链接',
    '',
    `- 仓库：${repo || '（待补）'}`,
    '',
    '## 边界',
    '',
    '- 本件是起草包，不发帖、不保存、不提交；发布动作由用户本人完成。',
    '- 引用他人内容须标出处；版本号、数据、时间无据则写「原文未给出」。',
    ''
  ].join('\n');
  fs.writeFileSync(path.join(out, '文案.md'), draft, 'utf8');

  console.log('MATERIALS:', materials.length, 'REPO:', r.status, 'IMAGES:', topics.length);
  console.log('SAVED:', out);
})();
