# CHANGELOG · agent-bridge 门铃插件

按版本倒序。只记“改了什么、为什么改”，不重复 README。

## v0.5.3（2026-12-30）· 放宽 engines.dsh 到 0.5 之前：0.4 全系不再随升版改声明

**起因**：DSH 处于 0.x 测试期，发版约 2.23 天一版但跨 minor 仅 1–2.5 个月一次；每次跨 minor 才可能动 surface。逐版列举的 `^0.3.0-rc.2 || ^0.4.0-rc.1` 属少数派写法（npm 上 50 个活跃 DSH 插件中仅 6 个）。**按 DSH 自带 semver 实跑核对：旧声明本就覆盖 0.4.0/0.4.1/0.4.9 全系，与区间声明在当前 0.4.0-rc.2 上行为等价**；真实差别只是新写法同时放行 0.4.0 的 alpha/beta 预发布、不再逐条列举版本线，且与 npm 上 16 个主流插件的区间写法一致。出 0.5 时两者同样需改一次，收益是口径简洁而非扩大现有覆盖。
- `engines.dsh` 改为 `>=0.3.0-rc.2 <0.5.0-0`：0.3/0.4 全系含全部 rc 与 0.4.x 放行，`<0.5.0-0` 连 0.5 预发布一并挡住，出 0.5 时仍有红叉提醒，不裸奔。
- `package.json` 与 `index.js VERSION` 升 0.5.3；`test/config.test.mjs` engines 与版本断言同步；README 兼容段与日志示例对齐。代码逻辑零改动。
- 回归：unit 23/23、verify-endpoint 18/18、verify-v05 74/74；SemVer 正反例按 DSH 自带 semver 实跑核过。

## v0.5.2（2026-12-29）· 文档与元数据收口：README 对齐／决策者叙述中性／VERSION 补齐＋一致性断言

**起因**：0.5.1 发布后核对发现三处漏项——README 未随版（标题仍 v0.5.0）、`index.js` 的 `VERSION` 常量漏升（运行日志仍打 v0.5.0）、文档决策者叙述指名道姓。本轮全部收口，**代码逻辑零改动**。
- README：标题与日志示例对齐当前版本；开头补「兼容与署名」段（engines 两档、DSH 0.4.0-rc.1 live 验过、作者与随包 LICENSE）；决策者叙述改中性（「按作者定的方案」「重载由使用者决定」），作者名仅保留在正式署名行。
- `index.js`：`VERSION` 常量随 `package.json` 同步升 0.5.2。
- `test/config.test.mjs` 新增 2 条一致性冒烟断言：版本号五处一致（package.json＝index.js VERSION＝README 标题＝README 日志示例＝CHANGELOG 条目）；发布文档不指名道姓（作者名仅允许出现在正式署名行，内置正反例防假绿）。已用「故意改错副本」验证断言真能抓漏。
- 回归：unit 23/23（logic 16＋config 7）、verify-endpoint 18/18、verify-v05 74/74。

## v0.5.1（2026-12-29）· 兼容 DSH 0.4.0-rc.1：扩 engines.dsh 声明

**起因**：DSH 0.4.0-rc.1（2026-12-27 发布）不在 `^0.3.0-rc.2` 范围内，兼容检查 `semver.satisfies(runtime, range, {includePrerelease:true})` 一票否决，插件页显示「未运行／不兼容」、插件代码一行未执行。逐项核对本机 0.4 源码与官方升级指南，插件所用 surface（`ctx.on` 两参、事件名、`agents`/`sessionController`/`workspaceRegistry`、`source:{kind:'user'}`）均仍在，属声明过期而非接口断裂。
- `engines.dsh` 扩为 `^0.3.0-rc.2 || ^0.4.0-rc.1`：显式两档，不替未发布的 0.5/1.0 担保。
- `package.json` 升 0.5.1；`test/config.test.mjs` 补 `engines.dsh` 断言与版本断言。
- **本机 live 实测通过**：15:18:18 重载后 `[init] 门铃挂上 v0.5.0 mode=active 端点=dsh bindings=6`（当时尚未升版号）无报错；15:19:37 投测试桥函，`[ring] woke=... via=fs-watch created=1 reason=new-thread-created` 自动新建会话并注入，DSH 回执确认由门铃自动注入，线程回执即终。

