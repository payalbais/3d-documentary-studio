"""Shot 02 - 6 s architectural CUTAWAY of the stepwell (24 fps = 144 frames, vertical 9:16).

The near half (x > 0) fades out (x-ray style), exposing a clean cut face through the
terraces, galleries, water tank and soil strata. The cut is made ONCE at build time by
clipping the box geometry (closed caps for free) - no per-frame booleans, so it stays light
on the ThinkPad T480.

  blender -b --gpu-backend opengl --factory-startup -P shot02_cutaway.py -- --stills 1,60,144 --res 540x960 --lite
  blender -b --gpu-backend opengl --factory-startup -P shot02_cutaway.py -- --anim --res 720x1280 --lite
Use Scripts/tools/safe_run.ps1 to run it (low priority + RAM watchdog).
"""
import argparse, os, random, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_scene as B  # noqa: E402  (also puts Scripts/lib on sys.path)
import bpy, bmesh  # noqa: E402
from mathutils import Vector, noise  # noqa: E402
from studio import core, materials, lighting, camera_presets as cp  # noqa: E402

XC = 0.0                       # cut plane x = XC (section keeps x <= XC)
FPS, FRAMES = 24, 144
REVEAL = (30, 84)              # x-ray fade of the near half: start / end frame
SOIL_BOTTOM = -36.0
PIT_Y = (B.RIM[2], B.RIM[3])   # masonry footprint = paved rim; soil all around it
PIT_BOTTOM = -(B.N + 3) * B.H  # lowest masonry
SPAN = 90.0                    # half-size of soil face / excavation floor

_side = {"v": None, "n": 0}
_add_box, _instance = core.add_box, core.instance


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--stills", default=None, help="comma frames, e.g. 1,60,144")
    p.add_argument("--anim", action="store_true")
    p.add_argument("--frames", default=None, help="start-end for --anim (default 1-144)")
    p.add_argument("--res", default="540x960")
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--engine", default="eevee", choices=["eevee", "cycles"], help="cycles = CPU (cloud runners)")
    p.add_argument("--no-save", action="store_true")
    p.add_argument("--lite", action="store_true")
    p.add_argument("--out", default=os.path.join(B.PROJECT, "Preview_Renders", "shot02"))
    return p.parse_args(argv)


# ------------------------------------------------------------------ clipping the build
def _clip_box(bm, xmin, xmax, ymin, ymax, zmin, zmax):
    if _side["v"] == "section":
        # every cap gets its own tiny offset: coincident caps of overlapping boxes made Cycles
        # shadow rays self-intersect -> pitch-black bands on the cut face
        _side["n"] += 1
        xmax = min(xmax, XC - 0.003 * (_side["n"] % 7))
    elif _side["v"] == "cover":
        xmin = max(xmin, XC)
    xmin, xmax = max(xmin, B.RIM[0]), min(xmax, B.RIM[1])  # stone only inside the rim footprint,
    ymin, ymax = max(ymin, B.RIM[2]), min(ymax, B.RIM[3])  # earth (soil strata) outside it
    if xmax - xmin > 1e-4 and ymax - ymin > 1e-4:
        _add_box(bm, xmin, xmax, ymin, ymax, zmin, zmax)


def _clip_instance(src, name, col, location=(0, 0, 0), rot_z=0.0, scale=(1, 1, 1)):
    x = location[0]
    if src.name.startswith("StairV") and abs(x - XC) < 1.6:
        return None  # would straddle the cut face
    if (_side["v"] == "section" and x > XC) or (_side["v"] == "cover" and x <= XC):
        return None
    return _instance(src, name, col, location, rot_z, scale)


def build_half(side, col, mats, sv, half, pil, dome):
    _side["v"] = side
    core.add_box, core.instance = _clip_box, _clip_instance
    try:
        B.build_terraces(col, mats["stone"])
        B.place_stairs(col, sv, half)
        B.build_gallery(col, mats["carved"], pil)
        B.build_pavilion(col, mats["carved"], pil, dome)
        bm = bmesh.new()  # foundation under the pool floor (closes the gap in the section)
        core.add_box(bm, B.RIM[0], B.RIM[1], B.RIM[2], B.RIM[3], PIT_BOTTOM, B.WATER_Z - 2.4)
        core.mesh_object("Foundation", bm, col, mats["stone"])
    finally:
        core.add_box, core.instance = _add_box, _instance
        _side["v"] = None


def split_by_x(ob, cover_col, name):
    """Copy ob into cover_col; section keeps faces with centre x <= XC, cover the rest."""
    ob2 = ob.copy()
    ob2.data = ob.data.copy()
    ob2.name = name
    cover_col.objects.link(ob2)
    for o, keep_neg in ((ob, True), (ob2, False)):
        bm = bmesh.new()
        bm.from_mesh(o.data)
        kill = [f for f in bm.faces if (f.calc_center_median().x > XC) == keep_neg]
        bmesh.ops.delete(bm, geom=kill, context="FACES")
        bm.to_mesh(o.data)
        bm.free()
    return ob2


