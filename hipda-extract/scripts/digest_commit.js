#!/usr/bin/env node
/**
 * 台账提交（v2）：当天清单生成后，把结果写回 digest-ledger.json，链路闭合。
 *
 * 从当天清单 md 反推：
 *   - byDate 追加一行当日统计（候选/泛词剔除/实读/未读/重复/复推/剔除/曾列）
 *   - ledger 增量更新：三档 tid 的档位、依据楼号、回复数（复推增量楼号也算已引用）
 * 幂等：同一天重复提交先移除该日旧行、再从 md 重算，不重复累积。
 * 不删历史 md、不动 raw——它们只作存档，不再被消费。
 *
 * 用法:
 *   node digest_commit.js <台账JSON> <当天清单md> [今日日期 YYYY-MM-DD]
 */
const fs = require('fs');

const [ledgerPath, mdPath, todayArg] = process.argv.slice(2);
if (!ledgerPath || !mdPath) {
  console.error('用法: node digest_commit.js <台账JSON> <当天清单md> [今日日期]');
  process.exit(2);
}

const md = fs.readFileSync(mdPath, 'utf8');
const lines = md.split('\n');

// ---- 日期：参数优先，否则从 md 头部「抓取日期」取 ----
let today = todayArg;
if (!today) {
  const m = md.match(/(20\d{2})-(\d{2})-(\d{2})/);
  if (m) today = m[0];
}
if (!today) { console.error('无法推断日期，请传今日日期参数'); process.exit(2); }

// ---- 读台账（不存在则从空起步）----
const store = fs.existsSync(ledgerPath)
  ? JSON.parse(fs.readFileSync(ledgerPath, 'utf8'))
  : { version: 2, byDate: [], ledger: {} };
store.byDate = store.byDate || [];
store.ledger = store.ledger || {};
store.version = 2;

// ---- 1. 解析头部统计行 ----
const num = (s) => { const m = String(s).match(/\d+/); return m ? Number(m[0]) : null; };
const pick = (re) => { const m = md.match(re); return m ? num(m[1]) : null; };
const stat = {
  date: today,
  cands:          pick(/标题候选\s*(\d+)/),
  genericRemoved: pick(/泛词剔除\s*(\d+)/),
  read:           pick(/实读\s*(\d+)/),
  unread:         pick(/未读正文\s*(\d+)/),
  dup:            pick(/重复\s*(\d+)/),
  repush:         pick(/复推有增量\s*(\d+)/),
  cut:            pick(/复推无增量剔除\s*(\d+)/),
  everlisted:     pick(/第三档标注曾列\s*(\d+)/),
  committedAt: new Date().toISOString(),
};
// 幂等：移除同日旧行再追加
store.byDate = store.byDate.filter(d => d.date !== today);
store.byDate.push(stat);
store.byDate.sort((a,b) => String(a.date).localeCompare(String(b.date)));

// ---- 2. 从三档反推 tid 明细 ----
const ledger = store.ledger;
let section = '';
let touched = 0;
for (const line of lines) {
  if (/^##\s*别错过/.test(line)) { section = '别错过'; continue; }
  if (/^##\s*其余候选/.test(line)) { section = '其余候选'; continue; }
  if (/^##\s*标题命中未读正文/.test(line)) { section = '未读正文'; continue; }
  if (/^##\s*跨日查重说明/.test(line)) { section = '查重说明'; continue; }
  const tm = line.match(/viewthread\.php\?tid=(\d+)/);
  if (!tm) continue;
  const tid = tm[1];
  const rm = section === '别错过' ? line.match(/｜([\d,]+)\/([\d,]+)｜/) : null;
  const replies = rm ? Number(rm[1].replace(/,/g,'')) : null;
  const views   = rm ? Number(rm[2].replace(/,/g,'')) : null;
  let floors = [];
  if (section === '别错过') {
    const em = line.match(/依据[：:]\s*([^\n]*)/);
    if (em) floors.push(...[...em[1].matchAll(/(\d+)#/g)].map(x => Number(x[1])));
    const im = line.match(/增量\s*([^\n｜]*)/);
    if (im) floors.push(...[...im[1].matchAll(/(\d+)#/g)].map(x => Number(x[1])));
    floors = [...new Set(floors)].sort((a,b)=>a-b);
  }
  const maxFloor = floors.length ? Math.max(...floors) : null;
  const titleMatch = line.match(/^\s*-\s+\[((?:\\.|[^\\\]])*)\]/);
  const title = titleMatch ? titleMatch[1].replace(/\\\[/g,'[').replace(/\\\]/g,']') : '';

  if (!ledger[tid]) {
    ledger[tid] = { tid, title, firstDate: today, lastDate: today,
      sections: [section], citedFloors: floors.slice(), maxFloor,
      maxReplies: replies, maxViews: views, seenDates: [today] };
  } else {
    const e = ledger[tid];
    e.lastDate = (today > e.lastDate) ? today : e.lastDate;
    e.firstDate = (today < e.firstDate) ? today : e.firstDate;
    if (!e.sections.includes(section)) e.sections.push(section);
    if (!e.seenDates.includes(today)) e.seenDates.push(today);
    for (const f of floors) if (!e.citedFloors.includes(f)) e.citedFloors.push(f);
    e.citedFloors.sort((a,b)=>a-b);
    e.maxFloor = (maxFloor === null) ? e.maxFloor : Math.max(e.maxFloor || 0, maxFloor);
    e.maxReplies = (replies === null) ? e.maxReplies : Math.max(e.maxReplies || 0, replies);
    e.maxViews = (views === null) ? e.maxViews : Math.max(e.maxViews || 0, views);
    if (!e.title && title) e.title = title;
  }
  touched++;
}

store.lastCommit = today;
fs.writeFileSync(ledgerPath, JSON.stringify(store, null, 2));
console.log('COMMIT:', JSON.stringify({ date: today, stat, touchedTids: touched,
  ledgerSize: Object.keys(ledger).length, byDateRows: store.byDate.length }));
