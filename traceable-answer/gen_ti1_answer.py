# -*- coding: utf-8 -*-
"""
题目1答卷生成程序
从《题目1（需选取6项）.docx》中选取6个优质案例，统一体例优化后
生成带"原文出处标注"与"补充修改标注"的Word答卷，输出至当前目录。

标注体系：
  正文黑字 = 原文内容（含压缩改写）
  正文红字 = 补充完善的新增内容
  蓝色楷体 = 出处说明与修改说明（非答卷正文，正式提交时删除）
"""
import sys, json, tempfile
from pathlib import Path

try:
    from docx import Document
    from docx.shared import Pt, Mm, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml.ns import qn
    from docx.opc.exceptions import PackageNotFoundError
    _DOCX_ERR = None
except ImportError as _e:  # 依赖缺失不静默降级，main 统一报 E_DEP_MISSING
    _DOCX_ERR = _e
    Document = Pt = Mm = RGBColor = None
    WD_ALIGN_PARAGRAPH = WD_LINE_SPACING = WD_TABLE_ALIGNMENT = qn = None
    PackageNotFoundError = type('PackageNotFoundError', (Exception,), {})

SRC = r'脱敏源文稿.docx'
OUT = r'样例答卷-分要素版.docx'

# 错误码 → 退出码（一一对应，消息均不带 traceback）
ERR_EXIT = {'E_DEP_MISSING': 4, 'E_SRC_NOT_FOUND': 2, 'E_OUT_LOCKED': 3,
            'E_KEY_NOT_FOUND': 5, 'E_CASE_FILE': 6}
# 提交版去蓝核扫兜底：内部守护码，不占 ERR_EXIT 五项契约，仅在核扫异常时非零退出
SUBMIT_SCAN_EXIT = 7


class SubmitBlueLeftError(Exception):
    """提交版去蓝读回核扫仍发现蓝色 run（内部守护，非 ERR_EXIT 五项契约）。"""

HERE = Path(__file__).resolve().parent
BLACK = RGBColor(0, 0, 0) if RGBColor else None
RED = RGBColor(0xC0, 0x00, 0x00) if RGBColor else None
BLUE = RGBColor(0x1F, 0x4E, 0x79) if RGBColor else None

