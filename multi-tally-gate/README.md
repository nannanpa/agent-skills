# multi-tally-gate（多源提取验产）

多源提取验产：从 docx/pdf/xlsx/txt/md 批量提取 → 归一 → 汇总 → 逐项验产。逐个源文件核对提取条数与汇总条数，对不上就停。

**边界**：只做提取与验产，不生成正文。正文交 `docx-format-guard` / `traceable-answer`。

## 快速开始

```bash
python scripts/extract_all.py --list <输入目录>
python scripts/extract_all.py <输入目录> <中间目录>
python scripts/verify.py <中间目录> <汇总表.md> --out <验产表.md>
python scripts/demo.py   # 冒烟实跑
```

## 文件

- `SKILL.md`：触发条件、四步流程、硬约束、三件套（异常处理／FAQ／多场景示例）
- `scripts/extract_all.py`：提取与清单
- `scripts/verify.py`：逐项验产表
- `scripts/demo.py`：冒烟实跑样例
- `references/格式与依赖.md`：各格式提取方式与依赖

作者：和欣月。发行：经作者全权授权打包发行。

## 发布记录
- v1.0.2（2026-12-03）：脱敏修订。清理可识别项后重新上架，功能与结构不变（key 定位、字数校验、三色标注、逐项验产全通过）。作者和欣月，经授权发行。
- v1.0.0（2026-12-03）：首发。原名 `multi-source-extract-verify`（v0.1.0，2026-12-02 建），2026-12-03 更名 `multi-tally-gate`／中文「多源提取验产」，功能零变化。作者和欣月，经授权发行。

实跑验证见本目录 `实跑回执-2026-12-02.md`（贴原始输出，符合 R1；回执内原始 stdout 的旧名保留不改）。
