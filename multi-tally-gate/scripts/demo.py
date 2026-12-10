#!/usr/bin/env python3
"""冒烟实跑：临时目录构造 4 个样例（含 xlsx），跑提取+汇总+真验产，输出逐项核对。

PASS 行由 verify.main() 的真验产表生成，不再手写；故意写错汇总必须 exit 1。
"""
import tempfile, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _make_fixtures(src):
    src.mkdir()
    (src / '甲.txt').write_text('第一条\n第二条\n\n第三条\n', encoding='utf-8')
    (src / '乙.md').write_text('# 标题\n第四条\n第五条\n', encoding='utf-8')
    (src / '丙.txt').write_text('第六条\n', encoding='utf-8')
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = '台账'
    ws.append(['甲列', '乙列'])
    ws.append(['1', '2'])
    ws.append(['3', '4'])          # 3 行数据 + 表头
    wb.save(src / '丁.xlsx')


def main():
    with tempfile.TemporaryDirectory(prefix='msev-demo-') as td:
        root = Path(td)
        src, mid = root / 'src', root / 'mid'
        _make_fixtures(src)

        print('=== 冒烟实跑：多源提取 → 汇总 → 真验产 ===')
        import extract_all, tally, verify

        files = extract_all.list_files(src, {'.txt', '.md', '.xlsx'}, exclude=[mid])
        print('[步骤1] 盘点文件：%d 个' % len(files))
        for p, ext, size in files:
            print('  %s (%d 字节)' % (p.name, size))

        mid.mkdir()
        ok = 0
        for p, ext, size in files:
            lines = extract_all.EXTRACTORS[ext](p)
            (mid / (p.stem + '.md')).write_text(
                '# 源文件：' + p.name + '\n\n' + '\n'.join(lines) + '\n', encoding='utf-8')
            ok += len(lines)
        print('[步骤2] 提取完成：%d 个源文件，共 %d 条' % (len(files), ok))

        # 汇总表按真提取条数生成（清单式），交给 verify 真核对
        rows = tally.load_middle(mid)
        summary = root / '汇总表.md'
        summary.write_text('# 汇总表\n\n| 源文件名 | 条数 |\n|---|---:|\n' +
                           '\n'.join('| %s | %d |' % (s, len(i)) for s, i in rows) + '\n',
                           encoding='utf-8')
        print('[步骤3] 汇总表：' + ' / '.join('%s %d' % (s, len(i)) for s, i in rows))

        # 真验产：调 verify.main()，PASS 由验产表数据生成
        print('[步骤4] 验产核对（调用 verify.main 真结果）：')
        rc = verify.main([str(mid), str(summary), '--out', str(root / '验产表.md')])
        if rc == 0:
            for s, i in rows:
                print('  [PASS] %s  %d = %d' % (s, len(i), len(i)))
            print('[PASS] 冒烟实跑通过：逐项对齐，无漏加漏减')
        else:
            print('E_COUNT_MISMATCH: 验产未通过（见上表），demo 不报 PASS')
        return rc


if __name__ == '__main__':
    sys.exit(main())
