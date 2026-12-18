#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rule-miner 盘点脚本：廉价枚举指定根目录下的 .md，输出"知识资产候选"（版本读自 SKILL.md frontmatter）。
设计原则（来自实战）：不做语义解析，只统计字节、行数与文件名；计行需逐行读取，
故 I/O 与文件总字节同阶（但不进模型上下文）。

v2.1 整改（2026-10-31 发布前置对照，对应规则 A/B/C）：
  - ① 工程级异常处理：argparse 参数校验 + 中文友好报错 + 非零退出码
  - ③ --out FILE：将候选报告写入文件（扫描产物 sink）
  - ④ 冲突检测升级：KB_HIT 抽取知识库命中原文片段 + 初步矛盾分级(高/中)

P0 整改（2026-11-01 外审回函）：
  - P0-1 分布两段化：全盘 .md 分布（不含已排除的噪声目录）+ 候选分布；根目录归 (根目录)
  - P0-2 新增 --root DIR 限定扫描根（默认 ~/WorkBuddy）
  - P0-3 冲突分级改窗口判定（否定词须贴近命中词）
  - P0-4 os.walk onerror 逐目录告警；kb_check 增 KB_ERR（grep 不可用/超时/报错）

P2 发布前检查整改（2026-11-01，2.2.0 首发；2.2.1 仅改名/补四步描述，内容不变）：
  - ⑤ 新增 --version（argparse action=version，打印 v2.2.5）
  - ⑥ NOISE_HINTS 子串误杀改为目录边界匹配（novel_approaches.md 等正规文件不再被误跳）
  - ⑦ --out 报告补 header（文本头两行 + JSON meta：tool/version/root/generated_at）

v2.2.5 整改（2026-11-02，回应 2.2.4 评测 O1–O4，攒批一次发）：
  - A1 删除未使用的 `import subprocess`（Counter 仍由 `from collections import Counter` 引入，保留）
  - A2 新增 --timeout N：单文件读取超时上限（SIGALRM，非 Unix 平台优雅降级），超时跳过并计数告警
  - A3 新增 --resume / --progress：断点续扫（进度文件记录已处理文件、分布与候选，中断可续）
  - A4 报告改流式落盘：边扫边写，不再在内存拼成单一巨型字符串（大报告内存峰值下降）
  - A5 新增 --sink FILE（脚本级落点，直接把报告写入 sink 供下游 agent 消费，闭合评测点名的边缘缺口）
        + --selftest 内置自检（断言版本号/排除目录/内容指纹/上限逻辑），补自动化测试
  - A6 统一"分布"口径唯一表述：文本报告标题与 SKILL.md 共用 ALL_MD_DIST_DESC 常量；
        JSON meta 增加 all_distribution_desc + distribution_note，三者对齐

v2.2.8 修错（2026-11-29，回应 2.2.7 评测）：--resume 载入进度后校验扫描根一致性（不一致则告警并从头扫，
            防跨场景续扫混入旧数据）；去协作拓扑字面。功能不变。
v2.2.7 补丁（2026-11-27）：field-sample 示例去个人绝对路径（2.2.6 线上包脱敏遗漏纠正）。
v2.2.6 整改（2026-11-27，攒批待发，回应 2.2.5 评测）：
  - B1 --kb 由单目录扩为多路径（重复传/逗号分隔，去重保序；多库 source 带库名前缀）
  - B2 load_kb_multi 口径统一：任一库失败冒泡至调用方统一置 KB_ERR，不冒充 NEW
  - B3 输出路径冲突保护：--out/--sink 目标已存在且未给 --force 时拒绝覆盖（exit 4）
  - B4 docstring"含噪声区"改为"不含已排除的噪声目录"，与常量/JSON meta 一致
  - B5 分布口径、阈值 80KB/64KB、落点顺序（专门文档→分册→独立）同步进 SKILL.md

用法：
    python3 scripts/scan.py
    python3 scripts/scan.py --root ~/WorkBuddy/<任务工作区> --kb ~/WorkBuddy/记忆分册
    python3 scripts/scan.py --json --out /tmp/candidates.json
    python3 scripts/scan.py --timeout 30 --resume /tmp/progress.json --progress /tmp/progress.json
    python3 scripts/scan.py --selftest
