# agent-bridge 门铃插件 · README（v0.3.3）

**定位**：共享目录通讯桥的「门铃」——发现**本端**收件箱有新信 → 叫醒**本端会话**；**协议不在这里**（限三／类型／回执即终全在邮差 `bridge.py` 与发信方）。默认交付＝`mode: observe`，只写日志不叫醒；可在插件页把自动叫醒拨到开（`mode: active`）。

**两条边界分开说，别混成一条：**

| 维度 | 是否通用 | 依据 |
|---|---|---|
| **哪些端点** | 通用 | 不预设端点对，本端名由 `bridge.py init` 的记录给定 |
| **哪些宿主** | **只限 DeepSeek Harness（DSH）** | 插件依赖宿主 API：`agent/turn-stopping`、`ctx.agents.list()`、`agent.steer/followup`。没有这套服务的端（例如 WB）**装不上、也不会响** |

**WorkBuddy（WB）端目前没有门铃，但宿主是开得了口子的。** 分清两件事：

- `bridge.py` 是零常驻的一次性脚本，`SKILL.md` 明写「不做宿主注入，不假设任何 Stop hook……当前无宿主 hook，脚本不会被自动拉起」——**这是设计选择，不是能力缺失**。
- WB 有 `Stop` 钩子（触发时机＝Agent 完成响应时），且 **`Stop` 退出码 2 时 stderr 会注入到下一条消息**，即“事件＋注入”两个口子都在。缺的是第三个口子——枚举会话并定向注入（DSH 有 `ctx.agents.list()` ＋ `steer(id)`，WB 只能影响刚结束的这一轮）。所以 WB 上做得出「单会话门铃」，做不出「叫醒任意会话」。配置文件在 `~/.codebuddy/settings.json`。



## 三种状态：总开关 × 自动叫醒

插件页的开关分两层，作用不同：

| 总开关（整包/本行 启用/停用） | 自动叫醒（该行配置页） | 行为 |
|---|---|---|
| 开 | 开（`mode: active`） | 有新信 → 自动叫醒本端会话 |
| 开 | 关（`mode: observe`） | **人工提醒模式**：不自动叫醒、不弹窗，只写 `~/.agent-bridge/doorbell.log`，由人决定何时处理 |
| 关 | 任意 | 插件不运行：不叫醒、不监听、不记日志；自动叫醒状态保留 |

- **总开关**在插件页：整包启用/停用、或这一行启用/停用；任一停用，插件都不加载。
- **自动叫醒**在同一行的行页（找到写着 `agent-bridge-doorbell-dsh` 的行，点行名进入；右侧有 › 箭头），开关标题就是「自动叫醒」。描述写明三态：开＝新信自动叫醒／关＝只监听记日志不叫醒／总开关停用＝全停。
- 自动叫醒写的是 Host `Config.mode`（volatile 字段）；**拨动即写、无需另点保存**，运行中的插件立即更新，不重载。

## 文件

| 文件 | 职责 |
|---|---|
| `index.js` | 接线：`agent/turn-stopping`（轮末 steer 撑开）＋`fs.watch`（空闲 followup）＋防抖＋maxNags＋吞异常；`Config.mode` 声明为 volatile，供配置页热切 |
| `client.js` | 浏览器半侧：在插件页的行配置里注册「自动叫醒」开关，并写明三态 |
| `logic.js` | 纯函数：`listMail`／`listStray`／`shouldWake`／`resolveEndpoint`／`resolveTarget`／`shouldAdopt`／`parsePrimary`／`parseThread`／`parseBindings`／`resolveThreadTarget`／`wakeText` |
| `thread-bindings.seed.json` | v0.3.3 迁移种子：原全局 `sessionId` 记为存量线程初始绑定；首次加载只合并一次 |
| `test/logic.test.mjs` | 17 组单测（含信件名与 `bridge.py` 等价、端点解析五态、线程解析／绑定路由、源码无写死反查） |
| `test/config.test.mjs` | 3 组配置 schema 单测：mode 默认 `observe`、volatile、枚举校验；不再有全局 `sessionId` |
| `test/verify-endpoint.mjs` | v0.2.0 真跑反查：五场景（unique／configured／configured-own／ambiguous／miss／none） |
| `test/verify-primary.mjs` | v0.1.1 真跑反查：有／无 primary.json 两面取证 |
| `test/verify-thread.mjs` | v0.3.3 真跑反查：首封绑定落盘、切走仍投绑定、绑定消失改绑＋提醒、多线程不串台、种子迁移 |
| `cordis.patch.yml` | **bundle 层的模板**，不含绝对路径与端点名；本机实际值写在宿主 profile 的 patch 层 |
| `CHANGELOG.md` | 每版改了什么 |
| `package.json` | npm 发布名 `agent-bridge-doorbell-dsh`（本地开发安装为 `@local/agent-bridge-doorbell-dsh`）；Host＋Client，无需构建；依赖 `@deepseek-ai/schemastery` |
| `locale/*.json` | 插件页显示名统一为英文 `Agent Bridge Doorbell`；描述栏保留中文/英文说明（zh／en） |

