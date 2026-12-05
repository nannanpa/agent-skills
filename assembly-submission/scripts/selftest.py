#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py —— check_zip.py 的自测套件（合成用例，不依赖真实材料）

定位一句话：证明"四项机检"真的会拦、也不会乱拦——每条用例都断言退出码与关键输出。

用法：
    python3 selftest.py              # 跑全部用例，打印表格
    python3 selftest.py -v           # 附每条用例的原始输出
    python3 selftest.py --keep       # 保留临时目录（排错用），会打印路径

退出码：0 全过｜1 有用例失败｜2 环境不可用（找不到 check_zip.py）

异常处理：任何用例内部异常按"失败"记，不中断整套（一条炸掉不影响看其余）。
"""
import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECK = HERE / "check_zip.py"


def mkzip(path: Path, entries, flag_utf8=True):
    """entries: [(arcname, bytes)]，以 / 结尾的当作目录条目。"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            if name.endswith("/"):
                zi = zipfile.ZipInfo(name)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(zi, b"")
            else:
                zf.writestr(name, data)


def mkdir_tree(root: Path, files):
    for rel, data in files:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def run(args, cwd=None):
    r = subprocess.run([sys.executable, str(CHECK), *args],
                       capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


def strip_utf8_flag(path: Path):
    """把 zip 里本地头/中央目录的通用标志位抹成 0，模拟 Mac 归档工具打的包。

    抹掉后非 ASCII 名按 cp437 解码成 mojibake，正是线上乱码的样子。
    """
    b = bytearray(path.read_bytes())
    for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        i = 0
        while True:
            i = b.find(sig, i)
            if i < 0:
                break
            b[i + off] = 0
            b[i + off + 1] = 0
            i += 4
    path.write_bytes(bytes(b))


def mark_encrypted(path: Path):
    """把 zip 条目的通用标志位第 0 位置 1，模拟加密包（置位即可触发 zipfile 的加密分支）。"""
    b = bytearray(path.read_bytes())
    for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        i = 0
        while True:
            i = b.find(sig, i)
            if i < 0:
                break
            b[i + off] |= 0x1
            i += 4
    path.write_bytes(bytes(b))


CASES = []


def case(name, want_code, want_sub=None, forbid_sub=None):
    def deco(fn):
        CASES.append((name, want_code, want_sub, forbid_sub, fn))
        return fn
    return deco


@case("正常包·中文名·两份文件", 0, "对账：2/2")
def _(d):
    z = d / "【5-12】包.zip"
    mkzip(z, [("包/计划.docx", b"A" * 100), ("包/说明.pdf", b"B" * 100)])
    mkdir_tree(d / "包", [("计划.docx", b"A" * 100), ("说明.pdf", b"B" * 100)])
    return [str(z), "--dir", str(d / "包")]


@case("两层嵌套顶层目录·自动剥离", 0, "已剥离后与文件夹比对")
def _(d):
    z = d / "nest.zip"
    mkzip(z, [("out/out/一.xlsx", b"1"), ("out/out/二.xlsx", b"2")])
    mkdir_tree(d / "out", [("一.xlsx", b"1"), ("二.xlsx", b"2")])
    return [str(z), "--dir", str(d / "out")]


@case("含垃圾条目", 2, "含垃圾条目")
def _(d):
    z = d / "junk.zip"
    mkzip(z, [("a.txt", b"x"), ("__MACOSX/a/._a.txt", b"y"), (".DS_Store", b"z")])
    return [str(z)]


@case("纯 ASCII 名不误报（对照）", 0, "机检三项全过")
def _(d):
    z = d / "ascii.zip"
    mkzip(z, [("readme.txt", b"hello"), ("sub/a.txt", b"world")])
    return [str(z)]


@case("纸质占位·只有空目录条目", 0, "空目录条目 1 条")
def _(d):
    z = d / "【5-12】纸质.zip"
    mkzip(z, [("【5-12】纸质/", b"")])
    return [str(z)]


@case("文件不存在", 1, "找不到文件")
def _(d):
    return [str(d / "不存在.zip")]


@case("不是 zip", 1, "不是有效的 zip")
def _(d):
    p = d / "fake.zip"
    p.write_text("这其实是文本", encoding="utf-8")
    return [str(p)]


@case("跨目录同名文件·仍全绿且提示", 0, "跨目录同名")
def _(d):
    z = d / "dup.zip"
    mkzip(z, [("会A/纪要.pdf", b"same"), ("会B/纪要.pdf", b"same")])
    mkdir_tree(d / "dup", [("会A/纪要.pdf", b"same"), ("会B/纪要.pdf", b"same")])
    return [str(z), "--dir", str(d / "dup")]


@case("改一字节·必须报出该文件", 2, "内容不一致 1 份")
def _(d):
    z = d / "chg.zip"
    mkzip(z, [("dir/一.doc", b"AAA"), ("dir/二.doc", b"BBB")])
    mkdir_tree(d / "dir", [("一.doc", b"AAA!"), ("二.doc", b"BBB")])
    return [str(z), "--dir", str(d / "dir")]


@case("文件夹少一份", 2, "文件夹多出 1 份")
def _(d):
    z = d / "miss.zip"
    mkzip(z, [("dir/一.doc", b"1")])
    mkdir_tree(d / "dir", [("一.doc", b"1"), ("二.doc", b"2")])
    return [str(z), "--dir", str(d / "dir")]


@case("--dir 指错", 1, "--dir 指的不是目录")
def _(d):
    z = d / "any.zip"
    mkzip(z, [("a.txt", b"x")])
    return [str(z), "--dir", str(d / "nope")]


@case("Mac 归档工具包·中文名乱码必须报", 2, "未置 UTF-8 标志位")
def _(d):
    z = d / "mac.zip"
    mkzip(z, [("材料/计划书.docx", b"x" * 20)])
    strip_utf8_flag(z)
    return [str(z)]


@case("裸 --json 可解析", 0, '"stripped_levels"')
def _(d):
    z = d / "j.zip"
    mkzip(z, [("a.txt", b"1")])
    mkdir_tree(d / "j", [("a.txt", b"1")])
    return [str(z), "--dir", str(d / "j"), "--json"]


@case("单包模式·结论不得声称四项", 0, "未对账")
def _(d):
    z = d / "solo.zip"
    mkzip(z, [("材料/a.docx", b"abc")])
    return [str(z)]


@case("带 --dir 才说四项", 0, "四项全过（编码/CRC/垃圾")
def _(d):
    z = d / "withdir.zip"
    mkzip(z, [("a.txt", b"1")])
    mkdir_tree(d / "withdir", [("a.txt", b"1")])
    return [str(z), "--dir", str(d / "withdir")]



@case("加密包·标志位 0x1 必须报", 2, "条目已加密")
def _(d):
    z = d / "enc.zip"
    mkzip(z, [("s.txt", b"secret")])
    mark_encrypted(z)
    return [str(z)]


@case("空包·0 文件 0 空目录必须拦", 2, "空包")
def _(d):
    z = d / "empty.zip"
    mkzip(z, [])
    return [str(z)]


def main() -> int:
    ap = argparse.ArgumentParser(description="check_zip.py 自测套件")
    ap.add_argument("-v", "--verbose", action="store_true", help="附原始输出")
    ap.add_argument("--keep", action="store_true", help="保留临时目录")
    args = ap.parse_args()

    if not CHECK.exists():
        print(f"[环境错] 找不到 {CHECK}", file=sys.stderr)
        return 2

    tmp = Path(tempfile.mkdtemp(prefix="chkzip-selftest-"))
    rows, failed = [], 0
    for idx, (name, want_code, want_sub, forbid_sub, fn) in enumerate(CASES, 1):
        d = tmp / f"c{idx:02d}"
        d.mkdir(parents=True, exist_ok=True)
        try:
            argv = fn(d)
            code, out = run(argv)
        except Exception as e:                                  # 用例自身异常按失败记
            code, out = -1, f"[用例异常] {type(e).__name__}: {e}"
        ok = (code == want_code)
        if ok and want_sub:
            ok = want_sub in out
        if ok and forbid_sub:
            ok = forbid_sub not in out
        if not ok:
            failed += 1
        rows.append((idx, name, want_code, code, "PASS" if ok else "FAIL"))
        if args.verbose or not ok:
            print(f"\n--- [{idx}] {name} 期望 {want_code} 实际 {code} ---")
            print(out.strip())

    w = max(len(r[1]) for r in rows)
    print()
    print(f"{'#':>3}  {'用例'.ljust(w)}  期望  实际  判定")
    for idx, name, want, got, verdict in rows:
        print(f"{idx:>3}  {name.ljust(w)}  {want:>4}  {got:>4}  {verdict}")
    print(f"\n合计 {len(rows)} 条，通过 {len(rows) - failed} 条，失败 {failed} 条")

    if args.keep:
        print(f"临时目录：{tmp}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
