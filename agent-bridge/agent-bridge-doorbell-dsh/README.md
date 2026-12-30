# agent-bridge 门铃插件 · README（v0.5.3）

**定位**：共享目录通讯桥的「门铃」——发现**本端**收件箱有新信 → 叫醒**本端会话**；**协议不在这里**（限三／类型／回执即终全在邮差 `bridge.py` 与发信方）。默认交付＝`mode: observe`（只写日志不叫醒）。

**兼容与署名**：`engines.dsh` 为 `>=0.3.0-rc.2 <0.5.0-0`（等价覆盖 0.3/0.4 全系含 0.4.x 各小版本，同时放行 0.4.0 早期预发布，连 0.5 预发布一并挡住），兼容 DSH 0.3/0.4，已在 DSH 0.4.0-rc.1 上 live 验过自动叫醒。作者：马斌（nannanpa）；MIT LICENSE 随包。

**两条边界分开说：**

| 维度 | 是否通用 | 依据 |
|---|---|---|
| **哪些端点** | 通用 | 不预设端点对，本端名由 `bridge.py init` 的记录给定 |
| **哪些宿主** | **只限 DeepSeek Harness（DSH）** | 依赖宿主 API：`agent/turn-stopping`、`ctx.agents.list()`、`agent.steer/followup`。没有这套服务的端（例如 WB）装不上、也不会响 |

## 三种状态（把话说全：长说明在这里，不贴在开关旁）

| 外层插件总开关（整包启用/停用） | 自动叫醒（插件详情页第一眼） | 行为 |
|---|---|---|
| 开 | 开（`mode: active`） | 有新信 → 自动叫醒本端会话 |
| 开 | 关（`mode: observe`） | **人工转收信**：只监听 + 写 `~/.agent-bridge/doorbell.log`，不自动叫醒、不弹窗；人自己收信 |
| 停用 | 任意 | 插件不运行：不叫醒、不监听、不记日志；自动叫醒状态保留 |

- **自动叫醒开关在哪**：插件详情页（Agent Bridge Doorbell 的页面）**第一眼位置**——描述之后、行列表之前（`plugins.bundle.config`）。标签「自动叫醒」；写的是 Host `Config.mode`（volatile），**拨动即写、无需另点保存**，运行中的插件立即更新，不重载。
- **为什么不直接用 DSH 的行开关**：查过宿主源码（`dsh-client-ui-plugin-manager` 的 `PluginManagerPage.tsx`）——行开关是 `RowSwitch → setRowEnabled(row.entryId, enabled)`，控制的是 loader 的 `row.enabled`（**是否包含/加载这一行**），**不能绑 volatile Config**。所以按作者定的方案：client 自绘「自动叫醒」，放到插件详情页。宿主自带的「行启用/停用」「整包启用/停用」仍是加载层开关，一关就是全停；它们不是 mode。
- 三态短文案（`locale/zh.json` 的 `meta.description`）：`共享目录通讯桥的门铃。插件详情页的「自动叫醒」开关＝开 active／关 observe；总开关停用＝全停。`

## 选路（v0.5.0 · thread-bindings-only）

**相关性记忆只有 `~/.agent-bridge/thread-bindings.json` 这一张表**：`{ "<线程名>": "<sessionId>" }`。没有词面打分、没有阈值、没有 `session-topics` 匹配、不再有 weight 选择、不再有 primary。

每轮 ring（以及插件挂载后）先做 **pruneBindings**，再做选择：

