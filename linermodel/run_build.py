"""
Lead integration script. Run inside Blender:
    exec(open(r"C:\\Users\\arunn\\Desktop\\linermodel\\run_build.py").read())
Steps are switchable through the STEPS variable defined before exec (default: build only).
"""
import sys, importlib, time

ROOT = r"C:\Users\arunn\Desktop\linermodel"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import bpy
import liner.spec as spec
import liner.features as features
import liner.suture as suture
import liner.geometry as geometry
import liner.build as build

for m in (spec, features, suture, geometry, build):
    importlib.reload(m)

try:
    STEPS
except NameError:
    STEPS = ("build",)

scene = bpy.data.scenes["Scene"]
log = {}
t0 = time.time()

if "build" in STEPS:
    log["build"] = build.build_all(scene=scene, clear=True)

if any(s in STEPS for s in ("materials", "stage", "cameras", "water", "render")):
    import liner.scene as lscene
    importlib.reload(lscene)
    if "materials" in STEPS:
        lscene.make_materials()
    if "stage" in STEPS:
        lscene.setup_render(scene, samples=RENDER_SAMPLES if "RENDER_SAMPLES" in dir() else 128)
        lscene.setup_stage(scene)
    if "cameras" in STEPS:
        lscene.add_cameras(scene)
    if "water" in STEPS:
        lscene.add_water_fx(scene)
    if "render" in STEPS:
        log["render"] = lscene.render_views(
            scene, spec.PATHS["renders"],
            samples=RENDER_SAMPLES if "RENDER_SAMPLES" in dir() else 128,
            res=RENDER_RES if "RENDER_RES" in dir() else (1920, 1080),
            views=RENDER_VIEWS if "RENDER_VIEWS" in dir() else None,
        )

if "qa" in STEPS:
    import liner.qa as qa
    importlib.reload(qa)
    log["qa"] = qa.write_reports(ROOT, mesh=True)

log["seconds"] = round(time.time() - t0, 1)
