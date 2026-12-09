---
name: hipda-extract
display_name: HiPDA撷萃
description: "当任务给出 HiPDA 论坛（现域名 4d4y.com）的帖子 URL 或作者 UID，需要读出帖子正文全文、某作者全部主题列表、提取页面真实外链、对指定作者做索引归集与跨帖分析，或按「问题→方案→关键参数→坑」提炼成技术贴 Markdown；以及要从工作日志＋GitHub 链接起草一篇论坛发布文案（只备料、不代发）时，使用本技能。复用用户本人已登录的浏览器 profile；不破解登录、不绕验证码、不做全站历史爬取（只取最近 24 小时有限窗口）、不代发帖。"
agent_created: true
version: 1.0.0
---

# HiPDA撷萃（hipda-extract）

> **名称**：中文「HiPDA撷萃」，slug `hipda-extract`（2026-12-06 改名）；"撷"＝摘取，"萃"＝提炼出的精华产物。聚焦 HiPDA 一个站，不挂"通用 Discuz 论坛"的大旗。

## 0 · 定位与边界

**一句话**：给一条 HiPDA 论坛帖子地址或作者 UID，读出正文全文／作者全部发帖，按技术贴模板提炼成 Markdown。

**适用站**：HiPDA 论坛（`www.4d4y.com/forum`，Discuz 7.x 架构，前身 Hi-PDA）；仅此一站，不承诺其它同架构论坛。URL 形态：`viewthread.php?tid=<数字>`、`search.php?srchuid=<UID>`。

**做的是**：复用用户本人已登录的专用浏览器 profile，取「帖子正文（含楼层）」「作者主题列表」「页面真实外链」「指定作者的索引归集」，本地提炼与分析；另可从工作日志＋GitHub 链接**起草**论坛发布文案包（只备料，不代写不代发）。均已实测通过。

**不做的是**：

| 不做 | 边界 |
|---|---|
| 破解登录、绕验证码 | 只用已登录态；失效时走用户本人 Edge 自动填充重登一次，不解密密码、不碰滑块验证码 |
| 全站历史爬取 | 两种有限索引：`new` 取全站最近 24 小时窗口、`author` 取单个 UID 翻页到结果耗尽；不按版块/关键词扫历史全量；个人阅读与研究用途 |
| 代发帖／代写作 | `draft` 只备料（素材时间线／链接核对／配图需求／文案骨架），正文由用户或 AI 填写；**不点发表、不保存、不提交**，以用户账号发布是外行动作 |
| 传播转载 | 只做本地分析与个人存档；对外引用仅短句并注明原作者与原链接 |
| 交易区自动化 | 不碰 BS 交易区的下单、交易、站内信自动化 |

## 1 · 前置条件

- 运行时依赖：Node.js；`playwright-core`（`npm install -g playwright-core`，或任意目录 `npm install playwright-core` 后设 `NODE_PATH`）；一台 Chromium 内核浏览器（macOS 默认找 Edge，其它系统见下方环境变量）。
- 浏览器 profile：默认 `~/.workbuddy/browser-profiles/4d4y`，需已有论坛登录态。**首次从零建**见「首次使用（新机器从零跑通）」一节。
- 环境变量（可选覆盖，脚本真实现）：`HIPDA_PROFILE`（profile 目录）、`HIPDA_EDGE_PATH`（浏览器可执行文件，Linux/Windows 用户必设，如 `google-chrome` 或 `C:\...\chrome.exe`）。
- 脚本自带于本技能 `scripts/`（含公共环境解析 `_env.js`），不调用其他技能的目录；缺依赖/缺 profile 时脚本给出中文报错与非零退出码，按提示补即可。
- 隐私边界：profile 内是你本人论坛账号的登录态，与技能包无关，**不随包分发、不入库**。

### 首次使用（新机器从零跑通）

