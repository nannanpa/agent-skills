#!/usr/bin/env python3
"""多格式提取：把输入目录下的 docx/pdf/xlsx/txt/md 提取为统一中间 md。

支持格式见 SUPPORTED；xls 等未支持格式在 --list 中显式标 SKIP_UNSUPPORTED，不静默跳过。
汇总/按 key 归一请用 scripts/tally.py（本脚本遇到 --key 会给可操作提示）。
幂等：输出目录嵌套在输入目录下时自动排除，二次运行不重复吃上一轮中间文件。
"""
import argparse, os, sys, re
from pathlib import Path

SUPPORTED = {'.docx', '.pdf', '.xlsx', '.txt', '.md'}
DEP_HINT = 'pip install python-docx pypdf openpyxl'


def _dep_error(mod, exc):
    return 'E_DEP_MISSING: 缺少依赖 %s，请运行 %s（原错误：%s）' % (mod, DEP_HINT, exc)


def extract_docx(p):
    from docx import Document
    doc = Document(str(p))
    out = []
    for idx, para in enumerate(doc.paragraphs, 1):
        t = para.text.strip()
        if t:
            out.append(f'[P{idx}] {t}')
    for ti, table in enumerate(doc.tables, 1):
        for ri, row in enumerate(table.rows, 1):
            cells = [c.text.strip().replace('\n', ' ') for c in row.cells]
            out.append(f'[T{ti}R{ri}] ' + ' | '.join(cells))
    return out


def extract_pdf(p):
    from pypdf import PdfReader
    try:
        r = PdfReader(str(p))
    except ImportError as e:
        raise RuntimeError(_dep_error('pypdf', e))
    out = []
    for i, page in enumerate(r.pages, 1):
        t = (page.extract_text() or '').strip()
        if t:
            out.append(f'[页{i}] {t}')
    return out


def extract_xlsx(p):
    """每个非空单元格行输出一条，带 [T{sheet}R{row}] 标记，供 verify 逐条计数。"""
    try:
        from openpyxl import load_workbook
    except ImportError as e:
        raise RuntimeError(_dep_error('openpyxl', e))
    wb = load_workbook(str(p), read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        sheet = re.sub(r'[\[\]|]', '_', str(ws.title))  # 清洗标记分隔符，避免与验产正则冲突
        n = 0
        for row in ws.iter_rows(values_only=True):
            n += 1
            vals = ['' if v is None else str(v) for v in row]
            if any(v.strip() for v in vals):
                out.append(f'[T{sheet}R{n}] ' + ' | '.join(vals))
    wb.close()
    return out


def extract_plain(p):
    t = p.read_text(encoding='utf-8', errors='ignore')
    return ['[L%d] %s' % (i, line.strip())
            for i, line in enumerate((x for x in t.splitlines() if x.strip()), 1)]


EXTRACTORS = {'.docx': extract_docx, '.pdf': extract_pdf, '.xlsx': extract_xlsx,
              '.txt': extract_plain, '.md': extract_plain}


def _walk_files(root, exclude):
    """遍历 root 下全部文件；exclude 目录整棵跳过（幂等）。"""
    ex = {Path(e).resolve() for e in exclude if e}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('node_modules', '__pycache__')]
        here = Path(dirpath).resolve()
        if any(here == e or e in here.parents for e in ex):
            dirs[:] = []
            continue
        for f in files:
            yield Path(dirpath) / f


def list_files(root, formats, exclude=()):
    items = []
    for p in _walk_files(root, exclude):
        ext = p.suffix.lower()
        if ext in formats:
            items.append((p, ext, p.stat().st_size))
    return sorted(items)


def list_skipped(root, formats, exclude=()):
    items = []
    for p in _walk_files(root, exclude):
        ext = p.suffix.lower()
        if ext not in formats:
            items.append((p, ext))
    return sorted(items)


def main():
    ap = argparse.ArgumentParser(description='多源提取（私用版）')
    ap.add_argument('input', nargs='?', help='输入目录')
    ap.add_argument('output', nargs='?', help='中间输出目录')
    ap.add_argument('--list', dest='list_only', action='store_true', help='仅列出待提取文件清单（含 SKIP_UNSUPPORTED）')
    ap.add_argument('--formats', default=','.join(sorted(SUPPORTED)), help='逗号分隔的扩展名')
    ap.add_argument('--key', help='汇总键（提取阶段不使用）；汇总请改用 scripts/tally.py <中间目录> --out <汇总表.md> --key <字段>')
    args = ap.parse_args()

    if not args.input:
        ap.error('缺输入目录（E_ARG_MISSING）')
    root = Path(args.input)
    if not root.is_dir():
        print('E_DIR_NOT_FOUND: 目录不存在：' + str(root), file=sys.stderr)
        return 2
    formats = {'.' + x.strip().lstrip('.').lower() for x in args.formats.split(',')}

    out = Path(args.output) if args.output else None
    exclude = [out] if out else []
    items = list_files(root, formats, exclude=exclude)

    if args.list_only:
        print('文件清单 | 支持 %d 个' % len(items))
        for p, ext, size in items:
            print('  %-6s %8d  %s' % (ext, size, p.relative_to(root)))
        skipped = list_skipped(root, formats, exclude=exclude)
        for p, ext in skipped:
            print('  SKIP_UNSUPPORTED %-6s %s | 未纳入支持格式（支持：%s）'
                  % (ext, p.relative_to(root), ','.join(sorted(SUPPORTED))))
        return 0

    if args.key:
        print('提示：--key 汇总请改用 scripts/tally.py：')
        print('  python scripts/tally.py <中间目录> --out <汇总表.md> --key %s' % args.key)
        print('提取阶段已忽略该参数，继续按文件提取。')

    if not args.output:
        ap.error('缺输出目录（E_ARG_MISSING）')
    out.mkdir(parents=True, exist_ok=True)

    ok, fail = [], []
    for p, ext, size in items:
        try:
            lines = EXTRACTORS[ext](p)
            target = out / (re.sub(r'[^\w\u4e00-\u9fa5.-]', '_', str(p.relative_to(root))) + '.md')
            content = '# 源文件：' + str(p.relative_to(root)) + '\n\n' + '\n'.join(lines) + '\n'
            target.write_text(content, encoding='utf-8')
            ok.append((p, len(lines)))
        except RuntimeError as e:
            fail.append((p, str(e)))  # 依赖缺失等已带错误码，原样透出
        except ImportError as e:
            fail.append((p, _dep_error(ext, e)))
        except Exception as e:
            fail.append((p, '%s: %s' % (type(e).__name__, e)))

    print('提取完成 | 成功 %d | 失败 %d | 中间目录 %s' % (len(ok), len(fail), out))
    for p, n in ok:
        print('  [OK] %s -> %d 条' % (p.relative_to(root), n))
    for p, err in fail:
        print('  [E_EXTRACT_FAIL] %s | %s' % (p.relative_to(root), err), file=sys.stderr)
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main())
