r"""
Modular, museum-grade Blender 5.3 Room Builder (Object-by-Object Architecture!).
Run headless:
  "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python scripts/blender_room/build_room_blender.py

Coordinate helper:
  w2b(x, y, z) converts Three.js Y-up metric world (x=East, y=Up, z=South)
  into Blender Z-up (X=x, Y=-z, Z=y) so glTF export (export_yup=True) reproduces exact (x, y, z)!

Stage 1 (Foundation):
  - Exact room shell (5.64m x 3.08m x 2.58m) with refined real decorative white plaster
  - Seamless oak laminate floor (#068) + separate beveled 3D marbled rug (#069)
  - Baseboards (плинтусы), closed 3D white bedroom door w/ frame & chrome handle (North wall)
  - Real open hallway doorway w/ frame, corridor alcove, light switch & socket (South wall)
  - Recessed East window w/ sill, glass, split-AC unit, white sheer tulle & 3D pleated beige curtains (#052)
  - Smooth white ceiling + modern 5-ring glowing LED chandelier
  - Object #1: Framed landscape painting (#001) in real 3D light-oak frame

Stage 2 (Northeast Corner — Aquarium + Cabinet + Qbrick Toolbox Tower):
  - Object #2: Rustic weathered oak cabinet (4 chrome legs, flush door + dark handle, open upper niche
               with real 3D woven cream basket, Stayer yellow box, medicine boxes, pink-cap jar & stapler)
               + illuminated planted Aquarium (real photo glass on Front/Left/Right + sloped black lid
               + adjacent white power strip & adapters)
  - Object #3: 7-tier Qbrick black/red modular toolbox tower (real stepped 3D cases, latches, red clips,
               crisp front photo panels + top transparent red-bin organizer lid)
"""
import os
import sys
import json
import math
import bpy
import bmesh
from mathutils import Vector

TEX_DIR = r"c:\Antigravity projects\Games_Club\.work\blender_textures"
OUT_GLB = r"c:\Antigravity projects\Games_Club\public\models\room_photo.glb"
OUT_BLEND = r"c:\Antigravity projects\Games_Club\.work\room_modular.blend"
OUT_COLLIDERS = r"c:\Antigravity projects\Games_Club\public\models\room_colliders.json"

# Exact calibrated room shell (Three.js metric world)
X0, X1 = -2.88, 2.76   # 5.64 m (West -> East)
Z0, Z1 = -1.44, 1.64   # 3.08 m (North -> South)
Y0, Y1 = 0.00, 2.58    # 2.58 m (Floor -> Ceiling)


def w2b(x, y, z):
    """Three.js (x, y_up, z_south) -> Blender (x, -z_south, y_up)."""
    return Vector((float(x), float(-z), float(y)))


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_solid_mat(name, rgba, roughness=0.75, metallic=0.0, emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = tuple(rgba)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission is not None and emission_strength > 0:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def make_tex_mat(name, img_filename, roughness=0.82, metallic=0.0, bump_filename=None, bump_strength=0.12,
                 repeat=(1.0, 1.0), self_emit=0.0):
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic

    img_path = os.path.join(TEX_DIR, img_filename)
    img = bpy.data.images.load(img_path, check_existing=True)
    img.pack()

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (repeat[0], repeat[1], 1.0)
    nt.links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])

    tex_node = nt.nodes.new("ShaderNodeTexImage")
    tex_node.image = img
    nt.links.new(mapping.outputs["Vector"], tex_node.inputs["Vector"])
    nt.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])

    if self_emit > 0.0:
        nt.links.new(tex_node.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = self_emit

    if bump_filename:
        b_path = os.path.join(TEX_DIR, bump_filename)
        if os.path.exists(b_path):
            b_img = bpy.data.images.load(b_path, check_existing=True)
            b_img.colorspace_settings.name = "Non-Color"
            b_img.pack()
            b_tex = nt.nodes.new("ShaderNodeTexImage")
            b_tex.image = b_img
            nt.links.new(mapping.outputs["Vector"], b_tex.inputs["Vector"])
            bump = nt.nodes.new("ShaderNodeBump")
            bump.inputs["Strength"].default_value = bump_strength
            bump.inputs["Distance"].default_value = 0.006
            nt.links.new(b_tex.outputs["Color"], bump.inputs["Height"])
            nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def create_cylinder(name, center_w, radius, height, mat, segs=20):
    """Vertical cylinder along world Y-up centered at center_w=(cx, cy, cz)."""
    cx, cy, cz = center_w
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                          radius1=radius, radius2=radius, depth=height)
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(mesh)
    bm.free()
    obj.location = w2b(cx, cy, cz)
    obj.data.materials.append(mat)
    return obj


def create_wall_disc(name, center_w, radius, thickness, front_mat, rim_mat, segs=48):
    """Circular 3D disc mounted parallel to North wall (Z constant, front facing +Z) with exact circular front UV!"""
    cx, cy, cz = center_w
    z_back = cz
    z_front = cz + thickness
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    front_ring = []
    back_ring = []
    for i in range(segs):
        a = 2.0 * math.pi * i / segs
        vx = cx + radius * math.cos(a)
        vy = cy + radius * math.sin(a)
        front_ring.append(bm.verts.new(w2b(vx, vy, z_front)))
        back_ring.append(bm.verts.new(w2b(vx, vy, z_back)))

    # Front face (outward +Z -> counter-clockwise in XY!)
    f_front = bm.faces.new(front_ring)
    f_front.material_index = 0
    for i, loop in enumerate(f_front.loops):
        a = 2.0 * math.pi * i / segs
        loop[uv_layer].uv = (0.5 + 0.5 * math.cos(a), 0.5 + 0.5 * math.sin(a))

    # Back face
    f_back = bm.faces.new(list(reversed(back_ring)))
    f_back.material_index = 1

    # Rim quads
    for i in range(segs):
        ni = (i + 1) % segs
        fr = bm.faces.new((back_ring[i], back_ring[ni], front_ring[ni], front_ring[i]))
        fr.smooth = True
        fr.material_index = 1

    bm.to_mesh(mesh)
    bm.free()
    obj.data.materials.append(front_mat)
    obj.data.materials.append(rim_mat)
    return obj


def create_pyramid(name, base_center_w, base_size, height, mat):
    """Crisp 4-sided 3D pyramid sitting on Y=cy."""
    cx, cy, cz = base_center_w
    hs = base_size * 0.5
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    b0 = bm.verts.new(w2b(cx - hs, cy, cz - hs))
    b1 = bm.verts.new(w2b(cx + hs, cy, cz - hs))
    b2 = bm.verts.new(w2b(cx + hs, cy, cz + hs))
    b3 = bm.verts.new(w2b(cx - hs, cy, cz + hs))
    apex = bm.verts.new(w2b(cx, cy + height, cz))
    bm.faces.new((b0, b3, b2, b1))
    bm.faces.new((b0, b1, apex))
    bm.faces.new((b1, b2, apex))
    bm.faces.new((b2, b3, apex))
    bm.faces.new((b3, b0, apex))
    bm.to_mesh(mesh)
    bm.free()
    obj.data.materials.append(mat)
    return obj


def create_pillow(name, center_w, size_w, mat, rot_euler=(0.0, 0.0, 0.0)):
    """Realistic sculpted rectangular pillow with pinched perimeter seams, soft corner ears & subtle organic cloth creases (NO egg/sphere look!)."""
    cx, cy, cz = center_w
    sx, sy, sz = size_w
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    # Dense rectangular pillow grid (14x10 top + bottom shells joined at pinched seam!)
    nx, nz = 14, 10
    seed = sum(ord(c) for c in name) * 0.37

    def surf_y(u, v, sign):
        # u, v in [-1, 1]; pinched seam around border, plump cushion crown in center, subtle natural cloth creases
        edge_x = max(0.0, 1.0 - (u * u) ** 2.2)
        edge_z = max(0.0, 1.0 - (v * v) ** 2.2)
        envelope = (edge_x * edge_z) ** 0.42
        # Soft corner ear fullness & gentle organic dimple/wrinkle
        wrinkle = (
            0.06 * math.sin(u * 4.5 + seed) * math.cos(v * 3.8 - seed * 0.7)
            + 0.04 * math.sin((u + v) * 6.0 + seed * 1.3)
        ) * envelope
        # Gentle slump/gravity asymmetry (flatter bottom, fuller top)
        scale_s = 0.56 if sign > 0 else 0.44
        return sign * sy * scale_s * (envelope + wrinkle)

    top_grid = []
    bot_grid = []
    for iz in range(nz + 1):
        v = -1.0 + 2.0 * (iz / nz)
        t_row, b_row = [], []
        for ix in range(nx + 1):
            u = -1.0 + 2.0 * (ix / nx)
            # Slight pillow corner flare & organic edge waviness
            flare = 1.0 + 0.045 * (u * u) * (v * v)
            wx = u * 0.5 * sx * flare
            wz = v * 0.5 * sz * flare
            is_border = (ix == 0 or ix == nx or iz == 0 or iz == nz)
            if is_border:
                # Single shared pinched seam vertex around entire border!
                seam_y = 0.004 * math.sin(u * 5.0 + v * 4.0 + seed)
                vt = bm.verts.new(Vector((wx, -wz, seam_y)))
                t_row.append(vt)
                b_row.append(vt)
            else:
                t_row.append(bm.verts.new(Vector((wx, -wz, surf_y(u, v, +1.0)))))
                b_row.append(bm.verts.new(Vector((wx, -wz, surf_y(u, v, -1.0)))))
        top_grid.append(t_row)
        bot_grid.append(b_row)

    uv_layer = bm.loops.layers.uv.new("UVMap")
    for iz in range(nz):
        for ix in range(nx):
            u0, u1 = ix / nx, (ix + 1) / nx
            v0, v1 = iz / nz, (iz + 1) / nz
            # Top face (normal +Z Blender = +Y World)
            ft = bm.faces.new((top_grid[iz][ix], top_grid[iz][ix + 1], top_grid[iz + 1][ix + 1], top_grid[iz + 1][ix]))
            ft.smooth = True
            for loop, uv in zip(ft.loops, [(u0, 1 - v0), (u1, 1 - v0), (u1, 1 - v1), (u0, 1 - v1)]):
                loop[uv_layer].uv = uv
            # Bottom face (reversed winding)
            fb = bm.faces.new((bot_grid[iz][ix], bot_grid[iz + 1][ix], bot_grid[iz + 1][ix + 1], bot_grid[iz][ix + 1]))
            fb.smooth = True
            for loop, uv in zip(fb.loops, [(u0, 1 - v0), (u0, 1 - v1), (u1, 1 - v1), (u1, 1 - v0)]):
                loop[uv_layer].uv = uv

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    obj.location = w2b(cx, cy, cz)
    obj.rotation_euler = rot_euler
    obj.data.materials.append(mat)
    return obj


def create_ergonomic_lumbar(name, base_center_w, mat):
    """
    1:1 Solid 3D lofted anatomical memory-foam ergonomic lumbar cushion (#055-#057, #071, #085-#087):
      - TRUE FLAT, BROAD LOWER BASE resting solidly flush ON the sofa seat (y_base = 0.436, ZERO floating!)
      - FULL-VOLUME ROUNDED BACK WALL sitting cleanly IN FRONT OF & FLUSH with Sofa_Back (Z = 1.314, ZERO sinking!)
      - Massive forward-protruding lower bolster base (~18.5 cm deep at bottom), pinched hourglass waist,
        and noticeably slimmer/flatter upper back pad (~6.5-8 cm deep near top) with rounded shoulder rim!
    """
    cx, y_base, z_back_plane = base_center_w
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()

    n_ring = 36   # smooth perimeter around each horizontal cross-section
    n_slices = 26 # vertical slices from flat seat base (t=0) to rounded top rim (t=1)
    H = 0.385     # 38.5 cm plush squat ergonomic backrest height (matching #056/#057 proportions!)

    # Vertical slice parameterization (extra resolution near bottom bevel & top rounded shoulder!)
    t_vals = []
    for iv in range(n_slices + 1):
        s = iv / n_slices
        t_vals.append(s)

    rings = []
    for iv, t in enumerate(t_vals):
        # 1. Exact plush wide hourglass width profile (#056, #071, #086, #087):
        #    Wide bulky lower bolster (~42cm), smooth contoured waist (~28cm), wider upper wings (~38cm)!
        lower_w = 0.078 * math.exp(-((t - 0.14) / 0.21) ** 2)
        upper_w = 0.062 * math.exp(-((t - 0.74) / 0.24) ** 2)
        hw = 0.134 + lower_w + upper_w
        # Slight bottom seat-contact bevel & smooth plump top shoulder rounding
        if t < 0.04:
            hw *= 0.92 + 0.08 * (t / 0.04)
        elif t > 0.90:
            u_top = (t - 0.90) / 0.10
            hw *= max(0.42, math.cos(u_top * math.pi * 0.42))

        # 2. Back wall stays FLUSH in front of Sofa_Back (Z ~ 1.314..1.320 — ZERO sinking into backrest!)
        z_back = z_back_plane + 0.005 * t

        # 3. Forward protrusion depth (MASSIVE 19cm lower base resting on seat -> FLATTER 7.5cm upper pad!)
        lower_depth = 0.118 * math.exp(-((t - 0.12) / 0.24) ** 2)
        upper_depth = 0.078 - 0.022 * t
        depth = lower_depth + upper_depth
        if t < 0.04:
            depth *= 0.93 + 0.07 * (t / 0.04)
        elif t > 0.90:
            u_top = (t - 0.90) / 0.10
            depth *= max(0.36, math.cos(u_top * math.pi * 0.42))

        # Back-wall bulge vs front-face depth: back wall keeps real visible rounded cushion body (~28% behind centerline)
        back_thick = depth * 0.28
        front_thick = depth * 0.72
        z_mid = z_back - back_thick  # guarantees rear-most surface touches z_back cleanly without sinking!

        ring = []
        for ir in range(n_ring):
            ang = 2.0 * math.pi * ir / n_ring
            ca = math.cos(ang)  # -1 = West, +1 = East
            sa = math.sin(ang)  # +1 = Back (+Z toward backrest), -1 = Front (-Z into room)

            # Squircle/superellipse cross-section for plump realistic memory-foam sides & flat-ish back wall
            p_exp = 2.4 if sa >= 0 else 2.2
            mag = (abs(ca) ** p_exp + abs(sa) ** p_exp) ** (-1.0 / p_exp)
            ux = ca * mag  # [-1..1]
            uz = sa * mag  # [-1..1]

            x_w = cx + ux * hw
            if uz >= 0:
                # Full-bodied rounded back wall sitting flush in front of sofa backrest (#055/#085!)
                z_w = z_mid + uz * back_thick
            else:
                # Ergonomic front face: forward-hugging side bolsters + gentle spine cradle in center (#055/#057!)
                bolster_boost = 0.024 * (ux * ux) * math.exp(-((t - 0.18) / 0.26) ** 2) * (-uz)
                spine_cradle = -0.012 * (1.0 - ux * ux) * math.exp(-((t - 0.45) / 0.30) ** 2) * (-uz)
                z_w = z_mid + uz * front_thick - bolster_boost - spine_cradle

            # Keep bottom ring (iv == 0) DEAD FLAT on the sofa seat (y_base)! Gentle top shoulder curve at top!
            if iv == 0:
                y_w = y_base
            else:
                top_dip = -0.012 * (1.0 - ux * ux) * (t ** 3.2)
                # Slight forward slope down on front edge at very top so shoulder tapers smoothly (#055)
                front_taper = -0.014 * max(0.0, -uz) * (t ** 4.0)
                y_w = y_base + t * H + top_dip + front_taper

            ring.append(bm.verts.new(w2b(x_w, y_w, z_w)))
        rings.append(ring)

    # Connect horizontal loft slices smoothly
    for iv in range(n_slices):
        r0 = rings[iv]
        r1 = rings[iv + 1]
        for ir in range(n_ring):
            nr = (ir + 1) % n_ring
            f = bm.faces.new((r0[ir], r0[nr], r1[nr], r1[ir]))
            f.smooth = True

    # Flat bottom cap sitting flush on sofa seat + smooth plump rounded top cap!
    bot_center = bm.verts.new(w2b(cx, y_base, z_back_plane - 0.088))
    top_center = bm.verts.new(w2b(cx, y_base + H - 0.004, z_back_plane + 0.005 - 0.024))
    r_bot = rings[0]
    r_top = rings[-1]
    for ir in range(n_ring):
        nr = (ir + 1) % n_ring
        fb = bm.faces.new((r_bot[nr], r_bot[ir], bot_center))
        fb.smooth = False
        ft = bm.faces.new((r_top[ir], r_top[nr], top_center))
        ft.smooth = True

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    obj.data.materials.append(mat)
    return obj


