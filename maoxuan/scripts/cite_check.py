#!/usr/bin/env python3
"""《毛泽东选集》四卷引用核对工具

用法:
  核对引文（可多条，用空格分隔）:
    python3 cite_check.py "全心全意地为人民服务" "星星之火，可以燎原"
  批量核对（每行一条引文）:
    python3 cite_check.py -f quotes.txt
  按篇名查找出处:
    python3 cite_check.py -t 愚公移山
  模糊模式（容忍错字，显示最接近原文）:
    python3 cite_check.py -F "一切反动派都是纸老虎"

说明:
  - 自动容错: 全半角标点、引号变体、空白差异、注释角标（⑴〔1〕等）均不影响匹配
  - 多分句引文会逐句核对，明确指出哪一句对不上（便于发现改写/拼贴）
  - 退出码: 0=全部命中 1=存在未命中 2=用法错误
"""
import json, os, re, sys, difflib, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.normpath(os.path.join(HERE, '..', 'references'))
META = os.path.join(HERE, 'corpus_meta.json')

# 归一化映射：各类标点/变体 → 统一形式或删除
_STRIP = re.compile(r'[\s　]+|[⑴-⒇]|[〔\[]\d+〔\]]|[〔\[]\d+\]〔\]]|[〔\[]\d+\]')
def normalize(s):
    s = s.strip()
    s = re.sub(r'〔\d+〕|\[\d+\]', '', s)      # 注释号
    s = re.sub(r'[⑴-⒇①-⑳]', '', s)          # 圈码角标
    s = re.sub(r'\s+', '', s)                   # 所有空白
    s = s.replace('——', '-')                    # 双字破折号先归一
    table = str.maketrans({
        '“': '"', '”': '"', '„': '"', '′': "'",
        '‘': "'", '’': "'", '《': '', '》': '',
        '，': ',', '。': '.', '、': ',', '：': ':', '；': ';',
        '？': '?', '！': '!', '（': '(', '）': ')',
        '—': '-', '–': '-', '～': '~',
        '·': '', '．': '.',
    })
    return s.translate(table)

def split_clauses(q):
    """分句切分：句读、顿逗 + 省略号（省略号表示节引，两侧不得拼接）。
    整句精确匹配优先尝试，失败后 comma 级切分用于防拼贴的顺序校验。"""
    return [c for c in re.split(r'[，。；、!?！？]|…+|⋯+|\.{3,}', q) if len(normalize(c)) >= 2]

def order_in_doc(docs, segs):
    """检查是否有一篇文献包含全部分句且按原顺序出现。成功返回 (doc,)"""
    for d in docs:
        pos = []
        for s in segs:
            best = None
            for (_d, i, _np, idx) in exact_search([d], normalize(s)):
                if best is None or (i, idx) < best:
                    best = (i, idx)
            if best is None:
                pos = None
                break
            pos.append(best)
        if pos and all(a < b for a, b in zip(pos, pos[1:])):
            return d
    return None

def load_corpus():
    try:
        meta = json.load(open(META, encoding='utf-8'))
    except OSError:
        sys.exit('✗ 篇目元数据缺失: scripts/corpus_meta.json（请重新安装本技能，确保 scripts/ 目录完整）')
    docs = []
    for m in meta:
        p = os.path.join(REF, m['path'])
        try:
            raw = open(p, encoding='utf-8').read()
        except OSError:
            sys.exit(f'✗ 语料文件缺失: references/{m["path"]}（语料不完整，请从原始包重新安装）')
        paras = [x for x in raw.splitlines() if x.strip()]
        docs.append({'m': m, 'paras': paras,
                     'norm_paras': [normalize(x) for x in paras]})
    return docs

def clip(orig, width=60):
    orig = orig.strip()
    if len(orig) <= width:
        return orig
    return orig[:width] + '……'

def exact_search(docs, qn):
    hits = []
    for d in docs:
        for i, np in enumerate(d['norm_paras']):
            idx = np.find(qn)
            if idx >= 0:
                hits.append((d, i, np, idx))
    return hits

