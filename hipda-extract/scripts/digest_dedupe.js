#!/usr/bin/env node
/**
 * 跨日查重台账（B 层：查重 + 增量复核的机械部分）
 *
 * 读持久台账 digest-ledger.json（由 digest_commit.js 每日追加/更新），
 * 对本次标题候选打重复标记，给出「增量复核起点楼号」建议。
 *
 * 台账来源从 v1 的「全扫历史 md」改为 v2 的「读单一台账文件」：
 * 查重成本不再随天数增长，历史 md/raw 不再被消费（只作存档）。
 * 台账结构：{ version, byDate:[{date,cands,...}], ledger:{ tid -> info } }
 *
 * 判据全部来自台账自身记录（依据：x# 回指、｜回复/浏览｜），不自造门槛。
 *
 * 用法:
 *   node digest_dedupe.js <候选JSON> <台账JSON> <查重输出JSON> [今日日期 YYYY-MM-DD]
 *
 * 候选JSON 兼容两种形态：{threads:[...]} 或 [...]
 * 输出 JSON: { today, filesScanned, ledger, candidates:[{tid,_dup,_dupInfo}], summary }
 */
const fs = require('fs');

const [candsPath, ledgerPath, outPath, todayArg] = process.argv.slice(2);
if (!candsPath || !ledgerPath || !outPath) {
  console.error('用法: node digest_dedupe.js <候选JSON> <台账JSON> <查重输出JSON> [今日日期]');
  process.exit(2);
}

// ---- 1. 读候选 ----
const raw = JSON.parse(fs.readFileSync(candsPath, 'utf8'));
const cands = Array.isArray(raw) ? raw : (raw.threads || raw.candidates || []);
let today = todayArg;
if (!today && raw.fetchedAt) {
  const m = String(raw.fetchedAt).match(/^(\d{4})-(\d{1,2})-(\d{1,2})/);
  if (m) today = `${m[1]}-${String(m[2]).padStart(2,'0')}-${String(m[3]).padStart(2,'0')}`;
}
if (!today) {
  const n = new Date();
  today = `${n.getFullYear()}-${String(n.getMonth()+1).padStart(2,'0')}-${String(n.getDate()).padStart(2,'0')}`;
}

// ---- 2. 读持久台账（不再全扫 md）----
if (!fs.existsSync(ledgerPath)) {
  console.error('台账不存在：' + ledgerPath + '（首次运行请先执行迁移或从空台账 {} 起步）');
  process.exit(3);
}
const store = JSON.parse(fs.readFileSync(ledgerPath, 'utf8'));
const ledger = store.ledger || {};
const filesScanned = (store.byDate || []).filter(d => d.date !== today).length; // 等价口径：历史清单份数

// ---- 3. 对本次候选打重复标记 ----
let dupCount = 0;
const marked = cands.map(t => {
  const tid = String(t.tid);
  const e = ledger[tid];
  const replies = Number(String(t.replies).replace(/,/g,'')) || 0;
  if (!e) return { ...t, _dup: false };
  dupCount++;
  const hadMax = e.maxReplies !== null && e.maxReplies !== undefined;
  const delta = hadMax ? replies - e.maxReplies : null;
  // 曾入「别错过」才需要增量复核；曾入其余/未读档的按首次实读处理（上次没推荐过）
  const wasRecommended = (e.sections || []).includes('别错过');
  // 注意：raw 只抓第一页 50 楼，帖子总回复数≠可见楼层，不能用「依据+1」当增量起点。
  // 真正的增量判据由实读正文给出：citedFloors 之外的楼里，有没有新的第一手内容。
  return {
    ...t, _dup: true,
    _dupInfo: {
      ...e,
      deltaReplies: delta,
      worthRecheck: wasRecommended, // 是否进入增量复核流程（判据在正文层）
      verdict: !wasRecommended
        ? '上次未推荐（其余候选/未读正文），本次按首次实读处理'
        : ('曾推荐，需增量复核：读正文，比对 citedFloors=' + JSON.stringify(e.citedFloors) +
           ' 之外是否有新的一手内容；Mark/感谢/同向附和不算增量')
    }
  };
});

const out = { today, filesScanned, ledger, candidates: marked,
  summary: { ledgerSize: Object.keys(ledger).length, candidates: marked.length,
    dupCount, freshCount: marked.length - dupCount,
    dupNeedIncremental: marked.filter(t => t._dup && t._dupInfo.worthRecheck).length,
    dupFirstRead: marked.filter(t => t._dup && !(t._dupInfo.sections || []).includes('别错过')).length } };
fs.writeFileSync(outPath, JSON.stringify(out, null, 2));
console.log('DEDUPE:', JSON.stringify(out.summary), 'filesScanned=' + filesScanned, 'out=' + outPath);
console.log('重复候选（delta / 复核起点楼 / 上次档位）:');
marked.filter(t => t._dup).forEach(t => {
  const i = t._dupInfo;
  const d = i.deltaReplies === null ? 'n/a' : ((i.deltaReplies>0?'+':'') + i.deltaReplies);
  console.log('  ' + t.tid + ' | 上次 ' + i.lastDate + ' | ' + (i.sections||[]).join('/') +
    ' | 回指至 ' + (i.maxFloor==null?'n/a':i.maxFloor+'#') +
    ' | 回复 ' + (i.maxReplies==null?'n/a':i.maxReplies) + '→' + t.replies +
    ' (delta ' + d + ') | ' + i.verdict);
});
