# agent-skills

实战中沉淀的 Agent Skills，来自真实办公场景的反复使用与打磨，而非一次性生成。

**聚焦场景：高校"发展规划与学科建设"条线**——项目申报书、"十五五"规划、上会材料、制度修订、领导讲话。既服务同条线的同行，也欢迎任何想把 AI 用进公文写作的人。

**不绑定特定产品**：遵循开放的 [Agent Skills 规范](https://agentskills.io)，`SKILL.md` + 脚本的结构可在 Claude Code、Claude 桌面版、WorkBuddy、CodeBuddy 等任何支持该规范的 agent 中直接使用；不支持的 agent 也可把 SKILL.md 当作操作手册直接投喂。

## Skills

| Skill | 用途 |
|---|---|
| [read-oversized-image](./read-oversized-image/) | 读取超大图片（展墙长图、测绘图、海报、扫描件 PDF）：降采样解码 + 分块裁切放大，突破 Read 工具的像素限制 |
| [docx-track-changes-wps](./docx-track-changes-wps/) | 用 python-docx + lxml 向 .docx 写入真正的"修订模式"（tracked changes），并规避 WPS 打开时彩虹圈卡死的各种坑 |
| [docx-format-guard](./docx-format-guard/) | 按既定公文格式参数生成 Word 并读回自检：标题/正文字体字号、行距、页边距、首行缩进逐项断言落盘，专治"看着生成成功、实际格式偏掉" |
| [docx-template-fill](./docx-template-fill/) | 仅 WorkBuddy：通过本地编辑器（edsdk）填报/修改 docx 模板的安全流程，固化加密保存坏文件、未等待打开、文件占用被旧版覆盖三个坑的规避方法 |
| [xlsx-cross-check](./xlsx-cross-check/) | 多份 Excel 按指定键跨表匹配、逐键比对并汇总，强制汇总数字与源表逐键一致；适合"几个表的数字对不上"的对齐核验 |
| [relation-scope](./relation-scope/) | 人际关系智能分析：聊天记录 / 日记 / 场景重现多输入，输出情感倾向、情绪识别、关系走向、行为模式等多维报告 |
| [grill-me-gongwen](./grill-me-gongwen/) | 方案拷问（公文规划版）：动笔前把方案建模为决策树、分轮盘问、每问必附推荐答案，事实 AI 自查、决策你拍板，收敛后才产出。基于 [Matt Pocock grill-me](https://github.com/mattpocock/skills)（MIT）改造 |
| [minfadian](./minfadian/) | 民法典法条速查：1260 条全文按 7 编 84 章 85 个分册存储，配场景速查表、术语定位、高频判断规则三层导航；零依赖纯文本，拷即用 |
| [hongloumeng](./hongloumeng/) | 红楼梦全本语料：程高本 120 回（简/繁）+ 脂评本 80 回（脂批约 3900 条）双版本对读，配回目/人物/诗词/脂批导航与四批可追溯校勘记录 |
| [guji-yuliao](./guji-yuliao/) | 把公版章回体古籍转成按回分册的原文语料：繁转简、回目索引、指纹核验；与 book-to-skill 分工——后者提方法论，本技能保原文全本供引用核对 |
| [pdf-to-md](./pdf-to-md/) | PDF → 规整 Markdown，专治中文公文/红头文件 OCR 产物：页码残留清除、强制断行合并、`（一）（二）`段首与字段标签重排；零依赖仅 pypdf，规则可读可改 |
| [skill-origin](./skill-origin/) | 技能溯源核验：判定已装技能是官方首发、行业顶流还是 fork/无背书（安装元数据 + GitHub API 四级判定矩阵，含"限流不判死"与"零结论"两条铁律）；管正宗不管安全，与官方安全审计技能互补。纯标准库零依赖 |
| [rule-miner](./rule-miner/) | 知识挖掘与锻造：把跨任务工作记录里的可复用知识资产挖出来、按标准装成规则、体检后交一套成品给人裁决。一次交付：挖（六步流程，agent 精读萃取成条目级候选）→锻（成文编号/落点三查/体积闸门/状态闸门）→检（只读查编号/重复/体积/叙事）→交（按标准验收逐项核，末段列待裁决项，未点头零落盘）。五类资产＝硬约束/方法论/坑与教训/模板范式/决策判据；支持去重与冲突分级、溯源标注、可配置落点、状态闸门拦缓议项不装配 |
| [skill-miner](./skill-miner/) | 从日常任务记录中发现可复用技能候选：枚举重复流程、聚类场合与脚本族、与现有技能查重，产出通用 SKILL.md 规范的候选提案与骨架；与 rule-miner 配套（rule-miner 挖规则，skill-miner 挖技能） |
| [judge-miner](./judge-miner/) | 挖掘前置扫描器：把"要挖的语料"先缩成池子，让模型只读池子、不读全量。rule 模式抽像判据的句子去重后与规则库比相似度，cand 模式数场合/脚本族并查技能命名，skill 模式出场合池；用于 rule-miner／skill-miner 之前"圈定素材"那一步。它不判真假，只做缩量。纯标准库零依赖、无网络、同输入两次跑逐字节相同 |
| [memory-cleanup](./memory-cleanup/) | macOS 内存卫生：默认只读巡检（空闲/swap/自动化浏览器实例/常驻通信进程），四参数阈值可配且每次先报当前阈值，白名单路径精确清理、回收站两段式归档；卖判据不卖一键清理 |
| [docs-cross-check](./docs-cross-check/) | 同构多篇 Word 材料交稿前的横切一致性复核：序号连续性、目标条格式、篇幅分布、篇内重复指标四维一次扫完，按篇号给证据；只查横向对不对得齐，只处理 .docx |
| [agent-bridge](./agent-bridge/) | 智能体通讯桥：零常驻的 agent 间消息桥，共享目录互递任务/回执，按〔线程〕限三领信与停函收口（回执即终／第 4 封硬拦），收件箱可配置；纯标准库脚本，由人或定时任务拉起 |
| [comp-builder](./comp-builder/) | 把 Compositor 的重复性工作交给 AI：图像模型生成/改图素材、脚本程序化拼装多图层 .comp 工程包并唤起 Compositor 精修；v1.1.0 起支持透明底直出／分层生成／局部改图三模式（对齐视觉资产思路，标清做不到边界）。含 App v1.4.8→v1.9.2 全链格式兼容扫描（manifest v11 逐版核验）。需 macOS 26+ Apple 芯片并自装 [Compositor](https://github.com/robbietilton/Compositor)（Wonder Assembly LLC，MIT）；AI 素材通常自带模型水印，取舍与处理选项见技能内分叉 |
| [hipda-extract](./hipda-extract/) | HiPDA 论坛撷萃：给一条 4d4y.com 帖子 URL 或作者 UID，读帖子正文/作者全部主题/页面真实外链/指定作者索引归集，按「问题→方案→关键参数→坑」提炼技术贴；另带 24 小时新帖扫描（可配定时）、跨日查重台账与发帖起草备料。复用本人已登录浏览器 profile，不破解登录、不做全站爬取、不代发帖 |
| [maoxuan](./maoxuan/) | 《毛泽东选集》四卷全本语料技能（1991 年第二版，159 篇，按卷分篇存全文含题注与注释）＋ `cite_check.py` 引用核对工具（逐句核对、专治拼贴改写与伪托名言）＋ 42 条名句速查与篇目索引；纯文本零依赖，拷即用。著作权保护期已于 2026-12-31 届满，属公有领域文本整理成果 |

## 实践笔记

| 文档 | 内容 |
|---|---|
| [公文写作风格校准实战笔记](./notes/gongwen-style-calibration.md) | 来自真实申报场景的 10 条措辞口径（每条附机制层理由）+ 表格化材料量化检查的 4 条硬经验 + 口径维护方法，可独立于任何工具使用 |
| [一稿为三：成文后按受众分版](./notes/one-draft-three.md) | 一份写好的公文按看的人切成原件／参谋件／对外件三份，边界写进每份文件头、不靠记性守；三条硬红线（不自动判公开、默认不做红头、示例全虚构），可脱离任何工具使用 |
| [把第三方程序变成 skill：五道判据](./notes/third-party-app-to-skill.md) | 给第三方桌面程序写配套 skill 前的五个判断依据：授权边界（接口事实 vs 代码表达）、适用度（平台×装机量×使用路径）、格式契约稳定性（逐版本核对）、命名（一眼看穿的英文短名、未发布时改）、发布地（GitHub vs 应用市场）；附"能不能发"与"发布就绪度"两问分开的反例模式，可脱离任何工具使用 |

## 使用

把对应的 skill 文件夹复制到你的 agent skills 目录即可（例如 `~/.workbuddy/skills/` 或 Claude Code 的 `~/.claude/skills/`）。每个文件夹内的 `SKILL.md` 是入口。

## License

MIT
