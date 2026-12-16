# agent-bridge · 轮末钩子（wb-hook，Stop 事件版）

**分工**：`bridge.py` 管信件与闸门（线程、类型、限趟、回执即终、转人工）；本脚本管**叫**——轮末看一眼本端格子，有信就把「有新信」交给宿主塞进下一轮。两者互不知道对方细节：门铃不读正文，邮差不判要不要叫。

宿主：支持 `Stop` 钩子的 agent 宿主（实测 WorkBuddy 与 CodeBuddy 均可；WorkBuddy 读 `~/.workbuddy/settings.json`，CodeBuddy 读 `~/.codebuddy/settings.json`，注意别挂错墙）。触发时机＝Agent 完成响应时；退出码 2 时 **stderr 注入到下一条消息**。实测 WorkBuddy 的 Stop 钩子**支持热载**：注册后无需重启，当前会话轮末即生效。

## 两种模式

| 模式 | 行为 | 用在哪 |
|---|---|---|
| `observe` | 只写日志，退出码恒为 0 | 先看判得准不准，一周无误报再切 |
| `active` | 有信 → 退出码 2 注入叫醒语 | 真叫醒 |

## 三重刹车（少一条就会无限续跑）

1. **同一封信最多叫 `maxNags`(3) 次**，超过只写 `[alarm]` 不再注入。计数存 `<config 前缀>.state.json`，信被领走后自动出清。
2. **只认与 `bridge.py` 同名规则的信件名**（`<发端>-<YYYY-MM-DD>-<主题>.<md|txt>`）。别的文件不算信，只记 `[stray]` 一行。
3. **任何异常一律 exit 0**。门铃坏了顶多不响，不能把一整轮对话搞坏。

## 端点怎么定

读 `~/.agent-bridge/<端点名>.identity` → `ws` → 收件箱 `ws/<端点名>`。配置文件 `endpoint` 写了就按写的；没写且本机只有一份 identity 才自动采用；**多份就报错不响**——猜错会去盯别人的信箱。

## 装法

1. 配置：`~/.agent-bridge/wb-doorbell.config.json`
   ```json
   { "endpoint": "wb", "mode": "observe", "maxNags": 3 }
   ```
2. 注册钩子：宿主的 `settings.json`（WorkBuddy 为 `~/.workbuddy/settings.json`），路径换成你的实际克隆位置：
   ```json
   { "hooks": { "Stop": [ { "hooks": [
       { "type": "command",
         "command": "python3 '<你的克隆路径>/wb-hook/doorbell.py'",
         "timeout": 5 } ] } ] } }
   ```

## 怎么验

- **脚本本身**：`python3 test/verify.py` → 八场景 32 项，含"observe 有信也不许注入""信落别人格子不叫""叫满 3 次停手"三条反面对照。
- **宿主是否真调**：下一轮结束后看 `~/.agent-bridge/doorbell-wb.log` 有没有新行。**注意**：无信时静默不写日志是有意设计——空格子时「静默」与「没挂上」不可区分，验证钩子必须在格子放一封合式信。
- **手动跑一次**：`echo '{"hook_event_name":"Stop"}' | python3 doorbell.py; echo $?`

## 切 active 之前

先确认 observe 日志里的信数与 `ls <格子>` 一致、`[stray]` 里没有本该处理的信。两点都对，再把 `mode` 改 `active`。

**切了之后的行为变化**：只要箱里有没领走的信，每次回合结束它都会注入一句"去领信"。这不是 bug，是门铃的定义；不想被续就把信领走，或把 mode 改回 observe。

---

*本端点件属于 [agent-bridge](../) 的可选增强（B 档收信保障第二级）。协议本体见上级目录。*
