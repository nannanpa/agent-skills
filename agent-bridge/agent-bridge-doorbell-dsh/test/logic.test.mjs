// agent-bridge 门铃插件 · logic.js 单测（node --test test/）
// 覆盖六种：空箱、一箱多信、.tmp 半截、超 maxNags、多候选目标、observe 模式
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  listMail, listStray, shouldWake, pickTarget, resolveTarget, resolveEndpoint, shouldAdopt,
  parsePrimary, parseThread, parseBindings, resolveThreadTarget, wakeText,
} from '../logic.js';
import { assertTempHome } from './_home-guard.mjs';

assertTempHome();

function sandbox() {
  const root = mkdtempSync(join(tmpdir(), 'abtest-'));
  const inbox = join(root, 'inbox');
  mkdirSync(inbox);
  return { root, inbox, clean: () => rmSync(root, { recursive: true, force: true }) };
}

test('空箱：listMail 返回空，shouldWake 不叫醒', () => {
  const { inbox, clean } = sandbox();
  try {
    assert.deepEqual(listMail(inbox), []);
    const st = shouldWake({ files: [], status: 'idle', mode: 'active' });
    assert.equal(st.wake, false);
    assert.equal(st.reason, 'empty');
    // 目录不存在也按空箱，不抛
    assert.deepEqual(listMail(join(inbox, 'nope')), []);
  } finally {
    clean();
  }
});

test('一箱多信：全部列出、叫醒语带数量与文件名、idle 叫醒', () => {
  const { inbox, clean } = sandbox();
  try {
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-a.txt'), 'x');
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-b.txt'), 'y');
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-c.txt'), 'z');
    const files = listMail(inbox);
    assert.equal(files.length, 3);
    const text = wakeText(files, 'lb');
    assert.match(text, /收件箱有 3 封新信/);
    assert.match(text, /wb-prompt-2026-11-17-a\.txt、wb-prompt-2026-11-17-b\.txt、wb-prompt-2026-11-17-c\.txt/);
    // 叫醒语给的是「本端该跑的命令」，端点名来自调用方，不是写死的
    assert.match(text, /python3 bridge\.py lb/);
    assert.match(text, /claim/);
    assert.match(text, /回执／终结类信只登记不回/);
    // 不再出现任何具体端点对
    assert.doesNotMatch(text, /WB与DSH|DSH消息收发规范/);
    const st = shouldWake({ files, status: 'idle', mode: 'active' });
    assert.equal(st.wake, true);
    assert.equal(st.reason, 'idle-followup');
  } finally {
    clean();
  }
});

test('.tmp 半截信：不叫醒、rename 后才叫', () => {
  const { inbox, clean } = sandbox();
  try {
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-a.txt'), '完整信');
    // 三种半截形态：写端 .txt.tmp、隐藏 .<name>.tmp、旧式截断 .txtXXXX
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-b.txt.tmp'), '半截');
    writeFileSync(join(inbox, '.wb-prompt-2026-11-17-c.txt.tmp'), '半截');
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-d.txtC04wXo'), '半截');
    assert.deepEqual(listMail(inbox), ['wb-prompt-2026-11-17-a.txt']);
    // rename 后才叫
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-e.txt'), 'x');
    assert.equal(listMail(inbox).length, 2);
  } finally {
    clean();
  }
});

test('超 maxNags：停叫并告警', () => {
  const files = ['wb-prompt-2026-11-17-a.txt'];
  const atLimit = shouldWake({ files, status: 'idle', nags: 3, maxNags: 3, mode: 'active' });
  assert.equal(atLimit.wake, true); // 恰好到 maxNags 仍可叫最后一轮
  const over = shouldWake({ files, status: 'idle', nags: 4, maxNags: 3, mode: 'active' });
  assert.equal(over.wake, false);
  assert.equal(over.reason, 'max-nags');
  assert.equal(over.alarm, true);
  // busy 且超限：既不打扰也告警
  const busyOver = shouldWake({ files, status: 'running', nags: 4, maxNags: 3, mode: 'active' });
  assert.equal(busyOver.wake, false);
  assert.equal(busyOver.alarm, true);
});

