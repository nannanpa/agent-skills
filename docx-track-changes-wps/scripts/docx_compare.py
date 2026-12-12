#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cross-draft comparison for tracked-changes .docx — four views per paragraph
plus author attribution, for "compare drafts and advise, never touch files" work.

Usage:
    python docx_compare.py A.docx --views
        # A 稿逐段四视图（修订视图只列带修订的段）

    python docx_compare.py A.docx B.docx --keywords 双优,认证
        # A 稿修订摘要 + B 稿命中关键词段落的四视图（上下位规划对照的典型用法）

    python docx_compare.py A.docx --author 某甲
        # 只看某作者的修订（核对他人改动是否被覆盖时用）

    python docx_compare.py --selftest

Or import:
    from docx_compare import para_views, views_report

Why this exists
---------------
docx_read.py answers "what does ONE tracked file say". Cross-draft advisory work
(上位规划改了什么、下位规划该在哪些段落补哪些句) needs more than extraction:

  · FOUR VIEWS per paragraph — accept-revised (FIN), reject-revised (ORG),
    author-marked revision markup (REV), author set (AUT). FIN alone hides who
    changed what; REV alone mixes drafts.
  · AUTHOR ATTRIBUTION — when several people revise one file, you must know
    which edits belong to others and compare WITHOUT overwriting them.
  · FRAGMENT COUNT IS NOT CONTENT — saving in Word/WPS re-splits one insertion
    into several <w:ins> runs. A changed fragment count does NOT mean someone's
    edits were clobbered; compare the CONCATENATED text.
  · ADVISE, DON'T TOUCH — the deliverable is pasteable advice
    (位置 + 原句 + 完整改句 + 理由). This tool only produces evidence; the
    wording is the reviewer's job.

Hard rules for callers:
  1. Run docx_read.count_revisions() first (done here automatically); a clean
     draft (0/0/0) yields no REV rows — that is a fact, not an error.
  2. A "modified paragraph" between rounds means FIN changed. Diff FIN across
     rounds and report only the delta (只报变化); re-verifying unchanged text
     is wasted money and invites new mistakes.
