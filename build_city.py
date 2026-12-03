"""
Builds and renders an outdoor European-style city street in Blender (Cycles),
using CC0 assets pulled live from the Poly Haven public API (api.polyhaven.com).

Run headless:
  blender -b -noaudio -P build_city.py -- --out render/city.png --width 1920 --height 1080 --samples 96

Assets (HDRI sky + PBR textures) are looked up by ID first; if an ID no longer
exists, the script searches the Poly Haven category and uses the most-downloaded match.
"""
import bpy, bmesh, sys, os, json, math, random, argparse, urllib.request, urllib.error
from mathutils import Vector

# ----------------------------------------------------------------- args
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--out", default="render/city.png")
ap.add_argument("--width", type=int, default=1920)
ap.add_argument("--height", type=int, default=1080)
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--res", default="2k", help="texture/HDRI resolution: 1k, 2k, 4k")
ap.add_argument("--hdri", default="", help="force a specific Poly Haven HDRI id")
ap.add_argument("--hdri-rot", type=float, default=0.0, help="rotate sky (degrees) to move the sun")
ap.add_argument("--seed", type=int, default=7)
args = ap.parse_args(argv)
random.seed(args.seed)

API = "https://api.polyhaven.com"
HEAD = {"User-Agent": "github-actions-city-render/1.0"}
CACHE = os.path.join(os.getcwd(), "assets_cache")
os.makedirs(CACHE, exist_ok=True)


# ----------------------------------------------------------------- Poly Haven API
def get_json(path):
    req = urllib.request.Request(API + path, headers=HEAD)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def download(url, name):
    dest = os.path.join(CACHE, name)
    if not os.path.exists(dest):
        print("  downloading", url)
        req = urllib.request.Request(url, headers=HEAD)
        with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
            f.write(r.read())
    return dest


def find_asset(kind, candidates, category):
    """Return a valid asset id: first existing candidate, else most downloaded in category."""
    for c in candidates:
        try:
            get_json(f"/info/{c}")
            print(f"[{kind}] using '{c}'")
            return c
        except Exception:
            print(f"[{kind}] '{c}' not found, trying next")
    assets = get_json(f"/assets?t={kind}&c={category}")
    best = max(assets.items(), key=lambda kv: kv[1].get("download_count", 0))[0]
    print(f"[{kind}] fallback from category '{category}': '{best}'")
    return best


def pick_res(entry, want):
    for r in [want, "2k", "1k", "4k", "8k"]:
        if r in entry:
            return r
    return list(entry.keys())[0]


def pick_fmt(d, prefs):
    for p in prefs:
        if p in d:
            return d[p]["url"], p
    k = list(d.keys())[0]
    return d[k]["url"], k


def fetch_texture(tex_id):
    files = get_json(f"/files/{tex_id}")
    out = {}
    for key, tag in [("Diffuse", "diff"), ("Rough", "rough"), ("Displacement", "disp")]:
        if key in files:
            r = pick_res(files[key], args.res)
            url, ext = pick_fmt(files[key][r], ["jpg", "png"])
            out[tag] = download(url, f"{tex_id}_{tag}_{r}.{ext}")
    return out


def fetch_hdri(hdri_id):
    files = get_json(f"/files/{hdri_id}")["hdri"]
    r = pick_res(files, args.res)
    url, ext = pick_fmt(files[r], ["hdr", "exr"])
    return download(url, f"{hdri_id}_{r}.{ext}")


# ----------------------------------------------------------------- scene setup
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
coll = scene.collection


def set_in(node, names, value):
    for n in names:
        if n in node.inputs:
            node.inputs[n].default_value = value
            return True
    return False


