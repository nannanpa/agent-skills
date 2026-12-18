#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rule-miner 体检脚本：规则库「向内查」四项只读健康检查（版本读自 SKILL.md frontmatter）。

设计目的（2026-12-01 首跑后固化）：把 SKILL.md §四 的四项判据、阈值、条目切分、
规范化口径全部写进本脚本，**换一个 agent 实现也得到完全一致的结果**——
agent 只负责调用本脚本，不得自行按描述重写判据或调阈值。

四项判据（常量集中在本文件，SKILL.md §四 同步同值）：
  1. 编号唯一性：正则 NUMBER_RE 抽编号 → Counter 查重号与缺号；判据连续 1..N。
  2. 语义重复：条目规范化（去行首编号／加粗／反引号、压空白）→ 字符 3-gram
     Jaccard 与 SequenceMatcher；**仅对 ≥200B 的条目比较**（短条目字面模板相似
     会误报，如「第一条正常条目／第二条另一条正常条目」R=0.76 却语义不同）；
     阈值 J≥0.28 或 R≥0.45 才列候选，**只列候选、须人工判语义，不自动合并**。
  3. 体积分层：常驻层按 MEM_TARGET_BYTES（30KB）与 MEM_ITEM_MAX_BYTES（1000B）判；
     分册按 FENCE_WARN_BYTES（64KB）预警／FENCE_MAX_BYTES（80KB）天花板判，
     各按自身声明，不拿一个文件的尺子量另一个。
  4. 叙事可迁出：条目 ≥NARR_MIN_BYTES（800B）且命中 ≥NARR_MIN_SIGNALS（2）类
     叙事信号（用户原话／实证／版本沿革）→ 只列候选，不改文件。

硬边界：体检结果不进提案池、不算净增；脚本只读被检文件，只写 --out 报告；
        报告末尾强制写入边界声明，结论只报"发现＋建议"，改不改由用户定。

用法：
    python3 scripts/audit.py
    python3 scripts/audit.py --mem ~/MEMORY.md --fence ~/WorkBuddy/记忆分册
    python3 scripts/audit.py --out ~/WorkBuddy/规则库体检-2026-12-01.md
    python3 scripts/audit.py --selftest
