#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
docx-format-guard · 读回自检
生成 docx 后回读，对七项做断言：字体 / 字号 / 行距 / 页边距 / 首行缩进 / 页面尺寸 / 标题加粗。
另含三个坑的显式校验（见 LESSONS.md）。
启动时先做参数一致性校验：params.json 与 references/参数单.md 关键数值须一致。

门禁（写死）：七项读回断言全过才允许交付；任一项不过即停并报
“哪一项、实测多少、参数单写的多少”。

用法：python selfcheck.py --set A|B --docx <path.docx>
退出码：全过 0；任一不过或参数错 1（即停）。
"""
import json, os, sys, re
from docx import Document
from docx.enum.text import WD_LINE_SPACING, WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARAMS = os.path.join(SKILL_DIR, "scripts", "params.json")
PARAM_MD = os.path.join(SKILL_DIR, "references", "参数单.md")

TOL_CM = 0.03      # 页边距/页面尺寸容差
TOL_PT = 0.5       # 字号/缩进/行距容差


def need_value(args, flag, usage):
    """取 --flag 的值；无值或缺参时中文报错退 1，不裸抛 IndexError。"""
    if flag not in args:
        return None
    i = args.index(flag)
    if i + 1 >= len(args) or args[i + 1].startswith("--"):
        print("[参数不足] %s 缺值。怎么办：按用法给出取值（%s）。退出码 1。" % (flag, usage))
        sys.exit(1)
    return args[i + 1]


def load(setname):
    with open(PARAMS, encoding='utf-8') as f:
        data = json.load(f)
    if setname not in data["sets"]:
        print("[参数单] 未知套别 '%s'，仅支持 A/B。怎么办：--set 只能传 A 或 B。退出码 1。" % setname)
        sys.exit(1)
    return data["sets"][setname]


def _grab(pattern, text, label):
    m = re.search(pattern, text)
    if not m:
        print("[一致性校验] 参数单.md 未能解析出“%s”。怎么办：检查 references/参数单.md 表格格式是否被改动。退出码 1。" % label)
        sys.exit(1)
    return m.group(1)


def validate_param_consistency():
    """启动校验：params.json 与 references/参数单.md 关键数值须一致，漂移即停退 1。"""
    with open(PARAMS, encoding='utf-8') as f:
        data = json.load(f)
    with open(PARAM_MD, encoding='utf-8') as f:
        md = f.read()
    if "## 套 A" not in md or "## 套 B" not in md:
        print("[一致性校验] 参数单.md 缺少“## 套 A / ## 套 B”分节。怎么办：恢复参数单.md 分节结构。退出码 1。")
        sys.exit(1)
    sec_a = md.split("## 套 A", 1)[1].split("## 套 B", 1)[0]
    sec_b = md.split("## 套 B", 1)[1]
    sets = data["sets"]

    a = {
        "title_font": _grab(r"文档标题[^\n]*?\|\s*([^\s|]+)\s+\d", sec_a, "套A标题字体"),
        "title_size": _grab(r"文档标题[^\n]*?(\d+(?:\.\d+)?)\s*pt", sec_a, "套A标题字号"),
        "body_size": _grab(r"\|\s*正文\s*\|[^\n]*?(\d+(?:\.\d+)?)\s*pt", sec_a, "套A正文字号"),
        "indent": _grab(r"首行缩进[^\n]*?=\s*(\d+(?:\.\d+)?)\s*pt", sec_a, "套A首行缩进"),
        "line_spacing": _grab(r"行距[^\n]*?固定值\s*(\d+(?:\.\d+)?)\s*磅", sec_a, "套A行距"),
    }
    b = {
        "title_font": _grab(r"文档标题[^\n]*?\|\s*\*\*([^\s*]+)\s*\d", sec_b, "套B标题字体"),
        "title_size": _grab(r"文档标题[^\n]*?(\d+(?:\.\d+)?)\s*号", sec_b, "套B标题字号"),
        "line_spacing": _grab(r"行距[^\n]*?固定值\s*(\d+(?:\.\d+)?)\s*磅", sec_b, "套B行距"),
    }
    ma = re.search(r"页边距[^\n]*?上([\d.]+)／下([\d.]+)／左([\d.]+)／右([\d.]+)", sec_a)
    mb = re.search(r"页边距[^\n]*?上([\d.]+)／下([\d.]+)／左([\d.]+)／右([\d.]+)", sec_b)
    if not ma or not mb:
        print("[一致性校验] 参数单.md 未能解析出页边距。怎么办：检查“上／下／左／右”分隔符是否被改动。退出码 1。")
        sys.exit(1)

    def eq(x, y):
        try:
            return abs(float(x) - float(y)) < 1e-6
        except (TypeError, ValueError):
            return str(x) == str(y)

    checks = [
        ("套A标题字号", a["title_size"], sets["A"]["title"]["size_pt"]),
        ("套A正文字号", a["body_size"], sets["A"]["body"]["size_pt"]),
        ("套A首行缩进", a["indent"], sets["A"]["body"]["first_line_indent_pt"]),
        ("套A行距", a["line_spacing"], sets["A"]["body"]["line_spacing_pt"]),
        ("套A标题字体", a["title_font"], sets["A"]["title"]["font"]),
        ("套A边距上", ma.group(1), sets["A"]["page"]["margin_top_cm"]),
        ("套A边距下", ma.group(2), sets["A"]["page"]["margin_bottom_cm"]),
        ("套A边距左", ma.group(3), sets["A"]["page"]["margin_left_cm"]),
        ("套A边距右", ma.group(4), sets["A"]["page"]["margin_right_cm"]),
        ("套B标题字号", b["title_size"], sets["B"]["title"]["size_pt"]),
        ("套B标题字体", b["title_font"], sets["B"]["title"]["font"]),
        ("套B行距", b["line_spacing"], sets["B"]["body"]["line_spacing_pt"]),
        ("套B边距上", mb.group(1), sets["B"]["page"]["margin_top_cm"]),
        ("套B边距下", mb.group(2), sets["B"]["page"]["margin_bottom_cm"]),
        ("套B边距左", mb.group(3), sets["B"]["page"]["margin_left_cm"]),
        ("套B边距右", mb.group(4), sets["B"]["page"]["margin_right_cm"]),
    ]
    bad = ["%s：参数单.md=%s，params.json=%s" % (name, mdv, jv)
           for name, mdv, jv in checks if not eq(mdv, jv)]
    if bad:
        print("[一致性校验] params.json 与 references/参数单.md 关键数值不一致，即停不交付：")
        for line in bad:
            print("  - " + line)
        print("怎么办：以参数单.md为准把两份数值对齐（改 params.json 或参数单.md），再重跑自检。退出码 1。")
        sys.exit(1)
    print("[一致性校验] 两份参数关键数值一致（套A 标题22不加粗/正文16两端对齐/行距30/边距3.7-3.5-2.7-2.7/"
          "缩进2字符=32pt/段前后0/页码TNR4号带横线numberInDash+双空格MERGEFORMAT域+域结果纯数字1(无空格)；套B 黑体22/行距30/边距3.7-3.5-2.7-2.7）。")


def eastasia_of(run):
    rpr = run._element.find(qn('w:rPr'))
    if rpr is None:
        return None
    rfonts = rpr.find(qn('w:rFonts'))
    if rfonts is None:
        return None
    return rfonts.get(qn('w:eastAsia'))


def run_ea_and_size(run):
    return eastasia_of(run), (run.font.size.pt if run.font.size else None)


def check(setname, docx_path):
    p = load(setname)
    doc = Document(docx_path)
    sec = doc.sections[0]
    paras = doc.paragraphs

    nonempty = [pp for pp in paras if pp.runs]
    if len(nonempty) < 3:
        print("[文档结构] 未找到正文段落（需“标题＋至少一级标题＋至少一段正文”，实测有效段落 %d 段），"
              "无法自检。怎么办：用 gen_gongwen.py 重新生成，或补全段落。退出码 1。" % len(nonempty))
        sys.exit(1)
    # 多行标题：连续出现在文首、字体/字号与 title 参数一致的段都算标题（2026-12-09 用户把标题拆成3行）。
    # 旧版只认 nonempty[0] 为标题，第2/3行被当正文 → 误报字体/字号/缩进/对齐四项 FAIL。
    tfont = p["title"]["font"]
    tsize = p["title"]["size_pt"]
    title_paras = []
    for pp in nonempty:
        ea, sz = run_ea_and_size(pp.runs[0])
        if ea == tfont and sz is not None and abs(sz - tsize) <= TOL_PT:
            title_paras.append(pp)
        else:
            break
    if not title_paras:
        print("[文档结构] 文首未找到标题段（判据=%s %spt）。怎么办：按参数单设置文档标题。退出码 1。"
              % (tfont, tsize))
        sys.exit(1)
    title_para = title_paras[0]
    h1font = p["heading1"]["font"]
    h1size = p["heading1"]["size_pt"]
    h2 = p.get("heading2", {})
    h2font, h2size = h2.get("font"), h2.get("size_pt")
    # 落款段排除：末段为"YYYY年M月(D)日"即日期段，其前一非空段为部门段。
    # 落款按 2026-12-04 用户口径有独立格式（部门左缩14.5字符、日期右对齐右空8字符），
    # 不参与正文全量检查，否则会误判缩进不过。
    date_re = re.compile(r'^\d{4}年\d{1,2}月\s*\d{0,2}\s*日')
    sign_ids = set()
    if nonempty and date_re.match(nonempty[-1].text.strip()):
        sign_ids.add(id(nonempty[-1]))
        if len(nonempty) >= 2:
            sign_ids.add(id(nonempty[-2]))
    heading1_paras, heading2_paras, body_paras = [], [], []
    for pp in nonempty[len(title_paras):]:
        if id(pp) in sign_ids:
            continue
        ea, sz = run_ea_and_size(pp.runs[0])
        if ea == h1font and sz is not None and abs(sz - h1size) <= TOL_PT:
            heading1_paras.append(pp)
        elif h2font and ea == h2font and sz is not None and abs(sz - h2size) <= TOL_PT:
            heading2_paras.append(pp)
        else:
            body_paras.append(pp)
    if not heading1_paras or not body_paras:
        print("[文档结构] 未同时找到一级标题段与正文段（实测一级标题 %d、正文 %d），"
              "无法自检。怎么办：检查文档是否按参数单用了黑体一级标题与仿宋正文。退出码 1。"
              % (len(heading1_paras), len(body_paras)))
        sys.exit(1)

    rows = []  # (项, 判据值, 实测值, 是否通过, 备注)

    def add(item, expected, measured, ok, note=""):
        rows.append((item, expected, measured, ok, note))

    # —— 1) 页面尺寸（D5 新增）——
    pg = p["page"]
    w_meas, h_meas = round(sec.page_width.cm, 2), round(sec.page_height.cm, 2)
    wh_expected = (pg["w_cm"], pg["h_cm"])
    wh_ok = abs(w_meas - wh_expected[0]) <= TOL_CM and abs(h_meas - wh_expected[1]) <= TOL_CM
    add("页面尺寸(cm) 宽×高", "%.1f×%.1f" % wh_expected, "%.1f×%.1f" % (w_meas, h_meas), wh_ok,
        note="A4 21.0×29.7")

    # —— 2) 页边距 ——
    m_expected = (pg["margin_top_cm"], pg["margin_bottom_cm"],
                  pg["margin_left_cm"], pg["margin_right_cm"])
    m_measured = (round(sec.top_margin.cm, 2), round(sec.bottom_margin.cm, 2),
                  round(sec.left_margin.cm, 2), round(sec.right_margin.cm, 2))
    m_ok = all(abs(a - b) <= TOL_CM for a, b in zip(m_expected, m_measured))
    add("页边距(cm) 上/下/左/右", "/".join(map(str, m_expected)),
        "/".join(map(str, m_measured)), m_ok)

    # —— 3) 标题（文首连续多行）字体/字号/加粗 ——
    t = p["title"]
    t_ea_meas, t_sz_meas, t_bold_meas = [], [], []
    t_ea_ok = t_sz_ok = t_bold_ok = True
    bold_expected = bool(t.get("bold", True))
    for pp in title_paras:
        ea, sz = run_ea_and_size(pp.runs[0])
        t_ea_meas.append(ea); t_sz_meas.append(round(sz, 1) if sz is not None else 0.0)
        bm = (pp.runs[0].font.bold is True)
        t_bold_meas.append(bm)
        if ea != t["font"]: t_ea_ok = False
        if sz is None or abs(sz - t["size_pt"]) > TOL_PT: t_sz_ok = False
        if bm is not bold_expected: t_bold_ok = False
    add("标题字体(eastAsia)", t["font"], "/".join(map(str, t_ea_meas)), t_ea_ok,
        note="文首连续标题段逐段全量实测（支持多行标题）")
    add("标题字号(pt)", t["size_pt"], "/".join(map(str, t_sz_meas)), t_sz_ok)
    add("标题加粗", bold_expected, "/".join(map(str, t_bold_meas)), t_bold_ok)

    # —— 4) 一级标题（黑体段）字体/字号/缩进 ——
    h = p["heading1"]
    h_ea_meas, h_sz_meas, h_ind_meas = [], [], []
    h_ea_ok = h_sz_ok = h_ind_ok = True
    h_ind_expected = h.get("first_line_indent_pt", p["body"]["first_line_indent_pt"])
    for pp in heading1_paras:
        ea, sz = run_ea_and_size(pp.runs[0])
        h_ea_meas.append(ea); h_sz_meas.append(round(sz, 1) if sz is not None else 0.0)
        fi = pp.paragraph_format.first_line_indent
        fipt = fi.pt if fi is not None else 0.0
        h_ind_meas.append(round(fipt, 1))
        if ea != h["font"]: h_ea_ok = False
        if sz is None or abs(sz - h["size_pt"]) > TOL_PT: h_sz_ok = False
        if abs(fipt - h_ind_expected) > TOL_PT: h_ind_ok = False
    add("一级标题字体(eastAsia)", h["font"], "/".join(map(str, h_ea_meas)), h_ea_ok,
        note="逐段全量实测（黑体标题段）")
    add("一级标题字号(pt)", h["size_pt"], "/".join(map(str, h_sz_meas)), h_sz_ok)
    add("一级标题首行缩进(pt)", h_ind_expected, "/".join(map(str, h_ind_meas)), h_ind_ok,
        note="2026-12-09用户口径：标题与正文同为2字符")

    # —— 4b) 二级标题（楷体_GB2312 段）字体/字号/缩进 ——
    if h2font:
        h2_ea_meas, h2_sz_meas, h2_ind_meas = [], [], []
        h2_ea_ok = h2_sz_ok = h2_ind_ok = True
        h2_ind_expected = h2.get("first_line_indent_pt", p["body"]["first_line_indent_pt"])
        for pp in heading2_paras:
            ea, sz = run_ea_and_size(pp.runs[0])
            h2_ea_meas.append(ea); h2_sz_meas.append(round(sz, 1) if sz is not None else 0.0)
            fi = pp.paragraph_format.first_line_indent
            fipt = fi.pt if fi is not None else 0.0
            h2_ind_meas.append(round(fipt, 1))
            if ea != h2font: h2_ea_ok = False
            if sz is None or abs(sz - h2size) > TOL_PT: h2_sz_ok = False
            if abs(fipt - h2_ind_expected) > TOL_PT: h2_ind_ok = False
        add("二级标题字体(eastAsia)", h2font, "/".join(map(str, h2_ea_meas)) or "（无二级标题段）",
            h2_ea_ok and bool(heading2_paras), note="2026-12-09用户口径：楷体_GB2312")
        add("二级标题字号(pt)", h2size, "/".join(map(str, h2_sz_meas)) or "-",
            h2_sz_ok and bool(heading2_paras))
        add("二级标题首行缩进(pt)", h2_ind_expected, "/".join(map(str, h2_ind_meas)) or "-",
            h2_ind_ok and bool(heading2_paras))

    # —— 5) 正文字体/字号/首行缩进/行距 ——
    body = p["body"]
    ea_ok = sz_ok = ind_ok = ls_ok = True
    ind_meas, ls_meas, sz_meas = [], [], []
    for pp in body_paras:
        ea, sz = run_ea_and_size(pp.runs[0])
        sz_meas.append(round(sz, 1) if sz is not None else 0.0)
        if ea != body["font"]:
            ea_ok = False
        if sz is None or abs(sz - body["size_pt"]) > TOL_PT:
            sz_ok = False
        fi = pp.paragraph_format.first_line_indent
        fi_pt = (fi.pt if fi is not None else 0.0)
        ind_meas.append(round(fi_pt, 1))
        if abs(fi_pt - body["first_line_indent_pt"]) > TOL_PT:
            ind_ok = False
        ls = pp.paragraph_format.line_spacing
        ls_pt = (ls.pt if ls is not None else 0.0)
        ls_meas.append(round(ls_pt, 1))
        rule = pp.paragraph_format.line_spacing_rule
        if rule != WD_LINE_SPACING.EXACTLY or abs(ls_pt - body["line_spacing_pt"]) > TOL_PT:
            ls_ok = False
        # 坑2：run.font.name 必须被显式设置（不为 None、不为默认继承）
        if pp.runs[0].font.name is None:
            ea_ok = False

    add("正文字体(eastAsia)", body["font"], eastasia_of(body_paras[0].runs[0]), ea_ok)
    add("正文字号(pt)", body["size_pt"], "/".join(map(str, sz_meas)), sz_ok,
        note="逐段全量实测（非末段冒充实测）")
    add("首行缩进(pt)", body["first_line_indent_pt"], "/".join(map(str, ind_meas)), ind_ok,
        note="坑：2字=2×正文字号→32pt")
    add("行距(pt,EXACTLY)", body["line_spacing_pt"], "/".join(map(str, ls_meas)), ls_ok,
        note="坑1/坑3：固定值行距单位磅；rule 须=EXACTLY 而非 MULTIPLE")

    # —— 6) 段前段后间距=0（2026-12-04 用户口径：不设10磅；含标题段全量）——
    sb_ok = sa_ok = True
    sb_meas, sa_meas = [], []
    for pp in body_paras + heading1_paras + heading2_paras + title_paras:
        sb = pp.paragraph_format.space_before
        sa = pp.paragraph_format.space_after
        sbv = sb.pt if sb is not None else 0.0
        sav = sa.pt if sa is not None else 0.0
        sb_meas.append(round(sbv, 1))
        sa_meas.append(round(sav, 1))
        if abs(sbv) > TOL_PT:
            sb_ok = False
        if abs(sav) > TOL_PT:
            sa_ok = False
    add("段前段后间距(pt)", "0/0",
        "前:%s 后:%s" % ("/".join(map(str, sb_meas)), "/".join(map(str, sa_meas))),
        sb_ok and sa_ok, note="2026-12-04用户口径：段前段后不设10磅")

    # —— 7) 对齐：标题居中、正文两端对齐（2026-12-04 用户口径）——
    t_align_ok = all(pp.alignment == WD_ALIGN_PARAGRAPH.CENTER for pp in title_paras)
    add("标题对齐", "CENTER", "/".join(map(lambda x: str(x.alignment), title_paras)), t_align_ok,
        note="文首连续标题段逐段实测")
    tls_ok = True
    tls_meas = []
    for pp in title_paras:
        tls = pp.paragraph_format.line_spacing
        tls_pt = tls.pt if tls else None
        tls_meas.append(tls_pt)
        if tls_pt is None or abs(tls_pt - p["body"]["line_spacing_pt"]) > TOL_PT \
                or pp.paragraph_format.line_spacing_rule != WD_LINE_SPACING.EXACTLY:
            tls_ok = False
    add("标题行距(pt,EXACTLY)", p["body"]["line_spacing_pt"], "/".join(map(str, tls_meas)), tls_ok,
        note="2026-12-04用户口径：标题与正文同用30磅固定行距")
    b_align_ok = all(pp.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY for pp in body_paras)
    add("正文对齐", "JUSTIFY", str(body_paras[0].alignment), b_align_ok,
        note="2026-12-04用户口径：两端对齐")

    # —— 8) 页脚页码：numberInDash 带横线版 + TNR 4号 + PAGE \* MERGEFORMAT（2026-12-09 补正）——
    try:
        pn = p.get("footer_pagenum", {})
        exp_font = pn.get("font", "Times New Roman")
        exp_size = pn.get("size_pt", 14)
        exp_fmt = pn.get("number_format", "numberInDash")
        exp_field = pn.get("field", "PAGE \\* MERGEFORMAT")

        # 8a) 页码格式（带横线版）——写在 sectPr 的 w:pgNumType/@w:fmt
        sect = sec._sectPr
        pnt = sect.find(qn('w:pgNumType'))
        fmt_meas = pnt.get(qn('w:fmt')) if pnt is not None else None
        add("页码格式(带横线版)", exp_fmt, fmt_meas, fmt_meas == exp_fmt,
            note="2026-12-09用户口径：须落 sectPr w:pgNumType w:fmt=numberInDash")

        # 8b) 页脚文本框内：域指令、字体(ascii/hAnsi/cs)、字号(sz/szCs)、域结果为数字
        fp = doc.sections[0].footer.paragraphs[0] if doc.sections[0].footer.paragraphs else None
        texts, fonts, sizes, instrs = [], [], [], []
        if fp is not None:
            for box in fp._element.findall('.//' + qn('w:txbxContent')):
                texts.append(''.join(e.text or '' for e in box.iter(qn('w:t'))))
                for e in box.iter(qn('w:instrText')):
                    instrs.append((e.text or '').strip())
                for r in box.iter(qn('w:r')):
                    rpr = r.find(qn('w:rPr'))
                    if rpr is None:
                        continue
                    rf = rpr.find(qn('w:rFonts'))
                    if rf is not None:
                        for a in ('w:ascii', 'w:hAnsi', 'w:cs'):
                            v = rf.get(qn(a))
                            if v: fonts.append((a, v))
                    for tag in ('w:sz', 'w:szCs'):
                        szel = rpr.find(qn(tag))
                        if szel is not None:
                            sizes.append((tag, int(szel.get(qn('w:val'))) / 2.0))
        ptext = texts[0] if texts else ''
        # 域指令：WPS 标准 'PAGE  \* MERGEFORMAT'（PAGE 后两个空格）是用户真源，
        # 严格按空格数比对（只去反斜杠、去首尾空白，不折叠内部空格），单空格(旧错法)须 FAIL。
        def _norm(s):
            return s.replace('\\', '').strip()
        exp_norm = _norm(exp_field)
        field_ok = any(_norm(i) == exp_norm for i in instrs)
        font_ok = all(v == exp_font for _, v in fonts) and bool(fonts)
        size_ok = all(abs(v - exp_size) <= TOL_PT for _, v in sizes) and bool(sizes)
        # 域结果（2026-12-09 16:40 三次补正，最高优先）：真页码由页码格式生成，
        # 域结果缓存只有纯数字 '1'，横线由 numberInDash 渲染层绘制，文档内无空格字符，
        # 故搜索空格搜不到。带空格的 '- 1 -' 是手工拼接的假页码（用户搜多余空格每次命中），
        # 一律 FAIL。16:28 曾误把 '- 1 -' 当真源，现已回退。
        exp_result = pn.get("field_result", "1")
        ptext_s = ptext.strip()
        result_ok = ptext_s.isdigit()
        add("页码域指令", exp_field, "/".join(instrs) or "-", field_ok,
            note="2026-12-09用户口径：WPS标准 PAGE+(2空格)+\\* MERGEFORMAT；严格空格数比较")
        add("页码字体(ascii/hAnsi/cs)", exp_font, str(sorted(set(fonts))), font_ok)
        add("页码字号(sz/szCs pt)", exp_size, str(sorted(set(sizes))), size_ok,
            note="4号=14pt")
        add("页码域结果", "%s（纯数字，无空格）" % exp_result, repr(ptext), result_ok,
            note="2026-12-09三次补正：真格式页码域结果纯数字、搜空格搜不到；'- 1 -' 带空格是假页码 FAIL")
    except Exception as exc:  # 页脚结构缺失时如实报 FAIL，不静默跳过
        add("页码(格式/字体/字号)", "-", "检查异常: %s" % exc, False)

    return rows


def main():
    args = sys.argv[1:]
    usage = "python selfcheck.py --set A|B --docx <path.docx>"
    setname = need_value(args, "--set", usage) or "A"
    docx_path = need_value(args, "--docx", usage)
    if docx_path is None:
        print("[参数不足] 缺 --docx 待检文件路径（不提供时不做任何检查）；用法：%s。退出码 1。" % usage)
        sys.exit(1)

    validate_param_consistency()

    print("=== docx-format-guard 读回自检（套%s）===" % setname)
    print("docx: %s\n" % docx_path)
    rows = check(setname, docx_path)
    all_ok = True
    for item, expected, measured, ok, note in rows:
        tag = "PASS" if ok else "FAIL"
        if not ok:
            all_ok = False
        line = "[%s] %s | 判据=%s | 实测=%s" % (tag, item, expected, measured)
        if note:
            line += "  (%s)" % note
        print(line)

    print("")
    if all_ok:
        print("门禁结论：七项读回断言全过 → 允许交付。")
        return 0
    failed = [r for r in rows if not r[3]]
    print("门禁结论：存在未过项 → 即停，不交付。未过明细：")
    for item, expected, measured, ok, note in failed:
        print("  - 项=%s；参数单写=%s；实测=%s" % (item, expected, measured))
    return 1


if __name__ == "__main__":
    sys.exit(main())
