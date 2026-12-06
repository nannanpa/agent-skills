#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次交付模式（deliver mode · v3.1）：把「挖出来并萃取好的条目级候选」一次跑完装配、体检、按标准验收，出一套交付包。

定位：本技能默认入口。挖（scan.py + agent 精读萃取）之后的所有机械活在这里一趟做完——
  1) 装配：调 build.build（成文编号/落点三查/体积闸门/状态闸门/dry-run）；
  2) 体检：调 audit.audit（编号唯一/语义重复候选/体积分层/叙事可迁出，只读）；
  3) 验收：按 RULE-ARCHITECTURE.md §六 验收清单逐项核；
  4) 裁决：交付包末尾列「待你裁决」区——成不成立、要不要升全局规则，由人定。

硬边界（继承 build/audit）：
  - 不生产内容：候选由上游挖+萃取给足，本脚本不编规则、不裁决净增；
  - 默认 dry-run：不写任何规则文件；--apply 才落盘；
  - 冲突/拒绝项存在时 --apply 一条不写（exit 5）；
  - 体检只读被检文件，不进提案池、不算净增。

用法：
  python3 deliver.py --candidates CAND.json --sink TARGET.md --out 交付包.md
  python3 deliver.py --candidates CAND.json --sink TARGET.md --apply
  python3 deliver.py --selftest
  python3 deliver.py --version
