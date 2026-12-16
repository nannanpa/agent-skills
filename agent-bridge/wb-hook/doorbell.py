#!/usr/bin/env python3
# agent-bridge 门铃 · WB 侧（Stop 钩子版）· 测试版 v0.1.0
#
# 职责：轮末看一眼本端格子，有信就把「有新信」交给宿主塞进下一轮；没信就一声不吭。
# 不读信件正文、不判线程、不限三——那些是 bridge.py 的事。这里只做「叫」。
#
# 宿主约定（WorkBuddy / CodeBuddy Stop 钩子）：
#   Stop：Agent 完成响应时触发
#   退出码 2 → stderr 注入到下一条消息（＝把话塞回去，让这一轮接着跑）
#   退出码 0 → 什么也不发生
#
# 两种模式：
#   observe  只写日志，永不 exit 2（先看它判得准不准）
#   active   有信就 exit 2，把叫醒语交给宿主注入
#
# 三重刹车（缺一条就会无限续跑）：
#   1. 同一封信最多叫 maxNags 次，超过只告警不注入
#   2. 只认与 bridge.py 同名规则的信件名，别的文件不算信
#   3. 任何异常一律 exit 0 + 写日志——门铃坏了不能把一整轮搞坏
#
# 状态与配置（都在 ~/.agent-bridge/，跟 bridge.py 同处）：
#   wb-doorbell.config.json   {"endpoint":"", "mode":"observe", "maxNags":3}
#   wb-doorbell.state.json    {"nags": {"<文件名>": 次数}}
#   doorbell-wb.log           唯一状态出口
import json
import os
import re
import sys
import tempfile
from datetime import datetime

HOME = os.path.expanduser("~")
BRIDGE_DIR = os.path.join(HOME, ".agent-bridge")
LOG_FILE = os.path.join(BRIDGE_DIR, "doorbell-wb.log")
CFG_FILE = os.path.join(BRIDGE_DIR, "wb-doorbell.config.json")
STATE_FILE = os.path.join(BRIDGE_DIR, "wb-doorbell.state.json")

# 与 bridge.py 的 LETTER_RE 逐字等价：<发端>-<YYYY-MM-DD>-<主题>.<md|txt>
# 门铃认的信必须是邮差能领走的信，两边规则不一致就会「叫了但领不走」。
LETTER_RE = re.compile(r"^(.+)-(\d{4}-\d{2}-\d{2})-([a-z0-9-]+)\.(md|txt)$")


