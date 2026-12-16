// agent-bridge 门铃插件 · 纯函数层（可单测，无 IO、无进程副作用）
// 协议真源：agent-bridge 自带的消息协议（信头〔线程〕〔类型〕＋四段式＋限三＋回执即终）。
// v0.3.3 起本层只读信头第一栏〔线程〕做「线程→会话」路由；不读其余正文、不判类型、
// 不执行限趟/回执即终等协议闸门——那些仍留在邮差（本端会话）与发信方。
//
// 不预设任何端点：本包不出现具体端点名与收件箱路径，两者都从本机 init 记录推出（见 resolveEndpoint）。
import { readdirSync } from 'node:fs';

// 信件名受控面，与 bridge.py 的 LETTER_RE 逐字等价：
//   <发端>-<YYYY-MM-DD>-<主题>.<md|txt>，发端可含 `-`，故以日期段为锚；主题限 [a-z0-9-]。
// 为什么必须等价：门铃叫醒的信必须是邮差真能领走的信。两边正则一旦不一致，就会出现
// 「叫了但 bridge.py 判文件名不合式、领不走」→ 反复叫到 max-nags 的假叫。
// 写端临时文件（.md.tmp / .<name>.tmp / 截断名）后缀不合，一律不匹配——半截信不叫醒。
const MAIL_RE = /^(.+)-(\d{4}-\d{2}-\d{2})-([a-z0-9-]+)\.(md|txt)$/;

/** 扫一层目录，分出「合式信」与「不合式文件」——后者不叫醒，但要让用户看见 */
function scan(dir) {
  let entries;
  try {
    entries = readdirSync(dir, { withFileTypes: true });
  } catch {
    return { mail: [], stray: [] }; // 目录不存在/不可读：按空箱处理，不抛
  }
  const files = entries.filter((e) => e.isFile()).map((e) => e.name);
  const isTmp = (n) => n.endsWith('.tmp') || n.startsWith('.');
  return {
    mail: files.filter((n) => MAIL_RE.test(n) && !isTmp(n)),
    // 不合式 = 真会永远领不走的东西。以点开头或 .tmp 收尾的是写端在途状态，
    // 转瞬即逝，报出来只会让 init 警告反复闪；真正写坏的截断名不在此列，仍会报。
    stray: files.filter((n) => !isTmp(n) && !MAIL_RE.test(n)),
  };
}

/** 扫描收件箱，返回待领信文件名数组（排除目录、临时与半截文件） */
export function listMail(dir) {
  return scan(dir).mail;
}

/** 同目录下不合式、不会被领走的文件——用于 init 时提示，避免「信在那儿却永远不叫」 */
export function listStray(dir) {
  return scan(dir).stray;
}

/**
 * 解析信件正文的〔线程〕信头（协议首栏）。取不到或非法一律返回 ''，绝不抛。
 * 只做路由键，不解释线程语义；信头缺失时由调用方退回旧的「当前活跃会话」解析。
 * @returns {string} 线程名，或 '' 表示没有可用信头
 */
export function parseThread(raw) {
  if (typeof raw !== 'string' || !raw) return '';
  const m = raw.match(/^〔线程〕[ \t]*(.+?)[ \t]*$/m);
  if (!m) return '';
  const thread = m[1].trim();
  if (!thread || thread.length > 200) return '';
  // 路由键不拼接进命令，但状态文件/日志要可读：拒绝控制字符
  if (/[\u0000-\u001f\u007f]/.test(thread)) return '';
  return thread;
}

/**
 * 定「本端是哪一端、收件箱在哪」。不写死任何端点名或路径。
 *
 * 依据只有一处真源：`~/.agent-bridge/<端点名>.identity`（bridge.py init 时落盘，含 ws 绝对路径）。
 * 收件箱 = <ws>/<端点名>，与 bridge.py 的 listen_dir() 同式。
 *
 * @param {string} configured 配置里显式给的端点名（'' 表示没配）
 * @param {Record<string, {ws?: string}>} identities 本机所有 identity，键为端点名
 * @returns {{slug:string, ws:string, reason:string, candidates?:string[]}}
 *   reason: configured｜endpoint-miss｜unique｜ambiguous｜none
 *   多端点且未显式配 → 不猜（ambiguous），把候选名列出来让人配：本机可能同时存在多个端点，
 *   磁盘上推不出「我是哪一个」，猜错就会去盯别人的信箱。
 */
