// agent-bridge 门铃插件 · logic.js 单测（v0.5.0）
// 覆盖：空箱/多信/.tmp/maxNags/observe/turn-stopping；〔线程〕解析；〔投给〕〔主题〕；
//        pruneBindings（归档/live/子代理）；wakeText 回函首两行提醒；源码反查。（旧 primary／重量选路测试已废）
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, rmSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  listMail, listStray, shouldWake, resolveEndpoint,
  parseThread, parseBindings, parseDeliverTo, parseTopic, pruneBindings, wakeText,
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
    assert.deepEqual(listMail(join(inbox, 'nope')), []);
  } finally { clean(); }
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
    assert.match(text, /python3 bridge\.py lb/);
    assert.match(text, /claim/);
    assert.match(text, /回执／终结类信只登记不回/);
    assert.doesNotMatch(text, /WB与DSH|DSH消息收发规范/);
    // v0.5.0：回函头两行提醒在 wakeText 末尾
    assert.match(text, /回函头两行必须是〔线程〕…／〔类型〕…，第一行不要写标题。$/);
    const st = shouldWake({ files, status: 'idle', mode: 'active' });
    assert.equal(st.wake, true);
    assert.equal(st.reason, 'idle-followup');
  } finally { clean(); }
});

test('.tmp 半截信：不叫醒、rename 后才叫', () => {
  const { inbox, clean } = sandbox();
  try {
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-a.txt'), '完整信');
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-b.txt.tmp'), '半截');
    writeFileSync(join(inbox, '.wb-prompt-2026-11-17-c.txt.tmp'), '半截');
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-d.txtC04wXo'), '半截');
    assert.deepEqual(listMail(inbox), ['wb-prompt-2026-11-17-a.txt']);
    writeFileSync(join(inbox, 'wb-prompt-2026-11-17-e.txt'), 'x');
    assert.equal(listMail(inbox).length, 2);
  } finally { clean(); }
});

test('超 maxNags：停叫并告警', () => {
  const files = ['wb-prompt-2026-11-17-a.txt'];
  const atLimit = shouldWake({ files, status: 'idle', nags: 3, maxNags: 3, mode: 'active' });
  assert.equal(atLimit.wake, true);
  const over = shouldWake({ files, status: 'idle', nags: 4, maxNags: 3, mode: 'active' });
  assert.equal(over.wake, false);
  assert.equal(over.reason, 'max-nags');
  assert.equal(over.alarm, true);
  const busyOver = shouldWake({ files, status: 'running', nags: 4, maxNags: 3, mode: 'active' });
  assert.equal(busyOver.wake, false);
  assert.equal(busyOver.alarm, true);
});

test('busy-defer：running 的 fs-watch 让路，轮末仍可 steer', () => {
  const files = ['wb-prompt-x.txt'];
  const busy = shouldWake({ files, status: 'running', mode: 'active', channel: 'fs-watch' });
  assert.equal(busy.wake, false);
  assert.equal(busy.reason, 'busy-defer');
  const turn = shouldWake({ files, status: 'running', mode: 'active', channel: 'turn-stopping' });
  assert.equal(turn.wake, true);
  assert.equal(turn.reason, 'turn-stopping-steer');
  const over = shouldWake({ files, status: 'running', nags: 4, maxNags: 3, mode: 'active', channel: 'turn-stopping' });
  assert.equal(over.wake, false);
  assert.equal(over.alarm, true);
});

test('observe 模式：永不叫醒，只记日志', () => {
  const files = ['wb-prompt-2026-11-17-a.txt', 'wb-prompt-2026-11-17-b.txt'];
  const st = shouldWake({ files, status: 'idle', mode: 'observe' });
  assert.equal(st.wake, false);
  assert.equal(st.reason, 'observe-only');
  assert.equal(st.log, true);
  assert.deepEqual(st.files, files);
  const stEmpty = shouldWake({ files: [], status: 'idle', mode: 'observe' });
  assert.equal(stEmpty.wake, false);
  assert.equal(stEmpty.reason, 'observe-only');
});

