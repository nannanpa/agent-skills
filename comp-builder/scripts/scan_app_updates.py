#!/usr/bin/env python3
"""扫描 Compositor App 上游版本，检查本技能所写 manifest 版本是否仍被支持。

用途：本技能（comp-builder）是自研技能，无上游 skill；上游 = Compositor App 本身。
App 的破坏性变更发生在**版本发布**里（manifest supported 集合收窄、结构体编码形态变化、
字段增删），不在 commit 主题里，故须逐版本核对，不能只看最新版。

用法：
    python3 scan_app_updates.py                # 扫全部版本
    python3 scan_app_updates.py --since v1.7.0 # 只扫指定版本之后
    python3 scan_app_updates.py --json         # 机器可读输出
    python3 scan_app_updates.py --offline --repo <本地bare克隆路径>   # 用已有克隆，不联网

退出码：0=全部版本兼容；1=存在不兼容版本；2=扫描失败（网络/克隆异常）
"""
import argparse
import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

REPO = "robbietilton/Compositor"
PS_PATH = "Compositor/IO/ProjectStore.swift"
LT_PATH = "Compositor/Document/LayerTransform.swift"
CLONE_URL = f"https://github.com/{REPO}.git"

# 本技能实际写出的 manifest 版本（见 scripts/make_comp.py 的 VERSION 常量）
LOCAL_MANIFEST = 11
# 三条核心校验红线（格式逆向结论，违反即整包拒载）
REDLINE_2 = ("var origin:\\s*CGPoint", "var size:\\s*CGSize")   # origin/size 须为 CGPoint/CGSize
REDLINE_3 = ('"Nearest"', '"Smooth"', '"High quality"')       # sampling 须为三值

MESSAGES = {
    "clone_failed": "克隆上游仓库失败，检查网络或代理设置",
    "no_tags": "克隆成功但未取到任何版本标签",
    "path_missing": "目标版本缺少关键源码文件，路径可能已变更，需人工核对",
}


def die(code, msg):
    print(f"[错误] {msg}", file=sys.stderr)
    sys.exit(code)


