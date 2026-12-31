#!/usr/bin/env python3
"""毛选引用核对工具自测 —— 三档样例：常规 / 偏门 / 腹黑

用法: python3 scripts/test_cite_check.py
全部通过退出码 0；任何不符退出码 1。新增用例往 CASES 里加即可。
"""
import sys, os, io, contextlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cite_check import load_corpus, check_one, find_title

# (档位, 说明, 输入, 期望状态 hit/warn/miss/skip; 输入以 @title 开头则走篇名查找)
CASES = [
    ('常规', '整句名句精确核对',              '一切反动派都是纸老虎',                     'hit'),
    ('常规', '半角标点+无引号容错',            '下定决心,不怕牺牲,排除万难,去争取胜利',      'hit'),
    ('常规', '句含注释角标（查询侧未写角标）',  '其政治代表是国家主义派和国民党右派',         'hit'),
    ('常规', '篇名查找',                      '@title 论持久战',                          'hit'),
    ('偏门', '注释区引文（愚公移山注2 引《列子·汤问》）', '太行、王屋二山，方七百里，高万仞',   'hit'),
    ('偏门', '题注引文（非正文）',             '这是毛泽东在中国共产党第七次全国代表大会上的闭幕词', 'hit'),
    ('偏门', '冷门短篇（第88号，全篇最短之一）', '对日寇的最后一战',                        'hit'),
    ('偏门', '省略号节引（中间省略不得拼接）',   '没有调查，……没有发言权',                  'hit'),
    ('腹黑', '常见误植名句（八大开幕词，不在四卷）', '虚心使人进步，骄傲使人落后',             'miss'),
    ('腹黑', '半真半假拼贴句',                 '枪杆子里面出政权。枪杆子里面出黄金',        'miss'),
    ('腹黑', '字序颠倒（每半句都真，顺序是假的）', '可以燎原，星星之火',                     'warn'),
    ('腹黑', '张冠李戴（1919年《民众的大联合》，非毛选）', '天下者我们的天下，国家者我们的国家', 'miss'),
    ('腹黑', '超短引文不足以核对',              '毛',                                     'skip'),
]

def run_case(docs, inp):
    """返回状态字符串"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        if inp.startswith('@title'):
            code = find_title(docs, inp[len('@title '):])
            return 'hit' if code == 0 else 'miss'
        return check_one(docs, inp)

def main():
    docs = load_corpus()
    marks = {'hit': '✓', 'warn': '⚠', 'miss': '✗', 'skip': '—'}
    rows, fails = [], 0
    for tier, desc, inp, want in CASES:
        got = run_case(docs, inp)
        ok = (got == want)
        if not ok:
            fails += 1
        rows.append((tier, desc, inp, want, got, ok))
    w = max(len(r[1]) for r in rows)
    print(f'{"档":<4} {"用例":<{w}} 期望  实际  结果')
    print('-' * (w + 30))
    for tier, desc, inp, want, got, ok in rows:
        print(f'{tier:<4} {desc:<{w}} {marks[want]}{want:<5} {marks[got]}{got:<5} {"PASS" if ok else "**FAIL**"}')
    print('-' * (w + 30))
    print(f'共 {len(rows)} 例，通过 {len(rows) - fails}，不符 {fails}')
    sys.exit(0 if fails == 0 else 1)

if __name__ == '__main__':
    main()