1. 装 Node.js 与 `playwright-core`（见上方依赖）。
2. 设 `HIPDA_EDGE_PATH` 指向本机浏览器可执行文件（macOS 有 Edge 可跳过）。
3. 建空 profile 目录：`mkdir -p ~/.workbuddy/browser-profiles/4d4y`（或设 `HIPDA_PROFILE` 指向自选目录）。
4. 登录一次拿登录态：跑 `node scripts/discuz_login.js <用户名> <密码> <安全提问问题名> <答案> 'https://www.4d4y.com/forum'`——脚本会打开前台浏览器窗口，密码建议手动填（自动填充见 §2.7）；或直接用该窗口手动登录并勾「记住登录状态」，登录态写回 profile，后续免登录。

## 2 · 用法（三种能力）

全部命令在任意目录执行，把输出写到用户指定的文件；省略输出文件时落 `/tmp/`。

### 2.1 读帖子正文（thread 模式）

```bash
node ~/.workbuddy/skills/hipda-extract/scripts/discuz_read.js \
  thread 'https://www.4d4y.com/forum/viewthread.php?tid=3479323' /tmp/thread.txt
```

输出：`RESULT:` 一行（url/title/字符数/是否登录墙）、`SAVED:` 落盘路径、`FLOORS:` 楼层标记数。正文按页面 `innerText` 原样保存，不改写、不删楼层。

### 2.2 读作者全部主题（author 模式）

```bash
node ~/.workbuddy/skills/hipda-extract/scripts/discuz_read.js author 722200 /tmp/author.txt
```

脚本自动拼正确入口：`search.php?srchuid=<UID>&srchfid=all&srchfrom=0&searchsubmit=yes` → Discuz 内部转 `search.php?searchid=<n>` 结果页。输出含 `THREADS_FOUND: N`（解析页面里的「找到相关主题 N 个」）。实测 beanxu（UID 722200）618 个主题。

### 2.3 提取页面外链（links 模式）

```bash
node ~/.workbuddy/skills/hipda-extract/scripts/discuz_read.js \
  links 'https://www.4d4y.com/forum/viewthread.php?tid=3478897&page=1' /tmp/links.json
```

输出：`LINKS_TOTAL: N`、`LINKS_EXTERNAL: M`（过滤掉 4d4y.com／hi-pda.com 站内链接，逐条列 `text` 与 `href`），JSON 落盘保留全部 `a[href]`。
**什么时候用**：正文里出现「开源地址」「点这里」「大佬的开源包」这类锚文本，或链接被页面折叠（`github.com/psterman/Deep ... exe`）时——`innerText` 只给锚文本，真实地址必须用 `a[href]` 取。实测 `tid=3478897` 用本模式拿到 771 个链接中的 9 个外链，其中 3 个 GitHub 地址在正文文本里是看不全的。

### 2.4 作者索引归集（harvest 模式，第五个能力）

```bash
node ~/.workbuddy/skills/hipda-extract/scripts/discuz_harvest.js 722200 /tmp/harvest.json [最大页数]
```

- 输出 JSON：`declared`（页面声明主题数）、`unique`（按 tid 去重后条数）、每条含 tid/标题/版块/作者/日期/回复/查看。
- **只做索引层，不读正文**；正文按需用 `thread` 模式逐条读，避免 618 帖逐帖跑超时。
- 关键坑（已实跑修正）：同一 tid 的图标 `<a>` 文本为空、标题在兄弟 `<a>`，必须取文字最长的那个；分页要取「下一页」链接，别取最大页码。
- 实测：UID 722200 归集 618 条（9 页，与声明一致）；另一样本账号归集 30 条（1 页）。

**24 小时新帖模式（harvest 的第二个入口，定时每日用）**：

```bash
node ~/.workbuddy/skills/hipda-extract/scripts/discuz_harvest.js new /path/new-24h.json
```

- 走论坛官方「查看新帖」按钮同款 `srchfrom=86400&searchsubmit=yes`，加 `srchfid=all`（全版块）＋`orderby=dateline`（发帖时间倒序）。
- 输出同构 JSON（五要素齐全）＋ 同 basename 的 `.md` 列表（表格带链接，供人工筛选），`mode: new-24h`、抓取时间 `fetchedAt` 可回溯。
- 实测：2026-12-05 23:47 归集 346 条、5 页、声明与去重一致、五要素 346/346 齐全、无登录墙；末页 `NEXT` 回跳旧页靠 `seenPages` 去重挡住，不是漏抓。
- **用途边界**：只给列表，不替你筛帖——水贴多，人工挑出有意义的链接再用 `thread` 模式提炼。适合配每日定时自动跑（提示词模板见 `assets/定时任务模板.md`）。