# ---------------- 案例数据 ----------------
# body: [(要素标签, [(文字, 'n'=原文/'a'=新增), ...]), ...]
CASES = [
    dict(
        no='案例一',
        title='稀土发光多维度光学编码研究——青年教师甲',
        teacher='甲',
        field='稀土发光材料（理学）',
        key='甲获批的国家自然科学基金面上项目',
        core='获批国家自然科学基金面上项目1项',
        body=[
            ('主要研究方向', [
                ('面向光学信息加密与防伪领域对更高容量、更强安全性编码的迫切需求，开展稀土发光多维度光学编码研究：设计制备具有多层核壳结构的稀土纳米晶，通过空间分区掺杂精准操控能量传递路径；发展外场激励下的动态发光调控策略；集成发光颜色、强度、寿命及空间分布等多重光学参数，构建全新的多维度光学编码与防伪技术体系，解决单一光谱维度编码容量有限、易被仿冒的关键科学问题。', 'n'),
            ]),
            ('培育过程', [
                ('在团队该培育专项的持续培育下，该教师完成项目前期探索与可行性验证。经费重点支持其在复杂纳米结构可控合成、时间分辨光谱测试以及原型器件搭建等方面开展初步工作，使其积累关键实验数据，凝练出明确的科学问题与研究思路。', 'n'),
            ]),
            ('研究成果', [
                ('依托前期积累，独立申报并成功获批国家自然科学基金面上项目“稀土发光多维度光学编码研究”。', 'n'),
            ]),
            ('社会影响', [
                ('研究成果有望为新一代高安全光学防伪与多路生物检测技术提供核心材料方案，并标志着团队稀土发光研究从基础性质研究迈向面向国家重大需求的应用基础研究。', 'n'),
            ]),
            ('培育前后对比', [
                ('从参与团队课题的科研骨干，成长为能够独立主持前沿方向国家级项目的课题负责人。', 'n'),
            ]),
        ],
        mods=[
            '体例统一：将原文重组为“主要研究方向—培育过程—研究成果—社会影响—培育前后对比”五要素体例（{N}个案例统一执行，下同）；',
            '压缩删减：删去原文中研究内容、创新性等段落中的重复表述，全文压缩至500字以内；',
            '语句整合：“社会影响”段由原文结尾两处表述整合改写，其余内容均出自原文；',
            '案例标题为编写时自拟（各案例同）。',
        ],
    ),
    dict(
        no='案例二',
        title='冶金危废稳定化处理研究——青年教师乙',
        teacher='乙',
        field='冶金环保（环境工程）',
        key='培育青年教师乙提升科研创新能力',
        core='获批国家自然科学基金面上项目1项，发表SCI论文3篇',
        body=[
            ('主要研究方向', [
                ('聚焦冶金环保领域“冶金含砷危废稳定化”核心方向，研发基于臭葱石结晶的高效固砷技术。', 'n'),
            ]),
            ('培育过程', [
                ('培育前，该教师研究方向尚未聚焦，在危废处理领域缺乏系统性科研积累。培育过程中，依托该培育专项提供前期研究经费，支持其开展冶金含砷危废稳定化预实验研究，明确核心技术攻关方向；组织环境工程学科带头人开展一对一指导，协助优化实验方案、梳理研究逻辑；搭建学术交流平台，助力其把握学科前沿动态。', 'n'),
            ]),
            ('研究成果', [
                ('创新性利用磁铁矿尾矿缓释Fe³⁺并结合电石渣中和，实现砷固化率97.29%，出水重金属浓度达标；系统揭示pH与硫酸根对砷迁移转化的调控机制，阐明臭葱石稳定化形成的关键条件。本年度发表SCI论文3篇，成功获批国家自然科学基金面上项目。', 'n'),
            ]),
            ('社会影响', [
                ('为冶金行业危废无害化处理提供重要技术支撑，提升了团队在冶金环保领域的学术影响力。', 'n'),
            ]),
            ('培育前后对比', [
                ('从研究方向不聚焦、缺乏系统性积累，', 'n'),
                ('成长为攻克行业关键技术难题、能够独立主持国家级项目的青年科研骨干。', 'a'),
            ]),
        ],
        mods=[
            '体例统一（同案例一）；',
            '压缩改写：原文成果、过程表述按五要素归类整理，文字适度精简；',
            '补充完善：“培育前后对比”末句为在原文基础上归纳新增（正文红色标注）；',
            '案例标题为编写时自拟。',
        ],
    ),
    dict(
        no='案例三',
        title='建筑遗产数字化保护研究——青年教师丙',
        teacher='丙',
        field='建筑遗产数字化保护（工科）',
        key='依托某专项培育经费对青年教师丙开展连续培育',
        core='省级项目1项、SCI/AHCI论文1篇、横向转化30万元',
        body=[
            ('主要研究方向', [
                ('建筑遗产数字化保护。', 'n'),
            ]),
            ('培育过程', [
                ('培育前，其研究兴趣明确但缺乏稳定的项目链条与可验证的阶段成果。团队依托某专项培育经费对其开展连续培育：经费用于外业调研与数据采集、三维建模与纹理误差控制实验、展示平台原型开发与测试、成果凝练与学术交流等关键环节，并通过“周例会研讨—阶段性评审—结题成果包”机制，推进其形成可复用的研究方法与产出。', 'n'),
            ]),
            ('研究成果', [
                ('获批省级科研项目1项（某省级科研项目），发表SCI/AHCI期刊论文1篇（某国际期刊），并实现产学研转化突破：签订横向合作经费30万元（已到账17万元）。', 'n'),
            ]),
            ('社会影响', [
                ('参与完成服务民族地区地方项目——某地区古建筑遗址测绘与数字化展示，形成测绘制图、实测报告与数字化展示成果，支撑地方文化遗产保护与展示利用。', 'n'),
            ]),
            ('培育前后对比', [
                ('实现从“个人研究探索”到“项目—论文—转化—地方服务”闭环的能力跃升。', 'n'),
            ]),
        ],
        mods=[
            '体例统一（同案例一）；',
            '原文表述已较完整规范，仅作要素归类、语句顺序调整与个别文字压缩，未新增实质性内容；',
            '案例标题为编写时自拟。',
        ],
    ),
    dict(
        no='案例四',
        title='食品功能因子递送研究——青年教师丁',
        teacher='丁',
        field='食品科学',
        key='青年教师丁，入职初期进入某高校某学院任教',
        core='获批国家自然科学基金青年项目1项、发表SCI一区论文1篇',
        body=[
            ('主要研究方向', [
                ('食品功能因子稳态化靶向递送。', 'n'),
            ]),
            ('培育过程', [
                ('该教师入职初期入职，初期科研方向较为模糊、成果相对较少，缺乏独立承担科研项目的经验。团队基于在食品营养与功能活性物质领域的长期积累，引导其将个人研究基础与团队优势相结合，确定食品功能因子稳态化靶向递送为主要研究方向。在该培育专项资助下，其围绕功能因子递送体系构建的关键科学问题开展系统研究，提出具有创新性的制备技术和优化策略。', 'n'),
            ]),
            ('研究成果', [
                ('培育期间在国际知名学术期刊发表中科院SCI一区论文1篇，得到同行专家认可与好评；成功获批国家自然科学基金青年科学基金项目1项，为其系统深入开展研究、构建自主研究体系提供有力支撑。', 'n'),
            ]),
            ('社会影响', [
                ('研究成果为食品功能因子高效递送与功能食品精准设计提供理论依据和技术支撑，助力食品科学与工程学科建设和健康食品产业创新发展。', 'a'),
            ]),
            ('培育前后对比', [
                ('从科研方向模糊、成果有限的入职新人，成长为研究方向明确、能够独立承担国家级项目的科研骨干。', 'n'),
            ]),
        ],
        mods=[
            '体例统一（同案例一）；',
            '补充完善：原文缺少“社会影响”要素，新增相关表述（正文红色标注）；',
            '压缩删减：入职背景与方向确定过程表述予以精简；',
            '案例标题为编写时自拟。',
        ],
    ),
    dict(
        no='案例五',
        title='边疆地区特色产业富民效应研究——青年教师戊、己',
        teacher='戊、己',
        field='边疆民族地区经济（人文社科）',
        key='团队负责人X教授建立了系统化的青年教师培养机制',
        core='参与获批国家社科基金项目1项、省社科基金项目1项',
        body=[
            ('主要研究方向', [
                ('边疆民族地区特色产业发展与乡村振兴。', 'n'),
            ]),
            ('培育过程', [
                ('团队负责人X教授建立系统化的青年教师培养机制，设立专项研究基金，支持戊、己等青年教师开展边疆地区特色产业与乡村振兴方向的深度研究，资助其前往某边疆地区和某满族自治县开展长期田野调查和实地考察，获取第一手研究资料；实施“选题聚焦—方法指导—成果凝练”阶段培育模式，组织其深度参与国家社科基金项目申报准备和研究工作。', 'n'),
            ]),
            ('研究成果', [
                ('团队成功获批2025年国家社科基金项目“边疆地区特色产业富民效应研究”，戊、己作为项目核心成员全程参与研究设计和实施；同时获批某省社科基金项目“某满族自治县乡村旅游助力共同富裕研究”，实现国家级和省级项目双重突破。', 'n'),
            ]),
            ('社会影响', [
                ('研究成果直接服务东北边疆地区特色产业富民和乡村旅游助力共同富裕的地方实践，为相关决策提供理论支撑。', 'a'),
            ]),
            ('培育前后对比', [
                ('青年教师从项目参与者成长为能够独立承担重要研究任务的学术骨干；团队从主要承担省级项目发展为能够承担国家级项目，科研经费较2024年度增长显著。', 'n'),
            ]),
        ],
        mods=[
            '体例统一（同案例一）；',
            '补充完善：原文未明确“社会影响”表述，新增相关内容（正文红色标注）；',
            '压缩删减：删去与题目关联较弱的团队整体性表述，突出青年教师个人培育主线；',
            '案例标题为编写时自拟。',
        ],
    ),
    dict(
        no='案例六',
        title='边疆地区政策效能评估研究——青年教师庚',
        teacher='庚',
        field='边疆治理（人文社科）',
        key='庚教师作为“某民族地区发展研究”学科团队的青年学者',
        core='获批辽宁省社科规划基金青年项目等省级项目2项',
        body=[
            ('主要研究方向', [
                ('固边兴边富民政策效能评估（边疆民族地区经济治理）。', 'n'),
            ]),
            ('培育过程', [
                ('该教师加入团队前，主要从事区域经济政策相关的零散化研究，缺乏系统性学术规划与核心研究方向。获得该培育专项资助后，团队负责人Y教授结合其研究基础与团队“某民族地区发展”核心方向，为其制定“边疆民族地区经济协同发展机制”专项培育计划；业务费重点支持其开展边疆若干省区实地调研，引导其明确“固边兴边富民政策效能评估”研究子方向。', 'n'),
            ]),
            ('研究成果', [
                ('2025年成功获批某省社科规划基金青年项目1项、某省级课题1项。', 'n'),
            ]),
            ('社会影响', [
                ('研究成果服务边疆民族地区经济治理和固边兴边富民战略需求，学术影响力显著提升。', 'a'),
            ]),
            ('培育前后对比', [
                ('科研项目申报从2024年的0项提升至2025年的2项，研究方向从分散化转向聚焦边疆民族地区经济治理领域，', 'n'),
                ('实现从“零散研究”到“方向聚焦、持续产出”的转变。', 'a'),
            ]),
        ],
        mods=[
            '体例统一（同案例一）；',
            '补充完善：新增“社会影响”表述及培育前后对比末句归纳性总结（正文红色标注）；',
            '语句修正：修正原文口语化及个别重复表述；',
            '案例标题为编写时自拟。',
        ],
    ),
]


