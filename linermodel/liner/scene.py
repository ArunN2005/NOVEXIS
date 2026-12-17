"""
scene.py -- premium presentation renders of the NOVEXIS Hydro-Shed liner (Blender-only).

Every function takes the target ``scene`` explicitly; ``bpy.context.scene`` / the window scene are
never read or changed. All dimensions come from liner/spec.py (mm) and are converted with spec.MM.

Public API
    make_materials()                       -> {name: Material}  M_UHMWPE, M_AR_STEEL, M_PLUG, M_WATER, M_SEAL
    setup_render(scene, samples=128)       Cycles, OptiX GPU + OptiX denoiser, AgX, 1920x1080 PNG
    setup_stage(scene)                     light-grey infinite studio: ground, world, 4 area lights (`Stage`)
    add_cameras(scene)                     CAM_HERO, CAM_TOP, CAM_SEAM, CAM_FRONT, CAM_PROFILE (`Cameras`)
    add_water_fx(scene, ...)               illustrative droplets + channel rivulets (`Liner_WaterFX`)
    render_views(scene, out_dir, ...)      one PNG per camera -> {cam: {"path", "seconds"}}
    prepare(scene, water=True)             convenience: all of the above except render_views
    clear_water_fx(scene)                  remove the water FX objects

Per-camera extras honoured by render_views (custom properties set by add_cameras / setup_stage):
    camera["scene_exposure"]   exposure offset (stops) applied while that camera renders
    camera["scene_bg_value"]   camera-visible backdrop grey (linear) while that camera renders
    camera["scene_hide_colls"] comma list of collections excluded while that camera renders
                               (CAM_PROFILE hides Liner_WaterFX for a clean section)
    light["scene_only_cams"]   comma list: the light renders only for those cameras
"""
import math
import os
import time

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from . import spec

MM = spec.MM

CAMERA_NAMES = ("CAM_HERO", "CAM_TOP", "CAM_SEAM", "CAM_FRONT", "CAM_PROFILE")
STAGE_COLL = "Stage"
CAM_COLL = "Cameras"
WATER_COLL = "Liner_WaterFX"
WORLD_NAME = "Stage_World"
GROUND_MAT = "Stage_Ground"

MAT_SEAL = getattr(spec, "MAT_SEAL", "M_SEAL")


# ============================================================================ small helpers
def _features():
    import importlib
    return importlib.import_module(__package__ + ".features")


def _sock(sockets, key):
    """Socket by identifier first, then by (enabled) name."""
    for s in sockets:
        if s.identifier == key:
            return s
    for s in sockets:
        if s.name == key and getattr(s, "enabled", True):
            return s
    raise KeyError(key)


def _set(node, key, value):
    try:
        _sock(node.inputs, key).default_value = value
        return True
    except (KeyError, TypeError, ValueError):
        return False


def _link(nt, a, a_key, b, b_key):
    nt.links.new(_sock(a.outputs, a_key), _sock(b.inputs, b_key))


def _noise(nt, loc, scale, detail=4.0, rough=0.5, vec=None, vec_key="Position"):
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.location = loc
    try:
        n.noise_dimensions = "3D"
    except (AttributeError, TypeError):
        pass
    _set(n, "Scale", scale)
    _set(n, "Detail", detail)
    _set(n, "Roughness", rough)
    if vec is not None:
        _link(nt, vec, vec_key, n, "Vector")
    return n


def _map_range(nt, loc, src, src_key, fmin, fmax, tmin, tmax, smooth=False):
    m = nt.nodes.new("ShaderNodeMapRange")
    m.location = loc
    if smooth:
        m.interpolation_type = "SMOOTHSTEP"
    _set(m, "From Min", fmin)
    _set(m, "From Max", fmax)
    _set(m, "To Min", tmin)
    _set(m, "To Max", tmax)
    _link(nt, src, src_key, m, "Value")
    return m


def _mix_rgb(nt, loc, fac_src, fac_key, a, b):
    m = nt.nodes.new("ShaderNodeMix")
    m.location = loc
    m.data_type = "RGBA"
    m.blend_type = "MIX"
    _sock(m.inputs, "A_Color").default_value = a
    _sock(m.inputs, "B_Color").default_value = b
    _link(nt, fac_src, fac_key, m, "Factor_Float")
    return m


def _fresh_material(name, viewport_rgba, rough_vp=0.5, metal_vp=0.0):
    """Get-or-create `name`, wipe its node tree, return (mat, nt, principled, output)."""
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
    try:
        if not mat.use_nodes:
            mat.use_nodes = True
    except AttributeError:
        pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (500, 0)
    _link(nt, bsdf, "BSDF", out, "Surface")
    mat.diffuse_color = viewport_rgba
    mat.roughness = rough_vp
    mat.metallic = metal_vp
    for attr, val in (("displacement_method", "BUMP"),):
        try:
            setattr(mat, attr, val)
        except (AttributeError, TypeError):
            try:
                setattr(mat.cycles, attr, val)
            except (AttributeError, TypeError):
                pass
    return mat, nt, bsdf, out


def _micro_bump(nt, geo, bsdf, scale, strength, distance, loc=(-200, -420), detail=5.0, rough=0.55):
    nz = _noise(nt, (loc[0] - 250, loc[1]), scale, detail, rough, geo)
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = loc
    _set(bump, "Strength", strength)
    _set(bump, "Distance", distance)
    _link(nt, nz, "Fac", bump, "Height")
    _link(nt, bump, "Normal", bsdf, "Normal")
    return bump


