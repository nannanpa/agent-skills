#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_view.py · 单文件 HTML 视图静态验收（Agent 使用盘点 · 验收第一层）

检查项：DOCTYPE／标签闭合配对／锚点缺失／关键数字命中／柱宽线性。

用法：
  python3 check_view.py <view.html> --numbers 113,242,47795
  python3 check_view.py <view.html> --numbers "113, 242" --bars "631.77:16556.27,8172.77:16556.27"

--bars 格式 "value:max" 逗号分隔，验每根柱 width% ≈ value/max×100（容差 0.15%）。
退出码：0 全过；1 有失败（逐条列出）；2 参数格式错（不抛栈）。
"""

import argparse
import re
import sys

TOLERANCE = 0.15
PAIR_TAGS = ["html", "head", "body", "div", "section", "table", "svg", "style"]
VOID_OK = {"head", "body"}  # 这些标签理论上必成对，但个别模板省写时单报不致命


def fail(msg, failures):
    failures.append(msg)


def check_doctype(s, failures):
    if not s.lstrip().lower().startswith("<!doctype html>"):
        fail("缺 <!DOCTYPE html>", failures)


def check_tags(s, failures):
    for t in PAIR_TAGS:
        o = len(re.findall(r"<" + t + r"[\s>]", s, re.I))
        c = len(re.findall(r"</" + t + r">", s, re.I))
        if o != c:
            fail(f"标签 <{t}> 不配对: open={o} close={c}", failures)


def check_anchors(s, failures):
    ids = set(re.findall(r'id="([^"]+)"', s))
    hrefs = set(re.findall(r'href="#([^"]+)"', s))
    missing = hrefs - ids
    if missing:
        fail(f"锚点缺失: {sorted(missing)}", failures)


def check_numbers(s, numbers, failures):
    for n in numbers:
        n = n.strip()
        if n and n not in s:
            fail(f"关键数字未命中: {n}", failures)


def parse_bars(items):
    """解析 --bars 每项 "值:上限"。

    格式错不许抛栈：这是用户手敲的参数，写错是常态，要人话提示 + 退出码 2
    （2026-12-12 修：原实现 `v, mx = item.split(":")` 遇缺冒号、非数字直接
    ValueError traceback，与"退出码区分结果"的设计不符）。
    """
    out = []
    for i, item in enumerate(items, 1):
        parts = item.split(":")
        if len(parts) != 2:
            print(f'[E2] --bars 第 {i} 项格式错："{item}"')
            print('     应为 "值:上限"，例：--bars "631.77:16556.27,8172.77:16556.27"')
            sys.exit(2)
        try:
            v, mx = float(parts[0]), float(parts[1])
        except ValueError:
            print(f'[E2] --bars 第 {i} 项含非数字："{item}"')
            print('     冒号两侧都须是数字，例："631.77:16556.27"')
            sys.exit(2)
        out.append((v, mx))
    return out


def check_bars(s, bars, failures):
    """每根柱：从 style="width:X%" 里找百分比，与 value/max×100 比对。
    bars 为 [(value, max), ...]，按出现顺序对应页面里 bar 填充条的先后。"""
    widths = [float(m) for m in re.findall(r'width:\s*([0-9.]+)%', s)]
    if len(widths) < len(bars):
        fail(f"页面 width% 只有 {len(widths)} 个，少于 --bars 的 {len(bars)} 个", failures)
        return
    for i, (v, mx) in enumerate(bars):
        if mx <= 0:
            fail(f"--bars 第{i+1}项 max 非正数", failures)
            continue
        expect = v / mx * 100
        got = widths[i]
        if abs(got - expect) > TOLERANCE:
            fail(f"柱宽非线性 第{i+1}根: 页面 {got}% vs 应为 {expect:.2f}%（值 {v}/{mx}）", failures)


def main():
    p = argparse.ArgumentParser(description="HTML 视图静态验收")
    p.add_argument("html")
    p.add_argument("--numbers", default="", help="逗号分隔关键数字")
    p.add_argument("--bars", default="", help='逗号分隔 "value:max"')
    args = p.parse_args()

    try:
        s = open(args.html, encoding="utf-8").read()
    except OSError as e:
        print(f"[E1] 读不了 {args.html}: {e}")
        sys.exit(1)

    failures = []
    check_doctype(s, failures)
    check_tags(s, failures)
    check_anchors(s, failures)
    check_numbers(s, args.numbers.split(","), failures)
    if args.bars:
        check_bars(s, parse_bars([b for b in args.bars.split(",") if b]), failures)

    if failures:
        print(f"✗ {len(failures)} 项未过：")
        for f in failures:
            print("  -", f)
        sys.exit(1)
    print(f"✓ 静态验收全过：{args.html}")


if __name__ == "__main__":
    main()
