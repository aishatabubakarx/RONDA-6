"""Poly Haven public API helpers: search the live catalogue, download, build PBR materials."""
import os, json, time, urllib.request
import bpy

API = "https://api.polyhaven.com"
HEAD = {"User-Agent": "business-100-render/1.0"}
CACHE = os.path.join(os.getcwd(), "assets_cache")
os.makedirs(CACHE, exist_ok=True)
RES = ["2k"]  # set by render_batch


def get_json(path, tries=3):
    last = None
    for t in range(tries):
        try:
            req = urllib.request.Request(API + path, headers=HEAD)
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            last = e
            time.sleep(2 * (t + 1))
    raise last


def download(url, name):
    dest = os.path.join(CACHE, name)
    if not os.path.exists(dest):
        for t in range(3):
            try:
                req = urllib.request.Request(url, headers=HEAD)
                with urllib.request.urlopen(req, timeout=300) as r, open(dest + ".part", "wb") as f:
                    f.write(r.read())
                os.replace(dest + ".part", dest)
                break
            except Exception:
                time.sleep(3)
        if not os.path.exists(dest):
            raise RuntimeError("download failed " + url)
    return dest


_lists = {}


def asset_list(kind):
    if kind not in _lists:
        fp = os.path.join(CACHE, f"list_{kind}.json")
        if os.path.exists(fp):
            _lists[kind] = json.load(open(fp))
        else:
            _lists[kind] = get_json(f"/assets?t={kind}")
            json.dump(_lists[kind], open(fp, "w"))
    return _lists[kind]


def search(kind, keywords, rng, must=None, top=4):
    """Pick an asset id from the live catalogue by keyword match (tags/categories/name), weighted by popularity."""
    try:
        items = asset_list(kind)
    except Exception as e:
        print("catalogue unavailable:", e)
        return None
    scored = []
    for aid, info in items.items():
        hay = " ".join([aid, info.get("name", ""), " ".join(info.get("tags", [])), " ".join(info.get("categories", []))]).lower()
        if must and not any(m in hay for m in must):
            continue
        hits = sum(1 for k in keywords if k in hay)
        if hits == 0:
            continue
        scored.append((hits, info.get("download_count", 0), aid))
    scored.sort(reverse=True)
    return rng.choice(scored[:top])[2] if scored else None


def _res(entry):
    for r in [RES[0], "2k", "1k", "4k", "8k"]:
        if r in entry:
            return r
    return list(entry.keys())[0]


def _fmt(d, prefs):
    for p in prefs:
        if p in d:
            return d[p]["url"], p
    k = list(d.keys())[0]
    return d[k]["url"], k


def hdri_path(tex_id):
    files = get_json(f"/files/{tex_id}")["hdri"]
    r = _res(files)
    url, ext = _fmt(files[r], ["hdr", "exr"])
    return download(url, f"{tex_id}_{r}.{ext}")


def pbr(tex_id, tile_m=0.8, tint=None, bump=0.5, name="pbr"):
    """Box-projected PBR material from a Poly Haven texture id. Returns None on any failure."""
    try:
        files = get_json(f"/files/{tex_id}")
        paths = {}
        for key, tag in [("Diffuse", "diff"), ("Rough", "rough"), ("Displacement", "disp"), ("Metal", "metal")]:
            if key in files:
                r = _res(files[key])
                url, ext = _fmt(files[key][r], ["jpg", "png"])
                paths[tag] = download(url, f"{tex_id}_{tag}_{r}.{ext}")
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        b = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1 / tile_m,) * 3
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

        def img(p, noncolor):
            n = nt.nodes.new("ShaderNodeTexImage")
            n.image = bpy.data.images.load(p)
            n.projection = "BOX"
            n.projection_blend = 0.2
            if noncolor:
                n.image.colorspace_settings.name = "Non-Color"
            nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
            return n

        if "diff" in paths:
            d = img(paths["diff"], False)
            if tint:
                mix = nt.nodes.new("ShaderNodeMixRGB")
                mix.blend_type = "MULTIPLY"
                mix.inputs["Fac"].default_value = 1.0
                mix.inputs["Color2"].default_value = (*tint, 1)
                nt.links.new(d.outputs["Color"], mix.inputs["Color1"])
                nt.links.new(mix.outputs["Color"], b.inputs["Base Color"])
            else:
                nt.links.new(d.outputs["Color"], b.inputs["Base Color"])
        if "rough" in paths:
            nt.links.new(img(paths["rough"], True).outputs["Color"], b.inputs["Roughness"])
        if "metal" in paths:
            nt.links.new(img(paths["metal"], True).outputs["Color"], b.inputs["Metallic"])
        if "disp" in paths:
            bn = nt.nodes.new("ShaderNodeBump")
            bn.inputs["Strength"].default_value = bump
            bn.inputs["Distance"].default_value = 0.01
            nt.links.new(img(paths["disp"], True).outputs["Color"], bn.inputs["Height"])
            nt.links.new(bn.outputs["Normal"], b.inputs["Normal"])
        print(f"  texture {tex_id} ok")
        return m
    except Exception as e:
        print(f"  texture {tex_id} failed: {e}")
        return None