# ============================================================================ materials
def make_materials(water_tint=(0.80, 0.91, 0.97)):
    """Get-or-create and (re)style the shared materials. Returns {name: Material}.
    water_tint: M_WATER base colour; the faint cyan cast makes the ILLUSTRATIVE water read on the light
    polymer -- pass (1, 1, 1) for strictly clear water."""
    mats = {}

    # ---- M_UHMWPE: light silver-grey engineered polymer, faint cool tint, slight translucency
    mat, nt, b, _ = _fresh_material(spec.MAT_FACE, (0.66, 0.69, 0.72, 1.0), 0.35)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    geo.location = (-900, 0)
    base_a = (0.400, 0.425, 0.455, 1.0)        # ~ sRGB (170, 175, 180)
    base_b = (0.370, 0.388, 0.408, 1.0)        # faint tonal drift (batch / sheet variation)
    nz_tone = _noise(nt, (-650, 300), 1.6, 2.0, 0.5, geo)
    tone = _map_range(nt, (-400, 300), nz_tone, "Fac", 0.35, 0.70, 0.0, 0.55, smooth=True)
    col = _mix_rgb(nt, (-150, 300), tone, "Result", base_a, base_b)
    _link(nt, col, "Result_Color", b, "Base Color")
    nz_r = _noise(nt, (-650, 0), 45.0, 3.0, 0.5, geo)
    rmap = _map_range(nt, (-400, 0), nz_r, "Fac", 0.30, 0.70, 0.31, 0.40)
    _link(nt, rmap, "Result", b, "Roughness")
    _set(b, "Metallic", 0.0)
    _set(b, "IOR", 1.53)
    _set(b, "Specular IOR Level", 0.5)
    _set(b, "Subsurface Weight", 0.12)
    _set(b, "Subsurface Radius", (1.0, 0.85, 0.7))
    _set(b, "Subsurface Scale", 0.002)            # metres
    try:
        b.subsurface_method = "RANDOM_WALK"
    except (AttributeError, TypeError):
        pass
    _micro_bump(nt, geo, b, scale=1100.0, strength=0.045, distance=0.00025)
    mats[spec.MAT_FACE] = mat

    # ---- M_AR_STEEL: dark abrasion-resistant wear plate with faint mill-scale variation
    mat, nt, b, _ = _fresh_material(spec.MAT_BACK, (0.12, 0.12, 0.125, 1.0), 0.5, 0.9)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    geo.location = (-900, 0)
    nz = _noise(nt, (-650, 300), 3.5, 8.0, 0.62, geo)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-400, 300)
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.38, (0.050, 0.055, 0.064, 1.0)      # blue-black mill scale
    el[1].position, el[1].color = 0.66, (0.180, 0.178, 0.176, 1.0)      # bare steel
    mid = el.new(0.52)
    mid.color = (0.085, 0.078, 0.070, 1.0)                               # faint brownish oxide
    _link(nt, nz, "Fac", ramp, "Fac")
    _link(nt, ramp, "Color", b, "Base Color")
    nz_r = _noise(nt, (-650, 0), 28.0, 4.0, 0.55, geo)
    rmap = _map_range(nt, (-400, 0), nz_r, "Fac", 0.30, 0.70, 0.45, 0.55)
    _link(nt, rmap, "Result", b, "Roughness")
    _set(b, "Metallic", 0.88)
    _set(b, "Specular IOR Level", 0.5)
    _micro_bump(nt, geo, b, scale=420.0, strength=0.12, distance=0.0003, detail=6.0)
    mats[spec.MAT_BACK] = mat

    # ---- M_PLUG: dark charcoal polymer (flush fastener plugs)
    mat, nt, b, _ = _fresh_material(spec.MAT_PLUG, (0.035, 0.036, 0.04, 1.0), 0.45)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    geo.location = (-900, 0)
    _set(b, "Base Color", (0.030, 0.031, 0.034, 1.0))
    _set(b, "Roughness", 0.42)
    _set(b, "IOR", 1.5)
    _set(b, "Specular IOR Level", 0.5)
    _micro_bump(nt, geo, b, scale=900.0, strength=0.03, distance=0.0002)
    mats[spec.MAT_PLUG] = mat

    # ---- M_SEAL: dark charcoal/black polyurethane seam sealant, satin
    mat, nt, b, _ = _fresh_material(MAT_SEAL, (0.02, 0.02, 0.022, 1.0), 0.5)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    geo.location = (-900, 0)
    _set(b, "Base Color", (0.016, 0.016, 0.018, 1.0))
    _set(b, "Roughness", 0.5)
    _set(b, "IOR", 1.5)
    _set(b, "Specular IOR Level", 0.45)
    _micro_bump(nt, geo, b, scale=700.0, strength=0.04, distance=0.0002, detail=3.0)
    mats[MAT_SEAL] = mat

    # ---- M_WATER: clear water. Shadow rays see a transparent BSDF so wetted surfaces under the
    #      water stay lit (cheap stand-in for refractive caustics, which are disabled for speed).
    mat, nt, b, out = _fresh_material(spec.MAT_WATER, (0.75, 0.85, 0.95, 0.35), 0.02)
    _set(b, "Base Color", tuple(water_tint[:3]) + (1.0,))
    _set(b, "Roughness", 0.02)
    _set(b, "IOR", 1.333)
    _set(b, "Transmission Weight", 1.0)
    _set(b, "Specular IOR Level", 0.5)
    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.location = (300, 300)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.location = (500, -250)
    _set(tr, "Color", (0.80, 0.84, 0.87, 1.0))     # faint wet shadow
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (720, 0)
    _link(nt, lp, "Is Shadow Ray", mix, "Fac")
    nt.links.new(b.outputs["BSDF"], mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    for l in list(out.inputs["Surface"].links):
        nt.links.remove(l)
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    try:
        mat.surface_render_method = "BLENDED"   # EEVEE only; harmless for Cycles
    except (AttributeError, TypeError):
        pass
    mats[spec.MAT_WATER] = mat
    return mats


# ============================================================================ render settings
def _enable_gpu():
    """Enable OptiX (fallback CUDA) GPU devices in the Cycles preferences. Returns backend or None."""
    try:
        cp = bpy.context.preferences.addons["cycles"].preferences
    except (KeyError, AttributeError):
        return None
    for backend in ("OPTIX", "CUDA"):
        try:
            cp.compute_device_type = backend
        except TypeError:
            continue
        try:
            cp.refresh_devices()
        except AttributeError:
            cp.get_devices()
        gpus = [d for d in cp.devices if d.type == backend]
        if gpus:
            for d in cp.devices:
                d.use = d.type == backend
            return backend
    return None


def setup_render(scene, samples=128, res=(1920, 1080)):
    """Cycles / GPU (OptiX) / OptiX denoiser / AgX / PNG. Returns a short settings dict."""
    r = scene.render
    r.engine = "CYCLES"
    backend = _enable_gpu()
    c = scene.cycles
    c.device = "GPU" if backend else "CPU"
    c.samples = int(samples)
    c.preview_samples = 32
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.01
    c.use_denoising = True
    try:
        c.denoiser = "OPTIX" if backend == "OPTIX" else "OPENIMAGEDENOISE"
    except TypeError:
        pass
    for attr, val in (("denoising_input_passes", "RGB_ALBEDO_NORMAL"), ("denoising_prefilter", "ACCURATE"),
                      ("denoising_use_gpu", True)):
        try:
            setattr(c, attr, val)
        except (AttributeError, TypeError):
            pass
    c.max_bounces = 16
    c.diffuse_bounces = 4
    c.glossy_bounces = 8
    c.transmission_bounces = 12
    c.volume_bounces = 0
    c.transparent_max_bounces = 16
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.sample_clamp_direct = 0.0
    c.sample_clamp_indirect = 8.0
    r.resolution_x, r.resolution_y = int(res[0]), int(res[1])
    r.resolution_percentage = 100
    r.film_transparent = False
    r.use_motion_blur = False
    r.use_border = False
    r.use_persistent_data = True
    im = r.image_settings
    try:
        im.media_type = "IMAGE"
    except (AttributeError, TypeError):
        pass
    im.file_format = "PNG"
    im.color_mode = "RGB"
    im.color_depth = "8"
    im.compression = 15
    scene.display_settings.display_device = "sRGB"
    vs = scene.view_settings
    vs.view_transform = "AgX"
    look_set = None
    for look in ("AgX - Medium High Contrast", "Medium High Contrast", "AgX - Base Contrast", "None"):
        try:
            vs.look = look
            look_set = look
            break
        except TypeError:
            continue
    vs.exposure = 0.0
    vs.gamma = 1.0
    return {"engine": r.engine, "device": c.device, "backend": backend, "denoiser": c.denoiser,
            "view": vs.view_transform, "look": look_set, "samples": c.samples}


# ============================================================================ stage
def _collection(scene, name, parent=None):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
    parent = parent if parent is not None else scene.collection
    if parent.children.get(coll.name) is None:
        parent.children.link(coll)
    return coll


def _remove_object(name):
    """Delete object `name` (and its data if orphaned). Used only for names this module owns."""
    ob = bpy.data.objects.get(name)
    if ob is None:
        return
    data = ob.data
    bpy.data.objects.remove(ob, do_unlink=True)
    if data is None or data.users:
        return
    for typ, store in ((bpy.types.Mesh, bpy.data.meshes), (bpy.types.Light, bpy.data.lights),
                       (bpy.types.Camera, bpy.data.cameras)):
        if isinstance(data, typ):
            store.remove(data)
            break


def _aim(ob, target):
    d = Vector(target) - ob.location
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def _liner_centre():
    return Vector((0.0, 0.5 * spec.L * MM, 0.0))


def ground_z_mm():
    """Stage ground height: 2 mm under the lowest liner point (back of UHMWPE + carrier)."""
    return -(spec.T_FACE + spec.T_BACK_FLOOR) - 2.0


# key / fill / top softbox / rim (back-light from behind the headboard -> highlights on crowns & domes
# for the rear 3/4 hero view). name, location, target, size_x, size_y, watts, colour, only_cams
def _lights():
    Lm = spec.L * MM
    ys = spec.Y_SEAMS[1] * MM
    return (
        ("Stage_Key", (-6.0, 6.6, 5.6), (0.0, 2.7, 0.0), 3.2, 2.2, 900.0, (1.0, 0.975, 0.945), None),
        ("Stage_Fill", (6.0, 4.6, 3.8), (0.0, 2.8, 0.3), 4.0, 3.0, 170.0, (0.95, 0.97, 1.0), None),
        ("Stage_Top", (0.0, 2.8, 6.8), (0.0, 2.8, 0.0), 2.6, 7.0, 170.0, (1.0, 1.0, 1.0), None),
        ("Stage_Rim", (2.4, -4.6, 4.9), (0.0, 1.8, 0.3), 3.2, 1.2, 600.0, (1.0, 1.0, 1.0), None),
        # camera-specific accents (render_views enables them only for the listed cameras):
        # low raking card inside the tub (24 deg) so domes / crowns / seam read in the close-up
        ("Stage_SeamRake", (-1.0, ys - 0.28, 0.42), (0.0, ys, 0.0), 0.7, 0.35, 45.0, (1.0, 0.985, 0.96),
         "CAM_SEAM"),
        # soft card behind the tailgate lighting the floor end face for the orthographic section
        ("Stage_ProfileCard", (-0.6, Lm + 2.2, 0.9), (0.0, Lm, -0.012), 1.6, 0.8, 300.0, (1.0, 1.0, 1.0),
         "CAM_PROFILE"),
    )


def setup_stage(scene, bg_value=0.95, ground_value=0.55):
    """Neutral light-grey infinite studio in collection `Stage`: ground plane (alpha-faded to the
    background far away), grey world (camera sees `bg_value`, lighting is softer), 4 area lights."""
    coll = _collection(scene, STAGE_COLL)
    c = _liner_centre()

    # ---- world
    world = bpy.data.worlds.get(WORLD_NAME) or bpy.data.worlds.new(WORLD_NAME)
    try:
        if not world.use_nodes:
            world.use_nodes = True
    except AttributeError:
        pass
    if world.node_tree is None:
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    wout = nt.nodes.new("ShaderNodeOutputWorld")
    wout.location = (600, 0)
    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.location = (0, 300)
    # lighting / reflection dome: bright soft zenith, darker horizon and floor (gives glossy UHMWPE
    # and the water FX defined edges, like black flags in a product studio)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-800, 0)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-600, 0)
    _link(nt, tc, "Generated", sep, "Vector")
    grad = _map_range(nt, (-400, 0), sep, "Z", -0.05, 0.75, 0.0, 1.0, smooth=True)
    dome = _mix_rgb(nt, (-200, 0), grad, "Result", (0.06, 0.06, 0.065, 1.0), (0.90, 0.91, 0.93, 1.0))
    bg_light = nt.nodes.new("ShaderNodeBackground")
    bg_light.location = (0, 0)
    _link(nt, dome, "Result_Color", bg_light, "Color")
    _set(bg_light, "Strength", 0.16)
    bg_cam = nt.nodes.new("ShaderNodeBackground")
    bg_cam.name = "SCENE_BG_CAM"                     # render_views may override per camera
    bg_cam.location = (0, -200)
    _set(bg_cam, "Color", (bg_value, bg_value, bg_value * 1.01, 1.0))
    _set(bg_cam, "Strength", 1.0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (300, 0)
    _link(nt, lp, "Is Camera Ray", mix, "Fac")
    nt.links.new(bg_light.outputs[0], mix.inputs[1])
    nt.links.new(bg_cam.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], wout.inputs["Surface"])
    world.color = (bg_value, bg_value, bg_value)
    scene.world = world

    # ---- ground material (alpha fades out between r0 and r1 so the floor melts into the backdrop)
    gm = bpy.data.materials.get(GROUND_MAT) or bpy.data.materials.new(GROUND_MAT)
    gm.diffuse_color = (ground_value, ground_value, ground_value, 1.0)
    gnt = gm.node_tree
    gnt.nodes.clear()
    gout = gnt.nodes.new("ShaderNodeOutputMaterial")
    gout.location = (700, 0)
    gb = gnt.nodes.new("ShaderNodeBsdfPrincipled")
    gb.location = (350, 0)
    _set(gb, "Base Color", (ground_value, ground_value, ground_value * 1.01, 1.0))
    _set(gb, "Roughness", 0.62)
    _set(gb, "Specular IOR Level", 0.35)
    geo = gnt.nodes.new("ShaderNodeNewGeometry")
    geo.location = (-500, -200)
    dist = gnt.nodes.new("ShaderNodeVectorMath")
    dist.location = (-250, -200)
    dist.operation = "DISTANCE"
    _link(gnt, geo, "Position", dist, "Vector")
    _sock(dist.inputs, "Vector_001").default_value = (c.x, c.y, 0.0)
    fade = _map_range(gnt, (0, -200), dist, "Value", 4.5, 16.0, 1.0, 0.0, smooth=True)
    _link(gnt, fade, "Result", gb, "Alpha")
    _link(gnt, gb, "BSDF", gout, "Surface")

    # ---- ground plane
    _remove_object("Stage_Ground")
    half = 40.0
    me = bpy.data.meshes.new("Stage_Ground")
    me.from_pydata([(-half, -half, 0), (half, -half, 0), (half, half, 0), (-half, half, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(gm)
    ob = bpy.data.objects.new("Stage_Ground", me)
    ob.location = (c.x, c.y, ground_z_mm() * MM)
    coll.objects.link(ob)

    # ---- lights
    for name, loc, tgt, sx, sy, watts, col, only in _lights():
        _remove_object(name)
        ld = bpy.data.lights.new(name, "AREA")
        ld.shape = "RECTANGLE"
        ld.size = sx
        ld.size_y = sy
        ld.energy = watts
        ld.color = col
        try:
            ld.cycles.max_bounces = 64
        except AttributeError:
            pass
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        _aim(lo, tgt)
        if only:
            lo["scene_only_cams"] = only
        coll.objects.link(lo)
    return coll


# ============================================================================ cameras
def _camera(coll, name, loc, target, lens=None, ortho_scale=None, clip=(0.02, 200.0),
            fstop=None, exposure=0.0, rot=None):
    _remove_object(name)
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = "AUTO"
    cd.sensor_width = 36.0
    cd.clip_start, cd.clip_end = clip
    if ortho_scale is not None:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho_scale
    else:
        cd.type = "PERSP"
        cd.lens = lens
    ob = bpy.data.objects.new(name, cd)
    ob.location = loc
    if rot is not None:
        ob.rotation_euler = rot
    else:
        _aim(ob, target)
    if fstop:
        cd.dof.use_dof = True
        cd.dof.focus_distance = (Vector(target) - Vector(loc)).length
        cd.dof.aperture_fstop = fstop
    ob["scene_exposure"] = float(exposure)
    coll.objects.link(ob)
    return ob


def _orbit(target, dist, az_deg, el_deg):
    """Point at `dist` from target; az measured from +y toward -x (rear-left is positive az)."""
    az, el = math.radians(az_deg), math.radians(el_deg)
    t = Vector(target)
    return (t.x - dist * math.sin(az) * math.cos(el),
            t.y + dist * math.cos(az) * math.cos(el),
            t.z + dist * math.sin(el))


def add_cameras(scene):
    """Create the five presentation cameras in collection `Cameras`; scene.camera = CAM_HERO."""
    coll = _collection(scene, CAM_COLL)
    Lm, Wm, Hm = spec.L * MM, spec.W * MM, spec.H * MM
    cams = {}

    # HERO: rear-left, elevated, looking down the tub toward the headboard; channels run at the viewer.
    t = (0.0, 0.55 * Lm, 0.05)
    cams["CAM_HERO"] = _camera(coll, "CAM_HERO", _orbit(t, 10.4, 22.0, 38.0), t, lens=43.0)

    # TOP: orthographic plan, tailgate to the right (+y = image right, -x = image up).
    margin = 1.10
    ext_y = (spec.L + spec.T_FACE) * MM
    ext_x = (spec.W + 2 * spec.T_FACE) * MM
    scale = max(ext_y * margin, ext_x * margin * 16.0 / 9.0)
    cams["CAM_TOP"] = _camera(coll, "CAM_TOP", (0.0, 0.5 * (spec.L - spec.T_FACE) * MM, Hm + 12.0), None,
                              ortho_scale=scale, clip=(0.1, 40.0), rot=(0.0, 0.0, math.pi / 2))

    # SEAM: low-ish 3/4 close-up of the y = 2900 transverse seam, s in [-250, 250].
    ys = spec.Y_SEAMS[1] * MM
    t = (0.0, ys - 0.015, -0.004)
    cams["CAM_SEAM"] = _camera(coll, "CAM_SEAM", _orbit(t, 0.80, -24.0, 31.0), t, lens=45.0,
                               clip=(0.01, 30.0), fstop=11.0, exposure=-0.45)

    # FRONT: front-left corner -- sphere-corner cove + headboard channels feeding the floor channel heads.
    t = (-0.74, 0.16, 0.24)
    cams["CAM_FRONT"] = _camera(coll, "CAM_FRONT", (0.40, 1.62, 1.00), t, lens=28.0, clip=(0.02, 40.0))

    # PROFILE: orthographic, just behind the tailgate edge looking -y at the floor end face.
    # Frames s in [-300, 300] (ortho width 0.64 m); z in [-40, +20] mm sits on the image mid-line.
    zc = -0.010
    cams["CAM_PROFILE"] = _camera(coll, "CAM_PROFILE", (0.0, Lm + 0.30, zc), (0.0, Lm - 1.0, zc),
                                  ortho_scale=0.64, clip=(0.05, 0.30 + 0.45), exposure=0.0)
    cams["CAM_PROFILE"]["scene_hide_colls"] = WATER_COLL       # clean engineering section
    cams["CAM_PROFILE"]["scene_bg_value"] = 0.20               # mid-grey backdrop: bright section pops
    scene.camera = cams["CAM_HERO"]
    return cams


# ============================================================================ mesh util
def _mesh_from_faces(name, verts, face_groups, smooth_mask=None):
    """verts (N,3) metres; face_groups: list of (k, n) int arrays. Normals made consistent (outward)."""
    sizes, loops = [], []
    for g in face_groups:
        g = np.asarray(g, dtype=np.int64)
        if g.size == 0:
            continue
        sizes.append(np.full(len(g), g.shape[1], dtype=np.int64))
        loops.append(g.ravel())
    sizes = np.concatenate(sizes)
    loops = np.concatenate(loops)
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", np.asarray(verts, dtype=np.float32).ravel())
    me.loops.add(len(loops))
    me.loops.foreach_set("vertex_index", loops.astype(np.int32))
    me.polygons.add(len(sizes))
    starts = np.concatenate([[0], np.cumsum(sizes)[:-1]]).astype(np.int32)
    me.polygons.foreach_set("loop_start", starts)
    me.update(calc_edges=True)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(me)
    bm.free()
    if smooth_mask is not None:
        me.polygons.foreach_set("use_smooth", np.asarray(smooth_mask, dtype=bool))
    me.update()
    return me


def _row_index(y):
    """Floor row r = 1..4 counted from the headboard (rows split at Y_SEAMS)."""
    return 1 + np.searchsorted(np.asarray(spec.Y_SEAMS, dtype=float), np.asarray(y, dtype=float), side="right")


def floor_surface_z(s, y):
    """Built floor working-surface height (mm) at (s, y): floor_disp - SEAM_STEP * row."""
    F = _features()
    return F.floor_disp(s, y) - getattr(spec, "SEAM_STEP", 0.0) * _row_index(y)


# ============================================================================ water FX
def _cap_template(contact_deg, n_rings=12, n_seg=28):
    """Unit spherical cap (radius 1) standing on z = 0 with the given contact angle.
    Returns (local xyz (V,3), dz-from-base (V,), groups, smooth flags per face) for a closed mesh:
    pole + n_rings rings (last ring = contact line) + inner bottom ring + bottom centre."""
    th = math.radians(contact_deg)
    zc = -math.cos(th)
    phis = np.linspace(0.0, th, n_rings + 1)[1:]
    a = np.linspace(0.0, 2 * np.pi, n_seg, endpoint=False)
    pts = [(0.0, 0.0, zc + 1.0)]
    for p in phis:
        for ang in a:
            pts.append((math.sin(p) * math.cos(ang), math.sin(p) * math.sin(ang), zc + math.cos(p)))
    rc = math.sin(th)
    for ang in a:
        pts.append((0.5 * rc * math.cos(ang), 0.5 * rc * math.sin(ang), 0.0))
    pts.append((0.0, 0.0, 0.0))
    pts = np.array(pts)
    pts[n_rings * n_seg - n_seg + 1:n_rings * n_seg + 1, 2] = 0.0   # exact contact ring
    ring = lambda i: 1 + i * n_seg + np.arange(n_seg)                 # noqa: E731
    nxt = lambda r: np.roll(r, -1)                                     # noqa: E731
    tris_top = np.stack([np.zeros(n_seg, int), ring(0), nxt(ring(0))], 1)
    quads = [np.stack([ring(i), ring(i + 1), nxt(ring(i + 1)), nxt(ring(i))], 1) for i in range(n_rings - 1)]
    inner = 1 + n_rings * n_seg + np.arange(n_seg)
    centre = len(pts) - 1
    rim = ring(n_rings - 1)
    quads_bot = np.stack([rim, inner, nxt(inner), nxt(rim)], 1)
    tris_bot = np.stack([np.full(n_seg, centre), nxt(inner), inner], 1)
    tris = np.concatenate([tris_top, tris_bot])
    quads = np.concatenate(quads + [quads_bot])
    smooth = np.concatenate([np.ones(len(tris_top), bool), np.zeros(len(tris_bot), bool),
                             np.ones(len(quads) - n_seg, bool), np.zeros(n_seg, bool)])
    return pts, tris, quads, smooth


def _pick_droplets(n, seed, r_range, y_range, s_range):
    F = _features()
    rng = np.random.default_rng(seed)
    c0, p, nch = float(spec.CH_CENTERS[0]), float(spec.CH_PITCH), int(spec.CH_N)
    M = max(60 * n, 4000)
    j = rng.integers(0, nch - 1, M)
    y = rng.uniform(y_range[0], y_range[1], M)
    rmin, rmax = r_range
    R = rmin + (rmax - rmin) * rng.random(M) ** 1.15
    w = F.channel_width(y)
    wl = p - w
    lc = c0 + (j + 0.5) * p
    band = np.maximum(0.5 * wl - R - 1.5, 0.0)
    s = lc + rng.uniform(-1.0, 1.0, M) * band
    ok = band > 0
    if s_range is not None:
        ok &= (s - R > s_range[0]) & (s + R < s_range[1])
    # seams: stay clear of the jigsaw tab zone (+ gap + sealant)
    seam_clear = spec.SUT_AMPLITUDE + spec.SUT_HEAD_R + 0.5 * spec.SEAM_GAP + 3.0
    dseam = np.min(np.abs(y[:, None] - np.asarray(spec.Y_SEAMS)[None, :]), axis=1)
    ok &= dseam > seam_clear + R
    ok &= y + R < spec.L - 4.0
    # fastener plugs
    try:
        fp = np.asarray(F.fastener_positions()["main"], dtype=float).reshape(-1, 2)
    except Exception:  # noqa: BLE001 -- plugs are optional for the FX
        fp = np.zeros((0, 2))
    if len(fp):
        d = np.hypot(s[:, None] - fp[None, :, 0], y[:, None] - fp[None, :, 1]).min(axis=1)
        ok &= d > 0.5 * spec.FAST_PLUG_D + R + 1.5
    idx = np.nonzero(ok)[0]
    # footprint test on the true surface: whole disc (radius R + 0.8) on a land crown, no dome, no channel
    ang = np.linspace(0, 2 * np.pi, 16, endpoint=False)
    rr = (R[idx] + 0.8)[:, None]
    ss = np.concatenate([s[idx, None], s[idx, None] + rr * np.cos(ang), s[idx, None] + 0.5 * rr * np.cos(ang)], 1)
    yy = np.concatenate([y[idx, None], y[idx, None] + rr * np.sin(ang), y[idx, None] + 0.5 * rr * np.sin(ang)], 1)
    D = F.floor_disp(ss, yy)
    Dd = F.dome_add(ss, yy)
    good = (D.min(axis=1) > 0.10) & (Dd.max(axis=1) <= 0.0) & (D.max(axis=1) <= spec.CROWN_H + 1e-6)
    idx = idx[good]
    # greedy non-overlap
    acc = []
    for i in idx:
        if acc:
            a = np.asarray(acc)
            if np.any(np.hypot(s[a] - s[i], y[a] - y[i]) < R[a] + R[i] + 1.5):
                continue
        acc.append(i)
        if len(acc) >= n:
            break
    a = np.asarray(acc, dtype=int)
    return s[a], y[a], R[a]


def _build_droplets(name, s, y, R, contact_deg, coll, mat):
    tpl, tris, quads, smooth = _cap_template(contact_deg)
    nv = len(tpl)
    n = len(s)
    flat = np.clip(1.0 - 0.04 * (R - 2.0), 0.82, 1.0)          # mild gravity flattening of the big drops
    X = s[:, None] + R[:, None] * tpl[None, :, 0]
    Y = y[:, None] + R[:, None] * tpl[None, :, 1]
    dz = R[:, None] * flat[:, None] * tpl[None, :, 2]
    Zs = floor_surface_z(X, Y) - 0.03                            # drape onto the true crowned surface
    V = np.stack([X, Y, Zs + dz], axis=-1).reshape(-1, 3) * MM
    off = (np.arange(n) * nv)[:, None, None]
    T = (tris[None] + off).reshape(-1, 3)
    Q = (quads[None] + off).reshape(-1, 4)
    sm = np.concatenate([np.tile(smooth[:len(tris)], n), np.tile(smooth[len(tris):], n)])
    me = _mesh_from_faces(name, V, [T, Q], sm)
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def _smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _build_rivulets(name, y0, y1, depth, coll, mat, seed, s_range=None, step_y=4.0, n_s=11):
    """Thin water film in every floor channel bottom for y in [y0, y1] (mm). Surface `depth` above the
    channel bottom, i.e. water where D < -CH_DEPTH + depth; bottom follows the channel's cos^2 section."""
    F = _features()
    rng = np.random.default_rng(seed + 1)
    step = getattr(spec, "SEAM_STEP", 0.0)
    seams = np.asarray(spec.Y_SEAMS, dtype=float)
    zone = spec.SUT_AMPLITUDE + spec.SUT_HEAD_R + 0.5 * spec.SEAM_GAP + 5.0
    verts, tris, quads, smooth_t, smooth_q = [], [], [], [], []
    nv = 0
    u = np.linspace(-1.0, 1.0, n_s)
    for c in spec.CH_CENTERS:
        if s_range is not None and not (s_range[0] < c < s_range[1]):
            continue
        ys0 = y0 + rng.uniform(0.0, 180.0)
        ys = np.unique(np.concatenate([np.arange(ys0, y1, step_y), [y1]]))
        h = depth * (0.15 + 0.85 * _smoothstep((ys - ys0) / 400.0))
        # step: lower (downstream) row inside the jigsaw zone; smooth level across it
        r_low = _row_index(ys + zone)
        r_smooth = 1.0 + np.sum(_smoothstep((ys[:, None] - (seams[None, :] - zone)) / (2 * zone)), axis=1)
        lvl = -spec.CH_DEPTH - step * r_smooth + h
        h_eff = np.clip(h + step * (r_low - r_smooth), 0.05, spec.CH_DEPTH - 0.5)
        w = F.channel_width(ys)
        hw = (w / np.pi) * np.arccos(np.sqrt(1.0 - h_eff / spec.CH_DEPTH))
        S = c + hw[:, None] * u[None, :]
        Y = np.broadcast_to(ys[:, None], S.shape)
        env = 1.0 - u[None, :] ** 2
        men = 0.12 * h[:, None] * env                       # slight convex free surface
        ph = rng.uniform(0.0, 2 * np.pi, 3)                  # gentle flow ripples (catch the light)
        rip = 0.035 * h[:, None] * env * (np.sin(2 * np.pi * ys[:, None] / 47.0 + ph[0] + 0.9 * u[None, :])
                                          + 0.6 * np.sin(2 * np.pi * ys[:, None] / 23.0 + ph[1] - 1.4 * u[None, :])
                                          + 0.4 * np.sin(2 * np.pi * ys[:, None] / 131.0 + ph[2]))
        Zt = lvl[:, None] + men + rip
        Zb = F.floor_disp(S, Y) - step * r_low[:, None] - 0.10
        ny = len(ys)
        top = np.stack([S, Y, Zt], -1).reshape(-1, 3)
        bot = np.stack([S, Y, Zb], -1).reshape(-1, 3)
        verts += [top, bot]
        it = nv + np.arange(ny * n_s).reshape(ny, n_s)
        ib = it + ny * n_s
        nv += 2 * ny * n_s
        qt = np.stack([it[:-1, :-1], it[:-1, 1:], it[1:, 1:], it[1:, :-1]], -1).reshape(-1, 4)
        qb = np.stack([ib[:-1, :-1], ib[1:, :-1], ib[1:, 1:], ib[:-1, 1:]], -1).reshape(-1, 4)
        ql = np.stack([ib[:-1, 0], it[:-1, 0], it[1:, 0], ib[1:, 0]], -1)
        qr = np.stack([ib[:-1, -1], ib[1:, -1], it[1:, -1], it[:-1, -1]], -1)
        # end caps as quad strips (top row k..k+1 with bottom row)
        qs = np.stack([it[0, :-1], ib[0, :-1], ib[0, 1:], it[0, 1:]], -1)
        qe = np.stack([it[-1, :-1], it[-1, 1:], ib[-1, 1:], ib[-1, :-1]], -1)
        quads += [qt, qb, ql, qr, qs, qe]
        smooth_q += [np.ones(len(qt), bool), np.ones(len(qb), bool), np.zeros(len(ql), bool),
                     np.zeros(len(qr), bool), np.zeros(len(qs), bool), np.zeros(len(qe), bool)]
    if not verts:
        return None
    V = np.concatenate(verts) * MM
    Q = np.concatenate(quads)
    me = _mesh_from_faces(name, V, [Q], np.concatenate(smooth_q))
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def clear_water_fx(scene=None):
    coll = bpy.data.collections.get(WATER_COLL)
    if coll is None:
        return 0
    n = 0
    for ob in list(coll.objects):
        me = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
        n += 1
    return n


def add_water_fx(scene, n_drops=420, seed=20261215, r_range=(2.0, 6.0), contact_deg=100.0,
                 drop_y_range=None, rivulet_len=1800.0, rivulet_depth=3.0, s_range=None):
    """ILLUSTRATIVE water in top-level collection `Liner_WaterFX`:
    (a) `n_drops` beaded droplets (spherical caps, contact angle `contact_deg`, radii r_range mm,
        seeded) on floor land crowns in the rear half, never in channels / on domes / plugs / seams,
        draped onto the true built surface z = floor_disp(s, y) - SEAM_STEP*row  (floor: x = s);
    (b) rivulets in every channel bottom for y in [L - rivulet_len, L], surface `rivulet_depth` mm
        above the channel bottom (water where D < -CH_DEPTH + depth), cos^2 cross-section.
    s_range=(s0, s1) restricts both (testing). Returns stats dict."""
    if bpy.data.materials.get(spec.MAT_WATER) is None:
        make_materials()
    water = bpy.data.materials.get(spec.MAT_WATER)
    coll = _collection(scene, WATER_COLL)
    clear_water_fx(scene)
    if drop_y_range is None:
        drop_y_range = (0.5 * spec.L, spec.L - 10.0)
    t0 = time.perf_counter()
    s, y, R = _pick_droplets(n_drops, seed, r_range, drop_y_range, s_range)
    stats = {"droplets": int(len(s))}
    if len(s):
        ob = _build_droplets("WFX_Droplets", s, y, R, contact_deg, coll, water)
        stats["droplet_verts"] = len(ob.data.vertices)
        stats["droplet_r_mm"] = (round(float(R.min()), 2), round(float(R.max()), 2))
    ob = _build_rivulets("WFX_Rivulets", spec.L - rivulet_len, spec.L, rivulet_depth, coll, water, seed,
                         s_range=s_range)
    if ob is not None:
        stats["rivulet_verts"] = len(ob.data.vertices)
    stats["seconds"] = round(time.perf_counter() - t0, 2)
    return stats


# ============================================================================ rendering
def _layer_colls(scene, name):
    """All LayerCollections (every view layer of `scene`) wrapping collection `name`."""
    found = []

    def walk(lc):
        if lc.collection.name == name:
            found.append(lc)
        for ch in lc.children:
            walk(ch)
    for vl in scene.view_layers:
        if vl.layer_collection is None:      # fresh scene: layer tree not synced yet
            vl.update()
        if vl.layer_collection is not None:
            walk(vl.layer_collection)
    return found


def render_views(scene, out_dir, samples=128, res=(1920, 1080), views=None):
    """Render each camera to out_dir/<CAM>.png. Restores camera, filepath, resolution, samples,
    exposure and light visibility afterwards. Returns {cam: {"path", "seconds"} | {"error"}}."""
    os.makedirs(out_dir, exist_ok=True)
    views = list(views) if views else list(CAMERA_NAMES)
    r = scene.render
    vs = scene.view_settings
    saved = (scene.camera, r.filepath, r.resolution_x, r.resolution_y, r.resolution_percentage,
             scene.cycles.samples if r.engine == "CYCLES" else None, vs.exposure)
    tagged = [ob for ob in scene.objects if ob.type == "LIGHT" and "scene_only_cams" in ob.keys()]
    tagged_state = {ob.name: ob.hide_render for ob in tagged}
    hide_names = set()
    for name in views:
        cam = scene.objects.get(name)
        if cam is not None and "scene_hide_colls" in cam.keys():
            hide_names |= {c.strip() for c in str(cam["scene_hide_colls"]).split(",") if c.strip()}
    lcs = {n: _layer_colls(scene, n) for n in hide_names}
    lc_state = {n: [lc.exclude for lc in v] for n, v in lcs.items()}
    bg_node = None
    if scene.world is not None and scene.world.node_tree is not None:
        bg_node = scene.world.node_tree.nodes.get("SCENE_BG_CAM")
    bg_saved = tuple(_sock(bg_node.inputs, "Color").default_value) if bg_node else None
    out = {}
    try:
        if r.engine == "CYCLES":
            scene.cycles.samples = int(samples)
        r.resolution_x, r.resolution_y = int(res[0]), int(res[1])
        r.resolution_percentage = 100
        for name in views:
            cam = scene.objects.get(name)
            if cam is None or cam.type != "CAMERA":
                out[name] = {"error": "camera not in scene"}
                continue
            scene.camera = cam
            vs.exposure = saved[6] + float(cam.get("scene_exposure", 0.0))
            if bg_node is not None:
                v = cam.get("scene_bg_value")
                _sock(bg_node.inputs, "Color").default_value = \
                    (float(v), float(v), float(v) * 1.01, 1.0) if v is not None else bg_saved
            for ob in tagged:
                allowed = [c.strip() for c in str(ob["scene_only_cams"]).split(",")]
                ob.hide_render = name not in allowed
            hide_here = {c.strip() for c in str(cam.get("scene_hide_colls", "")).split(",") if c.strip()}
            for n, v in lcs.items():
                for lc, orig in zip(v, lc_state[n]):
                    want = True if n in hide_here else orig
                    if lc.exclude != want:
                        lc.exclude = want
            path = os.path.join(out_dir, name + ".png")
            r.filepath = path
            t0 = time.perf_counter()
            bpy.ops.render.render(write_still=True, scene=scene.name)
            out[name] = {"path": path, "seconds": round(time.perf_counter() - t0, 2)}
    finally:
        scene.camera = saved[0]
        r.filepath = saved[1]
        r.resolution_x, r.resolution_y, r.resolution_percentage = saved[2], saved[3], saved[4]
        if saved[5] is not None:
            scene.cycles.samples = saved[5]
        vs.exposure = saved[6]
        for ob in tagged:
            ob.hide_render = tagged_state[ob.name]
        for n, v in lcs.items():
            for lc, orig in zip(v, lc_state[n]):
                if lc.exclude != orig:
                    lc.exclude = orig
        if bg_node is not None:
            _sock(bg_node.inputs, "Color").default_value = bg_saved
    return out


def prepare(scene, samples=128, water=True):
    """Convenience: materials, render settings, stage, cameras (+ water FX). Returns stats."""
    out = {"materials": sorted(make_materials().keys()), "render": setup_render(scene, samples)}
    setup_stage(scene)
    out["cameras"] = sorted(add_cameras(scene).keys())
    if water:
        out["water"] = add_water_fx(scene)
    return out