# ---------------- 源稿读取（docx / txt 双通道） ----------------
def read_source_paragraphs(src_path):
    """读源稿段落文本：.docx 用 python-docx；.txt 直接按行。
    文件不存在抛 FileNotFoundError；docx 损坏抛 PackageNotFoundError（交给 main 映射）。"""
    p = Path(src_path)
    if not p.is_file():
        # 相对路径锚定脚本目录；docx 缺失时回退同名 .txt 夹具（发布包不含 docx）
        alt = HERE / p.name
        if alt.is_file():
            p = alt
        elif p.suffix.lower() == '.docx' and p.with_suffix('.txt').is_file():
            p = p.with_suffix('.txt')
        elif (HERE / Path(src_path)).with_suffix('.txt').is_file():
            p = (HERE / Path(src_path)).with_suffix('.txt')
        else:
            raise FileNotFoundError('源稿不存在：%s（已试脚本同目录同名文件与同名 .txt 夹具）' % src_path)
    if p.suffix.lower() == '.txt':
        return [ln.strip() for ln in p.read_text(encoding='utf-8').splitlines() if ln.strip()]
    doc = Document(str(p))
    return [x.text.strip() for x in doc.paragraphs if x.text.strip()]


# ---------------- 校验原文出处（案例序号） ----------------
def locate_case_numbers(paragraphs, cases):
    """按'案例：'标记分段，定位每个所选案例序号并抽起句；返回 (定位表, 源案例总数)。"""
    blocks = []          # (case_no, text)
    cur = 0
    for t in paragraphs:
        if not t:
            continue
        if t.startswith('案例：'):   # 排除"案例名称："等标题行，仅统计"案例："分隔标记
            cur += 1
        blocks.append((cur, t))
    total = cur
    result = {}
    for c in cases:
        hit = [(no, t) for no, t in blocks if c['key'] in t]
        if not hit:
            raise LookupError(f"未在原文中定位到案例：{c['no']} {c['key']}")
        no, t = hit[0]
        start = t[:26]
        result[c['no']] = (no, start)
    return result, total


