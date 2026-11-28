"""
Perspective-rectify all crisp Stage 4, 5, and 6 textures from 12MP S23 photos:
  Stage 4 (Center Living):  table_wood, sven_sub_front, sven_sat_front, captain_america_mat, rychalsu_label,
                            notepad_top, allianz_book
  Stage 5 (Seating & SE):   sofa_floral, sofa_beige_throw, sofa_tissue_box, sofa_book_cover, sofa_blue_plaid,
                            corner_pillow, flashlight_box, chair_tshirt
  Stage 6 (West Bed):       bed_leopard, bed_spread, bed_pillow_stripe

Saves textures to .work/blender_textures/ + 2 visual QA sheets to scratch/.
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


def make_seamless_tile(im: Image.Image, out_size=512):
    im_s = im.resize((out_size, out_size), Image.Resampling.LANCZOS)
    arr = np.asarray(im_s, dtype=np.float32)
    H, W, _ = arr.shape
    rolled = np.roll(np.roll(arr, W // 2, axis=1), H // 2, axis=0)
    wy = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(H, dtype=np.float32) / H))[:, None]
    wx = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(W, dtype=np.float32) / W))[None, :]
    wm = np.clip(wx * wy * 1.4, 0.0, 1.0)[:, :, None]
    return Image.fromarray(np.clip(arr * wm + rolled * (1.0 - wm), 0, 255).astype(np.uint8))


def save_qa_sheet(items, filename, cols=4, rows=2):
    cw, ch = 360, 300
    sheet = Image.new("RGB", (cw * cols, ch * rows), (24, 24, 28))
    sd = ImageDraw.Draw(sheet)
    for idx, (name, img) in enumerate(items):
        thumb = img.copy()
        thumb.thumbnail((cw - 16, ch - 32))
        col, row = idx % cols, idx // cols
        ox = col * cw + (cw - thumb.size[0]) // 2
        oy = row * ch + 24 + (ch - 24 - thumb.size[1]) // 2
        sheet.paste(thumb, (ox, oy))
        sd.text((col * cw + 8, row * ch + 5), name, fill=(255, 230, 140))
    out = os.path.join(SCRATCH, filename)
    sheet.save(out, quality=92)
    print("Saved QA sheet:", out)


def main():
    d_tab = os.path.join(GRP_DIR, "13_coffee_table_audio")
    d_bot = os.path.join(GRP_DIR, "06_bottle_rychalsu")
    d_sof = os.path.join(GRP_DIR, "08_sofa_pillows")
    d_hum = os.path.join(GRP_DIR, "07_humidifier_stand")
    d_chr = os.path.join(GRP_DIR, "09_chair_tshirt")
    d_bed = os.path.join(GRP_DIR, "12_bed")

    qa1, qa2 = [], []

    # --- STAGE 4: COFFEE TABLE, AUDIO, MAT & BOTTLE ---
    # 1. Clean rich dark walnut wood for coffee table (#154 right of satellite speaker)
    im154 = load_upright(os.path.join(d_tab, "154_20261128_015815.jpg"))
    t_wood = warp_quad(im154, [(0.365, 0.195), (0.680, 0.195), (0.674, 0.708), (0.365, 0.708)], 512, 768)
    t_wood = level_lighting(t_wood, strength=0.70)
    t_wood.save(os.path.join(TEX_DIR, "table_wood.jpg"), quality=92)
    qa1.append(("table_wood", t_wood))

    # 2. SVEN Subwoofer Front Control Panel (#169)
    im169 = load_upright(os.path.join(d_tab, "169_20261128_015905.jpg"))
    sven_sub = warp_quad(im169, [(0.342, 0.435), (0.525, 0.468), (0.518, 0.782), (0.348, 0.732)], 256, 512)
    sven_sub.save(os.path.join(TEX_DIR, "sven_sub_front.jpg"), quality=92)
    qa1.append(("sven_sub_front", sven_sub))

    # 3. SVEN Satellite Speaker Front Grille w/ SVEN logo (#169)
    sven_sat = warp_quad(im169, [(0.475, 0.145), (0.658, 0.165), (0.635, 0.398), (0.466, 0.368)], 256, 384)
    sven_sat.save(os.path.join(TEX_DIR, "sven_sat_front.jpg"), quality=92)
    qa1.append(("sven_sat_front", sven_sat))

    # 4. Captain America Blue Mat (#177 — rotated 90° so it spans East-West between coffee table & sofa!)
    im177 = load_upright(os.path.join(d_tab, "177_20261128_015939.jpg"))
    cap = warp_quad(im177, [(0.352, 0.155), (0.768, 0.160), (0.875, 0.742), (0.205, 0.742)], 512, 768)
    cap = cap.rotate(90, expand=True)
    cap.save(os.path.join(TEX_DIR, "captain_america_mat.jpg"), quality=92)
    qa1.append(("captain_america_mat", cap))

    # 5. Rychal-Su Green Bottle Label (#028 — strictly green glass + oval label, zero floor triangles!)
    im028 = load_upright(os.path.join(d_bot, "028_20261128_014913.jpg"))
    lbl = warp_quad(im028, [(0.372, 0.652), (0.538, 0.652), (0.536, 0.798), (0.376, 0.798)], 256, 256)
    lbl.save(os.path.join(TEX_DIR, "rychalsu_label.jpg"), quality=90)
    qa1.append(("rychalsu_label", lbl))

    # --- STAGE 5: SOFA, HUMIDIFIER, CHAIR ---
    # 6. Rich Dark-Brown & Gold Floral Sofa Upholstery (#074 — strictly armrest fabric, zero white pillow!)
    im074 = load_upright(os.path.join(d_sof, "074_20261128_015318.jpg"))
    s_flor = warp_quad(im074, [(0.218, 0.175), (0.336, 0.175), (0.332, 0.610), (0.205, 0.610)], 512, 512)
    s_flor = make_seamless_tile(level_lighting(s_flor, 0.65), 512)
    s_flor.save(os.path.join(TEX_DIR, "sofa_floral.jpg"), quality=92)
    qa1.append(("sofa_floral", s_flor))

    # 7. Warm Beige Woven Sofa Throw (#080 bottom fabric)
    im080 = load_upright(os.path.join(d_sof, "080_20261128_015336.jpg"))
    s_beige = warp_quad(im080, [(0.02, 0.73), (0.98, 0.73), (0.98, 0.96), (0.02, 0.96)], 512, 512)
    s_beige = make_seamless_tile(level_lighting(s_beige, 0.80), 512)
    s_beige.save(os.path.join(TEX_DIR, "sofa_beige_throw.jpg"), quality=92)
    qa1.append(("sofa_beige_throw", s_beige))

    # 8. Colorful Floral Tissue Box on Sofa Backrest (#080)
    tissue = warp_quad(im080, [(0.338, 0.502), (0.734, 0.502), (0.720, 0.715), (0.342, 0.718)], 512, 256)
    tissue.save(os.path.join(TEX_DIR, "sofa_tissue_box.jpg"), quality=92)
    qa1.append(("sofa_tissue_box", tissue))

    # 9. Black Book on Sofa Backrest (#083 rotated 180° -> right-side-up Cyrillic!)
    im083 = load_upright(os.path.join(d_sof, "083_20261128_015346.jpg"))
    book = warp_quad(im083, [(0.425, 0.258), (0.798, 0.278), (0.795, 0.752), (0.425, 0.785)], 384, 512)
    book = book.rotate(180)
    book.save(os.path.join(TEX_DIR, "sofa_book_cover.jpg"), quality=92)
    qa2.append(("sofa_book_cover", book))

    # 10. Folded Blue White-Grid Plaid Throw on Sofa (#072 — strictly blue plaid, zero white pillow!)
    im072 = load_upright(os.path.join(d_sof, "072_20261128_015310.jpg"))
    bplaid = warp_quad(im072, [(0.08, 0.495), (0.78, 0.485), (0.78, 0.630), (0.08, 0.625)], 512, 256)
    bplaid.save(os.path.join(TEX_DIR, "sofa_blue_plaid.jpg"), quality=90)
    qa2.append(("sofa_blue_plaid", bplaid))

    # 11. Beige Damask Corner Pillow beside Sofa (#042)
    im042 = load_upright(os.path.join(d_hum, "042_20261128_015005.jpg"))
    cpil = warp_quad(im042, [(0.038, 0.198), (0.525, 0.215), (0.492, 0.752), (0.048, 0.732)], 512, 640)
    cpil.save(os.path.join(TEX_DIR, "corner_pillow.jpg"), quality=90)
    qa2.append(("corner_pillow", cpil))

    # 12. Orange/Black Flashlight Box on Humidifier Stand (#037 rotated 180° -> upright text!)
    im037 = load_upright(os.path.join(d_hum, "037_20261128_014950.jpg"))
    fbox = warp_quad(im037, [(0.285, 0.620), (0.640, 0.715), (0.625, 0.855), (0.280, 0.755)], 512, 256).rotate(180)
    fbox.save(os.path.join(TEX_DIR, "flashlight_box.jpg"), quality=90)
    qa2.append(("flashlight_box", fbox))

    # 13. Black Printed T-Shirt on Chair Backrest (#058 — strictly pure black fabric + crisp white print!)
    im058 = load_upright(os.path.join(d_chr, "058_20261128_015149.jpg"))
    tshirt = warp_quad(im058, [(0.345, 0.195), (0.935, 0.215), (0.925, 0.795), (0.315, 0.805)], 512, 640)
    tshirt.save(os.path.join(TEX_DIR, "chair_tshirt.jpg"), quality=92)
    qa2.append(("chair_tshirt", tshirt))

    # --- STAGE 6: WEST BED ---
    # 14. Rich Leopard/Tiger-Stripe Brown-Gold Bed Base & Headboard Upholstery (#130)
    im130 = load_upright(os.path.join(d_bed, "130_20261128_015716.jpg"))
    leop = warp_quad(im130, [(0.02, 0.50), (0.98, 0.53), (0.98, 0.76), (0.02, 0.75)], 1024, 256)
    leop = level_lighting(leop, strength=0.60)
    leop.save(os.path.join(TEX_DIR, "bed_leopard.jpg"), quality=92)
    qa2.append(("bed_leopard", leop))

    # 15. Complete Full-Length Real Multi-Band Bedspread (#153 rotated 180° -> North=top, South=bottom!)
    im153 = load_upright(os.path.join(d_bed, "153_20261128_015808.jpg"))
    spread = warp_quad(im153, [(0.320, 0.168), (0.972, 0.148), (0.988, 0.855), (0.296, 0.865)], 768, 1024)
    spread = spread.rotate(180)
    spread.save(os.path.join(TEX_DIR, "bed_spread.jpg"), quality=92)
    qa2.append(("bed_spread", spread))

    # 16. Striped Grey/White/Terracotta Bed Pillow (#125)
    im125 = load_upright(os.path.join(d_bed, "125_20261128_015705.jpg"))
    bpil = warp_quad(im125, [(0.405, 0.145), (0.808, 0.188), (0.715, 0.935), (0.285, 0.935)], 512, 768)
    bpil.save(os.path.join(TEX_DIR, "bed_pillow_stripe.jpg"), quality=90)
    qa2.append(("bed_pillow_stripe", bpil))

    save_qa_sheet(qa1, "tex_check_stage456_1.jpg", cols=4, rows=2)
    save_qa_sheet(qa2, "tex_check_stage456_2.jpg", cols=4, rows=2)
    print(f"Saved all {len(qa1) + len(qa2)} Stage 4-6 textures!")


if __name__ == "__main__":
    main()
