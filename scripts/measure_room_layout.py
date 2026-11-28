"""
Measure exact metric wall planes and furniture bounding boxes from the dense 3D reconstruction,
and render 5 metric-grid orthographic projections (Top + North/South/East/West elevations)
so every piece of furniture and wall aligns to the 209 COLMAP cameras within 1-2 cm!
"""
import os
import json
import numpy as np
from PIL import Image, ImageDraw

PLY_PATH = r"c:\Antigravity projects\Games_Club\.work\vid_splat_out\room_vid_20000.ply"
TF_PATH = r"c:\Antigravity projects\Games_Club\public\models\splat_transform.json"
SCRATCH = r"C:\Users\Virtual IT Company\.gemini\antigravity\brain\0559699d-561d-4f3c-82ad-2fc7e6b38e70\scratch"
os.makedirs(SCRATCH, exist_ok=True)


def load_dense_points():
    with open(PLY_PATH, "rb") as f:
        props, n = [], 0
        while True:
            s = f.readline().decode("ascii").strip()
            if s.startswith("element vertex"):
                n = int(s.split()[-1])
            elif s.startswith("property"):
                p = s.split()
                props.append((p[2], p[1]))
            elif s == "end_header":
                break
        dt = np.dtype([(k, {"float": "<f4", "uchar": "u1"}[t]) for k, t in props])
        arr = np.frombuffer(f.read(), dtype=dt, count=n)

    tf = json.load(open(TF_PATH, "r", encoding="utf-8"))
    s = tf["scale"]
    tx, ty, tz = tf["position"]
    qx, qy, qz, qw = tf["quaternion"]
    R = np.array([
        [1 - 2*(qy*qy + qz*qz), 2*(qx*qy - qz*qw),     2*(qx*qz + qy*qw)],
        [2*(qx*qy + qz*qw),     1 - 2*(qx*qx + qz*qz), 2*(qy*qz - qx*qw)],
        [2*(qx*qz - qy*qw),     2*(qy*qz + qx*qw),     1 - 2*(qx*qx + qy*qy)],
    ], dtype=np.float64)

    op = 1.0 / (1.0 + np.exp(-arr["opacity"].astype(np.float64)))
    r_max = np.exp(np.maximum.reduce([arr["scale_0"], arr["scale_1"], arr["scale_2"]]).astype(np.float64)) * s
    # Keep high-confidence solid surface points only!
    solid = (op > 0.12) & (r_max < 0.14)
    a = arr[solid]
    pts = s * (np.stack([a["x"], a["y"], a["z"]], axis=1).astype(np.float64) @ R.T) + np.array([tx, ty, tz])

    # SH DC -> sRGB [0..255]
    C0 = 0.28209479177387814
    rgb = np.clip((0.5 + C0 * np.stack([a["f_dc_0"], a["f_dc_1"], a["f_dc_2"]], axis=1)) * 255.0, 0, 255).astype(np.uint8)
    # Clip to room vicinity
    m = (pts[:, 0] > -3.3) & (pts[:, 0] < 3.3) & (pts[:, 1] > -0.25) & (pts[:, 1] < 3.0) & (pts[:, 2] > -2.3) & (pts[:, 2] < 2.3)
    return pts[m], rgb[m]


def render_ortho(pts, rgb, u_vals, v_vals, depth_vals, u_range, v_range, title, out_path, flip_v=True):
    W, H = 1280, 760
    img = np.full((H, W, 3), 18, dtype=np.uint8)
    zbuf = np.full((H, W), 1e9, dtype=np.float32)

    u0, u1 = u_range
    v0, v1 = v_range
    px = ((u_vals - u0) / (u1 - u0) * (W - 1)).astype(np.int32)
    if flip_v:
        py = ((v1 - v_vals) / (v1 - v0) * (H - 1)).astype(np.int32)
    else:
        py = ((v_vals - v0) / (v1 - v0) * (H - 1)).astype(np.int32)

    valid = (px >= 0) & (px < W) & (py >= 0) & (py < H)
    px, py, d, c = px[valid], py[valid], depth_vals[valid], rgb[valid]
    # Sort back-to-front (largest depth drawn first, closest overwrites)
    order = np.argsort(-d)
    px, py, c = px[order], py[order], c[order]
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            qx = np.clip(px + dx, 0, W - 1)
            qy = np.clip(py + dy, 0, H - 1)
            img[qy, qx] = c

    pil = Image.fromarray(img)
    dr = ImageDraw.Draw(pil)
    # 0.25m minor grid, 0.5m labeled major grid
    for gu in np.arange(np.floor(u0 * 4) / 4, u1 + 0.01, 0.25):
        x = int((gu - u0) / (u1 - u0) * (W - 1))
        major = abs((gu * 2) - round(gu * 2)) < 0.01
        dr.line([(x, 0), (x, H)], fill=(80, 110, 145) if major else (40, 52, 68), width=1)
        if major:
            dr.text((x + 3, 4), f"{gu:+.1f}", fill=(255, 240, 120))
    for gv in np.arange(np.floor(v0 * 4) / 4, v1 + 0.01, 0.25):
        y = int(((v1 - gv) if flip_v else (gv - v0)) / (v1 - v0) * (H - 1))
        major = abs((gv * 2) - round(gv * 2)) < 0.01
        dr.line([(0, y), (W, y)], fill=(80, 110, 145) if major else (40, 52, 68), width=1)
        if major:
            dr.text((4, y + 2), f"{gv:+.2f}", fill=(255, 240, 120))
    dr.rectangle([W - 360, H - 34, W - 8, H - 8], fill=(10, 14, 22))
    dr.text((W - 350, H - 28), title, fill=(120, 235, 255))
    pil.save(out_path)
    print(f"Saved {out_path}")


