"""
Perspective-rectify crisp Stage-3 textures from 12MP S23 photos in:
  - Foto/Oject_Grouped/10_tv_and_console
  - Foto/Oject_Grouped/03_tv_shelf_clock
  - Foto/Oject_Grouped/11_hanging_cabinet

Outputs into .work/blender_textures/ + combined visual QA sheet scratch/tex_check_stage3.jpg.
"""
import os
import numpy as np
from PIL import Image, ImageOps, ImageDraw

GRP_DIR = r"C:\Antigravity projects\Games_Club\Foto\Oject_Grouped"
TEX_DIR = r"c:\Antigravity projects\Games_Club\.work\blender_textures"
SCRATCH = r"C:\Users\Virtual IT Company\.gemini\antigravity\brain\0559699d-561d-4f3c-82ad-2fc7e6b38e70\scratch"
os.makedirs(TEX_DIR, exist_ok=True)


def load_upright(path):
    return ImageOps.exif_transpose(Image.open(path).convert("RGB"))


def find_perspective_coeffs(dst_pts, src_pts):
    matrix = []
    for (dx, dy), (sx, sy) in zip(dst_pts, src_pts):
        matrix.append([dx, dy, 1, 0, 0, 0, -sx * dx, -sx * dy])
        matrix.append([0, 0, 0, dx, dy, 1, -sy * dx, -sy * dy])
    A = np.array(matrix, dtype=np.float64)
    B = np.array([c for pt in src_pts for c in pt], dtype=np.float64)
    return tuple(np.linalg.solve(A, B).tolist())


def warp_quad(im: Image.Image, src_quad_norm, out_w, out_h):
    w, h = im.size
    src = [(x * w, y * h) for (x, y) in src_quad_norm]
    dst = [(0, 0), (out_w, 0), (out_w, out_h), (0, out_h)]
    coeffs = find_perspective_coeffs(dst, src)
    return im.transform((out_w, out_h), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)


def level_lighting(im: Image.Image, strength=0.65):
    arr = np.asarray(im, dtype=np.float32)
    h, w, _ = arr.shape
    y_lin = np.linspace(-1, 1, h, dtype=np.float32)
    x_lin = np.linspace(-1, 1, w, dtype=np.float32)
    ky = np.polyfit(y_lin, arr.mean(axis=(1, 2)), 1)[0]
    kx = np.polyfit(x_lin, arr.mean(axis=(0, 2)), 1)[0]
    drift = (ky * y_lin[:, None] + kx * x_lin[None, :])[:, :, None]
    return Image.fromarray(np.clip(arr - drift * strength, 0, 255).astype(np.uint8))


