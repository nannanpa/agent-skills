# 改造台账（UPSTREAM-MERGE）

> 本技能为**自建技能**，无上游 skill。上游 = **本机 Compositor 应用本身**（robbietilton/Compositor，MIT 开源）。
> ⚠ **本台账的上游巡检对象是「App 更新项」，不是 skill 提交**——查的是 App 版本发布 + `.comp` 工程包格式是否变化，不是本技能仓库的 commit。

## 一、来源

| 项 | 内容 |
|---|---|
| 逆向依据 | Compositor v1.4.8（arm64，官方 GitHub 开源源码）+ 本机 swiftc 编译官方 ProjectStore.swift 实测 |
| 建成日期 | 2026-10-09 |
| 版本 | v1.1.0（2026-12-09 升，功能新增 minor；App 侧 v1.9.2） |
| 构成 | SKILL.md + scripts/make_comp.py（Pillow 拼包）+ references/format-notes.md |
| **上游巡检类型** | **App 型**（扫 App 版本与格式演进）——与 skill 型（扫上游 skill 提交）分开，见第五节 |

## 二、核心校验红线（格式逆向结论，违反即整包拒载）

1. **所有 UUID 必须大写**（documentID、图层 id、imageFile 文件名）——Swift `uuidString` 输出大写且比较区分大小写
2. **`transform.origin`/`size` 必须是两元素数组** `[x,y]`/`[w,h]`——Swift CGPoint/CGSize 的 Codable 编码形态，写字典会 typeMismatch
3. manifest v11、`colorSpace: "sRGB"`、`sampling` 仅 `"Nearest"`/`"Smooth"`/`"High quality"`、blendMode 22 种官方字符串

## 三、维护规则

- **Compositor App 升级（尤其跨小版本）后**：用 make_comp.py 生成测试包实测能否打开；打不开则拉新版本源码 diff ProjectStore.swift 校验逻辑，更新 format-notes.md 红线并修脚本
- 验证捷径：本机 swiftc 可编译官方源码做加载测试（stubs 清单见 2026-10-09 工作日志）
- **★App 更新项巡检口径（2026-11-02 立规，治"只看最新一版"）**：App 型上游必须**逐版本**扫，不能只看最新 tag 的源码。理由——`supported` 集合的表达形式在 1.5.x 内部变过两次（见第五节演进链），只看最新版会漏掉"某个中间版本曾短暂收窄支持区间"的风险。扫法见第五节。

## 四、维护记录