### 发布前静态审修正（2026-12-22，仍属 v0.5.0）
- **包名归一**：`client.js` 的模块 id／BUNDLE、`cordis.patch.yml` 的 Host 行名由本地开发名改为正式包名 `agent-bridge-doorbell-dsh`——否则干净环境装包后 Host 行解析不到、client 工厂 id 无人认领、插件页开关不显示。
- **死绑分流闭合**：拆「可留集」（持久 workspace 成员且未归档）与「可投集」（当前 live 非子代理未归档）。`pruneBindingsNow` 用可留∪可投判绑定死活，registry 不可用时 fail-open 跳过不删；`chooseTarget` 的绑定目标暂不可投但仍在可留集时保留绑定、暂缓下轮再试，只有归档或不在持久名单才删绑回落。
- **删无贡献接口**：选路函数里恒为 null 的预留参数与整条预留分支删除；对应的旧日志字样清除。
- **包内清理**：删随包发的旧 `verify-primary.mjs`／`verify-thread.mjs`（README 早已注明作废）；locale 文案把「行开关」改为准确的「插件详情页的自动叫醒开关」。
- 起因：DSH 侧对本包静态审给出 2 个阻断＋若干残留；本轮按判据逐条修正，未发版。

## v0.5.0（2026-12-22）· 选路重写：thread-bindings-only ＋〔投给〕/〔主题〕＋UI 三态归位

**起因**：v0.4.0 的「按最轻选」被否决后仍被误挂 active 实测——归档老会话被切断是生效了，但新线程被投给无关的轻会话，primary 被改写；字面上按主题匹配也未过回放。最终拍板：相关性记忆只认线程绑定，主题匹配一律不进投递。

**选路（完整重写）**
- 唯一相关性记忆＝`thread-bindings.json`：线程有绑定且目标 live/非子代理/未归档→直接投它，再重不换。
- 挂载后＋每次 ring 开头 `pruneBindings`（幂等）：指向归档／不在可留集的绑定整条删，休眠但仍在持久名单的保留，原子写回＋日志计数。`SEED_VERSION` 保持 0.3.3、迁移种子停用。
- 无绑定→直接新建：`sessionController.create` 优先，无此服务退 `agents.create`；**创建成功先写绑定、再注入**（注入失败下轮仍投同一会话，不建孤儿）；创建失败 `[alarm]`、不回落任何既有会话。
- `〔投给〕` 新信头：无绑定且有该行→校验所指会话 live/非子代理/未归档，有效则照办＋投递成功后写绑定；无效/冲突→不投不建、信保持 fresh、`[deliver-to]` 告警留人。
- `〔主题〕` 新信头：投递成功后把（主题词→实际投递会话）记入 `session-topics.json`；**只记不匹配、不参与投递决策**；线程 slug 不入表。
- 无〔线程〕/坏信头→不投不建、`reason=no-thread` 留人。`primary` 全链摘除，所有 fallback（唯一候选、primary-miss、选最轻）删除。
- `wakeText` 末尾补回函两行信头提醒，不动 `bridge.py` 闸门。

**UI 三态归位**
- 自动叫醒开关自绘在插件详情页第一眼（`plugins.bundle.config`），写 volatile `Config.mode`，拨动即生效、不重载；不绑宿主行开关（后者控制是否加载该行）。
- 开＝active（自动叫醒）；关＝observe（只记日志不叫醒）；整包停用＝全停。locale 短文案同步，长说明在 README。

**测试**
- unit 20/20（logic 16＋config 4）、verify-endpoint 18/18、verify-v05 74/74 mock 真跑：绑定延续、归档剪绑、无绑定新建、创建失败不回落、〔投给〕六态、〔主题〕只记不投、observe/busy-defer、注入失败不写绑定主题、源码反查（无 primary/重量/词面、seed 停用）、休眠绑定保留暂缓且恢复 live 后投回原会话不新建、归档仍在 sessionIds 也剪、registry 不可用 fail-open。
- 未改 `bridge.py`；未重载插件、未切 active（发布版默认 observe）。

## v0.3.3（2026-12-16）· 线程→会话绑定

**起因**：全局 `sessionId` 钉死把所有线程绑到同一个会话——用户切到别的对话后无法按事由续线程，绑定会话归档后又全体失联。改按〔线程〕把信件路由到各自会话，全局钉死退出配置。

**改动**

