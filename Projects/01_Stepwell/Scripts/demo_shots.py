"""Multi-shot stepwell demo (each shot 6 s @ 24 fps = 144 frames, vertical 9:16).

  --shot A  BUILD-UP : the ground is dug out, then the stone terraces drop in level by level,
                       galleries and pavilion follow, water appears; slow aerial orbit.
  --shot B  CUTAWAY  : near half of the stepwell + earth sinks away (cheap, no transparency)
                       exposing the section; camera swings to face the cut.
  --shot C  MONSOON  : section view, water rises several levels; villagers walk / stand on the steps.

  blender -b --factory-startup -P demo_shots.py -- --shot A --stills 1,60,144 --engine cycles --res 360x640
  blender -b --factory-startup -P demo_shots.py -- --shot B --anim --frames 1-24 --engine cycles --no-save --out out
"""
import argparse, math, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_scene as B  # noqa: E402  (puts Scripts/lib on sys.path)
import shot02_cutaway as S  # noqa: E402
import bpy, bmesh  # noqa: E402
from studio import core, materials, lighting, people, polyhaven, camera_presets as cp  # noqa: E402

FPS, FRAMES = 24, 144
DROP = 22.0          # build-up: pieces fall from this height
SINK = 60.0          # cutaway: cover sinks this far
PIT_BOTTOM = S.PIT_BOTTOM
_add_box, _instance = core.add_box, core.instance


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--shot", required=True, choices=["A", "B", "C"])
    p.add_argument("--stills", default=None)
    p.add_argument("--anim", action="store_true")
    p.add_argument("--frames", default=None)
    p.add_argument("--res", default="720x1280")
    p.add_argument("--samples", type=int, default=32)
    p.add_argument("--engine", default="cycles", choices=["eevee", "cycles"])
    p.add_argument("--no-save", action="store_true")
    p.add_argument("--lite", action="store_true")
    p.add_argument("--out", default=os.path.join(B.PROJECT, "Preview_Renders", "demo"))
    return p.parse_args(argv)


# ------------------------------------------------------------------ helpers
def _fcurves(idb):
    return people._fcurves(idb)


def appear(ob, f):
    """Hidden before frame f, visible from f."""
    ob.hide_render = ob.hide_viewport = True
    ob.keyframe_insert("hide_render", frame=f - 1)
    ob.hide_render = ob.hide_viewport = False
    ob.keyframe_insert("hide_render", frame=f)


def vanish(ob, f):
    ob.hide_render = False
    ob.keyframe_insert("hide_render", frame=f - 1)
    ob.hide_render = True
    ob.keyframe_insert("hide_render", frame=f)


def drop_in(ob, f0, dur=12, height=DROP):
    z = ob.location.z
    ob.location.z = z + height
    ob.keyframe_insert("location", index=2, frame=f0)
    ob.location.z = z
    ob.keyframe_insert("location", index=2, frame=f0 + dur)
    for fc in _fcurves(ob):
        if fc.data_path == "location":
            kps = fc.keyframe_points
            kps[0].interpolation = "SINE"
            kps[0].easing = "EASE_IN"       # accelerate, then stop on landing
    appear(ob, f0)


def rim_box(bm, xmin, xmax, ymin, ymax, zmin, zmax):
    """Masonry clipped to the rim footprint (the earth around is the soil liner)."""
    xmin, xmax = max(xmin, B.RIM[0]), min(xmax, B.RIM[1])
    ymin, ymax = max(ymin, B.RIM[2]), min(ymax, B.RIM[3])
    if xmax - xmin > 1e-4 and ymax - ymin > 1e-4:
        _add_box(bm, xmin, xmax, ymin, ymax, zmin, zmax)


def add_backdrop():
    path = polyhaven.hdri(B.SKY_HDRI, os.path.join(B.PROJECT, "Textures"), res="4k")
    lighting.sky_backdrop(path, strength=0.9, rotation_deg=60)


def finish_render(a, scene, name):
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
        scene.render.use_overwrite = False
        scene.render.use_placeholder = True
        scene.render.filepath = os.path.join(out, f"frames_{res[0]}x{res[1]}", "f_")
        t = time.time()
        bpy.ops.render.render(animation=True)
        print(f"[{name}-anim] {f0}-{f1} in {time.time() - t:.1f}s")
    for f in [int(x) for x in (a.stills or "").split(",") if x]:
        scene.frame_set(f)
        scene.render.filepath = os.path.join(out, f"{name}_still_{f:04d}.png")
        t = time.time()
        bpy.ops.render.render(write_still=True)
        print(f"[{name}-still] frame {f} {time.time() - t:.1f}s")


