"""Procedural low-poly villagers (original, no external assets) + simple walk / idle animation.

    v = villager(col, "man", (x, y, z), facing_deg=90, palette="saffron")
    walk(v, f0, f1, [(x0, y0, z0), (x1, y1, z1)])      # legs + arms swing, body bobs
    idle(v, f0, f1)                                      # gentle sway

A figure is an Empty (feet at origin, faces local +Y) with child parts; ~1.7 m tall.
"""
import math
import bpy, bmesh
from mathutils import Vector
from . import materials

SKIN = (0.36, 0.2, 0.12, 1)
PALETTES = {  # turban / top, bottom, accent
    "saffron": ((0.85, 0.32, 0.03, 1), (0.92, 0.9, 0.84, 1), (0.92, 0.9, 0.84, 1)),
    "red":     ((0.7, 0.05, 0.04, 1), (0.9, 0.88, 0.8, 1), (0.9, 0.88, 0.8, 1)),
    "pink":    ((0.85, 0.2, 0.4, 1), (0.75, 0.08, 0.12, 1), (0.95, 0.65, 0.1, 1)),
    "yellow":  ((0.95, 0.7, 0.05, 1), (0.1, 0.3, 0.6, 1), (0.8, 0.1, 0.25, 1)),
}
_mats = {}


def _mat(name, color, rough=0.75):
    key = (name, tuple(round(c, 3) for c in color))
    if key not in _mats:
        _mats[key] = materials.plain(f"P_{name}", color, rough)
    return _mats[key]


def _part(name, col, parent, mat, build, loc=(0, 0, 0), smooth=True):
    bm = bmesh.new()
    build(bm)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.shade_smooth()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    ob.parent = parent
    ob.location = loc
    return ob


def _cyl(r1, r2, z0, z1, seg=10):
    def b(bm):
        res = bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r1, radius2=r2, depth=z1 - z0)
        bmesh.ops.translate(bm, verts=res["verts"], vec=(0, 0, (z0 + z1) / 2))
    return b


def _sphere(r, z, sx=1.0, sy=1.0, sz=1.0, seg=12):
    def b(bm):
        res = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2 + 1, radius=r)
        for v in res["verts"]:
            v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz + z))
    return b


def villager(col, kind="man", location=(0, 0, 0), facing_deg=0.0, palette="saffron", pot=False, tag="v"):
    top, bottom, accent = PALETTES[palette]
    root = bpy.data.objects.new(f"Villager_{tag}", None)
    root.empty_display_size = 0.3
    col.objects.link(root)
    root.location = location
    root.rotation_euler = (0, 0, math.radians(facing_deg))
    skin = _mat("skin", SKIN, 0.6)
    parts = {"root": root, "legs": [], "arms": []}
    if kind == "man":
        for s in (-1, 1):   # legs pivot at the hip
            parts["legs"].append(_part(f"{tag}_leg{s}", col, root, _mat("bottom", bottom), _cyl(0.075, 0.06, -0.86, 0.0), (s * 0.1, 0, 0.9)))
        _part(f"{tag}_body", col, root, _mat("kurta", accent), _cyl(0.2, 0.17, 0.78, 1.46))
        head_mat = _mat("turban", top, 0.85)
        _part(f"{tag}_turban", col, root, head_mat, _sphere(0.14, 1.72, 1.05, 1.05, 0.65))
    else:
        _part(f"{tag}_skirt", col, root, _mat("ghagra", bottom), _cyl(0.36, 0.17, 0.02, 0.95, 14))
        _part(f"{tag}_body", col, root, _mat("choli", accent), _cyl(0.17, 0.15, 0.92, 1.44))
        head_mat = _mat("odhni", top, 0.85)
        _part(f"{tag}_odhni", col, root, head_mat, _sphere(0.135, 1.62, 1.05, 1.1, 1.05))
    for s in (-1, 1):       # arms pivot at the shoulder
        parts["arms"].append(_part(f"{tag}_arm{s}", col, root, _mat("kurta" if kind == "man" else "choli", accent),
                                   _cyl(0.055, 0.045, -0.62, 0.0, 8), (s * 0.24, 0, 1.42)))
    _part(f"{tag}_neck", col, root, skin, _cyl(0.05, 0.05, 1.44, 1.52, 8))
    _part(f"{tag}_head", col, root, skin, _sphere(0.115, 1.6, 0.95, 1.0, 1.1))
    if pot:
        _part(f"{tag}_pot", col, root, _mat("clay", (0.45, 0.16, 0.06, 1), 0.6), _sphere(0.17, 1.9, 1, 1, 0.9))
        parts["arms"][1].rotation_euler = (0, math.radians(150), 0)  # one hand up to steady the pot
    parts["pot"] = pot
    return parts


def _key_rot(ob, frame, angle_x, angle_y=None):
    r = ob.rotation_euler
    ob.rotation_euler = (angle_x, r.y if angle_y is None else angle_y, r.z)
    ob.keyframe_insert("rotation_euler", frame=frame)


def walk(v, f0, f1, path, stride_frames=8, swing_deg=26):
    """Walk along path (list of xyz) between frames f0..f1, facing the direction of travel."""
    root = v["root"]
    pts = [Vector(p) for p in path]
    total = sum((b - a).length for a, b in zip(pts, pts[1:])) or 1.0
    f, acc = f0, 0.0
    for i, p in enumerate(pts):
        if i:
            acc += (p - pts[i - 1]).length
        f = round(f0 + (f1 - f0) * acc / total)
        root.location = p
        root.keyframe_insert("location", frame=f)
        d = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)])
        if d.length > 1e-6:
            root.rotation_euler = (0, 0, math.atan2(d.y, d.x) - math.pi / 2)
            root.keyframe_insert("rotation_euler", frame=f)
    for fc in _fcurves(root):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    sw = math.radians(swing_deg)
    for k, fr in enumerate(range(f0, f1 + 1, stride_frames)):
        s = 1 if k % 2 == 0 else -1
        for i, leg in enumerate(v["legs"]):
            _key_rot(leg, fr, s * sw * (1 if i == 0 else -1))
        for i, arm in enumerate(v["arms"]):
            if v["pot"] and i == 1:
                continue
            _key_rot(arm, fr, -s * sw * 0.7 * (1 if i == 0 else -1))


def idle(v, f0, f1, period=48, deg=4.0, phase=0):
    root = v["root"]
    base = root.rotation_euler.z
    for k, fr in enumerate(range(f0 - phase, f1 + period, period // 2)):
        root.rotation_euler = (0, 0, base + math.radians(deg if k % 2 else -deg))
        root.keyframe_insert("rotation_euler", frame=fr)
    for i, arm in enumerate(v["arms"]):
        if v["pot"] and i == 1:
            continue
        for k, fr in enumerate(range(f0 - phase, f1 + period, period // 2)):
            _key_rot(arm, fr, math.radians(6 if (k + i) % 2 else -4))


def _fcurves(ob):
    ad = ob.animation_data
    if not ad or not ad.action:
        return []
    act = ad.action
    if hasattr(act, "fcurves"):
        return list(act.fcurves)
    out = []  # Blender 5.x layered actions
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                out.extend(bag.fcurves)
    return out