test('parseThread：只取〔线程〕信头；缺头／坏头退空', () => {
  assert.equal(parseThread('〔线程〕task-a\n〔类型〕派发\n'), 'task-a');
  assert.equal(parseThread('〔线程〕  task-b  \r\n〔类型〕回执'), 'task-b');
  assert.equal(parseThread('正文里的〔线程〕不算\n'), '');
  assert.equal(parseThread(''), '');
  assert.equal(parseThread(null), '');
  assert.equal(parseThread(undefined), '');
  assert.equal(parseThread('〔线程〕\n'), '');
  assert.equal(parseThread(`〔线程〕${'x'.repeat(201)}`), '');
  assert.equal(parseThread('〔线程〕a\u0000b'), '');
});

test('parseDeliverTo：无行=null；有行给 session id；空／非法字符=空串（有行但无效）', () => {
  assert.equal(parseDeliverTo('〔线程〕t\n〔投给〕session-abc\n〔类型〕派发'), 'session-abc');
  assert.equal(parseDeliverTo('〔投给〕   session-a.b:c  '), 'session-a.b:c');
  assert.equal(parseDeliverTo('〔线程〕t\n〔类型〕派发'), null);
  assert.equal(parseDeliverTo(''), null);
  assert.equal(parseDeliverTo(null), null);
  assert.equal(parseDeliverTo('〔投给〕   '), '');
  assert.equal(parseDeliverTo('〔投给〕a b'), '');
  assert.equal(parseDeliverTo(`〔投给〕${'x'.repeat(129)}`), '');
});

test('parseTopic：2–6 个词才合法；大小写归一/去重；无行或格式非法=null', () => {
  assert.deepEqual(parseTopic('〔主题〕门铃 选会话 relevance'), ['门铃', '选会话', 'relevance']);
  assert.deepEqual(parseTopic('〔主题〕Doorbell，Live；门铃'), ['doorbell', 'live', '门铃']);
  assert.deepEqual(parseTopic('〔主题〕a b c d e f'), ['a', 'b', 'c', 'd', 'e', 'f']);
  assert.equal(parseTopic('〔主题〕a b c d e f g'), null);
  assert.equal(parseTopic('〔主题〕只有一个词'), null);
  assert.equal(parseTopic('〔主题〕'), null);
  assert.equal(parseTopic('〔线程〕t\n普通正文'), null);
  assert.equal(parseTopic(''), null);
  assert.equal(parseTopic(null), null);
  assert.ok(parseTopic('〔主题〕门铃 选会话\n〔类型〕派发'));
});

test('parseBindings：好状态读出绑定；坏 JSON／非法 id 一律忽略，绝不抛', () => {
  const ok = parseBindings(JSON.stringify({
    schema: 1, seedVersion: '0.3.3',
    bindings: { 'thread-a': 'session-a', 'thread-b': 'bad id', 'thread-c': 123 },
  }));
  assert.equal(ok.seedVersion, '0.3.3');
  assert.deepEqual(ok.bindings, { 'thread-a': 'session-a' });
  assert.deepEqual(parseBindings('').bindings, {});
  assert.deepEqual(parseBindings('{bad').bindings, {});
  assert.deepEqual(parseBindings('[]').bindings, {});
  assert.deepEqual(parseBindings('{"bindings":[]}').bindings, {});
});

