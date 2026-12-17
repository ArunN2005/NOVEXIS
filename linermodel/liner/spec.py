"""
NOVEXIS "Hydro-Shed" biomimetic tray liner -- SINGLE SOURCE OF TRUTH.

Every module reads its numbers from here. Do not hard-code dimensions elsewhere.
All lengths in millimetres, angles in degrees unless the name ends in _RAD.
The Blender build converts mm -> m by multiplying by MM.

FRAME (body frame, working surface of the liner)
  x : across the body, left (-) to right (+), x = 0 on the centreline
  y : along the body, y = 0 at the headboard working face, y = L at the tailgate edge.
      Payload flows toward +y when the body tips.
  z : up. z = 0 is the floor DATUM (nominal working surface of the floor before features).

"Working surface" = the face the payload touches.
"Inward normal" n_in points from the liner INTO the payload.
Displacement D > 0 raises the surface toward the payload; D < 0 is a groove/channel.

DESIGN INTENT (why each feature exists)
  1. Drainage channels run PARALLEL to flow (never across it) so fines cannot be trapped
     (cross-flow / herringbone patterns are what hardfacing uses to *hold* soil).
  2. Channels widen toward the tailgate (50 -> 70 mm): cactus-inspired width gradient. Release
     itself comes from the cos^2 section (24-32 deg walls) and flow alignment; the taper only
     guarantees no upward-facing shoulder anywhere along a channel.
  3. cos^2 profiles everywhere: no sharp internal corners for fines to pack into.
  4. Lands between channels are CROWNED so water sheds sideways into the channels.
  5. Streamlined dung-beetle domes on the lands break the interfacial water film and let air in
     when the payload separates (964 domes covering ~24 % of land area between seams, ~21 % of all
     inner land, width/height = 4).
  6. UHMWPE working face (low surface energy, low friction), 25 mm, bolted straight onto the
     existing Tata Steel AR tray plate (no extra steel carrier: saves ~0.5 t).
  7. R150 coves on every internal edge/corner: carry-back starts where walls meet.
  8. Side-wall grooves descend toward the tailgate; headboard channels feed the floor channel heads.
  9. Modular panels (< 1.5 m) joined by bone-suture (jigsaw) seams with an 8 mm thermal-expansion
     gap filled flush with compliant PU sealant (the "collagen layer" of the suture).
     Each downstream row sits SEAM_STEP lower, so payload only ever steps DOWN across a seam.
 10. Fasteners only on land crowns, under flush plugs (each plug replaces one dome). Front row of
     each panel fixed, others slotted along y so panels grow toward the tailgate.
     Channels run out open at the tailgate.
"""
import math

MM = 0.001  # mm -> Blender metres

# ---------------------------------------------------------------- envelope
# 25-28 t Indian mining tipper body, interior working surface.
L = 5600.0           # headboard face (y=0) to tailgate edge (y=L)
W = 2300.0           # between side-wall working faces
H = 800.0            # liner coverage height above floor datum (side walls and headboard)
R = 150.0            # cove radius on EVERY internal edge and corner
X_FLAT = W / 2 - R   # 1000.0  half-width of the flat floor

# Arc-length parameter s of the U-shaped cross-section (main patch), s = 0 on the centreline,
# s > 0 toward +x. |s| <= X_FLAT floor, X_FLAT..S_WALL0 cove, S_WALL0..S_MAX vertical wall.
S_COVE0 = X_FLAT
S_WALL0 = X_FLAT + math.pi * R / 2       # 1235.619...
S_MAX = S_WALL0 + (H - R)                # 1885.619...
Y_FLOOR0 = R                             # 150.0  end of the front cove; main patch starts here

# ---------------------------------------------------------------- layers / materials
T_FACE = 25.0          # UHMWPE working layer, datum surface to its back face (review: 20 -> 25)
T_BACK_FLOOR = 0.0     # review: 6 -> 0. Liner bolts onto the existing Tata Steel AR tray floor
T_BACK_SIDE = 0.0      # side panels: UHMWPE only (bolted to existing AR tray wall)
T_BACK_FRONT = 0.0     # front cove + headboard: UHMWPE only
RHO_UHMWPE = 940.0     # kg/m^3
RHO_STEEL = 7850.0     # kg/m^3