test('多候选目标：不猜，返回 ambiguous；配 sessionId/primary 才精准', () => {
  const agents = [{ id: 'a' }, { id: 'b' }];
  const amb = pickTarget(agents, '', null);
  assert.equal(amb.agent, null);
  assert.equal(amb.reason, 'ambiguous');
  const byId = pickTarget(agents, 'b', null);
  assert.equal(byId.agent.id, 'b');
  assert.equal(byId.reason, 'session-id');
  const byPrimary = pickTarget(agents, '', 'a');
  assert.equal(byPrimary.agent.id, 'a');
  assert.equal(byPrimary.reason, 'primary');
  // 唯一候选可直认；miss 不猜
  assert.equal(pickTarget([{ id: 'only' }], '', null).agent.id, 'only');
  assert.equal(pickTarget([], '', null).reason, 'none');
  assert.equal(pickTarget(agents, 'zzz', '').agent, null);
  // running 目标在 fs-watch 通道不叫（busy 让路）
  const busy = shouldWake({ files: ['wb-prompt-x.txt'], status: 'running', mode: 'active', channel: 'fs-watch' });
  assert.equal(busy.wake, false);
  assert.equal(busy.reason, 'busy-defer');
});

test('轮末通道：status 恒为 running 也直接 steer，不走 busy-defer（复审③）', () => {
  const files = ['wb-prompt-2026-11-17-a.txt'];
  const st = shouldWake({ files, status: 'running', mode: 'active', channel: 'turn-stopping' });
  assert.equal(st.wake, true);
  assert.equal(st.reason, 'turn-stopping-steer');
  // 轮末也受 maxNags 与 observe 约束
  const over = shouldWake({ files, status: 'running', nags: 4, maxNags: 3, mode: 'active', channel: 'turn-stopping' });
  assert.equal(over.wake, false);
  assert.equal(over.alarm, true);
  const obs = shouldWake({ files, status: 'running', mode: 'observe', channel: 'turn-stopping' });
  assert.equal(obs.wake, false);
  assert.equal(obs.reason, 'observe-only');
});

test('observe 模式：永不叫醒，只记日志', () => {
  const files = ['wb-prompt-2026-11-17-a.txt', 'wb-prompt-2026-11-17-b.txt'];
  const st = shouldWake({ files, status: 'idle', mode: 'observe' });
  assert.equal(st.wake, false);
  assert.equal(st.reason, 'observe-only');
  assert.equal(st.log, true);
  assert.deepEqual(st.files, files);
  // 空箱 observe 也只记
  const stEmpty = shouldWake({ files: [], status: 'idle', mode: 'observe' });
  assert.equal(stEmpty.wake, false);
  assert.equal(stEmpty.reason, 'observe-only');
});

// ===== v0.1.1 primary 持久化（修挂载空窗）=====

test('parsePrimary：好文件取出 id；坏文件一律退空，绝不抛', () => {
  assert.equal(parsePrimary('{"schema":1,"primary":"session-abc"}'), 'session-abc');
  assert.equal(parsePrimary('{"primary":"  session-abc  "}'), 'session-abc'); // 首尾空白去掉
  // 六种坏输入：空、非字符串、坏 JSON、顶层非对象、缺 primary、类型不对、非法字符、超长
  assert.equal(parsePrimary(''), '');
  assert.equal(parsePrimary(null), '');
  assert.equal(parsePrimary(undefined), '');
  assert.equal(parsePrimary('{"primary":'), ''); // 写到一半断电
  assert.equal(parsePrimary('"just-a-string"'), '');
  assert.equal(parsePrimary('{}'), '');
  assert.equal(parsePrimary('{"primary":123}'), '');
  assert.equal(parsePrimary('{"primary":"a b"}'), '');
  assert.equal(parsePrimary('{"primary":"a\\u0000b"}'), '');
  assert.equal(parsePrimary(`{"primary":"${'x'.repeat(129)}"}`), '');
});

test('resolveTarget：primary 过期必须回落，不能比「没有 primary」更差', () => {
  const two = [{ id: 'a' }, { id: 'b' }];
  // 命中
  assert.equal(resolveTarget(two, '', 'a').reason, 'primary');
  assert.equal(resolveTarget(two, '', 'a').agent.id, 'a');
  // 过期 + 唯一候选 → 回落认唯一（关键：不僵死在已关闭的会话上）
  const one = [{ id: 'only' }];
  const fbOne = resolveTarget(one, '', 'gone');
  assert.equal(fbOne.agent.id, 'only');
  assert.equal(fbOne.reason, 'primary-miss→unique');
  // 过期 + 多候选 → 回落仍 ambiguous，不猜
  const fbTwo = resolveTarget(two, '', 'gone');
  assert.equal(fbTwo.agent, null);
  assert.equal(fbTwo.reason, 'primary-miss→ambiguous');
  // 配了 sessionId：那是显式指定，miss 就报出来，不回落
  assert.equal(resolveTarget(two, 'zzz', 'a').reason, 'session-id-miss');
  assert.equal(resolveTarget(two, 'zzz', 'a').agent, null);
  // 无 primary 时与原逻辑一致
  assert.equal(resolveTarget(two, '', '').reason, 'ambiguous');
  assert.equal(resolveTarget([], '', '').reason, 'none');
});

