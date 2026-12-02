---
name: comp-builder
displayName: AI P图工作流（Compositor）
version: "1.0.0"
agent_created: true
description: "把 Compositor 的重复性工作交给 AI（v1.8.1，开源 MIT）：AI 生成/改图素材 + 程序化拼装多图层 .comp 工程包 + Compositor 打开精修。需 macOS 26+ Apple 芯片并自装 Compositor；AI 素材通常自带模型水印，处理选项见技能内分叉。支持换背景、合成海报、加字、调色、多图叠加。触发词：P图、修图、合成、抠图、换背景、改图、做海报、Compositor。"
---

# AI P图工作流（Compositor × AI 素材）

> **定位**：Compositor 是一款重手工的图层合成工具；本技能把其中的重复性工作交给 AI 与脚本完成——素材由图像模型生成、工程包由脚本程序化拼装，仅精修环节保留手工操作。**取舍提前说明**：模型生成的素材通常自带水印标识（如「AI生成」角标），会随成品图一并交付；选择本技能即接受这一特性，补救方案见「素材水印分叉」。若目标是完全无水印、全程手工可控的创作，请直接使用 Compositor。

## 环境事实

- **平台前提（硬门槛，先自查再装）**：Compositor 官方仅支持 **macOS 26.0+ 且 Apple 芯片**（Apple silicon）；Windows/Linux 只有作者未审查的第三方移植版，本技能按官方版逆向，在移植版上不保证可用
- App：`/Applications/Compositor.app`（v1.8.1，arm64，开源 MIT，官方签名公证）
- 用 `open -a Compositor <文件>` 可打开 `.comp` 工程、PNG、JPEG、HEIC、TIFF、PSD、SVG、RAW
- ⚠️ **能力边界**：Compositor 是"反 AI"的手工合成工具（图层/蒙版/修复/调色），**没有生成式 AI、没有 AppleScript 字典、没有 URL scheme、没有 CLI**。自动化只能做到"程序化拼装 .comp 工程包并打开"，之后的蒙版涂抹、修复笔刷、调色微调必须用户手工完成
- AI 生成/改图走 agent 自带的图像生成工具（如 **ImageGen**，文生图、图生图），产物为 PNG 后进入本工作流；skill 不绑定具体载体，任何能生成 PNG 的 agent 都可以
- 脚本依赖：Python 3.10+ 与 **Pillow**（`pip install pillow`）；本技能与 Compositor 及其作者无隶属关系，Compositor 是 Wonder Assembly LLC 的 MIT 开源软件（见文末官方仓库）

## 工作流（三步）

1. **AI 素材**（用户要"生成/改图"时）：用 ImageGen 生成素材 PNG；用户已有照片则跳过。**生成后必查水印**——走下方「素材水印分叉」，禁止带水印沉默拼包。
2. **拼装工程**：用 `scripts/make_comp.py` 把底图＋若干上层素材拼成 `.comp`（每图一图层，可指定混合模式/不透明度）：

   ```bash
   # 在技能目录内执行；需 Python 3.10+ 与 Pillow
   python3 scripts/make_comp.py \
     -o ~/Desktop/output.comp base.png overlay1.png overlay2.png \
     --blend "Multiply" --opacity 0.8 --open
   ```

   - 第 1 张图 = 画布尺寸（最底层），之后每张 = 向上一层的图层
   - `--blend "Soft Light"`（可重复，按图层顺序对应，省略则 Normal）、`--opacity 0.8`（同上）
   - `--open` 拼完直接唤起 Compositor
   - 合法混合模式见 `references/format-notes.md`（与 Photoshop 同名：Multiply、Screen、Overlay、Soft Light、Color、Luminosity 等 24 种）

3. **精修与导出**（用户手工，给出口头指引即可）：
   - 抠图瑕疵 → 斑点修复 J、仿制图章 S；选区 L/M/W（⇧ 循环模式），加减选区 ⇧/⌥
   - 加蒙版 → 图层面板；剪贴蒙版 ⌥⌘G；成组 ⌘G；新空白层 ⇧⌘N
   - 调色 → 色相/饱和度 ⌘U、曲线/色阶在调整层里
   - 导出 → **⇧⌥⌘W**（Export As，可选 PNG/JPEG/单页 PDF）；快速 PNG **⇧⌘E**

## 素材水印分叉（拼包前必查）

**技能产出物是终端用户的图，不是 agent 自己的。** 图像生成工具普遍带默认水印（如角标「AI生成」），AI 素材叠进 `.comp` 后水印随成品图交付。**这是本技能定位的固有取舍**（见顶部定位段）：选这条路线，水印大概率存在；下表是补救选项，不是全消的承诺。素材带水印时**必须向用户摆选项让用户选**，不得默认交付、不得装没事：

| 方案 | 代价（如实告知） | 适用 |
|---|---|---|
| 邻区克隆补纹理 | 图幅不变、内容零丢失；小概率纹理衔接痕 | 底纹无序（草皮/水面/纯色/杂物区） |
| 裁切含水印边 | 去除干净；**少一块画面，裁多少必须先告知**，用户接受才裁 | 水印贴边、裁掉部分可接受 |
| 重出一版带 footnote 参数试去水印 | 花积分（约 5–10 credit/张）；整图重新生成，效果与上一版不同；不保证成（水印可能合规强制） | 用户不接受前两条 |
| 保留水印 | 零成本；公开发布场景 AI 生成标识有溯源合规属性，去留由用户权衡 | 自用、或用户认了合规价值 |

**能力边界（当前版诚实声明）**：本技能**没有**自动去水印能力——克隆补纹理是执行端手工贴片，质量因底纹而异；底纹复杂（人脸、规则几何、文字区）时**不要硬补**，如实告知并让用户在裁切/重出/保留里选。

