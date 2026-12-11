"""Rigged CC0 characters (Quaternius, see Pipeline/assets/characters/LICENSES.md) with real walk / idle cycles.

    c = spawn("farmer", col, (x, y, z), facing_deg=90, palette={"LightBlue": (0.9, 0.88, 0.8)})
    play(c, "Idle", 1, 144)                     # loop an animation over frames
    walk_path(c, 1, 144, [(x0, y0, z0), (x1, y1, z1)])   # move + face travel direction + Walk cycle

Model forward = Blender -Y (glTF +Z), so facing_deg is the compass direction the character looks at
(0 = +X, 90 = +Y), same convention as math.atan2.
"""
import math, os
import bpy
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.normpath(os.path.join(HERE, "..", "..", "..", "Pipeline", "assets", "characters"))
HEIGHT = {"farmer": 1.72, "worker": 1.72, "female": 1.6, "cow": 1.45}
HATS = {"farmer": ["Beige", "Red"], "worker": ["Worker_Yellow"]}   # head-mesh materials that form the western hat
_n = {"i": 0}


def _import(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    return [o for o in bpy.data.objects if o not in before]


def _bbox(objs):
    lo, hi = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    deps = bpy.context.evaluated_depsgraph_get()
    for o in objs:
        if o.type != "MESH":
            continue
        ev = o.evaluated_get(deps)
        for c in ev.bound_box:
            w = ev.matrix_world @ Vector(c)
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    return lo, hi


def _strip_hat(objs, kind):
    """Delete the hat faces (by material) from the head mesh; returns the head object."""
    import bmesh
    head = next((o for o in objs if o.type == "MESH" and o.name.lower().endswith("_head")), None)
    if head is None or kind not in HATS:
        return head
    kill = {i for i, m in enumerate(head.data.materials) if m and any(m.name.startswith(h) for h in HATS[kind])}
    bm = bmesh.new()
    bm.from_mesh(head.data)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index in kill], context="FACES")
    bm.to_mesh(head.data)
    bm.free()
    return head


def _add_turban(c, head, color, tag):
    """Pagdi: two flattened spheres on top of the head, parented to the Head bone (moves with the walk)."""
    import bmesh
    from . import materials
    arm = c["arm"]
    bone = next((b.name for b in arm.data.bones if b.name == "Head"), None) if arm else None
    if head is None or bone is None:
        raise RuntimeError(f"[characters] {tag}: no head mesh / Head bone for the turban")
    bpy.context.view_layer.update()
    lo, hi = _bbox([head])
    r = (hi.x - lo.x) / 2 * 1.08
    bm = bmesh.new()
    a = bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=1.0)
    for v in a["verts"]:
        v.co = Vector((v.co.x * r, v.co.y * r * 1.05, v.co.z * r * 0.62))
    b = bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=1.0)
    for v in b["verts"]:
        v.co = Vector((v.co.x * r * 0.55, v.co.y * r * 0.55 + r * 0.25, v.co.z * r * 0.45 + r * 0.42))
    me = bpy.data.meshes.new(f"Turban_{tag}")
    bm.to_mesh(me)
    bm.free()
    me.shade_smooth()
    me.materials.append(materials.plain(f"Turban_{tag}", (*color[:3], 1.0), 0.85))
    tb = bpy.data.objects.new(f"Turban_{tag}", me)
    for col in c["root"].users_collection:
        col.objects.link(tb)
    world = Matrix.Translation(Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, hi.z - r * 0.15)))
    tb.parent = arm
    tb.parent_type = "BONE"
    tb.parent_bone = bone
    bpy.context.view_layer.update()
    tb.matrix_world = world
    return tb


