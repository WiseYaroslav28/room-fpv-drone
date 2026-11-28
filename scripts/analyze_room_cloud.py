"""
Analyze the sub-pixel COLMAP sparse 3D point cloud of the real room:
1. Fit exact floor plane via RANSAC (guaranteeing flat Y=0 floor in Three.js).
2. Align room walls cleanly to X/Z axes and calibrate exact metric scale (~5.4m x 3.5m).
3. Save Three.js-ready transform (position, quaternion [x,y,z,w], scale) to public/models/splat_transform.json.
4. Render color top-down orthophoto + height-coded obstacle map into scratch/ for visual verification.
"""
import os
import json
import math
import numpy as np
from PIL import Image, ImageDraw

import sys

TXT_DIR = sys.argv[1] if len(sys.argv) > 1 else r"c:\Antigravity projects\Games_Club\.work\vid_colmap\sparse_txt"
OUT_JSON = r"c:\Antigravity projects\Games_Club\public\models\splat_transform.json"
SCRATCH = r"C:\Users\Virtual IT Company\.gemini\antigravity\brain\0559699d-561d-4f3c-82ad-2fc7e6b38e70\scratch"
PREFIX = sys.argv[2] if len(sys.argv) > 2 else "vid"
os.makedirs(SCRATCH, exist_ok=True)
os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)


def rotmat_to_quat_xyzw(R):
    """Convert a proper 3x3 rotation matrix (det=+1) to quaternion [x, y, z, w]."""
    assert np.linalg.det(R) > 0.99, f"Matrix not proper rotation, det={np.linalg.det(R)}"
    tr = R[0, 0] + R[1, 1] + R[2, 2]
    if tr > 0:
        s = 2.0 * math.sqrt(tr + 1.0)
        w = 0.25 * s
        x = (R[2, 1] - R[1, 2]) / s
        y = (R[0, 2] - R[2, 0]) / s
        z = (R[1, 0] - R[0, 1]) / s
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = 2.0 * math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2])
        w = (R[2, 1] - R[1, 2]) / s
        x = 0.25 * s
        y = (R[0, 1] + R[1, 0]) / s
        z = (R[0, 2] + R[2, 0]) / s
    elif R[1, 1] > R[2, 2]:
        s = 2.0 * math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2])
        w = (R[0, 2] - R[2, 0]) / s
        x = (R[0, 1] + R[1, 0]) / s
        y = 0.25 * s
        z = (R[1, 2] + R[2, 1]) / s
    else:
        s = 2.0 * math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1])
        w = (R[1, 0] - R[0, 1]) / s
        x = (R[0, 2] + R[2, 0]) / s
        y = (R[1, 2] + R[2, 1]) / s
        z = 0.25 * s
    q = np.array([x, y, z, w], dtype=np.float64)
    q /= np.linalg.norm(q)
    return q.tolist()


def load_points3d(path):
    pts, cols = [], []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line or line[0] == "#":
                continue
            parts = line.split()
            if len(parts) < 8:
                continue
            err = float(parts[7])
            if err < 1.8:
                pts.append([float(parts[1]), float(parts[2]), float(parts[3])])
                cols.append([int(parts[4]), int(parts[5]), int(parts[6])])
    return np.array(pts, dtype=np.float64), np.array(cols, dtype=np.uint8)


def load_camera_centers(path):
    centers, ups = [], []
    with open(path, "r", encoding="utf-8") as f:
        lines = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    for i in range(0, len(lines), 2):
        parts = lines[i].split()
        if len(parts) < 10:
            continue
        qw, qx, qy, qz = map(float, parts[1:5])
        tx, ty, tz = map(float, parts[5:8])
        R = np.array([
            [1 - 2*(qy*qy + qz*qz), 2*(qx*qy - qz*qw),     2*(qx*qz + qy*qw)],
            [2*(qx*qy + qz*qw),     1 - 2*(qx*qx + qz*qz), 2*(qy*qz - qx*qw)],
            [2*(qx*qz - qy*qw),     2*(qy*qz + qx*qw),     1 - 2*(qx*qx + qy*qy)],
        ], dtype=np.float64)
        t = np.array([tx, ty, tz], dtype=np.float64)
        centers.append(-R.T @ t)
        ups.append(R.T @ np.array([0.0, -1.0, 0.0]))
    return np.array(centers), np.array(ups)


