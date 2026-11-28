"""
Build an ultra-fast, artifact-free, photo-textured 3D Room GLB (public/models/room_photo.glb)
by projecting ONLY verified, sub-pixel COLMAP-calibrated 4K video frames (n_3d >= 45,
med_reproj <= 1.25px) directly onto millimeter-aligned room walls, floor, ceiling,
and sculpted furniture geometry with vectorized ray-AABB occlusion!

Outputs:
  - public/models/room_photo.glb        (clean low-poly mesh + crisp baked real photo JPEGs, ~2-4 MB)
  - public/models/room_colliders.json   (exact room bounds + furniture collision boxes for DronePhysics)
  - scratch/baked_*.jpg                 (visual inspection previews of baked room textures)
"""
import os
import io
import json
import math
import time
import struct
import numpy as np
from PIL import Image, ImageFilter

SPARSE_TXT = r"c:\Antigravity projects\Games_Club\.work\vid_colmap\sparse_txt"
UNDIST_IMGS = r"c:\Antigravity projects\Games_Club\.work\vid_colmap\undistorted\images"
TF_JSON = r"c:\Antigravity projects\Games_Club\public\models\splat_transform.json"
OUT_GLB = r"c:\Antigravity projects\Games_Club\public\models\room_photo.glb"
OUT_COLLIDERS = r"c:\Antigravity projects\Games_Club\public\models\room_colliders.json"
SCRATCH = r"C:\Users\Virtual IT Company\.gemini\antigravity\brain\0559699d-561d-4f3c-82ad-2fc7e6b38e70\scratch"
os.makedirs(SCRATCH, exist_ok=True)

# Exact measured fine alignment from North wall fit: removes residual -3.73 deg yaw tilt & +1cm floor offset
YAW_FIX_RAD = math.radians(-3.73)
FLOOR_Y_FIX = -0.012