**归集后分析的两级判据**（不可跳级）：
1. 标题层硬判据：版本信号（含 `\d+\.\d+` 或 `Release|Update|beta|SDK|v\d`）或技术词，二者必中其一；高回复/跨帖反复只加分。泛词表（iphone/ios/安卓/震惊/牛市等）必须剔除，否则"太可怕了"类高回复口水帖会全命中。
2. 正文层价值判定：**必须实读正文**。实测 beanxu 30 条候选中抽 2 条全是无参数无过程的水贴；标题判据只是候选筛选器，不是价值判定器。
3. 论坛内容是二手材料，写进规则/报告须标"（二手，未核）"，不作必须级唯一支撑。

### 2.5 起草包（draft 模式，第六个能力）

```bash
node ~/.workbuddy/skills/hipda-extract/scripts/draft_compose.js <配置.json>
```

配置字段：`topic`（主题名）、`logs`（工作日志路径数组，一手素材）、`repo`（GitHub URL，可选，实抓核对）、`out`（输出目录，必须新建或空，拒绝覆盖）、`images`（期望配图主题数组，可选）。

产出四文件：
- `素材时间线.md`——从日志按主题抽原文，每条带 `文件:行号`，标题行不计入素材；
- `links.md`——curl 实抓 GitHub 页面的 og:title/description/relative-time，**抓不到标「未核」，不编造**；
- `配图需求.md`——默认线稿方向（黑白线条/结构/明暗，不依赖色彩辨识），每张图标注来源待定；
- `文案.md`——故事性四段骨架（起因→卡点→转折→结果），**留空不代写**，附边界声明。

**纪律**：
1. 脚本只做确定性的脏活（抽素材／抓链接／列配图需求／搭骨架）；写正文、去 AI 味、生成图片由 AI 或用户完成。
2. `curl -sL` 走主站（`github.com` 实测 200），**不要依赖 `api.github.com`**（本机不通）也不要启无头浏览器抓 GitHub（实测 30s 超时）。
3. 二手材料：仓库页面是第三方来源，写进结论须显式降级；版本号、时间、数据无据写「原文未给出」。
4. 输出目录非空直接退出，不覆盖已有成果。

### 2.6 技术贴提炼（第四个能力）

读完正文后立即按 `assets/技术贴提炼模板.md` 产出 Markdown，四段顺序固定：**问题 → 方案 → 关键参数 → 坑**。

- 每条结论必须能回指原文某楼层/原句；原文没写就写「原文未给出」，不脑补参数。
- **不套用**作品类「四件套」（观点骨架/钩子/情绪/迁移）——那是短视频与文章用的，技术贴要的是可复现的操作知识。
- 交付件头部落三行：来源 URL ｜ 作者/UID ｜ 抓取日期；文件命名 `<作者或主题>-<要点>-提炼.md`。
- 用户只要原文时原样交付全文，不主动提炼。
- 提炼件末尾是否追加「归结作者其他主题」的提示，按 §2.8 判据执行；**不是每帖都加**。

### 2.7 登录态失效兜底（罕见，按需一次）

先跑 `discuz_read.js`，出现 `LOGIN_WALL` 再处理；不要预防性重登。正解是浏览器自动填充或手动登录，**不是解密密码**：

1. （macOS Edge 路线）复制日常 Edge 的 `Login Data` 与 `Local State` 到专用 profile 对应位置（一次性）。
2. playwright 启动必须带 `ignoreDefaultArgs: ['--use-mock-keychain','--password-store=basic']`，否则默认 mock keychain 解不开 Edge 的 `v10` 密码。
3. 在登录页填用户名→点密码框触发自动填充→提交；安全提问通常**可选**，实测不填也过。若账号确已设置，`select[name=questionid]` 的 7 个固定问题对应 value 1–7（母亲的名字=1…您最喜欢的餐馆名称=6）。
4. 勾「记住登录状态」(`cookietime`)，登录态写回 profile，后续免登录。
5. 备用脚本 `scripts/discuz_login.js`（参数：用户名、密码、问题名、答案、目标 URL、可选输出文件）。凭据只在当次执行时传入，不写进技能文件、不回显、不落盘。

