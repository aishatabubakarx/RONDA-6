"""
Photographic still-life studio for business imagery, built in Blender/Cycles.
Everything is lit by Poly Haven HDRIs + area lights, surfaces use Poly Haven textures.
No people, faces or hair appear in any scene.
"""
import bpy, bmesh, math, os, json, random
import numpy as np
from mathutils import Vector
import ph, draw, manifest

TAU = math.tau


# ------------------------------------------------------------------ small helpers
def set_in(node, names, value):
    for n in names:
        if n in node.inputs:
            node.inputs[n].default_value = value
            return True
    return False


def make_image(name, arr):
    h, w = arr.shape[:2]
    img = bpy.data.images.new(name, w, h, alpha=False)
    img.pixels.foreach_set(np.ascontiguousarray(arr[::-1], dtype=np.float32).ravel())
    img.update()
    return img


def flat(name, base, rough=0.5, metal=0.0, coat=0.0, emit=None, es=0.0, trans=0.0, ior=1.45):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    set_in(b, ["Base Color"], (*base, 1))
    set_in(b, ["Roughness"], rough)
    set_in(b, ["Metallic"], metal)
    if coat:
        set_in(b, ["Coat Weight", "Clearcoat"], coat)
        set_in(b, ["Coat Roughness", "Clearcoat Roughness"], 0.04)
    if trans:
        set_in(b, ["Transmission Weight", "Transmission"], trans)
        set_in(b, ["IOR"], ior)
    if emit:
        set_in(b, ["Emission Color", "Emission"], (*emit, 1))
        set_in(b, ["Emission Strength"], es)
    return m


def image_mat(name, img, emission=False, strength=0.8, rough=0.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = img
    if emission:
        set_in(b, ["Base Color"], (0, 0, 0, 1))
        nt.links.new(t.outputs["Color"], b.inputs["Emission Color"])
        set_in(b, ["Emission Strength"], strength)
        set_in(b, ["Roughness"], 0.15)
    else:
        nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
        set_in(b, ["Roughness"], rough)
    return m


def group(pos, rz=0.0):
    g = bpy.data.objects.new("grp", None)
    g.location = pos
    g.rotation_euler = (0, 0, rz)
    bpy.context.scene.collection.objects.link(g)
    return g


def _smooth(ob):
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
    except Exception:
        try:
            bpy.ops.object.shade_smooth()
        except Exception:
            pass


def P(kind, loc, dims, mat, rot=(0, 0, 0), bevel=0.0, smooth=False, parent=None, minor=0.12):
    if kind == "cube":
        bpy.ops.mesh.primitive_cube_add(size=1)
    elif kind == "plane":
        bpy.ops.mesh.primitive_plane_add(size=1)
    elif kind == "cyl":
        bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=0.5, depth=1)
    elif kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=0.5)
    elif kind == "cone":
        bpy.ops.mesh.primitive_cone_add(vertices=64, radius1=0.5, radius2=0, depth=1)
    elif kind == "torus":
        bpy.ops.mesh.primitive_torus_add(major_radius=0.5, minor_radius=0.5 * minor, major_segments=64, minor_segments=24)
    ob = bpy.context.active_object
    ob.scale = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    ob.rotation_euler = rot
    ob.location = loc
    if parent:
        ob.parent = parent
    if mat:
        ob.data.materials.append(mat)
    if smooth or kind in ("sphere", "cyl", "torus", "cone"):
        _smooth(ob)
    if bevel:
        md = ob.modifiers.new("bevel", "BEVEL")
        md.width = bevel
        md.segments = 3
        md.limit_method = "ANGLE"
        md.angle_limit = math.radians(35)
    return ob


