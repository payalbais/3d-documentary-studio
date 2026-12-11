"""Ancient Indian Stepwell Reconstruction: procedural scene + camera + render.

Run (headless):
  blender -b --factory-startup -P build_scene.py -- --mode save                 # build + save .blend (laptop)
  blender -b --factory-startup -P build_scene.py -- --mode check                # tiny solid-shaded stills (laptop)
  blender -b --factory-startup -P build_scene.py -- --mode preview --out DIR    # low-res animation (Kaggle GPU)
  blender -b --factory-startup -P build_scene.py -- --mode stills  --out DIR    # key frames full-res (Kaggle GPU)
  blender -b --factory-startup -P build_scene.py -- --mode final   --out DIR    # 1080x1920 animation (Kaggle GPU)
"""
import argparse, math, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
STUDIO = PROJECT
while not os.path.isdir(os.path.join(STUDIO, "Scripts", "lib", "studio")):  # find the studio root
    STUDIO = os.path.dirname(STUDIO)
sys.path.insert(0, os.path.join(STUDIO, "Scripts", "lib"))

import bpy, bmesh  # noqa: E402
from mathutils import Vector, noise  # noqa: E402
from studio import core, materials, lighting, render, polyhaven, camera_presets as cp  # noqa: E402

# ------------------------------------------------------------------ dimensions (metres)
H = 1.1            # terrace riser height
D = 1.1            # terrace ledge depth
N = 11             # terraces from ground to water
AX0 = 18.0         # opening half-width at ground (x)
AY0 = 16.0         # south edge of opening at ground (y = -AY0)
NORTH = 16.0       # gallery facade plane (y = +NORTH)
RIM = (-20.0, 20.0, -18.0, 24.0)  # stone-paved rim / terrain hole (xmin, xmax, ymin, ymax)
WOUT = 26.0        # masonry extent below ground
WATER_Z = -N * H + 0.6
STOREY = 3.0       # gallery storey height
SLAB = 0.35
FPS, SECONDS = 30, 25
FRAMES = FPS * SECONDS

SKY_HDRI = "kloofendal_48d_partly_cloudy_puresky"  # Poly Haven CC0, camera backdrop only
TEX = {  # Poly Haven CC0 textures
    "stone": "large_sandstone_blocks_01",
    "carved": "sandstone_cracks",
    "ground": "dry_ground_rocks",
}


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--mode", default="save", choices=["save", "check", "eevee", "preview", "stills", "final"])
    p.add_argument("--out", default=None)
    p.add_argument("--tex", default=os.path.join(PROJECT, "Textures"))
    p.add_argument("--res", default=None, help="WxH")
    p.add_argument("--frames", default=None, help="start-end")
    p.add_argument("--step", type=int, default=None)
    p.add_argument("--samples", type=int, default=None)
    p.add_argument("--stills", default="1,200,300,420,540,640,750")
    p.add_argument("--exposure", type=float, default=0.0)
    p.add_argument("--lite", action="store_true", help="low-RAM: 1k textures, coarser terrain")
    return p.parse_args(argv)


# ------------------------------------------------------------------ materials
def build_materials(tex_dir, res="2k"):
    mats = {}
    for key, asset in TEX.items():
        maps = polyhaven.texture(asset, tex_dir, res=res)
        size = polyhaven.real_size_m(asset, 2.0)
        if key == "stone":
            mats[key] = materials.pbr_stone("Stone_Blocks", maps, tile_m=size, tint=(1.0, 0.84, 0.66, 1),
                                            bump=0.7, damp_top=WATER_Z + 2.2, damp_height=2.5)
        elif key == "carved":
            mats[key] = materials.pbr_stone("Stone_Carved", maps, tile_m=size, tint=(1.0, 0.86, 0.7, 1),
                                            bump=0.4, damp_top=WATER_Z + 1.5, damp_height=2.0)
        else:
            mats[key] = materials.pbr_stone("Ground", maps, tile_m=size * 1.5, tint=(1.0, 0.8, 0.52, 1),
                                            bump=0.5, variation=0.0, breakup_scale=0.025, breakup_range=(0.62, 1.18))
    mats["water"] = materials.water(color=(0.006, 0.022, 0.014, 1.0), ripple=0.08)
    nz = next(n for n in mats["water"].node_tree.nodes if n.type == "TEX_NOISE")  # slow moving ripples
    nz.noise_dimensions = "4D"
    nz.inputs["Scale"].default_value = 3.0
    w = nz.inputs["W"]
    w.default_value = 0.0; w.keyframe_insert("default_value", frame=1)
    w.default_value = 6.0; w.keyframe_insert("default_value", frame=FRAMES)
    for fc in (mats["water"].node_tree.animation_data.action.fcurves if mats["water"].node_tree.animation_data and hasattr(mats["water"].node_tree.animation_data.action, "fcurves") else []):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    return mats


