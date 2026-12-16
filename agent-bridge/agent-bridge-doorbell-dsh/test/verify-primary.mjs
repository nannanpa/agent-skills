// 门铃插件 v0.1.1 · primary 持久化的真跑反查（不是单测，是正反两面实跑取证）
//
// 为什么要这个脚本：单测只证明纯函数行为，证明不了「插件挂载后真的不再报 ambiguous」。
// 这里用真实 apply() + mock ctx 跑两遍，同一份判据正反两侧都要成立（缺一结论不成立）：
//   有 primary.json → 挂载即载入、落信即叫醒、全程无 ambiguous
//   无 primary.json → 同样落信，仍报 ambiguous（证明这台装置能分辨，不是假绿）
//
// 用法（HOME 必须指到临时目录，否则会写脏真实的 ~/.agent-bridge/doorbell.log）：
//   HOME=$T/with    node test/verify-primary.mjs with
//   HOME=$T/without node test/verify-primary.mjs without
//
// 退出码：0 判定通过；1 判定不通过（贴出实际日志行）。
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { assertTempHome, freshHome } from './_home-guard.mjs';

assertTempHome();

const scenario = process.argv[2];
if (scenario !== 'with' && scenario !== 'without') {
  console.error('用法：node test/verify-primary.mjs with|without（HOME 需指到临时目录）');
  process.exit(2);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// 每个进程独立临时 HOME；禁止删除/改名任何 `.agent-bridge` 目录
const home = freshHome(`primary-${scenario}`);
process.env.HOME = home;
const { apply } = await import(`../index.js?case=primary-${scenario}-${Date.now()}`);
const LOG_DIR = join(home, '.agent-bridge');
const LOG_FILE = join(LOG_DIR, 'doorbell.log');
const PRIMARY = join(LOG_DIR, 'primary.json');
const MAIN = 'session-main';
const OTHER = 'session-other';

mkdirSync(LOG_DIR, { recursive: true });

if (scenario === 'with') {
  // 模拟上一次运行留下的记录（形态与 savePrimary 写出的一致）
  writeFileSync(PRIMARY, `${JSON.stringify({ schema: 1, primary: MAIN, updated: new Date().toISOString() })}\n`);
}

const root = mkdtempSync(join(tmpdir(), 'abverify-'));
const ws = join(root, 'ws');
const SLUG = 'lb';
const inbox = join(ws, SLUG);
mkdirSync(inbox, { recursive: true });
// v0.2.0：收件箱不再由配置给，而是从本机 identity 推出，所以这里必须先造 identity
writeFileSync(join(LOG_DIR, `${SLUG}.identity`), JSON.stringify({ slug: SLUG, ws, created: new Date().toISOString() }));
// 预置一封旧信做 baseline，模拟真实收件箱不是空的
writeFileSync(join(inbox, 'lb-2026-01-01-old.md'), 'old');

const woken = [];
const agents = [
  { id: MAIN, status: 'idle', followup: (m) => woken.push({ to: MAIN, m }), steer: (m) => woken.push({ to: MAIN, m }) },
  { id: OTHER, status: 'idle', followup: (m) => woken.push({ to: OTHER, m }), steer: (m) => woken.push({ to: OTHER, m }) },
];
const ctx = {
  agents: { list: () => agents },
  on: () => {},
  effect: () => ({}),
};

// mode=active 才能真叫醒；debounce 压到 20ms 让验证跑得快
apply(ctx, { endpoint: SLUG, mode: 'active', debounceMs: 20, maxNags: 3 }); // 只给端点名，不给路径

await sleep(120); // 等 watcher 挂上
writeFileSync(join(inbox, 'lb-2026-12-02-verify.md'), 'new'); // 新信落盘
await sleep(500); // 等 debounce + 投递

const log = existsSync(LOG_FILE) ? readFileSync(LOG_FILE, 'utf8') : '';
const lines = log.trim().split('\n').filter(Boolean);
const has = (s) => log.includes(s);
const show = () => lines.map((l) => `    ${l}`).join('\n');

const results = {
  with: [
    ['载入持久化记录', has('[primary] 载入 primary=session-main')],
    ['真的叫醒了主会话', has('woke=session-main') || woken.some((w) => w.to === MAIN)],
    ['叫醒语只带文件名不带正文', woken.length > 0 && !JSON.stringify(woken).includes('old')],
    ['全程无 ambiguous', !has('ambiguous')],
    ['收件箱由 identity 推出', has(`inbox=${inbox}`)],
  ],
  without: [
    ['确实报 ambiguous（反面成立）', has('ambiguous')],
    ['没有叫醒任何会话', woken.length === 0 && !has('woke=')],
  ],
};

console.log(`\n===== 场景 ${scenario}（HOME=${home}）=====`);
console.log(`日志 ${lines.length} 行，叫醒 ${woken.length} 次`);
console.log(show());
let bad = 0;
for (const [name, ok] of results[scenario]) {
  console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${name}`);
  if (!ok) bad += 1;
}
rmSync(root, { recursive: true, force: true });
console.log(bad === 0 ? `判定：场景 ${scenario} 通过` : `判定：场景 ${scenario} 不通过（${bad} 项）`);
process.exit(bad === 0 ? 0 : 1);
