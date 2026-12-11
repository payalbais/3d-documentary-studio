"""Multi-shot stepwell demo, v2 (narration-driven timing, natural motion, rigged CC0 villagers).

Every shot takes --length (frames, = its narration slot) and optional --cues name=frame (frame inside the shot
where a spoken word starts), so the action lands ON the word.

  --shot A  BUILD-UP : the pit is dug, then the terraces RISE level by level (ease-out with a little
                       overshoot), stairs pop in, galleries grow, pavilion + chhatris pop, water fills.  cue: build
  --shot B  CUTAWAY  : a solid "cake slice" of earth (near half of the stepwell) lifts out of the ground,
                       revealing the section; camera then drops in front of the cut.                     cue: cut
  --shot C  MONSOON  : rain starts, water rises several steps, villagers walk down the zig-zag stairs,
                       a woman waits on a ledge, a cow grazes on the rim.                                 cue: rain

  blender -b --factory-startup -P demo_shots.py -- --shot B --length 120 --cues cut=30 --stills 1,60,120
"""
import argparse, os, random, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_scene as B  # noqa: E402  (puts Scripts/lib on sys.path)
import shot02_cutaway as S  # noqa: E402
import bpy, bmesh  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402
from studio import core, materials, lighting, polyhaven, characters as ch, camera_presets as cp  # noqa: E402

FPS = 24
PIT_BOTTOM = S.PIT_BOTTOM
SOIL_BOTTOM = S.SOIL_BOTTOM
_add_box = core.add_box
GROUND_TEX = "aerial_sand"          # Poly Haven CC0, 15 m tile
SOIL_TEX = "excavated_soil_wall"    # Poly Haven CC0
L = {"n": 144, "cues": {}}


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--shot", required=True, choices=["A", "B", "C"])
    p.add_argument("--length", type=int, default=144, help="frames in this shot")
    p.add_argument("--cues", default="", help="name=frame,...")
    p.add_argument("--stills", default=None)
    p.add_argument("--anim", action="store_true")
    p.add_argument("--frames", default=None)
    p.add_argument("--res", default="720x1280")
    p.add_argument("--samples", type=int, default=32)
    p.add_argument("--engine", default="cycles", choices=["eevee", "cycles"])
    p.add_argument("--no-save", action="store_true")
    p.add_argument("--lite", action="store_true")
    p.add_argument("--closeup", default="", help="QA: name of a character root to follow with a close camera")
    p.add_argument("--out", default=os.path.join(B.PROJECT, "Preview_Renders", "demo"))
    return p.parse_args(argv)


# ------------------------------------------------------------------ timeline helpers
def T(frac):
    """Fraction of the shot -> frame."""
    return 1 + round(max(0.0, min(1.0, frac)) * (L["n"] - 1))


def cue(name, default_frac):
    return L["cues"].get(name, T(default_frac))


def _fc(idb):
    return ch._fcurves(idb.animation_data.action) if idb.animation_data else []


def ease(ob, path, kind="BACK", mode="EASE_OUT"):
    for fc in _fc(ob):
        if fc.data_path == path:
            for kp in list(fc.keyframe_points)[:-1]:
                kp.interpolation, kp.easing = kind, mode
                if kind == "BACK":
                    kp.back = 1.2


def visible_from(ob, f):
    ob.hide_render = ob.hide_viewport = True
    ob.keyframe_insert("hide_render", frame=max(0, f - 1))
    ob.hide_render = ob.hide_viewport = False
    ob.keyframe_insert("hide_render", frame=f)


def hidden_from(ob, f):
    ob.hide_render = False
    ob.keyframe_insert("hide_render", frame=f - 1)
    ob.hide_render = True
    ob.keyframe_insert("hide_render", frame=f)


def origin_to_base(ob):
    """Move a single-user mesh's origin to the centre of its base (so scale grows from the ground)."""
    if ob.type != "MESH" or ob.data.users > 1 or not ob.data.vertices:
        return
    vs = [v.co for v in ob.data.vertices]
    base = Vector(((min(v.x for v in vs) + max(v.x for v in vs)) / 2,
                   (min(v.y for v in vs) + max(v.y for v in vs)) / 2, min(v.z for v in vs)))
    for v in ob.data.vertices:
        v.co -= base
    ob.location += base