# ------------------------------------------------------------------ geometry
def build_terraces(col, mat):
    bm = bmesh.new()
    for k in range(N + 3):
        ax, ay = AX0 - k * D, AY0 - k * D
        zt, zb = -k * H, -k * H - H
        out_x, out_y = (-RIM[0], -RIM[2]) if k == 0 else (WOUT, WOUT)
        core.add_box(bm, -out_x, -ax, -out_y, NORTH if k else RIM[3], zb, zt)   # west
        core.add_box(bm, ax, out_x, -out_y, NORTH if k else RIM[3], zb, zt)     # east
        core.add_box(bm, -ax, ax, -out_y, -ay, zb, zt)                          # south
    floor_top = WATER_Z - 1.4
    core.add_box(bm, -AX0, AX0, -AY0, NORTH + 3.5, floor_top - 1.0, floor_top)  # pool floor
    ob = core.mesh_object("Terraces", bm, col, mat)
    core.bevel(ob, 0.025)
    return ob


def stair_v_mesh(col, mat, width=0.9, landing=0.6, tread=0.3, steps=5):
    """Inverted-V double flight (landing in the middle, flights descending left and right)."""
    rise = H / steps
    bm = bmesh.new()
    core.add_box(bm, -landing / 2, landing / 2, 0, width, -H, 0)
    for i in range(1, steps):
        top = -i * rise
        x0, x1 = landing / 2 + (i - 1) * tread, landing / 2 + i * tread
        core.add_box(bm, x0, x1, 0, width, -H, top)
        core.add_box(bm, -x1, -x0, 0, width, -H, top)
    ob = core.mesh_object("StairV", bm, col, mat)
    core.bevel(ob, 0.012)
    return ob, landing / 2 + (steps - 1) * tread


def place_stairs(col, src, half):
    period = 2 * half + 1.2
    count = 0
    for k in range(N):
        ax, ay, z = AX0 - k * D, AY0 - k * D, -k * H
        off = 0.0 if k % 2 == 0 else period / 2
        walls = [  # (u_min, u_max, location(u), rot_z)
            (-(ay - D), NORTH - 0.2, lambda u: (-ax, u, z), -math.pi / 2),
            (-(ay - D), NORTH - 0.2, lambda u: (ax, u, z), math.pi / 2),
            (-(ax - D), ax - D, lambda u: (u, -ay, z), 0.0),
        ]
        for umin, umax, loc, rot in walls:
            u = umin + half + 0.2 + off
            while u + half <= umax:
                core.instance(src, f"StairV_{k}_{count}", col, loc(u), rot)
                count += 1
                u += period
    return count


def pillar_mesh(col, mat, height=STOREY - SLAB):
    bm = bmesh.new()
    core.add_box(bm, -0.28, 0.28, -0.28, 0.28, 0, 0.25)                   # base
    core.add_box(bm, -0.18, 0.18, -0.18, 0.18, 0.25, height - 0.3)        # shaft
    core.add_box(bm, -0.24, 0.24, -0.24, 0.24, height - 0.42, height - 0.3)  # ring
    core.add_box(bm, -0.28, 0.28, -0.28, 0.28, height - 0.3, height - 0.12)  # capital
    core.add_box(bm, -0.4, 0.4, -0.3, 0.3, height - 0.12, height)         # bracket
    ob = core.mesh_object("Pillar", bm, col, mat)
    core.bevel(ob, 0.01)
    return ob


