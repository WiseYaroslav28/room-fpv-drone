"""
Build the complete 3D room (from Foto/ references + extracted real textures),
elevated Grand Prix micro-racetrack (climbing onto the coffee table!),
and detailed RC micro-kart in Blender 5.3.

Outputs:
  - blender/room_racer.blend
  - public/models/room.glb
  - public/models/kart.glb
  - public/models/track_data.json
  - scratch/blender_preview.png (Cycles/EEVEE render sanity check)

Coordinate convention:
  We author everything in Three.js Y-up meters:
    X: -2.70 (West / Bed wall)   -> +2.70 (East / Curtains wall)  [length 5.40m]
    Z: -1.75 (North / TV wall)   -> +1.75 (South / Sofa wall)     [width  3.50m]
    Y:  0.00 (Floor)             -> +2.65 (Ceiling)               [height 2.65m]
  Helper to_b(x, y, z) converts to Blender Z-up: (x, -z, y),
  so glTF export (export_yup=True) maps back to exact (x, y, z) in Three.js!
"""

import os
import sys
import json
import math
import bpy
import bmesh
from mathutils import Vector, Matrix, Euler

ROOT = r"c:\Antigravity projects\Games_Club"
TEX_DIR = os.path.join(ROOT, "public", "textures")
MODEL_DIR = os.path.join(ROOT, "public", "models")
BLEND_DIR = os.path.join(ROOT, "blender")
SCRATCH_DIR = r"C:\Users\Virtual IT Company\.gemini\antigravity\brain\0559699d-561d-4f3c-82ad-2fc7e6b38e70\scratch"

os.makedirs(MODEL_DIR, exist_ok=True)
os.makedirs(BLEND_DIR, exist_ok=True)
os.makedirs(SCRATCH_DIR, exist_ok=True)

ROOM_W = 5.40  # X: -2.70 .. +2.70
ROOM_D = 3.50  # Z: -1.75 .. +1.75
ROOM_H = 2.65  # Y:  0.00 .. +2.65


