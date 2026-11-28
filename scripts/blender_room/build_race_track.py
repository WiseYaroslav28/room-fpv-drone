r"""
Build a sleek, scenic, elevated Micro-Kart Grand Prix circuit calibrated to the EXACT
real Blender photo-room furniture layout (public/models/room_colliders.json)!

Circuit highlights:
  - Start/Finish Neon Gantry Arch on the marbled rug in front of the 65" Hisense Smart TV
  - Turbo Boost Straight past the White Bedroom Door & Living Aquarium
  - Elevated Neon Sky-Bridge climbing along the East curtains & soaring RIGHT OVER the Dark Walnut Coffee Table!
  - Dramatic Down-Ramp Launch onto the Marbled Rug
  - Open Hallway Doorway Hairpin (driving right out into the corridor alcove and back!)
  - Bedside High-Speed Backstraight past the Patterned Bed & Steam Iron!

Outputs:
  - public/models/room_race_track.glb
  - public/models/room_race_track.json
"""
import os
import json
import math
import bpy
import bmesh
from mathutils import Vector

ROOT = r"c:\Antigravity projects\Games_Club"
MODEL_DIR = os.path.join(ROOT, "public", "models")
OUT_GLB = os.path.join(MODEL_DIR, "room_race_track.glb")
OUT_JSON = os.path.join(MODEL_DIR, "room_race_track.json")


def to_b(x, y, z):
    return Vector((float(x), float(-z), float(y)))


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_mat(name, color=(0.8, 0.8, 0.8, 1.0), roughness=0.5, metallic=0.0, emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission:
        bsdf.inputs["Emission Color"].default_value = emission
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def add_box(name, x0, x1, y0, y1, z0, z1, mat, rot_z=0.0):
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    sx, sy, sz = abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(sx, sz, sy), verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = to_b(cx, cy, cz)
    if rot_z != 0.0:
        obj.rotation_euler = (0.0, 0.0, rot_z)
    obj.data.materials.append(mat)
    return obj


def add_cylinder(name, cx, cy, cz, radius, height, mat, segments=14, axis="Y"):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segments,
                          radius1=radius, radius2=radius, depth=height)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        if abs(poly.normal.z) < 0.7:
            poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = to_b(cx, cy, cz)
    if axis == "Z":
        obj.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    elif axis == "X":
        obj.rotation_euler = (0.0, math.pi / 2.0, 0.0)
    obj.data.materials.append(mat)
    return obj


def catmull_rom_closed(ctrl_pts, samples_per_seg=22):
    pts = [Vector(p) for p in ctrl_pts]
    n = len(pts)
    out = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        for s in range(samples_per_seg):
            t = s / samples_per_seg
            t2, t3 = t * t, t * t * t
            pos = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            if pos.y < 0.015:
                pos.y = 0.015
            out.append(pos)
    return out


def resample_uniform(pts, num_samples=260):
    n = len(pts)
    cum = [0.0]
    for i in range(n):
        cum.append(cum[-1] + (pts[(i + 1) % n] - pts[i]).length)
    total = cum[-1]
    res = []
    idx = 0
    for k in range(num_samples):
        target = (k / num_samples) * total
        while idx < n - 1 and cum[idx + 1] < target:
            idx += 1
        seg_len = max(cum[idx + 1] - cum[idx], 1e-6)
        u = max(0.0, min(1.0, (target - cum[idx]) / seg_len))
        res.append(pts[idx].lerp(pts[(idx + 1) % n], u))
    return res, total


def compute_frames(samples):
    n = len(samples)
    tangents, rights = [], []
    for i in range(n):
        t_vec = (samples[(i + 1) % n] - samples[(i - 1) % n]).normalized()
        r_vec = Vector((-t_vec.z, 0.0, t_vec.x))
        r_vec = r_vec.normalized() if r_vec.length > 1e-5 else Vector((1.0, 0.0, 0.0))
        tangents.append(t_vec)
        rights.append(r_vec)
    return tangents, rights


