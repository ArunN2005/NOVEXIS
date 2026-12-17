# NOVEXIS Hydro-Shed Liner — design rationale

A bolt-in tray liner for a 25–28 t mining tipper, designed to shed water and wet sticky fines
(iron-ore fines + clay) with zero energy, before the prediction-gated vibrators are ever needed.
All numbers live in [liner/spec.py](liner/spec.py); this file explains *why*.

## 1. What makes wet fines stick (the physics the liner fights)

- **Water film.** At high moisture or pressure a continuous water film forms between material and
  liner. Adhesion = capillary suction + surface tension + vacuum in sealed pockets + molecular forces
  (water-film theory, Akiyama & Yokoi 1972; Ren et al. 2001).
- **Worst moisture.** Adhesion peaks when moisture sits between the plastic and liquid limits and rises
  with clay content (Ren et al. 2001).
- **Pressure and time.** Loading impact and haul-road vibration compact the bottom layer and raise
  adhesion.
- **Levers.** Break the film, cut real contact area, let air in, lower the surface energy.

## 2. Features and the evidence behind each

| Feature | Spec | Why | Evidence |
|---|---|---|---|
| Drainage channels **parallel to flow** | 20 × pitch 100, depth 10 | Fines can't be trapped by features that run with the flow; cross-flow/herringbone ridges *hold* soil | Hardfacing practice (AWS, Hobart, Lincoln): beads across flow trap fines, beads along flow act as runners |
| Channels **widen toward tailgate** | 50 → 70 mm | Cactus-inspired width gradient; guarantees no upward-facing shoulder anywhere along a channel. (The taper is only ~0.1° per wall, so release itself comes from the cos² walls and flow alignment, not from the taper.) | Cactus spine gradient grooves (Ju et al., Nat. Commun. 2012) |
| **cos² profiles** | max wall slope ≈ 24–32° | No sharp inside corners for fines to pack into | Soil-bionics design practice (rounded units) |
| **Crowned lands** | +2.5 mm | Water sheds sideways into channels | Road-crown drainage principle |
| **Streamlined domes** on lands | 20 W × 5 H, 20/40 nose/tail, pitch 80, 964 domes covering ~24 % of land area between seams (~21 % of all inner land) | Break the interfacial water film and let air in when the payload separates | Dung-beetle convex domes (Ren et al.); Sun et al. 2012 (adhesion −9→−18 % as unit area 6.5→14 %); Caterpillar WO2009051635A1 (15–30 % area, D/H 3–4) |
| **UHMWPE working face** | 25 mm, ≥ 11 mm under every channel | Low surface energy and friction; raising contact angle 76°→97° cut clay adhesion 9–18 % | Sun et al. 2012; UHMWPE + texture outperforms steel + texture (Xu et al. 2024 review) |
| **No extra steel carrier** | bolts onto the existing Tata Steel AR tray plate | A separate 6 mm carrier would add ~0.5 t and does nothing for shedding | Design review (mass budget vs 0.4 t carry-back) |
| **R150 coves** everywhere | floor-wall, floor-headboard, corners | Carry-back starts where walls meet | Caterpillar carry-back patents |
| **Wall grooves** descend 12° to tailgate | pitch 120, depth 6 | Drain down-and-back; nearly parallel to slide direction so they don't trap | Same flow-alignment rule |
| **Headboard channels** aligned with floor channels | width 50, depth 8 | Water drops straight into the floor channel heads | — |
| **Bone-suture seams** | jigsaw tabs (head R26, neck 28 wide, reach 45, interlock angle θ0 = 26.5°, 4 mm engagement/side), 8 mm gap filled flush with PU sealant | Interlocking panels share load and can't lift; the 8 mm gap absorbs UHMWPE thermal growth (7–14 mm per 1.4 m panel over 40–50 K); the PU bead plays the suture's collagen layer | Malik, Mirkhalaf & Barthelat 2017; Li, Ortiz & Boyce; UHMWPE liner supplier gap guidance |
| **Shingled rows** | each downstream row 1 mm lower | Payload only ever steps *down* across a seam, so fitting tolerances never create a proud upstream-facing edge | Chute-liner practice |
| **Fasteners on land crowns only** | Ø24 flush plugs, each replacing one dome; front row fixed, rest slotted along y | Nothing protrudes into channels; panels grow toward the tailgate | — |
| **Open channel run-out** at tailgate | no lip | Water and fines leave freely | — |

## 3. What was deliberately left out

- **Micro water-repellent textures.** They fail by Cassie–Wenzel transition at ~0.08–1.6 kPa and wear
  through in a few abrasion cycles; tray contact pressure is hundreds of kPa. The UHMWPE face does the
  job durably instead.
- **Herringbone grooves.** These trap fines (see hardfacing evidence above).
- **Electro-osmosis.** It works (12–24 V DC, 30–90 % adhesion cut), but it needs insulated electrodes and
  the anode corrodes. It's kept as a future option, not in this passive liner.

## 4. Honest limits

- The liner's benefit is per-material and per-moisture. Validate on the Stage-3 rig with real ore at
  moisture levels stated relative to its plastic/liquid limits.
- Mass matters. A steel overlay liner can outweigh the carry-back it removes. See `qa_report.md` for
  this design's mass.
