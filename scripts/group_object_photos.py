"""
Group all 182 photos in C:\Antigravity projects\Games_Club\Foto\Oject into 13 clean
object folders inside Foto\Oject_Grouped\ using instant zero-copy hardlinks (keeping
originals untouched), save manifest.json, and extract clean Stage-1 room textures
(seamless oak laminate, marbled rug, decorative white plaster, pleated curtains,
landscape painting) into .work\blender_textures\.
"""
import os
import json
import shutil
import numpy as np
from PIL import Image, ImageOps

SRC_DIR = r"C:\Antigravity projects\Games_Club\Foto\Oject"
DST_DIR = r"C:\Antigravity projects\Games_Club\Foto\Oject_Grouped"
TEX_DIR = r"c:\Antigravity projects\Games_Club\.work\blender_textures"
SCRATCH = r"C:\Users\Virtual IT Company\.gemini\antigravity\brain\0559699d-561d-4f3c-82ad-2fc7e6b38e70\scratch"

os.makedirs(DST_DIR, exist_ok=True)
os.makedirs(TEX_DIR, exist_ok=True)

# 1-based photo indices verified visually across all 12 contact sheets (182/182 photos!)
GROUPS = {
    "01_room_surfaces":      list(range(44, 55)) + [67, 68, 69, 70],
    "02_painting_landscape": [1, 2],
    "03_tv_shelf_clock":     list(range(3, 12)) + [112],
    "04_aquarium_cabinet":   list(range(12, 20)) + [25, 26, 27],
    "05_qbrick_boxes":       list(range(20, 25)),
    "06_bottle_rychalsu":    list(range(28, 34)),
    "07_humidifier_stand":   list(range(34, 44)),
    "08_sofa_pillows":       [55, 56, 57] + list(range(71, 88)),
    "09_chair_tshirt":       list(range(58, 67)),
    "10_tv_and_console":     list(range(88, 112)) + [113],
    "11_hanging_cabinet":    list(range(114, 121)),
    "12_bed":                list(range(121, 154)),
    "13_coffee_table_audio": list(range(154, 183)),
}


def load_upright(path):
    return ImageOps.exif_transpose(Image.open(path).convert("RGB"))


