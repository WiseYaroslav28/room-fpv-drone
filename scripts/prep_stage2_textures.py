"""
Perspective-rectify crisp Stage-2 textures from 12MP S23 photos in:
  - Foto/Oject_Grouped/04_aquarium_cabinet
  - Foto/Oject_Grouped/05_qbrick_boxes

Outputs into .work/blender_textures/ + saves a combined visual QA sheet in scratch/tex_check_stage2.jpg.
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


def level_lighting(im: Image.Image, strength=0.75):
    arr = np.asarray(im, dtype=np.float32)
    h, w, _ = arr.shape
    y_lin = np.linspace(-1, 1, h, dtype=np.float32)
    x_lin = np.linspace(-1, 1, w, dtype=np.float32)
    ky = np.polyfit(y_lin, arr.mean(axis=(1, 2)), 1)[0]
    kx = np.polyfit(x_lin, arr.mean(axis=(0, 2)), 1)[0]
    drift = (ky * y_lin[:, None] + kx * x_lin[None, :])[:, :, None]
    return Image.fromarray(np.clip(arr - drift * strength, 0, 255).astype(np.uint8))


def main():
    aq_dir = os.path.join(GRP_DIR, "04_aquarium_cabinet")
    qb_dir = os.path.join(GRP_DIR, "05_qbrick_boxes")

    checks = []

    # 1. Aquarium Front Glass (#013) — lush planted tank, driftwood, filter, gravel
    im13 = load_upright(os.path.join(aq_dir, "013_20261128_014748.jpg"))
    aq_front = warp_quad(im13, [(0.078, 0.222), (0.812, 0.240), (0.788, 0.858), (0.108, 0.855)], 768, 512)
    aq_front.save(os.path.join(TEX_DIR, "aquarium_front.jpg"), quality=92)
    checks.append(("aquarium_front", aq_front))

    # 2. Aquarium Left Glass (#012) — thermometer strip on North edge + dense plants
    im12 = load_upright(os.path.join(aq_dir, "012_20261128_014739.jpg"))
    aq_left = warp_quad(im12, [(0.172, 0.262), (0.692, 0.282), (0.605, 0.805), (0.198, 0.782)], 512, 512)
    aq_left.save(os.path.join(TEX_DIR, "aquarium_left.jpg"), quality=92)
    checks.append(("aquarium_left", aq_left))

    # 3. Aquarium Right Glass (#014) — filter + driftwood + plants
    im14 = load_upright(os.path.join(aq_dir, "014_20261128_014756.jpg"))
    aq_right = warp_quad(im14, [(0.165, 0.205), (0.492, 0.252), (0.476, 0.614), (0.168, 0.808)], 512, 512)
    aq_right.save(os.path.join(TEX_DIR, "aquarium_right.jpg"), quality=92)
    checks.append(("aquarium_right", aq_right))

    # 4. Rustic Weathered Oak Cabinet Wood (#026 clean side panel)
    im26 = load_upright(os.path.join(aq_dir, "026_20261128_014902.jpg"))
    cab_wood = warp_quad(im26, [(0.112, 0.168), (0.572, 0.168), (0.560, 0.880), (0.172, 0.880)], 512, 1024)
    cab_wood = level_lighting(cab_wood, strength=0.70)
    cab_wood.save(os.path.join(TEX_DIR, "cabinet_wood.jpg"), quality=92)
    checks.append(("cabinet_wood", cab_wood))

    # 5. Cabinet Front Door (#016) — exact rustic wood grain + door face
    im16 = load_upright(os.path.join(aq_dir, "016_20261128_014819.jpg"))
    cab_door = warp_quad(im16, [(0.158, 0.342), (0.764, 0.354), (0.712, 0.942), (0.212, 0.928)], 512, 512)
    cab_door = level_lighting(cab_door, strength=0.55)
    cab_door.save(os.path.join(TEX_DIR, "cabinet_door.jpg"), quality=92)
    checks.append(("cabinet_door", cab_door))

    # 6. Cream Geometric Woven Storage Basket (#018 — strictly rim-to-bottom lattice, zero interior peek!)
    im18 = load_upright(os.path.join(aq_dir, "018_20261128_014826.jpg"))
    basket = warp_quad(im18, [(0.598, 0.706), (0.938, 0.722), (0.916, 0.918), (0.614, 0.890)], 512, 256)
    basket.save(os.path.join(TEX_DIR, "basket_weave.jpg"), quality=90)
    checks.append(("basket_weave", basket))

    # 7. Qbrick Front Upper 4 Organizers (#024) + Lower 2 Heavy Boxes (#024 — strictly zero floor/wall!)
    im24 = load_upright(os.path.join(qb_dir, "024_20261128_014850.jpg"))
    qb_up = warp_quad(im24, [(0.194, 0.098), (0.734, 0.112), (0.694, 0.478), (0.206, 0.474)], 512, 512)
    qb_up.save(os.path.join(TEX_DIR, "qbrick_front_upper.jpg"), quality=92)
    checks.append(("qbrick_front_upper", qb_up))

    qb_lo = warp_quad(im24, [(0.214, 0.486), (0.684, 0.494), (0.640, 0.858), (0.228, 0.856)], 512, 512)
    qb_lo.save(os.path.join(TEX_DIR, "qbrick_front_lower.jpg"), quality=92)
    checks.append(("qbrick_front_lower", qb_lo))

    # 8. Qbrick Top Red Organizer Lid (#021)
    im21 = load_upright(os.path.join(qb_dir, "021_20261128_014840.jpg"))
    qb_top = warp_quad(im21, [(0.178, 0.198), (0.838, 0.218), (0.902, 0.712), (0.118, 0.742)], 768, 512)
    qb_top.save(os.path.join(TEX_DIR, "qbrick_top.jpg"), quality=92)
    checks.append(("qbrick_top", qb_top))

    # Save visual QA sheet for instant inspection
    cw, ch = 360, 320
    sheet = Image.new("RGB", (cw * 3, ch * 3), (24, 24, 28))
    sd = ImageDraw.Draw(sheet)
    for idx, (name, img) in enumerate(checks):
        thumb = img.copy()
        thumb.thumbnail((cw - 16, ch - 32))
        col, row = idx % 3, idx // 3
        ox = col * cw + (cw - thumb.size[0]) // 2
        oy = row * ch + 24 + (ch - 24 - thumb.size[1]) // 2
        sheet.paste(thumb, (ox, oy))
        sd.text((col * cw + 8, row * ch + 5), name, fill=(255, 230, 140))
    out_qa = os.path.join(SCRATCH, "tex_check_stage2.jpg")
    sheet.save(out_qa, quality=92)
    print(f"Saved {len(checks)} Stage-2 textures + QA sheet: {out_qa}")


if __name__ == "__main__":
    main()