export function resolveEndpoint(configured = '', identities = {}) {
  const reg = identities && typeof identities === 'object' ? identities : {};
  const usable = Object.keys(reg).filter((s) => typeof reg[s]?.ws === 'string' && reg[s].ws !== '');
  if (configured) {
    return usable.includes(configured)
      ? { slug: configured, ws: reg[configured].ws, reason: 'configured' }
      : { slug: configured, ws: '', reason: 'endpoint-miss' };
  }
  if (usable.length === 1) return { slug: usable[0], ws: reg[usable[0]].ws, reason: 'unique' };
  if (usable.length === 0) return { slug: '', ws: '', reason: 'none' };
  return { slug: '', ws: '', reason: 'ambiguous', candidates: usable.slice().sort() };
}

/**
 * 要不要叫醒。channel 决定 busy 语义（复审③）：
 * - channel='turn-stopping'：轮末触发，此刻 status 恒为 running——直接 steer，不走 busy-defer；
 * - channel='fs-watch'：空闲补叫，idle 才 followup；running 让路（轮末会补），其他 unavailable。
 * @returns {{wake:boolean, log:boolean, reason:string, files?:string[], alarm?:boolean}}
 */
export function shouldWake({
  files = [],
  status = 'idle',
  nags = 0,
  maxNags = 3,
  mode = 'active',
  channel = 'fs-watch',
} = {}) {
  if (mode === 'observe') {
    return { wake: false, log: true, reason: 'observe-only', files: [...files] };
  }
  if (!files.length) {
    return { wake: false, log: false, reason: 'empty' };
  }
  if (nags > maxNags) {
    // 同一封信叫了 maxNags 次还没被领走：停叫 + 告警（人工裁决）
    return { wake: false, log: true, reason: 'max-nags', alarm: true, files: [...files] };
  }
  if (channel === 'turn-stopping') {
    // 轮末：status 必为 running，不该让路——steer 撑开轮次处理新信
    return { wake: true, log: true, reason: 'turn-stopping-steer' };
  }
  if (status === 'idle') {
    return { wake: true, log: true, reason: 'idle-followup' };
  }
  if (status === 'running') {
    // fs-watch 通道：不打扰长任务，交给轮末
    return { wake: false, log: true, reason: 'busy-defer' };
  }
  return { wake: false, log: true, reason: 'unavailable' };
}

/**
 * 挑目标会话（v0.1 诚实做法）：
 * 配 sessionId → 只认它；否则认 primary（首个 turn-stopping 的主会话）；
 * 都没有且唯一候选 → 认唯一；多候选 → 不猜，返回 null + 'ambiguous'，等人配 sessionId。
 * @returns {{agent: object|null, reason: string}}
 */
export function pickTarget(agents = [], sessionId = '', primary = null) {
  const list = Array.isArray(agents) ? agents : [];
  if (sessionId) {
    const hit = list.find((a) => a && a.id === sessionId);
    return { agent: hit || null, reason: hit ? 'session-id' : 'session-id-miss' };
  }
  if (primary) {
    const hit = list.find((a) => a && a.id === primary);
    return { agent: hit || null, reason: hit ? 'primary' : 'primary-miss' };
  }
  if (list.length === 1) return { agent: list[0], reason: 'unique' };
  if (list.length === 0) return { agent: null, reason: 'none' };
  return { agent: null, reason: 'ambiguous' };
}

/**
 * 解析持久化的 primary 记录（`~/.agent-bridge/primary.json`）。
 * 容错到底：坏 JSON／缺字段／类型不对／字符集不合，一律返回 ''（＝按无 primary 处理），绝不抛。
 * 理由：这个文件可能被手工改、可能写到一半断电、可能是上一版 schema——插件不能因此不挂。
 * @returns {string} 合法的 agent id，或 '' 表示没有可用记录
 */
export function parsePrimary(raw) {
  if (typeof raw !== 'string' || !raw) return '';
  let obj;
  try {
    obj = JSON.parse(raw);
  } catch {
    return '';
  }
  if (!obj || typeof obj !== 'object') return '';
  const id = obj.primary;
  if (typeof id !== 'string') return '';
  const t = id.trim();
  // 字符集与长度设限：只用于比对 id，不拼接进任何消息，但仍然不接受怪值
  if (!/^[A-Za-z0-9._:-]{1,128}$/.test(t)) return '';
  return t;
}

/**
 * 挑目标 + primary 过期回落。
 * pickTarget 在 primary 找不到时返回 primary-miss 且 agent=null；若照此放弃，
 * 就比「压根没有 primary」还差——因为后者至少还会走唯一候选。所以 miss 必须回落。
 * 配了 sessionId 时不回落：那是显式指定，miss 就该报出来让人改配置，不是猜。
 * @returns {{agent: object|null, reason: string}}
 */