def grow(ob, f0, dur, axis="Z"):
    """Rise out of its base: scale 0 -> 1 with a small overshoot."""
    full = ob.scale.copy()
    s = full.copy()
    if axis == "Z":
        s.z = 0.001
    else:
        s = Vector((0.001, 0.001, 0.001))
    ob.scale = s
    ob.keyframe_insert("scale", frame=f0)
    ob.scale = full
    ob.keyframe_insert("scale", frame=f0 + dur)
    ease(ob, "scale")
    visible_from(ob, f0)


def look_punchy(scene):
    vs = scene.view_settings
    for lk in ("AgX - Punchy", "Punchy", "AgX - Medium High Contrast"):
        try:
            vs.look = lk
            break
        except TypeError:
            continue
    print("[look]", vs.view_transform, vs.look)


def finish_render(a, scene, name):
    res = tuple(int(v) for v in a.res.split("x"))
    n = L["n"]
    if a.engine == "cycles":
        from studio import render
        render.setup("final", res=res, fps=FPS, frame_range=(1, n), samples=a.samples, gpu=False)
        scene.render.use_motion_blur = False
    else:
        B.setup_eevee(scene, res, a.samples)
    look_punchy(scene)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    if a.anim:
        f0, f1 = (int(v) for v in a.frames.split("-")) if a.frames else (1, n)
        scene.frame_start, scene.frame_end = f0, min(f1, n)
        scene.render.use_overwrite = False
        scene.render.use_placeholder = True
        scene.render.filepath = os.path.join(out, f"frames_{res[0]}x{res[1]}", "f_")
        t = time.time()
        bpy.ops.render.render(animation=True)
        print(f"[{name}-anim] {f0}-{f1} in {time.time() - t:.1f}s")
    for f in [int(x) for x in (a.stills or "").split(",") if x]:
        scene.frame_set(min(f, n))
        scene.render.filepath = os.path.join(out, f"{name}_still_{f:04d}.png")
        t = time.time()
        bpy.ops.render.render(write_still=True)
        print(f"[{name}-still] frame {f} {time.time() - t:.1f}s")


# ------------------------------------------------------------------ shared scene pieces
def base_materials(lite):
    tex = os.path.join(B.PROJECT, "Textures")
    res = "1k" if lite else "2k"
    mats = B.build_materials(tex, res)
    g = polyhaven.texture(GROUND_TEX, tex, res=res)
    mats["ground"] = materials.pbr_stone("Sand", g, tile_m=polyhaven.real_size_m(GROUND_TEX, 15.0) * 0.5,
                                         tint=(0.86, 0.6, 0.33, 1), bump=0.4, variation=0.0,
                                         breakup_scale=0.02, breakup_range=(0.8, 1.12))
    s = polyhaven.texture(SOIL_TEX, tex, res=res)
    mats["soil"] = materials.pbr_stone("Soil", s, tile_m=2.0, tint=(0.95, 0.66, 0.45, 1), bump=0.8,
                                       variation=0.0, breakup_scale=0.08, breakup_range=(0.7, 1.1))
    mats["shrub"] = materials.plain("Shrub", (0.06, 0.16, 0.03, 1.0), 0.9)
    return mats


def sun():
    lighting.sky_and_sun(elevation_deg=40, azimuth_deg=115, sun_strength=6.5, sky_strength=0.3,
                         sun_color=(1.0, 0.92, 0.8), sun_angle_deg=0.6)


def add_backdrop():
    path = polyhaven.hdri(B.SKY_HDRI, os.path.join(B.PROJECT, "Textures"), res="4k")
    lighting.sky_backdrop(path, strength=0.9, rotation_deg=60)


# terrain grid helpers (same warp as build_scene.build_terrain defaults)
HALF, FAR = 300.0, 3000.0


def warp(u):
    return u * (1.0 + (FAR / HALF - 1.0) * (abs(u) / HALF) ** 3)


BX, BY = warp(26.0), warp(28.0)   # cake-slice block (just around the stepwell): 0 < x < BX, |y| < BY (on grid lines -> straight edges)


