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
import { fileURLToPath } from 'node:url';
import {
  listMail, listStray, shouldWake, resolveEndpoint, resolveTarget, shouldAdopt,
  parsePrimary, parseThread, parseBindings, resolveThreadTarget, wakeText,
} from './logic.js';
import Schema from '@deepseek-ai/schemastery';

const VERSION = '0.3.3';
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
  primaryFile: Schema.string().default(''),
  bindingsFile: Schema.string().default(''),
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
  const primaryFile = config.primaryFile || join(LOG_DIR, 'primary.json');
  const bindingsFile = config.bindingsFile || join(LOG_DIR, 'thread-bindings.json');
  const seedFile = join(dirname(fileURLToPath(import.meta.url)), 'thread-bindings.seed.json');
  // mode 是 volatile Config：配置页拨动后引用原地更新，必须每次取 .get()。
  const modeRef = config.mode;
  const currentMode = () => {
    const value = typeof modeRef?.get === 'function' ? modeRef.get() : modeRef;
    return value === 'active' ? 'active' : 'observe';
  };

  let primary = null; // 活跃会话启发式（多候选时用）；线程绑定优先于它，持久化见 loadPrimary/savePrimary
  const nags = new Map(); // 文件名 → 已叫次数（防死循环计数）
  let timer = null;
  let watcher = null;

  const log = (line) => {
    try {
      mkdirSync(LOG_DIR, { recursive: true });
      appendFileSync(join(LOG_DIR, 'doorbell.log'), `${new Date().toISOString()} ${line}\n`);
    } catch {} // 日志写不走也不能影响 DSH 正常一轮
  };

  // primary 持久化（v0.1.1）：修的是「插件每次挂载后到第一次轮末之间没有目标」这个结构性空窗。
  // 实测依据：doorbell.log 里 15 条 ambiguous 100% 落在两组空窗内（11-18 05:29:44~05:30:42 认主前、
  // 12-02 09:00:10~09:01:31 认主前），认主之后再未出现。primary 原本是内存变量，reload 即清零。
  // 为什么不改「谁说话就认谁」：见 logic.js shouldAdopt 注释（子代理会抢主）。
  const loadPrimary = () => {
    try {
      const id = parsePrimary(readFileSync(primaryFile, 'utf8'));
      if (id) log(`[primary] 载入 primary=${id}`);
      return id;
    } catch (e) {
      // ENOENT 是首次运行的正常情形，不报错；其余（权限、坏文件）报一行但照常挂载
      if (e?.code !== 'ENOENT') log(`[primary] 载入失败 ${e?.code ?? e?.message}：按无 primary 处理`);
      return '';
    }
  };

  // 原子落盘：写 .tmp 再 rename（rename 在同分区是原子的），避免读到半截文件。
  // 落盘失败只记日志——不能因为存不下一个 id 就让门铃挂不上。
  const savePrimary = (id) => {
    if (!id) return;
    const tmp = `${primaryFile}.tmp`;
    try {
      mkdirSync(LOG_DIR, { recursive: true });
      writeFileSync(tmp, `${JSON.stringify({ schema: 1, primary: id, updated: new Date().toISOString() })}\n`);
      renameSync(tmp, primaryFile);
    } catch (e) {
      log(`[primary] 落盘失败 ${e?.code ?? e?.message}（本次运行仍用内存值）`);
      try { unlinkSync(tmp); } catch {}
    }
  };

  primary = loadPrimary();

  // 线程→会话绑定（v0.3.3）：状态落 bindingsFile；首次加载（seedVersion 未对齐）合并迁移种子。
  // 种子只补「尚无绑定」的存量线程，且每个迁移版本只合并一次，不会覆盖运行期改绑结果。
  let bindingState = { schema: 1, seedVersion: '', bindings: {} };
  const saveBindingState = () => {
    const tmp = `${bindingsFile}.tmp`;
    try {
      mkdirSync(dirname(bindingsFile), { recursive: true });
      writeFileSync(tmp, `${JSON.stringify({
        schema: 1,
        seedVersion: bindingState.seedVersion,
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
    let state = { schema: 1, seedVersion: '', bindings: {} };
    try {
      state = parseBindings(readFileSync(bindingsFile, 'utf8'));
    } catch (e) {
      if (e?.code !== 'ENOENT') log(`[bindings] 载入失败 ${e?.code ?? e?.message}：按无绑定处理`);
    }
    if (state.seedVersion !== SEED_VERSION) {
      try {
        const seed = JSON.parse(readFileSync(seedFile, 'utf8'));
        const legacy = typeof seed?.legacySessionId === 'string' ? seed.legacySessionId.trim() : '';
        const legacyOk = /^[A-Za-z0-9._:-]{1,128}$/.test(legacy);
        const threads = Array.isArray(seed?.threads) ? seed.threads : [];
        let added = 0;
        if (legacyOk) {
          for (const thread of threads) {
            if (typeof thread !== 'string' || !thread || state.bindings[thread]) continue;
            state.bindings[thread] = legacy;
            added += 1;
          }
        }
        state.seedVersion = SEED_VERSION;
        bindingState = state;
        saveBindingState();
        log(`[bindings] 迁移种子：${added} 个存量线程 → ${legacy}（seedVersion=${SEED_VERSION}）`);
      } catch (e) {
        bindingState = state;
        if (e?.code !== 'ENOENT') log(`[bindings] 种子载入失败 ${e?.code ?? e?.message}：继续用现有绑定`);
      }
    } else {
      bindingState = state;
    }
  };
  loadBindings();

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

  // 复审⑤（fix2② 修正）：baseline 水位——freshMail 只读不写。
  // 之前在判定前就把信写进 known，busy-defer/observe/maxNags 分支会把信「吃掉」：
  // 轮末看不到、maxNags 永不触发。现在只在消息真发出后才入水位。
  const known = new Set(inbox ? listMail(inbox) : []);
  const freshMail = () => {
    if (!inbox) return []; // 本端未定：不叫，等 init 或补 endpoint
    const all = listMail(inbox);
    return all.filter((f) => !known.has(f)); // 只读：未发出的信保持 fresh，下一轮末还会报
  };

  const ring = (trigger, channel) => {
    try {
      const files = freshMail();
      if (!files.length) return;
      // v0.3.3：先按信头〔线程〕分组。不同线程可能绑定不同会话，不能拼成一条消息串台。
      const groups = new Map();
      for (const f of files) {
        let thread = '';
        try {
          thread = parseThread(readFileSync(join(inbox, f), 'utf8'));
        } catch (e) {
          log(`[error] 读信头失败 ${f}: ${e?.code ?? e?.message}`);
        }
        const key = thread || '';
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(f);
      }

      for (const [thread, groupFiles] of groups) {
        const bindingId = bindingOf(thread);
        const pick = resolveThreadTarget(agentList(), bindingId, primary);
        if (!pick.agent) {
          log(`[${trigger}] 无目标 reason=${pick.reason} files=${groupFiles.length}${thread ? ` thread=${thread}` : ''}`);
          continue;
        }
        // 该组信的累计叫醒次数：任一封超 maxNags 即告警停叫（防死循环）
        const batchNags = Math.max(...groupFiles.map((f) => nags.get(f) ?? 0));
        const st = shouldWake({
          files: groupFiles,
          status: pick.agent.status,
          nags: batchNags,
          maxNags,
          mode: currentMode(),
          channel, // 复审③：轮末通道不走 busy-defer
        });
        if (st.log) {
          log(`[${trigger}] ${st.reason} files=${groupFiles.length} agent=${pick.agent.id}${thread ? ` thread=${thread}` : ''}`);
        }
        if (st.alarm) log(`[alarm] 超 maxNags 未被领走，请人工裁决：${groupFiles.join('、')}`);
        if (!st.wake) continue;

        // 无绑定（新线程）或绑定会话已消失（改绑），只在真正投递时落盘；
        // observe/busy-defer/maxNags 分支不吃绑定，留给下一轮。
        if (thread && (!bindingId || pick.rebound)) saveBinding(thread, pick.agent.id);
        // 无主/旧主失效时把 primary 落到本次活跃目标，保住 v0.1.1 的回落行为。
        if ((!bindingId || pick.rebound) && primary !== pick.agent.id) {
          log(`[primary] ${primary ? '修正' : '采用'} primary=${pick.agent.id}（依据 ${pick.reason}）`);
          primary = pick.agent.id;
          savePrimary(primary);
        }
        const notice = pick.rebound
          ? `提醒：线程「${thread}」原绑定会话 ${pick.previous} 已归档或不存在，已改绑到当前活跃会话 ${pick.agent.id}。`
          : '';

        // 复审④＋v0.3.1 修：UserMessage = MessageBase{id,content,source} ＋ 必填 role:'user'。
        // 实测依据：缺 role 的注入消息被持久化进会话历史后，每次 API 请求都在该消息位报
        // "missing field `role`"（INVALID_REQUEST），整个会话永久砖死（2026-12-15 messages[364] 实证）。
        const message = {
          id: randomUUID(),
          role: 'user',
          source: { kind: 'user' },
          content: [{ type: 'text', text: wakeText(groupFiles, endpoint, notice) }],
        };
        if (channel === 'turn-stopping') {
          pick.agent.steer?.(message); // 轮末撑开轮次
        } else if (pick.agent.status === 'idle') {
          pick.agent.followup?.(message); // 空闲补叫
        } else {
          pick.agent.steer?.(message);
        }
        for (const f of groupFiles) {
          known.add(f); // fix2②：消息真发出后才入水位——busy-defer/observe/maxNags 分支不吃信
          nags.set(f, (nags.get(f) ?? 0) + 1);
        }
        log(`[ring] woke=${pick.agent.id} via=${trigger} n=${groupFiles.length}${thread ? ` thread=${thread}` : ''}${pick.rebound ? ' rebind=1' : ''}`);
      }
    } catch (e) {
      log(`[error] ${e?.message ?? e}`); // 吞异常：插件抛错不能影响 DSH
    }
  };

  // 触发点 A：轮末（status 恒为 running——直接 steer，不走 busy-defer）
  ctx.on?.('agent/turn-stopping', (event) => {
    try {
      const agent = event?.agent ?? event;
      // v0.1.1：不再是「只在没有 primary 时认主」——那会让加载了旧记录的插件永远叫醒一个
      // 早已关掉的会话。现在由 shouldAdopt 判：无 primary 认、旧主已不在活跃列表才改认。
      if (agent?.id && shouldAdopt(agent.id, primary, agentList())) {
        log(`[primary] ${primary ? `旧主 ${primary} 已不在活跃列表，改认` : '认主'} primary=${agent.id}（多会话按线程绑定路由）`);
        primary = agent.id;
        savePrimary(primary);
      }
      ring('turn-stopping', 'turn-stopping');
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
          ring('fs-watch', 'fs-watch');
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