def ransac_floor_plane(pts, approx_up, iters=4000):
    h = pts @ approx_up
    p_low, p_high = np.percentile(h, [1, 99])
    span = p_high - p_low
    thresh = span * 0.012
    cand = pts[h < (p_low + span * 0.35)]
    rng = np.random.default_rng(7)

    best_inliers = None
    best_score = -1
    n_c = len(cand)
    for _ in range(iters):
        idx = rng.choice(n_c, 3, replace=False)
        p0, p1, p2 = cand[idx]
        n = np.cross(p1 - p0, p2 - p0)
        ln = np.linalg.norm(n)
        if ln < 1e-6:
            continue
        n /= ln
        if n @ approx_up < 0:
            n = -n
        if n @ approx_up < math.cos(math.radians(15)):
            continue
        d = -np.dot(n, p0)
        inliers = np.abs(cand @ n + d) < thresh
        cnt = int(inliers.sum())
        if cnt > best_score:
            best_score = cnt
            best_inliers = inliers

    inlier_pts = cand[best_inliers]
    centroid = inlier_pts.mean(axis=0)
    _, _, vh = np.linalg.svd(inlier_pts - centroid)
    n = vh[-1]
    if n @ approx_up < 0:
        n = -n
    print(f"[FLOOR] RANSAC inliers={len(inlier_pts)}/{n_c}, normal={n.round(4)}")
    return n, centroid