# ------------------------------------------------------------------ shot A: build-up
def build_A(lite):
    core.reset_scene()
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start, scene.frame_end = 1, FRAMES
    mats = B.build_materials(os.path.join(B.PROJECT, "Textures"), "1k" if lite else "2k")
    mats["soil"] = S.strata_material()
    mats["shrub"] = materials.plain("Shrub", (0.08, 0.12, 0.035, 1.0), 0.9)
    tmpl, arch, env = core.collection("Templates"), core.collection("Architecture"), core.collection("Environment")
    sv, half = B.stair_v_mesh(tmpl, mats["stone"])
    pil = B.pillar_mesh(tmpl, mats["carved"])
    dome = B.dome_mesh(tmpl, mats["carved"])
    for o in (sv, pil, dome):
        o.hide_render = o.hide_viewport = True

    # terraces: one object per level so they can arrive one by one (deepest first)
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
        floor_top = B.WATER_Z - 1.4
        bm = bmesh.new()
        core.add_box(bm, -B.AX0, B.AX0, -B.AY0, B.NORTH + 3.5, PIT_BOTTOM, floor_top)  # pool floor + foundation
        floor = core.mesh_object("PoolFloor", bm, arch, mats["stone"])
        B.place_stairs(arch, sv, half)
        B.build_gallery(arch, mats["carved"], pil)
        B.build_pavilion(arch, mats["carved"], pil, dome)
    finally:
        core.add_box = _add_box

    # soil liner around the pit + the earth "plug" that gets dug out
    bm = bmesh.new()
    x0, x1, y0, y1 = B.RIM
    T, zb = 8.0, PIT_BOTTOM - 1.0
    for box in ((x0 - T, x0, y0 - T, y1 + T), (x1, x1 + T, y0 - T, y1 + T), (x0, x1, y0 - T, y0), (x0, x1, y1, y1 + T)):
        _add_box(bm, *box, zb, -0.25)
    _add_box(bm, x0 - T, x1 + T, y0 - T, y1 + T, zb - 1.0, zb)
    core.mesh_object("PitLiner", bm, env, mats["soil"])
    bm = bmesh.new()
    _add_box(bm, x0 + 0.03, x1 - 0.03, y0 + 0.03, y1 - 0.03, zb + 0.05, 0.0)
    plug = core.mesh_object("EarthPlug", bm, env, mats["ground"])

    terr = B.build_terrain(env, mats["ground"], step=4.0 if lite else 2.0)
    S.scatter([terr], env, env, tmpl, mats)
    water = B.build_water(env, mats["water"])

    # ---- timeline
    plug.keyframe_insert("location", index=2, frame=1)
    plug.location.z = -(abs(zb) + 1.0)
    plug.keyframe_insert("location", index=2, frame=24)
    vanish(plug, 25)
    drop_in(floor, 18)
    for ob in arch.objects:  # stairs ride with their level
        if ob.name.startswith("StairV_"):
            levels[int(ob.name.split("_")[1])].append(ob)
    for k in range(B.N + 2, -1, -1):
        f = 22 + (B.N + 2 - k) * 4
        for j, ob in enumerate(levels[k]):
            drop_in(ob, f + (0 if j == 0 else 3))
    for ob in arch.objects:
        n = ob.name
        if n == "Gallery" or n.startswith("Pillar_g"):
            drop_in(ob, 58)
        elif n == "Pavilion" or n.startswith(("PavP_", "ChhatriP_roof", "Chhatri_roof", "Dome_roof")):
            drop_in(ob, 90)
        elif n.startswith(("ChhatriP_rim", "Chhatri_rim", "Dome_rim")):
            drop_in(ob, 100)
    wz = water.location.z
    water.location.z = wz - 1.3
    water.keyframe_insert("location", index=2, frame=88)
    water.location.z = wz
    water.keyframe_insert("location", index=2, frame=120)
    appear(water, 88)

    lighting.sky_and_sun(elevation_deg=35, azimuth_deg=115, sun_strength=5.5, sky_strength=0.22, sun_angle_deg=0.5)
    cam, tgt = cp.rig(lens=24)
    cp.apply(cam, tgt, [
        (1,   (-26, -40, 30), (0, 16, -2), 24),
        (72,  (-4, -46, 28),  (0, 16, -3), None),
        (144, (24, -38, 26),  (0, 13, -3), 24),
    ])


# ------------------------------------------------------------------ shot B: cutaway (cover sinks away)
def sink_cover(cov, f0=30, f1=72):
    n = 0
    for ob in [o for o in list(cov.all_objects) if o is not None]:
        if ob.type != "MESH":
            continue
        z = ob.location.z
        ob.keyframe_insert("location", index=2, frame=f0)
        ob.location.z = z - SINK
        ob.keyframe_insert("location", index=2, frame=f1)
        for fc in _fcurves(ob):
            if fc.data_path == "location":
                fc.keyframe_points[0].interpolation = "SINE"
                fc.keyframe_points[0].easing = "EASE_IN"
        vanish(ob, f1 + 1)
        n += 1
    return n, 0


