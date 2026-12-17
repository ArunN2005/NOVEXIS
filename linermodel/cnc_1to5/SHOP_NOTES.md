# NOVEXIS Hydro-Shed liner: floor panel FLOOR_R2_L at 1:5, CNC router job

## Files (all in millimetres, already at 1:5, sharing one origin)

| File | Use |
|---|---|
| `FLOOR_R2_L_1to5_surface.stl` | 3D surface block (204.0 × 312.5 mm, Z 0 → 10.48). Use for 3D roughing and finishing. |
| `FLOOR_R2_L_1to5_outline.dxf` | Closed outline incl. jigsaw (bone-suture) edges, layer `OUTLINE`, R12 DXF. Use for the 2D profile cut. |
| `FLOOR_R2_L_1to5_preview.png` | What it should look like (red = profile cut). |

**Origin:** X0 Y0 = lower-left corner of the STL block; Z0 = underside of the part.
The outline sits 3 mm inside the block on every side. Finished part: about 198 × 307 mm (max), 10.5 mm thick.

## Material

- **UHMWPE (PE-1000)** sheet, **12 mm thick**, at least **210 × 320 mm** (an offcut is fine).
- HDPE (PE-300) works the same for a display piece.

## Suggested process (3-axis router)

| Step | Operation | Tool | Notes |
|---|---|---|---|
| 1 | Face the top down to Z = 10.5 | Ø6–12 mm flat, 1–2 flute O-flute (plastics) | Stock 12 mm, Z0 at the sheet underside |
| 2 | 3D roughing, leave 0.3 mm | Ø6 mm flat | Surface depth only ~3.5 mm (Z 7.0 → 10.5) |
| 3 | 3D finishing, parallel passes along **Y** (with the channels) | Ø3 mm ball-end, step-over 0.15 mm | Channels are 2 mm deep, 10–14 mm wide |
| 4 | Rest finishing on the domes | Ø1–1.5 mm ball-end, step-over 0.08 mm | Domes are 4 mm wide × 1 mm high (optional: skipping saves ~30–40 % time) |
| 5 | Profile cut along the DXF, outside the line, through 10.5 mm | Ø2–3 mm flat (inside corners are R1.6) | Leave 3–4 holding tabs, or an onion skin |

**UHMWPE tips:**
- Use sharp cutters made for plastics.
- Run a **low RPM with a high feed** so the cutter makes chips and doesn't melt the plastic. Clear the chips well.
- **Hold-down:** screws in the 3 mm margin outside the outline, or a vacuum table. Double-sided tape barely sticks to UHMWPE.
- **Deburr:** remove edge fuzz with a sharp blade.

**Estimated machine time:** about 3–5 h with domes, about 2–3 h without.

## What is and isn't in the model

- **Included:** the 10 drainage channels (cos² profile, widening toward +Y), arched strips, streamlined domes,
  and both jigsaw seam edges, all at true 1:5 geometry.
- **Not included:**
  - The 1 mm per-row step, which is a constant offset on a single panel.
  - The bolt holes and plugs, which sit at the dome gaps on every 3rd strip. Drill Ø4.8 mm (= Ø24 real) there if wanted.

Regenerate or make another panel: `python -I scripts/export_1to5.py FLOOR_R3_L --res 0.5`