# ---------------- 排版工具 ----------------
def set_run(run, font, size, bold=False, color=BLACK):
    run.font.name = font
    run._element.rPr.rFonts.set(qn('w:eastAsia'), font)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color


def add_title(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run(p.add_run(text), '黑体', 22, bold=True)
    p.paragraph_format.space_after = Pt(12)


def add_body_para(doc, segments, indent=True):
    """segments: [(text, 'n'|'a', bold_label or None), ...]"""
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    pf.line_spacing = Pt(30)
    if indent:
        pf.first_line_indent = Pt(32)   # 仿宋16号两字符
    for text, kind, label in segments:
        if label:
            set_run(p.add_run(label), '黑体', 16, bold=True)
        color = RED if kind == 'a' else BLACK
        set_run(p.add_run(text), '仿宋', 16, color=color)
    return p


def add_note(doc, text, prefix=None, size=12):
    """蓝色楷体标注段（出处/修改说明）"""
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    pf.line_spacing = Pt(20)
    pf.space_before = Pt(2)
    pf.space_after = Pt(6)
    if prefix:
        set_run(p.add_run(prefix), '楷体', size, bold=True, color=BLUE)
    set_run(p.add_run(text), '楷体', size, color=BLUE)
    return p


def add_case_heading(doc, text):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    pf.line_spacing = Pt(30)
    pf.space_before = Pt(12)
    pf.space_after = Pt(4)
    set_run(p.add_run(text), '黑体', 16, bold=True)


def build(paragraphs, total_src, cases, submit=False):
    located, total = locate_case_numbers(paragraphs, cases)
    n_pick = len(cases)

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)   # A4
    sec.top_margin = sec.bottom_margin = Mm(25.4)
    sec.left_margin = sec.right_margin = Mm(31.7)

    # 主标题
    add_title(doc, '该培育专项培育支持青年教师提升科研创新能力代表性典型性案例')

    # 题目说明
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    p.paragraph_format.line_spacing = Pt(24)
    set_run(p.add_run('题目：'), '黑体', 14, bold=True)
    set_run(p.add_run(f'请列举所在学校{n_pick}项在本年度该培育专项组织实施中，培育支持青年教师提升科研创新能力的'
                      '代表性典型性案例：明确主要研究方向、研究成果、社会影响以及培育前后对比等内容'
                      '（案例应与该培育专项支持有直接关联性，写明培育的过程）。（每个案例不超过500字）'), '仿宋', 14)

    # 编制与标注说明（候选数/选取数由数据计算，换题不留旧数字）
    add_note(doc, f'本答卷从原文稿{total}个候选案例中选取{n_pick}个，选取标准：①要素完整'
                  '（研究方向、培育过程、研究成果、社会影响、培育前后对比五要素齐备或易于补全）；'
                  '②与该培育专项支持直接关联、培育过程清晰；③成果标志性突出（国家级项目、高水平论文、横向转化等）；'
                  '④学科代表性（覆盖理学、工学、食品科学、人文社科）。', prefix='【编制说明】')
    add_note(doc, '正文黑字为原文内容（含压缩改写）；红字为补充完善的新增内容；'
                  '本段及各案例后的蓝色楷体说明（出处、修改说明）为编写标注，非答卷内容，正式提交时删除。', prefix='【标注体系】')

    # 案例总览表
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    cn = {3: '三', 4: '四', 5: '五', 6: '六', 7: '七', 8: '八'}
    set_run(p.add_run(f'{cn.get(n_pick, n_pick)}项案例总览'), '黑体', 16, bold=True)
    table = doc.add_table(rows=1 + n_pick, cols=6)
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    headers = ['序号', '案例（自拟标题）', '青年教师', '主要研究方向', '原文稿出处', '标志性成果']
    widths = [Mm(10), Mm(42), Mm(16), Mm(24), Mm(21), Mm(33)]  # 合计 146mm ≤ A4 可用 146.6mm
    for j, h in enumerate(headers):
        cell = table.rows[0].cells[j]
        cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run(cell.paragraphs[0].add_run(h), '黑体', 11, bold=True)
    for i, c in enumerate(cases, start=1):
        row = table.rows[i]
        vals = [c['no'].replace('案例', ''), c['title'].split('——')[0], c['teacher'],
                c['field'], f"第{located[c['no']][0]}个案例", c['core']]
        for j, v in enumerate(vals):
            cell = row.cells[j]
            cell.paragraphs[0].paragraph_format.line_spacing = Pt(16)
            set_run(cell.paragraphs[0].add_run(v), '仿宋', 11,
                    bold=(j == 0))
    for j, w in enumerate(widths):
        for row in table.rows:
            row.cells[j].width = w

    # 各案例
    counts = {}
    for c in cases:
        case_no, start = located[c['no']]
        add_case_heading(doc, f"{c['no']}：{c['title']}")
        add_note(doc, f'原文稿第{case_no}个案例（“案例：”标题之后），正文起句为“{start}……”，'
                      f'本案例内容均取自该部分原文。', prefix='【原文出处】')
        n_chars = 0
        for label, segs in c['body']:
            n_chars += sum(len(t) for t, _ in segs) + len(label) + 2
            add_body_para(doc, [(t, k, f'【{label}】') for t, k in segs])
        counts[c['no']] = n_chars
        for i, m in enumerate(c['mods'], start=1):
            # 体例说明中的案例数用 {N} 占位，按本次选取数动态替换，换题不留旧数字
            add_note(doc, m.replace('{N}', str(n_pick)),
                     prefix='【修改说明%d】' % i if len(c['mods']) > 1 else '【修改说明】')

    Path(OUT).parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)

    if submit:
        submit_out = str(Path(OUT).with_name(Path(OUT).stem + '_提交版.docx'))
        strip_blue_and_save(doc, submit_out)
        print('提交版（已去蓝）：', submit_out)

    return counts, located, total


