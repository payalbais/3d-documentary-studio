"""Render configuration: Cycles on GPU when present (Kaggle T4 = OptiX), CPU fallback."""
import bpy

QUALITY = {
    #           samples  noise-threshold  motion-blur
    "preview": (32, 0.05, False),
    "final":   (128, 0.015, True),
}


def enable_gpu(prefer=("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL")):
    """Enable the best GPU backend. Must run AFTER any read_factory_settings (that resets prefs)."""
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
    except KeyError:
        return None
    for dev in prefer:
        try:
            prefs.compute_device_type = dev
        except TypeError:
            continue
        try:
            prefs.get_devices()
        except Exception:
            pass
        gpus = [d for d in prefs.devices if d.type == dev]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == dev
            print(f"[render] GPU backend {dev}: {[d.name for d in gpus]}")
            return dev
    print("[render] no GPU found -> CPU")
    return None


def _try_set(obj, attr, candidates):
    for c in candidates:
        try:
            setattr(obj, attr, c)
            return c
        except (TypeError, ValueError):
            continue
    return getattr(obj, attr, None)


def setup(quality="preview", res=(1080, 1920), fps=30, frame_range=(1, 750), step=1,
          samples=None, out_path="//render/frame_", gpu=True, exposure=0.0):
    scene = bpy.context.scene
    try:
        scene.render.engine = "CYCLES"
    except TypeError as e:
        raise RuntimeError(f"Cycles not available: {e}")
    dev = enable_gpu() if gpu else None
    cy = scene.cycles
    cy.device = "GPU" if dev else "CPU"
    s, thr, mblur = QUALITY[quality]
    cy.samples = samples or s
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = thr
    cy.use_denoising = True
    # OpenImageDenoise everywhere: Kaggle's driver lacks nvoptix.bin, so the OptiX denoiser fails there.
    _try_set(cy, "denoiser", ["OPENIMAGEDENOISE"])
    if hasattr(cy, "denoising_use_gpu"):
        cy.denoising_use_gpu = bool(dev)
    cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces = 6, 3, 3
    cy.transmission_bounces, cy.transparent_max_bounces = 4, 8
    cy.caustics_reflective = cy.caustics_refractive = False
    cy.sample_clamp_indirect = 10.0

    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = res[0], res[1], 100
    r.fps = fps
    r.use_persistent_data = True
    r.use_motion_blur = mblur
    r.motion_blur_shutter = 0.4
    scene.frame_start, scene.frame_end, scene.frame_step = frame_range[0], frame_range[1], step
    r.filepath = out_path
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.compression = 15

    vs = scene.view_settings
    vt = _try_set(vs, "view_transform", ["AgX", "Filmic"])
    look = _try_set(vs, "look", ["AgX - Medium High Contrast", "Medium High Contrast", "Filmic - Medium High Contrast", "None"])
    vs.exposure = exposure
    print(f"[render] {quality} {res[0]}x{res[1]} spp={cy.samples} device={cy.device} view={vt} look={look} frames={frame_range} step={step}")
    return dev
