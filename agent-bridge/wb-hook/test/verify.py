#!/usr/bin/env python3
# WB 侧门铃 · 真跑反查（不是单测，是拿真实进程正反两面取证）
#
# 用法：python3 test/verify.py     （自己管临时 HOME，不碰真实 ~/.agent-bridge）
# 退出码：0 全部通过；1 有场景不通过。
#
# 每个场景都要有反面对照，否则「通过」不成立：
#   无 identity       → 不注入、日志说明原因
#   一格没信           → 静默（不写日志、不注入）
#   有信 observe      → 只记日志，退出码 0（关键反面：不许注入）
#   有信 active       → 退出码 2 + stderr 带文件名不带正文
#   别人格有信        → 不注入（不串线）
#   叫满 maxNags      → 停注入 + 告警
#   不合式文件名      → 不算信，报 stray 但不注入
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "doorbell.py"
failures = 0
total = 0


def scenario(name, *, identities, endpoint="", mode="observe", letters=None,
             stray=None, pre_state=None, expect_exit=0, expect_log=(), reject_log=()):
    global failures, total
    root = tempfile.mkdtemp(prefix=f"wbdb-{name}-")
    home = os.path.join(root, "home")
    bridge = os.path.join(home, ".agent-bridge")
    os.makedirs(bridge)
    ws = os.path.join(root, "ws")

    for slug in identities:
        os.makedirs(os.path.join(ws, slug), exist_ok=True)
        with open(os.path.join(bridge, f"{slug}.identity"), "w", encoding="utf-8") as f:
            json.dump({"slug": slug, "ws": ws, "created": "test"}, f)

    if endpoint or mode != "observe":
        with open(os.path.join(bridge, "wb-doorbell.config.json"), "w", encoding="utf-8") as f:
            json.dump({"endpoint": endpoint, "mode": mode, "maxNags": 3}, f)

    if pre_state:
        with open(os.path.join(bridge, "wb-doorbell.state.json"), "w", encoding="utf-8") as f:
            json.dump({"nags": pre_state}, f)

    # 落信：键是端点名（落在那一格），值是文件名
    for slug, files in (letters or {}).items():
        d = os.path.join(ws, slug)
        os.makedirs(d, exist_ok=True)
        for n in files:
            with open(os.path.join(d, n), "w", encoding="utf-8") as f:
                f.write("〔线程〕t\n〔类型〕派发\nBODY-MUST-NOT-LEAK\n")
    for slug, files in (stray or {}).items():
        d = os.path.join(ws, slug)
        os.makedirs(d, exist_ok=True)
        for n in files:
            with open(os.path.join(d, n), "w", encoding="utf-8") as f:
                f.write("x")

    env = dict(os.environ, HOME=home)
    p = subprocess.run([sys.executable, str(SCRIPT)],
                       input=json.dumps({"hook_event_name": "Stop", "session_id": "s1"}),
                       capture_output=True, text=True, env=env, timeout=10)

    log_path = os.path.join(bridge, "doorbell-wb.log")
    log = open(log_path, encoding="utf-8").read() if os.path.exists(log_path) else ""

    checks = [
        (f"退出码 {expect_exit}", p.returncode == expect_exit, f"实际 {p.returncode}"),
        ("stderr 不带信件正文", "BODY-MUST-NOT-LEAK" not in p.stderr, ""),
    ]
    for s in expect_log:
        checks.append((f"日志含「{s}」", s in log, f"日志={log.strip()[:160] or '空'}"))
    for s in reject_log:
        checks.append((f"日志不含「{s}」", s not in log, ""))

    print(f"\n--- {name}（退出码 {p.returncode}）---")
    for line in log.strip().splitlines():
        print(f"    {line}")
    if p.stderr.strip():
        print(f"    stderr: {p.stderr.strip().replace(chr(10), ' ')}")
    for desc, ok, extra in checks:
        total += 1
        print(f"  {'PASS' if ok else 'FAIL'}  {desc}{'' if ok else '  ← ' + extra}")
        if not ok:
            failures += 1

    shutil.rmtree(root, ignore_errors=True)


# 1) 没有任何 identity：不注入，说明原因
scenario("no-identity", identities={}, expect_exit=0,
         expect_log=["门铃未挂", "bridge.py init"])

# 2) 唯一 identity、格子空着：完全静默
scenario("empty-inbox", identities={"lb": {}}, expect_exit=0,
         reject_log=["[observe]", "[ring]"])

# 3) observe 模式有信：只记日志，绝不注入 ← 最关键的反面
scenario("observe-letter", identities={"lb": {}},
         letters={"lb": ["dsh-2026-12-03-review.md"]},
         expect_exit=0, expect_log=["[observe]", "dsh-2026-12-03-review.md"],
         reject_log=["[ring]"])

# 4) active 模式有信：退出码 2 + stderr 带文件名
scenario("active-letter", identities={"lb": {}}, mode="active",
         letters={"lb": ["dsh-2026-12-03-review.md"]},
         expect_exit=2, expect_log=["[ring]"], )

# 5) 信落在别人格子：不叫（不串线）
scenario("other-cell", identities={"lb": {}, "wb": {}}, endpoint="lb", mode="active",
         letters={"wb": ["dsh-2026-12-03-not-mine.md"]},
         expect_exit=0, reject_log=["[ring]"])

# 6) 已是第 3 次：停注入，只告警
scenario("max-nags", identities={"lb": {}}, mode="active",
         letters={"lb": ["dsh-2026-12-03-stuck.md"]},
         pre_state={"dsh-2026-12-03-stuck.md": 3},
         expect_exit=0, expect_log=["[alarm]"], reject_log=["[ring]"])

# 7) 不合式文件名：不是信，报 stray，不注入
scenario("stray-name", identities={"lb": {}}, mode="active",
         stray={"lb": ["wb-执行回报-十七家退改函-2026-12-01.md"]},
         expect_exit=0, expect_log=["[stray]"], reject_log=["[ring]"])

# 8) 多端点未配：不猜，不挂铃
scenario("ambiguous", identities={"lb": {}, "wb": {}}, mode="active",
         letters={"lb": ["dsh-2026-12-03-x.md"]},
         expect_exit=0, expect_log=["门铃未挂", "ambiguous"], reject_log=["[ring]"])

print(f"\n合计 {total} 项，失败 {failures} 项")
print("判定：全部通过" if failures == 0 else "判定：不通过")
sys.exit(0 if failures == 0 else 1)