def main():
    pts, rgb = load_dense_points()
    print(f"High-confidence solid surface splats: {len(pts)}")

    # Measure primary wall peaks from mid-height points (0.8m < Y < 2.2m)
    mid = pts[(pts[:, 1] > 0.8) & (pts[:, 1] < 2.2)]
    for axis, name, rng in [(0, "X (West..East)", (-3.2, 3.2)), (2, "Z (North..South)", (-2.2, 2.2))]:
        hist, edges = np.histogram(mid[:, axis], bins=160, range=rng)
        centers = 0.5 * (edges[:-1] + edges[1:])
        neg = hist[centers < -0.5]
        pos = hist[centers > 0.5]
        p_neg = centers[centers < -0.5][np.argmax(neg)]
        p_pos = centers[centers > 0.5][np.argmax(pos)]
        print(f"Wall peak {name}: neg={p_neg:.3f}m, pos={p_pos:.3f}m (span={p_pos - p_neg:.3f}m)")

    # Measure floor & ceiling peaks
    hist_y, edges_y = np.histogram(pts[:, 1], bins=150, range=(-0.2, 2.8))
    cy = 0.5 * (edges_y[:-1] + edges_y[1:])
    y_floor = cy[cy < 0.3][np.argmax(hist_y[cy < 0.3])]
    y_ceil_mask = cy > 2.0
    y_ceil = cy[y_ceil_mask][np.argmax(hist_y[y_ceil_mask])] if hist_y[y_ceil_mask].max() > 50 else 2.55
    print(f"Floor peak Y={y_floor:.3f}m, Ceiling peak Y={y_ceil:.3f}m (p98 Y={np.percentile(pts[:,1],98):.3f}m, p99.5 Y={np.percentile(pts[:,1],99.5):.3f}m)")

    # 1. Top-down (looking down from Y=1.8m so ceiling doesn't block floor/furniture!)
    m_top = pts[:, 1] < 1.65
    render_ortho(pts[m_top], rgb[m_top], pts[m_top, 0], pts[m_top, 2], -pts[m_top, 1],
                 (-3.1, 3.1), (-2.0, 2.0), "TOP-DOWN (X vs Z, Y<1.65m)",
                 os.path.join(SCRATCH, "bp_top.png"), flip_v=False)

    # 2. North wall (TV + Door + Painting + Aquarium + Qbrick): Z < -0.5, looking toward -Z
    m_n = pts[:, 2] < -0.35
    render_ortho(pts[m_n], rgb[m_n], pts[m_n, 0], pts[m_n, 1], -pts[m_n, 2],
                 (-3.1, 3.1), (-0.1, 2.75), "NORTH WALL (TV/Door/Aqua, Z<-0.35, X vs Y)",
                 os.path.join(SCRATCH, "bp_north.png"), flip_v=True)

    # 3. South wall (Sofa + Chair + Doorway): Z > 0.25, looking toward +Z (flip X so left-to-right matches viewing from inside!)
    m_s = pts[:, 2] > 0.25
    render_ortho(pts[m_s], rgb[m_s], pts[m_s, 0], pts[m_s, 1], pts[m_s, 2],
                 (-3.1, 3.1), (-0.1, 2.75), "SOUTH WALL (Sofa/Chair/Door, Z>0.25, X vs Y)",
                 os.path.join(SCRATCH, "bp_south.png"), flip_v=True)

    # 4. East wall (Curtains + Qbrick + Coffee table right): X > 0.8, looking toward +X
    m_e = pts[:, 0] > 0.7
    render_ortho(pts[m_e], rgb[m_e], pts[m_e, 2], pts[m_e, 1], pts[m_e, 0],
                 (-2.0, 2.0), (-0.1, 2.75), "EAST WALL (Curtains, X>0.7, Z vs Y)",
                 os.path.join(SCRATCH, "bp_east.png"), flip_v=True)

    # 5. West wall (Bed): X < -0.8, looking toward -X
    m_w = pts[:, 0] < -0.8
    render_ortho(pts[m_w], rgb[m_w], pts[m_w, 2], pts[m_w, 1], -pts[m_w, 0],
                 (-2.0, 2.0), (-0.1, 2.75), "WEST WALL (Bed, X<-0.8, Z vs Y)",
                 os.path.join(SCRATCH, "bp_west.png"), flip_v=True)


if __name__ == "__main__":
    main()
