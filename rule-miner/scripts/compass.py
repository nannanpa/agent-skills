#!/usr/bin/env python3
"""compass.py — 入册罗盘的机检预筛件（rule-miner 第五脚本）。

定位：对一批提案候选跑机械检查（查重命中／落点册状态／干货初筛），
输出每条候选的建议分支报告。**语义三态（已覆盖／冲突／净增）必须人工裁决**——
本脚本只做机检预筛，不替代人（读池红线同源）。

可移植性约束（2026-12-15 立）：
- 不写死任何分册名／册数／路径：落点候选集完全来自 --kb 参数；
- 未传 --kb 时降级运行：只出干货初筛，落点分支标「待配置」；
- 体积线数值可覆盖（--warn/--cap），默认值仅为作者环境惯例。

用法：
  python3 compass.py --proposal 提案.md [--kb DIR ...] [--warn N] [--cap N]
                     [--json] [--out FILE] [--selftest]

退出码：0 完成（含降级）／2 用法错／3 自检失败。
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

# ---- 版本：单一真源＝SKILL.md frontmatter（2026-12-18 a 案，与四脚本同规）----
# compass 不自带版本字面量；升版只改 SKILL.md frontmatter 一处。
_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SKILL_PATH = os.path.join(_SKILL_DIR, "SKILL.md")


def _load_version():
    """从 SKILL.md frontmatter 取 version。取不到即硬退出，绝不 fallback 到写死值。"""
    try:
        with open(_SKILL_PATH, encoding="utf-8") as f:
            head = f.read(4096)
        m = re.search(r"^version:\s*([0-9]+\.[0-9]+\.[0-9]+)\s*$", head, re.M)
        v = m.group(1) if m else None
    except Exception as e:
        sys.stderr.write(f"FATAL: 读不到 {_SKILL_PATH} 的版本：{e}\n")
        sys.exit(6)
    if not v:
        sys.stderr.write(f"FATAL: {_SKILL_PATH} frontmatter 缺 version\n")
        sys.exit(6)
    return v


VERSION = _load_version()

# 干货初筛的叙事标志词（启发式，命中≠废话，供人工复核）
NARRATIVE_MARKS = re.compile(
    r"本次任务|当天|那天|当日|实测数字|序时进度|经办人|项目编号|\d{4}-\d{2}-\d{2} \d{2}:\d{2}"
)
# 条目切分：rule-miner 交付格式（数字编号条 / 加粗条）
ENTRY_HEAD = re.compile(r"^(?:\d+\.\s|-\s\*\*［)")
MIN_ENTRY_BYTES = 60


SEC_CAND = re.compile(r"^## 一、挖")


def split_entries(text: str):
    """把提案文本切成候选条。
    2026-12-18 修切条粒度：识别 rule-miner 交付包结构——含「## 一、挖」的整包
    只取该节到下一个「## 」之间的候选行（验收清单等元数据节的编号行不是候选，
    混入会把交付包切成一堆假条目）；普通提案仍按编号/加粗条启发式切分。"""
    lines = text.split("\n")
    starts = [i for i, ln in enumerate(lines) if SEC_CAND.match(ln)]
    if starts:
        s = starts[0] + 1
        e = next((j for j in range(s, len(lines)) if lines[j].startswith("## ")), len(lines))
        lines = lines[s:e]
    entries, cur = [], []
    for ln in lines:
        if ENTRY_HEAD.match(ln) and cur:
            entries.append("\n".join(cur).strip())
            cur = [ln]
        else:
            cur.append(ln)
    if cur:
        tail = "\n".join(cur).strip()
        if tail:
            entries.append(tail)
    return [e for e in entries if len(e.encode()) >= MIN_ENTRY_BYTES]


def keyword_of(entry: str):
    """从条目抽 2-4 个核验关键词：ASCII 词优先（API/文件名/术语最独特），
    中文取加粗词组与前段名词。启发式，抽不出时报告标"人工补"。"""
    out, seen = [], set()

    STOP = {"方法论", "坑与教训", "决策判据", "模板范式", "硬约束", "口径", "溯源", "置信", "类型", "判据"}
    def add(k):
        k = k.strip("★／/的与和、（）()。")
        if len(k) >= 2 and k not in seen and k not in STOP and not re.match(r"^[\u4e00-\u9fff]{1,4}(教训|方法论|判据|范式|口径)$", k):
            seen.add(k)
            out.append(k)

    # ① ASCII 词（≥3 字符，最独特的锚点）
    for k in re.findall(r"[A-Za-z_][A-Za-z0-9_\-.]{2,}", entry):
        add(k)
        if len(out) >= 3:
            break
    # ② 中文：加粗词组切片（超长词组取其中 2-8 字名词片段）
    if len(out) < 4:
        for grp in re.findall(r"\*\*([^*]{2,40})\*\*", entry):
            for frag in re.findall(r"[\u4e00-\u9fff]{2,8}", grp):
                add(frag)
                if len(out) >= 4:
                    break
            if len(out) >= 4:
                break
    return out[:4]


# 泛词判定：一词命中 ≥ 此文件数（跨单册）视作泛词——命中面过宽，不作查重命中，
# 只在报告标「泛词」供人工补专属词（2026-12-18 修 3.2.0 评审 blocker ②：泛词假命中）
GENERIC_FILE_LIMIT = 5


def kb_hit(kws, kb_dirs):
    """在各落点目录 grep 关键词，返回 (hits, generic)。
    hits={册名: [(词, 命中文件列表)]}；generic=命中面过宽的泛词（不作数，供人工补词）。
    只做机械命中；一词在任一册命中面 ≥ GENERIC_FILE_LIMIT 即全局列泛词，其命中一律不计。"""
    counts, errors = {}, set()
    for d in kb_dirs:
        name = Path(d).name or str(d)
        for kw in kws:
            try:
                r = subprocess_grep(kw, d)
            except Exception:
                errors.add(kw)
                continue
            counts.setdefault(kw, {})[name] = r  # r=(总数,样例文件) 或 None(无命中)
    generic = sorted(kw for kw, per in counts.items()
                     if any(isinstance(v, tuple) and v[0] >= GENERIC_FILE_LIMIT
                            for v in per.values()))
    hits = {}
    for d in kb_dirs:
        name = Path(d).name or str(d)
        found = [(kw, counts[kw][name][1]) for kw in kws
                 if kw not in generic and kw in counts and counts[kw].get(name)]
        err_kws = [kw for kw in kws if kw in errors and kw not in generic]
        if found:
            hits[name] = found
        elif err_kws:
            hits[name] = "KB_ERR"
    return hits, generic, sorted(errors)


def subprocess_grep(kw, d):
    import subprocess
    r = subprocess.run(["grep", "-rlF", "--exclude=*.bak*", "--exclude=*.bak",
                        kw, str(d)], capture_output=True, text=True, timeout=30)
    if r.returncode >= 2 or (r.returncode == 1 and (r.stderr or "").strip()):
        # grep：0=有命中；1=无命中（BSD 下权限错误也 exit 1 但 stderr 有内容——
        # 带 stderr 的 1 是真错误，不得静默当"无命中"；GNU 权限错是 exit 2）
        raise RuntimeError(f"grep exit {r.returncode}: {(r.stderr or '').strip()[:80]}")
    files = [l for l in r.stdout.split("\n") if l]
    return (len(files), files[:3]) if files else None


def narrative_ratio(entry: str):
    """叙事标志词密度（命中处 / 百字），启发式。"""
    if not entry:
        return 0.0
    marks = len(NARRATIVE_MARKS.findall(entry))
    return round(marks * 100 / max(len(entry), 1), 1)


def branch_suggest(hits, dry_ratio, has_kb, kws=None, generic=None, kb_missing=None, errors=None):
    """建议分支文字（引用罗盘判据，最终人工裁决）。
    kws/generic：本条抽出的关键词与泛词列表——空词／纯泛词都不得冒充「未命中」或「查重命中」；
    kb_missing：传了 --kb 但路径不存在的目录——查重没跑全，不得报「未传 --kb」或「未命中」；
    errors：核验失败词——即便另有命中也如实报「查重不完整」，不以部分命中下结论。"""
    if not has_kb:
        if kb_missing:
            return (f"落点路径缺失（{'、'.join(kb_missing)}）→ 补齐路径重跑；"
                    "查重未执行，不作「未命中」判定")
        return "落点「待配置」（未传 --kb）：仅完成干货初筛；配落点后重跑得查重与分支"
    if kws is not None and not kws:
        return "关键词未抽出 → 人工补专属词重跑；机械查重不作「未命中」判定（无词不冒充查重干净）"
    if hits and any(v == "KB_ERR" for v in hits.values()):
        return "核验失败（KB_ERR）→ 补齐基准重跑，不以失败冒充净增"
    if kb_missing:
        return (f"查重不完整（落点缺失：{'、'.join(kb_missing)}）→ 补齐路径重跑；"
                "不以部分落点的查重下结论")
    if errors:
        return (f"查重不完整（{'、'.join(errors)} 核验失败）→ 补齐基准重跑；"
                "部分命中不作查重结论")
    if generic and not hits:
        return (f"关键词泛化（{'、'.join(generic)} 命中面过宽不作数）→ 人工补专属词重跑；"
                "泛词命中不判查重命中")
    if hits:
        return "查重命中 → 人工判语义：已覆盖→改旧条／冲突→交裁决／真补充→修册并入（细则 references/修册判据.md）"
    if dry_ratio >= 3.0:
        return "干货初筛偏低 → 人工判：叙事占比高→先提炼机制层再入册／或「不立」"
    return "机械查重未命中 → 人工判三态：真净增→按落点状态走修册（超线先压缩或 size_reason）／无册→建册"


def selftest():
    ok = True
    e = "1. **［口径］判据正文**：内容足够长，**关键词**加粗，附溯源日期。- 续行"
    ents = split_entries("# 头部说明\n\n" + e)
    assert len(ents) == 1 and "判据正文" in ents[0], "切条失败"
    assert keyword_of(e), "关键词抽取失败"
    assert "sysfs" in keyword_of("读 Linux sysfs 文本属性用 cat 直接读（如 life_time）"), "ASCII 词抽取失败"
    assert narrative_ratio("本次任务实测数字 2026-01-01 08:00") > 0, "叙事密度失败"
    assert branch_suggest(None, 0.0, False).startswith("落点「待配置」"), "降级分支失败"
    # 2026-12-18 修复反查：空词／泛词不冒充未命中或查重命中（blocker ①②）
    assert branch_suggest({}, 0.0, True, kws=[]).startswith("关键词未抽出"), "空关键词分支失败"
    assert branch_suggest({}, 0.0, True, kws=["python"], generic=["python"]).startswith("关键词泛化"), "泛词分支失败"
    assert "查重命中" in branch_suggest({"册A": [("sysfs", ["f.md"])]}, 0.0, True,
                                          kws=["sysfs", "python"], generic=["python"]), "泛词旁真命中被误杀"
    assert branch_suggest(None, 0.0, True).startswith("机械查重未命中"), "未命中分支失败"
    # 12-18 三轮：缺路径／部分核验失败不吞错／交付包切条回归
    assert branch_suggest(None, 0.0, False, kb_missing=["/x"]).startswith("落点路径缺失"), "缺路径分支失败"
    assert "查重不完整" in branch_suggest({"册": [("kw", ["f.md"])]}, 0.0, True,
                                            kws=["kw", "bad"], errors=["bad"]), "部分核验失败分支失败"
    _pkg = ("# 交付包\n\n> 输入：2 条\n\n## 一、挖\n\n"
            "1. [口径] 环境核实以主目录版本为准 bak 旧加载物不作数 ｜源：a ｜置信：4\n"
            "2. [口径] 装配格式与分册体例不一致按体例规整包装 ｜源：b ｜置信：3\n\n"
            "## 四、验收\n\n1. 字段格式拒绝 0 条\n2. 体积闸门\n3. 查重三态\n"
            "4. 状态\n5. 原子性\n6. 反查\n7. 落地后核对\n")
    _pe = split_entries(_pkg)
    assert len(_pe) == 2 and all("验收" not in x and "闸门" not in x for x in _pe), "交付包切条回归失败"
    # 12-18 五轮：五段真实交付包（仿 deliver.py render 结构）切条回归＋render 四态文本断言
    _pkg5 = ("# 一次交付包 · rule-miner v3.2.0 · 2026-12-18\n\n"
             "> 输入：2 条候选（口径 2）｜落点：`/tmp/sink`｜查重基准状态：fresh。\n"
             "> 本包默认 dry-run：未写任何规则文件。最后一刀在第五节，由你裁决。\n\n"
             "## 一、挖（上游萃取好的候选）\n\n"
             "1. [口径] 环境核实以主目录版本为准 bak 旧加载物不作数 ｜源：a ｜置信：4\n"
             "2. [口径] 装配格式与分册体例不一致按体例规整包装 ｜源：b ｜置信：3\n\n"
             "## 二、锻（装配预览）\n\n## 三、检（规则库体检 · 只读）\n\n"
             "- 编号：44 条，重号 0，缺号 0\n- 语义重复候选：0 对\n\n"
             "## 四、按标准验收清单逐项核（RULE-ARCHITECTURE §六）\n\n"
             "1. 字段/格式：由 build 闸门①核，拒绝 0 条，无\n"
             "2. 体积：落点体积闸门由 build 闸门②核\n"
             "3. 查重三态：KB_HIT 0 条、冲突 0 条、NEW 2 条\n"
             "4. 状态：pending/缓议/待裁 0 条\n"
             "5. 原子性：冲突 0 条、拒绝 0 条\n"
             "6. 反查两条同报：由 deliver.py --selftest 核\n"
             "7. 落地后核对：dry-run 零写入\n\n"
             "## 五、待你裁决（决定权交人）\n\n"
             "以下 2 条已装配成编号条目、尚未落盘。请逐条判两件事：\n"
             "- 这条成不成立？\n- 要不要升成全局规则？\n"
             "- [ ] 环境核实以主目录版本为准\n- [ ] 装配格式按体例规整\n")
    _p5 = split_entries(_pkg5)
    assert len(_p5) == 2 and all("闸门" not in x and "dry-run" not in x for x in _p5), \
        "五段交付包切条回归失败"

    def _it(**kw):
        base = {"no": 1, "keywords": ["kw"], "narrative_density": 0.0,
                "generic_kws": [], "kb_errors": [], "kb_missing": [],
                "kb_configured": True, "kb_hits": {}, "suggest": "s"}
        base.update(kw)
        return base

    def _r(items):
        return render_text({"version": VERSION, "entries": len(items),
                            "kb_configured": [], "kb_missing": [], "items": items})

    assert "未配置落点 --kb" in _r([_it(kb_configured=False)]), "render 未配置态失败"
    assert "落点缺失" in _r([_it(kb_missing=["/x"])]), "render 缺路径态失败"
    assert "核验失败词见上" in _r([_it(kb_errors=["bad"])]), "render 核验失败态失败"
    assert "泛词已滤" in _r([_it(generic_kws=["python"])]), "render 泛词态失败"
    assert "查重命中：无（机械层）" in _r([_it()]), "render 真无命中态失败"
    # 12-18 四轮：混缺分支／kb_hit 真错误路径（KB_ERR 不静默）
    assert branch_suggest({"册": [("kw", ["f.md"])]}, 0.0, True, kws=["kw"],
                          kb_missing=["/gone"]).startswith("查重不完整"), "混缺分支失败"
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        _d = Path(td) / "noperm"
        _d.mkdir()
        (_d / "a.md").write_text("x", encoding="utf-8")
        _h, _g, _e = None, None, None
        try:
            import os as _os
            _os.chmod(_d, 0o000)
            _h, _g, _e = kb_hit(["sysfs"], [_d])
        finally:
            import os as _os
            _os.chmod(_d, 0o755)
        assert _e == ["sysfs"], f"kb_hit 真错误未入 errors：{_e!r}"
    print(f"compass.py {VERSION} 自检通过")
    return 0


def main():
    ap = argparse.ArgumentParser(description="入册罗盘机检预筛件（人工裁决不替代）")
    ap.add_argument("--proposal", metavar="FILE", help="提案文本（rule-miner 交付格式或分段文本）")
    ap.add_argument("--kb", metavar="DIR", action="append", default=None,
                    help="落点候选目录（可多次传）；不传则降级运行")
    ap.add_argument("--warn", type=int, default=65536, metavar="BYTES",
                    help="册预警线（默认 65536，可按环境覆盖）")
    ap.add_argument("--cap", type=int, default=81920, metavar="BYTES",
                    help="册天花板（默认 81920，可按环境覆盖）")
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    ap.add_argument("--out", metavar="FILE", help="报告写入文件")
    ap.add_argument("--selftest", action="store_true", help="内置自检")
    ap.add_argument("--version", action="version", version=f"compass.py {VERSION}")
    a = ap.parse_args()

    if a.selftest:
        sys.exit(selftest())
    if not a.proposal:
        ap.error("必须给 --proposal FILE（或 --selftest）")

    text = Path(a.proposal).read_text(encoding="utf-8")
    entries = split_entries(text)
    kb_dirs = [d for d in (a.kb or []) if Path(d).is_dir()]
    missing_kb = [d for d in (a.kb or []) if not Path(d).is_dir()]
    has_kb = bool(kb_dirs)

    report = {"version": VERSION, "entries": len(entries),
              "kb_configured": kb_dirs, "kb_missing": missing_kb, "items": []}
    for i, e in enumerate(entries, 1):
        kws = keyword_of(e)
        if has_kb and kws:
            hits, generic, errors = kb_hit(kws, kb_dirs)
        else:
            hits, generic, errors = (None, [], set()) if not has_kb else ({}, [], set())
        dry = narrative_ratio(e)
        item = {"no": i, "keywords": kws, "narrative_density": dry,
                "generic_kws": generic, "kb_errors": sorted(errors),
                "kb_missing": list(missing_kb), "kb_configured": has_kb, "kb_hits": hits or {},
                "suggest": branch_suggest(hits, dry, has_kb, kws=kws, generic=generic,
                                          kb_missing=missing_kb, errors=sorted(errors))}
        report["items"].append(item)

    # 落点册状态（体积）
    if has_kb:
        report["kb_status"] = []
        for d in kb_dirs:
            mds = sorted(Path(d).rglob("*.md"))
            # 目录内每个 .md 视为一个册（含子目录时逐册报，不合计——册是文件级单位）
            for f in (mds if len(mds) > 1 else [d if Path(d).is_file() else (mds[0] if mds else d)]):
                try:
                    size = f.stat().st_size if Path(f).is_file() else sum(x.stat().st_size for x in mds)
                except Exception:
                    continue
                st = ("超天花板" if size >= a.cap else
                      "超预警线" if size >= a.warn else "绿区")
                report["kb_status"].append({"dir": str(f), "bytes": size, "status": st,
                                            "hint": "超线落点→修册判据（压缩或 size_reason）" if st != "绿区" else ""})

    out = json.dumps(report, ensure_ascii=False, indent=2) if a.json else render_text(report)
    if a.out:
        Path(a.out).write_text(out + "\n", encoding="utf-8")
        print(f"报告已写入 {a.out}")
    else:
        print(out)
    sys.exit(0)


def render_text(r):
    L = [f"# 入册罗盘 · 机检报告 v{r['version']}",
         f"> 提案条数 {r['entries']}；落点配置 {len(r['kb_configured'])} 处"
         + ("；缺失路径 " + "、".join(r["kb_missing"]) if r["kb_missing"] else ""),
         "> 语义三态须人工裁决，本报告只是机检预筛。", ""]
    sts = r.get("kb_status", [])
    green = [x for x in sts if x["status"] == "绿区"]
    bad = [x for x in sts if x["status"] != "绿区"]
    for st in bad:
        L.append(f"- 册状态：{st['dir']} {st['bytes']:,}B {st['status']} {st['hint']}")
    if sts:
        L.append(f"- 其余 {len(green)} 册绿区（略）")
    if r.get("kb_status"):
        L.append("")
    for it in r["items"]:
        L.append(f"## 条 {it['no']}｜关键词 {'、'.join(it['keywords']) or '（未抽出，人工补）'}")
        L.append(f"- 干货初筛：叙事密度 {it['narrative_density']}/百字")
        if it.get("generic_kws"):
            L.append(f"- 泛词（命中面过宽，不作数）：{'、'.join(it['generic_kws'])}")
        if it.get("kb_errors"):
            L.append(f"- ⚠ 核验失败词（查重不完整）：{'、'.join(it['kb_errors'])}")
        if it["kb_hits"]:
            for book, pairs in it["kb_hits"].items():
                if pairs == "KB_ERR":
                    L.append(f"- 查重命中：{book} → KB_ERR（核验失败，补齐基准重跑）")
                else:
                    for kw, files in pairs:
                        L.append(f"- 查重命中：{book} ←「{kw}」→ {'、'.join(files)}")
        elif not it["keywords"]:
            L.append("- 查重：未执行（关键词未抽出，补专属词后重跑）")
        elif it.get("kb_errors"):
            L.append("- 查重：不完整（核验失败词见上，补齐基准重跑）")
        elif it.get("kb_missing"):
            L.append(f"- 查重：未执行完整（落点缺失：{'、'.join(it['kb_missing'])}）")
        elif not it.get("kb_configured"):
            L.append("- 查重：未执行（未配置落点 --kb，仅完成干货初筛）")
        elif it.get("generic_kws"):
            L.append(f"- 查重命中：无（泛词已滤：{'、'.join(it['generic_kws'])}，不作数）")
        else:
            L.append("- 查重命中：无（机械层）")
        L.append(f"- **建议分支**：{it['suggest']}")
        L.append("")
    return "\n".join(L)


if __name__ == "__main__":
    main()