def main():
    clear_scene()

    mats = {
        "asphalt": make_mat("Track_Asphalt", (0.12, 0.13, 0.16, 1.0), roughness=0.78),
        "curb_red": make_mat("Track_CurbRed", (0.90, 0.14, 0.16, 1.0), roughness=0.40),
        "curb_white": make_mat("Track_CurbWhite", (0.95, 0.96, 0.98, 1.0), roughness=0.40),
        "barrier": make_mat("Track_Barrier", (0.11, 0.13, 0.17, 1.0), roughness=0.38, metallic=0.35),
        "neon_cyan": make_mat("Track_NeonCyan", (0.05, 0.92, 1.0, 1.0), roughness=0.18,
                              emission=(0.05, 0.92, 1.0, 1.0), emission_strength=2.8),
        "neon_magenta": make_mat("Track_NeonMag", (1.0, 0.18, 0.68, 1.0), roughness=0.18,
                                 emission=(1.0, 0.18, 0.68, 1.0), emission_strength=2.5),
        "neon_orange": make_mat("Track_NeonOrange", (1.0, 0.48, 0.08, 1.0), roughness=0.18,
                                emission=(1.0, 0.48, 0.08, 1.0), emission_strength=2.8),
        "pillar": make_mat("Track_Pillar", (0.22, 0.24, 0.29, 1.0), roughness=0.35, metallic=0.45),
        "black": make_mat("Track_Black", (0.05, 0.05, 0.06, 1.0), roughness=0.65),
    }

    # Wide, smooth, flowing Micro-Machines Grand Prix circuit (half_w = 0.165m = 33cm = 8x wider than our 0.42x mini-cars!)
    # Smooth sweeping Turn 1, generous Coffee Table Skyway, clean wide Hallway Hairpin, zero wall clipping!
    ctrl_pts = [
        (-1.12, 0.015, -0.58),   # 0: Exit from Bedside straight onto TV Straight
        (-0.36, 0.015, -0.66),   # 1: Long Start / Finish Straight right in front of 65" Hisense TV!
        (0.54,  0.015, -0.68),   # 2: Fast straight past White Bedroom Door (Turbo Boost #1)
        (1.48,  0.020, -0.68),   # 3: Wide sweeping Aquarium corner entry
        (2.18,  0.240, -0.46),   # 4: Sweeping Curtain Sky-Ramp climb (clear of Qbrick & SVEN Sub!)
        (2.34,  0.555,  0.14),   # 5: High Curtain Curve above green Rychal-Su bottle!
        (1.56,  0.555,  0.24),   # 6: Coffee Table East Crest (soaring cleanly OVER tabletop Y=0.50!)
        (0.72,  0.555,  0.24),   # 7: Coffee Table West Skyway (Turbo Boost #2!)
        (0.14,  0.250,  0.34),   # 8: Dramatic Down-Ramp Launch onto Marbled Rug
        (-0.36, 0.015,  0.52),   # 9: Rug Touchdown Sweep past Black Chair
        (-0.56, 0.015,  1.30),   # 10: Entering Open South Hallway Doorway (East lane!)
        (-0.58, 0.015,  2.02),   # 11: Hallway Corridor Hairpin Entry
        (-1.08, 0.015,  2.02),   # 12: Hallway Corridor Hairpin Exit (wide clean U-turn!)
        (-1.10, 0.015,  1.26),   # 13: Exiting Hallway back into Room (West lane!)
        (-1.22, 0.015,  0.24),   # 14: Bedside High-Speed Backstraight (Turbo Boost #3!)
    ]

    dense = catmull_rom_closed(ctrl_pts, samples_per_seg=22)
    samples, total_len = resample_uniform(dense, num_samples=280)
    tangents, rights = compute_frames(samples)
    n = len(samples)
    half_w = 0.165  # 33 cm wide road -> 8x wider than our 4.2 cm micro-cars (plenty of room to pass 4-wide!)
    curb_w = 0.024
    barrier_h = 0.036
    deck_t = 0.014

    # 1. Smooth Asphalt Road Ribbon
    rmesh = bpy.data.meshes.new("RaceTrack_Asphalt")
    bm = bmesh.new()
    tl, tr, bl, br = [], [], [], []
    for i in range(n):
        p, r = samples[i], rights[i]
        pl, pr = p - r * half_w, p + r * half_w
        bt = deck_t if p.y > 0.03 else 0.010
        tl.append(bm.verts.new(to_b(pl.x, p.y, pl.z)))
        tr.append(bm.verts.new(to_b(pr.x, p.y, pr.z)))
        bl.append(bm.verts.new(to_b(pl.x, max(0.002, p.y - bt), pl.z)))
        br.append(bm.verts.new(to_b(pr.x, max(0.002, p.y - bt), pr.z)))
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new([tl[i], tr[i], tr[j], tl[j]])
        bm.faces.new([br[i], bl[i], bl[j], br[j]])
        bm.faces.new([bl[i], tl[i], tl[j], bl[j]])
        bm.faces.new([tr[i], br[i], br[j], tr[j]])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(rmesh)
    bm.free()
    robj = bpy.data.objects.new("RaceTrack_Asphalt", rmesh)
    bpy.context.collection.objects.link(robj)
    robj.data.materials.append(mats["asphalt"])

    # 2. Crisp Dashed White Centerline
    lmesh = bpy.data.meshes.new("RaceTrack_CenterLine")
    bm = bmesh.new()
    for i in range(n):
        if (i // 3) % 2 != 0:
            continue
        j = (i + 1) % n
        pi, pj, ri, rj = samples[i], samples[j], rights[i], rights[j]
        lw = 0.008
        bm.faces.new([
            bm.verts.new(to_b(pi.x - ri.x * lw, pi.y + 0.002, pi.z - ri.z * lw)),
            bm.verts.new(to_b(pi.x + ri.x * lw, pi.y + 0.002, pi.z + ri.z * lw)),
            bm.verts.new(to_b(pj.x + rj.x * lw, pj.y + 0.002, pj.z + rj.z * lw)),
            bm.verts.new(to_b(pj.x - rj.x * lw, pj.y + 0.002, pj.z - rj.z * lw)),
        ])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(lmesh)
    bm.free()
    lobj = bpy.data.objects.new("RaceTrack_CenterLine", lmesh)
    bpy.context.collection.objects.link(lobj)
    lobj.data.materials.append(mats["curb_white"])

    # 3. Alternating F1 Red & White Racing Curbs
    for mat_key, parity in [("curb_red", 0), ("curb_white", 1)]:
        cmesh = bpy.data.meshes.new(f"RaceTrack_{mat_key}")
        bm = bmesh.new()
        for side in (-1.0, 1.0):
            for i in range(n):
                if (i // 2) % 2 != parity:
                    continue
                j = (i + 1) % n
                pi, pj, ri, rj = samples[i], samples[j], rights[i], rights[j]
                p0 = pi + ri * (side * (half_w - 0.003))
                p1 = pi + ri * (side * (half_w + curb_w))
                p2 = pj + rj * (side * (half_w + curb_w))
                p3 = pj + rj * (side * (half_w - 0.003))
                hc = 0.009
                v = [
                    bm.verts.new(to_b(p0.x, p0.y + hc, p0.z)),
                    bm.verts.new(to_b(p1.x, p1.y + hc * 0.85, p1.z)),
                    bm.verts.new(to_b(p2.x, p2.y + hc * 0.85, p2.z)),
                    bm.verts.new(to_b(p3.x, p3.y + hc, p3.z)),
                ]
                bm.faces.new(v if side > 0 else list(reversed(v)))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(cmesh)
        bm.free()
        cobj = bpy.data.objects.new(f"RaceTrack_{mat_key}", cmesh)
        bpy.context.collection.objects.link(cobj)
        cobj.data.materials.append(mats[mat_key])

    # 4. Sleek Protective Side Barriers + Dual-Color Cyberpunk Neon LED Top Rails (Cyan inner, Magenta outer!)
    wmesh = bpy.data.meshes.new("RaceTrack_Barriers")
    bm_w = bmesh.new()
    for side, led_key in [(-1.0, "neon_cyan"), (1.0, "neon_magenta")]:
        gmesh = bpy.data.meshes.new(f"RaceTrack_LED_{led_key}")
        bm_g = bmesh.new()
        d_in = half_w + curb_w * 0.55
        d_out = half_w + curb_w * 1.12
        for i in range(n):
            j = (i + 1) % n
            pi, pj, ri, rj = samples[i], samples[j], rights[i], rights[j]
            a_in, a_out = pi + ri * (side * d_in), pi + ri * (side * d_out)
            b_in, b_out = pj + rj * (side * d_in), pj + rj * (side * d_out)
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

            g0 = bm_g.verts.new(to_b(a_in.x, a_in.y + barrier_h, a_in.z))
            g1 = bm_g.verts.new(to_b(b_in.x, b_in.y + barrier_h, b_in.z))
            g2 = bm_g.verts.new(to_b(b_in.x, b_in.y + barrier_h + 0.010, b_in.z))
            g3 = bm_g.verts.new(to_b(a_in.x, a_in.y + barrier_h + 0.010, a_in.z))
            bm_g.faces.new([g0, g1, g2, g3])
        bmesh.ops.recalc_face_normals(bm_g, faces=bm_g.faces)
        bm_g.to_mesh(gmesh)
        bm_g.free()
        gobj = bpy.data.objects.new(f"RaceTrack_LED_{led_key}", gmesh)
        bpy.context.collection.objects.link(gobj)
        gobj.data.materials.append(mats[led_key])

    bmesh.ops.recalc_face_normals(bm_w, faces=bm_w.faces)
    bm_w.to_mesh(wmesh)
    bm_w.free()
    wobj = bpy.data.objects.new("RaceTrack_Barriers", wmesh)
    bpy.context.collection.objects.link(wobj)
    wobj.data.materials.append(mats["barrier"])

    # 5. Sleek Support Pillars under Elevated Viaduct (resting cleanly on floor or coffee table top!)
    for i in range(0, n, 7):
        p = samples[i]
        if p.y > 0.07:
            # Over Coffee Table (X: [0.56, 1.62], Z: [-0.14, 0.44], Y=0.50): short rubber feet on tabletop!
            on_table = (0.56 <= p.x <= 1.62 and -0.14 <= p.z <= 0.44)
            y_base = 0.50 if on_table else 0.0
            h_pil = (p.y - 0.014) - y_base
            if h_pil > 0.018:
                r = rights[i]
                for s in (-half_w * 0.72, half_w * 0.72):
                    add_cylinder(f"RaceTrack_Pillar_{i}_{int(s*100)}",
                                 p.x + r.x * s, y_base + h_pil * 0.5, p.z + r.z * s,
                                 0.013, h_pil, mats["pillar"], segments=10)

    # 6. Start / Finish Neon Gantry Arch placed cleanly mid-straight (index 26) so ALL 4 grid slots sit on the dead-straight TV section!
    start_idx = 26
    spawn_idx = (start_idx - 3) % n
    sp, st, sr = samples[start_idx], tangents[start_idx], rights[start_idx]
    spawn_p, spawn_t = samples[spawn_idx], tangents[spawn_idx]
    start_yaw = math.atan2(spawn_t.x, spawn_t.z)
    ang_b = math.atan2(-st.z, st.x)

    # Checkered Start/Finish Line
    for row in range(2):
        for sq in range(8):
            m_sq = mats["curb_white"] if (row + sq) % 2 == 0 else mats["black"]
            u = -half_w + (sq + 0.5) * (2 * half_w / 8.0)
            v = (row - 0.5) * 0.038
            pos = sp + sr * u + st * v
            add_box(f"StartGrid_{row}_{sq}", pos.x - 0.020, pos.x + 0.020,
                    pos.y + 0.002, pos.y + 0.005, pos.z - 0.020, pos.z + 0.020, m_sq, rot_z=ang_b)

    # Sleek Glowing Arch Posts + Beam + 3 Starting Lights proportioned to mini-cars
    arch_h = 0.34
    for sname, sgn in [("L", -1.0), ("R", 1.0)]:
        pp = sp + sr * (sgn * (half_w + 0.05))
        add_cylinder(f"StartArch_Post_{sname}", pp.x, pp.y + arch_h * 0.5, pp.z, 0.018, arch_h, mats["barrier"], 16)
        add_cylinder(f"StartArch_LED_{sname}", pp.x, pp.y + arch_h * 0.55, pp.z, 0.021, 0.14, mats["neon_orange"], 16)
    cross_w = (half_w + 0.065) * 2.0
    cb_mesh = bpy.data.meshes.new("StartArch_Beam")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(0.045, cross_w, 0.065), verts=bm.verts)
    bm.to_mesh(cb_mesh)
    bm.free()
    cb_obj = bpy.data.objects.new("StartArch_Beam", cb_mesh)
    bpy.context.collection.objects.link(cb_obj)
    cb_obj.location = to_b(sp.x, sp.y + arch_h, sp.z)
    cb_obj.rotation_euler = (0.0, 0.0, ang_b)
    cb_obj.data.materials.append(mats["barrier"])
    for bi, off in enumerate((-0.11, 0.0, 0.11)):
        lp = sp + sr * off
        add_cylinder(f"StartArch_Light_{bi}", lp.x, lp.y + arch_h - 0.004, lp.z, 0.018, 0.056, mats["neon_cyan"], 16, axis="X")

    # 7. Three Glowing Turbo Boost Pads (White Door Straight, Coffee Table Skyway, Bedside Backstraight!)
    boost_indices = [44, 128, 240]
    boost_pads = []
    for bnum, bi in enumerate(boost_indices):
        bp, bt = samples[bi], tangents[bi]
        boost_pads.append({
            "x": round(bp.x, 4), "y": round(bp.y, 4), "z": round(bp.z, 4),
            "tx": round(bt.x, 4), "tz": round(bt.z, 4), "radius": 0.22,
        })
        ang_pad = math.atan2(-bt.z, bt.x)
        for ci, off_f in enumerate((-0.085, 0.0, 0.085)):
            cp = bp + bt * off_f
            pm = bpy.data.meshes.new(f"BoostPad_{bnum}_{ci}")
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0)
            bmesh.ops.scale(bm, vec=(0.036, half_w * 1.38, 0.006), verts=bm.verts)
            bm.to_mesh(pm)
            bm.free()
            po = bpy.data.objects.new(f"BoostPad_{bnum}_{ci}", pm)
            bpy.context.collection.objects.link(po)
            po.location = to_b(cp.x, cp.y + 0.004, cp.z)
            po.rotation_euler = (0.0, 0.0, ang_pad)
            po.data.materials.append(mats["neon_cyan"] if ci != 1 else mats["neon_orange"])

    # Export GLB
    bpy.ops.export_scene.gltf(
        filepath=OUT_GLB,
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_materials="EXPORT",
    )

    # Checkpoints evenly distributed along loop
    checkpoints = []
    for k in range(8):
        idx = (start_idx + int(k * n / 8)) % n
        p, t = samples[idx], tangents[idx]
        checkpoints.append({
            "index": k, "splineIndex": idx,
            "x": round(p.x, 4), "y": round(p.y, 4), "z": round(p.z, 4),
            "tx": round(t.x, 4), "tz": round(t.z, 4),
        })

    data = {
        "totalLength": round(total_len, 3),
        "halfWidth": half_w,
        "kartScale": 1.0,
        "startIndex": spawn_idx,
        "startPos": {
            "x": round(spawn_p.x, 4),
            "y": round(spawn_p.y + 0.015, 4),
            "z": round(spawn_p.z, 4),
            "yaw": round(start_yaw, 5),
        },
        "spline": [
            {
                "x": round(samples[i].x, 4), "y": round(samples[i].y, 4), "z": round(samples[i].z, 4),
                "tx": round(tangents[i].x, 4), "ty": round(tangents[i].y, 4), "tz": round(tangents[i].z, 4),
                "rx": round(rights[i].x, 4), "rz": round(rights[i].z, 4),
            }
            for i in range(n)
        ],
        "branches": [],
        "checkpoints": checkpoints,
        "boostPads": boost_pads,
        "room": {"width": 5.64, "depth": 3.08, "height": 2.58},
        "colliders": [],
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    sz = os.path.getsize(OUT_GLB)
    print(f"Exported {OUT_GLB} ({sz/1024:.1f} KB, length={total_len:.2f}m) + {OUT_JSON}")


if __name__ == "__main__":
    main()
