// 门铃插件 v0.3.3 · 线程→会话绑定真跑反查
//
// 证明四件事（每件都有对照，避免假绿）：
//   ① 新线程首封投到当前活跃会话，绑定落盘；
//   ② 同线程后续来信投绑定会话，哪怕 primary/活跃指向别的会话；
//   ③ 绑定会话已不在活跃列表 → 改绑到当前活跃会话，注入语带提醒，状态落盘更新；
//   ④ 多线程各投各的会话，不串台。
//
// 用法（HOME 必须指到临时目录，否则会写脏真实 ~/.agent-bridge）：
//   HOME=$(mktemp -d) node test/verify-thread.mjs
//
// 退出码：0 全部通过；1 有断言不通过。
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { assertTempHome, freshHome } from './_home-guard.mjs';

assertTempHome();

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const SLUG = 'lb';

let bad = 0;
let total = 0;
let caseSeq = 0;

async function run(name, { agents = [], primary = '', bindings = null, letters = [] }) {
  // 每个场景一个全新临时 HOME；绝不在任何 `.agent-bridge` 上做递归删除/改名类操作
  const home = freshHome(`thread-${name}`);
  process.env.HOME = home;
  const { apply } = await import(`../index.js?case=thread-${encodeURIComponent(name)}-${++caseSeq}`);
  const LOG_DIR = join(home, '.agent-bridge');
  const LOG_FILE = join(LOG_DIR, 'doorbell.log');
  const PRIMARY = join(LOG_DIR, 'primary.json');
  const BINDINGS = join(LOG_DIR, 'thread-bindings.json');
  mkdirSync(LOG_DIR, { recursive: true });

  const root = mkdtempSync(join(tmpdir(), `abthread-${name}-`));
  const ws = join(root, 'ws');
  const inbox = join(ws, SLUG);
  mkdirSync(inbox, { recursive: true });
  writeFileSync(join(LOG_DIR, `${SLUG}.identity`), JSON.stringify({ slug: SLUG, ws, created: new Date().toISOString() }));
  if (primary) writeFileSync(PRIMARY, `${JSON.stringify({ schema: 1, primary, updated: new Date().toISOString() })}\n`);
  if (bindings) {
    writeFileSync(BINDINGS, `${JSON.stringify({ schema: 1, seedVersion: '0.3.3', bindings })}\n`);
  }

  const woken = [];
  const agentObjs = agents.map((id) => ({
    id,
    status: 'idle',
    followup: (m) => woken.push({ to: id, m }),
    steer: (m) => woken.push({ to: id, m }),
  }));
  const disposers = [];
  const ctx = {
    agents: { list: () => agentObjs },
    on: () => {},
    effect: (fn) => {
      const dispose = fn();
      if (typeof dispose === 'function') disposers.push(dispose);
      return () => {};
    },
  };
  apply(ctx, { endpoint: SLUG, mode: 'active', debounceMs: 20, maxNags: 3 });
  await sleep(120);
  for (const { file, thread } of letters) {
    writeFileSync(join(inbox, file), `〔线程〕${thread}\n〔类型〕派发\nBODY-MUST-NOT-LEAK\n`);
  }
  await sleep(600);

  const log = existsSync(LOG_FILE) ? readFileSync(LOG_FILE, 'utf8') : '';
  let state = null;
  try { state = JSON.parse(readFileSync(BINDINGS, 'utf8')); } catch {}
  const texts = (to) => woken.filter((w) => w.to === to).map((w) => w.m.content[0].text);
  for (const d of disposers) d();
  rmSync(root, { recursive: true, force: true });
  return { woken, log, state, texts };
}

