"""
liner/drawings.py -- NOVEXIS Hydro-Shed liner: 4-sheet engineering drawing set (matplotlib).   Owner: DRAW

Run from the project root:
    python -m liner.drawings [--wait SECONDS]

Writes (drawings/):
    sheet1_plan.png          PLAN: developed working surface, panels, seams, channels, grooves, plugs
    sheet2_section_AA.png    SECTION A-A (y = 2900) + A'-A' (y = L) + E-E (through domes)
    sheet3_detail_B.png      DETAIL B: bone-suture seam + seam-step elevation S-S
    sheet4_detail_C.png      DETAIL C: dome plan / elevation, side-wall groove layout + section G-G
    NOVEXIS_liner_drawings.pdf   all four sheets (A3 landscape)

Every number comes from liner/spec.py; feature geometry from liner/features.py and seam geometry from
liner/suture.py (falls back to the spec formulas if a module cannot be imported -- printed on the sheet).
Paper is A3 landscape (420 x 297 mm); every view is placed at an exact paper scale.
"""
from __future__ import annotations

import argparse
import importlib
import math
import os
import sys
import time

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.patches import Circle, Polygon, Rectangle  # noqa: E402

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from liner import spec as S  # noqa: E402

OUT_DIR = os.path.join(_ROOT, "drawings")
PDF_NAME = "NOVEXIS_liner_drawings.pdf"
SHEET_FILES = ["sheet1_plan.png", "sheet2_section_AA.png", "sheet3_detail_B.png", "sheet4_detail_C.png"]
DATE = "2026-12-15"
N_SHEETS = 4
DPI = 200

# ------------------------------------------------------------------------------------------ paper
PW, PH = 420.0, 297.0          # A3 landscape, mm
BORDER = 10.0
TB_W, TB_H = 190.0, 28.0       # title block (bottom right)
PT = 25.4 / 72.0               # mm per point

FS_DIM, FS_NOTE, FS_LABEL, FS_VIEW, FS_SMALL = 6.5, 6.2, 7.0, 9.0, 5.4
LW_VIS, LW_SEAM, LW_THIN, LW_DIM, LW_HATCH, LW_CL, LW_BORDER = 0.9, 0.75, 0.35, 0.3, 0.22, 0.3, 1.3
AR_L, AR_W = 2.2, 0.8          # arrow head length / full width, paper mm
EXT_GAP, EXT_OVER, TXT_OFF = 0.8, 1.6, 0.7

STYLES = {
    "vis": dict(lw=LW_VIS, ls="-"),
    "seam": dict(lw=LW_SEAM, ls="-"),
    "thin": dict(lw=LW_THIN, ls="-"),
    "dim": dict(lw=LW_DIM, ls="-"),
    "center": dict(lw=LW_CL, ls=(0, (9.0, 2.0, 1.5, 2.0))),
    "phantom": dict(lw=LW_CL, ls=(0, (9.0, 2.0, 1.5, 2.0, 1.5, 2.0))),
    "hidden": dict(lw=LW_THIN, ls=(0, (3.0, 1.5))),
    "cut": dict(lw=1.6, ls="-"),
}

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "DejaVu Sans"],
    "lines.scale_dashes": False,
    "pdf.fonttype": 42,
    "savefig.facecolor": "white",
    "figure.facecolor": "white",
    "mathtext.default": "regular",
})


def fmtv(v, dec=None):
    """Dimension value: integers without decimals, else 1 (or 2) decimals."""
    v = float(v)
    if dec is None:
        if abs(v - round(v)) < 0.02:
            dec = 0
        elif abs(v * 10 - round(v * 10)) < 0.02:
            dec = 1
        else:
            dec = 1
    return f"{v:.{dec}f}"


def text_w(s, fs):
    """Rough text width in paper mm."""
    lines = str(s).split("\n")
    return max(len(t) for t in lines) * fs * 0.56 * PT


# ===================================================================================== geometry
def _ramp(t):
    t = np.clip(np.asarray(t, float), 0.0, 1.0)
    return np.sin(0.5 * np.pi * t) ** 2


def _fade4(v, f):
    v0, v1, v2, v3 = f
    return _ramp((np.asarray(v, float) - v0) / (v1 - v0)) * _ramp((v3 - np.asarray(v, float)) / (v3 - v2))


def row_of(y):
    """Panel row (1..4) containing y; a point exactly on a seam belongs to the UPSTREAM row."""
    return 1 + int(sum(1 for ys in S.Y_SEAMS if ys < y))


def row_step(r):
    """Working-surface offset of row r (build.py convention: -SEAM_STEP * r, front pieces r = 0)."""
    return -float(getattr(S, "SEAM_STEP", 0.0)) * int(r)


class _FallbackFeatures:
    """Spec formulas (used only if liner.features cannot be imported)."""

    @staticmethod
    def channel_width(y):
        return S.CH_W_FRONT + (S.CH_W_REAR - S.CH_W_FRONT) * (np.asarray(y, float) - S.Y_FLOOR0) / (S.L - S.Y_FLOOR0)

    @staticmethod
    def dome_centers():
        out = []
        skip = set(getattr(S, "DOME_SKIP_LANDS", ()))
        for j in range(S.CH_N - 1):
            if j in skip:
                continue
            lc = S.CH_CENTERS[0] + S.CH_PITCH * (j + 0.5)
            y = S.DOME_Y_START + (S.DOME_STAGGER if j % 2 else 0.0)
            while y <= S.DOME_Y_END + 1e-9:
                if all(abs(y - ys) >= S.DOME_SEAM_CLEAR for ys in S.Y_SEAMS):
                    out.append((lc, y))
                y += S.DOME_PITCH
        return np.asarray(out, float).reshape(-1, 2)

    def floor_disp(self, s, y):
        s, y = np.broadcast_arrays(np.asarray(s, float), np.asarray(y, float))
        ramp = _ramp((y - S.Y_FLOOR0) / S.FLOOR_FADE_IN)
        w = self.channel_width(y)
        wl = S.CH_PITCH - w
        D = np.zeros(s.shape)
        for c in S.CH_CENTERS:
            u = s - c
            m = np.abs(u) < w / 2
            D = D - S.CH_DEPTH * ramp * np.cos(np.pi * u / w) ** 2 * m
        for j in range(S.CH_N - 1):
            lc = S.CH_CENTERS[0] + S.CH_PITCH * (j + 0.5)
            u = s - lc
            m = np.abs(u) < wl / 2
            D = D + S.CROWN_H * ramp * np.cos(np.pi * u / wl) ** 2 * m
        for sc, yc in self.dome_centers():
            if np.all(np.abs(s - sc) > S.DOME_W) or np.all(np.abs(y - yc) > S.DOME_L_TAIL + 1):
                continue
            Ly = np.where(y < yc, S.DOME_L_NOSE, S.DOME_L_TAIL)
            r2 = ((s - sc) / (S.DOME_W / 2)) ** 2 + ((y - yc) / Ly) ** 2
            D = D + S.DOME_H * np.clip(1 - r2, 0, None) ** 2
        skip = set(getattr(S, "DOME_SKIP_LANDS", ()))
        _ = skip  # dome_centers() already honours the spec lattice; kept for clarity
        return np.where(np.abs(s) > S.X_FLAT, 0.0, D)

    @staticmethod
    def wall_disp(z, y):
        z, y = np.broadcast_arrays(np.asarray(z, float), np.asarray(y, float))
        a = math.radians(S.WG_ANGLE)
        zeta = z * math.cos(a) + y * math.sin(a)
        d = zeta - np.round(zeta / S.WG_PITCH) * S.WG_PITCH
        f = _fade4(z, S.WG_Z_FADE) * _ramp((y - S.WG_Y_FADE[0]) / (S.WG_Y_FADE[1] - S.WG_Y_FADE[0]))
        return -S.WG_DEPTH * f * np.cos(np.pi * d / S.WG_W) ** 2 * (np.abs(d) < S.WG_W / 2)

    @staticmethod
    def fastener_positions():
        main = []
        for lc in (-800.0, -500.0, -200.0, 200.0, 500.0, 800.0):
            for y in np.arange(440.0, S.L - 100, 400.0):
                if min(abs(y - ys) for ys in S.Y_SEAMS) > 60:
                    main.append((lc, y))
        head = [(x, z) for x in (-900.0, -600.0, -300.0, 0.0, 300.0, 600.0, 900.0) for z in (400.0, 650.0)]
        return {"main": np.asarray(main, float), "head": np.asarray(head, float)}

    @staticmethod
    def feature_metrics():
        return {}


class _FallbackSuture:
    """Line/arc bone-suture tab after the suture.py docstring (used only if liner.suture is unavailable)."""

    @staticmethod
    def tab_geometry():
        n, rb, Rh, A, g = S.SUT_NECK_HALF, S.SUT_FILLET_R, S.SUT_HEAD_R, S.SUT_AMPLITUDE, S.SEAM_GAP
        rn_max = ((A - rb) ** 2 - Rh ** 2 + n ** 2) / (2.0 * (Rh - n))
        ct = math.cos(math.radians(25.0))
        rn_t = (Rh * ct - n) / (1 - ct) if Rh * ct > n else rb
        rn = min(max(rn_t, rb), max(rn_max, rb))
        th = math.acos((n + rn) / (Rh + rn))
        vf = max(A - (Rh + rn) * math.sin(th), rb)
        return {"neck_half": n, "base_fillet_r": rb, "head_r": Rh, "amplitude": A, "gap": g, "neck_blend_r": rn,
                "theta0": th, "theta0_deg": math.degrees(th), "neck_flat_top_v": vf,
                "neck_flat_len": vf - rb, "half_footprint": n + rb, "tab_height": A + Rh,
                "undercut_per_side": Rh - n, "head_sweep_deg": 180 + 2 * math.degrees(th)}

    def _tab_local(self):
        t = self.tab_geometry()
        n, rb, rn, Rh, A, th, vf = (t["neck_half"], t["base_fillet_r"], t["neck_blend_r"], t["head_r"],
                                    t["amplitude"], t["theta0"], t["neck_flat_top_v"])

        def arc(cx, cy, r, a0, a1, step=0.08):
            k = max(2, int(abs(a1 - a0) / step) + 1)
            a = np.linspace(a0, a1, k)
            return np.column_stack([cx + r * np.cos(a), cy + r * np.sin(a)])
        left = [arc(-(n + rb), rb, rb, -np.pi / 2, 0.0),
                np.array([[-n, rb], [-n, vf]]),
                arc(-(n + rn), vf, rn, 0.0, th),
                arc(0.0, A, Rh, np.pi + th, np.pi / 2)]
        half = np.vstack(left)
        right = half[::-1] * [-1, 1]
        return np.vstack([half, right[1:]])

    def seam_centerline(self, ys, s0, s1):
        tl = self._tab_local()
        smax = S.S_MAX - S.SUT_EDGE_MARGIN
        ks = [k for k in range(-40, 40) if abs(S.SUT_OFFSET + S.SUT_PITCH * k) <= smax]
        pts = [np.array([[-S.S_MAX - 1, ys]])]
        for k in ks:
            c = S.SUT_OFFSET + S.SUT_PITCH * k
            d = 1.0 if k % 2 == 0 else -1.0
            pts.append(np.column_stack([c + tl[:, 0], ys + d * tl[:, 1]]))
        pts.append(np.array([[S.S_MAX + 1, ys]]))
        P = np.vstack(pts)
        m = (P[:, 0] >= s0) & (P[:, 0] <= s1)
        P = P[m]
        P = np.vstack([[s0, np.interp(s0, P[:, 0], P[:, 1]) if False else P[0, 1]], P, [s1, P[-1, 1]]])
        return P

    def seam_edge(self, ys, s0, s1, side):
        P = self.seam_centerline(ys, s0 - 5, s1 + 5)
        t = np.gradient(P, axis=0)
        t /= np.linalg.norm(t, axis=1)[:, None]
        nl = np.column_stack([-t[:, 1], t[:, 0]])
        sg = 1.0 if side == "down" else -1.0
        E = P + sg * S.SEAM_GAP / 2 * nl
        return E[(E[:, 0] >= s0) & (E[:, 0] <= s1)]

    def interlock_metrics(self):
        t = self.tab_geometry()
        return {"theta0_deg": t["theta0_deg"], "head_r": t["head_r"], "neck_half": t["neck_half"],
                "amplitude": t["amplitude"], "base_fillet_r": t["base_fillet_r"],
                "neck_blend_r": t["neck_blend_r"], "gap_nominal": S.SEAM_GAP}


def _try_import(name):
    try:
        mod = importlib.import_module(name)
        mod = importlib.reload(mod)
        return mod
    except Exception as exc:  # noqa: BLE001
        return exc


def _smoke_features(F):
    try:
        F.channel_width(np.array([S.Y_FLOOR0, S.L]))
        F.floor_disp(np.zeros(3), np.full(3, 1000.0))
        F.wall_disp(np.full(2, 400.0), np.full(2, 1000.0))
        F.dome_centers()
        F.fastener_positions()
        return True
    except Exception as exc:  # noqa: BLE001
        print("[drawings] features.py not usable yet:", repr(exc))
        return False


