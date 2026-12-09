#!/usr/bin/env node
/**
 * 4D4Y 新帖标题候选筛子（可复算）
 * 判据来源：hipda-extract SKILL.md §2.4 两级判据 + §3 坑9 + 实跑经验
 *   宽口径命中 = 版本信号 OR 技术词 OR 泛词
 *   候选       = 从标题文本剔除泛词后仍有版本信号 OR 技术词
 *   泛词剔除数 = 宽口径命中 - 候选数
 * 标题层只做候选筛子，不做价值判定（坑9：标题命中≠有价值）。
 *
 * 用法:
 *   node title_filter.js <索引JSON> [候选输出JSON]
 * 缺省输出：与索引同目录的 cands.json；也可传 - 走 stdout。
 */
const fs = require('fs');
const path = require('path');

const [srcPath, outArg] = process.argv.slice(2);
if (!srcPath) {
  console.error('用法: node title_filter.js <索引JSON> [候选输出JSON]');
  process.exit(2);
}
const d = JSON.parse(fs.readFileSync(srcPath, 'utf8'));
const threads = d.threads || [];

// 版本信号（大小写不敏感）：\d+\.\d+ 或 Release|Update|beta|SDK|v\d
const VERSION_RE = /\d+\.\d+|\b(?:release|update|beta|sdk)\b|\bv\d+\b/i;
// 技术词表（≥3 字符或明确技术缩写；剔除 dd/cp/na 等 2 字母短词，避免误命中）
const TECH = [
  '客户端','appstore','android','harmony','鸿蒙','windows','linux','macos','ubuntu','debian',
  '浏览器','内核','编译器','解释器','脚本','插件','扩展','开源','github','gitlab','gitee','git',
  '代码','程序','编程','软件','系统','驱动','固件','rom','刷机','越狱','root','破解','逆向','反编译',
  'hook','xposed','magisk','frida','docker','kubernetes','虚拟机','服务器','数据库','api','sdk',
  'dns','vpn','代理','ipv6','wifi','蓝牙','5g','网络','协议','端口','加密','解密','openssl','ssl证书','数字证书',
  'pdf','apk','exe','zip','rar','7z','txt','epub','阅读器','输入法','字体','终端','命令行','shell',
  'python','javascript','typescript','rust','golang','java','c++','swift','kotlin','html','css','vue','react',
  'ai','gpt','llm','大模型','模型','deepseek','agent','skill','claude','gemini','ollama','transformer',
  'nas','cpu','gpu','ddr','ssd','nvme','主板','显卡','内存','硬盘','路由器','交换机','软路由','arm','x86',
  '备份','恢复','镜像','快照','分区','格式化','数据','日志','监控','传感器','自动化','workflow','爬虫',
  '实测','测试','教程','配置','参数','部署','搭建','编译','构建','调试','修复','漏洞','安全','权限',
  '面板','后台','前端','后端','框架','库','模块','接口','函数','变量','算法','源码','项目','工具箱'
].map(s => s.trim().toLowerCase()).filter(Boolean);
// 泛词表（用户口径 + 坑9 实测污染词）
const GENERIC = [
  'iphone','ios','安卓','震惊','牛市','mark','出售','交易','出货','甩卖','特价','包邮','闲鱼','淘宝',
  '中奖','福利','红包','抽奖','如期而至','太可怕','雷霆','暴涨','跌停','股','币','期货','基金',
  '字画','书法','翡翠','玉石','摆台','专场','喜欢不要错过','捡漏','一元','一口价'
].map(s => s.toLowerCase());

function stripGeneric(s) {
  let out = s;
  for (const g of GENERIC) out = out.split(g).join(' ');
  return out;
}
function signals(s) {
  const low = s.toLowerCase();
  const ver = VERSION_RE.test(low);
  const tech = TECH.filter(w => low.includes(w));
  return { ver, tech };
}

let wide = 0, candidates = [];
for (const t of threads) {
  const title = String(t.title || '');
  const s = signals(title);
  const genericHit = GENERIC.filter(g => title.toLowerCase().includes(g));
  const isWide = s.ver || s.tech.length > 0 || genericHit.length > 0;
  if (isWide) wide++;
  const stripped = stripGeneric(title);
  const s2 = signals(stripped);
  const keep = s2.ver || s2.tech.length > 0;
  if (keep) candidates.push({
    tid: String(t.tid), title: title, forum: t.forum, author: t.author,
    date: t.date, replies: String(t.replies), views: String(t.views), href: t.href,
    _signal: { version: s2.ver, tech: s2.tech.slice(0, 8), genericInTitle: genericHit.slice(0, 5) }
  });
}

candidates.sort((a, b) => {
  const ra = Number(String(a.replies).replace(/,/g,'')) || 0;
  const rb = Number(String(b.replies).replace(/,/g,'')) || 0;
  if (rb !== ra) return rb - ra;
  const va = Number(String(a.views).replace(/,/g,'')) || 0;
  const vb = Number(String(b.views).replace(/,/g,'')) || 0;
  return vb - va;
});

const outPath = !outArg || outArg === '-'
  ? null
  : (outArg === undefined ? path.join(path.dirname(srcPath), 'cands.json') : outArg);
const payload = JSON.stringify({ threads: candidates }, null, 2);
if (outPath) fs.writeFileSync(outPath, payload);
else process.stdout.write(payload + '\n');
console.log(JSON.stringify({ total: threads.length, wide, genericRemoved: wide - candidates.length,
  candidates: candidates.length, out: outPath || 'stdout',
  top10: candidates.slice(0,10).map(t => `${t.tid} ${t.title}`) }, null, 2));
