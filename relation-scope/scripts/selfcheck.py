#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
relation-scope 输出自检器

用法：
    python3 scripts/selfcheck.py <报告文件.md>

作用：把「输出铁律 + 输出骨架 + 置信度规范」从条文变成可执行的门禁。
不通过则退出码 1——可直接挂进任何"报告写完先自检"的流程。

检查项：
  1. 禁词零命中（脚手架不外露）
  2. 输出骨架六节齐全
  3. 「多出来的一层」每条都答了"相对于谁的常态 + 偏离多少"
  4. 「多出来的一层」每条都带置信度
  5. 「证不了」节不含方向性表述（不可判定就两端都不给方向）
  6. 置信度标注存在且在「先说结论」段内
  7. 不含绝对化表述

通用规则，不含任何具体人物、关系或情节。
"""

import re
import sys

# ── 规则参数 ────────────────────────────────────────────────

BANNED = [
    "框架", "纪律 #", "纪律#", "维度 ", "事实层", "推断层",
    "本 Skill", "本技能", "relation-scope", "RelationScope",
    "四通道", "等字诀", "双轨", "单向阀", "做而不述", "模块 H",
    "SKILL.md", "EXTENSIONS",
]

SKELETON = [
    "先说结论", "两边各自的常态", "哪些是真的多出来的一层",
    "哪些证不了", "你在其中的位置", "接下来能做什么",
]

# 方向性表述：判为不可判定后不应再出现
DIRECTIONAL = ["略偏", "更像是", "倾向于", "稍偏", "有点偏向", "偏向于"]

# 绝对化表述
ABSOLUTE = ["一定", "必然", "肯定是", "显然是", "毫无疑问", "一定会", "必然是"]


def _section(text, title, stop_titles):
    """截取某节正文（到下一个 ## 为止）。找不到返回空串。"""
    if f"## {title}" not in text:
        return ""
    body = text.split(f"## {title}", 1)[1]
    for stop in stop_titles:
        if f"## {stop}" in body:
            body = body.split(f"## {stop}", 1)[0]
            break
    return body


def _has_rating(seg):
    """判断一段结论是否带**实际置信度标注**。

    为什么不用子串："置信度已省略""置信度不详""置信度待补"都含"置信度"三个字，
    子串判定会把声明缺失当成已标注（实测漏放）。判据：置信度后紧跟 高/中/低
    （容忍 markdown 加粗与连写，如 "置信度：**低**"、"置信度中等"）。
    """
    return bool(re.search(r"置信度[:：]?\s*\**[高中低]\**", seg))


def _body_only(text):
    """只取正文六节（第一个 ## 到文末）。抬头、元信息、署名不计入门禁。

    为什么需要：禁词查的是"脚手架不外露"，指报告正文里不该出现方法名；
    文件抬头写技能名/版本号是交付惯例，不是脚手架外露。
    误报会让门禁在合规报告上报警，使用者就会学会忽略它——门禁一旦被忽略就等于没有。
    """
    m = re.search(r"^## ", text, re.M)
    return text[m.start():] if m else text


