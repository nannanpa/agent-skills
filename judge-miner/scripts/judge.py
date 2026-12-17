#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""判据提取器 · 机检级（不做语义理解，只做枚举＋标记＋去重＋覆盖分档）

设计口径借 rule-miner Step 1「廉价优先」：
  1) 枚举全部 .md，逐行抽"像判据"的行（标记词＋长度过滤）；
  2) 字符 3-gram Jaccard 去重（同一句话在多份函里重复是常态）；
  3) 与规则库逐段比相似度，分 净增 / 待判 / 已覆盖 三档。
模型只看最后的短清单，不读全量。

用法：
  python3 判据提取.py --root <工作区> --rules ~/WorkBuddy/rules --out <输出目录>
  python3 判据提取.py --root . --rules ~/WorkBuddy/rules --min-score 2 --top 60
"""
import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

# ---------- 标记词 ----------
STRONG = ["判据", "一律", "必须", "不得", "禁止", "不许", "只能", "红线", "硬约束", "铁律"]
MEDIUM = ["那么", "反例", "教训", "坑", "口径", "凭据", "先问", "宁可", "即便", "否则", "才算", "不算", "视为"]
COND = ["如果", "若", "只要", "当…时", "一旦", "凡"]
# 任务指示词：出现过多说明这句在说"这一次"，不是在立规则
DEIXIS = ["本轮", "本次", "这份", "该稿", "今天", "明日", "我方", "你方", "请", "待", "已"]


def looks_like_rule(t):
    strong = sum(1 for k in STRONG if k in t)
    cond = sum(1 for k in COND if k in t)
    medium = sum(1 for k in MEDIUM if k in t)
    deixis = sum(1 for k in DEIXIS if k in t)
    if deixis >= 3:
        return 0
    score = strong * 3 + cond * 2 + medium
    if strong == 0 and cond == 0:
        return 0
    return score
NOISE_DIRS = {".git", "node_modules", "dist", "__pycache__", "staging-沉淀-20261116"}

# ── 扫描范围（白名单治根）────────────────────────────────────────────
# 白名单是"枚举的来源"，不是"事后的过滤器"：不进入 walk 的目录，
# 连"读进内存"这一步都不会发生（读进来就出境了，展示前再删洗不掉）。
SCOPE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}$")   # 时间戳工作区
SCOPE_BAN = {"记忆分册", "rules", ".workbuddy"}                    # 名字命中即不扫
# 只写"备份/快照/bak"及英文 backup/snapshot，不要写 _v\d+_——合并基线_v3/v4/v5 是真信号，
# 按带版本号一律排除会把这个信号一起杀掉。
# backup/snapshot 分支 2026-12-03 补：bak 匹配不到 backup，曾漏扫 backup/ 下的技能副本。
SCOPE_BAN_PAT = re.compile(r"备份|快照|bak|backups?|snapshots?", re.IGNORECASE)


def scoped_walk(root, only=None, exclude=None, allow_broad=False):
    """枚举范围内的目录树。默认只放行时间戳命名的工作区（正向白名单）。"""
    root = Path(root).expanduser()
    only_re = re.compile(only) if only else SCOPE_RE
    ban = set(SCOPE_BAN)
    if exclude:
        ban |= {x for x in exclude if x}
    tops = [d for d in sorted(root.iterdir()) if d.is_dir()] if root.is_dir() else []
    if not allow_broad:
        # 正向白名单只卡顶层：非时间戳目录默认不扫
        all_tops = tops
        tops = [d for d in tops if only_re.match(d.name)]
        # 2026-12-03 补：root 指错层级（指向工作区本身而非其父目录）时，
        # 顶层全是工作区子目录（output/、sources/ 等），白名单过滤后为空 → 静默 0 条。
        # 原始 tops 非空但过滤后为空，几乎必是层级错，明确告警而不是让空池冒充"扫完了"。
        if all_tops and not tops:
            print(f"[警告] --root={root} 下有 {len(all_tops)} 个子目录，但无一匹配白名单"
                  f" {only_re.pattern}；若 root 指向了时间戳工作区本身（应指向其父目录），"
                  f"会静默扫出 0 条。确认层级或改用 --allow-broad。", file=sys.stderr)
    for d in tops:
        if d.name in ban or SCOPE_BAN_PAT.search(d.name):
            continue
        for dirpath, dirnames, filenames in os.walk(d):
            # 禁止项在每一层都卡，不只是顶层
            dirnames[:] = [x for x in dirnames
                           if not x.startswith(".") and x not in NOISE_DIRS
                           and x not in ban and not SCOPE_BAN_PAT.search(x)]
            yield dirpath, dirnames, filenames


LINE_MIN, LINE_MAX = 12, 200


def read_lines(p):
    try:
        return p.read_text(errors="ignore").splitlines()
    except OSError:
        return []


def is_candidate(line, strong_hit=1, medium_hit=1):
    t = line.strip().lstrip("-*0123456789.、）) ")
    if not (LINE_MIN <= len(t) <= LINE_MAX):
        return None
    # 代码块、命令、表格竖线过多、纯路径行：不是判据
    if t.startswith(("$", "```", "grep ", "python", "cd ", "|")) or t.count("`") > 4:
        return None
    if t.count("|") > 3:
        return None
    return looks_like_rule(t)


def norm(s):
    s = re.sub(r"[|*`#>：:；;，,。.\s（）()「」“”\"'-]", "", s)
    return s


def grams(s, n=3):
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def jac(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def auto_thr(lines):
    """叙事体（表格/编号密集）降门槛到 3；说明体/代码型保持 5。"""
    n = max(1, len(lines))
    dense = sum(1 for l in lines if l.count("|") >= 2 or re.search(r"[①②③④⑤⑥⑦⑧⑨⑩]", l))
    return 3 if dense / n > 0.15 else 5


def collect(root, min_score, scope=None):
    root = Path(root).expanduser()
    rows = []
    stat = {"叙事体": 0, "说明体": 0}
    scope = scope or {}
    for dirpath, dirnames, filenames in scoped_walk(root, **scope):
        for fn in filenames:
            if not fn.endswith(".md"):
                continue
            p = Path(dirpath) / fn
            lines = read_lines(p)
            if min_score >= 0:
                thr = min_score
            else:
                thr = auto_thr(lines)
                stat["叙事体" if thr == 3 else "说明体"] += 1
            for i, line in enumerate(lines, 1):
                sc = is_candidate(line)
                if sc is None or sc < thr:
                    continue
                t = line.strip().lstrip("-*0123456789.、）) ")
                rows.append({"file": str(p.relative_to(root)), "line": i, "score": sc, "text": t})
    return rows, stat


def dedupe(rows, thr=0.72):
    rows = sorted(rows, key=lambda r: (-r["score"], -len(r["text"])))
    kept = []
    for r in rows:
        g = grams(norm(r["text"]))
        dup = None
        for k in kept:
            if jac(g, k["_g"]) >= thr:
                dup = k
                break
        if dup:
            dup["also"].append(f'{r["file"]}:{r["line"]}')
        else:
            r["_g"] = g
            r["also"] = []
            kept.append(r)
    return kept


def load_rule_grams(rules):
    """规则库按"块"取 gram：空行分块，块长 20–400 字；单行太短会虚高相似度。"""
    blocks = []
    for p in rules:
        p = Path(p).expanduser()
        files = list(p.glob("*.md")) if p.is_dir() else [p]
        for f in files:
            if ".bak" in f.name:
                continue
            buf = []
            for line in read_lines(f) + [""]:
                t = line.strip()
                if not t or t.startswith("#"):
                    chunk = "".join(buf).strip()
                    if 20 <= len(chunk) <= 400:
                        blocks.append((f.name, grams(norm(chunk))))
                    buf = []
                else:
                    buf.append(t)
    return blocks


def classify(rows, rule_grams, cov=0.45, maybe=0.28):
    """用"候选 trigram 被规则块覆盖的比例"，比双向 Jaccard 更适合长短悬殊的一对。"""
    for r in rows:
        best, where = 0.0, ""
        for name, g in rule_grams:
            if not r["_g"]:
                continue
            v = len(r["_g"] & g) / len(r["_g"])
            if v > best:
                best, where = v, name
        r["sim"], r["best_rule"] = round(best, 2), where
        # 逐字近似的才敢判"已覆盖"；其余是"未判"，交模型
        r["tag"] = "已覆盖(逐字近)" if best >= cov else ("待判(部分重合)" if best >= maybe else "未判")
    return rows




# ============ skill 模式：skill-miner 第 0–1 步的机械部分 ============
DATE_RE = re.compile(r"(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})|(\d{4})[-_.](\d{2})[-_.](\d{2})")
STOP = {"dsh", "wb", "函", "回函", "回执", "回应", "复", "版", "md", "py", "记", "稿"}


def stem(name):
    s = re.sub(r"\.(md|py|json|docx|xlsx)$", "", name)
    s = re.sub(r"20\d{2}[-_.]?\d{2}[-_.]?\d{2}", "", s)
    s = re.sub(r"\d+", "", s)
    return s.strip("-_ ")


def words(name):
    s = stem(name)
    return {w for w in re.findall(r"[\u4e00-\u9fa5]{2,}|[a-z_]{3,}", s.lower())} - STOP


def scan_all(root, scope=None):
    root = Path(root).expanduser()
    md, py = [], []
    scope = scope or {}
    for dirpath, dirnames, filenames in scoped_walk(root, **scope):
        for fn in filenames:
            p = Path(dirpath) / fn
            rel = p.relative_to(root)
            if fn.endswith(".md"):
                md.append(rel)
            elif fn.endswith(".py"):
                py.append(rel)
    return md, py


def skill_mode(root, skills_dir=None, out="staging-沉淀-20261116", scope=None):
    md, py = scan_all(root, scope=scope)
    # 场合：目录 × 月份（根层大量散件按月份归并，避免"一个根目录=一个场合"）
    occ = {}
    for rel in md + py:
        m = DATE_RE.search(rel.name)
        month = f"{m.group(1) or m.group(4)}-{m.group(2) or m.group(5)}" if m else "无日期"
        occ.setdefault((str(rel.parent), month), []).append(rel)

    print(f"[场合] {len(occ)} 个（目录×月份）｜ md {len(md)} ｜ py {len(py)}")
    rows = sorted(occ.items(), key=lambda kv: -len(kv[1]))[:12]
    for (d, mo), fs in rows:
        pys = sum(1 for f in fs if f.suffix == ".py")
        print(f"  {len(fs):>4} 件 (py {pys:>2})  {d:<22}{mo}")

    # 脚本族：去掉数字后的基名，跨场合出现 2 次以上＝同一件事被反复重写
    fam = Counter()
    where = {}
    for rel in py:
        k = stem(rel.name)
        fam[k] += 1
        where.setdefault(k, set()).add(str(rel.parent))
    print("\n[脚本族] 跨目录反复出现（缺护栏信号，按 目录数 排序）")
    for k, n in sorted(fam.items(), key=lambda kv: (-len(where[kv[0]]), -kv[1]))[:12]:
        dirs = where[k]
        if len(dirs) >= 2:
            print(f"  {len(dirs)} 目录 / {n} 次  {k}   ← {', '.join(sorted(dirs)[:3])}")

    # 词频：跨场合反复出现的主题词
    wf, wdir = Counter(), {}
    for rel in md:
        for w in words(rel.name):
            wf[w] += 1
            wdir.setdefault(w, set()).add(str(rel.parent))
    print("\n[主题词] 跨目录出现 ≥3 次")
    for w, n in wf.most_common(15):
        if len(wdir[w]) >= 3:
            print(f"  {n:>3} 次 / {len(wdir[w])} 目录  {w}")

    # 与现有技能 / 旧提案名单比对（查重）
    if skills_dir:
        sk = {d.name for d in Path(skills_dir).expanduser().iterdir() if d.is_dir()}
        print(f"\n[查重] 现有技能 {len(sk)} 个：{'、'.join(sorted(sk)[:12])}…")
    data = {"场合数": len(occ), "md": len(md), "py": len(py),
            "脚本族": {k: {"次数": v, "目录数": len(where[k])} for k, v in fam.items() if len(where[k]) >= 2},
            "场合": [{"目录": d, "月份": mo, "件数": len(fs)} for (d, mo), fs in occ.items()]}
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "skill-池.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(f"\n→ {Path(out)/'skill-池.json'}")




# ============ cand 模式：技能候选的机械初判 ============
def cand_mode(root, skills_dir=None, out="staging-沉淀-20261116", status=None, cmap=None, scope=None):
    """簇＝顶层目录；三个机械量：跨月数（目录×月份）、脚本族数、最大族规模。
    只在"有事实、无结论"的层面给信号；建不建仍归人。"""
    root = Path(root).expanduser()
    clusters = {}
    scope = scope or {}
    for dirpath, dirnames, filenames in scoped_walk(root, **scope):
        for fn in filenames:
            if not fn.endswith((".md", ".py")):
                continue
            rel = (Path(dirpath) / fn).relative_to(root)
            if len(rel.parts) < 2:
                continue
            key = rel.parts[0]
            c = clusters.setdefault(key, {"md": 0, "py": 0, "months": set(), "fams": Counter()})
            c["md" if fn.endswith(".md") else "py"] += 1
            m = DATE_RE.search(fn)
            import datetime
            if m:
                mo = f"{m.group(1) or m.group(4)}-{m.group(2) or m.group(5)}"
            else:
                mo = datetime.date.fromtimestamp((Path(dirpath) / fn).stat().st_mtime).strftime("%Y-%m")
            c["months"].add(mo)
            if fn.endswith(".py"):
                c["fams"][stem(fn)] += 1

    alias = {}
    if cmap and Path(cmap).expanduser().is_file():
        alias = json.loads(Path(cmap).expanduser().read_text()).get("簇到技能", {})
    pub = {}
    if status and Path(status).expanduser().is_file():
        d = json.loads(Path(status).expanduser().read_text())
        pub = {i.get("name"): i.get("publish_state", "?") for i in d.get("items", [])}

    skills = set()
    if skills_dir and Path(skills_dir).expanduser().is_dir():
        skills = {d.name for d in Path(skills_dir).expanduser().iterdir() if d.is_dir()}

    rows = []
    for k, c in clusters.items():
        n = c["md"] + c["py"]
        if n < 3:
            continue
        big = max(c["fams"].values()) if c["fams"] else 0
        rows.append({"簇": k, "件": n, "md": c["md"], "py": c["py"],
                     "跨月数": len(c["months"]), "族": len(c["fams"]), "最大族": big,
                     "月份": sorted(c["months"]), "同名技能": k if k in skills else "",
                     "状态": pub.get(alias.get(k, k), "未登记")})
    rows.sort(key=lambda r: (-r["件"]))
    print(f"{'簇':<24}{'件':>4}{'py':>4}{'跨月数':>6}{'最大族':>6}  {'月份':<11}{'同名技能':<16}状态")
    for r in rows:
        print(f"{r['簇']:<24}{r['件']:>4}{r['py']:>4}{r['跨月数']:>6}{r['最大族']:>6}  "
              f"{','.join(r['月份']):<11}{r['同名技能']:<16}{r['状态']}")
    print("\n判读提示：跨月数≥2 只是'可能重发'的必要条件，真正的'场合'要读 skill 池的 kind=场合 条目"
          "（目录×月份）；最大族≥10 说明同一件事被重写十遍以上（缺护栏），"
          "但重写发生在一次任务里仍只算 1 个场合——三者要分开看。")
    print("状态口径（miner-skill-status/v1）：只有 publish_state=已发布 才算'已覆盖'；"
          "已成形未发布＝已建·不可重提；未登记＝状态识别不出，按不可自建处理。")
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "cand-池.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    print(f"→ {Path(out)/'cand-池.json'}")




# ============ pool.json：三方共用的池子格式（miner-pool/v1） ============
SCHEMA = "miner-pool/v1"
ZERO = {"generated_at": None}   # 刻意留空：带时间戳就不可复现了


def make_item(i, kind, file, line=None, text="", score=0, tag="", dup=0, extra=None):
    return {"id": f"{kind[:1]}{i:04d}", "kind": kind, "file": file, "line": line,
            "text": text, "score": score, "tag": tag, "dup": dup, "extra": extra or {}}


def write_pool(path, mode, root, items):
    pool = {"schema": SCHEMA, "tool": "judge-miner", "mode": mode, "root": str(root),
            "meta": ZERO, "count": len(items), "items": items}
    Path(path).write_text(json.dumps(pool, ensure_ascii=False, indent=1, sort_keys=False))
    return len(items)


def read_pool(path):
    pool = json.loads(Path(path).read_text())
    if pool.get("schema") != SCHEMA:
        raise SystemExit(f"[E3] schema 不是 {SCHEMA}：{pool.get('schema')!r}。本工具不猜旧格式。")
    return pool


def summarize(pool, top=10):
    by_tag = Counter(i["tag"] or "-" for i in pool["items"])
    by_kind = Counter(i["kind"] for i in pool["items"])
    files = {i["file"] for i in pool["items"]}
    print(f"schema={pool['schema']} mode={pool['mode']} 共 {pool['count']} 条 / {len(files)} 个文件")
    print("  按类型: " + " ".join(f"{k}={v}" for k, v in by_kind.most_common()))
    print("  按分档: " + " ".join(f"{k}={v}" for k, v in by_tag.most_common()))
    print("  前 %d 条：" % top)
    for i in pool["items"][:top]:
        loc = f"{i['file']}:{i['line']}" if i.get("line") else i["file"]
        print(f"    [{i['tag'] or '-'}] {loc}  {i['text'][:46]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--rules", nargs="*", default=[])
    ap.add_argument("--out", default="staging-沉淀-20261116")
    ap.add_argument("--min-score", type=int, default=-1, help="-1=按文体自动（叙事体3/说明体5）；给值则全局统一")
    ap.add_argument("--max-items", type=int, default=400, help="自动门槛炸池时的回收上限")
    ap.add_argument("--top", type=int, default=0)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--mode", choices=["rule", "skill", "cand"], default="rule")
    ap.add_argument("--skills", default=os.path.expanduser("~/.workbuddy/skills"))
    ap.add_argument("--status", default="", help="miner-skill-status/v1 台账路径")
    ap.add_argument("--map", default="", help="簇名→技能名的桥接表（JSON：{\"簇到技能\":{…}}）")
    ap.add_argument("--emit", default="", help="把结果写成 pool.json")
    ap.add_argument("--consume", default="", help="读一份 pool.json 并汇总")
    ap.add_argument("--only", default="", help="扫描范围正则（覆盖默认时间戳白名单），用于用户指定的非时间戳目录")
    ap.add_argument("--exclude", default="", help="追加禁止项，逗号分隔的名字")
    ap.add_argument("--allow-broad", action="store_true", help="扫大根必须显式声明（默认只放行时间戳工作区）")
    a = ap.parse_args()

    scope = {"only": a.only or None,
             "exclude": [x for x in a.exclude.split(",") if x],
             "allow_broad": a.allow_broad}
    if a.allow_broad:
        print("[范围] 宽域扫描：本次为扫大根，越界内容不计入池子（--allow-broad 已显式声明）")

    if a.consume:
        summarize(read_pool(a.consume), a.top or 10)
        return 0
    if a.mode == "cand":
        cand_mode(a.root, a.skills, a.out, a.status, a.map, scope=scope)
        if a.emit:
            rows_ = json.loads((Path(a.out) / "cand-池.json").read_text())
            items = [make_item(n, "簇", r["簇"], None, f'{r["件"]} 件／py {r["py"]}',
                               r["件"], "", dup=r["最大族"],
                               extra={"跨月数": r["跨月数"], "族": r["族"], "同名技能": r["同名技能"]})
                     for n, r in enumerate(rows_, 1)]
            print(f"→ pool {write_pool(a.emit, 'cand', a.root, items)} 条")
        return 0
    if a.mode == "skill":
        skill_mode(a.root, a.skills, a.out, scope=scope)
        if a.emit:
            d = json.loads((Path(a.out) / "skill-池.json").read_text())
            items = [make_item(n, "场合", x["目录"], None, f'{x["月份"]}／{x["件数"]} 件',
                               x["件数"], "", extra={"月份": x["月份"]}) for n, x in enumerate(d["场合"], 1)]
            items += [make_item(n + len(items), "脚本族", k, None, k, v["次数"],
                                "", v["目录数"]) for n, (k, v) in enumerate(d["脚本族"].items(), 1)]
            print(f"→ pool {write_pool(a.emit, 'skill', a.root, items)} 条")
        return 0

    rows, stat = collect(a.root, a.min_score, scope=scope)
    if a.min_score < 0:
        print(f"[门槛] 自动：叙事体 {stat['叙事体']} 个文件用 3；说明体 {stat['说明体']} 个用 5")
        if len(rows) > a.max_items:
            # 池子够小是本技能的第一判据：降门槛炸池子就回收
            print(f"[门槛] 自动降到 3 后 {len(rows)} 条 > 上限 {a.max_items}，回收为统一 5")
            rows, stat = collect(a.root, 5, scope=scope)
            if len(rows) > a.max_items:
                # 回收后仍超限：把"池子太大"从静默状态改成可见状态（0.5.1 提案第3条）
                print(f"[池子] 回收后仍 {len(rows)} 条 > 上限 {a.max_items}，建议缩小扫描根（--only 指定范围）或提高 --min-score")
    raw = len(rows)
    uniq = dedupe(rows)
    rg = load_rule_grams(a.rules) if a.rules else []
    if rg:
        uniq = classify(uniq, rg)
    for r in uniq:
        r.pop("_g", None)
    order = {"未判": 0, "待判(部分重合)": 1, "已覆盖(逐字近)": 2}
    uniq.sort(key=lambda r: (order.get(r.get("tag", ""), 3), -r["score"]))
    if a.top:
        uniq = uniq[:a.top]

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "判据候选.json").write_text(json.dumps(uniq, ensure_ascii=False, indent=1))

    if a.emit:
        items = [make_item(n, "判据句", r["file"], r["line"], r["text"], r["score"],
                           r.get("tag", ""), len(r["also"]),
                           extra={"sim": r.get("sim", 0), "rule": r.get("best_rule", "")})
                 for n, r in enumerate(uniq, 1)]
        print(f"→ pool {write_pool(a.emit, 'rule', a.root, items)} 条")

    by_tag = Counter(r.get("tag", "-") for r in uniq)
    print(f"抽到候选行 {raw} ｜ 去重后 {len(uniq)} ｜ " +
          " ".join(f"{k}={v}" for k, v in by_tag.items()))
    print(f"{'档':<4}{'相似':<5}{'出处':<46}判据")
    for r in uniq[:20]:
        print(f"{r.get('tag','-'):<4}{r.get('sim',0):<5}{r['file']+':'+str(r['line']):<46}{r['text'][:52]}")
    if not a.json:
        md = out / "判据候选.md"
        with md.open("w") as f:
            f.write("| 档 | 相似 | 判据 | 出处 | 另见 |\n|---|---|---|---|---|\n")
            for r in uniq:
                f.write(f"| {r.get('tag','-')} | {r.get('sim',0)} | {r['text']} | "
                        f"{r['file']}:{r['line']} | {len(r['also'])} 处 |\n")
        print(f"\n明细 → {md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
