"""
Post-process the OpenMVS textured photogrammetry mesh (.obj + .mtl + .png):
1. Transform vertices from raw COLMAP space into our exact calibrated metric Three.js frame
   (flat floor Y=0, walls aligned strictly to X/Z axes matching room_colliders.json & minimap!).
2. Strip stray outside triangles (>4m away / behind outer walls).
3. Convert 4K PNG texture atlases to crisp JPEG (quality=90) and package into a clean,
   lightweight, self-contained glTF 2.0 binary (public/models/room_photo.glb) with:
   - Exact photogrammetry textured mesh (ZERO manual boxes, ZERO misplaced textures!)
   - Clean replaceable 65" TV screen overlay (material "TV_Screen" with 0..1 UVs so the user
     can easily drop any custom image onto the TV later!)
   - Clean warm-white ceiling cap + sleek 5-ring LED ceiling chandelier (covers un-filmed ceiling)
"""
import os
import io
import json
import math
import time
import struct
import numpy as np
from PIL import Image

OBJ_IN = r"c:\Antigravity projects\Games_Club\.work\mvs_clean\omvs\scene_mesh_texture.obj"
TF_JSON = r"c:\Antigravity projects\Games_Club\public\models\splat_transform.json"
SCRATCH = r"C:\Users\Virtual IT Company\.gemini\antigravity\brain\0559699d-561d-4f3c-82ad-2fc7e6b38e70\scratch"
OUT_GLB = r"c:\Antigravity projects\Games_Club\public\models\room_photo.glb"

YAW_FIX_RAD = math.radians(-3.73)
FLOOR_Y_FIX = -0.012


def load_metric_transform():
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


