"""
Build a sleek, detailed indoor Cinewhoop FPV Quadcopter Drone (~0.18m wide) in Blender 5.3.
Outputs:
  - public/models/drone.glb
Named animated parts:
  - Prop_FL, Prop_FR, Prop_RL, Prop_RR (4 separate spinning rotors with translucent motion-blur discs!)
  - Drone_Body (hidden automatically in pure FPV nose-camera view if desired)
Forward direction in Three.js = +Z!
"""

import os
import math
import bpy
import bmesh
from mathutils import Vector, Matrix

ROOT = r"c:\Antigravity projects\Games_Club"
MODEL_DIR = os.path.join(ROOT, "public", "models")
os.makedirs(MODEL_DIR, exist_ok=True)


def to_b(x, y, z):
    return Vector((float(x), float(-z), float(y)))


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_mat(name, color=(0.8, 0.8, 0.8, 1.0), roughness=0.4, metallic=0.0, emission=None, emission_strength=0.0, alpha=1.0):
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
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
    if emission:
        bsdf.inputs["Emission Color"].default_value = emission
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def link_obj(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def add_box(col, name, x0, x1, y0, y1, z0, z1, mat, bevel=0.0, rot_y_deg=0.0):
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
    if rot_y_deg != 0.0:
        obj.rotation_euler = (0.0, 0.0, math.radians(rot_y_deg))
    obj.data.materials.append(mat)
    link_obj(obj, col)
    return obj


def add_cyl(col, name, cx, cy, cz, r, h, mat, segs=24, axis="Y"):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r, radius2=r, depth=h)
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        if abs(p.normal.z) < 0.7:
            p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    obj.location = to_b(cx, cy, cz)
    if axis == "Z":
        obj.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    elif axis == "X":
        obj.rotation_euler = (0.0, math.pi / 2.0, 0.0)
    obj.data.materials.append(mat)
    link_obj(obj, col)
    return obj


def add_duct_ring(col, name, cx, cy, cz, r_inner, r_outer, h, mat, segs=32):
    """Hollow cylindrical cinewhoop propeller guard duct."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    top_in, top_out, bot_in, bot_out = [], [], [], []
    for i in range(segs):
        a = (i / segs) * 2.0 * math.pi
        ca, sa = math.cos(a), math.sin(a)
        top_in.append(bm.verts.new((ca * r_inner, sa * r_inner, h * 0.5)))
        top_out.append(bm.verts.new((ca * r_outer, sa * r_outer, h * 0.5)))
        bot_in.append(bm.verts.new((ca * r_inner, sa * r_inner, -h * 0.5)))
        bot_out.append(bm.verts.new((ca * r_outer, sa * r_outer, -h * 0.5)))
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new([top_in[i], top_out[i], top_out[j], top_in[j]])
        bm.faces.new([bot_out[i], bot_in[i], bot_in[j], bot_out[j]])
        bm.faces.new([bot_out[i], bot_out[j], top_out[j], top_out[i]])
        bm.faces.new([top_in[i], top_in[j], bot_in[j], bot_in[i]])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        if abs(p.normal.z) < 0.7:
            p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    obj.location = to_b(cx, cy, cz)
    obj.data.materials.append(mat)
    link_obj(obj, col)
    return obj


def build_propeller(col, name, cx, cy, cz, radius, mat_blade, mat_hub, mat_disc):
    """3-blade propeller + subtle translucent blur disc, centered at local pivot for Y-spin."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    # 3 pitched aerodynamic blades
    for b_idx in range(3):
        ang = b_idx * (2.0 * math.pi / 3.0)
        m_rot = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((radius * 0.5, 0.0, 0.0)) @ Matrix.Rotation(math.radians(16), 4, "X")
        res = bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=(radius * 0.92, radius * 0.22, 0.0022), verts=res["verts"])
        bmesh.ops.transform(bm, matrix=m_rot, verts=res["verts"])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()

    prop_obj = bpy.data.objects.new(name, mesh)
    prop_obj.location = to_b(cx, cy, cz)
    prop_obj.data.materials.append(mat_blade)
    link_obj(prop_obj, col)

    # Center motor nut
    hub = add_cyl(col, name + "_Hub", 0, 0.003, 0, 0.0055, 0.007, mat_hub, 14, "Y")
    hub.parent = prop_obj

    # Subtle translucent rotor blur disc
    disc = add_cyl(col, name + "_Disc", 0, 0.0005, 0, radius * 0.96, 0.001, mat_disc, 24, "Y")
    disc.parent = prop_obj
    return prop_obj


