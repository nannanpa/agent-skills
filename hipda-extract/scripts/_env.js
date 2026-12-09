// _env.js：环境解析与前置校验（依赖可达性通用化，2026-12-08）
// 三个浏览器脚本（discuz_read / discuz_harvest / discuz_login）共用。
// 可覆盖环境变量：
//   HIPDA_PROFILE   —— 浏览器 profile 目录（默认 ~/.workbuddy/browser-profiles/4d4y）
//   HIPDA_EDGE_PATH —— Chromium 内核浏览器可执行文件（默认 macOS Edge）
// 报错全部中文＋非零退出码；判据：缺什么指什么，给出下一步动作。
const fs = require('fs');
const path = require('path');
const os = require('os');

function loadPlaywright() {
  try { return require('playwright-core'); } catch (_) {}
  try {
    return require(path.join(os.homedir(), '.workbuddy/binaries/node/workspace/node_modules/playwright-core'));
  } catch (_) {}
  console.error('缺 playwright-core，三选一装好再跑：\n'
    + '  1) npm install -g playwright-core\n'
    + '  2) 任意目录 npm install playwright-core，并设 NODE_PATH 指向其 node_modules\n'
    + '  3) 已有装好的目录：设 NODE_PATH 指向它');
  process.exit(1);
}

const PROFILE = process.env.HIPDA_PROFILE
  || path.join(os.homedir(), '.workbuddy/browser-profiles/4d4y');
const EDGE = process.env.HIPDA_EDGE_PATH
  || '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge';

function assertEnv() {
  if (!fs.existsSync(PROFILE)) {
    console.error('浏览器 profile 不存在: ' + PROFILE
      + '\n首次使用先建 profile 并登录论坛一次，步骤见 SKILL.md「首次使用（新机器从零跑通）」一节。');
    process.exit(1);
  }
  if (!fs.existsSync(EDGE)) {
    console.error('找不到浏览器可执行文件: ' + EDGE
      + '\n设环境变量 HIPDA_EDGE_PATH 指向本机 Edge/Chrome 可执行文件后重跑。');
    process.exit(1);
  }
}

module.exports = { loadPlaywright, PROFILE, EDGE, assertEnv };