def lathe(profile, loc, mat, rot=(0, 0, 0), steps=64, parent=None):
    bm = bmesh.new()
    vs = [bm.verts.new((r, 0, z)) for r, z in profile]
    es = [bm.edges.new((vs[i], vs[i + 1])) for i in range(len(vs) - 1)]
    bmesh.ops.spin(bm, geom=vs + es, axis=(0, 0, 1), cent=(0, 0, 0), angle=TAU, steps=steps)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("lathe")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new("lathe", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = rot
    if parent:
        ob.parent = parent
    if mat:
        ob.data.materials.append(mat)
    return ob


def mesh(verts, faces, loc, mat, rot=(0, 0, 0), thick=0.0, smooth=False):
    me = bpy.data.meshes.new("m")
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new("m", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = rot
    if mat:
        ob.data.materials.append(mat)
    if thick:
        md = ob.modifiers.new("solid", "SOLIDIFY")
        md.thickness = thick
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    return ob


# ------------------------------------------------------------------ materials
def build_materials(pal, rng):
    _, accent, paper = manifest.PALS[pal]
    M = {
        "gold": flat("gold", (1.0, 0.77, 0.34), 0.17, 1.0),
        "gold2": flat("gold2", (0.95, 0.68, 0.26), 0.3, 1.0),
        "alu": flat("alu", (0.78, 0.79, 0.81), 0.28, 1.0),
        "steel": flat("steel", (0.62, 0.64, 0.67), 0.2, 1.0),
        "black": flat("black", (0.012, 0.012, 0.014), 0.32, 0.0, coat=0.3),
        "ceramic": flat("ceramic", (0.88, 0.88, 0.86), 0.1, 0.0, coat=0.6),
        "paper": flat("paper", (0.88, 0.87, 0.84), 0.9),
        "white": flat("white", (0.9, 0.9, 0.88), 0.55),
        "glass": flat("glass", (1, 1, 1), 0.0, 0.0, trans=1.0),
        "accent": flat("accent", accent, 0.28, 0.0, coat=0.5),
        "leather": flat("leather", accent, 0.5, 0.0, coat=0.2),
        "coffee": flat("coffee", (0.03, 0.014, 0.007), 0.08, 0.0, coat=1.0),
        "ivory": flat("ivory", (0.85, 0.8, 0.68), 0.25, 0.0, coat=0.4),
        "ebony": flat("ebony", (0.015, 0.012, 0.01), 0.18, 0.0, coat=0.6),
        "green": flat("green", (0.05, 0.3, 0.1), 0.5),
        "paper_col": flat("paper_col", paper, 0.85),
    }
    return M


def _tex(kind_keys, must, rng, tile, bump, name, tint=None):
    tid = ph.search("textures", kind_keys, rng, must=must)
    return ph.pbr(tid, tile, tint, bump, name) if tid else None


def surface_mat(kind, rng, pal):
    _, accent, paper = manifest.PALS[pal]
    m = None
    if kind == "wood_dark":
        m = _tex(["wood", "walnut", "dark", "plank"], ["wood"], rng, 0.8, 0.5, "wd", (0.55, 0.45, 0.4))
    elif kind == "wood_light":
        m = _tex(["wood", "oak", "light", "plank"], ["wood"], rng, 0.8, 0.5, "wl")
    elif kind == "marble":
        m = _tex(["marble", "white"], ["marble"], rng, 1.2, 0.1, "mb")
    elif kind == "concrete":
        m = _tex(["concrete", "smooth"], ["concrete"], rng, 1.0, 0.4, "cc")
    elif kind == "leather":
        m = _tex(["leather"], ["leather"], rng, 0.5, 0.6, "lt", (0.6, 0.5, 0.45))
    if m:
        return m
    if kind in ("wood_dark", "leather"):
        return flat("s", (0.16, 0.085, 0.045), 0.38, 0, coat=0.3)
    if kind == "wood_light":
        return flat("s", (0.55, 0.38, 0.22), 0.4, 0, coat=0.2)
    if kind == "black_gloss":
        return flat("s", (0.008, 0.008, 0.01), 0.05, 0.0, coat=1.0)
    if kind == "concrete":
        return flat("s", (0.35, 0.35, 0.34), 0.7)
    return flat("s", (0.85, 0.85, 0.83), 0.06, 0.0, coat=1.0)


def wall_mat(kind, rng, pal):
    _, accent, paper = manifest.PALS[pal]
    m = None
    if kind == "plaster":
        m = _tex(["plaster", "wall", "white"], ["plaster"], rng, 1.5, 0.15, "wp")
    elif kind == "concrete":
        m = _tex(["concrete", "wall", "smooth"], ["concrete"], rng, 1.5, 0.3, "wc")
    return m or flat("wall", paper, 0.8)


# ------------------------------------------------------------------ components
def laptop(pos, rz, C, lid_deg=105):
    M = C["M"]
    g = group(pos, rz)
    W, D, H = 0.31, 0.215, 0.016
    P("cube", (0, 0, H / 2), (W, D, H), M["alu"], bevel=0.003, parent=g)
    P("cube", (0, 0.012, H + 0.0002), (0.288, 0.108, 0.0004), M["black"], parent=g)
    for r in range(5):
        for c in range(13):
            P("cube", (-6 * 0.0215 + c * 0.0215, 0.05 - r * 0.0215 + 0.0, H + 0.0014), (0.0185, 0.0185, 0.003), M["black"], bevel=0.0008, parent=g)
    P("cube", (0, -0.068, H + 0.0002), (0.1, 0.062, 0.0004), M["steel"], parent=g)
    a = math.radians(180 - lid_deg)
    cy, cz = D / 2 + (D / 2) * math.cos(a), H + (D / 2) * math.sin(a)
    P("cube", (0, cy, cz), (W, D, 0.006), M["alu"], rot=(a, 0, 0), bevel=0.0025, parent=g)
    n = Vector((0, -math.sin(a), math.cos(a)))
    sp = Vector((0, cy, cz)) + n * 0.0034
    P("plane", sp, (W - 0.022, D - 0.02, 1), C["screen"], rot=(a, 0, 0), parent=g)
    return g


def cup(pos, C, rz=0.0):
    M = C["M"]
    g = group(pos, rz)
    lathe([(0, 0.0), (0.03, 0.0), (0.037, 0.004), (0.044, 0.022), (0.047, 0.07), (0.0475, 0.082),
           (0.046, 0.083), (0.0445, 0.07), (0.041, 0.024), (0.0, 0.012)], (0, 0, 0.006), M["ceramic"], parent=g)
    P("cyl", (0, 0, 0.0062 + 0.07), (0.088, 0.088, 0.002), M["coffee"], parent=g)
    lathe([(0, 0.0), (0.05, 0.0), (0.068, 0.0045), (0.074, 0.0095), (0.0725, 0.0105), (0.066, 0.006), (0.0, 0.004)], (0, 0, 0), M["ceramic"], parent=g)
    P("torus", (0.05, 0, 0.055), (0.05, 0.02, 0.05), M["ceramic"], rot=(math.pi / 2, 0, 0), minor=0.12, parent=g)
    return g


def notebook(pos, rz, C, cover=None):
    M = C["M"]
    g = group(pos, rz)
    P("cube", (0, 0, 0.009), (0.15, 0.21, 0.018), cover or M["leather"], bevel=0.0025, parent=g)
    P("cube", (0.004, 0, 0.0095), (0.142, 0.203, 0.0135), M["paper"], parent=g)
    P("cube", (0.048, 0, 0.0092), (0.007, 0.214, 0.0192), M["black"], parent=g)
    return g


def pen(pos, rz, C, z=0.0, body=None):
    M = C["M"]
    g = group((pos[0], pos[1], pos[2] + z + 0.0058), rz)
    lathe([(0, 0), (0.0035, 0), (0.0055, 0.012), (0.0058, 0.11), (0.0052, 0.125), (0.004, 0.145), (0.0, 0.148)],
          (-0.074, 0, 0), body or M["black"], rot=(0, math.pi / 2, 0), parent=g)
    P("torus", (0.03, 0, 0), (0.0125, 0.0125, 0.0125), M["gold"], rot=(0, math.pi / 2, 0), minor=0.12, parent=g)
    lathe([(0, 0), (0.0022, 0), (0.0035, 0.015), (0.0, 0.017)], (-0.074, 0, 0), M["gold"], rot=(0, -math.pi / 2, 0), parent=g)
    P("cube", (0.05, 0, 0.0062), (0.035, 0.0018, 0.0012), M["gold"], parent=g)
    return g


def phone(pos, rz, C):
    M = C["M"]
    g = group(pos, rz)
    P("cube", (0, 0, 0.0039), (0.0715, 0.147, 0.0078), M["steel"], bevel=0.0045, parent=g)
    P("plane", (0, 0, 0.00792), (0.0675, 0.1425, 1), C["screen"], parent=g)
    return g


def coin_stack(pos, n, C, rng, d=0.03):
    M = C["M"]
    h = 0.0026
    for i in range(n):
        j = (rng.uniform(-.0012, .0012), rng.uniform(-.0012, .0012))
        P("cyl", (pos[0] + j[0], pos[1] + j[1], h * i + h / 2), (d, d, h), M["gold"] if i % 3 else M["gold2"],
          rot=(0, 0, rng.uniform(0, 6)), bevel=0.0004)


def gear_mesh(N, r_root, r_tip, thick, off):
    p = TAU / N
    pts = []
    for k in range(N):
        a0 = k * p + off
        for (rr, da) in [(r_root, -0.5), (r_root, -0.30), (r_tip, -0.16), (r_tip, 0.16), (r_root, 0.30)]:
            ang = a0 + da * p
            pts.append((rr * math.cos(ang), rr * math.sin(ang)))
    n = len(pts)
    v = [(x, y, -thick / 2) for x, y in pts] + [(x, y, thick / 2) for x, y in pts]
    f = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        f.append((i, j, n + j, n + i))
    return v, f


# ------------------------------------------------------------------ scenes (each returns focus + size)
def sc_laptop(C):
    M, rng = C["M"], C["rng"]
    laptop((0, 0, 0), rng.uniform(-.3, .3), C)
    cup((0.31, -0.12, 0), C, rng.uniform(0, 6))
    notebook((-0.34, -0.1, 0), 0.25, C)
    pen((-0.34, -0.1, 0), 0.9, C, z=0.018)
    return dict(focus=Vector((0.0, 0.0, 0.09)), size=0.7)


def sc_coffee_notebook(C):
    M, rng = C["M"], C["rng"]
    notebook((0, 0, 0), 0.35, C)
    pen((0.0, 0.0, 0), 0.35 + 0.9, C, z=0.018)
    cup((0.19, 0.11, 0), C, 1.0)
    phone((-0.2, -0.12, 0), -0.5, C)
    coin_stack((-0.06, -0.19), 5, C, rng)
    return dict(focus=Vector((0.02, 0.0, 0.03)), size=0.42)


def sc_coins(C):
    M, rng = C["M"], C["rng"]
    counts = [2, 4, 6, 9, 13, 18]
    for i, n in enumerate(counts):
        a = (i - 2.5) * 0.19
        coin_stack((a * 0.75 + (i % 2) * 0.012, -abs(a) * 0.35 + 0.08), n, C, rng)
    P("cyl", (0.18, -0.12, 0.0095), (0.03, 0.03, 0.0026), M["gold"], rot=(math.radians(80), 0, 0.6), bevel=0.0004)
    for k in range(5):
        P("cyl", (-0.18 + k * 0.02, -0.1, 0.0013 + (k % 2) * 0.0026), (0.03, 0.03, 0.0026), M["gold2"], rot=(0, 0, k), bevel=0.0004)
    return dict(focus=Vector((0.02, 0.02, 0.025)), size=0.38)


def sc_contract(C):
    M, rng = C["M"], C["rng"]
    P("cube", (0, 0, 0.003), (0.235, 0.315, 0.006), M["leather"], bevel=0.002)
    img = make_image("contract", draw.contract_page(rng))
    pm = image_mat("page", img, rough=0.9)
    for k in range(3):
        P("cube", (0.0 + k * .002, 0.0, 0.0065 + k * 0.0006), (0.21, 0.297, 0.0005), M["paper"], rot=(0, 0, k * 0.04))
    P("plane", (0.0 + 2 * .002, 0.0, 0.0065 + 2 * 0.0006 + 0.00027), (0.21, 0.297, 1), pm, rot=(0, 0, 2 * 0.04))
    pen((0.05, -0.10, 0), 2.7, C, z=0.0092, body=M["accent"])
    P("cyl", (-0.07, -0.12, 0.0105), (0.032, 0.032, 0.005), M["accent"], bevel=0.0012)
    P("torus", (-0.07, -0.12, 0.0128), (0.024, 0.024, 0.02), M["accent"], minor=0.2)
    return dict(focus=Vector((0.0, -0.02, 0.01)), size=0.42)


def sc_chess(C):
    M, rng = C["M"], C["rng"]
    sq = 0.045
    # board: procedural checker
    b = bpy.data.materials.new("board")
    b.use_nodes = True
    nt = b.node_tree
    ck = nt.nodes.new("ShaderNodeTexChecker")
    ck.inputs["Scale"].default_value = 1 / sq / 1.0 * 0.5 * 2
    ck.inputs["Color1"].default_value = (0.78, 0.7, 0.55, 1)
    ck.inputs["Color2"].default_value = (0.09, 0.05, 0.03, 1)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Object"], ck.inputs["Vector"])
    bs = nt.nodes["Principled BSDF"]
    nt.links.new(ck.outputs["Color"], bs.inputs["Base Color"])
    set_in(bs, ["Roughness"], 0.25)
    set_in(bs, ["Coat Weight", "Clearcoat"], 0.4)
    P("cube", (0, 0, 0.01), (0.37, 0.37, 0.02), b, bevel=0.002)

    def sqpos(i, j):
        return ((i - 3.5) * sq, (j - 3.5) * sq, 0.02)

    def pawn(i, j, m):
        x, y, z = sqpos(i, j)
        lathe([(0, 0), (0.0165, 0), (0.0175, 0.004), (0.012, 0.009), (0.0085, 0.02), (0.0105, 0.025), (0.0135, 0.027), (0.0, 0.028)], (x, y, z), m)
        P("sphere", (x, y, z + 0.0365), (0.021, 0.021, 0.021), m)

    def king(i, j, m, queen=False):
        x, y, z = sqpos(i, j)
        lathe([(0, 0), (0.019, 0), (0.02, 0.005), (0.0135, 0.012), (0.009, 0.034), (0.0125, 0.045), (0.0175, 0.05), (0.016, 0.056), (0.0, 0.058)], (x, y, z), m)
        if queen:
            P("sphere", (x, y, z + 0.0655), (0.017, 0.017, 0.017), m)
            P("sphere", (x, y, z + 0.0765), (0.008, 0.008, 0.008), C["M"]["gold"])
        else:
            P("cube", (x, y, z + 0.071), (0.005, 0.005, 0.02), m, bevel=0.0007)
            P("cube", (x, y, z + 0.0715), (0.015, 0.005, 0.005), m, bevel=0.0007)
            P("sphere", (x, y, z + 0.0615), (0.015, 0.015, 0.015), m)

    def rook(i, j, m):
        x, y, z = sqpos(i, j)
        lathe([(0, 0), (0.0175, 0), (0.0185, 0.005), (0.0125, 0.012), (0.0115, 0.032), (0.0165, 0.036), (0.0165, 0.044), (0.0, 0.044)], (x, y, z), m)
        for k in range(6):
            a = k * TAU / 6
            P("cube", (x + 0.0125 * math.cos(a), y + 0.0125 * math.sin(a), z + 0.048), (0.007, 0.007, 0.008), m, rot=(0, 0, a))

    W_, B_ = M["ivory"], M["ebony"]
    king(3, 1, W_)
    king(4, 1, W_, True)
    pawn(2, 2, W_)
    pawn(3, 2, W_)
    pawn(4, 3, W_)
    rook(1, 0, W_)
    pawn(5, 2, W_)
    king(4, 6, B_)
    king(3, 6, B_, True)
    pawn(3, 5, B_)
    pawn(4, 5, B_)
    rook(6, 7, B_)
    pawn(2, 4, B_)
    return dict(focus=Vector((0.0, -0.02, 0.05)), size=0.26)


def sc_phone(C):
    M, rng = C["M"], C["rng"]
    phone((0, 0, 0), 0.35, C)
    notebook((0.17, 0.05, 0), -0.4, C)
    pen((0.17, 0.05, 0), -0.4 + 1.0, C, z=0.018)
    cup((-0.2, 0.12, 0), C, 2)
    coin_stack((0.06, -0.15), 7, C, rng)
    return dict(focus=Vector((0.0, 0.0, 0.01)), size=0.4)


def sc_bulb(C):
    M, rng = C["M"], C["rng"]
    cols = [M["accent"], M["ivory"], M["leather"]]
    for i in range(3):
        P("cube", (0, 0, 0.018 + i * 0.036), (0.2 - i * 0.012, 0.14, 0.034), cols[i], rot=(0, 0, 0.15 * (i - 1)), bevel=0.002)
    z0 = 0.108
    lathe([(0.0135, 0), (0.0145, 0.02), (0.021, 0.035), (0.03, 0.05), (0.037, 0.07), (0.04, 0.09), (0.037, 0.11), (0.028, 0.125), (0.015, 0.133), (0.0, 0.135)], (0, 0, z0 + 0.026), M["glass"])
    P("cyl", (0, 0, z0 + 0.012), (0.027, 0.027, 0.024), M["gold"], bevel=0.0006)
    for k in range(4):
        P("torus", (0, 0, z0 + 0.004 + k * 0.005), (0.027, 0.027, 0.027), M["gold"], minor=0.1)
    em = flat("fil", (1, .7, .3), 0.3, emit=(1.0, 0.62, 0.22), es=60)
    P("torus", (0, 0, z0 + 0.06), (0.018, 0.018, 0.018), em, rot=(math.pi / 2, 0, 0), minor=0.05)
    P("cyl", (-0.008, 0, z0 + 0.045), (0.001, 0.001, 0.035), M["steel"])
    P("cyl", (0.008, 0, z0 + 0.045), (0.001, 0.001, 0.035), M["steel"])
    ld = bpy.data.lights.new("bulb", "POINT")
    ld.energy = 18
    ld.color = (1, 0.7, 0.4)
    ld.shadow_soft_size = 0.01
    ob = bpy.data.objects.new("bulb", ld)
    ob.location = (0, 0, z0 + 0.06)
    bpy.context.scene.collection.objects.link(ob)
    return dict(focus=Vector((0, 0, 0.17)), size=0.22)


def sc_stairs(C):
    M, rng = C["M"], C["rng"]
    for i in range(7):
        h = 0.03 * (i + 1)
        P("cube", (0, i * 0.075, h / 2), (0.22, 0.075, h), M["gold"] if i == 6 else M["white"], bevel=0.0015)
    P("sphere", (0, 6 * 0.075, 0.21 + 0.026), (0.052, 0.052, 0.052), M["accent"])
    P("cyl", (0.06, 6 * 0.075, 0.21 + 0.04), (0.003, 0.003, 0.08), M["steel"])
    P("cube", (0.075, 6 * 0.075, 0.21 + 0.068), (0.03, 0.0015, 0.02), M["accent"])
    return dict(focus=Vector((0, 0.2, 0.12)), size=0.42)


def sc_calculator(C):
    M, rng = C["M"], C["rng"]
    g = group((0, 0, 0), 0.3)
    P("cube", (0, 0, 0.007), (0.105, 0.165, 0.014), M["black"], bevel=0.004, parent=g)
    disp = flat("disp", (0.1, 0.18, 0.14), 0.2, emit=(0.35, 0.8, 0.6), es=1.2)
    P("cube", (0, 0.058, 0.0145), (0.088, 0.03, 0.001), disp, parent=g)
    for r in range(5):
        for c in range(4):
            m = M["accent"] if c == 3 else (M["steel"] if r == 0 else M["white"])
            P("cube", (-0.034 + c * 0.0225, 0.022 - r * 0.0205, 0.0163), (0.0195, 0.0165, 0.0045), m, bevel=0.0012, parent=g)
    pen((0.12, -0.02, 0), 1.2, C, body=M["gold"])
    coin_stack((-0.13, -0.05), 4, C, C["rng"])
    return dict(focus=Vector((0.0, 0.0, 0.01)), size=0.34)


def sc_gears(C):
    M, rng = C["M"], C["rng"]
    N, rp, th = 18, 0.07, 0.02
    r_root, r_tip = 0.064, 0.078
    cz = r_tip
    pos = [(-0.08, cz, 0), (0.06, cz, 1), (0.06 + 2 * rp * math.cos(math.radians(50)), cz + 2 * rp * math.sin(math.radians(50)), 0)]
    mats = [M["gold"], M["steel"], M["accent"]]
    for k, (x, z, ph_) in enumerate(pos):
        off = (math.pi / N) if ph_ else 0.0
        v, f = gear_mesh(N, r_root, r_tip, th, off)
        mesh(v, f, (x, 0, z), mats[k], rot=(math.pi / 2, 0, 0))
        P("cyl", (x, 0, z), (0.026, 0.026, th + 0.004), M["black"], rot=(math.pi / 2, 0, 0), bevel=0.001)
        P("sphere", (x, -(th / 2 + 0.003), z), (0.014, 0.014, 0.008), M["steel"], rot=(math.pi / 2, 0, 0))
    return dict(focus=Vector((0.06, 0, 0.12)), size=0.36)


def sc_paper_plane(C):
    M, rng = C["M"], C["rng"]
    v = [(0.12, 0, 0), (-0.08, -0.075, 0.012), (-0.08, 0.075, 0.012), (-0.08, 0, -0.035), (-0.08, 0, 0.004)]
    f = [(0, 1, 4), (0, 4, 2), (0, 3, 1), (0, 2, 3), (1, 3, 4), (2, 4, 3)]
    mesh(v, f, (0.0, 0.0, 0.13), M["white"], rot=(math.radians(8), math.radians(-14), math.radians(25)), thick=0.0007)
    tex = bpy.data.textures.new("crumple", "CLOUDS")
    tex.noise_scale = 0.35
    for k, (x, y) in enumerate([(-0.12, -0.04), (-0.17, 0.06), (-0.06, 0.1)]):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=0.03 + 0.004 * k, location=(x, y, 0.028))
        ob = bpy.context.active_object
        ob.data.materials.append(M["white"])
        md = ob.modifiers.new("d", "DISPLACE")
        md.texture = tex
        md.strength = 0.016
    return dict(focus=Vector((0.0, 0, 0.1)), size=0.34)


def sc_watch(C):
    M, rng = C["M"], C["rng"]
    z = 0.0055
    P("cyl", (0, 0, z + 0.006), (0.043, 0.043, 0.012), M["steel"], bevel=0.0009)
    P("torus", (0, 0, z + 0.0122), (0.04, 0.04, 0.04), M["gold"], minor=0.06)
    face = flat("face", (0.04, 0.06, 0.12), 0.3) if rng.random() < 0.5 else M["ivory"]
    P("cyl", (0, 0, z + 0.0123), (0.037, 0.037, 0.0006), face)
    P("cyl", (0, 0, z + 0.0127), (0.0375, 0.0375, 0.0004), M["glass"])
    for k in range(12):
        a = k * TAU / 12
        P("cube", (0.0155 * math.cos(a), 0.0155 * math.sin(a), z + 0.0127), (0.0015 if k % 3 else 0.0025, 0.0012, 0.0004), M["gold"], rot=(0, 0, a))
    P("cube", (0.004, 0.002, z + 0.0129), (0.016, 0.0016, 0.0005), M["gold"], rot=(0, 0, 0.9))
    P("cube", (-0.002, 0.006, z + 0.013), (0.022, 0.0012, 0.0005), M["gold"], rot=(0, 0, 2.0))
    P("cyl", (0.0225, 0, z + 0.006), (0.004, 0.004, 0.005), M["gold"], rot=(0, math.pi / 2, 0))
    P("cube", (0.075, 0, 0.003), (0.09, 0.0215, 0.006), M["leather"], rot=(0, 0.04, 0.05), bevel=0.001)
    P("cube", (-0.075, 0, 0.003), (0.09, 0.0215, 0.006), M["leather"], rot=(0, -0.04, -0.07), bevel=0.001)
    P("cube", (-0.125, 0.004, 0.006), (0.014, 0.025, 0.003), M["steel"], rot=(0, 0, -0.07), bevel=0.0007)
    pen((-0.08, -0.12, 0), 0.15, C, body=M["black"])
    return dict(focus=Vector((0.0, 0, 0.012)), size=0.3)


def sc_briefcase(C):
    M, rng = C["M"], C["rng"]
    lm = C["leather_tex"] or M["leather"]
    P("cube", (0, 0, 0.15), (0.42, 0.12, 0.30), lm, bevel=0.012)
    P("cube", (0, -0.0605, 0.2), (0.4, 0.002, 0.015), M["gold2"])
    for x in (-0.12, 0.12):
        P("cube", (x, -0.063, 0.2), (0.045, 0.008, 0.03), M["gold"], bevel=0.002)
    P("cube", (0, -0.063, 0.255), (0.05, 0.006, 0.02), M["gold"], bevel=0.002)
    P("torus", (0, 0, 0.30), (0.16, 0.16, 0.16), M["black"], rot=(math.pi / 2, 0, 0), minor=0.06)
    for x in (-0.19, 0.19):
        for z in (0.02, 0.28):
            P("sphere", (x, -0.058, z), (0.018, 0.018, 0.018), M["gold"])
    pen((0.31, -0.12, 0), 1.0, C, body=M["gold"])
    notebook((0.3, 0.02, 0), 0.4, C)
    return dict(focus=Vector((0.0, 0, 0.17)), size=0.62)


def sc_skyscraper(C):
    rng, pal = C["rng"], C["pal"]
    col, rough = draw.facade(rng, (0.55, 0.68, 0.76))
    ci, ri = make_image("fac_c", col), make_image("fac_r", rough)
    ri.colorspace_settings.name = "Non-Color"

    def fac_mat(tint):
        m = bpy.data.materials.new("facade")
        m.use_nodes = True
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1 / 3.0, 1 / 3.0, 1 / 3.9)
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
        tcol = nt.nodes.new("ShaderNodeTexImage")
        tcol.image = ci
        tcol.projection = "BOX"
        tcol.projection_blend = 0.0
        trg = nt.nodes.new("ShaderNodeTexImage")
        trg.image = ri
        trg.projection = "BOX"
        trg.projection_blend = 0.0
        for t in (tcol, trg):
            nt.links.new(mp.outputs["Vector"], t.inputs["Vector"])
        mix = nt.nodes.new("ShaderNodeMixRGB")
        mix.blend_type = "MULTIPLY"
        mix.inputs["Fac"].default_value = 1.0
        mix.inputs["Color2"].default_value = (*tint, 1)
        nt.links.new(tcol.outputs["Color"], mix.inputs["Color1"])
        nt.links.new(mix.outputs["Color"], b.inputs["Base Color"])
        nt.links.new(trg.outputs["Color"], b.inputs["Roughness"])
        set_in(b, ["Metallic"], 0.95)
        return m

    tints = [(1, 1, 1), (0.85, 0.95, 1.0), (1.0, 0.92, 0.85), (0.8, 0.9, 0.95)]
    P("cube", (0, 40, -0.05), (400, 400, 0.1), flat("ground", (0.2, 0.2, 0.21), 0.5, coat=0.3))
    for i in range(8):
        x = (i - 3.5) * rng.uniform(16, 22)
        y = 18 + rng.uniform(0, 55)
        w, d, h = rng.uniform(14, 24), rng.uniform(14, 24), rng.uniform(80, 190)
        P("cube", (x, y, h / 2), (w, d, h), fac_mat(rng.choice(tints)), bevel=0.15)
    return dict(focus=Vector((0, 40, 50)), size=60,
                cam=dict(pos=Vector((rng.uniform(-6, 6), -8, 1.6)), look=Vector((rng.uniform(-8, 8), 34, rng.uniform(55, 80))), lens=rng.choice([18, 20, 24])))