def check(text):
    results = []

    def add(name, ok, detail=""):
        results.append((name, ok, detail))

    # 1 禁词（只查正文六节，抬头不计）
    body_only = _body_only(text)
    hits = {w: body_only.count(w) for w in BANNED if body_only.count(w)}
    add("禁词零命中", not hits, hits if hits else "")

    # 2 骨架六节
    heads = re.findall(r"^## (.+)$", text, re.M)
    missing = [s for s in SKELETON if not any(s in h for h in heads)]
    add("输出骨架六节齐全", not missing, f"缺: {missing}" if missing else f"实到 {len(heads)} 节")

    # 3/4 多出来的一层
    dev = _section(text, "哪些是真的多出来的一层",
                   ["哪些证不了", "你在其中的位置", "接下来能做什么"])
    # 采集档位允许"本节不出"：无 F1／F2 且材料内部凑不出前后对比时，正文要求不出偏离节。
    # 此时豁免条目检查，但必须写明缺什么——只写"不出"不写缺什么，等于空转，照样判错。
    _NO_DEV = re.compile(r"本节不出|这一节不出|不出偏离|暂无偏离可判|不判偏离")
    if _NO_DEV.search(dev):
        told_gap = any(k in dev for k in ("缺", "F1", "F2", "端点", "参照", "常态"))
        add("多出来的一层：端点齐全", told_gap,
            "已按采集档位声明不出，且写明缺什么" if told_gap
            else "声明不出但未写明缺什么（须点名 F1／F2 或端点）")
        add("多出来的一层：置信度齐全", told_gap, "同上（豁免）" if told_gap else "同上")
        items = []
    else:
        items = [b for b in re.split(r"\n\*\*(?=\d\. )", dev) if re.match(r"^\d\. ", b)]
    if not _NO_DEV.search(dev) and not items:
        add("多出来的一层：端点齐全", False, "未识别到条目（是否用了 **N. 标题** 格式？）")
        add("多出来的一层：置信度齐全", False, "同上")
    elif items:
        bad_ep = [i + 1 for i, b in enumerate(items)
                  if not ("相对于" in b and "偏离" in b)]
        add("多出来的一层：端点齐全", not bad_ep,
            f"缺端点: 第{bad_ep}条" if bad_ep else f"{len(items)} 条全过")
        bad_cf = [i + 1 for i, b in enumerate(items) if not _has_rating(b)]
        add("多出来的一层：置信度齐全", not bad_cf,
            f"缺置信度: 第{bad_cf}条" if bad_cf else f"{len(items)} 条全过")

    # 5 证不了节不递方向
    unk = _section(text, "哪些证不了", ["你在其中的位置", "接下来能做什么"])
    if not unk.strip():
        add("证不了节：不递方向", False, "该节为空或缺失")
    else:
        bad = [w for w in DIRECTIONAL if w in unk]
        add("证不了节：不递方向", not bad, f"命中: {bad}" if bad else "")

    # 6 置信度存在
    cf = re.findall(r"置信度[^，。；\n]*", text)
    add("置信度标注存在", len(cf) >= 3, f"{len(cf)} 处")
    concl = _section(text, "先说结论", ["两边各自的常态"])
    # 结论段有两种体裁：bullet 列表 / 自然段落。
    # 只认 bullet 会让段落体裁退化成"整段有一处即过"——实测抓到过漏放，
    # 段落里删掉其中一条的置信度仍放行。故两种体裁都逐条判。
    # bullet 判定：前缀后必须跟空白。否则 markdown 加粗段（**xxx**）会被
    # startswith("*") 误认成 bullet，使段落逐条判静默失效（实测漏放）。
    bullets = [l.strip() for l in concl.splitlines()
               if re.match(r'^[-·•]\s', l.strip()) or re.match(r'^\*\s', l.strip())]
    summary = re.search(r"(以上[^\n]{0,24}置信度|置信度均为|统一置信度)", concl)
    if not bullets:
        paras = [p.strip() for p in re.split(r"\n\s*\n", concl) if p.strip()]
        # 段落体裁：每个自然段算一条结论（段落多于 1 段时才逐条判）
        if len(paras) > 1:
            missing = [i + 1 for i, p in enumerate(paras) if not _has_rating(p)]
            ok_c = (not missing) or bool(summary)
            note = f"第{missing}条由汇总句覆盖" if (missing and summary) else (
                f"缺置信度: 第{missing}条" if missing else f"{len(paras)} 段全过")
            add("先说结论带置信度", ok_c, note)
        else:
            ok_c = _has_rating(concl)
            add("先说结论带置信度", ok_c, "" if ok_c else "结论段无置信度")
    else:
        missing = [i + 1 for i, b in enumerate(bullets) if not _has_rating(b)]
        ok_c = (not missing) or bool(summary)
        note = ""
        if missing and summary:
            note = f"第{missing}条由汇总句覆盖"
        elif missing:
            note = f"缺置信度: 第{missing}条"
        add("先说结论带置信度", ok_c, note)

    # 7 绝对化（排除指向未来的祈使句：只查对材料的断言）
    # 判据：绝对化要防的是"把推断说成定论"，针对的是**对材料的判断**。
    # "下次一定先看分布形状"是给未来的动作建议，不是对材料的断言，不该报警。
    # 排除法：命中词前 6 字内出现「下次/以后/今后/将来/记得/务必/请」，视为祈使句。
    FUTURE_MARKERS = ("下次", "以后", "今后", "将来", "记得", "务必", "请")
    abs_hits = []
    for w in ABSOLUTE:
        for m in re.finditer(re.escape(w), text):
            ctx = text[max(0, m.start() - 6):m.start()]
            if any(k in ctx for k in FUTURE_MARKERS):
                continue
            abs_hits.append(w)
            break
    abs_hits = sorted(set(abs_hits))
    add("无绝对化表述", not abs_hits, f"命中: {abs_hits}" if abs_hits else "")

    return results


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = sys.argv[1]
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        print(f"读取失败: {e}")
        return 2
    except UnicodeDecodeError as e:
        # 非 UTF-8（GBK/GB18030 的聊天导出、Word 另存的 txt 都会这样）——
        # 原始码错误，不是崩溃理由：报位置 + 给可执行的转码命令，退出码与"读取失败"一致。
        print(f"读取失败: 文件不是 UTF-8 编码（{e.encoding} 解码在第 {e.start} 字节失败）")
        print("处置：先转码再自检，例：iconv -f GB18030 -t UTF-8 原文件.md > 报告.md")
        return 2

    results = check(text)
    passed = True
    print("── relation-scope 输出自检 ──")
    for name, ok, detail in results:
        print(f"  {'✓' if ok else '✗'} {name} {detail}")
        if not ok:
            passed = False
    print("─────────────────────────────")
    print("结果:", "全部通过" if passed else "有未过项")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