def spawn(kind, col, location=(0, 0, 0), facing_deg=-90.0, palette=None, tag=None, turban=None):
    """Import a character, scale to real height, put feet at `location`, recolour materials by name."""
    _n["i"] += 1
    tag = tag or f"{kind}{_n['i']}"
    objs = _import(os.path.join(ASSETS, f"{kind}.glb"))
    # the glTF importer adds helper meshes (bone display shapes, e.g. "Icosphere" in "glTF_not_exported");
    # they must never render
    helpers = [o for o in objs if any(c.name.startswith("glTF_not_exported") for c in o.users_collection)
               or (o.type == "MESH" and o.name.startswith("Icosphere"))]
    for o in helpers:
        o.hide_render = o.hide_viewport = True
    objs = [o for o in objs if o not in helpers]
    for c in list(bpy.data.collections):
        if c.name.startswith("glTF_not_exported"):
            c.hide_render = True
    for o in objs:
        for c in o.users_collection:
            c.objects.unlink(o)
        col.objects.link(o)
    arm = next((o for o in objs if o.type == "ARMATURE"), None)
    roots = [o for o in objs if o.parent is None]
    root = bpy.data.objects.new(f"Char_{tag}", None)
    col.objects.link(root)
    for o in roots:
        o.parent = root
    bpy.context.view_layer.update()
    lo, hi = _bbox(objs)
    s = HEIGHT.get(kind, 1.7) / max(1e-3, hi.z - lo.z)
    for o in roots:  # feet to the root origin
        o.location.z -= lo.z
    root.scale = (s, s, s)
    root.location = location
    root.rotation_euler = (0, 0, math.radians(facing_deg) + math.pi / 2)
    bpy.context.view_layer.update()
    lo2, hi2 = _bbox(objs)
    h = hi2.z - lo2.z
    print(f"[characters] {tag}: raw height {hi.z - lo.z:.3f} -> scale {s:.4f} -> {h:.2f} m "
          f"(w {hi2.x - lo2.x:.2f} x d {hi2.y - lo2.y:.2f}), feet z {lo2.z:.2f} vs {location[2]:.2f}")
    target = HEIGHT.get(kind, 1.7)
    if abs(h - target) > 0.1 * target or abs(lo2.z - location[2]) > 0.05:
        raise RuntimeError(f"[characters] {tag} size/placement wrong: height {h:.2f} m (want {target}), feet {lo2.z:.2f}")
    if palette:
        done = {}
        for o in objs:
            for slot in getattr(o, "material_slots", []):
                m = slot.material
                if m is None:
                    continue
                keys = [k for k in palette if m.name.startswith(k)]
                key = max(keys, key=len) if keys else None   # "Brown2" must not match "Brown"
                if key is None:
                    continue
                if m.name not in done:
                    m2 = m.copy()
                    m2.name = f"{m.name}_{tag}"
                    b = next((n for n in m2.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
                    if b:
                        for l in list(b.inputs["Base Color"].links):
                            m2.node_tree.links.remove(l)
                        b.inputs["Base Color"].default_value = (*palette[key][:3], 1.0)
                    done[m.name] = m2
                slot.link = "OBJECT"
                slot.material = done[m.name]
    _clear_anim(arm)
    c = {"root": root, "arm": arm, "objs": objs, "kind": kind, "tag": tag}
    if turban:
        head = _strip_hat(objs, kind)
        c["turban"] = _add_turban(c, head, turban, tag)
    kept = [o.name for o in objs if o.type == "MESH"]
    print(f"[characters] {tag}: render meshes {kept}; hidden helpers {[o.name for o in helpers]}"
          + (f"; turban at z {c['turban'].matrix_world.translation.z:.2f}" if turban else ""))
    return c


def _clear_anim(arm):
    if arm is None:
        return
    ad = arm.animation_data or arm.animation_data_create()
    ad.action = None
    for t in list(ad.nla_tracks):
        ad.nla_tracks.remove(t)


def find_action(name):
    """Actions from all imported characters share names like 'CharacterArmature|Walk' (or ...|Walk.001)."""
    cands = [a for a in bpy.data.actions if a.name.split("|")[-1].split(".")[0] == name]
    return cands[0] if cands else None


def _action_for(c, name):
    # each import creates its own copies; prefer one whose bones match this armature
    bones = set(c["arm"].data.bones.keys()) if c["arm"] else set()
    best = None
    for a in bpy.data.actions:
        if a.name.split("|")[-1].split(".")[0] != name:
            continue
        paths = set()
        for fc in _fcurves(a):
            p = fc.data_path
            if p.startswith('pose.bones["'):
                paths.add(p.split('"')[1])
        if paths and paths <= bones:
            return a
        best = best or a
    return best


def play(c, name, f0, f1, speed=1.0, track_name=None):
    arm = c["arm"]
    act = _action_for(c, name)
    if arm is None or act is None:
        print(f"[characters] {c['tag']}: no action {name}")
        return None
    ad = arm.animation_data or arm.animation_data_create()
    tr = ad.nla_tracks.new()
    tr.name = track_name or name
    a0, a1 = act.frame_range
    st = tr.strips.new(name, int(f0), act)
    if hasattr(st, "action_slot") and getattr(act, "slots", None) and len(act.slots):
        try:
            st.action_slot = act.slots[0]
        except Exception:
            pass
    st.scale = 1.0 / speed
    cycle = (a1 - a0) / speed
    st.repeat = max(1.0, (f1 - f0 + 1) / max(1.0, cycle))
    st.extrapolation = "HOLD"
    return st


def walk_path(c, f0, f1, path, speed=1.0, anim="Walk"):
    """Linear walk along path between f0 and f1, turning to face each segment; plays the walk cycle."""
    root = c["root"]
    pts = [Vector(p) for p in path]
    total = sum((b - a).length for a, b in zip(pts, pts[1:])) or 1.0
    acc = 0.0
    for i, p in enumerate(pts):
        if i:
            acc += (p - pts[i - 1]).length
        f = round(f0 + (f1 - f0) * acc / total)
        root.location = p
        root.keyframe_insert("location", frame=f)
        d = pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]
        if d.length > 1e-6:
            root.rotation_euler = (0, 0, math.atan2(d.y, d.x) + math.pi / 2)
            root.keyframe_insert("rotation_euler", frame=f)
    for fc in _fcurves(root.animation_data.action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    # match cycle speed to travel speed (~0.75 m per step pair at 1.0)
    fps = bpy.context.scene.render.fps
    mps = total / max(1, (f1 - f0)) * fps
    play(c, anim, f0, f1, speed=max(0.6, min(1.6, mps / 1.25 * speed)))


def attach(obj, c, bone_hint="Head", offset=(0, 0, 0)):
    """Parent a prop (e.g. a clay pot) to a bone of the character."""
    arm = c["arm"]
    if arm is None:
        return
    bone = next((b.name for b in arm.data.bones if bone_hint.lower() in b.name.lower()), None)
    if bone is None:
        return
    con = obj.constraints.new("CHILD_OF")
    con.target, con.subtarget = arm, bone
    con.inverse_matrix.identity()
    obj.location = offset


def _fcurves(act):
    if act is None:
        return []
    if hasattr(act, "fcurves"):
        return list(act.fcurves)
    out = []
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                out.extend(bag.fcurves)
    return out
