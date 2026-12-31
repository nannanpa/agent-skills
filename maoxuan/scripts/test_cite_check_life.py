#!/usr/bin/env python3
"""毛选引用核对工具 · 生活场景压力测试 —— 三观 / 相亲 / 职场晋升 / 朋友坑害

设计思路: 每个场景混入「真出处」与「伪托名言」，检验工具能否见真招拆真招、
见假招报假招。预期结果均已先经 grep 预核，非臆测。
用法: python3 scripts/test_cite_check_life.py
"""
import sys, os, io, contextlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cite_check import load_corpus, check_one, find_title

# (场景, 说明, 输入, 期望)
CASES = [
    # ── 三观 ──
    ('三观', '人生观名句（整句）',                 '我们这个队伍完全是为着解放人民的，是彻底地为人民的利益工作的', 'hit'),
    ('三观', '引司马迁（嵌在毛文里的古语）',       '人固有一死，或重于泰山，或轻于鸿毛',                'hit'),
    ('三观', '生死观半句',                        '为人民利益而死，就比泰山还重',                     'hit'),
    ('三观', '「人是要有一点精神的」（第五卷讲话，不在四卷）', '人是要有一点精神的',                   'miss'),
    # ── 相亲 ──
    ('相亲', '网络伪托第一名句',                  '不以结婚为目的的恋爱都是耍流氓',                   'miss'),
    ('相亲', '流行口号（不在此四卷）',             '妇女能顶半边天',                                  'miss'),
    ('相亲', '另一流行口号（1965年语）',           '时代不同了，男女都一样',                           'miss'),
    ('相亲', '带「就」的流行版调查名言（三处原文）', '没有调查，就没有发言权',                          'hit'),
    # ── 职场晋升 ──
    ('职场', '职场误引第一名（八大开幕词）',       '虚心使人进步，骄傲使人落后',                       'miss'),
    ('职场', '管理学名句（整句）',                 '政策和策略是党的生命，各级领导同志务必充分注意，万万不可粗心大意', 'hit'),
    ('职场', '执行力名句',                        '抓而不紧，等于不抓',                              'hit'),
    ('职场', '统筹方法名句（弹钢琴）',             '党委的同志必须学好“弹钢琴”',                      'hit'),
    ('职场', '民间俗语伪托',                      '会哭的孩子有奶吃',                                'miss'),
    # ── 朋友坑害 ──
    ('坑害', '农夫与蛇寓言（《将革命进行到底》引伊索）', '一个农夫在冬天看见一条蛇冻僵着',              'hit'),
    ('坑害', '对等回击原则（分号版流行措辞，原文为逗号）', '人不犯我，我不犯人；人若犯我，我必犯人',     'hit'),
    ('坑害', '以其人之道还治其人之身',             '以其人之道，还治其人之身',                        'hit'),
    ('坑害', '敌友之问引反语序（每半句都真）',      '谁是我们的朋友？谁是我们的敌人？',                 'warn'),
    ('坑害', '歌词伪托（《我的祖国》非毛选）',      '朋友来了有好酒，若是那豺狼来了，迎接它的有猎枪',    'miss'),
    ('坑害', '口号标准形不在库、同篇真实表述可定位', '自己动手，丰衣足食',                              'hit'),
]

def run_case(docs, inp):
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
        rows.append((tier, desc, want, got, ok))
    w = max(len(r[1]) for r in rows)
    cur = None
    print(f'{"场景":<6}{"用例":<{w}} 期望  实际  结果')
    print('-' * (w + 32))
    for tier, desc, want, got, ok in rows:
        if tier != cur:
            cur = tier
            print(f'—— {tier} ——')
        print(f'  {desc:<{w}} {marks[want]}{want:<5} {marks[got]}{got:<5} {"PASS" if ok else "**FAIL**"}')
    print('-' * (w + 32))
    print(f'共 {len(rows)} 例，通过 {len(rows) - fails}，不符 {fails}')
    sys.exit(0 if fails == 0 else 1)

if __name__ == '__main__':
    main()
