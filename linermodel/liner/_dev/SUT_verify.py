"""SUT dev: verification + plots for liner/suture.py.  Run: python liner/_dev/SUT_verify.py"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import numpy as np  # noqa: E402
import liner.spec as spec  # noqa: E402
import liner.suture as su  # noqa: E402

OUT = os.path.join(ROOT, "liner", "_dev")
h = spec.SEAM_GAP / 2
SM = spec.S_MAX
ok_all = True


def check(name, cond, detail=""):
    global ok_all
    ok_all &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + ("  " + detail if detail else ""))


t0 = time.time()
m = su.interlock_metrics()
print("metrics in %.2f s" % (time.time() - t0))
for k in ("neck_style", "theta0_deg", "flank_lean_deg", "flank_len", "theta0_straight_neck_deg",
          "n_tabs_full_seam", "n_tabs_floor", "min_radius_centerline", "min_radius_up", "min_radius_down",
          "gap_measured_polyline", "tab_envelope_half", "straight_clearance_at_clip_lines",
          "engagement_per_side", "tortuosity", "sealant_volume_per_seam_l"):
    print("   %-34s %s" % (k, m[k]))

# (1) up/down edges of every seam: no intersection, min distance = gap +- 0.01
for ys in spec.Y_SEAMS:
    up = su.seam_edge(ys, -SM, SM, "up")
    dn = su.seam_edge(ys, -SM, SM, "down")
    cl = su.seam_centerline(ys, -SM, SM)
    d = su.polyline_min_distance(up, dn, pad=spec.SEAM_GAP + 2)
    dcu = su.polyline_min_distance(up, cl, pad=spec.SEAM_GAP)
    dcd = su.polyline_min_distance(dn, cl, pad=spec.SEAM_GAP)
    check("seam y=%g up/down gap" % ys, abs(d - spec.SEAM_GAP) <= 0.01 and d > 0,
          "min dist %.5f (centre-up %.5f, centre-down %.5f)" % (d, dcu, dcd))
    for nm, P in (("up", up), ("down", dn), ("centre", cl)):
        sg = np.hypot(*np.diff(P, axis=0).T)
        check("   %s sampling" % nm, sg.max() <= spec.RES_EDGE and sg.min() > 1e-6,
              "seg %.4f..%.4f, %d pts" % (sg.min(), sg.max(), len(P)))
    # straight at every multiple of 100 within +-10 mm
    for P, yy in ((cl, ys), (up, ys - h), (dn, ys + h)):
        for s0 in np.arange(-1800, 1801, 100.0):
            sel = np.abs(P[:, 0] - s0) <= 10
            if not np.all(np.abs(P[sel, 1] - yy) < 1e-9):
                check("straight at s=%g" % s0, False)
check("straight +-10 mm at all multiples of 100", True)

# (3) min radius
rmin = min(m["min_radius_up"], m["min_radius_down"])
check("min offset radius >= SUT_FILLET_R - g/2 (%.1f)" % (spec.SUT_FILLET_R - h),
      rmin >= spec.SUT_FILLET_R - h - 1e-9 and m["min_radius_polyline_up"] >= spec.SUT_FILLET_R - h - 1e-6,
      "analytic %.4f, polyline %.4f/%.4f" % (rmin, m["min_radius_polyline_up"], m["min_radius_polyline_down"]))
check("tab envelope within c+-49", m["tab_envelope_half"] <= 49)

# (2) panel outlines
X = spec.X_FLAT
panels = {
    "FLOOR_R2_L": ((-X, True), (0, True), ("suture", 1500), ("suture", 2900)),
    "SIDE_R3_R": ((X, True), (SM, False), ("suture", 2900), ("suture", 4300)),
    "FLOOR_R1_R": ((0, True), (X, True), ("line", spec.Y_FLOOR0, True), ("suture", 1500)),
    "FLOOR_R4_L": ((-X, True), (0, True), ("suture", 4300), ("line", spec.L, False)),
}
outl = {}
for nm, args in panels.items():
    t0 = time.time()
    P = su.panel_outline_main(*args)
    outl[nm] = P
    simple, info = su.polygon_is_simple(P)
    A = su.polygon_signed_area(P)
    closing = np.hypot(*(P[0] - P[-1]))
    check("%s simple & CCW" % nm, simple and A > 0 and info["max_seg"] <= spec.RES_EDGE and closing > 1e-6,
          "N=%d area=%.0f seg %.3f..%.3f cross=%d touch=%d (%.2fs)" % (
              len(P), A, info["min_seg"], info["max_seg"], info["n_crossings"], info["n_touching"],
              time.time() - t0))

# seal outlines
seals = {"SEAL_T_1500_full": su.seal_outline(1500, -SM, SM),
         "SEAL_T_2900_floorR": su.seal_outline(2900, 0, X),
         "SEAL_L_0_R2": su.seal_outline_longitudinal(0, ("suture", 1500), ("suture", 2900)),
         "SEAL_L_1000_R1": su.seal_outline_longitudinal(X, ("line", spec.Y_FLOOR0, True), ("suture", 1500)),
         "SEAL_L_m1000_R4": su.seal_outline_longitudinal(-X, ("suture", 4300), ("line", spec.L, False))}
for nm, P in seals.items():
    simple, info = su.polygon_is_simple(P)
    A = su.polygon_signed_area(P)
    check("%s simple & CCW" % nm, simple and A > 0 and info["max_seg"] <= spec.RES_EDGE,
          "N=%d area=%.1f" % (len(P), A))

# tiling: all 16 main panels + 3 full transverse seals + 12 longitudinal seals == main patch rectangle
rows = [("line", spec.Y_FLOOR0, True)] + [("suture", y) for y in spec.Y_SEAMS] + [("line", spec.L, False)]
cols = [((-SM, False), (-X, True)), ((-X, True), (0, True)), ((0, True), (X, True)), ((X, True), (SM, False))]
polys = []
for r in range(4):
    for c in cols:
        polys.append(su.panel_outline_main(c[0], c[1], rows[r], rows[r + 1]))
    for sc in (-X, 0.0, X):
        polys.append(su.seal_outline_longitudinal(sc, rows[r], rows[r + 1]))
for ys in spec.Y_SEAMS:
    polys.append(su.seal_outline(ys, -SM, SM))
area = sum(su.polygon_signed_area(P) for P in polys)
dom = 2 * SM * (spec.L - spec.Y_FLOOR0 - h)
check("tiling area panels+seals == domain", abs(area - dom) < 1e-3, "%.4f vs %.4f" % (area, dom))
rng = np.random.default_rng(1)
pts = np.column_stack([rng.uniform(-SM, SM, 400000), rng.uniform(spec.Y_FLOOR0 + h, spec.L, 400000)])
# densify near the seams
pts2 = np.column_stack([rng.uniform(-SM, SM, 400000),
                        rng.choice(spec.Y_SEAMS, 400000) + rng.uniform(-75, 75, 400000)])
pts = np.vstack([pts, pts2])
t0 = time.time()
cnt = np.zeros(len(pts), int)
for P in polys:
    cnt += su.outline_contains(pts, P)
check("every sample point in exactly one polygon", np.all(cnt == 1),
      "counts min %d max %d, %d pts, %.2fs" % (cnt.min(), cnt.max(), len(pts), time.time() - t0))

# outline_distance sanity
P = outl["FLOOR_R2_L"]
dd = su.outline_distance(P[::7] + np.array([0.0, 0.0]), P, 5.0)
check("outline_distance on vertices == 0", np.all(dd < 1e-9))

# side line through a tab must raise
try:
    su.panel_outline_main((-X + 50, False), (0, True), ("suture", 1500), ("suture", 2900))
    check("tab-cutting side line rejected", False)
except ValueError:
    check("tab-cutting side line rejected", True)

print("\nALL PASS" if ok_all else "\nSOME CHECKS FAILED")

# ------------------------------------------------------------------ plots
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Polygon as MPoly, Circle  # noqa: E402

ys = 1500.0
fig, ax = plt.subplots(figsize=(15, 5.2))
S = su.seal_outline(ys, -300, 300)
ax.add_patch(MPoly(S, closed=True, fc="#f3c98b", ec="none", alpha=0.8, label="PU sealant gap"))
cl = su.seam_centerline(ys, -300, 300)
up = su.seam_edge(ys, -300, 300, "up")
dn = su.seam_edge(ys, -300, 300, "down")
ax.plot(cl[:, 0], cl[:, 1], "k-.", lw=0.8, label="centreline")
ax.plot(up[:, 0], up[:, 1], "-", c="#1f5fa8", lw=1.3, label="'up' edge (upstream panel rear)")
ax.plot(dn[:, 0], dn[:, 1], "-", c="#b8361f", lw=1.3, label="'down' edge (downstream panel front)")
for s0 in range(-200, 201, 100):
    ax.axvline(s0, c="0.6", lw=0.6, ls=":")
ax.set_aspect("equal")
ax.set_xlim(-255, 255)
ax.set_ylim(ys - 80, ys + 80)
ax.set_xlabel("s [mm]")
ax.set_ylabel("y [mm]")
ax.set_title("Suture seam y=%g: gap %.1f mm, theta0 = %.1f deg (%s neck), %d tabs/seam; dotted = clip lines"
             % (ys, spec.SEAM_GAP, m["theta0_deg"], m["neck_style"], m["n_tabs_full_seam"]))
ax.legend(loc="upper right", fontsize=8, ncol=2)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "SUT_seam_detail.png"), dpi=130)
plt.close(fig)

# single tab close-up with construction
tg = su.tab_geometry()
c = 50.0
fig, ax = plt.subplots(figsize=(8, 8))
S = su.seal_outline(ys, 0, 100)
ax.add_patch(MPoly(S, closed=True, fc="#f3c98b", ec="none", alpha=0.7))
for side, col in ((None, "k"), ("up", "#1f5fa8"), ("down", "#b8361f")):
    P = su.seam_centerline(ys, 0, 100) if side is None else su.seam_edge(ys, 0, 100, side)
    ax.plot(P[:, 0], P[:, 1], "-" if side else "-.", c=col, lw=1.2 if side else 0.8)
for pr in su.seam_primitives(ys, 0, 100):
    if pr["type"] == "arc":
        ax.add_patch(Circle(pr["centre"], pr["radius"], fill=False, ls=":", lw=0.5, ec="0.5"))
        ax.plot(*pr["centre"], "+", c="0.4")
A, Rh, n = tg["amplitude"], tg["head_r"], tg["neck_half"]
th = tg["theta0"]
hc = np.array([c, ys + A])
ax.plot([hc[0] - 40, hc[0] + 40], [hc[1]] * 2, c="g", lw=0.6)
jp = hc + Rh * np.array([np.cos(np.pi + th), np.sin(np.pi + th)])
ax.plot([hc[0], jp[0]], [hc[1], jp[1]], c="g", lw=0.8)
ax.text(hc[0] - 22, hc[1] - 5, "theta0=%.1f deg" % tg["theta0_deg"], color="g", fontsize=9)
ax.annotate("", xy=(c - n, ys + tg["base_fillet_r"]), xytext=(c + n, ys + tg["base_fillet_r"]),
            arrowprops=dict(arrowstyle="<->", color="m"))
ax.text(c - 9, ys + tg["base_fillet_r"] - 5, "throat 2n=%.0f" % (2 * n), color="m", fontsize=8)
ax.set_aspect("equal")
ax.set_xlim(c - 50, c + 50)
ax.set_ylim(ys - 15, ys + 85)
ax.grid(lw=0.3)
ax.set_title("Tab k=0 (head +y): Rh=%.0f A=%.0f n=%.0f rb=%.0f flank lean %.1f deg x %.1f mm\n"
             "male head %.0f > female throat %.0f (engagement %.0f/side), min offset R %.0f"
             % (Rh, A, n, tg["base_fillet_r"], tg["flank_lean_deg"], tg["flank_len"],
                tg["male_head_width"], tg["female_throat_width"], tg["engagement_per_side"],
                min(m["min_radius_up"], m["min_radius_down"])), fontsize=9)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "SUT_tab_closeup.png"), dpi=130)
plt.close(fig)

# complete floor panel outline + full layout
fig, axs = plt.subplots(1, 2, figsize=(16, 9), gridspec_kw={"width_ratios": [1, 1.6]})
P = outl["FLOOR_R2_L"]
ax = axs[0]
ax.fill(P[:, 0], P[:, 1], fc="#dfe8f3", ec="#1f5fa8", lw=0.8)
ax.plot(P[0, 0], P[0, 1], "ro", ms=4)
ax.set_aspect("equal")
ax.set_title("FLOOR_R2_L outline (%d vertices, CCW, start = red dot)" % len(P), fontsize=10)
ax.set_xlabel("s [mm]")
ax.set_ylabel("y [mm]")
ax = axs[1]
for Q in polys:
    isseal = su.polygon_signed_area(Q) < 0.2e6
    ax.fill(Q[:, 0], Q[:, 1], fc="#f3c98b" if isseal else "#dfe8f3", ec="k" if not isseal else "none", lw=0.3)
ax.set_aspect("equal")
ax.set_title("All 16 main-patch panels + seal strips in (s, y)", fontsize=10)
ax.set_xlabel("s [mm]")
fig.tight_layout()
fig.savefig(os.path.join(OUT, "SUT_floor_panel.png"), dpi=110)
plt.close(fig)
print("plots written to", OUT)
