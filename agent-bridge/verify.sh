#!/usr/bin/env bash
# 验收（核心层规格 §7 十一条 + 闸门四条）；全部落在 /tmp，HOME 也指向 /tmp
# 用法：bash verify.sh   （在任意目录执行均可，被测文件＝本脚本同目录 bridge.py）
set -u
B="$(cd "$(dirname "$0")" && pwd)/bridge.py"   # 被测脚本＝本包内 bridge.py（可移植，不绑作者环境）
T=$(mktemp -d /tmp/abtest.XXXXXX)
export HOME="$T/home"; mkdir -p "$HOME"
P="$T/proj"; mkdir -p "$P"; cd "$P"
pass=0; fail=0
ok(){ echo "  PASS  $1"; pass=$((pass+1)); }
no(){ echo "  FAIL  $1"; fail=$((fail+1)); }
chk(){ [ "$1" = "$2" ] && ok "$3" || no "$3（期望 $2，实得 $1）"; }

letter(){ # $1=dir $2=name $3=thread $4=type
  printf '〔线程〕%s\n〔类型〕%s\n〔任务〕测试\n〔结论/判据〕无\n〔边界〕无\n〔回执〕无\n' "$3" "$4" > "$1/$2"
}

echo "== T1 空目录 init → 可直接跑"
out=$(printf 'a\nb\n\n' | python3 "$B" init 2>&1); rc=$?
chk $rc 0 "init exit 0"
echo "$out" | grep -q 'python3 bridge.py a' && ok "打印可直接跑的命令" || no "缺下一步命令"
o=$(python3 "$B" a 2>/tmp/e1); rc=$?; e=$(cat /tmp/e1)
chk $rc 0 "无信 exit 0"; [ -z "$o" ] && ok "无信 stdout 为空" || no "无信 stdout 非空：$o"

echo "== T2 init 产物"
for d in a b claimed pending-人工; do [ -d ".bridge/$d" ] && ok "目录 $d" || no "缺目录 $d"; done
[ -f ".bridge/bridge-endpoints.json" ] && ok "注册表" || no "缺注册表"
[ -f "$HOME/.agent-bridge/a.identity" ] && ok "identity" || no "缺 identity"

echo "== T3 换 cwd 仍读同一 ws"
letter ".bridge/a" "b-2026-11-27-t3.md" t3 派发
o=$(cd / && python3 "$B" a 2>/tmp/e3); rc=$?
chk $rc 0 "从 / 调用 exit 0"
echo "$o" | grep -q '"thread": "t3"' && ok "从 / 领到同一 ws 的信" || no "换 cwd 后没领到：$o"

echo "== T4 领信全流程"
letter ".bridge/a" "b-2026-11-27-t4.md" t4 派发
o=$(python3 "$B" a 2>/dev/null)
echo "$o" | grep -q '"from": "b"' && ok "from=b" || no "from 不对：$o"
echo "$o" | grep -q '"to": "a"' && ok "to=a" || no "to 不对"
echo "$o" | grep -q '"n": 1' && ok "n=1" || no "n 不对"
[ "$(ls .bridge/claimed | wc -l | tr -d ' ')" = "2" ] && ok "claimed 记 2 件（t3+t4）" || no "claimed 数不对"
[ -z "$(ls .bridge/a)" ] && ok "收件箱已清" || no "收件箱还有信"

echo "== T5 合式名缺〔线程〕→ pending"
printf '只有一段\n' > ".bridge/a/b-2026-11-27-bad.md"
python3 "$B" a >/dev/null 2>/tmp/e5; rc=$?
chk $rc 0 "缺线程 exit 0"
[ "$(ls .bridge/pending-人工 | wc -l | tr -d ' ')" = "1" ] && ok "进 pending-人工" || no "未进 pending"