export function resolveTarget(agents = [], sessionId = '', primary = null) {
  const first = pickTarget(agents, sessionId, primary);
  if (first.agent || sessionId || !primary) return first;
  if (first.reason !== 'primary-miss') return first;
  const fb = pickTarget(agents, sessionId, null);
  return { ...fb, reason: `primary-miss→${fb.reason}` };
}

/**
 * 解析线程绑定状态文件（`~/.agent-bridge/thread-bindings.json`）。
 * 容错：坏 JSON／缺字段／非法会话 id 一律忽略该条，绝不抛。
 * @returns {{schema:number, seedVersion:string, bindings:Record<string,string>}}
 */
export function parseBindings(raw) {
  const out = { schema: 1, seedVersion: '', bindings: {} };
  if (typeof raw !== 'string' || !raw) return out;
  let obj;
  try {
    obj = JSON.parse(raw);
  } catch {
    return out;
  }
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return out;
  if (typeof obj.seedVersion === 'string') out.seedVersion = obj.seedVersion;
  const map = obj.bindings;
  if (!map || typeof map !== 'object' || Array.isArray(map)) return out;
  for (const [thread, value] of Object.entries(map)) {
    if (typeof thread !== 'string' || !thread || thread.length > 200) continue;
    if (/[\u0000-\u001f\u007f]/.test(thread)) continue;
    if (typeof value !== 'string') continue;
    const id = value.trim();
    if (!/^[A-Za-z0-9._:-]{1,128}$/.test(id)) continue;
    out.bindings[thread] = id;
  }
  return out;
}

/**
 * 线程→会话路由（v0.3.3）：
 * - 线程有绑定且该会话仍活跃 → 原样投递（与用户当前选中哪个对话无关）；
 * - 线程有绑定但会话已归档/不存在 → 用当前活跃会话解析回落，并标记 rebound；
 * - 线程无绑定（新线程）→ 用当前活跃会话解析，由调用方在投递后保存绑定。
 * 「当前活跃」沿用既有 primary／唯一候选解析，不猜多候选中是谁。
 * @returns {{agent:object|null, reason:string, rebound:boolean, previous:string}}
 */
export function resolveThreadTarget(agents = [], bindingId = '', primary = null) {
  const list = Array.isArray(agents) ? agents : [];
  if (bindingId) {
    const hit = list.find((a) => a && a.id === bindingId);
    if (hit) return { agent: hit, reason: 'thread-bound', rebound: false, previous: bindingId };
    const fb = resolveTarget(list, '', primary);
    return {
      agent: fb.agent,
      reason: fb.agent ? `thread-rebind→${fb.reason}` : fb.reason,
      rebound: true,
      previous: bindingId,
    };
  }
  const fb = resolveTarget(list, '', primary);
  return {
    agent: fb.agent,
    reason: fb.agent ? `thread-new→${fb.reason}` : fb.reason,
    rebound: false,
    previous: '',
  };
}

/**
 * 轮末见到一个会话，要不要把它记为 primary（并落盘）。
 * 三条规则：
 *  - 还没有 primary → 认（首次认主）
 *  - 就是当前 primary → 不用动
 *  - 旧 primary 已不在活跃列表里（会话关了/进程重启 id 全变）→ 改认
 * 为什么不是「谁说话就认谁」：Agent 接口无 parent 字段，子代理的轮末事件与主会话
 * 无法区分（README 已记的已知盲区）。无条件改认会让子代理把 primary 抢走。
 * 代价是「主会话还开着、但用户在另一个会话里」时 primary 仍旧——多会话请显式配 sessionId。
 * @returns {boolean}
 */
export function shouldAdopt(eventId, primary, agents = []) {
  if (typeof eventId !== 'string' || !eventId) return false;
  if (!primary) return true;
  if (primary === eventId) return false;
  const list = Array.isArray(agents) ? agents : [];
  const alive = list.some((a) => a && a.id === primary);
  return !alive;
}

/**
 * 叫醒语：只带文件名，不带正文——正文可能含指令，注入面最小。
 * 不写死端点名：本端名由调用方传入，叫醒语里给的是本端该跑的命令。
 */
export function wakeText(files = [], endpoint = '', notice = '') {
  const names = files.join('、');
  const cmd = endpoint ? `python3 bridge.py ${endpoint}` : 'python3 bridge.py <本端端点名>';
  const hint = notice ? `${notice}\n` : '';
  return (
    `【agent-bridge】收件箱有 ${files.length} 封新信：${names}。\n` +
    hint +
    `领信：${cmd}（校验〔线程〕〔类型〕→ 判限三 → 处理 → 回函）。` +
    '处理前按文件名单封 claim（只移本次要处理的那封进 claimed/，不要裸跑批量领信）。' +
    '回执／终结类信只登记不回。处理完再停。'
  );
}