**硬禁令**：不要执行 `security find-generic-password -w` 取 Edge 密钥——会弹系统授权窗，用户手机远程点不到，必卡死。

### 2.8 作者主题归结的提示触发判据（读帖后）

读帖/提炼完成后，**不自动跑** `author` / `harvest`；只有在下列判断成立时，才在提炼件末尾追加一行提示。转发帖、证据不足帖一律不提示。**判据不写死数量门槛**——写死会把大部分帖子挡掉。

1. **原创性判断：两路证据任一命中即可，标题写没写「原创」不影响。**
   - 声明路：楼主明说「原创／首发／我做了／实测」。
   - 内容路：正文有本人第一手过程——「我装了／我测了／我的参数／我踩的坑／我的版本迭代／我改了哪里」。标题像转发但正文是本人实测，按内容判原创。
   - 反例（判转发、不提示）：正文只是转述／甩链接／「好用／马克／感谢」，或明说「转发／分享／看到」，且无本人第一手过程。
2. **「内容不错」不设硬阈值**：以能否指出至少一处有信息量的第一手内容并回指楼号为准；提示时把依据带上，如 `可继续归结 <昵称>（UID <uid>）的其他主题，是否要做？（依据：N# 本人实测说明）`。不拿参数数、步骤数、坑数当硬门槛。
3. **缺省不提示**：两路证据都没有、或只剩「Mark/感谢」时，不提示、不猜测，更不因为「作者有主题」就提示。

提示文案固定为：`可继续归结 <昵称>（UID <uid>）的其他主题，是否要做？` 用户点头后才跑 `discuz_harvest.js <uid> ...`，并沿用 §4 的 `declared=unique>0`、五要素齐全判据。

### 2.9 跨日查重台账（digest_dedupe／digest_commit／title_filter，第七个能力）

标题候选筛子（可复算，坑9）：
```bash
node ~/.workbuddy/skills/hipda-extract/scripts/title_filter.js <索引JSON> [候选输出JSON]
```
宽口径命中＝版本信号 OR 技术词 OR 泛词；候选＝剔除泛词后仍有版本信号 OR 技术词；泛词剔除数＝宽命中−候选。标题层只筛候选不判价值，按回复/浏览降序供正文层取前 10。

查重（v2：读单一台账，不再全扫历史 md）：
```bash
node ~/.workbuddy/skills/hipda-extract/scripts/digest_dedupe.js <候选.json> <台账.json> <查重输出.json> [今日日期]
```
读持久台账 `digest-ledger.json`（`byDate` 每日统计行 + `ledger` tid 明细），对本次候选打重复标记并给增量复核起点楼号。查重成本不随天数增长；历史 md/raw 不再被消费，只作存档。

提交（清单生成后写回台账，链路闭合；幂等，同日重跑先移除旧行再重算）：
```bash
node ~/.workbuddy/skills/hipda-extract/scripts/digest_commit.js <台账.json> <当天清单.md> [今日日期]
```
从当天清单三档反推 tid 档位/依据楼号（复推增量楼号也计入已引用）/回复数，`byDate` 追加当日统计行。首次使用需从历史 md 一次性迁移出初始台账（迁移脚本为一次性产物，不入包）。

- 判据全部来自台账自身记录，**不自造门槛**；台账是唯一持久状态，不新建数据库、不改历史清单。
- 候选 JSON 兼容 `{threads:[...]}` 与裸数组两种形态；日期缺省从 `fetchedAt` 或当天取。
- 状态：自动化线（每日新帖扫描）2026-12-09 由 v1 全扫 md 升级为 v2 单一台账，已实跑验证（迁移 166 tid、3 行 byDate、commit 幂等、反查历史 tid 报重复+citedFloors）。

## 3 · 坑清单（已踩过，别重犯）