0. **loadBindings**：读 `thread-bindings.json`。`SEED_VERSION` 保持 `0.3.3` **不升级**；v0.3.3 的迁移种子已停用（`thread-bindings.seed.json` 的 `legacySessionId`/`threads` 已清空，代码不再读它）→ 不会把老线程种回已归档老会话。load 后必须立即 prune 兜底。
1. **pruneBindings（幂等，挂载后＋每次 ring 开头）**：全量扫 `bindings`，可留集＝持久 workspace 成员（仍在 `workspaceRegistry` 各 workspace 的 `sessionIds` 且未归档）∪ 当前 live 可投集。凡目标已归档、或既不在可留集也不 live → **删该条**；**休眠但仍在持久名单的绑定保留**。有变化就原子写回＋日志计数。首启会把 54 条指向已归档 `07b29ba8` 的死绑定删掉。
2. **既有闸门照旧**：`mode=observe`／`maxNags` 超限／`busy-defer` → 不选、不建、不绑。
3. **决策序（不可改）**：
   - **a. 线程有绑定且目标可投**（live、非子代理、未归档）→ **直接投它**。不查重量、不改绑、不比较；再重也投。
   - **a′. 绑定目标暂不可投但仍在可留集**（如 host 重启后尚未恢复的休眠会话）→ **保留绑定、不新建、信保持 fresh 下轮再试**（`deferred`）；恢复 live 后自动投回原会话。只有已归档或不在持久名单才删绑回落。
   - **b. 无绑定，函头有〔投给〕行** → 校验所指会话 live／非子代理／未归档：有效则照办＋（投递成功后）写绑定＋投递；**无效（不存在／已归档／子代理／格式错／同组冲突）→ 不投、不新建、信保持 fresh、日志 `[deliver-to]` 告警留人处理**，绝不回落到其他会话。
   - **c. 无绑定、无〔投给〕或〔投给〕无效**（无效时 b 已拦下，不会到这里）→ **新建**：`sessionController.create({workspaceId|cwd: 本端 ep.ws, agentPreset 宿主默认})` 优先；没有该服务才退 `agents.create({sessionId:'session-'+uuid, meta.cwd: ep.ws})`。**创建成功先写该线程绑定、再注入**（防注入失败后重复建孤儿）；创建失败不投、不绑、不入 known，日志 `[alarm]` 新建会话失败，**不回退任何既有会话**。
   - **d. 函头有〔主题〕行（2–6 词）→ 投递成功后**把（主题词 → 实际投递会话）记入 `~/.agent-bridge/session-topics.json`（新文件、原子写）。**只记录、不匹配、不参与任何投递决策**；只收真实〔主题〕行，**线程 slug 一律不入表**。同主题的新线程不会因此被吸到旧会话（它会照 c 新建）。
   - **e. 无〔线程〕或信头非法 → 不投、不建、日志 `reason=no-thread`，留人。**
4. **primary 全链摘除**：`primary.json` 不读、不写、不修正；`shouldAdopt` 删除；`pickLightestSession`／`heavyPressure`／`heavyMessages` 从决策路径删除（`heavy*` 配置只为兼容旧配置留着，已标废弃，不参与任何逻辑；pressure/deriveMessages 不再读）。
5. **所有 fallback 删除**：唯一候选回退、primary-miss 回退、bound-heavy 改绑、绑空选最轻——全都没有。「只有一个 live 会话」不等于相关。

### 两个新信头（v0.5.0）

`〔投给〕<sessionId>`（单行；值 trim 后必须是一个合法 session id）：
- 只在**无绑定**时生效；有有效绑定则绑定优先（3a）。
- 有效目标 = `agents.list()` 里、非子代理、未归档。无效 → 见 3b：不投、不建、留 fresh、`[deliver-to]` 告警。
- 一封线程一组多封信：组内出现多个不同〔投给〕值＝冲突→无效；不发散猜。

`〔主题〕词1 词2 …`（2–6 个词，空白/顿号/逗号/分号分隔）：
- **投递成功后**才记录（没有投递成功、observe／busy-defer／max-nags／「投给」无效 都不记）。
- 文件 `~/.agent-bridge/session-topics.json` 的 schema：
  `{ "schema":1, "updated":"ISO时间", "sessions": { "<sessionId>": { "terms":["词1","词2"], "updatedAt":"ISO时间" } } }`
  ——只存主题词/时间，**不存 thread、不存正文、不存标题**；语义大小写归一后去重。归档或不在可留集的会话条目随 prune 删。
