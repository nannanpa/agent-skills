---
name: multi-tally-gate
description: "逐个源文件核对提取条数与汇总条数，对不上就停。从一堆不同格式的原始文件（docx/pdf/xls/xlsx/txt/md）批量提取文本、归一成统一中间格式、按指定键汇总，并产出逐项验产核对表（源文件→提取条目数→汇总条数，强制对齐、不一致即停）。适用于'从 N 份原始材料提取信息汇总成一份报告/台账，且必须核验不漏加不漏减'的场景。只做提取与验产，不替用户生成 Word 正文——正文生成由用户现有技能（docx-format-guard / traceable-answer）负责。触发词：多文件提取、从docx/pdf提取、提取汇总、批量提取核对、验产核对、条数对不上、漏加漏减、汇总报告核对。"
agent_created: true
version: "1.0.2"
author: 和欣月
---

# 多源提取验产（multi-tally-gate）

> **边界**：本技能只管「提取 → 归一 → 汇总 → 验产」四步的**前半段与验产表**，不生成正式 Word 正文。
> 生成正文交给 `docx-format-guard`（公文格式）或 `traceable-answer`（溯源应答），不重复造轮子。

## 何时用

- 一批原始文件（docx / pdf / xls / xlsx / txt / md）要提取内容，汇总成一份台账或报告素材。
- 用户强调"汇总数字与源文件核对一致""不许漏加漏减""每项要有出处"。
- 过去每次都要重写 `extract*.py` + `build_report.py` + `verify.py` 三件套的场景。

## 四步流程

1. **盘点**：列出输入目录下全部支持格式的文件，记录文件名、字节数、格式。`scripts/extract_all.py --list <目录>`。
2. **提取**：逐文件提取文本，docx 用 python-docx（含段落索引）、pdf 用 pypdf、xls/xlsx 用 openpyxl、txt/md 直接读。输出到中间目录，一个源文件一个 `.md`，首行写源文件相对路径。
3. **汇总**：按用户指定的键（可选）把中间条目合并成一张表；无键时只做清单式汇总。
4. **验产**：`scripts/verify.py <中间目录> <汇总文件>` 产出验产表，逐源文件对齐"提取条目数 = 汇总条目数"，不一致即报差异项并停。

## 硬约束（铁律）

- **先出验产表再交付**：没有验产表的汇总结果不得交付，即使看起来对。
- **逐项可回溯**：中间文件首行必须写源文件名；验产表必须能指回源文件。
- **不写死路径**：输入输出路径全部由参数传入，SKILL.md 与脚本不得写死用户机器路径。
- **原文与改写分开**：提取阶段只忠实提取，不做润色；改写是下游技能的事。
- **异常即停**：任何源文件提取失败，列出失败清单并停，不静默跳过。

## 异常处理（三件套之一）

| 情况 | 表现 | 处置 |
|---|---|---|
| 输入目录不存在 | `E_DIR_NOT_FOUND` | 先确认路径；不要用空目录跑出"0 项通过"的假成功 |
| 文件格式不支持 | 清单里标 `SKIP_UNSUPPORTED` | 告知用户哪些文件被跳过、为什么；不假装成功 |
| 某文件提取失败 | `E_EXTRACT_FAIL`＋文件名 | 记录失败清单，继续提取其余文件，最后汇总报告并停 |
| 汇总与源文件对不上 | `E_COUNT_MISMATCH` | 列出差异的源文件名与两侧条目数，交用户裁决 |
| 目标文件被占用 | `PermissionError` | 先存临时文件再 copy，失败另存 `_验产版` |
| 依赖缺失 | `ImportError` | 明确告诉用户缺哪个包（`pip install python-docx pypdf openpyxl`），不静默降级 |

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
可以。不传 `--key` 时做清单式汇总，验产只核总数，不核逐键。

**Q：文件很多，会跑很久吗？**
先用 `--list` 盘点数量。几十个文件通常几秒；几百个 PDF 可能几分钟，建议分批。

## 多场景示例（三件套之三）

### 场景 A · 多个学院 docx → 汇总台账（2026-09 原型）

```bash
python scripts/extract_all.py --list ./学院材料
python scripts/extract_all.py ./学院材料 ./中间目录
python scripts/verify.py ./中间目录 ./汇总表.md
```

### 场景 B · 一批 docx/pdf 提取后生成育人案例（2026-08 原型）

```bash
python scripts/extract_all.py ./原始材料 ./中间目录 --formats docx,pdf
python scripts/verify.py ./中间目录 ./验产表.md
# 正文生成：转 traceable-answer 技能
```

### 场景 C · 两个工作区同名脚本族（2026-11 原型）

```bash
# 2026-11-23 与 2026-11-25 都写了 build_report.py + extract.py + verify.py
# 现在只需：
python scripts/extract_all.py ./_work ./中间目录
python scripts/verify.py ./中间目录 ./验产表.md
```

### 场景 D · 冒烟实跑（demo）

```bash
python scripts/demo.py
```

在临时目录构造 3 个样例文件（2 个 txt、1 个 md），跑提取+验产，输出逐项核对结果。

## 资源

- `scripts/extract_all.py`：多格式提取与清单
- `scripts/verify.py`：逐项验产表
- `scripts/demo.py`：冒烟实跑样例
- `references/格式与依赖.md`：各格式的提取方式与依赖说明