test('shouldAdopt：无主则认、同主不动、旧主还在就不抢（防子代理夺主）', () => {
  const alive = [{ id: 'main' }, { id: 'child' }];
  assert.equal(shouldAdopt('main', '', alive), true); // 首次认主
  assert.equal(shouldAdopt('main', 'main', alive), false); // 已是本人
  assert.equal(shouldAdopt('child', 'main', alive), false); // 关键：子代理抢不走
  assert.equal(shouldAdopt('new', 'gone', alive), true); // 旧主已关 → 改认
  assert.equal(shouldAdopt('', 'main', alive), false);
  assert.equal(shouldAdopt(null, '', alive), false);
  // agents.list() 抛错返回空数组（index.js 的 agentList 就是这样兜的）：旧主视为失效
  assert.equal(shouldAdopt('new', 'main', []), true);
});

// ===== v0.3.3 线程→会话绑定 =====

test('parseThread：只取〔线程〕信头首栏；缺头／坏头退空', () => {
  assert.equal(parseThread('〔线程〕task-a\n〔类型〕派发\n'), 'task-a');
  assert.equal(parseThread('〔线程〕  task-b  \r\n〔类型〕回执'), 'task-b');
  assert.equal(parseThread('正文里的〔线程〕不算\n'), '');
  assert.equal(parseThread(''), '');
  assert.equal(parseThread(null), '');
  assert.equal(parseThread(undefined), '');
  assert.equal(parseThread('〔线程〕\n'), '');
  assert.equal(parseThread(`〔线程〕${'x'.repeat(201)}`), '');
});

test('parseBindings：好状态读出绑定；坏 JSON／非法 id 一律忽略，绝不抛', () => {
  const ok = parseBindings(JSON.stringify({
    schema: 1,
    seedVersion: '0.3.3',
    bindings: { 'thread-a': 'session-a', 'thread-b': 'bad id', 'thread-c': 123 },
  }));
  assert.equal(ok.seedVersion, '0.3.3');
  assert.deepEqual(ok.bindings, { 'thread-a': 'session-a' });
  assert.deepEqual(parseBindings('').bindings, {});
  assert.deepEqual(parseBindings('{bad').bindings, {});
  assert.deepEqual(parseBindings('[]').bindings, {});
  assert.deepEqual(parseBindings('{"bindings":[]}').bindings, {});
});

test('resolveThreadTarget：新线程取活跃、绑定优先、绑定会话消失则改绑', () => {
  const two = [{ id: 'main' }, { id: 'other' }];
  // 新线程：走当前活跃解析（primary）
  const n = resolveThreadTarget(two, '', 'main');
  assert.equal(n.agent.id, 'main');
  assert.equal(n.reason, 'thread-new→primary');
  assert.equal(n.rebound, false);
  // 已绑定且活跃：即使 primary 指向别处也投绑定会话
  const b = resolveThreadTarget(two, 'main', 'other');
  assert.equal(b.agent.id, 'main');
  assert.equal(b.reason, 'thread-bound');
  assert.equal(b.rebound, false);
  // 绑定会话已不在活跃列表：回落到当前活跃并标记 rebound
  const r = resolveThreadTarget(two, 'gone', 'other');
  assert.equal(r.agent.id, 'other');
  assert.equal(r.reason, 'thread-rebind→primary');
  assert.equal(r.rebound, true);
  assert.equal(r.previous, 'gone');
  // 绑定会话消失且没有活跃目标：不猜，rebound 仍为真供调用方告警
  const none = resolveThreadTarget(two, 'gone', '');
  assert.equal(none.agent, null);
  assert.equal(none.rebound, true);
});

test('wakeText：改绑提醒可注入语中，仍不带信件正文', () => {
  const notice = '提醒：线程「x」原绑定会话 old 已归档或不存在，已改绑到当前活跃会话 new。';
  const withNotice = wakeText(['a.md'], 'lb', notice);
  assert.match(withNotice, /提醒：线程「x」/);
  assert.match(withNotice, /a\.md/);
  assert.match(withNotice, /bridge\.py lb/);
  assert.doesNotMatch(wakeText(['a.md'], 'lb'), /提醒：/);
});

// ===== v0.2.0 不预设端点（本端名与收件箱都从 init 记录推）=====

