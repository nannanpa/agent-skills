// agent-bridge 门铃插件 · 接线层（只叫醒，不执行协议）
// 触发点 A：agent/turn-stopping —— 轮次将关时 steer(...) 撑开轮次（dsh 0.2.2-rc.3）
// 触发点 B：fs.watch(inbox) —— 空闲补叫：新信落盘且目标 idle → followup；running 让路
// 三道保险：防抖合并 / 超 maxNags 告警停叫 / 监听器吞异常只写日志
// 复审整改：export name/inject/apply(ctx,config)；ctx.agents.list() 服务；轮末直接 steer；
//           UserMessage 带 source:{kind:'user'}＋randomUUID；baseline 水位只叫新信；ctx.effect 清理
import { watch, existsSync, mkdirSync, appendFileSync, readdirSync, readFileSync, writeFileSync, renameSync, unlinkSync } from 'node:fs';
import { join, isAbsolute, dirname } from 'node:path';
import { homedir } from 'node:os';
import { randomUUID } from 'node:crypto';
import {
  listMail, listStray, shouldWake, resolveEndpoint,
  parseThread, parseBindings, parseDeliverTo, parseTopic, pruneBindings, wakeText,
} from './logic.js';
import Schema from '@deepseek-ai/schemastery';

const VERSION = '0.5.0';
const SEED_VERSION = '0.3.3';
const LOG_DIR = join(homedir(), '.agent-bridge');

/**
 * 插件配置。mode 是自动叫醒开关：active 自动叫醒，observe 只监听记日志。
 * 声明为 volatile，插件页配置里拨动后原地更新运行中的实例，不重载插件。
 */
export const Config = Schema.object({
  endpoint: Schema.string().default(''),
  mode: Schema.union(['observe', 'active']).default('observe').volatile()
    .description('自动叫醒：开（active）有新信自动叫醒本端会话；关（observe）只监听记日志、不叫醒；总开关停用＝全停。'),
  bindingsFile: Schema.string().default(''),
  // v0.5.0 已废弃：只留字段兼容旧配置，不读、不参与选路。
  heavyPressure: Schema.number().default(0.35)
    .description('【已废弃 v0.5.0】不再参与选路，仅为兼容旧配置保留。'),
  heavyMessages: Schema.number().default(300)
    .description('【已废弃 v0.5.0】不再参与选路，仅为兼容旧配置保留。'),
  debounceMs: Schema.number().default(1500),
  maxNags: Schema.number().default(3),
});

// 本机 identity：`<端点名>.identity`，由 bridge.py init 落盘（{slug, ws, created}）。
// 这是「本端是谁、收件箱在哪」的唯一真源。读不出来／字段不全的条目直接丢——
// 不猜端点名、不回落任何默认路径：写死一次，换个用户、换个收件箱就错一次。
function loadIdentities() {
  const out = {};
  let names = [];
  try {
    names = readdirSync(LOG_DIR).filter((n) => n.endsWith('.identity'));
  } catch {
    return out;
  }
  for (const n of names) {
    try {
      const o = JSON.parse(readFileSync(join(LOG_DIR, n), 'utf8'));
      const slug = typeof o?.slug === 'string' && o.slug ? o.slug : n.replace(/\.identity$/, '');
      const ws = typeof o?.ws === 'string' && isAbsolute(o.ws) ? o.ws : '';
      if (slug) out[slug] = { ws };
    } catch {}
  }
  return out;
}

export const name = 'agent-bridge-doorbell-dsh';
export const inject = ['agents']; // 复审①：声明依赖 agents 服务