"""
import os
import re
import sys
import zipfile

from lxml import etree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from docx_read import count_revisions  # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

_HEADING_STYLE = re.compile(r"^(Heading|[1-9])", re.I)
_CN_NUM = r"[一二三四五六七八九十百]+"
_HEADING_PATTERNS = (
    re.compile(r"^%s[、．.]" % _CN_NUM),
    re.compile(r"^第%s[章节部分篇]" % _CN_NUM),
    re.compile(r"^（%s）" % _CN_NUM),
    re.compile(r"^\d+[、．.](?!\d)"),
)


def _heading_like(text, style):
    t = text.strip()
    if style and _HEADING_STYLE.match(style):
        return True
    if len(t) > 60:
        return False
    return any(p.match(t) for p in _HEADING_PATTERNS)


def para_views(path):
    """Return a list of per-paragraph views.

    Each item: dict(idx, chapter, fin, org, rev, authors, has_rev).
      fin  = accept-all-revisions display text (原文 + 插入)
      org  = reject-all-revisions text   (原文 + 删除)
      rev  = markup with 〔＋author:…〕 / 〔－author:…〕 markers
      authors = sorted author set of the revision marks in this paragraph
    """
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    out = []
    chapter = ""
    for idx, p in enumerate(body.iter(W + "p"), 1):
        parts = []  # (kind, text, author); kind '' plain, '+' ins, '-' del

        def walk(node, kind="", author=""):
            for ch in node:
                tag = ch.tag
                if tag in (W + "pPr", W + "rPr", W + "sectPr"):
                    continue
                if tag == W + "ins":
                    walk(ch, "+", ch.get(W + "author") or author)
                elif tag == W + "del":
                    walk(ch, "-", ch.get(W + "author") or author)
                elif tag == W + "t":
                    parts.append((kind, ch.text or "", author))
                elif tag == W + "delText":
                    parts.append(("-", ch.text or "", author))
                elif tag == W + "tab":
                    parts.append((kind, "\t", author))
                elif tag in (W + "br", W + "cr"):
                    parts.append((kind, " / ", author))
                else:
                    walk(ch, kind, author)

        walk(p)
        fin = "".join(t for k, t, _ in parts if k in ("", "+"))
        org = "".join(t for k, t, _ in parts if k in ("", "-"))
        authors = sorted({a for k, _, a in parts if k in ("+", "-") and a})
        st = p.find(W + "pPr/" + W + "pStyle")
        style = st.get(W + "val") if st is not None else ""
        if _heading_like(fin, style):
            chapter = fin.strip()
        # REV: group consecutive (kind, author) runs into readable markup
        segs, buf = [], None
        for k, t, a in parts:
            if not t:
                continue
            if buf and buf[0] == k and buf[1] == a:
                buf[2].append(t)
            else:
                buf = [k, a, [t]]
                segs.append(buf)
        rev = ""
        for k, a, ts in segs:
            s = "".join(ts)
            if k == "+":
                rev += "〔＋%s:%s〕" % (a, s)
            elif k == "-":
                rev += "〔－%s:%s〕" % (a, s)
            else:
                rev += s
        out.append(dict(idx=idx, chapter=chapter, fin=fin, org=org,
                        rev=rev, authors=authors, has_rev=bool(authors)))
    return out


def views_report(views, only_revised=False, keywords=None, author=None):
    """Render views to a text report.

    · keyword/author filters decide which revised paragraphs get full detail;
    · clean paragraphs only emit FIN (their ORG equals FIN, REV is empty —
      printing them would fake a revision that does not exist);
    · FIN lines are always listed so the chapter path stays readable."""
    kws = [k.strip() for k in (keywords or []).split(",") if k.strip()] if isinstance(keywords, str) else list(keywords or [])
    lines = []
    for v in views:
        kw_hit = (not kws) or any(k in v["fin"] for k in kws)
        if only_revised and not v["has_rev"]:
            continue
        lines.append("### P%04d ｜章: %s" % (v["idx"], v["chapter"]))
        lines.append("FIN: " + v["fin"])
        if v["has_rev"] and (author is None or author in v["authors"]) and kw_hit:
            lines.append("ORG: " + v["org"])
            lines.append("REV: " + v["rev"])
            lines.append("AUT: " + ",".join(v["authors"]))
        lines.append("")
    return "\n".join(lines)


def _summary(path, views):
    ins, dele, prop = count_revisions(path)
    by_author = {}
    for v in views:
        for a in v["authors"]:
            by_author[a] = by_author.get(a, 0) + 1
    rows = ["文件: %s" % os.path.basename(path),
            "修订量(插入/删除/属性): %d/%d/%d" % (ins, dele, prop),
            "含修订段落: %d / 共 %d 段" % (sum(1 for v in views if v["has_rev"]), len(views)),
            "按作者: " + ("；".join("%s %d 段" % (a, n) for a, n in sorted(by_author.items())) or "无修订标记")]
    return "\n".join(rows)


def compare(path_a, path_b=None, keywords=None, author=None, only_revised=True):
    """Build the full advisory evidence report (text)."""
    va = para_views(path_a)
    blocks = ["=" * 12 + " A 稿摘要 " + "=" * 12, _summary(path_a, va), ""]
    blocks.append("=" * 12 + " A 稿四视图%s " % ("（仅修订段）" if only_revised else "") + "=" * 12)
    blocks.append(views_report(va, only_revised=only_revised, author=author))
    if path_b:
        vb = para_views(path_b)
        blocks.append("=" * 12 + " B 稿摘要 " + "=" * 12)
        blocks.append(_summary(path_b, vb))
        blocks.append("=" * 12 + " B 稿命中段落四视图 " + "=" * 12)
        blocks.append(views_report(vb, only_revised=False, keywords=keywords))
        blocks.append("提示: B 稿意见落点须给『位置＋原句＋完整改句＋理由』，改句必须可直接整句替换；")
        blocks.append("      他人已有修订的段落只做插入点定位，不得整段重写覆盖。")
    return "\n".join(blocks)


def _make_sample(tmpdir):
    """Build two minimal tracked docx files for selftest."""
    NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    def doc(paras):
        body = "".join(paras)
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document %s><w:body>%s</w:body></w:document>' % (NS, body)).encode("utf-8")
    paths = []
    for name, paras in (
        ("a.docx", [
            '<w:p><w:r><w:t>一、总体思路</w:t></w:r></w:p>',
            '<w:p><w:r><w:t>坚持正确方向，</w:t></w:r>'
            '<w:ins w:id="1" w:author="甲" w:date="2026-01-01T00:00:00Z"><w:r><w:t>抢抓双优机遇，</w:t></w:r></w:ins>'
            '<w:del w:id="2" w:author="甲" w:date="2026-01-01T00:00:00Z"><w:r><w:delText>沿袭旧路。</w:delText></w:r></w:del></w:p>',
            '<w:p><w:ins w:id="3" w:author="乙" w:date="2026-01-02T00:00:00Z"><w:r><w:t>新增甲乙两段之一。</w:t></w:r></w:ins>'
            '<w:ins w:id="4" w:author="乙" w:date="2026-01-02T00:00:00Z"><w:r><w:t>新增甲乙两段之二。</w:t></w:r></w:ins></w:p>',
        ]),
        ("b.docx", [
            '<w:p><w:r><w:t>一、建设目标</w:t></w:r></w:p>',
            '<w:p><w:r><w:t>围绕双优建设目标要求，新增5个专业通过认证。</w:t></w:r></w:p>',
        ]),
        ("c.docx", [
            '<w:p><w:r><w:t>干净稿正文。</w:t></w:r></w:p>',
        ]),
    ):
        p = os.path.join(tmpdir, name)
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", doc(paras))
        paths.append(p)
    return paths


def _selftest():
    import tempfile
    ok = []
    with tempfile.TemporaryDirectory() as td:
        a, b, clean = _make_sample(td)
        va, vb = para_views(a), para_views(b)
        # 1 四视图: FIN 含插入, ORG 含删除原文, REV 带作者, AUT 归属
        p2 = va[1]
        assert "抢抓双优机遇，" in p2["fin"] and "沿袭旧路。" not in p2["fin"], "FIN 未按接受语义"
        assert "沿袭旧路。" in p2["org"] and "抢抓双优机遇，" not in p2["org"], "ORG 未按拒绝语义"
        assert "〔＋甲:抢抓双优机遇，〕" in p2["rev"] and "〔－甲:沿袭旧路。〕" in p2["rev"], "REV 作者标记缺失"
        assert p2["authors"] == ["甲"], "AUT 归属错误"
        ok.append("四视图/作者归属")
        # 2 片段拆分 ≠ 内容变化: 同一段两个 w:ins 拼接后完整
        p3 = va[2]
        assert p3["fin"] == "新增甲乙两段之一。新增甲乙两段之二。", "拆分片段拼接丢失"
        assert p3["authors"] == ["乙"], "拆分片段作者合并失败"
        ok.append("片段拆分按拼接文本比对")
        # 3 修订量非零检测（docx_read 口径一致）
        ins, dele, prop = count_revisions(a)
        assert (ins, dele) == (3, 1), "修订量统计错: %s" % ((ins, dele, prop),)
        ok.append("修订量统计与 docx_read 同源")
        # 4 关键词命中: B 稿（干净稿）命中段只出 FIN，不伪造修订详情行
        rep = views_report(vb, keywords=["双优"])
        assert "P0002" in rep and "双优" in rep, "关键词过滤失效"
        assert "REV:" not in rep and "ORG:" not in rep, "干净稿不应出修订详情行"
        ok.append("关键词命中过滤")
        # 5 作者过滤: 只看甲
        rep_a = views_report(va, only_revised=True, author="甲")
        assert "〔＋甲:" in rep_a and "〔＋乙:" not in rep_a, "作者过滤失效"
        ok.append("作者过滤")
        # 6 干净稿如实报零修订（不冒充有修订）
        vc = para_views(clean)
        assert all(not v["has_rev"] for v in vc), "干净稿误报修订"
        ok.append("干净稿零误报")
    print("docx_compare selftest: %d/6 passed — %s" % (len(ok), "；".join(ok)))


def main(argv):
    args = [x for x in argv if not x.startswith("--")]
    opts = {x: True for x in argv if x.startswith("--")}
    kw = None
    author = None
    out = None
    force = False
    i = 0
    while i < len(argv):
        if argv[i] == "--keywords":
            kw = argv[i + 1]; i += 2; continue
        if argv[i] == "--author":
            author = argv[i + 1]; i += 2; continue
        if argv[i] == "--out":
            out = argv[i + 1]; i += 2; continue
        if argv[i] == "--force":
            force = True
        i += 1
    if "--selftest" in opts:
        _selftest(); return 0
    if not args:
        print(__doc__); return 2
    ins, dele, prop = count_revisions(args[0])
    if (ins, dele, prop) == (0, 0, 0):
        print("提示: %s 是干净稿（修订量 0/0/0），无修订视图可出；如需两稿比对请走普通文本 diff。" % os.path.basename(args[0]))
    report = compare(args[0], args[1] if len(args) > 1 else None,
                     keywords=kw, author=author,
                     only_revised="--full" not in opts)
    if out:
        if os.path.exists(out) and not force:
            print("拒绝覆盖已存在文件: %s（换名或加 --force）" % out)
            return 4
        with open(out, "w", encoding="utf-8") as f:
            f.write(report + "\n")
        print("报告已写入 %s（%d B）" % (out, os.path.getsize(out)))
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
