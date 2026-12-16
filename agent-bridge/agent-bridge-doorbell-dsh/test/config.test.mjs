import test from 'node:test';
import assert from 'node:assert/strict';
import { Config } from '../index.js';
import { assertTempHome } from './_home-guard.mjs';

assertTempHome();

test('Config.mode 默认 observe，可校验 active/observe', () => {
  assert.equal(Config({}).mode.get(), 'observe');
  assert.equal(Config({ mode: 'active' }).mode.get(), 'active');
  assert.throws(() => Config({ mode: 'unknown' }));
});

test('Config.mode 是 volatile 字段，供配置页热切', () => {
  assert.equal(Config.dict.mode.meta.volatile, true);
});

test('v0.3.3：不再有全局 sessionId，线程绑定状态改用 bindingsFile', () => {
  assert.equal(Config.dict.sessionId, undefined);
  assert.equal(Config({}).bindingsFile, '');
});
