# NOVEXIS liner — simulation test log

All simulation tests run on the Hydro-Shed liner so far, with settings, results (including the ones our design
lost), images and limits. Raw data for every run: `sim/results/<case>.json` (summary) and `.npz` (full time
series). Code: `sim/dem_tilt.py` (simulation), `sim/plot_results.py` + `sim/plot_sweep2.py` (charts).

Run date: 16 Dec 2026. Machine: local CPU (numba, all cores). 42 runs total.

---

## 1. Common simulation setup (all tests)

| Item | Value | Note |
|---|---|---|
| Method | Soft-sphere DEM (discrete element), own code | Same class of method as LIGGGHTS |
| Test piece | 200 × 200 mm floor tile, repeats sideways | Cut from the liner floor, lands 3–5, row 2 |
| Grains | 4 mm spheres (±15 %), 3500 kg/m³ | ≈ 17,500 grains, 25 mm layer. Coarse "damp ore gravel", **not real clay** |
| Grain–grain friction | 0.6 | Typical rough rock |
| Bounce (restitution) | 0.3 | |
| Wetness | Liquid-bridge stickiness force, Bond number 2 / 4 / 6 | Labelled ~15 / ~22 / ~30 % moisture — **labels approximate, not calibrated** |
| Steel surface | Wall friction 0.50, stickiness ×1.0 | From literature, assumed |
| UHMWPE surface | Wall friction 0.30, stickiness ×0.6 | From literature, assumed |
| Loading | Compacted 0.25 s at 8 g (load weight), settle 0.15 s, tailgate closed | |
| Tilt | 30 °/s to 60 °, tailgate open | |
| Timestep | 40 µs | |

---

## 2. Test A — Surface comparison (9 runs)

**Question:** Does the Hydro-Shed release sticky ore earlier than a flat liner and a steel tray?

Angle at which X % of the load has slid off (lower = better):

| Surface | Moisture | 10 % | **50 %** | 90 % | Carry-back left |
|---|---|---|---|---|---|
| Flat steel | ~15 % | 37.1° | **46.1°** | 49.7° | 0.0 % |
| Flat steel | ~22 % | 42.5° | **51.5°** | 55.1° | 0.0 % |
| Flat steel | ~30 % | 46.7° | **56.9°** | 60.0° | 0.02 % |
| Flat UHMWPE | ~15 % | 24.5° | **32.9°** | 36.5° | 0.0 % |
| Flat UHMWPE | ~22 % | 26.9° | **34.7°** | 38.3° | 0.0 % |
| Flat UHMWPE | ~30 % | 28.7° | **36.5°** | 40.1° | 0.0 % |
| Hydro-Shed | ~15 % | 26.3° | **34.7°** | 38.9° | 0.0 % |
| Hydro-Shed | ~22 % | 28.7° | **37.1°** | 41.3° | 0.0 % |
| Hydro-Shed | ~30 % | 31.1° | **39.5°** | 43.1° | 0.01 % |

**Result:**
- UHMWPE (flat or Hydro-Shed) releases **12–20° earlier than steel**. Depends on the assumed friction/stickiness
  values — an input, not a discovery.
- Hydro-Shed releases **2–3° later than flat UHMWPE**. Same material settings, so this is a genuine geometry effect.
- Carry-back ≈ 0 everywhere — the model cannot form a thin stuck film of fines (limit, not a result).

![Release curves](results/release_curves.png)
![Summary bars](results/summary_bars.png)

Side view at ~22 % moisture (steel / flat UHMWPE / Hydro-Shed):

![0 deg](results/frame_m22_00deg.png)
![30 deg](results/frame_m22_30deg.png)
![40 deg](results/frame_m22_40deg.png)
![50 deg](results/frame_m22_50deg.png)

Animation: [tilt_animation_m22.gif](results/tilt_animation_m22.gif)

---

## 3. Test B — Shape variants (21 runs: 15 new + 6 reused from Test A)

**Question:** Which liner feature helps or hurts? All UHMWPE, only the shape changes.

![Shapes tested](results/shape_variants_geometry.png)

50 % release angle (lower = better):

| Shape | ~15 % | ~22 % | ~30 % | vs flat UHMWPE (avg) |
|---|---|---|---|---|
| **Flat UHMWPE** | **32.9°** | **34.7°** | **36.5°** | — (best) |
| Channels only (flat lands) | 33.5° | 35.9° | 37.7° | +1.0° |
| Channels + crowned lands | 33.5° | 35.9° | 37.7° | +1.0° |
| Domes only | 34.1° | 36.5° | 38.3° | +1.6° |
| Hydro-Shed, 5 mm channels | 34.7° | 37.1° | 38.9° | +2.2° |
| Hydro-Shed (full, 10 mm) | 34.7° | 37.1° | 39.5° | +2.4° |
| **Chevron V-grooves (deck image)** | 40.7° | 43.7° | 45.5° | **+8.6° (worst)** |

