"""FEAT sanity plots for liner/features.py. Run from anywhere: python liner/_dev/FEAT_plots.py"""
import math
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import TwoSlopeNorm  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import liner.spec as spec  # noqa: E402
import liner.features as F  # noqa: E402

OUT = os.path.join(ROOT, "liner", "_dev")
INK = "#333333"
MUTED = "#8a8a8a"
LINE = "#2f6db5"
plt.rcParams.update({"axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": MUTED,
                     "ytick.color": MUTED, "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.6,
                     "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
CMAP = "RdBu_r"  # diverging: blue = groove (D<0), white = datum, red = raised (D>0)

fp = F.fastener_positions()
domes = F.dome_centers()

# ------------------------------------------------------------ 1. cross-sections
fig, axes = plt.subplots(3, 1, figsize=(11, 7.5), sharex=True)
s = np.linspace(-300, 300, 6001)
for ax, y in zip(axes, (400.0, 2900.0, 5500.0)):
    D = F.floor_disp(s, y)
    ax.plot(s, D, color=LINE, lw=1.6)
    ax.axhline(0, color=MUTED, lw=0.8)
    pts = F.sample_points_main(-300, 300, y - 2.1, y + 2.1)
    pts = pts[np.abs(pts[:, 1] - pts[np.argmin(np.abs(pts[:, 1] - y)), 1]) < 1e-9]
    ax.plot(pts[:, 0], F.floor_disp(pts[:, 0], pts[:, 1]), "o", ms=2.2, color=INK, alpha=0.7,
            label=f"mesh samples on row y={pts[0, 1]:.0f}")
    w = float(F.channel_width(y))
    ax.set_title(f"y = {y:.0f} mm   (channel w = {w:.1f}, land wl = {100 - w:.1f})", loc="left", color=INK)
    ax.set_ylabel("D [mm]")
    ax.set_ylim(-11, 8.5)
    ax.legend(loc="upper right", frameon=False, fontsize=8)
axes[-1].set_xlabel("s [mm]  (vertical scale exaggerated)")
fig.suptitle("Floor cross-sections: cos² channels, crowned lands, domes (dome centres at y=400 on even lands)",
             x=0.01, ha="left", color=INK)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "FEAT_sections.png"), dpi=130)
plt.close(fig)

# ------------------------------------------------------------ 2. top-view heatmap around seam 2900
ss, yy = np.meshgrid(np.linspace(-300, 300, 1201), np.linspace(2700, 3100, 801))
D = F.floor_disp(ss, yy)
fig, ax = plt.subplots(figsize=(9, 6.5))
im = ax.imshow(D, origin="lower", extent=(-300, 300, 2700, 3100), cmap=CMAP,
               norm=TwoSlopeNorm(vmin=-10, vcenter=0, vmax=7.5), aspect="equal", interpolation="bilinear")
ax.axhline(2900, color=INK, lw=1, ls="--")
ax.text(-295, 2905, "seam y=2900", color=INK, fontsize=8)
for yv in (2900 - spec.DOME_SEAM_CLEAR, 2900 + spec.DOME_SEAM_CLEAR):
    ax.axhline(yv, color=MUTED, lw=0.7, ls=":")
m = fp["main"]
sel = (np.abs(m[:, 0]) <= 300) & (m[:, 1] > 2700) & (m[:, 1] < 3100)
for sv, yv in m[sel]:
    ax.add_patch(plt.Circle((sv, yv), spec.FAST_PLUG_D / 2, fill=False, ec="#111111", lw=1.2))
ax.plot([], [], "o", mfc="none", mec="#111111", label=f"fastener plug (D{spec.FAST_PLUG_D:.0f}, replaces a dome)")
ax.plot([], [], ":", color=MUTED, label=f"dome seam clearance ±{spec.DOME_SEAM_CLEAR:.0f}")
ax.legend(loc="upper left", bbox_to_anchor=(0, -0.08), frameon=False, ncol=2, fontsize=8)
ax.set_xlabel("s [mm]")
ax.set_ylabel("y [mm]  (flow →)")
ax.grid(False)
cb = fig.colorbar(im, ax=ax, shrink=0.8)
cb.set_label("D [mm]")
ax.set_title("Floor D, top view, s∈[-300,300], y∈[2700,3100]", loc="left", color=INK)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "FEAT_topview.png"), dpi=130)
plt.close(fig)

# ------------------------------------------------------------ 3. wall grooves
yy, zz = np.meshgrid(np.linspace(0, spec.L, 2801), np.linspace(spec.R, spec.H, 651))
Dw = F.wall_disp(zz, yy)
fig, ax = plt.subplots(figsize=(12, 3.6))
im = ax.imshow(Dw, origin="lower", extent=(0, spec.L, spec.R, spec.H), cmap=CMAP,
               norm=TwoSlopeNorm(vmin=-spec.WG_DEPTH, vcenter=0, vmax=1.0), aspect="equal", interpolation="bilinear")
for ysm in spec.Y_SEAMS:
    ax.axvline(ysm, color=INK, lw=0.8, ls="--")