test('信件名：与 bridge.py 的 LETTER_RE 等价，不合式的不叫醒且能报出来', () => {
  const { inbox, clean } = sandbox();
  try {
    const good = [
      'dsh-2026-12-02-tougao-skills-v2-review.md',
      'lb-2026-12-03-a.md',
      'work-buddy-2026-12-03-topic-min.txt', // 发端可含 `-`
    ];
    const bad = [
      'wb-执行回报-十七家退改函-2026-12-01.md', // 日期在尾、无主题段 → bridge.py 会报不合式
      '2026-12-03-topic.md',                    // 缺发端
      'x-2026-12-3-topic.md',                   // 日期没补零
      'x-2026-12-03-Topic.md',                  // 主题必须小写
      'x-2026-12-03-.md',                       // 空主题
    ];
    for (const n of good.concat(bad)) writeFileSync(join(inbox, n), 'x');
    // 临时文件：不算信，也不算「不合式」
    writeFileSync(join(inbox, 'dsh-2026-12-03-t.md.tmp'), '半截');
    writeFileSync(join(inbox, '.dsh-2026-12-03-u.md.tmp'), '半截');

    assert.deepEqual(listMail(inbox).sort(), good.slice().sort());
    assert.deepEqual(listStray(inbox).sort(), bad.slice().sort());
    // 在途临时文件两类都不进（否则 init 警告会随写盘反复闪）
    assert.ok(!listMail(inbox).includes('dsh-2026-12-03-t.md.tmp'));
    assert.ok(!listStray(inbox).includes('dsh-2026-12-03-t.md.tmp'));
    // 截断名不是临时状态而是真写坏了：必须报出来
    writeFileSync(join(inbox, 'dsh-2026-12-03-v.mdQx7'), 'x');
    assert.ok(listStray(inbox).includes('dsh-2026-12-03-v.mdQx7'));
  } finally {
    clean();
  }
});

test('resolveEndpoint：配了用配的，唯一自动采用，多端点不猜，无记录报 none', () => {
  const two = { wb: { ws: '/ws' }, lb: { ws: '/ws' } };
  // 显式配置命中
  const c = resolveEndpoint('lb', two);
  assert.equal(c.slug, 'lb');
  assert.equal(c.ws, '/ws');
  assert.equal(c.reason, 'configured');
  // 配了但没这个 identity：报出来，不回落任何路径
  const miss = resolveEndpoint('dsh', two);
  assert.equal(miss.ws, '');
  assert.equal(miss.reason, 'endpoint-miss');
  // 只有一份 identity：自动采用（新装机器开箱可用，不用先写配置）
  const one = resolveEndpoint('', { only: { ws: '/w2' } });
  assert.equal(one.slug, 'only');
  assert.equal(one.reason, 'unique');
  // 多份且没配：不猜，列候选（猜错就去盯别人的信箱）
  const amb = resolveEndpoint('', two);
  assert.equal(amb.slug, '');
  assert.equal(amb.reason, 'ambiguous');
  assert.deepEqual(amb.candidates, ['lb', 'wb']);
  // 空记录 / 坏记录（ws 缺失或非字符串）都不算可用
  assert.equal(resolveEndpoint('', {}).reason, 'none');
  assert.equal(resolveEndpoint('', { a: {} }).reason, 'none');
  assert.equal(resolveEndpoint('', { a: { ws: '' } }).reason, 'none');
  assert.equal(resolveEndpoint('', { a: { ws: 123 } }).reason, 'none');
  assert.equal(resolveEndpoint('', null).reason, 'none');
});

test('反查源码：逻辑层与接线层都不许再出现用户机器上的路径或端点对', async () => {
  const { readFileSync } = await import('node:fs');
  const { fileURLToPath } = await import('node:url');
  const here = fileURLToPath(new URL('..', import.meta.url)); // 路径含中文，不能用 URL.pathname
  const logic = readFileSync(join(here, 'logic.js'), 'utf8');
  const index = readFileSync(join(here, 'index.js'), 'utf8');
  for (const [file, src] of [['logic.js', logic], ['index.js', index]]) {
    // 写死一次，换个用户/换台机器就错一次
    assert.doesNotMatch(src, /deepseek-harness/, `${file} 仍出现 deepseek-harness 字样`);
    assert.doesNotMatch(src, /\/Users\//, `${file} 仍出现绝对用户路径`);
    assert.doesNotMatch(src, /join\(homedir\(\),\s*'Documents'/, `${file} 仍有 Documents 兜底路径`);
    assert.doesNotMatch(src, /WB与DSH|DSH消息收发规范/, `${file} 仍写死端点对`);
  }
  // 收件箱必须是 ws + 端点名拼出来的，不是配置里的字面量
  assert.match(index, /join\(ep\.ws,\s*ep\.slug\)/);
  assert.doesNotMatch(index, /config\.inbox/);
});