def build_gallery(col, mat, pillar):
    """Four storeys of recessed colonnades in the north wall, narrowing with depth like the pit."""
    bm = bmesh.new()
    gws = [AX0 - STOREY * (j + 1) - 0.6 for j in range(4)]
    for j, gw in enumerate(gws):
        zt, zb = -STOREY * j, -STOREY * (j + 1)
        wo = RIM[1] if j == 0 else WOUT  # top storey stays inside the rim (no overlap with terrain)
        core.add_box(bm, -wo, -gw, NORTH, RIM[3], zb, zt)     # solid wall left
        core.add_box(bm, gw, wo, NORTH, RIM[3], zb, zt)       # solid wall right
        core.add_box(bm, -gw, gw, NORTH + 3.0, RIM[3], zb, zt)  # back wall
        span = gws[j - 1] if j else gw
        core.add_box(bm, -span, span, NORTH - 0.4, NORTH + 3.0, zt - SLAB, zt)  # cornice / floor slab above
        core.add_box(bm, -span - 0.2, span + 0.2, NORTH - 0.55, NORTH - 0.25, zt - SLAB - 0.15, zt - SLAB + 0.05)  # drip moulding
        bays = max(2, round(2 * gw / 2.4))
        for i in range(bays + 1):
            x = -gw + 0.3 + (2 * gw - 0.6) * i / bays
            for y in (NORTH + 0.3, NORTH + 1.9):
                core.instance(pillar, f"Pillar_g{j}_{i}_{int(y)}", col, (x, y, zb))
    core.add_box(bm, -WOUT, WOUT, NORTH, RIM[3], -N * H - 3.0, -STOREY * 4)  # below lowest storey
    ob = core.mesh_object("Gallery", bm, col, mat)
    core.bevel(ob, 0.02)
    return ob


def dome_mesh(col, mat, radius=1.0):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=radius)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -1e-4], context="VERTS")
    cone = bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=0.1 * radius, radius2=0.0, depth=0.5 * radius)
    bmesh.ops.translate(bm, verts=cone["verts"], vec=(0, 0, radius + 0.2 * radius))
    return core.mesh_object("Dome", bm, col, mat, smooth=True)


def chhatri(col, mat, pillar, dome, x, y, z, s=1.0, tag="c"):
    """Small domed kiosk: 4 short pillars, slab, dome."""
    ps = 0.55 * s
    for i, (dx, dy) in enumerate(((-0.8, -0.8), (0.8, -0.8), (-0.8, 0.8), (0.8, 0.8))):
        core.instance(pillar, f"ChhatriP_{tag}_{i}", col, (x + dx * s, y + dy * s, z + 0.3 * s), 0, (s, s, ps))
    bm = bmesh.new()
    core.add_box(bm, x - 1.15 * s, x + 1.15 * s, y - 1.15 * s, y + 1.15 * s, z, z + 0.3 * s)          # plinth
    top = z + 0.3 * s + (STOREY - SLAB) * ps
    core.add_box(bm, x - 1.25 * s, x + 1.25 * s, y - 1.25 * s, y + 1.25 * s, top, top + 0.18 * s)    # slab
    core.add_box(bm, x - 0.95 * s, x + 0.95 * s, y - 0.95 * s, y + 0.95 * s, top + 0.18 * s, top + 0.35 * s)  # drum
    core.mesh_object(f"Chhatri_{tag}", bm, col, mat)
    core.instance(dome, f"Dome_{tag}", col, (x, y, top + 0.35 * s), 0, (0.9 * s, 0.9 * s, 0.95 * s))


def build_pavilion(col, mat, pillar, dome):
    bm = bmesh.new()
    core.add_box(bm, -RIM[1] + 0.0, RIM[1], NORTH, RIM[3], 0, 0.6)                 # plinth on the north rim
    core.add_box(bm, -11, 11, NORTH + 5.6, NORTH + 6.0, 0.6, STOREY - SLAB + 0.6)  # back wall
    for sx in (-1, 1):
        core.add_box(bm, sx * 10.6, sx * 11, NORTH + 0.8, NORTH + 6.0, 0.6, STOREY - SLAB + 0.6)  # side walls
    rt = STOREY - SLAB + 0.6
    core.add_box(bm, -11.6, 11.6, NORTH + 0.2, NORTH + 6.4, rt, rt + SLAB)        # roof
    core.add_box(bm, -11.8, 11.8, NORTH + 0.05, NORTH + 6.55, rt + SLAB, rt + SLAB + 0.12)  # cornice
    core.add_box(bm, -11.6, 11.6, NORTH + 0.2, NORTH + 0.45, rt + SLAB + 0.12, rt + SLAB + 0.7)  # parapet
    ob = core.mesh_object("Pavilion", bm, col, mat)
    core.bevel(ob, 0.02)
    for i in range(9):
        core.instance(pillar, f"PavP_{i}", col, (-10 + 2.5 * i, NORTH + 1.0, 0.6))
    roof = rt + SLAB + 0.12
    for i, x in enumerate((-7, 0, 7)):
        chhatri(col, mat, pillar, dome, x, NORTH + 3.3, roof, 1.35 if x == 0 else 1.0, f"roof{i}")
    for sx in (-1, 1):
        chhatri(col, mat, pillar, dome, sx * 19.0, -17.0, 0.0, 0.85, f"rim{sx}")