SCENE_FN = {"laptop": sc_laptop, "coffee_notebook": sc_coffee_notebook, "coins": sc_coins, "contract": sc_contract,
            "chess": sc_chess, "skyscraper": sc_skyscraper, "phone": sc_phone, "bulb": sc_bulb, "stairs": sc_stairs,
            "calculator": sc_calculator, "gears": sc_gears, "paper_plane": sc_paper_plane, "watch": sc_watch,
            "briefcase": sc_briefcase}


# ------------------------------------------------------------------ backdrop / lights / world / camera
def aim(ob, target):
    d = Vector(target) - ob.location
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def add_light(kind, name, loc, target, energy, size=1.0, size_y=None, color=(1, 1, 1)):
    ld = bpy.data.lights.new(name, kind)
    ld.color = color
    if kind == "AREA":
        ld.shape = "RECTANGLE"
        ld.size = size
        ld.size_y = size_y or size
        ld.energy = energy
    else:
        ld.energy = energy
        ld.angle = math.radians(0.8)
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    bpy.context.scene.collection.objects.link(ob)
    aim(ob, target)
    return ob


def build_backdrop(shot, focus, size, C):
    kind = "window" if shot["light"] == "sun_blinds" else shot["wall"]
    wd = max(1.0, size * 2.4)
    wy = focus.y + wd
    fl = C["floor"]
    P("cube", (focus.x, focus.y, -0.05), (40, 40, 0.1), fl)
    wm = C["wallmat"]
    if kind != "window":
        P("cube", (focus.x, wy + 0.1, 3.0), (40, 0.2, 6.5), wm)
        return None
    sun_pos = Vector((focus.x - 3.0, focus.y + wd + 4.0, focus.z + 3.4))
    t = (sun_pos.y - wy) / (sun_pos.y - focus.y)
    hit = sun_pos + (focus - sun_pos) * t
    w, h = 3.6, 2.2
    z0 = max(0.05, hit.z - h / 2)
    z1 = z0 + h
    x0, x1 = hit.x - w / 2, hit.x + w / 2
    L, R_ = focus.x - 20, focus.x + 20
    P("cube", ((L + x0) / 2, wy, 3.2), (x0 - L, 0.2, 6.4), wm)
    P("cube", ((x1 + R_) / 2, wy, 3.2), (R_ - x1, 0.2, 6.4), wm)
    P("cube", (hit.x, wy, z0 / 2), (w, 0.2, z0), wm)
    P("cube", (hit.x, wy, (z1 + 6.4) / 2), (w, 0.2, 6.4 - z1), wm)
    slat = flat("slat", (0.86, 0.84, 0.8), 0.6)
    n = int((z1 - z0) / 0.085)
    for i in range(n):
        P("cube", (hit.x, wy - 0.06, z0 + 0.04 + i * 0.085), (w, 0.012, 0.05), slat, rot=(math.radians(28), 0, 0))
    return sun_pos