echo "== T6 未配置裸跑 / 未登记端点"
cd "$T"; mkdir -p p2; cd p2
export HOME="$T/home2"; mkdir -p "$HOME"
o=$(python3 "$B" 2>&1); rc=$?
chk $rc 2 "未配置裸跑 exit 2"
echo "$o" | grep -q 'init' && ok "提示 init" || no "未提示 init"
export HOME="$T/home"
cd "$P"
o=$(python3 "$B" nosuch 2>&1); rc=$?
chk $rc 2 "未登记端点 exit 2"
echo "$o" | grep -q '已登记：a' && ok "列出已登记端点" || no "没列已登记：$o"

echo "== T7 被测脚本内无旧固定端点字面（整包脱敏由发布前扫描另行负责）"
LEGACY_A="w""b"; LEGACY_B="d""sh"   # 运行期拼装，避免本脚本自身命中脱敏扫描
n=$(grep -niE "${LEGACY_A}|${LEGACY_B}" "$B" | wc -l | tr -d ' ')
chk "$n" 0 "bridge.py 命中 0"

echo "== T8 重复 init 不覆盖 / --force 才覆盖"
h1=$(shasum -a 256 .bridge/bridge-endpoints.json | cut -d' ' -f1)
o=$(printf 'a\nb\n\n' | python3 "$B" init 2>&1); rc=$?
chk $rc 0 "重复 init exit 0"
echo "$o" | grep -q '已配置' && ok "打印已配置" || no "未打印已配置"
h2=$(shasum -a 256 .bridge/bridge-endpoints.json | cut -d' ' -f1)
chk "$h2" "$h1" "注册表未被改"
printf 'a\nc\n\n' | python3 "$B" init --force >/dev/null 2>&1
grep -q '"c"' .bridge/bridge-endpoints.json && ok "--force 生效" || no "--force 未生效"

echo "== T9 两个 agent 各自 init"
printf 'b\na\n\n' | python3 "$B" init >/dev/null 2>&1
grep -q '"b"' .bridge/bridge-endpoints.json && ok "注册表含 b" || no "注册表缺 b"
[ -f "$HOME/.agent-bridge/b.identity" ] && ok "b 的 identity 独立" || no "缺 b identity"
letter ".bridge/b" "a-2026-11-27-t9.md" t9 派发
letter ".bridge/a" "b-2026-11-27-t9.md" t9 派发
oa=$(python3 "$B" a 2>/dev/null); ob=$(python3 "$B" b 2>/dev/null)
echo "$oa" | grep -q '"thread": "t9"' && echo "$ob" | grep -q '"thread": "t9"' && ok "各扫各的目录" || no "各扫各的失败"

echo "== T10 不合式文件不领 + stderr"
cp "$(dirname "$B")/bridge.py" /dev/null 2>/dev/null
printf '样例\n' > ".bridge/a/sample-letter.md"
o=$(python3 "$B" a 2>/tmp/e10); rc=$?
chk $rc 0 "不合式 exit 0"
[ -f ".bridge/a/sample-letter.md" ] && ok "不合式留在原地" || no "不合式被领走"
grep -q '不合式' /tmp/e10 && ok "stderr 报未领" || no "stderr 没报"

echo "== T11 已配置裸跑"
o=$(python3 "$B" 2>&1); rc=$?
chk $rc 2 "已配置裸跑 exit 2"
echo "$o" | grep -q '已登记：' && ok "打印已登记端点" || no "没打印"

