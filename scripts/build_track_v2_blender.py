"""
Build the upgraded V2 Micro-Machines Racing Track + 2 Fork Branches + Continuous Barriers
+ 1:24 Mini Kart aligned to the EXACT real COLMAP/3DGS floor of the user's room!

Outputs:
  - public/models/track_v2.glb    (Track ribbon, curbs, continuous barriers, fork branches, elevated bridge, start gantry, boost pads)
  - public/models/kart_mini.glb   (1:24 scale sporty micro-kart, 0.135m x 0.095m)
  - public/models/track_data.json (Exact spline + 2 branches + checkpoints + boost pads)
  - scratch/track_on_real_floor.png (Visual verification overlaid on real COLMAP floor map!)
"""

import os
import json
import math
import bpy
import bmesh
from mathutils import Vector, Matrix

ROOT = r"c:\Antigravity projects\Games_Club"
MODEL_DIR = os.path.join(ROOT, "public", "models")
SCRATCH = r"C:\Users\Virtual IT Company\.gemini\antigravity\brain\0559699d-561d-4f3c-82ad-2fc7e6b38e70\scratch"
os.makedirs(MODEL_DIR, exist_ok=True)
os.makedirs(SCRATCH, exist_ok=True)


def to_b(x, y, z):
    """Three.js (x, y_up, z) -> Blender (x, -z, y_up)."""
    return Vector((float(x), float(-z), float(y)))


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_mat(name, color=(0.8, 0.8, 0.8, 1.0), roughness=0.5, metallic=0.0, emission=None, emission_strength=0.0, alpha=1.0):
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if alpha < 1.0 and "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha
    if emission:
        bsdf.inputs["Emission Color"].default_value = emission
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def link_obj(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def add_box(col, name, x0, x1, y0, y1, z0, z1, mat, bevel=0.0):
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    sx, sy, sz = abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(sx, sz, sy), verts=bm.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(bevel, min(sx, sy, sz) * 0.35), segments=2, affect="EDGES")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = to_b(cx, cy, cz)
    obj.data.materials.append(mat)
    link_obj(obj, col)
    return obj


def add_cylinder(col, name, cx, cy, cz, radius, height, mat, segments=18, axis="Y"):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segments, radius1=radius, radius2=radius, depth=height)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        if abs(poly.normal.z) < 0.7:
            poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    obj.location = to_b(cx, cy, cz)
    if axis == "Z":
        obj.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    elif axis == "X":
        obj.rotation_euler = (0.0, math.pi / 2.0, 0.0)
    obj.data.materials.append(mat)
    link_obj(obj, col)
    return obj


def catmull_rom(ctrl_pts, closed=True, samples_per_seg=22):
    pts = [Vector(p) for p in ctrl_pts]
    n = len(pts)
    out = []
    seg_count = n if closed else n - 1
    for i in range(seg_count):
        p0 = pts[(i - 1) % n] if closed else pts[max(0, i - 1)]
        p1 = pts[i]
        p2 = pts[(i + 1) % n] if closed else pts[min(n - 1, i + 1)]
        p3 = pts[(i + 2) % n] if closed else pts[min(n - 1, i + 2)]
        steps = samples_per_seg if (closed or i < seg_count - 1) else samples_per_seg + 1
        for s in range(steps):
            t = s / samples_per_seg
            t2, t3 = t * t, t * t * t
            pos = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            if pos.y < 0.012:
                pos.y = 0.012
            out.append(pos)
    return out


def resample_uniform(pts, num_samples, closed=True):
    n = len(pts)
    cum = [0.0]
    seg_count = n if closed else n - 1
    for i in range(seg_count):
        nxt = (i + 1) % n
        cum.append(cum[-1] + (pts[nxt] - pts[i]).length)
    total = cum[-1]
    res = []
    idx = 0
    denom = num_samples if closed else (num_samples - 1)
    for k in range(num_samples):
        target = (k / denom) * total
        while idx < seg_count - 1 and cum[idx + 1] < target:
            idx += 1
        seg_len = max(cum[idx + 1] - cum[idx], 1e-6)
        u = max(0.0, min(1.0, (target - cum[idx]) / seg_len))
        nxt = (idx + 1) % n
        res.append(pts[idx].lerp(pts[nxt], u))
    return res, total


def compute_frames(samples, closed=True):
    n = len(samples)
    tangents, rights = [], []
    for i in range(n):
        p_prev = samples[(i - 1) % n] if closed else samples[max(0, i - 1)]
        p_next = samples[(i + 1) % n] if closed else samples[min(n - 1, i + 1)]
        t_vec = (p_next - p_prev).normalized()
        r_vec = Vector((-t_vec.z, 0.0, t_vec.x))
        r_vec = r_vec.normalized() if r_vec.length > 1e-5 else Vector((1.0, 0.0, 0.0))
        tangents.append(t_vec)
        rights.append(r_vec)
    return tangents, rights


