// 测试脚本的 HOME 隔离闸门（2026-12-16 事故修复）
//
// 为什么必须有：verify-* 测试会对 `$HOME/.agent-bridge` 做状态读写；一旦运行者忘了把 HOME
// 指向临时目录，就会污染甚至清掉真实的 `~/.agent-bridge`（2026-12-16 02:06 已发生一次）。
// 所有 test/verify 脚本启动时必须先调用 assertTempHome()；不是临时目录就拒绝运行。
//
// 同时提供 freshHome()：给每个场景新建独立的临时 HOME，测试不再删除任何 `.agent-bridge` 目录。
import { homedir, tmpdir, userInfo } from 'node:os';
import { mkdtempSync, realpathSync } from 'node:fs';
import { join, sep } from 'node:path';

function real(p) {
  try {
    return realpathSync(p);
  } catch {
    return p;
  }
}

/** HOME 必须是临时目录（且不是真实用户 home）；否则报「隔离泄漏风险」并退出。 */
export function assertTempHome() {
  const current = homedir();
  const realCurrent = real(current);
  const realUserHome = real(userInfo().homedir);
  const roots = new Set(['/tmp', '/private/tmp', '/var/tmp', '/private/var/tmp', tmpdir()].map(real));
  const inTemp = [...roots].some((root) => realCurrent.startsWith(root.endsWith(sep) ? root : root + sep));
  if (!inTemp || realCurrent === realUserHome) {
    console.error(
      `隔离泄漏风险：HOME 必须指向临时目录（当前 HOME=${current}）。` +
      `请用 HOME=$(mktemp -d) 运行本测试；拒绝在真实 HOME 下运行。`,
    );
    process.exit(2);
  }
}

/** 每个场景一个全新临时 HOME；调用方负责在 import 依赖 homedir() 的模块前设置 process.env.HOME。 */
export function freshHome(label = 'abtest') {
  return mkdtempSync(join(tmpdir(), `ab-home-${label}-`));
}