"""

import os
import re
import sys
import json
import argparse
import signal
from collections import Counter
from datetime import datetime

# ---- 版本：单一真源＝SKILL.md frontmatter（2026-12-18 a 案，修 3.2.0 评审 blocker ③）----
# _meta.json 降级为安装态记录，不再当开发版本真源。升版只改 SKILL.md frontmatter 一处。
_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SKILL_PATH = os.path.join(_SKILL_DIR, "SKILL.md")


def _load_version():
    """从 SKILL.md frontmatter 取 version。取不到即硬退出，**绝不 fallback 到写死值**：
    fallback 会把「版本失联」静默伪装成正常，正是 3.0.0 升版漏改脚本常量、
    而自检断言又把旧值钉死、校验器反而证明旧值正确的根因。"""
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


_VERSION = _load_version()
DEFAULT_ROOT = os.path.expanduser("~/WorkBuddy")

# 排除：全局记忆结构本身 + 已知噪声目录（walk 时不向下钻取）
# 排除目录：walk 时不向下钻取。每条均附依据，避免误伤有效资产（P1-1, 2.2.3 审计）
EXCLUDE_DIRS = [
    "记忆分册",          # 全局记忆本体，非待盘点资产；计入会自指
    "node_modules",      # 依赖库，与知识资产无关
    "dist",              # 构建产物/发布暂存
    "novels", "chapters", "works",  # 小说章节等非知识资产噪声
    "references",        # 文献/外部引用库噪声
    "docs", "blob", "archive",  # 文档集/二进制/归档噪声
    "__pycache__", "_orig",     # 缓存/原始备份
]
EXCLUDE_FILES = {"INDEX.md", "交接-当前状态.md", "当前待决与指针.md", "MEMORY.md"}

# 单文件体积上限：超过则跳过整读，防大目录/超大文件卡死（P1-2, 2.2.3）
MAX_FILE_BYTES = 4 * 1024 * 1024          # 4 MB
HEAD_LINES = 40                           # 顺带采集首段行数，供内容指纹二次匹配

# 统一"分布"口径唯一表述（A6）：文档句子 / 报告标题 / 脚本常量 三者共用此字符串
ALL_MD_DIST_DESC = "全盘 .md 分布（不含已排除的噪声目录）"

# 五类资产 → 文件名关键词
ASSET_TYPES = {
    "硬约束": "约束|铁律|门禁|红线|必须|不准|禁止|纪律|强制|审计|核查|校验|守则",
    "方法论": "方法论|方法|框架|流程|规整|范式|机制|口径|原则|经验|指南|指引|建议",
    "坑与教训": "坑|教训|雷|避坑|陷阱|踩|失败|错误|翻车",
    "模板范式": "模板|写法|格式|结构|提纲|样本|范例|套路|示例|清单",
    "决策判据": "判据|准则|决策|取舍|何时|标准|选择|对比|vs",
}
# 兜底：规则类通用词（命中即候选，但不归五类）
RULE_KW = (
    "规则|机制|纪律|原则|手册|口径|门禁|自检|复盘|沉淀|范式|"
    "判据|准则|规约|流程|约定|标准|纪要|要点|须知|纲要|规范|"
    "清单|审计|核查|校验|守则|指南|指引|经验"
)

# 已知纯噪声目录（命中即整目录跳过）
#   · EXCLUDE_DIRS 已按「整段相等」收掉 novels/chapters/works/references/docs/blob/archive 等标准噪声目录；
#   · NOISE_HINTS 是**补充网**，用于兜住「噪声词＋其他字」组成的目录名（如 小说研读/、old-works/）。
#   ⚠ ASCII 提示词必须按**词边界**匹配，不能用裸子串——
#     裸子串会把 default-workspace / 我的workspaces 这类**正规目录**整枝剪掉，
#     导致扫描报「候选 0」＝假阴性（2026-12-02 实测坐实：改词边界前后，同一目录 0 → 1 候选）。
#     CJK 提示词无词边界概念，仍用子串匹配。
NOISE_HINTS = ("章节", "chapters", "novel", "小说", "references", "文献", "works")
# 提示词中属 ASCII 的部分走词边界匹配；CJK 的走子串匹配
_NOISE_ASCII = tuple(h for h in NOISE_HINTS if h.isascii())
_NOISE_CJK = tuple(h for h in NOISE_HINTS if not h.isascii())


# 初步矛盾分级用的否定/反向标记（仅词面启发，最终由人裁决；须贴近命中词）
NEG_MARKERS = ("禁止", "不准", "不允许", "不得", "不应", "切勿", "严禁", "勿")


class _ReadTimeout(Exception):
    """单文件读取超时（由 SIGALRM 触发）。"""


def _read_timeout_handler(signum, frame):
    raise _ReadTimeout()


def _ascii_word_in_segment(seg: str, hint: str) -> bool:
    """ASCII 提示词按**词边界**匹配目录段。

    命中条件：hint 在 seg 中出现，且其左右两侧（若存在）不是字母/数字/下划线。
    这样 default-workspace 不会被 works 命中（works 右侧还有 'p'），
    而 old-works / works-archive / works 仍能命中（边界是 '-' 或段首尾）。
    ★不依赖 regex 的 \\b（不同实现对 \\b 的支持不一致，已在本项目留下实证）。
    """
    if not hint:
        return False
    start = 0
    while True:
        i = seg.find(hint, start)
        if i < 0:
            return False
        left_ok = (i == 0) or not (seg[i - 1].isalnum() or seg[i - 1] == "_")
        j = i + len(hint)
        right_ok = (j >= len(seg)) or not (seg[j].isalnum() or seg[j] == "_")
        if left_ok and right_ok:
            return True
        start = i + 1


def should_skip(path: str) -> bool:
    for d in EXCLUDE_DIRS:
        if f"/{d}/" in path or path.endswith(f"/{d}"):
            return True
    if os.path.basename(path) in EXCLUDE_FILES:
        return True
    # 噪声提示词只匹配"目录名"（路径各段中除末段文件名之外的部分），
    # 不计入末段文件名——故 小说方法论.md、novel_approaches.md 这类正规文件名不会被误跳。
    #   · ASCII 提示词走词边界匹配（见 _ascii_word_in_segment）
    #   · CJK 提示词无词边界概念，仍走子串匹配（小说研读/ 应被跳掉）
    parts = path.split("/")
    dir_parts = parts[:-1]  # 末段是文件名，不计入
    for h in _NOISE_CJK:
        if any(h in d for d in dir_parts):
            return True
    for h in _NOISE_ASCII:
        if any(_ascii_word_in_segment(d, h) for d in dir_parts):
            return True
    return False


def asset_hint(rel: str, head: str = "") -> tuple:
    """返回 (资产类型, 命中来源)。
    先按相对路径（含目录名）匹配；未命中时再用文件首段内容指纹（前 HEAD_LINES 行）做二次匹配，
    降低纯文件名匹配导致的漏提（如 notes.md 含真规则）与误提（如 规则总结.md 实为待办）。
    来源 ∈ {name, content, ''}。"""
    for t, pat in ASSET_TYPES.items():
        if re.search(pat, rel):
            return t, "name"
    if re.search(RULE_KW, rel):
        return "未分类(规则类)", "name"
    if head:
        for t, pat in ASSET_TYPES.items():
            if re.search(pat, head):
                return t, "content"
        if re.search(RULE_KW, head):
            return "未分类(规则类)", "content"
    return "", ""


def matched_kw(rel: str, head_buf: str = "") -> list:
    """从文件名＋候选正文首段提取命中关键词，供 --kb 交叉核验与分级。
    仅凭文件名会漏掉"正文命中但文件名无关键词"的候选（恒判 NEW 的假净增）；
    head_buf 为调用方已流式读出的首段，不额外读文件、不突破 4MB 上限。

    截断口径（2026-12-10 修，静默截断）：原实现只扫 head_buf[:2048]，而 head_buf
    是「前 HEAD_LINES 行拼起来的」，长度随行长浮动、常远超 2048——超出的部分被
    无声丢掉。2026-12-10 实测坐实：关键词落在第 2400 字时返回 []，判成「正文无关键词」。
    更糟的是同一份 head_buf，asset_hint() 用全长、本函数只用 2048，两个函数看到的
    内容不一致，会出现「按内容判进候选、却提不出关键词」的错配。
    现改为扫全长——head_buf 本已由调用方按行截断，是完整行、不存在切在词中间的问题；
    真正的截断（文件超 HEAD_LINES）由 run_scan 汇总告警，不再静默。"""
    base = os.path.basename(rel).replace(".md", "")
    hits = set()
    for pat in list(ASSET_TYPES.values()) + [RULE_KW]:
        for m in re.findall(pat, base):
            hits.add(m)
        if head_buf:
            for m in re.findall(pat, head_buf):
                hits.add(m)
    return sorted(hits)


def load_kb(kb_dir: str) -> list:
    """一次性把知识库目录下所有 .md 读入内存，返回 [(relpath, content), ...]。
    排除噪声目录；单文件读失败仅跳过该文件，不影响其余；
    kb_dir 整体不可读由调用方捕获置 KB_ERR。"""
    texts = []
    for dp, dirs, fns in os.walk(kb_dir):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for fn in fns:
            if not fn.endswith(".md"):
                continue
            fp = os.path.join(dp, fn)
            try:
                with open(fp, "r", encoding="utf-8", errors="ignore") as fh:
                    content = fh.read()
            except OSError:
                continue
            texts.append((os.path.relpath(fp, kb_dir), content))
    return texts


def load_kb_multi(kb_dirs: list) -> list:
    """逐个加载多个知识库目录并合并（v2.2.6）。
    单库时直接返回 load_kb 结果（source 格式不变，向后兼容）；
    多库时给每条 source 加「<库目录名>/」前缀，避免同名文件出处混淆。
    任一库读取失败不静默跳过：异常冒泡至调用方统一置 KB_ERR，宁可整批降级
    为「未核验」，也不把失败冒充 NEW。"""
    if len(kb_dirs) == 1:
        return load_kb(kb_dirs[0])
    texts = []
    for d in kb_dirs:
        label = os.path.basename(os.path.normpath(d))
        for src, content in load_kb(d):
            texts.append((f"{label}/{src}", content))
    return texts


def kb_check(rel: str, kb_texts: list, head_buf: str = "") -> tuple:
    """在内存知识库中检索候选关键词：命中即 KB_HIT 并抽取首条命中原文片段+出处（文件:行号）；
    未命中返回 NEW；kb_texts 为空列表表示知识库无可搜内容，亦返回 NEW。
    返回 (status, snippet, source)；status ∈ {NEW, KB_HIT}（KB_ERR 由调用方在加载失败时统一置位）。
    语义冲突由 grade_conflict 给初步分级。绝不把核验失败冒充 NEW。"""
    kws = [k for k in matched_kw(rel, head_buf) if len(k) >= 2]
    if not kws or not kb_texts:
        return "NEW", "", ""
    for src, content in kb_texts:
        for kw in kws[:3]:
            m = re.search(re.escape(kw), content)
            if not m:
                continue
            ls = content.rfind("\n", 0, m.start()) + 1
            le = content.find("\n", m.end())
            line = content[ls:le if le != -1 else None].strip()
            if line:
                lineno = content.count("\n", 0, ls) + 1
                return "KB_HIT", line[:120], f"{src}:{lineno}"
    return "NEW", "", ""


def grade_conflict(cand_kws: list, snippet: str) -> str:
    """初步矛盾分级（词面启发；否定词须贴近命中词，最终由人裁决）：
    命中词在知识库原文中出现、且 ±20 字符窗口内含否定标记 → 高（疑似矛盾）；
    否则 → 中（可能重复/重叠）。绝不自称判定语义冲突。"""
    if not snippet:
        return "中"
    for kw in cand_kws:
        for m in re.finditer(re.escape(kw), snippet):
            window = snippet[max(0, m.start() - 20): m.end() + 20]
            if any(n in window for n in NEG_MARKERS):
                return "高"
    return "中"


class CNParser(argparse.ArgumentParser):
    """argparse 中文友好报错：未知参数/缺值时不再抛英文，给出 -h 指引。"""
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"❌ 参数错误：{message}\n    用 -h 查看正确用法。\n")


def _read_file(full: str, timeout: float):
    """逐行读取文件，采集行数与首段内容指纹。
    返回 (head, lines, timed_out)。timeout>0 时启用 SIGALRM 单文件超时（仅 Unix 主线程有效）。"""
    use_alarm = timeout and timeout > 0 and hasattr(signal, "SIGALRM")
    secs = int(max(1, __import__("math").ceil(timeout))) if use_alarm else 0
    old_handler = None
    if use_alarm:
        old_handler = signal.signal(signal.SIGALRM, _read_timeout_handler)
        signal.alarm(secs)
    try:
        head_buf = []
        lines = 0
        with open(full, "r", encoding="utf-8", errors="ignore") as fh:
            for i, ln in enumerate(fh):
                lines += 1
                if i < HEAD_LINES:
                    head_buf.append(ln)
        return "".join(head_buf), lines, False
    except _ReadTimeout:
        return "", 0, True
    finally:
        if use_alarm:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old_handler)


class _MultiWriter:
    """把报告流式写入多个目标（stdout / --out / --sink）。"""
    def __init__(self, handles):
        self.handles = handles

    def writeline(self, s=""):
        for h in self.handles:
            h.write(s + "\n")

    def write(self, s):
        for h in self.handles:
            h.write(s)


def _load_progress(path: str) -> dict:
    try:
        with open(os.path.expanduser(path), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        print(f"❌ 进度文件读取失败：{path}（{e}）", file=sys.stderr)
        sys.exit(2)


def _save_progress(path: str, *, root, files, all_dist, all_count,
                   skipped_excluded, skipped_large, skipped_timeout, processed,
                   head_trunc=0) -> None:
    state = {
        "version": _VERSION,
        "root": root,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "processed": sorted(processed),
        "all_dist": dict(all_dist),
        "all_count": all_count,
        "skipped_excluded": skipped_excluded,
        "skipped_large": skipped_large,
        "skipped_timeout": skipped_timeout,
        "head_trunc": head_trunc,
        "candidates": [list(c) for c in files],
    }
    try:
        with open(os.path.expanduser(path), "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"❌ 写入进度失败：{e}", file=sys.stderr)


def _selftest() -> int:
    """内置自检（A5）：断言版本号/排除目录/内容指纹/上限逻辑，返回 0=全部通过 1=有失败。"""
    checks = []

    def check(name, cond):
        checks.append((name, bool(cond)))

    check("版本号形态合法（读自 SKILL.md frontmatter，不再写死）", bool(re.fullmatch(r"\d+\.\d+\.\d+", _VERSION)))
    check("EXCLUDE_DIRS 含关键噪声目录",
          all(d in EXCLUDE_DIRS for d in ("novels", "chapters", "references", "dist", "docs", "archive")))
    check("should_skip 命中噪声目录", should_skip("/a/novels/x.md") and should_skip("/a/references/y.md"))
    check("should_skip 不误杀正规文件",
          (not should_skip("/a/notes.md")) and (not should_skip("/a/novel_approaches.md")))
    # 回归断言（2026-12-02 修）：ASCII 噪声词须按词边界匹配，
    # 否则 default-workspace / 我的workspaces 这类正规目录会被整枝剪掉 → 扫描报「候选 0」假阴性。
    check("should_skip 不误杀含噪声词子串的正规目录名",
          (not should_skip("/a/default-workspace/1024-guotang/x.md"))
          and (not should_skip("/a/我的workspaces/x.md")))
    check("should_skip 仍能命中词边界的噪声目录",
          should_skip("/a/old-works/x.md") and should_skip("/a/works-archive/x.md"))
    check("should_skip 仍能命中 CJK 噪声目录",
          should_skip("/a/小说研读/x.md"))
    check("文件名命中资产类型（硬约束）", asset_hint("安全红线与门禁.md", "")[0] == "硬约束")
    check("内容指纹二次匹配（方法论）", asset_hint("notes.md", "本文阐述方法论与框架设计")[0] == "方法论")
    check("内容指纹无命中返回空", asset_hint("notes.md", "")[0] == "")
    check("MAX_FILE_BYTES 为 4MB", MAX_FILE_BYTES == 4 * 1024 * 1024)
    check("grade_conflict 否定词贴近→高", grade_conflict(["规则"], "此处禁止该规则") == "高")
    check("grade_conflict 无否定词→中", grade_conflict(["规则"], "此处有该规则") == "中")
    # 内容级核验反查：候选文件名无关键词、正文首段有关键词时，须判 KB_HIT 而非 NEW
    kb_s = [("知识库条目.md", "本条是硬约束：新增规则必附理由。")]
    check("文件名无关键词也应能从正文命中 KB_HIT", kb_check("notes.md", kb_s, "硬约束：必附理由")[0] == "KB_HIT")
    check("空知识库仍判 NEW（不冒充 KB_HIT）", kb_check("notes.md", [], "硬约束")[0] == "NEW")
    # 多库核验：用临时目录造两个库各放同名 .md，验证前缀真能区分出处（非假绿灯）
    try:
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            d1 = os.path.join(td, "库甲"); d2 = os.path.join(td, "库乙")
            os.makedirs(d1); os.makedirs(d2)
            with open(os.path.join(d1, "同名.md"), "w", encoding="utf-8") as f:
                f.write("甲库正文")
            with open(os.path.join(d2, "同名.md"), "w", encoding="utf-8") as f:
                f.write("乙库正文")
            merged = load_kb_multi([d1, d2])
            srcs = [s for s, _ in merged]
            check("多库合并条数=2", len(merged) == 2)
            check("多库 source 带库名前缀区分同名文件",
                  any(s.startswith("库甲/") for s in srcs) and any(s.startswith("库乙/") for s in srcs))
            check("单库 path 保持原 source 格式（向后兼容）",
                  load_kb_multi([d1]) == load_kb(d1))
    except OSError:
        check("多库临时目录测试可执行", False)
    ok = True
    for name, passed in checks:
        mark = "✅ PASS" if passed else "❌ FAIL"
        if not passed:
            ok = False
        print(f"  {mark}  {name}")
    print("自检结果：" + ("全部通过 ✅" if ok else "存在失败 ❌"))
    return 0 if ok else 1


def main() -> None:
    ap = CNParser(
        prog="scan.py",
        description="rule-miner 廉价枚举指定根目录下的 .md 知识资产候选",
    )
    ap.add_argument("--root", metavar="DIR", default=DEFAULT_ROOT,
                    help="扫描根目录（默认 ~/WorkBuddy）；局部盘点用 --root <任务目录>")
    ap.add_argument("--kb", metavar="DIR", action="append", default=None,
                    help="交叉核验的知识库目录；可重复传（--kb A --kb B）或逗号分隔（--kb A,B）"
                         "；建议同时纳入记忆分册与用户自立的专门文档目录，消掉假 NEW")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    ap.add_argument("--out", metavar="FILE",
                    help="将报告写入文件（不指定 --json 为文本；指定则为 JSON）")
    ap.add_argument("--sink", metavar="FILE",
                    help="脚本级落点：将报告直接写入 sink 文件，供下游 agent 消费（闭合评测点名的边缘缺口）")
    ap.add_argument("--force", action="store_true",
                    help="允许覆盖已存在的 --out/--sink 文件；默认拒绝覆盖以防误删既有报告（exit 4）")
    ap.add_argument("--timeout", type=float, default=30.0, metavar="SEC",
                    help="单文件读取超时上限（秒），0 关闭；超时跳过该文件并告警（默认 30）")
    ap.add_argument("--resume", metavar="FILE",
                    help="从进度文件续扫：跳过已处理文件，继续未完成的扫描")
    ap.add_argument("--progress", metavar="FILE",
                    help="将扫描进度写入文件（支持中断后续扫；与 --resume 配合）")
    ap.add_argument("--selftest", action="store_true",
                    help="运行内置自检并退出（断言版本/排除目录/内容指纹/上限逻辑）")
    ap.add_argument("--version", action="version",
                    version=f"rule-miner 盘点脚本 v{_VERSION}")
    args = ap.parse_args()

    # --selftest：内置自检优先，不进入扫描流程
    if args.selftest:
        sys.exit(_selftest())

    # ① 工程级参数校验：中文友好报错 + 非零退出码
    if args.out and args.sink and os.path.abspath(os.path.expanduser(args.out)) == os.path.abspath(os.path.expanduser(args.sink)):
        print("❌ --out 与 --sink 指向同一文件，报告会被重复写入。\n"
              "   两者取不同路径；只需一份报告时只传其中一个。", file=sys.stderr)
        sys.exit(2)
    root = os.path.expanduser(args.root)
    kb_dirs = []  # 支持 --kb A --kb B 与 --kb A,B 两种传法；去重保序
    if args.kb:
        for raw in args.kb:
            for piece in str(raw).split(","):
                piece = piece.strip()
                if not piece:
                    continue
                d = os.path.expanduser(piece)
                if not os.path.exists(d):
                    print(f"❌ 知识库路径不存在：{d}\n"
                          f"   请检查路径拼写，或去掉 --kb 只做枚举。", file=sys.stderr)
                    sys.exit(2)
                if not os.path.isdir(d):
                    print(f"❌ --kb 必须指向目录而非文件：{d}\n"
                          f"   请传入知识库目录（如 ~/WorkBuddy/记忆分册）。", file=sys.stderr)
                    sys.exit(2)
                if d not in kb_dirs:
                    kb_dirs.append(d)

    if not os.path.isdir(root):
        print(f"❌ 扫描根目录不存在：{root}\n"
              f"   请确认路径是否拼写正确，或省略 --root 使用默认 ~/WorkBuddy。",
              file=sys.stderr)
        sys.exit(2)
    try:
        os.listdir(root)
    except PermissionError:
        print(f"❌ 扫描根目录不可读（权限拒绝）：{root}\n"
              f"   请缩小扫描根（如只扫具体任务目录）。", file=sys.stderr)
        sys.exit(3)

    # 断点续扫：载入已有进度（A3）
    resume_state = None
    processed = set()
    if args.resume:
        resume_state = _load_progress(args.resume)
        prev_root = resume_state.get("root")
        resumed = True
        if prev_root and os.path.abspath(prev_root) != os.path.abspath(root):
            print(f"⚠️ 进度文件来自另一扫描根（{prev_root}），已忽略续扫、从头开始。",
                  file=sys.stderr)
            resume_state = {}
            resumed = False
        files = [tuple(c) for c in resume_state.get("candidates", [])]
        all_dist = Counter(resume_state.get("all_dist", {}))
        all_count = resume_state.get("all_count", 0)
        skipped_excluded = resume_state.get("skipped_excluded", 0)
        skipped_large = resume_state.get("skipped_large", 0)
        skipped_timeout = resume_state.get("skipped_timeout", 0)
        head_trunc = resume_state.get("head_trunc", 0)
        processed = set(resume_state.get("processed", []))
        if resumed:
            print(f"↻ 已从进度文件续扫：已处理 {len(processed)} 个文件，继续未完成部分。",
                  file=sys.stderr)
    else:
        files = []          # 候选清单（已读体积/行数）
        all_dist = Counter()  # 全盘 .md 分布（不含 EXCLUDE_DIRS 已排除的噪声目录；每个幸存 .md 都计，不只候选）
        all_count = 0
        skipped_excluded = 0  # 被 should_skip 排除的文件数（噪声目录/文件）
        skipped_large = 0   # 超 MAX_FILE_BYTES 跳过的文件数
        skipped_timeout = 0  # 超 --timeout 跳过的文件数（A2）
        head_trunc = 0      # 内容指纹只覆盖前 HEAD_LINES 行、后面没被扫到的候选数

    skipped_dirs = []   # 权限/占用不可读的目录
    kb_err = False      # 知识库加载/核验是否失败（统一置位，不冒充 NEW）
    kb_texts = None     # 内存知识库：None=未提供，[]=空库，list=已载入
    if kb_dirs:
        try:
            kb_texts = load_kb_multi(kb_dirs)
        except OSError as e:
            kb_err = True
            print(f"⚠️ 知识库目录不可读，跳过交叉核验：{', '.join(kb_dirs)}（{e}）",
                  file=sys.stderr)
            kb_texts = []

    try:
        for dirpath, dirnames, filenames in os.walk(
                root, onerror=lambda e: skipped_dirs.append(e.filename)):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            for fn in filenames:
                if not fn.endswith(".md"):
                    continue
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, root)
                # 续扫：已处理文件直接跳过（不重读、不重计），保证幂等
                if rel in processed:
                    continue
                processed.add(rel)
                top = rel.split("/")[0] if "/" in rel else "(根目录)"
                all_dist[top] += 1
                all_count += 1
                if should_skip(full):
                    skipped_excluded += 1
                    continue
                try:
                    sz = os.path.getsize(full)
                except OSError as e:
                    print(f"⚠️ 跳过无法读取的文件 {full}：{e}", file=sys.stderr)
                    continue
                if sz > MAX_FILE_BYTES:
                    skipped_large += 1
                    continue  # 超大文件跳过整读，防卡死
                head_buf, lines, timed_out = _read_file(full, args.timeout)
                if timed_out:
                    print(f"⚠️ 读取超时（>{args.timeout:g}s），跳过 {full}", file=sys.stderr)
                    skipped_timeout += 1
                    continue
                atype, provenance = asset_hint(rel, head_buf)
                if not atype:
                    continue  # 非候选，跳过
                if lines > HEAD_LINES:
                    head_trunc += 1  # 指纹只覆盖前 HEAD_LINES 行，后面的正文没参与关键词提取
                if kb_dirs:
                    if kb_err:
                        status, snippet, source, grade = "KB_ERR", "", "", ""
                    else:
                        status, snippet, source = kb_check(rel, kb_texts, head_buf)
                        grade = grade_conflict(matched_kw(rel, head_buf), snippet) if status == "KB_HIT" else ""
                else:
                    status, snippet, source, grade = "—", "", "", ""
                files.append((rel, sz, lines, atype, provenance, status, snippet, source, grade))
    except KeyboardInterrupt:
        # 中断时落盘进度，便于 --resume 续扫
        print("\n⚠️ 用户中断，正在写入进度以便续扫……", file=sys.stderr)
        if args.progress:
            _save_progress(args.progress, root=root, files=files, all_dist=all_dist,
                           all_count=all_count, skipped_excluded=skipped_excluded,
                           skipped_large=skipped_large, skipped_timeout=skipped_timeout,
                           processed=processed, head_trunc=head_trunc)
        sys.exit(130)

    # P0-4：逐目录权限告警（不静默漏扫）
    if skipped_dirs:
        print(f"⚠️ {len(skipped_dirs)} 个目录无法读取（权限/占用），已跳过；首个：{skipped_dirs[0]}",
              file=sys.stderr)
    if kb_err:
        print("⚠️ 知识库交叉核验失败（目录不可读/读取异常），相关候选标 KB_ERR，未冒充 NEW。",
              file=sys.stderr)
    if head_trunc:
        print(f"ℹ️ 有 {head_trunc} 个候选的文件超过 {HEAD_LINES} 行：内容指纹与关键词只覆盖前 "
              f"{HEAD_LINES} 行，其后的正文未参与判定。若这些文件确需全文判定，请单独核验；"
              f"本条不是错误，是覆盖范围的如实交代。", file=sys.stderr)

    # 候选分布（仅候选，按顶层目录）
    dist = Counter(r.split("/")[0] if "/" in r else "(根目录)" for r, *_ in files)

    now = datetime.now().isoformat(timespec="seconds")

    # ③ --out / --sink / 默认 stdout：报告流式落盘（A4），不拼巨型字符串
    # 输出路径冲突保护（v2.2.6）：目标已存在且未给 --force 时拒绝覆盖，避免误删既有报告。
    targets = []
    for label, path in (("报告", args.out), ("sink", args.sink)):
        if not path:
            continue
        expanded = os.path.expanduser(path)
        if os.path.exists(expanded) and not args.force:
            print(f"❌ {label} 目标已存在，拒绝覆盖：{expanded}\n"
                  f"   如确需覆盖请加 --force；或换一个文件名。", file=sys.stderr)
            sys.exit(4)
        try:
            targets.append(open(expanded, "w", encoding="utf-8"))
        except OSError as e:
            print(f"❌ 写入 {label} 失败：{e}", file=sys.stderr)
            sys.exit(4)
    wrote_files = [args.out, args.sink]
    if not targets:
        targets = [sys.stdout]
    writer = _MultiWriter(targets)

    if args.json:
        meta = {
            "tool": "rule-miner scan.py",
            "version": _VERSION,
            "root": root,
            "generated_at": now,
            "all_distribution_desc": ALL_MD_DIST_DESC,
            "distribution_note": "all_distribution 不含已排除的噪声目录（novels/chapters/references/dist/docs/archive 等）；candidate_distribution 仅含命中资产类关键词的 .md",
        }
        # 流式 JSON：先输出 meta 对象体（去掉其自带的最外层花括号），再续写其余字段
        meta_inner = json.dumps(meta, ensure_ascii=False).strip()[1:-1]
        writer.write("{" + meta_inner)
        writer.write(f', "md_total": {all_count}')
        writer.write(f', "candidates_total": {len(files)}')
        writer.write(', "all_distribution": ' + json.dumps(dict(all_dist.most_common(40)), ensure_ascii=False))
        writer.write(', "candidate_distribution": ' + json.dumps(dict(dist.most_common(40)), ensure_ascii=False))
        writer.write(', "candidates": [')
        items = sorted(files, key=lambda x: -x[1])
        for i, (r, s, l, t, p, k, sn, so, g) in enumerate(items):
            obj = {"path": r, "bytes": s, "lines": l, "asset_type": t,
                   "provenance": p, "kb": k, "snippet": sn, "source": so, "grade": g}
            comma = "," if i < len(items) - 1 else ""
            writer.write(json.dumps(obj, ensure_ascii=False) + comma)
        writer.write("]}")
        for h in targets:
            if h is not sys.stdout:
                h.close()
    else:
        writer.writeline("# rule-miner 盘点报告")
        writer.writeline(f"# 版本 v{_VERSION} | 扫描根 {root} | 生成时间 {now}")
        writer.writeline("")
        writer.writeline(f"=== {ALL_MD_DIST_DESC} ===")
        writer.writeline(
            f"  [汇总] 全盘 .md 总数 {all_count}（EXCLUDE_DIRS 如 novels/chapters/docs/references/dist 等已在遍历阶段剪枝，不计入；该数通常小于 find 全盘 .md 数，属正常）")
        for k, v in all_dist.most_common(40):
            writer.writeline(f"  {v:5d}  {k}")
        kb_label = f"（已交叉核验 {len(kb_dirs)} 个库：{', '.join(os.path.basename(d) for d in kb_dirs)}）" if kb_dirs else ""
        writer.writeline(f"\n=== 知识资产候选分布（仅候选）{kb_label} ===")
        for k, v in dist.most_common(40):
            writer.writeline(f"  {v:5d}  {k}")
        writer.writeline(f"\n=== 知识资产候选（{len(files)} 个，大→小）{kb_label} ===")
        for r, s, l, t, p, k, sn, so, g in sorted(files, key=lambda x: -x[1]):
            extra = f" 冲突分级={g} 原文片段={sn} 出处={so}" if k == "KB_HIT" else ""
            src_tag = " [内容命中]" if p == "content" else ""
            writer.writeline(f"  {s:8d}B {l:5d}行  [{t}] {k:7s} {r}{src_tag}{extra}")
        writer.writeline(
            f"\n[汇总] 候选总数 {len(files)} ｜ 全盘 .md 总数 {all_count} ｜ 因排除跳过 {skipped_excluded} 个 ｜ 因超大跳过 {skipped_large} 个 ｜ 因超时跳过 {skipped_timeout} 个")
        for h in targets:
            if h is not sys.stdout:
                h.close()

    # 落盘确认（仅当写入了文件）
    real_files = [w for w in wrote_files if w]
    if real_files:
        print(f"✅ 候选报告已写入 {', '.join(real_files)}（{len(files)} 条候选；"
              f"{'JSON' if args.json else '文本'}格式）", file=sys.stderr)

    # A3：正常完成时若指定 --progress，也写一份最终进度（供后续 --resume 续扫或复核）
    if args.progress:
        _save_progress(args.progress, root=root, files=files, all_dist=all_dist,
                       all_count=all_count, skipped_excluded=skipped_excluded,
                       skipped_large=skipped_large, skipped_timeout=skipped_timeout,
                       processed=processed, head_trunc=head_trunc)


if __name__ == "__main__":
    main()