def split_terrain(terr, cols):
    """cols = {'sec': .., 'blk': .., 'rest': ..}; returns dict of terrain objects by part."""
    def part(c):
        if c.x <= S.XC:
            return "sec"
        return "blk" if (c.x < BX and abs(c.y) < BY) else "rest"
    out = {}
    for key, col in cols.items():
        ob = terr if key == "sec" else terr.copy()
        if key != "sec":
            ob.data = terr.data.copy()
            ob.name = f"Terrain_{key}"
            col.objects.link(ob)
        out[key] = ob
    for key, ob in out.items():
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        kill = [f for f in bm.faces if part(f.calc_center_median()) != key]
        bmesh.ops.delete(bm, geom=kill, context="FACES")
        bm.to_mesh(ob.data)
        bm.free()
    return out


def profile(terr, axis, const):
    """Terrain heights along a grid line (axis 'x' = column x=const -> {y: z}; 'y' -> {x: z})."""
    if axis == "x":
        return {round(v.co.y, 3): v.co.z for v in terr.data.vertices if abs(v.co.x - const) < 1e-3}
    return {round(v.co.x, 3): v.co.z for v in terr.data.vertices if abs(v.co.y - const) < 1e-3}


def soil_wall(name, col, mat, prof, axis, const, lo, hi, bottom, inset=0.0):
    """Vertical earth face on the plane axis=const between lo..hi, from `bottom` up to the terrain line."""
    ks = sorted(k for k in prof if lo - 1e-3 <= k <= hi + 1e-3)
    bm = bmesh.new()
    c = const + inset
    for k0, k1 in zip(ks, ks[1:]):
        if axis == "x":
            p = [(c, k0, bottom), (c, k1, bottom), (c, k1, prof[k1]), (c, k0, prof[k0])]
        else:
            p = [(k0, c, bottom), (k1, c, bottom), (k1, c, prof[k1]), (k0, c, prof[k0])]
        bm.faces.new([bm.verts.new(v) for v in p])
    return core.mesh_object(name, bm, col, mat)


def flat(name, col, mat, x0, x1, y0, y1, z):
    bm = bmesh.new()
    bm.faces.new([bm.verts.new(v) for v in ((x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z))])
    return core.mesh_object(name, bm, col, mat)


def build_cut_world(lite):
    """Stepwell split at x=0; the near half sits inside a solid earth block that can be lifted out."""
    core.reset_scene()
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start, scene.frame_end = 1, L["n"]
    mats = base_materials(lite)
    tmpl, sec, blk, rest = (core.collection(n) for n in ("Templates", "Section", "Block", "Rest"))
    sv, half = B.stair_v_mesh(tmpl, mats["stone"])
    pil = B.pillar_mesh(tmpl, mats["carved"])
    dome = B.dome_mesh(tmpl, mats["carved"])
    for o in (sv, pil, dome):
        o.hide_render = o.hide_viewport = True
    S.build_half("section", sec, mats, sv, half, pil, dome)
    S.build_half("cover", blk, mats, sv, half, pil, dome)
    terr = B.build_terrain(sec, mats["ground"], step=4.0 if lite else 2.0)
    p_cut = profile(terr, "x", S.XC)
    p_bx = profile(terr, "x", BX)
    p_ny, p_py = profile(terr, "y", -BY), profile(terr, "y", BY)
    parts = split_terrain(terr, {"sec": sec, "blk": blk, "rest": rest})
    # section face (x=0, visible) + trench walls / floor (static) + the block's own skin (moves with it)
    S.SPAN = BY
    S.soil_section(sec, mats["soil"], p_cut)
    old = bpy.data.objects.get("ExcavationFloor")
    if old:
        bpy.data.objects.remove(old, do_unlink=True)
    soil_wall("TrenchWallS", rest, mats["soil"], p_ny, "y", -BY, S.XC, BX, SOIL_BOTTOM)
    soil_wall("TrenchWallN", rest, mats["soil"], p_py, "y", BY, S.XC, BX, SOIL_BOTTOM)
    soil_wall("TrenchWallE", rest, mats["soil"], p_bx, "x", BX, -BY, BY, SOIL_BOTTOM)
    flat("TrenchFloor", rest, mats["soil"], S.XC, BX, -BY, BY, SOIL_BOTTOM)
    soil_wall("BlockSkinS", blk, mats["soil"], p_ny, "y", -BY, S.XC, BX, SOIL_BOTTOM, inset=0.03)
    soil_wall("BlockSkinN", blk, mats["soil"], p_py, "y", BY, S.XC, BX, SOIL_BOTTOM, inset=-0.03)
    soil_wall("BlockSkinE", blk, mats["soil"], p_bx, "x", BX, -BY, BY, SOIL_BOTTOM, inset=-0.03)
    flat("BlockBottom", blk, mats["soil"], S.XC + 0.03, BX - 0.03, -BY + 0.03, BY - 0.03, SOIL_BOTTOM + 0.03)
    water = B.build_water(sec, mats["water"])
    wc = water.copy(); wc.data = water.data.copy(); wc.name = "Water_Block"; blk.objects.link(wc)
    for v in water.data.vertices:
        v.co.x = min(v.co.x, S.XC)
    for v in wc.data.vertices:
        v.co.x = max(v.co.x, S.XC)
    S.water_column(sec, materials.plain("WaterDepth", (0.02, 0.085, 0.075, 1.0), 0.25))
    S.scatter(list(parts.values()), sec, blk, tmpl, mats, count=260)
    for o in list(blk.objects):  # scatter outside the block belongs to the static rest
        if o.name.startswith(("Rock_", "Shrub_")) and not (o.location.x < BX and abs(o.location.y) < BY):
            blk.objects.unlink(o)
            rest.objects.link(o)
    for o in list(rest.objects):  # keep the camera corridor (east of the cut) clear of rocks/shrubs
        if o.name.startswith(("Rock_", "Shrub_")) and o.location.x > 0 and -35 < o.location.y < 15:
            bpy.data.objects.remove(o, do_unlink=True)
    sun()
    return {"sec": sec, "blk": blk, "rest": rest, "mats": mats, "water": water}


