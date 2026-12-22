// 门铃插件 v0.2.0 · 「本端是谁、收件箱在哪」的真跑反查
//
// 为什么要这个脚本：单测只证明 resolveEndpoint 这个纯函数的判定，
// 证明不了「插件真的按 identity 找到自己的格子、并且不去盯别人的格子」。
// 这里用真实 apply() + mock ctx 逐场景实跑，每个场景都要有反面对照（缺一结论不成立）。
//
// ⚠️ 边界：这里的 mock ctx 模拟的是 DSH 宿主 API（agents.list／steer／followup），
// 证明的是「端点解析对不对」，**不证明**这套机制能在别的宿主上用——WB 端没有这套服务。
//
// 用法（HOME 必须指到临时目录，否则会写脏真实的 ~/.agent-bridge/doorbell.log）：
//   HOME=$(mktemp -d) node test/verify-endpoint.mjs
//
// 五个场景：
//   unique      只有一份 identity、未配端点 → 自动采用，信它那格能叫醒
//   configured  两份 identity、配了 lb → 只盯 lb 那格；信落在 wb 那格【不】叫醒
//   ambiguous   两份 identity、未配 → 不猜，不挂铃，落信也不叫
//   miss        配了 dsh 但本机没有该 identity → 不挂铃，不回落任何路径
//   none        本机没有任何 identity → 不挂铃，提示先跑 init
//
// 退出码：0 全部通过；1 有场景不通过（贴出实际日志行）。
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { assertTempHome, freshHome } from './_home-guard.mjs';

assertTempHome();

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const MAIN = 'session-main';

let bad = 0;
let caseSeq = 0;

/** 跑一个场景：造 identity → 挂铃 → 落信 → 看日志 */
async function run(name, { identities = {}, endpoint = '', letters = {} }) {
  // 每个场景一个全新临时 HOME，不在任何 `.agent-bridge` 上做删除/改名类目录操作
  const home = freshHome(name);
  process.env.HOME = home;
  const { apply } = await import(`../index.js?case=${encodeURIComponent(name)}-${++caseSeq}`);
  const LOG_DIR = join(home, '.agent-bridge');
  const LOG_FILE = join(LOG_DIR, 'doorbell.log');
  mkdirSync(LOG_DIR, { recursive: true });

  const root = mkdtempSync(join(tmpdir(), `abep-${name}-`));
  const ws = join(root, 'ws');
  mkdirSync(ws, { recursive: true });
  for (const [slug] of Object.entries(identities)) {
    mkdirSync(join(ws, slug), { recursive: true });
    writeFileSync(join(LOG_DIR, `${slug}.identity`), JSON.stringify({ slug, ws, created: new Date().toISOString() }));
  }

  // v0.5.0：无绑定新线程会新建，不再选“唯一候选”→ 端点测试预先绑定 t → MAIN。
  writeFileSync(join(LOG_DIR, 'thread-bindings.json'),
    `${JSON.stringify({ schema: 1, seedVersion: '0.3.3', bindings: { t: MAIN } })}\n`);

  const woken = [];
  const agent = {
    id: MAIN,
    status: 'idle',
    session: { id: MAIN, header: { id: MAIN, cwd: ws } },
    followup: (m) => woken.push(m),
    steer: (m) => woken.push(m),
  };
  const disposers = [];
  const ctx = {
    agents: { list: () => [agent] },
    on: () => {},
    effect: (fn) => {
      const dispose = fn();
      if (typeof dispose === 'function') disposers.push(dispose);
      return () => {};
    },
  };
  apply(ctx, { endpoint, mode: 'active', debounceMs: 20, maxNags: 3 });
  await sleep(120);

  // 落信：键是端点名（落在那一格），值是文件名
  for (const [slug, file] of Object.entries(letters)) {
    mkdirSync(join(ws, slug), { recursive: true });
    writeFileSync(join(ws, slug, file), '〔线程〕t\n〔类型〕派发\nBODY-MUST-NOT-LEAK\n');
  }
  await sleep(500);

  const log = existsSync(LOG_FILE) ? readFileSync(LOG_FILE, 'utf8') : '';
  const text = (woken[0]?.content?.[0]?.text ?? '').replace(/\n/g, ' ');
  for (const d of disposers) d();
  rmSync(root, { recursive: true, force: true });
  return { log, woke: woken.length, text, lines: log.trim().split('\n').filter(Boolean) };
}

