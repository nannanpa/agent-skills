# agent-bridge-doorbell

agent-bridge 的外部门铃，Swift 常驻 daemon（纯 Foundation，无 UI）。给本机 B 档端点（可叫醒、无宿主 hook 的，如 WorkBuddy）侦测来信并落提醒；A 档端点（自带门铃的，如 DeepSeek Harness）不介入。

## 定位判据（改行为先改这条）

1. **桥外的补充件**：只侦测各端点格子（收件箱）有没有新信，落提醒文件。不碰信、不领信、不跑 bridge.py、不解析信头。
2. **零接口**：bridge 不知道本进程存在；本进程不读写桥的协议状态（`claimed/`、`pending-人工/`、注册表）。daemon 坏了，桥照常能被人或定时自动化拉起——这是补充件该有的失效模式。
3. **先读 identity 再干活**：端点真源 = `~/.agent-bridge/*.identity`（`slug` + `ws`，bridge init 落盘），收件箱 = `<ws>/<slug>/`。
4. **接收端不写死**：可叫醒端点表在 `~/.agent-bridge/doorbell-swift.config.json` 的 `awakenable` 字段。新增端点加一行配置，不改代码；表外端点（含 A 档）零介入。
5. **半程门铃**：只能落提醒文件 `~/.agent-bridge/notifications/<端点>.notification.json`，不能唤醒任何会话。会话唤起靠定时自动化或人工。
6. **三重刹车**（沿用 doorbell.py）：同一封信最多叫 `maxNags` 次，超过只告警转人工；只认与 bridge.py `LETTER_RE` 逐字等价的信件名（`<发端>-<YYYY-MM-DD>-<主题>.md|txt`），不合式文件只记 `[stray]` 日志；任何异常只写日志不崩进程。
7. **输出侧显性化**（v0.2.0 增）：ring 的同时发 macOS 通知横幅（`osascript display notification`，带提示音）——只在**首叫**与**转人工**两个时刻各发一次，重叫不发防刷屏。横幅属输出侧渲染，不碰会话与协议，判据 2 的零接口不受影响。配置开关：`banner`（默认 on）、`sound`（默认 "Ping"，空串＝静默）。

## 与 doorbell.py 的关系

`~/WorkBuddy/工具/agent-bridge-wb-hook/doorbell.py` 是**宿主钩子版**（WB Stop 钩子触发、exit 2 注入叫醒语），管"每轮结束时看一眼"；本 daemon 是**常驻版**，管"钩子没在跑的时段"（如 DSH 端发起、定时没到点）。信件名规则与计数状态互相独立，不共享。

## 构建 / 运行 / 测试

```bash
cd ~/WorkBuddy/工具/agent-bridge-doorbell
swift build -c release --disable-sandbox   # SwiftPM 的 manifest 沙箱在本机受限，须加 --disable-sandbox

# 手动跑一遍（不常驻）
.build/release/bridge-doorbell --once

# 查各端点格子状态与最近 ring（立即退出，人查用）
.build/release/bridge-doorbell --status

# 常驻（测试期手动前台跑，Ctrl-C 退出）
.build/release/bridge-doorbell
```

⚠ 替换 `~/bin/` 里的运行中二进制时，**必须 mv 换名后放新文件（原子替换），不能 cp 原地覆写**——老进程还占着文件时 cp 会破坏代码签名，新 exec 会被 macOS 直接 SIGKILL（v0.2.0 部署时实测踩过）。

测试用环境变量重定向桥目录，不污染真信箱：

```bash
BRIDGE_DOORBELL_HOME=/tmp/fake-home .build/release/bridge-doorbell --once
```

## 部署（launchd 常驻，内存 10MB 量级）

```bash
cp com.mabin.bridge-doorbell.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.mabin.bridge-doorbell.plist

# 验证与卸载
launchctl list | grep bridge-doorbell
launchctl unload ~/Library/LaunchAgents/com.mabin.bridge-doorbell.plist
```

## 状态与日志（都在 `~/.agent-bridge/`）

| 文件 | 内容 |
|---|---|
| `doorbell-swift.config.json` | 可叫醒端点表等配置（部署时写好：`awakenable: ["wb"]`） |
| `doorbell-swift-state.json` | 叫信计数（同信 maxNags 次刹车） |
| `notifications/<端点>.notification.json` | **提醒落点**——WB 会话被唤起后读这里领提醒；格子清空后自动撤件 |
| `doorbell-swift.log` | 唯一状态出口（`[ring]/[stray]/[alarm]/[clear]/[watch]/[init]`） |

## 2026-12-15 验收记录（临时环境五场景，全绿）

1. 合式信 → `[ring]` 落提醒，`hint` 带领信指引 ✔
2. 反例：不合式文件只记 `[stray]` 不进 mail；`.hidden.md`、`inflight.tmp` 全跳过 ✔
3. A 档端点（表外）零介入，无提醒文件 ✔
4. 叫满 `maxNags` → `[alarm]` 转人工，不再叫 ✔
5. 信被领走（格子清空）→ `[clear]` 撤提醒、计数清零 ✔