def main():
    pts, cols = load_points3d(os.path.join(TXT_DIR, "points3D.txt"))
    cams, ups = load_camera_centers(os.path.join(TXT_DIR, "images.txt"))
    print(f"Loaded {len(pts)} sub-pixel 3D points, {len(cams)} cameras")

    med = np.median(pts, axis=0)
    rad = np.linalg.norm(pts - med, axis=1)
    keep = rad < np.percentile(rad, 97.5)
    pts_c = pts[keep]
    cols_c = cols[keep]

    avg_up = ups.mean(axis=0)
    avg_up /= np.linalg.norm(avg_up)
    floor_n, floor_pt = ransac_floor_plane(pts_c, avg_up)

    # Right-handed basis: X = ex, Y = floor_n (up), Z = ex x floor_n -> det = +1
    ref = np.array([1.0, 0.0, 0.0]) if abs(floor_n[0]) < 0.8 else np.array([0.0, 0.0, 1.0])
    ex = np.cross(floor_n, ref)
    ex /= np.linalg.norm(ex)
    ez = np.cross(ex, floor_n)
    ez /= np.linalg.norm(ez)
    R0 = np.vstack([ex, floor_n, ez])

    p0 = (pts_c - floor_pt) @ R0.T
    # Align walls cleanly to X/Z via sharp 1D histogram concentration on wall/furniture points (y > 0.20)
    # Using entropy / peak sharpness of projected X and Z histograms aligns straight edges (bed/sofa/walls) far more accurately than a noisy bounding box!
    wall_mask = p0[:, 1] > 0.12
    xz = p0[wall_mask][:, [0, 2]] if wall_mask.sum() > 500 else p0[:, [0, 2]]
    best_ang = 0.0
    best_score = -1.0
    for deg in np.linspace(0, 90, 360, endpoint=False):
        a = math.radians(deg)
        ca, sa = math.cos(a), math.sin(a)
        rx = xz[:, 0] * ca - xz[:, 1] * sa
        rz = xz[:, 0] * sa + xz[:, 1] * ca
        hx, _ = np.histogram(rx, bins=90)
        hz, _ = np.histogram(rz, bins=90)
        # Sum of squared bin counts peaks strongly when planar walls/furniture edges align strictly with X & Z axes
        score = float((hx.astype(np.float64) ** 2).sum() + (hz.astype(np.float64) ** 2).sum())
        if score > best_score:
            best_score = score
            best_ang = a

    ca, sa = math.cos(best_ang), math.sin(best_ang)
    Ry = np.array([[ca, 0.0, -sa], [0.0, 1.0, 0.0], [sa, 0.0, ca]])
    R = Ry @ R0
    p1 = (pts_c - floor_pt) @ R.T

    x_lo, x_hi = np.percentile(p1[:, 0], [2, 98])
    z_lo, z_hi = np.percentile(p1[:, 2], [2, 98])
    if (z_hi - z_lo) > (x_hi - x_lo):
        R90 = np.array([[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]])
        R = R90 @ R
        p1 = (pts_c - floor_pt) @ R.T
        x_lo, x_hi = np.percentile(p1[:, 0], [2, 98])
        z_lo, z_hi = np.percentile(p1[:, 2], [2, 98])

    # Auto-orient 180 deg around Y so the glowing green aquarium sits at +X, -Z (NE), matching room.glb & minimap!
    # Aquarium pixels have strong green excess: G - max(R, B) > 25
    green_excess = cols_c[:, 1].astype(np.int32) - np.maximum(cols_c[:, 0].astype(np.int32), cols_c[:, 2].astype(np.int32))
    aqua_mask = green_excess > 25
    if aqua_mask.sum() >= 10:
        aqua_x = float(np.median(p1[aqua_mask, 0]))
        aqua_z = float(np.median(p1[aqua_mask, 2]))
        print(f"[ORIENT] Detected {aqua_mask.sum()} aquarium green points at raw X={aqua_x:.2f}, Z={aqua_z:.2f}")
        if aqua_x < 0:
            R180 = np.array([[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, -1.0]])
            R = R180 @ R
            p1 = (pts_c - floor_pt) @ R.T
            x_lo, x_hi = np.percentile(p1[:, 0], [2, 98])
            z_lo, z_hi = np.percentile(p1[:, 2], [2, 98])
            print("[ORIENT] Rotated 180 deg around Y so TV=-Z, Aquarium/Curtains=+X, Sofa=+Z, Bed=-X")

    # Calibrate scale: full room length wall-to-wall is ~5.45m (p2..p98 ~5.40m)
    c1 = (cams - floor_pt) @ R.T
    cam_h_med = float(np.median(c1[:, 1]))
    span_x = float(x_hi - x_lo)
    span_z = float(z_hi - z_lo)
    scale_by_room = 5.40 / max(span_x, 1e-5)
    scale_by_cam = 1.25 / max(cam_h_med, 1e-5)
    print(f"Raw spans: X={span_x:.3f}, Z={span_z:.3f}, median cam H={cam_h_med:.3f} | scale_room={scale_by_room:.4f}, scale_cam={scale_by_cam:.4f}")
    scale = scale_by_room

    cx_raw = 0.5 * (x_lo + x_hi)
    cz_raw = 0.5 * (z_lo + z_hi)
    t = -scale * (R @ floor_pt) - np.array([cx_raw * scale, 0.0, cz_raw * scale])
    pm = scale * (pts_c @ R.T) + t
    cm = scale * (cams @ R.T) + t

    # Fine-tune Y so 5th percentile of floor inliers sits cleanly at Y = 0.0
    low_y = np.percentile(pm[pm[:, 1] < 0.20, 1], 15) if np.any(pm[:, 1] < 0.20) else 0.0
    t[1] -= low_y
    pm[:, 1] -= low_y
    cm[:, 1] -= low_y

    quat_xyzw = rotmat_to_quat_xyzw(R)
    box = {
        "xMin": round(float(np.percentile(pm[:, 0], 2)), 3),
        "xMax": round(float(np.percentile(pm[:, 0], 98)), 3),
        "yMin": round(float(np.percentile(pm[:, 1], 1)), 3),
        "yMax": round(float(np.percentile(pm[:, 1], 99)), 3),
        "zMin": round(float(np.percentile(pm[:, 2], 2)), 3),
        "zMax": round(float(np.percentile(pm[:, 2], 98)), 3),
    }
    print(f"Final metric room box: X=[{box['xMin']}, {box['xMax']}] ({box['xMax']-box['xMin']:.2f}m), Z=[{box['zMin']}, {box['zMax']}] ({box['zMax']-box['zMin']:.2f}m), Y=[{box['yMin']}, {box['yMax']}]")
    cam_pcts = np.percentile(cm[:, 1], [5, 25, 50, 75, 95])
    print(f"Camera heights (m) [p5,p25,p50,p75,p95]: {[round(float(v), 2) for v in cam_pcts]}")
    print(f"Point Y percentiles (m) [p1,p5,p50,p95,p99]: {[round(float(v), 2) for v in np.percentile(pm[:, 1], [1,5,50,95,99])]}")

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(
            {
                "scale": float(scale),
                "position": [float(t[0]), float(t[1]), float(t[2])],
                "quaternion": quat_xyzw,
                "roomBox": box,
            },
            f,
            indent=2,
        )
    print(f"Saved Three.js splat transform -> {OUT_JSON}")

    # Render crisp top-down color + height obstacle map with 0.5m grid
    W, H = 1280, 860
    x_min_v, x_max_v = -3.1, 3.1
    z_min_v, z_max_v = -2.1, 2.1

    def to_px(x, z):
        return (
            int((x - x_min_v) / (x_max_v - x_min_v) * W),
            int((z - z_min_v) / (z_max_v - z_min_v) * H),
        )

    img_col = Image.new("RGB", (W, H), (12, 15, 22))
    img_h = Image.new("RGB", (W, H), (12, 15, 22))
    dc, dh = ImageDraw.Draw(img_col), ImageDraw.Draw(img_h)

    for d in (dc, dh):
        for gx in np.arange(-3.0, 3.1, 0.5):
            u, _ = to_px(gx, 0)
            d.line([(u, 0), (u, H)], fill=(34, 42, 56), width=1)
            d.text((u + 2, 4), f"{gx:+.1f}", fill=(140, 165, 200))
        for gz in np.arange(-2.0, 2.1, 0.5):
            _, v = to_px(0, gz)
            d.line([(0, v), (W, v)], fill=(34, 42, 56), width=1)
            d.text((4, v + 2), f"{gz:+.1f}", fill=(140, 165, 200))

    mask = (pm[:, 1] >= -0.15) & (pm[:, 1] <= 1.45)
    sub_p, sub_c = pm[mask], cols_c[mask]
    order = np.argsort(sub_p[:, 1])
    for idx in order:
        x, y, z = sub_p[idx]
        u, v = to_px(x, z)
        if 0 <= u < W and 0 <= v < H:
            r, g, b = int(sub_c[idx, 0]), int(sub_c[idx, 1]), int(sub_c[idx, 2])
            sz = 2 if y < 0.08 else 3
            dc.rectangle([u - sz, v - sz, u + sz, v + sz], fill=(r, g, b))
            if y < 0.07:
                hc = (55, 210, 115)  # GREEN = FREE FLOOR
            elif y < 0.58:
                hc = (245, 150, 40)  # ORANGE = LOW FURNITURE
            else:
                hc = (235, 60, 75)   # RED = HIGH WALLS/CABINETS
            dh.rectangle([u - 2, v - 2, u + 2, v + 2], fill=hc)

    # Draw camera trajectory as bright cyan dots on height map
    for cx_m, cy_m, cz_m in cm:
        u, v = to_px(cx_m, cz_m)
        if 0 <= u < W and 0 <= v < H:
            dh.ellipse([u - 3, v - 3, u + 3, v + 3], fill=(40, 230, 255))

    out_col = os.path.join(SCRATCH, f"{PREFIX}_topdown_color.png")
    out_h = os.path.join(SCRATCH, f"{PREFIX}_topdown_height.png")
    img_col.save(out_col)
    img_h.save(out_h)
    print(f"Saved {out_col} and {out_h}!")


if __name__ == "__main__":
    main()