test('pruneBindings：删 archived、删不在 live（含子代理未入 live 集）、留 live；幂等、不改入参', () => {
  const orig = { a: 'live-1', b: 'archived-1', c: 'gone-1', d: 'live-2' };
  const copy = { ...orig };
  const r = pruneBindings(orig, { liveIds: ['live-1', 'live-2'], archivedIds: new Set(['archived-1']) });
  assert.deepEqual(r.kept, { a: 'live-1', d: 'live-2' });
  assert.deepEqual(r.removed.map((x) => [x.thread, x.reason]).sort(), [['b', 'archived'], ['c', 'not-live']]);
  assert.equal(r.counts.archived, 1);
  assert.equal(r.counts.notLive, 1);
  assert.deepEqual(orig, copy); // 不改入参
  // 幂等：同一输入再跑一次结果相同
  const r2 = pruneBindings(orig, { liveIds: new Set(['live-1', 'live-2']), archivedIds: ['archived-1'] });
  assert.deepEqual(r2.removed, r.removed);
  // liveIds 是 Set / archived 是数组也接受
  assert.deepEqual(pruneBindings({ x: 'a' }, { liveIds: new Set(['a']), archivedIds: [] }).kept, { x: 'a' });
  // 全删
  assert.deepEqual(pruneBindings({ x: 'a' }, { liveIds: [], archivedIds: [] }).kept, {});
  assert.deepEqual(pruneBindings({}, { liveIds: ['a'] }).kept, {});
});

test('pruneBindings：模拟 55 条现状 → 删 54 条死绑定，只留 probe→1babee', () => {
  const oldId = 'session-07b29ba8-6fc2-4cc1-8c79-606d3b53747c';
  const probe = 'task-20261217-doorbell-selection-probe';
  const live = ['session-1babee57-1207-44ed-9d09-5c380e8478c5'];
  const b = {};
  for (let i = 0; i < 54; i++) b[`old-thread-${i}`] = oldId;
  b[probe] = live[0];
  const r = pruneBindings(b, { liveIds: live, archivedIds: [oldId] });
  assert.equal(r.removed.length, 54);
  assert.deepEqual(r.kept, { [probe]: live[0] });
});

test('resolveEndpoint：配了用配的，唯一自动采用，多端点不猜，无记录报 none', () => {
  const two = { wb: { ws: '/ws' }, lb: { ws: '/ws' } };
  const c = resolveEndpoint('lb', two);
  assert.equal(c.slug, 'lb');
  assert.equal(c.reason, 'configured');
  const miss = resolveEndpoint('dsh', two);
  assert.equal(miss.ws, '');
  assert.equal(miss.reason, 'endpoint-miss');
  const one = resolveEndpoint('', { only: { ws: '/w2' } });
  assert.equal(one.slug, 'only');
  assert.equal(one.reason, 'unique');
  const amb = resolveEndpoint('', two);
  assert.equal(amb.slug, '');
  assert.equal(amb.reason, 'ambiguous');
  assert.deepEqual(amb.candidates, ['lb', 'wb']);
  assert.equal(resolveEndpoint('', {}).reason, 'none');
  assert.equal(resolveEndpoint('', { a: {} }).reason, 'none');
  assert.equal(resolveEndpoint('', { a: { ws: '' } }).reason, 'none');
  assert.equal(resolveEndpoint('', { a: { ws: 123 } }).reason, 'none');
  assert.equal(resolveEndpoint('', null).reason, 'none');
});

test('信件名：与 bridge.py 的 LETTER_RE 等价，不合式的不叫醒且能报出来', () => {
  const { inbox, clean } = sandbox();
  try {
    const good = ['dsh-2026-12-02-tougao-skills-v2-review.md', 'lb-2026-12-03-a.md', 'work-buddy-2026-12-03-topic-min.txt'];
    const bad = ['wb-执行回报-十七家退改函-2026-12-01.md', '2026-12-03-topic.md', 'x-2026-12-3-topic.md', 'x-2026-12-03-Topic.md', 'x-2026-12-03-.md'];
    for (const n of good.concat(bad)) writeFileSync(join(inbox, n), 'x');
    writeFileSync(join(inbox, 'dsh-2026-12-03-t.md.tmp'), '半截');
    writeFileSync(join(inbox, '.dsh-2026-12-03-u.md.tmp'), '半截');
    assert.deepEqual(listMail(inbox).sort(), good.slice().sort());
    assert.deepEqual(listStray(inbox).sort(), bad.slice().sort());
    assert.ok(!listMail(inbox).includes('dsh-2026-12-03-t.md.tmp'));
    assert.ok(!listStray(inbox).includes('dsh-2026-12-03-t.md.tmp'));
    writeFileSync(join(inbox, 'dsh-2026-12-03-v.mdQx7'), 'x');
    assert.ok(listStray(inbox).includes('dsh-2026-12-03-v.mdQx7'));
  } finally { clean(); }
});

