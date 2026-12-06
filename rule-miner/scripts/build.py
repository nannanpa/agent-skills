#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识锻造模式 · 把候选碎片装配成可落盘的条目（模具，不生产内容）

rule-miner 3.0 的第三个机读入口（与 scan.py 挖掘、audit.py 体检并列）。
设计口径：skill-creator 的规则侧对偶。只做形式化五件事——
  1) 成文编号   2) 落点三查   3) 体积与格式闸门   4) 状态闸门   5) dry-run 预览
语义是用户的：本脚本不编知识、不裁决净增、不擅自落盘、不发布。

用法：
  python3 build.py --candidates CAND.json --sink TARGET.md
  python3 build.py --candidates CAND.json --sink TARGET.md --apply
  python3 build.py --selftest
"""
import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from datetime import date

# ---- 版本：单一真源＝_meta.json（2026-12-05 B 案；见 CHANGELOG 3.0.1 补记）----
# 本脚本不再自带版本字面量。升版只改 _meta.json 一处，文档与脚本自动同源。
_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_META_PATH = os.path.join(_SKILL_DIR, "_meta.json")


def _load_version():
    """从 _meta.json 取 version。取不到即硬退出，**绝不 fallback 到写死值**：
    fallback 会把「版本失联」静默伪装成正常，正是 3.0.0 升版漏改脚本常量、
    而自检断言又把旧值钉死、校验器反而证明旧值正确的根因。"""
    try:
        with open(_META_PATH, encoding="utf-8") as f:
            v = json.load(f).get("version", "")
    except Exception as e:
        sys.stderr.write(f"FATAL: 读不到 {_META_PATH} 的版本：{e}\n")
        sys.exit(6)
    if not re.match(r"^\d+\.\d+\.\d+$", str(v)):
        sys.stderr.write(f"FATAL: _meta.json version 非法：{v!r}\n")
        sys.exit(6)
    return v


_VERSION = _load_version()

# ---- 闸门阈值（真源：rule-miner SKILL.md §五·6 / 2026-11-14 裁定）----
FENCE_WARN_KB = 64
FENCE_MAX_KB = 80
MEM_CHAR_LIMIT = 4000          # 用户级 MEMORY 每次会话写入上限
ITEM_MAX_BYTES = 1000          # 单条 ≤1000 B（audit.py 口径）
TYPE_SET = {"硬约束", "方法论", "坑与教训", "模板范式", "决策判据"}
REQUIRED_FIELDS = ("text", "reason", "type", "source", "date")
# 状态闸门（2026-12-03 和欣月 R3 缓议项实证）：候选可带 status，
# approved=已拍板（默认）；pending/缓议/待裁=未拍板，只列不装配；非法值拒绝。
STATUS_APPROVED = {"approved", "已拍板", "确认", ""}
STATUS_PENDING = {"pending", "缓议", "待裁", "deferred"}
STATUS_ALL = STATUS_APPROVED | STATUS_PENDING
NUMBER_RE = re.compile(r"^(\d+)\.\s", re.M)
SENSITIVE_RE = re.compile(r"(身份证|银行卡|口令|密码|密钥|API[_ -]?KEY)", re.I)

# 查重近似阈值（真源：rule-miner audit.py J≥0.28 / R≥0.45 列候选）
JACCARD_HIT = 0.28
SEQ_HIT = 0.45
# 内容词覆盖率闸门：短规则撞超长行时，滑窗可能靠虚词偶合凑到 0.28+
# （2026-12-03 马力 30 条实证：「处置收入不得侵占、截留、挪用」误命中
#  「技能包拒收 .docx」行，score 0.286 而实质内容覆盖率仅 0.167）。
# 门槛 0.5：真同义/逐字命中覆盖率 1.0，假阳性 <0.2，中间断层极大。
CONTENT_HIT_MIN = 0.5


def normalize(s: str) -> str:
    s = re.sub(r"^\s*\d+\.\s*", "", s)
    s = s.replace("**", "").replace("`", "")
    return re.sub(r"\s+", "", s)


def grams(s: str, n: int = 3) -> set:
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def jaccard(a: str, b: str) -> float:
    ga, gb = grams(normalize(a)), grams(normalize(b))
    return len(ga & gb) / len(ga | gb) if ga | gb else 0.0


def seq_ratio(a: str, b: str) -> float:
    from difflib import SequenceMatcher
    return SequenceMatcher(None, normalize(a), normalize(b)).ratio()


def load_candidates(path: Path) -> list:
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # md 列表退路：每行一条，方括号标类型
        data = []
        for line in raw.splitlines():
            line = line.strip().lstrip("-* ")
            if not line or line.startswith("#"):
                continue
            m = re.match(r"^\[([^\]]+)\]\s*(.*)$", line)
            data.append({"text": m.group(2) if m else line,
                         "type": m.group(1) if m else "决策判据",
                         "reason": "", "source": str(path.name), "date": str(date.today())})
    if isinstance(data, dict):
        data = data.get("candidates", [])
    return data


def existing_items(path: Path) -> list:
    if not path or not path.exists():
        return []
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
            if NUMBER_RE.match(ln.strip())]


def max_number(path: Path) -> int:
    nums = [int(m.group(1)) for ln in existing_items(path) if (m := NUMBER_RE.match(ln))]
    return max(nums) if nums else 0


def scan_dirs(paths: list) -> list:
    """递归收集 md 文本行，作为查重基准。"""
    out = []
    for p in paths:
        p = Path(p).expanduser()
        if not p.exists():
            continue
        files = [p] if p.is_file() else list(p.rglob("*.md"))
        for f in files:
            try:
                out.extend(ln.strip() for ln in f.read_text(encoding="utf-8").splitlines()
                           if len(ln.strip()) >= 12)
            except (OSError, UnicodeDecodeError):
                continue
    return out


def best_window_score(text: str, line: str) -> float:
    """短候选 vs 长行：滑窗找最近似片段，避免被整行长度稀释。

    2026-12-03 实测 bug：候选「写入背景材料一律本地存放，不得入资料库」
    对 MEMORY.md 里含整段编号的超长行，整行 J/R 都极低 → 误报 NEW。
    记忆分册/MEMORY 常是一行一条长规则，必须按片段比。
    """
    nt, nl = normalize(text), normalize(line)
    if not nt:
        return 0.0
    win = len(nt)
    if len(nl) <= win:
        return max(jaccard(nt, nl), seq_ratio(nt, nl))
    best = 0.0
    step = max(1, win // 4)
    for i in range(0, len(nl) - win + 1, step):
        chunk = nl[i:i + win]
        best = max(best, jaccard(nt, chunk), seq_ratio(nt, chunk))
    best = max(best, jaccard(nt, nl[-win:]), seq_ratio(nt, nl[-win:]))
    return best


def content_coverage(text: str, line: str) -> float:
    """候选的实质内容 2-gram 在命中行的覆盖率；拦虚词偶合的假命中。
    去虚词/标点/数字后取相邻双字片段——肯定义词重合才算同维度。
    """
    stop = set("的不在了是与及对为以并且等有这那所其之上中下如将于或者可按要会"
               "把从，。；：、（）()《》「」“””—-·／/0123456789"
               "abcdefghijklmnopqrstuvwxyz")
    t = re.sub(r"\s+", "", text)
    grams = [t[i:i + 2] for i in range(len(t) - 1)
             if not (set(t[i]) & stop) and not (set(t[i + 1]) & stop)]
    if not grams:
        return 0.0
    hit = re.sub(r"\s+", "", line)
    return sum(1 for g in grams if g in hit) / len(grams)


def classify_item(item: dict, corpus: list) -> dict:
    """机械三态初判；语义终判必须人工。"""
    if not corpus:
        return {"state": "KB_ERR", "score": 0.0, "hit": "", "note": "查重基准不可读，结论待复核"}
    text = item.get("text", "")
    best, hit = 0.0, ""
    for line in corpus:
        score = best_window_score(text, line)
        if score > best:
            best, hit = score, line[:160]
    rough = (best >= SEQ_HIT or best >= JACCARD_HIT + 0.17 or best >= JACCARD_HIT)
    # 内容闸门：片段重合须落在实质内容词上，否则是虚词偶合的假命中
    if rough and content_coverage(text, hit) < CONTENT_HIT_MIN:
        return {"state": "NEW", "score": round(best, 3), "hit": hit,
                "note": "片段分达标但内容覆盖率不足，判 NEW 待人工复核"}
    state = "KB_HIT" if rough else "NEW"
    return {"state": state, "score": round(best, 3), "hit": hit}


def check_gate(item: dict, sink: Path, corpus_state: str) -> list:
    """返回拒绝原因列表；闸门不过不装配。"""
    errs = []
    missing = [f for f in REQUIRED_FIELDS if not str(item.get(f, "")).strip()]
    if missing:
        errs.append("缺字段：" + "/".join(missing))
    if item.get("type") not in TYPE_SET:
        errs.append("类型非法：" + str(item.get("type")))
    status = str(item.get("status", "")).strip().lower()
    if status not in STATUS_ALL:
        errs.append("状态非法：" + str(item.get("status"))
                    + "（ approved / pending 二选一）")
    try:
        conf = int(item.get("confidence", 3))
        if not 1 <= conf <= 5:
            errs.append("置信须 1–5")
    except (TypeError, ValueError):
        errs.append("置信非数字")
    if SENSITIVE_RE.search(item.get("text", "")):
        errs.append("疑似敏感信息，须先脱敏")
    rendered = render_item(0, item)
    if len(rendered.encode("utf-8")) > ITEM_MAX_BYTES:
        errs.append(f"单条超 {ITEM_MAX_BYTES} B")
    if sink and sink.exists():
        kb = sink.stat().st_size / 1024
        if kb >= FENCE_MAX_KB:
            errs.append(f"落点 {kb:.1f}KB ≥ {FENCE_MAX_KB}KB 天花板，停止并入")
        elif kb >= FENCE_WARN_KB and not item.get("size_reason"):
            errs.append(f"落点 {kb:.1f}KB ≥ {FENCE_WARN_KB}KB 预警线，须显式登记 size_reason")
    if corpus_state == "KB_ERR":
        errs.append("查重未核验，须标 KB_ERR 并声明结论待复核")
    return errs


def render_item(num: int, item: dict) -> str:
    src = item.get("source", "")
    dt = item.get("date", "")
    conf = item.get("confidence", 3)
    reason = item.get("reason", "")
    return (f"{num}. {item.get('text','')}（理由：{reason}）"
            f"｜类型：{item.get('type','')}｜溯源：{src} {dt}｜置信：{conf}/5")


def build(candidates: list, sink: Path, corpus: list, corpus_state: str) -> dict:
    n = max_number(sink)
    rows, skipped, conflicts, rejected, deferred = [], [], [], [], []
    for item in candidates:
        errs = check_gate(item, sink, corpus_state)
        if errs:
            rejected.append({"text": item.get("text", "")[:60], "reasons": errs})
            continue
        status = str(item.get("status", "")).strip().lower()
        if status in STATUS_PENDING:
            # 缓议/待裁：列出但不装配，不占编号，等用户拍板
            deferred.append({"text": item["text"], "status": item.get("status", "pending"),
                             "reason": item.get("reason", "")})
            continue
        tri = classify_item(item, corpus)
        if tri["state"] == "KB_ERR":
            rejected.append({"text": item.get("text", "")[:60], "reasons": ["查重未核验"]})
            continue
        if tri["state"] == "KB_HIT":
            if SENSITIVE_RE.search(tri["hit"]):
                conflicts.append({"text": item["text"], "hit": tri["hit"],
                                  "level": "高", "state": "冲突"})
            else:
                skipped.append({"text": item["text"], "score": tri["score"],
                                "hit": tri["hit"], "state": "KB_HIT"})
            continue
        n += 1
        rows.append({"num": n, "text": render_item(n, item), "state": "NEW"})
    return {"rows": rows, "skipped": skipped, "conflicts": conflicts,
            "rejected": rejected, "deferred": deferred,
            "sink": str(sink), "target_no": n}


def render_report(res: dict) -> str:
    out = [f"将装配 {len(res['rows'])} 条规则：",
           f"  · {len(res['rows'])} 条 NEW       → 将并入【{res['sink']}】（编号至 {res['target_no']}）",
           f"  · {len(res['skipped'])} 条 KB_HIT    → 待你判：已覆盖 / 只提缺失部分",
           f"  · {len(res['conflicts'])} 条 冲突     → 待你裁决（已列双方原文）",
           f"  · {len(res['rejected'])} 条 拒绝装配 → 闸门未过",
           f"  · {len(res.get('deferred', []))} 条 缓议待裁 → 状态闸门拦下，未装配、不占号"]
    for d in res.get("deferred", []):
        out.append(f"    - 缓议[{d['status']}]：{d['text'][:60]} ｜理由：{d['reason'][:40]}")
    for s in res["skipped"]:
        out.append(f"    - KB_HIT {s['score']}：{s['text'][:50]} ｜命中：{s['hit'][:60]}")
    for c in res["conflicts"]:
        out.append(f"    - 冲突[{c['level']}]：{c['text'][:50]} ｜原文：{c['hit'][:60]}")
    for r in res["rejected"]:
        out.append(f"    - 拒绝：{r['text']} ｜{'；'.join(r['reasons'])}")
    for row in res["rows"]:
        out.append("    " + row["text"])
    out.append("（默认 dry-run，未写文件；确认后加 --apply）")
    return "\n".join(out)


def apply(res: dict, sink: Path) -> None:
    """落盘：只追加，不覆盖、不删母本。"""
    if not res["rows"]:
        return
    sink.parent.mkdir(parents=True, exist_ok=True)
    with sink.open("a", encoding="utf-8") as f:
        for row in res["rows"]:
            f.write(row["text"] + "\n")


def _selftest() -> int:
    """反查两条同报：被测对象不误拦 + 违规样本必命中。"""
    tmp = Path(__import__("tempfile").mkdtemp())
    sink = tmp / "RULES.md"
    sink.write_text("1. 已有规则：写作背景材料一律本地存放，不得入资料库。\n", encoding="utf-8")
    corpus = [ln for ln in sink.read_text(encoding="utf-8").splitlines() if NUMBER_RE.match(ln)]

    good = {"text": "采购文件的资格条件与评审因素不得同时设置",
            "reason": "三场合独立重现", "type": "决策判据",
            "source": "2026-12-02/会议纪要.md", "date": "2026-12-02", "confidence": 4}
    dup = {"text": "写作背景材料一律本地存放，不得入资料库。",
           "reason": "抄自已有", "type": "硬约束",
           "source": "旧.md", "date": "2026-11-01", "confidence": 3}
    no_reason = dict(good, reason="")
    sensitive = dict(good, text="口令写在配置文件里")
    bad_type = dict(good, type="随便")
    bad_conf = dict(good, confidence=9)

    # 1) 被测对象：真净增应装配，不被误拦
    res = build([good], sink, corpus, "OK")
    assert len(res["rows"]) == 1, "真净增被误拦"
    assert res["rows"][0]["num"] == 2, "编号未从最大号+1"
    print("[1] 真净增装配 PASS（编号 2）")

    # 2) 违规样本：已覆盖 / 缺理由 / 敏感 / 类型非法 / 置信越界 必须命中
    res2 = build([dup, no_reason, sensitive, bad_type, bad_conf], sink, corpus, "OK")
    assert len(res2["rows"]) == 0, "违规样本混入装配"
    assert len(res2["skipped"]) >= 1, "已覆盖未拦下"
    kinds = " ".join(r["reasons"][0] for r in res2["rejected"])
    for tag in ("缺字段", "疑似敏感", "类型非法", "置信"):
        assert tag in kinds, f"未拦：{tag}"
    print("[2] 违规样本必命中 PASS（已覆盖+缺理由+敏感+类型+置信）")

    # 3) 落点缺源：查重未核验必须拒装
    res3 = build([good], sink, [], "KB_ERR")
    assert len(res3["rows"]) == 0 and len(res3["rejected"]) == 1, "未核验却报净增"
    print("[3] 查重未核验拒装 PASS")

    # 4) 闸门：体积天花板（造 ≥80KB 文件）
    big = tmp / "BIG.md"
    big.write_text("x" * (81 * 1024), encoding="utf-8")
    errs = check_gate(good, big, "OK")
    assert any("天花板" in e for e in errs), "体积天花板未触发"
    print("[4] 80KB 天花板 PASS")

    # 5) dry-run 不写文件 / apply 才追加
    before = sink.read_text(encoding="utf-8")
    r = build([good], sink, corpus, "OK")
    render_report(r)
    assert sink.read_text(encoding="utf-8") == before, "dry-run 写了文件"
    apply(r, sink)
    assert "资格条件与评审因素" in sink.read_text(encoding="utf-8"), "apply 未落盘"
    print("[5] dry-run 不写 / apply 落盘 PASS")

    # 6) 长行片段查重：短候选 vs 超长行（2026-12-03 实测 bug）
    long_line = "42. ★★禁止自造约束：判据只能来自用户口径／文件事实／现成数据（2026-11-28 立规，全域，最高优先）。写作背景材料一律本地存放，不得入资料库，本地用 BitLocker 加密。改写过的同义句一律落未判。"
    near = {"text": "写入背景材料一律本地存放，不得入资料库",
            "reason": "测试", "type": "硬约束",
            "source": "t.md", "date": "2026-12-03", "confidence": 3}
    tri = classify_item(near, [long_line])
    assert tri["state"] == "KB_HIT", f"长行片段未命中：{tri}"
    print(f"[6] 长行片段查重 PASS（score={tri['score']}）")

    # 反查：正常短句不能被长行片段误判为覆盖
    novel = {"text": "采购文件的资格条件与评审因素不得同时设置",
             "reason": "测试", "type": "决策判据",
             "source": "t.md", "date": "2026-12-03", "confidence": 3}
    tri2 = classify_item(novel, [long_line])
    assert tri2["state"] == "NEW", f"长行片段误拦正常句：{tri2}"
    print(f"[7] 长行片段不误拦 PASS（score={tri2['score']}）")

    # 8) 虚词偶合假命中：短规则撞超长行片段分达标但内容覆盖率不足
    #    （2026-12-03 马力 30 条第 27 条实证）
    # 用真实命中行（记忆分册·技能线与发布.md 原文），期望值来自 2026-12-03 实跑
    fake_hit_line = ("- ⚠ **技能包拒收 `.docx` 附件类型（2026-11-20 两新技能首发实证）**：平台上传接口"
                     "对 `400 不允许的文件类型: .docx` 是**真拒**（与 409 假阳性不同类）——含 `.docx` "
                     "样例的发布包被整体拒收，**且该次拒收未占用版本号**（同号重传安全）。发布脚本无样例"
                     "排除机制时，走「dry-run 组装 dist → 手工剔除 `.docx` 样例 → 直调 publish」路径；"
                     "**GitHub 包保留样例，两渠道内容可不同**。changelog 注明「样例由生成器一键再生」。"
                     "**判据**：`.docx` 类附件拒收＝真拒可同号重传；409 版本冲突＝假阳性不可跳号"
                     "（见第 42 行「409 假阳性完整证据链」）——两者处置相反，不可混用。")
    fake = {"text": "处置收入不得侵占、截留、挪用",
            "reason": "测试", "type": "硬约束",
            "source": "t.md", "date": "2026-12-03", "confidence": 3}
    tri3 = classify_item(fake, [fake_hit_line])
    assert tri3["state"] == "NEW", f"虚词偶合假命中未拦：{tri3}"
    assert content_coverage(fake["text"], fake_hit_line) < CONTENT_HIT_MIN
    print(f"[8] 虚词偶合假命中拦下 PASS（score={tri3['score']}, "
          f"coverage={content_coverage(fake['text'], fake_hit_line):.2f}）")
    # 反查：真同义命中内容覆盖率达标，仍判 KB_HIT
    true_line = "写作背景材料一律本地存放，不得入资料库，本地用 BitLocker 加密。"
    tri4 = classify_item(dict(fake, text="写入背景材料一律本地存放，不得入资料库"), [true_line])
    assert tri4["state"] == "KB_HIT", f"真同义命中被内容闸门误拦：{tri4}"
    print(f"[8反查] 真同义命中仍 KB_HIT PASS（coverage="
          f"{content_coverage('写入背景材料一律本地存放，不得入资料库', true_line):.2f}）")

    # 9) 状态闸门（2026-12-03 和欣月 R3 缓议项实证）
    #    违规样本：pending/缓议/待裁 不得装配、不占编号；非法状态须拒绝。
    #    被测对象：approved 正常装配。
    base = {"text": "测试条目内容足够长能通过内容闸门校验",
            "reason": "测试", "type": "决策判据",
            "source": "t.md", "date": "2026-12-03"}
    sink = Path(tempfile.mkdtemp()) / "sink.md"
    corpus9 = ["无关基准行用于让查重核验通过但不命中候选内容"]
    res9 = build([dict(base, status="pending"),
                  dict(base, text="已拍板条目内容足够长能通过内容闸门校验",
                       status="approved"),
                  dict(base, text="非法状态条目内容足够长能通过内容闸门校验",
                       status="不知道")],
                 sink, corpus9, "OK")
    assert len(res9["deferred"]) == 1, f"缓议项未被拦：{res9}"
    assert len(res9["rows"]) == 1, f"approved 未装配：{res9}"
    assert any("状态非法" in "".join(r["reasons"]) for r in res9["rejected"]), \
        f"非法状态未拒绝：{res9}"
    print("[9] 状态闸门 PASS（pending 拦下 / approved 装配 / 非法状态拒绝）")

    print("ALL PASS — 9 组反查两条同报齐")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description="规则构建器：把规则碎片装配成可落盘条目")
    ap.add_argument("--candidates", type=Path, help="候选 JSON 或 md 列表")
    ap.add_argument("--sink", type=Path, help="落点文件（规则语料）")
    ap.add_argument("--fence", action="append", default=[], help="知识库/分册目录或文件，可重复")
    ap.add_argument("--mem", action="append", default=[], help="用户级 MEMORY，可重复")
    ap.add_argument("--dedicated", action="append", default=[], help="专门文档目录，可重复")
    ap.add_argument("--out", type=Path, help="预览报告落文件")
    ap.add_argument("--force", action="store_true", help="允许覆盖 --out 已存在文件")
    ap.add_argument("--apply", action="store_true", help="点头后落盘（默认 dry-run）")
    ap.add_argument("--selftest", action="store_true", help="自检并退出")
    ap.add_argument("--version", action="version", version=f"rule-miner 锻造脚本 v{_VERSION}")
    a = ap.parse_args()

    if a.selftest:
        sys.exit(_selftest())
    if not a.candidates or not a.sink:
        ap.error("需 --candidates 与 --sink（或用 --selftest）")

    paths = a.fence + a.mem + a.dedicated
    corpus = scan_dirs(paths)
    state = "OK" if (corpus or not paths) else "KB_ERR"
    cands = load_candidates(a.candidates)
    res = build(cands, a.sink, corpus, state)
    report = render_report(res)
    if a.out:
        if a.out.exists() and not a.force:
            print(f"报告已存在，拒绝覆盖：{a.out}（加 --force）", file=sys.stderr)
            sys.exit(4)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(report, encoding="utf-8")
    print(report)
    if a.apply:
        for c in res["conflicts"]:
            print(f"[停] 有 {len(res['conflicts'])} 条冲突待裁决，未落盘任何条目", file=sys.stderr)
            sys.exit(5)
        apply(res, a.sink)
        print(f"\n已落盘 {len(res['rows'])} 条 → {a.sink}（{a.sink.stat().st_size} B）")


if __name__ == "__main__":
    main()