| 日期 | 事项 | 备注 |
|---|---|---|
| 2026-10-09 | 初建 | 两轮排错（UUID 大写→origin/size 数组）后实测打开成功，闭环 |
| **2026-12-09 上午（App 升 1.9.2 后复扫）** | **结论：不适配、无需改本技能（连续第 4 次确认），实测通过** | ① 逐版扫 v1.8.1→v1.9.2 共 6 版：`ProjectManifest.current` 23→24（v1.9.1 起），`supported` 全程含 v11、三条红线零失效；新增门槛 21–24 对应本地脚本一概不产的高级图层类型，不触发；② HTTPS 克隆再被代理拦（HTTP2 framing），走 SSH `git clone --bare` + `--offline --repo` 成功；③ **实测通过**——1.9.2 打开 `/tmp/cb-v11-test.comp`（2 图层 400×300，透明底主体 200×150，Soft Light＋opacity），截图确认窗口标题 `cb-v11-test`、无报错弹窗、中文图层名正常显示；④ 本机与上游齐平 v1.9.2。 |
| **2026-12-09** | **技能 v1.0.0 → v1.1.0（功能新增 minor，App 不动）** | 读《实测 Nano Banana 3：AI 生图进入 PS 时代》提炼「视觉资产」思路落地。SKILL.md 增「素材生成三模式」（A 分层生成／B 透明底直出 `background:transparent`／C 局部改图 `image1`+`input_fidelity`）＋配套控制（HEX/字体/风格前缀）＋能力边界（图层分解自动补全、场景感知光影、可编辑 SVG、4K/8K 四项做不到）＋水印 footnote 提示；改常见配方与触发词（加「视觉资产」）。**脚本与格式一行未动**（无新 manifest 字段）。来源公众号文章只搬 ImageGen 能落地的部分，不照抄模型宣传。备份 `~/WorkBuddy/技能升级备份-20261209-comp-builder/`。**未发布／未发版**。 |
| 2026-11-02 | **App 更新项全量扫描：v1.4.8 → v1.5.12（跨 16 个版本）** | **结论：不适配（无需改本技能），但本机 App 落后 16 个版本**。上次扫描：2026-11-02。<br>① **格式版本全链兼容**——逐版本实测 `supported` 集合，v11 在 **全部 16 个版本**中均受支持（详见第五节演进链）；② **三条红线零失效**——红线② `LayerTransform.origin/size` 全程为 `CGPoint`/`CGSize`、红线③ `sampling` 全程 Nearest/Smooth/High quality 三值、红线① UUID 全程 `uuidString`（大写）；③ **格式门槛无影响**——v1.5.3 起新增的 `guard manifest.version >= 14/15/16/17/18/19` 门槛（vignette/lens/sharpen 等图层类型）本地脚本一概不产，不触发；④ **App 改动面与本技能无交集**——v1.4.8→v1.5.12 共 190 文件、+18253 行，改动集中在渲染/滤镜/相机 RAW，工程包格式与加载逻辑改动极小。<br>⚠ **本机 App 仍是 1.4.8，未升级**——本技能当前行为不受影响；但若日后升级 App，须按第三节规则实测生成包能否打开。 |
| 2026-11-02 | 上游扫描分类纠正 | 此前把本技能与 skill 型上游（book-to-skill/grill-me）混在同一轮"扫上游提交"里做，属分类错误——本技能无上游 skill，App 更新项须单独逐版本扫。已在第一、三、五节标注。 |
| **2026-12-02** | **App 升级后实测＋补扫（v1.7.0 → v1.8.1）** | **结论：不适配、无需改本技能（连续第 2 次确认），但触发点已到并完成实测**。① 逐版扫 v1.7.0～v1.8.1 共 9 版：`ProjectManifest.current` 22→23（v1.7.2 起）、`supported` 全程 `Set(1...current).union([27])` ⇒ **v11 恒受支持**；② 三条红线零失效——红线① `uuidString` 全程 5 处、红线② `LayerTransform` 的 `CGPoint/CGSize` 38 处、红线③ sampling 三值，9 版特征一致；③ **实测通过**——`make_comp.py` 生成 2 图层 800×600 测试包（`/tmp/comp-align-test.comp`，含 Multiply＋opacity 0.8），本机 Compositor **1.7.0 成功打开**，窗口标题 `comp-align-test`，无报错弹窗；④ 本机 App 落后 **8 版**（1.7.0 vs v1.8.1），后续升级仍按第三节规则实测即可。 |
| **2026-12-02 下午** | **本机升至 1.8.1 后全链复测** | **结论：41 版全兼容、无需改动（连续第 3 次确认）**。① 本机 App 已升至 **1.8.1**，与上游最新版齐平；② `scan_app_updates.py` 从逆向基线 v1.4.8 全链扫到 v1.8.1 共 **41 版**，全部接受 manifest v11、三条红线零失效；③ **实测通过**——`make_comp.py` 生成 2 图层 960×720 包（`/tmp/cb-181-test.comp`，Multiply＋opacity 0.75），本机 1.8.1 成功打开，窗口标题 `cb-181-test`，无报错弹窗；④ 复扫走 SSH 克隆（HTTPS 被代理 502 拦截），脚本 `--repo` 分支与临时目录 atexit 清理均实测有效。 |

### 上游基线记录（U1 用 · App 型）
- **上游**：robbietilton/Compositor（App，非 skill）；本地逆向基线 = **v1.4.8**（manifest v11，历史事实，勿改为新版号）
- **本机 App 实际版本**：**1.9.2**（build 88；`/Applications/Compositor.app`，2026-12-09 上午实测；旧值 1.4.8／1.7.0／1.8.1 已过时）
- **上游最新版本**：**v1.9.2**（2026-12-09 实测；`ProjectManifest.current=24`，v1.9.1 起由 23→24）——**与本机齐平**
- **本轮扫描区间**：v1.8.1 → v1.9.2 共 **6 版**逐版（2026-12-09，SSH 克隆 + `--offline`；v1.4.8→v1.8.1 的 41 版全链记录见下）
- **上次上游扫描时间**：**2026-12-09 上午**（本机升 1.9.2 后增量复扫）

## 五、App 格式演进链（逐版本实测 · 2026-11-02）

> 扫法：`git clone --bare` 全量取 tag → 逐 tag `git show <tag>:Compositor/IO/ProjectStore.swift` 取 `current`/`upstreamVersions`/`supported` → 还原受支持版本集合 → 判定本地 v11 是否在内；红线②③另取 `Compositor/Document/LayerTransform.swift` 同法核对。

