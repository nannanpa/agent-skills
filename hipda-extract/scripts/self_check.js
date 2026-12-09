#!/usr/bin/env node
/**
 * self_check.js：hipda-extract 功能级自检，一条命令跑完全部验收判据
 * 判据真源：SKILL.md §4（每次改脚本后实跑）。逐项 PASS/FAIL，退出码 0=全过 / 1=有失败。
 *
 * 用法:
 *   node self_check.js          全量（含真浏览器项，约 3-5 分钟）
 *   node self_check.js --quick  静态项（语法/写死路径/资源对齐，几秒）
 */
const fs = require('fs');
const path = require('path');
const os = require('os');
const { execFileSync } = require('child_process');

const SCRIPTS = path.join(__dirname);
const QUICK = process.argv.includes('--quick');
const results = [];
let tmpDir = '';

function check(name, fn, retries = 0) {
  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      const detail = fn();
      results.push({ name, ok: true, detail: detail || '' });
      console.log(`PASS  ${name}${detail ? '  ｜ ' + detail : ''}`);
      return;
    } catch (e) {
      if (attempt < retries) {
        console.log(`RETRY ${name}  ｜ 第${attempt + 1}次失败: ${e.message}，3 秒后重试`);
        sh('sleep', ['3']);
        continue;
      }
      results.push({ name, ok: false, detail: e.message });
      console.log(`FAIL  ${name}  ｜ ${e.message}`);
    }
  }
}

function sh(cmd, args, opts = {}) {
  return execFileSync(cmd, args, { encoding: 'utf8', timeout: 180000, ...opts });
}

// ---------- 静态项（--quick） ----------
function staticChecks() {
  // §4：node --check 全部脚本无报错
  const jsFiles = fs.readdirSync(SCRIPTS).filter(f => f.endsWith('.js'));
  check('语法: 全部 ' + jsFiles.length + ' 个脚本 node --check 通过', () => {
    for (const f of jsFiles) sh('node', ['--check', path.join(SCRIPTS, f)]);
    return jsFiles.join(', ');
  });

  // §4：写死路径零命中（判据原文：grep -rn "/Users/mabin\|require('/" scripts/ 零命中）
  // 豁免：self_check.js 本身是判据载体（含正则字面量），同 SKILL.md 判据命令的豁免先例
  check('依赖可达性: 写死路径零残留', () => {
    const bad = [];
    for (const f of jsFiles) {
      if (f === 'self_check.js') continue;
      const src = fs.readFileSync(path.join(SCRIPTS, f), 'utf8');
      const lines = src.split('\n');
      lines.forEach((line, i) => {
        if (/\/Users\/mabin/.test(line) && !/_env\.js/.test(f)) bad.push(`${f}:${i + 1}`);
        // require 只允许标准库与包内相对引用；playwright-core 由 _env.js 统一解析
        const m = line.match(/require\(['"]([^'"]+)['"]\)/);
        if (m && !['fs', 'path', 'os', 'child_process', './_env'].includes(m[1]) && !f.startsWith('_env')) {
          if (!m[1].startsWith('.')) bad.push(`${f}:${i + 1} require(${m[1]})`);
        }
      });
    }
    if (bad.length) throw new Error(bad.join(', '));
    return `${jsFiles.length} 个文件扫描`;
  });

  // §5 资源节与包内文件对齐（文档＝代码）
  check('文档＝代码: SKILL.md §5 资源节与 scripts/ 实际文件对齐', () => {
    const skill = fs.readFileSync(path.join(SCRIPTS, '..', 'SKILL.md'), 'utf8');
    const resSection = skill.split('## 5 · 资源')[1] || '';
    const missing = jsFiles.filter(f => f !== 'self_check.js' && !resSection.includes(f));
    if (missing.length) throw new Error('未登记: ' + missing.join(', '));
    return `${jsFiles.length - 1} 个脚本已登记`;
  });
}

