// agent-bridge 门铃插件 v0.5.0 · 选路/〔投给〕/〔主题〕/剪绑/新建 真跑反查（mock ctx）。
// 每个场景独立临时 HOME；绝不碰真实 ~/.agent-bridge。
// 用法：HOME=$(mktemp -d) node test/verify-v05.mjs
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

function check(name, ok, detail = '') {
  total += 1;
  console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${name}${ok || !detail ? '' : `（${detail}）`}`);
  if (!ok) bad += 1;
}

/** 写一封合式信的内容（无 thread 时连〔线程〕行都不写）。 */
function bodyOf(spec) {
  const lines = [];
  if (spec.thread !== undefined) lines.push(`〔线程〕${spec.thread}`);
  if (spec.deliverTo !== undefined) lines.push(`〔投给〕${spec.deliverTo}`);
  if (spec.topic !== undefined) lines.push(`〔主题〕${spec.topic}`);
  lines.push('〔类型〕派发', 'BODY-MUST-NOT-LEAK');
  return lines.join('\n') + '\n';
}

async function run(name, opts = {}) {
  const {
    agents: specs = [],
    archived = [],
    sessionIds = null,      // 显式持久会话名单；null＝由 agents 派生。可含休眠（在名单、不在 live）会话
    bindings = null,
    topics = null,
    primary = null,
    rounds = null,
    letters = [],
    mode = 'active',
    useSessionController = true,
    useAgentsCreate = false,
    useWorkspaceRegistry = true,
    createMode = 'ok',            // ok | throw | empty
    agentsCreateMode = 'ok',      // ok | throw
    createFailSends = 0,          // 新建出来的会话前 N 次注入抛错
    beforeRound = null,           // (roundIndex, { agents, workspace, makeAgent }) => void；下一轮写文件前调用，可让休眠会话恢复 live
  } = opts;
  const home = freshHome(`v05-${name}`);
  process.env.HOME = home;
  const { apply } = await import(`../index.js?case=v05-${encodeURIComponent(name)}-${++caseSeq}`);
  const LOG_DIR = join(home, '.agent-bridge');
  const LOG = join(LOG_DIR, 'doorbell.log');
  const BINDINGS = join(LOG_DIR, 'thread-bindings.json');
  const TOPICS = join(LOG_DIR, 'session-topics.json');
  const PRIMARY = join(LOG_DIR, 'primary.json');
  mkdirSync(LOG_DIR, { recursive: true });

  const root = mkdtempSync(join(tmpdir(), `abv05-${name}-`));
  const ws = join(root, 'ws');
  const inbox = join(ws, SLUG);
  mkdirSync(inbox, { recursive: true });
  writeFileSync(join(LOG_DIR, `${SLUG}.identity`), JSON.stringify({ slug: SLUG, ws, created: new Date().toISOString() }));

  if (primary) writeFileSync(PRIMARY, JSON.stringify({ schema: 1, primary, updated: new Date().toISOString() }) + '\n');
  if (bindings) writeFileSync(BINDINGS, JSON.stringify({ schema: 1, seedVersion: '0.3.3', bindings }) + '\n');
  if (topics) writeFileSync(TOPICS, JSON.stringify(topics) + '\n');

  const woken = [];
  const attempts = {};
  const counts = { pressure: 0, derive: 0 };
  const makeAgent = (id, spec = {}) => {
    let failLeft = spec.failSends ?? 0;
    attempts[id] = 0;
    const send = (method) => (m) => {
      attempts[id] += 1;
      if (failLeft > 0) { failLeft -= 1; throw new Error('inject boom'); }
      woken.push({ to: id, method, text: m.content[0].text });
    };
    return {
      id,
      status: spec.status ?? 'idle',
      session: {
        id,
        header: {
          id,
          cwd: spec.cwd ?? ws,
          ...(spec.agentPreset ? { agentPreset: spec.agentPreset } : {}),
          ...(spec.origin ? { origin: spec.origin } : {}),
          ...(spec.delegationDepth ? { delegationDepth: spec.delegationDepth } : {}),
        },
        deriveMessages: () => { counts.derive += 1; return Array.from({ length: spec.messages ?? 0 }); },
      },
      followup: send('followup'),
      steer: send('steer'),
    };
  };
  const agents = specs.map((s) => makeAgent(s.id, s));
  const workspace = { id: 'ws-1', path: ws, sessionIds: sessionIds ?? agents.map((a) => a.id) };
  const sessionCalls = [];
  const agentsCreateCalls = [];
  let createdSeq = 0;
  const services = {};
  if (useWorkspaceRegistry) {
    services.workspaceRegistry = { list: () => [workspace], archivedSessionIds: archived };
  }
  // 只为证明“不读重量”：若有人调用 contextPressure，会被计数。
  services.tokenMeter = { contextPressure: () => { counts.pressure += 1; return { pressureTokens: 1, contextWindow: 10 }; } };
  if (useSessionController) {
    services.sessionController = {
      create: async (request) => {
        sessionCalls.push(request);
        if (createMode === 'throw') throw new Error('create boom');
        if (createMode === 'empty') return {};
        const id = `session-created-${++createdSeq}`;
        agents.push(makeAgent(id, { cwd: ws, failSends: createFailSends }));
        workspace.sessionIds.push(id);
        return { sessionId: id };
      },
    };
  }

  const disposers = [];
  const ctx = {
    agents: {
      list: () => agents,
      get: (id) => agents.find((a) => a.id === id),
      ...(useAgentsCreate ? {
        create: async (options) => {
          agentsCreateCalls.push(options);
          if (agentsCreateMode === 'throw') throw new Error('agents create boom');
          const agent = makeAgent(options.sessionId, { cwd: options.meta?.cwd ?? ws });
          agents.push(agent);
          workspace.sessionIds.push(options.sessionId);
          return { agent };
        },
      } : {}),
    },
    on: () => {},
    effect: (fn) => {
      const dispose = fn();
      if (typeof dispose === 'function') disposers.push(dispose);
      return () => {};
    },
    get: (name) => services[name],
  };

  apply(ctx, { endpoint: SLUG, mode, debounceMs: 20, maxNags: 3 });
  await sleep(120);

  const readJson = (p) => { try { return JSON.parse(readFileSync(p, 'utf8')); } catch { return null; } };
  const snap = () => ({ woken: woken.length, creates: sessionCalls.length, agentsCreates: agentsCreateCalls.length,
    bindings: readJson(BINDINGS), topics: readJson(TOPICS) });
  const initial = snap();
  const stages = [];
  const allRounds = rounds ?? (letters.length ? [letters] : []);
  for (let ri = 0; ri < allRounds.length; ri += 1) {
    const round = allRounds[ri];
    if (beforeRound) beforeRound(ri, { agents, workspace, makeAgent });
    for (const spec of round) writeFileSync(join(inbox, spec.file), bodyOf(spec));
    await sleep(750);
    stages.push(snap());
  }
  const log = existsSync(LOG) ? readFileSync(LOG, 'utf8') : '';
  const final = snap();
  for (const d of disposers) d();
  rmSync(root, { recursive: true, force: true });
  return { woken, texts: (to) => woken.filter((w) => w.to === to).map((w) => w.text), attempts, counts,
    log, initial, stages, final, sessionCalls, agentsCreateCalls, ws, root };
}

console.log('\n===== v0.5.0 门铃选路 mock 真跑反查 =====');

// 1) 绑定延续：再重也不换，不读重量、不新建
{
  console.log('\n--- 1. 绑定延续（重也照投） ---');
  const r = await run('bound-heavy', {
    agents: [{ id: 'session-bound', messages: 9000 }, { id: 'session-other' }],
    bindings: { 'thread-heavy': 'session-bound' },
    letters: [{ file: 'lb-2026-12-18-bound-a.md', thread: 'thread-heavy' }],
  });
  check('绑定会话仍被投（不因重量换）', r.woken.length === 1 && r.woken[0].to === 'session-bound', JSON.stringify(r.woken.map((w) => w.to)));
  check('没有新建', r.sessionCalls.length === 0);
  check('绑定未改', r.final.bindings?.bindings?.['thread-heavy'] === 'session-bound');
  check('未调用 tokenMeter/deriveMessages（重量退场）', r.counts.pressure === 0 && r.counts.derive === 0, JSON.stringify(r.counts));
}

// 2) 归档剪绑：init 即删；旧线程名再来 → 新会话；live 绑定保留
{
  console.log('\n--- 2. 归档剪绑 + 旧线程名复用 → 新建 ---');
  const r = await run('archive-prune', {
    agents: [{ id: 'session-old' }, { id: 'session-live' }],
    archived: ['session-old'],
    bindings: { 'thread-old': 'session-old', 'thread-live': 'session-live' },
    letters: [{ file: 'lb-2026-12-18-arch-a.md', thread: 'thread-old' }],
  });
  check('init prune 删掉指向归档的 1 条，保留 live 绑定',
    !r.initial.bindings?.bindings?.['thread-old'] && r.initial.bindings?.bindings?.['thread-live'] === 'session-live');
  check('旧线程名再来 → 新建会话（不投归档）', r.woken.length === 1 && r.woken[0].to === 'session-created-1' && r.woken[0].to !== 'session-old', JSON.stringify(r.woken.map((w) => w.to)));
  check('新绑定写到新会话', r.final.bindings?.bindings?.['thread-old'] === 'session-created-1');
  check('日志有 prune 计数', /\[bindings\] prune init: 删 1 条/.test(r.log));
}

// 3) 55 条现状：首启 prune 后只留 probe→1babee
{
  console.log('\n--- 3. 首启 prune：54 死绑定 → probe 留存 ---');
  const OLD = 'session-07b29ba8-6fc2-4cc1-8c79-606d3b53747c';
  const PROBE = 'session-1babee57-1207-44ed-9d09-5c380e8478c5';
  const b = {};
  for (let i = 0; i < 54; i++) b[`old-thread-${i}`] = OLD;
  b['task-20261217-doorbell-selection-probe'] = PROBE;
  const r = await run('migrate-55', {
    agents: [{ id: PROBE }], archived: [OLD], bindings: b,
  });
  const ok = r.initial.bindings?.bindings?.['task-20261217-doorbell-selection-probe'] === PROBE;
  check('54 条死绑定已删，probe→1babee 存活', ok && Object.keys(r.initial.bindings.bindings).length === 1, JSON.stringify(r.initial.bindings?.bindings));
  check('日志说明删 54 条', /\[bindings\] prune init: 删 54 条/.test(r.log));
}

// 4) 无绑定新线程 → 直接新建；即使只有一个 live 会话也不投它
{
  console.log('\n--- 4. 无绑定新线程 → 直接新建（唯一候选不回落） ---');
  const r = await run('new-thread', {
    agents: [{ id: 'session-only' }],
    letters: [
      { file: 'lb-2026-12-18-new-a.md', thread: 'thread-new' },
      { file: 'lb-2026-12-18-new-b.md', thread: 'thread-new' },
    ],
  });
  check('同一线程两封同批只建 1 个会话', r.sessionCalls.length === 1 && r.woken.length === 1, JSON.stringify({c:r.sessionCalls.length,w:r.woken.length}));
  check('投给新建会话，不投唯一现存会话', r.woken[0]?.to === 'session-created-1');
  check('create 收到本端 workspaceId（ep.ws→ws-1）', r.sessionCalls[0]?.workspaceId === 'ws-1', JSON.stringify(r.sessionCalls[0]));
  check('没有传 AgentPreset（用宿主默认）', !('agentPreset' in (r.sessionCalls[0] ?? {})), JSON.stringify(r.sessionCalls[0]));
  check('新线程绑定→新建会话', r.final.bindings?.bindings?.['thread-new'] === 'session-created-1');
  check('唤醒语含两封文件名', r.texts('session-created-1')[0]?.includes('new-a.md') && r.texts('session-created-1')[0]?.includes('new-b.md'));
}

// 5) 无 sessionController → agents.create 兜底
{
  console.log('\n--- 5. 无 sessionController → agents.create 兜底 ---');
  const r = await run('agents-create-fallback', {
    agents: [{ id: 'session-only' }], useSessionController: false, useAgentsCreate: true,
    letters: [{ file: 'lb-2026-12-18-fb-a.md', thread: 'thread-fb' }],
  });
  const id = r.woken[0]?.to ?? '';
  check('通过 agents.create 新建并投递', r.woken.length === 1 && /^session-[0-9a-f-]{36}$/.test(id), id);
  check('agents.create 收到自备 sessionId', r.agentsCreateCalls[0]?.sessionId === id);
  check('agents.create meta.cwd = 本端 ep.ws', r.agentsCreateCalls[0]?.meta?.cwd === r.ws, JSON.stringify(r.agentsCreateCalls[0]));
  check('绑定→新建会话', r.final.bindings?.bindings?.['thread-fb'] === id);
}

// 6) create 失败：不投、不绑、不入 known、alarm、绝不回落
{
  console.log('\n--- 6. create 失败：不投不绑 alarm 不回落 ---');
  const r = await run('create-fails', {
    agents: [{ id: 'session-only' }], createMode: 'throw',
    letters: [{ file: 'lb-2026-12-18-cf-a.md', thread: 'thread-cf' }],
  });
  check('create 抛错时没有投给任何既有会话', r.woken.length === 0);
  check('没有写绑定', !r.final.bindings?.bindings?.['thread-cf']);
  check('日志有 alarm + create-failed', /\[alarm\] 新建会话失败/.test(r.log) && /create-failed/.test(r.log));
}

// 7) 〔投给〕有效 → 直接照办；成功后才写绑定
{
  console.log('\n--- 7. 〔投给〕有效 ---');
  const r = await run('deliver-to-valid', {
    agents: [{ id: 'session-target' }, { id: 'session-other' }],
    letters: [{ file: 'lb-2026-12-18-dt-ok.md', thread: 'thread-dt', deliverTo: 'session-target' }],
  });
  check('投给有效目标 session-target', r.woken.length === 1 && r.woken[0].to === 'session-target', JSON.stringify(r.woken.map((w) => w.to)));
  check('没有新建', r.sessionCalls.length === 0);
  check('成功后才写绑定 thread-dt → session-target', r.final.bindings?.bindings?.['thread-dt'] === 'session-target');
}

// 7b) 有绑定优先于〔投给〕（顺序 3a）
{
  console.log('\n--- 7b. 绑定优先于〔投给〕 ---');
  const r = await run('binding-beats-deliver-to', {
    agents: [{ id: 'session-bound' }, { id: 'session-other' }],
    bindings: { 'thread-bd': 'session-bound' },
    letters: [{ file: 'lb-2026-12-18-bd.md', thread: 'thread-bd', deliverTo: 'session-other' }],
  });
  check('投给绑定会话，不投〔投给〕指向的别会话', r.woken.length === 1 && r.woken[0].to === 'session-bound');
  check('绑定未被改写', r.final.bindings?.bindings?.['thread-bd'] === 'session-bound');
}

// 8) 〔投给〕无效/归档/子代理 → 不投、不建、留 fresh
{
  console.log('\n--- 8. 〔投给〕无效（不存在/归档/子代理）→ 不投不建 ---');
  const r1 = await run('deliver-to-missing', {
    agents: [{ id: 'session-live' }],
    letters: [{ file: 'lb-2026-12-18-dt-miss.md', thread: 'thread-dt-miss', deliverTo: 'session-nope' }],
  });
  check('投给不存在：无投递、无新建、无绑定', r1.woken.length === 0 && r1.sessionCalls.length === 0 && !r1.final.bindings?.bindings?.['thread-dt-miss']);
  check('投给不存在：日志 [deliver-to]', /\[deliver-to\]/.test(r1.log));

  const r2 = await run('deliver-to-archived', {
    agents: [{ id: 'session-live' }, { id: 'session-arch' }], archived: new Set(['session-arch']),
    letters: [{ file: 'lb-2026-12-18-dt-arch.md', thread: 'thread-dt-arch', deliverTo: 'session-arch' }],
  });
  check('投给归档：无投递、无新建、无绑定', r2.woken.length === 0 && r2.sessionCalls.length === 0 && !r2.final.bindings?.bindings?.['thread-dt-arch']);
  check('投给归档：日志 [deliver-to]', /\[deliver-to\]/.test(r2.log));

  const r3 = await run('deliver-to-subagent', {
    agents: [{ id: 'session-live' }, { id: 'sub-1', origin: 'subagent', delegationDepth: 1 }],
    letters: [{ file: 'lb-2026-12-18-dt-sub.md', thread: 'thread-dt-sub', deliverTo: 'sub-1' }],
  });
  check('投给子代理：无投递、无新建、无绑定', r3.woken.length === 0 && r3.sessionCalls.length === 0 && !r3.final.bindings?.bindings?.['thread-dt-sub']);
  check('投给子代理：日志 [deliver-to]', /\[deliver-to\]/.test(r3.log));
}

// 8b) 〔投给〕无效后信保持 fresh：下一轮改正投给即可投出
{
  console.log('\n--- 8b. 〔投给〕无效 → 信保持 fresh ---');
  const file = 'lb-2026-12-18-dt-fresh.md';
  const r = await run('deliver-to-fresh', {
    agents: [{ id: 'session-live' }, { id: 'session-target' }],
    rounds: [
      [{ file, thread: 'thread-fresh', deliverTo: 'session-nope' }],
      [{ file, thread: 'thread-fresh', deliverTo: 'session-target' }],
    ],
  });
  check('第一轮无效：没投没新建没绑定', r.stages[0].woken === 0 && r.stages[0].creates === 0 && !r.stages[0].bindings?.bindings?.['thread-fresh']);
  check('第二轮改有效（同一文件重写）→ 已投 session-target（fresh 未被吃）', r.stages[1].woken === 1 && r.woken[0]?.to === 'session-target', JSON.stringify(r.woken.map((w) => w.to)));
  check('第二轮成功后才写绑定', r.final.bindings?.bindings?.['thread-fresh'] === 'session-target');
}

// 9) 无〔线程〕→ reason=no-thread，不投不建；改好线程后同文件可被再处理
{
  console.log('\n--- 9. 无〔线程〕→ 不投不建 reason=no-thread ---');
  const file = 'lb-2026-12-18-nothread.md';
  const r = await run('no-thread', {
    agents: [{ id: 'session-live' }],
    rounds: [
      [{ file }],
      [{ file, thread: 'thread-fixed' }],
    ],
  });
  check('第一轮无线程：无投递、无新建、无绑定', r.stages[0].woken === 0 && r.stages[0].creates === 0 && !r.stages[0].bindings?.bindings?.['']);
  check('日志 reason=no-thread', /reason=no-thread/.test(r.log));
  check('第二轮补上线程（同文件重写）→ 新建并投出（fresh）', r.stages[1].woken === 1 && r.woken[0].to === 'session-created-1');
}

// 10) 〔主题〕记录：只收真实〔主题〕、投递成功后记；绝不记线程 slug、不参与选路
{
  console.log('\n--- 10. 〔主题〕只记录、不匹配 ---');
  const r = await run('topic-record', {
    agents: [{ id: 'session-target' }, { id: 'session-other' }],
    bindings: { 'thread-topic-a': 'session-target' },
    rounds: [
      [{ file: 'lb-2026-12-18-topic-a.md', thread: 'thread-topic-a', topic: '门铃 选会话' }],
      [{ file: 'lb-2026-12-18-topic-b.md', thread: 'thread-topic-b', topic: '门铃 选会话' }],
    ],
  });
  const ts = r.final.topics?.sessions?.['session-target']?.terms;
  check('投递成功后 session-topics 记下真实〔主题〕词', Array.isArray(ts) && ts.includes('门铃') && ts.includes('选会话'), JSON.stringify(r.final.topics));
  check('主题表不含线程 slug / 不写 thread 字段', !JSON.stringify(r.final.topics).includes('thread-topic-a'));
  check('同主题新线程不被吸到旧会话（只记不投）→ 第2轮新建', r.stages[1].creates === 1 && r.woken.some((w) => w.to === 'session-created-1'), JSON.stringify(r.woken.map((w) => w.to)));
  check('第1轮无新建（绑定延续）', r.stages[0].creates === 0);
}

// 10b) 无线程〔主题〕行 → 不可用 slug 入表
{
  console.log('\n--- 10b. 没有〔主题〕行 → 表里无任何 slug 词 ---');
  const r2 = await run('topic-no-slug-2', {
    agents: [{ id: 'session-target' }],
    bindings: { 'doorbell-live': 'session-target' },
    letters: [{ file: 'lb-2026-12-18-no-topic.md', thread: 'doorbell-live' }],
  });
  check('没有〔主题〕→ 不产生主题记录', r2.final.topics === null || Object.keys(r2.final.topics.sessions ?? {}).length === 0);
  check('线程 slug 不入表（文件内容里不出现 doorbell-live）', !JSON.stringify(r2.final.topics).includes('doorbell-live'));
  check('没有 [topics] 记录日志', !r2.log.includes('[topics] 记录'));
}

// 11) observe：不选不建不绑
{
  console.log('\n--- 11. observe → 不建不绑 ---');
  const r = await run('observe', {
    agents: [{ id: 'session-live' }], mode: 'observe',
    letters: [{ file: 'lb-2026-12-18-obs.md', thread: 'thread-obs', topic: '门铃 观察' }],
  });
  check('observe 不叫醒、不新建、不写绑定、不写主题', r.woken.length === 0 && r.sessionCalls.length === 0 && !r.final.bindings?.bindings?.['thread-obs'] && !r.final.topics);
  check('日志 observe-only', /observe-only/.test(r.log));
}

// 12) busy-defer：目标 running → 不投不绑
{
  console.log('\n--- 12. busy-defer：目标 running → 让路 ---');
  const r = await run('busy', {
    agents: [{ id: 'session-busy', status: 'running' }],
    bindings: { 'thread-busy': 'session-busy' },
    letters: [{ file: 'lb-2026-12-18-busy.md', thread: 'thread-busy' }],
  });
  check('busy-defer：没有投、没有新建、绑定不变', r.woken.length === 0 && r.sessionCalls.length === 0 && r.final.bindings?.bindings?.['thread-busy'] === 'session-busy');
  check('日志 busy-defer', /busy-defer/.test(r.log));
}

// 13) 注入失败：deliver-to 路径失败不写绑定，不登记主题
{
  console.log('\n--- 13. 注入失败 → 不写绑定、不写主题 ---');
  const r = await run('inject-fail', {
    agents: [{ id: 'session-target', failSends: 99 }],
    letters: [{ file: 'lb-2026-12-18-infail.md', thread: 'thread-if', deliverTo: 'session-target', topic: '门铃 失败' }],
  });
  check('注入失败：没有 woken（抛错不算成功）', r.woken.length === 0 && r.attempts['session-target'] >= 1);
  check('deliver-to 失败：不写绑定', !r.final.bindings?.bindings?.['thread-if']);
  check('注入失败：不写主题表', !r.final.topics);
  check('日志 注入失败', /注入失败/.test(r.log));
}

// 14) 新建成功先绑、后注入：注入失败下轮仍投同一新会话（不重复建孤儿）
{
  console.log('\n--- 14. 新建成功先绑定→注入失败→下轮同一新会话 ---');
  const r = await run('inject-fail-new', {
    agents: [{ id: 'session-only' }],
    createFailSends: 1,
    rounds: [
      [{ file: 'lb-2026-12-18-newfail-a.md', thread: 'thread-nf', topic: '门铃 新建' }],
      [{ file: 'lb-2026-12-18-newfail-b.md', thread: 'thread-nf' }],
    ],
  });
  check('新建会话已先写绑定', r.stages[0].bindings?.bindings?.['thread-nf'] === 'session-created-1', JSON.stringify(r.stages[0].bindings?.bindings));
  check('注入失败不写主题（§主题只在成功后记）', !r.stages[0].topics);
  check('下一轮仍投同一新会话，不建第二个', r.stages[1].creates === 1 && r.woken.length === 1 && r.woken[0].to === 'session-created-1', JSON.stringify(r.woken.map((w) => w.to)));
}


// 22) 休眠绑定：在持久 sessionIds、不在 live 且未归档 → init 保留、来信暂缓不新建不删绑（恢复后投回原会话由 DSH 定向测试覆盖）
{
  console.log('\n--- 22. 休眠绑定：持久但未 live → 保留暂缓、不删不建 ---');
  const DORMANT = 'session-dormant';
  const r = await run('dormant-binding', {
    agents: [{ id: 'session-live' }],
    sessionIds: ['session-live', DORMANT],
    bindings: { 'thread-dormant': DORMANT },
    rounds: [
      [ { file: 'lb-2026-12-22-dormant-a.md', thread: 'thread-dormant' } ],
      [ { file: 'lb-2026-12-22-dormant-b.md', thread: 'thread-dormant' } ],
    ],
  });
  check('init prune 保留休眠绑定', r.initial.bindings?.bindings?.['thread-dormant'] === DORMANT, JSON.stringify(r.initial.bindings?.bindings));
  check('日志有暂缓说明', /not-live-yet/.test(r.log));
  check('暂缓阶段不新建、不投递', r.sessionCalls.length === 0 && r.woken.length === 0, JSON.stringify(r.woken));
  check('休眠绑定仍在（暂缓不删）', r.stages[0].bindings?.bindings?.['thread-dormant'] === DORMANT, JSON.stringify(r.stages[0].bindings?.bindings));
  check('信保持 fresh：两轮都尝试了暂缓（日志两次 not-live-yet）', (r.log.match(/not-live-yet/g) || []).length >= 2);
}

// 23) 归档即便仍在 sessionIds 也要剪；已不在持久名单也要剪
{
  console.log('\n--- 23. 归档/不在持久名单 → 仍剪绑 ---');
  const r = await run('archived-in-sessionids', {
    agents: [{ id: 'session-live' }],
    sessionIds: ['session-live', 'session-archived'],
    archived: ['session-archived'],
    bindings: { a: 'session-archived', b: 'session-missing', c: 'session-live' },
    letters: [{ file: 'lb-2026-12-22-archin.md', thread: 'a' }],
  });
  check('归档即便仍在 sessionIds 也剪掉', r.initial.bindings?.bindings?.a === undefined);
  check('不在持久名单的剪掉', r.initial.bindings?.bindings?.b === undefined);
  check('live 绑定保留', r.initial.bindings?.bindings?.c === 'session-live');
  check('prune 计数 archived=1 not-live=1', /prune init: 删 2 条（archived=1 not-live=1）/.test(r.log), r.log.split('\n').filter((l) => l.includes('prune')).join(' | '));
}

// 24) workspaceRegistry 不可用 → fail-open，不删任何绑定
{
  console.log('\n--- 24. registry 不可用 → fail-open 不删绑 ---');
  const r = await run('no-registry', {
    agents: [{ id: 'session-live' }], useWorkspaceRegistry: false,
    bindings: { x: 'session-live', y: 'session-gone' },
    letters: [{ file: 'lb-2026-12-22-noreg.md', thread: 'x' }],
  });
  check('registry 不可用时跳过 prune、不删绑', r.initial.bindings?.bindings?.y === 'session-gone', JSON.stringify(r.initial.bindings?.bindings));
  check('日志有跳过说明', /workspaceRegistry 不可用，跳过/.test(r.log));
}


// 25) 休眠绑定恢复 live → 投回原会话、不新建（补 DSH 指出的覆盖缺口）
{
  console.log('\n--- 25. 休眠绑定恢复 live → 投回原会话、不新建 ---');
  const DORMANT = 'session-dormant-recover';
  const file = 'lb-2026-12-22-dormant-recover.md';
  const r = await run('dormant-recover', {
    agents: [{ id: 'session-live' }],
    sessionIds: ['session-live', DORMANT],
    bindings: { 'thread-recover': DORMANT },
    rounds: [
      [{ file, thread: 'thread-recover' }],
      [{ file, thread: 'thread-recover' }],   // 同文件重写触发第二轮
    ],
    beforeRound: (ri, { agents, makeAgent }) => {
      if (ri === 1) agents.push(makeAgent(DORMANT));   // 休眠会话恢复 live
    },
  });
  check('第一轮暂缓：不投、不建、绑定仍在', r.stages[0].woken === 0 && r.stages[0].creates === 0 && r.stages[0].bindings?.bindings?.['thread-recover'] === DORMANT, JSON.stringify(r.stages[0]));
  check('日志有 not-live-yet', /not-live-yet/.test(r.log));
  check('恢复 live 后第二轮投回原会话', r.stages[1].woken === 1 && r.woken[0]?.to === DORMANT, JSON.stringify(r.woken.map((w) => w.to)));
  check('恢复后仍不新建', r.sessionCalls.length === 0);
  check('绑定未被改写', r.final.bindings?.bindings?.['thread-recover'] === DORMANT);
}

console.log(`\n合计 ${total} 项，失败 ${bad} 项`);
console.log(bad === 0 ? '判定：全部通过' : '判定：不通过');
process.exit(bad === 0 ? 0 : 1);