def main():
    tv_dir = os.path.join(GRP_DIR, "10_tv_and_console")
    sh_dir = os.path.join(GRP_DIR, "03_tv_shelf_clock")
    hc_dir = os.path.join(GRP_DIR, "11_hanging_cabinet")

    checks = []

    # 1. 65" Hisense Smart TV Live Screen (#109 — turned ON showing real Smart TV UI!)
    im109 = load_upright(os.path.join(tv_dir, "109_20261128_015535.jpg"))
    tv_scr = warp_quad(im109, [(0.197, 0.302), (0.862, 0.296), (0.831, 0.766), (0.219, 0.778)], 1280, 720)
    tv_scr.save(os.path.join(TEX_DIR, "tv_screen_hisense.jpg"), quality=92)
    checks.append(("tv_screen_hisense", tv_scr))

    # 2. Dollar Bill Frame ($100/$10/$1) strictly inside frame (#003)
    im03 = load_upright(os.path.join(sh_dir, "003_20261128_014646.jpg"))
    dollars = warp_quad(im03, [(0.335, 0.278), (0.678, 0.278), (0.672, 0.640), (0.320, 0.635)], 512, 640)
    dollars.save(os.path.join(TEX_DIR, "shelf_dollars.jpg"), quality=92)
    checks.append(("shelf_dollars", dollars))

    # 3. Round White Marble Wall Clock Dial (#007)
    im07 = load_upright(os.path.join(sh_dir, "007_20261128_014704.jpg"))
    clock = warp_quad(im07, [(0.185, 0.180), (0.675, 0.180), (0.675, 0.578), (0.185, 0.578)], 512, 512)
    clock.save(os.path.join(TEX_DIR, "wall_clock_dial.jpg"), quality=92)
    checks.append(("wall_clock_dial", clock))

    # 4. Floral Painting strictly inside light-oak frame (#009)
    im09 = load_upright(os.path.join(sh_dir, "009_20261128_014711.jpg"))
    floral = warp_quad(im09, [(0.212, 0.285), (0.582, 0.224), (0.535, 0.685), (0.134, 0.618)], 512, 512)
    floral.save(os.path.join(TEX_DIR, "shelf_floral.jpg"), quality=92)
    checks.append(("shelf_floral", floral))

    # 5. Rustic Oak TV Console Left Door (#099)
    im99 = load_upright(os.path.join(tv_dir, "099_20261128_015504.jpg"))
    tv_door = warp_quad(im99, [(0.008, 0.375), (0.852, 0.342), (0.804, 0.640), (0.008, 0.690)], 768, 384)
    tv_door = level_lighting(tv_door, strength=0.60)
    tv_door.save(os.path.join(TEX_DIR, "tv_console_door.jpg"), quality=92)
    checks.append(("tv_console_door", tv_door))

    # 6. Green & Gold Patterned Gift Box inside narrow TV cubby (#101)
    im101 = load_upright(os.path.join(tv_dir, "101_20261128_015509.jpg"))
    gbox = warp_quad(im101, [(0.280, 0.315), (0.386, 0.315), (0.396, 0.578), (0.298, 0.578)], 256, 512)
    gbox.save(os.path.join(TEX_DIR, "tv_cubby_giftbox.jpg"), quality=90)
    checks.append(("tv_cubby_giftbox", gbox))

    # 7. Hanging Cabinet Upper Door (#117)
    im117 = load_upright(os.path.join(hc_dir, "117_20261128_015619.jpg"))
    hdoor = warp_quad(im117, [(0.282, 0.186), (0.674, 0.176), (0.668, 0.638), (0.278, 0.634)], 512, 512)
    hdoor = level_lighting(hdoor, strength=0.55)
    hdoor.save(os.path.join(TEX_DIR, "hcab_door.jpg"), quality=92)
    checks.append(("hcab_door", hdoor))

    # 8. Icons Strip inside Hanging Cabinet Niche (#114)
    im114 = load_upright(os.path.join(hc_dir, "114_20261128_015610.jpg"))
    icons = warp_quad(im114, [(0.242, 0.542), (0.512, 0.538), (0.512, 0.612), (0.242, 0.618)], 512, 160)
    icons.save(os.path.join(TEX_DIR, "hcab_icons.jpg"), quality=90)
    checks.append(("hcab_icons", icons))

    # Save visual QA sheet
    cw, ch = 380, 290
    sheet = Image.new("RGB", (cw * 4, ch * 2), (24, 24, 28))
    sd = ImageDraw.Draw(sheet)
    for idx, (name, img) in enumerate(checks):
        thumb = img.copy()
        thumb.thumbnail((cw - 16, ch - 32))
        col, row = idx % 4, idx // 4
        ox = col * cw + (cw - thumb.size[0]) // 2
        oy = row * ch + 24 + (ch - 24 - thumb.size[1]) // 2
        sheet.paste(thumb, (ox, oy))
        sd.text((col * cw + 8, row * ch + 5), name, fill=(255, 230, 140))
    out_qa = os.path.join(SCRATCH, "tex_check_stage3.jpg")
    sheet.save(out_qa, quality=92)
    print(f"Saved {len(checks)} Stage-3 textures + QA sheet: {out_qa}")


if __name__ == "__main__":
    main()
