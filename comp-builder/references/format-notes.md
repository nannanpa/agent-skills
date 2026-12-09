# .comp 工程包格式速查（官方 ProjectStore.swift 实测口径）

来源：`docs/project-format.md` + `Compositor/IO/ProjectStore.swift`（逆向基线 v1.4.8，manifest version **11**；2026-12-09 已逐版复核至 v1.9.2，格式口径未变）。

> **版本兼容现状（2026-12-09 逐版本实测）**：本机 App **v1.9.2**（build 88），与上游最新版齐平；v1.4.8 → v1.9.2 全链**全部接受 manifest v11**，本页三条红线零失效（`ProjectManifest.current` 23→24 于 v1.9.1，`supported` 仍为 `Set(1...current).union([27])`）。逐版本数据见 `UPSTREAM-MERGE.md` 第五节；复扫命令 `python3 ../scripts/scan_app_updates.py --since v1.8.1`（HTTPS 被代理拦时用 SSH 克隆 + `--offline --repo`）。
>
> ⚠ **别只看最新版 tag**——v1.5.6/v1.5.7 曾把 `supported` 改为 `Set(upstreamVersions=1...14)∪{27,current}`（**显式排除 15/16**），v1.5.8 起才改回连续区间 `Set(1...current)∪{27}`。

## 包结构

```
工程.comp/
├── manifest.json
└── images/
    ├── <UUID>.png          每个图层一张（8-bit，含 alpha）
    └── <UUID>.mask.png     蒙版（8-bit 灰度、无 alpha；白显黑隐；文件名必须是 <图层UUID>.mask.png）
```

## manifest.json 顶层字段

| 字段 | 类型 | 说明 |
|---|---|---|
| format | string | 固定 `"com.compositor.project"` |
| version | int | 11（1–11 均可读；新写用 11。注：上游 v1.5+ 的 `current` 已升到 20，但**向下兼容仍收 v11**，故维持写 11 不变） |
| colorSpace | string | 固定 `"sRGB"`（其他值整包拒载） |
| resolution | double? | 像素/英寸，1–9600，缺省 72 |
| documentID | UUID | 工程 ID |
| width / height | int | 画布尺寸，1–30000 |
| activeLayerID | UUID? | 当前选中图层（必须存在于 layers） |
| layers | array | **自底向上**排列（渲染先画数组前面的） |
| guides | array? | 对齐参考线 `{id, axis: "horizontal"|"vertical", position}` |

## 图层记录（LayerRecord）

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | **imageFile 必须等于 `<id>.png`**（强校验） |
| name | string | 非空 |
| isVisible | bool | |
| transform | object | `{origin:[x,y], size:[w,h], rotation, flipX, flipY, sampling}`；**origin/size 是两元素数组**（Swift CGPoint/CGSize 的 Codable 编码即数组，写成 {x:..,y:..} 字典会报 typeMismatch 拒载）；尺寸 1–300000，rotation 顺时针角度；**sampling 取值只有 `"Nearest"` / `"Smooth"` / `"High quality"`（注意大小写和空格）** |
| imageFile | string? | `"<id>.png"`；空图层/成组/调整层无 |
| parentID / isGroup | UUID? / bool? | 文件夹（v2+）；文件夹无图、blendMode 必须 Normal（v8 起可带自身 opacity） |
| opacity | double? | 0–1（v3+） |
| blendMode | string? | 见下表（v3+） |
| maskFile / maskEnabled | string? / bool? | 蒙版（v4+；文件夹蒙版 v6+）；enabled 缺省 true |
| maskSourceID | UUID? | 剪贴蒙版（v5+）：指向下层某图层的 UUID，alpha 相乘 |
| adjustment | object? | 调整层（v7+）：无 imageFile；kind ∈ Hue/Saturation、Levels、Curves、Exposure、Gradient Map、Grain、Invert、Black & White、Color Balance（v9 加 Gaussian Blur、Motion Blur、Add Noise） |
| text | object? | 文字元数据（PNG 仍是显示兜底） |

**关于 `transform.size`：这是显示尺寸，不是像素重采样。** `size` 只告诉 App 以多大矩形绘制这张 PNG，PNG 本身一个像素都不改。所以 `make_comp.py` 遇到上层图比画布大时，写进 `size` 的是等比缩小后的值，图片文件仍是原尺寸；在 App 里拖动图层控制点放大缩小，动的也是 `size`，不会损伤画质。要真改像素（缩放后重采样），得先图像处理工具处理原图再拼包。

## 混合模式全表（24 种，字符串必须逐字一致）

Normal · Darken · Multiply · Color Burn · Linear Burn · Lighten · Screen · Color Dodge · Linear Dodge (Add) · Overlay · Soft Light · Hard Light · Vivid Light · Linear Light · Pin Light · Hard Mix · Difference · Exclusion · Subtract · Divide · Hue · Saturation · Color · Luminosity

（注意 `Linear Dodge (Add)` 带括号和空格——这是唯一带括号的写法）

## 校验红线（违反即整包拒载）

0. **所有 UUID 必须大写**（documentID、图层 id、activeLayerID、imageFile/maskFile 文件名）：官方校验是 `layer.imageFile == "\(layer.id.uuidString).png"`，Swift `uuidString` 输出大写且字符串比较区分大小写——小写 UUID 解码后对不上，报 "not a valid Compositor project"。
1. colorSpace ≠ "sRGB" → 拒载
2. `imageFile` ≠ `<UUID>.png` → 拒载；`maskFile` ≠ `<UUID>.mask.png` → 拒载
3. 蒙版必须是 8-bit 灰度无 alpha
4. 单边 ≤ 30000 px；全部图层像素总量 ≤ 100 MP；蒙版另计 100 MP
5. manifest ≤ 4 MiB；单张图 ≤ 512 MiB
6. parentID 循环/缺失、64 层以上嵌套 → 拒载
7. 低 version 文件里出现高版本字段 → 拒载（比如 version 3 里放 maskFile）
8. QuickLook/Preview.jpg 是空格预览用的，加载时忽略（可不写）

## 常用快捷键（提取自 KeyboardShortcuts.swift，⇧⌥⌘W 导出与官方发布说明一致）

⌘Z/⇧⌘Z 撤销重做 · ⌘N 新建 · ⌘O 打开 · ⌘S/⇧⌘S 保存/另存 · **⇧⌥⌘W Export As** · ⇧⌘E 导出 PNG · ⌥⌘S 导出 JPEG · ⌘0 适屏 · ⌘1 实际像素 · ⌘T 变换 · ⌘J 复制图层 · ⌘E 合并图层 · ⌘G 成组 · ⌥⌘G 剪贴蒙版 · ⇧⌘N 新空白层 · ⌘] / ⌘[ 层上移/下移 · ⌘A 全选 · ⌘D 取消选择 · ⇧⌘C 合并拷贝
工具：V 移动 · B 画笔 · E 橡皮 · J 斑点修复 · S 仿制图章 · L 套索 · M 选框 · W 魔棒 · R 模糊/涂抹/液化 · C 裁剪 · T 文字 · I 吸管 · H 抓手 · Z 缩放 · 空格拖拽 平移；方向键微移 1px，加 ⇧ 移 10px