def flat_mat(name, color, rough=0.5, metallic=0.0, emit=None, emit_strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    set_in(b, ["Base Color"], (*color, 1))
    set_in(b, ["Roughness"], rough)
    set_in(b, ["Metallic"], metallic)
    if emit:
        set_in(b, ["Emission Color", "Emission"], (*emit, 1))
        set_in(b, ["Emission Strength"], emit_strength)
    return m


def pbr_mat(name, tex_id, tile_m, tint=(1, 1, 1), bump=0.6):
    """Box-projected PBR material (no UVs needed, so any dimension tiles correctly)."""
    t = fetch_texture(tex_id)
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / tile_m,) * 3
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    def img(path, noncolor):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = bpy.data.images.load(path)
        n.projection = "BOX"
        n.projection_blend = 0.2
        if noncolor:
            n.image.colorspace_settings.name = "Non-Color"
        nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        return n

    if "diff" in t:
        d = img(t["diff"], False)
        if tuple(tint) != (1, 1, 1):
            mix = nt.nodes.new("ShaderNodeMixRGB")
            mix.blend_type = "MULTIPLY"
            mix.inputs["Fac"].default_value = 1.0
            mix.inputs["Color2"].default_value = (*tint, 1)
            nt.links.new(d.outputs["Color"], mix.inputs["Color1"])
            nt.links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(d.outputs["Color"], bsdf.inputs["Base Color"])
    if "rough" in t:
        r = img(t["rough"], True)
        nt.links.new(r.outputs["Color"], bsdf.inputs["Roughness"])
    if "disp" in t:
        h = img(t["disp"], True)
        bn = nt.nodes.new("ShaderNodeBump")
        bn.inputs["Strength"].default_value = bump
        bn.inputs["Distance"].default_value = 0.05
        nt.links.new(h.outputs["Color"], bn.inputs["Height"])
        nt.links.new(bn.outputs["Normal"], bsdf.inputs["Normal"])
    return m


# ----------------------------------------------------------------- geometry helpers
def mesh_obj(name, verts, faces, mat, loc=(0, 0, 0)):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    coll.objects.link(ob)
    if mat:
        ob.data.materials.append(mat)
    return ob


BOX_F = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def box(name, sx, sy, sz, loc, mat):
    x, y, z = sx / 2, sy / 2, sz / 2
    v = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z), (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    return mesh_obj(name, v, BOX_F, mat, loc)


def gable_roof(name, depth, length, height, base_z, loc_xy, mat):
    hx, hy = depth / 2 + 0.35, length / 2 + 0.1
    v = [(-hx, -hy, 0), (hx, -hy, 0), (0, -hy, height), (-hx, hy, 0), (hx, hy, 0), (0, hy, height)]
    f = [(0, 1, 2), (3, 5, 4), (0, 2, 5, 3), (1, 4, 5, 2), (0, 3, 4, 1)]
    return mesh_obj(name, v, f, mat, (loc_xy[0], loc_xy[1], base_z))


def pyramid(name, w, h, loc, mat):
    x = w / 2
    v = [(-x, -x, 0), (x, -x, 0), (x, x, 0), (-x, x, 0), (0, 0, h)]
    f = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (0, 3, 2, 1)]
    return mesh_obj(name, v, f, mat, loc)


# ----------------------------------------------------------------- assets
print("== Looking up Poly Haven assets ==")
hdri_id = args.hdri or find_asset(
    "hdris",
    ["kloofendal_48d_partly_cloudy_puresky", "evening_road_01_puresky", "venice_sunset", "golden_gate_hills"],
    "skies",
)
cobble_id = find_asset("textures", ["cobblestone_floor_01", "cobblestone_floor_04", "cobblestone_pavement"], "floor")
brick_id = find_asset("textures", ["red_brick_03", "brick_wall_001", "red_brick"], "brick")
plaster_id = find_asset("textures", ["beige_wall_001", "painted_plaster_wall", "plastered_wall"], "plaster")
roof_id = find_asset("textures", ["roof_tiles_14", "roof_07", "roof_tiles"], "roofing")
paving_id = find_asset("textures", ["concrete_pavement", "gray_paving_stones", "concrete_floor_worn_001"], "concrete")

