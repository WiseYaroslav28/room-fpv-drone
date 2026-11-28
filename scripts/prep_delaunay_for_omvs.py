"""
Convert COLMAP delaunay_mesher PLY into a clean, room-cropped triangle OBJ for OpenMVS TextureMesh,
stripping far-outside stray triangles so 100% of the 4K UV atlas resolution goes inside the room!
"""
import os
import json
import math
import numpy as np

PLY_IN = r"c:\Antigravity projects\Games_Club\.work\mvs_clean\omvs\meshed_dense.ply"
OBJ_OUT = r"c:\Antigravity projects\Games_Club\.work\mvs_clean\omvs\meshed_dense_clean.obj"
TF_JSON = r"c:\Antigravity projects\Games_Club\public\models\splat_transform.json"
YAW_FIX_RAD = math.radians(-3.73)
FLOOR_Y_FIX = -0.012


def load_transform():
    tf = json.load(open(TF_JSON, "r", encoding="utf-8"))
    s = float(tf["scale"])
    tw = np.array(tf["position"], dtype=np.float64)
    qx, qy, qz, qw = map(float, tf["quaternion"])
    Rw_base = np.array([
        [1 - 2*(qy*qy + qz*qz), 2*(qx*qy - qz*qw),     2*(qx*qz + qy*qw)],
        [2*(qx*qy + qz*qw),     1 - 2*(qx*qx + qz*qz), 2*(qy*qz - qx*qw)],
        [2*(qx*qz - qy*qw),     2*(qy*qz + qx*qw),     1 - 2*(qx*qx + qy*qy)],
    ], dtype=np.float64)
    ca, sa = math.cos(YAW_FIX_RAD), math.sin(YAW_FIX_RAD)
    Ry_fix = np.array([[ca, 0.0, sa], [0.0, 1.0, 0.0], [-sa, 0.0, ca]], dtype=np.float64)
    Rw = Ry_fix @ Rw_base
    tw = (Ry_fix @ tw) + np.array([0.0, FLOOR_Y_FIX, 0.0], dtype=np.float64)
    return s, Rw, tw


def read_colmap_ply(path):
    with open(path, "rb") as f:
        n_verts = 0
        n_faces = 0
        v_props = []
        f_count_type = "u1"
        f_idx_type = "<i4"
        in_v = False
        in_f = False
        is_binary = True
        while True:
            line = f.readline().decode("ascii", "ignore").strip()
            if line.startswith("format ascii"):
                is_binary = False
            elif line.startswith("element vertex"):
                n_verts = int(line.split()[-1])
                in_v, in_f = True, False
            elif line.startswith("element face"):
                n_faces = int(line.split()[-1])
                in_v, in_f = False, True
            elif line.startswith("element "):
                in_v = in_f = False
            elif line.startswith("property"):
                p = line.split()
                if in_v:
                    v_props.append((p[2], p[1]))
                elif in_f and p[1] == "list":
                    tmap = {"uchar": "u1", "uint8": "u1", "int": "<i4", "int32": "<i4", "uint": "<u4", "uint32": "<u4"}
                    f_count_type = tmap.get(p[2], "u1")
                    f_idx_type = tmap.get(p[3], "<i4")
            elif line == "end_header":
                break
        print(f"PLY header: binary={is_binary}, verts={n_verts}, faces={n_faces}, v_props={v_props}, face=({f_count_type},{f_idx_type})")
        assert is_binary, "Expected binary PLY from COLMAP"
        tmap = {"float": "<f4", "double": "<f8", "uchar": "u1", "int": "<i4", "uint": "<u4"}
        v_dt = np.dtype([(name, tmap[t]) for name, t in v_props])
        v_arr = np.fromfile(f, dtype=v_dt, count=n_verts)
        verts = np.stack([v_arr["x"], v_arr["y"], v_arr["z"]], axis=1).astype(np.float64)

        # Read face list (COLMAP writes all triangles: count=3 + 3 indices)
        f_dt = np.dtype([("cnt", f_count_type), ("i0", f_idx_type), ("i1", f_idx_type), ("i2", f_idx_type)])
        f_arr = np.fromfile(f, dtype=f_dt, count=n_faces)
        assert (f_arr["cnt"] == 3).all(), "Non-triangle faces found!"
        faces = np.stack([f_arr["i0"], f_arr["i1"], f_arr["i2"]], axis=1).astype(np.int32)
        return verts, faces


def main():
    verts_raw, faces = read_colmap_ply(PLY_IN)
    s, Rw, tw = load_transform()
    verts_m = s * (verts_raw @ Rw.T) + tw[None, :]

    # Keep triangles inside room vicinity and without giant stretched edges (>0.45m)
    in_room = (
        (verts_m[:, 0] > -3.40) & (verts_m[:, 0] < 3.25) &
        (verts_m[:, 1] > -0.18) & (verts_m[:, 1] < 2.85) &
        (verts_m[:, 2] > -2.00) & (verts_m[:, 2] < 2.25)
    )
    f_in = in_room[faces[:, 0]] & in_room[faces[:, 1]] & in_room[faces[:, 2]]
    f_sub = faces[f_in]

    p0 = verts_m[f_sub[:, 0]]
    p1 = verts_m[f_sub[:, 1]]
    p2 = verts_m[f_sub[:, 2]]
    max_e = np.maximum.reduce([
        np.linalg.norm(p1 - p0, axis=1),
        np.linalg.norm(p2 - p1, axis=1),
        np.linalg.norm(p0 - p2, axis=1),
    ])
    f_clean = f_sub[max_e < 0.45]

    # Compact vertex indices (still in RAW COLMAP space for OpenMVS!)
    used_v = np.unique(f_clean)
    remap = np.full(len(verts_raw), -1, dtype=np.int32)
    remap[used_v] = np.arange(len(used_v), dtype=np.int32) + 1  # OBJ 1-based!
    v_out = verts_raw[used_v]
    f_out = remap[f_clean]

    print(f"Room-cropped clean mesh: {len(v_out):,} verts, {len(f_out):,} faces (kept {100.0*len(f_out)/len(faces):.1f}%)")
    with open(OBJ_OUT, "w", encoding="ascii") as fout:
        for x, y, z in v_out:
            fout.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
        for a, b, c in f_out:
            fout.write(f"f {a} {b} {c}\n")
    print(f"Wrote {OBJ_OUT} ({os.path.getsize(OBJ_OUT)/1024/1024:.1f} MB)")


if __name__ == "__main__":
    main()
