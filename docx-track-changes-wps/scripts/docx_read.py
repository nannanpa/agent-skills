#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read side of tracked-changes .docx — extract text with the right revision
semantics, and verify a revised file round-trips back to its original.

Usage:
    python docx_read.py FILE.docx
        # 报告修订量 + 接受修订后的正文统计

    python docx_read.py FILE.docx --reject
        # 输出"拒绝全部修订"后的正文（用于与原稿比对）

    python docx_read.py PROD.docx --roundtrip ORIGINAL.docx
        # 双向还原校验：拒绝全部修订后应与原稿逐字一致

Or import:
    from docx_read import extract_text, count_revisions, verify_roundtrip

Why this exists
---------------
A .docx in "track changes" mode holds TWO versions of the text in one file:

    <w:ins  ...><w:r><w:t>newly inserted text</w:t></w:r></w:ins>
    <w:del  ...><w:r><w:delText>deleted text</w:delText></w:r></w:del>

Stripping tags with a regex (re.sub(r'<[^>]+>', '', xml)) keeps BOTH — the
deleted text survives as if it were body copy. The failure is not "one extra
character"; the whole comparison inverts, because you end up judging the
already-rejected wording as if it were the newest draft.

This module walks the XML tree and applies revision semantics properly:
  · w:ins      -> kept when accepting, dropped when rejecting
  · w:delText  -> dropped when accepting, restored when rejecting
  · property revisions (w:pPrChange / w:rPrChange / ...) -> outer new value

Two hard rules for callers:
  1. count_revisions() FIRST on any .docx you are about to read — a non-zero
     count means the file is not a clean draft.
  2. To compare two versions of a document, extract BOTH ways. Otherwise you
     may be reading only the old text.
"""
import os
import re
import sys
import zipfile

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

REV_TAGS = ("ins", "del", "moveFrom", "moveTo")
PROP_TAGS = ("pPrChange", "rPrChange", "tblPrChange", "trPrChange",
             "tcPrChange", "sectPrChange")


def _strip_ns(tag):
    return tag.split("}")[-1] if "}" in tag else tag


def count_revisions(path):
    """Return (insert_count, delete_count, property_revision_count).

    A clean draft returns (0, 0, 0). Anything else means the file still
    carries un-accepted changes — read it with extract_text(), never with
    a regex.
    """
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    s = xml.decode("utf8", errors="ignore")
    ins = len(re.findall(r"<w:ins[ >]", s))
    dele = len(re.findall(r"<w:del[ >]", s))
    prop = len(re.findall(r"<w:(?:%s)[ >]" % "|".join(PROP_TAGS), s))
    return ins, dele, prop


def _is_deleted(r_el):
    """True when this run belongs to a deletion (w:del container or rPr/w:del)."""
    parent = r_el.getparent()
    if parent is not None and _strip_ns(parent.tag) == "del":
        return True
    rpr = r_el.find(f"{W}rPr")
    return rpr is not None and rpr.find(f"{W}del") is not None


def _is_inserted(r_el):
    """True when this run belongs to an insertion (w:ins container or rPr/w:ins)."""
    parent = r_el.getparent()
    if parent is not None and _strip_ns(parent.tag) == "ins":
        return True
    rpr = r_el.find(f"{W}rPr")
    return rpr is not None and rpr.find(f"{W}ins") is not None


def _para_text(p_el, accept_revisions=True):
    """Extract one paragraph's text under the given revision semantics."""
    out = []
    for r_el in p_el.iter(f"{W}r"):
        buf = []
        for node in r_el:
            tag = _strip_ns(node.tag)
            if tag in ("t", "delText"):
                buf.append(node.text or "")
        s = "".join(buf)
        if not s:
            continue
        deleted = _is_deleted(r_el)
        inserted = _is_inserted(r_el)
        if accept_revisions:
            if deleted:
                continue          # accepting: dropped text disappears
            out.append(s)
        else:
            if inserted:
                continue          # rejecting: inserted text disappears
            out.append(s)
    return "".join(out)