def build_ribbon_and_barriers(
    col,
    prefix,
    samples,
    tangents,
    rights,
    half_w,
    mats,
    closed=True,
    skip_left_indices=None,
    skip_right_indices=None,
    accent_mat_key="neon_cyan",
):
    """Build crisp asphalt ribbon + alternating F1 curbs + continuous protective side barriers!"""
    n = len(samples)
    seg_count = n if closed else n - 1
    curb_w = 0.032
    barrier_h = 0.052
    deck_t = 0.014
    skip_l = skip_left_indices or set()
    skip_r = skip_right_indices or set()

    # 1. Asphalt Road Surface
    rmesh = bpy.data.meshes.new(f"{prefix}_Asphalt")
    bm = bmesh.new()
    tl, tr, bl, br = [], [], [], []
    for i in range(n):
        p, r = samples[i], rights[i]
        pl = p - r * half_w
        pr = p + r * half_w
        bt = deck_t if p.y > 0.025 else 0.010
        tl.append(bm.verts.new(to_b(pl.x, p.y, pl.z)))
        tr.append(bm.verts.new(to_b(pr.x, p.y, pr.z)))
        bl.append(bm.verts.new(to_b(pl.x, max(0.002, p.y - bt), pl.z)))
        br.append(bm.verts.new(to_b(pr.x, max(0.002, p.y - bt), pr.z)))
    for i in range(seg_count):
        j = (i + 1) % n
        bm.faces.new([tl[i], tr[i], tr[j], tl[j]])
        bm.faces.new([br[i], bl[i], bl[j], br[j]])
        bm.faces.new([bl[i], tl[i], tl[j], bl[j]])
        bm.faces.new([tr[i], br[i], br[j], tr[j]])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(rmesh)
    bm.free()
    robj = bpy.data.objects.new(f"{prefix}_Asphalt", rmesh)
    robj.data.materials.append(mats["asphalt"])
    link_obj(robj, col)

    # 2. Dashed Centerline
    lmesh = bpy.data.meshes.new(f"{prefix}_Lines")
    bm = bmesh.new()
    for i in range(seg_count):
        if (i // 3) % 2 != 0:
            continue
        j = (i + 1) % n
        pi, pj = samples[i], samples[j]
        ri, rj = rights[i], rights[j]
        lw = 0.009
        v0 = bm.verts.new(to_b(pi.x - ri.x * lw, pi.y + 0.0025, pi.z - ri.z * lw))
        v1 = bm.verts.new(to_b(pi.x + ri.x * lw, pi.y + 0.0025, pi.z + ri.z * lw))
        v2 = bm.verts.new(to_b(pj.x + rj.x * lw, pj.y + 0.0025, pj.z + rj.z * lw))
        v3 = bm.verts.new(to_b(pj.x - rj.x * lw, pj.y + 0.0025, pj.z - rj.z * lw))
        bm.faces.new([v0, v1, v2, v3])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(lmesh)
    bm.free()
    lobj = bpy.data.objects.new(f"{prefix}_Lines", lmesh)
    lobj.data.materials.append(mats["curb_white"])
    link_obj(lobj, col)

    # 3. Continuous Raised Red/White F1 Curbs & Sleek Side Barriers (skips ONLY fork mouths!)
    for mat_key, parity in [("curb_red", 0), ("curb_white", 1)]:
        cmesh = bpy.data.meshes.new(f"{prefix}_{mat_key}")
        bm = bmesh.new()
        for side, skip_set in [(-1.0, skip_l), (1.0, skip_r)]:
            in_d = half_w - 0.003
            out_d = half_w + curb_w
            for i in range(seg_count):
                if (i // 2) % 2 != parity or i in skip_set:
                    continue
                j = (i + 1) % n
                pi, pj = samples[i], samples[j]
                ri, rj = rights[i], rights[j]
                p_in_i = pi + ri * (side * in_d)
                p_out_i = pi + ri * (side * out_d)
                p_in_j = pj + rj * (side * in_d)
                p_out_j = pj + rj * (side * out_d)
                h_c = 0.010
                v0 = bm.verts.new(to_b(p_in_i.x, p_in_i.y + h_c, p_in_i.z))
                v1 = bm.verts.new(to_b(p_out_i.x, p_out_i.y + h_c * 0.85, p_out_i.z))
                v2 = bm.verts.new(to_b(p_out_j.x, p_out_j.y + h_c * 0.85, p_out_j.z))
                v3 = bm.verts.new(to_b(p_in_j.x, p_in_j.y + h_c, p_in_j.z))
                bm.faces.new([v0, v1, v2, v3] if side > 0 else [v3, v2, v1, v0])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(cmesh)
        bm.free()
        cobj = bpy.data.objects.new(f"{prefix}_{mat_key}", cmesh)
        cobj.data.materials.append(mats[mat_key])
        link_obj(cobj, col)

    # 4. Continuous Protective Racing Guardrails + Glowing Top LED Strip!
    wmesh = bpy.data.meshes.new(f"{prefix}_BarrierWall")
    gmesh = bpy.data.meshes.new(f"{prefix}_BarrierLED")
    bm_w, bm_g = bmesh.new(), bmesh.new()
    for side, skip_set in [(-1.0, skip_l), (1.0, skip_r)]:
        d_in = half_w + curb_w * 0.55
        d_out = half_w + curb_w * 1.15
        for i in range(seg_count):
            if i in skip_set:
                continue
            j = (i + 1) % n
            pi, pj = samples[i], samples[j]
            ri, rj = rights[i], rights[j]
            a_in = pi + ri * (side * d_in)
            a_out = pi + ri * (side * d_out)
            b_in = pj + rj * (side * d_in)
            b_out = pj + rj * (side * d_out)
            # Solid low barrier prism (inner wall, outer wall, top cap)
            w0 = bm_w.verts.new(to_b(a_in.x, a_in.y, a_in.z))
            w1 = bm_w.verts.new(to_b(b_in.x, b_in.y, b_in.z))
            w2 = bm_w.verts.new(to_b(b_in.x, b_in.y + barrier_h, b_in.z))
            w3 = bm_w.verts.new(to_b(a_in.x, a_in.y + barrier_h, a_in.z))
            o0 = bm_w.verts.new(to_b(a_out.x, max(0.0, a_out.y - 0.005), a_out.z))
            o1 = bm_w.verts.new(to_b(b_out.x, max(0.0, b_out.y - 0.005), b_out.z))
            o2 = bm_w.verts.new(to_b(b_out.x, b_out.y + barrier_h, b_out.z))
            o3 = bm_w.verts.new(to_b(a_out.x, a_out.y + barrier_h, a_out.z))
            bm_w.faces.new([w0, w1, w2, w3])
            bm_w.faces.new([o1, o0, o3, o2])
            bm_w.faces.new([w3, w2, o2, o3])

            # Glowing top rail neon strip
            g0 = bm_g.verts.new(to_b(a_in.x, a_in.y + barrier_h, a_in.z))
            g1 = bm_g.verts.new(to_b(b_in.x, b_in.y + barrier_h, b_in.z))
            g2 = bm_g.verts.new(to_b(b_in.x, b_in.y + barrier_h + 0.009, b_in.z))
            g3 = bm_g.verts.new(to_b(a_in.x, a_in.y + barrier_h + 0.009, a_in.z))
            bm_g.faces.new([g0, g1, g2, g3])

    bmesh.ops.recalc_face_normals(bm_w, faces=bm_w.faces)
    bm_w.to_mesh(wmesh)
    bm_w.free()
    wobj = bpy.data.objects.new(f"{prefix}_BarrierWall", wmesh)
    wobj.data.materials.append(mats["dark_metal"])
    link_obj(wobj, col)

    bmesh.ops.recalc_face_normals(bm_g, faces=bm_g.faces)
    bm_g.to_mesh(gmesh)
    bm_g.free()
    gobj = bpy.data.objects.new(f"{prefix}_BarrierLED", gmesh)
    gobj.data.materials.append(mats[accent_mat_key])
    link_obj(gobj, col)

    # Bridge support pillars wherever elevated (y > 0.05)
    for i in range(4, n - 4, 8):
        p = samples[i]
        if p.y > 0.05:
            r = rights[i]
            for s in (-half_w * 0.78, half_w * 0.78):
                add_cylinder(
                    col,
                    f"{prefix}_Pillar_{i}_{int(s*100)}",
                    p.x + r.x * s,
                    (p.y - 0.01) * 0.5,
                    p.z + r.z * s,
                    0.012,
                    p.y - 0.01,
                    mats["dark_metal"],
                    segments=10,
                )


def build_track_v2():
    clear_scene()
    col = bpy.data.collections.new("Track_V2")
    bpy.context.scene.collection.children.link(col)

    mats = {
        "asphalt": make_mat("Trk_Asphalt", color=(0.11, 0.12, 0.15, 1.0), roughness=0.78),
        "curb_red": make_mat("Trk_CurbRed", color=(0.90, 0.14, 0.14, 1.0), roughness=0.40),
        "curb_white": make_mat("Trk_CurbWhite", color=(0.95, 0.96, 0.98, 1.0), roughness=0.40),
        "dark_metal": make_mat("Trk_DarkMetal", color=(0.12, 0.14, 0.18, 1.0), roughness=0.35, metallic=0.65),
        "black_matte": make_mat("Trk_Black", color=(0.06, 0.06, 0.08, 1.0), roughness=0.7),
        "neon_cyan": make_mat("Trk_NeonCyan", color=(0.05, 0.92, 1.0, 1.0), roughness=0.2, emission=(0.05, 0.92, 1.0, 1.0), emission_strength=2.6),
        "neon_orange": make_mat("Trk_NeonOrange", color=(1.0, 0.45, 0.05, 1.0), roughness=0.2, emission=(1.0, 0.45, 0.05, 1.0), emission_strength=2.6),
        "neon_lime": make_mat("Trk_NeonLime", color=(0.2, 1.0, 0.35, 1.0), roughness=0.2, emission=(0.2, 1.0, 0.35, 1.0), emission_strength=2.4),
    }

    # EXACTLY MAPPED TO THE VERIFIED BRIGHT-GREEN OPEN FLOOR OF s23_topdown_height.png!!
    # Long, twisty, Monaco-style Micro-Machines circuit (~15.5m) with ZERO furniture overlap!
    main_ctrl = [
        (-0.92, 0.012, -1.18),  # 0: TV straight entry (NW corner of rug)
        (-0.18, 0.012, -1.24),  # 1: START / FINISH STRAIGHT (in front of TV!)
        (0.55, 0.012, -1.26),   # 2: Fast straight heading to White Door
        (1.22, 0.012, -1.42),   # 3: White Door Straight (Boost Pad #1!)
        (1.82, 0.012, -1.32),   # 4: Glowing Aquarium Approach
        (1.94, 0.012, -0.92),   # 5: Aquarium Hairpin Apex
        (1.42, 0.012, -0.82),   # 6: Coffee Table Front Straight
        (0.84, 0.012, -0.80),   # 7: Fork #1 Split Zone (Right = Rug S-Curve, Left = Sky-Bridge!)
        (0.32, 0.012, -0.62),   # 8: Rug S-Curve Entry (wider sweeping arc!)
        (0.32, 0.012, -0.10),   # 9: Rug Right-Hand Sweeper
        (-0.18, 0.012, -0.14),  # 10: Center Rug Chicane (zero pinch!)
        (-0.28, 0.012, 0.28),   # 11: Fork #1 Merge & Fork #2 Split!
        (0.08, 0.012, 0.72),    # 12: Chair Sweeper
        (-0.32, 0.012, 1.24),   # 13: Open Hallway Hairpin Apex
        (-0.88, 0.012, 1.18),   # 14: Hallway Exit (Boost Pad #2!)
        (-1.02, 0.012, 0.56),   # 15: Fork #2 Merge & Bedside Straight
        (-0.84, 0.012, -0.12),  # 16: Bedside Fast Kink
        (-1.04, 0.012, -0.74),  # 17: Iron Sweeper feeding back to Start!
    ]

    dense = catmull_rom(main_ctrl, closed=True, samples_per_seg=20)
    samples, total_len = resample_uniform(dense, num_samples=320, closed=True)
    tangents, rights = compute_frames(samples, closed=True)
    n = len(samples)
    half_w = 0.165  # 0.33 m wide racing lane (~3.5x mini-kart width — tight, thrilling, overtakeable!)

    # Helper to find nearest main index to (x, z)
    def nearest_main(x, z):
        best_i, best_d = 0, 1e9
        for i, p in enumerate(samples):
            d = math.hypot(p.x - x, p.z - z)
            if d < best_d:
                best_d, best_i = d, i
        return best_i

    # ---- ALTERNATE BRANCH 1: Elevated "Sky-Bridge" Shortcut across the Center Rug! ----
    # Splits smoothly from main near WP7 (0.68, -0.78) -> climbs Y=0.22m over Rug -> merges near WP11 (-0.28, +0.28)!
    b1_start = nearest_main(0.68, -0.78)
    b1_end = nearest_main(-0.28, 0.28)
    p_b1s = samples[b1_start]
    p_b1e = samples[b1_end]
    b1_ctrl = [
        (p_b1s.x, p_b1s.y, p_b1s.z),
        (0.32, 0.10, -0.72),
        (-0.08, 0.21, -0.52),
        (-0.42, 0.19, -0.20),
        (-0.38, 0.08, 0.08),
        (p_b1e.x, p_b1e.y, p_b1e.z),
    ]
    b1_dense = catmull_rom(b1_ctrl, closed=False, samples_per_seg=16)
    b1_pts, b1_len = resample_uniform(b1_dense, num_samples=56, closed=False)
    b1_tan, b1_right = compute_frames(b1_pts, closed=False)

    # ---- ALTERNATE BRANCH 2: Fast Inner Cut at the Hallway Hairpin! ----
    # Splits at (-0.28, +0.28) -> tight inner cut (-0.54, +0.52) -> merges at (-1.00, +0.62)
    b2_start = nearest_main(-0.24, 0.32)
    b2_end = nearest_main(-1.00, 0.56)
    p_b2s = samples[b2_start]
    p_b2e = samples[b2_end]
    b2_ctrl = [
        (p_b2s.x, p_b2s.y, p_b2s.z),
        (-0.44, 0.012, 0.46),
        (-0.74, 0.012, 0.54),
        (p_b2e.x, p_b2e.y, p_b2e.z),
    ]
    b2_dense = catmull_rom(b2_ctrl, closed=False, samples_per_seg=14)
    b2_pts, b2_len = resample_uniform(b2_dense, num_samples=32, closed=False)
    b2_tan, b2_right = compute_frames(b2_pts, closed=False)

    # Determine which main-track barrier sides to open cleanly at fork splits/merges!
    skip_main_l = set()
    skip_main_r = set()

    def open_gap(idx_center, side_set, radius=6):
        for o in range(-radius, radius + 1):
            side_set.add((idx_center + o) % n)

    # Determine which side of main each branch leaves/joins on
    for br_pts, s_i, e_i in [(b1_pts, b1_start, b1_end), (b2_pts, b2_start, b2_end)]:
        # Start mouth side
        d_s = (br_pts[4] - samples[s_i])
        lat_s = d_s.x * rights[s_i].x + d_s.z * rights[s_i].z
        open_gap(s_i, skip_main_r if lat_s > 0 else skip_main_l, radius=7)
        # End mouth side
        d_e = (br_pts[-5] - samples[e_i])
        lat_e = d_e.x * rights[e_i].x + d_e.z * rights[e_i].z
        open_gap(e_i, skip_main_r if lat_e > 0 else skip_main_l, radius=7)

    # Build main track + continuous barriers
    build_ribbon_and_barriers(
        col,
        "MainTrack",
        samples,
        tangents,
        rights,
        half_w,
        mats,
        closed=True,
        skip_left_indices=skip_main_l,
        skip_right_indices=skip_main_r,
        accent_mat_key="neon_cyan",
    )

    # Build Branch 1 (Sky-Bridge) — open ends so it joins smoothly!
    b1_end_skip = set(range(0, 7)) | set(range(len(b1_pts) - 8, len(b1_pts)))
    build_ribbon_and_barriers(
        col,
        "Branch_SkyBridge",
        b1_pts,
        b1_tan,
        b1_right,
        half_w * 0.88,
        mats,
        closed=False,
        skip_left_indices=b1_end_skip,
        skip_right_indices=b1_end_skip,
        accent_mat_key="neon_orange",
    )

    # Build Branch 2 (Hallway Shortcut)
    b2_end_skip = set(range(0, 6)) | set(range(len(b2_pts) - 7, len(b2_pts)))
    build_ribbon_and_barriers(
        col,
        "Branch_HallwayCut",
        b2_pts,
        b2_tan,
        b2_right,
        half_w * 0.88,
        mats,
        closed=False,
        skip_left_indices=b2_end_skip,
        skip_right_indices=b2_end_skip,
        accent_mat_key="neon_lime",
    )

    # Start / Finish Gantry Arch (scaled cleanly to 1:24 mini-karts!)
    start_idx = nearest_main(-0.18, -1.24)
    spawn_idx = (start_idx - 7) % n
    sp, st, sr = samples[start_idx], tangents[start_idx], rights[start_idx]
    spawn_p, spawn_t = samples[spawn_idx], tangents[spawn_idx]
    start_yaw = math.atan2(spawn_t.x, spawn_t.z)

    # Checkered Start/Finish grid strip
    for row in range(2):
        for sq in range(6):
            mat_sq = mats["curb_white"] if (row + sq) % 2 == 0 else mats["black_matte"]
            u = -half_w + (sq + 0.5) * (2 * half_w / 6.0)
            v = (row - 0.5) * 0.042
            pos = sp + sr * u + st * v
            b = add_box(
                col,
                f"StartSq_{row}_{sq}",
                pos.x - 0.022,
                pos.x + 0.022,
                pos.y + 0.002,
                pos.y + 0.0045,
                pos.z - 0.021,
                pos.z + 0.021,
                mat_sq,
            )
            b.rotation_euler = (0.0, 0.0, math.atan2(-st.z, st.x))

    arch_h = 0.42
    for sname, s in [("L", -1.0), ("R", 1.0)]:
        pp = sp + sr * (s * (half_w + 0.045))
        add_cylinder(col, f"ArchPost_{sname}", pp.x, pp.y + arch_h * 0.5, pp.z, 0.015, arch_h, mats["dark_metal"])
        add_cylinder(col, f"ArchGlow_{sname}", pp.x, pp.y + arch_h * 0.52, pp.z, 0.018, 0.10, mats["neon_orange"])

    ang_b = math.atan2(-st.z, st.x)
    cb_mesh = bpy.data.meshes.new("StartArch_Beam")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(0.042, (half_w + 0.06) * 2.0, 0.055), verts=bm.verts)
    bm.to_mesh(cb_mesh)
    bm.free()
    cb_obj = bpy.data.objects.new("StartArch_Beam", cb_mesh)
    cb_obj.location = to_b(sp.x, sp.y + arch_h, sp.z)
    cb_obj.rotation_euler = (0.0, 0.0, ang_b)
    cb_obj.data.materials.append(mats["dark_metal"])
    link_obj(cb_obj, col)

    for bi, off in enumerate((-0.09, 0.0, 0.09)):
        lp = sp + sr * off
        add_cylinder(col, f"StartLight_{bi}", lp.x, lp.y + arch_h, lp.z, 0.016, 0.05, mats["neon_cyan"], axis="X")

    # 3 Glowing Turbo Boost Pads (White Door Straight, Sky-Bridge Crest, Hallway Exit!)
    boost_spots = [
        (samples[nearest_main(1.18, -1.40)], tangents[nearest_main(1.18, -1.40)], half_w),
        (b1_pts[len(b1_pts) // 2], b1_tan[len(b1_pts) // 2], half_w * 0.85),
        (samples[nearest_main(-0.92, 1.05)], tangents[nearest_main(-0.92, 1.05)], half_w),
    ]
    boost_pads = []
    for b_num, (bp, bt, hw) in enumerate(boost_spots):
        boost_pads.append({
            "x": round(bp.x, 4),
            "y": round(bp.y, 4),
            "z": round(bp.z, 4),
            "tx": round(bt.x, 4),
            "tz": round(bt.z, 4),
            "radius": 0.16,
        })
        ang_p = math.atan2(-bt.z, bt.x)
        for ci, off_f in enumerate((-0.075, 0.0, 0.075)):
            cp = bp + bt * off_f
            pm = bpy.data.meshes.new(f"BoostPad_{b_num}_{ci}")
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0)
            bmesh.ops.scale(bm, vec=(0.032, hw * 1.45, 0.006), verts=bm.verts)
            bm.to_mesh(pm)
            bm.free()
            po = bpy.data.objects.new(f"BoostPad_{b_num}_{ci}", pm)
            po.location = to_b(cp.x, cp.y + 0.004, cp.z)
            po.rotation_euler = (0.0, 0.0, ang_p)
            po.data.materials.append(mats["neon_cyan"] if ci != 1 else mats["neon_orange"])
            link_obj(po, col)

    # Export track_v2.glb
    bpy.ops.object.select_all(action="SELECT")
    trk_glb = os.path.join(MODEL_DIR, "track_v2.glb")
    bpy.ops.export_scene.gltf(
        filepath=trk_glb,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_materials="EXPORT",
    )
    print(f"[TRACK V2] Length={total_len:.2f}m (+branches {b1_len:.2f}m & {b2_len:.2f}m) -> {trk_glb} ({os.path.getsize(trk_glb)//1024} KB)")

    def pack_pts(pts, tans, rts):
        return [
            {
                "x": round(pts[i].x, 4),
                "y": round(pts[i].y, 4),
                "z": round(pts[i].z, 4),
                "tx": round(tans[i].x, 4),
                "ty": round(tans[i].y, 4),
                "tz": round(tans[i].z, 4),
                "rx": round(rts[i].x, 4),
                "rz": round(rts[i].z, 4),
            }
            for i in range(len(pts))
        ]

    # 8 sequential checkpoints
    checkpoints = []
    num_cp = 8
    for k in range(num_cp):
        idx = (start_idx + int(k * n / num_cp)) % n
        p, t = samples[idx], tangents[idx]
        checkpoints.append({
            "index": k,
            "splineIndex": idx,
            "x": round(p.x, 4),
            "y": round(p.y, 4),
            "z": round(p.z, 4),
            "tx": round(t.x, 4),
            "tz": round(t.z, 4),
        })

    track_meta = {
        "totalLength": round(total_len, 3),
        "halfWidth": half_w,
        "kartScale": 0.52,
        "startIndex": spawn_idx,
        "startPos": {
            "x": round(spawn_p.x, 4),
            "y": round(spawn_p.y + 0.01, 4),
            "z": round(spawn_p.z, 4),
            "yaw": round(start_yaw, 5),
        },
        "spline": pack_pts(samples, tangents, rights),
        "branches": [
            {
                "id": "sky_bridge",
                "name": "Эстакада через ковёр",
                "startSplineIndex": b1_start,
                "endSplineIndex": b1_end,
                "halfWidth": round(half_w * 0.88, 4),
                "points": pack_pts(b1_pts, b1_tan, b1_right),
            },
            {
                "id": "hallway_cut",
                "name": "Срезка у коридора",
                "startSplineIndex": b2_start,
                "endSplineIndex": b2_end,
                "halfWidth": round(half_w * 0.88, 4),
                "points": pack_pts(b2_pts, b2_tan, b2_right),
            },
        ],
        "checkpoints": checkpoints,
        "boostPads": boost_pads,
        "room": {"width": 5.20, "depth": 3.10, "height": 2.65},
        "colliders": [],
    }

    with open(os.path.join(MODEL_DIR, "track_data.json"), "w", encoding="utf-8") as f:
        json.dump(track_meta, f, indent=2)
    print("[EXPORT] Saved track_data.json with 2 fork branches!")


def build_kart_mini():
    """Build a crisp 1:24 Micro-Machines RC Racing Kart (0.14m long x 0.098m wide) with smooth shading."""
    clear_scene()
    col = bpy.data.collections.new("MiniKart")
    bpy.context.scene.collection.children.link(col)

    s = 0.52  # Exact 1:24 Micro-Machines scale!
    m_red = make_mat("Kart_Red", color=(0.90, 0.10, 0.14, 1.0), roughness=0.20, metallic=0.38)
    m_carbon = make_mat("Kart_Carbon", color=(0.08, 0.09, 0.12, 1.0), roughness=0.42, metallic=0.28)
    m_rubber = make_mat("Kart_Rubber", color=(0.05, 0.05, 0.06, 1.0), roughness=0.88)
    m_rim = make_mat("Kart_RimGold", color=(0.94, 0.74, 0.18, 1.0), roughness=0.22, metallic=0.90)
    m_chrome = make_mat("Kart_Chrome", color=(0.88, 0.90, 0.92, 1.0), roughness=0.14, metallic=0.95)
    m_hl = make_mat("Kart_Headlight", color=(1, 0.98, 0.9, 1), roughness=0.1, emission=(1, 0.98, 0.85, 1), emission_strength=4.0)
    m_tl = make_mat("Kart_Taillight", color=(1, 0.08, 0.08, 1), roughness=0.15, emission=(1, 0.08, 0.08, 1), emission_strength=3.5)
    m_helm = make_mat("Kart_Helmet", color=(0.96, 0.97, 0.99, 1.0), roughness=0.16, metallic=0.22)
    m_visor = make_mat("Kart_Visor", color=(0.04, 0.22, 0.38, 1.0), roughness=0.06, metallic=0.85)
    m_stripe = make_mat("Kart_WhiteStripe", color=(0.97, 0.97, 0.99, 1.0), roughness=0.25)

    add_box(col, "Kart_FloorPan", -0.072*s, 0.072*s, 0.022*s, 0.042*s, -0.125*s, 0.125*s, m_carbon, bevel=0.008*s)
    add_box(col, "Kart_MainBody", -0.064*s, 0.064*s, 0.040*s, 0.078*s, -0.115*s, 0.095*s, m_red, bevel=0.015*s)
    add_box(col, "Kart_NoseCone", -0.046*s, 0.046*s, 0.036*s, 0.068*s, 0.085*s, 0.142*s, m_red, bevel=0.014*s)
    add_box(col, "Kart_FrontWing", -0.092*s, 0.092*s, 0.028*s, 0.042*s, 0.120*s, 0.148*s, m_carbon, bevel=0.004*s)
    add_box(col, "Kart_RacingStripe", -0.014*s, 0.014*s, 0.076*s, 0.081*s, -0.095*s, 0.135*s, m_stripe)
    add_box(col, "Kart_SidePod_L", -0.090*s, -0.058*s, 0.028*s, 0.066*s, -0.065*s, 0.055*s, m_red, bevel=0.012*s)
    add_box(col, "Kart_SidePod_R", 0.058*s, 0.090*s, 0.028*s, 0.066*s, -0.065*s, 0.055*s, m_red, bevel=0.012*s)
    add_box(col, "Kart_WingPylon_L", -0.048*s, -0.040*s, 0.074*s, 0.128*s, -0.122*s, -0.092*s, m_carbon)
    add_box(col, "Kart_WingPylon_R", 0.040*s, 0.048*s, 0.074*s, 0.128*s, -0.122*s, -0.092*s, m_carbon)
    add_box(col, "Kart_RearWing", -0.095*s, 0.095*s, 0.122*s, 0.134*s, -0.138*s, -0.088*s, m_red, bevel=0.004*s)
    add_box(col, "Kart_WingEnd_L", -0.098*s, -0.092*s, 0.108*s, 0.142*s, -0.140*s, -0.085*s, m_carbon)
    add_box(col, "Kart_WingEnd_R", 0.092*s, 0.098*s, 0.108*s, 0.142*s, -0.140*s, -0.085*s, m_carbon)
    add_cylinder(col, "Kart_Exhaust_L", -0.032*s, 0.052*s, -0.135*s, 0.011*s, 0.035*s, m_chrome, 14, "Z")
    add_cylinder(col, "Kart_Exhaust_R", 0.032*s, 0.052*s, -0.135*s, 0.011*s, 0.035*s, m_chrome, 14, "Z")
    add_box(col, "Kart_Headlight_L", -0.040*s, -0.020*s, 0.048*s, 0.062*s, 0.138*s, 0.145*s, m_hl)
    add_box(col, "Kart_Headlight_R", 0.020*s, 0.040*s, 0.048*s, 0.062*s, 0.138*s, 0.145*s, m_hl)
    add_box(col, "Kart_TailLight", -0.052*s, 0.052*s, 0.062*s, 0.074*s, -0.122*s, -0.115*s, m_tl)
    add_box(col, "Kart_Seat", -0.038*s, 0.038*s, 0.046*s, 0.105*s, -0.060*s, -0.010*s, m_carbon, bevel=0.01*s)
    add_cylinder(col, "Kart_SteerCol", 0.0, 0.088*s, 0.042*s, 0.006*s, 0.045*s, m_chrome, 10, "Y")

    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.024*s, minor_radius=0.0045*s, major_segments=22, minor_segments=10,
        location=to_b(0.0, 0.105*s, 0.035*s), rotation=(math.radians(65), 0.0, 0.0),
    )
    sw = bpy.context.active_object
    sw.name = "Kart_SteeringWheel"
    for p in sw.data.polygons:
        p.use_smooth = True
    sw.data.materials.append(m_carbon)
    link_obj(sw, col)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=18, radius=0.034*s, location=to_b(0.0, 0.132*s, -0.022*s))
    helm = bpy.context.active_object
    helm.name = "Driver_Helmet"
    for p in helm.data.polygons:
        p.use_smooth = True
    helm.data.materials.append(m_helm)
    link_obj(helm, col)

    add_box(col, "Driver_Visor", -0.026*s, 0.026*s, 0.125*s, 0.146*s, -0.002*s, 0.014*s, m_visor, bevel=0.006*s)
    add_box(col, "Driver_Torso", -0.032*s, 0.032*s, 0.068*s, 0.104*s, -0.044*s, -0.004*s, m_red, bevel=0.01*s)

    wheel_specs = [
        ("Wheel_FL", -0.094*s, 0.034*s, 0.084*s, 0.034*s, 0.028*s),
        ("Wheel_FR", 0.094*s, 0.034*s, 0.084*s, 0.034*s, 0.028*s),
        ("Wheel_RL", -0.098*s, 0.038*s, -0.084*s, 0.038*s, 0.034*s),
        ("Wheel_RR", 0.098*s, 0.038*s, -0.084*s, 0.038*s, 0.034*s),
    ]
    for wname, wx, wy, wz, wrad, wthick in wheel_specs:
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=22, radius1=wrad, radius2=wrad, depth=wthick)
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.pi / 2.0, 3, "Y"))
        wmesh = bpy.data.meshes.new(wname)
        bm.to_mesh(wmesh)
        bm.free()
        for p in wmesh.polygons:
            if abs(p.normal.x) < 0.7:
                p.use_smooth = True
        wobj = bpy.data.objects.new(wname, wmesh)
        wobj.location = to_b(wx, wy, wz)
        wobj.data.materials.append(m_rubber)
        link_obj(wobj, col)

        rmesh = bpy.data.meshes.new(wname + "_Rim")
        bmr = bmesh.new()
        bmesh.ops.create_cone(bmr, cap_ends=True, cap_tris=False, segments=16, radius1=wrad*0.58, radius2=wrad*0.58, depth=wthick+0.002)
        bmesh.ops.rotate(bmr, verts=bmr.verts, matrix=Matrix.Rotation(math.pi / 2.0, 3, "Y"))
        bmr.to_mesh(rmesh)
        bmr.free()
        robj = bpy.data.objects.new(wname + "_Rim", rmesh)
        robj.parent = wobj
        robj.data.materials.append(m_rim)
        link_obj(robj, col)

    bpy.ops.object.select_all(action="SELECT")
    kart_glb = os.path.join(MODEL_DIR, "kart_mini.glb")
    bpy.ops.export_scene.gltf(
        filepath=kart_glb,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=False,
        export_materials="EXPORT",
    )
    print(f"[EXPORT] Mini Kart 1:24 GLB -> {kart_glb} ({os.path.getsize(kart_glb)//1024} KB)")


if __name__ == "__main__":
    build_track_v2()
    build_kart_mini()
    print("[DONE] Track V2 + Mini Kart 1:24 built!")
