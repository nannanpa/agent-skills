#!/usr/bin/env python3
"""上游更新核验（Upstream Drift Check）—— skill-origin v1.3.0 新增；v1.3.1 去掉本地读取的 20000 字截断

与 provenance.py（查"从哪来、正不正宗"）、praccheck.py（查"好不好使"）互补：
本脚本只回答一个问题——**上游自本地基线以来，动没动、动了哪些文件、有没有碰到本地改过的地方**。

三条判据，逐级降级（哪级有数据用哪级）：
  1. 台账记了「基线 commit」+ 仓库全名 → GitHub compare API，出 ahead_by / 变更文件 / 是否触及改造点（最准）
  2. 只有「上次上游扫描时间」 → commits?since=，列该时间之后的提交（准到提交，但文件清单不逐个取，避免限流）
  3. 只有仓库全名 → repos API 取 pushed_at，只能报"上游最后更新时间"（最粗，建议补基线）

判定口径（2026-11-02 立规 U1/U2、2026-10-10 台账三方合并制度）：
  - 版本号不可作更新判据（实证：book-to-skill 落后 30 笔而 pyproject 仍是 1.4.0）
  - 限流 ≠ 无更新：403/429 一律报「？ API受限」，绝不判"上游无更新"
  - App 型技能跳出仓库比对（Compositor 类：破坏性变更发生在 App 版本发布里，按台账逐版本人工扫）

用法：
  python3 scripts/upstream.py all                  # 全量（自动发现扫描根）
  python3 scripts/upstream.py book-to-skill        # 单个
  python3 scripts/upstream.py all --dir ~/my-skills
  python3 scripts/upstream.py all --json           # 机读
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

API = "https://api.github.com"
UA = common.user_agent("skill-origin-upstream")  # 不写死版本，随 SKILL.md frontmatter 走
TIMEOUT = 15

# 台账文件名与关键字段
LEDGER = "UPSTREAM-MERGE.md"
RE_GH_LINK = re.compile(r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
RE_FULLNAME = re.compile(r"仓库全名\**[^`\n]*`([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)`")
RE_BASE = re.compile(r"基线\s*commit\**\s*[：:]\s*`?([0-9a-f]{7,40})", re.I)
# 台账可能同时记「安装基线」与「当前基线（吸收后）」两条，compare 必须用后者；
# 只认前者会永远报同一批已吸收的提交（2026-11-30 实测：book-to-skill 误报待吸收 91 笔）
RE_BASE_CUR = re.compile(r"当前基线[^\n]{0,100}?(?<![0-9a-f])([0-9a-f]{7,40})(?![0-9a-f])", re.I)
RE_SCAN = re.compile(r"上次上游扫描时间\**\s*[：:]\s*(\d{4}-\d{2}-\d{2})")
RE_DATE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
RE_TICK = re.compile(r"`([A-Za-z0-9_./-]{3,60})`")
RE_APP_TYPE = re.compile(r"上游巡检类型[^\n]{0,40}App\s*型")
# 裸写仓库名：台账常写「上游为 GitHub 仓库 owner/repo」，无链接也无「仓库全名」标记
RE_BARE_REPO = re.compile(r"GitHub[^\n]{0,24}?([A-Za-z0-9_-][A-Za-z0-9_.-]{1,38}/[A-Za-z0-9_.-]{2,60})")
SKIP_OWNERS = {"user-attachments", "search", "apps", "marketplace", "topics", "orgs", "sponsors",
               "api.github.com", "github.com", "raw.githubusercontent.com", "codeload.github.com"}
CODE_EXT = (".md", ".py", ".json", ".sh", ".js", ".ts", ".yaml", ".yml", ".toml")


def _api(path, timeout=TIMEOUT):
    """GET GitHub API。返回 (data, err)；err ∈ {None, 'rate', 'unreachable', 'not_found'}。"""
    headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        headers["Authorization"] = "Bearer " + tok
    req = urllib.request.Request(API + path, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace")), None
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            return None, "rate"
        if e.code == 404:
            return None, "not_found"
        if e.code == 451:
            return None, "unreachable"
        return None, "http_%d" % e.code
    except Exception:
        return None, "unreachable"


REPO_SUBPATHS = {"repos", "blob", "tree", "contents", "raw", "issues", "pulls", "actions", "releases"}
# 自有分发仓语境：链接出现在"脚本缺失→回仓库补齐"这类句子里时，该仓库是本技能自己的分发地址，不是上游
RE_SELF_DIST_CTX = re.compile(r"缺失|补齐|安装包|分享包|分包|发布地址|本技能仓库")


def _valid_repo(owner, repo):
    """排除三类误判：API 模板占位、commit sha 当仓库名、站点子路径当仓库名。"""
    if not owner or not repo or len(owner) < 2:
        return False
    if owner.lower() in SKIP_OWNERS or owner.startswith(".") or repo.startswith("."):
        return False
    if "{" in owner or "}" in owner or "{" in repo or "}" in repo:
        return False
    if re.fullmatch(r"[0-9a-f]{7,40}", repo):  # karpathy/442a6bf5… 这类是文件/提交哈希
        return False
    if repo.lower() in REPO_SUBPATHS:
        return False
    return True


def _is_self_dist(blob, repo):
    """链接是否出现在"自有分发仓"语境里（脚本缺失时回仓库补齐）。"""
    i = blob.find(repo)
    while i >= 0:
        ctx = blob[max(0, i - 220):i + 220]
        if RE_SELF_DIST_CTX.search(ctx):
            return True
        i = blob.find(repo, i + 1)
    return False


def _pick_repo(text):
    """从台账正文提取上游仓库全名；先找 github.com 链接，再找「仓库全名 `owner/repo`」写法。

    先规范化 API 域名形态（api.github.com/repos/<owner>/<repo>），否则会把 owner 误解析成 "repos"。
    """
    norm = text.replace("api.github.com/repos/", "github.com/")
    for owner, repo in RE_GH_LINK.findall(norm):
        repo = repo[:-4] if repo.endswith(".git") else repo
        if _valid_repo(owner, repo):
            return "%s/%s" % (owner, repo)
    m = RE_FULLNAME.search(text)
    if m:
        cand = m.group(1)
        if _valid_repo(*cand.split("/", 1)):
            return cand
    # 第三条：台账裸写「上游为 GitHub 仓库 owner/repo」（无链接、无「仓库全名」字样）
    m = RE_BARE_REPO.search(text)
    if m:
        cand = m.group(1)
        if _valid_repo(*cand.split("/", 1)):
            return cand
    return None


def _pick_path(text):
    """从台账「上游结构」行提取本技能实际所在的子路径（大杂烩仓库必需）。

    实例：mattpocock/skills 是全仓库 100+ 技能的合集，台账记「方法论主体在 `skills/productivity/grilling/`」；
    不做路径过滤会把无关技能的提交算成本技能的待吸收（2026-11-30 实测误报 19 笔，路径内实为 0 笔）。
    """
    m = re.search(r"上游结构\**\s*\|?\s*([^\n]*)", text)
    if not m:
        return None
    for tok in RE_TICK.findall(m.group(1)):
        t = tok.strip().rstrip("/")
        if "/" in t and not t.startswith("http") and "." not in t.split("/")[-1]:
            return t
    return None


def _pick_changed_points(text):
    """从台账提取「本地改造点」涉及的文件路径（反引号包裹的代码类路径）。只作交集比对用，宁可多不可漏。"""
    out = set()
    for tok in RE_TICK.findall(text):
        if tok.startswith("/") or tok.startswith("http"):
            continue
        base = tok.rstrip("/")
        if "/" in base and not base.endswith(CODE_EXT) and "." not in base.split("/")[-1]:
            continue
        if base.endswith(CODE_EXT) or (base.count("/") <= 2 and "." in base):
            out.add(base)
    return out


def audit(name, base_dir, scan_no_ledger=False, repo_counts=None):
    repo_counts = repo_counts or {}
    """核验单个技能。返回 dict。"""
    r = {
        "skill": name,
        "ledger": False,
        "type": "-",
        "repo": None,
        "base_commit": None,
        "last_scan": None,
        "path": None,
        "path_note": "",
        "mode": "-",
        "ahead": None,
        "files": [],
        "touched": [],
        "status": "?",
        "note": "",
        "commits": [],
    }
    d = os.path.join(base_dir, name)
    lp = os.path.join(d, LEDGER)
    if not os.path.isfile(lp):
        if not scan_no_ledger:
            r["status"] = "无台账"
            r["note"] = "无 UPSTREAM-MERGE.md，无法做提交级比对（加 --include-no-ledger 可粗查上游最后推送日）"
            return r
        # 轻量发现：只读本地文件找 GitHub 链接，命中才发 API（控限流）
        blob = ""
        for fn in ("SKILL.md", "README.md"):
            fp = os.path.join(d, fn)
            if os.path.isfile(fp):
                try:
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        blob += f.read()   # 不截：长 SKILL.md 的仓库链接常在 2 万字之后（2026-12-10 修）
                except Exception:
                    pass
        repo = _pick_repo(blob)
        if not repo:
            r["status"] = "无上游线索"
            r["note"] = "正文无 GitHub 仓库链接，大概率自建（存疑项跑 provenance.py 复核）"
            return r
        r["repo"] = repo
        shared = repo_counts.get(repo, 0)
        if _is_self_dist(blob, repo) or shared >= 3:
            r["status"] = "自建·自有分发仓"
            why = ("正文写“脚本缺失→回仓库补齐”，是自有分发地址" if shared < 3
                   else "本机有 %d 个技能同时指向它，是技能作者自己的聚合分发仓" % shared)
            r["note"] = "%s（%s），不是外部上游；不列待跟踪" % (repo, why)
            return r
        r["mode"] = "pushed_at"
        info, err = _api("/repos/" + repo)
        if err == "rate":
            r["status"] = "？API受限"
            r["note"] = "限流≠无更新，稍后重跑或设 GITHUB_TOKEN"
            return r
        if err == "not_found":
            r["status"] = "？仓库不存在"
            r["note"] = "正文提到的 %s 在 GitHub 上 404，可能是提及而非来源" % repo
            return r
        if err:
            r["status"] = "？网络不可达"
            r["note"] = err
            return r
        r["pushed"] = (info.get("pushed_at") or "")[:10]
        r["stars"] = info.get("stargazers_count", 0)
        r["status"] = "有上游·缺基线"
        r["note"] = ("上游 %s（%s★）最后推送 %s；无台账故只能报日期，判不出待吸收范围——"
                     "链接取自正文，也可能是“提及”而非来源（判来源跑 provenance.py）"
                     % (repo, r["stars"], r["pushed"] or "未知"))
        return r
    r["ledger"] = True
    try:
        with open(lp, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except Exception as e:
        r["status"] = "台账不可读"
        r["note"] = str(e)[:80]
        return r

    r["type"] = "App 型" if RE_APP_TYPE.search(text) else "skill 型"
    r["repo"] = _pick_repo(text)
    m = RE_BASE_CUR.search(text) or RE_BASE.search(text)
    r["base_commit"] = m.group(1) if m else None
    m = RE_SCAN.search(text)
    if m:
        r["last_scan"] = m.group(1)
    else:
        dates = RE_DATE.findall(text)
        if dates:
            r["last_scan"] = max(dates)
    r["path"] = _pick_path(text)
    points = _pick_changed_points(text)

    if r["type"] == "App 型":
        r["status"] = "App 型·人工"
        r["note"] = "上游为第三方 App，破坏性变更在版本发布里；按台账第五节逐版本核对，本脚本不比仓库 commit"
        return r
    if not r["repo"]:
        r["status"] = "无上游"
        r["note"] = "台账未记上游仓库全名（自建或纯语料源），无可比对象"
        return r

    # 取默认分支 + 最后推送时间
    info, err = _api("/repos/" + r["repo"])
    if err == "rate":
        r["status"] = "？API受限"
        r["note"] = "限流≠无更新，等配额恢复重跑；设 GITHUB_TOKEN 可提额"
        return r
    if err == "not_found":
        r["status"] = "？仓库不存在"
        r["note"] = "台账记的 %s 在 GitHub 上 404（改名/删库/私有），需人工确认" % r["repo"]
        return r
    if err:
        r["status"] = "？网络不可达"
        r["note"] = "GitHub API 不通（%s），可稍后重跑" % err
        return r
    branch = info.get("default_branch") or "main"
    r["pushed"] = (info.get("pushed_at") or "")[:10]

    # 判据①：基线 commit → compare
    if r["base_commit"]:
        r["mode"] = "compare"
        data, err = _api("/repos/%s/compare/%s...%s" % (r["repo"], r["base_commit"], branch))
        if err == "rate":
            r["status"] = "？API受限"
            r["note"] = "限流≠无更新，等配额恢复重跑"
            return r
        if err == "not_found":
            r["status"] = "？基线不可比"
            r["note"] = "基线 %s 在该仓库历史中找不到（可能 rebase/force push），改按扫描时间比对" % r["base_commit"]
            r["mode"] = "since"
        elif err:
            r["status"] = "？网络不可达"
            r["note"] = err
            return r
        else:
            r["ahead"] = data.get("ahead_by")
            r["behind"] = data.get("behind_by")
            r["files"] = [(f.get("filename"), f.get("additions", 0), f.get("deletions", 0))
                          for f in (data.get("files") or [])]
            r["commits"] = [(c["sha"][:8], (c.get("commit", {}).get("author", {}).get("date") or "")[:10],
                             (c.get("commit", {}).get("message") or "").splitlines()[0][:70])
                            for c in (data.get("commits") or [])]
            r["touched"] = [f for f, _, _ in r["files"] if _hits(f, points)]
            r["status"] = "待吸收 %d 笔" % r["ahead"] if r["ahead"] else "上游无更新"
            r["note"] = "基线 %s → %s" % (r["base_commit"], branch)
            return r

    # 判据②：扫描时间 → commits?since=（大杂烩仓库按台账「上游结构」路径过滤）
    if r["last_scan"]:
        r["mode"] = "since"
        q = "/repos/%s/commits?sha=%s&since=%sT00:00:00Z&per_page=100" % (r["repo"], branch, r["last_scan"])
        if r["path"]:
            q += "&path=" + urllib.parse.quote(r["path"])
        data, err = _api(q)
        if err == "rate":
            r["status"] = "？API受限"
            r["note"] = "限流≠无更新"
            return r
        if err:
            r["status"] = "？网络不可达"
            r["note"] = err
            return r
        r["ahead"] = len(data)
        r["commits"] = [(c["sha"][:8], (c.get("commit", {}).get("author", {}).get("date") or "")[:10],
                         (c.get("commit", {}).get("message") or "").splitlines()[0][:70]) for c in data]
        r["status"] = "待吸收 %d 笔" % len(data) if data else "上游无更新"
        scope = ("路径 %s 内" % r["path"]) if r["path"] else "全文"
        r["note"] = ("自 %s 起，%s（文件清单未逐个取，避免限流；判改造点请补基线 commit）"
                     % (r["last_scan"], scope) if data else "自 %s 起，%s无新提交" % (r["last_scan"], scope))
        # 路径内 0 笔时补一句全仓库数，避免误读成"上游死了"
        if r["path"] and not data:
            q2 = "/repos/%s/commits?sha=%s&since=%sT00:00:00Z&per_page=100" % (r["repo"], branch, r["last_scan"])
            d2, e2 = _api(q2)
            if isinstance(d2, list) and d2:
                r["path_note"] = "仓库整体同期另有 %d 笔提交，均不落在 %s，与本技能无关" % (len(d2), r["path"])
        return r

    # 判据③：只有仓库
    r["mode"] = "pushed_at"
    r["status"] = "？缺基线"
    r["note"] = "上游最后推送 %s；台账既无基线 commit 也无扫描时间，判不出待吸收范围——建议补基线" % (r.get("pushed") or "未知")
    return r


def _hits(filename, points):
    """变更文件是否命中改造点。按全路径后缀与文件名双向比对。"""
    fn = filename.replace("\\", "/")
    base = fn.split("/")[-1]
    for p in points:
        p = p.replace("\\", "/").rstrip("/")
        if p.endswith("/"):
            p = p[:-1]
        if fn == p or fn.endswith("/" + p) or p.endswith("/" + fn):
            return True
        pb = p.split("/")[-1]
        if "/" not in p and pb == base:
            return True
        if "/" not in fn and fn == pb:
            return True
    return False


def main():
    ap = argparse.ArgumentParser(description="上游更新核验：上游自本地基线以来动没动、碰没碰本地改造点")
    ap.add_argument("target", nargs="?", default="all", help="技能目录名或 all")
    ap.add_argument("--dir", dest="dir", default=None, help="技能扫描根（默认跨平台自动发现）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--include-no-ledger", dest="no_ledger", action="store_true",
                    help="对无台账技能也粗查上游（本地预筛 GitHub 链接，命中才发 API）——注意限流")
    a = ap.parse_args()

    base, how = common.discover_skills_dir(a.dir)
    if not base or not os.path.isdir(base):
        common.fail("E_DIR_NOT_FOUND", "扫描目录不存在或不是目录：%s" % (a.dir or base))

    if a.target == "all":
        names = sorted([n for n in os.listdir(base)
                        if os.path.isdir(os.path.join(base, n)) and not n.startswith(".")])
    else:
        names = [a.target]
        if not os.path.isdir(os.path.join(base, a.target)):
            common.fail("E_DIR_NOT_FOUND", "技能目录不存在：%s" % os.path.join(base, a.target))

    rows = []
    # 预统计：同一仓库被多少本地技能指向（≥3 个＝作者自己的聚合分发仓，不是外部上游）。只读本地文件，不耗 API
    repo_counts = {}
    if a.no_ledger:
        for n in names:
            blob = ""
            for fn in ("SKILL.md", "README.md"):
                fp = os.path.join(base, n, fn)
                if os.path.isfile(fp):
                    try:
                        with open(fp, "r", encoding="utf-8", errors="replace") as f:
                            blob += f.read()   # 不截：长 SKILL.md 的仓库链接常在 2 万字之后（2026-12-10 修）
                    except Exception:
                        pass
            rep = _pick_repo(blob) if blob else None
            if rep:
                repo_counts[rep] = repo_counts.get(rep, 0) + 1

    for i, n in enumerate(names, 1):
        sys.stderr.write("[%d/%d] 核验中: %s …\n" % (i, len(names), n))
        sys.stderr.flush()
        rows.append(audit(n, base, scan_no_ledger=a.no_ledger, repo_counts=repo_counts))

    if a.json:
        print(json.dumps({"root": str(base), "root_how": str(how), "items": rows},
                         ensure_ascii=False, indent=2))
        return 0

    with_ledger = [r for r in rows if r["ledger"]]
    shown = [r for r in rows if r["ledger"] or (a.no_ledger and r["repo"])]
    skipped = [r for r in rows if r not in shown]
    print("# 上游更新核验报告（%d 个技能｜有台账 %d｜另有上游无台账 %d）\n"
          % (len(rows), len(with_ledger), len(shown) - len(with_ledger)))
    print("> 扫描根：%s（%s）｜判据：基线 commit → compare ＞ 扫描时间 → commits ＞ 仅仓库 → pushed_at\n"
          % (base, how))
    if not with_ledger and not shown:
        print("**没有任何可核验对象**——既无台账、正文也未见上游链接。先建台账或补基线。\n")
        return 0

    print("| 技能 | 类型 | 上游仓库 | 判据 | 状态 | 上游最近推送* | 触及改造点 |")
    print("|---|---|---|---|---|---|---|")
    for r in shown:
        print("| %s | %s | %s | %s | **%s** | %s | %s |" % (
            r["skill"], r["type"], r["repo"] or "—", r["mode"], r["status"],
            r.get("pushed") or "—",
            ("%d 处" % len(r["touched"])) if r["touched"] else ("—" if r["ahead"] is None else "无")))
    if skipped:
        print("\n> 另有 %d 个技能未列（无台账、正文也未见上游链接，判为自建）。加 `--include-no-ledger` 可一并粗查。"
              % len(skipped))
    print("> *「上游最近推送」取 GitHub `pushed_at`，是**任意分支**的最后推送时间；是否待吸收以 compare/since 为准。"
          "两者看似矛盾时（如 pushed_at 新而 compare 为 0），说明默认分支未动、动的是其他分支。")
    print("\n## 逐项明细\n")
    for r in shown:
        print("### %s\n" % r["skill"])
        print("- **状态**：%s" % r["status"])
        if r["note"]:
            print("- **说明**：%s" % r["note"])
        if r.get("path_note"):
            print("- **口径**：%s" % r["path_note"])
        if r["base_commit"]:
            print("- **基线**：`%s`" % r["base_commit"])
        if r["last_scan"]:
            print("- **上次扫描**：%s" % r["last_scan"])
        if r["commits"]:
            print("- **待吸收提交**：")
            for sha, day, msg in r["commits"][:12]:
                print("  - `%s` %s %s" % (sha, day, msg))
            if len(r["commits"]) > 12:
                print("  - ……另 %d 笔" % (len(r["commits"]) - 12))
        if r["files"]:
            print("- **变更文件**：")
            for fn, add, dele in r["files"][:15]:
                mark = " ⚠触及改造点" if fn in r["touched"] else ""
                print("  - `%s` +%d/-%d%s" % (fn, add, dele, mark))
            if len(r["files"]) > 15:
                print("  - ……另 %d 个文件" % (len(r["files"]) - 15))
        if r["touched"]:
            print("- **⚠ 与本地改造冲突**：%s → 按台账第三节「本地优先」合并后补回" % "、".join("`%s`" % t for t in r["touched"]))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
