"""
Filter COLMAP sparse reconstruction to keep ONLY rock-solid verified cameras
(n_3d >= 45 observed 3D points and median reprojection error <= 1.25 px),
purging all ghost/mis-localized poses before Dense MVS + OpenMVS Mesh & Texturing!
"""
import os
import math
import shutil
import numpy as np

SRC_TXT = r"c:\Antigravity projects\Games_Club\.work\vid_colmap\sparse_txt"
OUT_TXT = r"c:\Antigravity projects\Games_Club\.work\mvs_clean\sparse_filtered_txt"
os.makedirs(OUT_TXT, exist_ok=True)


def main():
    # Copy cameras.txt untouched
    shutil.copy2(os.path.join(SRC_TXT, "cameras.txt"), os.path.join(OUT_TXT, "cameras.txt"))

    cam_intr = {}
    with open(os.path.join(SRC_TXT, "cameras.txt"), "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            p = line.split()
            cam_intr[int(p[0])] = (float(p[4]), float(p[5]), float(p[6]), float(p[7]))

    pts3d = {}
    with open(os.path.join(SRC_TXT, "points3D.txt"), "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            p = line.split()
            pts3d[int(p[0])] = np.array([float(p[1]), float(p[2]), float(p[3])], dtype=np.float64)

    with open(os.path.join(SRC_TXT, "images.txt"), "r", encoding="utf-8") as f:
        raw_lines = f.readlines()

    header = [l for l in raw_lines if l.startswith("#")]
    data = [l.strip() for l in raw_lines if l.strip() and not l.startswith("#")]

    kept_img_ids = set()
    kept_pairs = []
    dropped = []

    for i in range(0, len(data), 2):
        p = data[i].split()
        img_id = int(p[0])
        qw, qx, qy, qz = map(float, p[1:5])
        tx, ty, tz = map(float, p[5:8])
        cid = int(p[8])
        name = p[9]
        fx, fy, cx, cy = cam_intr[cid]

        R = np.array([
            [1 - 2*(qy*qy + qz*qz), 2*(qx*qy - qz*qw),     2*(qx*qz + qy*qw)],
            [2*(qx*qy + qz*qw),     1 - 2*(qx*qx + qz*qz), 2*(qy*qz - qx*qw)],
            [2*(qx*qz - qy*qw),     2*(qy*qz + qx*qw),     1 - 2*(qx*qx + qy*qy)],
        ], dtype=np.float64)
        t = np.array([tx, ty, tz], dtype=np.float64)

        obs = data[i + 1].split()
        errs = []
        for j in range(0, len(obs), 3):
            pid = int(obs[j + 2])
            if pid == -1 or pid not in pts3d:
                continue
            pc = R @ pts3d[pid] + t
            if pc[2] <= 0.1:
                continue
            u = fx * pc[0] / pc[2] + cx
            v = fy * pc[1] / pc[2] + cy
            errs.append(math.hypot(u - float(obs[j]), v - float(obs[j + 1])))

        if len(errs) >= 45 and float(np.median(errs)) <= 1.25:
            kept_img_ids.add(img_id)
            kept_pairs.append((data[i], data[i + 1]))
        else:
            dropped.append((name, len(errs), round(float(np.median(errs)), 2) if errs else 999.0))

    with open(os.path.join(OUT_TXT, "images.txt"), "w", encoding="utf-8") as f:
        for h in header:
            f.write(h)
        for l1, l2 in kept_pairs:
            f.write(l1 + "\n")
            f.write(l2 + "\n")

    # Filter points3D.txt tracks so only kept_img_ids remain (and >= 2 observations)
    kept_pts = 0
    with open(os.path.join(SRC_TXT, "points3D.txt"), "r", encoding="utf-8") as fin, \
         open(os.path.join(OUT_TXT, "points3D.txt"), "w", encoding="utf-8") as fout:
        for line in fin:
            if line.startswith("#") or not line.strip():
                fout.write(line)
                continue
            p = line.split()
            prefix = p[:8]
            tracks = p[8:]
            new_tracks = []
            for j in range(0, len(tracks), 2):
                iid = int(tracks[j])
                if iid in kept_img_ids:
                    new_tracks.append(tracks[j])
                    new_tracks.append(tracks[j + 1])
            if len(new_tracks) >= 4:  # at least 2 images
                fout.write(" ".join(prefix + new_tracks) + "\n")
                kept_pts += 1

    print(f"Filtered sparse model: kept {len(kept_pairs)} cameras (dropped {len(dropped)}), {kept_pts} valid 3D points")


if __name__ == "__main__":
    main()