def build_terrain(col, mat, half=300.0, step=2.0, far=3000.0):
    """Grid is dense near the stepwell and stretched toward the horizon (edge at `far` m, no visible end)."""
    n = int(2 * half / step) + 1
    kw = far / half - 1.0

    def warp(u):
        return u * (1.0 + kw * (abs(u) / half) ** 3)
    xmin, xmax, ymin, ymax = RIM

    def dist_rim(x, y):
        dx = max(xmin - x, 0, x - xmax)
        dy = max(ymin - y, 0, y - ymax)
        return math.hypot(dx, dy)

    def smooth(a, b, t):
        t = min(1.0, max(0.0, (t - a) / (b - a)))
        return t * t * (3 - 2 * t)

    bm = bmesh.new()
    verts = []
    for j in range(n):
        y = warp(-half + j * step)
        row = []
        for i in range(n):
            x = warp(-half + i * step)
            d = dist_rim(x, y)
            hills = noise.fractal(Vector((x * 0.008, y * 0.008, 0.0)), 1.0, 2.0, 5) * 10.0 + min(d, 250.0) * 0.03
            micro = noise.fractal(Vector((x * 0.15, y * 0.15, 3.1)), 1.0, 2.0, 3) * 0.18
            z = smooth(8, 90, d) * hills + smooth(0.5, 4, d) * micro
            row.append(bm.verts.new((x, y, z)))
        verts.append(row)
    for j in range(n - 1):
        for i in range(n - 1):
            cx, cy = warp(-half + (i + 0.5) * step), warp(-half + (j + 0.5) * step)
            if xmin < cx < xmax and ymin < cy < ymax:
                continue
            bm.faces.new((verts[j][i], verts[j][i + 1], verts[j + 1][i + 1], verts[j + 1][i]))
    return core.mesh_object("Terrain", bm, col, mat, smooth=True)


def build_water(col, mat):
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.0)
    for v in bm.verts:
        v.co = Vector(((AX0 if v.co.x > 0 else -AX0), (NORTH + 3.5 if v.co.y > 0 else -AY0), WATER_Z))
    return core.mesh_object("Water", bm, col, mat)


# ------------------------------------------------------------------ camera
def build_camera():
    cam, tgt = cp.rig(lens=24)
    pts = [  # (frame, camera, look-at, lens)
        (1,   (-28, -46, 44),   (0, 3, -6),  24),   # aerial opening
        (150, (-17, -34, 28),   (0, 5, -7),  None),
        (260, (-8, -26, 14),    (0, 8, -8),  None),  # approach the rim
        (340, (-3, -15, 3),     (0, 12, -8), None),  # over the edge
        (450, (1, -7, -5),      (0, 16, -8), None),  # descent along the stairs
        (550, (0, -0.5, -9.3),  (0, 16, -7), 20),    # near the water, facing the galleries
        (640, (9, -12, 5),      (0, 8, -6),  None),  # rise out
        (750, (26, -38, 34),    (0, 4, -5),  24),    # final wide reveal
    ]
    cp.apply(cam, tgt, pts)
    return cam


# ------------------------------------------------------------------ main
def setup_eevee(scene, res=None, samples=None):
    """Low-load LOCAL EEVEE settings for the T480 (4 threads, small res, AgX)."""
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            pass
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 4
    scene.render.resolution_x, scene.render.resolution_y = res or (360, 640)
    scene.render.resolution_percentage = 100
    ee = scene.eevee
    ee.taa_render_samples = samples or 16
    for attr, val in (("use_raytracing", False), ("use_shadows", True), ("shadow_ray_count", 1),
                      ("shadow_step_count", 4), ("use_volumetric_shadows", False)):
        if hasattr(ee, attr):
            setattr(ee, attr, val)
    if hasattr(ee, "shadow_resolution_scale"):
        ee.shadow_resolution_scale = 1.0
    vs = scene.view_settings
    try:
        vs.view_transform = "AgX"
        looks = [i.identifier for i in vs.bl_rna.properties["look"].enum_items]
        print("[eevee] looks:", looks)
        for lk in looks:
            if "Medium High Contrast" in lk:
                vs.look = lk
                break
    except TypeError:
        pass
    scene.render.image_settings.file_format = "PNG"
    print(f"[eevee] look={vs.view_transform}/{vs.look}"); print(f"[eevee] engine={scene.render.engine} res={scene.render.resolution_x}x{scene.render.resolution_y} spp={ee.taa_render_samples}")
    return ee