def iter_all_paragraphs(container):
    """遍历正文段落与表格（含嵌套）单元格段落——去蓝删除与读回核扫共用同一覆盖集。"""
    for para in container.paragraphs:
        yield para
    for table in container.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from iter_all_paragraphs(cell)


def strip_blue_and_save(doc, out_path):
    """删除所有蓝色楷体 run（含表格内），黑字与红字原样保留；
    删除去蓝后变空的正文段落（表格单元格内段落不动，避免破坏表格结构）；
    读回核扫断言蓝 run=0，覆盖正文＋表格。"""
    removed = 0
    for para in iter_all_paragraphs(doc):
        for run in list(para.runs):
            c = run.font.color
            if c is not None and c.rgb is not None and str(c.rgb) == str(BLUE):
                run._element.getparent().remove(run._element)
                removed += 1
    # 删空段：仅正文顶级段落，标题自身 space_before/space_after 已提供分段间距
    emptied = 0
    for para in list(doc.paragraphs):
        if not para.text.strip():
            para._element.getparent().remove(para._element)
            emptied += 1
    doc.save(out_path)
    # 核扫：读回提交版，覆盖正文＋表格，断言蓝 run=0
    chk = Document(out_path)
    remain = 0
    for para in iter_all_paragraphs(chk):
        for run in para.runs:
            c = run.font.color
            if c is not None and c.rgb is not None and str(c.rgb) == str(BLUE):
                remain += 1
    if remain:
        raise SubmitBlueLeftError('提交版仍有 %d 个蓝 run' % remain)
    print(f'  去蓝核扫：移除 {removed} 个蓝 run、{emptied} 个空段，读回剩余 0 个（OK，含表格）')


