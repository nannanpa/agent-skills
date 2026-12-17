#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_zip.py —— 上报压缩包四项机检（UTF-8 标志位 / CRC / 垃圾条目 / 与文件夹逐份 MD5）

定位一句话：给一个待上报的 zip，用一条命令判定它能不能交——而不是靠"我这边打得开"。

用法：
    python3 check_zip.py 包.zip
    python3 check_zip.py 包.zip --dir 对标文件夹        # 追加逐份 MD5 对账
    python3 check_zip.py 包.zip --dir 对标文件夹 --json # 机器可读

退出码（三态分区，失败不留半成品）：
    0  机检通过（有 --dir 含逐份对账；无 --dir 仅三项，不得说"四项"）
    1  环境或输入错（文件不存在、不是 zip、--dir 指的不是目录）
    2  有告警（编码/CRC/垃圾/少件/多件/内容不一致）

异常处理约定：
    - 打不开的 zip、解压中途报错，一律退 1，不装作"检查通过"；
    - 目录条目（以 / 结尾）不参与 MD5 对账，只统计空目录条目数（纸质件占位包就是只有空目录）；
    - 子项包体例（包内自带一层或多层与包同名的顶层目录）自动识别，按"重合度最高"定剥离层数；
    - 对账 key 一律完整相对路径，绝不退化成 basename（同名文件会互相覆盖并报假阳性）。

多场景示例：
    ① 刚打的包自检：      check_zip.py 示例-4-7.zip --dir 4-7
    ② 接手别人的旧包：    check_zip.py 旧包.zip            # 只看前三项，不出 MD5 结论
    ③ 纸质件占位包：      check_zip.py 纸质占位.zip            # 只有空目录条目 → 0 退出