## 本端与收件箱怎么定（v0.2.0）

```
配置 endpoint（可空）
   ↓
读 ~/.agent-bridge/<endpoint>.identity  →  { slug, ws }
   ↓
收件箱 = <ws>/<slug>          ← 与 bridge.py 的 listen_dir() 同式
```

判定五种，日志里都会明说：

| 情形 | 结果 | 日志 |
|---|---|---|
| 配了且 identity 在 | 用它 | `端点=X（配置指定）` |
| 没配，本机只有一份 identity | 自动采用 | `端点=X（本机仅此一个 identity，自动采用）` |
| 配了但没这份 identity | **不挂铃** | `门铃未挂：配置的端点「X」没有 identity 记录` |
| 没配，本机多份 identity | **不挂铃**，列候选 | `门铃未挂：本机有多个端点（…），配置未指定本端` |
| 本机没有任何 identity | **不挂铃** | `门铃未挂：本机没有任何 identity 记录` |

**为什么多端点不许猜**：同一台机器上可能有多个端点各有一个格子，磁盘上推不出「我是哪一个」。猜错的后果是去盯别人的信箱——那比不响更坏，因为它会响，而且响得理直气壮。

**配置写在哪**：宿主 profile 的 patch 层（DSH 是 `~/.dsh/profiles/desktop/cordis.patch.yml`），不是本目录的 `cordis.patch.yml`——后者是 bundle 层模板，profile 层会覆盖它。

```yaml
- id: agent-bridge-doorbell-dsh
  name: "agent-bridge-doorbell-dsh"
  config:
    endpoint: <本端端点名>   # 与 bridge.py init 时填的一致
    mode: observe           # observe｜active
    bindingsFile: ''        # 空＝~/.agent-bridge/thread-bindings.json
```

## 线程→会话绑定（v0.3.3）

门铃按信件第一栏〔线程〕路由，不再有「全局 sessionId 钉死」：

1. **新线程首封**：按当时活跃会话（沿用 `primary`／唯一候选解析）投递，投递成功后把「线程 X → 会话 Y」落盘 `thread-bindings.json`。
2. **同线程后续来信**：只投绑定会话，哪怕用户当前选中/活跃的是另一个对话。
3. **绑定会话消失**（不在 `agents.list()`，通常=归档或不存在）：回落到当前活跃会话、更新绑定，并在注入语里加一句「原绑定会话已归档或不存在，已改绑…」提醒。
4. **多线程不串台**：同一批新信先按〔线程〕分组，各组分别投到各自会话，不拼成一条消息。

绑定只在真正投递时落盘；`observe`／`busy-defer`／`max-nags` 分支不写绑定。状态文件容错：坏 JSON、非法会话 id 一律忽略该条，绝不抛。

**迁移**：原 profile patch 里的全局 `sessionId` 已从插件 schema 移除（插件不再识别该字段）。首次加载时把 `thread-bindings.seed.json` 里的存量线程初始绑定到旧会话，`seedVersion` 只合并一次。宿主 profile 里若还留着旧的 `sessionId:` 行，请手工删除后重载插件；`primary.json` 若仍指向已弃用的旧会话，也请清掉或改指当前会话。

**限制**：宿主没有「当前选中会话」查询接口；首封/改绑的「当前活跃」沿用 `primary`／唯一候选解析，多候选且无 `primary` 时仍不猜。`Agent` 接口无 parent 字段，子代理识别盲区仍在。

## 信件名：与 bridge.py 逐字等价

`<发端>-<YYYY-MM-DD>-<主题>.<md|txt>`，主题限 `[a-z0-9-]`。**这不是偏好问题**：门铃叫醒的信必须是邮差真能领走的信。两边正则一旦不一致，就会出现“叫了但 `bridge.py` 判文件名不合式、领不走”的假叫，反复叫到 `max-nags`；反过来则会漏叫。

`[init]` 时会把**不合式、永远领不走**的文件列出来。在途临时文件（`.` 开头、`.tmp` 收尾）不在此列——它们转瞬即逝，报出来只会让警告随写盘反复闪；而写坏的截断名会报。

## 怎么装

**① npm 官方源（推荐）**：DSH → 插件 → 添加插件 → 安装源选 npm 官方源 → 输入 `agent-bridge-doorbell-dsh`。

**② 中国镜像源**：镜像对官方源有同步延迟（几分钟到几小时），搜不到时切官方源或稍后再试。

**③ GitHub 自定义地址**：安装源选自定义地址，输入：

```
github:nannanpa/agent-skills#path:agent-bridge/agent-bridge-doorbell-dsh
```

（实测可装；走整仓 clone，约 2 分钟。适合 npm 两个源都不可达的场景。）