def log(line):
    try:
        os.makedirs(BRIDGE_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')} {line}\n")
    except Exception:
        pass  # 日志写不了也不能影响一轮


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else default
    except Exception:
        return default


def write_json_atomic(path, obj):
    """写 .tmp 再 rename，避免读到半截；失败不抛。"""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".wbdb-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception as e:
        log(f"[state] 落盘失败 {e.__class__.__name__}")


def load_config():
    cfg = read_json(CFG_FILE, {})
    return {
        "endpoint": cfg.get("endpoint") or "",
        "mode": cfg.get("mode") or "observe",
        "maxNags": int(cfg.get("maxNags") or 3),
    }


def load_identities():
    """本端是谁，唯一真源是 bridge.py init 落的 identity。读不出来的条目直接丢。"""
    out = {}
    try:
        names = [n for n in os.listdir(BRIDGE_DIR) if n.endswith(".identity")]
    except Exception:
        return out
    for n in names:
        try:
            with open(os.path.join(BRIDGE_DIR, n), encoding="utf-8") as f:
                o = json.load(f)
            slug = o.get("slug") or n[: -len(".identity")]
            ws = o.get("ws") or ""
            if slug and isinstance(ws, str) and os.path.isabs(ws):
                out[slug] = ws
        except Exception:
            continue
    return out


def resolve_endpoint(configured, identities):
    """五种判定，与 DSH 侧插件同一套规则：配了用配的，唯一自动采用，多端点不猜。"""
    if configured:
        if configured in identities:
            return configured, identities[configured], "configured"
        return configured, "", "endpoint-miss"
    slugs = sorted(identities)
    if len(slugs) == 1:
        return slugs[0], identities[slugs[0]], "unique"
    if not slugs:
        return "", "", "none"
    return "", "", "ambiguous（本机有多个端点：" + "、".join(slugs) + "）"


def scan(inbox):
    """分出合式信与永远领不走的文件。在途临时文件（. 开头 / .tmp 收尾）两边都不算。"""
    mail, stray = [], []
    try:
        names = os.listdir(inbox)
    except Exception:
        return mail, stray
    for n in names:
        p = os.path.join(inbox, n)
        if not os.path.isfile(p):
            continue
        if n.startswith(".") or n.endswith(".tmp"):
            continue
        (mail if LETTER_RE.match(n) else stray).append(n)
    return sorted(mail), sorted(stray)


def wake_text(files, endpoint):
    names = "、".join(files)
    return (
        f"【agent-bridge】本端（{endpoint}）收件箱有 {len(files)} 封新信：{names}。\n"
        f"领信：python3 bridge.py {endpoint}（校验〔线程〕〔类型〕→ 判限三 → 处理 → 回函）。"
        "处理前按文件名单封 claim（只移本次要处理的那封进 claimed/，不要裸跑批量领信）。"
        "回执／终结类信只登记不回。处理完再停。"
    )


def main():
    # 钩子会把事件 JSON 从 stdin 推进来。这里不解析内容，但必须读完——
    # 不读会让上游管道阻塞，宁可白读一次也不能卡住这一轮。
    try:
        if not sys.stdin.isatty():
            sys.stdin.read()
    except Exception:
        pass

    cfg = load_config()
    slug, ws, reason = resolve_endpoint(cfg["endpoint"], load_identities())
    if not ws:
        hint = {
            "none": "先对本端跑一次 bridge.py init",
            "endpoint-miss": "配置里的端点名没有对应 identity，改正或对该端点跑 init",
        }.get(reason, "在配置里写 endpoint: <本端名>，不猜")
        log(f"[init] 门铃未挂：{reason}。{hint}。")
        return 0

    inbox = os.path.join(ws, slug)
    if not os.path.isdir(inbox):
        log(f"[init] 格子不存在：{inbox}（identity 里的 ws 可能已失效）")
        return 0

    mail, stray = scan(inbox)
    if stray:
        log(f"[stray] {len(stray)} 个文件名不合式、不会被领走：{'、'.join(stray)}")
    if not mail:
        return 0

    state = read_json(STATE_FILE, {})
    nags = state.get("nags") if isinstance(state.get("nags"), dict) else {}
    nags = {k: v for k, v in nags.items() if k in mail}  # 领走的不再占计数

    max_nags = cfg["maxNags"]
    ready = [f for f in mail if int(nags.get(f, 0)) < max_nags]
    stuck = [f for f in mail if int(nags.get(f, 0)) >= max_nags]

    if stuck and not getattr(main, "_alarmed", False):
        log(f"[alarm] 已被叫 {max_nags} 次仍未被领走，转人工：{'、'.join(stuck)}")
        main._alarmed = True
    if not ready:
        write_json_atomic(STATE_FILE, {"nags": nags})
        return 0

    text = wake_text(ready, slug)

    if cfg["mode"] != "active":
        log(f"[observe] 有 {len(ready)} 封新信（未注入）：{'、'.join(ready)}")
        return 0  # observe 不计数：切 active 那天从零开始算

    for f in ready:
        nags[f] = int(nags.get(f, 0)) + 1
    write_json_atomic(STATE_FILE, {"nags": nags})
    log(f"[ring] 注入 n={len(ready)} 第{nags[ready[0]]}次 via=stop files={'、'.join(ready)}")
    print(text, file=sys.stderr)  # 退出码 2 时 stderr 会被注入到下一条消息
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:
        log(f"[error] {e.__class__.__name__}: {e}")  # 门铃出错不能把一轮搞坏
        sys.exit(0)