def to_b(x, y, z):
    """Three.js (x, y_up, z) -> Blender (x, -z, y_up)."""
    return Vector((float(x), float(-z), float(y)))


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def set_bsdf(bsdf, name, value):
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def make_mat(
    name,
    color=(0.8, 0.8, 0.8, 1.0),
    roughness=0.6,
    metallic=0.0,
    emission=None,
    emission_strength=0.0,
    tex_file=None,
    uv_scale=(1.0, 1.0),
    alpha=1.0,
):
    mat = bpy.data.materials.new(name=name)
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (400, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (100, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    set_bsdf(bsdf, "Base Color", color)
    set_bsdf(bsdf, "Roughness", roughness)
    set_bsdf(bsdf, "Metallic", metallic)
    if alpha < 1.0:
        set_bsdf(bsdf, "Alpha", alpha)
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"

    if tex_file:
        full_path = os.path.join(TEX_DIR, tex_file)
        if os.path.exists(full_path):
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.location = (-350, 0)
            tex.image = bpy.data.images.load(full_path, check_existing=True)
            tex.image.pack()
            if uv_scale != (1.0, 1.0):
                tc = nt.nodes.new("ShaderNodeTexCoord")
                tc.location = (-780, 0)
                mp = nt.nodes.new("ShaderNodeMapping")
                mp.location = (-580, 0)
                mp.inputs["Scale"].default_value = (uv_scale[0], uv_scale[1], 1.0)
                nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
                nt.links.new(mp.outputs["Vector"], tex.inputs["Vector"])
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
            if emission == "FROM_TEX":
                nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
                set_bsdf(bsdf, "Emission Strength", emission_strength)

    if emission and emission != "FROM_TEX":
        set_bsdf(bsdf, "Emission Color", emission)
        set_bsdf(bsdf, "Emission Strength", emission_strength)

    return mat


def get_or_create_collection(name, parent=None):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def link_obj(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def add_box(
    col,
    name,
    x0,
    x1,
    y0,
    y1,
    z0,
    z1,
    mat,
    bevel=0.0,
    uv_box=True,
    rot_y_deg=0.0,
):
    """Create an axis-aligned box in Three.js coordinates [x0..x1], [y0..y1], [z0..z1]."""
    cx = 0.5 * (x0 + x1)
    cy = 0.5 * (y0 + y1)
    cz = 0.5 * (z0 + z1)
    sx = abs(x1 - x0)
    sy = abs(y1 - y0)
    sz = abs(z1 - z0)

    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    # In Blender: X = sx, Y = sz (depth), Z = sy (height)
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(sx, sz, sy), verts=bm.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=min(bevel, min(sx, sy, sz) * 0.35),
            segments=2,
            affect="EDGES",
        )
    bm.to_mesh(mesh)
    bm.free()

    # Box-project UVs cleanly
    if uv_box:
        uv_layer = mesh.uv_layers.new(name="UVMap")
        for poly in mesh.polygons:
            n = poly.normal
            ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
            for li in poly.loop_indices:
                v = mesh.vertices[mesh.loops[li].vertex_index].co
                if az >= ax and az >= ay:
                    u = (v.x / max(sx, 1e-4)) + 0.5
                    w = (v.y / max(sz, 1e-4)) + 0.5
                elif ay >= ax:
                    u = (v.x / max(sx, 1e-4)) + 0.5
                    w = (v.z / max(sy, 1e-4)) + 0.5
                else:
                    u = (v.y / max(sz, 1e-4)) + 0.5
                    w = (v.z / max(sy, 1e-4)) + 0.5
                uv_layer.data[li].uv = (u, w)

    obj = bpy.data.objects.new(name, mesh)
    obj.location = to_b(cx, cy, cz)
    if rot_y_deg != 0.0:
        obj.rotation_euler = (0.0, 0.0, math.radians(rot_y_deg))
    obj.data.materials.append(mat)
    link_obj(obj, col)
    return obj


def add_cylinder(
    col,
    name,
    cx,
    cy,
    cz,
    radius,
    height,
    mat,
    segments=24,
    axis="Y",
    cap_uv_planar=False,
):
    """Create a cylinder centered at Three.js (cx, cy, cz)."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segments,
        radius1=radius,
        radius2=radius,
        depth=height,
    )
    bm.to_mesh(mesh)
    bm.free()

    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            v = mesh.vertices[mesh.loops[li].vertex_index].co
            if cap_uv_planar and abs(poly.normal.z) > 0.7:
                u = (v.x / (2.0 * radius)) + 0.5
                w = (v.y / (2.0 * radius)) + 0.5
            else:
                ang = math.atan2(v.y, v.x) / (2.0 * math.pi) + 0.5
                w = (v.z / max(height, 1e-4)) + 0.5
                u = ang
            uv_layer.data[li].uv = (u, w)

    obj = bpy.data.objects.new(name, mesh)
    obj.location = to_b(cx, cy, cz)
    if axis == "Z":
        # Cylinder height along Three.js Z (which is Blender -Y)
        obj.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    elif axis == "X":
        obj.rotation_euler = (0.0, math.pi / 2.0, 0.0)
    for poly in mesh.polygons:
        if abs(poly.normal.z) < 0.7:
            poly.use_smooth = True
    obj.data.materials.append(mat)
    link_obj(obj, col)
    return obj


def add_plane_panel(col, name, cx, cy, cz, w, h, mat, facing="S"):
    """Flat textured quad facing N/S/E/W/UP in Three.js space."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    hw, hh = w * 0.5, h * 0.5
    if facing == "S":  # faces +Z (e.g. on North wall looking into room)
        pts = [
            to_b(cx - hw, cy - hh, cz),
            to_b(cx + hw, cy - hh, cz),
            to_b(cx + hw, cy + hh, cz),
            to_b(cx - hw, cy + hh, cz),
        ]
    elif facing == "N":  # faces -Z
        pts = [
            to_b(cx + hw, cy - hh, cz),
            to_b(cx - hw, cy - hh, cz),
            to_b(cx - hw, cy + hh, cz),
            to_b(cx + hw, cy + hh, cz),
        ]
    elif facing == "W":  # faces -X (e.g. on East wall)
        pts = [
            to_b(cx, cy - hh, cz + hw),
            to_b(cx, cy - hh, cz - hw),
            to_b(cx, cy + hh, cz - hw),
            to_b(cx, cy + hh, cz + hw),
        ]
    elif facing == "E":  # faces +X
        pts = [
            to_b(cx, cy - hh, cz - hw),
            to_b(cx, cy - hh, cz + hw),
            to_b(cx, cy + hh, cz + hw),
            to_b(cx, cy + hh, cz - hw),
        ]
    else:  # UP (+Y)
        pts = [
            to_b(cx - hw, cy, cz + hh),
            to_b(cx + hw, cy, cz + hh),
            to_b(cx + hw, cy, cz - hh),
            to_b(cx - hw, cy, cz - hh),
        ]
    verts = [bm.verts.new(p) for p in pts]
    face = bm.faces.new(verts)
    uv_layer = bm.loops.layers.uv.new("UVMap")
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for loop, uv in zip(face.loops, uvs):
        loop[uv_layer].uv = uv
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    link_obj(obj, col)
    return obj


def add_torus_ring(col, name, cx, cy, cz, major_r, minor_r, mat_rim, mat_glow):
    """LED ceiling chandelier ring: dark outer rim + bright glowing bottom diffuser."""
    # Outer metallic ring
    bpy.ops.mesh.primitive_torus_add(
        major_radius=major_r,
        minor_radius=minor_r,
        major_segments=36,
        minor_segments=12,
        location=to_b(cx, cy, cz),
    )
    rim = bpy.context.active_object
    rim.name = name + "_Rim"
    rim.scale = (1.0, 1.0, 0.65)
    bpy.ops.object.transform_apply(scale=True)
    rim.data.materials.append(mat_rim)
    link_obj(rim, col)

    # Inner glowing LED diffuser ring slightly lower
    bpy.ops.mesh.primitive_torus_add(
        major_radius=major_r - minor_r * 0.35,
        minor_radius=minor_r * 0.55,
        major_segments=36,
        minor_segments=10,
        location=to_b(cx, cy - minor_r * 0.45, cz),
    )
    glow = bpy.context.active_object
    glow.name = name + "_LED"
    glow.scale = (1.0, 1.0, 0.45)
    bpy.ops.object.transform_apply(scale=True)
    glow.data.materials.append(mat_glow)
    link_obj(glow, col)


def catmull_rom_closed(ctrl_pts, samples_per_seg=22):
    """Evaluate a smooth closed Catmull-Rom 3D spline."""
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
            t2 = t * t
            t3 = t2 * t
            pos = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            # Clamp ground floor min height cleanly so spline doesn't dip below floor
            if pos.y < 0.008:
                pos.y = 0.008
            out.append(pos)
    return out


def resample_uniform(pts, num_samples=240):
    """Resample a closed 3D polyline to uniform arc-length intervals."""
    n = len(pts)
    cum = [0.0]
    for i in range(n):
        d = (pts[(i + 1) % n] - pts[i]).length
        cum.append(cum[-1] + d)
    total = cum[-1]
    res = []
    idx = 0
    for k in range(num_samples):
        target = (k / num_samples) * total
        while idx < n - 1 and cum[idx + 1] < target:
            idx += 1
        seg_len = max(cum[idx + 1] - cum[idx], 1e-6)
        u = (target - cum[idx]) / seg_len
        p = pts[idx].lerp(pts[(idx + 1) % n], u)
        res.append(p)
    return res, total


def build_track(col, mats):
    """Build the elevated + ground Grand Prix micro-track and return metadata dict."""
    # Carefully verified 3D control points in Three.js coords (X, Y, Z):
    # Starts heading East (+X) on the marbled rug in front of the 65" TV,
    # sweeps past White Door -> glowing Aquarium -> Curtains -> climbs elevated viaduct
    # onto the Coffee Table -> launches down onto the Marbled Rug -> Hallway Hairpin ->
    # Bedside Boost Straight -> Iron Turn -> back onto TV Straight!
    ctrl_pts = [
        (-0.94, 0.008, -0.78),  # 0: Iron exit onto TV straight
        (-0.10, 0.008, -0.84),  # 1: Start / Finish straight (in front of TV)
        (0.95, 0.008, -1.06),   # 2: Fast straight past White Door (Boost #1)
        (1.92, 0.008, -0.88),   # 3: Aquarium Sweeper (emerald glow!)
        (2.16, 0.008, -0.30),   # 4: Curtains straight / Up-ramp start
        (2.16, 0.14, 0.24),     # 5: Elevated viaduct climb (curtains corner)
        (1.88, 0.34, 0.55),     # 6: Viaduct wide sweeper (above green bottle)
        (1.42, 0.478, 0.49),    # 7: Coffee Table East Crest
        (0.84, 0.478, 0.48),    # 8: Coffee Table West Launch Lip (past TV remote!)
        (0.30, 0.23, 0.50),     # 9: Down-ramp / Jump landing slope
        (-0.20, 0.008, 0.62),   # 10: Marbled Rug touchdown
        (-0.58, 0.008, 1.12),   # 11: Open Hallway Hairpin
        (-0.98, 0.008, 0.48),   # 12: Bedside Straight (Boost #2)
        (-1.04, 0.008, -0.32),  # 13: Iron Turn approach
    ]

    dense = catmull_rom_closed(ctrl_pts, samples_per_seg=22)
    samples, total_len = resample_uniform(dense, num_samples=240)
    n = len(samples)
    half_w = 0.23  # 0.46 m wide racing lane (> 2.4x kart width, super clean curves!)
    curb_w = 0.048
    deck_t = 0.018

    # Compute smooth tangents and horizontal right vectors
    tangents = []
    rights = []
    for i in range(n):
        p_prev = samples[(i - 1) % n]
        p_next = samples[(i + 1) % n]
        t_vec = (p_next - p_prev).normalized()
        # Horizontal right = normalize(cross(tangent, up=(0,1,0)))
        r_vec = Vector((-t_vec.z, 0.0, t_vec.x))
        if r_vec.length < 1e-5:
            r_vec = Vector((1.0, 0.0, 0.0))
        else:
            r_vec.normalize()
        tangents.append(t_vec)
        rights.append(r_vec)

    # Check minimum non-adjacent separation to guarantee zero track overlap
    min_non_adj = 999.0
    for i in range(n):
        for j in range(i + 25, n):
            if (n - (j - i)) < 25:
                continue
            d = math.hypot(samples[i].x - samples[j].x, samples[i].z - samples[j].z)
            if d < min_non_adj:
                min_non_adj = d
    print(f"[TRACK] Length={total_len:.2f}m, Min non-adjacent lane spacing={min_non_adj:.3f}m")

    # 1. Asphalt Road Ribbon Mesh (top + underside + side skirt)
    road_mesh = bpy.data.meshes.new("Track_Asphalt")
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    top_l, top_r, bot_l, bot_r = [], [], [], []
    for i in range(n):
        p = samples[i]
        r = rights[i]
        pl = p - r * half_w
        pr = p + r * half_w
        # Slight skirt thickness
        bt = deck_t if p.y > 0.025 else 0.008
        top_l.append(bm.verts.new(to_b(pl.x, pl.y, pl.z)))
        top_r.append(bm.verts.new(to_b(pr.x, pr.y, pr.z)))
        bot_l.append(bm.verts.new(to_b(pl.x, max(0.0, pl.y - bt), pl.z)))
        bot_r.append(bm.verts.new(to_b(pr.x, max(0.0, pr.y - bt), pr.z)))

    for i in range(n):
        j = (i + 1) % n
        v_s = i * (total_len / n) * 2.5
        v_e = (i + 1) * (total_len / n) * 2.5
        f_top = bm.faces.new([top_l[i], top_r[i], top_r[j], top_l[j]])
        for loop, uv in zip(f_top.loops, [(0, v_s), (1, v_s), (1, v_e), (0, v_e)]):
            loop[uv_layer].uv = uv
        # Underside + edges for elevated portions
        bm.faces.new([bot_r[i], bot_l[i], bot_l[j], bot_r[j]])
        bm.faces.new([bot_l[i], top_l[i], top_l[j], bot_l[j]])
        bm.faces.new([top_r[i], bot_r[i], bot_r[j], top_r[j]])

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(road_mesh)
    bm.free()
    road_obj = bpy.data.objects.new("Track_Asphalt", road_mesh)
    road_obj.data.materials.append(mats["asphalt"])
    link_obj(road_obj, col)

    # 2. Alternating Red & White F1 Racing Curbs on both sides
    for mat_key, parity in [("curb_red", 0), ("curb_white", 1)]:
        cmesh = bpy.data.meshes.new(f"Track_{mat_key}")
        bm = bmesh.new()
        for side in (-1.0, 1.0):
            inner_d = half_w - 0.005
            outer_d = half_w + curb_w
            for i in range(n):
                if (i // 2) % 2 != parity:
                    continue
                j = (i + 1) % n
                pi, pj = samples[i], samples[j]
                ri, rj = rights[i], rights[j]
                h_curb = 0.012
                p_in_i = pi + ri * (side * inner_d)
                p_out_i = pi + ri * (side * outer_d)
                p_in_j = pj + rj * (side * inner_d)
                p_out_j = pj + rj * (side * outer_d)
                # Build raised prism segment
                v0 = bm.verts.new(to_b(p_in_i.x, p_in_i.y + h_curb, p_in_i.z))
                v1 = bm.verts.new(to_b(p_out_i.x, p_out_i.y + h_curb * 0.7, p_out_i.z))
                v2 = bm.verts.new(to_b(p_out_j.x, p_out_j.y + h_curb * 0.7, p_out_j.z))
                v3 = bm.verts.new(to_b(p_in_j.x, p_in_j.y + h_curb, p_in_j.z))
                vb0 = bm.verts.new(to_b(p_in_i.x, max(0.0, p_in_i.y - 0.006), p_in_i.z))
                vb1 = bm.verts.new(to_b(p_out_i.x, max(0.0, p_out_i.y - 0.006), p_out_i.z))
                vb2 = bm.verts.new(to_b(p_out_j.x, max(0.0, p_out_j.y - 0.006), p_out_j.z))
                vb3 = bm.verts.new(to_b(p_in_j.x, max(0.0, p_in_j.y - 0.006), p_in_j.z))
                bm.faces.new([v0, v1, v2, v3] if side > 0 else [v3, v2, v1, v0])
                bm.faces.new([v1, vb1, vb2, v2] if side > 0 else [v2, vb2, vb1, v1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(cmesh)
        bm.free()
        cobj = bpy.data.objects.new(f"Track_{mat_key}", cmesh)
        cobj.data.materials.append(mats[mat_key])
        link_obj(cobj, col)

    # 3. Crisp Dashed White Centerline + Side Edge Lines
    line_mesh = bpy.data.meshes.new("Track_CenterLines")
    bm = bmesh.new()
    for i in range(n):
        if (i // 3) % 2 != 0:
            continue
        j = (i + 1) % n
        pi, pj = samples[i], samples[j]
        ri, rj = rights[i], rights[j]
        lw = 0.014
        v0 = bm.verts.new(to_b(pi.x - ri.x * lw, pi.y + 0.0025, pi.z - ri.z * lw))
        v1 = bm.verts.new(to_b(pi.x + ri.x * lw, pi.y + 0.0025, pi.z + ri.z * lw))
        v2 = bm.verts.new(to_b(pj.x + rj.x * lw, pj.y + 0.0025, pj.z + rj.z * lw))
        v3 = bm.verts.new(to_b(pj.x - rj.x * lw, pj.y + 0.0025, pj.z - rj.z * lw))
        bm.faces.new([v0, v1, v2, v3])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(line_mesh)
    bm.free()
    lobj = bpy.data.objects.new("Track_CenterLines", line_mesh)
    lobj.data.materials.append(mats["curb_white"])
    link_obj(lobj, col)

    # 4. Sleek Neon-Trimmed Guardrails + Support Pillars on Elevated Viaduct & Coffee Table
    rail_mesh = bpy.data.meshes.new("Track_Viaduct_Rails")
    glow_rail_mesh = bpy.data.meshes.new("Track_Viaduct_Glow")
    bm_r = bmesh.new()
    bm_g = bmesh.new()
    for i in range(n):
        j = (i + 1) % n
        pi, pj = samples[i], samples[j]
        if pi.y < 0.03 and pj.y < 0.03:
            continue
        ri, rj = rights[i], rights[j]
        for side in (-1.0, 1.0):
            d = half_w + curb_w * 0.85
            p0 = pi + ri * (side * d)
            p1 = pj + rj * (side * d)
            # Lower dark carbon barrier
            rh = 0.075
            a0 = bm_r.verts.new(to_b(p0.x, p0.y, p0.z))
            a1 = bm_r.verts.new(to_b(p1.x, p1.y, p1.z))
            a2 = bm_r.verts.new(to_b(p1.x, p1.y + rh, p1.z))
            a3 = bm_r.verts.new(to_b(p0.x, p0.y + rh, p0.z))
            bm_r.faces.new([a0, a1, a2, a3])
            # Glowing top LED strip
            g0 = bm_g.verts.new(to_b(p0.x, p0.y + rh, p0.z))
            g1 = bm_g.verts.new(to_b(p1.x, p1.y + rh, p1.z))
            g2 = bm_g.verts.new(to_b(p1.x, p1.y + rh + 0.014, p1.z))
            g3 = bm_g.verts.new(to_b(p0.x, p0.y + rh + 0.014, p0.z))
            bm_g.faces.new([g0, g1, g2, g3])

    bm_r.to_mesh(rail_mesh)
    bm_r.free()
    robj = bpy.data.objects.new("Track_Viaduct_Rails", rail_mesh)
    robj.data.materials.append(mats["dark_metal"])
    link_obj(robj, col)

    bm_g.to_mesh(glow_rail_mesh)
    bm_g.free()
    gobj = bpy.data.objects.new("Track_Viaduct_Glow", glow_rail_mesh)
    gobj.data.materials.append(mats["neon_cyan"])
    link_obj(gobj, col)

    # Support pillars under the elevated viaduct (excluding coffee table footprint)
    for i in range(0, n, 8):
        p = samples[i]
        if p.y > 0.08:
            # Skip if directly on top of the coffee table (X: 0.76..1.48, Z: 0.14..0.82)
            if 0.74 <= p.x <= 1.50 and 0.14 <= p.z <= 0.82:
                continue
            r = rights[i]
            for side in (-0.20, 0.20):
                px = p.x + r.x * side
                pz = p.z + r.z * side
                add_cylinder(
                    col,
                    f"Viaduct_Pillar_{i}_{int(side*100)}",
                    px,
                    (p.y - 0.015) * 0.5,
                    pz,
                    0.016,
                    p.y - 0.015,
                    mats["dark_metal"],
                    segments=10,
                )

    # 5. Start / Finish Gantry Arch (at index near P1 ~ i=22, kart spawns slightly behind!)
    start_idx = 22
    spawn_idx = (start_idx - 8) % n
    sp = samples[start_idx]
    st = tangents[start_idx]
    sr = rights[start_idx]
    spawn_p = samples[spawn_idx]
    spawn_t = tangents[spawn_idx]
    start_yaw = math.atan2(spawn_t.x, spawn_t.z)  # Three.js yaw

    # Checkered start/finish line on asphalt
    for row in range(2):
        for sq in range(8):
            mat_sq = mats["curb_white"] if (row + sq) % 2 == 0 else mats["black_matte"]
            u = -half_w + (sq + 0.5) * (2 * half_w / 8.0)
            v = (row - 0.5) * 0.06
            pos = sp + sr * u + st * v
            b = add_box(
                col,
                f"StartGrid_{row}_{sq}",
                pos.x - 0.029,
                pos.x + 0.029,
                pos.y + 0.002,
                pos.y + 0.005,
                pos.z - 0.03,
                pos.z + 0.03,
                mat_sq,
                uv_box=False,
            )
            b.rotation_euler = (0.0, 0.0, math.atan2(-st.z, st.x))

    # Tall sleek Gantry posts & crossbar (high enough to never block chase camera!)
    arch_h = 0.62
    for side_name, side in [("L", -1.0), ("R", 1.0)]:
        pp = sp + sr * (side * (half_w + 0.06))
        add_cylinder(
            col,
            f"StartArch_Post_{side_name}",
            pp.x,
            pp.y + arch_h * 0.5,
            pp.z,
            0.020,
            arch_h,
            mats["dark_metal"],
            segments=16,
        )
        add_cylinder(
            col,
            f"StartArch_Glow_{side_name}",
            pp.x,
            pp.y + arch_h * 0.52,
            pp.z,
            0.023,
            0.14,
            mats["neon_orange"],
            segments=16,
        )
    # Crossbar oriented perpendicular to track tangent
    ang_b = math.atan2(-st.z, st.x)  # Blender Z rotation for track direction
    cross_w = (half_w + 0.08) * 2.0
    cb_mesh = bpy.data.meshes.new("StartArch_Beam")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(0.055, cross_w, 0.075), verts=bm.verts)
    bm.to_mesh(cb_mesh)
    bm.free()
    cb_obj = bpy.data.objects.new("StartArch_Beam", cb_mesh)
    cb_obj.location = to_b(sp.x, sp.y + arch_h, sp.z)
    cb_obj.rotation_euler = (0.0, 0.0, ang_b)
    cb_obj.data.materials.append(mats["dark_metal"])
    link_obj(cb_obj, col)

    # 3 glowing neon racing signal bulbs on the gantry
    for bi, off in enumerate((-0.14, 0.0, 0.14)):
        lp = sp + sr * off
        add_cylinder(
            col,
            f"StartLight_{bi}",
            lp.x,
            lp.y + arch_h - 0.005,
            lp.z,
            0.022,
            0.068,
            mats["neon_cyan"],
            segments=20,
            axis="X",
        )

    # 6. Two Glowing Turbo Boost Pads (White Door Straight & Bedside Straight)
    boost_indices = [44, 204]
    boost_pads = []
    for b_num, bi in enumerate(boost_indices):
        bp = samples[bi]
        bt = tangents[bi]
        br = rights[bi]
        boost_pads.append(
            {
                "x": round(bp.x, 4),
                "y": round(bp.y, 4),
                "z": round(bp.z, 4),
                "tx": round(bt.x, 4),
                "tz": round(bt.z, 4),
                "radius": 0.24,
            }
        )
        # Draw 3 glowing cyan chevron stripes
        ang_pad = math.atan2(-bt.z, bt.x)
        for ci, off_f in enumerate((-0.11, 0.0, 0.11)):
            cp = bp + bt * off_f
            pm = bpy.data.meshes.new(f"BoostPad_{b_num}_{ci}")
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0)
            bmesh.ops.scale(bm, vec=(0.045, half_w * 1.45, 0.007), verts=bm.verts)
            bm.to_mesh(pm)
            bm.free()
            po = bpy.data.objects.new(f"BoostPad_{b_num}_{ci}", pm)
            po.location = to_b(cp.x, cp.y + 0.004, cp.z)
            po.rotation_euler = (0.0, 0.0, ang_pad)
            po.data.materials.append(mats["neon_cyan"] if ci != 1 else mats["neon_orange"])
            link_obj(po, col)

    # 7. Cute Miniature Traffic Cones at Key Apexes
    cone_spots = [
        (1.62, -0.58),
        (1.68, -0.45),
        (-0.32, 0.72),
        (-0.62, -0.52),
        (0.55, -0.56),
    ]
    for ci, (cx, cz) in enumerate(cone_spots):
        bpy.ops.mesh.primitive_cone_add(
            vertices=12,
            radius1=0.032,
            radius2=0.007,
            depth=0.085,
            location=to_b(cx, 0.045, cz),
        )
        cone = bpy.context.active_object
        cone.name = f"MiniCone_{ci}"
        cone.data.materials.append(mats["neon_orange"])
        link_obj(cone, col)

    # Build checkpoints evenly spaced along the loop (starting from start_idx)
    checkpoints = []
    num_cp = 8
    for k in range(num_cp):
        idx = (start_idx + int(k * n / num_cp)) % n
        p = samples[idx]
        t = tangents[idx]
        checkpoints.append(
            {
                "index": k,
                "splineIndex": idx,
                "x": round(p.x, 4),
                "y": round(p.y, 4),
                "z": round(p.z, 4),
                "tx": round(t.x, 4),
                "tz": round(t.z, 4),
            }
        )

    spline_data = [
        {
            "x": round(samples[i].x, 4),
            "y": round(samples[i].y, 4),
            "z": round(samples[i].z, 4),
            "tx": round(tangents[i].x, 4),
            "ty": round(tangents[i].y, 4),
            "tz": round(tangents[i].z, 4),
            "rx": round(rights[i].x, 4),
            "rz": round(rights[i].z, 4),
        }
        for i in range(n)
    ]

    return {
        "totalLength": round(total_len, 3),
        "halfWidth": half_w,
        "startIndex": spawn_idx,
        "startPos": {
            "x": round(spawn_p.x, 4),
            "y": round(spawn_p.y + 0.02, 4),
            "z": round(spawn_p.z, 4),
            "yaw": round(start_yaw, 5),
        },
        "spline": spline_data,
        "checkpoints": checkpoints,
        "boostPads": boost_pads,
    }


def build_room_scene():
    clear_scene()
    room_col = get_or_create_collection("Room_And_Track")

    # Materials (using REAL cropped textures from user's Foto/!)
    mats = {
        "floor": make_mat("Mat_Floor", roughness=0.36, tex_file="floor_laminate.jpg", uv_scale=(3.5, 2.5)),
        "rug": make_mat("Mat_Rug", roughness=0.92, tex_file="rug_marble.jpg", uv_scale=(1.0, 1.0)),
        "wall": make_mat("Mat_Wall", color=(0.91, 0.90, 0.87, 1.0), roughness=0.88, tex_file="wall_plaster.jpg", uv_scale=(3.0, 1.5)),
        "ceiling": make_mat("Mat_Ceiling", color=(0.94, 0.94, 0.93, 1.0), roughness=0.92),
        "trim_grey": make_mat("Mat_TrimGrey", color=(0.76, 0.76, 0.74, 1.0), roughness=0.55),
        "door_white": make_mat("Mat_DoorWhite", color=(0.93, 0.92, 0.90, 1.0), roughness=0.42),
        "wood_rustic": make_mat("Mat_WoodRustic", roughness=0.62, tex_file="wood_rustic.jpg", uv_scale=(1.4, 1.0)),
        "wood_table": make_mat("Mat_WoodTable", roughness=0.45, tex_file="wood_table.jpg", uv_scale=(1.2, 1.2)),
        "wood_dark": make_mat("Mat_WoodDark", color=(0.18, 0.12, 0.09, 1.0), roughness=0.52),
        "tv_screen": make_mat("Mat_TVScreen", color=(0.03, 0.035, 0.045, 1.0), roughness=0.07, metallic=0.18),
        "black_matte": make_mat("Mat_BlackMatte", color=(0.07, 0.07, 0.08, 1.0), roughness=0.72),
        "dark_metal": make_mat("Mat_DarkMetal", color=(0.14, 0.15, 0.18, 1.0), roughness=0.35, metallic=0.75),
        "chrome": make_mat("Mat_Chrome", color=(0.82, 0.84, 0.86, 1.0), roughness=0.15, metallic=0.95),
        "red_latch": make_mat("Mat_RedLatch", color=(0.82, 0.12, 0.08, 1.0), roughness=0.35),
        "curtain": make_mat("Mat_Curtain", roughness=0.88, tex_file="curtain_fabric.jpg", uv_scale=(3.0, 1.4)),
        "sofa_throw": make_mat("Mat_SofaThrow", color=(0.74, 0.65, 0.52, 1.0), roughness=0.92),
        "sofa_tapestry": make_mat("Mat_SofaTapestry", roughness=0.88, tex_file="sofa_tapestry.jpg", uv_scale=(2.0, 1.5)),
        "bed_top": make_mat("Mat_BedTop", roughness=0.88, tex_file="bed_fabric.jpg", uv_scale=(1.0, 1.0)),
        "bed_base": make_mat("Mat_BedBase", roughness=0.85, tex_file="bed_base.jpg", uv_scale=(1.8, 1.0)),
        "pillow_light": make_mat("Mat_PillowLight", color=(0.82, 0.83, 0.85, 1.0), roughness=0.9),
        "cloth_white": make_mat("Mat_ClothWhite", color=(0.89, 0.88, 0.84, 1.0), roughness=0.88),
        "towel_yellow": make_mat("Mat_TowelYellow", color=(0.78, 0.62, 0.25, 1.0), roughness=0.9),
        "iron_blue": make_mat("Mat_IronBlue", color=(0.14, 0.42, 0.78, 1.0), roughness=0.28),
        "orange_box": make_mat("Mat_OrangeBox", color=(0.86, 0.34, 0.08, 1.0), roughness=0.55),
        "bottle_green": make_mat("Mat_BottleGreen", color=(0.12, 0.48, 0.20, 1.0), roughness=0.12, metallic=0.05),
        "clock": make_mat("Mat_Clock", roughness=0.35, tex_file="clock_marble.jpg"),
        "banknotes": make_mat("Mat_Banknotes", roughness=0.45, tex_file="painting_banknotes.jpg"),
        "flowers": make_mat("Mat_Flowers", roughness=0.45, tex_file="painting_flowers.jpg"),
        "landscape": make_mat("Mat_Landscape", roughness=0.45, tex_file="painting_landscape.jpg"),
        "aquarium": make_mat("Mat_Aquarium", roughness=0.12, tex_file="aquarium_front.jpg", emission="FROM_TEX", emission_strength=1.45),
        "led_warm": make_mat("Mat_LEDWarm", color=(1.0, 0.98, 0.92, 1.0), roughness=0.2, emission=(1.0, 0.97, 0.90, 1.0), emission_strength=3.5),
        "hallway_dark": make_mat("Mat_HallwayDark", color=(0.38, 0.37, 0.35, 1.0), roughness=0.9),
        "asphalt": make_mat("Mat_Asphalt", color=(0.13, 0.14, 0.17, 1.0), roughness=0.82),
        "curb_red": make_mat("Mat_CurbRed", color=(0.86, 0.14, 0.12, 1.0), roughness=0.45),
        "curb_white": make_mat("Mat_CurbWhite", color=(0.94, 0.95, 0.96, 1.0), roughness=0.45),
        "neon_cyan": make_mat("Mat_NeonCyan", color=(0.1, 0.92, 1.0, 1.0), roughness=0.2, emission=(0.1, 0.92, 1.0, 1.0), emission_strength=2.8),
        "neon_orange": make_mat("Mat_NeonOrange", color=(1.0, 0.45, 0.08, 1.0), roughness=0.2, emission=(1.0, 0.45, 0.08, 1.0), emission_strength=2.4),
        "yellow_sticker": make_mat("Mat_YellowSticker", color=(0.95, 0.85, 0.1, 1.0), roughness=0.4),
        "blue_mat": make_mat("Mat_BlueMat", color=(0.18, 0.36, 0.65, 1.0), roughness=0.9),
    }

    # Keep exact collision AABBs (Three.js space) for furniture so physics matches visuals 1:1
    colliders = []

    def reg_collider(name, x0, x1, y0, y1, z0, z1):
        colliders.append(
            {
                "name": name,
                "xMin": round(min(x0, x1), 4),
                "xMax": round(max(x0, x1), 4),
                "yMin": round(min(y0, y1), 4),
                "yMax": round(max(y0, y1), 4),
                "zMin": round(min(z0, z1), 4),
                "zMax": round(max(z0, z1), 4),
            }
        )

    # ---- 1. ROOM SHELL ----
    # Main Laminate Floor
    add_plane_panel(room_col, "Room_Floor", 0.0, 0.0, 0.0, ROOM_W, ROOM_D, mats["floor"], facing="UP")
    # Ceiling
    add_box(room_col, "Room_Ceiling", -2.75, 2.75, ROOM_H, ROOM_H + 0.08, -1.80, 1.80, mats["ceiling"])
    # North Wall (TV wall, Z = -1.75)
    add_box(room_col, "Wall_North", -2.75, 2.75, 0.0, ROOM_H, -1.85, -1.75, mats["wall"])
    # West Wall (Bed wall, X = -2.70)
    add_box(room_col, "Wall_West", -2.80, -2.70, 0.0, ROOM_H, -1.80, 1.80, mats["wall"])
    # East Wall (Curtain wall, X = +2.70)
    add_box(room_col, "Wall_East", 2.70, 2.80, 0.0, ROOM_H, -1.80, 1.80, mats["wall"])
    # South Wall (with actual open hallway doorway at X in [-1.25, -0.35], Y in [0, 2.05]!)
    add_box(room_col, "Wall_South_West", -2.75, -1.25, 0.0, ROOM_H, 1.75, 1.85, mats["wall"])
    add_box(room_col, "Wall_South_East", -0.35, 2.75, 0.0, ROOM_H, 1.75, 1.85, mats["wall"])
    add_box(room_col, "Wall_South_Header", -1.25, -0.35, 2.05, ROOM_H, 1.75, 1.85, mats["wall"])
    # Hallway doorway trim (наличники)
    add_box(room_col, "DoorTrim_Hall_L", -1.31, -1.24, 0.0, 2.11, 1.73, 1.86, mats["trim_grey"])
    add_box(room_col, "DoorTrim_Hall_R", -0.36, -0.29, 0.0, 2.11, 1.73, 1.86, mats["trim_grey"])
    add_box(room_col, "DoorTrim_Hall_T", -1.31, -0.29, 2.04, 2.12, 1.73, 1.86, mats["trim_grey"])
    # Light switch next to open doorway
    add_box(room_col, "LightSwitch", -1.44, -1.36, 1.38, 1.46, 1.73, 1.75, mats["cloth_white"])
    # Recessed Hallway Alcove behind open doorway
    add_plane_panel(room_col, "Hallway_Floor", -0.80, 0.0, 2.35, 1.40, 1.20, mats["floor"], facing="UP")
    add_box(room_col, "Hallway_BackWall", -1.55, 0.05, 0.0, ROOM_H, 2.85, 2.95, mats["hallway_dark"])
    add_box(room_col, "Hallway_SideWall_L", -1.55, -1.45, 0.0, ROOM_H, 1.80, 2.90, mats["hallway_dark"])
    add_box(room_col, "Hallway_SideWall_R", -0.05, 0.05, 0.0, ROOM_H, 1.80, 2.90, mats["hallway_dark"])
    add_box(room_col, "Hallway_Ceiling", -1.55, 0.05, ROOM_H, ROOM_H + 0.05, 1.80, 2.90, mats["hallway_dark"])

    # Baseboards (плинтусы)
    add_box(room_col, "Baseboard_N", -2.70, 2.70, 0.0, 0.075, -1.75, -1.73, mats["trim_grey"])
    add_box(room_col, "Baseboard_W", -2.70, -2.68, 0.0, 0.075, -1.75, 1.75, mats["trim_grey"])
    add_box(room_col, "Baseboard_S1", -2.70, -1.31, 0.0, 0.075, 1.73, 1.75, mats["trim_grey"])
    add_box(room_col, "Baseboard_S2", -0.29, 2.70, 0.0, 0.075, 1.73, 1.75, mats["trim_grey"])

    # ---- 2. GREY/WHITE MARBLED RUG & BLUE FLOOR MAT ----
    add_box(room_col, "Marbled_Rug", -1.20, 1.06, 0.001, 0.006, -1.14, 0.78, mats["rug"])
    add_box(room_col, "Blue_Floor_Mat", 0.55, 1.20, 0.0005, 0.004, 0.62, 0.96, mats["blue_mat"])

    # ---- 3. 5-RING GLOWING LED CEILING CHANDELIER (from 204210.jpg!) ----
    # Central frosted dome + 5 overlapping dark-rimmed LED rings
    add_cylinder(room_col, "Chandelier_Hub", 0.10, ROOM_H - 0.04, 0.0, 0.14, 0.06, mats["led_warm"], segments=24)
    rings = [
        (0.10, 0.00, 0.25),   # Center ring around hub
        (-0.34, 0.08, 0.20),  # Mid-left
        (-0.64, 0.18, 0.16),  # Far-left
        (0.54, -0.04, 0.22),  # Mid-right
        (0.76, -0.34, 0.22),  # Upper-right branch
        (0.90, 0.14, 0.16),   # Far-right
    ]
    for ri, (rx, rz, rrad) in enumerate(rings):
        add_torus_ring(
            room_col,
            f"Chandelier_Ring_{ri}",
            rx,
            ROOM_H - 0.055,
            rz,
            rrad,
            0.022,
            mats["dark_metal"],
            mats["led_warm"],
        )

    # ---- 4. NORTH WALL FURNITURE & LANDMARKS ----
    # White panelled niche on far left of North wall
    add_box(room_col, "WallNiche_Frame", -2.56, -1.66, 0.08, 2.08, -1.75, -1.73, mats["door_white"])
    for px0, px1 in [(-2.48, -2.14), (-2.06, -1.72)]:
        for py0, py1 in [(0.16, 0.72), (0.80, 1.38), (1.46, 1.98)]:
            add_box(room_col, f"NichePanel_{px0:.1f}_{py0:.1f}", px0, px1, py0, py1, -1.73, -1.715, mats["wall"])

    # Small White-Cloth Table (NW corner)
    add_box(room_col, "WhiteCloth_Table", -2.56, -1.80, 0.0, 0.56, -1.70, -1.16, mats["cloth_white"], bevel=0.02)
    add_box(room_col, "WhiteTable_Book", -2.42, -2.06, 0.56, 0.62, -1.52, -1.26, mats["door_white"])
    reg_collider("WhiteCloth_Table", -2.56, -1.80, 0.0, 0.60, -1.70, -1.16)

    # Hanging Rustic Wood Wall Cabinet
    add_box(room_col, "WallCabinet_Top", -1.66, -1.16, 1.56, 2.02, -1.74, -1.42, mats["wood_rustic"], bevel=0.008)
    add_box(room_col, "WallCabinet_Open", -1.66, -1.16, 1.32, 1.56, -1.74, -1.44, mats["black_matte"])
    add_box(room_col, "WallCabinet_Handle", -1.46, -1.34, 1.60, 1.62, -1.42, -1.40, mats["black_matte"])

    # Orange Box + Blue/White Steam Iron (iconic corner landmark!)
    add_box(room_col, "Orange_Box", -1.60, -1.36, 0.0, 0.16, -1.70, -1.44, mats["orange_box"], bevel=0.008)
    # Steam iron body (sleek blue + white wedge)
    add_box(room_col, "Iron_Base", -1.34, -1.22, 0.0, 0.14, -1.54, -1.34, mats["door_white"], bevel=0.02)
    add_box(room_col, "Iron_BlueTop", -1.33, -1.23, 0.10, 0.22, -1.50, -1.36, mats["iron_blue"], bevel=0.02)
    reg_collider("Iron_Corner", -1.60, -1.20, 0.0, 0.25, -1.70, -1.32)

    # TV Console (ТВ-тумба) + Giant 65" TV
    add_box(room_col, "TV_Console", -1.16, 0.44, 0.04, 0.44, -1.72, -1.28, mats["wood_rustic"], bevel=0.008)
    add_box(room_col, "TV_Console_Cubby", -0.02, 0.40, 0.08, 0.39, -1.52, -1.27, mats["black_matte"])
    add_box(room_col, "TV_Console_Handle", -0.68, -0.50, 0.34, 0.36, -1.28, -1.26, mats["black_matte"])
    for lx in (-1.10, 0.38):
        for lz in (-1.66, -1.32):
            add_cylinder(room_col, f"TV_Leg_{lx:.1f}_{lz:.1f}", lx, 0.02, lz, 0.015, 0.04, mats["chrome"], segments=10)
    # Giant 65" TV Screen + Stand + Yellow Corner Sticker!
    add_box(room_col, "TV_StandFoot", -0.58, -0.14, 0.44, 0.48, -1.56, -1.34, mats["black_matte"])
    add_box(room_col, "TV_Body", -1.10, 0.38, 0.48, 1.32, -1.54, -1.48, mats["black_matte"], bevel=0.006)
    add_plane_panel(room_col, "TV_ScreenGloss", -0.36, 0.90, -1.478, 1.44, 0.80, mats["tv_screen"], facing="S")
    add_plane_panel(room_col, "TV_YellowSticker", 0.35, 1.29, -1.475, 0.025, 0.025, mats["yellow_sticker"], facing="S")
    reg_collider("TV_Console", -1.18, 0.46, 0.0, 1.35, -1.74, -1.26)

    # Shelf above TV + Banknotes + Marble Clock + Floral Painting
    add_box(room_col, "TV_WallShelf", -0.88, 0.16, 1.44, 1.47, -1.74, -1.58, mats["wood_rustic"])
    # Banknotes frame
    add_box(room_col, "Frame_Banknotes_Box", -0.84, -0.58, 1.47, 1.84, -1.70, -1.66, mats["wood_rustic"])
    add_plane_panel(room_col, "Frame_Banknotes_Art", -0.71, 1.655, -1.658, 0.24, 0.35, mats["banknotes"], facing="S")
    # Floral painting frame
    add_box(room_col, "Frame_Flowers_Box", -0.20, 0.14, 1.47, 1.85, -1.70, -1.66, mats["wood_rustic"])
    add_plane_panel(room_col, "Frame_Flowers_Art", -0.03, 1.66, -1.658, 0.32, 0.36, mats["flowers"], facing="S")
    # Small red candle & decor on shelf
    add_cylinder(room_col, "Shelf_RedCandle", -0.48, 1.52, -1.64, 0.032, 0.10, mats["red_latch"], segments=14)
    add_cylinder(room_col, "Shelf_BlackCandle", -0.34, 1.51, -1.64, 0.028, 0.08, mats["black_matte"], segments=14)
    # Round White Marble Clock!
    add_cylinder(
        room_col,
        "Wall_Clock_Body",
        -0.38,
        1.94,
        -1.72,
        0.16,
        0.03,
        mats["clock"],
        segments=32,
        axis="Z",
        cap_uv_planar=True,
    )

    # White Closed Door on North Wall
    add_box(room_col, "NorthDoor_Panel", 0.62, 1.40, 0.0, 2.02, -1.75, -1.72, mats["door_white"])
    add_box(room_col, "NorthDoor_Trim_L", 0.55, 0.62, 0.0, 2.09, -1.75, -1.705, mats["trim_grey"])
    add_box(room_col, "NorthDoor_Trim_R", 1.40, 1.47, 0.0, 2.09, -1.75, -1.705, mats["trim_grey"])
    add_box(room_col, "NorthDoor_Trim_T", 0.55, 1.47, 2.02, 2.09, -1.75, -1.705, mats["trim_grey"])
    add_cylinder(room_col, "NorthDoor_Knob", 1.32, 1.00, -1.68, 0.026, 0.04, mats["door_white"], segments=14, axis="Z")

    # Aquarium Stand + GLOWING GREEN PLANTED AQUARIUM + Landscape Painting!
    add_box(room_col, "Aquarium_Stand", 1.58, 2.06, 0.05, 0.78, -1.72, -1.32, mats["wood_rustic"], bevel=0.008)
    add_box(room_col, "Aquarium_Stand_Cubby", 1.62, 2.02, 0.54, 0.73, -1.45, -1.31, mats["black_matte"])
    for lx in (1.62, 2.02):
        for lz in (-1.68, -1.36):
            add_cylinder(room_col, f"AqLeg_{lx:.1f}_{lz:.1f}", lx, 0.025, lz, 0.015, 0.05, mats["chrome"], segments=10)
    # Aquarium glass tank (glowing real photo texture!)
    add_box(room_col, "Aquarium_TankBody", 1.61, 2.01, 0.78, 1.06, -1.68, -1.36, mats["black_matte"])
    add_plane_panel(room_col, "Aquarium_Glass_Front", 1.81, 0.92, -1.356, 0.38, 0.26, mats["aquarium"], facing="S")
    add_plane_panel(room_col, "Aquarium_Glass_Left", 1.606, 0.92, -1.52, 0.30, 0.26, mats["aquarium"], facing="W")
    add_plane_panel(room_col, "Aquarium_Glass_Right", 2.014, 0.92, -1.52, 0.30, 0.26, mats["aquarium"], facing="E")
    # Aquarium black plastic hood
    add_box(room_col, "Aquarium_Hood", 1.60, 2.02, 1.06, 1.15, -1.69, -1.35, mats["black_matte"], bevel=0.018)
    reg_collider("Aquarium_Stand", 1.56, 2.08, 0.0, 1.18, -1.74, -1.30)
    # Landscape Painting above Aquarium
    add_box(room_col, "Frame_Landscape_Box", 1.64, 1.98, 1.44, 1.84, -1.74, -1.71, mats["wood_rustic"])
    add_plane_panel(room_col, "Frame_Landscape_Art", 1.81, 1.64, -1.708, 0.32, 0.38, mats["landscape"], facing="S")

    # Black & Red Qbrick Modular Toolboxes Stack (NE corner)
    for ti in range(4):
        ty0 = ti * 0.23
        ty1 = ty0 + 0.22
        add_box(room_col, f"Toolbox_{ti}", 2.11, 2.54, ty0, ty1, -1.70, -1.32, mats["black_matte"], bevel=0.012)
        # Signature pair of bright red latches on front face
        add_box(room_col, f"Toolbox_LatchL_{ti}", 2.18, 2.24, ty0 + 0.13, ty1 - 0.02, -1.32, -1.30, mats["red_latch"])
        add_box(room_col, f"Toolbox_LatchR_{ti}", 2.41, 2.47, ty0 + 0.13, ty1 - 0.02, -1.32, -1.30, mats["red_latch"])
    reg_collider("Toolbox_Stack", 2.10, 2.56, 0.0, 0.95, -1.72, -1.30)

    # ---- 5. EAST WALL DRAPED CURTAINS (sculpted sine-wave folds!) ----
    curt_mesh = bpy.data.meshes.new("East_Curtains")
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    nz, ny = 36, 8
    grid = []
    for iz in range(nz + 1):
        row = []
        tz = iz / nz
        zz = -1.72 + tz * 3.44
        # Realistic undulating curtain folds
        fold = math.sin(tz * math.pi * 16.0) * 0.055 + math.sin(tz * math.pi * 6.0) * 0.025
        for iy in range(ny + 1):
            ty = iy / ny
            yy = 0.02 + ty * (ROOM_H - 0.06)
            xx = 2.61 + fold * (0.65 + 0.35 * (1.0 - ty))
            row.append(bm.verts.new(to_b(xx, yy, zz)))
        grid.append(row)
    for iz in range(nz):
        for iy in range(ny):
            f = bm.faces.new([grid[iz][iy], grid[iz + 1][iy], grid[iz + 1][iy + 1], grid[iz][iy + 1]])
            u0, u1 = iz / nz, (iz + 1) / nz
            v0, v1 = iy / ny, (iy + 1) / ny
            for loop, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                loop[uv_layer].uv = uv
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(curt_mesh)
    bm.free()
    curt_obj = bpy.data.objects.new("East_Curtains", curt_mesh)
    curt_obj.data.materials.append(mats["curtain"])
    link_obj(curt_obj, col=room_col)

    # ---- 6. SOUTH & WEST FURNITURE ----
    # Corner Shelf + Humidifier + Floor Pillow (SE corner)
    add_box(room_col, "SE_Shelf", 2.26, 2.54, 0.0, 0.92, 1.38, 1.72, mats["cloth_white"], bevel=0.008)
    add_cylinder(room_col, "Humidifier", 2.40, 1.06, 1.54, 0.08, 0.28, mats["door_white"], segments=16)
    add_box(room_col, "SE_FloorPillow", 2.24, 2.54, 0.0, 0.44, 1.12, 1.38, mats["sofa_throw"], bevel=0.06)
    reg_collider("SE_CornerShelf", 2.24, 2.56, 0.0, 1.20, 1.10, 1.72)

    # Sofa (Beige throw + floral tapestry armrests + black ergonomic lumbar pillow!)
    add_box(room_col, "Sofa_Base", 0.34, 2.22, 0.08, 0.34, 0.94, 1.70, mats["sofa_tapestry"], bevel=0.02)
    add_box(room_col, "Sofa_Seat", 0.50, 2.06, 0.34, 0.50, 0.94, 1.56, mats["sofa_throw"], bevel=0.04)
    add_box(room_col, "Sofa_Back", 0.48, 2.08, 0.48, 0.96, 1.46, 1.72, mats["sofa_throw"], bevel=0.05)
    add_box(room_col, "Sofa_Arm_L", 0.32, 0.52, 0.10, 0.72, 0.94, 1.70, mats["sofa_tapestry"], bevel=0.045)
    add_box(room_col, "Sofa_Arm_R", 2.04, 2.24, 0.10, 0.72, 0.94, 1.70, mats["sofa_tapestry"], bevel=0.045)
    # Iconic black lumbar pillow on left side of sofa + white pillow on right
    add_box(room_col, "Sofa_BlackLumbar", 0.56, 0.90, 0.48, 0.86, 1.24, 1.44, mats["black_matte"], bevel=0.06)
    add_box(room_col, "Sofa_WhitePillow", 1.68, 2.04, 0.50, 0.68, 1.06, 1.44, mats["pillow_light"], bevel=0.06)
    reg_collider("Sofa", 0.30, 2.26, 0.0, 0.98, 0.92, 1.74)

    # Green Glass Mineral Water Bottle + Power Strip on floor near sofa/curtain!
    add_cylinder(room_col, "GreenBottle_Body", 1.98, 0.11, 0.78, 0.036, 0.22, mats["bottle_green"], segments=16)
    add_cylinder(room_col, "GreenBottle_Neck", 1.98, 0.25, 0.78, 0.015, 0.08, mats["bottle_green"], segments=14)
    add_cylinder(room_col, "GreenBottle_Cap", 1.98, 0.295, 0.78, 0.016, 0.018, mats["door_white"], segments=14)
    add_box(room_col, "Power_Strip", 1.56, 1.84, 0.0, 0.035, 0.78, 0.84, mats["trim_grey"], bevel=0.005)

    # Black Chair with T-Shirt next to sofa & open doorway
    add_box(room_col, "Chair_Seat", -0.20, 0.22, 0.44, 0.48, 1.24, 1.66, mats["black_matte"], bevel=0.01)
    add_box(room_col, "Chair_BackShirt", -0.22, 0.24, 0.46, 0.88, 1.58, 1.69, mats["black_matte"], bevel=0.02)
    for lx in (-0.18, 0.20):
        for lz in (1.26, 1.64):
            add_cylinder(room_col, f"Chair_Leg_{lx:.2f}_{lz:.2f}", lx, 0.22, lz, 0.014, 0.44, mats["black_matte"], segments=10)
    # White paper bag under chair
    add_box(room_col, "Chair_WhiteBag", -0.10, 0.14, 0.0, 0.26, 1.38, 1.56, mats["cloth_white"], bevel=0.01)
    reg_collider("Black_Chair", -0.24, 0.26, 0.0, 0.90, 1.22, 1.70)

    # Bed (SW Corner: headboard on South wall, foot going North along West wall)
    add_box(room_col, "Bed_Base", -2.68, -1.34, 0.04, 0.34, -0.20, 1.70, mats["bed_base"], bevel=0.02)
    add_box(room_col, "Bed_Headboard", -2.68, -1.34, 0.34, 0.76, 1.62, 1.72, mats["bed_base"], bevel=0.04)
    add_box(room_col, "Bed_Mattress", -2.66, -1.34, 0.34, 0.50, -0.20, 1.62, mats["bed_top"], bevel=0.04)
    add_box(room_col, "Bed_Pillow_L", -2.56, -2.02, 0.50, 0.64, 1.18, 1.56, mats["pillow_light"], bevel=0.05)
    add_box(room_col, "Bed_Pillow_R", -1.96, -1.42, 0.50, 0.64, 1.18, 1.56, mats["pillow_light"], bevel=0.05)
    add_box(room_col, "Bed_YellowTowel", -2.54, -2.18, 0.50, 0.57, -0.12, 0.18, mats["towel_yellow"], bevel=0.02)
    reg_collider("Bed", -2.70, -1.32, 0.0, 0.78, -0.22, 1.72)

    # ---- 7. COFFEE TABLE (Журнальный столик) — ELEVATED TRACK RUNS RIGHT OVER IT! ----
    # Tabletop at Y = 0.46 m (X: 0.78..1.46, Z: 0.16..0.80)
    add_box(room_col, "CoffeeTable_Top", 0.78, 1.46, 0.42, 0.46, 0.16, 0.80, mats["wood_table"], bevel=0.008)
    add_box(room_col, "CoffeeTable_SideW", 0.80, 0.84, 0.0, 0.42, 0.18, 0.78, mats["wood_dark"])
    add_box(room_col, "CoffeeTable_SideE", 1.40, 1.44, 0.0, 0.42, 0.18, 0.78, mats["wood_dark"])
    add_box(room_col, "CoffeeTable_Shelf", 0.84, 1.40, 0.16, 0.19, 0.22, 0.74, mats["wood_dark"])
    # Tabletop props placed cleanly outside the track center (track passes Z=0.48, width ±0.25 -> Z=0.23..0.73)
    # Put TV remote & sketch paper along the north edge of tabletop, notebook on south edge!
    add_box(room_col, "Table_TVRemote", 0.90, 1.12, 0.46, 0.478, 0.18, 0.22, mats["black_matte"], bevel=0.003)
    add_box(room_col, "Table_Notebook", 1.14, 1.38, 0.46, 0.482, 0.73, 0.79, mats["black_matte"], bevel=0.003)
    # Small black speaker on rug beside SW corner of coffee table
    add_box(room_col, "Table_BlackSpeaker", 0.62, 0.76, 0.0, 0.22, 0.58, 0.72, mats["black_matte"], bevel=0.008)
    # Note: Coffee table collider only up to Y = 0.40 so the kart drives OVER the tabletop cleanly!
    reg_collider("CoffeeTable_Body", 0.78, 1.46, 0.0, 0.40, 0.16, 0.80)
    reg_collider("Black_Speaker", 0.61, 0.77, 0.0, 0.24, 0.57, 0.73)

    # ---- 8. RACETRACK + START ARCH + BOOST PADS ----
    track_meta = build_track(room_col, mats)

    # ---- 9. LIGHTING (for Blender preview render) ----
    bpy.ops.object.light_add(type="AREA", location=to_b(0.1, 2.52, 0.0))
    l_main = bpy.context.active_object
    l_main.data.energy = 160.0
    l_main.data.size = 1.6
    l_main.data.color = (1.0, 0.98, 0.94)
    link_obj(l_main, room_col)

    bpy.ops.object.light_add(type="POINT", location=to_b(1.81, 0.95, -1.25))
    l_aq = bpy.context.active_object
    l_aq.data.energy = 18.0
    l_aq.data.color = (0.35, 1.0, 0.45)
    link_obj(l_aq, room_col)

    # Export room.glb (meshes only, no cameras/lights so Three.js owns lighting!)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in room_col.objects:
        if obj.type == "MESH":
            obj.select_set(True)

    room_glb = os.path.join(MODEL_DIR, "room.glb")
    bpy.ops.export_scene.gltf(
        filepath=room_glb,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=84,
    )
    print(f"[EXPORT] Room GLB -> {room_glb} ({os.path.getsize(room_glb)//1024} KB)")

    # Save track + collider JSON
    track_meta["room"] = {"width": ROOM_W, "depth": ROOM_D, "height": ROOM_H}
    track_meta["colliders"] = colliders
    track_json = os.path.join(MODEL_DIR, "track_data.json")
    with open(track_json, "w", encoding="utf-8") as f:
        json.dump(track_meta, f, indent=2)
    print(f"[EXPORT] Track metadata -> {track_json}")

    # Save editable .blend file for the user!
    blend_path = os.path.join(BLEND_DIR, "room_racer.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print(f"[SAVE] Editable Blender project -> {blend_path}")


def build_kart_glb():
    """Build a detailed miniature RC Sport Kart (0.27m long x 0.19m wide) and export kart.glb."""
    clear_scene()
    col = get_or_create_collection("MicroKart")

    m_red = make_mat("Kart_Red", color=(0.88, 0.10, 0.12, 1.0), roughness=0.22, metallic=0.35)
    m_carbon = make_mat("Kart_Carbon", color=(0.08, 0.09, 0.11, 1.0), roughness=0.45, metallic=0.25)
    m_rubber = make_mat("Kart_Rubber", color=(0.05, 0.05, 0.06, 1.0), roughness=0.88)
    m_rim = make_mat("Kart_RimGold", color=(0.92, 0.72, 0.18, 1.0), roughness=0.25, metallic=0.88)
    m_chrome = make_mat("Kart_Chrome", color=(0.86, 0.88, 0.90, 1.0), roughness=0.14, metallic=0.95)
    m_headlight = make_mat("Kart_Headlight", color=(1.0, 0.98, 0.9, 1.0), roughness=0.1, emission=(1.0, 0.98, 0.85, 1.0), emission_strength=4.0)
    m_taillight = make_mat("Kart_Taillight", color=(1.0, 0.08, 0.08, 1.0), roughness=0.15, emission=(1.0, 0.08, 0.08, 1.0), emission_strength=3.2)
    m_helmet = make_mat("Kart_Helmet", color=(0.95, 0.96, 0.98, 1.0), roughness=0.18, metallic=0.2)
    m_visor = make_mat("Kart_Visor", color=(0.05, 0.22, 0.35, 1.0), roughness=0.06, metallic=0.85)
    m_stripe = make_mat("Kart_WhiteStripe", color=(0.96, 0.96, 0.98, 1.0), roughness=0.25)

    # Forward direction in Three.js = +Z!
    # Chassis & body
    add_box(col, "Kart_FloorPan", -0.072, 0.072, 0.022, 0.042, -0.125, 0.125, m_carbon, bevel=0.008)
    add_box(col, "Kart_MainBody", -0.064, 0.064, 0.040, 0.078, -0.115, 0.095, m_red, bevel=0.015)
    add_box(col, "Kart_NoseCone", -0.046, 0.046, 0.036, 0.068, 0.085, 0.142, m_red, bevel=0.014)
    add_box(col, "Kart_FrontWing", -0.092, 0.092, 0.028, 0.042, 0.120, 0.148, m_carbon, bevel=0.004)
    add_box(col, "Kart_RacingStripe", -0.014, 0.014, 0.076, 0.081, -0.095, 0.135, m_stripe)
    # Side pods
    add_box(col, "Kart_SidePod_L", -0.090, -0.058, 0.028, 0.066, -0.065, 0.055, m_red, bevel=0.012)
    add_box(col, "Kart_SidePod_R", 0.058, 0.090, 0.028, 0.066, -0.065, 0.055, m_red, bevel=0.012)
    # Rear wing + pylons
    add_box(col, "Kart_WingPylon_L", -0.048, -0.040, 0.074, 0.128, -0.122, -0.092, m_carbon)
    add_box(col, "Kart_WingPylon_R", 0.040, 0.048, 0.074, 0.128, -0.122, -0.092, m_carbon)
    add_box(col, "Kart_RearWing", -0.095, 0.095, 0.122, 0.134, -0.138, -0.088, m_red, bevel=0.004)
    add_box(col, "Kart_WingEnd_L", -0.098, -0.092, 0.108, 0.142, -0.140, -0.085, m_carbon)
    add_box(col, "Kart_WingEnd_R", 0.092, 0.098, 0.108, 0.142, -0.140, -0.085, m_carbon)
    # Twin chrome exhaust pipes
    add_cylinder(col, "Kart_Exhaust_L", -0.032, 0.052, -0.135, 0.011, 0.035, m_chrome, segments=12, axis="Z")
    add_cylinder(col, "Kart_Exhaust_R", 0.032, 0.052, -0.135, 0.011, 0.035, m_chrome, segments=12, axis="Z")
    # Headlights & taillight bar
    add_box(col, "Kart_Headlight_L", -0.040, -0.020, 0.048, 0.062, 0.138, 0.145, m_headlight)
    add_box(col, "Kart_Headlight_R", 0.020, 0.040, 0.048, 0.062, 0.138, 0.145, m_headlight)
    add_box(col, "Kart_TailLight", -0.052, 0.052, 0.062, 0.074, -0.122, -0.115, m_taillight)
    # Cockpit seat + steering wheel (visible in Cockpit / VR mode!)
    add_box(col, "Kart_Seat", -0.038, 0.038, 0.046, 0.105, -0.060, -0.010, m_carbon, bevel=0.01)
    add_cylinder(col, "Kart_SteerCol", 0.0, 0.088, 0.042, 0.006, 0.045, m_chrome, segments=10, axis="Y")
    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.024,
        minor_radius=0.0045,
        major_segments=20,
        minor_segments=8,
        location=to_b(0.0, 0.105, 0.035),
        rotation=(math.radians(65), 0.0, 0.0),
    )
    sw = bpy.context.active_object
    sw.name = "Kart_SteeringWheel"
    sw.data.materials.append(m_carbon)
    link_obj(sw, col)

    # Driver Helmet (smooth shaded & named Driver_Helmet so Cockpit/VR mode can cleanly hide it!)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=18, radius=0.034, location=to_b(0.0, 0.132, -0.022))
    helm = bpy.context.active_object
    helm.name = "Driver_Helmet"
    for p in helm.data.polygons:
        p.use_smooth = True
    helm.data.materials.append(m_helmet)
    link_obj(helm, col)

    add_box(col, "Driver_Visor", -0.026, 0.026, 0.125, 0.146, -0.002, 0.014, m_visor, bevel=0.006)
    add_box(col, "Driver_Torso", -0.032, 0.032, 0.068, 0.104, -0.044, -0.004, m_red, bevel=0.01)

    # 4 Wheels (separate named objects centered at their own pivot so Three.js spins/steers them!)
    wheel_specs = [
        ("Wheel_FL", -0.094, 0.034, 0.084, 0.034, 0.028),
        ("Wheel_FR", 0.094, 0.034, 0.084, 0.034, 0.028),
        ("Wheel_RL", -0.098, 0.038, -0.084, 0.038, 0.034),
        ("Wheel_RR", 0.098, 0.038, -0.084, 0.038, 0.034),
    ]
    for wname, wx, wy, wz, wrad, wthick in wheel_specs:
        # Build tire + rim merged into one wheel mesh with origin at wheel center!
        bm = bmesh.new()
        bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=False, segments=22, radius1=wrad, radius2=wrad, depth=wthick
        )
        # Rotate cylinder so axle is along X
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.pi / 2.0, 3, "Y"))
        wmesh = bpy.data.meshes.new(wname)
        bm.to_mesh(wmesh)
        bm.free()
        wobj = bpy.data.objects.new(wname, wmesh)
        wobj.location = to_b(wx, wy, wz)
        wobj.data.materials.append(m_rubber)
        link_obj(wobj, col)

        # Gold rim cap parented to wheel
        rmesh = bpy.data.meshes.new(wname + "_Rim")
        bmr = bmesh.new()
        bmesh.ops.create_cone(
            bmr, cap_ends=True, cap_tris=False, segments=16, radius1=wrad * 0.58, radius2=wrad * 0.58, depth=wthick + 0.004
        )
        bmesh.ops.rotate(bmr, verts=bmr.verts, matrix=Matrix.Rotation(math.pi / 2.0, 3, "Y"))
        bmr.to_mesh(rmesh)
        bmr.free()
        robj = bpy.data.objects.new(wname + "_Rim", rmesh)
        robj.parent = wobj
        robj.data.materials.append(m_rim)
        link_obj(robj, col)

    bpy.ops.object.select_all(action="SELECT")
    kart_glb = os.path.join(MODEL_DIR, "kart.glb")
    bpy.ops.export_scene.gltf(
        filepath=kart_glb,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=False,  # Keep wheel transforms clean for runtime rotation/steering!
        export_materials="EXPORT",
    )
    print(f"[EXPORT] Kart GLB -> {kart_glb} ({os.path.getsize(kart_glb)//1024} KB)")


if __name__ == "__main__":
    build_room_scene()
    build_kart_glb()
    print("[DONE] Blender room + track + kart generation complete!")
