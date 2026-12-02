#!/usr/bin/env python3
"""make_comp.py — 把若干 PNG/JPEG 拼成 Compositor .comp 多图层工程包。

用法:
    make_comp.py -o 输出.comp 底图.png [上层1.png 上层2.png ...]
        [--blend "Soft Light" ...] [--opacity 0.8 ...] [--name "图层名" ...]
        [--open]

规则:
  - 第 1 张图决定画布尺寸，作为最底层图层；后续每张图为一个图层，自底向上堆叠。
  - --blend/--opacity/--name 按出现顺序依次分配给第 2、3、… 张图（底图不吃这些参数）。
  - 上层图默认按原尺寸放在画布左上角；图比画布大时等比缩小到贴合画布。
  - 所有图层像素转存为 PNG（保留 alpha），manifest 为官方 v11 格式。
"""
import argparse, json, sys, uuid, subprocess
from pathlib import Path

VENV_PIL = True
try:
    from PIL import Image
except ImportError:
    VENV_PIL = False

def uid() -> str:
    """大写 UUID 字符串。

    官方 ProjectStore.swift 校验 `layer.imageFile == "\\(layer.id.uuidString).png"`，
    Swift 的 uuidString 输出大写十六进制且比较区分大小写——小写 UUID 会被判
    "not a valid Compositor project" 整包拒载。必须全大写。
    """
    return str(uuid.uuid4()).upper()


FORMAT = "com.compositor.project"
VERSION = 11
BLEND_MODES = {
    "Normal", "Darken", "Multiply", "Color Burn", "Linear Burn",
    "Lighten", "Screen", "Color Dodge", "Linear Dodge (Add)",
    "Overlay", "Soft Light", "Hard Light", "Vivid Light", "Linear Light",
    "Pin Light", "Hard Mix", "Difference", "Exclusion", "Subtract", "Divide",
    "Hue", "Saturation", "Color", "Luminosity",
}


def to_png(src: Path, dst: Path) -> tuple[int, int]:
    """任何 Pillow 可读格式 → PNG（保留 alpha），返回像素尺寸。"""
    im = Image.open(src)
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA" if "A" in im.getbands() or im.mode in ("P", "LA") else "RGB")
    im.save(dst, "PNG")
    return im.size


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+", help="底图 + 上层图（自底向上）")
    ap.add_argument("-o", "--out", required=True, help="输出 .comp 路径")
    ap.add_argument("--blend", action="append", default=[], help="混合模式（对应上层，按序）")
    ap.add_argument("--opacity", action="append", type=float, default=[], help="不透明度 0-1（对应上层，按序）")
    ap.add_argument("--name", action="append", default=[], help="图层名（对应上层，按序）")
    ap.add_argument("--open", action="store_true", help="拼装后用 Compositor 打开")
    args = ap.parse_args()

    if not VENV_PIL:
        print("错误：需要 Pillow（用 envs/default venv 的 python 运行）", file=sys.stderr)
        return 2

    for b in args.blend:
        if b not in BLEND_MODES:
            print(f"错误：未知混合模式 {b!r}；合法值见 references/format-notes.md", file=sys.stderr)
            return 2
    for o in args.opacity:
        if not (0 <= o <= 1):
            print(f"错误：opacity {o} 超出 0–1", file=sys.stderr)
            return 2

    srcs = [Path(p).expanduser() for p in args.images]
    for p in srcs:
        if not p.is_file():
            print(f"错误：找不到图片 {p}", file=sys.stderr)
            return 2

    out = Path(args.out).expanduser()
    if out.suffix != ".comp":
        out = out.with_suffix(".comp")
    out.parent.mkdir(parents=True, exist_ok=True)
    pkg_images = out / "images"

    doc_id = uid()
    layers = []
    canvas_w = canvas_h = None

    for i, src in enumerate(srcs):
        lid = uid()
        fname = f"{lid}.png"
        pkg_images.mkdir(parents=True, exist_ok=True)
        w, h = to_png(src, pkg_images / fname)
        if i == 0:
            canvas_w, canvas_h = w, h
            origin = (0, 0)
            layer_size = (w, h)
        else:
            # 比画布大 → 等比缩小到正好贴合；否则按原尺寸放在左上角
            if w > canvas_w or h > canvas_h:
                s = min(canvas_w / w, canvas_h / h)
                layer_size = (round(w * s), round(h * s))
            else:
                layer_size = (w, h)
            origin = (0, 0)
        rec = {
            "id": str(lid),
            "name": args.name[i - 1] if i >= 1 and i <= len(args.name) else (src.stem if i == 0 else f"图层 {i}"),
            "isVisible": True,
            "transform": {"origin": [float(origin[0]), float(origin[1])],
                          "size": [float(layer_size[0]), float(layer_size[1])],
                          "rotation": 0.0, "flipX": False, "flipY": False, "sampling": "High quality"},
            "imageFile": fname,
        }
        if i >= 1:
            j = i - 1
            if j < len(args.blend) and args.blend[j] != "Normal":
                rec["blendMode"] = args.blend[j]
            if j < len(args.opacity) and args.opacity[j] < 1:
                rec["opacity"] = args.opacity[j]
        layers.append(rec)

    manifest = {
        "format": FORMAT,
        "version": VERSION,
        "colorSpace": "sRGB",
        "documentID": str(doc_id),
        "width": canvas_w,
        "height": canvas_h,
        "activeLayerID": layers[-1]["id"],
        "layers": layers,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    n = len(layers)
    print(f"OK 已生成 {out}（{n} 个图层，画布 {canvas_w}×{canvas_h}）")
    for rec in layers:
        extra = []
        if "blendMode" in rec: extra.append(rec["blendMode"])
        if "opacity" in rec: extra.append(f"opacity={rec['opacity']}")
        print(f"  - {rec['name']}" + ("（" + "，".join(extra) + "）" if extra else ""))
    if args.open:
        try:
            subprocess.run(["open", "-a", "Compositor", str(out)], check=True,
                           capture_output=True, text=True)
        except FileNotFoundError:
            print("错误：找不到 `open` 命令（本功能仅 macOS 可用）", file=sys.stderr)
            return 2
        except subprocess.CalledProcessError as e:
            msg = (e.stderr or "").strip() or "应用未安装或路径不对"
            print(f"错误：工程包已生成，但 Compositor 打开失败（{msg}）。"
                  f"可手动执行：open -a Compositor '{out}'", file=sys.stderr)
            return 2
        print("已在 Compositor 中打开")
    return 0


if __name__ == "__main__":
    sys.exit(main())