// ---------- 真浏览器项（全量） ----------
function dynamicChecks() {
  tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'hipda-selfcheck-'));

  // §4：thread 实读基线（tid=3479323 落盘非空、无登录墙）
  check('thread: tid=3479323 落盘非空且无登录墙', () => {
    const out = path.join(tmpDir, 'thread.txt');
    const stdout = sh('node', [path.join(SCRIPTS, 'discuz_read.js'),
      'thread', 'https://www.4d4y.com/forum/viewthread.php?tid=3479323', out]);
    const r = JSON.parse(stdout.match(/RESULT: (.+)/)[1]);
    if (r.wall) throw new Error('登录墙');
    if (!fs.existsSync(out) || fs.statSync(out).size < 1000) throw new Error('正文过小');
    const floors = stdout.match(/FLOORS: (\d+)/);
    return `${r.len} 字符 / ${floors ? floors[1] + ' 楼层' : '?'}（基线 5516 字/27 楼，页面会自然增长）`;
}, 1);

  // §4：links 模式，外链含已知 GitHub 目标（计数判据走 JSON 解析，stdout 的 LINKS_EXTERNAL 后跟数组）
  check('links: tid=3478897 外链含 github.com/psterman', () => {
    const out = path.join(tmpDir, 'links.json');
    sh('node', [path.join(SCRIPTS, 'discuz_read.js'),
      'links', 'https://www.4d4y.com/forum/viewthread.php?tid=3478897&page=1', out]);
    const j = JSON.parse(fs.readFileSync(out, 'utf8'));
    const external = j.links.filter(l => /^https?:/i.test(l.href)
      && !/(4d4y\.com|hi-pda\.com)/.test(l.href));
    if (!external.length) throw new Error(`total=${j.total} 外链数为 0`);
    if (!external.some(l => /github\.com\/psterman/.test(l.href))) throw new Error('未命中 psterman 外链');
    return `total ${j.total}, external ${external.length}，psterman 命中`;
  }, 1);

  // §4：harvest new，五要素齐全且 declared=unique
  check('harvest new: 五要素齐全且 declared=unique', () => {
    const out = path.join(tmpDir, 'new-24h.json');
    const stdout = sh('node', [path.join(SCRIPTS, 'discuz_harvest.js'), 'new', out]);
    const j = JSON.parse(fs.readFileSync(out, 'utf8'));
    if (j.declared !== j.unique) throw new Error(`declared=${j.declared} unique=${j.unique} 不一致`);
    if (!j.threads.length) throw new Error('0 条（若论坛当时确无新帖属正常，重跑确认）');
    const bad = j.threads.filter(t => !t.tid || !t.title || !t.forum || !t.author || !t.date);
    if (bad.length) throw new Error(`${bad.length} 条五要素缺失`);
    return `${j.unique}/${j.declared} 条五要素齐全`;
}, 1);

  // §4：draft 输出目录非空拒绝覆盖
  check('draft: 输出目录非空拒绝覆盖（退出码 2）', () => {
    const cfgPath = path.join(tmpDir, 'cfg.json');
    const outDir = path.join(tmpDir, 'nonempty');
    fs.mkdirSync(outDir);
    fs.writeFileSync(path.join(outDir, 'existing.md'), 'x');
    fs.writeFileSync(cfgPath, JSON.stringify({ topic: '自检', logs: [], out: outDir }));
    let code = 0;
    try {
      sh('node', [path.join(SCRIPTS, 'draft_compose.js'), cfgPath]);
    } catch (e) {
      code = e.status || 1;
    }
    if (code !== 2) throw new Error(`退出码 ${code}，预期 2`);
    return '拒绝覆盖生效';
  });
}

// ---------- 主流程 ----------
console.log(`== hipda-extract 自检（${QUICK ? 'quick 静态项' : '全量'}） ${new Date().toISOString().slice(0, 19)} ==`);
staticChecks();
if (!QUICK) {
  dynamicChecks();
} else {
  console.log('SKIP  真浏览器项（--quick 模式，发布前请跑全量）');
}
const fail = results.filter(r => !r.ok).length;
console.log(`== 结果: ${results.length - fail}/${results.length} PASS${fail ? `，${fail} FAIL，退出码 1` : '，退出码 0'} ==`);
if (tmpDir) fs.rmSync(tmpDir, { recursive: true, force: true });
process.exit(fail ? 1 : 0);
