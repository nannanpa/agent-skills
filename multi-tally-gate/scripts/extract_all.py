#!/usr/bin/env python3
"""多格式提取：把输入目录下的 docx/pdf/xlsx/txt/md 提取为统一中间 md。"""
import argparse, os, sys, re
from pathlib import Path

SUPPORTED = {'.docx', '.pdf', '.xlsx', '.txt', '.md'}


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
    r = PdfReader(str(p))
    out = []
    for i, page in enumerate(r.pages, 1):
        t = (page.extract_text() or '').strip()
        if t:
            out.append(f'[页{i}] {t}')
    return out


def extract_xlsx(p):
    from openpyxl import load_workbook
    wb = load_workbook(str(p), read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            vals = ['' if v is None else str(v) for v in row]
            if any(v.strip() for v in vals):
                out.append(' | '.join(vals))
    wb.close()
    return out


def extract_plain(p):
    t = p.read_text(encoding='utf-8', errors='ignore')
    return ['[L%d] %s' % (i, line.strip())
            for i, line in enumerate((x for x in t.splitlines() if x.strip()), 1)]


EXTRACTORS = {'.docx': extract_docx, '.pdf': extract_pdf, '.xlsx': extract_xlsx,
              '.txt': extract_plain, '.md': extract_plain}


def list_files(root, formats):
    items = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('node_modules', '__pycache__')]
        for f in files:
            ext = Path(f).suffix.lower()
            if ext in formats:
                p = Path(dirpath) / f
                items.append((p, ext, p.stat().st_size))
    return sorted(items)


def main():
    ap = argparse.ArgumentParser(description='多源提取（私用版）')
    ap.add_argument('input', nargs='?', help='输入目录')
    ap.add_argument('output', nargs='?', help='中间输出目录')
    ap.add_argument('--list', dest='list_only', action='store_true', help='仅列出待提取文件清单')
    ap.add_argument('--formats', default=','.join(sorted(SUPPORTED)), help='逗号分隔的扩展名')
    args = ap.parse_args()

    if not args.input:
        ap.error('缺输入目录（E_ARG_MISSING）')
    root = Path(args.input)
    if not root.is_dir():
        print('E_DIR_NOT_FOUND: 目录不存在：' + str(root), file=sys.stderr)
        return 2
    formats = {'.' + x.strip().lstrip('.').lower() for x in args.formats.split(',')}
    items = list_files(root, formats)

    if args.list_only:
        print('文件清单 | 共 %d 个' % len(items))
        for p, ext, size in items:
            print('  %-6s %8d  %s' % (ext, size, p.relative_to(root)))
        return 0

    if not args.output:
        ap.error('缺输出目录（E_ARG_MISSING）')
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    ok, fail = [], []
    for p, ext, size in items:
        try:
            lines = EXTRACTORS[ext](p)
            target = out / (re.sub(r'[^\w\u4e00-\u9fa5.-]', '_', str(p.relative_to(root))) + '.md')
            content = '# 源文件：' + str(p.relative_to(root)) + '\n\n' + '\n'.join(lines) + '\n'
            target.write_text(content, encoding='utf-8')
            ok.append((p, len(lines)))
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