def _smoke_suture(U):
    try:
        U.seam_centerline(S.Y_SEAMS[0], -200.0, 200.0)
        U.seam_edge(S.Y_SEAMS[0], -200.0, 200.0, "up")
        U.interlock_metrics()
        return True
    except Exception as exc:  # noqa: BLE001
        print("[drawings] suture.py not usable yet:", repr(exc))
        return False


def load_modules(max_wait=0.0, poll=30.0):
    """Import liner.features / liner.suture, retrying up to max_wait seconds. Returns (F|None, U|None)."""
    t0 = time.time()
    while True:
        importlib.reload(S)
        F = _try_import("liner.features")
        U = _try_import("liner.suture")
        okF = not isinstance(F, Exception) and _smoke_features(F)
        okU = not isinstance(U, Exception) and _smoke_suture(U)
        if okF and okU:
            return F, U
        if time.time() - t0 >= max_wait:
            if isinstance(F, Exception):
                print("[drawings] features import failed:", repr(F))
            if isinstance(U, Exception):
                print("[drawings] suture import failed:", repr(U))
            return (F if okF else None), (U if okU else None)
        print("[drawings] waiting for features/suture ...")
        time.sleep(poll)


class Geo:
    """Geometry source: liner.features / liner.suture if available, else spec formulas."""

    def __init__(self, F=None, U=None):
        self.F = F if F is not None else _FallbackFeatures()
        self.U = U if U is not None else _FallbackSuture()
        self.src_f = "liner/features.py" if F is not None else "spec formulas (features.py unavailable)"
        self.src_u = "liner/suture.py" if U is not None else "spec formulas (suture.py unavailable)"
        self._domes = None
        self._fast = None

    def cw(self, y):
        return np.asarray(self.F.channel_width(np.asarray(y, float)), float)

    def floor(self, s, y):
        s, y = np.broadcast_arrays(np.asarray(s, float), np.asarray(y, float))
        return np.asarray(self.F.floor_disp(s, y), float)

    def wall(self, z, y):
        z, y = np.broadcast_arrays(np.asarray(z, float), np.asarray(y, float))
        return np.asarray(self.F.wall_disp(z, y), float)

    def domes(self):
        if self._domes is None:
            self._domes = np.asarray(self.F.dome_centers(), float).reshape(-1, 2)
        return self._domes

    def fasteners(self):
        if self._fast is None:
            fp = self.F.fastener_positions()
            self._fast = {k: np.asarray(v, float).reshape(-1, 2) for k, v in fp.items()}
        return self._fast

    def seam(self, ys, s0, s1):
        return np.asarray(self.U.seam_centerline(float(ys), float(s0), float(s1)), float)

    def edge(self, ys, s0, s1, side):
        return np.asarray(self.U.seam_edge(float(ys), float(s0), float(s1), side), float)

    def tab(self):
        try:
            return dict(self.U.tab_geometry())
        except Exception:  # noqa: BLE001
            return _FallbackSuture.tab_geometry()

    def metrics(self):
        try:
            return dict(self.U.interlock_metrics())
        except Exception:  # noqa: BLE001
            return _FallbackSuture().interlock_metrics()

    def fmetrics(self):
        try:
            return dict(self.F.feature_metrics())
        except Exception:  # noqa: BLE001
            return {}


