#!/usr/bin/env python3
"""逐项验产：核对每个源文件的提取条目数与汇总条目数是否对齐。"""
import argparse, sys, re
from pathlib import Path

SRC_RE = re.compile(r'^# 源文件：(.+)$')

# 落盘保护：输出路径被占用/只读时的统一兜底（错误码在文档、脚本、回执三处同名）
OUT_FALLBACK_CODE = 'E_OUT_FALLBACK'


def safe_write(path, text):
    """写文本到 path；被占用或只读时另存同目录 _验产版_<原名> 并打印兜底路径。
    返回实际落盘路径；两次都失败则抛 PermissionError（由调用方报明确错误码）。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        p.write_text(text, encoding='utf-8')
        return p
    except (PermissionError, OSError):
        fallback = p.with_name('_验产版_' + p.name)
        try:
            fallback.write_text(text, encoding='utf-8')
            print('%s: 目标文件被占用或只读，已另存：%s' % (OUT_FALLBACK_CODE, fallback))
            return fallback
        except (PermissionError, OSError) as e:
            raise PermissionError('目标与备用路径均不可写（%s）：%s' % (fallback, e))


def load_summary(path):
    """汇总文件支持两种格式：① '源文件名 | 条目数' ② 纯 markdown 列表（按源文件分组）。"""
    counts = {}
    for line in Path(path).read_text(encoding='utf-8', errors='ignore').splitlines():
        # 兼容两种汇总格式：'名称 | 数' 与 markdown 表格 '| 名称 | 数 |'
        m = re.match(r'^\s*\|?\s*(?:[-*]\s*)?(.+?)\s*\|\s*(\d+)\s*\|?\s*$', line)
        if m:
            counts[m.group(1).strip()] = int(m.group(2))
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description='逐项验产（私用版）')
    ap.add_argument('middle', help='中间目录（extract_all.py 产出）')
    ap.add_argument('summary', help='汇总表文件')
    ap.add_argument('--out', help='验产表输出路径（默认打印到 stdout）')
    args = ap.parse_args(argv)

    mid = Path(args.middle)
    if not mid.is_dir():
        print('E_DIR_NOT_FOUND: 中间目录不存在：' + str(mid), file=sys.stderr)
        return 2
    sm = Path(args.summary)
    if not sm.is_file():
        print('E_DIR_NOT_FOUND: 汇总文件不存在：' + str(sm), file=sys.stderr)
        return 2

    try:
        summary = load_summary(sm)
        rows = []
        for f in sorted(mid.glob('*.md')):
            text = f.read_text(encoding='utf-8', errors='ignore').splitlines()
            src = ''
            for line in text[:3]:
                m = SRC_RE.match(line.strip())
                if m:
                    src = m.group(1).strip()
                    break
            # T 后允许 sheet 名（中文/字母/数字/下划线），兼容 docx 表格 [T1R1] 与 xlsx [T{sheet}R{row}]
            n_extract = sum(1 for line in text if re.match(r'^\[(P\d+|T[^\]]+R\d+|页\d+|L\d+)\]', line))
            if not src:
                src = f.stem
            n_sum = summary.get(src)
            rows.append((src, n_extract, n_sum))

        lines = ['# 验产核对表', '', '| 源文件 | 提取条目 | 汇总条目 | 判定 |', '|---|---:|---:|---|']
        bad = []
        for src, ne, ns in rows:
            if ns is None:
                verdict = '未列入汇总'
                bad.append((src, ne, ns))
            elif ne != ns:
                verdict = '不一致'
                bad.append((src, ne, ns))
            else:
                verdict = '一致'
            lines.append('| %s | %d | %s | %s |' % (src, ne, ns if ns is not None else '—', verdict))
        lines += ['', '合计源文件 %d 个 | 不一致 %d 个' % (len(rows), len(bad))]

        report = '\n'.join(lines) + '\n'
        if args.out:
            written = safe_write(args.out, report)
            print('验产表已写入：' + str(written))
        print(report)
        if bad:
            print('E_COUNT_MISMATCH: %d 个源文件未对齐（见上表）' % len(bad), file=sys.stderr)
            return 1
        print('[PASS] 全部对齐，验产通过')
        return 0
    except PermissionError as e:
        # 落盘失败单独报码，不被下方宽泛 except 包装成 E_VERIFY_FAIL 掩盖真实原因
        print('E_OUT_FALLBACK: 验产表目标与备用路径均不可写：%s' % e, file=sys.stderr)
        return 4
    except Exception as e:
        print('E_VERIFY_FAIL: %s: %s' % (type(e).__name__, e), file=sys.stderr)
        return 3


if __name__ == '__main__':
    sys.exit(main())