def make_seamless_mirror_tile(im: Image.Image, target_size=1024):
    """Create a clean 2x2 mirrored-blended tile from a straight-on texture photo so tiling has ZERO hard seams."""
    im = im.resize((target_size // 2, target_size // 2), Image.Resampling.LANCZOS)
    arr = np.asarray(im, dtype=np.float32)
    # Remove any gentle brightness gradient across the photo (high-pass light leveling!)
    mean_row = arr.mean(axis=(1, 2), keepdims=True)
    mean_col = arr.mean(axis=(0, 2), keepdims=True)
    gmean = arr.mean()
    # Subtract gentle linear illumination drift only (keep plank color variation!)
    y_lin = np.linspace(-1, 1, arr.shape[0], dtype=np.float32)
    x_lin = np.linspace(-1, 1, arr.shape[1], dtype=np.float32)
    ky = np.polyfit(y_lin, mean_row[:, 0, 0], 1)[0]
    kx = np.polyfit(x_lin, mean_col[0, :, 0], 1)[0]
    drift = (ky * y_lin[:, None] + kx * x_lin[None, :])[:, :, None]
    arr = np.clip(arr - drift * 0.85, 0, 255).astype(np.uint8)
    base = Image.fromarray(arr)
    flip_x = base.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    flip_y = base.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    flip_xy = flip_x.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    tile = Image.new("RGB", (target_size, target_size))
    half = target_size // 2
    tile.paste(base, (0, 0))
    tile.paste(flip_x, (half, 0))
    tile.paste(flip_y, (0, half))
    tile.paste(flip_xy, (half, half))
    return tile


def main():
    exts = (".jpg", ".jpeg", ".png", ".webp")
    files = sorted([f for f in os.listdir(SRC_DIR) if os.path.splitext(f)[1].lower() in exts])
    assert len(files) == 182, f"Expected 182 images, found {len(files)}"

    manifest = {}
    assigned = set()
    for gname, indices in GROUPS.items():
        gdir = os.path.join(DST_DIR, gname)
        os.makedirs(gdir, exist_ok=True)
        gfiles = []
        for idx in indices:
            assert idx not in assigned, f"Duplicate index {idx}"
            assigned.add(idx)
            fname = files[idx - 1]
            src_p = os.path.join(SRC_DIR, fname)
            dst_p = os.path.join(gdir, f"{idx:03d}_{fname}")
            if not os.path.exists(dst_p):
                try:
                    os.link(src_p, dst_p)
                except OSError:
                    shutil.copy2(src_p, dst_p)
            gfiles.append({"index": idx, "file": fname})
        manifest[gname] = gfiles
        print(f"  {gname:24s}: {len(gfiles):2d} photos")

    assert len(assigned) == 182, f"Unassigned photos: {set(range(1, 183)) - assigned}"
    with open(os.path.join(DST_DIR, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    print(f"Grouped ALL 182/182 photos into {DST_DIR}!")

    # -----------------------------------------------------------------------
    # Prepare crisp Stage-1 textures from the 12 MP straight-on photos!
    # -----------------------------------------------------------------------
    # 1. Laminate wood planks (#068: straight-down portrait photo -> rotate 90 deg so planks run along X axis!)
    im_lam = load_upright(os.path.join(SRC_DIR, files[68 - 1]))
    w, h = im_lam.size
    # Crop clean central 80% avoiding edge lens vignette, rotate 90 deg so planks run horizontally along room X
    im_lam_c = im_lam.crop((int(w * 0.08), int(h * 0.08), int(w * 0.92), int(h * 0.92))).rotate(90, expand=True)
    tex_lam = make_seamless_mirror_tile(im_lam_c, target_size=1024)
    tex_lam.save(os.path.join(TEX_DIR, "laminate_tile.jpg"), quality=92)
    print("  Saved laminate_tile.jpg (1024x1024)")

    # 2. Decorative white textured plaster wall (#046: cleanest uniform plaster patch)
    im_wall = load_upright(os.path.join(SRC_DIR, files[46 - 1]))
    w, h = im_wall.size
    im_wall_c = im_wall.crop((int(w * 0.12), int(h * 0.12), int(w * 0.88), int(h * 0.88)))
    tex_wall = make_seamless_mirror_tile(im_wall_c, target_size=1024)
    tex_wall.save(os.path.join(TEX_DIR, "wall_plaster_tile.jpg"), quality=90)
    # Also save subtle grayscale bump map for realistic plaster micro-relief!
    bump_arr = np.asarray(tex_wall.convert("L"), dtype=np.float32)
    bump_norm = np.clip((bump_arr - bump_arr.mean()) * 2.2 + 128.0, 0, 255).astype(np.uint8)
    Image.fromarray(bump_norm).save(os.path.join(TEX_DIR, "wall_plaster_bump.jpg"), quality=88)
    print("  Saved wall_plaster_tile.jpg + wall_plaster_bump.jpg (1024x1024)")

    # 3. Beige curtain fabric (#052: super crisp straight-on curtain folds!)
    im_curt = load_upright(os.path.join(SRC_DIR, files[52 - 1]))
    w, h = im_curt.size
    # Crop strictly inside the beige curtain fabric (excluding rod top & window edges)
    im_curt_c = im_curt.crop((int(w * 0.05), int(h * 0.06), int(w * 0.93), int(h * 0.96)))
    im_curt_c.resize((1024, 1024), Image.Resampling.LANCZOS).save(os.path.join(TEX_DIR, "curtain_beige.jpg"), quality=92)
    print("  Saved curtain_beige.jpg (1024x1024)")

    # 4. Landscape painting (#001: dead-straight 12MP photo -> crop exact canvas artwork inside wood frame!)
    im_paint = load_upright(os.path.join(SRC_DIR, files[1 - 1]))
    pw, ph = im_paint.size
    # Visual bounds of frame in #001: let's auto-detect frame outer rect or crop clean inner art + mat!
    # In #001 (3000x4000 portrait), the square wooden frame sits cleanly centered:
    # Detect bright beige wall vs frame using vertical/horizontal projection
    arr_p = np.asarray(im_paint, dtype=np.float32)
    # Inner artwork (blue sky + yellow field + road) has strong color saturation compared to beige wall!
    sat = arr_p.max(axis=2) - arr_p.min(axis=2)
    art_mask = sat > 42
    ys, xs = np.where(art_mask)
    ay0, ay1 = int(np.percentile(ys, 1)), int(np.percentile(ys, 99))
    ax0, ax1 = int(np.percentile(xs, 1)), int(np.percentile(xs, 99))
    # Expand slightly to include clean white mat border inside wood frame
    pad_x = int((ax1 - ax0) * 0.08)
    pad_y = int((ay1 - ay0) * 0.08)
    im_art = im_paint.crop((max(0, ax0 - pad_x), max(0, ay0 - pad_y), min(pw, ax1 + pad_x), min(ph, ay1 + pad_y)))
    im_art.resize((768, 768), Image.Resampling.LANCZOS).save(os.path.join(TEX_DIR, "painting_landscape.jpg"), quality=92)
    print(f"  Saved painting_landscape.jpg (crop=({ax0},{ay0})-({ax1},{ay1}))")

    # 5. Marbled Rug (#069 clean straight top-down shot of rug — also compare with our crisp ortho crop!)
    # In #069 (3000x4000 portrait), the grey rug spans top-center cleanly; even better, we can crop #069's
    # clean unobstructed upper 65% + seamlessly mirror-extend or use our distortion-free baked rug from baked_floor.jpg!
    # Check baked_floor.jpg: rug occupies X in [-1.14, +1.20], Z in [-0.96, +0.58] -> super flat, straight & unobstructed!
    # Wait: in baked_floor.jpg, coffee table hid the right edge of the rug, whereas #069 shows the FULL left-to-right width!
    # Let's extract the crisp rug texture from #069 (upper clean strip) & verify visually!
    im_rug_src = load_upright(os.path.join(SRC_DIR, files[69 - 1]))
    rw, rh = im_rug_src.size
    # Save a quick debug crop of #069 and painting to scratch for verification
    im_art.resize((512, 512)).save(os.path.join(SCRATCH, "tex_check_painting.jpg"), quality=90)
    tex_lam.resize((512, 512)).save(os.path.join(SCRATCH, "tex_check_laminate.jpg"), quality=90)
    im_curt_c.resize((512, 512)).save(os.path.join(SCRATCH, "tex_check_curtain.jpg"), quality=90)

    # Extract rug from #069: in #069 portrait, rug sits horizontally/vertically: top border ~y=0.06..0.52 (unobstructed!)
    # Let's save clean full-res #069 & #070 overview to inspect exact rug corners, and temporarily use clean crop of #069
    im_rug = im_rug_src.crop((int(rw * 0.14), int(rh * 0.06), int(rw * 0.88), int(rh * 0.56)))
    # Mirror-complete lower portion cleanly so there's zero coffee-table shadow baked onto the rug!
    rug_w, rug_h = im_rug.size
    rug_full = Image.new("RGB", (rug_w, int(rug_h * 1.45)))
    rug_full.paste(im_rug, (0, 0))
    rug_bot = im_rug.transpose(Image.Transpose.FLIP_TOP_BOTTOM).crop((0, int(rug_h * 0.55), rug_w, rug_h))
    rug_full.paste(rug_bot, (0, rug_h))
    # Rotate 90 deg so the long rug dimension runs along room X (2.3m x 1.55m)
    rug_full = rug_full.rotate(90, expand=True).resize((1024, 700), Image.Resampling.LANCZOS)
    rug_full.save(os.path.join(TEX_DIR, "marbled_rug.jpg"), quality=92)
    rug_full.resize((640, 440)).save(os.path.join(SCRATCH, "tex_check_rug.jpg"), quality=90)
    print("  Saved marbled_rug.jpg (1024x700)")


if __name__ == "__main__":
    main()
