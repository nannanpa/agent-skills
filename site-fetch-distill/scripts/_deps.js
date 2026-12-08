// 共享依赖解析（包内自包含，2026-12-08 路径脱敏）
// 目的：脚本不硬编码作者本机绝对路径；跨机可用且本机不坏。
// chromium 解析顺序：①标准 node_modules ②WorkBuddy 约定目录（os.homedir 拼）
// PROFILE：os.homedir() + .workbuddy/browser-profiles/xhs，用户可用 XHS_PROFILE 覆盖。
const os = require('os');
const path = require('path');

function loadChromium() {
  try {
    return require('playwright-core').chromium;
  } catch (e) {
    if (e.code !== 'MODULE_NOT_FOUND') throw e;
  }
  // WorkBuddy 约定位置：~/.workbuddy/binaries/node/workspace/node_modules/playwright-core
  const fallback = path.join(os.homedir(), '.workbuddy', 'binaries', 'node', 'workspace', 'node_modules', 'playwright-core');
  try {
    return require(fallback).chromium;
  } catch (e2) {
    throw new Error('playwright-core 未找到。请执行: npm i playwright-core，或将其放到 WorkBuddy 的 node workspace。原始错误: ' + e2.message);
  }
}

const chromium = loadChromium();
const PROFILE = process.env.XHS_PROFILE || path.join(os.homedir(), '.workbuddy', 'browser-profiles', 'xhs');

module.exports = { chromium, PROFILE };