1. **GBK 不用手动转码**：curl 直取才需 `decode('gbk')`；浏览器 `page.evaluate(()=>document.body.innerText)` 拿到的已是 UTF-8。
2. **密码来自 Edge 自动填充，不是解密**：见 §2.4；`v10` 加密＋Keychain 授权窗是死路。
3. **用户手机登不上不是操作问题**：手机浏览器 session 被清（Safari ITP / Edge 隔离）。别归因为用户，也别反复让他重试。
4. **安全提问多是可选的**：自动填充密码后直接提交实测成功；先不填，失败再按 7 问对应 value 处理。
5. **作者入口别走弯路**：`space.php?uid=` 只给资料卡、`forumdisplay.php?authorid=` 报「版块不存在」、直接 `search.php?srchuid=` 只回空搜索框；必须带 `searchsubmit=yes`。
6. **登录判据看正文＋导航，不看 cookie 字段**：正文非空且导航含「用户名 | 提醒 | 短消息 | 退出」；出现「您还未登录／无权访问该版块」即失败。
7. **`innerText` 拿不到链接的 `href`**：「开源地址」这类锚文本会丢掉真实目标，长 URL 还会被 `...` 折叠。见到锚文本就切 `links` 模式从 `a[href]` 取，别靠猜。
8. **归集时标题取文字最长的 `<a>`**：同一 tid 有图标链接（text 为空）与标题链接两个 `<a>`；取第一个会拿到空标题。分页取「下一页」文本链接，取最大页码会跳页漏帖。
9. **标题命中 ≠ 有价值**：`iPhone`/`iOS`/`震惊` 这类泛词污染会让口水帖全进候选。判据加泛词表＋正文实读两级，不许拿标题命中数当有效数。
10. **作者归结提示不是每帖都加**：按 §2.8 的原创性判断命中才提示；判据不写死数量门槛，转发帖、证据不足帖一律不提示，更不自动跑 `author`/`harvest`。

## 3.5 · 常见问题（FAQ）

**Q1 什么情况不用这个技能？**
单帖随手看看→直接开浏览器看网页更快；要扫论坛历史全量→本技能明确不做（只做 24 小时窗口与单作者归集两种有限索引）；不是 4d4y.com 的论坛→不适用，不承诺其它 Discuz 站。

**Q2 报 `LOGIN_WALL` 怎么办？**
登录态失效了，按 §2.7 走一次重登即可，不要预防性重登。报「浏览器 profile 不存在」/「找不到浏览器可执行文件」/「缺 playwright-core」→ 都是首次安装问题，按报错提示补：建 profile（§1「首次使用」）、设 `HIPDA_EDGE_PATH`、装依赖。

**Q3 归集数和页面声明数对不上？**
先看是不是分页跳页漏抓（坑 8：取「下一页」链接而不是最大页码，脚本已内置 `seenPages` 去重挡末页 NEXT 回跳）；再确认标题抓空问题（同一 tid 取文字最长的 `<a>`，脚本已内置）。两者都内置后仍对不上，把 `declared` 与 `unique` 原样报出，不硬凑。

**Q4 能不能帮我自动发帖/回帖？**
不能，这是硬边界。`draft` 只备料（时间线/链接核对/配图需求/骨架），发布永远由你本人操作。

**Q5 为什么正文里图片和附件抓不到？**
`innerText` 只给文本；图片附件在页面里是 `attachment.php?aid=` 链接形态。需要时用 `links` 模式抓 `a[href]`，再按 aid 区分图片与文件，消费侧自己分。

**Q6 想提前收束/少跑怎么办？**
`harvest` 传第三参限最大页数；归集只做索引层不读正文，正文按需用 `thread` 逐条读；`draft` 输出目录非空会拒绝覆盖——不想重跑就换个新目录。

## 4 · 验收判据（每次改脚本后实跑）

**一条命令**：`node scripts/self_check.js --quick`（静态项，几秒）／`node scripts/self_check.js`（全量，含真浏览器项约 3-5 分钟，发布前必跑）。逐项 PASS/FAIL，退出码 1 即有失败。以下为各判据明细（脚本判据真源即本节）：