"""

import os
import re
import sys
import argparse
import difflib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

# ---- 版本：单一真源＝SKILL.md frontmatter（2026-12-18 a 案，修 3.2.0 评审 blocker ③）----
# _meta.json 降级为安装态记录（SkillHub 安装时写入），不再当开发版本真源——
# 开发版领先已发库（攒批）是常态，拿安装态当真源必然三分叉。
# 升版只改 SKILL.md frontmatter 一处；发版安装后 _meta.json 自然跟上。
_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SKILL_PATH = os.path.join(_SKILL_DIR, "SKILL.md")
_META_PATH = os.path.join(_SKILL_DIR, "_meta.json")


def _doc_version():
    """读 SKILL.md frontmatter 的 version（开发版单一真源）。
    frontmatter 是静态 YAML，升版漏改靠 audit 的安装态关系检查来防。"""
    try:
        with open(_SKILL_PATH, encoding="utf-8") as f:
            head = f.read(4096)
    except Exception:
        return None
    m = re.search(r"^version:\s*([0-9]+\.[0-9]+\.[0-9]+)\s*$", head, re.M)
    return m.group(1) if m else None


def _load_version():
    """从 SKILL.md frontmatter 取 version。取不到即硬退出，**绝不 fallback 到写死值**：
    fallback 会把「版本失联」静默伪装成正常，正是 3.0.0 升版漏改脚本常量、
    而自检断言又把旧值钉死、校验器反而证明旧值正确的根因。"""
    v = _doc_version()
    if v is None:
        sys.stderr.write(f"FATAL: 读不到 {_SKILL_PATH} frontmatter 的 version（缺失或不可读）\n")
        sys.exit(6)
    return v


def _install_version():
    """读 _meta.json 的 version（安装态记录）。缺文件／缺字段返回 None——
    安装记录缺失不是错误（便携场景可能没有），只在有记录时参与回退检查。"""
    try:
        return json.load(open(_META_PATH, encoding="utf-8")).get("version") or None
    except Exception:
        return None


def _vkey(v):
    """'3.2.0' → (3,2,0)：版本序比较。"""
    return tuple(int(x) for x in v.split("."))


_VERSION = _load_version()


# ---- 判据常量：与 SKILL.md §四 同值，改一处必须同步另一处 ----
NUMBER_RE = re.compile(r"^(\d+)\. ")
J_THRESHOLD = 0.28
R_THRESHOLD = 0.45
GRAM_N = 3
SIM_MIN_BYTES = 200               # 语义重复最小条目体积：短条目模板相似会误报
MEM_TARGET_BYTES = 30 * 1024       # 常驻层目标 ≤30KB
MEM_ITEM_MAX_BYTES = 1000          # 常驻层单条上限
FENCE_WARN_BYTES = 64 * 1024       # 分册预警线
FENCE_MAX_BYTES = 80 * 1024        # 分册天花板
NARR_MIN_BYTES = 800               # 叙事候选最小条目体积
NARR_MIN_SIGNALS = 2               # 叙事候选最少命中类别数
SIGPATTERNS = [
    ("用户原话", r"用户(?:说|原话|纠正|拍板|指示)|[“\"][^”\"]{6,}[”\"]"),
    ("实证", r"实测|实证|坐实|案例|事故"),
    ("版本沿革", r"\bv?\d+\.\d+(?:\.\d+)?\b|20\d\d-\d\d-\d\d|20\d\d-\d\d"),
]
HARD_BOUNDARY = (
    "体检结果不进提案池、不算净增——体检是只读健康检查，不触发 Step 4/5/6 的提取与并入。\n"
    "结论只报「发现＋建议」，改不改由用户定；脚本不修改任何被检文件。"
)


class CNParser(argparse.ArgumentParser):
    """argparse 中文友好报错（与 scan.py 同风格）。"""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"❌ 参数错误：{message}\n    用 -h 查看正确用法。\n")


def default_mem() -> Path:
    """默认探测用户级 MEMORY.md：~/.workbuddy/user-*/MEMORY.md 唯一命中才用。"""
    hits = sorted(Path.home().glob(".workbuddy/user-*/MEMORY.md"))
    if len(hits) == 1:
        return hits[0]
    return None


def default_fence() -> Path:
    return Path.home() / "WorkBuddy" / "记忆分册"


def normalize(s: str) -> str:
    """条目规范化：去行首编号／加粗／反引号、压空白（判据 2）。"""
    s = re.sub(r"^\d+\.\s*", "", s, flags=re.M)
    s = s.replace("**", "").replace("`", "")
    return re.sub(r"\s+", "", s)


def grams(s: str) -> set:
    """字符 3-gram 集合；短于 3 字符时整串作单 gram。"""
    return {s[i:i + GRAM_N] for i in range(len(s) - GRAM_N + 1)} or {s}


def split_items(lines: list):
    """切分编号条目：编号行起，到下一个编号行或二级标题止。返回 [(号, 正文, 行号)]。"""
    bounds = [i for i, ln in enumerate(lines) if NUMBER_RE.match(ln)]
    items = []
    for j, start in enumerate(bounds):
        end = bounds[j + 1] if j + 1 < len(bounds) else len(lines)
        body = []
        for ln in lines[start:end]:
            if ln.startswith("## ") and ln != lines[start]:
                break
            body.append(ln)
        items.append((int(NUMBER_RE.match(lines[start]).group(1)), "\n".join(body), start + 1))
    return items


def audit(mem: Path, fence: Path) -> dict:
    """执行四项体检；只读被检文件，返回结构化结果。"""
    text = mem.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()
    nums = [int(m.group(1)) for ln in lines if (m := NUMBER_RE.match(ln))]
    dup = sorted(n for n, c in Counter(nums).items() if c > 1)
    missing = sorted(set(range(1, max(nums) + 1)) - set(nums)) if nums else []
    items = split_items(lines)

    cands = []
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            if (len(items[a][1].encode()) < SIM_MIN_BYTES
                    or len(items[b][1].encode()) < SIM_MIN_BYTES):
                continue
            sa, sb = normalize(items[a][1]), normalize(items[b][1])
            if not sa or not sb:
                continue
            ga, gb = grams(sa), grams(sb)
            j = len(ga & gb) / len(ga | gb)
            r = difflib.SequenceMatcher(None, sa, sb).ratio()
            if j >= J_THRESHOLD or r >= R_THRESHOLD:
                cands.append({"a": items[a][0], "b": items[b][0], "j": round(j, 3), "r": round(r, 3)})
    cands.sort(key=lambda x: (-x["j"], -x["r"]))

    mem_size = mem.stat().st_size
    item_max = max((len(body.encode()) for _, body, _ in items), default=0)
    vols = []
    if fence.is_dir():
        for p in sorted(fence.rglob("*.md")):
            vols.append({"path": str(p.relative_to(fence)), "bytes": p.stat().st_size})

    narr = []
    for n, body, ln in items:
        hits = {name: len(re.findall(pat, body)) for name, pat in SIGPATTERNS}
        total = sum(hits.values())
        if len(body.encode()) >= NARR_MIN_BYTES and total >= NARR_MIN_SIGNALS:
            narr.append({"n": n, "line": ln, "bytes": len(body.encode()),
                         "total": total, "hits": {k: v for k, v in hits.items() if v}})

    return {"mem": str(mem), "fence": str(fence), "nums": nums, "dup": dup,
            "missing": missing, "items": items, "cands": cands,
            "mem_size": mem_size, "item_max": item_max, "vols": vols, "narr": narr}


def render(res: dict) -> str:
    nums, dup, missing = res["nums"], res["dup"], res["missing"]
    L = [
        f"# 规则库体检报告 · {datetime.now().strftime('%Y-%m-%d')}",
        "",
        f"> 被检：常驻层 `{res['mem']}`；分册 `{res['fence']}`。",
        f"> 判据版本：rule-miner audit.py v{_VERSION}（阈值固化在脚本，与 SKILL.md §四 同值）。",
        f"> **{HARD_BOUNDARY}**",
        "",
        "## 1. 编号唯一性",
        f"- 抽出编号 {len(nums)} 个" + (f"，范围 {min(nums)}–{max(nums)}" if nums else ""),
        f"- 重复：{dup or '0'}；缺号：{missing or '0'}",
        f"- 结论：{'✅ 连续唯一' if not dup and not missing else '❌ 存在异常'}",
        "",
        "## 2. 语义重复候选（须人工判语义，不得自动合并）",
        f"- 编号条目 {len(res['items'])} 条，两两 {len(res['items'])*(len(res['items'])-1)//2} 对；"
        f"仅比较 ≥{SIM_MIN_BYTES} B 的条目，命中阈值 J≥{J_THRESHOLD} 或 R≥{R_THRESHOLD} "
        f"共 {len(res['cands'])} 对。",
    ]
    for c in res["cands"][:12]:
        L.append(f"  - {c['a']} ↔ {c['b']}：J={c['j']}，R={c['r']}")
    if not res["cands"]:
        L.append("  - 无")
    L += [
        "",
        "## 3. 体积分层",
        f"- 常驻层：{res['mem_size']:,} B（目标 ≤{MEM_TARGET_BYTES:,} B；余 {MEM_TARGET_BYTES-res['mem_size']:,} B）"
        f" → {'✅ 达标' if res['mem_size'] <= MEM_TARGET_BYTES else '❌ 超目标'}；"
        f"单条最大 {res['item_max']:,} B（上限 {MEM_ITEM_MAX_BYTES:,} B）"
        f" → {'✅' if res['item_max'] <= MEM_ITEM_MAX_BYTES else '❌'}。",
        f"- 分册（预警 {FENCE_WARN_BYTES:,} B／天花板 {FENCE_MAX_BYTES:,} B）：",
        "",
        "| 文件 | 字节 | 状态 |",
        "|---|---:|---|",
    ]
    for v in res["vols"]:
        sz = v["bytes"]
        st = "❌ 超天花板" if sz >= FENCE_MAX_BYTES else ("⚠ 超预警线" if sz >= FENCE_WARN_BYTES else "✅")
        L.append(f"| `{v['path']}` | {sz:,} | {st} |")
    L += [
        "",
        "## 4. 叙事可迁出候选（只列不改）",
        f"- 判据：条目 ≥{NARR_MIN_BYTES} B 且叙事信号 ≥{NARR_MIN_SIGNALS} 类"
        "（用户原话／实证／版本沿革）。命中 {} 条。".format(len(res["narr"])),
        "",
        "| 条号 | 行号 | 字节 | 信号数 | 分布 |",
        "|---:|---:|---:|---:|---|",
    ]
    for n in res["narr"]:
        dist = "／".join(f"{k}×{v}" for k, v in n["hits"].items())
        L.append(f"| {n['n']} | {n['line']} | {n['bytes']:,} | {n['total']} | {dist} |")
    L += ["", "## 建议（不自动执行）",
          "1. 编号异常与体积超标项需人工处理；本脚本只报不改。",
          "2. 语义重复候选须逐对人工判读；J/R 只说明字面像，不等于语义重复。",
          "3. 叙事候选若迁出，须留判据＋一句机制理由，并迁往分册或对应当天日志。",
          "", HARD_BOUNDARY]
    return "\n".join(L) + "\n"


def _selftest() -> int:
    """内置自检：正例全绿 + 负例五项全命中 + 不误拦短条目。"""
    import tempfile
    checks = []

    def check(name, cond):
        checks.append((name, bool(cond)))

    check("版本号形态合法（读自 SKILL.md frontmatter，不再写死）", bool(re.fullmatch(r"\d+\.\d+\.\d+", _VERSION)))
    _iv = _install_version()
    check("SKILL.md 版本 ≥ 安装态 _meta.json（==已发态；>攒批领先态；<为回退异常）",
          _iv is None or _vkey(_doc_version()) >= _vkey(_iv))
    check("版本关系判定反查：3.2.0>3.1.4 且 3.1.3<3.1.4",
          _vkey("3.2.0") > _vkey("3.1.4") and _vkey("3.1.3") < _vkey("3.1.4"))
    check("阈值常量与文档同值",
          (J_THRESHOLD, R_THRESHOLD, SIM_MIN_BYTES, MEM_TARGET_BYTES // 1024,
           FENCE_WARN_BYTES // 1024, FENCE_MAX_BYTES // 1024, NARR_MIN_BYTES, NARR_MIN_SIGNALS)
          == (0.28, 0.45, 200, 30, 64, 80, 800, 2))
    try:
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            good = t / "good.md"
            bad = t / "bad.md"
            fence = t / "fence"
            fence.mkdir()
            (fence / "small.md").write_text("短文件", encoding="utf-8")
            dup_text = ("**同一条规则表述。** 用户说\"测试负例\"，实测坐实 2026-12-01 复现；"
                        "规则必附理由，理由说到机制层，否则不会真执行。" * 12)
            good.write_text("1. **第一条。** 正常条目。\n2. **第二条。** 另一条正常条目。\n",
                            encoding="utf-8")
            bad.write_text(f"1. **第一条。** 正常条目。\n2. {dup_text}\n2. {dup_text}\n"
                           f"4. **第四条。** 正常条目。\n", encoding="utf-8")
            g = audit(good, fence)
            b = audit(bad, fence)
            check("正例：编号连续无重复", not g["dup"] and not g["missing"])
            check("正例：短条目不报语义重复", not g["cands"])
            check("正例：短条目不报叙事候选", not g["narr"])
            check("负例：重号被逮住", b["dup"] == [2])
            check("负例：缺号被逮住", b["missing"] == [3])
            check("负例：近似重复对被逮住", len(b["cands"]) >= 1)
            check("负例：长叙事条目被逮住", len(b["narr"]) >= 1)
            (fence / "big.md").write_text("x" * (65 * 1024), encoding="utf-8")
            big = audit(good, fence)
            check("负例：超预警分册被逮住",
                  any(v["bytes"] >= FENCE_WARN_BYTES and v["bytes"] < FENCE_MAX_BYTES
                      for v in big["vols"]))
            r = render(b)
            check("报告含硬边界声明", "不进提案池、不算净增" in r)
            check("报告含判据版本", f"audit.py v{_VERSION}" in r)
    except OSError:
        check("自检临时目录可执行", False)
    ok = True
    for name, passed in checks:
        print(f"  {'✅ PASS' if passed else '❌ FAIL'}  {name}")
        if not passed:
            ok = False
    print("自检结果：" + ("全部通过 ✅" if ok else "存在失败 ❌"))
    return 0 if ok else 1


def main() -> None:
    ap = CNParser(prog="audit.py", description="rule-miner 规则库体检（四项只读检查）")
    ap.add_argument("--mem", metavar="FILE", help="常驻层记忆文件；默认探测 ~/.workbuddy/user-*/MEMORY.md")
    ap.add_argument("--fence", metavar="DIR", help="分册目录；默认 ~/WorkBuddy/记忆分册")
    ap.add_argument("--out", metavar="FILE", help="报告落点；默认 <工作区>/规则库体检-YYYY-MM-DD.md")
    ap.add_argument("--force", action="store_true", help="允许覆盖已存在的 --out 报告（默认拒绝，exit 4）")
    ap.add_argument("--selftest", action="store_true", help="运行内置自检并退出")
    ap.add_argument("--version", action="version", version=f"rule-miner 体检脚本 v{_VERSION}")
    args = ap.parse_args()

    if args.selftest:
        sys.exit(_selftest())

    doc_v = _doc_version()
    iv = _install_version()
    if iv and doc_v and _vkey(doc_v) < _vkey(iv):
        print(f"⚠ 版本回退异常：SKILL.md={doc_v!r} < 安装态 _meta.json={iv!r}"
              "（开发版低于已安装版，疑似误回退）", file=sys.stderr)
    elif iv and doc_v and _vkey(doc_v) > _vkey(iv):
        print(f"ℹ️ 开发版领先安装态：SKILL.md={doc_v} > _meta.json={iv}"
              "（攒批属已知态，发版安装后 _meta 自然同步）", file=sys.stderr)

    mem = Path(args.mem).expanduser() if args.mem else default_mem()
    fence = Path(args.fence).expanduser() if args.fence else default_fence()
    if mem is None:
        print("❌ 未找到唯一的用户级 MEMORY.md，请用 --mem FILE 显式指定。", file=sys.stderr)
        sys.exit(2)
    if not mem.is_file():
        print(f"❌ 常驻层文件不存在：{mem}", file=sys.stderr)
        sys.exit(2)
    if not fence.is_dir():
        print(f"⚠ 分册目录不存在，体积分层将跳过：{fence}", file=sys.stderr)

    if args.out:
        out = Path(args.out).expanduser()
    else:
        cwd = Path.cwd()
        out = cwd / f"规则库体检-{datetime.now().strftime('%Y-%m-%d')}.md"
    if out.exists() and not args.force:
        print(f"❌ 报告已存在，拒绝覆盖：{out}\n   如确需覆盖请加 --force；或换一个文件名。", file=sys.stderr)
        sys.exit(4)

    res = audit(mem, fence)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(res), encoding="utf-8")
    print(f"✅ 体检报告已写入 {out}（编号 {len(res['nums'])} 条；"
          f"重复候选 {len(res['cands'])}；叙事候选 {len(res['narr'])}）")


if __name__ == "__main__":
    main()