def build_lights(shot, focus, size, sun_pos, rng):
    sf = max(1.0, size / 0.4)
    f = Vector(focus)
    p = shot["light"]
    if p == "softbox":
        add_light("AREA", "key", f + Vector((-2.4, -2.2, 2.6)) * sf, f, 230 * sf * sf, 1.5 * sf, 1.5 * sf, (1.0, 0.97, 0.92))
        add_light("AREA", "fill", f + Vector((3.0, -2.4, 1.3)) * sf, f, 80 * sf * sf, 2.2 * sf, 2.2 * sf)
        add_light("AREA", "top", f + Vector((0, 0.2, 3.2)) * sf, f, 60 * sf * sf, 2.0 * sf, 2.0 * sf)
        return 0.8
    if p == "rim":
        add_light("AREA", "rimL", f + Vector((-2.4, 1.2, 1.6)) * sf, f, 280 * sf * sf, 0.5 * sf, 2.6 * sf, (1.0, 0.9, 0.8))
        add_light("AREA", "rimR", f + Vector((2.4, 1.2, 1.6)) * sf, f, 280 * sf * sf, 0.5 * sf, 2.6 * sf, (0.85, 0.92, 1.0))
        add_light("AREA", "front", f + Vector((0.4, -3.0, 1.8)) * sf, f, 130 * sf * sf, 2.4 * sf, 2.4 * sf)
        return 0.6
    if p == "hdri":
        add_light("AREA", "fill", f + Vector((2.0, -2.5, 1.6)) * sf, f, 40 * sf * sf, 2.0 * sf, 2.0 * sf)
        return 1.8
    if p == "sun_blinds":
        s = add_light("SUN", "sun", sun_pos, f, 5.0, color=(1.0, 0.88, 0.7))
        add_light("AREA", "bounce", f + Vector((2.0, -2.4, 0.8)) * sf, f, 60 * sf * sf, 2.2 * sf, 2.2 * sf, (1.0, 0.95, 0.9))
        return 1.0
    add_light("SUN", "sun", Vector((-30, -40, 60)), Vector((0, 30, 20)), 3.5, color=(1.0, 0.93, 0.82))
    return 1.0