def build_B(lite):
    S.FRAMES = FRAMES
    S.SPAN = 299.0
    S.apply_dissolve = sink_cover

    def cam():
        c, t = cp.rig(lens=24)
        cp.apply(c, t, [(1, (52, -40, 32), (0, 6, -4), 24), (84, (42, -12, 10), (-1, 6, -8), None),
                        (144, (30, 2, -3), (-2, 5, -7), 24)])
    S.build_camera = cam
    S.build(lite)


# ------------------------------------------------------------------ shot C: monsoon, water rises, villagers
RISE = 3 * B.H


def _hide_all(cov):
    for ob in list(cov.all_objects):
        ob.hide_render = ob.hide_viewport = True


def build_C(lite):
    S.FRAMES = FRAMES
    S.SPAN = 299.0
    S.apply_dissolve = lambda cov: (_hide_all(cov), (0, 0))[1]

    def cam():
        c, t = cp.rig(lens=32)
        cp.apply(c, t, [(1, (8, -12, -4), (-12, -3, -6.5), 32), (144, (10, -7, -1), (-12, 1, -6), 32)])
    S.build_camera = cam
    S.build(lite)
    scene = bpy.context.scene

    # water surface + water body in the cut rise together (same keys -> same easing)
    water, col = bpy.data.objects["Water"], bpy.data.objects["WaterColumn"]
    z0 = B.WATER_Z - 1.4
    for v in col.data.vertices:
        v.co.z -= z0
    col.location.z = z0
    h0 = B.WATER_Z - 0.01 - z0
    for f, dz in ((12, 0.0), (132, RISE)):
        water.location.z = dz
        water.keyframe_insert("location", index=2, frame=f)
        col.scale.z = (h0 + dz) / h0
        col.keyframe_insert("scale", index=2, frame=f)

    # villagers (section side x <= 0): two walk DOWN the zig-zag stair flights of the west wall,
    # two stand on a ledge above the final water level
    pc = core.collection("People")
    half = 0.3 + 4 * 0.3                       # stair_v_mesh defaults: landing/2 + (steps-1)*tread

    def wall_stairs(k):
        ax = B.AX0 - k * B.D
        return sorted(o.location.y for o in bpy.data.objects
                      if o.name.startswith(f"StairV_{k}_") and abs(o.location.x + ax) < 0.1)

    def descent(k0, k1, u_pref, d=1):
        u = min(wall_stairs(k0), key=lambda s: abs(s - u_pref))
        pts = []
        for k in range(k0, k1):
            x = -(B.AX0 - k * B.D) + 0.45
            pts.append((x, u, -k * B.H))                         # landing
            pts.append((x, u + d * half, -(k + 1) * B.H))        # bottom of the flight
            nxt = [s for s in wall_stairs(k + 1) if (s - u) * d > 0]
            if k + 1 == k1 or not nxt:
                pts.append((x + 0.5, u + d * (half + 0.8), -(k + 1) * B.H))
                break
            u = min(nxt, key=lambda s: abs(s - u))
        return pts

    w = people.villager(pc, "woman", (0, 0, 0), 0, "pink", pot=True, tag="w1")
    pw = descent(3, 6, -5.0)
    people.walk(w, 1, FRAMES, pw, stride_frames=7)
    m = people.villager(pc, "man", (0, 0, 0), 0, "saffron", tag="m1")
    pm = descent(2, 5, -7.0)
    people.walk(m, 1, FRAMES, pm, stride_frames=7)

    k = 6
    ax = B.AX0 - (k - 1) * B.D
    ledge_x, ledge_z = -ax + 0.55, -k * B.H
    busy = wall_stairs(k - 1)

    def free_y(pref):
        for y in sorted((pref + i * 0.3 for i in range(-20, 21)), key=lambda y: abs(y - pref)):
            if all(abs(y - s) > half + 0.5 for s in busy):
                return y
        return pref

    s1 = people.villager(pc, "man", (ledge_x, free_y(8.0), ledge_z), -90, "red", tag="m2")
    people.idle(s1, 1, FRAMES)
    s2 = people.villager(pc, "woman", (ledge_x, free_y(11.0), ledge_z), -100, "yellow", pot=True, tag="w2")
    people.idle(s2, 1, FRAMES, phase=12)
    print(f"[C] woman path {pw[0]} -> {pw[-1]}; man path {pm[0]} -> {pm[-1]}")


def main():
    a = parse_args()
    t = time.time()
    {"A": build_A, "B": build_B, "C": build_C}[a.shot](a.lite)
    add_backdrop()
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, FRAMES
    print(f"[demo {a.shot}] built in {time.time() - t:.1f}s objects={len(bpy.data.objects)}")
    if not a.no_save:
        blend = os.path.join(B.PROJECT, "Scenes", f"demo_shot{a.shot}.blend")
        os.makedirs(os.path.dirname(blend), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=blend)
    finish_render(a, scene, f"shot{a.shot}")


if __name__ == "__main__":
    main()
