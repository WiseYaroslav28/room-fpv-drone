"""Extract real, clean textures from the room's Foto/ directory for Blender & Three.js."""
import os
import math
import numpy as np
from PIL import Image, ImageOps, ImageDraw, ImageFilter, ImageEnhance

FOTO_DIR = r"c:\Antigravity projects\Games_Club\Foto"
OUT_DIR = r"c:\Antigravity projects\Games_Club\public\textures"
SCRATCH_DIR = r"C:\Users\Virtual IT Company\.gemini\antigravity\brain\0559699d-561d-4f3c-82ad-2fc7e6b38e70\scratch"
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(SCRATCH_DIR, exist_ok=True)


def load_img(name: str) -> Image.Image:
    im = Image.open(os.path.join(FOTO_DIR, name))
    return ImageOps.exif_transpose(im).convert("RGB")


def crop_rel(im: Image.Image, x0: float, y0: float, x1: float, y1: float) -> Image.Image:
    w, h = im.size
    return im.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))


def flatten_lighting(im: Image.Image, blur_radius: float = 40.0) -> Image.Image:
    """Remove low-frequency lighting gradient so tiled textures have zero cross-seams."""
    arr = np.asarray(im, dtype=np.float32)
    blurred = np.asarray(im.filter(ImageFilter.GaussianBlur(radius=blur_radius)), dtype=np.float32)
    mean_rgb = arr.mean(axis=(0, 1), keepdims=True)
    corrected = arr - blurred + mean_rgb
    return Image.fromarray(np.clip(corrected, 0, 255).astype(np.uint8), "RGB")


def make_seamless_tile(im: Image.Image, size: int = 1024, blend_frac: float = 0.14, equalize: bool = False) -> Image.Image:
    """Create a seamless tileable texture using offset + cosine edge feathering."""
    im = im.resize((size, size), Image.Resampling.LANCZOS)
    if equalize:
        im = flatten_lighting(im, blur_radius=max(24.0, size * 0.08))
    half = size // 2
    shifted = Image.new("RGB", (size, size))
    shifted.paste(im.crop((half, half, size, size)), (0, 0))
    shifted.paste(im.crop((0, half, half, size)), (half, 0))
    shifted.paste(im.crop((half, 0, size, half)), (0, half))
    shifted.paste(im.crop((0, 0, half, half)), (half, half))

    mask = Image.new("L", (size, size), 255)
    bw = int(size * blend_frac)
    pix = mask.load()
    for y in range(size):
        dy = min(y, size - 1 - y)
        wy = 1.0 if dy >= bw else 0.5 * (1.0 - math.cos(math.pi * dy / bw))
        for x in range(size):
            dx = min(x, size - 1 - x)
            wx = 1.0 if dx >= bw else 0.5 * (1.0 - math.cos(math.pi * dx / bw))
            pix[x, y] = int(255 * wx * wy)
    return Image.composite(im, shifted, mask)


def find_quad_coeffs(src_pts, dst_pts):
    matrix = []
    for (sx, sy), (dx, dy) in zip(src_pts, dst_pts):
        matrix.append([dx, dy, 1, 0, 0, 0, -sx * dx, -sx * dy])
        matrix.append([0, 0, 0, dx, dy, 1, -sy * dx, -sy * dy])
    A = np.array(matrix, dtype=float)
    B = np.array([c for pt in src_pts for c in pt], dtype=float)
    res = np.linalg.solve(A, B)
    return tuple(res.tolist())


def quad_rectify(im: Image.Image, rel_quad, out_w: int, out_h: int) -> Image.Image:
    w, h = im.size
    src_pts = [(x * w, y * h) for (x, y) in rel_quad]
    dst_pts = [(0, 0), (out_w, 0), (out_w, out_h), (0, out_h)]
    coeffs = find_quad_coeffs(src_pts, dst_pts)
    return im.transform((out_w, out_h), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)