def build_world(shot, strength, rng, show_hdri, hide_color):
    scene = bpy.context.scene
    w = bpy.data.worlds.new("W")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    kind = "sky" if shot["light"] in ("sun_blinds", "sky") else "studio"
    path = None
    try:
        if kind == "studio":
            hid = ph.search("hdris", ["studio", "indoor"], rng, must=["studio"]) or ph.search("hdris", ["indoor"], rng, must=["indoor"])
        else:
            hid = ph.search("hdris", ["sunrise-sunset", "clear", "sunny", "morning", "midday", "afternoon", "skies"], rng, must=["skies", "outdoor"])
        path = ph.hdri_path(hid) if hid else None
        print("  hdri:", hid)
    except Exception as e:
        print("  hdri failed:", e)
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = strength
    if path:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Rotation"].default_value[2] = rng.uniform(0, TAU)
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(path)
        nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
        nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    else:
        try:
            sk = nt.nodes.new("ShaderNodeTexSky")
            sk.sky_type = "NISHITA"
            sk.sun_elevation = math.radians(28)
            nt.links.new(sk.outputs["Color"], bg.inputs["Color"])
        except Exception:
            bg.inputs["Color"].default_value = (0.7, 0.8, 0.95, 1)
    if show_hdri or hide_color is None:
        nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    else:
        lp = nt.nodes.new("ShaderNodeLightPath")
        bg2 = nt.nodes.new("ShaderNodeBackground")
        bg2.inputs["Color"].default_value = (*hide_color, 1)
        bg2.inputs["Strength"].default_value = 1.0
        mx = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(lp.outputs["Is Camera Ray"], mx.inputs["Fac"])
        nt.links.new(bg.outputs["Background"], mx.inputs[1])
        nt.links.new(bg2.outputs["Background"], mx.inputs[2])
        nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])


