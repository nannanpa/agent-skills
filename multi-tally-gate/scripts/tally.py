#!/usr/bin/env python3
"""汇总：把 extract_all.py 的中间 md 归一成汇总表，可按 key 聚合。

用法：
  python tally.py <中间目录> --out <汇总表.md>            # 清单式：源文件名 | 条数
  python tally.py <中间目录> --out <汇总表.md> --key <字段>  # 按字段聚合：字段值 | 条数

输出格式与 verify.py 的 load_summary 兼容（'<名称> | <整数>' 每行一条），
因此无 key 的汇总表可直接交给 verify.py 逐项验产。
"""
import argparse, sys, re
from pathlib import Path

SRC_RE = re.compile(r'^# 源文件：(.+)$')
MARK_RE = re.compile(r'^\[(?:P\d+|T[^\]]+R\d+|页\d+|L\d+)\]\s*(.*)$')


def load_middle(mid):
    """返回 [(源文件名, [(标记后正文), ...]), ...]，一个中间文件一条。"""
    rows = []
    for f in sorted(mid.glob('*.md')):
        text = f.read_text(encoding='utf-8', errors='ignore').splitlines()
        src = f.stem
        for line in text[:3]:
            m = SRC_RE.match(line.strip())
            if m:
                src = m.group(1).strip()
                break
        items = []
        for line in text:
            m = MARK_RE.match(line)
            if m:
                items.append(m.group(1))
        rows.append((src, items))
    return rows


def aggregate_key(rows, key):
    """按 key 聚合：解析 '字段名=值' / '字段名：值' / '字段名:值'，命中才计数。

    键名规则：字段名大小写不敏感；值取标记正文首次匹配的字段值并 strip；
    未命中该字段的条目归入「(未标注)」。嵌套字段用点号路径（如 a.b），默认取顶层。
    """
    pat = re.compile(r'(?<!\w)%s\s*[=:：]\s*([^|；;]+)' % re.escape(key), re.I)
    buckets = {}
    for src, items in rows:
        for body in items:
            m = pat.search(body)
            val = m.group(1).strip() if m else '(未标注)'
            buckets[val] = buckets.get(val, 0) + 1
    return buckets


def main():
    ap = argparse.ArgumentParser(description='汇总归一（私用版）')
    ap.add_argument('middle', help='中间目录（extract_all.py 产出）')
    ap.add_argument('--out', required=True, help='汇总表输出路径')
    ap.add_argument('--key', help='聚合字段；不传则输出清单式「源文件名 | 条数」')
    args = ap.parse_args()

    mid = Path(args.middle)
    if not mid.is_dir():
        print('E_DIR_NOT_FOUND: 中间目录不存在：' + str(mid), file=sys.stderr)
        return 2
    rows = load_middle(mid)
    if not rows:
        print('E_NO_MIDDLE: 中间目录无 .md 文件：' + str(mid), file=sys.stderr)
        return 3

    lines = ['# 汇总表', '']
    if args.key:
        buckets = aggregate_key(rows, args.key)
        lines.append('| %s | 条数 |' % args.key)
        lines.append('|---|---:|')
        for k in sorted(buckets):
            lines.append('| %s | %d |' % (k, buckets[k]))
        lines += ['', '合计 %d 键 / %d 条' % (len(buckets), sum(buckets.values()))]
    else:
        lines.append('| 源文件名 | 条数 |')
        lines.append('|---|---:|')
        for src, items in rows:
            lines.append('| %s | %d |' % (src, len(items)))
        lines += ['', '合计 %d 源 / %d 条' % (len(rows), sum(len(i) for _, i in rows))]

    report = '\n'.join(lines) + '\n'
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding='utf-8')
    print('汇总表已写入：' + str(out))
    print(report)
    return 0


if __name__ == '__main__':
    sys.exit(main())