def _paragraphs(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    root = etree.fromstring(xml)
    body = root.find(f"{W}body")
    if body is None:
        return []
    return list(body.iter(f"{W}p"))


def extract_text(path, accept_revisions=True):
    """Extract plain text from a .docx, honouring revision semantics.

    accept_revisions=True  -> text as it reads after accepting all changes
                               (w:ins kept, w:delText dropped)
    accept_revisions=False -> text as it reads after rejecting all changes
                               (w:ins dropped, w:delText restored)

    Paragraphs are separated by newlines; empty paragraphs are skipped.
    Table cells are included (paragraph order follows the document tree).
    """
    lines = []
    for p_el in _paragraphs(path):
        txt = _para_text(p_el, accept_revisions).strip()
        if txt:
            lines.append(txt)
    return "\n".join(lines)


def extract_table_text(path, accept_revisions=True):
    """Return table rows as " | " separated lines."""
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    root = etree.fromstring(xml)
    body = root.find(f"{W}body")
    if body is None:
        return ""
    lines = []
    for tbl in body.iter(f"{W}tbl"):
        for tr in tbl.iter(f"{W}tr"):
            cells = []
            for tc in tr.iter(f"{W}tc"):
                buf = []
                for r_el in tc.iter(f"{W}r"):
                    if not accept_revisions and _is_inserted(r_el):
                        continue
                    if accept_revisions and _is_deleted(r_el):
                        continue
                    for node in r_el:
                        tag = _strip_ns(node.tag)
                        if tag == "t":
                            buf.append(node.text or "")
                        elif tag == "delText" and not accept_revisions:
                            buf.append(node.text or "")
                cells.append("".join(buf).strip())
            if any(cells):
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def verify_roundtrip(product_path, original_path):
    """Verify that rejecting every revision in `product_path` reproduces
    `original_path` verbatim.

    Returns (ok, report). `ok` is True only when both texts match exactly
    after normalising trailing whitespace per line.

    This is the check that structural verification cannot make: a product can
    be perfectly valid OOXML and still have mangled the original content.
    """
    rejected = extract_text(product_path, accept_revisions=False)
    original = extract_text(original_path, accept_revisions=True)

    def norm(s):
        return "\n".join(line.rstrip() for line in s.splitlines()).strip()

    r, o = norm(rejected), norm(original)
    if r == o:
        ins, dele, prop = count_revisions(product_path)
        return True, ("roundtrip OK: 拒绝全部修订后与原稿逐字一致"
                      "（修订量 ins=%d del=%d prop=%d）" % (ins, dele, prop))

    r_lines, o_lines = r.splitlines(), o.splitlines()
    diffs = []
    for i in range(max(len(r_lines), len(o_lines))):
        a = r_lines[i] if i < len(r_lines) else "<缺>"
        b = o_lines[i] if i < len(o_lines) else "<缺>"
        if a != b:
            diffs.append("  第%d段\n    拒绝后: %s\n    原稿  : %s" % (i + 1, a[:90], b[:90]))
        if len(diffs) >= 5:
            diffs.append("  ...（后续差异略）")
            break
    return False, ("roundtrip FAILED: 拒绝全部修订后与原稿不一致，"
                   "共 %d/%d 段不同\n%s"
                   % (len(diffs), len(o_lines), "\n".join(diffs)))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 1

    if "--roundtrip" in argv:
        i = argv.index("--roundtrip")
        if len(argv) < i + 2:
            print("用法: python docx_read.py 产物.docx --roundtrip 原稿.docx")
            return 1
        product, original = argv[0], argv[i + 1]
        ok, report = verify_roundtrip(product, original)
        print(report)
        return 0 if ok else 2

    for p in argv:
        if p.startswith("--"):
            continue
        ins, dele, prop = count_revisions(p)
        accept = extract_text(p, accept_revisions=True)
        reject = extract_text(p, accept_revisions=False)
        print("=== %s" % p)
        print("    修订：插入%d 删除%d 属性%d → %s"
              % (ins, dele, prop, "★有修订" if (ins or dele or prop) else "无修订"))
        print("    接受修订后：%d 字 / %d 行" % (len(accept), len(accept.splitlines())))
        print("    拒绝修订后：%d 字 / %d 行" % (len(reject), len(reject.splitlines())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