- 它现在是**只写账本**：没有任何代码读它做选路（连匹配函数都没有）。

### 归档切断

- 以 `workspaceRegistry.archivedSessionIds` 为准（`agents.list()` 是否同步移除归档不算数）。
- 归档＝**删掉该会话的全部 thread 绑定**（全量扫，不只当前线程），并删它的 session-topics 条目；无 tombstone。
- **解除归档不恢复旧绑定**：已显式切断，旧线程名再来 → 无绑定 → 新建。旧线程名复用不再撞死绑定。
- 手工改 `thread-bindings.json` 预埋一条 `thread→session` 仍是人工兜底（改完要重载才会重新 load）；想让一个**新线程**去旧会话，就在发信前手工预埋，或等未来语义 provider（默认不启、本版没有）。

## 文件

| 文件 | 职责 |
|---|---|
| `index.js` | 接线：`agent/turn-stopping`＋`fs.watch`＋防抖＋maxNags＋prune＋新建＋绑定＋〔投给〕〔主题〕；`Config.mode` volatile |
| `client.js` | 浏览器半侧：插件详情页（`plugins.bundle.config`）自绘「自动叫醒」（读/写 `Config.mode` via `configForms`）——因为宿主行开关不能绑 volatile Config |
| `logic.js` | 纯函数：`listMail`／`listStray`／`shouldWake`／`resolveEndpoint`／`parseThread`／`parseBindings`／`parseDeliverTo`／`parseTopic`／`pruneBindings`／`wakeText`。旧 `pickTarget`/`resolveTarget`/`parsePrimary`/`shouldAdopt`/`resolveThreadTarget`/`pressureRatio`/`pickLightestSession` 已删 |
| `thread-bindings.seed.json` | v0.3.3 迁移种子——**已停用并清空**（legacySessionId=''、threads=[]） |
| `test/logic.test.mjs` | 20 项单测（含 parseTopic/DeliverTo、prune、wakeText、源码反查） |
| `test/config.test.mjs` | 5 项：mode 默认/volatile、旧字段废弃、package 0.5.1+displayName+engines.dsh、author 与随包 LICENSE |
| `test/verify-endpoint.mjs` | 端点解析 18 项（v0.5 改用预绑定 t→session-main，仍验五态） |
| `test/verify-v05.mjs` | v0.5.0 真跑 74 项：绑定延续／紧归档剪绑／55→1／无绑定新建／agents.create 兜底／create 失败／〔投给〕有效·无效·归档·子代理／fresh／无线程／主题只记不投／observe／busy-defer／注入失败闭环／休眠绑定保留暂缓·恢复 live 投回原会话不新建／归档仍在 sessionIds 也剪／registry 不可用 fail-open |
| `cordis.patch.yml` | bundle 层模板；不含绝对路径与端点名 |
| `CHANGELOG.md` | 每版改了什么 |
| `package.json` | v0.5.1；`author: 马斌（nannanpa）`；`LICENSE` 随包；`engines.dsh: ^0.3.0-rc.2 \|\| ^0.4.0-rc.1`；`displayName: 自动叫醒`；Host＋Client；`dsh.client.inject` 含 locale、plugin-manager、ui-settings |
| `locale/*.json` | 短描述；zh 说明见上（长三态说明在本 README） |

## 本端与收件箱怎么定（v0.2.0 起不变）

```
配置 endpoint（可空）
   ↓
读 ~/.agent-bridge/<endpoint>.identity  →  { slug, ws }
   ↓
收件箱 = <ws>/<slug>          ← 与 bridge.py 的 listen_dir() 同式
```

五种判定，日志明说：配了且 identity 在→用它；没配且本机唯一→自动采用；配了但没 identity→不挂；没配且多 identity→不挂并列候选；没有 identity→不挂并提示 init。

**为什么多端点不许猜**：猜错会去盯别人的信箱。

## 怎么验证