def create_plush_cushion(name, w_min, w_max, mat, crown=0.032, wrinkle_amp=0.008, cuts=6):
    """Organic subdivided plush sofa cushion / draped throw slab with soft crown dome & subtle natural cloth folds!"""
    x0, y0, z0 = w_min
    x1, y1, z1 = w_max
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    sx, sy, sz = abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)

    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=cuts, use_grid_fill=True)

    seed = sum(ord(c) for c in name) * 0.29
    for v in bm.verts:
        nx, ny, nz = v.co.x * 2.0, v.co.y * 2.0, v.co.z * 2.0  # [-1, 1]
        # Soft pillowed superellipsoid rounding on corners & edges (eliminates boxy sharp corners!)
        r_soft = (abs(nx) ** 4 + abs(ny) ** 4 + abs(nz) ** 4) ** 0.25
        if r_soft > 1.0:
            shrink = 1.0 / (1.0 + (r_soft - 1.0) * 0.35)
            nx *= shrink
            ny *= shrink
            nz *= shrink
        # Gentle cushion crown puff on top (+Z Blender) and front (+Y Blender = -Z world)
        px = nx * 0.5 * sx
        py = ny * 0.5 * sz
        pz = nz * 0.5 * sy
        dome = max(0.0, 1.0 - nx * nx * 0.85) * max(0.0, 1.0 - ny * ny * 0.85)
        if nz > 0.2:
            pz += crown * dome
        if ny > 0.3:
            py += crown * 0.55 * max(0.0, 1.0 - nx * nx * 0.85) * max(0.0, 1.0 - nz * nz * 0.85)
        # Subtle organic woven throw drape folds
        fold = wrinkle_amp * (math.sin(px * 14.0 + seed) * math.cos(py * 11.0) + 0.5 * math.sin(pz * 18.0 + seed))
        v.co = Vector((px + fold * 0.3, py + fold * 0.5, pz + fold))

    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        f.smooth = True
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x + sx * 0.5, co.y + sz * 0.5)
            elif ax >= ay:
                loop[uv_layer].uv = (co.y + sz * 0.5, co.z + sy * 0.5)
            else:
                loop[uv_layer].uv = (co.x + sx * 0.5, co.z + sy * 0.5)

    bm.to_mesh(mesh)
    bm.free()
    obj.location = w2b(cx, cy, cz)
    obj.data.materials.append(mat)
    return obj


def create_draped_arm_cloth(name, x0, x1, z0, z1, y_front, y_back, mat):
    """Organic white shirt/cloth draped snugly OVER the sloped curved East sofa armrest (#076-#079), zero floating!"""
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()

    nx, nz = 14, 12
    grid = []
    for iz in range(nz + 1):
        tz = iz / nz
        z_w = z0 + tz * (z1 - z0)
        # Match armrest slope cleanly from front to back
        y_arm = y_front * (1.0 - tz) + y_back * tz
        row = []
        for ix in range(nx + 1):
            tx = ix / nx  # 0=inner drape (-X), 0.25..0.75=top of armrest, 1=outer drape (+X)
            if tx < 0.22:
                # Draping softly down inner side of armrest toward sofa seat
                drop = (0.22 - tx) / 0.22
                x_w = x0 - 0.015 - drop * 0.025
                y_w = y_arm + 0.012 - drop * 0.14
            elif tx > 0.78:
                # Draping softly down outer side of armrest toward humidifier
                drop = (tx - 0.78) / 0.22
                x_w = x1 + 0.012 + drop * 0.018
                y_w = y_arm + 0.012 - drop * 0.10
            else:
                u = (tx - 0.22) / 0.56
                x_w = x0 + u * (x1 - x0)
                # Natural crumpled cloth ridges on top of armrest
                rumple = 0.012 + 0.014 * math.sin(u * math.pi) + 0.008 * math.sin(u * 12.0 + tz * 9.0) * math.cos(tz * 7.0)
                y_w = y_arm + rumple
            row.append(bm.verts.new(w2b(x_w, y_w, z_w)))
        grid.append(row)

    for iz in range(nz):
        for ix in range(nx):
            f = bm.faces.new((grid[iz][ix], grid[iz][ix + 1], grid[iz + 1][ix + 1], grid[iz + 1][ix]))
            f.smooth = True

    bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=0.014)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    obj.data.materials.append(mat)
    return obj


def create_lathe_y(name, base_xz, profile_ry, mat, segs=28, uv_y_range=None):
    """Revolve a list of (radius, y_world) points around vertical Y axis centered at base_xz=(cx, cz)."""
    cx, cz = base_xz
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    rings = []
    for (r, y_w) in profile_ry:
        ring = []
        for i in range(segs):
            a = 2.0 * math.pi * i / segs
            ring.append(bm.verts.new(w2b(cx + r * math.cos(a), y_w, cz + r * math.sin(a))))
        rings.append((ring, y_w))

    y_min = uv_y_range[0] if uv_y_range else profile_ry[0][1]
    y_max = uv_y_range[1] if uv_y_range else profile_ry[-1][1]
    y_span = max(y_max - y_min, 1e-4)

    for k in range(len(rings) - 1):
        r0, y0 = rings[k]
        r1, y1 = rings[k + 1]
        v0 = (y0 - y_min) / y_span
        v1 = (y1 - y_min) / y_span
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.smooth = True
            u0, u1 = i / segs, (i + 1) / segs
            for loop, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                loop[uv_layer].uv = uv

    # Cap bottom & top cleanly
    bm.faces.new(list(reversed(rings[0][0])))
    bm.faces.new(rings[-1][0])

    bm.to_mesh(mesh)
    bm.free()
    obj.data.materials.append(mat)
    return obj


def create_curved_armrest(name, x0, x1, z_front, z_back, y0, y_front, y_back, mat):
    """Sculpted curved-scroll sofa armrest spanning X in [x0, x1], sweeping up from front scroll to backrest."""
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    # Side profile in (z, y) with smooth rounded front scroll & sloping top
    n_arc = 8
    pts_zy = [
        (z_front, y0),
        (z_back, y0),
        (z_back, y_back),
    ]
    # Curved top edge sloping gracefully from back (y_back) toward front scroll (y_front)
    for i in range(1, n_arc + 1):
        t = i / n_arc
        z = z_back + (z_front - z_back) * t
        # Gentle concave swoop + rounded front lip
        y = y_back * (1.0 - t) + y_front * t - 0.03 * math.sin(math.pi * t)
        pts_zy.append((z, y))
    # Rounded front nose curve down toward y0
    pts_zy.append((z_front - 0.025, y_front - 0.06))
    pts_zy.append((z_front - 0.015, y_front - 0.14))

    v_left = [bm.verts.new(w2b(x0, y, z)) for (z, y) in pts_zy]
    v_right = [bm.verts.new(w2b(x1, y, z)) for (z, y) in pts_zy]

    bm.faces.new(list(reversed(v_left)))
    bm.faces.new(v_right)
    n = len(pts_zy)
    for i in range(n):
        ni = (i + 1) % n
        bm.faces.new((v_left[i], v_left[ni], v_right[ni], v_right[i]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=0.036, segments=4, affect="EDGES", clamp_overlap=True)

    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        f.smooth = True
        no = f.normal
        ax, ay, az = abs(no.x), abs(no.y), abs(no.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x * 1.8, co.y * 1.8)
            elif ax >= ay:
                loop[uv_layer].uv = (co.y * 1.8, co.z * 1.8)
            else:
                loop[uv_layer].uv = (co.x * 1.8, co.z * 1.8)

    bm.to_mesh(mesh)
    bm.free()
    obj.data.materials.append(mat)
    return obj


def create_quad(name, origin_w, u_vec_w, v_vec_w, mat, uv_scale=(1.0, 1.0), uv_offset=(0.0, 0.0)):
    """
    Create a single clean UV-mapped quad in world coordinates:
      p(u, v) = origin + u * u_vec + v * v_vec, u,v in [0, 1]
      Outward normal = normalize(v_vec x u_vec) (matching glTF top-left UVs cleanly!).
    """
    o = Vector(origin_w)
    u = Vector(u_vec_w)
    v = Vector(v_vec_w)
    # Corners: TL(0,1 in Blender UV), BL(0,0), BR(1,0), TR(1,1)
    # Note: Blender UV origin is BOTTOM-LEFT (v=1 is top of image, v=0 is bottom of image)!
    p_tl = w2b(*(o))
    p_bl = w2b(*(o + v))
    p_br = w2b(*(o + u + v))
    p_tr = w2b(*(o + u))

    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    v0 = bm.verts.new(p_tl)
    v1 = bm.verts.new(p_bl)
    v2 = bm.verts.new(p_br)
    v3 = bm.verts.new(p_tr)
    face = bm.faces.new((v0, v1, v2, v3))

    uv_layer = bm.loops.layers.uv.new("UVMap")
    su, sv = uv_scale
    ou, ov = uv_offset
    uvs = [(ou, ov + sv), (ou, ov), (ou + su, ov), (ou + su, ov + sv)]
    for loop, uv in zip(face.loops, uvs):
        loop[uv_layer].uv = uv

    bm.to_mesh(mesh)
    bm.free()
    obj.data.materials.append(mat)
    return obj

def create_box(name, w_min, w_max, mat, bevel_w=0.0):
    """Create a clean UV-mapped box from Three.js metric bounds w_min=[x0,y0,z0], w_max=[x1,y1,z1]."""
    x0, y0, z0 = w_min
    x1, y1, z1 = w_max
    b0 = w2b(x0, y0, z1)  # min X, min Y_bl (= -z1), min Z_bl (= y0)
    b1 = w2b(x1, y1, z0)  # max X, max Y_bl (= -z0), max Z_bl (= y1)
    center = (b0 + b1) * 0.5
    size = b1 - b0

    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size.x
        v.co.y *= size.y
        v.co.z *= size.z
    if bevel_w > 0.0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel_w, segments=2, affect="EDGES", clamp_overlap=True)

    # Box-project clean metric UVs (1 UV unit = 1 meter)
    uv_layer = bm.loops.layers.uv.new("UVMap")
    bm.faces.ensure_lookup_table()
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x + size.x * 0.5, co.y + size.y * 0.5)
            elif ax >= ay:
                loop[uv_layer].uv = (co.y + size.y * 0.5, co.z + size.z * 0.5)
            else:
                loop[uv_layer].uv = (co.x + size.x * 0.5, co.z + size.z * 0.5)

    bm.to_mesh(mesh)
    bm.free()
    obj.location = center
    obj.data.materials.append(mat)
    return obj