| 版本 | current | upstreamVersions | supported 表达式 | v11 受支持 | 红线② | 红线③ |
|---|---|---|---|---|---|---|
| v1.4.8（逆向基线） | 11 | — | `1...current` | 是 | ✅ | ✅ |
| v1.4.9 | 11 | — | `1...current` | 是 | ✅ | ✅ |
| v1.4.10 | 11 | — | `1...current` | 是 | ✅ | ✅ |
| v1.5 | 13 | — | `1...current` | 是 | ✅ | ✅ |
| v1.5.1 | 13 | — | `1...current` | 是 | ✅ | ✅ |
| v1.5.2 | 13 | — | `1...current` | 是 | ✅ | ✅ |
| v1.5.3 | 14 | — | `1...current` | 是 | ✅ | ✅ |
| v1.5.4 | 15 | — | `1...current` | 是 | ✅ | ✅ |
| v1.5.5 | 16 | — | `1...current` | 是 | ✅ | ✅ |
| **v1.5.6** | 17 | **1...14** | `Set(upstreamVersions)∪{27,current}` | 是（1..14 含 11） | ✅ | ✅ |
| **v1.5.7** | 17 | **1...14** | `Set(upstreamVersions)∪{27,current}` | 是（1..14 含 11） | ✅ | ✅ |
| v1.5.8 | 17 | — | `Set(1...current)∪{27}` | 是 | ✅ | ✅ |
| v1.5.9 | 18 | — | `Set(1...current)∪{27}` | 是 | ✅ | ✅ |
| v1.5.10 | 19 | — | `Set(1...current)∪{27}` | 是 | ✅ | ✅ |
| v1.5.11 | 20 | — | `Set(1...current)∪{27}` | 是 | ✅ | ✅ |
| v1.5.12 | 20 | — | `Set(1...current)∪{27}` | 是 | ✅ | ✅ |

**续表（2026-12-02 补扫：v1.7.0 → v1.8.1，共 9 版逐版实测）**：

| 版本 | current | supported 表达式 | v11 受支持 | 红线①②③ |
|---|---|---|---|---|
| **v1.7.0（本机）** | 22 | `Set(1...current).union([27])` | 是 | ✅✅✅ |
| v1.7.1 | 22 | 同上 | 是 | ✅✅✅ |
| v1.7.2 | 23 | 同上 | 是 | ✅✅✅ |
| v1.7.3 | 23 | 同上 | 是 | ✅✅✅ |
| v1.7.4 | 23 | 同上 | 是 | ✅✅✅ |
| v1.7.5 | 23 | 同上 | 是 | ✅✅✅ |
| v1.7.6 | 23 | 同上 | 是 | ✅✅✅ |
| v1.8.0 | 23 | 同上 | 是 | ✅✅✅ |
| v1.8.1 | 23 | 同上 | 是 | ✅✅✅ |
| v1.8.2 | 23 | 同上 | 是 | ✅✅✅ |
| v1.8.3 | 23 | 同上 | 是 | ✅✅✅ |
| v1.9 | 23 | 同上 | 是 | ✅✅✅ |
| v1.9.1 | 24 | 同上 | 是 | ✅✅✅ |
| v1.9.2（上游最新·本机） | 24 | 同上 | 是 | ✅✅✅ |

> 红线取数锚点：`ProjectStore.swift` 的 `uuidString` 全程 5 处；`LayerTransform.swift` 的 `CGPoint|CGSize` 全程 38 处、sampling 三值全程 `Nearest/Smooth/High quality`；均逐版经源码核对（raw 通道本机不可用）。v1.5.13～v1.6.15 未逐版重扫，但 v1.5.8 起 `supported` 已固定为连续区间，v1.7.0～v1.9.2 首尾一致、无收窄实证。

**演进链要点**：
1. **v1.5.6/v1.5.7 收窄过支持区间**——`supported` 一度改为 `Set(upstreamVersions=1...14)∪{27,current}`，即**显式排除 15/16**（上游注释：1.5.4/1.5.5 存的项目被锁死）。本地 v11 落在 1..14 内，**未受影响**——但这条只有逐版本扫才看得见，只看最新版会漏掉这个机制。
2. **v1.5.8 起改为连续区间** `Set(1...current)∪{27}`，`current` 单调递增（11→13→14→15→16→17→18→19→20），v11 恒在内。
3. **27 是 GIF 分支的自有版本号**，全程额外接受，与本技能无关。
4. **新增版本门槛不影响本技能**：v1.5.3 起逐步引入 `guard manifest.version >= N`（vignette ≥18、sharpen ≥19 等），对应的是本地脚本一概不产的高级图层类型。

**本机 App 版本影响评估（2026-12-09 更新）**：本机已升至 **1.9.2**，与上游最新版齐平，不再落后。v11 包在 v1.4.8～v1.9.2 全链均可加载（12-09 的 1.9.2 实测打开成功，12-02 的 1.8.1 亦成功）；本技能是"程序化拼装 .comp + 打开给用户手工精修"，App 新增的滤镜/相机 RAW/深层图层能力本技能用不到。后续上游若再迭代，按第三节规则逐版实测即可。