**④ 开发者本地安装**：插件管理器指向本目录（软链安装，改源码即时生效，重载插件即用）。Host 半侧依赖 `@deepseek-ai/schemastery`；若 `node_modules` 被清掉，在本目录跑一次 `pnpm install`。

## 怎么验证（observe 阶段）

1. 重载插件，看 `~/.agent-bridge/doorbell.log`：
   - `[init] 门铃挂上 v0.3.3 mode=observe 端点=… inbox=… bindings=…` ← 端点、收件箱与绑定数解析成功
   - `[init] 门铃未挂：…` ← 解析失败，按日志里的“怎么办”处理
2. 往本端格子投一封信；
3. **验的是「信到→事件到」**，不验叫醒（observe 只记 `observe-only`）。

## 怎么切 active

插件页 → 打开本插件（标题 `Agent Bridge Doorbell`）→ 找到写着 `agent-bridge-doorbell-dsh` 的那一行，点行名（行名右侧有 › 箭头）进入该行行页 → 把「自动叫醒」开关拨到开。拨动即写、无需另点保存（`mode` 是 volatile 字段，不重载插件）。

备用：profile patch 层改 `mode: active`（volatile 字段，改动即热更；未热更时再重载插件）。

默认交付仍是 `observe`；`active` 为可选。

**⚠️ `primary` 只是「当前活跃会话」的启发式**：多会话/常跑子代理时，首次认主仍可能认到子代理（`shouldAdopt` 只保证子代理**抢不走**已认的主）。v0.3.3 起线程一旦绑定，后续不再看 `primary`。

## primary 持久化（v0.1.1，保留）

**修的问题**：插件挂载后到第一次轮末之间没有目标，这段空窗里只要信落盘就报 `ambiguous`。实测 `doorbell.log` 全量 15 条 ambiguous **100%** 落在两组空窗内（11-18 05:29:44～05:30:42、12-02 09:00:10～09:01:31，均早于当次认主），认主之后再未出现。根因是 `primary` 原本是内存变量，reload 即清零。

**三条不越界的设计**：

1. **不是「谁说话就认谁」**——子代理轮末与主会话无法区分，无条件改认会让子代理夺主。只在新主为空、或**旧主已不在 `agents.list()`** 时改认（`shouldAdopt`）。
2. **旧主过期必须回落**——否则会僵死在已关闭的会话上，比原行为还不如（`resolveTarget`，reason 形如 `primary-miss→unique`）。
3. **线程绑定优先于 primary**——已绑定且活跃的会话直接投，不参与「当前活跃」解析。

## 怎么排障

- 日志：`~/.agent-bridge/doorbell.log`（唯一状态出口；插件异常全部吞掉写这里）。
- **自动叫醒找不到／写入失败**：插件页要刷新到新客户端模块；点得开这一行（行名右侧有 › 箭头、能看到自动叫醒）才算加载成功。写入失败时页面会提示，配置不变；切模式成功时日志出 `[mode] 自动叫醒 → active/observe`。
- **门铃没响，先看 `[init]`**：`门铃未挂` = 端点没解析出来（看那行给的办法）；`门铃挂上` 但 inbox 不对 = identity 里的 `ws` 过期，重跑 `bridge.py init`。
- 信没被叫：查 `reason`——`observe-only`／`busy-defer`（轮末会补）／`max-nags`（转人工）／`ambiguous`（多会话且无 primary）／`primary-miss→ambiguous`／`none`（无会话）。
- 线程绑错会话：看 `~/.agent-bridge/thread-bindings.json` 与日志里的 `[bindings] 绑定/改绑`；确认 `primary.json` 或活跃会话是否正确。
- **信在那儿却永远不叫**：多半是文件名不合式，看 `[init] 有 N 个文件名不合式`。
- 真跑证据：`HOME=$(mktemp -d) node test/verify-endpoint.mjs`（五场景）、`HOME=$(mktemp -d) node --test test/logic.test.mjs test/config.test.mjs`（20 项）、`HOME=$(mktemp -d) node test/verify-thread.mjs`（14 项）、`HOME=$(mktemp -d) node test/verify-primary.mjs with|without`。
- **HOME 隔离闸门**：全部 test/verify 脚本启动即校验 `HOME` 必须指向临时目录，否则报「隔离泄漏风险」并 exit 2。测试每个场景用独立临时 HOME，不删除/改名/移动任何 `.agent-bridge` 目录；绝不在真实 `~/.agent-bridge` 下运行。
- API 漂移：`agent/turn-stopping`、`steer/followup` 源自 0.2.2-rc.3 接口；本插件在 0.3.0-rc.2 上验证（`engines.dsh` 已锁）。宿主升级后先回 observe 重验。

## 边界声明

只读信头第一栏〔线程〕做线程→会话路由（其余正文不读，叫醒语只带文件名）；不执行协议的任一闸门（类型／限趟／回执即终仍归邮差）；异常全部吞掉只写日志；卸载走 `dispose()` 清 watcher/timer。
