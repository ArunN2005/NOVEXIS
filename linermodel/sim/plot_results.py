"""Charts + animation for the DEM tilt sweep. Usage: python -I sim/plot_results.py"""
import json
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import animation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "sim", "results")
SURF = [("steel_flat", "Flat steel (today's tray)", "#8a8f98"),
        ("uhmwpe_flat", "Flat UHMWPE", "#4c8bd6"),
        ("hydroshed", "Hydro-Shed (UHMWPE)", "#e07a1f")]
MOIST = [("m15", "Low stickiness (~15 % moisture)"), ("m22", "Medium (~22 %)"), ("m30", "High (~30 %)")]
T0 = 0.25 + 0.15  # compaction + relax


def load(s, m):
    p = os.path.join(RES, f"{s}_{m}.npz")
    return np.load(p, allow_pickle=True) if os.path.exists(p) else None


def summary(s, m):
    p = os.path.join(RES, f"{s}_{m}.json")
    return json.load(open(p)) if os.path.exists(p) else None


def curves():
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6), sharey=True)
    for ax, (m, mlab) in zip(axes, MOIST):
        for s, lab, col in SURF:
            d = load(s, m)
            if d is None:
                continue
            k = d["t"] >= T0
            r0 = d["retained"][k][0]
            ax.plot(d["theta"][k], 100 * d["retained"][k] / r0, color=col, lw=2.2, label=lab)
        ax.set_title(mlab)
        ax.set_xlabel("Tilt angle (deg)")
        ax.set_xlim(0, 60)
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("Material still on the tile (%)")
    axes[0].legend(loc="lower left")
    fig.suptitle("DEM tilt test: 200 x 200 mm tile, 25 mm compacted wet-ore layer, tilted 0 to 60 deg", y=1.02)
    fig.tight_layout()
    fig.savefig(os.path.join(RES, "release_curves.png"), dpi=150, bbox_inches="tight")


def bars():
    rows = []
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.4))
    w = 0.26
    x = np.arange(len(MOIST))
    for i, (s, lab, col) in enumerate(SURF):
        a50, cb = [], []
        for m, _ in MOIST:
            sm = summary(s, m) or {}
            a50.append(sm.get("angle_50pct_released") or np.nan)
            cb.append(100 * sm.get("carryback_fraction_end", np.nan))
            rows.append((s, m, sm))
        axes[0].bar(x + (i - 1) * w, a50, w, color=col, label=lab)
        axes[1].bar(x + (i - 1) * w, cb, w, color=col, label=lab)
    for ax, tt in zip(axes, ["Angle at which half the load has slid off (lower = better)",
                              "Carry-back left after 60 deg + hold (%) (lower = better)"]):
        ax.set_xticks(x, [ml for _, ml in MOIST], fontsize=9)
        ax.set_title(tt, fontsize=11)
        ax.grid(axis="y", alpha=0.3)
    axes[0].set_ylabel("deg")
    axes[1].set_ylabel("% of load")
    axes[0].legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(os.path.join(RES, "summary_bars.png"), dpi=150, bbox_inches="tight")
    return rows


def anim(m="m22"):
    data = [(lab, col, load(s, m)) for s, lab, col in SURF]
    data = [(lab, col, d) for lab, col, d in data if d is not None and "snap_pos" in d.files]
    if not data:
        return None
    LY = 0.200
    nf = min(len(d["snap_t"]) for _, _, d in data)
    fig, axes = plt.subplots(1, len(data), figsize=(5.2 * len(data), 4.2))
    axes = np.atleast_1d(axes)
    arts = []
    for ax, (lab, col, d) in zip(axes, data):
        ax.set_xlim(-260, 60)
        ax.set_ylim(-60, 240)
        ax.set_aspect("equal")
        ax.set_xticks([]); ax.set_yticks([])
        sc = ax.scatter([], [], s=1.2, color=col, alpha=0.55, linewidths=0)
        tile, = ax.plot([], [], color="k", lw=3)
        txt = ax.text(0.02, 0.97, "", transform=ax.transAxes, va="top", fontsize=10)
        ax.set_title(lab, fontsize=11)
        arts.append((sc, tile, txt, d))

    def frame(k):
        out = []
        for sc, tile, txt, d in arts:
            th = np.radians(float(d["snap_theta"][k]))
            P = d["snap_pos"][k]
            ok = ~np.isnan(P[:, 0])
            y, z = P[ok, 1] - LY, P[ok, 2]
            H = (y * np.cos(th) + z * np.sin(th)) * 1e3
            V = (-y * np.sin(th) + z * np.cos(th)) * 1e3
            sc.set_offsets(np.column_stack([H, V]))
            ys = np.array([-LY, 0.0])
            tile.set_data(ys * np.cos(th) * 1e3, -ys * np.sin(th) * 1e3)
            on = ok & (P[:, 1] < LY)
            txt.set_text(f"tilt {np.degrees(th):4.1f} deg\non tile {100 * on.sum() / len(P):5.1f} %")
            out += [sc, tile, txt]
        return out

    fig.suptitle("DEM tilt test, medium stickiness (side view, tailgate hinge on the right)", fontsize=12)
    ani = animation.FuncAnimation(fig, frame, frames=nf, interval=80, blit=False)
    path = os.path.join(RES, f"tilt_animation_{m}.gif")
    ani.save(path, writer=animation.PillowWriter(fps=12))
    # a few still frames for the report
    for ang in (0, 30, 40, 50):
        th = data[0][2]["snap_theta"]
        k = int(np.argmin(np.abs(th - ang) + (th == 0) * (ang != 0) * 1e3)) if ang else 0
        frame(k)
        fig.savefig(os.path.join(RES, f"frame_{m}_{ang:02d}deg.png"), dpi=120)
    return path


if __name__ == "__main__":
    curves()
    rows = bars()
    for s, m, sm in rows:
        if sm:
            print(f"{s:12s} {m}: 10%={sm['angle_10pct_released']}  50%={sm['angle_50pct_released']}  "
                  f"90%={sm['angle_90pct_released']}  carryback={sm['carryback_fraction_end']}")
    print("anim:", anim("m22"))
