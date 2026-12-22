// agent-bridge 门铃插件 · 纯函数层（可单测，无 IO、无进程副作用）
// 协议真源：agent-bridge 自带的消息协议（信头〔线程〕〔类型〕＋四段式＋限三＋回执即终）。
// v0.3.3 起本层只读信头第一栏〔线程〕做「线程→会话」路由；不读其余正文、不判类型、
// 不执行限趟/回执即终等协议闸门——那些仍留在邮差（本端会话）与发信方。
// v0.5.0 选路重写：thread-bindings-only（绑定延续／归档剪绑／无绑定新建）＋〔投给〕直投；
// 只读〔主题〕用于投递成功后的记录，绝不参与匹配/选路。重量、primary、词面一律退场。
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
 * 只做路由键，不解释线程语义；v0.5.0 起缺头/坏头＝不投不建（没有回退）。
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

const SESSION_ID_RE = /^[A-Za-z0-9._:-]{1,128}$/;

/**
 * 解析〔投给〕信头（v0.5.0）：发函方显式指定某会话。
 * @returns {string|null} null＝没有这一行；''＝有行但值非法；否则为 trim 后的 session id
 */
export function parseDeliverTo(raw) {
  if (typeof raw !== 'string' || !raw) return null;
  const m = raw.match(/^〔投给〕[ \t]*(.*?)[ \t]*$/m);
  if (!m) return null;
  const id = m[1].trim();
  if (!id || !SESSION_ID_RE.test(id)) return '';
  return id;
}

/**
 * 解析〔主题〕信头（v0.5.0）：只作投递成功后的记录用，不参与任何选路。
 * 2–6 个词，空白/顿号/逗号/分号分隔；小写归一化并去重。
 * @returns {string[]|null} null＝没有这一行或格式非法（1 个词、>6 个词、含控制字符等）；否则为主题词数组
 */
export function parseTopic(raw) {
  if (typeof raw !== 'string' || !raw) return null;
  const m = raw.match(/^〔主题〕[ \t]*(.*?)[ \t]*$/m);
  if (!m) return null;
  const parts = m[1].split(/[\s\u3000、，,;；]+/u).map((x) => x.trim()).filter(Boolean);
  if (parts.length < 2 || parts.length > 6) return null;
  const out = [];
  for (const part of parts) {
    if (part.length > 40) return null;
    if (/[\u0000-\u001f\u007f]/.test(part)) return null;
    const t = part.toLowerCase();
    if (!out.includes(t)) out.push(t);
  }
  return out.length >= 2 ? out : null;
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
 * 全量剪掉失效绑定（v0.5.0，纯函数）。
 * 失效＝目标在 archivedIds，或不在 liveIds（live 集由接线层先排除子代理/归档再传入）。
 * 不抛；不改入参；返回新对象与逐条原因。
 * @returns {{kept:Record<string,string>, removed:{thread:string,id:string,reason:string}[], counts:{archived:number,notLive:number}}}
 */
export function pruneBindings(bindings = {}, { liveIds = [], archivedIds = [] } = {}) {
  const live = liveIds instanceof Set ? liveIds : new Set(Array.isArray(liveIds) ? liveIds : []);
  const archived = archivedIds instanceof Set ? archivedIds : new Set(Array.isArray(archivedIds) ? archivedIds : []);
  const map = bindings && typeof bindings === 'object' && !Array.isArray(bindings) ? bindings : {};
  const kept = {};
  const removed = [];
  for (const [thread, id] of Object.entries(map)) {
    if (typeof thread !== 'string' || typeof id !== 'string') {
      removed.push({ thread: String(thread), id: String(id), reason: 'malformed' });
      continue;
    }
    if (archived.has(id)) { removed.push({ thread, id, reason: 'archived' }); continue; }
    if (!live.has(id)) { removed.push({ thread, id, reason: 'not-live' }); continue; }
    kept[thread] = id;
  }
  return {
    kept,
    removed,
    counts: {
      archived: removed.filter((x) => x.reason === 'archived').length,
      notLive: removed.filter((x) => x.reason === 'not-live').length,
    },
  };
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
    '回执／终结类信只登记不回。处理完再停。\n回函头两行必须是〔线程〕…／〔类型〕…，第一行不要写标题。'
  );
}