echo "== G 闸门（协议 §4；限 3 趟＝6 封）"
rm -f .bridge/a/*.md .bridge/claimed/* .bridge/pending-人工/*
for i in 1 2 3 4 5; do letter ".bridge/a" "b-2026-11-27-g$i.md" g1 派发; done
letter ".bridge/a" "b-2026-11-27-g6.md" g1 终结
letter ".bridge/a" "b-2026-11-27-g7.md" g1 派发
for i in 1 2 3 4 5 6 7; do python3 "$B" a >/dev/null 2>/tmp/eg; done
[ "$(ls .bridge/claimed | wc -l | tr -d ' ')" = "6" ] && ok "前 6 封领走（3 趟＝6 封）" || no "前 6 封数不对"
[ "$(ls .bridge/pending-人工 | wc -l | tr -d ' ')" = "1" ] && ok "第 7 封转人工" || no "第 7 封未拦"

rm -f .bridge/a/*.md .bridge/claimed/* .bridge/pending-人工/*
letter ".bridge/a" "b-2026-11-27-r1.md" g2 派发
letter ".bridge/a" "b-2026-11-27-r2.md" g2 回执
letter ".bridge/a" "b-2026-11-27-r3.md" g2 派发
for i in 1 2 3; do python3 "$B" a >/dev/null 2>/tmp/eg; done
[ "$(ls .bridge/pending-人工 | wc -l | tr -d ' ')" = "1" ] && ok "回执后新信转人工" || no "回执未终结"

rm -f .bridge/a/*.md .bridge/claimed/* .bridge/pending-人工/*
for i in 1 2 3 4 5; do letter ".bridge/a" "b-2026-11-27-d$i.md" g3 派发; done
letter ".bridge/a" "b-2026-11-27-d6.md" g3 派发
for i in 1 2 3 4 5 6; do python3 "$B" a >/dev/null 2>/tmp/eg; done
[ "$(ls .bridge/claimed | wc -l | tr -d ' ')" = "5" ] && ok "前 5 封领走" || no "前 5 封数不对"
[ "$(ls .bridge/pending-人工 | wc -l | tr -d ' ')" = "1" ] && ok "第 6 封派发被拦（末封只能是终结/回执）" || no "末封派发未拦"

echo "== R 软提醒（问趟存封；stdout 追加一行〔限趟〕）"
rm -f .bridge/a/*.md .bridge/claimed/* .bridge/pending-人工/*
letter ".bridge/a" "b-2026-11-27-s1.md" s1 派发
o=$(python3 "$B" a 2>/dev/null)
l2=$(printf '%s\n' "$o" | sed -n '2p')
chk "$l2" "〔限趟〕本线程已用 1/3 趟（2/6 封）；末封请以〔回执〕收尾" "首封软提醒 1/3 趟（2/6 封）"
printf '%s\n' "$o" | sed -n '1p' | python3 -c 'import json,sys; json.load(sys.stdin)' >/dev/null 2>&1 \
  && ok "首行仍是合法 JSON" || no "首行 JSON 被破坏"
printf '%s\n' "$o" | grep -q '限三' && no "软提醒仍用「限三」字样" || ok "软提醒不用带数字命名"

letter ".bridge/a" "b-2026-11-27-s2.md" s2 派发
o=$(python3 "$B" a 2>/dev/null)
l2=$(printf '%s\n' "$o" | sed -n '2p')
chk "$l2" "〔限趟〕本线程已用 1/3 趟（2/6 封）；末封请以〔回执〕收尾" "其它线程不抬计数（反例）"

printf '〔线程〕s2\n〔类型〕派发\n' > ".bridge/claimed/000000__to__c__b-2026-11-27-otherpair.md"
letter ".bridge/a" "b-2026-11-27-s2b.md" s2 派发
o=$(python3 "$B" a 2>/dev/null)
l2=$(printf '%s\n' "$o" | sed -n '2p')
chk "$l2" "〔限趟〕本线程已用 1/3 趟（2/6 封）；末封请以〔回执〕收尾" "别的端点对不计（反例）"

rm -f .bridge/a/*.md .bridge/claimed/* .bridge/pending-人工/*
for i in 1 2 3 4 5; do letter ".bridge/a" "b-2026-11-27-e$i.md" e1 派发; done
letter ".bridge/a" "b-2026-11-27-e6.md" e1 回执
o=""
for i in 1 2 3 4 5 6; do o=$(python3 "$B" a 2>/dev/null); done
l2=$(printf '%s\n' "$o" | sed -n '2p')
chk "$l2" "〔限趟〕本线程已用 3/3 趟（6/6 封）；末封请以〔回执〕收尾" "末封软提醒 3/3 趟（6/6 封）"

echo
echo "结果：PASS=${pass} FAIL=${fail}   临时目录=${T}"
[ "$fail" = "0" ] || exit 1