def main():
    saved = []

    # 1. Laminate floor (from 204218.jpg - pure top-down wood planks)
    im_floor = load_img("20261127_204218.jpg")
    floor_crop = crop_rel(im_floor, 0.04, 0.14, 0.96, 0.64)
    floor_tile = make_seamless_tile(floor_crop, size=1024, blend_frac=0.12, equalize=True)
    floor_tile.save(os.path.join(OUT_DIR, "floor_laminate.jpg"), quality=88)
    saved.append("floor_laminate.jpg")

    # 2. Grey/white marbled rug (from 204215.jpg - pure rug, excluding speaker edge)
    im_rug = load_img("20261127_204215.jpg")
    rug_crop = crop_rel(im_rug, 0.22, 0.36, 0.95, 0.98)
    rug_tex = rug_crop.resize((1024, 1024), Image.Resampling.LANCZOS)
    rug_tex.save(os.path.join(OUT_DIR, "rug_marble.jpg"), quality=88)
    saved.append("rug_marble.jpg")

    # 3. TV wall landmarks (from 204055.jpg)
    im_tv = load_img("20261127_204055.jpg")
    # Clock (tight circle crop)
    clock = crop_rel(im_tv, 0.508, 0.217, 0.575, 0.312).resize((512, 512), Image.Resampling.LANCZOS)
    clock.save(os.path.join(OUT_DIR, "clock_marble.jpg"), quality=90)
    saved.append("clock_marble.jpg")

    # Framed 3 banknotes
    banknotes = crop_rel(im_tv, 0.435, 0.302, 0.490, 0.402).resize((256, 384), Image.Resampling.LANCZOS)
    banknotes.save(os.path.join(OUT_DIR, "painting_banknotes.jpg"), quality=90)
    saved.append("painting_banknotes.jpg")

    # Floral painting
    flowers = crop_rel(im_tv, 0.580, 0.292, 0.658, 0.398).resize((384, 384), Image.Resampling.LANCZOS)
    flowers.save(os.path.join(OUT_DIR, "painting_flowers.jpg"), quality=90)
    saved.append("painting_flowers.jpg")

    # Rustic weathered wood (pure upper cabinet door without handle)
    wood_crop = crop_rel(im_tv, 0.202, 0.292, 0.326, 0.392)
    wood_tile = make_seamless_tile(wood_crop, size=512, blend_frac=0.14, equalize=True)
    wood_tile.save(os.path.join(OUT_DIR, "wood_rustic.jpg"), quality=88)
    saved.append("wood_rustic.jpg")

    # 4. Landscape painting above aquarium + clean curtain fabric (from 204051.jpg)
    im_east = load_img("20261127_204051.jpg")
    landscape = crop_rel(im_east, 0.616, 0.340, 0.680, 0.445).resize((384, 448), Image.Resampling.LANCZOS)
    landscape.save(os.path.join(OUT_DIR, "painting_landscape.jpg"), quality=90)
    saved.append("painting_landscape.jpg")

    curtain_crop = crop_rel(im_east, 0.83, 0.22, 0.99, 0.68)
    curtain_tile = make_seamless_tile(curtain_crop, size=512, blend_frac=0.16, equalize=True)
    curtain_tile.save(os.path.join(OUT_DIR, "curtain_fabric.jpg"), quality=86)
    saved.append("curtain_fabric.jpg")

    # 5. Glowing green aquarium front glass (from 204305.jpg)
    im_aq = load_img("20261127_204305.jpg")
    aq_rect = quad_rectify(
        im_aq,
        [(0.262, 0.390), (0.735, 0.455), (0.686, 0.790), (0.295, 0.728)],
        512,
        384,
    )
    aq_rect = ImageEnhance.Color(aq_rect).enhance(1.22)
    aq_rect = ImageEnhance.Brightness(aq_rect).enhance(1.10)
    aq_rect.save(os.path.join(OUT_DIR, "aquarium_front.jpg"), quality=90)
    saved.append("aquarium_front.jpg")

    # 6. Bed patterned blanket top + brown/gold base (from 204151.jpg)
    im_bed = load_img("20261127_204151.jpg")
    bed_top = quad_rectify(
        im_bed,
        [(0.52, 0.14), (0.89, 0.30), (0.78, 0.56), (0.29, 0.32)],
        1024,
        768,
    )
    bed_top.save(os.path.join(OUT_DIR, "bed_fabric.jpg"), quality=88)
    saved.append("bed_fabric.jpg")

    bed_side = quad_rectify(
        im_bed,
        [(0.24, 0.33), (0.83, 0.65), (0.81, 0.74), (0.25, 0.39)],
        512,
        256,
    )
    bed_side.save(os.path.join(OUT_DIR, "bed_base.jpg"), quality=86)
    saved.append("bed_base.jpg")

    # 7. Sofa floral tapestry (from 204215.jpg armrest)
    sofa_tap = crop_rel(im_rug, 0.255, 0.02, 0.345, 0.23)
    sofa_tile = make_seamless_tile(sofa_tap, size=512, blend_frac=0.15, equalize=True)
    sofa_tile.save(os.path.join(OUT_DIR, "sofa_tapestry.jpg"), quality=86)
    saved.append("sofa_tapestry.jpg")

    # 8. Wall white decorative plaster (equalized, seamless!)
    im_wall = load_img("20261127_204103.jpg")
    wall_crop = crop_rel(im_wall, 0.25, 0.20, 0.75, 0.68)
    wall_tile = make_seamless_tile(wall_crop, size=512, blend_frac=0.18, equalize=True)
    wall_tile.save(os.path.join(OUT_DIR, "wall_plaster.jpg"), quality=85)
    saved.append("wall_plaster.jpg")

    # 9. Coffee table wood top (from 204243.jpg)
    im_tbl = load_img("20261127_204243.jpg")
    tbl_crop = crop_rel(im_tbl, 0.76, 0.56, 0.96, 0.76)
    tbl_tile = make_seamless_tile(tbl_crop, size=512, blend_frac=0.16, equalize=True)
    tbl_tile.save(os.path.join(OUT_DIR, "wood_table.jpg"), quality=88)
    saved.append("wood_table.jpg")

    # Build verification contact sheet
    cols = 4
    rows = (len(saved) + cols - 1) // cols
    tw, th = 320, 260
    sheet = Image.new("RGB", (cols * tw, rows * th), (18, 20, 26))
    draw = ImageDraw.Draw(sheet)
    for i, name in enumerate(saved):
        r, c = divmod(i, cols)
        im = Image.open(os.path.join(OUT_DIR, name))
        im.thumbnail((tw - 12, th - 28))
        x = c * tw + (tw - im.width) // 2
        y = r * th + 24 + (th - 28 - im.height) // 2
        sheet.paste(im, (x, y))
        draw.rectangle([c * tw, r * th, (c + 1) * tw, r * th + 22], fill=(8, 10, 14))
        draw.text((c * tw + 6, r * th + 4), name, fill=(130, 255, 190))

    sheet_path = os.path.join(SCRATCH_DIR, "textures_preview_v2.jpg")
    sheet.save(sheet_path, quality=90)
    print(f"Extracted {len(saved)} clean textures -> {OUT_DIR}")


if __name__ == "__main__":
    main()
