#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
docx-format-guard · 生成器
唯一取值来源：同目录 params.json（套 A 默认 / 套 B 变体）。
本脚本不写死任何字号、行距、边距——全部从参数单读。
用法：python gen_gongwen.py --set A|B --out <path.docx>
"""
import json, os, sys
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARAMS = os.path.join(SKILL_DIR, "scripts", "params.json")


def set_run_font(run, name, complex_script=False):
    """同时写 ascii/hAnsi 与 eastAsia，确保中文与西文字体一致（避免只写 ascii 导致中文丢字体）。
    complex_script=True 时补写 w:cs（页码等西文字段需要，2026-12-09 补正）。"""
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn('w:rFonts'))
    if rfonts is None:
        rfonts = rpr.makeelement(qn('w:rFonts'), {})
        rpr.append(rfonts)
    rfonts.set(qn('w:ascii'), name)
    rfonts.set(qn('w:hAnsi'), name)
    rfonts.set(qn('w:eastAsia'), name)
    if complex_script:
        rfonts.set(qn('w:cs'), name)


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


ALIGN_MAP = {"center": WD_ALIGN_PARAGRAPH.CENTER, "left": WD_ALIGN_PARAGRAPH.LEFT,
             "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}
RULE_MAP = {"EXACTLY": WD_LINE_SPACING.EXACTLY, "MULTIPLE": WD_LINE_SPACING.MULTIPLE,
            "AT_LEAST": WD_LINE_SPACING.AT_LEAST, "SINGLE": WD_LINE_SPACING.SINGLE}


def body_indent_fallback(p):
    """标题未单列缩进时回退到正文缩进值（2字符=32pt）。"""
    return p["body"]["first_line_indent_pt"]


def add_footer_pagenum(doc, sec, pn):
    """落盘页码（真源＝17家学院规划清稿中真格式样本＋用户2026-12-09 16:40揭示判据）：
    sectPr 写 numberInDash（带横线版，横线由格式渲染层绘制）；页脚 mc:AlternateContent
    双写文本框（wps:wsp DrawingML + v:shape VML）；域指令 PAGE+(2空格)+\\* MERGEFORMAT；
    域结果缓存值＝纯数字 '1'，文档内无空格字符——真页码搜空格搜不到，
    带空格的 '- 1 -' 是手工拼接假页码，禁止（16:28 曾误写，16:40 回退）。"""
    from docx.oxml import OxmlElement
    # 8a) 页码格式 numberInDash
    pnt = sec._sectPr.find(qn('w:pgNumType'))
    if pnt is None:
        pnt = OxmlElement('w:pgNumType')
        sec._sectPr.append(pnt)
    pnt.set(qn('w:fmt'), pn.get("number_format", "numberInDash"))
    # 8b) 页脚文本框内域
    font = pn.get("font", "Times New Roman")
    half_pt = str(int(round(pn.get("size_pt", 14) * 2)))
    field = pn.get("field", "PAGE  \\* MERGEFORMAT")
    result = pn.get("field_result", "1")
    rpr_xml = ('<w:rPr><w:rFonts w:hint="default" w:ascii="%s" w:hAnsi="%s" w:cs="%s"/>'
               '<w:sz w:val="%s"/><w:szCs w:val="%s"/></w:rPr>' % (font, font, font, half_pt, half_pt))
    from docx.oxml import parse_xml
    nsdec = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    def run_xml(inner):
        return '<w:r %s>%s%s</w:r>' % (nsdec, rpr_xml, inner)
    # 域 XML（DrawingML 与 VML 两份共用）
    field_xml = (
        run_xml('<w:fldChar w:fldCharType="begin"/>')
        + run_xml('<w:instrText xml:space="preserve"> %s </w:instrText>' % field)
        + run_xml('<w:fldChar w:fldCharType="separate"/>')
        + run_xml('<w:t>%s</w:t>' % result)
        + run_xml('<w:fldChar w:fldCharType="end"/>')
    )
    # VML 兼容分支（v:shape）
    vml_shape = (
        '<w:pict %s><v:shape xmlns:v="urn:schemas-microsoft-com:vml" id="_x0000_s2049" '
        'type="#_x0000_t202" style="position:absolute;left:0pt;height:18pt;width:30pt;'
        'mso-position-horizontal:center;mso-position-horizontal-relative:margin;'
        'mso-position-vertical:bottom;mso-position-vertical-relative:margin;z-index:-251657216" '
        'filled="t" fillcolor="#FFFFFF" stroked="f" coordsize="21600,21600">'
        '<v:textbox inset="0mm,0mm,0mm,0mm"><w:txbxContent><w:p %s>'
        '<w:pPr><w:pStyle w:val="24"/><w:jc w:val="center"/></w:pPr>' % (nsdec, nsdec)
        + field_xml
        + '</w:p></w:txbxContent></v:textbox></v:shape></w:pict>'
    )
    # DrawingML 分支（wps:wsp，WPS 保存产物，真源双重落盘）
    dml_shape = (
        '<wps:wsp %s xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/>'
        '<a:ext cx="1828800" cy="1828800"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        '<a:noFill/></wps:spPr><wps:txbx><w:txbxContent><w:p %s>'
        '<w:pPr><w:pStyle w:val="24"/><w:jc w:val="center"/></w:pPr>' % (nsdec, nsdec)
        + field_xml
        + '</w:p></w:txbxContent></wps:txbx></wps:wsp>'
    )
    shape = (
        '<mc:AlternateContent %s xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        '<mc:Choice Requires="wps">%s</mc:Choice>'
        '<mc:Fallback>%s</mc:Fallback></mc:AlternateContent>' % (nsdec, dml_shape, vml_shape)
    )
    fp = sec.footer.paragraphs[0]
    fp.add_run()._element.append(parse_xml(shape))


def build(setname, out):
    p = load(setname)
    doc = Document()
    sec = doc.sections[0]

    # —— 页面与页边距（只从参数单读）——
    pg = p["page"]
    sec.page_width = Cm(pg["w_cm"])
    sec.page_height = Cm(pg["h_cm"])
    sec.top_margin = Cm(pg["margin_top_cm"])
    sec.bottom_margin = Cm(pg["margin_bottom_cm"])
    sec.left_margin = Cm(pg["margin_left_cm"])
    sec.right_margin = Cm(pg["margin_right_cm"])

    # —— 文档标题（对齐/加粗均从参数单读，不硬编码）——
    t = doc.add_paragraph()
    align_key = p["title"].get("align", "center")
    if align_key not in ALIGN_MAP:
        print("[参数单] 未知对齐方式 '%s'，仅支持 %s。怎么办：修正 params.json 的 title.align。退出码 1。"
              % (align_key, "/".join(ALIGN_MAP)))
        sys.exit(1)
    t.alignment = ALIGN_MAP[align_key]
    t.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    t.paragraph_format.line_spacing = Pt(p["title"].get("line_spacing_pt", p["body"]["line_spacing_pt"]))
    t.paragraph_format.space_before = Pt(p["body"].get("space_before_pt", 0))
    t.paragraph_format.space_after = Pt(p["body"].get("space_after_pt", 0))
    rt = t.add_run("公文格式样例标题（套%s）" % setname)
    set_run_font(rt, p["title"]["font"])
    rt.font.size = Pt(p["title"]["size_pt"])
    rt.font.bold = bool(p["title"].get("bold", False))

    # —— 一级标题 / 二级标题（缩进均从参数单读，2026-12-09 补正）——
    h = doc.add_paragraph()
    h.paragraph_format.first_line_indent = Pt(p["heading1"].get("first_line_indent_pt",
                                                                 body_indent_fallback(p)))
    h.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    h.paragraph_format.line_spacing = Pt(p["body"]["line_spacing_pt"])
    h.paragraph_format.space_before = Pt(p["body"].get("space_before_pt", 0))
    h.paragraph_format.space_after = Pt(p["body"].get("space_after_pt", 0))
    rh = h.add_run("一、一级标题样例")
    set_run_font(rh, p["heading1"]["font"])
    rh.font.size = Pt(p["heading1"]["size_pt"])
    if "heading2" in p:
        h2 = doc.add_paragraph()
        h2.paragraph_format.first_line_indent = Pt(p["heading2"].get("first_line_indent_pt",
                                                                     body_indent_fallback(p)))
        h2.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        h2.paragraph_format.line_spacing = Pt(p["body"]["line_spacing_pt"])
        h2.paragraph_format.space_before = Pt(p["body"].get("space_before_pt", 0))
        h2.paragraph_format.space_after = Pt(p["body"].get("space_after_pt", 0))
        rh2 = h2.add_run("（一）二级标题样例")
        set_run_font(rh2, p["heading2"]["font"])
        rh2.font.size = Pt(p["heading2"]["size_pt"])

    # —— 正文（行距规则 + 首行缩进均从参数单读，不硬编码）——
    body = p["body"]
    rule_key = p.get("line_spacing_rule", "EXACTLY")
    if rule_key not in RULE_MAP:
        print("[参数单] 未知行距规则 '%s'，仅支持 %s。怎么办：修正 params.json 的 line_spacing_rule。退出码 1。"
              % (rule_key, "/".join(RULE_MAP)))
        sys.exit(1)
    for i in range(2):
        para = doc.add_paragraph()
        pf = para.paragraph_format
        para.alignment = ALIGN_MAP.get(body.get("align", "justify"), WD_ALIGN_PARAGRAPH.JUSTIFY)
        pf.first_line_indent = Pt(body["first_line_indent_pt"])
        # 坑1/坑3：固定值行距单位磅；rule 从参数单取（EXACTLY/MULTIPLE...），值用 Length(Pt)
        pf.line_spacing_rule = RULE_MAP[rule_key]
        pf.line_spacing = Pt(body["line_spacing_pt"])
        rb = para.add_run(
            "这是正文样例第%d段。公文正文采用仿宋_GB2312，首行缩进二字符，"
            "行距固定值二十八磅，用以验证读回自检能否如实取回字体、字号、行距与缩进。" % (i + 1)
        )
        # 坑2：插入段落不继承样式，必须显式设置 run.font，否则回读为默认字体
        set_run_font(rb, body["font"])
        rb.font.size = Pt(body["size_pt"])

    # —— 页码（2026-12-09 补正）——
    if "footer_pagenum" in p:
        add_footer_pagenum(doc, sec, p["footer_pagenum"])

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    doc.save(out)
    print("GENERATED set=%s -> %s" % (setname, out))


if __name__ == "__main__":
    usage = "python gen_gongwen.py --set A|B --out <path.docx>"
    args = sys.argv[1:]
    setname = need_value(args, "--set", usage) or "A"
    out = need_value(args, "--out", usage)
    if out is None:
        print("[参数不足] 缺 --out 输出路径（不提供时不落任何文件）；"
              "用法：%s。退出码 1。" % usage)
        sys.exit(1)
    build(setname, out)
