# NOVEXIS Hydro-Shed biomimetic tray liner

A parametric, research-backed tray liner for a 25–28 t mining tipper. It is designed to shed water and
wet sticky fines with zero energy. Why each feature exists: [DESIGN.md](DESIGN.md).
Independent review that shaped the numbers: [design_review.md](design_review.md).

## Deliverables

| File | What |
|---|---|
| [novexis_hydroshed_liner.blend](novexis_hydroshed_liner.blend) | Blender 5.3 scene: 18 panels, 21 PU seal strips, 104 flush plugs, studio, 5 cameras, illustrative water |
| [renders/](renders/) | `CAM_HERO`, `CAM_TOP`, `CAM_SEAM`, `CAM_FRONT`, `CAM_PROFILE` (Cycles, 1920 px) |
| [drawings/NOVEXIS_liner_drawings.pdf](drawings/NOVEXIS_liner_drawings.pdf) | 4 dimensioned sheets: plan, floor sections, suture seam detail, dome and wall-groove detail |
| [qa_report.md](qa_report.md) | 10/10 design-intent checks, watertightness, masses, seam continuity |

## Key numbers

- Envelope: 5600 L × 2300 W × 800 H mm, R150 coves on every internal edge and corner.
- Working face: 25 mm UHMWPE, bolted onto the existing Tata Steel AR tray (no carrier plate).
- Mass: ~463 kg (UHMWPE 452 kg + PU 10 kg).
- Floor: 20 drainage channels parallel to flow, 10 mm deep, cos² profile, 50 → 70 mm wide toward the
  tailgate. Crowned lands (+2.5 mm) between them carry 964 streamlined domes (W/H = 4).
- Walls: grooves descending 12° toward the tailgate. Headboard: 20 channels aligned with the floor channels.
- Seams: bone-suture jigsaw seams (θ0 = 26.5°, 4 mm engagement per side). The 8 mm thermal gap is filled
  flush with PU. Each downstream row is 1 mm lower, so the payload only steps down.

## Rebuild

Everything is generated from [liner/spec.py](liner/spec.py), the single source of truth. Change a number
there, then run this in Blender's Python console (or through the Blender MCP):

```python
import sys, importlib; sys.path.insert(0, r"C:\Users\arunn\Desktop\linermodel")
import bpy, liner.spec, liner.features, liner.suture, liner.geometry, liner.build, liner.extras, liner.scene, liner.qa
for m in (liner.spec, liner.features, liner.suture, liner.geometry, liner.build, liner.extras, liner.scene, liner.qa): importlib.reload(m)
sc = bpy.data.scenes["Scene"]
liner.build.build_all(sc); liner.extras.build_seals(sc); liner.extras.build_plugs(sc)   # ~50 s
liner.scene.prepare(sc)                                                                   # materials, stage, cameras, water
liner.scene.render_views(sc, liner.spec.PATHS["renders"])                                 # ~50 s on an RTX 4050
liner.qa.write_reports(r"C:\Users\arunn\Desktop\linermodel", mesh=True)
```

Drawings (outside Blender): `python -m liner.drawings`.

## Modules

| Module | Built by | Role |
|---|---|---|
| `spec.py`, `extras.py` | lead | parameters; PU seal strips and conformal flush plugs |
| `features.py` | features agent | displacement field (channels, crowns, domes, grooves) + adaptive sampling |
| `suture.py` | seam agent | bone-suture seam curves, panel and seal outlines |
| `geometry.py`, `build.py` | geometry agent | patch maps, constrained-Delaunay panel mesher, assembly |
| `scene.py` | render agent | materials, studio, cameras, water FX, rendering |
| `qa.py` | QA agent | analytic and mesh validation reports |
| `drawings.py` | drawings agent | engineering sheets |