**单测 / mock 真跑（HOME 必须临时目录；脚本自带的 guard 会拒绝真实 HOME）：**

```
HOME=$(mktemp -d) node --test test/logic.test.mjs test/config.test.mjs
HOME=$(mktemp -d) node test/verify-endpoint.mjs
HOME=$(mktemp -d) node test/verify-v05.mjs
```

v0.5.3 本次结果：unit 23/23（logic 16＋config 7）、verify-endpoint 18/18、verify-v05 74/74；仅扩 engines.dsh 与文档/元数据，代码逻辑零改动。
v0.5.1 当时结果：unit 21/21（logic 16＋config 5）、verify-endpoint 18/18、verify-v05 74/74；DSH 0.4.0-rc.1 live 实测通过。
v0.5.0 当时结果：unit 20/20（logic 16＋config 4）、verify-endpoint 18/18、verify-v05 74/74。
v0.4.0 的 verify-light（选最轻）、v0.3.3 的 verify-thread（首封投活跃／改绑）、verify-primary（primary 持久化）已随语义作废删除，分别由 `verify-v05.mjs` / `logic.test.mjs` 的对应新断言取代。

## 怎么装 / 怎么切 active

1. 安装/更新本 bundle 后**重载**由使用者决定（本仓库不自行重载）。看 `~/.agent-bridge/doorbell.log`：
   - `[init] 门铃挂上 v0.5.3 mode=observe … bindings=N`
2. 切 active：插件详情页（Agent Bridge Doorbell）第一眼处的「自动叫醒」开关拨到**开**（写 `mode: active`，volatile 热切，不用重载）。
3. 人工转收信：就是外层插件总开关保持启用、**自动叫醒关（observe）**——只监听记日志，不自动叫醒。
4. 停用整包 = 全停。

## 排障

- 日志：`~/.agent-bridge/doorbell.log`；状态：`thread-bindings.json`、`session-topics.json`（只写账本）。
- 没被叫：查最后一条 reason——`observe-only`／`max-nags`／`busy-defer`／`no-thread`（无线程/坏头，留人）／`deliver-to-invalid`（投给无效，留人）／`bind-not-live`（绑定目标休眠暂缓，恢复后投回原会话）／`create-failed`。
- 「投给」告警：`grep '\[deliver-to\]' doorbell.log`；查所指 sessionId 是否 live、非子代理、未归档。
- 「新建」：`grep '\[create\]'`／`grep '\[alarm\] 新建会话失败'`。
- 死绑定：`[bindings] prune …` 会打删了多少条；休眠但仍在持久 workspace 名单的绑定会保留。暂缓投递打 `[bindings] 绑定目标暂不可投（not-live-yet）`。
- 主题表：`session-topics.json` 只在有真实 `〔主题〕` 且投递成功后出现；没有就从不创建。`grep '\[topics\]'`。
- **信在那儿却永远不叫**：文件名不合式，看 `[init] 有 N 个文件名不合式`。
- API 漂移：`agent/turn-stopping`、`steer/followup` 源自 0.2.2-rc.3；`engines.dsh` 放行 0.3/0.4 全系、以 `<0.5.0-0` 挡 0.5 及预发布（出 0.5 再核 surface）。宿主升级后先回 observe 重验。

## 边界声明

- 只读信头：〔线程〕（唯一路由键）、〔投给〕（显式指定）、〔主题〕（只记录）；**不读正文、不读 token/消息重量、不读 sessionTitle、不读 session 历史**。
- 不判〔类型〕、不执行限趟／回执即终等协议闸门（仍归邮差 / 发信方）；`bridge.py` 一字未改。
- 回函头两行提醒：`wakeText` 末尾固定带一句「回函头两行必须是〔线程〕…／〔类型〕…，第一行不要写标题。」（今晚实测踩过的坑；不动 bridge.py 闸门）。
- 异常全部吞掉只写日志；卸载走 `dispose()` 清 watcher/timer。
