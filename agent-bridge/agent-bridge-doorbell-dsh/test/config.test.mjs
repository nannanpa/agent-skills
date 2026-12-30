import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { Config } from '../index.js';
import { assertTempHome } from './_home-guard.mjs';

assertTempHome();

test('Config.mode 默认 observe，可校验 active/observe，且是 volatile（配置页热切）', () => {
  assert.equal(Config({}).mode.get(), 'observe');
  assert.equal(Config({ mode: 'active' }).mode.get(), 'active');
  assert.throws(() => Config({ mode: 'unknown' }));
  assert.equal(Config.dict.mode.meta.volatile, true);
});

test('v0.5.0 不再有全局 sessionId / primaryFile；绑定文件仍可配', () => {
  assert.equal(Config.dict.sessionId, undefined);
  assert.equal(Config.dict.primaryFile, undefined);
  assert.equal(Config({}).bindingsFile, '');
});

test('heavyPressure/heavyMessages 只留兼容字段并标已废弃（不再参与选路）', () => {
  assert.equal(Config({}).heavyPressure, 0.35);
  assert.equal(Config({}).heavyMessages, 300);
  assert.match(String(Config.dict.heavyPressure.meta.description || ''), /已废弃/);
  assert.match(String(Config.dict.heavyMessages.meta.description || ''), /已废弃/);
});

test('package.json／locale／client：0.5.3, displayName=自动叫醒, 短描述, 开关在 plugins.bundle.config', () => {
  const here = fileURLToPath(new URL('..', import.meta.url));
  const pkg = JSON.parse(readFileSync(join(here, 'package.json'), 'utf8'));
  assert.equal(pkg.version, '0.5.3');
  assert.equal(pkg.engines.dsh, '>=0.3.0-rc.2 <0.5.0-0', '须放行 0.3/0.4 全系并挡住 0.5 预发布');
  assert.equal(pkg.displayName, '自动叫醒');
  assert.ok(pkg.dsh.client.inject.includes('@deepseek-ai/dsh-client-ui-settings'));
  const zh = JSON.parse(readFileSync(join(here, 'locale', 'zh.json'), 'utf8'));
  const en = JSON.parse(readFileSync(join(here, 'locale', 'en.json'), 'utf8'));
  assert.ok(en.meta.description.includes('auto-wake'), 'en 文案含 auto-wake');
  assert.equal(zh.meta.description, '共享目录通讯桥的门铃。插件详情页的「自动叫醒」开关＝开 active／关 observe；总开关停用＝全停。');
  const client = readFileSync(join(here, 'client.js'), 'utf8');
  assert.match(client, /plugins\.bundle\.config/);       // 开关挪到插件详情页第一眼
  assert.equal(pkg.name, 'agent-bridge-doorbell-dsh');
  assert.ok(client.includes(`id: '${pkg.name}'`), 'client 模块 id 必须等于包名');
  assert.ok(client.includes(`BUNDLE = '${pkg.name}'`), 'slot key 必须等于包名');
  const patch = readFileSync(join(here, 'cordis.patch.yml'), 'utf8');
  assert.ok(patch.includes(`name: '${pkg.name}'`), 'Host 行名必须等于包名');
  assert.ok(!client.includes('@local/') && !patch.includes('@local/'), '发布包不得残留本地开发名');
  assert.match(client, /configForms/);
  assert.match(client, /useSyncExternalStore/);
  assert.ok(!client.includes('masterHint') && !client.includes('purpose'), '长三态说明应已从开关旁移除（进 README）');
  const readme = readFileSync(join(here, 'README.md'), 'utf8');
  assert.match(readme, /三种状态/);
});

test('0.5.3 署名：author 与随包 LICENSE 齐全', () => {
  const here = fileURLToPath(new URL('..', import.meta.url));
  const pkg = JSON.parse(readFileSync(join(here, 'package.json'), 'utf8'));
  assert.equal(pkg.author, '马斌（nannanpa）');
  assert.ok(pkg.files.includes('LICENSE'), 'files 须含 LICENSE');
  const license = readFileSync(join(here, 'LICENSE'), 'utf8');
  assert.match(license, /Copyright \(c\) 2026 nannanpa/);
});

test('0.5.3 冒烟：版本号一致（package.json = index.js VERSION = README 标题 = 日志示例 = CHANGELOG 条目）', () => {
  const here = fileURLToPath(new URL('..', import.meta.url));
  const pkg = JSON.parse(readFileSync(join(here, 'package.json'), 'utf8'));
  const v = pkg.version;
  const esc = v.replace(/\./g, '\\.');
  const idx = readFileSync(join(here, 'index.js'), 'utf8');
  assert.match(idx, new RegExp(`const VERSION = '${v}';`),
    `index.js VERSION 须等于 package.json version (${v})——0.5.1 曾漏改，此断言防复发`);
  const readme = readFileSync(join(here, 'README.md'), 'utf8');
  assert.match(readme, new RegExp(`README（v${esc}\\）`), 'README 标题须标当前版本');
  assert.match(readme, new RegExp(`门铃挂上 v${esc} `), 'README 日志示例须用当前版本');
  const changelog = readFileSync(join(here, 'CHANGELOG.md'), 'utf8');
  assert.match(changelog, new RegExp(`## v${esc}（`), 'CHANGELOG 须有当前版本条目');
});

test('0.5.3 冒烟：发布文档不指名道姓（决策者叙述中性，正式署名除外）', () => {
  const here = fileURLToPath(new URL('..', import.meta.url));
  const ALLOW = /作者：马斌（nannanpa）|`author: 马斌（nannanpa）`/;
  const bad = [];
  for (const f of ['README.md', 'CHANGELOG.md']) {
    readFileSync(join(here, f), 'utf8').split('\n').forEach((l, i) => {
      if (l.includes('马斌') && !ALLOW.test(l)) bad.push(`${f}:${i + 1}: ${l.trim().slice(0, 120)}`);
    });
  }
  assert.deepEqual(bad, [],
    `README/CHANGELOG 中「马斌」只允许出现在正式署名行，决策者叙述一律中性：\n${bad.join('\n')}`);
  // 反例：抽取逻辑确实能抓住指名叙述（防止断言永远为绿的假验收）
  assert.ok(!ALLOW.test('所以按马斌预案：client 自绘'), '反例：指名叙述不得被署名白名单放过');
  assert.ok(ALLOW.test('作者：马斌（nannanpa）；MIT LICENSE 随包。'), '正例：正式署名行应被放行');
});