"""

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

JUNK_DIRS = ("__MACOSX/",)
JUNK_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
JUNK_PREFIXES = ("._",)

MAX_STRIP = 3


def die(msg: str):
    """输入/环境错：中文报错 + 退 1，绝不退 0。"""
    print(f"[输入错] {msg}", file=sys.stderr)
    sys.exit(1)


def md5_of(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def norm(name: str) -> str:
    """统一成 / 分隔的相对路径，去掉前导 ./ """
    n = name.replace("\\", "/")
    while n.startswith("./"):
        n = n[2:]
    return n


def is_junk(name: str) -> bool:
    n = norm(name)
    if any(n.startswith(d) or f"/{d}" in n for d in JUNK_DIRS):
        return True
    base = n.rsplit("/", 1)[-1]
    if base in JUNK_NAMES:
        return True
    return any(base.startswith(p) for p in JUNK_PREFIXES)


def utf8_flag_problem(infos):
    """返回"名字含非 ASCII 却没置 0x800"的条目名。

    纯 ASCII 名不置位是规范默认（cp437），不算问题——这一条不区分，
    会把所有英文命名的包误报成"编码有问题"。
    """
    return [i.filename for i in infos
            if not (i.flag_bits & 0x800) and not i.filename.isascii()]


def scan_zip(zpath: Path):
    """返回 (files, emptydirs, issues, collide)

    files: 完整相对路径 -> md5（只含文件）
    emptydirs: 目录条目列表
    collide: 跨目录同名文件 {basename: [paths]}
    """
    issues, files, emptydirs = [], {}, []
    try:
        zf = zipfile.ZipFile(zpath)
    except zipfile.BadZipFile:
        die(f"不是有效的 zip：{zpath}")
    except PermissionError as e:
        die(f"没有读取权限：{zpath}（{e}）")
    except OSError as e:
        die(f"打不开 {zpath}：{e}")

    with zf:
        infos = zf.infolist()

        # ① UTF-8 标志位 0x800：Mac 归档工具把名字按本机码页写进包且不置该位 → 解压方乱码
        #    纯 ASCII 名不置位是正常的（规范默认按 cp437 解释），不算问题
        bad_flag = utf8_flag_problem(infos)
        if bad_flag:
            issues.append(
                f"非 ASCII 文件名未置 UTF-8 标志位（flag_bits & 0x800 == 0）{len(bad_flag)} 条，"
                f"示例：{bad_flag[:3]}；须用 Python zipfile 重打（非 ASCII 名会自动置位）"
            )

        # ② 加密条目先挡住：testzip() 内部读条目会直接抛 RuntimeError，不能让它跑到那一步
        enc = [i.filename for i in infos if i.flag_bits & 0x1]
        if enc:
            issues.append(f"条目已加密 {len(enc)} 条，无法校验 CRC/MD5：{enc[:3]}；须先解密再打包")
        bad_crc = zf.testzip() if not enc else None
        if bad_crc:
            issues.append(f"CRC 校验失败：{bad_crc}")

        # ③ 垃圾条目
        junk = [i.filename for i in infos if is_junk(i.filename)]
        if junk:
            issues.append(f"含垃圾条目 {len(junk)} 条，示例：{junk[:3]}")

        by_base = {}
        for i in infos:
            if i.flag_bits & 0x1:          # 加密条目已在上面记过，别重复报
                continue
            name = norm(i.filename)
            if name.endswith("/") or i.is_dir():
                emptydirs.append(name)
                continue
            try:
                data = zf.read(i)
            except RuntimeError as e:
                if "encrypt" in str(e).lower():
                    issues.append(f"条目已加密，无法校验：{name}；须先解密再打包")
                else:
                    issues.append(f"读取失败：{name}（{e}）")
                continue
            except zipfile.BadZipFile as e:
                issues.append(f"读取失败：{name}（{e}）")
                continue
            files[name] = md5_of(data)
            by_base.setdefault(name.rsplit("/", 1)[-1], []).append(name)

    collide = {b: v for b, v in by_base.items() if len(v) > 1}
    return files, emptydirs, issues, collide


def scan_dir(dpath: Path):
    files = {}
    for p in sorted(dpath.rglob("*")):
        rel = norm(str(p.relative_to(dpath)))
        if p.is_dir() or is_junk(rel):
            continue
        files[rel] = md5_of(p.read_bytes())
    return files


def strip_levels(files: dict):
    """按剥离 0/1/2/3 层顶层目录，逐层产出候选映射。"""
    out = []
    cur = dict(files)
    out.append((0, dict(cur)))
    for lv in range(1, MAX_STRIP + 1):
        tops = {k.split("/", 1)[0] for k in cur if "/" in k}
        if len(tops) != 1:
            break
        top = tops.pop()
        nxt = {}
        for k, v in cur.items():
            if k.startswith(top + "/"):
                k2 = k[len(top) + 1:]
                if k2:
                    nxt[k2] = v
            else:
                nxt[k] = v
        cur = nxt
        out.append((lv, dict(cur)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description="上报压缩包四项机检：UTF-8 标志位 / CRC / 垃圾条目 / 与文件夹逐份 MD5",
        epilog="退出码：0 全过｜1 环境或输入错｜2 有告警",
    )
    ap.add_argument("zip", help="待检 zip 路径")
    ap.add_argument("--dir", help="对标文件夹；给了才做逐份 MD5 对账")
    ap.add_argument("--no-strip-top", action="store_true",
                    help="不剥离包内顶层同名目录（默认按重合度自动识别子项包体例）")
    ap.add_argument("--json", action="store_true", help="输出 JSON，供复算")
    args = ap.parse_args()

    zpath = Path(args.zip).expanduser()
    if not zpath.exists():
        die(f"找不到文件：{zpath}")
    if not zpath.is_file():
        die(f"不是文件：{zpath}")

    files, emptydirs, issues, collide = scan_zip(zpath)
    notes = []
    result = {
        "zip": str(zpath),
        "bytes": zpath.stat().st_size,
        "files": len(files),
        "empty_dir_entries": len(emptydirs),
        "same_basename_groups": dict(list(collide.items())[:10]),
        "checked": ["utf8_flag", "crc", "junk"],
        "md5_matched": None,
        "stripped_levels": 0,
        "issues": issues,
    }

    if args.dir:
        dpath = Path(args.dir).expanduser()
        if not dpath.is_dir():
            die(f"--dir 指的不是目录：{dpath}")
        dex = scan_dir(dpath)
        result["checked"].append("md5_vs_dir")

        cands = strip_levels(files) if not args.no_strip_top else [(0, files)]
        best_lv, best = max(cands, key=lambda t: (len(set(t[1]) & set(dex)), -t[0]))
        if best_lv:
            notes.append(f"包内自带 {best_lv} 层顶层目录，已剥离后与文件夹比对（子项包体例）")
        result["stripped_levels"] = best_lv

        only_zip = sorted(set(best) - set(dex))
        only_dir = sorted(set(dex) - set(best))
        shared = set(best) & set(dex)
        diff = [k for k in shared if best[k] != dex[k]]

        if only_zip:
            issues.append(f"包内多出 {len(only_zip)} 份：{only_zip[:5]}")
        if only_dir:
            issues.append(f"文件夹多出 {len(only_dir)} 份：{only_dir[:5]}")
        if diff:
            issues.append(f"内容不一致 {len(diff)} 份：{diff[:5]}")
        result["md5_matched"] = f"{len(shared) - len(diff)}/{len(dex)}"

        # key 碰撞自查：条数相等只证明没覆盖，还要能报出差异（反查靠 --selftest 另做）
        if collide:
            notes.append(
                f"有 {len(collide)} 组跨目录同名文件——对账 key 必须用完整相对路径，"
                f"用 basename 会互相覆盖并报假阳性"
            )

    if result["files"] == 0 and result["empty_dir_entries"] == 0 and not issues:
        issues.append("空包：0 文件 0 空目录条目，等于没验；纸质占位应为 0 文件 + 1 条空目录条目")

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"包：{zpath.name}（{result['bytes']:,} 字节，文件 {result['files']} 份，"
              f"空目录条目 {result['empty_dir_entries']} 条）")
        for n in notes:
            print(f"提示：{n}")
        if result["md5_matched"]:
            print(f"对账：{result['md5_matched']} 份 MD5 一致")
        if issues:
            print(f"\n[告警] {len(issues)} 项：")
            for k, s in enumerate(issues, 1):
                print(f"  {k}. {s}")
        else:
            if "md5_vs_dir" in result["checked"]:
                print("结论：四项全过（编码/CRC/垃圾 + 逐份对账）")
            else:
                print("结论：机检三项全过（未对账——本次未提供参照物，不能据此说内容一致）")

    return 2 if issues else 0


if __name__ == "__main__":
    # 非常规异常兜底：不支持的压缩方式/坏目录等不能把 traceback 甩给使用者。
    # 已知分支（文件不存在/权限/坏 zip/加密）上面已各自 die()，这里只接"没想到"的。
    try:
        sys.exit(main())
    except (NotImplementedError, RuntimeError, OSError, ValueError) as e:
        print(f"[E-UNEXPECTED] 机检遇到未预期的输入，未出结论：{type(e).__name__}: {e}")
        print("  这不是'包没问题'，是本次没检完——别据此交付。")
        print("  处置：换原始包重打（Python zipfile），或把该包与提示报给维护者；")
        print("  不要在解压端改设置绕过。复现可加 --json 看读到哪一步。")
        sys.exit(1)