def main(argv=None):
    global OUT
    import argparse
    _stage = 'src'
    ap = argparse.ArgumentParser(description='从源 Word/TXT 文稿选取案例，生成分要素版三色标注答卷')
    ap.add_argument('--src', default=SRC, help='源稿路径（.docx 或 .txt；默认同目录 脱敏源文稿.docx，缺失自动用同名 .txt 夹具）')
    ap.add_argument('--out', default=OUT, help='输出答卷 docx 路径')
    ap.add_argument('--submit', action='store_true', help='另生成「*_提交版.docx」，移除全部蓝色出处/修改标注')
    ap.add_argument('--cases', help='替换案例数据的 JSON 文件（换题只改这个文件；结构同 CASES）')
    args = ap.parse_args(argv)

    if _DOCX_ERR is not None:
        print('E_DEP_MISSING: 缺少 python-docx，请运行 pip install python-docx（原错误：%s）' % _DOCX_ERR, file=sys.stderr)
        return ERR_EXIT['E_DEP_MISSING']

    OUT = args.out
    try:
        _stage = 'cases'
        cases = CASES
        if args.cases:
            cp = Path(args.cases)
            if not cp.is_file():
                cp = HERE / cp.name
            with open(cp, encoding='utf-8') as f:
                cases = json.load(f)
            if not isinstance(cases, list) or not cases:
                raise ValueError('cases.json 须为非空数组')

        _stage = 'src'
        paragraphs = read_source_paragraphs(args.src)
        _stage = 'out'
        counts, located, total = build(paragraphs, len(paragraphs), cases, submit=args.submit)
    except (PackageNotFoundError, FileNotFoundError) as e:
        if _stage == 'cases':
            print('E_CASE_FILE: 案例文件不存在或不可读：%s' % e, file=sys.stderr)
            return ERR_EXIT['E_CASE_FILE']
        if _stage == 'out':
            print('E_OUT_LOCKED: 输出路径不可写：%s' % e, file=sys.stderr)
            return ERR_EXIT['E_OUT_LOCKED']
        print('E_SRC_NOT_FOUND: %s' % e, file=sys.stderr)
        return ERR_EXIT['E_SRC_NOT_FOUND']
    except SubmitBlueLeftError as e:
        print('E_SUBMIT_BLUE_LEFT: %s' % e, file=sys.stderr)
        return SUBMIT_SCAN_EXIT
    except (PermissionError, OSError) as e:
        print('E_OUT_LOCKED: 输出路径不可写或被占用，请关闭已打开的 Word 或换 --out 路径：%s' % e, file=sys.stderr)
        return ERR_EXIT['E_OUT_LOCKED']
    except LookupError as e:
        print('E_KEY_NOT_FOUND: %s' % e, file=sys.stderr)
        return ERR_EXIT['E_KEY_NOT_FOUND']
    except (ValueError, json.JSONDecodeError, KeyError) as e:
        print('E_CASE_FILE: 案例数据文件有误：%s；若使用了 --cases：本脚本为分要素版，cases 的 body 须为 [(要素标签, [[文本,"n"/"a"],…]),…]；cases-示例.json 只适配单段版 gen_ti1_answer_v2.py，请勿直接传给本脚本' % e, file=sys.stderr)
        return ERR_EXIT['E_CASE_FILE']

    print('已生成：', OUT)
    print('\n各案例正文字数（含要素标签，要求≤500字）：')
    for no, n in counts.items():
        flag = 'OK' if n <= 500 else '!! 超字数'
        print(f'  {no}: {n} 字  {flag}')
    print('\n原文出处定位（源稿共 %d 个候选案例）：' % total)
    for no, (case_no, start) in located.items():
        print(f'  {no} -> 原文稿第{case_no}个案例（起句：{start}…）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
