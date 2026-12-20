---
name: multi-tally-gate
description: "逐个源文件核对提取条数与汇总条数，对不上就停。从一堆不同格式的原始文件（docx/pdf/xlsx/txt/md；xls 须先转 xlsx）批量提取文本、归一成统一中间格式、按指定键汇总，并产出逐项验产核对表（源文件→提取条目数→汇总条数，强制对齐、不一致即停）。适用于'从 N 份原始材料提取信息汇总成一份报告/台账，且必须核验不漏加不漏减'的场景。只做提取与验产，不替用户生成 Word 正文——正文生成由用户现有技能（docx-format-guard / traceable-answer）负责。触发词：多文件提取、从docx/pdf提取、提取汇总、批量提取核对、验产核对、条数对不上、漏加漏减、汇总报告核对。"
agent_created: true
version: 1.1.1
author: 和欣月（HopeMySun）
license: MIT
---

# 多源提取验产（multi-tally-gate）

> **边界**：本技能只管「提取 → 归一 → 汇总 → 验产」四步的**前半段与验产表**，不生成正式 Word 正文。
> 生成正文交给 `docx-format-guard`（公文格式）或 `traceable-answer`（溯源应答），不重复造轮子。

## 何时用

- 一批原始文件（docx / pdf / xlsx / txt / md；xls 须先转成 xlsx）要提取内容，汇总成一份台账或报告素材。
- 用户强调"汇总数字与源文件核对一致""不许漏加漏减""每项要有出处"。
- 过去每次都要重写 `extract*.py` + `build_report.py` + `verify.py` 三件套的场景。

## 四步流程

1. **盘点**：列出输入目录下全部支持格式的文件，记录文件名、字节数、格式。`scripts/extract_all.py --list <目录>`；不支持的格式（如 `.xls`）逐行标 `SKIP_UNSUPPORTED <文件名> <原因>`，不会静默跳过。
2. **提取**：逐文件提取文本，docx 用 python-docx（含段落索引）、pdf 用 pypdf、xlsx 用 openpyxl、txt/md 直接读。输出到中间目录，一个源文件一个 `.md`，首行写源文件相对路径，每条带 `[P段落]`/`[T表R行]`/`[页N]`/`[L行]` 标记（xlsx 的 sheet 用 `[T{sheet}R{行}]`）。输出目录即使嵌套在输入目录内也会自动排除，二次运行不会重复吃中间文件。
3. **汇总**：`scripts/tally.py <中间目录> --out <汇总表.md> [--key <字段>]`。不传 `--key` 出清单式 `源文件名 | 条数`，格式与验产解析器一致，可直接喂下一步验产；传 `--key` 按"字段名=值"聚合（键名默认取标记正文里首次命中的字段值，未命中归 `(未标注)`）。
   - ⚠️ **`--key` 按字段聚合的汇总表不能直接交给 `verify.py`**：验产按"源文件名→条目数"逐源核对，字段聚合表的行是"字段值→条数"，喂进去会报 `E_COUNT_MISMATCH` / "未列入汇总"。字段聚合只作展示或上报用；需要验产时用不传 `--key` 的清单式汇总。`tally.py` 传 `--key` 时也会在 stdout 主动打印此提醒。
4. **验产**：`scripts/verify.py <中间目录> <汇总表.md>` 产出验产表，逐源文件对齐"提取条目数 = 汇总条目数"，不一致即报 `E_COUNT_MISMATCH` 并停。

## 硬约束（铁律）

- **先出验产表再交付**：没有验产表的汇总结果不得交付，即使看起来对。
- **逐项可回溯**：中间文件首行必须写源文件名；验产表必须能指回源文件。
- **不写死路径**：输入输出路径全部由参数传入，SKILL.md 与脚本不得写死用户机器路径。
- **原文与改写分开**：提取阶段只忠实提取，不做润色；改写是下游技能的事。
- **异常即停**：任何源文件提取失败，列出失败清单并停，不静默跳过。
- **验产只用清单式汇总**：需要进 `verify.py` 的汇总表必须是不传 `--key` 的"源文件名 | 条数"清单式；`--key` 字段聚合表仅供展示/上报，不可验产。

## 异常处理（三件套之一）

| 情况 | 表现 | 处置 |
|---|---|---|
| 输入目录不存在 | `E_DIR_NOT_FOUND` | 先确认路径；不要用空目录跑出"0 项通过"的假成功 |
| 文件格式不支持 | `--list` 里逐行标 `SKIP_UNSUPPORTED <文件名> <原因>` | 告知用户哪些文件被跳过、为什么；不假装成功 |
| 某文件提取失败 | `E_EXTRACT_FAIL`＋文件名 | 记录失败清单，继续提取其余文件，最后汇总报告并停 |
| 汇总与源文件对不上 | `E_COUNT_MISMATCH` | 列出差异的源文件名与两侧条目数，交用户裁决；若用的是 `--key` 字段聚合表，改回不传 `--key` 的清单式汇总再验 |
| 汇总表被当成验产表传参 | `E_DIR_NOT_FOUND` | `verify.py` 第二个参数是**输入汇总表**、第三个才是 `--out` 输出验产表；照场景示例的三参数写法传 |
| 目标文件被占用/只读 | `E_OUT_FALLBACK` | `safe_write` 先直写，失败自动另存同目录 `_验产版_<原名>` 并打印新路径（退出码仍为成功）；目标与备用路径均不可写时报 `E_OUT_FALLBACK` 非零退出、不抛裸 traceback |
| 依赖缺失 | `E_DEP_MISSING` | 明确告诉用户缺哪个包（`pip install python-docx pypdf openpyxl`），不静默降级 |