M = {}
M["cobble"] = pbr_mat("cobble", cobble_id, 1.6, bump=1.0)
M["paving"] = pbr_mat("paving", paving_id, 2.0, bump=0.5)
M["brick"] = pbr_mat("brick", brick_id, 2.0, bump=0.8)
M["roof"] = pbr_mat("roof", roof_id, 2.0, bump=1.0)
M["plaster"] = [
    pbr_mat("plaster_a", plaster_id, 2.5, (1.0, 0.95, 0.85), 0.3),
    pbr_mat("plaster_b", plaster_id, 2.5, (0.95, 0.85, 0.75), 0.3),
    pbr_mat("plaster_c", plaster_id, 2.5, (0.88, 0.90, 0.92), 0.3),
]
M["frame"] = flat_mat("frame", (0.82, 0.80, 0.74), 0.55)
M["door"] = flat_mat("door", (0.10, 0.06, 0.04), 0.45)
M["glass_dark"] = flat_mat("glass_dark", (0.02, 0.03, 0.045), 0.05, 0.2)
M["glass_lit"] = flat_mat("glass_lit", (0.9, 0.6, 0.3), 0.3, 0.0, (1.0, 0.62, 0.25), 6.0)
M["metal"] = flat_mat("metal", (0.03, 0.03, 0.03), 0.4, 0.85)
M["lamp"] = flat_mat("lamp", (1, 0.8, 0.5), 0.3, 0.0, (1.0, 0.7, 0.35), 40.0)

# ----------------------------------------------------------------- ground
STREET_HALF = 5.0     # carriageway half-width
WALK_OUT = 8.0        # sidewalk outer edge
Y0, Y1 = -45.0, 95.0  # street extents

box("ground", 400, 400, 0.2, (0, 40, -0.1), M["cobble"])
for s in (-1, 1):
    box(f"sidewalk_{s}", WALK_OUT - STREET_HALF, Y1 - Y0 + 40, 0.16,
        (s * (STREET_HALF + WALK_OUT) / 2, (Y0 + Y1) / 2, 0.08), M["paving"])

# ----------------------------------------------------------------- buildings
DEPTH = 12.0
FLOOR_H = 3.3


def add_windows(side, yc, w, floors, door_idx, bid):
    cols = max(2, int(w / 3.1))
    sp = w / cols
    xf = side * WALK_OUT - side * 0.05  # toward the street
    for fl in range(floors):
        base = 0.16 if fl == 0 else 0.16 + 3.8 + (fl - 1) * FLOOR_H
        for i in range(cols):
            y = yc - w / 2 + sp * (i + 0.5)
            if fl == 0 and i == door_idx:
                box(f"door_{bid}", 0.14, 1.5, 2.7, (xf, y, base + 1.35), M["door"])
                box(f"doorframe_{bid}", 0.10, 1.75, 2.9, (xf + side * 0.03, y, base + 1.45), M["frame"])
                continue
            zc = base + (2.0 if fl == 0 else 1.75)
            wh = 1.7 if fl == 0 else 1.55
            box(f"fr_{bid}_{fl}_{i}", 0.12, 1.35, wh + 0.2, (xf, y, zc), M["frame"])
            lit = random.random() < 0.28
            box(f"gl_{bid}_{fl}_{i}", 0.12, 1.05, wh - 0.1, (xf - side * 0.045, y, zc),
                M["glass_lit"] if lit else M["glass_dark"])
            box(f"sill_{bid}_{fl}_{i}", 0.3, 1.55, 0.1, (xf - side * 0.1, y, zc - wh / 2 - 0.1), M["frame"])


bid = 0
for side in (-1, 1):
    y = Y0
    while y < Y1:
        w = random.uniform(7.5, 12.5)
        floors = random.choice([3, 4, 4, 5])
        h = 3.8 + (floors - 1) * FLOOR_H
        yc = y + w / 2
        mat = M["brick"] if random.random() < 0.3 else random.choice(M["plaster"])
        box(f"bldg_{bid}", DEPTH, w - 0.05, h, (side * (WALK_OUT + DEPTH / 2), yc, 0.16 + h / 2), mat)
        box(f"cornice_{bid}", DEPTH + 0.6, w - 0.05, 0.35, (side * (WALK_OUT + DEPTH / 2 - 0.15), yc, 0.16 + h), M["frame"])
        gable_roof(f"roof_{bid}", DEPTH, w - 0.05, DEPTH * 0.24, 0.16 + h + 0.17,
                   (side * (WALK_OUT + DEPTH / 2), yc), M["roof"])
        if random.random() < 0.7:
            cy = yc + random.uniform(-w / 4, w / 4)
            box(f"chim_{bid}", 0.9, 0.9, 2.4, (side * (WALK_OUT + DEPTH / 2), cy, 0.16 + h + DEPTH * 0.24 + 0.4), M["brick"])
        add_windows(side, yc, w, floors, random.randrange(max(2, int(w / 3.1))), bid)
        bid += 1
        y += w

