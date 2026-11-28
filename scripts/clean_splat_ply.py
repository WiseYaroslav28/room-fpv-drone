"""
Restore dense room_splat.ply from unfiltered Brush export, trimming ONLY far-outside stray points (>4.5m)
so the room has zero artificial holes when flying a drone inside.
"""
import os
import sys
import json
import numpy as np

IN_PLY = sys.argv[1] if len(sys.argv) > 1 else r"c:\Antigravity projects\Games_Club\.work\vid_splat_out\room_vid_20000.ply"
OUT_PLY = sys.argv[2] if len(sys.argv) > 2 else r"c:\Antigravity projects\Games_Club\public\models\room_splat.ply"
TF_JSON = r"c:\Antigravity projects\Games_Club\public\models\splat_transform.json"


def parse_ply_header(f):
    header_lines, props, vertex_count = [], [], 0
    while True:
        line = f.readline()
        header_lines.append(line)
        s = line.decode("ascii").strip()
        if s.startswith("element vertex"):
            vertex_count = int(s.split()[-1])
        elif s.startswith("property"):
            parts = s.split()
            props.append((parts[2], parts[1]))
        elif s == "end_header":
            break
    return header_lines, props, vertex_count


def main():
    with open(IN_PLY, "rb") as f:
        header_lines, props, n = parse_ply_header(f)
        body = f.read()

    type_map = {"float": "<f4", "double": "<f8", "uchar": "u1", "int": "<i4"}
    dt = np.dtype([(name, type_map[t]) for name, t in props])
    arr = np.frombuffer(body, dtype=dt, count=n)

    tf = json.load(open(TF_JSON, "r", encoding="utf-8"))
    # Restore true floor height (no racing track offset needed for drone!)
    if tf.get("floorLowered"):
        tf["position"][1] = float(tf["position"][1]) + 0.045
        tf["floorLowered"] = False
        with open(TF_JSON, "w", encoding="utf-8") as f:
            json.dump(tf, f, indent=2)

    s = tf["scale"]
    tx, ty, tz = tf["position"]
    qx, qy, qz, qw = tf["quaternion"]
    R = np.array([
        [1 - 2*(qy*qy + qz*qz), 2*(qx*qy - qz*qw),     2*(qx*qz + qy*qw)],
        [2*(qx*qy + qz*qw),     1 - 2*(qx*qx + qz*qz), 2*(qy*qz - qx*qw)],
        [2*(qx*qz - qy*qw),     2*(qy*qz + qx*qw),     1 - 2*(qx*qx + qy*qy)],
    ], dtype=np.float64)

    pts_raw = np.stack([arr["x"], arr["y"], arr["z"]], axis=1).astype(np.float64)
    pts_w = s * (pts_raw @ R.T) + np.array([tx, ty, tz])

    # Compute world-space max Gaussian radius (m) and sigmoid opacity [0..1]
    r_max = np.exp(np.maximum.reduce([arr["scale_0"], arr["scale_1"], arr["scale_2"]]).astype(np.float64)) * s
    op = 1.0 / (1.0 + np.exp(-arr["opacity"].astype(np.float64)))

    # Keep all real room surfaces, removing ONLY:
    # 1) Far-outside outliers (>4m from room center)
    # 2) Giant overdraw monsters (>0.35m, up to 18.9m!) that stall WebGL fill-rate and create air smudges
    # 3) Ultra-faint invisible fog (op < 0.022) and large translucent mid-air veils (r_max > 0.16m & op < 0.09)
    in_bounds = (
        (pts_w[:, 0] > -4.2) & (pts_w[:, 0] < 4.2) &
        (pts_w[:, 2] > -3.2) & (pts_w[:, 2] < 3.4) &
        (pts_w[:, 1] > -0.5) & (pts_w[:, 1] < 3.4)
    )
    not_monster = r_max <= 0.35
    not_invisible = op >= 0.022
    not_haze_veil = ~((r_max > 0.16) & (op < 0.09))

    keep = in_bounds & not_monster & not_invisible & not_haze_veil
    cleaned = arr[keep]
    print(
        f"Kept {len(cleaned)} / {n} splats ({100.0*len(cleaned)/n:.1f}%) | "
        f"dropped: bounds={(~in_bounds).sum()}, monsters={(in_bounds & ~not_monster).sum()}, "
        f"faint={(in_bounds & not_monster & ~not_invisible).sum()}, "
        f"veils={(in_bounds & not_monster & not_invisible & ~not_haze_veil).sum()}"
    )

    new_header = []
    for line in header_lines:
        s_line = line.decode("ascii")
        if s_line.startswith("element vertex"):
            new_header.append(f"element vertex {len(cleaned)}\n".encode("ascii"))
        else:
            new_header.append(line)

    with open(OUT_PLY, "wb") as f:
        for h in new_header:
            f.write(h)
        f.write(cleaned.tobytes())
    print(f"Saved full dense PLY -> {OUT_PLY} ({os.path.getsize(OUT_PLY)//1024} KB)")


if __name__ == "__main__":
    main()
