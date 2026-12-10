"""Reusable cinematic camera moves.

Every preset RETURNS a list of keyframe points  (frame, camera_xyz, target_xyz, lens_or_None)
so presets can be chained into one continuous shot:

    cam, tgt = rig(lens=24)
    pts  = aerial_flyover((0, 0, 0), 1, 150, height=60, distance=90)
    pts += underground_descent(151, 400, rim=(0, -15, 3), bottom=(0, 0, -9), look_rim=(0, 10, -8), look_bottom=(0, 16, -7))
    apply(cam, tgt, pts)

Keys use Blender's default Bezier + auto-clamped handles, so motion eases in/out smoothly.
"""
import math
import bpy
from mathutils import Vector


def rig(name="Camera", lens=24.0, sensor_mm=36.0, clip_end=3000.0):
    scene = bpy.context.scene
    cd = bpy.data.cameras.new(name)
    cd.lens, cd.sensor_width, cd.clip_start, cd.clip_end = lens, sensor_mm, 0.05, clip_end
    cam = bpy.data.objects.new(name, cd)
    tgt = bpy.data.objects.new(name + "_Target", None)
    tgt.empty_display_type, tgt.empty_display_size = "SPHERE", 0.5
    scene.collection.objects.link(cam)
    scene.collection.objects.link(tgt)
    c = cam.constraints.new("TRACK_TO")
    c.target, c.track_axis, c.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"
    scene.camera = cam
    return cam, tgt


def apply(cam, tgt, points):
    for p in points:
        f, cpos, tpos = p[0], p[1], p[2]
        lens = p[3] if len(p) > 3 else None
        cam.location = cpos
        cam.keyframe_insert("location", frame=f)
        tgt.location = tpos
        tgt.keyframe_insert("location", frame=f)
        if lens:
            cam.data.lens = lens
            cam.data.keyframe_insert("lens", frame=f)


def _v(x):
    return Vector(x)


def _frames(f0, f1, n):
    return [round(f0 + (f1 - f0) * i / (n - 1)) for i in range(n)]


# 1. Cinematic aerial flyover — high camera glides across the site while looking at it.
def aerial_flyover(center, f0, f1, height=60.0, distance=90.0, heading_deg=20.0, travel=45.0, drop=0.25, lens=24):
    c = _v(center)
    h = math.radians(heading_deg)
    fwd = Vector((math.sin(h), math.cos(h), 0))
    start = c - fwd * distance + Vector((0, 0, height))
    end = start + fwd * travel - Vector((0, 0, height * drop))
    mid = (start + end) / 2
    return [(f0, start, c, lens), ((f0 + f1) // 2, mid, c + fwd * 2, None), (f1, end, c + fwd * 4, None)]


# 2. Slow architectural zoom — gentle dolly-in (optionally with a lens zoom).
def slow_zoom(center, f0, f1, cam_pos, amount=0.3, lens_from=None, lens_to=None):
    c, s = _v(center), _v(cam_pos)
    e = s + (c - s) * amount
    return [(f0, s, c, lens_from), (f1, e, c, lens_to)]


# 3. Building orbit — circle around a point at constant height.
def orbit(center, f0, f1, radius=40.0, height=20.0, start_deg=-120.0, sweep_deg=90.0, target_z=None, lens=None):
    c = _v(center)
    t = c.copy()
    if target_z is not None:
        t.z = target_z
    steps = max(3, int(abs(sweep_deg) / 15) + 1)
    pts = []
    for i, f in enumerate(_frames(f0, f1, steps)):
        a = math.radians(start_deg + sweep_deg * i / (steps - 1))
        pos = Vector((c.x + radius * math.cos(a), c.y + radius * math.sin(a), c.z + height))
        pts.append((f, pos, t, lens if i == 0 else None))
    return pts


# 4. Underground descent — from the rim down into a pit / well / tunnel, with the gaze lowering.
def underground_descent(f0, f1, rim, bottom, look_rim, look_bottom, lens=None):
    r, b, lr, lb = _v(rim), _v(bottom), _v(look_rim), _v(look_bottom)
    mid = r.lerp(b, 0.5)
    mid.z = r.z + (b.z - r.z) * 0.6  # drop a bit faster in the middle
    return [(f0, r, lr, lens), ((f0 + f1) // 2, mid, lr.lerp(lb, 0.5), None), (f1, b, lb, None)]


# 5. Cross-section reveal — a cutter sweeps through objects exposing the interior,
#    while the camera holds a side view and drifts slightly. Returns camera points.
def cross_section_reveal(objects, f0, f1, axis="Y", start=30.0, end=0.0, cutter_size=400.0,
                         cam_pos=(60, 0, 15), look_at=(0, 0, 0), solver="EXACT"):
    ai = "XYZ".index(axis.upper())
    cutter = bpy.data.objects.new("SectionCutter", bpy.data.meshes.new("SectionCutter"))
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.to_mesh(cutter.data)
    bm.free()
    bpy.context.scene.collection.objects.link(cutter)
    cutter.scale = (cutter_size, cutter_size, cutter_size)
    cutter.display_type, cutter.hide_render = "WIRE", True
    half = cutter_size / 2
    for f, plane in ((f0, start), (f1, end)):
        loc = [0.0, 0.0, 0.0]
        loc[ai] = plane - half  # cutter occupies everything on the negative side of the plane
        cutter.location = loc
        cutter.keyframe_insert("location", frame=f)
    for ob in objects:
        m = ob.modifiers.new("Section", "BOOLEAN")
        m.operation, m.object = "DIFFERENCE", cutter
        try:
            m.solver = solver
        except TypeError:
            pass
    s = _v(cam_pos)
    return [(f0, s, _v(look_at)), (f1, s + (_v(look_at) - s) * 0.15, _v(look_at))]


# 6. Smooth cinematic pullback — move away and up to a wide establishing view.
def pullback(center, f0, f1, start_pos, factor=2.5, rise=1.6, lens_from=None, lens_to=None):
    c, s = _v(center), _v(start_pos)
    off = s - c
    e = c + Vector((off.x * factor, off.y * factor, off.z * factor * rise))
    mid = s.lerp(e, 0.45)
    return [(f0, s, c, lens_from), ((f0 + f1) // 2, mid, c, None), (f1, e, c, lens_to)]
