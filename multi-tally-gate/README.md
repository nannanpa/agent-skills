# multi-tally-gate（多源提取验产）

多源提取验产：从 docx/pdf/xlsx/txt/md 批量提取 → 归一 → 汇总 → 逐项验产。逐个源文件核对提取条数与汇总条数，对不上就停。

**边界**：只做提取与验产，不生成正文。正文交 `docx-format-guard` / `traceable-answer`。

## 快速开始

```bash
python scripts/extract_all.py --list <输入目录>
python scripts/extract_all.py <输入目录> <中间目录>
python scripts/tally.py <中间目录> --out <汇总表.md>            # 清单式
python scripts/tally.py <中间目录> --out <汇总表.md> --key 学院  # 按字段聚合
python scripts/verify.py <中间目录> <汇总表.md> --out <验产表.md>
python scripts/demo.py   # 冒烟实跑（含 xlsx，正向对齐 + 故意写错的反例）
```
⚠️ 验产只用**清单式**汇总（不传 `--key`）；`--key` 字段聚合表是"字段值 | 条数"，维度不同于验产的"源文件名 | 条目数"，直接喂 `verify.py` 会报 `E_COUNT_MISMATCH`。`verify.py` 第二参数是输入汇总表、`--out` 才是输出验产表。

## 文件

- `SKILL.md`：触发条件、四步流程、硬约束、三件套（异常处理／FAQ／多场景示例）
- `scripts/extract_all.py`：提取与清单（含 SKIP_UNSUPPORTED、幂等）
- `scripts/tally.py`：归一汇总，`--key` 按字段聚合
- `scripts/verify.py`：逐项验产表
- `scripts/demo.py`：冒烟实跑样例（调真验产，含正反两段）
- `实跑回执-2026-12-20.md`：v1.1.1 实跑原始 stdout（`实跑回执-2026-12-02.md` 为 v0.1.0 旧版历史回执）
- `references/格式与依赖.md`：各格式提取方式与依赖

作者：和欣月。发行：经作者全权授权打包发行。

## 发布记录
- v1.1.1（2026-12-20）：修正场景 B/C 示例（补上 tally 汇总步、摆正 verify 的汇总表/验产表参数顺序）；明确 `--key` 字段聚合表不可直接验产，写入硬约束/FAQ/异常表并由 tally.py 主动提醒；实现落盘回退——目标被占用或只读时自动另存 `_验产版_<原名>` 并打印路径，两处均不可写时报 `E_OUT_FALLBACK` 非零退出、不抛裸栈；demo 补真正的反向用例（故意写错汇总须 exit 1，注坏断言可报 FAIL）；补当前版本实跑回执。作者和欣月，经授权发行。
- v1.1.0（2026-12-09）：按首轮评测（15 项均值 4.393）做客观缺陷修订——xlsx 条目加 `[T{sheet}R{row}]` 标记修复验产必误判；新增 `tally.py` 承接 `--key` 聚合与清单式汇总；`--list` 输出 `SKIP_UNSUPPORTED`；输出目录自动排除实现幂等；依赖缺失给 `E_DEP_MISSING` 指引；demo 改调真 `verify.main()` 并纳入 xlsx；description 与文档口径对齐（xls 须先转 xlsx）。作者和欣月，经授权发行。
- v1.0.2（2026-12-03）：脱敏修订。清理可识别项后重新上架，功能与结构不变（key 定位、字数校验、三色标注、逐项验产全通过）。作者和欣月，经授权发行。
- v1.0.0（2026-12-03）：首发。原名 `multi-source-extract-verify`（v0.1.0，2026-12-02 建），2026-12-03 更名 `multi-tally-gate`／中文「多源提取验产」，功能零变化。作者和欣月，经授权发行。

实跑验证见本目录 `实跑回执-2026-12-20.md`（当前 v1.1.1，贴原始输出，符合 R1）；`实跑回执-2026-12-02.md` 为 v0.1.0 旧版历史回执，内文旧脚本名保留不改作演进对照。