# focal landmark at the end of the street
tower_mat = M["plaster"][0]
box("tower", 10, 10, 38, (0, 108, 19), tower_mat)
box("tower_belfry", 11, 11, 1.0, (0, 108, 38.5), M["frame"])
pyramid("tower_spire", 12, 16, (0, 108, 39), M["roof"])
box("end_block_l", 40, 14, 20, (-28, 106, 10), M["brick"])
box("end_block_r", 40, 14, 20, (28, 106, 10), M["plaster"][1])

# street lamps
for s in (-1, 1):
    for ly in range(-35, 90, 16):
        x = s * 6.9
        bpy.ops.mesh.primitive_cylinder_add(radius=0.06, depth=4.4, location=(x, ly, 0.16 + 2.2))
        bpy.context.object.data.materials.append(M["metal"])
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.22, segments=24, ring_count=12, location=(x, ly, 0.16 + 4.55))
        bpy.context.object.data.materials.append(M["lamp"])
        bpy.ops.mesh.primitive_cylinder_add(radius=0.14, depth=0.5, location=(x, ly, 0.16 + 0.25))
        bpy.context.object.data.materials.append(M["metal"])

# ----------------------------------------------------------------- sky (HDRI)
world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
wn = world.node_tree.nodes
wl = world.node_tree.links
wn.clear()
tc = wn.new("ShaderNodeTexCoord")
mp = wn.new("ShaderNodeMapping")
mp.inputs["Rotation"].default_value[2] = math.radians(args.hdri_rot)
env = wn.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(fetch_hdri(hdri_id))
bg = wn.new("ShaderNodeBackground")
bg.inputs["Strength"].default_value = 1.0
wo = wn.new("ShaderNodeOutputWorld")
wl.new(tc.outputs["Generated"], mp.inputs["Vector"])
wl.new(mp.outputs["Vector"], env.inputs["Vector"])
wl.new(env.outputs["Color"], bg.inputs["Color"])
wl.new(bg.outputs["Background"], wo.inputs["Surface"])

# ----------------------------------------------------------------- camera
cam_data = bpy.data.cameras.new("Cam")
cam_data.lens = 32
cam_data.sensor_width = 36
cam_data.dof.use_dof = True
cam_data.dof.focus_distance = 38
cam_data.dof.aperture_fstop = 4.0
cam = bpy.data.objects.new("Cam", cam_data)
cam.location = (0.8, -40, 1.65)
cam.rotation_euler = (math.radians(89.0), 0, math.radians(0.3))
coll.objects.link(cam)
scene.camera = cam

# ----------------------------------------------------------------- render settings
r = scene.render
r.engine = "CYCLES"
r.resolution_x, r.resolution_y, r.resolution_percentage = args.width, args.height, 100
r.image_settings.file_format = "PNG"
r.image_settings.color_depth = "8"
cy = scene.cycles
cy.device = "CPU"
cy.samples = args.samples
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.02
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception:
    pass
cy.max_bounces = 8
cy.diffuse_bounces = 4
cy.glossy_bounces = 4
cy.transmission_bounces = 4
cy.sample_clamp_indirect = 10.0
try:
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"
except Exception:
    try:
        scene.view_settings.view_transform = "Filmic"
        scene.view_settings.look = "Medium High Contrast"
    except Exception:
        pass

os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
r.filepath = os.path.abspath(args.out)
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.splitext(args.out)[0] + ".blend"))
print("== Rendering ==")
bpy.ops.render.render(write_still=True)
print("Done ->", r.filepath)