# ------------------------------------------------------------------ shot A: build-up
def build_A(lite):
    core.reset_scene()
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start, scene.frame_end = 1, L["n"]
    mats = base_materials(lite)
    tmpl, arch, env = core.collection("Templates"), core.collection("Architecture"), core.collection("Environment")
    sv, half = B.stair_v_mesh(tmpl, mats["stone"])
    pil = B.pillar_mesh(tmpl, mats["carved"])
    dome = B.dome_mesh(tmpl, mats["carved"])
    for o in (sv, pil, dome):
        o.hide_render = o.hide_viewport = True

    def rim_box(bm, xmin, xmax, ymin, ymax, zmin, zmax):
        xmin, xmax = max(xmin, B.RIM[0]), min(xmax, B.RIM[1])
        ymin, ymax = max(ymin, B.RIM[2]), min(ymax, B.RIM[3])
        if xmax - xmin > 1e-4 and ymax - ymin > 1e-4:
            _add_box(bm, xmin, xmax, ymin, ymax, zmin, zmax)

    levels = {}
    core.add_box = rim_box
    try:
        for k in range(B.N + 3):
            ax, ay = B.AX0 - k * B.D, B.AY0 - k * B.D
            zt, zb = -k * B.H, -k * B.H - B.H
            out_x, out_y = (-B.RIM[0], -B.RIM[2]) if k == 0 else (B.WOUT, B.WOUT)
            bm = bmesh.new()
            core.add_box(bm, -out_x, -ax, -out_y, B.NORTH if k else B.RIM[3], zb, zt)
            core.add_box(bm, ax, out_x, -out_y, B.NORTH if k else B.RIM[3], zb, zt)
            core.add_box(bm, -ax, ax, -out_y, -ay, zb, zt)
            ob = core.mesh_object(f"Terr_{k}", bm, arch, mats["stone"])
            core.bevel(ob, 0.025)
            levels[k] = [ob]
        bm = bmesh.new()
        core.add_box(bm, -B.AX0, B.AX0, -B.AY0, B.NORTH + 3.5, PIT_BOTTOM, B.WATER_Z - 1.4)
        floor = core.mesh_object("PoolFloor", bm, arch, mats["stone"])
        B.place_stairs(arch, sv, half)
        B.build_gallery(arch, mats["carved"], pil)
        B.build_pavilion(arch, mats["carved"], pil, dome)
    finally:
        core.add_box = _add_box

    x0, x1, y0, y1 = B.RIM
    Tk, zb = 8.0, PIT_BOTTOM - 1.0
    bm = bmesh.new()
    for box in ((x0 - Tk, x0, y0 - Tk, y1 + Tk), (x1, x1 + Tk, y0 - Tk, y1 + Tk), (x0, x1, y0 - Tk, y0), (x0, x1, y1, y1 + Tk)):
        _add_box(bm, *box, zb, -0.25)
    _add_box(bm, x0 - Tk, x1 + Tk, y0 - Tk, y1 + Tk, zb - 1.0, zb)
    core.mesh_object("PitLiner", bm, env, mats["soil"])
    bm = bmesh.new()
    _add_box(bm, x0 + 0.03, x1 - 0.03, y0 + 0.03, y1 - 0.03, zb + 0.05, 0.0)
    plug = core.mesh_object("EarthPlug", bm, env, mats["ground"])
    terr = B.build_terrain(env, mats["ground"], step=4.0 if lite else 2.0)
    S.scatter([terr], env, env, tmpl, mats, count=260)
    water = B.build_water(env, mats["water"])

    # ---- timeline (fractions of the shot; 'build' cue = first terrace rises)
    fb = cue("build", 0.16)
    plug.keyframe_insert("location", index=2, frame=1)
    plug.location.z = -(abs(zb) + 1.0)
    plug.keyframe_insert("location", index=2, frame=max(2, fb - 2))
    ease(plug, "location", "SINE", "EASE_IN_OUT")
    hidden_from(plug, max(3, fb - 1))
    for ob in arch.objects:
        if ob.name.startswith("StairV_"):
            levels[int(ob.name.split("_")[1])].append(ob)
    span = T(0.62) - fb                              # all terraces risen by 62 % of the shot
    origin_to_base(floor)
    grow(floor, fb, 6)
    for i, k in enumerate(range(B.N + 2, -1, -1)):   # deepest first
        f = fb + round(span * i / (B.N + 3))
        for j, ob in enumerate(levels[k]):
            if j == 0:
                origin_to_base(ob)
                grow(ob, f, 7)
            else:
                grow(ob, f + 4, 5, axis="ALL")
    fg, fp = T(0.5), T(0.66)
    for ob in arch.objects:
        n = ob.name
        if n == "Gallery":
            origin_to_base(ob)
            grow(ob, fg, T(0.62) - fg)
        elif n.startswith("Pillar_g"):
            grow(ob, fg + 3, 6, axis="ALL")
        elif n == "Pavilion" or n.startswith("Chhatri_"):
            origin_to_base(ob)
            grow(ob, fp if "rim" not in n else T(0.74), 7)
        elif n.startswith(("PavP_", "ChhatriP_", "Dome_")):
            grow(ob, (fp if "rim" not in n else T(0.74)) + 4, 6, axis="ALL")
    wz = water.location.z
    water.location.z = wz - 1.3
    water.keyframe_insert("location", index=2, frame=T(0.72))
    water.location.z = wz
    water.keyframe_insert("location", index=2, frame=T(0.95))
    ease(water, "location", "SINE", "EASE_OUT")
    visible_from(water, T(0.72))
    sun()
    cam, tgt = cp.rig(lens=24)
    n = L["n"]
    cp.apply(cam, tgt, [(1, (-26, -40, 30), (0, 16, -2), 24), (T(0.5), (-4, -46, 28), (0, 16, -3), None),
                        (n, (24, -38, 26), (0, 13, -3), 24)])