ANG = {"front": (0, 10), "three_quarter": (-32, 22), "three_quarter_r": (32, 24), "high": (-15, 46),
       "low": (22, 6), "top": (0, 76), "macro_low": (-38, 9)}


def build_camera(shot, focus, size, cam_override):
    scene = bpy.context.scene
    cd = bpy.data.cameras.new("cam")
    cd.sensor_width = 36
    cd.clip_start = 0.01
    cd.clip_end = 2000
    cam = bpy.data.objects.new("cam", cd)
    bpy.context.scene.collection.objects.link(cam)
    scene.camera = cam
    if cam_override:
        cd.lens = cam_override["lens"]
        cam.location = cam_override["pos"]
        aim(cam, cam_override["look"])
        cd.dof.use_dof = False
        if shot["copy"] == "top":
            cd.shift_y = -0.12
        return
    cd.lens = shot["lens"]
    hf = 2 * math.atan(36 / (2 * cd.lens))
    width = size * (3.3 if shot["copy"] != "none" else 2.0)
    d = width / (2 * math.tan(hf / 2))
    az, el = [math.radians(v) for v in ANG[shot["angle"]]]
    cam.location = focus + d * Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
    aim(cam, focus)
    cd.shift_x = {"right": 0.21, "left": -0.21}.get(shot["copy"], 0.0)
    cd.shift_y = 0.14 if shot["copy"] == "top" else 0.0
    emp = bpy.data.objects.new("focus", None)
    emp.location = focus
    bpy.context.scene.collection.objects.link(emp)
    cd.dof.use_dof = True
    cd.dof.focus_object = emp
    cd.dof.aperture_fstop = shot["fstop"]


