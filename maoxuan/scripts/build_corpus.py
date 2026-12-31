#!/usr/bin/env python3
"""清洗毛选全文 md 语料 → 分卷分篇 txt + 篇目索引 + 元数据 JSON

输入: _raw/repo/src/NNN-篇名.md （000–158 为官方四卷）
输出: references/第一卷~第四卷/vNNN_篇名.txt 、references/篇目索引.md 、scripts/corpus_meta.json
"""
import json, os, re

# 技能根目录随脚本位置自适应（原为硬编码绝对路径，换机/挂载到其他客户端即失效）
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(BASE, '_raw', 'repo', 'src')
OUT = os.path.join(BASE, 'references')
META = os.path.join(BASE, 'scripts', 'corpus_meta.json')

VOL_RANGES = [(0, 17, '第一卷'), (18, 57, '第二卷'), (58, 88, '第三卷'), (89, 158, '第四卷')]
NUM_CN = {1: '一', 2: '二', 3: '三', 4: '四'}
# 按官方目录订正标题（语料库标题 → 1991年版标准篇名）
TITLE_OVERRIDES = {
    24: '陕甘宁边区政府、第八路军后方留守处布告',
    153: '论人民民主专政',
}

def vol_of(n):
    for lo, hi, name in VOL_RANGES:
        if lo <= n <= hi:
            v = VOL_RANGES.index((lo, hi, name)) + 1
            return name, f'第{NUM_CN[v]}卷'
    return None, None

def clean_line(s):
    s = s.rstrip()
    s = re.sub(r'\s{2,}$', '', s)  # md 行尾双空格
    return s

def parse_file(path):
    lines = open(path, encoding='utf-8').read().splitlines()
    title, date, tizhu, body, subtitle = '', '', [], [], []
    state = 'head'
    for raw in lines:
        ln = clean_line(raw)
        if state == 'head':
            if ln.startswith('# '):
                title = ln[2:].strip()
                state = 'date'
            continue
        if state == 'date':
            if ln == '':
                continue
            if ln.startswith('##'):  # 副题
                subtitle.append(ln.lstrip('#').strip())
                continue
            m = re.match(r'^（(.+)）$', ln.strip())
            if m:
                date = m.group(1)
                state = 'body'
                continue
            state = 'body'
        if state == 'body':
            if re.match(r'^-{6,}$', ln) or re.match(r'^\*{4,}$', ln):
                state = 'notes'
                continue
            if ln.startswith('> '):
                tizhu.append(ln[2:].strip())
                continue
            if ln.startswith('>'):
                tizhu.append(ln[1:].strip())
                continue
            if ln.startswith('## '):
                body.append(ln[3:].strip())
                continue
            if ln.startswith('#'):
                body.append(ln.lstrip('#').strip())
                continue
            body.append(ln)
            continue
        if state == 'notes':
            if re.match(r'^\*{4,}$', ln):
                continue
            body.append(ln)
    # 压缩连续空行为一个空行，去首尾空行
    out, prev_blank = [], False
    for ln in body:
        blank = (ln == '')
        if blank and prev_blank:
            continue
        out.append(ln)
        prev_blank = blank
    while out and out[-1] == '':
        out.pop()
    while out and out[0] == '':
        out.pop(0)
    return title, date, tizhu, subtitle, out

def main():
    # 注意：本脚本对既有产物一律就地覆写；如需彻底重建（含改名后清残留），
    # 请手动清空 references/ 下的四个分卷目录后再运行
    files = [f for f in os.listdir(SRC) if re.match(r'^\d{3}-', f) and f.endswith('.md')]
    meta = []
    for f in sorted(files):
        n = int(f[:3])
        if n > 158:
            continue
        vol_name, vol_dir = vol_of(n)
        title, date, tizhu, subtitle, body = parse_file(os.path.join(SRC, f))
        title = re.sub(r'[⑴-⒇]', '', title).strip()  # 去标题中的注释角标
        title = TITLE_OVERRIDES.get(n, title)
        if subtitle:
            sub = subtitle[0]
            body = [sub if sub.startswith('——') else f'——{sub}', ''] + body
        vd = os.path.join(OUT, vol_dir)
        os.makedirs(vd, exist_ok=True)
        safe_title = title.replace('/', '／')
        out_path = os.path.join(vd, f'v{n:03d}_{safe_title}.txt')
        parts = [title]
        if date:
            parts.append(f'（{date}）')
        parts.append('')
        if tizhu:
            parts.extend(tizhu)
            parts.append('')
        parts.extend(body)
        text = '\n'.join(parts).strip() + '\n'
        open(out_path, 'w', encoding='utf-8').write(text)
        meta.append({'num': n, 'title': title, 'date': date, 'volume': vol_name,
                     'path': os.path.relpath(out_path, OUT)})
    json.dump(meta, open(META, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'共处理 {len(meta)} 篇')
    # 篇目索引
    idx = ['# 《毛泽东选集》四卷篇目索引（1991年第二版）', '']
    for lo, hi, vol_name in VOL_RANGES:
        _, vol_dir = vol_of(lo)
        idx.append(f'## {vol_name}（{len([m for m in meta if lo <= m["num"] <= hi])}篇）')
        idx.append('')
        idx.append('| 序号 | 篇名 | 写作日期 | 文件 |')
        idx.append('|---|---|---|---|')
        for m in meta:
            if lo <= m['num'] <= hi:
                idx.append(f"| {m['num']} | {m['title']} | {m['date'] or '—'} | `{vol_dir}/{os.path.basename(m['path'])}` |")
        idx.append('')
    open(os.path.join(OUT, '篇目索引.md'), 'w', encoding='utf-8').write('\n'.join(idx))
    print('篇目索引已生成')

if __name__ == '__main__':
    main()