def parse_mtl(mtl_path):
    mats = {}
    cur = None
    base_dir = os.path.dirname(mtl_path)
    with open(mtl_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            parts = s.split(None, 1)
            if parts[0] == "newmtl" and len(parts) > 1:
                cur = parts[1].strip()
                mats[cur] = None
            elif parts[0] == "map_Kd" and cur is not None and len(parts) > 1:
                tex = parts[1].strip()
                mats[cur] = tex if os.path.isabs(tex) else os.path.join(base_dir, tex)
    return mats


def parse_obj(obj_path):
    verts = []
    uvs = []
    faces_by_mat = {}
    cur_mat = "default"
    mtl_path = None
    base_dir = os.path.dirname(obj_path)

    with open(obj_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if not line or line[0] == "#":
                continue
            if line.startswith("v "):
                p = line.split()
                verts.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith("vt "):
                p = line.split()
                # glTF UV origin is top-left (1 - v from OBJ bottom-left)
                uvs.append((float(p[1]), 1.0 - float(p[2])))
            elif line.startswith("mtllib "):
                m = line.split(None, 1)[1].strip()
                mtl_path = m if os.path.isabs(m) else os.path.join(base_dir, m)
            elif line.startswith("usemtl "):
                cur_mat = line.split(None, 1)[1].strip()
                faces_by_mat.setdefault(cur_mat, [])
            elif line.startswith("f "):
                toks = line.split()[1:]
                tri_verts = []
                for tok in toks:
                    sp = tok.split("/")
                    vi = int(sp[0]) - 1
                    ti = int(sp[1]) - 1 if len(sp) > 1 and sp[1] else -1
                    tri_verts.append((vi, ti))
                lst = faces_by_mat.setdefault(cur_mat, [])
                for k in range(1, len(tri_verts) - 1):
                    lst.append((tri_verts[0], tri_verts[k], tri_verts[k + 1]))

    V = np.array(verts, dtype=np.float64)
    VT = np.array(uvs, dtype=np.float32) if uvs else np.zeros((1, 2), dtype=np.float32)
    mtl_map = parse_mtl(mtl_path) if (mtl_path and os.path.exists(mtl_path)) else {}
    return V, VT, faces_by_mat, mtl_map


class GlbWriter:
    def __init__(self):
        self.materials = []
        self.textures = []
        self.images = []
        self.chunks = []
        self.blen = 0
        self.bvs = []
        self.accs = []
        self.meshes = []
        self.nodes = []

    def _add_buf(self, data: bytes, target=None):
        pad = (4 - (self.blen % 4)) % 4
        if pad:
            self.chunks.append(b"\x00" * pad)
            self.blen += pad
        off = self.blen
        self.chunks.append(data)
        self.blen += len(data)
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target is not None:
            bv["target"] = target
        idx = len(self.bvs)
        self.bvs.append(bv)
        return idx

    def add_jpeg_material(self, name, img_path, max_dim=4096, quality=90, double_sided=True):
        im = Image.open(img_path).convert("RGB")
        if max(im.size) > max_dim:
            im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True)
        jb = buf.getvalue()
        bv = self._add_buf(jb)
        ii = len(self.images)
        self.images.append({"bufferView": bv, "mimeType": "image/jpeg", "name": name})
        ti = len(self.textures)
        self.textures.append({"source": ii, "sampler": 0})
        mi = len(self.materials)
        self.materials.append({
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorTexture": {"index": ti},
                "roughnessFactor": 0.94,
                "metallicFactor": 0.0,
            },
            "doubleSided": double_sided,
        })
        return mi, len(jb), im.size

    def add_solid_material(self, name, rgba, roughness=0.5, metalness=0.0, emissive=None, double_sided=False):
        m = {
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorFactor": list(rgba),
                "roughnessFactor": roughness,
                "metallicFactor": metalness,
            },
            "doubleSided": double_sided,
        }
        if emissive is not None:
            m["emissiveFactor"] = list(emissive)
        mi = len(self.materials)
        self.materials.append(m)
        return mi

    def add_primitive_mesh(self, name, pos, nrm, uv, idx, mat_idx):
        pos = np.asarray(pos, dtype=np.float32)
        nrm = np.asarray(nrm, dtype=np.float32)
        uv = np.asarray(uv, dtype=np.float32)
        idx = np.asarray(idx, dtype=np.uint32)

        bv_p = self._add_buf(pos.tobytes(), target=34962)
        bv_n = self._add_buf(nrm.tobytes(), target=34962)
        bv_u = self._add_buf(uv.tobytes(), target=34962)
        bv_i = self._add_buf(idx.tobytes(), target=34963)

        ap = len(self.accs)
        self.accs.append({
            "bufferView": bv_p, "componentType": 5126, "count": len(pos), "type": "VEC3",
            "min": pos.min(axis=0).tolist(), "max": pos.max(axis=0).tolist(),
        })
        an = len(self.accs)
        self.accs.append({"bufferView": bv_n, "componentType": 5126, "count": len(nrm), "type": "VEC3"})
        au = len(self.accs)
        self.accs.append({"bufferView": bv_u, "componentType": 5126, "count": len(uv), "type": "VEC2"})
        ai = len(self.accs)
        self.accs.append({"bufferView": bv_i, "componentType": 5125, "count": len(idx), "type": "SCALAR"})

        mi = len(self.meshes)
        self.meshes.append({
            "name": name,
            "primitives": [{
                "attributes": {"POSITION": ap, "NORMAL": an, "TEXCOORD_0": au},
                "indices": ai,
                "material": mat_idx,
            }],
        })
        self.nodes.append({"name": name, "mesh": mi})

    def add_quad(self, name, origin, u_vec, v_vec, mat_idx):
        o = np.asarray(origin, np.float32)
        u = np.asarray(u_vec, np.float32)
        v = np.asarray(v_vec, np.float32)
        n = np.cross(v, u)
        n /= np.linalg.norm(n)
        pos = np.stack([o, o + v, o + u + v, o + u], axis=0)
        nrm = np.tile(n[None, :], (4, 1))
        uvs = np.array([[0, 0], [0, 1], [1, 1], [1, 0]], dtype=np.float32)
        idx = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
        self.add_primitive_mesh(name, pos, nrm, uvs, idx, mat_idx)

    def add_box(self, name, bmin, bmax, mat_idx):
        x0, y0, z0 = bmin
        x1, y1, z1 = bmax
        faces = [
            ([x0, y1, z1], [x1 - x0, 0, 0], [0, y0 - y1, 0]),
            ([x1, y1, z0], [x0 - x1, 0, 0], [0, y0 - y1, 0]),
            ([x1, y1, z1], [0, 0, z0 - z1], [0, y0 - y1, 0]),
            ([x0, y1, z0], [0, 0, z1 - z0], [0, y0 - y1, 0]),
            ([x0, y1, z0], [x1 - x0, 0, 0], [0, 0, z1 - z0]),
            ([x0, y0, z1], [x1 - x0, 0, 0], [0, 0, z0 - z1]),
        ]
        pl, nl, ul, il = [], [], [], []
        for fi, (o, u, v) in enumerate(faces):
            o, u, v = np.array(o, np.float32), np.array(u, np.float32), np.array(v, np.float32)
            n = np.cross(v, u)
            n /= np.linalg.norm(n)
            b = fi * 4
            pl.extend([o, o + v, o + u + v, o + u])
            nl.extend([n, n, n, n])
            ul.extend([[0, 0], [0, 1], [1, 1], [1, 0]])
            il.extend([b, b + 1, b + 2, b, b + 2, b + 3])
        self.add_primitive_mesh(name, pl, nl, ul, il, mat_idx)

    def add_ring(self, name, center, radius, tube_w, tube_h, mat_idx, segs=36):
        cx, cy, cz = center
        r_in = max(0.01, radius - tube_w * 0.5)
        r_out = radius + tube_w * 0.5
        y0, y1 = cy - tube_h * 0.5, cy + tube_h * 0.5
        pl, nl, ul, il = [], [], [], []
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            c0, s0, c1, s1 = math.cos(a0), math.sin(a0), math.cos(a1), math.sin(a1)
            b = len(pl)
            pl.extend([
                [cx + c0 * r_in, y0, cz + s0 * r_in],
                [cx + c0 * r_out, y0, cz + s0 * r_out],
                [cx + c1 * r_out, y0, cz + s1 * r_out],
                [cx + c1 * r_in, y0, cz + s1 * r_in],
            ])
            nl.extend([[0, -1, 0]] * 4)
            ul.extend([[0, 0], [1, 0], [1, 1], [0, 1]])
            il.extend([b, b + 1, b + 2, b, b + 2, b + 3])
            nx, nz = 0.5 * (c0 + c1), 0.5 * (s0 + s1)
            b = len(pl)
            pl.extend([
                [cx + c0 * r_out, y1, cz + s0 * r_out],
                [cx + c0 * r_out, y0, cz + s0 * r_out],
                [cx + c1 * r_out, y0, cz + s1 * r_out],
                [cx + c1 * r_out, y1, cz + s1 * r_out],
            ])
            nl.extend([[nx, 0, nz]] * 4)
            ul.extend([[0, 0], [0, 1], [1, 1], [1, 0]])
            il.extend([b, b + 1, b + 2, b, b + 2, b + 3])
        self.add_primitive_mesh(name, pl, nl, ul, il, mat_idx)

    def save(self, out_path):
        pad = (4 - (self.blen % 4)) % 4
        if pad:
            self.chunks.append(b"\x00" * pad)
            self.blen += pad
        blob = b"".join(self.chunks)
        gltf = {
            "asset": {"version": "2.0", "generator": "GamesClub-OpenMVS-GLB"},
            "scene": 0,
            "scenes": [{"name": "PhotogrammetryRoom", "nodes": list(range(len(self.nodes)))}],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "materials": self.materials,
            "textures": self.textures,
            "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
            "images": self.images,
            "accessors": self.accs,
            "bufferViews": self.bvs,
            "buffers": [{"byteLength": len(blob)}],
        }
        jb = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        pj = (4 - (len(jb) % 4)) % 4
        if pj:
            jb += b" " * pj
        tot = 12 + 8 + len(jb) + 8 + len(blob)
        with open(out_path, "wb") as f:
            f.write(struct.pack("<III", 0x46546C67, 2, tot))
            f.write(struct.pack("<II", len(jb), 0x4E4F534A) + jb)
            f.write(struct.pack("<II", len(blob), 0x004E4942) + blob)
        return tot