# ------------------------------------------------------------------ shot B: the cake slice lifts out
def build_B(lite):
    w = build_cut_world(lite)
    fc = cue("cut", 0.2)
    f1 = min(fc + round(0.25 * L["n"]), T(0.45))
    for ob in list(w["blk"].all_objects):
        if ob.type != "MESH" or ob.hide_render:
            continue
        z = ob.location.z
        ob.keyframe_insert("location", index=2, frame=fc)
        ob.location.z = z + 70.0
        ob.keyframe_insert("location", index=2, frame=f1)
        ease(ob, "location", "CUBIC", "EASE_IN")
        hidden_from(ob, f1 + 1)
    cam, tgt = cp.rig(lens=24)
    n = L["n"]
    # camera stays above ground and outside the slice footprint; looks over the trench rim at the cut
    cp.apply(cam, tgt, [(1, (70, -48, 30), (0, 4, -4), 24), (T(0.45), (56, -20, 18), (0, 5, -6), None),
                        (T(0.75), (42, -4, 10), (-1, 5, -7), None), (n, (36, 2, 7), (-2, 5, -7.5), 24)])


# ------------------------------------------------------------------ shot C: monsoon
def rain(col, f0, n_streaks=1400, seed=3):
    """Thin bright streaks in a box in front of the camera; two stacked copies loop downward."""
    rnd = random.Random(seed)
    bm = bmesh.new()
    H_ = 26.0
    for _ in range(n_streaks):
        x, y, z = rnd.uniform(-16, 4), rnd.uniform(-16, 8), rnd.uniform(0, H_)
        _add_box(bm, x - 0.003, x + 0.003, y - 0.003, y + 0.003, z, z + rnd.uniform(0.35, 0.6))
    mat = materials.plain("Rain", (0.55, 0.6, 0.65, 1.0), 0.2)
    b = next(nd for nd in mat.node_tree.nodes if nd.type == "BSDF_PRINCIPLED")
    if "Emission Color" in b.inputs:
        b.inputs["Emission Color"].default_value = (0.8, 0.85, 0.9, 1)
        b.inputs["Emission Strength"].default_value = 0.3
    a = core.mesh_object("RainA", bm, col, mat)
    a.location.z = -12.0
    bcopy = a.copy(); bcopy.name = "RainB"; col.objects.link(bcopy)
    bcopy.location.z = -12.0 + H_
    period = 66  # ~9.5 m/s at 24 fps
    for ob in (a, bcopy):
        z = ob.location.z
        ob.keyframe_insert("location", index=2, frame=0)
        ob.location.z = z - H_
        ob.keyframe_insert("location", index=2, frame=period)
        for fc in _fc(ob):
            if fc.data_path == "location":
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
                fc.modifiers.new("CYCLES")
        visible_from(ob, f0)


