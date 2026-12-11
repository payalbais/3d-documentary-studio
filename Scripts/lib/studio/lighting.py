"""World + sun setups."""
import math
import bpy
from mathutils import Vector


def _set_enum(obj, prop, preferred):
    items = [i.identifier for i in obj.bl_rna.properties[prop].enum_items]
    for p in preferred:
        if p in items:
            setattr(obj, prop, p)
            return p
    return getattr(obj, prop)


def sun_direction(elevation_deg, azimuth_deg):
    """Direction the light travels. azimuth = compass direction the sun shines FROM
    (0 = +Y/north, 90 = +X/east, 180 = south)."""
    el, az = math.radians(elevation_deg), math.radians(azimuth_deg)
    frm = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    return -frm


def sky_and_sun(elevation_deg=40, azimuth_deg=200, sun_strength=4.0, sky_strength=0.3,
                sun_color=(1.0, 0.93, 0.84), sun_angle_deg=0.8):
    """Physically based sky (no download) for ambient light + a sun lamp for crisp, controllable shadows."""
    scene = bpy.context.scene
    world = bpy.data.worlds.new("Sky")
    scene.world = world
    try:
        world.use_nodes = True
    except Exception:
        pass
    nt = world.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    sky = nt.nodes.new("ShaderNodeTexSky")
    used = _set_enum(sky, "sky_type", ["MULTIPLE_SCATTERING", "SINGLE_SCATTERING", "NISHITA", "HOSEK_WILKIE"])
    if hasattr(sky, "sun_disc"):
        sky.sun_disc = False
    if hasattr(sky, "sun_elevation"):
        sky.sun_elevation = math.radians(elevation_deg)
    if hasattr(sky, "sun_rotation"):
        sky.sun_rotation = math.radians((90 - azimuth_deg) % 360)
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = sky_strength

    sd = bpy.data.lights.new("Sun", "SUN")
    sd.energy = sun_strength
    sd.color = sun_color
    sd.angle = math.radians(sun_angle_deg)
    sun = bpy.data.objects.new("Sun", sd)
    sun.rotation_euler = sun_direction(elevation_deg, azimuth_deg).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(sun)
    print(f"[lighting] sky={used} sun el={elevation_deg} az={azimuth_deg}")
    return world, sun


def hdri(hdri_path, strength=1.0, rotation_deg=0.0):
    """Alternative world: a Poly Haven HDRI (see polyhaven.hdri)."""
    scene = bpy.context.scene
    world = bpy.data.worlds.new("HDRI")
    scene.world = world
    nt = world.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(hdri_path, check_existing=True)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value[2] = math.radians(rotation_deg)
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = strength
    return world


def sky_backdrop(hdri_path, strength=1.0, rotation_deg=0.0):
    """Show a cloudy HDRI to the CAMERA only; lighting stays on the physical sky + sun lamp."""
    world = bpy.context.scene.world
    nt = world.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    out = next(n for n in nt.nodes if n.type == "OUTPUT_WORLD")
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(hdri_path, check_existing=True)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value[2] = math.radians(rotation_deg)
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
    bg2 = nt.nodes.new("ShaderNodeBackground")
    nt.links.new(env.outputs["Color"], bg2.inputs["Color"])
    bg2.inputs["Strength"].default_value = strength
    lp = nt.nodes.new("ShaderNodeLightPath")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(bg.outputs[0], mix.inputs[1])
    nt.links.new(bg2.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    print(f"[lighting] sky backdrop {hdri_path}")
