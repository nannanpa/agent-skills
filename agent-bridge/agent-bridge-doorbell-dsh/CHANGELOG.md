# CHANGELOG · agent-bridge 门铃插件

按版本倒序。只记“改了什么、为什么改”，不重复 README。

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