**Result:**
- **No shape beat a flat UHMWPE sheet** in this model.
- Lengthwise channels cost the least (~1°). Domes cost more (~1.6°). Both together ~2.4°.
- Crowning the lands made no measurable difference (identical to 0.1°, angle is recorded every 0.6°).
- Halving channel depth barely changed anything.
- **The deck's chevron (V-shaped) grooves were by far the worst** (~9° later) — grooves crossing the slide
  direction act as steps the load has to climb over. Do **not** use chevrons.

![Shape comparison](results/shape_variants.png)

---

## 4. Test C — Vibration release (12 runs at 35°, 6 runs at 25°)

**Question:** Does the deck's vibrator (3–5 s, 40–70 Hz) clear material that is stuck?

Setup: stickiest ore (~30 %). Tilt to the angle, hold 0.6 s, then shake the tray perpendicular to the floor for
4 s at **3 g peak** (assumed — real vibrator strength unknown), then hold 0.3 s. "No shaking" = same timing,
no vibration (control).

### C1 — tilted to 35°

| Surface | Frequency | Left on tile before shaking | Left at end |
|---|---|---|---|
| Flat steel | none | 91 % | **67 %** |
| Flat steel | 40 Hz | 91 % | **0.3 %** |
| Flat steel | 55 Hz | 91 % | **0.03 %** |
| Flat steel | 70 Hz | 91 % | **0.06 %** |
| Flat UHMWPE | any (incl. none) | 0 % | 0 % |
| Hydro-Shed | any (incl. none) | 0.01 % | 0.01 % |

At 35° the plastic surfaces had already emptied before shaking began, so this angle only tests steel.

![Vibration at 35 deg](results/vibration_test.png)

### C2 — tilted to 25° (lower dump angle)

| Surface | Frequency | Left before shaking | Left at end |
|---|---|---|---|
| Flat steel | none | 94 % | **79 %** |
| Flat steel | 55 Hz | 94 % | **0.05 %** |
| Flat UHMWPE | none | 45 % | **0 %** |
| Flat UHMWPE | 55 Hz | 45 % | **0 %** |
| Hydro-Shed | none | 83 % | **46 %** |
| Hydro-Shed | 55 Hz | 83 % | **0 %** |

**Result:**
- **Shaking works strongly in this model**: a steel tray that held 67–79 % of the load emptied in 1–3 s
  of shaking. 40, 55 and 70 Hz all worked about equally (40 Hz slightly fastest).
- **At 25° Hydro-Shed held on to 46 % without shaking, while flat UHMWPE fully emptied.** Same pattern as
  Test A, but bigger at low angles: the bumps/grooves resist slow creeping.
- With shaking, **all three surfaces emptied completely**, even at 25°.

![Vibration at 25 deg](results/vibration_test_25deg.png)

---

## 5. Overall conclusions (from the simulation)

1. **UHMWPE face = main benefit** (12–20° earlier release than steel) — depends on assumed material values; well
   supported by published friction data.
2. **The bio-inspired shape did not help in any form tested.** It cost 1–2.5° on fast tips, and held 46 % of the
   load at a slow 25° tip where flat UHMWPE emptied fully.
3. **Chevron grooves (as drawn in the deck) are the worst shape** — 9° worse than flat.
4. **Vibration is very effective** — cleared every surface completely in 1–3 s, including steel.
5. These results **cannot** judge the shape's intended benefit (breaking water-film suction) — see limits.

## 6. Limits — do not over-claim

- No water film, no suction, no air entry. The channels' design purpose is **not modelled**.
- Grains are 4 mm balls; real carry-back is micron-size clay. Grains cannot pack into channels as real fines do.
- No grain rotation; cohesion is a simple constant-force bridge.
- Wall friction/stickiness values are assumed from literature, not measured.
- Vibration strength (3 g) is assumed; motion is idealised (whole tray, perpendicular only).
- Single tile, single random packing per case — differences < ~1° are within noise.
- Moisture labels (15/22/30 %) are approximate mappings, not calibrated.

## 7. Recommended next steps

- **Physical tilt rig:** steel vs flat UHMWPE vs Hydro-Shed vs channels-only tiles, real local clay at 15–30 %
  water, record slide angle + residue weight. Only this can test the water-film/suction idea.
- If the rig agrees with the sim → simplify the liner to **flat UHMWPE (or lengthwise channels only)** and
  let the vibrators handle hang-ups.
- Drop chevron grooves from the deck.
- Update deck wording: DEM/CFD results on the Results slide must match what was actually run.

## 8. Run index

| Test | Files in `sim/results/` |
|---|---|
| A | `{steel_flat,uhmwpe_flat,hydroshed}_{m15,m22,m30}.json/.npz` |
| B | `{channels_only,crowned_channels,domes_only,shallow_hs,chevron}_{m15,m22,m30}.json/.npz` (+ A's flat/Hydro-Shed) |
| C1 | `vib_{steel_flat,uhmwpe_flat,hydroshed}_m30_{0,40,55,70}hz.json/.npz` |
| C2 | `vib_{steel_flat,uhmwpe_flat,hydroshed}_m30_{0,55}hz_25deg.json/.npz` |
| Logs | `sweep2.log`, `sweep3.log` |