def run_git(repo, *args, check=True):
    p = subprocess.run(["git", "-C", repo, *args],
                       capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失败: {p.stderr.strip()[:200]}")
    return p.stdout


def ensure_repo(local_path, offline):
    """返回本地 bare 克隆路径；offline 模式要求已存在。"""
    if local_path and os.path.isdir(os.path.join(local_path, "objects")):
        return local_path
    if offline:
        die(2, f"离线模式但本地克隆不存在: {local_path}")
    tmp = tempfile.mkdtemp(prefix="compositor-scan-")
    dst = os.path.join(tmp, "repo.git")
    print(f"[信息] 克隆上游仓库（一次性取全部版本标签）… {REPO}", file=sys.stderr)
    p = subprocess.run(["git", "clone", "--bare", "--quiet", CLONE_URL, dst],
                       capture_output=True, text=True)
    if p.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        die(2, f"{MESSAGES['clone_failed']}：{p.stderr.strip()[:200]}")
    # 脚本自建的临时克隆：无论扫描成功或中途退出，都交给 atexit 清理。
    # 用户用 --repo 传入的目录不受影响（不会被注册）。
    atexit.register(shutil.rmtree, tmp, ignore_errors=True)
    return dst


def version_key(tag):
    return tuple(int(x) for x in re.findall(r"\d+", tag))


def read_at(repo, tag, path):
    p = subprocess.run(["git", "-C", repo, "show", f"{tag}:{path}"],
                       capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else None


def parse_supported(current, upstream, supported_src):
    """还原 App 实际接受的 manifest 版本集合（按源码表达式分类还原）。"""
    nums = set()
    s = supported_src or ""
    # ① 连续区间：Set(1...current) / 1...current / 1...ProjectManifest.current
    if re.search(r"Set\(1\.\.\.(current|ProjectManifest\.current)\)", s) or \
       re.search(r"^\s*1\.\.\.(current|ProjectManifest\.current)\s*$", s):
        nums |= set(range(1, current + 1))
    # ② upstreamVersions = 1...N（定义在同文件另一行）
    if upstream:
        nums |= set(range(1, upstream + 1))
    m = re.search(r"upstreamVersions\s*=\s*1\.\.\.(\d+)", s)
    if m:
        nums |= set(range(1, int(m.group(1)) + 1))
    # ③ union([...]) 中的显式数字与 current
    for grp in re.findall(r"union\(\[([^\]]*)\]\)", s):
        for n in re.findall(r"\d+", grp):
            nums.add(int(n))
        if "current" in grp and current:
            nums.add(current)
    return nums


def scan_version(repo, tag):
    ps = read_at(repo, tag, PS_PATH)
    if ps is None:
        return {"tag": tag, "error": MESSAGES["path_missing"]}
    cur = None
    m = re.search(r"static let current\s*=\s*(\d+)", ps)
    if m:
        cur = int(m.group(1))
    up = None
    m = re.search(r"static let upstreamVersions\s*=\s*1\.\.\.(\d+)", ps)
    if m:
        up = int(m.group(1))
    sup_src = ""
    m = re.search(r"static let supported\s*=\s*([^\n]+)", ps)
    if m:
        sup_src = m.group(1).strip()

    nums = parse_supported(cur, up, sup_src)
    lt = read_at(repo, tag, LT_PATH)
    if lt is None:
        r2, r3 = None, None
    else:
        r2 = bool(re.search(REDLINE_2[0], lt)) and bool(re.search(REDLINE_2[1], lt))
        r3 = all(s in lt for s in REDLINE_3)
    gates = sorted({int(x) for x in re.findall(r"guard manifest\.version >= (\d+)", ps)})

    return {
        "tag": tag,
        "current": cur,
        "upstreamVersions": up,
        "supported_expr": sup_src,
        "local_manifest_ok": LOCAL_MANIFEST in nums,
        "redline_origin_size": r2,
        "redline_sampling": r3,
        "version_gates": gates,
    }


def main():
    ap = argparse.ArgumentParser(description="扫描 Compositor App 上游版本，校验本技能 manifest 兼容性")
    ap.add_argument("--since", default=None, help="只扫该版本之后的版本（如 v1.7.0）")
    ap.add_argument("--repo", default=None, help="使用已有的本地 bare 克隆目录")
    ap.add_argument("--offline", action="store_true", help="不联网，仅用 --repo 指定的本地克隆")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    repo = ensure_repo(args.repo, args.offline)
    tags = [t for t in run_git(repo, "tag").split() if t.startswith("v")]
    if not tags:
        die(2, MESSAGES["no_tags"])
    tags.sort(key=version_key)

    if args.since:
        if args.since not in tags:
            die(2, f"基准版本 {args.since} 不在本地标签中；现有：{tags[:5]} … {tags[-3:]}")
        tags = tags[tags.index(args.since):]

    results = []
    for t in tags:
        r = scan_version(repo, t)
        results.append(r)
        if r.get("error"):
            print(f"  {t:<9} ⚠ {r['error']}", file=sys.stderr)

    bad = [r for r in results if r.get("error") or not r.get("local_manifest_ok")
           or r.get("redline_origin_size") is False or r.get("redline_sampling") is False]

    if args.json:
        print(json.dumps({
            "local_manifest_version": LOCAL_MANIFEST,
            "scanned": len(results),
            "incompatible": [r["tag"] for r in bad],
            "results": results,
        }, ensure_ascii=False, indent=2))
        return 1 if bad else 0

    print(f"本技能写出的 manifest 版本：v{LOCAL_MANIFEST}")
    print(f"扫描版本数：{len(results)}\n")
    print(f"{'版本':<10}{'current':<9}{'upstream':<12}{'v11 兼容':<10}{'红线②':<9}{'红线③':<9}{'新增门槛'}")
    print("-" * 74)
    for r in results:
        if r.get("error"):
            print(f"{r['tag']:<10}⚠ {r['error']}")
            continue
        up = f"1...{r['upstreamVersions']}" if r["upstreamVersions"] else "—"
        r2 = {True: "✅", False: "❌", None: "—"}[r["redline_origin_size"]]
        r3 = {True: "✅", False: "❌", None: "—"}[r["redline_sampling"]]
        gates = ",".join(str(g) for g in r["version_gates"]) or "—"
        print(f"{r['tag']:<10}{str(r['current']):<9}{up:<12}"
              f"{'是' if r['local_manifest_ok'] else '否 ← 被拒':<10}{r2:<9}{r3:<9}{gates}")
    print()
    if bad:
        print(f"[结论] 存在不兼容版本（{len(bad)} 个）：{[r['tag'] for r in bad]}")
        print("        → 须更新 scripts/make_comp.py 的 manifest 版本与 references/format-notes.md 红线，"
              "并按 UPSTREAM-MERGE.md 第三节实测生成包能否打开。")
        return 1
    print(f"[结论] 全部 {len(results)} 个版本均兼容 manifest v{LOCAL_MANIFEST}，三条红线均成立 → 无需改动本技能。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:
        print(f"[错误] 扫描异常：{e}", file=sys.stderr)
        sys.exit(2)
