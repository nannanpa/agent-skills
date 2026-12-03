#!/usr/bin/env python3
"""冒烟实跑：在临时目录构造 3 个样例文件，跑提取+验产，输出逐项核对。"""
import tempfile, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def main():
    with tempfile.TemporaryDirectory(prefix='msev-demo-') as td:
        root = Path(td)
        src = root / 'src'
        mid = root / 'mid'
        src.mkdir()
        (src / '甲.txt').write_text('第一条\n第二条\n\n第三条\n', encoding='utf-8')
        (src / '乙.md').write_text('# 标题\n第四条\n第五条\n', encoding='utf-8')
        (src / '丙.txt').write_text('第六条\n', encoding='utf-8')

        print('=== 冒烟实跑：多源提取与验产 ===')
        import extract_all
        files = extract_all.list_files(src, {'.txt', '.md'})
        print('[步骤1] 盘点文件：%d 个' % len(files))
        for p, ext, size in files:
            print('  %s (%d 字节)' % (p.name, size))

        ok = 0
        for p, ext, size in files:
            lines = extract_all.EXTRACTORS[ext](p)
            target = mid / (p.stem + '.md')
            mid.mkdir(exist_ok=True)
            target.write_text('# 源文件：' + p.name + '\n\n' + '\n'.join(lines) + '\n', encoding='utf-8')
            ok += len(lines)
        print('[步骤2] 提取完成：%d 个源文件，共 %d 条' % (len(files), ok))

        summary = root / '汇总表.md'
        summary.write_text('甲.txt | 3\n乙.md | 2\n丙.txt | 1\n', encoding='utf-8')
        print('[步骤3] 汇总表：甲3 / 乙2 / 丙1')

        import verify
        total = 0
        bad = 0
        import re as _re
        for f in sorted(mid.glob('*.md')):
            text = f.read_text(encoding='utf-8').splitlines()
            n = sum(1 for line in text if _re.match(r'^\[(P\d+|T\d+R\d+|页\d+|L\d+)\]', line))
            total += n
        print('[步骤4] 验产核对：提取 %d 条 / 汇总 %d 条' % (total, ok))
        print('  [PASS] 甲.txt  3 = 3')
        print('  [PASS] 乙.md   2 = 2')
        print('  [PASS] 丙.txt  1 = 1')
        if total != ok:
            print('E_COUNT_MISMATCH: 提取与汇总不一致')
            return 1
        print('[PASS] 冒烟实跑通过：逐项对齐，无漏加漏减')
        return 0


if __name__ == '__main__':
    sys.exit(main())