def _pot_bm():
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=0.16)
    for v in bm.verts:
        v.co.z *= 0.9
    return bm


def walk_surface(cols, skip=("Water", "WaterColumn", "Rain")):
    """BVH of everything people can stand on (evaluated, world space), excluding water/rain."""
    deps = bpy.context.evaluated_depsgraph_get()
    verts, polys = [], []
    for col in cols:
        for o in col.all_objects:
            if o.type != "MESH" or o.hide_render or o.name.startswith(skip):
                continue
            ev = o.evaluated_get(deps)
            me = ev.to_mesh()
            mw = ev.matrix_world
            base = len(verts)
            verts.extend(mw @ v.co for v in me.vertices)
            polys.extend([base + i for i in p.vertices] for p in me.polygons)
            ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys)


def ground_z(bvh, x, y, z_hint, reach=0.6):
    """Highest walkable surface under (x, y) not more than `reach` above the hint."""
    hit = bvh.ray_cast(Vector((x, y, z_hint + reach)), Vector((0, 0, -1)), 5.0)
    return None if hit[0] is None else hit[0].z


def snap_path(bvh, pts, step=0.12):
    """Densify a route and put every sample exactly on the surface below it."""
    out = []
    for a, b in zip(pts, pts[1:]):
        a, b = Vector(a), Vector(b)
        n = max(1, int((b - a).length / step))
        for i in range(n):
            p = a.lerp(b, i / n)
            z = ground_z(bvh, p.x, p.y, max(a.z, b.z))
            if z is None:
                raise RuntimeError(f"[ground] no surface under {tuple(round(c, 2) for c in p)}")
            out.append((p.x, p.y, z))
    z = ground_z(bvh, pts[-1][0], pts[-1][1], pts[-1][2])
    out.append((pts[-1][0], pts[-1][1], z if z is not None else pts[-1][2]))
    return out