# ------------------------------------------------------------------ render
def setup_render(args):
    scene = bpy.context.scene
    r = scene.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = args.width, args.height, 100
    r.image_settings.file_format = "PNG"
    r.image_settings.color_depth = "8"
    cy = scene.cycles
    cy.device = "CPU"
    cy.samples = args.samples
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.015
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    cy.max_bounces = 10
    cy.glossy_bounces = 6
    cy.transmission_bounces = 8
    cy.sample_clamp_indirect = 8.0
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Punchy"
    except Exception:
        try:
            scene.view_settings.view_transform = "Filmic"
            scene.view_settings.look = "Medium High Contrast"
        except Exception:
            pass


def setup_glow(scene, on=True):
    try:
        scene.use_nodes = on
        if not on:
            return
        nt = scene.node_tree
        nt.nodes.clear()
        rl = nt.nodes.new("CompositorNodeRLayers")
        gl = nt.nodes.new("CompositorNodeGlare")
        gl.glare_type = "FOG_GLOW"
        gl.quality = "HIGH"
        gl.threshold = 0.9
        gl.mix = -0.85
        co = nt.nodes.new("CompositorNodeComposite")
        nt.links.new(rl.outputs["Image"], gl.inputs["Image"])
        nt.links.new(gl.outputs["Image"], co.inputs["Image"])
    except Exception as e:
        print("  glow skipped:", e)


