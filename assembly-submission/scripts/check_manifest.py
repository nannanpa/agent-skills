#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_manifest.py · 三方对账的第三段：目录表编号项 ↔ 根目录下的包/文件夹。

补的是 check_zip.py 不覆盖的一段：check_zip 验"包↔文件夹逐份 MD5"，
但"目录里的编号项在根目录有没有对应包、根目录有没有目录表外的孤儿包"一直靠肉眼。
本脚本把目录表 A 列编号（xlsx 或纯文本）与根目录文件名做集合比对。

用法：
  python3 check_manifest.py <目录表.xlsx 或 .txt> <根目录>
  # .txt：每行一个编号（如 4-7、4-7-1），# 开头为注释
  # .xlsx：读 A 列，跳过空/表头（首个单元格非编号格式的）

判据：目录项集合 D、根目录项集合 R（取文件名里【】内编号，无括号则整名）；
  D-R = 缺件（目录有、根目录无）；R-D = 孤儿（根目录有、目录无）。
退出码：0 全对｜1 有缺件/孤儿｜2 参数或读文件错。
纯标准库；openpyxl 可选（无则 .xlsx 提示改用 .txt 导出 A 列）。
"""
import argparse
import os
import re
import sys
from pathlib import Path

NUM = re.compile(r"^\d+(?:-\d+)+$")


def read_ids(path):
    """从 .txt（每行编号）或 .xlsx（A 列）读编号集合。"""
    p = Path(path).expanduser()
    if not p.exists():
        print(f"[E] 找不到目录表：{p}")
        sys.exit(2)
    if p.suffix.lower() == ".txt":
        out = set()
        for ln in p.read_text(encoding="utf-8").splitlines():
            t = ln.strip().lstrip("\ufeff")
            if not t or t.startswith("#"):
                continue
            out.add(t)
        return out
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        try:
            from openpyxl import load_workbook
        except ImportError:
            print("[E] 读 .xlsx 需 openpyxl；未装时把 A 列编号另存为 .txt（每行一个）再跑。")
            sys.exit(2)
        wb = load_workbook(p, read_only=True, data_only=True)
        ws = wb.active
        out = set()
        for row in ws.iter_rows(min_col=1, max_col=1, values_only=True):
            v = row[0]
            if v is None:
                continue
            t = str(v).strip()
            if NUM.match(t):
                out.add(t)
        wb.close()
        return out
    print(f"[E] 目录表须是 .txt 或 .xlsx：{p}")
    sys.exit(2)


def root_ids(root):
    """根目录文件名 → 编号：优先取【】内，否则取整名（去扩展名）。"""
    p = Path(root).expanduser()
    if not p.is_dir():
        print(f"[E] 不是目录：{p}")
        sys.exit(2)
    out = set()
    for name in os.listdir(p):
        q = p / name
        if not (q.is_dir() or q.is_file()):
            continue
        m = re.search(r"【([^】]+)】", name)
        ident = m.group(1) if m else Path(name).stem
        out.add(ident)
    return out


def main():
    ap = argparse.ArgumentParser(description="三方对账第三段：目录编号项 ↔ 根目录包/文件夹")
    ap.add_argument("manifest", help="目录表（.txt 每行编号 / .xlsx 读 A 列）")
    ap.add_argument("root", help="上报版根目录（内含各子项包与裸文件）")
    args = ap.parse_args()

    d = read_ids(args.manifest)
    r = root_ids(args.root)
    missing = sorted(d - r)   # 目录有、根目录无
    orphan = sorted(r - d)    # 根目录有、目录无
    print(f"目录编号项 {len(d)} 个；根目录项 {len(r)} 个")
    if missing:
        print(f"缺件（目录有、根目录无）{len(missing)} 项：{missing}")
    if orphan:
        print(f"孤儿（根目录有、目录无）{len(orphan)} 项：{orphan}")
    if not missing and not orphan:
        print("[OK] 目录↔根目录 对平，无缺件无孤儿")
        return 0
    print("→ 缺件按'待补'报或回填；孤儿项核是否临时文件/改过号未同步目录。")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as e:
        print(f"[E-UNEXPECTED] 对账没跑完：{type(e).__name__}: {e}")
        sys.exit(1)