- 读信头第一栏〔线程〕（只读这一栏，不读其余正文），按线程分组投递，不同线程不合并成一条消息。
- 新线程首封投「当时活跃会话」并落盘 `thread-bindings.json`（`bindingsFile`，默认 `~/.agent-bridge/`）；同线程后续来信只认绑定会话，与用户当前选中哪个对话无关。
- 绑定会话不在 `agents.list()`（已归档/不存在）→ 回落当前活跃会话、更新绑定，并在注入语里加一句改绑提醒；无活跃目标时不硬绑。
- 绑定只在真正投递时落盘（observe/busy-defer/max-nags 分支不吃绑定）。
- `Config` 移除 `sessionId`；新增迁移种子 `thread-bindings.seed.json`，首次加载把旧全局 id 记为存量线程初始绑定（`seedVersion` 只合并一次，不覆盖运行期改绑）。
- `test/verify-thread.mjs` 真跑反查：首封绑定落盘、切走仍投绑定、绑定消失改绑＋提醒、多线程不串台、种子迁移。

**测试隔离修复（2026-12-16，事故后）**

- 新增 `test/_home-guard.mjs`：全部 test/verify 脚本启动先 `assertTempHome()`，`HOME` 不是临时目录就报「隔离泄漏风险」并退出；每场景改用 `freshHome()` 独立临时 HOME。
- 删掉测试中对 `$HOME/.agent-bridge` 的 `rmSync(..., { recursive: true })`；测试代码不再对 `.agent-bridge` 做目录级删除/改名/移动，插件仍只做定点文件读写（日志、primary、绑定状态）。
- 事故来源：`verify-thread` 在真实 HOME 下运行时递归清理 `.agent-bridge`，把真实目录清掉（WB 已从废纸篓恢复、零损失）。

**不改变 / 已知限制**

- 仍不判〔类型〕、不执行限趟／回执即终等协议闸门。
- 宿主没有「当前选中会话」查询接口：首封与改绑的「当前活跃会话」沿用既有的 `primary`／唯一候选解析；多候选且无 `primary` 时仍不猜。
- `Agent` 接口无 parent 字段，子代理识别盲区仍在（`shouldAdopt` 保证子代理抢不走已认主）。

## v0.3.2（2026-12-15）· 软提醒＋显示名/开关改名

**起因**：线程计数此前只能靠各端自己数信，容易与对方漂移；插件页的「门铃开关」命名又与“总开关”“mode”混在一处，看不出关的是哪一层。两项改造都只改表达层，不动唤醒逻辑与协议闸门。

**改动**

- `bridge.py`（另一包）：领信 stdout 在信件 JSON 后追加一行〔限趟〕软提醒——`〔限趟〕本线程已用 n/3 趟（2n/6 封）；末封请以〔回执〕收尾`；按〔线程〕＋端点对计 `claimed/` 已领封数，问「趟」存「封」；提示语不用「限三」等带数字命名。`verify.sh` 增计数正反例与末封提示断言。
- 本插件：`locale/*.json` 显示名统一改全英文 `Agent Bridge Doorbell`（中文说明保留在描述栏）；内部开关「门铃开关」改名「自动叫醒」，描述写明三态：开＝新信自动叫醒／关＝只监听记日志不叫醒／总开关停用＝全停。`package.json` 升 0.3.2。

**不改变**：唤醒逻辑不读 `claimed/`（计数只能由 `bridge.py` 在领信时输出），门铃仍不碰协议；注意软提醒只影响 stdout 第二行，首行仍是合法 JSON。

## v0.3.1（2026-12-15）· 注入消息补 role（修会话砖死）

**起因**：门铃 active 模式下首次实投桥函，DSH 会话当即砖死——此后每一轮（含用户手动消息）都在同一消息位报 `messages[364]: missing field 'role'`（INVALID_REQUEST），会话永久不可用。

**根因**（以 DSH 桌面 0.3.0-rc.2 的类型声明为准）：`UserMessage extends MessageBase{id,content,source} ＋ readonly role:'user'`——`role` 必填。插件构造的注入消息只有 `{id, source, content}`，缺 role；该消息经 steer/followup 持久化进会话历史后，每次 API 请求序列化都在该位缺 `role`，请求被服务端整体拒绝。旧版未暴露是因为会话短／宿主旧版序列化宽松，0.3.0-rc.2 收紧后必现。

**修复**

- `index.js`：注入消息补 `role: 'user'`（保留 `source:{kind:'user'}` 与 `randomUUID` id）。