def main():
    clear_scene()
    col = bpy.data.collections.new("Cinewhoop_Drone")
    bpy.context.scene.collection.children.link(col)

    m_carbon = make_mat("Drone_Carbon", color=(0.08, 0.09, 0.11, 1.0), roughness=0.35, metallic=0.35)
    m_shell = make_mat("Drone_Shell", color=(0.92, 0.94, 0.97, 1.0), roughness=0.25, metallic=0.15)
    m_duct = make_mat("Drone_DuctOrange", color=(1.0, 0.36, 0.06, 1.0), roughness=0.32, metallic=0.1)
    m_motor = make_mat("Drone_MotorGold", color=(0.86, 0.68, 0.20, 1.0), roughness=0.22, metallic=0.9)
    m_blade = make_mat("Drone_Blade", color=(0.12, 0.85, 1.0, 1.0), roughness=0.25, metallic=0.1)
    m_disc = make_mat("Drone_Disc", color=(0.65, 0.92, 1.0, 1.0), roughness=0.3, alpha=0.16)
    m_lens = make_mat("Drone_Lens", color=(0.03, 0.06, 0.12, 1.0), roughness=0.04, metallic=0.85)
    m_led_front = make_mat("Drone_LED_Front", color=(0.95, 0.99, 1.0, 1.0), emission=(0.8, 0.96, 1.0, 1.0), emission_strength=4.5)
    m_led_rear = make_mat("Drone_LED_Rear", color=(1.0, 0.12, 0.12, 1.0), emission=(1.0, 0.1, 0.1, 1.0), emission_strength=4.2)
    m_bat = make_mat("Drone_Battery", color=(0.14, 0.22, 0.35, 1.0), roughness=0.55)

    # Central carbon chassis + sleek top canopy
    add_box(col, "Drone_LowerPlate", -0.032, 0.032, 0.008, 0.014, -0.052, 0.052, m_carbon, bevel=0.002)
    add_box(col, "Drone_Canopy", -0.028, 0.028, 0.014, 0.038, -0.042, 0.046, m_shell, bevel=0.007)
    # LiPo battery pack strapped cleanly on top-back
    add_box(col, "Drone_Battery", -0.018, 0.018, 0.036, 0.054, -0.038, 0.016, m_bat, bevel=0.004)

    # Front FPV HD Camera Pod (+Z is forward!)
    add_box(col, "Drone_CamHousing", -0.016, 0.016, 0.020, 0.042, 0.040, 0.062, m_carbon, bevel=0.003)
    add_cyl(col, "Drone_CamLens", 0.0, 0.031, 0.064, 0.0095, 0.008, m_lens, 20, "Z")
    # Front LED light bar + Rear red tail LED
    add_box(col, "Drone_FrontLED", -0.022, 0.022, 0.014, 0.020, 0.050, 0.055, m_led_front)
    add_box(col, "Drone_RearLED", -0.020, 0.020, 0.022, 0.028, -0.047, -0.042, m_led_rear)
    # VTX Antenna at back
    add_cyl(col, "Drone_AntennaStem", 0.0, 0.055, -0.044, 0.0022, 0.045, m_carbon, 10, "Y")
    add_cyl(col, "Drone_AntennaCap", 0.0, 0.078, -0.044, 0.0055, 0.010, m_duct, 14, "Y")

    # Diagonal X-arms + 4 Cinewhoop Propeller Ducts + Brushless Motors + Spinning Props!
    arm_len = 0.095
    add_box(col, "Drone_Arm_1", -arm_len, arm_len, 0.009, 0.014, -0.007, 0.007, m_carbon, rot_y_deg=45)
    add_box(col, "Drone_Arm_2", -arm_len, arm_len, 0.009, 0.014, -0.007, 0.007, m_carbon, rot_y_deg=-45)

    rotors = [
        ("Prop_FL", -0.066, 0.028, 0.066),
        ("Prop_FR", 0.066, 0.028, 0.066),
        ("Prop_RL", -0.066, 0.028, -0.066),
        ("Prop_RR", 0.066, 0.028, -0.066),
    ]
    for rname, rx, ry, rz in rotors:
        # Protective bright orange cinewhoop duct
        add_duct_ring(col, rname + "_Duct", rx, ry - 0.004, rz, 0.041, 0.045, 0.022, m_duct, segs=30)
        # Brushless gold motor bell
        add_cyl(col, rname + "_Motor", rx, ry - 0.010, rz, 0.011, 0.014, m_motor, 18, "Y")
        # Spinning propeller assembly
        build_propeller(col, rname, rx, ry, rz, 0.039, m_blade, m_motor, m_disc)

    # Landing skids under chassis
    add_box(col, "Drone_Skid_L", -0.036, -0.030, 0.0, 0.008, -0.045, 0.045, m_carbon)
    add_box(col, "Drone_Skid_R", 0.030, 0.036, 0.0, 0.008, -0.045, 0.045, m_carbon)

    bpy.ops.object.select_all(action="SELECT")
    out_glb = os.path.join(MODEL_DIR, "drone.glb")
    bpy.ops.export_scene.gltf(
        filepath=out_glb,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=False,
        export_materials="EXPORT",
    )
    print(f"[EXPORT] Cinewhoop Drone GLB -> {out_glb} ({os.path.getsize(out_glb)//1024} KB)")


if __name__ == "__main__":
    main()