MAT_FACE = "M_UHMWPE"
MAT_BACK = "M_AR_STEEL"
MAT_PLUG = "M_PLUG"
MAT_WATER = "M_WATER"
MAT_SEAL = "M_SEAL"     # compliant PU sealant in every seam gap
RHO_PU = 1150.0         # kg/m^3

# ---------------------------------------------------------------- floor drainage channels
CH_PITCH = 100.0
CH_N = 20
CH_CENTERS = [-950.0 + CH_PITCH * i for i in range(CH_N)]   # -950 ... 950 (land crown on x = 0)
CH_W_FRONT = 50.0      # channel width at y = Y_FLOOR0
CH_W_REAR = 70.0       # channel width at y = L   (linear in y in between)
CH_DEPTH = 10.0
FLOOR_FADE_IN = 200.0  # floor features ramp from 0 at y=Y_FLOOR0 to full at y=Y_FLOOR0+FLOOR_FADE_IN
#   ramp(t) = sin^2(pi/2 * clamp(t,0,1))   (C1 smooth)
#   channel:  D = -CH_DEPTH * ramp * cos^2(pi*(s-c)/w(y))   for |s-c| < w(y)/2

# ---------------------------------------------------------------- land crowns
CROWN_H = 2.5
#   on the 19 INNER lands (between adjacent channels): D = CROWN_H * ramp * cos^2(pi*(s-lc)/wl(y))
#   lc = land centre, wl(y) = CH_PITCH - w(y). Outer strips beyond the outermost channel edges: D = 0.

# ---------------------------------------------------------------- streamlined domes on inner lands
DOME_H = 5.0           # added on top of the crowned land
DOME_W = 20.0          # full lateral width  (width/height = 4)
DOME_L_NOSE = 20.0     # upstream half-length  (toward -y, blunt nose)
DOME_L_TAIL = 40.0     # downstream half-length (toward +y, streamlined tail)
DOME_PITCH = 80.0      # along y on each land (review: 100 -> 80; QA: 24 % of land between seams)
DOME_STAGGER = 40.0    # lands with odd index (counted from the left) are offset by this
DOME_Y_START = Y_FLOOR0 + 250.0   # first dome centre on even lands
DOME_Y_END = L - 60.0             # no dome centre beyond this
DOME_SEAM_CLEAR = 90.0            # skip a dome whose centre is within this of any Y_SEAMS line
DOME_SKIP_LANDS = (9,)            # centre land: the 8 mm longitudinal seam at s=0 runs along it
RES_DOME_REFINE = 2               # extra sample refinement around domes (mesh error ~0.17 mm)
#   D_add = DOME_H * (1 - r2)^2  for r2 < 1,
#   r2 = ((s-lc)/(DOME_W/2))^2 + ((y-yc)/Ly)^2,  Ly = DOME_L_NOSE if y < yc else DOME_L_TAIL

# ---------------------------------------------------------------- side-wall inclined grooves
WG_ANGLE = 12.0        # degrees below horizontal, descending toward the tailgate (+y)
WG_PITCH = 120.0       # measured perpendicular to the grooves
WG_W = 40.0
WG_DEPTH = 6.0
WG_Z_FADE = (200.0, 300.0, 700.0, 780.0)   # 0 below z0, ramp to full by z1, full to z2, ramp to 0 by z3
WG_Y_FADE = (Y_FLOOR0, 300.0)              # ramp in from the front
#   wall height z = R + (|s| - S_WALL0);  zeta = z*cos(a) + y*sin(a);  centres zeta_k = k*WG_PITCH
#   D = -WG_DEPTH * fade * cos^2(pi*(zeta - zeta_k)/WG_W) within |zeta-zeta_k| < WG_W/2

# ---------------------------------------------------------------- headboard vertical channels
HB_CH_CENTERS = CH_CENTERS   # aligned with floor channels so water drops into the channel heads
HB_CH_W = 50.0
HB_CH_DEPTH = 8.0
HB_Z_FADE = (R, 300.0, 700.0, 780.0)

# ---------------------------------------------------------------- seams
SEAM_GAP = 8.0                       # total gap (UHMWPE thermal growth 7-14 mm per 1.4 m panel over 40-50 K);
                                     # each panel edge sits SEAM_GAP/2 off the seam line; gap filled flush with PU sealant