**连带处置**

- 被砖会话（session-98c0a877）无法本地修复（历史在服务端），只能弃用；插件 `primary.json` 指向它，关掉它会话后门铃自动改认新主。

## v0.3.0（2026-12-15）· 门铃开关

**起因**：总开关（插件启停）与“叫不叫”的 mode 混在一起，README 的“当前交付＝observe”也容易被当成运行态。

**新增**

- 插件页行配置页（`plugins.row.config`）：一个「门铃（自动叫醒）」开关＋开关目的说明；拨动即写 `mode`，`volatile` 字段原地生效、不重载。
- Host `Config` schema 覆盖现有配置字段；`mode` 为 `volatile`、默认 `observe`。`index.js` 每次读 `mode.get()`，并记 `[mode] 门铃开关 → …`。
- `client.js`（浏览器半侧）与 `locale/*.json`（插件页标题/描述）；新增依赖 `@deepseek-ai/schemastery`。
- 补 `engines.dsh`（`^0.3.0-rc.2`，本机运行版本）。
- README：`当前交付` 改 `默认交付`；补「三种状态：总开关 × 门铃开关」与配置页切法。

**不改变**

- 默认交付仍为 `observe`；协议仍在 `bridge.py`；`active` 为可选。

## v0.2.0（2026-12-03）· 不预设端点

**起因**：真实安装环境里两端不是 DSH 和 WB，硬编码的端点对与收件箱路径换一台机器就是错的。端点由 `bridge.py init` 记录，插件不该有自己的第二份答案。

**移除写死（三处）**

| 原来 | 现在 |
|---|---|
| `index.js` 兜底 `join(homedir(),'Documents','deepseek-harness','default-workspace')` | 删除。收件箱 = `<identity 的 ws>/<端点名>` |
| `cordis.patch.yml` 的 `inbox: /Users/…` 绝对路径 | 删除。改为 `endpoint:`（端点名，可空） |
| `logic.js` 信件名正则 `^wb-prompt-.+\.txt$` | 换为与 `bridge.py` 的 `LETTER_RE` 等价：`<发端>-<YYYY-MM-DD>-<主题>.<md\|txt>` |
| 叫醒语里的《WB与DSH消息收发规范》v1.1 | 改为通用协议描述 ＋ 本端命令 `python3 bridge.py <端点>` |

**新增**

- `resolveEndpoint(configured, identities)`：五态判定（configured／unique／ambiguous／endpoint-miss／none）。多端点且未配 → **不猜、不挂铃**，日志列候选。理由：猜错会去盯别人的信箱，那比不响更坏。
- `listStray(dir)`：列出“永远不会被领走”的不合式文件，`[init]` 时提示。在途临时文件（`.` 开头、`.tmp` 收尾）不计入，避免警告随写盘反复闪。
- `[init]` 日志带版本号与端点解析依据，`门铃未挂` 分四种情形各给一句“怎么办”。
- 日志文案修正：首次落 primary 记作 `采用`，不再误标为 `修正`。
- `test/verify-endpoint.mjs`：五场景真跑反查，含“信落在别人格子里不叫醒”的反面对照。

**已知未做**

- 包名／目录名仍含 `dsh`（bundle 引用与软链都指向它），它表示宿主 API 归属，不表示端点名。改名需同时动 `package.json` 的 bundles、pnpm link 与 profile patch 三处，留待需要分发时一并做。
- 信件正文不合式（缺〔线程〕/〔类型〕）仍由 `bridge.py` 拦，门铃只按文件名判，不管内容。

## v0.1.1（2026-12-02）· primary 持久化

修“插件挂载后到首次轮末之间没有目标”的结构性空窗：`primary` 原为内存变量，reload 即清零；`doorbell.log` 全量 15 条 ambiguous 100% 落在这段空窗内。改为原子写入 `~/.agent-bridge/primary.json`，挂载时先读。

配套三条：`resolveTarget` 在旧主过期时回落（不能比没有 primary 更差）、`shouldAdopt` 只在无主或旧主已不在活跃列表时改认（防子代理夺主）、配了 `sessionId` 完全绕过 primary。

## v0.1.0（2026-12-02）· 首发

门铃三件套：`agent/turn-stopping` 轮末 steer、`fs.watch` 空闲 followup、防抖＋maxNags＋吞异常。交付形态 `mode: observe`。
