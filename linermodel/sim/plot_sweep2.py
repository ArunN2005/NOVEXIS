"""Charts for the shape-variant sweep and the vibration test. Usage: python -I sim/plot_sweep2.py"""
import json
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "sim", "results")
sys.path.insert(0, os.path.join(ROOT, "sim"))
sys.path.insert(0, ROOT)

VAR = [("uhmwpe_flat", "Flat UHMWPE"),
       ("domes_only", "Domes only"),
       ("channels_only", "Channels only (flat lands)"),
       ("crowned_channels", "Channels + crowned lands"),
       ("shallow_hs", "Hydro-Shed, 5 mm channels"),
       ("hydroshed", "Hydro-Shed (full, 10 mm)"),
       ("chevron", "Chevron V-grooves (deck)")]
MOIST = [("m15", "~15 %", "#9cc3e6"), ("m22", "~22 %", "#4c8bd6"), ("m30", "~30 %", "#1f4e8c")]
SURF = [("steel_flat", "Flat steel"), ("uhmwpe_flat", "Flat UHMWPE"), ("hydroshed", "Hydro-Shed")]
FREQ_COL = {0: "#8a8f98", 40: "#f2b134", 55: "#e07a1f", 70: "#b3361b"}


def js(name):
    p = os.path.join(RES, name + ".json")
    return json.load(open(p)) if os.path.exists(p) else None


def shapes():
    fig, ax = plt.subplots(figsize=(10, 5.2))
    steel = [js(f"steel_flat_{m}") for m, _, _ in MOIST]
    for k, (m, lab, col) in enumerate(MOIST):
        if steel[k]:
            ax.axvline(steel[k]["angle_50pct_released"], color=col, ls=":", lw=1.2)
    ys = np.arange(len(VAR))[::-1]
    for y, (v, lab) in zip(ys, VAR):
        vals = []
        for m, mlab, col in MOIST:
            s = js(f"{v}_{m}")
            if s and s["angle_50pct_released"] is not None:
                ax.plot(s["angle_50pct_released"], y, "o", color=col, ms=9,
                        label=mlab if y == ys[0] else None)
                vals.append(s["angle_50pct_released"])
        if vals:
            ax.plot([min(vals), max(vals)], [y, y], color="#c9ccd1", lw=2, zorder=0)
    ax.set_yticks(ys, [l for _, l in VAR])
    ax.set_xlabel("Tilt angle at which 50 % of the load has slid off (deg)  -  lower is better")
    ax.set_title("Which liner shape releases earliest?  (DEM, all UHMWPE; dotted lines = flat steel)")
    ax.legend(title="Moisture", loc="lower right", frameon=False)
    ax.grid(axis="x", alpha=0.3)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(RES, "shape_variants.png"), dpi=150)
    plt.close(fig)


def geometry():
    import dem_tilt as d
    geoms = [("flat", "Flat UHMWPE")] + [(d.SURFACES[v][0], lab) for v, lab in VAR[1:]]
    fig, axes = plt.subplots(1, len(geoms), figsize=(2.3 * len(geoms), 2.9))
    for ax, (g, lab) in zip(axes, geoms):
        D = d.heightfield(g)[0] * 1e3
        ax.imshow(D, origin="lower", cmap="RdBu_r", vmin=-10, vmax=10, extent=[0, 200, -10, 204])
        ax.set_title(lab, fontsize=8)
        ax.set_xticks([]); ax.set_yticks([])
    fig.suptitle("Tile surfaces tested (200 x 200 mm; red = raised, blue = groove; load slides upward)",
                 fontsize=9)
    fig.tight_layout()
    fig.savefig(os.path.join(RES, "shape_variants_geometry.png"), dpi=150)
    plt.close(fig)


def vibration(theta=35.0, sfx="", freqs=(0, 40, 55, 70), out="vibration_test.png"):
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.4), sharey=True)
    for ax, (s, lab) in zip(axes, SURF):
        for f in freqs:
            col = FREQ_COL[f]
            p = os.path.join(RES, f"vib_{s}_m30_{f}hz{sfx}.npz")
            if not os.path.exists(p):
                continue
            z = np.load(p, allow_pickle=True)
            t0 = 0.4
            k = z["t"] >= t0
            r0 = z["retained"][k][0]
            ax.plot(z["t"][k] - t0, 100 * z["retained"][k] / r0, color=col, lw=2,
                    label="no shaking" if f == 0 else f"{f} Hz")
        ts = theta / 30.0 + 0.6
        ax.axvspan(ts, ts + 4.0, color="#f2b134", alpha=0.08)
        ax.set_title(f"{lab}  (tilted to {theta:.0f} deg, stickiest ore)")
        ax.set_xlabel("time since tilt started (s)   [shaded = shaking 4 s at 3 g]")
        ax.grid(alpha=0.3)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    axes[0].set_ylabel("% of load still on the tile")
    axes[0].legend(frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(RES, out), dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    shapes()
    geometry()
    vibration()
    vibration(25.0, "_25deg", (0, 55), "vibration_test_25deg.png")
    print("ok")