def auto_expose(scene, tmp, target=0.60):
    """Quick low-res probe renders so every image lands bright (high-key) instead of guessing light power."""
    r, cy = scene.render, scene.cycles
    saved = (r.resolution_x, r.resolution_y, r.resolution_percentage, cy.samples, cy.use_denoising, r.filepath)
    r.resolution_x, r.resolution_y, r.resolution_percentage = 320, 180, 100
    cy.samples, cy.use_denoising = 16, False
    setup_glow(scene, False)
    scene.view_settings.exposure = 0.0
    for _ in range(3):
        r.filepath = tmp
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(tmp)
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        bpy.data.images.remove(img)
        mean = float(np.clip(px.reshape(-1, 4)[:, :3], 0, 1).mean())
        lin, tl = max(mean, 1e-3) ** 2.2, target ** 2.2
        scene.view_settings.exposure = max(-3.0, min(3.0, scene.view_settings.exposure + math.log2(tl / lin) * 0.55))
        print(f"  probe mean={mean:.2f} exposure={scene.view_settings.exposure:.2f}")
    r.resolution_x, r.resolution_y, r.resolution_percentage, cy.samples, cy.use_denoising, r.filepath = saved
    setup_glow(scene, True)


def make_shot(shot, args):
    ph.RES[0] = args.res
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    rng = random.Random(shot["seed"])
    print(f"== shot {shot['idx']:03d} {shot['scene']} light={shot['light']} copy={shot['copy']} surface={shot['surface']}")
    C = dict(rng=rng, pal=shot["pal"], M=build_materials(shot["pal"], rng))
    C["floor"] = surface_mat(shot["surface"], rng, shot["pal"])
    C["wallmat"] = wall_mat(shot["wall"], rng, shot["pal"])
    C["leather_tex"] = surface_mat("leather", rng, shot["pal"]) if shot["scene"] == "briefcase" else None
    C["screen"] = image_mat("screen", make_image("dash", draw.dashboard(rng, manifest.PALS[shot["pal"]][1], dark=rng.random() < 0.5)), True, 0.8)
    res = SCENE_FN[shot["scene"]](C)
    focus, size = res["focus"], res["size"]
    sun_pos = None
    if shot["scene"] != "skyscraper":
        sun_pos = build_backdrop(shot, focus, size, C)
    strength = build_lights(shot, focus, size, sun_pos or Vector((-3, 6, 4)), rng)
    show_hdri = shot["scene"] == "skyscraper" or shot["light"] == "sun_blinds"
    hide = manifest.PALS[shot["pal"]][2]
    build_world(shot, strength, rng, show_hdri, hide)
    build_camera(shot, focus, size, res.get("cam"))
    setup_render(args)
    os.makedirs(args.out, exist_ok=True)
    name = f"biz_{shot['idx']:03d}_{shot['scene']}_{shot['light']}" + ("" if shot["copy"] == "none" else f"_copyspace-{shot['copy']}")
    auto_expose(scene, os.path.join(args.out, "_probe.png"))
    scene.render.filepath = os.path.join(args.out, name + ".png")
    bpy.ops.render.render(write_still=True)
    json.dump(dict(shot, file=name + ".png", exposure=scene.view_settings.exposure), open(os.path.join(args.out, name + ".json"), "w"), indent=1)
    try:
        os.remove(os.path.join(args.out, "_probe.png"))
    except Exception:
        pass
    print("  done ->", name)