**下一版钩子（TODO，未实现）**：① 拼包前自动水印检测（四角 OCR／模板匹配常见角标）；② 按底纹类型路由去水印策略（均匀底→洪泛填充；无序纹理→克隆贴片；复杂底→只报不补）。

## 常见配方

| 需求 | 做法 |
|---|---|
| AI 换背景 | ImageGen 生成新背景 → 底层；原图抠出主体（让用户在 Compositor 里用对象选择/蒙版抠，或 AI 生成透明底素材）→ 上层 |
| 做海报 | ImageGen 生成底图 → 上层叠文字素材/装饰元素（各设 blend/opacity）→ 用户加文字层（T 工具）精修 |
| 照片调色 | 直接打开照片 `open -a Compositor 照片.jpg`，指导用户加调整层（色相/曲线/渐变映射） |
| 多图叠加成一张 | make_comp.py 多图入参 + 混合模式（如 Screen 叠加光效、Multiply 叠纹理） |
| 修旧照/去杂物 | 打开原图，指导用 J（斑点修复）+ S（仿制图章）+ 内容感知填充 |

## App 上游更新扫描（运维工具 · 非主工作流）

本技能是**自研技能，无上游 skill**——上游是 **Compositor App 本身**。App 的破坏性变更发生在**版本发布**里（manifest `supported` 集合收窄、结构体编码形态变化、字段增删），不在 commit 主题里，故扫描**必须逐版本**核对，不能只看最新版 tag。

```bash
# 从逆向基线扫到最新版（首次会克隆一次上游仓库取全部标签）
python3 ~/.workbuddy/skills/comp-builder/scripts/scan_app_updates.py --since v1.4.8

# 已有本地克隆时走离线模式（不联网；HTTPS 被代理拦时改用 SSH 克隆后传 --repo）
python3 ~/.workbuddy/skills/comp-builder/scripts/scan_app_updates.py --offline --repo /path/to/bare克隆

# 机器可读输出（供巡检程序消费）
python3 ~/.workbuddy/skills/comp-builder/scripts/scan_app_updates.py --json
```

- **退出码**：0=全部版本兼容；1=存在不兼容版本（须改 `make_comp.py` 的 manifest 版本与 `references/format-notes.md` 红线）；2=扫描失败（网络/克隆异常）。
- **查什么**：逐版本取官方 `ProjectStore.swift` 的 `current`/`upstreamVersions`/`supported`，还原 App 实际接受的 manifest 版本集合，判定本技能所写版本是否在内；并复核两条红线（`transform.origin/size` 是否仍为 `CGPoint`/`CGSize`、`sampling` 是否仍为 Nearest/Smooth/High quality 三值）。
- **为何必须逐版本**：实证 v1.5.6/v1.5.7 曾把 `supported` 改为 `Set(upstreamVersions=1...14)∪{27,current}`，**显式排除格式版本 15/16**；v1.5.8 起又改回连续区间。只看最新版完全看不出这层机制。
- **扫描结论台账**：`UPSTREAM-MERGE.md` 第五节「App 格式演进链」记录逐版本结果与上次扫描时间。

## 常见问题（FAQ）

**Q：Compositor 报"invalid"打不开我生成的 .comp 怎么办？**
按顺序查三处：① 用 `scripts/scan_app_updates.py` 扫一遍——若上游某版本收窄了 manifest 支持范围，脚本会直接报"被拒"并列出该版本；② 查 `references/format-notes.md` 的红线表，重点是 UUID 全大写、`transform.origin`/`size` 必须是**两元素数组**（写 dict 会 typeMismatch）；③ 兜底——单图走 `open -a Compositor 图片.png`。

**Q：脚本生成的包，App 升级后还能打开吗？**
以 `scan_app_updates.py` 的实际扫描结果为准（不要凭版本号猜）。当前基线：App **v1.8.1**（与上游最新版齐平）；v1.4.8→v1.8.1 共 41 版**全部兼容** manifest v11、三条红线零失效（2026-12-02 实测：本机 v1.8.1 成功打开 make_comp.py 生成的 2 图层 `.comp` 测试包）。**App 升级后须重跑一次扫描**——`supported` 集合的表达形式在 1.5.x 内部变过两次，只看最新版会漏判。

**Q：什么情况下不用这个扫描工具？**
日常 P 图流程完全用不到——它只在「App 升级了」「要发新版本」「生成包报 invalid」这三种时候需要跑。正常出图走 `make_comp.py` 即可。

**Q：扫描要联网吗？**
要（需克隆上游仓库取全部版本标签）。首次约十几秒；已克隆过可用 `--offline --repo <本地克隆路径>` 免联网重扫。

## 质量与合规提示

- 生成的 `.comp` 已按官方 `ProjectStore.swift` 校验规则拼装（manifest v11、`imageFile` 必须 `<UUID>.png`、sRGB、图层自底向上）；若 Compositor 打开报"invalid"，改用 `open -a Compositor 图片.png` 单图兜底
- App 无自动保存云同步；工程存 `.comp` 包（内部就是 manifest.json + images/*.png，可手工扩写：蒙版 `<UUID>.mask.png`、调整层、文字层——字段见 `references/format-notes.md`）
- AI 生成内容用于正式材料前提醒用户甄别版权与真实性
- AI 素材带水印时按「素材水印分叉」处理——选项让用户选，禁止带水印沉默交付

## 参考

- `references/format-notes.md` — .comp 格式字段、混合模式全表、校验规则（源自官方 docs/project-format.md + ProjectStore.swift）
- `scripts/scan_app_updates.py` — App 上游版本兼容性扫描（逐版本核对 manifest 支持范围与红线）
- 官方仓库：https://github.com/robbietilton/Compositor