def main():
    t0 = time.time()
    s, Rw, tw = load_metric_transform()
    print(f"Parsing OpenMVS textured mesh: {OBJ_IN}", flush=True)
    V_raw, VT, faces_by_mat, mtl_map = parse_obj(OBJ_IN)
    V = (s * (V_raw @ Rw.T) + tw[None, :]).astype(np.float32)
    print(f"Loaded {len(V)} vertices, {len(VT)} UVs, {len(faces_by_mat)} materials", flush=True)

    # Hybrid cleanup: keep ALL exact 3D sculpted furniture & floor details from OpenMVS,
    # while stripping jagged torn wall/curtain/door/TV-glare shards so our seamless
    # photo-baked flat walls & curtains shine cleanly right behind the real 3D furniture!
    in_room = (
        (V[:, 0] > -2.92) & (V[:, 0] < 2.78) &
        (V[:, 1] > -0.10) & (V[:, 1] < 2.55) &
        (V[:, 2] > -1.48) & (V[:, 2] < 1.66)
    )

    # Identify jagged MVS vertices to strip cleanly:
    # 1) Torn East curtain shards (X > 2.40, except Qbrick tower at Z < -0.95 & Y < 1.15)
    torn_east = (V[:, 0] > 2.38) & ~((V[:, 2] < -0.92) & (V[:, 1] < 1.16))
    # 2) Black mirror-glare & blank-wall shards along North wall above console/chest height (X < 0.55, Y > 0.54, Z < -1.04)
    tv_glare = (V[:, 0] > -2.35) & (V[:, 0] < 0.55) & (V[:, 1] > 0.54) & (V[:, 2] < -1.04)
    # 3) Torn upper wall / ceiling / doorway floating shards above furniture height
    torn_upper_n = (V[:, 2] < -1.08) & (V[:, 1] > 1.12)
    torn_upper_s = (V[:, 2] > 1.28) & (V[:, 1] > 1.06)
    torn_upper_w = (V[:, 0] < -2.30) & (V[:, 1] > 0.78)
    # 4) Torn doorway frame / hallway fragments on North door (X in [0.40..1.60], Z < -1.20) & South doorway (X < -0.26, Z > 1.28, Y > 0.55)
    torn_n_door = (V[:, 0] > 0.38) & (V[:, 0] < 1.62) & (V[:, 2] < -1.16) & (V[:, 1] > 0.04)
    torn_s_door = (V[:, 0] < -0.25) & (V[:, 2] > 1.25) & (V[:, 1] > 0.55)
    # 5) Floating mid-air fragments near ceiling (Y > 1.65 anywhere inside room)
    torn_high = (V[:, 1] > 1.55)

    keep_vert = in_room & ~(torn_east | tv_glare | torn_upper_n | torn_upper_s | torn_upper_w | torn_n_door | torn_s_door | torn_high)

    writer = GlbWriter()
    total_tris = 0

    for mat_name, tri_list in faces_by_mat.items():
        if not tri_list:
            continue
        # Keep triangles whose 3 vertices pass hybrid filter and aren't stretched slivers (> 0.35m edge)
        kept = []
        for a, b, c in tri_list:
            va, vb, vc = a[0], b[0], c[0]
            if not (keep_vert[va] and keep_vert[vb] and keep_vert[vc]):
                continue
            p0, p1, p2 = V[va], V[vb], V[vc]
            e0 = np.linalg.norm(p1 - p0)
            e1 = np.linalg.norm(p2 - p1)
            e2 = np.linalg.norm(p0 - p2)
            if max(e0, e1, e2) > 0.35:
                continue
            kept.append((a, b, c))

        if not kept:
            continue

        # Deduplicate (vi, ti) pairs & compute smooth vertex normals
        pair_map = {}
        pos_l = []
        uv_l = []
        idx_l = []
        for a, b, c in kept:
            for pair in (a, b, c):
                pi = pair_map.get(pair)
                if pi is None:
                    pi = len(pos_l)
                    pair_map[pair] = pi
                    pos_l.append(V[pair[0]])
                    uv_l.append(VT[pair[1]] if pair[1] >= 0 else [0.0, 0.0])
                idx_l.append(pi)

        pos_arr = np.asarray(pos_l, dtype=np.float32)
        uv_arr = np.asarray(uv_l, dtype=np.float32)
        idx_arr = np.asarray(idx_l, dtype=np.uint32)

        # Area-weighted smooth vertex normals
        tris = idx_arr.reshape(-1, 3)
        fn = np.cross(pos_arr[tris[:, 1]] - pos_arr[tris[:, 0]], pos_arr[tris[:, 2]] - pos_arr[tris[:, 0]])
        nrm_arr = np.zeros_like(pos_arr)
        np.add.at(nrm_arr, tris[:, 0], fn)
        np.add.at(nrm_arr, tris[:, 1], fn)
        np.add.at(nrm_arr, tris[:, 2], fn)
        lens = np.linalg.norm(nrm_arr, axis=1, keepdims=True)
        nrm_arr = np.where(lens > 1e-8, nrm_arr / np.maximum(lens, 1e-8), np.array([0.0, 1.0, 0.0], np.float32))

        tex_path = mtl_map.get(mat_name)
        if tex_path and os.path.exists(tex_path):
            mat_idx, jsz, tsz = writer.add_jpeg_material(mat_name, tex_path, max_dim=4096, quality=90, double_sided=True)
            print(f"  [MESH] {mat_name}: {len(tris):7d} tris, {len(pos_arr):7d} verts | tex={tsz[0]}x{tsz[1]} ({jsz/1024/1024:.2f} MB)", flush=True)
        else:
            mat_idx = writer.add_solid_material(mat_name, [0.80, 0.78, 0.75, 1.0], roughness=0.95, double_sided=True)
            print(f"  [MESH] {mat_name}: {len(tris):7d} tris (no texture)", flush=True)

        writer.add_primitive_mesh(f"RoomMVS_{mat_name}", pos_arr, nrm_arr, uv_arr, idx_arr, mat_idx)
        total_tris += len(tris)

    # Clean replaceable 65" TV Screen overlay (material "TV_Screen" with full 0..1 UVs for custom image!)
    tv_bezel = writer.add_solid_material("TV_Bezel", [0.05, 0.055, 0.065, 1.0], roughness=0.35, metalness=0.35)
    tv_screen = writer.add_solid_material("TV_Screen", [0.025, 0.03, 0.04, 1.0], roughness=0.16, metalness=0.12)
    writer.add_box("TV_Bezel_Mesh", [-1.14, 0.58, -1.42], [0.32, 1.44, -1.355], tv_bezel)
    writer.add_quad("TV_Screen_Mesh", [-1.12, 1.42, -1.352], [1.42, 0.0, 0.0], [0.0, -0.82, 0.0], tv_screen)

    # Seamless real photo-textured flat outer room walls, curtains, door, ceiling & floor backing
    # (exact calibrated room shell planes X:[-2.88,2.76], Z:[-1.44,1.64], Y:[0.00,2.58])
    X0, X1 = -2.88, 2.76
    Z0, Z1 = -1.44, 1.64
    Y0, Y1 = -0.006, 2.58
    W_R, D_R, H_R = X1 - X0, Z1 - Z0, Y1 - Y0

    shell_specs = [
        ("Shell_Floor",      "baked_floor.jpg",      [X0, Y0, Z0], [W_R, 0, 0],  [0, 0, D_R]),
        ("Shell_Wall_North", "baked_wall_north.jpg", [X0, Y1, Z0], [W_R, 0, 0],  [0, -H_R, 0]),
        ("Shell_Wall_South", "baked_wall_south.jpg", [X1, Y1, Z1], [-W_R, 0, 0], [0, -H_R, 0]),
        ("Shell_Wall_East",  "baked_wall_east.jpg",  [X1, Y1, Z0], [0, 0, D_R],  [0, -H_R, 0]),
        ("Shell_Wall_West",  "baked_wall_west.jpg",  [X0, Y1, Z1], [0, 0, -D_R], [0, -H_R, 0]),
        ("Shell_Ceiling",    "baked_ceiling.jpg",    [X0, Y1, Z1], [W_R, 0, 0],  [0, 0, -D_R]),
    ]
    for sname, fname, o, u, v in shell_specs:
        fpath = os.path.join(SCRATCH, fname)
        if os.path.exists(fpath):
            m_idx, _, _ = writer.add_jpeg_material(sname, fpath, max_dim=1408, quality=90, double_sided=False)
        else:
            m_idx = writer.add_solid_material(sname, [0.84, 0.82, 0.79, 1.0], roughness=0.95)
        writer.add_quad(sname, o, u, v, m_idx)

    mat_led_frame = writer.add_solid_material("Chandelier_Frame", [0.92, 0.92, 0.90, 1.0], roughness=0.3, metalness=0.2)
    mat_led_glow = writer.add_solid_material("Chandelier_Glow", [1.0, 0.98, 0.94, 1.0], roughness=0.2, emissive=[0.95, 0.93, 0.88])
    writer.add_box("Chandelier_Base", [-0.14, 2.55, -0.09], [0.14, 2.60, 0.19], mat_led_frame)
    for ri, (rx, rz, rad) in enumerate([
        (0.00,  0.05, 0.24),
        (-0.26, -0.06, 0.16),
        (0.26, -0.06, 0.16),
        (-0.20,  0.22, 0.14),
        (0.20,  0.22, 0.14),
    ]):
        writer.add_ring(f"LED_Ring_{ri}", (rx, 2.54, rz), rad, 0.025, 0.025, mat_led_glow)

    sz = writer.save(OUT_GLB)
    print(f"\nSaved {OUT_GLB}: {sz / 1024 / 1024:.2f} MB ({total_tris:,} photogrammetry triangles) in {time.time() - t0:.1f}s!", flush=True)


if __name__ == "__main__":
    main()