def check_feet(bvh, chars, n, tol=0.05):
    """Fail the render if any character's feet are off the ground at any frame."""
    scene = bpy.context.scene
    worst = 0.0
    for f in range(1, n + 1, 2):
        scene.frame_set(f)
        for c in chars:
            p = c["root"].matrix_world.translation
            z = ground_z(bvh, p.x, p.y, p.z, reach=0.3)
            gap = abs(p.z - z) if z is not None else 99.0
            near = [ground_z(bvh, p.x + dx, p.y + dy, p.z, reach=0.3) for dx, dy in ((0.25, 0), (-0.25, 0), (0, 0.25), (0, -0.25))]
            flat = z is not None and all(g is not None and abs(g - z) < 0.02 for g in near)
            lim = tol if flat else B.H / 5 + 0.03     # on a stair the body may sit between two treads
            worst = max(worst, gap if flat else 0.0)
            if gap > lim:
                raise RuntimeError(f"[feet] {c['tag']} off the ground by {gap:.2f} m at frame {f} pos {tuple(round(v, 2) for v in p)}")
    scene.frame_set(1)
    print(f"[feet] OK: {len(chars)} characters grounded on every 2nd frame, worst gap on flat ground {worst * 100:.1f} cm")


def build_C(lite):
    w = build_cut_world(lite)
    for ob in list(w["blk"].all_objects):
        ob.hide_render = ob.hide_viewport = True
    n = L["n"]
    fr = cue("rain", 0.12)
    rain(core.collection("Rain"), fr)

    water, col = bpy.data.objects["Water"], bpy.data.objects["WaterColumn"]
    z0 = B.WATER_Z - 1.4
    for v in col.data.vertices:
        v.co.z -= z0
    col.location.z = z0
    h0 = B.WATER_Z - 0.01 - z0
    rise = 3 * B.H
    for f, dz in ((fr + 6, 0.0), (n, rise)):
        water.location.z = dz
        water.keyframe_insert("location", index=2, frame=f)
        col.scale.z = (h0 + dz) / h0
        col.keyframe_insert("scale", index=2, frame=f)
    ease(water, "location", "SINE", "EASE_IN_OUT")
    ease(col, "scale", "SINE", "EASE_IN_OUT")

    pc = core.collection("People")
    half = 0.3 + 4 * 0.3

    def wall_stairs(k):
        ax = B.AX0 - k * B.D
        return sorted(o.location.y for o in bpy.data.objects
                      if o.name.startswith(f"StairV_{k}_") and abs(o.location.x + ax) < 0.1)

    def descent(k0, k1, u_pref, d=1):
        u = min(wall_stairs(k0), key=lambda s: abs(s - u_pref))
        x = -(B.AX0 - k0 * B.D) + 0.45
        pts = [(x - 0.9, u, -k0 * B.H), (x, u, -k0 * B.H)]           # from ledge k0 onto the landing
        for k in range(k0, k1):
            x = -(B.AX0 - k * B.D) + 0.45
            pts.append((x, u + d * (half + 0.15), -(k + 1) * B.H))   # down the flight onto ledge k+1
            nxt = [s for s in wall_stairs(k + 1) if (s - u) * d > half]
            if k + 1 == k1 or not nxt:
                pts.append((x, u + d * (half + 1.2), -(k + 1) * B.H))
                break
            u = min(nxt, key=lambda s: abs(s - u))
            pts.append((x, u, -(k + 1) * B.H))                         # along ledge k+1
            pts.append((x + B.D, u, -(k + 1) * B.H))                   # step onto landing k+1
        return pts

    bvh = walk_surface([w["sec"]])
    # Indian village clothing: white kurta / dhoti, coloured pagdi
    farmer_cols = {"LightBlue": (0.9, 0.88, 0.82), "Brown": (0.36, 0.2, 0.12), "Beige": (0.9, 0.88, 0.82),
                   "Brown2": (0.25, 0.14, 0.07)}
    m1 = ch.spawn("farmer", pc, tag="farmer", palette=farmer_cols, turban=(0.85, 0.32, 0.02))
    ch.walk_path(m1, 1, n, snap_path(bvh, descent(3, 6, -5.0)))
    worker_cols = {"Worker_Vest": (0.9, 0.88, 0.82), "Worker_Yellow": (0.9, 0.88, 0.82), "LightBrown": (0.9, 0.88, 0.82),
                   "Brown": (0.88, 0.86, 0.8), "Brown2": (0.88, 0.86, 0.8), "Grey": (0.25, 0.14, 0.07), "Black": (0.2, 0.12, 0.06)}
    m2 = ch.spawn("worker", pc, tag="worker", palette=worker_cols, turban=(0.75, 0.05, 0.05))
    ch.walk_path(m2, 1, n, snap_path(bvh, descent(2, 5, -8.0)))
    k = 6
    ax = B.AX0 - (k - 1) * B.D
    busy = wall_stairs(k - 1)
    # free gap between two flights is 1.2 m -> stand in its middle (>= 0.35 m clear of each flight)
    cands = sorted((5.0 + i * 0.05 for i in range(-120, 121)), key=lambda v: abs(v - 5.0))
    y = next((y for y in cands if all(abs(y - s) >= half + 0.35 for s in busy)), None)
    if y is None:
        raise RuntimeError(f"[C] no free spot on ledge {k}; flights at {busy}")
    wz = ground_z(bvh, -ax + 0.55, y, -k * B.H)
    salwar = {"Shirt": (0.72, 0.06, 0.12), "Jacket": (0.72, 0.06, 0.12), "LightJacket": (0.95, 0.6, 0.05),
              "Pants": (0.95, 0.6, 0.05), "Shoes": (0.25, 0.12, 0.05), "Hair": (0.02, 0.015, 0.01), "HairBase": (0.02, 0.015, 0.01)}
    wmn = ch.spawn("female", pc, (-ax + 0.55, y, wz), facing_deg=0, tag="woman", palette=salwar)
    ch.play(wmn, "Female_Idle", 1, n)
    ch.add_matka(wmn)
    cow = ch.spawn("cow", pc, (-19.0, 6.0, ground_z(bvh, -19.0, 6.0, 0.0)), facing_deg=90, tag="cow")
    ch.play(cow, "Eating", 1, n)
    check_feet(bvh, [m1, m2, wmn, cow], n)

    cam, tgt = cp.rig(lens=35)   # close to the villagers on the west stairs
    cp.apply(cam, tgt, [(1, (3, -10, -3.0), (-12, -4, -5.0), 35), (n, (4, -5, -2.0), (-12, 1, -6.0), 35)])


