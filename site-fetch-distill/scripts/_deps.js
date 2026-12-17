// 共享依赖解析（包内自包含，2026-12-08 路径脱敏）
// 目的：脚本不硬编码作者本机绝对路径；跨机可用且本机不坏。
// chromium 解析顺序：①标准 node_modules ②WorkBuddy 约定目录（os.homedir 拼）
// PROFILE：os.homedir() + .workbuddy/browser-profiles/xhs，用户可用 XHS_PROFILE 覆盖。
const os = require('os');
const path = require('path');
const fs = require('fs');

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

// 浏览器可执行文件探测（跨 macOS / Windows / Linux）。
// 顺序：环境变量 BROWSER_PATH（或 preferEdge 时 EDGE_PATH）→ 对应平台候选。
// preferEdge=true 时 Edge 优先（小红书登录态依赖 Edge 实测），否则 Chrome 优先。
function findBrowser(preferEdge = false) {
  const envPath = process.env.BROWSER_PATH || (preferEdge ? process.env.EDGE_PATH : '') || process.env.CHROME_PATH;
  if (envPath) {
    if (fs.existsSync(envPath)) return envPath;
    console.error('WARN 环境变量指定的浏览器路径不存在，继续自动探测: ' + envPath);
  }
  const home = os.homedir();
  const edge = [
    '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
    path.join(home, 'AppData/Local/Microsoft/Edge/Application/msedge.exe'),
    '/usr/bin/microsoft-edge', '/usr/bin/microsoft-edge-stable',
  ];
  const chrome = [
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    path.join(home, 'Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    path.join(home, 'AppData/Local/Google/Chrome/Application/chrome.exe'),
    '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable',
    '/usr/bin/chromium', '/usr/bin/chromium-browser', '/snap/bin/chromium',
    '/opt/google/chrome/chrome',
  ];
  return (preferEdge ? [...edge, ...chrome] : [...chrome, ...edge]).find(p => fs.existsSync(p)) || null;
}

// 无图形界面判定（小红书前台模式在无 GUI 环境不可用，须明确报错而非静默失败）
function guiUnavailable() {
  return process.platform === 'linux' && !process.env.DISPLAY && !process.env.WAYLAND_DISPLAY;
}

module.exports = { chromium, PROFILE, findBrowser, guiUnavailable };
