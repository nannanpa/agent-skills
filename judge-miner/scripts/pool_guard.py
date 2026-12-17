#!/usr/bin/env python3
"""池子守卫（兜底）：读 pool.json，逐条断言 file 首层落在扫描范围内。

一级靠 judge.py 的 --only/--exclude/--allow-broad（白名单治根）；本脚本是二级，
断言产物可查——参数忘传就回到原点，产物断言忘不了。

用法：
    python3 pool_guard.py <pool.json> [--root <扫描根>] [--allow-broad]

退出码：
    0  全部通过
    5  越界（不产出提案）
    2  参数或文件错误
"""
import argparse
import json
import re
import sys
from pathlib import Path

SCOPE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}$")   # 时间戳工作区
SCOPE_BAN = {"记忆分册", "rules", ".workbuddy"}
SCOPE_BAN_PAT = re.compile(r"备份|快照|bak|backups?|snapshots?", re.IGNORECASE)


def first_part(path):
    return path.replace("\\", "/").split("/")[0]


def check(item, only_re, allow_broad):
    """返回 (是否越界, 原因)

    注意 kind 差异：判据句/簇/场合 的 file 是**路径**（要查范围）；
    脚本族 的 file 是**族名**（如 extract、dump_docx），不是路径，不查。
    """
    kind = item.get("kind") or ""
    if kind == "脚本族":
        return False, ""
    f = item.get("file") or ""
    if not f:
        return True, "条目缺 file 字段"
    top = first_part(f)
    parts = f.replace("\\", "/").split("/")
    # 逐层检查禁止项（顶层与其下各层）；目录模式只查目录层，不查文件名
    # （文件名含"快照/备份"字样未必是越界目录，按层判定更准）
    for i, p in enumerate(parts):
        if p in SCOPE_BAN:
            return True, f"命中禁止目录名「{p}」"
        is_last = (i == len(parts) - 1)
        if not is_last and SCOPE_BAN_PAT.search(p):
            return True, f"命中禁止目录模式「{p}」"
    if allow_broad:
        return False, ""
    if not only_re.match(top):
        return True, f"首层「{top}」不在扫描白名单内（非时间戳命名工作区）"
    return False, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pool", help="pool.json 路径")
    ap.add_argument("--root", default="", help="扫描根（仅用于留痕，不参与判定）")
    ap.add_argument("--only", default="", help="自定义白名单正则（覆盖默认时间戳）")
    ap.add_argument("--allow-broad", action="store_true", help="允许宽域扫描（与 judge.py 同口径）")
    a = ap.parse_args()

    p = Path(a.pool).expanduser()
    if not p.is_file():
        print(f"[E5] 池子文件不存在：{p}")
        return 2
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"[E5] 池子文件无法解析：{e}")
        return 2

    items = data["items"] if isinstance(data, dict) else data
    if not isinstance(items, list):
        print("[E5] 池子结构异常：既非 list 也无 items 数组")
        return 2

    only_re = re.compile(a.only) if a.only else SCOPE_RE
    bad = []
    for it in items:
        if not isinstance(it, dict):
            continue
        is_violation, why = check(it, only_re, a.allow_broad)
        if is_violation:
            bad.append((it.get("file", ""), why))

    total = len(items)
    if bad:
        print(f"[E5] 越界 {len(bad)} 条，示例：")
        for f, why in bad[:10]:
            print(f"    - {f}（{why}）")
        if len(bad) > 10:
            print(f"    …另有 {len(bad) - 10} 条")
        print("[E5] 不产出提案。先修扫描范围（judge.py --only/--exclude/--allow-broad），再重跑。")
        return 5

    print(f"池子 {total} 条，越界 0 条")
    print(f"（扫描根：{a.root or '(未记录)'}｜白名单：{a.only or '默认时间戳工作区'}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