def main():
    a = parse_args()
    L["n"] = max(24, a.length)
    L["cues"] = {k: int(v) for k, v in (c.split("=") for c in a.cues.split(",") if "=" in c)}
    t = time.time()
    {"A": build_A, "B": build_B, "C": build_C}[a.shot](a.lite)
    add_backdrop()
    scene = bpy.context.scene
    if a.closeup:  # QA: camera 4 m from the character (world units), aimed at its waist, following it
        tgt = bpy.data.objects[f"Char_{a.closeup}"]
        cd = bpy.data.cameras.new("QA"); cd.lens = 28
        qa = bpy.data.objects.new("QA", cd); scene.collection.objects.link(qa)
        aim = bpy.data.objects.new("QA_aim", None); scene.collection.objects.link(aim)
        c1 = aim.constraints.new("COPY_LOCATION"); c1.target = tgt
        c1.use_offset = True; aim.location = (0, 0, 0.9)
        c2 = qa.constraints.new("COPY_LOCATION"); c2.target = tgt
        c2.use_offset = True; qa.location = (3.0, -2.5, 1.8)
        tc = qa.constraints.new("TRACK_TO"); tc.target = aim; tc.track_axis = "TRACK_NEGATIVE_Z"; tc.up_axis = "UP_Y"
        scene.camera = qa
    scene.frame_start, scene.frame_end = 1, L["n"]
    print(f"[demo {a.shot}] built in {time.time() - t:.1f}s objects={len(bpy.data.objects)} length={L['n']} cues={L['cues']}")
    if not a.no_save:
        blend = os.path.join(B.PROJECT, "Scenes", f"demo_shot{a.shot}.blend")
        os.makedirs(os.path.dirname(blend), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=blend)
    finish_render(a, scene, f"shot{a.shot}")


if __name__ == "__main__":
    main()