const cases = [];

// 1) 唯一 identity，未配端点：开箱即用
{
  const r = await run('unique', { identities: { lb: {} }, letters: { lb: 'lb-2026-12-03-hello.md' } });
  cases.push(['unique', [
    ['自动采用唯一端点 lb', r.log.includes('端点=lb（本机仅此一个 identity，自动采用）')],
    ['收件箱 = ws/lb', r.log.includes(`${join('ws', 'lb')}`)],
    ['落信即叫醒', r.woke === 1 && r.log.includes('woke=session-main')],
    ['叫醒语给出本端命令 bridge.py lb', r.text.includes('bridge.py lb')],
    ['叫醒语不带正文（正文标记不出现）', !r.text.includes('BODY-MUST-NOT-LEAK')],
  ], r]);
}

// 2) 两份 identity、配了 lb：只盯自己那格——关键的反面对照
{
  const r = await run('configured', {
    identities: { lb: {}, wb: {} },
    endpoint: 'lb',
    letters: { wb: 'dsh-2026-12-03-not-mine.md' }, // 信落在别人格子里
  });
  const none = r.woke === 0 && !r.log.includes('woke=');
  cases.push(['configured', [
    ['端点取自配置', r.log.includes('端点=lb（配置指定）')],
    ['只盯 ws/lb', r.log.includes(`${join('ws', 'lb')}`)],
    ['信落在 wb 那格不叫醒（不串线）', none],
  ], r]);
}
{
  // 同配置，信落到自己那格：必须叫——证明上一格不是「整个都不响」
  const r = await run('configured-own', {
    identities: { lb: {}, wb: {} },
    endpoint: 'lb',
    letters: { lb: 'wb-2026-12-03-mine.md' },
  });
  cases.push(['configured-own', [
    ['信落在自己那格叫醒', r.woke === 1 && r.log.includes('woke=session-main')],
    ['发端名不参与判定（wb 发的信 lb 也收）', r.text.includes('wb-2026-12-03-mine.md')],
  ], r]);
}

// 3) 多端点未配：不猜，不挂铃
{
  const r = await run('ambiguous', {
    identities: { lb: {}, wb: {} },
    letters: { lb: 'lb-2026-12-03-hello.md' },
  });
  cases.push(['ambiguous', [
    ['报「本机有多个端点」并列出候选', r.log.includes('本机有多个端点（lb、wb）')],
    ['给出怎么办', r.log.includes('endpoint: <本端名>')],
    ['落信也不叫（不瞎猜）', r.woke === 0 && !r.log.includes('woke=')],
  ], r]);
}

// 4) 配了本机不存在的端点：不回落任何路径
{
  const r = await run('miss', {
    identities: { lb: {} },
    endpoint: 'dsh',
    letters: { lb: 'lb-2026-12-03-hello.md' },
  });
  cases.push(['miss', [
    ['报「配置的端点 dsh 没有 identity 记录」', r.log.includes('配置的端点「dsh」没有 identity 记录')],
    ['不回落去盯唯一的 lb', r.woke === 0 && !r.log.includes('woke=')],
  ], r]);
}

// 5) 完全没有 identity：提示先 init
{
  const r = await run('none', { letters: {} });
  cases.push(['none', [
    ['报「本机没有任何 identity」', r.log.includes('本机没有任何 identity 记录')],
    ['提示先跑 bridge.py init', r.log.includes('bridge.py init')],
    ['不挂铃', !r.log.includes('[init] 门铃挂上')],
  ], r]);
}

console.log('\n===== 端点解析反查（每个场景独立临时 HOME）=====');
let total = 0;
for (const [name, checks, r] of cases) {
  console.log(`\n--- 场景 ${name}：叫醒 ${r.woke} 次 ---`);
  r.lines.forEach((l) => console.log(`    ${l}`));
  for (const [desc, ok] of checks) {
    total += 1;
    console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${desc}`);
    if (!ok) bad += 1;
  }
}
console.log(`\n合计 ${total} 项，失败 ${bad} 项`);
console.log(bad === 0 ? '判定：全部通过' : '判定：不通过');
process.exit(bad === 0 ? 0 : 1);