- `discuz_read.js thread 'https://www.4d4y.com/forum/viewthread.php?tid=3479323'`：落盘正文非空、无登录墙；实测基线约 5516 字、27 处楼层标记。
- `discuz_read.js author 722200`：`THREADS_FOUND` 为数字且 > 0；实测基线 618。
- 提炼件：四段标题齐全且顺序为「问题／方案／关键参数／坑」，每条要点可回指原文；不是作品类四件套。
- 作者归结提示：按 §2.8 判据，转发样本零提示、原创样本（声明路或内容路任一）提示且回指楼号；用户未点头时 `author`/`harvest` 未执行。判据不得出现参数数/步骤数/坑数的硬门槛。
- `discuz_read.js links 'https://www.4d4y.com/forum/viewthread.php?tid=3478897&page=1'`：输出 `LINKS_EXTERNAL` 且含 `github.com/psterman/DeepSeekHarnessGreen-D` 与上游 `github.com/LiuJunheng/DeepSeekHarnessGreen`（实测 771 链接／9 外链）。
- `discuz_harvest.js 722200`：输出 `THREADS_FOUND: 618` 且 `UNIQUE: 618`；任选另一活跃 UID 复跑，归集数必须与页面声明数一致。
- `draft_compose.js` 样例配置：产出四文件，`素材时间线.md` 每条带 `文件:行号` 且无 `##` 标题行；`links.md` 状态为「已核（curl 实抓页面元数据）」或如实标「未核」；输出目录非空时拒绝覆盖。
- 自检：`node --check scripts/_env.js && node --check scripts/discuz_read.js && node --check scripts/discuz_login.js && node --check scripts/discuz_harvest.js && node --check scripts/draft_compose.js && node --check scripts/digest_dedupe.js && node --check scripts/digest_commit.js && node --check scripts/title_filter.js` 无报错；`grep -rn "/Users/mabin\|require('/" scripts/*.js` 零命中（写死路径清零判据；self_check.js 内的判据原文注释是自引、非写死路径，排除该行）；本技能目录外无其他技能依赖。
- 标题筛子复算：`title_filter.js <new-24h.json>` 输出 total/wide/genericRemoved/candidates，与人工候选 tid 集合全等；查重台账：对一条真实历史 tid（如 3478992）报 `_dup:true` 且给出 `citedFloors`；`digest_commit.js` 同日重跑两次 `byDate` 行数不变（幂等）。

## 5 · 资源

- `scripts/_env.js`：公共环境解析（HIPDA_PROFILE / HIPDA_EDGE_PATH 覆盖、缺依赖与缺 profile 中文报错，已实测）。
- `scripts/discuz_read.js`：thread／author／links 三模式（均已验证；2026-12-08 通用化改造后回归通过）。
- `scripts/discuz_harvest.js`：作者索引归集 + new 新帖模式（已验证，只做索引层，不读正文）。
- `scripts/digest_dedupe.js`：跨日查重台账 v2——读单一台账（§2.9；2026-12-09 升级，已验证）。
- `scripts/digest_commit.js`：台账提交——清单生成后写回台账，幂等（§2.9；2026-12-09 新增）。
- `scripts/title_filter.js`：标题候选筛子——宽口径/泛词剔除可复算（§2.9；2026-12-09 固化）。
- `scripts/draft_compose.js`：起草包生成（已验证，只备料不代写代发）。
- `scripts/discuz_login.js`：首次登录备用（已写，正常不用）。
- `scripts/self_check.js`：功能级自检（--quick 静态项／全量真浏览器项，判据取自本文件 §4）。
- `CHANGELOG.md`：变更日志（版本＋日期＋改动＋根因＋验证样本，体例见文件头）。
- `assets/技术贴提炼模板.md`：技术贴 Markdown 模板与填写规则。
- `assets/定时任务模板.md`：每日 24 小时新帖扫描的定时任务提示词模板（WorkBuddy 与 cron 类载体两种写法），配套用户配定时任务时直接给。

## 6 · 验证实例（2026-12-05）

双 UID 归集＋分析验证：beanxu（618 条）＋作者本人账号（30 条）；标题判据命中 40 条；实读 6 条正文（36,506 字，无登录墙），确认 4 条有技术价值（PowerHero 1.00/1.13 汉化迭代、VolumeCare Lite 191KB→97KB 精简、webOS Mojo SDK 译文），2 条为水贴。验证产物存作者工作区（不随包分发，含论坛个人数据），本节只留结论。
