"""Material builders. Image textures use box projection on object coordinates (no UV unwrapping needed)."""
import bpy


def _tree(mat):
    try:
        mat.use_nodes = True
    except Exception:
        pass
    return mat.node_tree


def _in(node, ident):
    for s in node.inputs:
        if s.identifier == ident or s.name == ident:
            return s
    raise KeyError(ident)


def _out(node, ident):
    for s in node.outputs:
        if s.identifier == ident or s.name == ident:
            return s
    raise KeyError(ident)


def _mix(nt, blend, fac, a, b, loc):
    m = nt.nodes.new("ShaderNodeMix")
    m.data_type = "RGBA"
    m.blend_type = blend
    m.location = loc
    if isinstance(fac, float):
        _in(m, "Factor_Float").default_value = fac
    else:
        nt.links.new(fac, _in(m, "Factor_Float"))
    for sock, v in (("A_Color", a), ("B_Color", b)):
        if isinstance(v, tuple):
            _in(m, sock).default_value = v
        else:
            nt.links.new(v, _in(m, sock))
    return _out(m, "Result_Color")


def _bsdf(nt):
    return next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")


def pbr_stone(name, maps, tile_m=2.0, tint=(1.0, 1.0, 1.0, 1.0), bump=0.6, rough_mult=1.0,
              variation=0.10, damp_top=None, damp_height=1.5, damp_color=(0.45, 0.5, 0.38, 1.0),
              breakup_scale=0.15, breakup_range=(0.78, 1.08)):
    """Photo-scanned PBR material from a Poly Haven maps dict, with per-object colour variation,
    large-scale tonal breakup (hides tiling) and optional damp/moss darkening below world height damp_top."""
    mat = bpy.data.materials.new(name)
    nt = _tree(mat)
    N, link = nt.nodes, nt.links.new
    bsdf = _bsdf(nt)
    tc = N.new("ShaderNodeTexCoord"); tc.location = (-1400, 0)
    mp = N.new("ShaderNodeMapping"); mp.location = (-1200, 0)
    s = 1.0 / tile_m
    mp.inputs["Scale"].default_value = (s, s, s)
    link(tc.outputs["Object"], mp.inputs["Vector"])

    def img(path, y, noncolor):
        n = N.new("ShaderNodeTexImage"); n.location = (-950, y)
        n.image = bpy.data.images.load(path, check_existing=True)
        if noncolor:
            n.image.colorspace_settings.name = "Non-Color"
        n.projection = "BOX"; n.projection_blend = 0.25
        link(mp.outputs["Vector"], n.inputs["Vector"])
        return n

    diff = img(maps["Diffuse"], 300, False)
    rough = img(maps["Rough"], 0, True)
    disp = img(maps["Displacement"], -300, True)

    # per-object brightness variation
    oi = N.new("ShaderNodeObjectInfo"); oi.location = (-950, 600)
    vmul = N.new("ShaderNodeMath"); vmul.operation = "MULTIPLY_ADD"; vmul.location = (-750, 600)
    link(oi.outputs["Random"], vmul.inputs[0])
    vmul.inputs[1].default_value = 2 * variation
    vmul.inputs[2].default_value = 1.0 - variation
    hsv = N.new("ShaderNodeHueSaturation"); hsv.location = (-600, 400)
    link(diff.outputs["Color"], hsv.inputs["Color"])
    link(vmul.outputs[0], hsv.inputs["Value"])
    col = _mix(nt, "MULTIPLY", 1.0, _out(hsv, "Color"), tint, (-400, 400))

    # large-scale tonal breakup
    nz = N.new("ShaderNodeTexNoise"); nz.location = (-950, 800)
    nz.inputs["Scale"].default_value = breakup_scale
    nz.inputs["Detail"].default_value = 4.0
    link(tc.outputs["Object"], nz.inputs["Vector"])
    ramp = N.new("ShaderNodeMapRange"); ramp.location = (-750, 800)
    ramp.inputs["From Min"].default_value = 0.35
    ramp.inputs["From Max"].default_value = 0.65
    ramp.inputs["To Min"].default_value = breakup_range[0]
    ramp.inputs["To Max"].default_value = breakup_range[1]
    link(nz.outputs["Fac"], ramp.inputs["Value"])
    gray = N.new("ShaderNodeCombineColor"); gray.location = (-550, 800)
    for i in range(3):
        link(ramp.outputs["Result"], gray.inputs[i])
    col = _mix(nt, "MULTIPLY", 1.0, col, _out(gray, "Color"), (-250, 500))

    rm = N.new("ShaderNodeMath"); rm.operation = "MULTIPLY"; rm.use_clamp = True; rm.location = (-600, 0)
    link(rough.outputs["Color"], rm.inputs[0])
    rm.inputs[1].default_value = rough_mult
    r_final = rm.outputs[0]

    if damp_top is not None:
        geo = N.new("ShaderNodeNewGeometry"); geo.location = (-950, -650)
        sep = N.new("ShaderNodeSeparateXYZ"); sep.location = (-750, -650)
        link(geo.outputs["Position"], sep.inputs[0])
        mr = N.new("ShaderNodeMapRange"); mr.location = (-550, -650)
        mr.inputs["From Min"].default_value = damp_top
        mr.inputs["From Max"].default_value = damp_top - damp_height
        link(sep.outputs["Z"], mr.inputs["Value"])
        col = _mix(nt, "MULTIPLY", mr.outputs["Result"], col, damp_color, (-100, 300))
        rmix = N.new("ShaderNodeMix"); rmix.data_type = "FLOAT"; rmix.location = (-300, -200)
        link(mr.outputs["Result"], _in(rmix, "Factor_Float"))
        link(r_final, _in(rmix, "A_Float"))
        _in(rmix, "B_Float").default_value = 0.35
        r_final = _out(rmix, "Result_Float")

    bp = N.new("ShaderNodeBump"); bp.location = (-300, -400)
    bp.inputs["Strength"].default_value = bump
    bp.inputs["Distance"].default_value = 0.03
    link(disp.outputs["Color"], bp.inputs["Height"])

    link(col, bsdf.inputs["Base Color"])
    link(r_final, bsdf.inputs["Roughness"])
    link(bp.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def water(name="Water", color=(0.025, 0.045, 0.035, 1.0), ripple=0.12):
    mat = bpy.data.materials.new(name)
    nt = _tree(mat)
    b = _bsdf(nt)
    b.inputs["Base Color"].default_value = color
    b.inputs["Roughness"].default_value = 0.03
    b.inputs["IOR"].default_value = 1.33
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1.2
    nz.inputs["Detail"].default_value = 6
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = ripple
    nt.links.new(nz.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    return mat


def plain(name, color, roughness=0.8):
    mat = bpy.data.materials.new(name)
    b = _bsdf(_tree(mat))
    b.inputs["Base Color"].default_value = color
    b.inputs["Roughness"].default_value = roughness
    return mat