# ===================================================================================== drawing core
class View:
    """Model->paper mapping on a full-page transparent axes. kx, ky = paper mm per model unit."""

    def __init__(self, fig, origin_paper, kx, ky=None, origin_model=(0.0, 0.0)):
        self.kx = float(kx)
        self.ky = float(ky if ky is not None else kx)
        self.po = np.array(origin_paper, float)
        self.mo = np.array(origin_model, float)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_axis_off()
        ax.patch.set_alpha(0.0)
        a, b = self.M((0.0, 0.0)), self.M((PW, PH))
        ax.set_xlim(a[0], b[0])
        ax.set_ylim(a[1], b[1])
        ax.set_autoscale_on(False)
        self.ax = ax
        self.clip = None

    # -- mapping
    def P(self, xy):
        return self.po + (np.asarray(xy, float) - self.mo) * np.array([self.kx, self.ky])

    def M(self, pq):
        return self.mo + (np.asarray(pq, float) - self.po) / np.array([self.kx, self.ky])

    def window(self, x0, x1, y0, y1, frame=True):
        """Clip subsequent geometry to a model-space rectangle (detail window)."""
        r = Rectangle((x0, y0), x1 - x0, y1 - y0, fc="none", ec="k" if frame else "none", lw=LW_THIN,
                      zorder=8, transform=self.ax.transData)
        self.ax.add_patch(r)
        self.clip = r
        return r

    def _fin(self, art, clip):
        c = self.clip if clip is True else (clip if clip not in (False, None) else None)
        if c is not None:
            art.set_clip_path(c)
        return art

    # -- primitives (model coordinates)
    def line(self, xy, style="vis", clip=True, z=2.0, color="k", **kw):
        xy = np.asarray(xy, float).reshape(-1, 2)
        st = dict(STYLES[style])
        st.update(kw)
        (ln,) = self.ax.plot(xy[:, 0], xy[:, 1], color=color, zorder=z, solid_capstyle="butt",
                             dash_capstyle="butt", solid_joinstyle="round", **st)
        return self._fin(ln, clip)

    def lines(self, segs, style="thin", clip=True, z=2.0, color="k"):
        st = STYLES[style]
        lc = LineCollection([np.asarray(s, float) for s in segs], colors=color, linewidths=st["lw"],
                            linestyles=[st["ls"]] if st["ls"] != "-" else "solid", zorder=z, capstyle="butt")
        self.ax.add_collection(lc)
        return self._fin(lc, clip)

    def pline(self, PQ, style="dim", clip=False, z=3.0, **kw):
        return self.line(self.M(np.asarray(PQ, float)), style=style, clip=clip, z=z, **kw)

    def poly(self, xy, fc="white", ec="none", lw=0.0, z=1.0, clip=True):
        p = Polygon(np.asarray(xy, float), closed=True, fc=fc, ec=ec, lw=lw, zorder=z,
                    transform=self.ax.transData)
        self.ax.add_patch(p)
        return self._fin(p, clip)

    def hatch(self, xy, angle=45.0, spacing=2.0, lw=LW_HATCH, z=1.5, clip=True, fill="white", cross=False):
        """Parallel-line hatch (paper spacing in mm), clipped to the polygon."""
        patch = self.poly(xy, fc=fill if fill else "none", z=z - 0.05, clip=clip)
        Pp = self.P(np.asarray(xy, float))
        lo, hi = Pp.min(0), Pp.max(0)
        c = 0.5 * (lo + hi)
        Rr = 0.5 * float(np.hypot(*(hi - lo))) + 1.0
        for ang in ([angle, angle + 90.0] if cross else [angle]):
            th = math.radians(ang)
            d = np.array([math.cos(th), math.sin(th)])
            n = np.array([-d[1], d[0]])
            o0, t0 = float(c @ n), float(c @ d)
            ks = np.arange(math.floor((o0 - Rr) / spacing), math.ceil((o0 + Rr) / spacing) + 1)
            segs = []
            for k in ks:
                base = n * (k * spacing) + d * t0
                segs.append(self.M(np.array([base - d * Rr, base + d * Rr])))
            lc = LineCollection(segs, colors="k", linewidths=lw, zorder=z, capstyle="butt")
            self.ax.add_collection(lc)
            lc.set_clip_path(patch)
        return patch

    def circle(self, c, r, fc="none", ec="k", lw=LW_THIN, z=3.0, clip=True, ls="-"):
        p = Circle(tuple(np.asarray(c, float)), r, fc=fc, ec=ec, lw=lw, zorder=z, ls=ls,
                   transform=self.ax.transData)
        self.ax.add_patch(p)
        return self._fin(p, clip)

    def text(self, xy, s, fs=FS_LABEL, dx=0.0, dy=0.0, ha="center", va="center", rot=0.0, bg=False,
             z=7.0, clip=False, weight="normal", style="normal", ls=1.15):
        p = self.M(self.P(np.asarray(xy, float)) + np.array([dx, dy]))
        t = self.ax.text(p[0], p[1], s, fontsize=fs, ha=ha, va=va, rotation=rot, rotation_mode="anchor",
                         zorder=z, fontweight=weight, fontstyle=style, linespacing=ls)
        if bg:
            t.set_bbox(dict(boxstyle="square,pad=0.15", fc="white", ec="none"))
        return self._fin(t, clip)

    def ptext(self, PQ, s, **kw):
        return self.text(self.M(np.asarray(PQ, float)), s, **kw)

    # -- annotation (paper-space construction)
    def arrow(self, tipP, direction, L=AR_L, Wd=AR_W, z=6.0):
        d = np.asarray(direction, float)
        d = d / np.linalg.norm(d)
        n = np.array([-d[1], d[0]])
        tip = np.asarray(tipP, float)
        base = tip - d * L
        tri = np.array([tip, base + n * Wd / 2, base - n * Wd / 2])
        self.ax.add_patch(Polygon(self.M(tri), closed=True, fc="k", ec="k", lw=0.15, zorder=z))

    def dim(self, p1, p2, orient="al", off=6.0, at=None, atP=None, text=None, dec=None, pre="", suf="",
            fs=FS_DIM, tpos="auto", tshift=0.0, ext=(True, True), bg=False, nt_flip=False):
        """Linear dimension. orient 'h' | 'v' | 'al'. Dimension line at paper offset `off` beyond the
        farther point (h/v), or at model coordinate `at`, or paper coordinate `atP`."""
        p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
        P1, P2 = self.P(p1), self.P(p2)
        if orient == "h":
            if atP is not None:
                yb = atP
            elif at is not None:
                yb = self.P((0.0, at))[1]
            else:
                yb = (max(P1[1], P2[1]) + off) if off >= 0 else (min(P1[1], P2[1]) + off)
            Q1, Q2 = np.array([P1[0], yb]), np.array([P2[0], yb])
            val = abs(p2[0] - p1[0])
        elif orient == "v":
            if atP is not None:
                xb = atP
            elif at is not None:
                xb = self.P((at, 0.0))[0]
            else:
                xb = (max(P1[0], P2[0]) + off) if off >= 0 else (min(P1[0], P2[0]) + off)
            Q1, Q2 = np.array([xb, P1[1]]), np.array([xb, P2[1]])
            val = abs(p2[1] - p1[1])
        else:
            dv = P2 - P1
            u = dv / np.linalg.norm(dv)
            nrm = np.array([-u[1], u[0]])
            Q1, Q2 = P1 + off * nrm, P2 + off * nrm
            val = float(np.hypot(*(p2 - p1)))
        for P, Q, e in ((P1, Q1, ext[0]), (P2, Q2, ext[1])):
            v = Q - P
            Lv = float(np.linalg.norm(v))
            if e and Lv > EXT_GAP + 0.2:
                ev = v / Lv
                self.pline([P + ev * EXT_GAP, Q + ev * EXT_OVER])
        txt = text if text is not None else f"{pre}{fmtv(val, dec)}{suf}"
        Ld = float(np.linalg.norm(Q2 - Q1))
        ud = (Q2 - Q1) / Ld
        ang = math.degrees(math.atan2(ud[1], ud[0]))
        if ang > 90.0 + 1e-6:
            ang -= 180.0
        elif ang <= -90.0 + 1e-6:
            ang += 180.0
        r = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
        nt = np.array([-r[1], r[0]])
        if nt_flip:
            nt = -nt
        va = "top" if nt_flip else "bottom"
        tw = text_w(txt, fs)
        mode = tpos
        if mode == "auto":
            mode = "in" if Ld >= tw + 2 * AR_L + 1.5 else "out2"
        el = AR_L + 2.0
        if mode in ("left", "right"):     # horizontal text beside the middle of the dimension line
            if Ld >= 2 * AR_L + 1.0:
                self.pline([Q1, Q2])
                self.arrow(Q1, -ud)
                self.arrow(Q2, ud)
            else:
                self.pline([Q1 - ud * el, Q2 + ud * el])
                self.arrow(Q1, ud)
                self.arrow(Q2, -ud)
            sx = 1.0 if mode == "right" else -1.0
            T = 0.5 * (Q1 + Q2) + np.array([sx * 1.3, tshift])
            self.ptext(T, txt, fs=fs, ha="left" if sx > 0 else "right", va="center", bg=bg)
            return val
        if mode == "in":
            self.pline([Q1, Q2])
            self.arrow(Q1, -ud)
            self.arrow(Q2, ud)
            T = 0.5 * (Q1 + Q2) + nt * TXT_OFF + r * tshift
        else:
            self.arrow(Q1, ud)
            self.arrow(Q2, -ud)
            if mode == "out2":
                self.pline([Q1 - ud * el, Q2 + ud * (el + tw + 1.0)])
                T = Q2 + ud * (el + 0.5 + tw / 2) + nt * TXT_OFF
            elif mode == "out1":
                self.pline([Q1 - ud * (el + tw + 1.0), Q2 + ud * el])
                T = Q1 - ud * (el + 0.5 + tw / 2) + nt * TXT_OFF
            else:  # "mid": arrows outside, text over the middle
                self.pline([Q1 - ud * el, Q2 + ud * el])
                T = 0.5 * (Q1 + Q2) + nt * TXT_OFF + r * tshift
        self.ptext(T, txt, fs=fs, ha="center", va=va, rot=ang, bg=bg)
        return val

    def radius(self, c, r, ang_deg, text, L=8.0, inside=False, fs=FS_DIM, shoulder=2.5, bg=True):
        a = math.radians(ang_deg)
        e = np.array([math.cos(a), math.sin(a)])
        c = np.asarray(c, float)
        Pa = self.P(c + r * e)
        ep = self.P(c + (r + 1.0) * e) - Pa
        ep = ep / np.linalg.norm(ep)
        if not inside:
            tail = Pa + ep * L
            self.arrow(Pa, -ep)
        else:
            tail = Pa - ep * L
            self.arrow(Pa, ep)
        self.pline([tail, Pa])
        sx = 1.0 if (tail - Pa)[0] >= 0 else -1.0
        S2 = tail + np.array([sx * shoulder, 0.0])
        self.pline([tail, S2])
        self.ptext(S2 + np.array([sx * 0.6, 0.0]), text, fs=fs, ha="left" if sx > 0 else "right", va="center",
                   bg=bg)

    def leader(self, xy, dP, text, fs=FS_LABEL, arrow=True, dot=False, shoulder=2.5, bg=True):
        Pt = self.P(np.asarray(xy, float))
        T = Pt + np.asarray(dP, float)
        self.pline([T, Pt])
        if arrow:
            self.arrow(Pt, Pt - T)
        if dot:
            self.ax.add_patch(Circle(tuple(self.M(Pt)), 0.45 / self.kx, fc="k", ec="none", zorder=6,
                                     transform=self.ax.transData))
        sx = 1.0 if dP[0] >= 0 else -1.0
        S2 = T + np.array([sx * shoulder, 0.0])
        if shoulder > 0:
            self.pline([T, S2])
        self.ptext(S2 + np.array([sx * 0.6, 0.0]), text, fs=fs, ha="left" if sx > 0 else "right", va="center",
                   bg=bg)

    def angle(self, vtx, a1, a2, rad, text, fs=FS_DIM, tr=None, tang=None, tP=None, ha="center"):
        """Angular dimension, paper-space angles in degrees, arc CCW from a1 to a2. tP: explicit paper
        position of the text (a thin leader is drawn to the arc midpoint)."""
        V = self.P(np.asarray(vtx, float))
        th = np.radians(np.linspace(a1, a2, 80))
        pts = V + rad * np.column_stack([np.cos(th), np.sin(th)])
        self.pline(pts)
        t1, t2 = math.radians(a1), math.radians(a2)
        self.arrow(pts[0], np.array([math.sin(t1), -math.cos(t1)]))
        self.arrow(pts[-1], np.array([-math.sin(t2), math.cos(t2)]))
        am = math.radians(tang if tang is not None else 0.5 * (a1 + a2))
        if tP is not None:
            T = np.asarray(tP, float)
            self.pline([T + np.array([-1.0 if ha == "left" else 1.0, 0.0]), pts[len(pts) // 2]])
        else:
            T = V + (tr if tr is not None else rad + 3.5) * np.array([math.cos(am), math.sin(am)])
        self.ptext(T, text, fs=fs, ha=ha, va="center", bg=True)

    def cmark(self, c, size=3.0):
        C = self.P(np.asarray(c, float))
        for d in (np.array([1.0, 0.0]), np.array([0.0, 1.0])):
            self.pline([C - d * size, C + d * size], style="thin")

    def breakline(self, A, B, amp=1.6):
        """Freehand-style break line between paper points A and B (zig-zag in the middle)."""
        A, B = np.asarray(A, float), np.asarray(B, float)
        d = B - A
        Lr = float(np.linalg.norm(d))
        u = d / Lr
        n = np.array([-u[1], u[0]])
        m = 0.5 * (A + B)
        pts = [A - u * 1.5, m - u * 2.0, m - u * 0.7 + n * amp, m + u * 0.7 - n * amp, m + u * 2.0, B + u * 1.5]
        self.pline(np.array(pts), style="thin", z=4)

    def cutplane(self, A, B, letter, view_dir, fs=FS_VIEW, L=4.0):
        """Section cutting plane from model A to B; arrows (paper) point in view_dir."""
        PA, PB = self.P(np.asarray(A, float)), self.P(np.asarray(B, float))
        u = (PB - PA) / np.linalg.norm(PB - PA)
        vd = np.asarray(view_dir, float)
        vd = vd / np.linalg.norm(vd)
        self.pline([PA, PB], style="center", z=4)
        for P, sg in ((PA, -1.0), (PB, 1.0)):
            self.pline([P, P + sg * u * L], style="cut", z=5)
            E = P + sg * u * L
            self.pline([E - vd * 0.0, E + vd * 3.5], style="dim", z=5)
            self.arrow(E + vd * 3.8, vd, L=2.0, Wd=1.2)
            self.ptext(E + vd * 3.0 + sg * u * 2.6, letter, fs=fs, weight="bold", ha="center", va="center")


# ===================================================================================== sheets
def new_sheet(n, title, scale_note):
    fig = plt.figure(figsize=(PW / 25.4, PH / 25.4), dpi=DPI)
    pg = View(fig, (0.0, 0.0), 1.0)
    pg.ax.add_patch(Rectangle((BORDER, BORDER), PW - 2 * BORDER, PH - 2 * BORDER, fc="none", ec="k",
                              lw=LW_BORDER, zorder=10))
    # centring marks
    for (a, b) in (((PW / 2, BORDER), (PW / 2, BORDER - 5)), ((PW / 2, PH - BORDER), (PW / 2, PH - BORDER + 5)),
                   ((BORDER, PH / 2), (BORDER - 5, PH / 2)), ((PW - BORDER, PH / 2), (PW - BORDER + 5, PH / 2))):
        pg.pline([a, b], style="vis")
    title_block(pg, n, title, scale_note)
    return fig, pg


def title_block(pg, n, title, scale_note):
    x1 = PW - BORDER
    x0 = x1 - TB_W
    y0 = BORDER
    y1 = y0 + TB_H
    ax = pg.ax
    ax.add_patch(Rectangle((x0, y0), TB_W, TB_H, fc="white", ec="k", lw=1.0, zorder=10))
    r1, r2 = y0 + 8.0, y0 + 16.0
    pg.pline([(x0, r1), (x1, r1)], style="thin", z=11)
    pg.pline([(x0, r2), (x1, r2)], style="thin", z=11)
    pg.ptext((x0 + 3.0, 0.5 * (r2 + y1)), f"NOVEXIS Hydro-Shed Liner \u2014 {title}", fs=10.5, ha="left",
             va="center", weight="bold", z=12)

    def cells(yb, yt, items):
        x = x0
        for i, (lab, val, w) in enumerate(items):
            if i:
                pg.pline([(x, yb), (x, yt)], style="thin", z=11)
            pg.ptext((x + 1.2, yt - 1.4), lab, fs=4.6, ha="left", va="top", z=12)
            pg.ptext((x + 1.2, yb + 1.6), val, fs=7.2, ha="left", va="bottom", z=12, weight="bold")
            x += w

    cells(r1, r2, [("UNITS", "mm", 18.0), ("SCALE (on A3)", scale_note, 104.0), ("DATE", DATE, 30.0),
                   ("SHEET", f"{n} / {N_SHEETS}", 38.0)])
    cells(y0, r1, [("DWG NO.", f"NVX-HSL-{n:03d}", 28.0),
                   ("SOURCE", "liner/spec.py (single source of truth) \u2192 liner/drawings.py", 112.0),
                   ("PROJECTION / SIZE", "plan & sections, A3", 50.0)])


def notes_block(pg, x, y, title, lines, fs=FS_NOTE, lh=3.45, width=None):
    pg.ptext((x, y), title, fs=fs + 0.8, ha="left", va="top", weight="bold")
    yy = y - lh - 0.6
    for ln in lines:
        pg.ptext((x, yy), ln, fs=fs, ha="left", va="top")
        yy -= lh * (ln.count("\n") + 1)
    return yy


def view_title(pg, x, y, title, sub=None, ha="left"):
    t = pg.ptext((x, y), title, fs=FS_VIEW, ha=ha, va="bottom", weight="bold")
    if sub:
        pg.ptext((x, y - 1.0), sub, fs=FS_SMALL + 0.6, ha=ha, va="top")
    return t


def u_curve(s):
    """Working-surface point (x, z) and inward normal of the U cross-section at arc length s."""
    s = np.asarray(s, float)
    sg = np.where(s < 0, -1.0, 1.0)
    a = np.abs(s)
    x = np.empty_like(s)
    z = np.empty_like(s)
    nx = np.zeros_like(s)
    nz = np.ones_like(s)
    fl = a <= S.X_FLAT
    cv = (a > S.X_FLAT) & (a < S.S_WALL0)
    wl = a >= S.S_WALL0
    x[fl], z[fl] = s[fl], 0.0
    b = (a[cv] - S.X_FLAT) / S.R
    x[cv] = sg[cv] * (S.X_FLAT + S.R * np.sin(b))
    z[cv] = S.R * (1 - np.cos(b))
    nx[cv], nz[cv] = -sg[cv] * np.sin(b), np.cos(b)
    x[wl] = sg[wl] * S.W / 2
    z[wl] = S.R + a[wl] - S.S_WALL0
    nx[wl], nz[wl] = -sg[wl], 0.0
    return x, z, nx, nz


# ------------------------------------------------------------------------------------- SHEET 1
def sheet1_plan(G):
    fig, pg = new_sheet(1, "PLAN (DEVELOPED WORKING SURFACE)", "PLAN 1:20   \u00b7   INSETS 1:50")
    k = 1.0 / 20.0
    Rq = math.pi * S.R / 2.0
    vcove = S.Y_FLOOR0 - Rq                 # developed end of the front cove (headboard seam)
    vhead = vcove - (S.H - S.R)             # developed top edge of the headboard
    X0, YC = 28.0, 176.0
    v = View(fig, (X0 - vhead * k, YC), k)  # model coords (X, Y) = (v, -s)

    def T(s, y):
        s, y = np.broadcast_arrays(np.atleast_1d(np.asarray(s, float)), np.atleast_1d(np.asarray(y, float)))
        return np.column_stack([y, -s])

    SM, XF, SW = S.S_MAX, S.X_FLAT, S.S_WALL0
    # ---- floor channels (edge lines, linear taper)
    segs = []
    for c in S.CH_CENTERS:
        for sg in (-1.0, 1.0):
            segs.append(T([c + sg * G.cw(S.Y_FLOOR0) / 2, c + sg * G.cw(S.L) / 2], [S.Y_FLOOR0, S.L]))
    v.lines(segs, style="thin", z=2)
    # ---- headboard channels  (z from HB_Z_FADE[0] to [3])
    segs = []
    z0h, z3h = S.HB_Z_FADE[0], S.HB_Z_FADE[3]
    for c in S.HB_CH_CENTERS:
        for sg in (-1.0, 1.0):
            xx = c + sg * S.HB_CH_W / 2
            segs.append(T([xx, xx], [vcove - (z0h - S.R), vcove - (z3h - S.R)]))
    v.lines(segs, style="thin", z=2)
    for c in S.HB_CH_CENTERS:     # closed channel tops (fade-out end)
        v.line(T([c - S.HB_CH_W / 2, c + S.HB_CH_W / 2], vcove - (z3h - S.R)), style="thin")
    # ---- side-wall groove centrelines
    a = math.radians(S.WG_ANGLE)
    gseg = []
    for sg in (-1.0, 1.0):
        for kk in range(0, 40):
            zeta = kk * S.WG_PITCH
            zz = np.linspace(S.WG_Z_FADE[0], S.WG_Z_FADE[3], 60)
            yy = (zeta - zz * math.cos(a)) / math.sin(a)
            m = (yy >= S.WG_Y_FADE[0]) & (yy <= S.L)
            if m.sum() < 2:
                continue
            gseg.append(T(sg * (SW + zz[m] - S.R), yy[m]))
    for sgm in gseg:
        v.line(sgm, style="center", z=2)
    # ---- tangent lines (phantom)
    for sg in (-1.0, 1.0):
        v.line(T([sg * SW] * 2, [vcove, S.L]), style="phantom")
        v.line(T([sg * XF] * 2, [vcove, S.Y_FLOOR0]), style="phantom")
    # ---- seams / panel joints
    v.line(T([-SM, SM], S.Y_FLOOR0), style="seam", z=3)
    v.line(T([-XF, XF], vcove), style="seam", z=3)
    for ss in S.S_SEAMS:
        v.line(T([ss, ss], [S.Y_FLOOR0, S.L]), style="seam", z=3)
    for ys in S.Y_SEAMS:
        c = G.seam(ys, -SM, SM)
        v.line(T(c[:, 0], c[:, 1]), style="seam", z=3, lw=0.6)
    # ---- outline
    out = np.array([(-SM, S.L), (SM, S.L), (SM, vcove), (XF, vcove), (XF, vhead), (-XF, vhead), (-XF, vcove),
                    (-SM, vcove), (-SM, S.L)])
    v.line(T(out[:, 0], out[:, 1]), style="vis", z=4)
    # ---- fastener plugs (true size)
    fp = G.fasteners()
    for s_, y_ in fp.get("main", np.zeros((0, 2))):
        v.circle(T(s_, y_)[0], S.FAST_PLUG_D / 2, fc="k", ec="k", lw=0.2, z=5)
    for x_, z_ in fp.get("head", np.zeros((0, 2))):
        v.circle(T(x_, vcove - (z_ - S.R))[0], S.FAST_PLUG_D / 2, fc="k", ec="k", lw=0.2, z=5)
    # ---- panel labels
    rows = S.ROWS_Y
    for r in range(1, len(rows)):
        ym = 0.5 * (rows[r - 1] + rows[r])
        dy = -55.0 if r == 2 else 0.0
        for side, sg in (("L", -1.0), ("R", 1.0)):
            v.text(T(sg * 350.0, ym + dy)[0], f"FLOOR_R{r}_{side}", fs=FS_LABEL, bg=True, weight="bold")
            v.text(T(sg * 0.5 * (XF + SM), ym)[0], f"SIDE_R{r}_{side}", fs=FS_LABEL, bg=True, weight="bold")
    v.text(T(0.0, 0.5 * (vcove + S.Y_FLOOR0))[0], "FRONT_COVE", fs=FS_LABEL, bg=True, weight="bold", rot=90)
    v.text(T(0.0, vcove - 375.0)[0], "FRONT_HEAD", fs=FS_LABEL, bg=True, weight="bold", rot=90)
    # zone captions
    for sg, lab in ((-1.0, "LH WALL (x < 0)"), (1.0, "RH WALL (x > 0)")):
        v.text(T(sg * 0.5 * (SW + SM), 0.5 * (vhead + vcove))[0], lab, fs=FS_LABEL, weight="bold")
        v.text(T(sg * 0.5 * (SW + SM), 0.5 * (vhead + vcove))[0],
               "spherical corner of\nFRONT_COVE shown in\n(s, R\u00b7\u03c6) parameter space",
               fs=FS_SMALL, dy=-6.0 if sg < 0 else 7.5)
    # matching edges a / b (join in 3-D)
    for sg, letter in ((-1.0, "a"), (1.0, "b")):
        v.text(T(sg * XF, 0.5 * (vhead + vcove))[0], letter, fs=FS_LABEL, dx=-2.0 * sg * 0 - 2.2, dy=-sg * 2.2,
               style="italic", weight="bold")
        v.text(T(sg * 0.5 * (SW + SM), vcove)[0], letter, fs=FS_LABEL, dx=-2.2, dy=0.0, style="italic",
               weight="bold")
    # flow arrow
    PA = v.P(T(0.0, S.L)[0]) + np.array([-62.0, 0.0])
    # ---- dimensions: top chain along the development
    topP = v.P(T(-SM, 0.0)[0])[1]
    chain = [(vhead, -XF), (vcove, -SM), (S.Y_FLOOR0, -SM)] + [(ys, -SM) for ys in S.Y_SEAMS] + [(S.L, -SM)]
    for (va_, sa), (vb_, sb) in zip(chain[:-1], chain[1:]):
        v.dim(T(sa, va_)[0], T(sb, vb_)[0], orient="h", atP=topP + 5.5, tpos="in" if vb_ - va_ > 300 else "mid")
    v.dim(T(-XF, vhead)[0], T(-SM, S.L)[0], orient="h", atP=topP + 12.0,
          text=f"{fmtv(S.L - vhead)}  (developed length: headboard {fmtv(S.H - S.R)} + cove "
               f"\u03c0R/2 = {fmtv(Rq)} + floor {fmtv(S.L - S.Y_FLOOR0)})")
    # right chain across the development at the tailgate
    xR = v.P(T(0.0, S.L)[0])[0]
    sch = [-SM, -SW, -XF, 0.0, XF, SW, SM]
    for sa, sb in zip(sch[:-1], sch[1:]):
        v.dim(T(sa, S.L)[0], T(sb, S.L)[0], orient="v", atP=xR + 5.5)
    v.dim(T(-SM, S.L)[0], T(SM, S.L)[0], orient="v", atP=xR + 12.5,
          text=f"{fmtv(2 * SM)}  (developed width 2\u00b7S_MAX)")
    # headboard width
    v.dim(T(-XF, vhead)[0], T(XF, vhead)[0], orient="v", atP=X0 - 5.0)
    # seam / row positions (y from headboard working face)
    botP = v.P(T(SM, 0.0)[0])[1]
    for yv in rows:
        Pq = v.P(T(SM, yv)[0])
        v.pline([Pq, Pq + np.array([0.0, -2.0])], style="dim")
        lab = f"y = {fmtv(yv)}"
        v.ptext(Pq + np.array([0.0, -2.4]), lab, fs=FS_DIM, ha="center", va="top")
    v.ptext(v.P(T(SM, S.Y_FLOOR0)[0]) + np.array([0.0, -5.6]), "front seam", fs=FS_SMALL, ha="center", va="top")
    for i, ys in enumerate(S.Y_SEAMS):
        Pq = v.P(T(SM, ys)[0])
        v.ptext(Pq + np.array([0.0, -5.6]), f"seam T{i + 1}", fs=FS_SMALL, ha="center", va="top")
    v.ptext(v.P(T(SM, S.L)[0]) + np.array([0.0, -5.6]), "tailgate edge", fs=FS_SMALL, ha="center", va="top")
    # flow
    fa = v.P(T(SM, 0.5 * (S.Y_SEAMS[0] + S.Y_FLOOR0))[0]) + np.array([-18.0, -7.5])
    v.pline([fa, fa + np.array([30.0, 0.0])], style="thin")
    v.arrow(fa + np.array([30.0, 0.0]), (1.0, 0.0))
    v.ptext(fa + np.array([15.0, -0.8]), "+y  PAYLOAD FLOW \u2192 TAILGATE", fs=FS_SMALL, ha="center", va="top")
    # ---- section markers and detail circles
    v.cutplane(T(-250.0, S.Y_SEAMS[1])[0], T(250.0, S.Y_SEAMS[1])[0], "A", (1.0, 0.0))
    v.cutplane(T(-250.0, S.L)[0], T(250.0, S.L)[0], "A'", (1.0, 0.0))
    v.circle(T(0.0, S.Y_SEAMS[1])[0], 150.0, ls=(0, (4, 1.5)), lw=0.45, clip=False, z=6)
    v.ptext(v.P(T(-150.0 * 0.75, S.Y_SEAMS[1] - 150 * 0.75)[0]) + np.array([-1.5, 1.5]), "B", fs=FS_VIEW,
            weight="bold")
    dsel = G.domes()
    cdome = dsel[np.argmin(np.hypot(dsel[:, 0] - 300.0, dsel[:, 1] - 3700.0))]
    v.circle(T(cdome[0], cdome[1])[0], 110.0, ls=(0, (4, 1.5)), lw=0.45, clip=False, z=6)
    v.ptext(v.P(T(cdome[0] + 80, cdome[1] + 80)[0]) + np.array([1.8, -1.8]), "C", fs=FS_VIEW, weight="bold")
    cw_ = (-(SW + 590.0 - S.R), 1060.0)
    v.circle(T(*cw_)[0], 160.0, ls=(0, (4, 1.5)), lw=0.45, clip=False, z=6)
    v.ptext(v.P(T(cw_[0] - 113, cw_[1] - 113)[0]) + np.array([-1.5, 1.5]), "C", fs=FS_VIEW, weight="bold")

    # ---- insets (1:50)
    ki = 1.0 / 50.0
    u = View(fig, (47.0, 26.0), ki)
    ss = np.linspace(-SM, SM, 1201)
    x_, z_, nx, nz = u_curve(ss)
    back = np.column_stack([x_ - S.T_FACE * nx, z_ - S.T_FACE * nz])
    front = np.column_stack([x_, z_])
    u.poly(np.vstack([front, back[::-1]]), fc="k", z=2)
    u.line(np.array([(-S.W / 2 - 60, S.H), (-S.W / 2 - 20, S.H)]), style="thin")
    u.dim((-S.W / 2, S.H), (S.W / 2, S.H), orient="h", off=4.0, text=f"W = {fmtv(S.W)}")
    u.dim((-S.W / 2 - S.T_FACE, 0.0), (-S.W / 2 - S.T_FACE, S.H), orient="v", off=-4.0, text=f"H = {fmtv(S.H)}")
    u.dim((-S.X_FLAT, 0.0), (S.X_FLAT, 0.0), orient="h", off=-4.5, text=f"{fmtv(2 * S.X_FLAT)} flat floor")
    u.radius((S.X_FLAT, S.R), S.R, -45.0, f"R{fmtv(S.R)} (all coves)", L=5.0, inside=True, fs=FS_SMALL + 0.4)
    u.line(np.array([(0, -40), (0, S.H + 40)]), style="center")
    view_title(pg, 22.0, 61.0, "SECTION X-X  (U-PROFILE)  1:50", "working surface, UHMWPE 25 shown solid")

    e = View(fig, (95.0, 26.0), ki)
    tt = np.linspace(0, np.pi / 2, 40)
    prof = np.vstack([[(S.L, 0.0)], [(S.Y_FLOOR0, 0.0)],
                      np.column_stack([S.R - S.R * np.sin(tt), S.R - S.R * np.cos(tt)]), [(0.0, S.H)]])
    backp = np.vstack([[(S.L, -S.T_FACE)], [(S.Y_FLOOR0, -S.T_FACE)],
                       np.column_stack([S.R - (S.R + S.T_FACE) * np.sin(tt), S.R - (S.R + S.T_FACE) * np.cos(tt)]),
                       [(-S.T_FACE, S.H)]])
    e.poly(np.vstack([prof, backp[::-1]]), fc="k", z=2)
    e.line(np.array([(0.0, S.H), (S.L, S.H), (S.L, 0.0)]), style="thin")   # side wall beyond
    for ys in S.Y_SEAMS:
        e.line(np.array([(ys, 0.0), (ys, S.H)]), style="hidden")
        e.text((ys, S.H), f"T{S.Y_SEAMS.index(ys) + 1}", fs=FS_SMALL, dy=1.6, va="bottom")
    e.dim((0.0, -S.T_FACE), (S.L, -S.T_FACE), orient="h", off=-4.0,
          text=f"L = {fmtv(S.L)}  (headboard face y = 0 \u2192 tailgate edge)")
    e.dim((S.L, 0.0), (S.L, S.H), orient="v", off=4.0, text=f"H = {fmtv(S.H)}")
    e.radius((S.R, S.R), S.R, -135.0, f"R{fmtv(S.R)}", L=4.0, inside=True, fs=FS_SMALL + 0.4)
    view_title(pg, 95.0, 61.0, "LONGITUDINAL SECTION Y-Y at x = 0  1:50",
               "floor, front cove and headboard cut; side wall beyond (thin); T1-T3 = transverse seams")

    # ---- notes + legend
    nl = [
        "1  Developed working surface. Floor and side panels drawn in (s, y): s = arc length of the U-profile",
        "   from the centreline -> true shape. FRONT_COVE drawn in (s, R\u00b7\u03c6); its two spherical corners",
        "   are not developable (parameter space). Edges a-a and b-b join in 3-D.",
        f"2  All panel joints {fmtv(S.SEAM_GAP)} mm gap, PU sealant filled flush (single line here). T1-T3 =",
        f"   bone-suture, true shape (DETAIL B). Each downstream row steps {fmtv(S.SEAM_STEP, 1)} mm down.",
        f"3  Floor: {S.CH_N} channels, pitch {fmtv(S.CH_PITCH)}, width {fmtv(S.CH_W_FRONT)} -> {fmtv(S.CH_W_REAR)} "
        f"(linear), depth {fmtv(S.CH_DEPTH)}, cos\u00b2, open at tailgate.",
        f"   {len(G.domes())} domes on crowned lands not shown (DETAIL C). \u25cf = plug \u00d8{fmtv(S.FAST_PLUG_D)} "
        f"({len(G.fasteners().get('main', []))} floor + {len(G.fasteners().get('head', []))} headboard).",
        f"4  Walls: grooves {fmtv(S.WG_ANGLE)}\u00b0 down to tailgate, pitch {fmtv(S.WG_PITCH)} normal, "
        f"w {fmtv(S.WG_W)}, depth {fmtv(S.WG_DEPTH)} (chain = centreline).",
        f"5  UHMWPE {fmtv(S.T_FACE)} thick on the existing Tata Steel AR tray (no carrier plate).",
    ]
    notes_block(pg, 223.0, 76.5, "NOTES", nl, fs=5.6, lh=3.05)
    # legend (right column)
    lx, ly = 367.0, 262.0
    pg.ptext((lx, ly + 4.0), "LEGEND", fs=FS_LABEL, ha="left", va="bottom", weight="bold")
    items = [("seam", "panel joint / seam"), ("vis", "outline"), ("thin", "channel edge"),
             ("center", "wall-groove \u2104" if False else "wall-groove CL"), ("phantom", "tangent line"),
             ("plug", f"plug \u00d8{fmtv(S.FAST_PLUG_D)}")]
    for i, (st, lab) in enumerate(items):
        yy = ly - i * 6.0
        if st == "plug":
            pg.ax.add_patch(Circle((lx + 4.0, yy), 0.9, fc="k", ec="k", zorder=5))
        else:
            pg.pline([(lx, yy), (lx + 9.0, yy)], style=st)
        pg.ptext((lx + 11.0, yy), lab, fs=FS_SMALL + 0.4, ha="left", va="center")
    pg.ptext((lx, ly - 6 * 6.0 - 1.0),
             "Sections A-A, A'-A':\nsheet 2. Detail B:\nsheet 3. Detail C:\nsheet 4.", fs=FS_SMALL + 0.3,
             ha="left", va="top")
    pg.ptext((lx, 92.0), f"Features: {G.src_f}\nSeams: {G.src_u}", fs=4.6, ha="left", va="bottom")
    return fig


# ------------------------------------------------------------------------------------- SHEET 2
def _section_view(fig, G, ycut, origin, kx=0.5, ky=2.0, s0=-250.0, s1=250.0, tray_show=5.0):
    """Floor cross-section at y = ycut (row-stepped working surface, UHMWPE, PU seam, existing tray)."""
    v = View(fig, origin, kx, ky)
    r = row_of(ycut)
    st = row_step(r)
    ss = np.linspace(s0, s1, 2001)
    zt = G.floor(ss, np.full_like(ss, ycut)) + st
    zb = -S.T_FACE
    gap = S.SEAM_GAP / 2
    pieces = [(s0, s1)]
    if s0 < 0.0 < s1 and 0.0 in S.S_SEAMS:
        pieces = [(s0, -gap), (gap, s1)]
    for a, b in pieces:
        m = (ss >= a) & (ss <= b)
        top = np.column_stack([ss[m], zt[m]])
        v.hatch(np.vstack([top, [(b, zb), (a, zb)]]), angle=45.0, spacing=2.4, z=1.5)
        v.line(top, style="vis", z=4)
        v.line(np.array([(a, zb), (b, zb)]), style="vis", z=4)
        if a > s0:
            v.line(np.array([(a, zb), (a, top[0, 1])]), style="vis", z=4)
        if b < s1:
            v.line(np.array([(b, zb), (b, top[-1, 1])]), style="vis", z=4)
    if len(pieces) == 2:
        m = np.abs(ss) <= gap
        seal_top = np.column_stack([ss[m], zt[m] - float(getattr(S, "SEAL_RECESS", 0.0))])
        v.hatch(np.vstack([seal_top, [(gap, zb), (-gap, zb)]]), angle=45.0, spacing=0.9, cross=True, z=1.6)
        v.line(seal_top, style="thin", z=4)
    # existing tray plate (not part of the liner): shown with a break line at its underside
    tp = np.array([(s0, zb), (s1, zb), (s1, zb - tray_show), (s0, zb - tray_show)])
    v.hatch(tp, angle=-45.0, spacing=1.1, z=1.5)
    v.breakline(v.P((s0, zb - tray_show)), v.P((s1, zb - tray_show)), amp=1.4)
    for sx in (s0, s1):   # break lines at the cut ends
        v.breakline(v.P((sx, zb - tray_show - 0.3)), v.P((sx, max(zt[0], zt[-1]) + 0.6)), amp=1.2)
    v.line(np.array([(s0 - 4.0 / kx, 0.0), (s1 + 4.0 / kx, 0.0)]), style="phantom", z=3)
    for c in S.CH_CENTERS:
        if s0 < c < s1:
            v.line(np.array([(c, zb + 2.0), (c, 2.0)]), style="center", z=3)
    return v, r, st, ss, zt


def sheet2_sections(G):
    fig, pg = new_sheet(2, "SECTION A-A  (FLOOR CROSS-SECTIONS)",
                        "A-A, A'-A': H 1:2 / V 2:1 (vertical ×4)   ·   E-E: 2:1")
    tray = 5.0
    for ycut, org, ttl in ((S.Y_SEAMS[1], (162.0, 247.0), "SECTION A-A"), (S.L, (162.0, 149.0), "SECTION A'-A'")):
        r = row_of(ycut)
        w = float(G.cw(ycut))
        wl = S.CH_PITCH - w
        v, r, st, ss, zt = _section_view(fig, G, ycut, org, tray_show=tray)
        top = st + S.CROWN_H
        rowY = v.P((0.0, top))[1] + 4.5
        extra = ("plane lies on seam T2 - suture tabs / gap not shown (DETAIL B)" if ycut in S.Y_SEAMS
                 else "tailgate edge - channels run out open")
        view_title(pg, 22.0, rowY + 13.5, f"{ttl}    y = {fmtv(ycut)}",
                   f"s = -250 ... 250 (looking toward the tailgate);  row R{r}: working surface "
                   f"{fmtv(-row_step(r), 1)} below the floor datum;  {extra}")
        cc = -150.0
        v.dim((cc - w / 2, st), (cc + w / 2, st), orient="h", atP=rowY, text=f"{fmtv(w, 1)} channel w(y)",
              tpos="in")
        v.dim((cc + w / 2, st), (cc + w / 2 + wl, st), orient="h", atP=rowY, text=f"{fmtv(wl, 1)} land")
        v.dim((50.0, top), (150.0, top), orient="h", atP=rowY, text=f"{fmtv(S.CH_PITCH)} pitch")
        # channel depth (on the centreline of c = 150)
        cd = 150.0
        v.line(np.array([(cd - w / 2 - 4, st), (cd + w / 2 + 4, st)]), style="thin", z=3)
        v.dim((cd, st), (cd, st - S.CH_DEPTH), orient="v", atP=v.P((cd, 0))[0], ext=(False, False),
              text=f"{fmtv(S.CH_DEPTH)} deep, cos²", tpos="right", bg=True)
        # crown on land s = -200
        lc = -200.0
        v.line(np.array([(lc - wl / 2 - 4, st), (lc + wl / 2 + 4, st)]), style="thin", z=3)
        v.line(np.array([(lc - 4, top), (lc + 4, top)]), style="thin", z=3)
        v.dim((lc, st), (lc, top), orient="v", atP=v.P((lc, 0))[0], ext=(False, False),
              text=f"{fmtv(S.CROWN_H, 1)} crown", tpos="left", bg=True, tshift=4.5)
        # minimum UHMWPE under a channel (c = 50)
        cm = 50.0
        tmin = S.T_FACE + st - S.CH_DEPTH
        v.dim((cm, st - S.CH_DEPTH), (cm, -S.T_FACE), orient="v", atP=v.P((cm, 0))[0], ext=(False, False),
              text=f"{fmtv(tmin)} min. UHMWPE (row R{r})", tpos="right", bg=True)
        # layer stack at the left end
        sx = -250.0
        v.dim((sx, 0.0), (sx, -S.T_FACE), orient="v", atP=v.P((sx, 0))[0] - 6.0,
              text=f"{fmtv(S.T_FACE)} UHMWPE (T_FACE)", tpos="in")
        v.dim((sx, 0.0), (sx, st), orient="v", atP=v.P((sx, 0))[0] - 13.0, text=f"{fmtv(-st, 1)} step R{r}",
              tpos="out2", ext=(True, True))
        v.text((-50.0, 0.0), "floor datum z = 0", fs=FS_SMALL, dy=0.6, ha="center", va="bottom", bg=True)
        # seam + labels
        v.leader((0.0, -S.T_FACE * 0.6), (-27.0, -14.0),
                 f"longitudinal seam s = 0: {fmtv(S.SEAM_GAP)} gap,\nPU sealant {fmtv(S.SEAL_RECESS, 1)} "
                 "below the surface", fs=FS_SMALL + 0.3)
        v.text((120.0, -S.T_FACE - tray / 2), "existing tray floor, Tata Steel AR plate (not part of liner)",
               fs=FS_SMALL + 0.3, bg=True)
    # ---- E-E dome section (true shape 2:1)
    d = G.domes()
    lc = 100.0
    cand = d[np.abs(d[:, 0] - lc) < 1e-6]
    yc = float(cand[np.argmin(np.abs(cand[:, 1] - 3000.0)), 1])
    k2 = 2.0
    v, r, st, ss, zt = _section_view(fig, G, yc, (352.0 - lc * k2, 248.0), kx=k2, ky=k2, s0=lc - 25.0,
                                     s1=lc + 25.0, tray_show=tray)
    w = float(G.cw(yc))
    wl = S.CH_PITCH - w
    ct = st + S.CROWN_H
    dt = ct + S.DOME_H
    v.line(np.array([(lc - 18, ct), (lc + 18, ct)]), style="thin", z=3)
    v.line(np.array([(lc + 2, dt), (lc + 18, dt)]), style="thin", z=3)
    v.line(np.array([(lc - 18, st), (lc - 10, st)]), style="thin", z=3)
    v.line(np.array([(lc, st - 3), (lc, dt + 3)]), style="center", z=3)
    v.dim((lc + 16, ct), (lc + 16, dt), orient="v", atP=v.P((lc + 16, 0))[0], ext=(False, False),
          text=f"{fmtv(S.DOME_H)} dome", tpos="right", bg=True)
    v.dim((lc - 16, st), (lc - 16, ct), orient="v", atP=v.P((lc - 16, 0))[0], ext=(False, False),
          text=f"{fmtv(S.CROWN_H, 1)} crown", tpos="left", bg=True)
    v.dim((lc - S.DOME_W / 2, ct), (lc + S.DOME_W / 2, ct), orient="h", atP=v.P((0, dt))[1] + 4.0,
          text=f"{fmtv(S.DOME_W)} dome width")
    v.dim((lc - wl / 2, st), (lc + wl / 2, st), orient="h", atP=v.P((0, dt))[1] + 11.0,
          text=f"{fmtv(wl, 1)} land at y = {fmtv(yc)}")
    v.text((lc + 25.0, 0.0), "datum", fs=FS_SMALL, dx=-1.0, dy=0.6, ha="right", va="bottom", bg=True)
    v.text((lc, -S.T_FACE / 2), f"UHMWPE {fmtv(S.T_FACE)}", fs=FS_SMALL + 0.3, bg=True)
    v.text((lc, -S.T_FACE - tray / 2), "existing tray", fs=FS_SMALL + 0.3, bg=True)
    view_title(pg, 296.0, 281.0, "SECTION E-E   2:1",
               f"through dome centres, y = {fmtv(yc)}, land s = {fmtv(lc)} (row R{row_of(yc)})")
    # ---- table (right column)
    tx, ty = 296.0, 181.0
    pg.ptext((tx, ty), "FLOOR SECTION DATA", fs=FS_LABEL, ha="left", va="bottom", weight="bold")
    hdr = ["y", "w(y)", "land", "row", "step", "min t*"]
    cols = [tx, tx + 15, tx + 31, tx + 46, tx + 60, tx + 75]
    yy = ty - 4.0
    for i, h in enumerate(hdr):
        pg.ptext((cols[i], yy), h, fs=FS_SMALL + 0.4, ha="left", va="center", weight="bold")
    pg.pline([(tx, yy - 2.0), (tx + 92, yy - 2.0)], style="thin")
    for yv in [S.Y_FLOOR0 + S.FLOOR_FADE_IN, S.Y_SEAMS[0], S.Y_SEAMS[1], S.Y_SEAMS[2], S.L]:
        rr = row_of(yv)
        wv = float(G.cw(yv))
        yy -= 4.0
        for i, cval in enumerate([fmtv(yv), fmtv(wv, 1), fmtv(S.CH_PITCH - wv, 1), f"R{rr}",
                                  fmtv(row_step(rr), 1), fmtv(S.T_FACE + row_step(rr) - S.CH_DEPTH)]):
            pg.ptext((cols[i], yy), cval, fs=FS_SMALL + 0.4, ha="left", va="center")
    yy -= 4.5
    for ln in [f"* min. UHMWPE under a channel = T_FACE {fmtv(S.T_FACE)} - depth {fmtv(S.CH_DEPTH)}"
               f" - row step",
               f"  (row r working surface lowered r × SEAM_STEP = r × {fmtv(S.SEAM_STEP, 1)};"
               " back face flat).",
               f"Rows: R1 y {fmtv(S.ROWS_Y[0])}-{fmtv(S.ROWS_Y[1])}, R2 -{fmtv(S.ROWS_Y[2])}, "
               f"R3 -{fmtv(S.ROWS_Y[3])}, R4 -{fmtv(S.ROWS_Y[4])} (y = 2900 counted as R2).",
               f"Channel  D = -{fmtv(S.CH_DEPTH)}·cos²(π(s-c)/w),  w = {fmtv(S.CH_W_FRONT)}"
               f" -> {fmtv(S.CH_W_REAR)} linear in y.",
               f"Crown  D = +{fmtv(S.CROWN_H, 1)}·cos²(π(s-lc)/(100-w)) on the 19 inner lands.",
               f"Dome  D_add = +{fmtv(S.DOME_H)}·(1-r²)² on top of the crown (sheet 4).",
               f"Fade-in: features ramp 0 -> 1 over y {fmtv(S.Y_FLOOR0)}-{fmtv(S.Y_FLOOR0 + S.FLOOR_FADE_IN)}."]:
        pg.ptext((tx, yy), ln, fs=FS_SMALL - 0.1, ha="left", va="center")
        yy -= 3.3
    # ---- materials legend
    lx, ly = 296.0, 104.0
    pg.ptext((lx, ly), "MATERIALS", fs=FS_LABEL, ha="left", va="bottom", weight="bold")
    for i, (lab, kw) in enumerate([
            (f"UHMWPE working layer {fmtv(S.T_FACE)} (liner)", dict(angle=45.0, spacing=2.4)),
            ("existing tray AR steel (not part of liner)", dict(angle=-45.0, spacing=1.1)),
            ("PU sealant (seam gap)", dict(angle=45.0, spacing=0.9, cross=True))]):
        y0 = ly - 8.0 - i * 7.5
        sq = np.array([(lx, y0), (lx + 9, y0), (lx + 9, y0 + 5), (lx, y0 + 5)])
        pg.hatch(sq, **kw)
        pg.line(np.vstack([sq, sq[:1]]), style="thin", z=4)
        pg.ptext((lx + 11.5, y0 + 2.5), lab, fs=FS_SMALL + 0.4, ha="left", va="center")
    nl = ["1  Sections normal to y, looking toward the tailgate (+y); on the floor s = x.",
          "2  A-A and A'-A' are drawn H 1:2 / V 2:1 (vertical exaggeration ×4) so that the 2.5 crown",
          "   and 5 dome are legible; E-E is true shape 2:1. All dimension values are true mm.",
          f"3  Row r working surface sits r × {fmtv(S.SEAM_STEP, 1)} below the floor datum (build.row_step);"
          f" T_FACE {fmtv(S.T_FACE)}",
          "   is measured from the datum to the flat back face.",
          "4  The liner is UHMWPE only, bolted straight onto the existing Tata Steel AR tray floor",
          f"   (no carrier plate); fasteners on land crowns only, under flush Ø{fmtv(S.FAST_PLUG_D)} plugs.",
          f"5  Profiles evaluated from {G.src_f} floor_disp() at the section plane."]
    notes_block(pg, 22.0, 86.0, "NOTES", nl, fs=FS_NOTE - 0.2, lh=3.3)
    return fig


def _tab_annot(G, ys, c):
    """Exact tab primitives (centreline) around tab centre c: head centre, fillet centres, flank lines."""
    tg = G.tab()
    out = {"head_c": np.array([c, ys + tg["amplitude"]]), "head_r": tg["head_r"], "fillets": [],
           "flanks": [], "theta0": tg["theta0"]}
    try:
        prims = G.U.seam_primitives(ys, c - 49.0, c + 49.0)
    except Exception:  # noqa: BLE001
        return out
    for p in prims:
        if p["type"] == "arc":
            cen = np.array(p["centre"], float)
            if abs(p["radius"] - tg["head_r"]) < 1e-6:
                out["head_c"] = cen
            else:
                out["fillets"].append((cen, float(p["radius"]), float(p["a0"]), float(p["sweep"])))
        else:
            p0, p1 = np.array(p["p0"], float), np.array(p["p1"], float)
            if abs(p0[1] - p1[1]) > 1e-6:
                out["flanks"].append((p0, p1))
    return out


def sheet3_suture(G):
    fig, pg = new_sheet(3, "DETAIL B  (BONE-SUTURE SEAM)", "DETAIL B 1:1   ·   SECTION S-S 5:1")
    ys = S.Y_SEAMS[1]
    tg = G.tab()
    m = G.metrics()
    g2 = S.SEAM_GAP / 2
    reach = float(tg.get("tab_reach_with_gap", tg["amplitude"] + tg["head_r"] + g2))
    s0, s1, hy = -150.0, 150.0, reach + 3.0
    v = View(fig, (172.0, 205.0), 1.0, origin_model=(0.0, ys))
    v.window(s0, s1, ys - hy, ys + hy)
    up = G.edge(ys, s0, s1, "up")
    dn = G.edge(ys, s0, s1, "down")
    cl = G.seam(ys, s0, s1)
    w = float(G.cw(ys))
    for cch in S.CH_CENTERS:          # channel edges for context (grey)
        if s0 - w < cch < s1 + w:
            for sg in (-1.0, 1.0):
                v.line(np.array([(cch + sg * w / 2, ys - hy), (cch + sg * w / 2, ys + hy)]), style="hidden",
                       z=1, color="0.5")
    v.hatch(np.vstack([up, dn[::-1]]), angle=45.0, spacing=1.2, cross=True, z=2.0)
    for yy0, yy1 in ((ys - hy, ys - g2), (ys + g2, ys + hy)):
        v.hatch(np.array([(-g2, yy0), (g2, yy0), (g2, yy1), (-g2, yy1)]), angle=45.0, spacing=1.2, cross=True,
                z=2.0)
        v.line(np.array([(-g2, yy0), (-g2, yy1)]), style="vis", z=4)
        v.line(np.array([(g2, yy0), (g2, yy1)]), style="vis", z=4)
    v.line(up, style="vis", z=4)
    v.line(dn, style="vis", z=4)
    v.line(cl, style="center", z=4.5)
    v.line(np.array([(0.0, ys - hy), (0.0, ys + hy)]), style="center", z=4.5)
    for (sx, sy, nm) in ((-136.0, ys - 42.0, "FLOOR_R2_L"), (100.0, ys - 58.0, "FLOOR_R2_R"),
                         (-75.0, ys + 58.0, "FLOOR_R3_L"), (112.0, ys + 64.0, "FLOOR_R3_R")):
        v.text((sx, sy), nm, fs=FS_LABEL, weight="bold", bg=True, clip=True)
    v.clip = None
    # ---------------- dimensions on tab c = +50 (head toward +y)
    c = 50.0
    ta = _tab_annot(G, ys, c)
    H = ta["head_c"]
    Rh = ta["head_r"]
    A = float(H[1] - ys)
    n = tg["neck_half"]
    rb = tg["base_fillet_r"]
    th0 = ta["theta0"]
    v.cmark(H, size=4.0)
    v.line(np.array([(H[0] - Rh - 7, H[1]), (H[0] + Rh + 7, H[1])]), style="center", z=5)
    # amplitude at s = 12 (straight R3 region left of the tab)
    xa = 12.0
    v.pline([v.P(H) + [-3.0, 0.0], v.P((xa, H[1])) + [-1.5, 0.0]], style="dim")
    v.dim((xa, ys), (xa, ys + A), orient="v", atP=v.P((xa, 0))[0], ext=(False, False),
          text=f"{fmtv(A)} amplitude", tpos="in", bg=True)
    # head radius
    v.radius(H, Rh, 140.0, f"R{fmtv(Rh)} head", L=9.0, fs=FS_DIM)
    # male head width after gap, at the equator
    v.dim((H[0] - (Rh - g2), H[1] + 7.0), (H[0] + (Rh - g2), H[1] + 7.0), orient="h", atP=v.P(H)[1] + 7.0,
          ext=(False, False), text=f"{fmtv(2 * (Rh - g2))} male head (after gap)", tpos="in", bg=True)
    # throat 2 x neck half at v = rb
    v.dim((c - n, ys + rb), (c + n, ys + rb), orient="h", atP=v.P((0, ys + rb))[1], ext=(False, False),
          text=f"{fmtv(2 * n)} throat (2×{fmtv(n)})", tpos="in", bg=True)
    # base fillet (right-hand one)
    fr = [f for f in ta["fillets"] if f[0][0] > c] or [(np.array([c + n + rb, ys + rb]), rb, 0, 0)]
    v.radius(fr[0][0], fr[0][1], 232.0, f"R{fmtv(fr[0][1])} fillet (edges R{fmtv(fr[0][1] - g2)} / "
             f"R{fmtv(fr[0][1] + g2)})", L=12.0, fs=FS_DIM)
    # interlocking angle theta0 at the head centre (right side): head arc runs theta0 below its equator
    tpR = H + Rh * np.array([math.cos(-th0), math.sin(-th0)])
    v.line(np.array([H, tpR]), style="thin", z=5)
    v.angle(H, -math.degrees(th0), 0.0, 15.0,
            f"θ0 = {math.degrees(th0):.1f}° interlock angle\n(= dovetail flank lean)",
            tP=v.P((c + 33.0, ys + 37.0)), ha="left", fs=FS_DIM)
    # gap (straight crossing on the land crown s = +100)
    v.dim((-100.0, ys - g2), (-100.0, ys + g2), orient="v", atP=v.P((-100.0, 0))[0], ext=(False, False),
          text=f"{fmtv(S.SEAM_GAP)} gap", tpos="left", bg=True)
    v.leader((-88.0, ys + 2.0), (8.0, 16.0), "PU sealant, filled flush", fs=FS_SMALL + 0.4)
    # pitch (below window)
    yP = v.P((0, ys - hy))[1] - 5.0
    v.dim((-150.0, ys - hy), (-50.0, ys - hy), orient="h", atP=yP, text=f"{fmtv(S.SUT_PITCH)}")
    v.dim((-50.0, ys - hy), (50.0, ys - hy), orient="h", atP=yP,
          text=f"{fmtv(S.SUT_PITCH)} tab pitch (tab centres = channel centres)")
    v.dim((50.0, ys - hy), (150.0, ys - hy), orient="h", atP=yP, text=f"{fmtv(S.SUT_PITCH)}")
    v.text((s0, ys), f"seam T2\ny = {fmtv(ys)}", fs=FS_SMALL + 0.4, dx=-1.5, ha="right", va="center")
    v.text((0.0, ys + hy), "s = 0 longitudinal seam (straight)", fs=FS_SMALL + 0.4, dy=1.2, va="bottom")
    for cc in (-150.0, -50.0, 50.0, 150.0):
        v.text((cc, ys - hy), f"c = {fmtv(cc)}", fs=FS_SMALL - 0.2, dy=1.0, va="bottom", bg=True)
    fa = v.P((s1, ys - 40.0)) + np.array([4.0, 0.0])
    v.pline([fa, fa + [0, 30.0]], style="thin")
    v.arrow(fa + [0, 30.0], (0.0, 1.0))
    v.ptext(fa + [1.5, 15.0], "+y flow\n→ tailgate", fs=FS_SMALL + 0.3, ha="left", va="center")
    sl = 100.0
    v.cutplane((sl, ys - 22.0), (sl, ys + 22.0), "S", (-1.0, 0.0), fs=FS_VIEW)
    pg.ptext((22.0, yP - 6.5),
             f"DETAIL B  1:1  —  transverse seam T2 (y = {fmtv(ys)}) at the floor centre, s = {fmtv(s0)} ... "
             f"{fmtv(s1)};  panel edges at ±{fmtv(g2)} from the seam centreline (chain); dashed = channel edges",
             fs=FS_VIEW - 0.8, ha="left", va="top", weight="bold")
    # ---------------- metrics table (right column)
    tx, ty = 330.0, 283.0
    pg.ptext((tx, ty), "SUTURE DATA", fs=FS_LABEL, ha="left", va="top", weight="bold")
    pg.ptext((tx, ty - 3.6), f"from {G.src_u}: interlock_metrics()", fs=FS_SMALL - 0.4, ha="left", va="top")
    keys = [("theta0_deg", "interlock angle θ0", "°"), ("neck_style", "neck style", ""),
            ("head_r", "head radius", ""), ("neck_half", "neck half-width", ""),
            ("amplitude", "amplitude", ""), ("base_fillet_r", "base fillet R", ""),
            ("min_radius_up", "min. edge radius", ""), ("gap_nominal", "gap (PU sealant)", ""),
            ("male_head_width", "male head (after gap)", ""), ("female_throat_width", "female throat", ""),
            ("engagement_per_side", "engagement / side", ""), ("male_throat_width", "male throat", ""),
            ("undercut_per_side", "undercut / side", ""), ("head_sweep_deg", "head arc sweep", "°"),
            ("tab_height", "tab height", ""), ("tab_reach_with_gap", "tab reach incl. gap", ""),
            ("n_tabs_full_seam", "tabs per seam", ""), ("n_tabs_per_floor_panel", "tabs per floor panel", ""),
            ("tortuosity", "seam tortuosity", ""), ("sealant_volume_per_seam_l", "sealant per seam", " l")]
    yy = ty - 9.0
    for key, lab, unit in keys:
        if key not in m:
            continue
        val = m[key]
        if isinstance(val, (float, np.floating)):
            fv = float(val)
            sval = f"{fv:.0f}" if abs(fv - round(fv)) < 1e-6 else (f"{fv:.2f}" if abs(fv) < 10 else f"{fv:.1f}")
        else:
            sval = str(val)
        pg.ptext((tx, yy), lab, fs=FS_SMALL + 0.2, ha="left", va="center")
        pg.ptext((tx + 77.0, yy), sval + unit, fs=FS_SMALL + 0.2, ha="right", va="center", weight="bold")
        yy -= 3.45
    yy -= 1.5
    for ln in ["Interlock survives the gap: male head",
               f"2(R - g/2) = {fmtv(2 * (Rh - g2))} > female throat 2(n + g/2) = {fmtv(2 * (n + g2))}.",
               "θ0 (Malik et al. 2017) = angle by which the",
               "head arc extends below its equator (chain",
               "line through the head centre) = lean of the",
               "straight dovetail flank vs. the pull-out axis y."]:
        pg.ptext((tx, yy), ln, fs=FS_SMALL - 0.2, ha="left", va="center")
        yy -= 3.0

    # ---------------- section S-S (seam step) 5:1, side elevation at s = sl
    sv = View(fig, (118.0, 76.0), 5.0, origin_model=(ys, 0.0))
    yA0, yA1 = ys - 20.0, ys + 20.0
    zbot = -6.5
    rA, rB = row_of(ys), row_of(ys) + 1
    stA, stB = row_step(rA), row_step(rB)
    zA = float(G.floor(sl, ys - 10.0)) + stA
    zB = float(G.floor(sl, ys + 10.0)) + stB
    pA = np.array([(yA0, zbot), (ys - g2, zbot), (ys - g2, zA), (yA0, zA)])
    pB = np.array([(ys + g2, zbot), (yA1, zbot), (yA1, zB), (ys + g2, zB)])
    sv.hatch(pA, angle=45.0, spacing=2.4)
    sv.hatch(pB, angle=-45.0, spacing=2.4)
    sv.hatch(np.array([(ys - g2, zbot), (ys + g2, zbot), (ys + g2, zB), (ys - g2, zA)]), angle=45.0,
             spacing=1.0, cross=True)
    sv.line(np.array([(yA0, zA), (ys - g2, zA), (ys - g2, zbot)]), style="vis", z=4)
    sv.line(np.array([(yA1, zB), (ys + g2, zB), (ys + g2, zbot)]), style="vis", z=4)
    sv.line(np.array([(ys - g2, zA), (ys + g2, zB)]), style="thin", z=4)
    sv.breakline(sv.P((yA0 - 0.3, zbot)), sv.P((yA1 + 0.3, zbot)), amp=1.5)
    for sx, zz in ((yA0, zA), (yA1, zB)):
        sv.breakline(sv.P((sx, zbot - 0.2)), sv.P((sx, zz + 0.3)), amp=1.2)
    sv.line(np.array([(yA0 - 1.5, 0.0), (yA1 + 1.5, 0.0)]), style="phantom", z=3)
    sv.text((yA1 + 1.5, 0.0), "floor datum z = 0", fs=FS_SMALL, dx=1.0, ha="left")
    sv.line(np.array([(ys + g2 + 1.0, zA), (ys + 16.0, zA)]), style="dim", z=3)
    sv.dim((ys + 14.0, zA), (ys + 14.0, zB), orient="v", atP=sv.P((ys + 14.0, 0))[0], ext=(False, False),
           text=f"{fmtv(zA - zB, 1)} step (SEAM_STEP)", tpos="right", bg=True)
    sv.dim((ys - g2, zA), (ys + g2, zA), orient="h", atP=sv.P((0, zA))[1] + 6.5, text=f"{fmtv(S.SEAM_GAP)} gap")
    sd = "R" if sl > 0 else "L"
    sv.text((ys - 12.0, zbot + 2.4), f"FLOOR_R{rA}_{sd}  surface {fmtv(stA, 1)}", fs=FS_SMALL + 0.4, bg=True)
    sv.text((ys + 12.0, zbot + 2.4), f"FLOOR_R{rB}_{sd}  surface {fmtv(stB, 1)}", fs=FS_SMALL + 0.4, bg=True)
    sv.text((ys, -3.6), "PU sealant\nfilled flush", fs=FS_SMALL + 0.4, bg=True)
    sv.text((yA0, zA), f"land crown s = {fmtv(sl)} (+{fmtv(S.CROWN_H, 1)})", fs=FS_SMALL, dx=1.0, dy=1.2,
            ha="left", va="bottom")
    fa = sv.P((yA0, zbot)) + np.array([0.0, -9.0])
    sv.pline([fa, fa + [22.0, 0.0]], style="thin")
    sv.arrow(fa + [22.0, 0.0], (1.0, 0.0))
    sv.ptext(fa + [24.0, 0.0], "flow +y: the payload only ever steps DOWN across a seam", fs=FS_SMALL + 0.3,
             ha="left", va="center")
    pg.ptext((22.0, 101.0), f"SECTION S-S  5:1  —  side elevation across seam T2 at s = {fmtv(sl)} "
             "(straight crossing on a land crown)", fs=FS_VIEW - 0.8, ha="left", va="top", weight="bold")
    nl = [f"1  Seam gap {fmtv(S.SEAM_GAP)} mm (thermal growth of the UHMWPE panels), filled flush",
          "   with compliant PU sealant = the 'collagen layer' of a cranial suture.",
          f"2  Panel edges = seam centreline offset ±{fmtv(g2)}; lines + G1 arcs only (waterjet/CNC).",
          f"3  Tab k: centre c = {fmtv(S.SUT_OFFSET)} + {fmtv(S.SUT_PITCH)}k on a channel centre, head +y (k even)"
          " / -y (k odd);",
          "   the seam is straight on the land crowns (s = 0, ±100 ...) where panels are clipped.",
          f"4  Each downstream row sits {fmtv(S.SEAM_STEP, 1)} mm lower (section S-S): no upward step for the"
          " payload.",
          f"5  Longitudinal seams s = 0, ±{fmtv(S.X_FLAT)}: straight, same gap, sealant "
          f"{fmtv(S.SEAL_RECESS, 1)} below the surface."]
    notes_block(pg, 223.0, 106.0, "NOTES", nl, fs=5.6, lh=3.1)
    return fig


# ------------------------------------------------------------------------------------- SHEET 4
def sheet4_dome_grooves(G):
    fig, pg = new_sheet(4, "DETAIL C  (DOME & SIDE-WALL GROOVES)",
                        "DOME PLAN 2:1  \u00b7  D-D 5:1  \u00b7  G-G 2:1  \u00b7  WALL 1:10")
    d = G.domes()
    lc = 100.0
    cand = d[np.abs(d[:, 0] - lc) < 1e-6]
    yc = float(cand[np.argmin(np.abs(cand[:, 1] - 3000.0)), 1])
    hw = S.DOME_W / 2
    # ---------------- dome plan 2:1 (paper x = y, paper y = -(s - lc))
    pv = View(fig, (82.0, 233.0), 2.0, origin_model=(yc, 0.0))

    def TP(s, y):
        s, y = np.broadcast_arrays(np.asarray(s, float), np.asarray(y, float))
        return np.column_stack([y, -(s - lc)])

    yw0, yw1 = yc - 30.0, yc + 50.0
    yy = np.linspace(yw0, yw1, 200)
    wl_y = S.CH_PITCH - G.cw(yy)
    for sg in (-1.0, 1.0):
        pv.line(TP(lc + sg * wl_y / 2, yy), style="thin")
        if sg < 0:
            pv.text(TP(lc + sg * wl_y[0] / 2, yw0)[0], "land edge / channel", fs=FS_SMALL, dx=1.0, dy=1.0,
                    ha="left", va="bottom")
    pv.line(TP(np.full(2, lc), [yw0, yw1]), style="center")

    def ring(r2):
        t = np.linspace(-np.pi / 2, np.pi / 2, 90)
        sc = math.sqrt(r2)
        nose = np.column_stack([lc + hw * sc * np.sin(t), yc - S.DOME_L_NOSE * sc * np.cos(t)])
        tail = np.column_stack([lc + hw * sc * np.sin(t[::-1]), yc + S.DOME_L_TAIL * sc * np.cos(t[::-1])])
        P = np.vstack([nose, tail, nose[:1]])
        return TP(P[:, 0], P[:, 1])

    pv.line(ring(1.0), style="vis", z=4)
    for h in (1.0, 2.0, 3.0, 4.0):
        pv.line(ring(1.0 - math.sqrt(h / S.DOME_H)), style="thin", z=3)
    pv.cmark(TP(lc, yc)[0], size=2.5)
    # dims
    pv.dim(TP(lc + hw, yc - S.DOME_L_NOSE)[0], TP(lc + hw, yc)[0], orient="h",
           atP=pv.P(TP(lc + hw, yc)[0])[1] - 9.0, text=f"{fmtv(S.DOME_L_NOSE)} nose")
    pv.dim(TP(lc + hw, yc)[0], TP(lc + hw, yc + S.DOME_L_TAIL)[0], orient="h",
           atP=pv.P(TP(lc + hw, yc)[0])[1] - 9.0, text=f"{fmtv(S.DOME_L_TAIL)} tail")
    pv.dim(TP(lc - hw, yc)[0], TP(lc + hw, yc)[0], orient="v", atP=pv.P(TP(lc, yc - 29.0)[0])[0],
           text=f"{fmtv(S.DOME_W)} width", tpos="in")
    pv.dim(TP(lc - wl_y[-1] / 2, yw1)[0], TP(lc + wl_y[-1] / 2, yw1)[0], orient="v", atP=pv.P(TP(lc, yw1)[0])[0] + 4.0,
           text=f"land {fmtv(float(S.CH_PITCH - G.cw(yw1)), 1)}", tpos="in")
    pv.leader(TP(lc - 0.5 * hw * math.sqrt(1 - math.sqrt(2 / 5)), yc + 3)[0], (30.0, 26.0),
              "contours 1 mm (D_add = 1...4)", fs=FS_SMALL + 0.4)
    fa = pv.P(TP(lc - 16.0, yc - 27.0)[0])
    pv.pline([fa, fa + [16.0, 0.0]], style="thin")
    pv.arrow(fa + [16.0, 0.0], (1.0, 0.0))
    pv.ptext(fa + [8.0, 1.0], "flow +y", fs=FS_SMALL + 0.3, ha="center", va="bottom")
    pv.text(TP(lc - hw, yc - S.DOME_L_NOSE)[0], "blunt nose", fs=FS_SMALL + 0.3, dy=1.5, ha="center",
            va="bottom")
    pv.text(TP(lc - hw, yc + S.DOME_L_TAIL)[0], "streamlined tail", fs=FS_SMALL + 0.3, dy=1.5, ha="center",
            va="bottom")
    pv.cutplane(TP(lc, yc - 24.0)[0], TP(lc, yc + 44.0)[0], "D", (0.0, 1.0), fs=FS_VIEW)
    pg.ptext((22.0, 284.0), f"DOME PLAN  2:1  \u2014  typical dome (shown: land s = {fmtv(lc)}, y = {fmtv(yc)})",
             fs=FS_VIEW - 0.5, ha="left", va="top", weight="bold")

    # ---------------- dome elevation D-D (5:1), heights from the row surface level
    ev = View(fig, (160.0, 142.0), 5.0, origin_model=(yc, 0.0))
    ye0, ye1 = yc - 24.0, yc + 44.0
    ye = np.linspace(ye0, ye1, 1500)
    ze = G.floor(np.full_like(ye, lc), ye)
    zb = -3.0
    ev.hatch(np.vstack([np.column_stack([ye, ze]), [(ye1, zb), (ye0, zb)]]), angle=45.0, spacing=2.4)
    ev.line(np.column_stack([ye, ze]), style="vis", z=4)
    ev.breakline(ev.P((ye0 - 0.3, zb)), ev.P((ye1 + 0.3, zb)), amp=1.5)
    for sx in (ye0, ye1):
        ev.breakline(ev.P((sx, zb - 0.3)), ev.P((sx, S.CROWN_H + 0.5)), amp=1.2)
    ev.line(np.array([(ye0 - 2, 0.0), (ye1 + 2, 0.0)]), style="phantom", z=3)
    ev.text((ye1 + 2, 0.0), "row surface level", fs=FS_SMALL, dx=1.0, ha="left")
    ev.line(np.array([(yc - 30.0, S.CROWN_H), (ye1 + 2, S.CROWN_H)]), style="thin", z=3)
    ev.line(np.array([(yc, -1.0), (yc, S.CROWN_H + S.DOME_H + 2.0)]), style="center", z=3)
    ev.dim((yc + 8.0, S.CROWN_H), (yc + 8.0, S.CROWN_H + S.DOME_H), orient="v", atP=ev.P((yc + 8.0, 0))[0],
           ext=(False, False), text=f"{fmtv(S.DOME_H)} dome", tpos="in", bg=True)
    ev.pline([ev.P((yc, S.CROWN_H + S.DOME_H)), ev.P((yc + 9.0, S.CROWN_H + S.DOME_H))], style="dim")
    ev.dim((ye1 - 2.0, 0.0), (ye1 - 2.0, S.CROWN_H), orient="v", atP=ev.P((ye1 - 2.0, 0))[0], ext=(False, False),
           text=f"{fmtv(S.CROWN_H, 1)} crown", tpos="out2")
    ev.dim((yc - S.DOME_L_NOSE, S.CROWN_H), (yc, S.CROWN_H), orient="h", atP=ev.P((0, zb))[1] - 6.0,
           text=f"{fmtv(S.DOME_L_NOSE)} nose")
    ev.dim((yc, S.CROWN_H), (yc + S.DOME_L_TAIL, S.CROWN_H), orient="h", atP=ev.P((0, zb))[1] - 6.0,
           text=f"{fmtv(S.DOME_L_TAIL)} tail")
    ev.text((ye0, ze[0]), f"crowned land (centreline s = {fmtv(lc)})", fs=FS_SMALL + 0.3, dx=1.0, dy=1.4,
            ha="left", va="bottom")
    pg.ptext((22.0, 185.0), "SECTION D-D  5:1  \u2014  dome on the land centreline (heights from the row surface level)",
             fs=FS_VIEW - 0.5, ha="left", va="top", weight="bold")

    # ---------------- groove section G-G (2:1): q across groove, working face up
    gv = View(fig, (318.0, 252.0), 2.0)
    q0, q1 = -36.0, 36.0
    qq = np.linspace(q0, q1, 600)
    dq = -S.WG_DEPTH * np.cos(np.pi * qq / S.WG_W) ** 2 * (np.abs(qq) < S.WG_W / 2)
    tb = -S.T_FACE
    tw_ = 8.0
    gv.hatch(np.vstack([np.column_stack([qq, dq]), [(q1, tb), (q0, tb)]]), angle=45.0, spacing=2.4)
    gv.hatch(np.array([(q0, tb), (q1, tb), (q1, tb - tw_), (q0, tb - tw_)]), angle=-45.0, spacing=1.1)
    gv.line(np.column_stack([qq, dq]), style="vis", z=4)
    gv.line(np.array([(q0, tb), (q1, tb)]), style="vis", z=4)
    gv.line(np.array([(q0, tb - tw_), (q1, tb - tw_)]), style="vis", z=4)
    for sx in (q0, q1):
        gv.breakline(gv.P((sx, tb - tw_ - 0.4)), gv.P((sx, 1.0)), amp=1.2)
    gv.line(np.array([(0.0, tb + 2.0), (0.0, 4.0)]), style="center", z=3)
    gv.dim((-S.WG_W / 2, 0.0), (S.WG_W / 2, 0.0), orient="h", off=6.0, text=f"{fmtv(S.WG_W)} groove width")
    gv.line(np.array([(-6, -S.WG_DEPTH), (8, -S.WG_DEPTH)]), style="thin", z=3)
    gv.dim((6.0, 0.0), (6.0, -S.WG_DEPTH), orient="v", atP=gv.P((6.0, 0))[0], ext=(False, True),
           text=f"{fmtv(S.WG_DEPTH)}", tpos="out2")
    gv.dim((q0, 0.0), (q0, tb), orient="v", off=-5.0, text=f"{fmtv(S.T_FACE)}")
    gv.dim((-8.0, -S.WG_DEPTH), (-8.0, tb), orient="v", atP=gv.P((-8.0, 0))[0], ext=(False, False),
           text=f"{fmtv(S.T_FACE - S.WG_DEPTH)} min", tpos="in", bg=True)
    gv.leader((24.0, tb - tw_ / 2), (6.0, -8.0), "existing tray side wall,\nAR plate (not part of liner)",
              fs=FS_SMALL + 0.3)
    gv.text((q1, 0.0), "wall working face", fs=FS_SMALL, dx=1.5, dy=1.0, ha="left", va="bottom")
    gv.text((q1, 0.0), "\u2191 n_in (payload)", fs=FS_SMALL, dx=1.5, dy=-1.0, ha="left", va="top")
    gv.text((0.0, -S.WG_DEPTH), "cos\u00b2", fs=FS_SMALL, dy=-3.0, va="top", bg=True)
    pg.ptext((236.0, 284.0), "SECTION G-G  2:1  \u2014  side-wall groove, normal to its axis",
             fs=FS_VIEW - 0.5, ha="left", va="top", weight="bold")

    # ---------------- groove layout on LH wall (1:10), viewed from inside: y right, z up
    k10 = 0.1
    lv = View(fig, (30.0, 30.0), k10, origin_model=(100.0, 100.0))
    yL0, yL1 = 100.0, 1600.0
    lv.window(yL0, yL1, 100.0, S.H + 5.0, frame=False)
    a = math.radians(S.WG_ANGLE)
    ca, sa = math.cos(a), math.sin(a)
    for kk in range(0, 20):
        zeta = kk * S.WG_PITCH
        for off, stl, zr in ((0.0, "center", S.WG_Z_FADE), (-S.WG_W / 2, "thin", S.WG_Z_FADE),
                             (S.WG_W / 2, "thin", S.WG_Z_FADE)):
            zz = np.linspace(zr[0], zr[3], 50)
            yy = (zeta + off - zz * ca) / sa
            m = (yy >= S.WG_Y_FADE[0]) & (yy <= yL1)
            if m.sum() > 1:
                lv.line(np.column_stack([yy[m], zz[m]]), style=stl, z=2)
    # wall outline, front seam, suture T1, TL
    lv.line(np.array([(S.Y_FLOOR0, S.R), (S.Y_FLOOR0, S.H), (yL1 + 10, S.H)]), style="vis", z=4)
    lv.line(np.array([(yL0, S.R), (yL1 + 10, S.R)]), style="phantom", z=3)
    lv.line(np.array([(yL0, S.H), (S.Y_FLOOR0, S.H)]), style="thin", z=3)
    sc = G.seam(S.Y_SEAMS[0], -S.S_MAX, -S.S_WALL0)
    lv.line(np.column_stack([sc[:, 1], S.R + np.abs(sc[:, 0]) - S.S_WALL0]), style="seam", z=4)
    for zf in S.WG_Z_FADE:
        lv.line(np.array([(S.Y_FLOOR0, zf), (yL1, zf)]), style="phantom", z=1.5, color="0.35")
    lv.line(np.array([(S.WG_Y_FADE[1], S.R), (S.WG_Y_FADE[1], S.H)]), style="phantom", z=1.5, color="0.35")
    lv.clip = None
    lv.breakline(lv.P((yL1 + 10, S.R - 10)), lv.P((yL1 + 10, S.H + 10)), amp=1.3)
    # z ordinates (left)
    xo = lv.P((yL0, 0))[0] - 1.0
    for zl, lab in ((S.R, f"{fmtv(S.R)} TL"), (S.WG_Z_FADE[0], fmtv(S.WG_Z_FADE[0])),
                    (S.WG_Z_FADE[1], fmtv(S.WG_Z_FADE[1])), (S.WG_Z_FADE[2], fmtv(S.WG_Z_FADE[2])),
                    (S.WG_Z_FADE[3], fmtv(S.WG_Z_FADE[3])), (S.H, f"{fmtv(S.H)} H")):
        Pz = lv.P((yL0, zl))
        lv.ptext((xo, Pz[1]), lab, fs=FS_SMALL, ha="right", va="center")
    lv.ptext((xo, lv.P((0, S.H))[1] + 4.0), "z", fs=FS_SMALL + 0.5, ha="right", va="bottom", style="italic")
    def snap(z, ytarget):
        k_ = round((z * ca + ytarget * sa) / S.WG_PITCH)
        return np.array([(k_ * S.WG_PITCH - z * ca) / sa, z])
    nvec = np.array([sa, ca])
    # angle 12 deg
    pA = snap(560.0, 380.0)
    lv.pline([lv.P(pA), lv.P(pA + [330.0, 0.0])], style="dim")
    lv.angle(pA, -S.WG_ANGLE, 0.0, 28.0, f"{fmtv(S.WG_ANGLE)}°", tr=33.0, tang=-4.0)
    # pitch (normal to the grooves) between two centrelines
    p1 = snap(420.0, 900.0)
    lv.dim(p1, p1 + S.WG_PITCH * nvec, orient="al", off=0.0, text=f"{fmtv(S.WG_PITCH)} pitch",
           ext=(False, False), bg=True)
    # groove width
    c0 = snap(470.0, 1180.0)
    lv.dim(c0 - nvec * S.WG_W / 2, c0 + nvec * S.WG_W / 2, orient="al", off=0.0, text=f"{fmtv(S.WG_W)}",
           ext=(False, False), tpos="out2", bg=True)
    # section G-G marker
    cg = snap(330.0, 560.0)
    lv.cutplane(cg - nvec * 45.0, cg + nvec * 45.0, "G", (math.cos(-a), math.sin(-a)), fs=FS_VIEW - 1)
    lv.text((S.Y_FLOOR0, S.H), "front seam y = 150", fs=FS_SMALL, dx=1.0, dy=1.2, ha="left", va="bottom")
    lv.text((S.Y_SEAMS[0], S.H), f"seam T1 y = {fmtv(S.Y_SEAMS[0])}", fs=FS_SMALL, dy=1.2, va="bottom")
    lv.text((S.WG_Y_FADE[1], S.R), f"y-fade {fmtv(S.WG_Y_FADE[0])}-{fmtv(S.WG_Y_FADE[1])}", fs=FS_SMALL - 0.2,
            dx=1.0, dy=-1.2, ha="left", va="top")
    fa = lv.P((1100.0, S.R)) + np.array([0.0, -4.5])
    lv.pline([fa, fa + [18.0, 0.0]], style="thin")
    lv.arrow(fa + [18.0, 0.0], (1.0, 0.0))
    lv.ptext(fa + [-1.0, 0.0], "+y \u2192 tailgate", fs=FS_SMALL, ha="right", va="center")
    pg.ptext((22.0, 115.0), "LH SIDE WALL  1:10  \u2014  groove layout, viewed from inside (RH wall opposite hand)",
             fs=FS_VIEW - 0.5, ha="left", va="top", weight="bold")

    # ---------------- data table
    fm = G.fmetrics()
    fp = G.fasteners()
    tx, ty = 236.0, 115.0
    lines = [
        ("DOME (dung-beetle)", None),
        (f"D_add = {fmtv(S.DOME_H)}\u00b7(1 - r\u00b2)\u00b2,  r\u00b2 = (\u0394s/{fmtv(hw)})\u00b2 + "
         f"(\u0394y/L_y)\u00b2", ""),
        (f"L_y = {fmtv(S.DOME_L_NOSE)} upstream (nose), {fmtv(S.DOME_L_TAIL)} downstream (tail);  "
         f"W/H = {fmtv(S.DOME_W / S.DOME_H)}", ""),
        (f"pitch {fmtv(S.DOME_PITCH)} along y, odd lands staggered {fmtv(S.DOME_STAGGER)}; "
         f"first y {fmtv(S.DOME_Y_START)}, last \u2264 {fmtv(S.DOME_Y_END)}", ""),
        (f"no dome within {fmtv(S.DOME_SEAM_CLEAR)} of a seam; plug \u00d8{fmtv(S.FAST_PLUG_D)} replaces the "
         f"dome on every {S.FAST_LAND_EVERY}rd land", ""),
        (f"count {len(G.domes())} domes, {len(fp.get('main', []))} floor plugs"
         + (f";  coverage {fm['dome_coverage_inner_land_pct']:.1f} % of inner land"
            if 'dome_coverage_inner_land_pct' in fm else ""), ""),
        ("SIDE-WALL GROOVES", None),
        (f"{fmtv(S.WG_ANGLE)}\u00b0 below horizontal, descending toward the tailgate (+y)", ""),
        (f"pitch {fmtv(S.WG_PITCH)} normal to the grooves (= {S.WG_PITCH / math.cos(a):.1f} vertical, "
         f"{S.WG_PITCH / math.sin(a):.0f} along y),  width {fmtv(S.WG_W)},  depth {fmtv(S.WG_DEPTH)}", ""),
        (f"D = -{fmtv(S.WG_DEPTH)}\u00b7fade\u00b7cos\u00b2(\u03c0(\u03b6-\u03b6k)/{fmtv(S.WG_W)}),  "
         f"\u03b6 = z\u00b7cos a + y\u00b7sin a", ""),
        (f"fade: z {fmtv(S.WG_Z_FADE[0])}-{fmtv(S.WG_Z_FADE[1])} in, {fmtv(S.WG_Z_FADE[2])}-"
         f"{fmtv(S.WG_Z_FADE[3])} out;  y {fmtv(S.WG_Y_FADE[0])}-{fmtv(S.WG_Y_FADE[1])} in", ""),
        (f"side panels: UHMWPE {fmtv(S.T_FACE)} only, bolted to the existing tray wall", ""),
    ]
    yy = ty
    for txt, kind in lines:
        if kind is None:
            pg.ptext((tx, yy), txt, fs=FS_LABEL - 0.3, ha="left", va="top", weight="bold")
            yy -= 4.0
        else:
            pg.ptext((tx + 1.5, yy), txt, fs=FS_SMALL + 0.2, ha="left", va="top")
            yy -= 3.45
    return fig


# ===================================================================================== main
SHEETS = [sheet1_plan, sheet2_sections, sheet3_suture, sheet4_dome_grooves]


def build_all(out_dir=OUT_DIR, wait=0.0, sheets=None):
    os.makedirs(out_dir, exist_ok=True)
    F, U = load_modules(max_wait=wait)
    G = Geo(F, U)
    print(f"[drawings] features: {G.src_f}; suture: {G.src_u}")
    paths = []
    figs = []
    for i, fn in enumerate(SHEETS):
        if sheets and (i + 1) not in sheets:
            continue
        fig = fn(G)
        p = os.path.join(out_dir, SHEET_FILES[i])
        fig.savefig(p, dpi=DPI)
        paths.append(p)
        figs.append(fig)
        print("[drawings] wrote", p)
    if not sheets or len(figs) == len(SHEETS):
        pdf = os.path.join(out_dir, PDF_NAME)
        with PdfPages(pdf, metadata={"Title": "NOVEXIS Hydro-Shed Liner drawings", "Author": "liner/drawings.py",
                                     "Subject": "Biomimetic dump-truck tray liner"}) as pp:
            for fig in figs:
                pp.savefig(fig)
        paths.append(pdf)
        print("[drawings] wrote", pdf)
    for fig in figs:
        plt.close(fig)
    return paths


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--wait", type=float, default=0.0, help="seconds to keep retrying the module imports")
    ap.add_argument("--sheets", type=int, nargs="*", default=None, help="subset of sheets (PNG only)")
    ap.add_argument("--out", default=OUT_DIR)
    a = ap.parse_args(argv)
    build_all(a.out, a.wait, a.sheets)


if __name__ == "__main__":
    main()
