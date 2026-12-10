"""Scene helpers: reset, collections, box geometry via bmesh, linked instances, bevels."""
import math
import bpy, bmesh
from mathutils import Matrix, Vector


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy.context.scene


def collection(name, parent=None):
    col = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    parent = parent or bpy.context.scene.collection
    if col.name not in parent.children:
        parent.children.link(col)
    return col


def add_box(bm, xmin, xmax, ymin, ymax, zmin, zmax):
    """Append an axis-aligned box to a bmesh."""
    c = Vector(((xmin + xmax) / 2, (ymin + ymax) / 2, (zmin + zmax) / 2))
    m = Matrix.Translation(c) @ Matrix.Diagonal((xmax - xmin, ymax - ymin, zmax - zmin, 1.0))
    bmesh.ops.create_cube(bm, size=1.0, matrix=m)


def mesh_object(name, bm, col, material=None, smooth=False):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.shade_smooth()
    if material:
        me.materials.append(material)
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    return ob


def bevel(ob, width=0.02, segments=1, angle_deg=30):
    m = ob.modifiers.new("Bevel", "BEVEL")
    m.width = width
    m.segments = segments
    m.limit_method = "ANGLE"
    m.angle_limit = math.radians(angle_deg)
    return m


def instance(src, name, col, location=(0, 0, 0), rot_z=0.0, scale=(1, 1, 1)):
    """Linked duplicate: shares mesh data with src (cheap on memory). Copies bevel modifiers."""
    ob = bpy.data.objects.new(name, src.data)
    ob.location = location
    ob.rotation_euler = (0, 0, rot_z)
    ob.scale = scale
    for m in src.modifiers:
        if m.type == "BEVEL":
            bevel(ob, m.width, m.segments, math.degrees(m.angle_limit))
    col.objects.link(ob)
    return ob