# ------------------------------------------------------------------ section dressing
def strata_material():
    mat = bpy.data.materials.new("SoilStrata")
    nt = materials._tree(mat)
    N, L = nt.nodes, nt.links
    b = materials._bsdf(nt)
    geo = N.new("ShaderNodeNewGeometry")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(geo.outputs["Position"], sep.inputs[0])
    nz = N.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.3
    nz.inputs["Detail"].default_value = 6.0
    L.new(geo.outputs["Position"], nz.inputs["Vector"])
    wob = N.new("ShaderNodeMath"); wob.operation = "MULTIPLY_ADD"
    L.new(nz.outputs["Fac"], wob.inputs[0]); wob.inputs[1].default_value = 4.0
    L.new(sep.outputs["Z"], wob.inputs[2])
    mr = N.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = SOIL_BOTTOM
    mr.inputs["From Max"].default_value = 1.5
    L.new(wob.outputs[0], mr.inputs["Value"])
    ramp = N.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "CONSTANT"
    bands = [(0.0, (0.09, 0.085, 0.08)),  # bedrock
             (0.30, (0.20, 0.10, 0.06)),  # red laterite
             (0.42, (0.26, 0.14, 0.08)),
             (0.52, (0.33, 0.25, 0.15)),  # sandstone layers
             (0.62, (0.25, 0.18, 0.11)),
             (0.70, (0.36, 0.27, 0.17)),
             (0.82, (0.24, 0.16, 0.10)),  # clay
             (0.95, (0.11, 0.075, 0.05))]  # topsoil
    cr.elements[0].position, cr.elements[0].color = bands[0][0], (*bands[0][1], 1)
    cr.elements[1].position, cr.elements[1].color = bands[1][0], (*bands[1][1], 1)
    for pos, c in bands[2:]:
        e = cr.elements.new(pos)
        e.color = (*c, 1)
    L.new(mr.outputs["Result"], ramp.inputs["Fac"])
    fine = N.new("ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value = 4.0
    fine.inputs["Detail"].default_value = 8.0
    L.new(geo.outputs["Position"], fine.inputs["Vector"])
    shade = N.new("ShaderNodeMapRange")
    shade.inputs["To Min"].default_value = 0.55
    shade.inputs["To Max"].default_value = 1.1
    L.new(fine.outputs["Fac"], shade.inputs["Value"])
    mul = N.new("ShaderNodeMix"); mul.data_type = "RGBA"; mul.blend_type = "MULTIPLY"
    materials._in(mul, "Factor_Float").default_value = 1.0
    L.new(ramp.outputs["Color"], materials._in(mul, "A_Color"))
    L.new(shade.outputs["Result"], materials._in(mul, "B_Color"))
    L.new(materials._out(mul, "Result_Color"), b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.95
    bp = N.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.9
    L.new(fine.outputs["Fac"], bp.inputs["Height"])
    L.new(bp.outputs["Normal"], b.inputs["Normal"])
    return mat


def soil_section(col, mat, heights):
    """Vertical soil face at x = XC (facing +X), following the terrain profile, skipping the masonry."""
    ys = sorted(heights)

    def zt(y):
        for y0, y1 in zip(ys, ys[1:]):
            if y0 <= y <= y1:
                t = (y - y0) / (y1 - y0)
                return heights[y0] * (1 - t) + heights[y1] * t
        return 0.0

    brk = sorted(set([y for y in ys if -SPAN <= y <= SPAN] + [PIT_Y[0], PIT_Y[1]]))
    bm = bmesh.new()

    def quad(y0, y1, za0, za1, zb0, zb1):
        v = [bm.verts.new((XC, y0, za0)), bm.verts.new((XC, y1, za1)),
             bm.verts.new((XC, y1, zb1)), bm.verts.new((XC, y0, zb0))]
        f = bm.faces.new(v)
        f.normal_update()
        if f.normal.x < 0:
            f.normal_flip()

    for y0, y1 in zip(brk, brk[1:]):
        ym = (y0 + y1) / 2
        if ym < PIT_Y[0] or ym > PIT_Y[1]:
            quad(y0, y1, SOIL_BOTTOM, SOIL_BOTTOM, zt(y0), zt(y1))
        else:
            quad(y0, y1, SOIL_BOTTOM, SOIL_BOTTOM, PIT_BOTTOM, PIT_BOTTOM)
    core.mesh_object("SoilSection", bm, col, mat)
    bm = bmesh.new()  # excavation floor in front of the cut (hidden under the cover at the start)
    _add_box(bm, XC + 0.01, SPAN, -SPAN, SPAN, SOIL_BOTTOM - 1.0, SOIL_BOTTOM)
    core.mesh_object("ExcavationFloor", bm, col, materials.plain("PitFloor", (0.07, 0.05, 0.035, 1.0), 0.95))


def water_column(col, mat):
    ay = B.AY0 - (B.N - 1) * B.D
    bm = bmesh.new()
    _add_box(bm, -B.AX0, XC - 0.02, -ay, B.NORTH + 3.5, B.WATER_Z - 1.4, B.WATER_Z - 0.01)
    core.mesh_object("WaterColumn", bm, col, mat)


def scatter(terrain_objs, sec, cov, tmpl_col, mats, count=170, seed=7):
    """Rocks + low shrubs around the rim, placed by ray-casting onto the terrain."""
    rnd = random.Random(seed)
    rocks = []
    for i in range(3):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
        for v in bm.verts:
            v.co *= 1.0 + 0.35 * noise.noise(v.co * 1.7 + Vector((i * 3.1, 0, 0)))
            v.co.z *= 0.55
        ob = core.mesh_object(f"RockTmpl{i}", bm, tmpl_col, mats["carved"])
        ob.hide_render = ob.hide_viewport = True
        rocks.append(ob)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    for v in bm.verts:
        v.co *= 1.0 + 0.25 * noise.noise(v.co * 3.0)
        v.co.z = v.co.z * 0.6 + 0.3
    shrub = core.mesh_object("ShrubTmpl", bm, tmpl_col, mats["shrub"], smooth=True)
    shrub.hide_render = shrub.hide_viewport = True

    deps = bpy.context.evaluated_depsgraph_get()
    placed = 0
    for i in range(count * 3):
        if placed >= count:
            break
        x, y = rnd.uniform(-75, 75), rnd.uniform(-75, 75)
        if -24 < x < 24 and -22 < y < 30:
            continue  # keep the rim and pavilion clear
        hit, loc = False, None
        for t in terrain_objs:
            mw = t.matrix_world.inverted()
            ok, l, _n, _i = t.ray_cast(mw @ Vector((x, y, 80)), Vector((0, 0, -1)), depsgraph=deps)
            if ok:
                hit, loc = True, t.matrix_world @ l
                break
        if not hit:
            continue
        col = sec if x <= XC else cov
        if rnd.random() < 0.55:
            s = rnd.uniform(0.25, 1.1)
            src = rnd.choice(rocks)
            sc = (s * rnd.uniform(0.8, 1.4), s * rnd.uniform(0.8, 1.4), s)
            core.instance(src, f"Rock_{i}", col, (loc.x, loc.y, loc.z - 0.25 * s), rnd.uniform(0, 6.28), sc)
        else:
            s = rnd.uniform(0.5, 1.4)
            core.instance(shrub, f"Shrub_{i}", col, (loc.x, loc.y, loc.z - 0.1), rnd.uniform(0, 6.28), (s, s * 1.1, s))
        placed += 1
    return placed


# ------------------------------------------------------------------ dissolve reveal
def dissolve_copy(mat):
    m = mat.copy()
    m.name = mat.name + "_Dissolve"
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    out = next(n for n in N if n.type == "OUTPUT_MATERIAL")
    lk = next(l for l in nt.links if l.to_node == out and l.to_socket.identifier == "Surface")
    src = lk.from_socket
    thr = N.new("ShaderNodeValue"); thr.name = thr.label = "Fade"
    tr = N.new("ShaderNodeBsdfTransparent")
    mix = N.new("ShaderNodeMixShader")
    L.new(thr.outputs[0], mix.inputs[0])
    L.new(src, mix.inputs[1])
    L.new(tr.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    v = thr.outputs[0]
    v.default_value = 0.0
    v.keyframe_insert("default_value", frame=REVEAL[0])
    v.default_value = 1.0
    v.keyframe_insert("default_value", frame=REVEAL[1])
    for attr, val in (("surface_render_method", "DITHERED"), ("blend_method", "HASHED")):
        try:
            setattr(m, attr, val)
        except (TypeError, AttributeError):
            pass
    if hasattr(m, "use_transparent_shadow"):
        m.use_transparent_shadow = True
    return m


def apply_dissolve(cov):
    dmap = {}
    n = 0
    for ob in [o for o in list(cov.all_objects) if o is not None]:
        if ob.type != "MESH" or not ob.data.materials:
            continue
        for i, slot in enumerate(ob.material_slots):
            orig = ob.data.materials[i]
            if orig is None:
                continue
            if orig.name not in dmap:
                dmap[orig.name] = dissolve_copy(orig)
            slot.link = "OBJECT"
            slot.material = dmap[orig.name]
        ob.hide_render = False
        ob.keyframe_insert("hide_render", frame=REVEAL[1])
        ob.hide_render = True
        ob.keyframe_insert("hide_render", frame=REVEAL[1] + 1)  # fully gone -> skip it
        n += 1
    return n, len(dmap)


# ------------------------------------------------------------------ camera
def build_camera():
    cam, tgt = cp.rig(lens=24)
    pts = [
        (1,   (52, -40, 32), (0, 2, -4),  24),   # wide: intact stepwell from the south-east
        (84,  (44, -14, 14), (-1, 6, -8), None),  # swing toward the cut face while the half fades
        (144, (33, 1, 5),    (-2, 6, -6), 24),   # face-on: terraces, galleries, water tank, strata
    ]
    cp.apply(cam, tgt, pts)
    return cam


# ------------------------------------------------------------------ main
def build(lite):
    t = time.time()
    core.reset_scene()
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start, scene.frame_end = 1, FRAMES
    mats = B.build_materials(os.path.join(B.PROJECT, "Textures"), "1k" if lite else "2k")
    mats["soil"] = strata_material()
    mats["shrub"] = materials.plain("Shrub", (0.08, 0.12, 0.035, 1.0), 0.9)
    tmpl = core.collection("Templates")
    sec = core.collection("Section")
    cov = core.collection("Cover")
    sv, half = B.stair_v_mesh(tmpl, mats["stone"])
    pil = B.pillar_mesh(tmpl, mats["carved"])
    dome = B.dome_mesh(tmpl, mats["carved"])
    for o in (sv, pil, dome):
        o.hide_render = o.hide_viewport = True
    build_half("section", sec, mats, sv, half, pil, dome)
    build_half("cover", cov, mats, sv, half, pil, dome)
    terr = B.build_terrain(sec, mats["ground"], step=4.0 if lite else 2.0)
    heights = {round(v.co.y, 3): v.co.z for v in terr.data.vertices if abs(v.co.x - XC) < 1e-3}
    terr_c = split_by_x(terr, cov, "Terrain_Cover")
    water = B.build_water(sec, mats["water"])
    wc = water.copy(); wc.data = water.data.copy(); wc.name = "Water_Cover"; cov.objects.link(wc)
    for v in water.data.vertices:  # single quad: clamp each half to its side of the cut
        v.co.x = min(v.co.x, XC)
    for v in wc.data.vertices:
        v.co.x = max(v.co.x, XC)
    water_column(sec, materials.plain("WaterDepth", (0.02, 0.075, 0.065, 1.0), 0.25))  # visible water body in the cut
    soil_section(sec, mats["soil"], heights)
    n_sc = scatter([terr, terr_c], sec, cov, tmpl, mats)
    n_cov, n_dm = apply_dissolve(cov)
    lighting.sky_and_sun(elevation_deg=35, azimuth_deg=115, sun_strength=5.5, sky_strength=0.22, sun_angle_deg=0.5)
    build_camera()
    print(f"[shot02] built in {time.time() - t:.1f}s objects={len(bpy.data.objects)} "
          f"scatter={n_sc} cover_objs={n_cov} dissolve_mats={n_dm}")


def main():
    a = parse_args()
    build(a.lite)
    scene = bpy.context.scene
    blend = os.path.join(B.PROJECT, "Scenes", "shot02_cutaway.blend")
    if not a.no_save:
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        print("[save]", blend)
    res = tuple(int(v) for v in a.res.split("x"))
    if a.engine == "cycles":
        from studio import render
        render.setup("final", res=res, fps=FPS, frame_range=(1, FRAMES), samples=a.samples, gpu=False)
        scene.render.use_motion_blur = False
    else:
        B.setup_eevee(scene, res, a.samples)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    if a.anim:
        f0, f1 = (int(v) for v in a.frames.split("-")) if a.frames else (1, FRAMES)
        scene.frame_start, scene.frame_end = f0, f1
        scene.render.use_overwrite = False   # resume: skip frames already on disk
        scene.render.use_placeholder = True
        scene.render.filepath = os.path.join(out, f"frames_{res[0]}x{res[1]}", "f_")
        t = time.time()
        bpy.ops.render.render(animation=True)
        print(f"[shot02-anim] {f0}-{f1} in {time.time() - t:.1f}s")
    for f in [int(x) for x in (a.stills or "").split(",") if x]:
        scene.frame_set(f)
        scene.render.filepath = os.path.join(out, f"still_{f:04d}.png")
        t = time.time()
        bpy.ops.render.render(write_still=True)
        print(f"[shot02-still] frame {f} {time.time() - t:.1f}s")


if __name__ == "__main__":
    main()