SEAM_STEP = 1.0                      # each downstream ROW's working surface is this much lower than the row before it.
                                     # row index r = 1..4 (floor+side rows from the headboard): extra D = -SEAM_STEP*r.
                                     # Front cove + headboard: r = 0. Applied in build.py, NOT in features.py.
SEAL_RECESS = 0.5                    # longitudinal seam sealant sits this far below the adjacent panels
Y_SEAMS = [1500.0, 2900.0, 4300.0]   # transverse bone-suture (jigsaw) seams, floor AND side panels
S_SEAMS = [-X_FLAT, 0.0, X_FLAT]     # longitudinal straight seams (floor centre land crown, floor/side)
# Front straight seam: floor/side panels start at y = Y_FLOOR0 + SEAM_GAP/2; the front cove ("roll")
# panel ends at y = Y_FLOOR0 - SEAM_GAP/2. Headboard starts at z = R + SEAM_GAP/2 and
# |x| <= X_FLAT - SEAM_GAP/2; roll ends at phi_max = acos((SEAM_GAP/2)/R).

# Suture tab layout along s (same pattern for every transverse seam, continuous across s = 0, +-X_FLAT):
SUT_PITCH = 100.0      # tab centres c_k = SUT_OFFSET + SUT_PITCH*k, k integer
SUT_OFFSET = 50.0      # -> tabs centred on channel centres; straight crossings at s = 0, +-100, ... +-1000
#   direction: tab head points +y (downstream) if k is even, -y (upstream) if k is odd
SUT_AMPLITUDE = 45.0   # head-centre offset from the seam line (review 30->40; suture agent ->45 for theta0 in 15-30 deg)
SUT_HEAD_R = 26.0      # head radius (head wider than neck -> undercut -> interlock)
                       #   after the 8 mm gap: male head 2*(26-4)=44 mm > female neck 2*(14+4)=36 mm
SUT_NECK_HALF = 14.0   # neck half-width (male throat after gap = 2*(14-4) = 20 mm of UHMWPE)
SUT_FILLET_R = 12.0    # min centreline radius (review: 8 -> 12; >= 8 mm after the +-4 mm offset)
SUT_EDGE_MARGIN = 60.0 # no tab whose centre is within this of |s| = S_MAX

# ---------------------------------------------------------------- fasteners (visual: flush plugs)
FAST_PLUG_D = 24.0
FAST_PLUG_T = 2.0
FAST_LAND_EVERY = 3     # floor: every 3rd inner land; each plug REPLACES the dome at that spot
FAST_PITCH_Y = 400.0    # approximate along-y spacing on a fastened land (snap to dome sites)
FAST_SEAM_CLEAR = 70.0  # plug centre to any Y_SEAMS line
FAST_END_CLEAR = 40.0   # plug centre to y = Y_FLOOR0 and y = L
FAST_S_CLEAR = 15.0     # plug centre to s = 0 and |s| = X_FLAT
FAST_HEAD_Z = (400.0, 650.0)  # headboard plug rows

# ---------------------------------------------------------------- mesh resolution
RES_FLOOR_ROW = 4.0      # y step on the floor
RES_CH_SAMPLES = 13      # samples across one channel width
RES_LAND_SAMPLES = 11    # samples across one land width
RES_WALL = 4.0           # wall grooves (s and y)
RES_COVE_S = 8.0         # along s on coves (smooth, curved)
RES_COVE_Y = 20.0        # along y on coves
RES_ROLL_S = 10.0
RES_ROLL_PHI_DEG = 3.0
RES_HEAD = 4.0
RES_EDGE = 2.0           # max boundary polyline segment
RES_BACK = 40.0          # coarse interior spacing for hidden back surfaces (curved regions may use less)

# ---------------------------------------------------------------- panel layout
# name -> (patch, params). Patches: "main" (s, y), "roll" (s, phi), "head" (x, z). See INTERFACES.md.
ROWS_Y = [Y_FLOOR0] + Y_SEAMS + [L]       # row boundaries along y for floor and side panels

PATHS = {
    "root": r"C:\Users\arunn\Desktop\linermodel",
    "renders": r"C:\Users\arunn\Desktop\linermodel\renders",
    "blend": r"C:\Users\arunn\Desktop\linermodel\novexis_hydroshed_liner.blend",
}
