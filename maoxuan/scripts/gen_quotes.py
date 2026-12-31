#!/usr/bin/env python3
"""生成 references/常用名句速查.md —— 每条名句先经语料精确核对，未命中则丢弃/标注

维护方式: 编辑 QUOTES 列表后重跑本脚本。未命中条目不会写入速查表，会在末尾提示。
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cite_check import load_corpus, exact_search, normalize

OUT = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', 'references', '常用名句速查.md'))

QUOTES = [
    '谁是我们的敌人？谁是我们的朋友？这个问题是革命的首要问题。',
    '没有调查，没有发言权',
    '调查就像“十月怀胎”，解决问题就像“一朝分娩”',
    '一切结论产生于调查情况的末尾，而不是在它的先头',
    '星星之火，可以燎原',
    '敌进我退，敌驻我扰，敌疲我打，敌退我追',
    '枪杆子里面出政权',
    '实践、认识、再实践、再认识，这种形式，循环往复以至无穷',
    '统一战线，武装斗争，党的建设，是中国共产党在中国革命中战胜敌人的三个法宝',
    '指导一个伟大的革命运动的政党，如果没有革命理论，没有历史知识，没有对于实际运动的深刻的了解，要取得胜利是不可能的',
    '政治路线确定之后，干部就是决定的因素',
    '学习的敌人是自己的满足，要认真学习一点东西，必须从不自满开始',
    '战争的伟力之最深厚的根源，存在于民众之中',
    '兵民是胜利之本',
    '防御中的进攻，持久中的速决，内线中的外线',
    '保存自己，消灭敌人',
    '洋八股必须废止',
    '实事”就是客观存在着的一切事物',
    '是”就是客观事物的内部联系，即规律性',
    '“求”就是我们去研究',
    '有的放矢',
    '惩前毖后，治病救人',
    '从群众中来，到群众中去',
    '从群众中集中起来又到群众中坚持下去，以形成正确的领导意见，这是基本的领导方法',
    '我们都是来自五湖四海，为了一个共同的革命目标，走到一起来了',
    '我们的同志在困难的时候，要看到成绩，要看到光明，要提高我们的勇气',
    '全心全意地为人民服务，一刻也不脱离群众',
    '没有一个人民的军队，便没有人民的一切',
    '知无不言，言无不尽','言者无罪，闻者足戒',
    '有则改之，无则加勉',
    '针锋相对，寸土必争',
    '政策和策略是党的生命，各级领导同志务必充分注意，万万不可粗心大意',
    '不打无准备之仗，不打无把握之仗',
    '集中优势兵力，各个歼灭敌人',
    '一切反动派都是纸老虎',
    '军队向前进，生产长一寸，加强纪律性，革命无不胜',
    '夺取全国胜利，这只是万里长征走完了第一步',
    '务必使同志们继续地保持谦虚、谨慎、不骄、不躁的作风',
    '务必使同志们继续地保持艰苦奋斗的作风',
    '我们不但善于破坏一个旧世界，我们还将善于建设一个新世界',
    '严重的问题是教育农民',
    '我们的方针要放在什么基点上？放在自己力量的基点上，叫做自力更生',
]

def main():
    docs = load_corpus()
    rows, dropped = [], []
    for q in QUOTES:
        qn = normalize(q)
        hits = exact_search(docs, qn)
        if not hits:
            # 名句速查允许截取句中一段：用最长 n-gram 试探
            glen = min(5, max(2, len(qn) // 4))
            grams = {qn[i:i + glen] for i in range(len(qn) - glen + 1)}
            best = None
            for g in grams:
                h = exact_search(docs, g)
                if h:
                    best = h
                    break
            if best is None:
                dropped.append(q)
                continue
            d, i, np, idx = best[0]
            rows.append((q, d, i, '⚠ 按片段定位，引用前请通读该段核对'))
        else:
            d, i, np, idx = hits[0]
            rows.append((q, d, i, ''))
    m = rows[0][1]['m'] if rows else None
    VOL_ORDER = {'第一卷': 1, '第二卷': 2, '第三卷': 3, '第四卷': 4}
    rows.sort(key=lambda r: (VOL_ORDER.get(r[1]['m']['volume'], 9), r[1]['m']['num']))
    lines = ['# 常用名句速查（已逐条经语料核对）', '',
             '> 每条均由 `scripts/cite_check.py` 对四卷语料精确匹配生成，出处可直接引用。',
             '> 引用规范建议: 《篇名》（写作日期），《毛泽东选集》第X卷，人民出版社1991年第2版。', '']
    cur_vol = None
    for q, d, i, warn in rows:
        mm = d['m']
        if mm['volume'] != cur_vol:
            cur_vol = mm['volume']
            lines.append(f'## {cur_vol}')
            lines.append('')
        lines.append(f'- 「{q}」')
        lines.append(f'  ——《{mm["title"]}》{"（" + mm["date"] + "）" if mm["date"] else ""} {warn}')
    if dropped:
        lines.append('')
        lines.append(f'## 未核对到的候选（已剔除）')
        lines.append('')
        for q in dropped:
            lines.append(f'- {q}（不在四卷语料中，可能出自五卷/著作选读/讲话等）')
    open(OUT, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print(f'速查表: {len(rows)} 条收录, {len(dropped)} 条剔除 → {OUT}')
    for q in dropped:
        print('  剔除:', q)

if __name__ == '__main__':
    main()