## FAQ（三件套之二）

**Q：这个技能会帮我写好 Word 报告吗？**
不会。它只产出"提取的中间文本 + 汇总表 + 验产表"。正文生成交给 `docx-format-guard` 或 `traceable-answer`。

**Q：为什么不让脚本自动生成正文？**
你已有的两个技能各自管正文的一块，本技能再生成正文就是第三套口径，容易冲突。边界分清反而省事。

**Q：pdf 是扫描件怎么办？**
pypdf 只能提文字层。扫描件先走 `pdf-to-md` 技能（含 OCR 路径）转成有文字层的 md，再进本技能。

**Q：xls 老格式（OLE2）能读吗？**
本技能只收 `.xlsx`。`.xls` 先用 `excel-xls-column-enrich` 技能转成 `.xlsx`。

**Q：没有指定汇总键可以跑吗？**
可以。不传 `--key` 时 `tally.py` 做清单式汇总（源文件名 | 条数），验产逐源文件核对，不核逐键。

**Q：`--key` 在哪一步用？怎么聚合？**
在 `tally.py` 汇总步用：`python scripts/tally.py <中间目录> --out <汇总表.md> --key 学院`。它扫描每条带标记的中间正文，按"字段名=值 / 字段名:值 / 字段名：值"取首次命中的值作键（大小写不敏感），未命中的归入 `(未标注)`。注意 `extract_all.py` 不接 `--key`，传了会给提示并继续提取。

**Q：`--key` 汇总完能直接验产吗？**
不能。`--key` 输出的是"字段值 | 条数"，验产 `verify.py` 按"源文件名 | 条目数"逐源核对，维度不同，喂进去必报 `E_COUNT_MISMATCH`/未列入汇总。字段聚合只作展示/上报；要验产就用不传 `--key` 的清单式汇总。这是最常见的断闭环坑。

**Q：文件很多，会跑很久吗？**
先用 `--list` 盘点数量。几十个文件通常几秒；几百个 PDF 可能几分钟，建议分批。

## 多场景示例（三件套之三）

### 场景 A · 多个学院 docx → 汇总台账（2026-09 原型）

```bash
python scripts/extract_all.py --list ./学院材料
python scripts/extract_all.py ./学院材料 ./中间目录
python scripts/tally.py ./中间目录 --out ./汇总表.md
python scripts/verify.py ./中间目录 ./汇总表.md --out ./验产表.md
```

标准汇总表（`tally.py` 无 key，可直接喂 `verify.py`）：
```
# 汇总表

| 源文件名 | 条数 |
|---|---:|
| 学院甲.docx | 3 |
| 学院乙.pdf | 2 |
合计 2 源 / 5 条
```

标准验产表（`verify.py --out`）：
```
# 验产核对表

| 源文件 | 提取条目 | 汇总条目 | 判定 |
|---|---:|---:|---|
| 学院甲.docx | 3 | 3 | 一致 |
| 学院乙.pdf | 2 | 2 | 一致 |
合计源文件 2 个 | 不一致 0 个
```

### 场景 B · 一批 docx/pdf 提取后生成育人案例（2026-08 原型）

```bash
python scripts/extract_all.py ./原始材料 ./中间目录 --formats docx,pdf
python scripts/tally.py ./中间目录 --out ./汇总表.md
python scripts/verify.py ./中间目录 ./汇总表.md --out ./验产表.md
# 正文生成：转 traceable-answer 技能
```

### 场景 C · 两个工作区同名脚本族（2026-11 原型）

```bash
# 2026-11-23 与 2026-11-25 都写了 build_report.py + extract.py + verify.py
# 现在只需：
python scripts/extract_all.py ./_work ./中间目录
python scripts/tally.py ./中间目录 --out ./汇总表.md
python scripts/verify.py ./中间目录 ./汇总表.md --out ./验产表.md
```

### 场景 D · 冒烟实跑（demo）

```bash
python scripts/demo.py
```

在临时目录构造 4 个样例文件（2 个 txt、1 个 md、1 个 xlsx），跑提取→汇总→真验产全流程，PASS 行由 `verify.main()` 的真验产表生成。[步骤5] 是真反例：把第一个源文件的汇总条数 +1，断言 `verify.main()` 返回 1 且不报 PASS；若注坏该断言（改期望为 0）demo 会报 FAIL。原始 stdout 见 `实跑回执-2026-12-20.md`。

## 资源

- `scripts/extract_all.py`：多格式提取与清单（含 `SKIP_UNSUPPORTED`、幂等排除输出目录）
- `scripts/tally.py`：归一汇总，支持 `--key` 按字段聚合
- `scripts/verify.py`：逐项验产表
- `scripts/demo.py`：冒烟实跑样例（调真验产，含正向对齐与故意写错的反例两段）
- `实跑回执-2026-12-20.md`：v1.1.1 实跑原始 stdout（四格式提取/清单汇总/字段聚合/`--key` 提醒/真验产/反向用例/落盘回退）；`实跑回执-2026-12-02.md` 为 v0.1.0 旧版历史回执
- `references/格式与依赖.md`：各格式的提取方式与依赖说明

---

> 本技能由作者和欣月（HopeMySun）产出，经授权打包发行，定名 multi-tally-gate。