def build(tex_dir, lite=False):
    t = time.time()
    core.reset_scene()
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start, scene.frame_end = 1, FRAMES
    mats = build_materials(tex_dir, "1k" if lite else "2k")
    arch = core.collection("Architecture")
    env = core.collection("Environment")
    build_terraces(arch, mats["stone"])
    sv, half = stair_v_mesh(arch, mats["stone"])
    n_st = place_stairs(arch, sv, half)
    sv.hide_render = sv.hide_viewport = True  # template mesh (instances are used)
    pil = pillar_mesh(arch, mats["carved"])
    pil.hide_render = pil.hide_viewport = True
    dome = dome_mesh(arch, mats["carved"])
    dome.hide_render = dome.hide_viewport = True
    build_gallery(arch, mats["carved"], pil)
    build_pavilion(arch, mats["carved"], pil, dome)
    build_terrain(env, mats["ground"], step=4.0 if lite else 2.0)
    build_water(env, mats["water"])
    lighting.sky_and_sun(elevation_deg=30, azimuth_deg=245, sun_strength=6.0, sky_strength=0.22, sun_angle_deg=0.5)
    build_camera()
    print(f"[build] done in {time.time() - t:.1f}s  objects={len(bpy.data.objects)} stair flights={n_st}")


def main():
    a = parse_args()
    build(os.path.abspath(a.tex), a.lite)
    scene = bpy.context.scene
    out = os.path.abspath(a.out or os.path.join(PROJECT, "Preview_Renders"))
    os.makedirs(out, exist_ok=True)
    res = tuple(int(v) for v in a.res.split("x")) if a.res else None
    fr = tuple(int(v) for v in a.frames.split("-")) if a.frames else (1, FRAMES)

    if a.mode == "save":
        path = os.path.join(PROJECT, "Scenes", "stepwell.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        print("[save]", path)
    elif a.mode == "check":  # cheap solid-shaded composition check on the laptop
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "MATERIAL"
        scene.display.shading.show_shadows = True
        scene.render.resolution_x, scene.render.resolution_y = res or (270, 480)
        for f in [int(x) for x in a.stills.split(",")]:
            scene.frame_set(f)
            scene.render.filepath = os.path.join(out, f"check_{f:04d}.png")
            bpy.ops.render.render(write_still=True)
    elif a.mode == "eevee":  # low-load LOCAL render on the T480
        setup_eevee(scene, res, a.samples)
        if a.frames:  # short animation clip as numbered PNGs (resume: skip existing frames)
            scene.render.use_overwrite = False
            scene.render.use_placeholder = True
            scene.frame_start, scene.frame_end = fr
            scene.render.filepath = os.path.join(out, "eevee_frames", "f_")
            t = time.time()
            bpy.ops.render.render(animation=True)
            print(f"[eevee-anim] {fr} in {time.time() - t:.1f}s")
        else:
            for f in [int(x) for x in a.stills.split(",")]:
                scene.frame_set(f)
                scene.render.filepath = os.path.join(out, f"eevee_{f:04d}.png")
                t = time.time()
                bpy.ops.render.render(write_still=True)
                print(f"[eevee-still] frame {f} {time.time() - t:.1f}s")
    elif a.mode == "stills":
        render.setup("final", res=res or (1080, 1920), fps=FPS, samples=a.samples, exposure=a.exposure)
        for f in [int(x) for x in a.stills.split(",")]:
            scene.frame_set(f)
            scene.render.filepath = os.path.join(out, f"still_{f:04d}.png")
            t = time.time()
            bpy.ops.render.render(write_still=True)
            print(f"[still] frame {f} {time.time() - t:.1f}s")
    else:
        q = "final" if a.mode == "final" else "preview"
        render.setup(q, res=res or ((1080, 1920) if q == "final" else (540, 960)), fps=FPS, frame_range=fr,
                     step=a.step or (1 if q == "final" else 2), samples=a.samples,
                     out_path=os.path.join(out, "frames", "frame_"), exposure=a.exposure)
        t = time.time()
        bpy.ops.render.render(animation=True)
        print(f"[anim] rendered in {time.time() - t:.1f}s")


if __name__ == "__main__":
    main()