test('wakeText：改绑/新建提示可放进注入语；仍不带正文；末尾有回函首两行提醒', () => {
  const notice = '提醒：线程「x」无绑定，已新建会话 new 投递。';
  const withNotice = wakeText(['a.md'], 'lb', notice);
  assert.match(withNotice, /提醒：线程「x」/);
  assert.match(withNotice, /a\.md/);
  assert.match(withNotice, /bridge\.py lb/);
  assert.doesNotMatch(wakeText(['a.md'], 'lb'), /提醒：/);
  assert.match(wakeText(['a.md'], 'lb'), /回函头两行必须是〔线程〕…／〔类型〕…，第一行不要写标题。/);
});

test('源码反查（v0.5.0）：旧 primary/重量/词面 与 slug→topic 都不在选路链；seed 停用', async () => {
  const { fileURLToPath } = await import('node:url');
  const here = fileURLToPath(new URL('..', import.meta.url));
  const logic = readFileSync(join(here, 'logic.js'), 'utf8');
  const index = readFileSync(join(here, 'index.js'), 'utf8');
  for (const [file, src] of [['logic.js', logic], ['index.js', index]]) {
    assert.doesNotMatch(src, /deepseek-harness/, `${file} 仍出现 deepseek-harness 字样`);
    assert.doesNotMatch(src, /\/Users\//, `${file} 仍出现绝对用户路径`);
    assert.doesNotMatch(src, /WB与DSH|DSH消息收发规范/, `${file} 仍写死端点对`);
  }
  for (const dead of ['pickLightestSession', 'shouldAdopt', 'parsePrimary', 'pressureRatio', 'resolveThreadTarget', 'resolveTarget', 'parsePrimary', 'primaryFile']) {
    assert.ok(!logic.includes(dead), `logic.js 仍含已删的 ${dead}`);
    assert.ok(!index.includes(dead), `index.js 仍含已删的 ${dead}`);
  }
  assert.ok(!index.includes('thread-bindings.seed.json'), 'index.js 仍读 seed');
  assert.ok(!index.includes('tokenMeter'), 'index.js 仍读 tokenMeter（决策路径不得有重量）');
  assert.ok(!index.includes('sessionTitle'), 'index.js 仍读 sessionTitle');
  // 〔主题〕只记录：chooseTarget 块内不得出现 topicState / session-topics
  const ct = index.slice(index.indexOf('const chooseTarget'), index.indexOf('const ring = async'));
  assert.ok(ct.length > 0);
  assert.ok(!ct.includes('topicState') && !ct.includes('session-topics') && !ct.includes('parseTopic'), 'chooseTarget 不应读主题');
  // 选路链没有 fallback：chooseTarget 不调用旧 resolve
  assert.ok(!ct.includes('resolveTarget'));
  // 源码里没有把 thread slug 写进 topicState 的代码
  assert.ok(!/recordTopics\([^)]*thread/.test(index), 'recordTopics 不应把 thread 写进主题表');
  // seed 文件已清空（v0.3.3 迁移种子停用）
  const seed = JSON.parse(readFileSync(join(here, 'thread-bindings.seed.json'), 'utf8'));
  assert.deepEqual(seed.threads, []);
  assert.equal(seed.legacySessionId, '');
  // 收件箱由 ws + 端点名拼出
  assert.match(index, /join\(ep\.ws,\s*ep\.slug\)/);
  assert.doesNotMatch(index, /config\.inbox/);
});