function check(name, ok, detail = '') {
  total += 1;
  console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${name}${ok || !detail ? '' : `（${detail}）`}`);
  if (!ok) bad += 1;
}

console.log('\n===== 线程→会话绑定反查（每个场景独立临时 HOME）=====');

// ① 新线程首封：投活跃会话并落盘
{
  console.log('\n--- 场景 new：新线程首封 ---');
  const r = await run('new', {
    agents: ['session-main', 'session-other'],
    primary: 'session-main',
    letters: [{ file: 'lb-2026-12-16-new-a.md', thread: 'thread-new' }],
  });
  check('首封投到活跃会话 session-main', r.woken.length === 1 && r.woken[0].to === 'session-main', JSON.stringify(r.woken.map((w) => w.to)));
  check('绑定落盘 thread-new → session-main', r.state?.bindings?.['thread-new'] === 'session-main', JSON.stringify(r.state?.bindings?.['thread-new']));
  check('存量线程初始绑定来自迁移种子', r.state?.bindings?.['task-20261215-doorbell-v032'] === 'session-07b29ba8-6fc2-4cc1-8c79-606d3b53747c');
  check('注入语不带信件正文', r.texts('session-main').length === 1 && !r.texts('session-main')[0].includes('BODY-MUST-NOT-LEAK'));
}

// ② 已绑定线程：primary 切到别的会话也仍投绑定会话
{
  console.log('\n--- 场景 bound：同线程后续来信 ---');
  const r = await run('bound', {
    agents: ['session-main', 'session-other'],
    primary: 'session-other', // 模拟用户切走后的活跃会话
    bindings: { 'thread-bound': 'session-main' },
    letters: [{ file: 'lb-2026-12-16-bound-b.md', thread: 'thread-bound' }],
  });
  check('仍投绑定会话 session-main', r.woken.length === 1 && r.woken[0].to === 'session-main', JSON.stringify(r.woken.map((w) => w.to)));
  check('没有串到当前活跃 session-other', !r.woken.some((w) => w.to === 'session-other'));
  check('未改绑：状态仍是 session-main', r.state?.bindings?.['thread-bound'] === 'session-main');
}

// ③ 绑定会话消失：改绑当前活跃并带提醒
{
  console.log('\n--- 场景 rebind：绑定会话已归档/不存在 ---');
  const r = await run('rebind', {
    agents: ['session-main', 'session-other'],
    primary: 'session-other',
    bindings: { 'thread-gone': 'session-archived' },
    letters: [{ file: 'lb-2026-12-16-rebind-c.md', thread: 'thread-gone' }],
  });
  const text = r.texts('session-other').join('\n');
  check('改投当前活跃会话 session-other', r.woken.length === 1 && r.woken[0].to === 'session-other', JSON.stringify(r.woken.map((w) => w.to)));
  check('注入语带改绑提醒', /提醒：线程「thread-gone」原绑定会话 session-archived 已归档或不存在，已改绑到当前活跃会话 session-other/.test(text), text);
  check('状态改绑为 session-other', r.state?.bindings?.['thread-gone'] === 'session-other', JSON.stringify(r.state?.bindings?.['thread-gone']));
  check('日志记了改绑', r.log.includes('改绑 thread-gone: session-archived → session-other'));
}

// ④ 多线程不串台：两个线程分别进两个会话
{
  console.log('\n--- 场景 isolation：多线程互不串台 ---');
  const r = await run('isolation', {
    agents: ['session-main', 'session-other'],
    primary: 'session-other',
    bindings: { 'thread-a': 'session-main' },
    letters: [
      { file: 'lb-2026-12-16-a-d.md', thread: 'thread-a' },
      { file: 'lb-2026-12-16-b-e.md', thread: 'thread-b' },
    ],
  });
  const mainText = r.texts('session-main').join('\n');
  const otherText = r.texts('session-other').join('\n');
  check('thread-a 只进 session-main', mainText.includes('lb-2026-12-16-a-d.md') && !mainText.includes('lb-2026-12-16-b-e.md'));
  check('thread-b 只进 session-other', otherText.includes('lb-2026-12-16-b-e.md') && !otherText.includes('lb-2026-12-16-a-d.md'));
  check('新线程 thread-b 绑定落盘到当前活跃 session-other', r.state?.bindings?.['thread-b'] === 'session-other', JSON.stringify(r.state?.bindings?.['thread-b']));
}

console.log(`\n合计 ${total} 项，失败 ${bad} 项`);
console.log(bad === 0 ? '判定：全部通过' : '判定：不通过');
process.exit(bad === 0 ? 0 : 1);