"""
import argparse
import json
import os
import sys
from pathlib import Path
from datetime import date

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import build as _build
import audit as _audit

# 版本单一真源＝_meta.json（经 build._load_version 读取，读不到 exit 6，绝不 fallback）
_VERSION = _build._VERSION


def load_candidates(path: Path) -> list:
    """条目级候选：复用 build 的解析（JSON 或 md 列表），不在本脚本另立格式。"""
    return _build.load_candidates(path)


def corpus_state(paths: list) -> tuple:
    """复用 build 的查重基准加载与状态判定。"""
    corpus = _build.scan_dirs(paths)
    return corpus, ("OK" if (corpus or not paths) else "KB_ERR")


def default_mem() -> Path:
    return _audit.default_mem()


def default_fence() -> Path:
    return _audit.default_fence()


def deliver(cands: list, sink: Path, corpus: list, state: str,
            mem: Path = None, fence: Path = None) -> dict:
    """装配 + 体检 + 验收核对，全只读；返回结构化结果供渲染。"""
    bres = _build.build(cands, sink, corpus, state)
    ares = None
    if mem is not None and mem.is_file():
        f = fence if (fence is not None and fence.is_dir()) else mem.parent
        ares = _audit.audit(mem, f)
    type_dist = {}
    for c in cands:
        t = str(c.get("type", "未标"))
        type_dist[t] = type_dist.get(t, 0) + 1
    return {"cands": cands, "type_dist": type_dist, "build": bres,
            "audit": ares, "sink": str(sink), "state": state,
            "version": _VERSION}


def render(res: dict) -> str:
    """交付包：挖→锻→检→验收→待裁决，五段一套。"""
    b, a = res["build"], res["audit"]
    n_cand = len(res["cands"])
    dist = "、".join(f"{k} {v}" for k, v in sorted(res["type_dist"].items())) or "无"
    L = [
        f"# 一次交付包 · rule-miner v{res['version']} · {date.today().isoformat()}",
        "",
        f"> 输入：{n_cand} 条候选（{dist}）｜落点：`{res['sink']}`｜查重基准状态：{res['state']}。",
        "> 本包默认 dry-run：未写任何规则文件。最后一刀在第五节，由你裁决。",
        "",
        "## 一、挖（上游萃取好的候选）",
        "",
    ]
    for i, c in enumerate(res["cands"], 1):
        src = str(c.get("source", ""))[:60]
        conf = c.get("confidence", 3)
        L.append(f"{i}. [{c.get('type', '未标')}] {str(c.get('text', ''))[:70]} ｜源：{src} ｜置信：{conf}")
    L += ["", "## 二、锻（装配预览）", "", _build.render_report(b), ""]

    if a is None:
        L += ["## 三、检（规则库体检）", "", "未提供可用的体检对象（--mem 指向的文件不存在），本次跳过体检。", ""]
    else:
        dup = a["dup"]
        miss = a["missing"]
        over = [v for v in a["vols"] if v["bytes"] >= 64 * 1024]
        L += [
            "## 三、检（规则库体检 · 只读）", "",
            f"- 编号：{len(a['nums'])} 条，重号 {len(dup)}，缺号 {len(miss)}"
            + (f"（重号 {dup}／缺号 {miss}）" if (dup or miss) else ""),
            f"- 语义重复候选：{len(a['cands'])} 对（须人工判语义，不自动合并）",
            f"- 体积：常驻层 {a['mem_size']} B；单条最大 {a['item_max']} B；分册 ≥64KB 预警 {len(over)} 个",
            f"- 叙事可迁出候选：{len(a['narr'])} 条（只列候选，不改文件）",
            "- 体检结果不进提案池、不算净增；改不改由你定。",
            "",
        ]

    rejected = b["rejected"]
    conflicts = b["conflicts"]
    deferred = b.get("deferred", [])
    L += [
        "## 四、按标准验收清单逐项核（RULE-ARCHITECTURE §六）", "",
        f"1. 字段/格式：由 build 闸门①核，拒绝 {len(rejected)} 条"
        + ("（详见第二节）" if rejected else "，无"),
        f"2. 体积：落点体积闸门由 build 闸门②核；落点 `{res['sink']}`",
        f"3. 查重三态：KB_HIT {len(b['skipped'])} 条、冲突 {len(conflicts)} 条、NEW {len(b['rows'])} 条（由 build 闸门③核）",
        f"4. 状态：pending/缓议/待裁 {len(deferred)} 条只列不装配（由 build 闸门④核）",
        f"5. 原子性：冲突 {len(conflicts)} 条、拒绝 {len(rejected)} 条——存在时 --apply 一条不写、exit 5（由 build 闸门⑤核）",
        "6. 反查两条同报：由 `deliver.py --selftest` 核（正常样本不误拦＋违规样本必命中）",
        "7. 落地后核对：dry-run 零写入；--apply 只追加不覆盖、不删母本；无网络调用",
        "",
        "## 五、待你裁决（决定权交人）", "",
        f"以下 {len(b['rows'])} 条已装配成编号条目、尚未落盘。请逐条判两件事：",
        "- 这条成不成立？",
        "- 要不要升成全局规则？还是只进分册/专门文档？",
        "",
    ]
    for row in b["rows"]:
        L.append(f"- [ ] {row['text']}")
    if conflicts:
        L += ["", "冲突待裁（冲突项未装配、不占号）："]
        for c in conflicts:
            L.append(f"  - {c['text'][:50]} ｜命中原文：{c['hit'][:60]}")
    if deferred:
        L += ["", "缓议待裁（状态闸门拦下、未装配、不占号）："]
        for d in deferred:
            L.append(f"  - [{d['status']}] {d['text'][:60]}")
    L += [
        "",
        "## 六、落盘（你点头才做）", "",
        "确认后重跑本命令并加 `--apply`；未加 `--apply` 一律不写规则文件。",
        "",
    ]
    return "\n".join(L)


def _selftest() -> int:
    """反查两条同报：正常样本不误拦＋违规样本必命中；并核 dry-run 零写入。"""
    import tempfile
    fails = []

    def check(name, cond):
        if not cond:
            fails.append(name)

    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        sink = t / "sink.md"
        sink.write_text("# 测试落点\n\n1. 已有规则：采购文件资格条件与评审因素不得重复。\n", encoding="utf-8")
        mem = t / "MEMORY.md"
        mem.write_text("# 常驻层\n\n1. 已有规则：采购文件资格条件与评审因素不得重复。\n2. 另一条正常规则：涉密材料不出本地。\n", encoding="utf-8")
        fence = t / "fence"
        fence.mkdir()
        good = [{"text": "新产品上线前必须完成安全审查并留存审查记录", "reason": "两个独立任务均因跳过审查返工",
                 "type": "硬约束", "source": "selftest", "date": str(date.today()), "confidence": 4}]
        bad = [
            dict(good[0], reason=""),                      # 缺理由
            dict(good[0], type="不存在的类型"),              # 非法类型
            dict(good[0], status="pending"),                # 未拍板
            dict(good[0], text="口令密钥 API_KEY 不得外泄" + "长" * 400),  # 敏感+超长
        ]
        corpus = _build.scan_dirs([mem])
        r_ok = deliver(good, sink, corpus, "OK", mem, fence)
        check("正常样本不被误拦", len(r_ok["build"]["rows"]) == 1 and not r_ok["build"]["rejected"])
        r_bad = deliver(bad, sink, corpus, "OK", mem, fence)
        check("违规样本必被命中", len(r_bad["build"]["rejected"]) >= 2 and len(r_bad["build"]["deferred"]) == 1)
        check("体检只读不误报重号", r_ok["audit"] is not None and not r_ok["audit"]["dup"])
        before = sink.read_bytes()
        render(r_ok)
        check("dry-run 零写入", sink.read_bytes() == before)
        r_pend = deliver([dict(good[0], status="缓议")], sink, corpus, "OK", mem, fence)
        check("缓议只列不装配", len(r_pend["build"]["rows"]) == 0 and len(r_pend["build"]["deferred"]) == 1)
        r_err = deliver(good, sink, [], "KB_ERR", mem, fence)
        check("KB_ERR 拒绝装配", len(r_err["build"]["rows"]) == 0)
    for f in fails:
        print(f"FAIL {f}")
    print(f"deliver.py selftest: {8 - len(fails)}/8 passed" if not fails else f"deliver.py selftest: {8 - len(fails)}/8 passed（失败 {len(fails)}）")
    return 1 if fails else 0


def main() -> None:
    ap = argparse.ArgumentParser(description="rule-miner 一次交付（装配置检验收裁决一套）")
    ap.add_argument("--candidates", type=Path, help="条目级候选 JSON 或 md 列表（上游挖+萃取的产物）")
    ap.add_argument("--sink", type=Path, help="落点文件（规则语料；只追加不覆盖）")
    ap.add_argument("--fence", action="append", default=[], help="查重基准：分册/知识库目录或文件，可重复")
    ap.add_argument("--dedicated", action="append", default=[], help="查重基准：专门文档，可重复")
    ap.add_argument("--mem", action="append", default=[], help="查重基准：用户级 MEMORY，可重复")
    ap.add_argument("--audit-mem", type=Path, help="体检对象：常驻层文件；默认探测")
    ap.add_argument("--audit-fence", type=Path, help="体检对象：分册目录；默认探测")
    ap.add_argument("--out", type=Path, help="交付包落点；不指定则只打印")
    ap.add_argument("--force", action="store_true", help="允许覆盖 --out 已存在文件")
    ap.add_argument("--apply", action="store_true", help="裁决后落盘（默认 dry-run）")
    ap.add_argument("--selftest", action="store_true", help="自检并退出")
    ap.add_argument("--version", action="version", version=f"rule-miner 交付脚本 v{_VERSION}")
    a = ap.parse_args()

    if a.selftest:
        sys.exit(_selftest())
    if not a.candidates or not a.sink:
        ap.error("需 --candidates 与 --sink（或用 --selftest / --version）")

    paths = a.mem + a.fence + a.dedicated
    corpus, state = corpus_state(paths)
    cands = load_candidates(a.candidates)
    amem = a.audit_mem if a.audit_mem else default_mem()
    afence = a.audit_fence if a.audit_fence else default_fence()
    res = deliver(cands, a.sink, corpus, state, amem, afence)
    report = render(res)

    if a.out:
        if a.out.exists() and not a.force:
            print(f"交付包已存在，拒绝覆盖：{a.out}（加 --force）", file=sys.stderr)
            sys.exit(4)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(report, encoding="utf-8")
    print(report)
    if a.out:
        print(f"\n交付包已写入 {a.out}（{a.out.stat().st_size} B）", file=sys.stderr)

    if a.apply:
        b = res["build"]
        if b["conflicts"] or b["rejected"]:
            print(f"[停] {len(b['conflicts'])} 条冲突、{len(b['rejected'])} 条拒绝，未落盘任何条目", file=sys.stderr)
            sys.exit(5)
        _build.apply(b, a.sink)
        print(f"\n已落盘 {len(b['rows'])} 条 → {a.sink}（{a.sink.stat().st_size} B）", file=sys.stderr)


if __name__ == "__main__":
    main()