def fuzzy_best(docs, qn, min_ratio=0.55):
    """n-gram 候选定位 + 等长滑窗对齐打分，返回 [(ratio, doc, para_idx)]"""
    glen = min(5, max(2, len(qn) // 4))
    grams = {qn[i:i + glen] for i in range(len(qn) - glen + 1)} or {qn}
    scored = []
    L = len(qn)
    for d in docs:
        for i, np in enumerate(d['norm_paras']):
            if len(np) < 4:
                continue
            hit = -1
            for g in grams:
                p = np.find(g)
                if p >= 0:
                    hit = p
                    break
            if hit < 0:
                continue
            # 在命中点附近按查询等长滑窗，取最优比对
            lo = max(0, hit - L - 10)
            hi = min(len(np) - 2, hit + L + 10)
            best_r, best_seg = 0.0, ''
            for s in range(lo, hi):
                seg = np[s:s + L]
                if len(seg) < L // 2:
                    break
                r = difflib.SequenceMatcher(None, qn, seg).ratio()
                if r > best_r:
                    best_r, best_seg = r, seg
                if best_r > 0.95:
                    break
            if best_r >= min_ratio:
                scored.append((best_r, d, i))
    scored.sort(key=lambda x: -x[0])
    # 同一篇去重
    out, seen = [], set()
    for r, d, i in scored:
        if d['m']['num'] in seen:
            continue
        seen.add(d['m']['num'])
        out.append((r, d, i))
        if len(out) >= 3:
            break
    return out

def show_hit(d, i, prefix=''):
    m = d['m']
    print(f"  {prefix}《{m['title']}》〔{m['volume']}〕{('，' + m['date']) if m['date'] else ''}")
    print(f"    文件: references/{m['path']}")
    print(f"    原文: {clip(d['paras'][i])}")

def check_one(docs, q, fuzzy=False):
    """返回 'hit'（精确命中）/ 'warn'（分句命中但疑拼贴）/ 'miss' / 'skip'"""
    qn = normalize(q)
    if len(qn) < 2:
        print(f'✗ 引文过短，跳过: {q!r}')
        return 'skip'
    has_ellipsis = bool(re.search(r'…|⋯|\.{3}', q))
    hits = [] if has_ellipsis else exact_search(docs, qn)
    if hits:
        print(f'✓ 命中 {len(hits)} 处（整句精确匹配）')
        for d, i, np, idx in hits[:6]:
            show_hit(d, i)
        if len(hits) > 6:
            print(f'  ……另有 {len(hits) - 6} 处')
        return 'hit'
    # 分句/分段核对
    clauses = split_clauses(q)
    if len(clauses) > 1:
        print('○ 整句未精确命中，逐分句核对:')
        all_hit = True
        for c in clauses:
            cn = normalize(c)
            ch = exact_search(docs, cn)
            if ch:
                print(f'  ✓ {c}')
                for d, i, np, idx in ch[:2]:
                    show_hit(d, i, prefix='      ')
            else:
                all_hit = False
                print(f'  ✗ 分句未命中: {c}')
                if fuzzy:
                    show_fuzzy(docs, cn, indent='      ')
        if all_hit:
            d = order_in_doc(docs, clauses)
            if d:
                m = d['m']
                print(f'✓ 各分句在同一篇中按原顺序出现：《{m["title"]}》〔{m["volume"]}〕')
                return 'hit'
            print('⚠ 各分句均有出处，但未在同一篇中按原顺序出现——疑似拼贴或语序改动，引用前务必人工核对原篇')
            return 'warn'
        return 'miss'
    print('✗ 未命中')
    if fuzzy:
        show_fuzzy(docs, qn, indent='  ')
    return 'miss'

def show_fuzzy(docs, qn, indent=''):
    fb = fuzzy_best(docs, qn)
    if not fb:
        print(f'{indent}（模糊模式也未找到相近原文——该引文可能来自其他文献或系转述）')
        return
    print(f'{indent}最接近的原文（模糊匹配）:')
    for r, d, i in fb:
        m = d['m']
        print(f"{indent}  [{r:.0%}] 《{m['title']}》〔{m['volume']}〕")
        print(f"{indent}    原文: {clip(d['paras'][i], 80)}")

def find_title(docs, key):
    keyn = normalize(key)
    found = 0
    for d in docs:
        m = d['m']
        if keyn in normalize(m['title']) or key in m['title']:
            found += 1
            print(f"《{m['title']}》〔{m['volume']}〕{('，' + m['date']) if m['date'] else ''}")
            print(f"  文件: references/{m['path']}")
    if not found:
        print('未找到该篇名')
        return 1
    return 0

def main():
    ap = argparse.ArgumentParser(description='毛选四卷引用核对')
    ap.add_argument('quotes', nargs='*', help='待核对引文（空格分隔多条）')
    ap.add_argument('-f', '--file', help='批量模式: 每行一条引文')
    ap.add_argument('-t', '--title', help='按篇名查找')
    ap.add_argument('-F', '--fuzzy', action='store_true', help='未命中时启用模糊匹配提示')
    args = ap.parse_args()

    quotes = list(args.quotes)
    if args.file:
        try:
            quotes += [ln.strip() for ln in open(args.file, encoding='utf-8')
                       if ln.strip() and not ln.startswith('#')]
        except OSError:
            print(f'✗ 找不到或无法读取引文文件: {args.file}')
            print('  请检查路径是否正确；批量文件要求 UTF-8 编码，每行一条引文，# 开头行视为注释。')
            sys.exit(2)
    if args.title:
        sys.exit(find_title(load_corpus(), args.title))
    if not quotes:
        ap.print_help()
        sys.exit(2)

    docs = load_corpus()
    print(f'语料: 《毛泽东选集》四卷 159 篇（1991年第二版）\n')
    all_ok = True
    for q in quotes:
        print(f'【核对】{q}')
        status = check_one(docs, q, fuzzy=args.fuzzy)
        all_ok = all_ok and status == 'hit'
        print()
    sys.exit(0 if all_ok else 1)

if __name__ == '__main__':
    main()