def create_pleated_curtain(name, x_base, y_bot, y_top, z_start, z_end, mat,
                           waves=9, amp=0.045, segs_z=72, segs_y=12, flip_normal=False):
    """Build real smooth 3D wavy pleated drapery cloth facing -X into the room!"""
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    grid = []
    for iy in range(segs_y + 1):
        ty = iy / segs_y  # 0=bottom, 1=top
        y_w = y_bot + ty * (y_top - y_bot)
        # Curtain gathers tightly near top rail and drapes fuller near floor
        amp_y = amp * (0.65 + 0.45 * (1.0 - ty))
        row = []
        for iz in range(segs_z + 1):
            tz = iz / segs_z  # 0=z_start, 1=z_end
            z_w = z_start + tz * (z_end - z_start)
            # Natural multi-harmonic curtain folds
            phase = tz * waves * 2.0 * math.pi
            pleat = math.sin(phase) * amp_y + math.sin(phase * 2.0 + 0.6) * (amp_y * 0.18)
            x_w = x_base - abs(amp) * 0.3 + pleat
            row.append(bm.verts.new(w2b(x_w, y_w, z_w)))
        grid.append(row)

    for iy in range(segs_y):
        for iz in range(segs_z):
            v00 = grid[iy][iz]
            v10 = grid[iy][iz + 1]
            v11 = grid[iy + 1][iz + 1]
            v01 = grid[iy + 1][iz]
            verts = (v00, v01, v11, v10) if not flip_normal else (v00, v10, v11, v01)
            f = bm.faces.new(verts)
            f.smooth = True
            u0, u1 = iz / segs_z, (iz + 1) / segs_z
            v0, v1 = iy / segs_y, (iy + 1) / segs_y
            uvs = [(u0, v0), (u0, v1), (u1, v1), (u1, v0)] if not flip_normal else [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv

    bm.to_mesh(mesh)
    bm.free()
    obj.data.materials.append(mat)
    return obj

def create_chandelier_ring(name, center_w, major_r, minor_r, mat_rim, mat_led):
    """Realistic 2-layer LED ceiling chandelier ring (sleek dark metal outer rim + glowing warm acrylic bottom diffuser), matching the 3D mockup!"""
    cx, cy, cz = center_w
    # 1. Outer sleek dark metal torus rim
    bpy.ops.mesh.primitive_torus_add(
        major_radius=major_r,
        minor_radius=minor_r,
        major_segments=42,
        minor_segments=14,
        location=w2b(cx, cy, cz),
    )
    rim = bpy.context.active_object
    rim.name = f"{name}_Rim"
    rim.scale = (1.0, 1.0, 0.65)
    bpy.ops.object.transform_apply(scale=True)
    for poly in rim.data.polygons:
        poly.use_smooth = True
    rim.data.materials.append(mat_rim)

    # 2. Inner/lower glowing warm LED diffuser ring
    bpy.ops.mesh.primitive_torus_add(
        major_radius=major_r - minor_r * 0.32,
        minor_radius=minor_r * 0.58,
        major_segments=42,
        minor_segments=12,
        location=w2b(cx, cy - minor_r * 0.42, cz),
    )
    led = bpy.context.active_object
    led.name = f"{name}_LED"
    led.scale = (1.0, 1.0, 0.48)
    bpy.ops.object.transform_apply(scale=True)
    for poly in led.data.polygons:
        poly.use_smooth = True
    led.data.materials.append(mat_led)
    return rim, led

def build_stage1_room_shell():
    W_R = X1 - X0  # 5.64 m
    D_R = Z1 - Z0  # 3.08 m
    H_R = Y1 - Y0  # 2.58 m

    # Materials from the user's real 12MP photos!
    # 6 planks per 1.0 tile height -> repeat Y=2.7 gives exact ~19 cm real oak plank width!
    mat_floor = make_tex_mat("Mat_Laminate", "laminate_tile.jpg", roughness=0.42, repeat=(4.0, 2.7))
    mat_rug = make_tex_mat("Mat_MarbledRug", "marbled_rug.jpg", roughness=0.94, repeat=(1.0, 1.0))
    mat_wall = make_tex_mat("Mat_PlasterWall", "wall_plaster_tile.jpg", roughness=0.92,
                            bump_filename="wall_plaster_bump.jpg", bump_strength=0.016, repeat=(1.0, 1.0))
    mat_ceil = make_solid_mat("Mat_Ceiling", (0.91, 0.90, 0.88, 1.0), roughness=0.92)
    mat_curtain = make_tex_mat("Mat_CurtainBeige", "curtain_beige.jpg", roughness=0.88, repeat=(1.0, 1.0))
    mat_sheer = make_tex_mat("Mat_CurtainSheer", "curtain_sheer.jpg", roughness=0.85, repeat=(1.0, 1.0))
    mat_painting = make_tex_mat("Mat_PaintingLandscape", "painting_landscape.jpg", roughness=0.35, repeat=(1.0, 1.0))

    mat_white_door = make_solid_mat("Mat_WhiteDoor", (0.87, 0.86, 0.84, 1.0), roughness=0.55)
    mat_white_trim = make_solid_mat("Mat_WhiteTrim", (0.90, 0.89, 0.87, 1.0), roughness=0.48)
    mat_baseboard = make_solid_mat("Mat_Baseboard", (0.68, 0.63, 0.58, 1.0), roughness=0.52)
    mat_chrome = make_solid_mat("Mat_Chrome", (0.78, 0.80, 0.82, 1.0), roughness=0.30, metallic=0.22)
    mat_oak_frame = make_solid_mat("Mat_OakFrame", (0.72, 0.61, 0.45, 1.0), roughness=0.48)
    mat_ac_white = make_solid_mat("Mat_ACWhite", (0.93, 0.93, 0.94, 1.0), roughness=0.30)
    mat_win_glass = make_solid_mat("Mat_WindowNight", (0.06, 0.08, 0.12, 1.0), roughness=0.10, metallic=0.25)
    mat_switch = make_solid_mat("Mat_Switch", (0.92, 0.91, 0.88, 1.0), roughness=0.35)
    mat_led_rim = make_solid_mat("Mat_ChandelierRim", (0.14, 0.15, 0.18, 1.0), roughness=0.35, metallic=0.45)
    mat_led_glow = make_solid_mat("Mat_ChandelierLED", (1.0, 0.98, 0.92, 1.0), roughness=0.20,
                                  emission=(1.0, 0.97, 0.90), emission_strength=3.2)

    # 1. Floor (oak laminate planks) + Hallway corridor floor extension!
    create_quad("Room_Floor", [X0, Y0, Z0], [W_R, 0, 0], [0, 0, D_R], mat_floor)

    # 2. Marbled Rug (separate 3D beveled cloth slab at exact real position!)
    # Exact footprint measured from scan: X in [-1.14, +1.18] (2.32m), Z in [-0.94, +0.58] (1.52m)
    rug_w, rug_d, rug_h = 2.32, 1.52, 0.007
    create_box("Room_MarbledRug_Base", [-1.14, 0.0, -0.94], [1.18, rug_h, 0.58],
               make_solid_mat("Mat_RugEdge", (0.62, 0.61, 0.59, 1.0), roughness=0.95), bevel_w=0.003)
    create_quad("Room_MarbledRug_Top", [-1.14, rug_h + 0.0005, -0.94], [rug_w, 0, 0], [0, 0, rug_d], mat_rug)

    # 3. Ceiling + Realistic 6-Ring Dark-Rimmed Glowing LED Chandelier (exact natural design from 3D mockup!)
    create_quad("Room_Ceiling", [X0, Y1, Z1], [W_R, 0, 0], [0, 0, -D_R], mat_ceil)
    # Dark ceiling mount plate + glowing central frosted hub dome
    create_cylinder("Chandelier_Canopy", (0.10, Y1 - 0.014, 0.00), 0.165, 0.028, mat_led_rim, segs=32)
    create_cylinder("Chandelier_Hub", (0.10, Y1 - 0.042, 0.00), 0.14, 0.046, mat_led_glow, segs=32)
    for ri, (rx, rz, rad) in enumerate([
        (0.10,  0.00, 0.25),   # Center ring around hub
        (-0.34, 0.08, 0.20),   # Mid-left
        (-0.64, 0.18, 0.16),   # Far-left
        (0.54, -0.04, 0.22),   # Mid-right
        (0.76, -0.34, 0.22),   # Upper-right branch
        (0.90,  0.14, 0.16),   # Far-right
    ]):
        create_chandelier_ring(f"Chandelier_Ring_{ri}", (rx, Y1 - 0.055, rz), rad, 0.022, mat_led_rim, mat_led_glow)

    # 4. North Wall (Z = Z0 = -1.44, facing +Z): solid plastered wall (1 UV tile = 1.6m x 1.6m)
    create_quad("Wall_North", [X0, Y1, Z0], [W_R, 0, 0], [0, -H_R, 0], mat_wall,
                uv_scale=(W_R / 1.6, H_R / 1.6))

    # Closed 3D White Bedroom Door on North Wall (X: [0.56, 1.44], Y: [0.00, 2.08])
    dx0, dx1, dy1 = 0.56, 1.44, 2.08
    # Outer white casing trim (наличники)
    create_box("DoorN_Trim_L", [dx0 - 0.075, 0.0, Z0], [dx0, dy1 + 0.075, Z0 + 0.022], mat_white_trim, bevel_w=0.004)
    create_box("DoorN_Trim_R", [dx1, 0.0, Z0], [dx1 + 0.075, dy1 + 0.075, Z0 + 0.022], mat_white_trim, bevel_w=0.004)
    create_box("DoorN_Trim_T", [dx0, dy1, Z0], [dx1, dy1 + 0.075, Z0 + 0.022], mat_white_trim, bevel_w=0.004)
    # Recessed door panel
    create_box("DoorN_Panel", [dx0 + 0.005, 0.008, Z0], [dx1 - 0.005, dy1 - 0.005, Z0 + 0.012], mat_white_door, bevel_w=0.003)
    # Chrome lever handle + escutcheon on right edge
    create_box("DoorN_HandleBase", [dx1 - 0.08, 0.96, Z0 + 0.012], [dx1 - 0.035, 1.02, Z0 + 0.024], mat_chrome, bevel_w=0.004)
    create_box("DoorN_HandleStem", [dx1 - 0.065, 0.982, Z0 + 0.024], [dx1 - 0.048, 0.998, Z0 + 0.068], mat_chrome, bevel_w=0.003)
    create_box("DoorN_HandleLever", [dx1 - 0.165, 0.980, Z0 + 0.056], [dx1 - 0.048, 1.000, Z0 + 0.072], mat_chrome, bevel_w=0.004)

    # Subtle decorative white paneled wall section on far North-West corner (visible behind hanging cabinet in #117)
    create_box("NW_WallPanel_L", [-2.86, 0.07, Z0], [-2.54, 2.08, Z0 + 0.012], mat_white_trim, bevel_w=0.003)
    create_box("NW_WallPanel_R", [-2.52, 0.07, Z0], [-2.22, 2.08, Z0 + 0.012], mat_white_trim, bevel_w=0.003)

    # 5. South Wall (Z = Z1 = +1.64, facing -Z) WITH REAL OPEN HALLWAY DOORWAY (X: [-1.32, -0.34], Y: [0.00, 2.08])!
    hx0, hx1, hy1 = -1.32, -0.34, 2.08
    # Three wall segments around doorway opening
    create_quad("Wall_South_East", [X1, Y1, Z1], [-(X1 - hx1), 0, 0], [0, -H_R, 0], mat_wall,
                uv_scale=((X1 - hx1) / 1.6, H_R / 1.6))
    create_quad("Wall_South_West", [hx0, Y1, Z1], [-(hx0 - X0), 0, 0], [0, -H_R, 0], mat_wall,
                uv_scale=((hx0 - X0) / 1.6, H_R / 1.6))
    create_quad("Wall_South_Header", [hx1, Y1, Z1], [-(hx1 - hx0), 0, 0], [0, -(Y1 - hy1), 0], mat_wall,
                uv_scale=((hx1 - hx0) / 1.6, (Y1 - hy1) / 1.6))

    # Hallway doorway casing + jambs + real corridor alcove behind it!
    jamb_d = 0.16
    create_box("DoorS_Trim_L", [hx0 - 0.075, 0.0, Z1 - 0.020], [hx0, hy1 + 0.075, Z1 + 0.01], mat_white_trim, bevel_w=0.004)
    create_box("DoorS_Trim_R", [hx1, 0.0, Z1 - 0.020], [hx1 + 0.075, hy1 + 0.075, Z1 + 0.01], mat_white_trim, bevel_w=0.004)
    create_box("DoorS_Trim_T", [hx0, hy1, Z1 - 0.020], [hx1, hy1 + 0.075, Z1 + 0.01], mat_white_trim, bevel_w=0.004)
    create_box("DoorS_Jamb_L", [hx0 - 0.02, 0.0, Z1], [hx0, hy1, Z1 + jamb_d], mat_white_trim)
    create_box("DoorS_Jamb_R", [hx1, 0.0, Z1], [hx1 + 0.02, hy1, Z1 + jamb_d], mat_white_trim)
    create_box("DoorS_Jamb_T", [hx0, hy1, Z1], [hx1, hy1 + 0.02, Z1 + jamb_d], mat_white_trim)

    # Real corridor alcove behind South doorway (Z: [Z1, Z1+1.05])
    hz1 = Z1 + 1.05
    mat_hall_wall = make_solid_mat("Mat_HallWall", (0.76, 0.75, 0.72, 1.0), roughness=0.92)
    create_quad("Hall_Floor", [hx0 - 0.35, Y0, Z1], [1.7, 0, 0], [0, 0, 1.05], mat_floor, uv_scale=(1.0, 0.65))
    create_quad("Hall_BackWall", [hx1 + 0.35, Y1, hz1], [-1.7, 0, 0], [0, -H_R, 0], mat_hall_wall)
    create_quad("Hall_LeftWall", [hx0 - 0.35, Y1, hz1], [0, 0, -1.05], [0, -H_R, 0], mat_hall_wall)
    create_quad("Hall_RightWall", [hx1 + 0.35, Y1, Z1], [0, 0, 1.05], [0, -H_R, 0], mat_hall_wall)
    create_quad("Hall_Ceiling", [hx0 - 0.35, Y1, hz1], [1.7, 0, 0], [0, 0, -1.05], mat_ceil)

    # Light switch + low wall socket beside South doorway (matches real room!)
    create_box("South_LightSwitch", [hx0 - 0.20, 1.44, Z1 - 0.016], [hx0 - 0.115, 1.525, Z1], mat_switch, bevel_w=0.004)
    create_box("South_Socket", [hx0 - 0.19, 0.25, Z1 - 0.014], [hx0 - 0.115, 0.325, Z1], mat_switch, bevel_w=0.003)

    # 6. West Wall (X = X0 = -2.88, facing +X)
    create_quad("Wall_West", [X0, Y1, Z1], [0, 0, -D_R], [0, -H_R, 0], mat_wall,
                uv_scale=(D_R / 1.6, H_R / 1.6))

    # 7. East Wall (X = X1 = +2.76, facing -X) WITH RECESSED WINDOW NICHE, AC UNIT & 3D PLEATED CURTAINS!
    wz0, wz1, wy0, wy1 = -1.16, 1.12, 0.78, 2.34
    # Wall framing around window niche
    create_quad("Wall_East_N", [X1, Y1, Z0], [0, 0, wz0 - Z0], [0, -H_R, 0], mat_wall, uv_scale=((wz0 - Z0)/1.6, H_R/1.6))
    create_quad("Wall_East_S", [X1, Y1, wz1], [0, 0, Z1 - wz1], [0, -H_R, 0], mat_wall, uv_scale=((Z1 - wz1)/1.6, H_R/1.6))
    create_quad("Wall_East_Top", [X1, Y1, wz0], [0, 0, wz1 - wz0], [0, -(Y1 - wy1), 0], mat_wall, uv_scale=((wz1 - wz0)/1.6, (Y1 - wy1)/1.6))
    create_quad("Wall_East_Bot", [X1, wy0, wz0], [0, 0, wz1 - wz0], [0, -(wy0 - Y0), 0], mat_wall, uv_scale=((wz1 - wz0)/1.6, wy0/1.6))

    # Window recess, white sill, glass & white AC unit on South edge of window niche!
    win_d = 0.24
    create_box("Window_Sill", [X1 - 0.04, wy0 - 0.035, wz0 - 0.04], [X1 + win_d, wy0, wz1 + 0.04], mat_white_trim, bevel_w=0.005)
    create_quad("Window_Reveal_N", [X1 + win_d, wy1, wz0], [-win_d, 0, 0], [0, -(wy1 - wy0), 0], mat_white_trim)
    create_quad("Window_Reveal_S", [X1, wy1, wz1], [win_d, 0, 0], [0, -(wy1 - wy0), 0], mat_white_trim)
    create_quad("Window_Reveal_T", [X1, wy1, wz1], [win_d, 0, 0], [0, 0, -(wz1 - wz0)], mat_white_trim)
    create_quad("Window_Glass", [X1 + win_d, wy1, wz0], [0, 0, wz1 - wz0], [0, -(wy1 - wy0), 0], mat_win_glass)
    # White uPVC window frame bars
    create_box("Window_Frame_L", [X1 + win_d - 0.05, wy0, wz0], [X1 + win_d, wy1, wz0 + 0.06], mat_white_trim)
    create_box("Window_Frame_R", [X1 + win_d - 0.05, wy0, wz1 - 0.06], [X1 + win_d, wy1, wz1], mat_white_trim)
    create_box("Window_Frame_M", [X1 + win_d - 0.05, wy0, -0.03], [X1 + win_d, wy1, 0.03], mat_white_trim)
    # White split-AC indoor unit tucked on South window edge (visible in #052/#054!)
    create_box("East_AC_Unit", [X1 + 0.01, 1.56, wz1 - 0.24], [X1 + 0.21, 1.84, wz1 - 0.02], mat_ac_white, bevel_w=0.015)

    # Ceiling curtain track rail + White sheer tulle + 2 full-height 3D pleated beige curtain panels!
    create_box("Curtain_Rail", [X1 - 0.14, Y1 - 0.025, Z0 + 0.04], [X1 - 0.08, Y1, Z1 - 0.30], mat_white_trim)
    create_pleated_curtain("Curtain_Sheer_Left", X1 - 0.09, 0.01, Y1 - 0.02, Z0 + 0.04, -1.04,
                           mat_sheer, waves=4, amp=0.022, segs_z=28, segs_y=8)
    create_pleated_curtain("Curtain_Beige_Left", X1 - 0.13, 0.01, Y1 - 0.02, -1.12, 0.01,
                           mat_curtain, waves=6, amp=0.042, segs_z=48, segs_y=12)
    create_pleated_curtain("Curtain_Beige_Right", X1 - 0.135, 0.01, Y1 - 0.02, -0.01, 1.02,
                           mat_curtain, waves=6, amp=0.042, segs_z=48, segs_y=12)

    # 8. Baseboards (плинтусы) along all walls (interrupted cleanly at doors!)
    bh, bd = 0.065, 0.018
    create_box("Baseboard_North_W", [X0, 0.0, Z0], [dx0 - 0.075, bh, Z0 + bd], mat_baseboard, bevel_w=0.003)
    create_box("Baseboard_North_E", [dx1 + 0.075, 0.0, Z0], [X1, bh, Z0 + bd], mat_baseboard, bevel_w=0.003)
    create_box("Baseboard_South_W", [X0, 0.0, Z1 - bd], [hx0 - 0.075, bh, Z1], mat_baseboard, bevel_w=0.003)
    create_box("Baseboard_South_E", [hx1 + 0.075, 0.0, Z1 - bd], [X1, bh, Z1], mat_baseboard, bevel_w=0.003)
    create_box("Baseboard_West", [X0, 0.0, Z0], [X0 + bd, bh, Z1], mat_baseboard, bevel_w=0.003)
    create_box("Baseboard_East", [X1 - bd, 0.0, Z0], [X1, bh, Z1], mat_baseboard, bevel_w=0.003)

    # 9. OBJECT #1: Landscape Painting in Real 3D Light-Oak Wooden Frame (#001) on North Wall!
    # Exact placement between White Door (X=1.44) and East Curtains (X=2.76), above Aquarium!
    px0, px1 = 1.66, 2.16   # 50 cm wide
    py0, py1 = 1.54, 2.04   # 50 cm tall
    fw, fd = 0.032, 0.024   # 3.2 cm frame width, 2.4 cm frame depth
    create_box("Painting_Frame_T", [px0, py1 - fw, Z0], [px1, py1, Z0 + fd], mat_oak_frame, bevel_w=0.003)
    create_box("Painting_Frame_B", [px0, py0, Z0], [px1, py0 + fw, Z0 + fd], mat_oak_frame, bevel_w=0.003)
    create_box("Painting_Frame_L", [px0, py0 + fw, Z0], [px0 + fw, py1 - fw, Z0 + fd], mat_oak_frame, bevel_w=0.003)
    create_box("Painting_Frame_R", [px1 - fw, py0 + fw, Z0], [px1, py1 - fw, Z0 + fd], mat_oak_frame, bevel_w=0.003)
    create_quad("Painting_Artwork", [px0 + fw, py1 - fw, Z0 + 0.012],
                [px1 - px0 - 2 * fw, 0, 0], [0, -(py1 - py0 - 2 * fw), 0], mat_painting)


def build_stage2_aquarium_and_qbrick(collider_boxes):
    """
    Stage 2: Northeast Corner between White Bedroom Door (X=1.52) and East Curtains (X=2.66).
      - Object #2: Rustic Weathered Oak Cabinet + Open Niche Props + Illuminated Planted Aquarium
      - Object #3: 7-Tier Black & Red Qbrick Modular Toolbox Tower
    """
    # --- Shared Stage-2 Materials ---
    mat_cab_wood = make_tex_mat("Mat_CabinetWood", "cabinet_wood.jpg", roughness=0.68, repeat=(1.2, 1.0))
    mat_cab_door = make_tex_mat("Mat_CabinetDoor", "cabinet_door.jpg", roughness=0.65, repeat=(1.0, 1.0))
    mat_basket = make_tex_mat("Mat_BasketWeave", "basket_weave.jpg", roughness=0.72, repeat=(1.0, 1.0))
    mat_aq_front = make_tex_mat("Mat_AquariumFront", "aquarium_front.jpg", roughness=0.14, self_emit=0.52)
    mat_aq_left = make_tex_mat("Mat_AquariumLeft", "aquarium_left.jpg", roughness=0.14, self_emit=0.72)
    mat_aq_right = make_tex_mat("Mat_AquariumRight", "aquarium_right.jpg", roughness=0.14, self_emit=0.54)
    mat_qb_up = make_tex_mat("Mat_QbrickUpper", "qbrick_front_upper.jpg", roughness=0.52)
    mat_qb_lo = make_tex_mat("Mat_QbrickLower", "qbrick_front_lower.jpg", roughness=0.52)
    mat_qb_top = make_tex_mat("Mat_QbrickTop", "qbrick_top.jpg", roughness=0.32)

    mat_silver = make_solid_mat("Mat_SilverLeg", (0.76, 0.78, 0.80, 1.0), roughness=0.32, metallic=0.22)
    mat_handle = make_solid_mat("Mat_CharcoalHandle", (0.12, 0.12, 0.13, 1.0), roughness=0.45, metallic=0.25)
    mat_black_plastic = make_solid_mat("Mat_BlackPlastic", (0.06, 0.065, 0.07, 1.0), roughness=0.42)
    mat_qbrick_black = make_solid_mat("Mat_QbrickBody", (0.085, 0.09, 0.098, 1.0), roughness=0.55)
    mat_qbrick_red = make_solid_mat("Mat_QbrickRed", (0.72, 0.09, 0.07, 1.0), roughness=0.40)
    mat_aq_water_top = make_solid_mat("Mat_AqWaterTop", (0.28, 0.42, 0.22, 1.0), roughness=0.15,
                                      emission=(0.35, 0.55, 0.28), emission_strength=0.35)
    mat_aq_back = make_solid_mat("Mat_AqBack", (0.14, 0.22, 0.12, 1.0), roughness=0.55)
    mat_white_strip = make_solid_mat("Mat_WhiteStrip", (0.90, 0.90, 0.89, 1.0), roughness=0.38)
    mat_cream_cloth = make_solid_mat("Mat_CreamCloth", (0.86, 0.82, 0.72, 1.0), roughness=0.92)
    mat_yellow_box = make_solid_mat("Mat_YellowBox", (0.88, 0.74, 0.14, 1.0), roughness=0.55)
    mat_white_box = make_solid_mat("Mat_WhiteBox", (0.86, 0.85, 0.82, 1.0), roughness=0.65)
    mat_green_box = make_solid_mat("Mat_GreenBox", (0.18, 0.48, 0.22, 1.0), roughness=0.55)
    mat_pink_jar = make_solid_mat("Mat_PinkJar", (0.76, 0.44, 0.58, 1.0), roughness=0.35)
    mat_basket_inner = make_solid_mat("Mat_BasketInner", (0.78, 0.75, 0.68, 1.0), roughness=0.75)

    # =========================================================================
    # OBJECT #2: RUSTIC AQUARIUM CABINET + NICHE ITEMS + PLANTED AQUARIUM
    # =========================================================================
    cx0, cx1 = 1.65, 2.15   # 50 cm wide (aligned right beneath Landscape Painting!)
    cz0, cz1 = -1.42, -1.06 # 36 cm deep against North wall (Z0 = -1.44)
    leg_h = 0.09
    cy_bot = leg_h          # 0.09 m
    cy_mid = 0.565          # middle shelf separating lower door & upper open niche
    cy_top = 0.850          # 85 cm total cabinet height
    t = 0.018               # 18 mm laminated board thickness

    # 4 Slim Chrome Cylindrical Legs
    for li, (lx, lz) in enumerate([
        (cx0 + 0.045, cz0 + 0.045),
        (cx1 - 0.045, cz0 + 0.045),
        (cx0 + 0.045, cz1 - 0.045),
        (cx1 - 0.045, cz1 - 0.045),
    ]):
        create_cylinder(f"AqCab_Leg_{li}", (lx, leg_h * 0.5, lz), 0.014, leg_h, mat_silver, segs=18)

    # Cabinet Structural Carcass (hollow upper niche + closed lower body!)
    create_box("AqCab_Side_L", [cx0, cy_bot, cz0], [cx0 + t, cy_top, cz1], mat_cab_wood, bevel_w=0.002)
    create_box("AqCab_Side_R", [cx1 - t, cy_bot, cz0], [cx1, cy_top, cz1], mat_cab_wood, bevel_w=0.002)
    create_box("AqCab_Bottom", [cx0 + t, cy_bot, cz0], [cx1 - t, cy_bot + t, cz1], mat_cab_wood, bevel_w=0.002)
    create_box("AqCab_MidShelf", [cx0 + t, cy_mid, cz0], [cx1 - t, cy_mid + t, cz1 - 0.004], mat_cab_wood, bevel_w=0.002)
    create_box("AqCab_Top", [cx0 + t, cy_top - t, cz0], [cx1 - t, cy_top, cz1], mat_cab_wood, bevel_w=0.002)
    create_box("AqCab_Back", [cx0 + t, cy_bot + t, cz0], [cx1 - t, cy_top - t, cz0 + 0.012], mat_cab_wood)

    # Lower Flush Cabinet Door (beveled wood core + crisp rectified photo front + 3D handle!)
    dx0, dx1 = cx0 + t + 0.003, cx1 - t - 0.003
    dy0, dy1 = cy_bot + t + 0.003, cy_mid - 0.003
    create_box("AqCab_DoorBody", [dx0, dy0, cz1 - 0.020], [dx1, dy1, cz1 - 0.001], mat_cab_wood, bevel_w=0.002)
    create_quad("AqCab_DoorFront", [dx0, dy1, cz1 + 0.0005], [dx1 - dx0, 0, 0], [0, -(dy1 - dy0), 0], mat_cab_door)
    # 3D Dark Horizontal Bar Handle
    hx_mid = (dx0 + dx1) * 0.5
    create_box("AqCab_HandleBar", [hx_mid - 0.068, dy1 - 0.044, cz1 + 0.014],
               [hx_mid + 0.068, dy1 - 0.030, cz1 + 0.026], mat_handle, bevel_w=0.002)
    create_box("AqCab_HandlePostL", [hx_mid - 0.056, dy1 - 0.042, cz1],
               [hx_mid - 0.046, dy1 - 0.032, cz1 + 0.016], mat_handle)
    create_box("AqCab_HandlePostR", [hx_mid + 0.046, dy1 - 0.042, cz1],
               [hx_mid + 0.056, dy1 - 0.032, cz1 + 0.016], mat_handle)

    # --- Real 3D Props inside Upper Open Niche (Y = cy_mid + t = 0.583) ---
    ny = cy_mid + t
    # Folded cream cloth mat on right side under basket
    create_box("AqCab_NicheCloth", [1.86, ny, -1.35], [2.11, ny + 0.007, -1.08], mat_cream_cloth, bevel_w=0.002)
    # Cream Geometric Woven Storage Basket (real hollow open basket!)
    bx0, bx1, bz0, bz1, by0, by1 = 1.89, 2.115, -1.36, -1.085, ny + 0.007, ny + 0.122
    bt = 0.007
    create_box("AqCab_Basket_Bot", [bx0, by0, bz0], [bx1, by0 + bt, bz1], mat_basket_inner)
    create_box("AqCab_Basket_L", [bx0, by0, bz0], [bx0 + bt, by1, bz1], mat_basket_inner, bevel_w=0.001)
    create_box("AqCab_Basket_R", [bx1 - bt, by0, bz0], [bx1, by1, bz1], mat_basket_inner, bevel_w=0.001)
    create_box("AqCab_Basket_B", [bx0, by0, bz0], [bx1, by1, bz0 + bt], mat_basket_inner, bevel_w=0.001)
    create_box("AqCab_Basket_F", [bx0, by0, bz1 - bt], [bx1, by1, bz1], mat_basket_inner, bevel_w=0.001)
    create_quad("AqCab_Basket_FrontTex", [bx0, by1, bz1 + 0.0006], [bx1 - bx0, 0, 0], [0, -(by1 - by0), 0], mat_basket)
    # Green box & small bottle peeking out inside basket
    create_box("AqCab_BasketItem_Green", [1.905, by0 + bt, -1.26], [1.955, by1 + 0.025, -1.16], mat_green_box, bevel_w=0.002)
    create_cylinder("AqCab_BasketItem_Bottle", (2.06, by0 + 0.075, -1.18), 0.018, 0.13, mat_white_box, segs=12)

    # Left-side niche items from #018: white paper stack, medicine boxes, yellow Stayer box, stapler, pink jar
    create_box("AqCab_PaperStack", [1.70, ny, -1.32], [1.82, ny + 0.022, -1.14], mat_white_box, bevel_w=0.002)
    create_box("AqCab_MedBox1", [1.72, ny + 0.022, -1.32], [1.78, ny + 0.075, -1.25], mat_white_box, bevel_w=0.002)
    create_box("AqCab_MedBox2", [1.72, ny + 0.075, -1.31], [1.77, ny + 0.115, -1.25], mat_white_box, bevel_w=0.002)
    create_box("AqCab_YellowBox", [1.80, ny + 0.015, -1.31], [1.875, ny + 0.095, -1.21], mat_yellow_box, bevel_w=0.003)
    create_box("AqCab_Stapler", [1.82, ny + 0.002, -1.18], [1.855, ny + 0.048, -1.11], mat_handle, bevel_w=0.003)
    create_cylinder("AqCab_PinkJar", (1.71, ny + 0.036, -1.11), 0.024, 0.070, mat_pink_jar, segs=16)
    create_cylinder("AqCab_PinkJarCap", (1.71, ny + 0.074, -1.11), 0.025, 0.012, mat_white_box, segs=16)

    # --- 1:1 Authentic Real-Photo Illuminated Planted Aquarium on Cabinet Top (Y = 0.850 .. 1.155) ---
    # Restored crisp real photos (#012 left w/ thermometer, #013 front w/ cabomba/driftwood/filter, #014 right)
    # so the aquarium matches the user's exact tank 1:1, paired in Three.js with subtle filter micro-bubbles & water shimmer!
    ax0, ax1 = 1.675, 2.035  # 36 cm wide
    az0, az1 = -1.355, -1.135 # 22 cm deep
    ay0 = cy_top             # 0.850 m
    ay_rim = ay0 + 0.020     # 0.870 m bottom black rim
    ay_glass_top = ay0 + 0.255 # 1.105 m glass height (23.5 cm)
    ay_hood_top = ay0 + 0.305  # 1.155 m total height

    # Bottom black frame rim
    create_box("Aquarium_BotRim", [ax0 - 0.004, ay0, az0 - 0.004], [ax1 + 0.004, ay_rim, az1 + 0.004],
               mat_black_plastic, bevel_w=0.002)
    # Tank glass block with 1:1 exact real photo faces on Front (+Z), Left (-X w/ thermometer), Right (+X w/ filter)!
    create_box("Aquarium_Core", [ax0 + 0.001, ay_rim, az0 + 0.001], [ax1 - 0.001, ay_glass_top, az1 - 0.001], mat_aq_back)
    create_quad("Aquarium_GlassFront", [ax0, ay_glass_top, az1 + 0.0005],
                [ax1 - ax0, 0, 0], [0, -(ay_glass_top - ay_rim), 0], mat_aq_front)
    create_quad("Aquarium_GlassLeft", [ax0 - 0.0005, ay_glass_top, az0],
                [0, 0, az1 - az0], [0, -(ay_glass_top - ay_rim), 0], mat_aq_left)
    create_quad("Aquarium_GlassRight", [ax1 + 0.0005, ay_glass_top, az1],
                [0, 0, -(az1 - az0)], [0, -(ay_glass_top - ay_rim), 0], mat_aq_right)
    create_quad("Aquarium_WaterTop", [ax0, ay_glass_top + 0.0005, az0],
                [ax1 - ax0, 0, 0], [0, 0, az1 - az0], mat_aq_water_top)
    # Stepped/beveled black plastic hood lid (#013 profile)
    create_box("Aquarium_HoodRim", [ax0 - 0.007, ay_glass_top - 0.005, az0 - 0.007],
               [ax1 + 0.007, ay_glass_top + 0.028, az1 + 0.007], mat_black_plastic, bevel_w=0.004)
    create_box("Aquarium_HoodCap", [ax0 + 0.015, ay_glass_top + 0.025, az0 + 0.015],
               [ax1 - 0.015, ay_hood_top, az1 - 0.012], mat_black_plastic, bevel_w=0.006)

    # White power strip + black adapter block sitting right of aquarium on cabinet top (#014/#015)
    create_box("AqCab_PowerStrip", [2.055, cy_top, -1.32], [2.132, cy_top + 0.032, -1.11], mat_white_strip, bevel_w=0.005)
    create_box("AqCab_AdapterBlack", [2.065, cy_top + 0.032, -1.26], [2.120, cy_top + 0.088, -1.19], mat_black_plastic, bevel_w=0.004)
    create_box("AqCab_AdapterWhite", [2.068, cy_top + 0.032, -1.17], [2.118, cy_top + 0.072, -1.125], mat_white_strip, bevel_w=0.004)

    # =========================================================================
    # OBJECT #3: 7-TIER BLACK & RED QBRICK MODULAR TOOLBOX TOWER (#020-#024)
    # =========================================================================
    qx0, qx1 = 2.18, 2.61   # 43 cm wide (tucked cleanly clear of beige curtain fold!)
    qz0, qz1 = -1.41, -1.07 # 34 cm deep
    qw = qx1 - qx0

    # Lower 2 Heavy-Duty Qbrick Toolboxes (Y: 0.00..0.24 and 0.24..0.48)
    for ti, (y_lo, y_hi) in enumerate([(0.00, 0.238), (0.242, 0.480)]):
        create_box(f"Qbrick_LowerBox_{ti}", [qx0, y_lo, qz0], [qx1, y_hi, qz1], mat_qbrick_black, bevel_w=0.006)
        # Side vertical reinforcing ribs & bright red side-connect clips facing cabinet!
        for rx_off in (0.06, 0.17, 0.28):
            create_box(f"Qbrick_LowRibL_{ti}_{rx_off:.2f}", [qx0 - 0.005, y_lo + 0.018, qz0 + rx_off],
                       [qx0 + 0.002, y_hi - 0.018, qz0 + rx_off + 0.022], mat_qbrick_black, bevel_w=0.002)
        create_box(f"Qbrick_LowRedClipL_{ti}", [qx0 - 0.010, y_hi - 0.055, (qz0 + qz1) * 0.5 - 0.032],
                   [qx0 + 0.002, y_hi - 0.012, (qz0 + qz1) * 0.5 + 0.032], mat_qbrick_red, bevel_w=0.003)
    # Crisp straight-on front texture across lower 2 boxes (#024 lower half with red QBRICK badges & latches!)
    create_quad("Qbrick_FrontTex_Lower", [qx0 + 0.003, 0.478, qz1 + 0.0015],
                [qw - 0.006, 0, 0], [0, -0.475, 0], mat_qb_lo)

    # Upper 4 Slim Modular Organizer Cases (Y: 0.484..1.050)
    upper_tiers = [(0.484, 0.622), (0.626, 0.764), (0.768, 0.906), (0.910, 1.050)]
    for ti, (y_lo, y_hi) in enumerate(upper_tiers):
        create_box(f"Qbrick_UpperBox_{ti}", [qx0, y_lo, qz0], [qx1, y_hi, qz1], mat_qbrick_black, bevel_w=0.005)
        # Red side connector latches visible on West side facing cabinet (#019/#020!)
        create_box(f"Qbrick_UpRedClipL_{ti}", [qx0 - 0.010, y_lo + 0.042, (qz0 + qz1) * 0.5 - 0.028],
                   [qx0 + 0.002, y_hi - 0.035, (qz0 + qz1) * 0.5 + 0.028], mat_qbrick_red, bevel_w=0.003)
    # Crisp straight-on front texture across upper 4 boxes (#024 upper half with latches & handles!)
    create_quad("Qbrick_FrontTex_Upper", [qx0 + 0.003, 1.048, qz1 + 0.0015],
                [qw - 0.006, 0, 0], [0, -(1.048 - 0.486), 0], mat_qb_up)

    # Top Transparent-Lid Red-Bin Qbrick Organizer (Y: 1.052..1.128)
    create_box("Qbrick_TopOrg_Base", [qx0, 1.052, qz0], [qx1, 1.124, qz1], mat_qbrick_black, bevel_w=0.005)
    # Bright red top rim strip & side latches visible in #020/#021!
    create_box("Qbrick_TopOrg_RedRim", [qx0 + 0.008, 1.095, qz0 + 0.008], [qx1 - 0.008, 1.125, qz1 - 0.008],
               mat_qbrick_red, bevel_w=0.003)
    create_box("Qbrick_TopRedLatchL", [qx0 - 0.010, 1.072, (qz0 + qz1) * 0.5 - 0.04],
               [qx0 + 0.002, 1.116, (qz0 + qz1) * 0.5 + 0.04], mat_qbrick_red, bevel_w=0.003)
    create_box("Qbrick_TopRedLatchR", [qx1 - 0.002, 1.072, (qz0 + qz1) * 0.5 - 0.04],
               [qx1 + 0.010, 1.116, (qz0 + qz1) * 0.5 + 0.04], mat_qbrick_red, bevel_w=0.003)
    # Razor-sharp top-down photo (#021) showing red organizer bins under clear lid!
    create_quad("Qbrick_TopOrg_LidTex", [qx0 + 0.010, 1.1265, qz0 + 0.010],
                [qw - 0.020, 0, 0], [0, 0, (qz1 - qz0) - 0.020], mat_qb_top)

    # Append exact 3D colliders for drone flight safety & landing (schema: {name, min:[x,y,z], max:[x,y,z]})!
    collider_boxes.extend([
        {"name": "aquarium_cabinet", "min": [cx0, 0.0, cz0],    "max": [cx1, cy_top, cz1]},
        {"name": "aquarium_tank",    "min": [ax0, cy_top, az0], "max": [ax1, ay_hood_top, az1]},
        {"name": "qbrick_tower",     "min": [qx0, 0.0, qz0],    "max": [qx1, 1.13, qz1]},
    ])


def build_stage3_tv_wall(collider_boxes):
    """
    Stage 3: Complete North TV Wall (X: [-2.12, +0.34])!
      - Object #4: 65" Hisense Smart TV (turned ON with glowing rectified UI from #109, slim bezel, stand)
      - Object #5: Rustic Oak TV Console (left flush door, narrow cubby w/ green-gold gift box,
                   wide cubby w/ blood-pressure monitor & boxes, top papers/HAAR box/digital clock)
                   + Floor Steam Iron & Orange Box on left
      - Object #6: Floating Rustic Oak L-Shelf above TV + Dollar Frame ($100/$10/$1) + Green Pyramid
                   + Red Mug + Figurines + Floral Painting + Round 3D White Marble Wall Clock (#007)
      - Object #7: Hanging Rustic Wall Cabinet left of TV (upper door + lower black open niche w/ 4 icons)
    """
    # Reuse rustic oak wood & hardware materials cleanly
    mat_wood = bpy.data.materials.get("Mat_CabinetWood") or make_tex_mat("Mat_CabinetWood", "cabinet_wood.jpg", roughness=0.68, repeat=(1.2, 1.0))
    mat_silver = bpy.data.materials.get("Mat_SilverLeg") or make_solid_mat("Mat_SilverLeg", (0.76, 0.78, 0.80, 1.0), roughness=0.32, metallic=0.22)
    mat_handle = bpy.data.materials.get("Mat_CharcoalHandle") or make_solid_mat("Mat_CharcoalHandle", (0.12, 0.12, 0.13, 1.0), roughness=0.45, metallic=0.20)
    mat_oak_frame = bpy.data.materials.get("Mat_OakFrame") or make_solid_mat("Mat_OakFrame", (0.72, 0.61, 0.45, 1.0), roughness=0.48)

    # New Stage-3 photo textures!
    mat_tv_screen = make_tex_mat("Mat_TVScreen", "tv_screen_hisense.jpg", roughness=0.14, self_emit=0.52)
    mat_tv_door = make_tex_mat("Mat_TVConsoleDoor", "tv_console_door.jpg", roughness=0.65)
    mat_giftbox = make_tex_mat("Mat_CubbyGiftBox", "tv_cubby_giftbox.jpg", roughness=0.60)
    mat_dollars = make_tex_mat("Mat_ShelfDollars", "shelf_dollars.jpg", roughness=0.35)
    mat_floral = make_tex_mat("Mat_ShelfFloral", "shelf_floral.jpg", roughness=0.38)
    mat_clock_face = make_tex_mat("Mat_WallClockFace", "wall_clock_dial.jpg", roughness=0.30)
    mat_hcab_door = make_tex_mat("Mat_HCabDoor", "hcab_door.jpg", roughness=0.65)
    mat_icons = make_tex_mat("Mat_HCabIcons", "hcab_icons.jpg", roughness=0.45)

    # Accent solids
    mat_tv_black = make_solid_mat("Mat_TVBlack", (0.045, 0.048, 0.055, 1.0), roughness=0.30, metallic=0.12)
    mat_niche_black = make_solid_mat("Mat_NicheBlack", (0.07, 0.07, 0.075, 1.0), roughness=0.78)
    mat_clock_rim = make_solid_mat("Mat_ClockRim", (0.88, 0.88, 0.87, 1.0), roughness=0.32)
    mat_pyramid_green = make_solid_mat("Mat_PyramidGreen", (0.24, 0.38, 0.25, 1.0), roughness=0.35)
    mat_red_mug = make_solid_mat("Mat_RedMug", (0.68, 0.11, 0.12, 1.0), roughness=0.28)
    mat_gold_fig = make_solid_mat("Mat_GoldFigurine", (0.76, 0.65, 0.44, 1.0), roughness=0.45)
    mat_candle_grey = make_solid_mat("Mat_CandleGrey", (0.28, 0.30, 0.32, 1.0), roughness=0.65)
    mat_blue_box = make_solid_mat("Mat_HAARBlue", (0.12, 0.24, 0.56, 1.0), roughness=0.45)
    mat_white_dev = make_solid_mat("Mat_WhiteDevice", (0.89, 0.90, 0.91, 1.0), roughness=0.38)
    mat_paper = make_solid_mat("Mat_Paper", (0.91, 0.90, 0.85, 1.0), roughness=0.85)
    mat_yellow_sheet = make_solid_mat("Mat_YellowSheet", (0.88, 0.84, 0.54, 1.0), roughness=0.82)
    mat_orange_box = make_solid_mat("Mat_OrangeBox", (0.86, 0.36, 0.08, 1.0), roughness=0.58)
    mat_iron_blue = make_solid_mat("Mat_IronBlue", (0.14, 0.34, 0.62, 1.0), roughness=0.28)
    mat_gold_trim = make_solid_mat("Mat_GoldTrim", (0.72, 0.58, 0.26, 1.0), roughness=0.38, metallic=0.25)

    # =========================================================================
    # OBJECT #5: RUSTIC OAK TV CONSOLE (X: [-1.18, +0.34], Y: [0.00, 0.44], Z: [-1.42, -0.96])
    # =========================================================================
    tx0, tx1 = -1.18, 0.34   # 1.52 m wide (exact match to 65" TV!)
    tz0, tz1 = -1.42, -0.96  # 0.46 m deep
    leg_h = 0.075
    ty_bot = leg_h
    ty_top = 0.440
    tb = 0.018

    # 4 Brushed Silver Cylindrical Legs
    for li, (lx, lz) in enumerate([
        (tx0 + 0.055, tz0 + 0.055),
        (tx1 - 0.055, tz0 + 0.055),
        (tx0 + 0.055, tz1 - 0.055),
        (tx1 - 0.055, tz1 - 0.055),
    ]):
        create_cylinder(f"TVCon_Leg_{li}", (lx, leg_h * 0.5, lz), 0.015, leg_h, mat_silver, segs=18)

    # Structural Carcass: top, bottom, left/right sides, back panel, 2 internal dividers!
    create_box("TVCon_Bottom", [tx0, ty_bot, tz0], [tx1, ty_bot + tb, tz1], mat_wood, bevel_w=0.002)
    create_box("TVCon_Top", [tx0, ty_top - tb, tz0], [tx1, ty_top, tz1], mat_wood, bevel_w=0.002)
    create_box("TVCon_Side_L", [tx0, ty_bot + tb, tz0], [tx0 + tb, ty_top - tb, tz1], mat_wood, bevel_w=0.002)
    create_box("TVCon_Side_R", [tx1 - tb, ty_bot + tb, tz0], [tx1, ty_top - tb, tz1], mat_wood, bevel_w=0.002)
    create_box("TVCon_Back", [tx0 + tb, ty_bot + tb, tz0], [tx1 - tb, ty_top - tb, tz0 + 0.014], mat_niche_black)

    # Two vertical internal partition walls matching #090/#101:
    #   Left door bay:      X in [-1.162, -0.43]
    #   Narrow center bay:  X in [-0.412, -0.21] (holds green/gold gift bag!)
    #   Right wide cubby:   X in [-0.192, +0.322] (holds blood-pressure monitor & electronics boxes!)
    div1_x, div2_x = -0.43, -0.21
    create_box("TVCon_Div1", [div1_x, ty_bot + tb, tz0 + 0.014], [div1_x + tb, ty_top - tb, tz1 - 0.004], mat_wood, bevel_w=0.002)
    create_box("TVCon_Div2", [div2_x, ty_bot + tb, tz0 + 0.014], [div2_x + tb, ty_top - tb, tz1 - 0.004], mat_wood, bevel_w=0.002)

    # Left Closed Cabinet Door + 3D Horizontal Handle (using clean cabinet wood -> ZERO double-handle!)
    ldx0, ldx1 = tx0 + tb + 0.003, div1_x - 0.003
    ldy0, ldy1 = ty_bot + tb + 0.003, ty_top - tb - 0.003
    create_box("TVCon_DoorBody", [ldx0, ldy0, tz1 - 0.020], [ldx1, ldy1, tz1 + 0.0005], mat_wood, bevel_w=0.002)
    hx_m = (ldx0 + ldx1) * 0.5
    create_box("TVCon_HandleBar", [hx_m - 0.072, ldy1 - 0.062, tz1 + 0.014],
               [hx_m + 0.072, ldy1 - 0.048, tz1 + 0.026], mat_handle, bevel_w=0.002)
    create_box("TVCon_HandlePostL", [hx_m - 0.058, ldy1 - 0.060, tz1], [hx_m - 0.048, ldy1 - 0.050, tz1 + 0.016], mat_handle)
    create_box("TVCon_HandlePostR", [hx_m + 0.048, ldy1 - 0.060, tz1], [hx_m + 0.058, ldy1 - 0.050, tz1 + 0.016], mat_handle)

    # Narrow Center Cubby Prop: Tall Green/Gold Geometric Gift Box (#101)
    iy0 = ty_bot + tb
    gbx0, gbx1 = div1_x + tb + 0.028, div2_x - 0.028
    create_box("TVCon_GiftBoxBody", [gbx0, iy0, -1.24], [gbx1, iy0 + 0.255, -1.03],
               make_solid_mat("Mat_GiftGreen", (0.20, 0.36, 0.22, 1.0), roughness=0.65), bevel_w=0.003)
    create_quad("TVCon_GiftBoxFront", [gbx0, iy0 + 0.255, -1.029], [gbx1 - gbx0, 0, 0], [0, -0.255, 0], mat_giftbox)

    # Right Wide Open Cubby Props (#088/#101): Blood-pressure monitor (тонометр) + stacked electronics boxes!
    create_box("TVCon_Brochure", [-0.14, iy0, -1.28], [0.12, iy0 + 0.008, -1.01], mat_paper)
    create_box("TVCon_Tonometer", [-0.05, iy0 + 0.008, -1.20], [0.07, iy0 + 0.078, -1.07], mat_white_dev, bevel_w=0.008)
    create_box("TVCon_TonoScreen", [-0.035, iy0 + 0.078, -1.175], [0.055, iy0 + 0.082, -1.105],
               make_solid_mat("Mat_LCDScreen", (0.58, 0.64, 0.62, 1.0), roughness=0.25))
    create_box("TVCon_CuffBlue", [-0.14, iy0 + 0.008, -1.26], [-0.06, iy0 + 0.068, -1.15], mat_blue_box, bevel_w=0.006)
    create_box("TVCon_BoxBR6", [0.10, iy0 + 0.008, -1.32], [0.19, iy0 + 0.115, -1.20], mat_white_dev, bevel_w=0.003)
    create_box("TVCon_BoxStack1", [0.195, iy0 + 0.008, -1.30], [0.305, iy0 + 0.058, -1.06], mat_white_dev, bevel_w=0.003)
    create_box("TVCon_BoxStack2", [0.20, iy0 + 0.058, -1.29], [0.30, iy0 + 0.100, -1.08], mat_tv_black, bevel_w=0.003)
    create_box("TVCon_BoxStack3", [0.205, iy0 + 0.100, -1.31], [0.30, iy0 + 0.148, -1.14], mat_tv_black, bevel_w=0.003)

    # Real 3D Items sitting on TOP of the TV Console (Y = ty_top = 0.440, #094-#107)
    create_box("TVCon_TopPapersL", [-1.17, ty_top, -1.36], [-0.92, ty_top + 0.025, -1.04], mat_paper, bevel_w=0.002)
    create_box("TVCon_TopRouterL", [-1.13, ty_top + 0.025, -1.33], [-0.95, ty_top + 0.092, -1.12], mat_tv_black, bevel_w=0.004)
    create_box("TVCon_TopYellowDocs", [-1.16, ty_top + 0.092, -1.34], [-0.93, ty_top + 0.115, -1.08], mat_yellow_sheet, bevel_w=0.002)
    create_box("TVCon_TopHAARBlue", [-0.82, ty_top, -1.08], [-0.67, ty_top + 0.028, -0.98], mat_blue_box, bevel_w=0.003)
    create_box("TVCon_TopSilverBox", [-0.62, ty_top, -1.10], [-0.47, ty_top + 0.022, -1.00], mat_silver, bevel_w=0.003)
    create_box("TVCon_TopManualR", [-0.04, ty_top, -1.18], [0.16, ty_top + 0.015, -0.99], mat_paper, bevel_w=0.002)
    create_box("TVCon_TopSmallBlueR", [0.16, ty_top, -1.06], [0.28, ty_top + 0.022, -0.99], mat_blue_box, bevel_w=0.002)
    # Upright Digital White Weather Clock / Hygrometer on right top (#103/#104)
    create_box("TVCon_TopClockBody", [0.18, ty_top, -1.21], [0.265, ty_top + 0.088, -1.18], mat_white_dev, bevel_w=0.005)
    create_box("TVCon_TopClockLCD", [0.19, ty_top + 0.014, -1.18], [0.255, ty_top + 0.076, -1.176],
               make_solid_mat("Mat_HygroLCD", (0.52, 0.56, 0.54, 1.0), roughness=0.22))

    # Floor Items Left of TV Console (#092/#096/#097): Orange/Black Box + Standing Blue/White Steam Iron!
    create_box("Floor_OrangeBox", [-1.60, 0.0, -1.39], [-1.31, 0.135, -1.21], mat_orange_box, bevel_w=0.005)
    create_box("Floor_OrangeBoxFront", [-1.59, 0.015, -1.21], [-1.32, 0.120, -1.205], mat_tv_black, bevel_w=0.002)
    # Standing Steam Iron (upright on its heel at X=-1.36, Z=-1.10)
    create_box("Floor_IronBase", [-1.42, 0.0, -1.15], [-1.30, 0.025, -1.04], mat_white_dev, bevel_w=0.006)
    create_box("Floor_IronBody", [-1.41, 0.025, -1.14], [-1.31, 0.21, -1.06], mat_iron_blue, bevel_w=0.014)
    create_box("Floor_IronNose", [-1.39, 0.20, -1.13], [-1.33, 0.275, -1.07], mat_white_dev, bevel_w=0.012)
    create_box("Floor_IronSoleplate", [-1.405, 0.015, -1.152], [-1.315, 0.265, -1.138], mat_silver, bevel_w=0.004)
    create_box("Floor_IronHandle", [-1.39, 0.06, -1.06], [-1.33, 0.21, -1.025], mat_white_dev, bevel_w=0.008)

    # =========================================================================
    # OBJECT #4: 65" HISENSE SMART TV — TURNED ON! (#109, #110, #113)
    # =========================================================================
    # Exact 65" 16:9 screen: 1.44m wide x 0.81m tall, centered directly over TV console!
    tvx0, tvx1 = -1.14, 0.31   # 1.45 m wide
    tvy0, tvy1 = 0.545, 1.365  # 0.82 m tall (10.5 cm clearance above console top)
    tvz = -1.175               # TV screen plane
    bezel = 0.012

    # Sleek Center Pedestal Foot + Vertical Neck Column standing on console top (#104/#105)
    create_box("TV_StandFoot", [-0.57, ty_top, -1.25], [-0.19, ty_top + 0.016, -1.04], mat_tv_black, bevel_w=0.005)
    create_box("TV_StandNeck", [-0.45, ty_top + 0.016, -1.24], [-0.31, tvy0 + 0.14, -1.19], mat_tv_black, bevel_w=0.004)

    # Ultra-slim TV Panel Chassis + Stepped Rear Electronics Housing
    create_box("TV_Chassis", [tvx0, tvy0, tvz - 0.022], [tvx1, tvy1, tvz], mat_tv_black, bevel_w=0.003)
    create_box("TV_RearBump", [tvx0 + 0.14, tvy0 + 0.04, tvz - 0.056], [tvx1 - 0.14, tvy1 - 0.16, tvz - 0.020],
               mat_tv_black, bevel_w=0.006)
    # Crisp Glowing 65" Smart TV Display Quad (#109) strictly inside slim bezel!
    create_quad("TV_DisplayScreen", [tvx0 + bezel, tvy1 - bezel, tvz + 0.0012],
                [(tvx1 - tvx0) - 2 * bezel, 0, 0], [0, -((tvy1 - tvy0) - 2 * bezel), 0], mat_tv_screen)

    # =========================================================================
    # OBJECT #6: FLOATING L-SHELF ABOVE TV + DOLLARS + CLOCK + FLORAL PAINTING (#003-#011)
    # =========================================================================
    sx0, sx1 = -0.94, 0.16    # 1.10 m wide centered above TV!
    sy_shelf = 1.585          # horizontal shelf bottom
    sh_t = 0.026              # 2.6 cm thick rustic oak plank
    sz1 = Z0 + 0.155          # 15.5 cm shelf depth from North wall

    # Horizontal shelf plank + vertical wooden back-lip rising against North wall (#003/#005/#011!)
    create_box("TVShelf_Plank", [sx0, sy_shelf, Z0], [sx1, sy_shelf + sh_t, sz1], mat_wood, bevel_w=0.002)
    create_box("TVShelf_BackLip", [sx0, sy_shelf + sh_t, Z0], [sx1, sy_shelf + sh_t + 0.072, Z0 + 0.018], mat_wood, bevel_w=0.002)
    sy_top = sy_shelf + sh_t  # 1.611 m

    # Left on shelf: Framed Dollar Bills ($100/$10/$1) in light-oak 3D frame (#003)
    dfx0, dfx1 = -0.87, -0.60   # 27 cm wide
    dfy0, dfy1 = sy_top, sy_top + 0.365  # 36.5 cm tall
    dfz = Z0 + 0.022
    dfw, dfd = 0.018, 0.018
    create_box("Shelf_DolFrame_T", [dfx0, dfy1 - dfw, dfz], [dfx1, dfy1, dfz + dfd], mat_oak_frame, bevel_w=0.002)
    create_box("Shelf_DolFrame_B", [dfx0, dfy0, dfz], [dfx1, dfy0 + dfw, dfz + dfd], mat_oak_frame, bevel_w=0.002)
    create_box("Shelf_DolFrame_L", [dfx0, dfy0 + dfw, dfz], [dfx0 + dfw, dfy1 - dfw, dfz + dfd], mat_oak_frame, bevel_w=0.002)
    create_box("Shelf_DolFrame_R", [dfx1 - dfw, dfy0 + dfw, dfz], [dfx1, dfy1 - dfw, dfz + dfd], mat_oak_frame, bevel_w=0.002)
    create_quad("Shelf_DolArtwork", [dfx0 + dfw, dfy1 - dfw, dfz + 0.010],
                [(dfx1 - dfx0) - 2 * dfw, 0, 0], [0, -((dfy1 - dfy0) - 2 * dfw), 0], mat_dollars)

    # Green 3D Mineral Pyramid sitting right in front of the Dollar Frame (#003/#005!)
    create_pyramid("Shelf_GreenPyramid", (-0.73, sy_top, Z0 + 0.088), 0.068, 0.072, mat_pyramid_green)

    # Center Shelf Decor (#004/#006/#008): Red mug + Gold cat figurine + Dark candle + Small figurine
    create_cylinder("Shelf_RedMug", (-0.50, sy_top + 0.048, Z0 + 0.082), 0.038, 0.095, mat_red_mug, segs=20)
    create_box("Shelf_CatFigurine", [-0.425, sy_top, Z0 + 0.065], [-0.375, sy_top + 0.085, Z0 + 0.110], mat_gold_fig, bevel_w=0.008)
    create_cylinder("Shelf_GreyCandle", (-0.335, sy_top + 0.042, Z0 + 0.085), 0.028, 0.084, mat_candle_grey, segs=18)
    create_box("Shelf_SmallFigurine", [-0.285, sy_top, Z0 + 0.068], [-0.245, sy_top + 0.078, Z0 + 0.105], mat_silver, bevel_w=0.006)

    # Right on shelf: Square Floral Painting in 3D light-oak frame (#009)
    flx0, flx1 = -0.19, 0.13    # 32 cm wide
    fly0, fly1 = sy_top, sy_top + 0.325  # 32.5 cm tall
    flw, fld = 0.024, 0.020
    create_box("Shelf_FlFrame_T", [flx0, fly1 - flw, dfz], [flx1, fly1, dfz + fld], mat_oak_frame, bevel_w=0.002)
    create_box("Shelf_FlFrame_B", [flx0, fly0, dfz], [flx1, fly0 + flw, dfz + fld], mat_oak_frame, bevel_w=0.002)
    create_box("Shelf_FlFrame_L", [flx0, fly0 + flw, dfz], [flx0 + flw, fly1 - flw, dfz + fld], mat_oak_frame, bevel_w=0.002)
    create_box("Shelf_FlFrame_R", [flx1 - flw, fly0 + flw, dfz], [flx1, fly1 - flw, dfz + fld], mat_oak_frame, bevel_w=0.002)
    create_quad("Shelf_FlArtwork", [flx0 + flw, fly1 - flw, dfz + 0.011],
                [(flx1 - flx0) - 2 * flw, 0, 0], [0, -((fly1 - fly0) - 2 * flw), 0], mat_floral)

    # Round 3D White Marble Wall Clock centered on North wall above shelf (#007/#109!)
    create_wall_disc("Wall_MarbleClock", (-0.38, 2.02, Z0 + 0.002), 0.165, 0.022, mat_clock_face, mat_clock_rim, segs=48)

    # =========================================================================
    # OBJECT #7: HANGING RUSTIC WALL CABINET LEFT OF TV (#114-#120)
    # =========================================================================
    hx0, hx1 = -2.14, -1.52   # 62 cm wide (right over NW white wall panel seam just like #117!)
    hy0, hy1 = 1.32, 2.04     # 72 cm tall (upper door 46 cm, lower open niche 26 cm!)
    hz0, hz1 = Z0, Z0 + 0.28  # 28 cm deep
    hy_mid = 1.565            # shelf dividing lower open niche & upper door

    create_box("HCab_Side_L", [hx0, hy0, hz0], [hx0 + tb, hy1, hz1], mat_wood, bevel_w=0.002)
    create_box("HCab_Side_R", [hx1 - tb, hy0, hz0], [hx1, hy1, hz1], mat_wood, bevel_w=0.002)
    create_box("HCab_Bottom", [hx0 + tb, hy0, hz0], [hx1 - tb, hy0 + tb, hz1], mat_wood, bevel_w=0.002)
    create_box("HCab_MidShelf", [hx0 + tb, hy_mid, hz0], [hx1 - tb, hy_mid + tb, hz1 - 0.004], mat_wood, bevel_w=0.002)
    create_box("HCab_Top", [hx0 + tb, hy1 - tb, hz0], [hx1 - tb, hy1, hz1], mat_wood, bevel_w=0.002)
    # Matte black back panel inside open niche (#114/#116!)
    create_box("HCab_Back", [hx0 + tb, hy0 + tb, hz0], [hx1 - tb, hy1 - tb, hz0 + 0.014], mat_niche_black)

    # Upper Flush Cabinet Door + Bottom Dark Bar Handle (#117)
    hdx0, hdx1 = hx0 + tb + 0.003, hx1 - tb - 0.003
    hdy0, hdy1 = hy_mid + tb + 0.002, hy1 - tb - 0.003
    create_box("HCab_DoorBody", [hdx0, hdy0, hz1 - 0.020], [hdx1, hdy1, hz1 - 0.001], mat_wood, bevel_w=0.002)
    create_quad("HCab_DoorFront", [hdx0, hdy1, hz1 + 0.0005], [hdx1 - hdx0, 0, 0], [0, -(hdy1 - hdy0), 0], mat_hcab_door)
    hhx = (hdx0 + hdx1) * 0.5
    create_box("HCab_HandleBar", [hhx - 0.068, hdy0 + 0.028, hz1 + 0.014],
               [hhx + 0.068, hdy0 + 0.042, hz1 + 0.026], mat_handle, bevel_w=0.002)
    create_box("HCab_HandlePostL", [hhx - 0.056, hdy0 + 0.030, hz1], [hhx - 0.046, hdy0 + 0.040, hz1 + 0.016], mat_handle)
    create_box("HCab_HandlePostR", [hhx + 0.046, hdy0 + 0.030, hz1], [hhx + 0.056, hdy0 + 0.040, hz1 + 0.016], mat_handle)

    # Lower Open Niche Props (#114-#116): 4 Standing Gold-Trimmed Icons + Coaster + 2 Small Bottles on right!
    hny = hy0 + tb
    # Real crisp icon gallery strip standing slightly proud of the black back wall!
    create_box("HCab_IconsBack", [hx0 + 0.04, hny, hz0 + 0.030], [hx0 + 0.36, hny + 0.088, hz0 + 0.040], mat_gold_trim, bevel_w=0.002)
    create_quad("HCab_IconsFront", [hx0 + 0.042, hny + 0.086, hz0 + 0.041], [0.316, 0, 0], [0, -0.084, 0], mat_icons)
    create_box("HCab_Coaster", [hx0 + 0.05, hny, hz1 - 0.11], [hx0 + 0.14, hny + 0.007, hz1 - 0.03], mat_tv_black)
    create_cylinder("HCab_SprayBottle", (hx1 - 0.095, hny + 0.068, hz0 + 0.095), 0.018, 0.136, mat_white_dev, segs=14)
    create_cylinder("HCab_SmallBottle", (hx1 - 0.052, hny + 0.036, hz1 - 0.075), 0.011, 0.072,
                    make_solid_mat("Mat_BeigeBottle", (0.86, 0.78, 0.72, 1.0), roughness=0.30), segs=12)

    # Append exact 3D colliders for all Stage-3 TV wall objects!
    collider_boxes.extend([
        {"name": "tv_console",        "min": [tx0, 0.0, tz0],       "max": [tx1, ty_top, tz1]},
        {"name": "tv_65_screen",      "min": [tvx0, tvy0, tvz - 0.06], "max": [tvx1, tvy1, tvz + 0.02]},
        {"name": "tv_floating_shelf", "min": [sx0, sy_shelf, Z0],   "max": [sx1, sy_top + 0.36, sz1]},
        {"name": "hanging_cabinet",   "min": [hx0, hy0, hz0],       "max": [hx1, hy1, hz1]},
        {"name": "floor_iron_box",    "min": [-1.60, 0.0, -1.39],   "max": [-1.30, 0.28, -1.04]},
    ])


def build_stage4_coffee_table_audio(collider_boxes):
    """
    Stage 4: Center Living Zone (#154-#182 + #028-#033):
      - Object #8: Dark-Walnut Coffee Table (solid tan back facing North, open front shelf facing South
                   with silver thermos, calculator, mouse & mini trash bin; side AC remote holder;
                   real 3D white sketchpad + pencil, black TV remote, paper pad & black notebook on top!)
      - Object #9: SVEN 2.1 Speaker System (Subwoofer + Right Satellite on East side, Left Satellite on West)
                   + White Power Strip w/ Glowing Red Switch + Captain America Blue Mat
      - Object #10: Green Glass Mineral Water Bottle 'Рычал-Су' (#028-#033)
    """
    mat_walnut = make_tex_mat("Mat_WalnutTable", "table_wood.jpg", roughness=0.52, repeat=(1.2, 1.0))
    mat_sven_sub = make_tex_mat("Mat_SvenSubFront", "sven_sub_front.jpg", roughness=0.45)
    mat_sven_sat = make_tex_mat("Mat_SvenSatFront", "sven_sat_front.jpg", roughness=0.55)
    mat_cap_mat = make_tex_mat("Mat_CapAmerica", "captain_america_mat.jpg", roughness=0.92)
    mat_rychal_lbl = make_tex_mat("Mat_RychalLabel", "rychalsu_label.jpg", roughness=0.35)

    mat_mdf_back = make_solid_mat("Mat_MDFTanBack", (0.56, 0.42, 0.28, 1.0), roughness=0.78)
    mat_spk_black = make_solid_mat("Mat_SpeakerBlack", (0.06, 0.062, 0.068, 1.0), roughness=0.48)
    mat_white = make_solid_mat("Mat_PureWhite", (0.91, 0.91, 0.90, 1.0), roughness=0.38)
    mat_paper = bpy.data.materials.get("Mat_Paper") or make_solid_mat("Mat_Paper", (0.91, 0.90, 0.85, 1.0), roughness=0.85)
    mat_silver = bpy.data.materials.get("Mat_SilverLeg") or make_solid_mat("Mat_SilverLeg", (0.76, 0.78, 0.80, 1.0), roughness=0.32, metallic=0.22)
    mat_notebook = make_solid_mat("Mat_AllianzBlack", (0.07, 0.08, 0.10, 1.0), roughness=0.45)
    mat_pencil = make_solid_mat("Mat_PencilYellow", (0.88, 0.72, 0.15, 1.0), roughness=0.45)
    mat_red_glow = make_solid_mat("Mat_RedSwitchGlow", (1.0, 0.18, 0.08, 1.0), roughness=0.25,
                                  emission=(1.0, 0.22, 0.08), emission_strength=1.8)
    mat_bin_clear = make_solid_mat("Mat_MiniBin", (0.78, 0.80, 0.82, 1.0), roughness=0.32)
    mat_olive = make_solid_mat("Mat_OlivePouch", (0.34, 0.38, 0.22, 1.0), roughness=0.78)
    mat_bottle_glass = make_solid_mat("Mat_EmeraldGlass", (0.06, 0.34, 0.12, 1.0), roughness=0.10, metallic=0.05)

    # =========================================================================
    # OBJECT #8: DARK-WALNUT COFFEE TABLE (X: [0.56, 1.62], Z: [-0.14, 0.44], Y: [0.00, 0.50])
    # =========================================================================
    cx0, cx1 = 0.56, 1.62   # 1.06 m wide
    cz0, cz1 = -0.14, 0.44  # 0.58 m deep (North solid back at cz0, South open shelf at cz1!)
    cy_top = 0.50
    tb = 0.020
    sh_y = 0.155            # open shelf height

    # Solid Left (West) & Right (East) Walnut Side Panels
    create_box("CTab_Side_W", [cx0 + 0.02, 0.0, cz0 + 0.02], [cx0 + 0.02 + tb, cy_top - tb, cz1 - 0.02], mat_walnut, bevel_w=0.002)
    create_box("CTab_Side_E", [cx1 - 0.02 - tb, 0.0, cz0 + 0.02], [cx1 - 0.02, cy_top - tb, cz1 - 0.02], mat_walnut, bevel_w=0.002)
    # Solid Light-Tan MDF Back Panel facing North (TV/Door side, #156!)
    create_box("CTab_Back_N", [cx0 + 0.04, 0.03, cz0 + 0.02], [cx1 - 0.04, cy_top - tb, cz0 + 0.034], mat_mdf_back)
    # Open Lower Horizontal Shelf (facing South toward Sofa, #178-#181!)
    create_box("CTab_Shelf", [cx0 + 0.04, sh_y, cz0 + 0.034], [cx1 - 0.04, sh_y + tb, cz1 - 0.035], mat_walnut, bevel_w=0.002)
    # Overhanging Dark-Walnut Tabletop
    create_box("CTab_Top", [cx0, cy_top - tb, cz0], [cx1, cy_top, cz1], mat_walnut, bevel_w=0.004)

    # White AC Remote Holder + White AC Remote mounted on East Side Panel (#159/#170/#182!)
    create_box("CTab_AC_Holder", [cx1 - 0.02, 0.30, 0.25], [cx1 + 0.014, 0.43, 0.34], mat_white, bevel_w=0.004)
    create_box("CTab_AC_Remote", [cx1 - 0.012, 0.35, 0.268], [cx1 + 0.008, 0.485, 0.322], mat_white, bevel_w=0.003)

    # --- Real 3D Items on Coffee Tabletop (Y = 0.50, #155/#158!) ---
    # West end: Black Hisense TV Remote + White A4 Lined Sketchpad + Yellow Pencil!
    create_box("CTab_TVRemote", [0.60, cy_top, 0.04], [0.648, cy_top + 0.018, 0.28], mat_spk_black, bevel_w=0.004)
    create_box("CTab_NotepadW", [0.67, cy_top, -0.02], [0.92, cy_top + 0.006, 0.30], mat_paper)
    create_box("CTab_Pencil", [0.71, cy_top + 0.006, 0.06], [0.87, cy_top + 0.013, 0.068], mat_pencil, bevel_w=0.002)
    # East end: White Paper Stack + Black Leather Notebook ('Allianz' diary, #157/#158!)
    create_box("CTab_PaperStackE", [1.26, cy_top, -0.04], [1.56, cy_top + 0.010, 0.26], mat_paper)
    create_box("CTab_BlackNotebook", [1.31, cy_top + 0.010, -0.01], [1.50, cy_top + 0.032, 0.23], mat_notebook, bevel_w=0.003)

    # --- Real 3D Items inside Open South Shelf (Y = sh_y + tb = 0.175, #178-#181!) ---
    sy_in = sh_y + tb
    # West side: Upright Brushed Silver Steel Thermos + Black Calculator + Small Glass
    create_cylinder("CTab_ThermosBody", (0.69, sy_in + 0.105, 0.04), 0.036, 0.21, mat_silver, segs=18)
    create_cylinder("CTab_ThermosCap", (0.69, sy_in + 0.222, 0.04), 0.026, 0.028, mat_spk_black, segs=16)
    create_box("CTab_Calculator", [0.74, sy_in, 0.18], [0.86, sy_in + 0.020, 0.34], mat_spk_black, bevel_w=0.003)
    # Center: External drive / wireless mouse + Olive pouch
    create_box("CTab_ExtDrive", [0.96, sy_in, 0.06], [1.09, sy_in + 0.026, 0.19], mat_spk_black, bevel_w=0.004)
    create_box("CTab_OlivePouch", [1.14, sy_in, 0.08], [1.26, sy_in + 0.038, 0.19], mat_olive, bevel_w=0.008)
    # East side: Translucent Mini Trash Bin w/ plastic liner (#181)
    create_box("CTab_MiniBin", [1.36, sy_in, 0.15], [1.51, sy_in + 0.125, 0.33], mat_bin_clear, bevel_w=0.008)

    # =========================================================================
    # OBJECT #9: SVEN 2.1 SPEAKERS + POWER STRIP + CAPTAIN AMERICA MAT
    # =========================================================================
    # Left SVEN Satellite on marbled rug right beside West coffee table panel (#154/#156)
    lsx0, lsx1, lsz0, lsz1, lsh = 0.41, 0.52, -0.04, 0.09, 0.205
    create_box("Sven_SatL_Body", [lsx0, 0.007, lsz0], [lsx1, lsh, lsz1], mat_spk_black, bevel_w=0.004)
    create_quad("Sven_SatL_Front", [lsx0 + 0.004, lsh - 0.004, lsz1 + 0.001],
                [(lsx1 - lsx0) - 0.008, 0, 0], [0, -(lsh - 0.015), 0], mat_sven_sat)

    # SVEN Subwoofer + White Sheet + Right Satellite on East side of coffee table (#163-#169/#182)
    sbx0, sbx1, sbz0, sbz1, sbh = 1.72, 1.91, -0.14, 0.12, 0.305
    create_box("Sven_Sub_Body", [sbx0, 0.0, sbz0], [sbx1, sbh, sbz1], mat_spk_black, bevel_w=0.005)
    create_quad("Sven_Sub_Front", [sbx0 + 0.006, sbh - 0.006, sbz1 + 0.001],
                [(sbx1 - sbx0) - 0.012, 0, 0], [0, -(sbh - 0.012), 0], mat_sven_sub)
    # White paper sheet resting on subwoofer top + metal cap + Right SVEN Satellite (#167/#169)
    create_box("Sven_Sub_Paper", [sbx0 - 0.04, sbh, sbz0 - 0.02], [sbx1 + 0.04, sbh + 0.003, sbz1 + 0.04], mat_paper)
    create_cylinder("Sven_Sub_KnobCap", (sbx0 + 0.03, sbh + 0.022, sbz1 - 0.02), 0.024, 0.040, mat_silver, segs=16)
    rsx0, rsx1, rsz0, rsz1, rsh = sbx0 + 0.045, sbx1 - 0.030, sbz0 + 0.04, sbz0 + 0.17, 0.205
    create_box("Sven_SatR_Body", [rsx0, sbh + 0.003, rsz0], [rsx1, sbh + 0.003 + rsh, rsz1], mat_spk_black, bevel_w=0.004)
    create_quad("Sven_SatR_Front", [rsx0 + 0.004, sbh + rsh - 0.002, rsz1 + 0.001],
                [(rsx1 - rsx0) - 0.008, 0, 0], [0, -(rsh - 0.010), 0], mat_sven_sat)

    # White Power Strip on laminate floor next to East coffee table corner w/ glowing red switch (#171-#174)
    create_box("Floor_PowerStrip", [1.67, 0.0, 0.20], [1.74, 0.034, 0.48], mat_white, bevel_w=0.005)
    create_box("Floor_PowerSwitch", [1.692, 0.034, 0.425], [1.718, 0.041, 0.460], mat_red_glow, bevel_w=0.002)
    create_box("Floor_PowerAdapter", [1.678, 0.034, 0.34], [1.732, 0.078, 0.39], mat_white, bevel_w=0.005)

    # Captain America Blue Towel draped OVER the Marbled Rug (Y=0.0075) & tucking slightly under the Sofa (#175-#177!)
    tw_x0, tw_x1 = 0.68, 1.48
    tw_z0, tw_z1 = 0.30, 0.81   # Front edge under coffee table, South edge tucked slightly under sofa (sz0=0.74, Y_bot=0.06)!
    tw_mesh = bpy.data.meshes.new("Floor_CapTowel")
    tw_obj = bpy.data.objects.new("Floor_CapTowel", tw_mesh)
    bpy.context.collection.objects.link(tw_obj)
    bm_tw = bmesh.new()
    nx_tw, nz_tw = 18, 14
    tw_grid = []
    for iz in range(nz_tw + 1):
        vz = iz / nz_tw
        zw = tw_z0 + vz * (tw_z1 - tw_z0)
        row = []
        for ix in range(nx_tw + 1):
            ux = ix / nx_tw
            xw = tw_x0 + ux * (tw_x1 - tw_x0)
            # Smoothly drape OVER the marbled rug (X <= 1.18, Z <= 0.58, top Y = 0.0075) and down onto laminate floor!
            rx_fade = 1.0 / (1.0 + math.exp((xw - 1.185) / 0.015))
            rz_fade = 1.0 / (1.0 + math.exp((zw - 0.585) / 0.015))
            on_rug = rx_fade * rz_fade
            base_y = 0.0038 + on_rug * 0.0072  # 11.0 mm safely ABOVE rug (7.5 mm), 3.8 mm on laminate!
            # Subtle natural towel wrinkle fold (matching #175 diagonal crease!)
            wrinkle = 0.0028 * math.sin(ux * 10.0 + vz * 8.0) * math.sin(ux * math.pi) * math.sin(vz * math.pi)
            row.append(bm_tw.verts.new(w2b(xw, base_y + wrinkle, zw)))
        tw_grid.append(row)
    uv_tw = bm_tw.loops.layers.uv.new("UVMap")
    for iz in range(nz_tw):
        for ix in range(nx_tw):
            f = bm_tw.faces.new((tw_grid[iz][ix], tw_grid[iz + 1][ix], tw_grid[iz + 1][ix + 1], tw_grid[iz][ix + 1]))
            f.smooth = True
            u0, u1 = 1.0 - ix / nx_tw, 1.0 - (ix + 1) / nx_tw
            v0, v1 = iz / nz_tw, (iz + 1) / nz_tw
            for loop, uv in zip(f.loops, [(u0, v0), (u0, v1), (u1, v1), (u1, v0)]):
                loop[uv_tw].uv = uv
    bmesh.ops.solidify(bm_tw, geom=bm_tw.faces[:], thickness=0.003)
    bmesh.ops.recalc_face_normals(bm_tw, faces=bm_tw.faces[:])
    bm_tw.to_mesh(tw_mesh)
    bm_tw.free()
    tw_obj.data.materials.append(mat_cap_mat)

    # =========================================================================
    # OBJECT #10: GREEN GLASS MINERAL WATER BOTTLE 'РЫЧАЛ-СУ' (#028-#033)
    # =========================================================================
    bx_bot, bz_bot = 2.04, 0.48
    bottle_profile = [
        (0.031, 0.000), (0.035, 0.012), (0.036, 0.115), (0.033, 0.145),
        (0.022, 0.195), (0.015, 0.245), (0.014, 0.268),
    ]
    create_lathe_y("Bottle_RychalSu_Glass", (bx_bot, bz_bot), bottle_profile, mat_bottle_glass, segs=22)
    create_cylinder("Bottle_RychalSu_Cap", (bx_bot, 0.276, bz_bot), 0.0155, 0.018, mat_silver, segs=18)
    # Crisp curved wrap-around 'РЫЧАЛ-СУ' waist label (slightly proud of bottle radius!)
    lbl_profile = [(0.0368, 0.032), (0.0368, 0.102)]
    create_lathe_y("Bottle_RychalSu_Label", (bx_bot, bz_bot), lbl_profile, mat_rychal_lbl, segs=22, uv_y_range=(0.032, 0.102))

    # Append Stage-4 3D colliders!
    collider_boxes.extend([
        {"name": "coffee_table",   "min": [cx0, 0.0, cz0],       "max": [cx1, cy_top, cz1]},
        {"name": "sven_subwoofer", "min": [sbx0, 0.0, sbz0],     "max": [sbx1, sbh + rsh, sbz1]},
        {"name": "sven_sat_left",  "min": [lsx0, 0.0, lsz0],     "max": [lsx1, lsh, lsz1]},
    ])


def build_stage5_sofa_humidifier_chair(collider_boxes):
    """
    Stage 5: South & Southeast Seating Zone (#034-#043, #055-#066, #071-#087):
      - Object #11: Sofa w/ sculpted curved floral armrests, beige woven throw, ergonomic black lumbar pillow,
                    white pillow + folded blue grid plaid, colorful tissue box & black book on backrest
      - Object #12: White/Blue Oval Air Humidifier on Narrow 2-Tier Light-Wood Stand + Flashlight Box + Damask Pillow
      - Object #13: Black Leatherette Chair w/ 4 Slim Legs, Printed Black T-Shirt ('GREAT FORCEFUL...') & White Bag
    """
    mat_floral = make_tex_mat("Mat_SofaFloral", "sofa_floral.jpg", roughness=0.88, repeat=(1.6, 1.6))
    mat_beige = make_tex_mat("Mat_SofaBeigeThrow", "sofa_beige_throw.jpg", roughness=0.92, repeat=(3.0, 2.2))
    mat_tissue = make_tex_mat("Mat_TissueBox", "sofa_tissue_box.jpg", roughness=0.60)
    mat_book = make_tex_mat("Mat_SofaBook", "sofa_book_cover.jpg", roughness=0.45)
    mat_bplaid = make_tex_mat("Mat_BluePlaid", "sofa_blue_plaid.jpg", roughness=0.90)
    mat_cpillow = make_tex_mat("Mat_CornerPillow", "corner_pillow.jpg", roughness=0.88)
    mat_fbox = make_tex_mat("Mat_FlashlightBox", "flashlight_box.jpg", roughness=0.52)
    mat_tshirt = make_tex_mat("Mat_ChairTShirt", "chair_tshirt.jpg", roughness=0.86)

    mat_lumbar = make_solid_mat("Mat_BlackLumbar", (0.075, 0.078, 0.085, 1.0), roughness=0.78)
    mat_white_pil = make_solid_mat("Mat_WhitePillow", (0.90, 0.90, 0.89, 1.0), roughness=0.90)
    mat_hum_white = make_solid_mat("Mat_HumidWhite", (0.93, 0.94, 0.95, 1.0), roughness=0.22)
    mat_hum_blue = make_solid_mat("Mat_HumidBlue", (0.14, 0.24, 0.68, 1.0), roughness=0.30)
    mat_stand_wood = make_solid_mat("Mat_LightBirchStand", (0.78, 0.72, 0.60, 1.0), roughness=0.62)
    mat_chair_leather = make_solid_mat("Mat_ChairLeather", (0.08, 0.082, 0.09, 1.0), roughness=0.38)
    mat_chair_metal = make_solid_mat("Mat_ChairMetal", (0.10, 0.105, 0.115, 1.0), roughness=0.42, metallic=0.25)
    mat_tshirt_blk = make_solid_mat("Mat_TShirtBlack", (0.07, 0.072, 0.078, 1.0), roughness=0.88)
    mat_paper_bag = make_solid_mat("Mat_PaperBag", (0.90, 0.89, 0.86, 1.0), roughness=0.75)
    mat_dark_wood = make_solid_mat("Mat_SofaFeet", (0.22, 0.15, 0.10, 1.0), roughness=0.60)
    mat_orange_box = bpy.data.materials.get("Mat_OrangeBox") or make_solid_mat("Mat_OrangeBox", (0.86, 0.36, 0.08, 1.0), roughness=0.58)

    # =========================================================================
    # OBJECT #11: SOFA WITH CURVED FLORAL ARMRESTS & BEIGE THROW (X: [0.22, 2.26], Z: [0.74, 1.62])
    # =========================================================================
    sx0, sx1 = 0.22, 2.26   # 2.04 m wide
    sz0, sz1 = 0.74, 1.62   # 0.88 m deep
    arm_w = 0.19            # sculpted curved armrests on left & right!
    ix0, ix1 = sx0 + arm_w, sx1 - arm_w  # 1.66 m inner seating width

    # 4 Short Dark Wooden Feet
    for fi, (fx, fz) in enumerate([
        (sx0 + 0.08, sz0 + 0.08), (sx1 - 0.08, sz0 + 0.08),
        (sx0 + 0.08, sz1 - 0.08), (sx1 - 0.08, sz1 - 0.08),
    ]):
        create_cylinder(f"Sofa_Foot_{fi}", (fx, 0.03, fz), 0.025, 0.06, mat_dark_wood, segs=12)

    # Two Sculpted Curved Floral Tapestry Armrests (#074/#063!)
    create_curved_armrest("Sofa_Arm_W", sx0, ix0, sz0 + 0.02, sz1, 0.06, 0.56, 0.78, mat_floral)
    create_curved_armrest("Sofa_Arm_E", ix1, sx1, sz0 + 0.02, sz1, 0.06, 0.56, 0.78, mat_floral)

    # Lower Floral Front Apron & Frame Base (soft plush rounding!)
    create_plush_cushion("Sofa_BaseApron", [ix0 - 0.01, 0.06, sz0 + 0.03], [ix1 + 0.01, 0.25, sz1], mat_floral, crown=0.010, wrinkle_amp=0.003, cuts=8)
    # ONE Continuous Seamless Beige Woven Throw across the ENTIRE Sofa Seat & Backrest (#071 — ZERO middle split!)
    create_plush_cushion("Sofa_Seat", [ix0 - 0.008, 0.24, sz0 - 0.01], [ix1 + 0.008, 0.440, sz1 - 0.22], mat_beige, crown=0.020, wrinkle_amp=0.006, cuts=10)
    create_plush_cushion("Sofa_Back", [ix0 - 0.008, 0.38, sz1 - 0.28], [ix1 + 0.008, 0.920, sz1], mat_beige, crown=0.022, wrinkle_amp=0.006, cuts=10)

    # --- Real Sculpted 3D Props on Sofa (#055-#057, #071-#087!) ---
    # 1. 1:1 Sculpted Ergonomic Black Memory-Foam Lumbar Cushion (flat broad lower base ON seat Y=0.436, back wall FLUSH in front of backrest Z=1.314!)
    create_ergonomic_lumbar("Sofa_LumbarErgonomic", (0.68, 0.436, 1.314), mat_lumbar)

    # 2. Colorful Floral Tissue Box cleanly ON TOP of backrest (#080-#082, normalized UV panels + top oval white tissue!)
    tx0, tx1 = 0.99, 1.22
    ty0, ty1 = 0.946, 1.040
    tz0, tz1 = 1.38, 1.50
    mat_tissue_core = make_solid_mat("Mat_TissueBoxBase", (0.18, 0.28, 0.46, 1.0), roughness=0.58)
    mat_tissue_slot = make_solid_mat("Mat_TissueSlot", (0.88, 0.86, 0.80, 1.0), roughness=0.82)
    create_box("Sofa_TissueBody", [tx0, ty0, tz0], [tx1, ty1, tz1], mat_tissue_core, bevel_w=0.003)
    # Crisp normalized [0..1] floral photo panels (v in [0.10, 0.96] crops out bottom beige floor strip!)
    create_quad("Sofa_Tissue_Front", [tx1, ty1, tz0 - 0.001], [-(tx1 - tx0), 0, 0], [0, -(ty1 - ty0), 0],
                mat_tissue, uv_scale=(1.0, 0.86), uv_offset=(0.0, 0.10))
    create_quad("Sofa_Tissue_Left", [tx0 - 0.001, ty1, tz0], [0, 0, tz1 - tz0], [0, -(ty1 - ty0), 0],
                mat_tissue, uv_scale=(0.55, 0.86), uv_offset=(0.0, 0.10))
    create_quad("Sofa_Tissue_Right", [tx1 + 0.001, ty1, tz1], [0, 0, -(tz1 - tz0)], [0, -(ty1 - ty0), 0],
                mat_tissue, uv_scale=(0.55, 0.86), uv_offset=(0.45, 0.10))
    create_quad("Sofa_Tissue_Top", [tx0, ty1 + 0.001, tz0], [tx1 - tx0, 0, 0], [0, 0, tz1 - tz0],
                mat_tissue, uv_scale=(1.0, 0.55), uv_offset=(0.0, 0.25))
    # Oval dispenser opening + soft white paper tissue peeking out of top (#080!)
    create_cylinder("Sofa_Tissue_Oval", ((tx0 + tx1) * 0.5, ty1 + 0.002, (tz0 + tz1) * 0.5), 0.036, 0.002, mat_tissue_slot, segs=20)
    bpy.data.objects["Sofa_Tissue_Oval"].scale = (1.85, 0.72, 1.0)
    create_box("Sofa_Tissue_Leaf", [1.07, ty1 + 0.002, 1.425], [1.14, ty1 + 0.022, 1.455], mat_white_pil, bevel_w=0.004)

    # 3. TWO Stacked Black Legal Booklets ('О ЗАЩИТЕ ПРАВ ПОТРЕБИТЕЛЕЙ') cleanly ON TOP of backrest (#083-#084 — ZERO sinking!)
    mat_book_pages = make_solid_mat("Mat_BookPages", (0.88, 0.87, 0.84, 1.0), roughness=0.80)
    # Bottom booklet slightly offset left/forward (exact 2-booklet stack visible in #083!)
    create_box("Sofa_Book1_Body", [0.70, 0.946, 1.365], [0.91, 0.955, 1.515], mat_book_pages, bevel_w=0.001)
    create_quad("Sofa_Book1_Cover", [0.70, 0.956, 1.365], [0.21, 0, 0], [0, 0, 0.15], mat_book)
    # Top booklet resting cleanly on bottom booklet (slightly shifted right/back!)
    create_box("Sofa_Book2_Body", [0.725, 0.956, 1.375], [0.935, 0.965, 1.525], mat_book_pages, bevel_w=0.001)
    create_quad("Sofa_Book2_Cover", [0.725, 0.966, 1.375], [0.21, 0, 0], [0, 0, 0.15], mat_book)

    # 4. Softly Draped/Folded Blue White-Grid Plaid Blanket + Realistic Creased Rectangular White Pillow (#072-#075!)
    create_plush_cushion("Sofa_BluePlaid", [1.54, 0.438, 0.80], [2.05, 0.545, 1.28], mat_bplaid, crown=0.022, wrinkle_amp=0.014)
    create_pillow("Sofa_WhitePillow", (1.80, 0.615, 1.05), (0.50, 0.165, 0.37), mat_white_pil, rot_euler=(0.08, 0.0, -0.06))
    # 5. Organic White Shirt/Cloth Draped Snugly OVER the Curved East Armrest (#076-#079 — ZERO floating!)
    create_draped_arm_cloth("Sofa_ArmCloth", ix1, sx1, 1.05, 1.46, 0.63, 0.74, mat_white_pil)

    # =========================================================================
    # OBJECT #12: HUMIDIFIER ON NARROW 2-TIER STAND + CORNER PILLOW (#034-#043)
    # =========================================================================
    hx0, hx1 = 2.31, 2.73   # 42 cm wide in SE corner!
    hz0, hz1 = 1.32, 1.62   # 30 cm deep against South wall!
    ht = 0.018
    # Open Light-Wood 2-Tier Rectangular Frame Stand (#034/#038/#039)
    create_box("HumStand_Bot", [hx0, 0.0, hz0], [hx1, 0.02, hz1], mat_stand_wood, bevel_w=0.002)
    create_box("HumStand_SideL", [hx0, 0.02, hz0], [hx0 + ht, 0.78, hz1], mat_stand_wood, bevel_w=0.002)
    create_box("HumStand_SideR", [hx1 - ht, 0.02, hz0], [hx1, 0.78, hz1], mat_stand_wood, bevel_w=0.002)
    create_box("HumStand_MidShelf", [hx0 + ht, 0.42, hz0], [hx1 - ht, 0.42 + ht, hz1], mat_stand_wood, bevel_w=0.002)
    create_box("HumStand_TopShelf", [hx0, 0.78, hz0], [hx1, 0.78 + ht, hz1], mat_stand_wood, bevel_w=0.002)

    # Lower Shelf Props (#037/#040): Orange/Black Flashlight Box + Small White Hygrometer Puck
    create_box("HumStand_FlashBox", [2.42, 0.44, 1.38], [2.66, 0.54, 1.54], mat_orange_box, bevel_w=0.004)
    create_quad("HumStand_FlashFront", [2.42, 0.54, 1.379], [0.24, 0, 0], [0, -0.10, 0], mat_fbox)
    create_cylinder("HumStand_WhitePuck", (2.37, 0.452, 1.44), 0.025, 0.024, mat_hum_white, segs=16)

    # Upper Shelf: Sculpted White & Blue Oval Air Humidifier (#034-#036) + Small Black Mini-Speaker!
    hcx, hcz = 2.48, 1.46
    hum_prof = [
        (0.068, 0.798), (0.088, 0.825), (0.095, 0.880), (0.092, 0.990),
        (0.082, 1.055), (0.065, 1.078), (0.025, 1.084),
    ]
    create_lathe_y("Humidifier_Body", (hcx, hcz), hum_prof, mat_hum_white, segs=26)
    # Royal-Blue Circumferential Accent Band + Blue Control Dial (#034-#036!)
    blue_band = [(0.091, 0.838), (0.0955, 0.858)]
    create_lathe_y("Humidifier_BlueRing", (hcx, hcz), blue_band, mat_hum_blue, segs=26)
    create_cylinder("Humidifier_Nozzle", (hcx, 1.088, hcz), 0.018, 0.012, mat_lumbar, segs=16)
    create_cylinder("HumStand_BlackMiniPuck", (2.64, 0.818, 1.44), 0.028, 0.038, mat_lumbar, segs=16)

    # Beige Jacquard Damask Corner Pillow standing in front of stand (#041-#043!)
    create_pillow("Corner_DamaskPillow", (2.49, 0.21, 1.12), (0.34, 0.42, 0.16), mat_cpillow, rot_euler=(0.12, 0.0, 0.0))

    # =========================================================================
    # OBJECT #13: BLACK LEATHERETTE CHAIR + PRINTED T-SHIRT + WHITE PAPER BAG (#058-#066)
    # =========================================================================
    chx0, chx1 = -0.22, 0.18   # 40 cm wide between Hallway Doorway (X=-0.34) & Sofa (X=0.22)!
    chz0, chz1 = 1.16, 1.59    # 43 cm deep against South wall!
    chy_seat = 0.45

    # 4 Slim Matte-Black Tapered Metal Legs (#062-#063)
    for li, (lx, lz) in enumerate([
        (chx0 + 0.03, chz0 + 0.03), (chx1 - 0.03, chz0 + 0.03),
        (chx0 + 0.03, chz1 - 0.03), (chx1 - 0.03, chz1 - 0.03),
    ]):
        create_cylinder(f"Chair_Leg_{li}", (lx, chy_seat * 0.5, lz), 0.012, chy_seat, mat_chair_metal, segs=12)

    # Curved Matte-Black Leatherette Seat Cushion (#061)
    create_box("Chair_Seat", [chx0, chy_seat, chz0], [chx1, chy_seat + 0.048, chz1], mat_chair_leather, bevel_w=0.014)
    # Tall Backrest Frame (#058-#061)
    create_box("Chair_BackCore", [chx0 + 0.01, chy_seat + 0.04, chz1 - 0.055],
               [chx1 - 0.01, 0.94, chz1], mat_chair_leather, bevel_w=0.014)

    # Black Printed T-Shirt draped cleanly over Backrest ('GREAT FORCEFUL ENERGETIC...', #058-#060!)
    create_box("Chair_TShirtWrap", [chx0 - 0.012, 0.52, chz1 - 0.072],
               [chx1 + 0.012, 0.955, chz1 + 0.012], mat_tshirt_blk, bevel_w=0.018)
    # Crisp Typography Front Quad facing -Z (into room toward North!)
    create_quad("Chair_TShirtPrint", [chx1 - 0.008, 0.942, chz1 - 0.074],
                [-(chx1 - chx0 - 0.016), 0, 0], [0, -0.40, 0], mat_tshirt)
    # Draped T-Shirt Sleeves hanging along left & right backrest edges (#060)
    create_box("Chair_TShirtSleeveL", [chx0 - 0.032, 0.56, chz1 - 0.06], [chx0, 0.88, chz1 + 0.005], mat_tshirt_blk, bevel_w=0.010)
    create_box("Chair_TShirtSleeveR", [chx1, 0.56, chz1 - 0.06], [chx1 + 0.032, 0.88, chz1 + 0.005], mat_tshirt_blk, bevel_w=0.010)

    # White Paper Shopping Bag sitting on laminate floor under chair seat (#062-#065!)
    create_box("Chair_WhiteBag", [chx0 + 0.07, 0.0, chz0 + 0.10], [chx1 - 0.05, 0.34, chz1 - 0.14], mat_paper_bag, bevel_w=0.012)

    # Append Stage-5 3D colliders!
    collider_boxes.extend([
        {"name": "sofa_seat",        "min": [sx0, 0.0, sz0],         "max": [sx1, 0.48, sz1 - 0.24]},
        {"name": "sofa_backrest",    "min": [sx0, 0.45, sz1 - 0.28], "max": [sx1, 0.98, sz1]},
        {"name": "humidifier_stand", "min": [hx0, 0.0, hz0],         "max": [hx1, 1.09, hz1]},
        {"name": "chair_tshirt",     "min": [chx0, 0.0, chz0],       "max": [chx1, 0.96, chz1]},
    ])


def build_stage6_bed_and_nw(collider_boxes):
    """
    Stage 6: West Sleeping Zone (#121-#153) + NW Small White Cloth-Covered Table (#113/#135-#138):
      - Object #14: Upholstered Bed (leopard/brown-gold patterned base + rounded headboard against South wall,
                    full real multi-band bedspread: blue/cobalt stripes, medallion damask, yellow stripe,
                    sculpted grey & striped pillows at South end, folded mustard/cream towels & clothes at North foot!)
      - Object #15: Small White Cloth-Draped Side Table in NW Corner under Hanging Cabinet (#113/#136)
    """
    mat_leop = make_tex_mat("Mat_BedLeopard", "bed_leopard.jpg", roughness=0.86, repeat=(0.65, 2.2))
    mat_spread = make_tex_mat("Mat_BedSpread", "bed_spread.jpg", roughness=0.90)
    mat_pil_str = make_tex_mat("Mat_BedPillowStripe", "bed_pillow_stripe.jpg", roughness=0.90)

    mat_grey_pil = make_solid_mat("Mat_GreyPillow", (0.56, 0.58, 0.60, 1.0), roughness=0.90)
    mat_sheet_white = make_solid_mat("Mat_BedSheetWhite", (0.88, 0.89, 0.90, 1.0), roughness=0.88)
    mat_towel_mustard = make_solid_mat("Mat_TowelMustard", (0.82, 0.62, 0.24, 1.0), roughness=0.95)
    mat_towel_cream = make_solid_mat("Mat_TowelCream", (0.88, 0.84, 0.74, 1.0), roughness=0.95)
    mat_clothes_dark = make_solid_mat("Mat_ClothesDark", (0.12, 0.13, 0.15, 1.0), roughness=0.92)
    mat_clothes_grey = make_solid_mat("Mat_ClothesGrey", (0.64, 0.65, 0.66, 1.0), roughness=0.92)
    mat_blue_skirt = make_solid_mat("Mat_BedBlueSkirt", (0.34, 0.56, 0.78, 1.0), roughness=0.90)
    mat_nw_cloth = make_solid_mat("Mat_NWTableCloth", (0.90, 0.89, 0.86, 1.0), roughness=0.88)
    mat_dark_wood = bpy.data.materials.get("Mat_SofaFeet") or make_solid_mat("Mat_SofaFeet", (0.22, 0.15, 0.10, 1.0), roughness=0.60)
    mat_white_dev = bpy.data.materials.get("Mat_WhiteDevice") or make_solid_mat("Mat_WhiteDevice", (0.89, 0.90, 0.91, 1.0), roughness=0.38)

    # =========================================================================
    # OBJECT #14: UPHOLSTERED BED (X: [-2.86, -1.50], Z: [-0.34, +1.58], Headboard on South!)
    # =========================================================================
    bx0, bx1 = -2.86, -1.50   # 1.36 m wide flush against West wall!
    bz0, bz1 = -0.34, 1.58    # 1.92 m long (South headboard at bz1, North foot at bz0!)
    by_base = 0.34            # upholstered leopard base height
    by_matt = 0.45            # mattress top height

    # Low Dark Bed Glides
    for fi, (fx, fz) in enumerate([
        (bx0 + 0.08, bz0 + 0.08), (bx1 - 0.08, bz0 + 0.08),
        (bx0 + 0.08, bz1 - 0.08), (bx1 - 0.08, bz1 - 0.08),
    ]):
        create_cylinder(f"Bed_Foot_{fi}", (fx, 0.02, fz), 0.025, 0.04, mat_dark_wood, segs=12)

    # Upholstered Leopard/Brown-Gold Bed Base Box (#130/#134)
    create_box("Bed_Base", [bx0, 0.04, bz0], [bx1, by_base, bz1 - 0.08], mat_leop, bevel_w=0.015)

    # Rounded Leopard Upholstered Headboard against South Wall (#121/#127/#128)
    create_box("Bed_Headboard", [bx0, 0.04, bz1 - 0.10], [bx1, 0.92, bz1], mat_leop, bevel_w=0.045)

    # Mattress Core + White Fitted Sheet peeking slightly at foot (#144/#145)
    create_box("Bed_MattressCore", [bx0 + 0.01, by_base, bz0 + 0.01], [bx1 - 0.01, by_matt - 0.01, bz1 - 0.10],
               mat_sheet_white, bevel_w=0.025)

    # Full Multi-Band Quilted Bedspread Top + Hanging Side Drapes (#151/#153!)
    create_box("Bed_SpreadBody", [bx0 + 0.005, by_matt - 0.035, bz0 - 0.01], [bx1 + 0.015, by_matt, bz1 - 0.10],
               mat_blue_skirt, bevel_w=0.020)
    # Crisp Full-Length Real Bedspread Texture on Mattress Top (North=blue stripes -> medallion -> yellow stripe -> head!)
    create_quad("Bed_SpreadTopTex", [bx0 + 0.015, by_matt + 0.0015, bz0],
                [(bx1 - bx0) - 0.015, 0, 0], [0, 0, (bz1 - 0.10) - bz0], mat_spread)
    # East-side overhanging bedspread drape edge (#130/#132)
    create_box("Bed_SpreadDrapeE", [bx1 - 0.005, by_base - 0.02, bz0 + 0.01], [bx1 + 0.022, by_matt - 0.01, bz1 - 0.12],
               mat_spread, bevel_w=0.008)

    # --- Real 3D Pillows at South Headboard (#121-#127!) ---
    # 1. Plump Grey Rectangular Pillow in SW corner
    create_pillow("Bed_Pillow_Grey", (-2.52, by_matt + 0.085, 1.32), (0.58, 0.16, 0.36), mat_grey_pil, rot_euler=(0.14, 0.0, 0.04))
    # 2. Striped White/Grey/Terracotta Pillow angled forward on SE corner (#125)
    create_pillow("Bed_Pillow_Striped", (-1.92, by_matt + 0.095, 1.24), (0.60, 0.18, 0.38), mat_pil_str, rot_euler=(0.18, 0.0, -0.10))
    # 3. Back Patterned Cushion on East-South headboard corner (#151)
    create_pillow("Bed_Pillow_BackE", (-1.86, by_matt + 0.11, 1.42), (0.54, 0.15, 0.24), mat_spread, rot_euler=(0.35, 0.0, 0.0))

    # --- Folded Towels & Clothes Stack at North Foot End (#137-#149!) ---
    # Neatly folded Cream + Mustard-Yellow Waffle Towels on NE corner of foot (#148)
    create_box("Bed_Towel_Cream", [-1.98, by_matt, -0.26], [-1.62, by_matt + 0.036, 0.02], mat_towel_cream, bevel_w=0.010)
    create_box("Bed_Towel_Mustard", [-1.96, by_matt + 0.036, -0.24], [-1.64, by_matt + 0.072, 0.00], mat_towel_mustard, bevel_w=0.010)
    # Folded Dark Charcoal & Light Grey Clothes Stack in NW foot corner (#138-#140/#149)
    create_box("Bed_Clothes_Dark", [-2.76, by_matt, -0.30], [-2.18, by_matt + 0.075, 0.02], mat_clothes_dark, bevel_w=0.022)
    create_box("Bed_Clothes_Grey", [-2.72, by_matt + 0.070, -0.28], [-2.26, by_matt + 0.125, -0.02], mat_clothes_grey, bevel_w=0.020)

    # =========================================================================
    # OBJECT #15: SMALL WHITE CLOTH-DRAPED SIDE TABLE IN NW CORNER (#113/#135-#138)
    # =========================================================================
    nx0, nx1 = -2.85, -2.26   # 59 cm wide against West wall under Hanging Cabinet!
    nz0, nz1 = -1.36, -0.84   # 52 cm deep
    ny_top = 0.65
    # Slim table legs + lower shelf with bag
    for li, (lx, lz) in enumerate([
        (nx0 + 0.04, nz0 + 0.04), (nx1 - 0.04, nz0 + 0.04),
        (nx0 + 0.04, nz1 - 0.04), (nx1 - 0.04, nz1 - 0.04),
    ]):
        create_cylinder(f"NWTab_Leg_{li}", (lx, ny_top * 0.5, lz), 0.014, ny_top, mat_dark_wood, segs=12)
    create_box("NWTab_LowerShelf", [nx0 + 0.03, 0.14, nz0 + 0.03], [nx1 - 0.03, 0.16, nz1 - 0.03], mat_nw_cloth, bevel_w=0.003)
    create_box("NWTab_LowerBag", [nx0 + 0.12, 0.16, nz0 + 0.12], [nx1 - 0.12, 0.36, nz1 - 0.12], mat_clothes_dark, bevel_w=0.018)
    # Draped White Cloth Tabletop & Overhanging Skirt (#113/#136!)
    create_box("NWTab_ClothTop", [nx0, ny_top - 0.025, nz0], [nx1, ny_top, nz1], mat_nw_cloth, bevel_w=0.010)
    create_box("NWTab_ClothSkirt", [nx0 - 0.005, ny_top - 0.14, nz0 - 0.005], [nx1 + 0.005, ny_top - 0.015, nz1 + 0.005],
               mat_nw_cloth, bevel_w=0.008)
    # White Device/Box sitting on NW table top (visible in #113!)
    create_box("NWTab_WhiteBox", [nx0 + 0.16, ny_top, nz0 + 0.12], [nx1 - 0.14, ny_top + 0.055, nz1 - 0.14],
               mat_white_dev, bevel_w=0.006)

    # Append Stage-6 3D colliders!
    collider_boxes.extend([
        {"name": "bed_mattress",  "min": [bx0, 0.0, bz0],       "max": [bx1, by_matt + 0.12, bz1 - 0.10]},
        {"name": "bed_headboard", "min": [bx0, 0.0, bz1 - 0.12],"max": [bx1, 0.94, bz1]},
        {"name": "nw_side_table", "min": [nx0, 0.0, nz0],       "max": [nx1, ny_top + 0.06, nz1]},
    ])


def export_scene(collider_boxes):
    # Save .blend so we can inspect/open directly in Blender UI anytime!
    os.makedirs(os.path.dirname(OUT_BLEND), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND)

    # Export ultra-clean lightweight GLB (JPEG textures embedded, Y-up for Three.js!)
    bpy.ops.export_scene.gltf(
        filepath=OUT_GLB,
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_image_format="JPEG",
        export_jpeg_quality=90,
        export_materials="EXPORT",
    )
    sz = os.path.getsize(OUT_GLB)
    print(f"Exported {OUT_GLB}: {sz / 1024 / 1024:.2f} MB ({len(bpy.data.objects)} objects)")

    colliders = {
        "room": {"xMin": X0, "xMax": X1, "yMin": Y0, "yMax": Y1, "zMin": Z0, "zMax": Z1},
        "boxes": collider_boxes,
    }
    with open(OUT_COLLIDERS, "w", encoding="utf-8") as f:
        json.dump(colliders, f, indent=2)
    print(f"Updated {OUT_COLLIDERS} ({len(collider_boxes)} furniture colliders)")


def main():
    clear_scene()
    collider_boxes = []
    build_stage1_room_shell()
    build_stage2_aquarium_and_qbrick(collider_boxes)
    build_stage3_tv_wall(collider_boxes)
    build_stage4_coffee_table_audio(collider_boxes)
    build_stage5_sofa_humidifier_chair(collider_boxes)
    build_stage6_bed_and_nw(collider_boxes)
    export_scene(collider_boxes)


if __name__ == "__main__":
    main()
