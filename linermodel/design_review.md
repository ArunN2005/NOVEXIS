# Design review: Hydro-Shed liner spec (`liner/spec.py`)

**Goal:** shed the most water and wet sticky fines (iron-ore fines + clay) from a 25–28 t tipper tray, while surviving shovel-loading impact and sliding abrasion.

**Verdict:** the architecture is right and needs no structural change:
- channels parallel to flow
- cos² profiles everywhere
- crowned lands
- streamlined domes on the lands
- R150 coves
- UHMWPE working face
- descending wall grooves
- headboard channels feeding the floor channel heads

**One physically wrong number, though:** the 2 mm seam gap ignores UHMWPE's thermal expansion. There are also two cheap changes that remove the remaining catch points and about 0.4 t of dead weight.

## Ranked parameter changes

1. **`SEAM_GAP: 2.0 -> 8.0`, with `SUT_HEAD_R: 18 -> 24`, `SUT_AMPLITUDE: 30 -> 40`, `SUT_FILLET_R: 8 -> 12` (keep `SUT_NECK_HALF = 12`).**
   - **Why the gap is wrong:** UHMWPE expands about 1.2–2.0×10⁻⁴ /°C, 10–17× more than steel. A 1.4 m panel therefore moves 7–14 mm over a 40–50 K swing (Indian summer tray vs. install temperature). Suppliers specify 5–10 mm gaps and panels under 1.5 m long, or the edges bulge in summer. A bulged edge is a proud lip that catches fines, exactly what the liner must avoid.
   - **What fills the gap:** a flush, compliant PU sealant bead. That is the true analogue of the soft collagen layer in a real bone suture.
   - **Why the tab sizes must change with it:** the interlock only survives the ±4 mm offset if head radius − neck half-width > gap.
     - With the current 18/12 tabs, the male head (28 mm across) passes straight through the female neck (32 mm). The interlock is lost.
     - With 24/12, the male head is 40 mm across and the female neck 32 mm: 4 mm of engagement per side.
     - The fillet becomes 12 mm nominal, so the smallest radius after offsetting is 8 mm, still machinable.
     - The amplitude becomes 40 mm so the neck isn't crushed between the seam line and the head.
   - The spec's own panel lengths (1300–1400 mm < 1.5 m) are already correct.
   - Sources: [plastic-pellet.com](https://plastic-pellet.com/blog/uhmw-mining-liners-guide/), [patsnap UHMWPE chute liner](https://eureka.patsnap.com/materials/uhmwpe-chute-liner), [diode.sa](https://diode.sa/uhmwpe-chute-hopper-liners/), [menafn dump-bed liners](https://menafn.com/1112012391/Beyond-Technology-Highlights-How-UHMWPE-Serves-As-The-Superior-Material-For-Dump-Truck-Bed-Liners).

2. **`T_FACE: 20 -> 25` and `T_BACK_FLOOR: 6 -> 0`.**
   - **Drop the steel carrier:** bolt the UHMWPE straight onto the existing AR tray floor. That floor *is* the Tata Steel Abrazo/Valast-450-class plate, so the "Tata Steel base" story still holds.
     - The separate 6 mm carrier adds about 0.51 t (10.9 m² × 6 mm × 7850 kg/m³) and does nothing for shedding.
     - With it, the liner weighs about 0.94 t, more than double the 0.4 t/cycle carry-back the deck says it removes.
     - With these changes, total liner mass falls to about 0.54 t (22.8 m² × 25 mm × 940 kg/m³).
   - **Thicken the face:** 25 mm leaves at least 15 mm of UHMWPE under the 10 mm channels (at least 11 mm after the seam steps in item 3). That gives margin for shovel-dropped lumps, matching heavy-duty mining liners.
   - Note: spec comment 6 and the INTERFACES slot-1 material then only apply if someone re-enables the carrier.

3. **Add `SEAM_STEP = 1.0` (new).** At every transverse seam (roll→R1, R1→R2, R2→R3, R3→R4), lower the downstream panel's working surface by 1 mm.
   - This is a constant extra displacement, −SEAM_STEP × row index, on floor and side panels of that row. The back faces stay on the tray. The headboard stays flush with the roll.
   - **Why:** sheet-thickness and fitting tolerances are about ±1 mm. Any upstream-facing proud edge nucleates carry-back. A shingle drop guarantees sliding material only ever steps *down*, which is standard practice for chute liners.
   - It is buildable: just a per-panel offset in the displacement function.

4. **`DOME_PITCH: 100 -> 80`, `DOME_STAGGER: 50 -> 40`. Where a fastener plug sits, it *replaces* that dome.**
   - Dome footprint rises from about 9.4 % to about 11.8 % of the floor (about 29 % of land area).
   - **Why:** Sun et al. (2012) measured clay adhesion falling 9→18 % as unit area ratio rose 6.5→14 %. Caterpillar's WO2009051635A1 puts the benefit at 15–30 % coverage of the contact surface.
   - The 20 mm gap at pitch 80 no longer fits a 24 mm plug, hence the replacement rule.
   - Sources: [Sun 2012](https://www.sciencedirect.com/science/article/abs/pii/S0257897212001478), [WO2009051635A1](https://patents.google.com/patent/WO2009051635A1/en).

5. **No change to `CH_W_FRONT`/`CH_W_REAR`, but fix the claim.**
   - A taper of 50→70 mm over 5.45 m is only about 0.1° of draft per wall. That is too small to un-wedge anything, and too large-scale for a cactus-style capillary (Laplace) gradient to matter.
   - Release comes from the cos² cross-section (24–32° walls) and the fact that channels run with the flow.
   - Keep the taper: it costs nothing and never creates an upward-facing shoulder. Don't restart it per panel, because that would put a step at every seam.

## Physically wrong or risky items in the spec (no parameter change)

- **Design-intent comment 5 ("cut the real contact area"):** under a full 25 t payload, fines fill every recess. What the domes and crowns actually do is break the interfacial water film and let air in when the payload separates (Ren et al. 2001). Reword it.
- **Design-intent comment 2 (plug "releases instead of wedging" because of divergence):** overstated, see item 5.
- **Fasteners:** use countersunk bolts at 300–400 mm, already matched by `FAST_LAND_EVERY = 3` and `FAST_PITCH_Y = 400`.
  - One fixed row at each panel's *front* edge.
  - Every other hole oversized or slotted along y (bolt + 3–5 mm), so panels grow toward the tailgate.
  - Fix all panels at the same x-datum so the suture tabs never bind sideways.
- **Suture tabs sit on channel centres,** so the sealed seam runs through the wettest zone (channel bottoms). That's acceptable with a flush PU bead. Moving tabs onto the lands would clash with the straight crossings needed at s = 0 and ±1000. Keep it, but specify the sealant.
- **Domes and land crowns are the sliding high points** and will wear first against hematite fines. Treat them as sacrificial and use them as wear indicators. 25 mm of face gives the life margin.
- **Thermal movement across the width:** a floor half-panel moves 6–10 mm in x. The 8 mm gaps at s = 0 and ±1000 cover that. With 2 mm gaps they would not.