export function apply(ctx, config = {}) {
  // 复审①：config 从第二参取，不再读 ctx.config
  // 收件箱不再由路径配置给，而是「端点名 → identity → ws → ws/端点名」，与 bridge.py listen_dir 同式。
  // 配置里只剩端点名（可省略）；路径改了只改 identity，插件不用跟着改。
  const ep = resolveEndpoint(config.endpoint || '', loadIdentities());
  const endpoint = ep.slug;
  const inbox = ep.ws ? join(ep.ws, ep.slug) : '';
  const debounceMs = config.debounceMs ?? 1500;
  const maxNags = config.maxNags ?? 3;
  const bindingsFile = config.bindingsFile || join(LOG_DIR, 'thread-bindings.json');
  const topicsFile = join(LOG_DIR, 'session-topics.json');
  // mode 是 volatile Config：配置页拨动后引用原地更新，必须每次取 .get()。
  const modeRef = config.mode;
  const currentMode = () => {
    const value = typeof modeRef?.get === 'function' ? modeRef.get() : modeRef;
    return value === 'active' ? 'active' : 'observe';
  };
  // 可选服务走 ctx.get()：当前 profile 有 sessionController/workspaceRegistry，
  // 缺 sessionController 时退 agents.create；缺 workspaceRegistry 时用 ep.ws 的 cwd；缺服务不让插件挂不上。
  const service = (name) => {
    try {
      if (typeof ctx.get === 'function') {
        const found = ctx.get(name);
        if (found) return found;
      }
    } catch {}
    try {
      return ctx[name];
    } catch {
      return undefined;
    }
  };

  const nags = new Map(); // 文件名 → 已叫次数（防死循环计数）
  let timer = null;
  let watcher = null;

  const log = (line) => {
    try {
      mkdirSync(LOG_DIR, { recursive: true });
      appendFileSync(join(LOG_DIR, 'doorbell.log'), `${new Date().toISOString()} ${line}\n`);
    } catch {} // 日志写不走也不能影响 DSH 正常一轮
  };


  // 线程→会话绑定（v0.5.0）：thread-bindings-only 是唯一的相关性记忆。
  // v0.3.3 的 seed 迁移在 v0.5.0 停用：不再读迁移种子。
  // 老会话已归档，seed 里 47 条 legacy 绑定会把死绑定种回来 → 绝不能加载。
  // SEED_VERSION 保持 '0.3.3' 不升级；只写回原值，不触发迁移。
  let bindingState = { schema: 1, seedVersion: SEED_VERSION, bindings: {} };
  const saveBindingState = () => {
    const tmp = `${bindingsFile}.tmp`;
    try {
      mkdirSync(dirname(bindingsFile), { recursive: true });
      writeFileSync(tmp, `${JSON.stringify({
        schema: 1,
        seedVersion: bindingState.seedVersion || SEED_VERSION,
        bindings: bindingState.bindings,
        updated: new Date().toISOString(),
      })}\n`);
      renameSync(tmp, bindingsFile);
    } catch (e) {
      log(`[bindings] 落盘失败 ${e?.code ?? e?.message}（本次运行仍用内存值）`);
      try { unlinkSync(tmp); } catch {}
    }
  };

  const loadBindings = () => {
    let state = { schema: 1, seedVersion: SEED_VERSION, bindings: {} };
    try {
      state = parseBindings(readFileSync(bindingsFile, 'utf8'));
    } catch (e) {
      if (e?.code !== 'ENOENT') log(`[bindings] 载入失败 ${e?.code ?? e?.message}：按无绑定处理`);
    }
    if (!state.seedVersion) state.seedVersion = SEED_VERSION;
    bindingState = state;
    log(`[bindings] 载入 ${Object.keys(bindingState.bindings).length} 条`);
  };
  loadBindings();

  // ── 〔主题〕记录（v0.5.0）────────────────────────────────────────────
  // 只作账本：投递成功后记下（真实〔主题〕词 → 实际投递会话）。
  // 不匹配、不参与选路；线程 slug 绝不入表（slug 泛词已证死）。
  // schema: { schema:1, updated, sessions: { <sessionId>: { terms:[...], updatedAt } } }
  let topicState = { schema: 1, updated: '', sessions: {} };
  const saveTopicState = () => {
    const tmp = `${topicsFile}.tmp`;
    try {
      mkdirSync(dirname(topicsFile), { recursive: true });
      writeFileSync(tmp, `${JSON.stringify({ schema: 1, updated: topicState.updated, sessions: topicState.sessions })}\n`);
      renameSync(tmp, topicsFile);
    } catch (e) {
      log(`[topics] 落盘失败 ${e?.code ?? e?.message}`);
      try { unlinkSync(tmp); } catch {}
    }
  };
  const loadTopicState = () => {
    try {
      const raw = JSON.parse(readFileSync(topicsFile, 'utf8'));
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return;
      const src = raw.sessions && typeof raw.sessions === 'object' && !Array.isArray(raw.sessions) ? raw.sessions : {};
      const sessions = {};
      for (const [sid, v] of Object.entries(src)) {
        if (!/^[A-Za-z0-9._:-]{1,128}$/.test(sid)) continue;
        const terms = Array.isArray(v?.terms) ? v.terms.filter((t) => typeof t === 'string' && t) : [];
        if (!terms.length) continue;
        sessions[sid] = { terms: [...new Set(terms)], updatedAt: typeof v.updatedAt === 'string' ? v.updatedAt : '' };
      }
      topicState = { schema: 1, updated: typeof raw.updated === 'string' ? raw.updated : '', sessions };
    } catch (e) {
      if (e?.code !== 'ENOENT') log(`[topics] 载入失败 ${e?.code ?? e?.message}：按空表处理`);
    }
  };
  const recordTopics = (sessionId, terms) => {
    if (!sessionId || !Array.isArray(terms) || terms.length < 2) return false;
    const now = new Date().toISOString();
    const cur = topicState.sessions[sessionId] || { terms: [], updatedAt: '' };
    const merged = [...new Set([...(cur.terms || []), ...terms])];
    topicState.sessions[sessionId] = { terms: merged, updatedAt: now };
    topicState.updated = now;
    saveTopicState();
    log(`[topics] 记录 ${terms.length} 个主题词 → ${sessionId}（累计 ${merged.length}）`);
    return true;
  };

  const bindingOf = (thread) => (thread ? bindingState.bindings[thread] || '' : '');
  const saveBinding = (thread, id) => {
    if (!thread || !id) return;
    const old = bindingState.bindings[thread] || '';
    if (old === id) return;
    bindingState.bindings[thread] = id;
    saveBindingState();
    log(`[bindings] ${old ? `改绑 ${thread}: ${old} → ${id}` : `绑定 ${thread} → ${id}`}`);
  };

  // 复审②：ctx.agents 是服务，取列表走 list()
  const agentList = () => {
    try {
      return typeof ctx.agents?.list === 'function' ? ctx.agents.list() : [];
    } catch (e) {
      log(`[error] agents.list: ${e?.message ?? e}`);
      return [];
    }
  };

  const agentById = (id) => {
    if (!id) return null;
    const hit = agentList().find((a) => a && a.id === id);
    if (hit) return hit;
    try {
      if (typeof ctx.agents?.get === 'function') return ctx.agents.get(id) || null;
    } catch {}
    return null;
  };

  const isArchived = (id) => {
    if (!id) return false;
    const registry = service('workspaceRegistry');
    const archived = registry?.archivedSessionIds;
    if (!archived) return false;
    try {
      if (typeof archived.has === 'function') return archived.has(id);
      if (typeof archived.includes === 'function') return archived.includes(id);
    } catch {}
    return false;
  };

  // 可被选为目标的本端会话：排除子代理与已归档会话。
  const selectableAgents = () => agentList().filter((agent) => {
    if (!agent?.id) return false;
    const header = agent.session?.header;
    if (header?.origin === 'subagent' || (Number(header?.delegationDepth) || 0) > 0) return false;
    if (isArchived(agent.id)) return false;
    return true;
  });

  const archivedIdList = () => {
    const registry = service('workspaceRegistry');
    const archived = registry?.archivedSessionIds;
    if (!archived) return [];
    try { return Array.from(archived); } catch { return []; }
  };

  // 「可留集」：仍在某 workspace.sessionIds 内且未归档的会话。该列由
  // workspaceRegistry 启动时从 sessionPersistence 的持久头建立，不是 live 名单；
  // 归档不会从 sessionIds 摘除，因此必须另减 archivedSessionIds。
  const knownSessionIds = () => {
    const registry = service('workspaceRegistry');
    if (!registry || typeof registry.list !== 'function') return null;
    const archived = new Set(archivedIdList());
    const ids = new Set();
    for (const workspace of registry.list()) {
      for (const id of workspace?.sessionIds ?? []) {
        if (!archived.has(id)) ids.add(id);
      }
    }
    return ids;
  };

  // 全量对账——只删已归档、或已不在持久 workspace 名单且不 live 的绑定；
  // 休眠但仍在 sessionIds 的绑定保留（可投与否由 chooseTarget 另判）。
  // 幂等（无变化不写盘）；首启和每次 ring 开头都跑。
  const pruneBindingsNow = (where) => {
    const known = knownSessionIds();
    if (!known) {
      log(`[bindings] prune ${where}: workspaceRegistry 不可用，跳过（不清绑定）`);
      return;
    }
    // 「可投集」仍是 selectableAgents()；「可留集」＝可投集 ∪ 持久 workspace 成员集。
    const liveIds = selectableAgents().map((a) => a.id);
    const keepIds = new Set([...known, ...liveIds]);
    const archivedIds = archivedIdList();
    const res = pruneBindings(bindingState.bindings, { liveIds: [...keepIds], archivedIds });
    if (res.removed.length) {
      bindingState.bindings = res.kept;
      saveBindingState();
      log(`[bindings] prune ${where}: 删 ${res.removed.length} 条（archived=${res.counts.archived} not-live=${res.counts.notLive}）剩 ${Object.keys(res.kept).length} 条`);
    }
    // 主题记录也按可留集保留休眠会话；它只记不投，不影响选路。
    let droppedTopics = 0;
    for (const sid of Object.keys(topicState.sessions)) {
      if (!keepIds.has(sid)) { delete topicState.sessions[sid]; droppedTopics += 1; }
    }
    if (droppedTopics) {
      topicState.updated = new Date().toISOString();
      saveTopicState();
      log(`[topics] prune ${where}: 删 ${droppedTopics} 个不可留的会话条目`);
    }
    return res;
  };

  loadTopicState();
  pruneBindingsNow('init');

  // v0.5.0：新建会话只按本端 inbox 的 workspace 与宿主默认 preset 建，不再参考任何“被选中的”会话。
  // sessionController.create 优先（带默认 preset 挂载/模型选择并挂回 workspace）；没有该服务才退 agents.create。
  const createCleanSession = async () => {
    const sessionController = service('sessionController');
    const registry = service('workspaceRegistry');
    const cwd = ep.ws || '';
    let workspaceId = '';
    if (registry && typeof registry.list === 'function' && cwd) {
      try {
        const norm = (x) => (typeof x === 'string' ? x.replace(/\/+$/, '') : '');
        const ws = registry.list().find((w) => w && norm(w.path) === norm(cwd));
        if (ws?.id) workspaceId = ws.id;
      } catch (e) {
        log(`[create] workspace 定位失败：${e?.message ?? e}`);
      }
    }
    if (sessionController && typeof sessionController.create === 'function') {
      const request = {};
      if (workspaceId) request.workspaceId = workspaceId;
      else if (cwd) request.cwd = cwd;
      try {
        const created = await sessionController.create(request);
        const id = typeof created?.sessionId === 'string' ? created.sessionId : '';
        if (!id) {
          log('[create] sessionController.create 未返回 sessionId');
          return null;
        }
        const agent = agentById(id);
        if (!agent) {
          log(`[create] sessionController 已返回 ${id}，但 agents 里取不到 live agent`);
          return null;
        }
        log(`[create] 新建会话 ${id}（sessionController${workspaceId ? ` workspace=${workspaceId}` : cwd ? ` cwd=${cwd}` : ' 默认位置'}；agentPreset 默认）`);
        return agent;
      } catch (e) {
        log(`[create] sessionController.create 失败：${e?.message ?? e}`);
        return null;
      }
    }
    if (typeof ctx.agents?.create === 'function') {
      const sessionId = `session-${randomUUID()}`;
      const meta = {};
      if (cwd) meta.cwd = cwd;
      try {
        const handle = await ctx.agents.create({
          sessionId,
          ...(Object.keys(meta).length ? { meta } : {}),
        });
        const agent = handle?.agent ?? agentById(sessionId);
        if (!agent) {
          log(`[create] agents.create 已返回但取不到 agent ${sessionId}`);
          return null;
        }
        log(`[create] 新建会话 ${sessionId}（agents.create 兜底；无 sessionController，未挂 preset setup）`);
        return agent;
      } catch (e) {
        log(`[create] agents.create 失败：${e?.message ?? e}`);
        return null;
      }
    }
    log('[create] 宿主没有可用的建会话接口（sessionController.create / agents.create 均无）');
    return null;
  };

  // 把一个 sessionId 解析成可投 agent：live 直接返回；不 live／归档一律判失效。
  // 失败按分流表处置，绝不「失败即新建」。
  const warmTarget = async (id) => {
    if (!id) return { agent: null, why: 'empty' };
    if (isArchived(id)) return { agent: null, why: 'archived' };
    const live = selectableAgents().find((a) => a.id === id);
    if (live) return { agent: live };
    return { agent: null, why: 'not-live' };
  };

  // 选路（顺序不可改）：a 绑定 → b〔投给〕→ c 新建。
  // a/b 的目标查找统一走 warmTarget（live 直投，失效按分流表）。
  // deliverTo: undefined＝无此行；''＝有行但非法；session id＝行上值。
  const chooseTarget = async (thread, bindingId, deliverTo) => {
    // a 绑定目标：live 直接投；失效按分流表处置。
    if (bindingId) {
      const r = await warmTarget(bindingId);
      if (r.agent) return { agent: r.agent, choice: 'bound', reason: 'thread-bound', created: false };
      if (r.why === 'not-live') {
        const known = knownSessionIds();
        if (!known || known.has(bindingId)) {
          // 可留但暂不可投（如 host 重启后尚未恢复）：保留绑定，不新建，信保持 fresh 下轮再试。
          log(`[bindings] 绑定目标暂不可投（not-live-yet），保留绑定，不新建，留 fresh 下轮再试 thread=${thread} id=${bindingId}`);
          return { agent: null, choice: 'deferred', reason: 'bind-not-live', created: false };
        }
      }
      // 绑定已归档或已不在持久 workspace 成员集：删该条，回落下一顺位（〔投给〕→ 新建）。
      delete bindingState.bindings[thread];
      saveBindingState();
      log(`[bindings] 绑定目标失效（${r.why}），删绑定 thread=${thread} id=${bindingId} → 回落下一顺位`);
    }
    // b〔投给〕：显式点名；无效/冲突/失效 → 不投不建（沿用 deliver-to-invalid，由 ring 告警留人）。
    if (deliverTo !== undefined && deliverTo !== null) {
      const r = deliverTo ? await warmTarget(deliverTo) : { agent: null, why: 'invalid' };
      if (!r.agent) {
        return { agent: null, choice: 'deliver-to-invalid', reason: `deliver-to-${r.why}`, created: false };
      }
      return { agent: r.agent, choice: 'deliver-to', reason: 'deliver-to', created: false };
    }
    // c 新建
    const createdAgent = await createCleanSession();
    if (!createdAgent) {
      return { agent: null, choice: 'create', reason: 'create-failed', created: false };
    }
    return { agent: createdAgent, choice: 'new', reason: 'new-thread-created', created: true };
  };

  // 复审⑤（fix2② 修正）：baseline 水位——freshMail 只读不写。
  // 之前在判定前就把信写进 known，busy-defer/observe/maxNags 分支会把信「吃掉」：
  // 轮末看不到、maxNags 永不触发。现在只在消息真发出后才入水位。
  const known = new Set(inbox ? listMail(inbox) : []);
  const freshMail = () => {
    if (!inbox) return []; // 本端未定：不叫，等 init 或补 endpoint
    const all = listMail(inbox);
    return all.filter((f) => !known.has(f)); // 只读：未发出的信保持 fresh，下一轮末还会报
  };

  const ring = async (trigger, channel) => {
    try {
      pruneBindingsNow('ring');
      const files = freshMail();
      if (!files.length) return;

      // 每封读一次信头：线程（唯一路由键）、投给（显式指定）、主题（只记不投）。
      const metas = new Map();
      for (const f of files) {
        let raw = '';
        try {
          raw = readFileSync(join(inbox, f), 'utf8');
        } catch (e) {
          log(`[error] 读信头失败 ${f}: ${e?.code ?? e?.message}`);
        }
        metas.set(f, { thread: parseThread(raw), deliverTo: parseDeliverTo(raw), topics: parseTopic(raw) });
      }

      // 先按〔线程〕分组。v0.5.0：无线程／坏信头＝不投不建，留人。
      const groups = new Map();
      for (const f of files) {
        const state = metas.get(f);
        const key = state.thread || '';
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(f);
      }

      for (const [thread, groupFiles] of groups) {
        if (!thread) {
          log(`[${trigger}] reason=no-thread files=${groupFiles.join('、')}`);
          continue;
        }

        const batchNags = Math.max(...groupFiles.map((f) => nags.get(f) ?? 0));
        const mode = currentMode();
        const pre = shouldWake({
          files: groupFiles,
          status: 'idle',
          nags: batchNags,
          maxNags,
          mode,
          channel,
        });
        // observe / 已超 maxNags 时不做目标选择，尤其不新建会话
        if (!pre.wake && (pre.reason === 'observe-only' || pre.reason === 'max-nags')) {
          if (pre.log) {
            log(`[${trigger}] ${pre.reason} files=${groupFiles.length} thread=${thread}`);
          }
          if (pre.alarm) log(`[alarm] 超 maxNags 未被领走，请人工裁决：${groupFiles.join('、')}`);
          continue;
        }

        const bindingId = bindingOf(thread);

        // 〔投给〕：取组内出现过的值；多个不同值＝冲突→无效（不能猜投给谁）。
        const dtValues = [...new Set(groupFiles.map((f) => metas.get(f).deliverTo).filter((v) => v !== null))];
        const deliverTo = dtValues.length === 0 ? undefined : (dtValues.length === 1 ? dtValues[0] : '');

        const pick = await chooseTarget(thread, bindingId, deliverTo);
        if (pick.choice === 'deliver-to-invalid') {
          log(`[deliver-to] 告警：投给无效或冲突，不投不新建、留人处理；thread=${thread} files=${groupFiles.join('、')} payload=${JSON.stringify(dtValues)}`);
          continue;
        }
        if (!pick.agent) {
          if (pick.choice === 'create') {
            log(`[alarm] 新建会话失败，thread=${thread} files=${groupFiles.join('、')} reason=${pick.reason}`);
          } else {
            log(`[${trigger}] 无目标 reason=${pick.reason} files=${groupFiles.length} thread=${thread}`);
          }
          continue;
        }

        const st = shouldWake({
          files: groupFiles,
          status: pick.agent.status,
          nags: batchNags,
          maxNags,
          mode,
          channel, // 复审③：轮末通道不走 busy-defer
        });
        if (st.log) {
          log(`[${trigger}] ${st.reason} files=${groupFiles.length} agent=${pick.agent.id} thread=${thread}`);
        }
        if (st.alarm) log(`[alarm] 超 maxNags 未被领走，请人工裁决：${groupFiles.join('、')}`);
        if (!st.wake) continue;

        // v0.5.0：新建会话「创建成功先写绑定、再注入」——注入失败时下轮仍投同一新会话，
        // 不会重复新建孤儿。（其它路径的绑定/登记仍是投递成功后才写，失败不写。）
        if (pick.created) saveBinding(thread, pick.agent.id);

        let notice = '';
        if (pick.created) notice = `提醒：线程「${thread}」无绑定，已新建会话 ${pick.agent.id} 投递。`;

        // 复审④＋v0.3.1 修：UserMessage 必须带 role:'user'，否则会话永久砖死。
        const message = {
          id: randomUUID(),
          role: 'user',
          source: { kind: 'user' },
          content: [{ type: 'text', text: wakeText(groupFiles, endpoint, notice) }],
        };

        let delivered = false;
        try {
          // 投递动词按目标 status：idle 用 followup，running 用 steer；turn-stopping 通道语义不变。
          const sender = pick.agent.status === 'idle' ? pick.agent.followup : pick.agent.steer;
          if (typeof sender !== 'function') throw new Error('target has no steer/followup');
          await sender.call(pick.agent, message);
          delivered = true;
        } catch (e) {
          log(`[error] 注入失败 agent=${pick.agent.id} thread=${thread}: ${e?.message ?? e}`);
        }
        if (!delivered) continue;

        // 〔投给〕有效目标：投递成功后才写绑定（失败不写）。
        if (pick.choice === 'deliver-to') saveBinding(thread, pick.agent.id);

        // 〔主题〕只记不投：投递成功后，把真实〔主题〕词记给实际投递会话；线程 slug 永不入表。
        const topicTerms = new Set();
        for (const f of groupFiles) for (const t of (metas.get(f).topics || [])) topicTerms.add(t);
        if (topicTerms.size) recordTopics(pick.agent.id, [...topicTerms]);

        for (const f of groupFiles) {
          known.add(f); // 消息真发出后才入水位
          nags.set(f, (nags.get(f) ?? 0) + 1);
        }
        log(`[ring] woke=${pick.agent.id} via=${trigger} n=${groupFiles.length} thread=${thread}${pick.created ? ' created=1' : ''}${pick.choice === 'deliver-to' ? ' deliver-to=1' : ''} reason=${pick.reason}`);
      }
    } catch (e) {
      log(`[error] ${e?.message ?? e}`); // 吞异常：插件抛错不能影响 DSH
    }
  };

  // 轮末和 fs-watch 可能同时触发；新建会话是异步的，必须串行化，避免同线程被并发建出两个会话。
  let ringChain = Promise.resolve();
  const enqueueRing = (trigger, channel) => {
    ringChain = ringChain
      .then(() => ring(trigger, channel))
      .catch((e) => log(`[error] ring: ${e?.message ?? e}`));
    return ringChain;
  };

  // 触发点 A：轮末（status 恒为 running——直接 steer，不走 busy-defer）。
  // v0.5.0：primary 全链摘除——这里不再自动认主、不读不写 primary.json。
  ctx.on?.('agent/turn-stopping', () => {
    try {
      enqueueRing('turn-stopping', 'turn-stopping');
    } catch (e) {
      log(`[error] ${e?.message ?? e}`);
    }
  });

  // 配置页拨动自动叫醒：volatile 值已就地提交，这里只记一笔，便于对照切换时间。
  ctx.on?.('loader/volatile-update', (paths) => {
    try {
      if (Array.isArray(paths) && paths.some((path) => path.length === 1 && path[0] === 'mode')) {
        log(`[mode] 自动叫醒 → ${currentMode()}`);
      }
    } catch (e) {
      log(`[error] ${e?.message ?? e}`);
    }
  });

  // 端点解析结果一律落日志：认不出本端时必须大声说，不能静默挂成一个「永远不叫」的门铃。
  const say = {
    configured: () => `端点=${endpoint}（配置指定）`,
    unique: () => `端点=${endpoint}（本机仅此一个 identity，自动采用）`,
    'endpoint-miss': () => `配置的端点「${endpoint}」没有 identity 记录`,
    none: () => '本机没有任何 identity 记录',
    ambiguous: () => `本机有多个端点（${(ep.candidates || []).join('、')}），配置未指定本端`,
  }[ep.reason] || (() => `端点解析失败 reason=${ep.reason}`);

  // 触发点 B：文件监听（fs-watch 通道：idle 才叫，running 让路给轮末）
  if (inbox && existsSync(inbox)) {
    try {
      watcher = watch(inbox, { persistent: false }, () => {
        if (timer) clearTimeout(timer);
        timer = setTimeout(() => {
          // 防抖：一次写盘触发多个 fs 事件，合并成一次判定
          enqueueRing('fs-watch', 'fs-watch');
        }, debounceMs);
      });
      // 不合式的信永远叫不醒：init 时明说，别让人等一个不会响的铃
      const stray = listStray(inbox);
      if (stray.length) log(`[init] 有 ${stray.length} 个文件名不合式、不会被领走：${stray.join('、')}`);
      log(
        `[init] 门铃挂上 v${VERSION} mode=${currentMode()} ${say()} inbox=${inbox} debounce=${debounceMs}ms maxNags=${maxNags} baseline=${known.size} bindings=${Object.keys(bindingState.bindings).length}`,
      );
    } catch (e) {
      log(`[error] fs.watch: ${e?.message}`);
    }
  } else if (!inbox) {
    // 四种认不出本端的情形，各自给一句「怎么办」，而不是一律「收件箱不存在」
    const how = {
      'endpoint-miss': `在插件配置里改正端点名，或对该端点跑一次 python3 bridge.py init`,
      none: `先对本端跑一次 python3 bridge.py init（会落 ~/.agent-bridge/<端点名>.identity）`,
      ambiguous: `在插件配置里写 endpoint: <本端名>（不猜：猜错就会去盯别人的信箱）`,
    }[ep.reason] || `检查插件配置`;
    log(`[init] 门铃未挂：${say()}。${how}。`);
  } else {
    log(`[init] 收件箱不存在：${inbox}（端点=${endpoint}；identity 里的 ws 可能已失效，重跑 init 或改 identity）`);
  }

  // 复审：清理改 ctx.effect（fix2①：Cordis 会调用传入的 execute 并取其返回值为清理函数——
  // 必须“返回”dispose，不能“调用”dispose；fix3 由 DSH 代改）
  const dispose = () => {
    if (timer) clearTimeout(timer);
    try {
      watcher?.close();
    } catch {}
    log('[dispose] 门铃卸下');
  };
  if (typeof ctx.effect === 'function') {
    ctx.effect(() => dispose); // 返回清理函数，Cordis 卸载时再调（DSH fix3）
    return {};
  }
  return { dispose };
}
