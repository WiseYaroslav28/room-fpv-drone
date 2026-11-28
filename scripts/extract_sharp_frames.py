"""
Extract the ~240 sharpest frames from the 4K room walkthrough video using Laplacian variance
selection inside evenly spaced temporal bins (eliminating motion-blur frames automatically!).
Supersamples 4K (2160x3840) -> 900x1600 with LANCZOS for ultra-clean, noise-free 3DGS input.
"""
import os
import av
import numpy as np
from PIL import Image, ImageDraw

VIDEO_PATH = r"C:\Users\Virtual IT Company\Downloads\Telegram Desktop\video_2026-11-27_23-00-24.mp4"
OUT_DIR = r"c:\Antigravity projects\Games_Club\.work\vid_colmap\images"
SCRATCH = r"C:\Users\Virtual IT Company\.gemini\antigravity\brain\0559699d-561d-4f3c-82ad-2fc7e6b38e70\scratch"

NUM_BINS = 240
MAX_EDGE = 1600
STRIDE = 4  # Inspect every 4th frame (~7.5 fps -> ~7 candidates per bin)
ROTATE_DEG = 0  # Adjusted if video needs rotation


def laplacian_sharpness(gray_small: np.ndarray) -> float:
    """Fast 2D Laplacian variance sharpness score on a grayscale array."""
    lap = (
        -4.0 * gray_small[1:-1, 1:-1]
        + gray_small[:-2, 1:-1]
        + gray_small[2:, 1:-1]
        + gray_small[1:-1, :-2]
        + gray_small[1:-1, 2:]
    )
    return float(lap.var())


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    # Clean old images if re-running
    for old in os.listdir(OUT_DIR):
        if old.endswith(".jpg"):
            os.remove(os.path.join(OUT_DIR, old))

    container = av.open(VIDEO_PATH)
    stream = container.streams.video[0]
    stream.thread_type = "AUTO"
    total_frames = stream.frames or 6616
    bin_size = total_frames / NUM_BINS

    print(f"Decoding {total_frames} frames ({stream.width}x{stream.height}) into {NUM_BINS} sharpest bins...")

    current_bin = 0
    best_score = -1.0
    best_img = None
    best_idx = 0
    saved_paths = []
    scores = []

    def flush_bin(b_idx):
        nonlocal best_score, best_img
        if best_img is not None:
            im = best_img
            if ROTATE_DEG != 0:
                im = im.rotate(ROTATE_DEG, expand=True)
            im.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
            out_path = os.path.join(OUT_DIR, f"frame_{b_idx:04d}.jpg")
            im.save(out_path, quality=95)
            saved_paths.append(out_path)
            scores.append(best_score)
        best_score = -1.0
        best_img = None

    for f_idx, frame in enumerate(container.decode(video=0)):
        b_idx = min(NUM_BINS - 1, int(f_idx / bin_size))
        if b_idx > current_bin:
            flush_bin(current_bin)
            current_bin = b_idx
            if current_bin % 40 == 0:
                print(f"  Progress: {current_bin}/{NUM_BINS} bins ({f_idx}/{total_frames} frames)")

        if f_idx % STRIDE != 0:
            continue

        # Fast grayscale sharpness check on 1/4 resolution luma plane directly from YUV420P!
        y_plane = frame.to_ndarray(format="gray")[::4, ::4].astype(np.float32)
        score = laplacian_sharpness(y_plane)
        if score > best_score:
            best_score = score
            best_img = frame.to_image()
            best_idx = f_idx

    flush_bin(current_bin)
    container.close()

    print(f"Saved {len(saved_paths)} sharpest frames to {OUT_DIR}!")
    if scores:
        print(f"Sharpness stats: min={min(scores):.1f}, median={np.median(scores):.1f}, max={max(scores):.1f}")

    # Create a 6x6 contact sheet preview of 36 evenly spaced extracted frames
    cols, rows = 6, 6
    tw, th = 220, 300
    sheet = Image.new("RGB", (cols * tw, rows * th), (16, 18, 24))
    draw = ImageDraw.Draw(sheet)
    step = max(1, len(saved_paths) // 36)
    picks = saved_paths[::step][:36]
    for i, p in enumerate(picks):
        r, c = divmod(i, cols)
        im = Image.open(p)
        im.thumbnail((tw - 8, th - 24))
        x = c * tw + (tw - im.width) // 2
        y = r * th + 20 + (th - 24 - im.height) // 2
        sheet.paste(im, (x, y))
        draw.text((c * tw + 4, r * th + 3), os.path.basename(p), fill=(120, 255, 190))

    sheet_path = os.path.join(SCRATCH, "video_frames_preview.jpg")
    sheet.save(sheet_path, quality=88)
    print(f"Saved preview contact sheet -> {sheet_path}")


if __name__ == "__main__":
    main()