ax.set_xlabel("y [mm] (flow →)")
ax.set_ylabel("z [mm]")
ax.grid(False)
cb = fig.colorbar(im, ax=ax, shrink=0.9)
cb.set_label("D [mm]")
ax.set_title(f"Side-wall grooves: {spec.WG_ANGLE:.0f}° descending to tailgate, pitch {spec.WG_PITCH:.0f}, "
             f"w {spec.WG_W:.0f}, depth {spec.WG_DEPTH:.0f}; z-fade {spec.WG_Z_FADE}, y-fade {spec.WG_Y_FADE}",
             loc="left", color=INK, fontsize=9)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "FEAT_wall.png"), dpi=130)
plt.close(fig)

# ------------------------------------------------------------ 4. headboard + fasteners
xx, zz = np.meshgrid(np.linspace(-spec.X_FLAT, spec.X_FLAT, 2001), np.linspace(spec.R, spec.H, 651))
Dh = F.head_disp(xx, zz)
fig, ax = plt.subplots(figsize=(12, 4.2))
im = ax.imshow(Dh, origin="lower", extent=(-spec.X_FLAT, spec.X_FLAT, spec.R, spec.H), cmap=CMAP,
               norm=TwoSlopeNorm(vmin=-spec.HB_CH_DEPTH, vcenter=0, vmax=1.0), aspect="equal")
for xv, zv in fp["head"]:
    ax.add_patch(plt.Circle((xv, zv), spec.FAST_PLUG_D / 2, fill=False, ec="#111111", lw=1.0))
ax.grid(False)
ax.set_xlabel("x [mm]")
ax.set_ylabel("z [mm]")
fig.colorbar(im, ax=ax, shrink=0.9).set_label("D [mm]")
ax.set_title(f"Headboard channels + {len(fp['head'])} plugs", loc="left", color=INK)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "FEAT_head.png"), dpi=120)
plt.close(fig)

# ------------------------------------------------------------ 5. whole-floor plan: domes + fasteners
fig, ax = plt.subplots(figsize=(6, 12))
ax.plot(domes[:, 0], domes[:, 1], ".", ms=1.2, color=LINE, label=f"domes ({len(domes)})")
ax.plot(fp["main"][:, 0], fp["main"][:, 1], "o", ms=3.5, mfc="none", mec="#c0392b",
        label=f"plugs ({len(fp['main'])})")
for ysm in spec.Y_SEAMS:
    ax.axhline(ysm, color=INK, lw=0.8, ls="--")
ax.axvline(0, color=INK, lw=0.8, ls="--")
ax.set_xlim(-1000, 1000)
ax.set_ylim(spec.Y_FLOOR0, spec.L)
ax.set_aspect("equal")
ax.set_xlabel("s [mm]")
ax.set_ylabel("y [mm]")
ax.legend(loc="upper left", bbox_to_anchor=(0, -0.04), frameon=False, ncol=2)
ax.set_title("Floor plan: dome centres + fastener plugs", loc="left", color=INK)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "FEAT_plan.png"), dpi=110)
plt.close(fig)

# ------------------------------------------------------------ 6. mesh approximation error (Delaunay on samples)
import matplotlib.tri as mtri  # noqa: E402
s0, s1, y0, y1 = -160.0, 160.0, 2950.0, 3150.0
for tag, (a0, a1, b0, b1) in {"front": (-160.0, 160.0, 360.0, 560.0), "mid": (s0, s1, y0, y1),
                              "rear": (-160.0, 160.0, 5380.0, 5580.0)}.items():
    pts = F.sample_points_main(a0, a1, b0, b1)
    tri = mtri.Triangulation(pts[:, 0], pts[:, 1])
    Dp = F.floor_disp(pts[:, 0], pts[:, 1])
    interp = mtri.LinearTriInterpolator(tri, Dp)
    gs, gy = np.meshgrid(np.linspace(a0 + 5, a1 - 5, 1500), np.linspace(b0 + 5, b1 - 5, 900))
    Di = interp(gs, gy)
    err = np.abs(np.asarray(Di) - F.floor_disp(gs, gy))
    print(f"PL mesh error {tag}: max {np.nanmax(err):.3f} mm, 99th pct {np.nanpercentile(err, 99):.3f} mm, "
          f"mean {np.nanmean(err):.4f} mm, n_samples {len(pts)}")
    if tag == "mid":
        fig, ax = plt.subplots(figsize=(9, 6))
        im = ax.imshow(err, origin="lower", extent=(a0 + 5, a1 - 5, b0 + 5, b1 - 5), cmap="Greys",
                       aspect="equal", vmin=0)
        ax.plot(pts[:, 0], pts[:, 1], ".", ms=0.8, color=LINE)
        ax.grid(False)
        fig.colorbar(im, ax=ax).set_label("|mesh - analytic| [mm]")
        ax.set_title("Piecewise-linear mesh error on sample points (Delaunay)", loc="left", color=INK)
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, "FEAT_mesherr.png"), dpi=120)
        plt.close(fig)
print("plots written to", OUT)