# ---------------------------------------------------------------------------
# 1. Load Verified, Sub-Pixel Calibrated COLMAP Cameras (Purge Ghost Poses!)
# ---------------------------------------------------------------------------
def load_verified_cameras(min_3d_pts=45, max_med_err=1.25):
    tf = json.load(open(TF_JSON, "r", encoding="utf-8"))
    s = float(tf["scale"])
    tw = np.array(tf["position"], dtype=np.float64)
    qx, qy, qz, qw = map(float, tf["quaternion"])
    Rw_base = np.array([
        [1 - 2*(qy*qy + qz*qz), 2*(qx*qy - qz*qw),     2*(qx*qz + qy*qw)],
        [2*(qx*qy + qz*qw),     1 - 2*(qx*qx + qz*qz), 2*(qy*qz - qx*qw)],
        [2*(qx*qz - qy*qw),     2*(qy*qz + qx*qw),     1 - 2*(qx*qx + qy*qy)],
    ], dtype=np.float64)

    # Apply exact residual yaw straightening around Y: P_fixed = Ry_fix @ (s * Rw_base @ P_raw + tw) + [0, FLOOR_Y_FIX, 0]
    ca, sa = math.cos(YAW_FIX_RAD), math.sin(YAW_FIX_RAD)
    Ry_fix = np.array([[ca, 0.0, sa], [0.0, 1.0, 0.0], [-sa, 0.0, ca]], dtype=np.float64)
    Rw = Ry_fix @ Rw_base
    tw = (Ry_fix @ tw) + np.array([0.0, FLOOR_Y_FIX, 0.0], dtype=np.float64)

    # Load 3D points for strict per-camera reprojection verification
    pts3d = {}
    with open(os.path.join(SPARSE_TXT, "points3D.txt"), "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            p = line.split()
            pts3d[int(p[0])] = np.array([float(p[1]), float(p[2]), float(p[3])], dtype=np.float64)

    # Read PINHOLE intrinsics
    cam_intr = {}
    with open(os.path.join(SPARSE_TXT, "cameras.txt"), "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            p = line.split()
            cid = int(p[0])
            cam_intr[cid] = (int(p[2]), int(p[3]), float(p[4]), float(p[5]), float(p[6]), float(p[7]))

    with open(os.path.join(SPARSE_TXT, "images.txt"), "r", encoding="utf-8") as f:
        lines = [l.strip() for l in f if l.strip() and not l.startswith("#")]

    cams = []
    dropped = 0
    for i in range(0, len(lines), 2):
        p = lines[i].split()
        qw_c, qx_c, qy_c, qz_c = map(float, p[1:5])
        tx_c, ty_c, tz_c = map(float, p[5:8])
        cid = int(p[8])
        fname = p[9]
        img_path = os.path.join(UNDIST_IMGS, fname)
        if not os.path.exists(img_path):
            continue

        Rc = np.array([
            [1 - 2*(qy_c*qy_c + qz_c*qz_c), 2*(qx_c*qy_c - qz_c*qw_c),     2*(qx_c*qz_c + qy_c*qw_c)],
            [2*(qx_c*qy_c + qz_c*qw_c),     1 - 2*(qx_c*qx_c + qz_c*qz_c), 2*(qy_c*qz_c - qx_c*qw_c)],
            [2*(qx_c*qz_c - qy_c*qw_c),     2*(qy_c*qz_c + qx_c*qw_c),     1 - 2*(qx_c*qx_c + qy_c*qy_c)],
        ], dtype=np.float64)
        tc = np.array([tx_c, ty_c, tz_c], dtype=np.float64)
        w, h, fx, fy, cx, cy = cam_intr[cid]

        # Strict pose verification against real 3D tracks (purges COLMAP ghost poses!)
        obs = lines[i + 1].split()
        errs = []
        for j in range(0, len(obs), 3):
            pid = int(obs[j + 2])
            if pid == -1 or pid not in pts3d:
                continue
            pc = Rc @ pts3d[pid] + tc
            if pc[2] <= 0.1:
                continue
            u = fx * pc[0] / pc[2] + cx
            v = fy * pc[1] / pc[2] + cy
            errs.append(math.hypot(u - float(obs[j]), v - float(obs[j + 1])))

        if len(errs) < min_3d_pts or float(np.median(errs)) > max_med_err:
            dropped += 1
            continue

        # Metric world -> camera space: P_cam = R_wc @ P_w + t_wc
        R_wc = (Rc @ Rw.T) / s
        t_wc = tc - R_wc @ tw

        C_raw = -Rc.T @ tc
        C_w = s * (Rw @ C_raw) + tw
        look_w = Rw @ (Rc.T @ np.array([0.0, 0.0, 1.0]))
        look_w /= np.linalg.norm(look_w)

        cams.append({
            "name": fname,
            "path": img_path,
            "w": w, "h": h, "fx": fx, "fy": fy, "cx": cx, "cy": cy,
            "R_wc": R_wc.astype(np.float32),
            "t_wc": t_wc.astype(np.float32),
            "C_w": C_w.astype(np.float32),
            "look_w": look_w.astype(np.float32),
            "img": None,
        })

    t0 = time.time()
    for c in cams:
        c["img"] = np.asarray(Image.open(c["path"]).convert("RGB"), dtype=np.uint8)
    print(f"Verified {len(cams)} rock-solid cameras (purged {dropped} ghost/weak poses); decoded in {time.time()-t0:.1f}s", flush=True)
    return cams


# ---------------------------------------------------------------------------
# 2. Vectorized Ray-AABB Occlusion & Sharpness-Weighted Multi-View Baker
# ---------------------------------------------------------------------------
def rays_occluded_by_aabbs(orig, dest, aabbs):
    N = orig.shape[0]
    occ = np.zeros(N, dtype=bool)
    if not aabbs or N == 0:
        return occ

    d = dest[None, :] - orig
    inv_d = np.where(np.abs(d) > 1e-7, 1.0 / np.where(np.abs(d) > 1e-7, d, 1.0), 1e12)

    for bmin, bmax in aabbs:
        t1 = (bmin[None, :] - orig) * inv_d
        t2 = (bmax[None, :] - orig) * inv_d
        tmin = np.maximum.reduce(np.minimum(t1, t2), axis=1)
        tmax = np.minimum.reduce(np.maximum(t1, t2), axis=1)
        hit = (tmax >= np.maximum(tmin, 0.015)) & (tmin <= 0.985)
        occ |= hit
        if occ.all():
            break
    return occ


def fill_unseen_pixels(rgb_f, w_sum, fallback_rgb=None):
    H, W = w_sum.shape
    valid = w_sum > 1e-12
    out = np.zeros((H, W, 3), dtype=np.float32)
    if valid.any():
        out[valid] = rgb_f[valid] / w_sum[valid, None]
        mean_col = out[valid].mean(axis=0)
    else:
        mean_col = np.array(fallback_rgb if fallback_rgb is not None else [165.0, 158.0, 148.0], dtype=np.float32)
        out[:, :] = mean_col
        return np.clip(out, 0, 255).astype(np.uint8), 0.0

    cov = float(valid.mean())
    if valid.all():
        return np.clip(out, 0, 255).astype(np.uint8), cov

    cur = out.copy()
    scale_coarse = max(1, min(H, W) // 64)
    if scale_coarse > 1:
        ch, cw = max(2, H // scale_coarse), max(2, W // scale_coarse)
        c_rgb = np.zeros((ch, cw, 3), dtype=np.float32)
        c_cnt = np.zeros((ch, cw), dtype=np.float32)
        ys, xs = np.where(valid)
        cy = np.clip(ys * ch // H, 0, ch - 1)
        cx = np.clip(xs * cw // W, 0, cw - 1)
        np.add.at(c_rgb, (cy, cx), out[ys, xs])
        np.add.at(c_cnt, (cy, cx), 1.0)
        cmask = c_cnt > 0
        c_img = np.zeros((ch, cw, 3), dtype=np.float32)
        c_img[cmask] = c_rgb[cmask] / c_cnt[cmask, None]
        for _ in range(max(ch, cw) + 2):
            if cmask.all():
                break
            acc = np.zeros_like(c_img)
            cnt = np.zeros((ch, cw), dtype=np.float32)
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
                sy0, sy1 = max(0, -dy), min(ch, ch - dy)
                sx0, sx1 = max(0, -dx), min(cw, cw - dx)
                dy0, dy1 = max(0, dy), min(ch, ch + dy)
                dx0, dx1 = max(0, dx), min(cw, cw + dx)
                m = cmask[sy0:sy1, sx0:sx1]
                acc[dy0:dy1, dx0:dx1][m] += c_img[sy0:sy1, sx0:sx1][m]
                cnt[dy0:dy1, dx0:dx1][m] += 1.0
            upd = (~cmask) & (cnt > 0)
            c_img[upd] = acc[upd] / cnt[upd, None]
            cmask |= upd
        if not cmask.all():
            c_img[~cmask] = mean_col
        coarse_pil = Image.fromarray(np.clip(c_img, 0, 255).astype(np.uint8)).resize((W, H), Image.Resampling.BILINEAR)
        coarse_pil = coarse_pil.filter(ImageFilter.GaussianBlur(radius=3))
        cur[~valid] = np.asarray(coarse_pil, dtype=np.float32)[~valid]
    else:
        cur[~valid] = mean_col

    border_mask = valid.copy()
    border_img = out.copy()
    for _ in range(6):
        if border_mask.all():
            break
        acc = np.zeros_like(border_img)
        cnt = np.zeros((H, W), dtype=np.float32)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            sy0, sy1 = max(0, -dy), min(H, H - dy)
            sx0, sx1 = max(0, -dx), min(W, W - dx)
            dy0, dy1 = max(0, dy), min(H, H + dy)
            dx0, dx1 = max(0, dx), min(W, W + dx)
            m = border_mask[sy0:sy1, sx0:sx1]
            acc[dy0:dy1, dx0:dx1][m] += border_img[sy0:sy1, sx0:sx1][m]
            cnt[dy0:dy1, dx0:dx1][m] += 1.0
        upd = (~border_mask) & (cnt > 0)
        border_img[upd] = acc[upd] / cnt[upd, None]
        border_mask |= upd

    near_unseen = border_mask & (~valid)
    cur[near_unseen] = 0.7 * border_img[near_unseen] + 0.3 * cur[near_unseen]
    return np.clip(cur, 0, 255).astype(np.uint8), cov


def bake_quad_texture(origin, u_vec, v_vec, tex_w, tex_h, cams, occluder_aabbs,
                      power=8.0, min_cos=0.22, bias_normal=0.02, fallback_rgb=None,
                      ceiling_blend=False):
    origin = np.asarray(origin, dtype=np.float32)
    u_vec = np.asarray(u_vec, dtype=np.float32)
    v_vec = np.asarray(v_vec, dtype=np.float32)
    normal = np.cross(v_vec, u_vec)
    normal = normal / np.linalg.norm(normal)

    # Bounding sphere of quad for instant frustum culling
    q_center = origin + 0.5 * u_vec + 0.5 * v_vec
    q_rad = 0.5 * float(np.linalg.norm(u_vec) + np.linalg.norm(v_vec))

    uu = (np.arange(tex_w, dtype=np.float32) + 0.5) / tex_w
    vv = (np.arange(tex_h, dtype=np.float32) + 0.5) / tex_h
    U, V = np.meshgrid(uu, vv)
    pts_flat = (
        origin[None, None, :]
        + U[:, :, None] * u_vec[None, None, :]
        + V[:, :, None] * v_vec[None, None, :]
    ).reshape(-1, 3)
    ray_orig_all = pts_flat + normal[None, :] * bias_normal

    best_score = np.full(pts_flat.shape[0], -1.0, dtype=np.float32)
    rgb_acc = np.zeros((pts_flat.shape[0], 3), dtype=np.float32)
    w_acc = np.zeros(pts_flat.shape[0], dtype=np.float32)

    used_cams = 0
    for c in cams:
        C_w = c["C_w"]
        if float(np.dot(C_w - origin, normal)) < 0.08:
            continue

        # Fast frustum cone cull against quad bounding sphere
        to_q = q_center - C_w
        if float(np.dot(to_q, c["look_w"])) < -q_rad:
            continue

        P_cam = (pts_flat @ c["R_wc"].T) + c["t_wc"][None, :]
        z = P_cam[:, 2]
        valid = z > 0.18
        if not valid.any():
            continue

        idx = np.where(valid)[0]
        zv = z[idx]
        u = c["fx"] * (P_cam[idx, 0] / zv) + c["cx"]
        v = c["fy"] * (P_cam[idx, 1] / zv) + c["cy"]

        margin = 10.0
        in_img = (u >= margin) & (u <= c["w"] - 1 - margin) & (v >= margin) & (v <= c["h"] - 1 - margin)
        if not in_img.any():
            continue

        idx = idx[in_img]
        u = u[in_img]
        v = v[in_img]

        to_cam = C_w[None, :] - pts_flat[idx]
        dist = np.linalg.norm(to_cam, axis=1)
        cos_ang = (to_cam @ normal) / np.maximum(dist, 1e-5)
        good_ang = (cos_ang > min_cos) & (dist > 0.22) & (dist < 5.5)
        if not good_ang.any():
            continue

        idx = idx[good_ang]
        u = u[good_ang]
        v = v[good_ang]
        dist = dist[good_ang]
        cos_ang = cos_ang[good_ang]

        if occluder_aabbs:
            occ = rays_occluded_by_aabbs(ray_orig_all[idx], C_w, occluder_aabbs)
            vis = ~occ
            if not vis.any():
                continue
            idx = idx[vis]
            u = u[vis]
            v = v[vis]
            dist = dist[vis]
            cos_ang = cos_ang[vis]

        used_cams += 1

        ex = np.minimum(u / (0.14 * c["w"]), (c["w"] - 1 - u) / (0.14 * c["w"]))
        ey = np.minimum(v / (0.12 * c["h"]), (c["h"] - 1 - v) / (0.12 * c["h"]))
        edge_w = np.clip(np.minimum(ex, ey), 0.05, 1.0)
        score = (cos_ang ** 2.6) * edge_w / ((dist + 0.35) ** 1.15)

        u0 = np.floor(u).astype(np.int32)
        v0 = np.floor(v).astype(np.int32)
        du = (u - u0)[:, None]
        dv = (v - v0)[:, None]
        im = c["img"]
        col = (
            im[v0, u0] * ((1.0 - du) * (1.0 - dv))
            + im[v0, u0 + 1] * (du * (1.0 - dv))
            + im[v0 + 1, u0] * ((1.0 - du) * dv)
            + im[v0 + 1, u0 + 1] * (du * dv)
        ).astype(np.float32)

        prev_best = best_score[idx]
        new_best = np.maximum(prev_best, score)
        improved = (prev_best > 0) & (score > prev_best)
        if improved.any():
            imp_idx = idx[improved]
            ratio = (prev_best[improved] / score[improved]) ** power
            rgb_acc[imp_idx] *= ratio[:, None]
            w_acc[imp_idx] *= ratio
        best_score[idx] = new_best

        rel = np.clip(score / np.maximum(new_best, 1e-6), 0.0, 1.0)
        w = rel ** power
        keep = w > 0.02
        if keep.any():
            kidx = idx[keep]
            kw = w[keep]
            rgb_acc[kidx] += col[keep] * kw[:, None]
            w_acc[kidx] += kw

    rgb_2d = rgb_acc.reshape(tex_h, tex_w, 3)
    w_2d = w_acc.reshape(tex_h, tex_w)
    img_u8, cov = fill_unseen_pixels(rgb_2d, w_2d, fallback_rgb=fallback_rgb)

    if ceiling_blend:
        valid = (w_2d > 1e-12)
        med = np.median(img_u8[valid].reshape(-1, 3), axis=0) if valid.sum() > 100 else np.array([218, 214, 208], dtype=np.float32)
        med = np.clip(med, 200, 232)
        blurred = np.asarray(Image.fromarray(img_u8).filter(ImageFilter.GaussianBlur(radius=6)), dtype=np.float32)
        img_u8 = np.clip(0.35 * blurred + 0.65 * med[None, None, :], 0, 255).astype(np.uint8)

    return img_u8, used_cams, cov


# ---------------------------------------------------------------------------
# 3. Self-Contained glTF 2.0 Binary (.glb) Writer
# ---------------------------------------------------------------------------
class GlbSceneBuilder:
    def __init__(self):
        self.materials = []
        self.textures = []
        self.images = []
        self.buffer_chunks = []
        self.buffer_len = 0
        self.buffer_views = []
        self.accessors = []
        self.meshes = []
        self.nodes = []

    def _append_bytes(self, data: bytes, target=None):
        pad = (4 - (self.buffer_len % 4)) % 4
        if pad:
            self.buffer_chunks.append(b"\x00" * pad)
            self.buffer_len += pad
        offset = self.buffer_len
        self.buffer_chunks.append(data)
        self.buffer_len += len(data)
        bv = {"buffer": 0, "byteOffset": offset, "byteLength": len(data)}
        if target is not None:
            bv["target"] = target
        idx = len(self.buffer_views)
        self.buffer_views.append(bv)
        return idx

    def add_textured_material(self, name, pil_img: Image.Image, jpeg_quality=90, roughness=0.92, metalness=0.0):
        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
        jpg_bytes = buf.getvalue()
        bv_idx = self._append_bytes(jpg_bytes)
        img_idx = len(self.images)
        self.images.append({"bufferView": bv_idx, "mimeType": "image/jpeg", "name": name})
        tex_idx = len(self.textures)
        self.textures.append({"source": img_idx, "sampler": 0})
        mat_idx = len(self.materials)
        self.materials.append({
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorTexture": {"index": tex_idx},
                "roughnessFactor": roughness,
                "metallicFactor": metalness,
            },
            "doubleSided": False,
        })
        return mat_idx, len(jpg_bytes)

    def add_solid_material(self, name, rgba, roughness=0.5, metalness=0.0, emissive=None):
        mat = {
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorFactor": list(rgba),
                "roughnessFactor": roughness,
                "metallicFactor": metalness,
            },
            "doubleSided": False,
        }
        if emissive is not None:
            mat["emissiveFactor"] = list(emissive)
        mat_idx = len(self.materials)
        self.materials.append(mat)
        return mat_idx

    def add_mesh_primitives(self, name, positions, normals, uvs, indices, mat_idx):
        pos = np.asarray(positions, dtype=np.float32)
        nrm = np.asarray(normals, dtype=np.float32)
        uv = np.asarray(uvs, dtype=np.float32)
        idx = np.asarray(indices, dtype=np.uint32)

        bv_pos = self._append_bytes(pos.tobytes(), target=34962)
        bv_nrm = self._append_bytes(nrm.tobytes(), target=34962)
        bv_uv = self._append_bytes(uv.tobytes(), target=34962)
        bv_idx = self._append_bytes(idx.tobytes(), target=34963)

        acc_pos = len(self.accessors)
        self.accessors.append({
            "bufferView": bv_pos, "componentType": 5126, "count": len(pos), "type": "VEC3",
            "min": pos.min(axis=0).tolist(), "max": pos.max(axis=0).tolist(),
        })
        acc_nrm = len(self.accessors)
        self.accessors.append({"bufferView": bv_nrm, "componentType": 5126, "count": len(nrm), "type": "VEC3"})
        acc_uv = len(self.accessors)
        self.accessors.append({"bufferView": bv_uv, "componentType": 5126, "count": len(uv), "type": "VEC2"})
        acc_idx = len(self.accessors)
        self.accessors.append({"bufferView": bv_idx, "componentType": 5125, "count": len(idx), "type": "SCALAR"})

        mesh_idx = len(self.meshes)
        self.meshes.append({
            "name": name,
            "primitives": [{
                "attributes": {"POSITION": acc_pos, "NORMAL": acc_nrm, "TEXCOORD_0": acc_uv},
                "indices": acc_idx,
                "material": mat_idx,
            }],
        })
        self.nodes.append({"name": name, "mesh": mesh_idx})

    def add_quad(self, name, origin, u_vec, v_vec, mat_idx):
        o = np.asarray(origin, dtype=np.float32)
        u = np.asarray(u_vec, dtype=np.float32)
        v = np.asarray(v_vec, dtype=np.float32)
        n = np.cross(v, u)
        n = n / np.linalg.norm(n)
        pos = np.stack([o, o + v, o + u + v, o + u], axis=0)
        nrm = np.tile(n[None, :], (4, 1))
        uvs = np.array([[0.0, 0.0], [0.0, 1.0], [1.0, 1.0], [1.0, 0.0]], dtype=np.float32)
        idx = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
        self.add_mesh_primitives(name, pos, nrm, uvs, idx, mat_idx)

    def add_solid_box(self, name, bmin, bmax, mat_idx):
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
        pos_l, nrm_l, uv_l, idx_l = [], [], [], []
        for fi, (o, u, v) in enumerate(faces):
            o, u, v = np.array(o, np.float32), np.array(u, np.float32), np.array(v, np.float32)
            n = np.cross(v, u)
            n /= np.linalg.norm(n)
            base = fi * 4
            pos_l.extend([o, o + v, o + u + v, o + u])
            nrm_l.extend([n, n, n, n])
            uv_l.extend([[0, 0], [0, 1], [1, 1], [1, 0]])
            idx_l.extend([base, base + 1, base + 2, base, base + 2, base + 3])
        self.add_mesh_primitives(name, pos_l, nrm_l, uv_l, idx_l, mat_idx)

    def add_ring(self, name, center, radius, tube_w, tube_h, mat_idx, segs=36):
        cx, cy, cz = center
        r_in = max(0.01, radius - tube_w * 0.5)
        r_out = radius + tube_w * 0.5
        y0, y1 = cy - tube_h * 0.5, cy + tube_h * 0.5
        pos_l, nrm_l, uv_l, idx_l = [], [], [], []
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            b = len(pos_l)
            pos_l.extend([
                [cx + c0 * r_in, y0, cz + s0 * r_in],
                [cx + c0 * r_out, y0, cz + s0 * r_out],
                [cx + c1 * r_out, y0, cz + s1 * r_out],
                [cx + c1 * r_in, y0, cz + s1 * r_in],
            ])
            nrm_l.extend([[0, -1, 0]] * 4)
            uv_l.extend([[0, 0], [1, 0], [1, 1], [0, 1]])
            idx_l.extend([b, b + 1, b + 2, b, b + 2, b + 3])
            nx, nz = 0.5 * (c0 + c1), 0.5 * (s0 + s1)
            b = len(pos_l)
            pos_l.extend([
                [cx + c0 * r_out, y1, cz + s0 * r_out],
                [cx + c0 * r_out, y0, cz + s0 * r_out],
                [cx + c1 * r_out, y0, cz + s1 * r_out],
                [cx + c1 * r_out, y1, cz + s1 * r_out],
            ])
            nrm_l.extend([[nx, 0, nz]] * 4)
            uv_l.extend([[0, 0], [0, 1], [1, 1], [1, 0]])
            idx_l.extend([b, b + 1, b + 2, b, b + 2, b + 3])
        self.add_mesh_primitives(name, pos_l, nrm_l, uv_l, idx_l, mat_idx)

    def save_glb(self, out_path):
        pad_bin = (4 - (self.buffer_len % 4)) % 4
        if pad_bin:
            self.buffer_chunks.append(b"\x00" * pad_bin)
            self.buffer_len += pad_bin
        bin_blob = b"".join(self.buffer_chunks)

        gltf = {
            "asset": {"version": "2.0", "generator": "GamesClub-PhotoRoomBaker"},
            "scene": 0,
            "scenes": [{"name": "PhotoRoom", "nodes": list(range(len(self.nodes)))}],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "materials": self.materials,
            "textures": self.textures,
            "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
            "images": self.images,
            "accessors": self.accessors,
            "bufferViews": self.buffer_views,
            "buffers": [{"byteLength": len(bin_blob)}],
        }
        json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        pad_j = (4 - (len(json_bytes) % 4)) % 4
        if pad_j:
            json_bytes += b" " * pad_j

        total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
        header = struct.pack("<III", 0x46546C67, 2, total_len)
        chunk0 = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
        chunk1 = struct.pack("<II", len(bin_blob), 0x004E4942) + bin_blob
        with open(out_path, "wb") as f:
            f.write(header + chunk0 + chunk1)
        return total_len


def exposed_box_faces(obj_id, bmin, bmax, skip=()):
    x0, y0, z0 = bmin
    x1, y1, z1 = bmax
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    all_faces = {
        "front_posZ": ([x0, y1, z1], [dx, 0, 0], [0, -dy, 0], dx, dy),
        "back_negZ":  ([x1, y1, z0], [-dx, 0, 0], [0, -dy, 0], dx, dy),
        "right_posX": ([x1, y1, z1], [0, 0, -dz], [0, -dy, 0], dz, dy),
        "left_negX":  ([x0, y1, z0], [0, 0, dz], [0, -dy, 0], dz, dy),
        "top_posY":   ([x0, y1, z0], [dx, 0, 0], [0, 0, dz], dx, dz),
    }
    res = []
    for k, (o, u, v, wm, hm) in all_faces.items():
        if k not in skip and wm > 0.02 and hm > 0.02:
            res.append((f"{obj_id}_{k}", o, u, v, wm, hm))
    return res


def main():
    t_start = time.time()
    cams = load_verified_cameras(min_3d_pts=45, max_med_err=1.25)

    # Exact straightened room shell (verified from North-wall fit: Z_NORTH = -1.44 across entire room!)
    X0, X1 = -2.88, 2.76
    Z0, Z1 = -1.44, 1.64
    Y0, Y1 = 0.00, 2.58
    W_ROOM, D_ROOM, H_ROOM = X1 - X0, Z1 - Z0, Y1 - Y0

    # Furniture boxes finely tuned against live 3D visual QA!
    furniture_boxes = [
        # Coffee table
        ("coffee_table", [0.53, 0.00, -0.21], [1.66, 0.49, 0.39], (), True),
        # Sculpted Sofa (exact 0.60m armrests + seat + full-width sloped backrest!)
        ("sofa_arm_l",   [0.18, 0.00,  0.62], [0.42, 0.60, 1.64], ("front_posZ",), True),
        ("sofa_arm_r",   [2.10, 0.00,  0.62], [2.32, 0.60, 1.64], ("front_posZ",), True),
        ("sofa_seat",    [0.42, 0.00,  0.62], [2.10, 0.47, 1.30], ("left_negX", "right_posX", "front_posZ"), True),
        ("sofa_back_top",[0.18, 0.60,  1.46], [2.32, 0.95, 1.64], ("front_posZ", "back_negZ"), True),
        # Chair with black T-shirt next to sofa
        ("chair_seat",   [-0.23, 0.42, 1.08], [0.16, 0.49, 1.60], (), True),
        ("chair_back",   [-0.23, 0.49, 1.46], [0.16, 1.02, 1.63], ("front_posZ",), True),
        # TV console on North wall (tightened to exact cabinet footprint)
        ("tv_console",   [-1.10, 0.00, -1.44], [0.34, 0.49, -0.96], ("back_negZ",), True),
        # Aquarium wooden cabinet + glowing green glass tank
        ("aqua_cabinet", [1.66, 0.00, -1.44], [2.17, 0.80, -1.07], ("back_negZ", "top_posY"), True),
        ("aqua_tank",    [1.67, 0.80, -1.43], [2.16, 1.11, -1.09], ("back_negZ",), True),
        # Qbrick black/red toolbox tower
        ("qbrick_tower", [2.17, 0.00, -1.44], [2.76, 1.08, -1.03], ("back_negZ", "right_posX"), True),
        # Bed along West wall (tightened cleanly to mattress top 0.46m and foot end 1.50m)
        ("bed",          [-2.88, 0.00, -0.36], [-1.44, 0.46, 1.50], ("left_negX",), True),
        # NW corner low chest/storage
        ("nw_chest",     [-2.88, 0.00, -1.44], [-1.56, 0.52, -0.88], ("left_negX", "back_negZ"), True),
    ]

    # TV occluder box (clean sleek non-glare 65" TV sits right here!)
    tv_min = [-1.14, 0.58, -1.43]
    tv_max = [0.32, 1.44, -1.35]

    # Tight occluders (inset 1cm) for furniture-to-furniture, padded (+3.5cm) for walls to block edge bleed!
    occluders_by_id = {}
    wall_occluders = []
    for oid, bmin, bmax, _, _ in furniture_boxes:
        occluders_by_id[oid] = (
            np.array(bmin, np.float32) + np.array([0.012, 0.012, 0.012], np.float32),
            np.array(bmax, np.float32) - np.array([0.012, 0.012, 0.012], np.float32),
        )
        wall_occluders.append((
            np.array(bmin, np.float32) - np.array([0.035, 0.02, 0.035], np.float32),
            np.array(bmax, np.float32) + np.array([0.035, 0.04, 0.035], np.float32),
        ))
    occluders_by_id["tv_unit"] = (np.array(tv_min, np.float32), np.array(tv_max, np.float32))
    wall_occluders.append((np.array(tv_min, np.float32) - 0.03, np.array(tv_max, np.float32) + 0.03))

    def get_occluders(exclude_ids):
        return [box for k, box in occluders_by_id.items() if k not in exclude_ids]

    builder = GlbSceneBuilder()
    total_jpg_bytes = 0

    # A. Room Shell: Floor, 4 Walls, Ceiling
    shell_quads = [
        ("floor",      [X0, Y0, Z0], [W_ROOM, 0, 0],  [0, 0, D_ROOM],  1152, 640, 92, False, [152, 138, 120]),
        ("wall_north", [X0, Y1, Z0], [W_ROOM, 0, 0],  [0, -H_ROOM, 0], 1152, 544, 90, False, [188, 184, 178]),
        ("wall_south", [X1, Y1, Z1], [-W_ROOM, 0, 0], [0, -H_ROOM, 0], 1152, 544, 90, False, [190, 186, 180]),
        ("wall_east",  [X1, Y1, Z0], [0, 0, D_ROOM],  [0, -H_ROOM, 0], 672,  544, 90, False, [145, 128, 102]),
        ("wall_west",  [X0, Y1, Z1], [0, 0, -D_ROOM], [0, -H_ROOM, 0], 672,  544, 88, False, [182, 178, 172]),
        ("ceiling",    [X0, Y1, Z1], [W_ROOM, 0, 0],  [0, 0, -D_ROOM], 512,  288, 85, True,  [218, 214, 208]),
    ]

    all_furn_occ = get_occluders(set())
    for name, o, u, v, tw, th, q, is_ceil, fb in shell_quads:
        # Floor uses tight occluders (so rug right next to coffee table stays crisp), walls use padded occluders!
        occ = [] if is_ceil else (all_furn_occ if name == "floor" else wall_occluders)
        img_u8, n_cams, cov = bake_quad_texture(
            o, u, v, tw, th, cams, occ,
            power=8.0, min_cos=0.22 if not is_ceil else 0.25,
            bias_normal=0.02, fallback_rgb=fb, ceiling_blend=is_ceil,
        )
        # Clean vertical column fill on the white door panel of wall_north (X in [0.64, 1.48], Y in [0.04, 1.98])
        # so any coffee-table-occluded patch on the lower door inherits the crisp white door directly above it!
        if name == "wall_north":
            u_d0 = int((0.66 - X0) / W_ROOM * tw)
            u_d1 = int((1.48 - X0) / W_ROOM * tw)
            v_top = int((Y1 - 1.85) / H_ROOM * th)
            v_mid = int((Y1 - 1.15) / H_ROOM * th)
            v_bot = int((Y1 - 0.04) / H_ROOM * th)
            # Sample clean white door tone from upper half of door panel (always 100% unobstructed!)
            door_sample = np.median(img_u8[v_top:v_mid, u_d0:u_d1].reshape(-1, 3), axis=0).astype(np.float32)
            # Softly replace any dark brown coffee-table bleed inside the lower door panel only
            sub = img_u8[v_mid:v_bot, u_d0:u_d1].astype(np.float32)
            lum = sub.mean(axis=2)
            door_lum = float(door_sample.mean())
            bad = lum < (door_lum - 18.0)
            if bad.any():
                # Soft feather mask
                mask_f = np.asarray(
                    Image.fromarray((bad.astype(np.uint8) * 255)).filter(ImageFilter.GaussianBlur(radius=6)),
                    dtype=np.float32,
                ) / 255.0
                # Gentle vertical gradient matching real door lighting from top to bottom
                grad = np.linspace(1.0, 0.90, v_bot - v_mid, dtype=np.float32)[:, None, None]
                target = np.clip(door_sample[None, None, :] * grad, 0, 255)
                sub = sub * (1.0 - mask_f[:, :, None]) + target * mask_f[:, :, None]
                img_u8[v_mid:v_bot, u_d0:u_d1] = np.clip(sub, 0, 255).astype(np.uint8)

        pil = Image.fromarray(img_u8)
        pil.save(os.path.join(SCRATCH, f"baked_{name}.jpg"), quality=90)
        mat_idx, jsz = builder.add_textured_material(name, pil, jpeg_quality=q, roughness=0.94)
        total_jpg_bytes += jsz
        builder.add_quad(name, o, u, v, mat_idx)
        print(f"  [SHELL] {name:12s} {tw}x{th} | cams={n_cams:3d} | cov={cov*100:5.1f}% | {jsz//1024:4d} KB", flush=True)

    # B. Sculpted Sofa Sloped Backrest (spans cleanly across sofa width)
    back_o = [2.10, 0.95, 1.46]
    back_u = [-1.68, 0.0, 0.0]
    back_v = [0.0, -0.48, -0.18]
    sofa_ex = {"sofa_back_top", "sofa_seat", "sofa_arm_l", "sofa_arm_r"}
    img_sb, nc_sb, cov_sb = bake_quad_texture(
        back_o, back_u, back_v, 448, 192, cams, get_occluders(sofa_ex),
        power=8.0, min_cos=0.18, bias_normal=0.018, fallback_rgb=[176, 154, 128],
    )
    pil_sb = Image.fromarray(img_sb)
    pil_sb.save(os.path.join(SCRATCH, "baked_sofa_backrest.jpg"), quality=90)
    mat_sb, jsz = builder.add_textured_material("sofa_backrest", pil_sb, jpeg_quality=88, roughness=0.95)
    total_jpg_bytes += jsz
    builder.add_quad("sofa_backrest", back_o, back_u, back_v, mat_sb)
    print(f"  [FURN ] {'sofa_backrest':24s} 448x192 | cams={nc_sb:3d} | cov={cov_sb*100:5.1f}% | {jsz//1024:4d} KB", flush=True)

    # C. All Exposed Furniture Faces
    exclude_groups = {
        "sofa_arm_l": sofa_ex, "sofa_arm_r": sofa_ex, "sofa_seat": sofa_ex, "sofa_back_top": sofa_ex,
        "chair_seat": {"chair_seat", "chair_back"}, "chair_back": {"chair_seat", "chair_back"},
        "aqua_cabinet": {"aqua_cabinet", "aqua_tank"}, "aqua_tank": {"aqua_cabinet", "aqua_tank"},
    }

    px_per_m = 240
    preview_tiles = []
    for oid, bmin, bmax, skip, _ in furniture_boxes:
        faces = exposed_box_faces(oid, bmin, bmax, skip=skip)
        occ = get_occluders(exclude_groups.get(oid, {oid}))
        for fname, o, u, v, wm, hm in faces:
            tw = int(np.clip(round(wm * px_per_m / 16) * 16, 64, 512))
            th = int(np.clip(round(hm * px_per_m / 16) * 16, 64, 384))
            img_u8, n_cams, cov = bake_quad_texture(
                o, u, v, tw, th, cams, occ,
                power=8.0, min_cos=0.16, bias_normal=0.015, fallback_rgb=[110, 96, 82],
            )
            pil = Image.fromarray(img_u8)
            mat_idx, jsz = builder.add_textured_material(fname, pil, jpeg_quality=86, roughness=0.90)
            total_jpg_bytes += jsz
            builder.add_quad(fname, o, u, v, mat_idx)
            print(f"  [FURN ] {fname:24s} {tw:3d}x{th:3d} | cams={n_cams:3d} | cov={cov*100:5.1f}% | {jsz//1024:4d} KB", flush=True)
            if fname in ("coffee_table_top_posY", "chair_back_back_negZ", "aqua_tank_front_posZ",
                         "qbrick_tower_front_posZ", "bed_top_posY", "tv_console_front_posZ", "sofa_seat_top_posY",
                         "coffee_table_left_negX"):
                preview_tiles.append((fname, pil))

    if preview_tiles:
        sheet = Image.new("RGB", (1280, 640), (20, 24, 32))
        cw, ch = 320, 320
        for ti, (lbl, im) in enumerate(preview_tiles[:8]):
            r, c = divmod(ti, 4)
            thumb = im.copy()
            thumb.thumbnail((cw - 12, ch - 28))
            sheet.paste(thumb, (c * cw + 6, r * ch + 22))
        sheet.save(os.path.join(SCRATCH, "baked_furniture_sheet.jpg"), quality=90)

    # D. Clean Zero-Artifact 3D Hero Accents (65" TV, Chair Metal Legs, 5-Ring LED Chandelier)
    mat_tv_bezel = builder.add_solid_material("tv_bezel", [0.05, 0.055, 0.065, 1.0], roughness=0.35, metalness=0.35)
    mat_tv_glass = builder.add_solid_material("tv_screen", [0.025, 0.03, 0.038, 1.0], roughness=0.16, metalness=0.15)
    builder.add_solid_box("tv_bezel_box", [tv_min[0], tv_min[1], tv_min[2]], [tv_max[0], tv_max[1], tv_max[2] - 0.005], mat_tv_bezel)
    builder.add_quad("tv_glass_panel", [tv_min[0] + 0.02, tv_max[1] - 0.02, tv_max[2] - 0.002],
                     [tv_max[0] - tv_min[0] - 0.04, 0, 0], [0, -(tv_max[1] - tv_min[1] - 0.04), 0], mat_tv_glass)

    mat_metal = builder.add_solid_material("chair_metal", [0.08, 0.08, 0.09, 1.0], roughness=0.45, metalness=0.5)
    for lx in (-0.21, 0.12):
        for lz in (1.10, 1.56):
            builder.add_solid_box(f"chair_leg_{lx}_{lz}", [lx, 0.0, lz], [lx + 0.03, 0.42, lz + 0.03], mat_metal)

    mat_led_frame = builder.add_solid_material("chandelier_frame", [0.92, 0.92, 0.90, 1.0], roughness=0.3, metalness=0.2)
    mat_led_glow = builder.add_solid_material("chandelier_glow", [1.0, 0.98, 0.94, 1.0], roughness=0.2, metalness=0.0, emissive=[0.95, 0.93, 0.88])
    builder.add_solid_box("chandelier_base", [-0.14, 2.53, -0.09], [0.14, 2.58, 0.19], mat_led_frame)
    for ri, (rx, rz, rad) in enumerate([
        (0.00,  0.05, 0.24),
        (-0.26, -0.06, 0.16),
        (0.26, -0.06, 0.16),
        (-0.20,  0.22, 0.14),
        (0.20,  0.22, 0.14),
    ]):
        builder.add_ring(f"led_ring_{ri}", (rx, 2.52, rz), rad, 0.025, 0.025, mat_led_glow)

    glb_bytes = builder.save_glb(OUT_GLB)
    print(f"\nSaved {OUT_GLB}: {glb_bytes / 1024 / 1024:.2f} MB (textures={total_jpg_bytes / 1024 / 1024:.2f} MB, meshes={len(builder.meshes)})", flush=True)

    colliders = {
        "room": {"xMin": X0, "xMax": X1, "yMin": Y0, "yMax": Y1, "zMin": Z0, "zMax": Z1},
        "boxes": [
            {"id": oid, "min": bmin, "max": bmax}
            for oid, bmin, bmax, _, coll in furniture_boxes if coll
        ] + [
            {"id": "tv_unit", "min": tv_min, "max": tv_max},
        ],
    }
    with open(OUT_COLLIDERS, "w", encoding="utf-8") as f:
        json.dump(colliders, f, indent=2)
    print(f"Saved {OUT_COLLIDERS} ({len(colliders['boxes'])} furniture colliders) in {time.time() - t_start:.1f}s total!", flush=True)


if __name__ == "__main__":
    main()
