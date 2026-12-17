"""
NOVEXIS Hydro-Shed liner -- QA (owner: QA agent).

analytic_report()                 -> dict   pure numpy (liner.spec + liner.features + liner.suture)
mesh_report(collection=...)       -> dict   Blender only (bpy / bmesh / mathutils imported lazily)
write_reports(out_dir, mesh=True) -> (json_path, md_path)   qa_report.json + qa_report.md

Everything analytic is in millimetres (body frame, see spec.py). The Blender mesh is in metres
(world = body frame * spec.MM); mesh_report converts back to mm for every geometric comparison.

Run outside Blender:  python -m liner.qa      (writes the analytic-only report to the project root)
"""
import json
import math
import os
import time
import traceback

import numpy as np

from liner import spec as S

CARRYBACK_T_PER_CYCLE = 0.4      # t of carry-back per haul cycle (pitch deck figure, per QA brief)
DOME_EPS = 0.01                  # mm: dome-term threshold for coverage
SEAM_STEP_MAX = 0.2              # mm: allowed deviation from the expected working-surface step across a seam
DEGENERATE_AREA_M2 = 1e-10       # m^2
RHO_PU_DEFAULT = 1150.0          # kg/m^3 PU sealant (used if spec has no RHO_PU)
PREV_T_BACK_FLOOR = 6.0          # pre-review AR carrier thickness: only to quantify intent 6 ("saves ~0.5 t")


def _lands():
    """Inner-land centres (19), index j counted from the left. Evaluated at call time (spec reloads)."""
    return [0.5 * (S.CH_CENTERS[i] + S.CH_CENTERS[i + 1]) for i in range(len(S.CH_CENTERS) - 1)]


def _seam_step():
    return float(getattr(S, "SEAM_STEP", 0.0))


def _row_of_y(y):
    """Row index r (1..4) of the floor/side panels for nominal y (ignores the suture tab shapes)."""
    return np.searchsorted(np.asarray(S.Y_SEAMS, float), np.asarray(y, float), side="right") + 1


def _row_offset(y):
    return -_seam_step() * _row_of_y(y)


def _reload_spec():
    import importlib
    try:
        importlib.reload(S)
    except Exception:
        pass


# =====================================================================================  small helpers
def _imp(name):
    """Import liner.<name> fresh (reload so a long-lived Blender session sees edits). None if it fails."""
    import importlib
    try:
        mod = importlib.import_module("liner." + name)
        return importlib.reload(mod)
    except Exception:
        return None


def _bc(*arrs):
    return [np.asarray(a, dtype=float) for a in np.broadcast_arrays(*[np.asarray(x, dtype=float) for x in arrs])]


def _f(fn, *arrs):
    """Call a vectorised field fn on broadcast float arrays, return a float array of the broadcast shape."""
    a = _bc(*arrs)
    shape = a[0].shape
    out = fn(*[x.ravel() for x in a])
    out = np.asarray(out, dtype=float)
    if out.size == 1 and len(a[0].ravel()) != 1:
        out = np.full(len(a[0].ravel()), float(out))
    return out.reshape(shape)


def _fl(x):
    try:
        v = float(x)
    except Exception:
        return x
    return None if not math.isfinite(v) else v


def _r(x, nd=4):
    v = _fl(x)
    return round(v, nd) if isinstance(v, float) else v


def _ramp_y(y):
    t = np.clip((np.asarray(y, float) - S.Y_FLOOR0) / S.FLOOR_FADE_IN, 0.0, 1.0)
    return np.sin(0.5 * np.pi * t) ** 2


def _w_spec(y):
    return S.CH_W_FRONT + (S.CH_W_REAR - S.CH_W_FRONT) * (np.asarray(y, float) - S.Y_FLOOR0) / (S.L - S.Y_FLOOR0)


def _smooth01(t):
    return np.sin(0.5 * np.pi * np.clip(t, 0.0, 1.0)) ** 2


def _fade4(z, f4):
    z0, z1, z2, z3 = f4
    z = np.asarray(z, float)
    up = _smooth01((z - z0) / (z1 - z0))
    dn = _smooth01((z3 - z) / (z3 - z2))
    return np.where(z < z0, 0.0, np.where(z > z3, 0.0, np.minimum(up, dn)))


def _floor_base_spec(s, y):
    """Channels + crowns straight from the spec.py formulas (no domes)."""
    s, y = _bc(s, y)
    w = _w_spec(y)
    r = _ramp_y(y)
    D = np.zeros_like(s)
    for c in S.CH_CENTERS:
        u = s - c
        m = np.abs(u) < 0.5 * w
        D[m] -= S.CH_DEPTH * r[m] * np.cos(np.pi * u[m] / w[m]) ** 2
    wl = S.CH_PITCH - w
    for lc in _lands():
        u = s - lc
        m = np.abs(u) < 0.5 * wl
        D[m] += S.CROWN_H * r[m] * np.cos(np.pi * u[m] / wl[m]) ** 2
    D[np.abs(s) > S.X_FLAT] = 0.0
    return D


def _dome_centers_spec():
    """Dome LATTICE sites from the spec rules (seam clearance, DOME_SKIP_LANDS), before fastener sites
    are removed (each floor plug replaces one dome)."""
    out = []
    skip = set(int(j) for j in getattr(S, "DOME_SKIP_LANDS", ()))
    for j, lc in enumerate(_lands()):
        if j in skip:
            continue
        yc = S.DOME_Y_START + (S.DOME_STAGGER if j % 2 else 0.0)
        while yc <= S.DOME_Y_END + 1e-9:
            if min(abs(yc - ys) for ys in S.Y_SEAMS) >= S.DOME_SEAM_CLEAR:
                out.append((lc, yc))
            yc += S.DOME_PITCH
    return np.array(out, float).reshape(-1, 2)


def _dome_term_spec(s, y, centers):
    """Sum of DOME_H*(1-r2)^2 over the given dome centres (spec formula). Vectorised per land."""
    s, y = _bc(s, y)
    out = np.zeros_like(s)
    if len(centers) == 0:
        return out
    lcs = np.round(centers[:, 0], 6)
    for lc in np.unique(lcs):
        m = np.abs(s - lc) < 0.5 * S.DOME_W
        if not m.any():
            continue
        ycs = np.sort(centers[lcs == lc, 1])
        ss, yy = s[m], y[m]
        idx = np.searchsorted(ycs, yy + S.DOME_L_NOSE, side="left") - 1
        ok = idx >= 0
        yc = np.where(ok, ycs[np.clip(idx, 0, len(ycs) - 1)], -1e9)
        ly = np.where(yy < yc, S.DOME_L_NOSE, S.DOME_L_TAIL)
        r2 = ((ss - lc) / (0.5 * S.DOME_W)) ** 2 + ((yy - yc) / ly) ** 2
        val = np.where(ok & (r2 < 1.0), S.DOME_H * (1.0 - np.minimum(r2, 1.0)) ** 2, 0.0)
        out[m] += val
    return out


def _wall_disp_spec(z, y):
    z, y = _bc(z, y)
    a = math.radians(S.WG_ANGLE)
    zeta = z * math.cos(a) + y * math.sin(a)
    k = np.round(zeta / S.WG_PITCH)
    u = zeta - k * S.WG_PITCH
    fade = _fade4(z, S.WG_Z_FADE) * _smooth01((y - S.WG_Y_FADE[0]) / (S.WG_Y_FADE[1] - S.WG_Y_FADE[0]))
    return np.where(np.abs(u) < 0.5 * S.WG_W, -S.WG_DEPTH * fade * np.cos(np.pi * u / S.WG_W) ** 2, 0.0)


def _head_disp_spec(x, z):
    x, z = _bc(x, z)
    fade = _fade4(z, S.HB_Z_FADE)
    D = np.zeros_like(x)
    for c in S.HB_CH_CENTERS:
        u = x - c
        m = np.abs(u) < 0.5 * S.HB_CH_W
        D[m] -= S.HB_CH_DEPTH * fade[m] * np.cos(np.pi * u[m] / S.HB_CH_W) ** 2
    return D


def _pt_poly_dist(P, Q, chunk=256, pad=20.0):
    """Distance from each point P (n,2) to the polyline Q (m,2). Segments are pruned per chunk of points by
    bounding boxes grown by `pad`; points whose pruned distance exceeds pad are recomputed against all segments."""
    P = np.asarray(P, float)
    Q = np.asarray(Q, float)
    A = Q[:-1]
    AB = Q[1:] - A
    L2 = (AB ** 2).sum(1)
    L2[L2 == 0] = 1e-30
    lo = np.minimum(Q[:-1], Q[1:])
    hi = np.maximum(Q[:-1], Q[1:])

    def brute(p, sel):
        a, ab, l2 = A[sel], AB[sel], L2[sel]
        tt = np.clip(((p[:, None, :] - a) * ab).sum(-1) / l2, 0.0, 1.0)
        d = p[:, None, :] - (a + tt[..., None] * ab)
        return np.sqrt((d ** 2).sum(-1).min(1))

    out = np.empty(len(P))
    allsel = np.arange(len(A))
    for i in range(0, len(P), chunk):
        p = P[i:i + chunk]
        bmin, bmax = p.min(0) - pad, p.max(0) + pad
        sel = np.nonzero(np.all(hi >= bmin, 1) & np.all(lo <= bmax, 1))[0]
        if len(sel) == 0:
            out[i:i + chunk] = brute(p, allsel)
            continue
        d = brute(p, sel)
        far = d > pad
        if far.any():
            d[far] = brute(p[far], allsel)
        out[i:i + chunk] = d
    return out


def _ellipse_boundary(lc, yc, n=360):
    th = np.linspace(0, 2 * np.pi, n, endpoint=False)
    s = lc + 0.5 * S.DOME_W * np.cos(th)
    sy = np.sin(th)
    y = yc + np.where(sy < 0, S.DOME_L_NOSE, S.DOME_L_TAIL) * sy
    return np.stack([s, y], 1)


def _local_minima_centres(x, D, thresh):
    """Centroids (D-weighted) of connected runs where D < thresh."""
    m = D < thresh
    if not m.any():
        return np.array([])
    dm = np.diff(m.astype(np.int8))
    starts = list(np.where(dm == 1)[0] + 1)
    ends = list(np.where(dm == -1)[0] + 1)
    if m[0]:
        starts = [0] + starts
    if m[-1]:
        ends = ends + [len(m)]
    out = []
    for a, b in zip(starts, ends):
        wgt = -D[a:b]
        out.append(float((x[a:b] * wgt).sum() / wgt.sum()))
    return np.array(out)


# --------------------------------------------------------------- U-curve / patch maps (INTERFACES.md)
def _ucurve(s):
    s = np.asarray(s, float)
    sg = np.where(s < 0, -1.0, 1.0)
    a = np.abs(s)
    b = np.clip((a - S.X_FLAT) / S.R, 0.0, 0.5 * np.pi)
    zwall = S.R + a - S.S_WALL0
    floor = a <= S.X_FLAT
    wall = a >= S.S_WALL0
    corex = np.where(floor, s, sg * S.X_FLAT)
    corez = np.where(wall, zwall, S.R)
    mx = np.where(floor, 0.0, np.where(wall, sg, sg * np.sin(b)))
    mz = np.where(floor, -1.0, np.where(wall, 0.0, -np.cos(b)))
    return corex, corez, mx, mz


def _main_S_n(s, y):
    s, y = _bc(s, y)
    cx, cz, mx, mz = _ucurve(s)
    Sx, Sz = cx + S.R * mx, cz + S.R * mz
    P = np.stack([Sx, y, Sz], -1)
    n = np.stack([-mx, np.zeros_like(mx), -mz], -1)
    return P, n


def _roll_S_n(s, phi):
    s, phi = _bc(s, phi)
    cx, cz, mx, mz = _ucurve(s)
    c, sn = np.cos(phi), np.sin(phi)
    v = np.stack([c * mx, -sn, c * mz], -1)
    core = np.stack([cx, np.full_like(cx, S.R), cz], -1)
    return core + S.R * v, -v


def _head_S_n(x, z):
    x, z = _bc(x, z)
    P = np.stack([x, np.zeros_like(x), z], -1)
    n = np.zeros_like(P)
    n[..., 1] = 1.0
    return P, n


# =====================================================================================  analytic report
def analytic_report():
    t0 = time.time()
    _reload_spec()
    F = _imp("features")
    SU = _imp("suture")
    rep = {"meta": {"spec": "liner/spec.py", "features_loaded": F is not None, "suture_loaded": SU is not None,
                    "units": "mm, deg"},
           "errors": {}, "warnings": [], "info": []}
    ctx = {}

    def run(name, fn):
        try:
            rep[name] = fn()
        except Exception:
            rep["errors"][name] = traceback.format_exc(limit=6)

    if F is not None:
        run("feature_fidelity", lambda: _sec_fidelity(F, ctx))
        run("channels", lambda: _sec_channels(F, ctx))
        run("crowns", lambda: _sec_crowns(F, ctx))
        run("domes", lambda: _sec_domes(F, SU, ctx, rep))
        run("thickness", lambda: _sec_thickness(F, ctx))
        run("wall_grooves", lambda: _sec_wall(F, ctx))
        run("headboard", lambda: _sec_head(F, ctx))
        run("continuity", lambda: _sec_continuity(F, ctx))
        run("mass_estimate", lambda: _sec_mass(F, SU, ctx))
    else:
        rep["errors"]["features"] = "liner.features could not be imported"
    if SU is not None:
        run("seams", lambda: _sec_seams(SU, ctx))
    else:
        rep["errors"]["suture"] = "liner.suture could not be imported"
    if F is not None:
        run("fasteners", lambda: _sec_fasteners(F, SU, ctx))
    rep["checklist"] = _checklist(rep, ctx)
    rep["meta"]["seconds"] = round(time.time() - t0, 2)
    return rep


# ---------------------------------------------------------------- sections
def _sec_fidelity(F, ctx):
    """features vs an independent spec-formula implementation (random samples)."""
    rng = np.random.default_rng(1)
    out = {}
    cen = np.asarray(F.dome_centers(), float).reshape(-1, 2) if hasattr(F, "dome_centers") else _dome_centers_spec()
    ctx["dome_centers"] = cen
    n = 200000
    s = rng.uniform(-S.X_FLAT, S.X_FLAT, n)
    y = rng.uniform(S.Y_FLOOR0, S.L, n)
    # extra points concentrated on domes
    k = rng.integers(0, max(len(cen), 1), 100000)
    if len(cen):
        s = np.concatenate([s, cen[k, 0] + rng.uniform(-11, 11, len(k))])
        y = np.concatenate([y, cen[k, 1] + rng.uniform(-22, 42, len(k))])
    Df = _f(F.floor_disp, s, y)
    Ds = _floor_base_spec(s, y) + _dome_term_spec(s, y, cen)
    out["floor_disp_vs_spec_formula_max_abs_mm"] = _r(np.abs(Df - Ds).max(), 9)
    ctx["floor_matches_spec"] = bool(np.abs(Df - Ds).max() < 1e-6)
    zz = rng.uniform(S.R, S.H, n)
    yy = rng.uniform(S.Y_FLOOR0, S.L, n)
    if hasattr(F, "wall_disp"):
        out["wall_disp_vs_spec_formula_max_abs_mm"] = _r(np.abs(_f(F.wall_disp, zz, yy) - _wall_disp_spec(zz, yy)).max(), 9)
    xx = rng.uniform(-S.X_FLAT, S.X_FLAT, n)
    if hasattr(F, "head_disp"):
        out["head_disp_vs_spec_formula_max_abs_mm"] = _r(np.abs(_f(F.head_disp, xx, zz) - _head_disp_spec(xx, zz)).max(), 9)
    if hasattr(F, "main_disp"):
        # dispatch consistency: floor / cove / wall
        sm = rng.uniform(-S.S_MAX, S.S_MAX, n)
        Dm = _f(F.main_disp, sm, yy)
        a = np.abs(sm)
        ref = np.where(a <= S.X_FLAT, _f(F.floor_disp, np.clip(sm, -S.X_FLAT, S.X_FLAT), yy),
                       np.where(a >= S.S_WALL0, _f(F.wall_disp, S.R + a - S.S_WALL0, yy), 0.0))
        out["main_disp_dispatch_max_abs_mm"] = _r(np.abs(Dm - ref).max(), 9)
    out["note"] = "spec formulas re-implemented independently in qa.py; ~1e-12 means features == spec"
    return out


def _sec_channels(F, ctx):
    h = 0.01
    s = np.arange(-S.X_FLAT, S.X_FLAT + 0.5 * h, h)
    y_fe = S.Y_FLOOR0 + S.FLOOR_FADE_IN
    out = {"y_fade_end": y_fe}
    wfn = (lambda y: _f(F.channel_width, y)) if hasattr(F, "channel_width") else _w_spec
    for key, yv in (("y_fade_end", y_fe), ("y_tailgate", S.L)):
        D = _f(F.floor_disp, s, yv)
        g = np.gradient(D, h)
        w = float(wfn(np.array([yv]))[0])
        chm = np.zeros_like(s, bool)
        for c in S.CH_CENTERS:
            chm |= np.abs(s - c) < 0.5 * w
        widths, depths, cents = [], [], []
        for c in S.CH_CENTERS:
            m = (np.abs(s - c) < 0.5 * S.CH_PITCH - 1) & (D < -1e-9)
            ss = s[m]
            widths.append(ss.max() - ss.min() + h if len(ss) else 0.0)
            depths.append(-D[np.abs(s - c) < 0.5 * S.CH_PITCH - 1].min())
            cm = (np.abs(s - c) < 0.5 * S.CH_PITCH - 1) & (D < 0)
            cents.append(float((s[cm] * -D[cm]).sum() / max(-D[cm].sum(), 1e-30)) - c)
        r = float(_ramp_y(yv))
        out[key] = {
            "y": yv, "width_fn_mm": _r(w), "width_measured_mm_min": _r(min(widths), 3),
            "width_measured_mm_max": _r(max(widths), 3), "depth_mm_min": _r(min(depths), 6),
            "depth_mm_max": _r(max(depths), 6),
            "wall_max_slope_deg": _r(math.degrees(math.atan(np.abs(g[chm]).max())), 3),
            "wall_max_slope_deg_analytic": _r(math.degrees(math.atan(S.CH_DEPTH * r * math.pi / w)), 3),
            "centre_offset_mm_max": _r(max(abs(c) for c in cents), 6),
        }
    wf = float(wfn(np.array([S.Y_FLOOR0]))[0])
    wr = float(wfn(np.array([S.L]))[0])
    out["width_front_mm"] = _r(wf)
    out["width_rear_mm"] = _r(wr)
    out["taper_ratio"] = _r(wr / wf, 4)
    out["taper_ratio_measured"] = _r(out["y_tailgate"]["width_measured_mm_max"] / out["y_fade_end"]["width_measured_mm_max"]
                                     * (float(wfn(np.array([y_fe]))[0]) / wf), 4)
    out["wall_draft_deg_each_side"] = _r(math.degrees(math.atan(0.5 * (wr - wf) / (S.L - S.Y_FLOOR0))), 4)
    yy = np.linspace(S.Y_FLOOR0, S.L, 20001)
    wy = wfn(yy)
    out["width_monotonic_increasing"] = bool(np.all(np.diff(wy) >= -1e-12))
    out["width_vs_spec_linear_max_abs_mm"] = _r(np.abs(wy - _w_spec(yy)).max(), 9)
    # open-area fraction
    floor_area = 2 * S.X_FLAT * (S.L - S.Y_FLOOR0)
    out["open_area_fraction_footprint"] = _r(S.CH_N * np.trapezoid(wy, yy) / floor_area, 4)
    sg = np.arange(-S.X_FLAT + 0.25, S.X_FLAT, 0.5)
    ygr = np.arange(S.Y_FLOOR0 + 2.5, S.L, 10.0)
    cnt = 0
    for i in range(0, len(ygr), 50):
        Dg = _f(F.floor_disp, sg[None, :], ygr[i:i + 50, None])
        cnt += int((Dg < -DOME_EPS).sum())
    out["open_area_fraction_numeric_D<-0.01mm"] = _r(cnt / (len(sg) * len(ygr)), 4)
    # channels parallel to flow: centre drift along y, depth constancy along the channel floor
    yd = np.linspace(y_fe, S.L, 41)
    drift = 0.0
    hh = 0.01
    for c in S.CH_CENTERS:
        ss = np.arange(c - 40, c + 40 + 0.5 * hh, hh)
        Dg = _f(F.floor_disp, ss[None, :], yd[:, None])
        wgt = np.where(Dg < 0, -Dg, 0.0)
        cc = (wgt * ss[None, :]).sum(1) / np.maximum(wgt.sum(1), 1e-30)
        drift = max(drift, float(np.abs(cc - c).max()))
    ya = np.arange(y_fe, S.L + 0.25, 0.5)
    Dc = _f(F.floor_disp, np.array(S.CH_CENTERS)[:, None], ya[None, :])
    out["parallel_to_flow"] = {
        "centre_drift_mm_max": _r(drift, 6),
        "centre_drift_angle_deg": _r(math.degrees(math.atan(drift / (S.L - y_fe))), 6),
        "floor_depth_variation_along_y_mm": _r(Dc.max() - Dc.min(), 9),
    }
    out["tailgate_runout"] = {
        "depth_at_y=L_min_mm": _r(-Dc[:, -1].max(), 6),
        "depth_at_y=L_max_mm": _r(-Dc[:, -1].min(), 6),
        "open": bool(np.all(np.abs(Dc[:, -1] + S.CH_DEPTH) < 1e-6)),
    }
    # no upward-facing shoulder: inside every channel footprint the surface never rises going +y;
    # beyond the fade-in the dome-free lands never rise either (crowns narrow as channels widen)
    dome_fn = getattr(F, "dome_add", None)
    sg2 = np.arange(-S.X_FLAT, S.X_FLAT + 0.01, 0.25)
    rise_ch, rise_land_full, rise_fade = -np.inf, -np.inf, -np.inf
    for yv in np.arange(S.Y_FLOOR0, S.L - 1.0, 25.0):
        yy2 = np.array([yv, yv + 1.0])
        Db = _f(F.floor_disp, sg2[None, :], yy2[:, None])
        if dome_fn is not None:
            Db = Db - _f(dome_fn, sg2[None, :], yy2[:, None])
        dr = Db[1] - Db[0]
        wv = float(wfn(np.array([yv]))[0])
        inch = np.min(np.abs(sg2[:, None] - np.array(S.CH_CENTERS)[None, :]), 1) < 0.5 * wv
        rise_ch = max(rise_ch, float(dr[inch].max()))
        if yv >= y_fe:
            rise_land_full = max(rise_land_full, float(dr[~inch].max()))
        else:
            rise_fade = max(rise_fade, float(dr[~inch].max()))
    out["no_upward_shoulder"] = {
        "channel_max_rise_per_mm_along_+y": _r(rise_ch, 9),
        "land_max_rise_per_mm_along_+y_beyond_fade_in": _r(rise_land_full, 9),
        "crown_fade_in_max_slope_deg": _r(math.degrees(math.atan(max(rise_fade, 0.0))), 3),
        "ok": bool(rise_ch <= 1e-9 and rise_land_full <= 1e-9),
        "domes_removed_with": "features.dome_add" if dome_fn is not None else "not removed",
        "note": "only rise: crowns ramping in over the first FLOOR_FADE_IN mm (gentle, outside the channels)"}
    ctx["channels"] = out
    return out


def _sec_crowns(F, ctx):
    h = 0.01
    s = np.arange(-S.X_FLAT, S.X_FLAT + 0.5 * h, h)
    out = {}
    wfn = (lambda y: _f(F.channel_width, y)) if hasattr(F, "channel_width") else _w_spec
    ok_all = True
    for key, yv in (("y_fade_end", S.Y_FLOOR0 + S.FLOOR_FADE_IN), ("y_tailgate", S.L)):
        D = _f(F.floor_disp, s, yv)
        g = np.gradient(D, h)
        w = float(wfn(np.array([yv]))[0])
        wl = S.CH_PITCH - w
        lm = np.zeros_like(s, bool)
        heights, mono_bad = [], 0
        for lc in _lands():
            m = np.abs(s - lc) < 0.5 * wl
            lm |= m
            heights.append(float(D[np.argmin(np.abs(s - lc))]))
            right = m & (s > lc + h)
            left = m & (s < lc - h)
            mono_bad += int((g[right] > 1e-9).sum() + (g[left] < -1e-9).sum())
        outer = np.abs(s) > (S.CH_CENTERS[-1] + 0.5 * w + h)
        out[key] = {
            "y": yv, "land_width_mm": _r(wl), "crown_height_mm_min": _r(min(heights), 6),
            "crown_height_mm_max": _r(max(heights), 6),
            "crown_max_slope_deg": _r(math.degrees(math.atan(np.abs(g[lm]).max())), 3),
            "crown_max_slope_deg_analytic": _r(math.degrees(math.atan(S.CROWN_H * math.pi / wl)), 3),
            "non_monotonic_samples": mono_bad,
            "outer_strip_max_abs_D_mm": _r(np.abs(D[outer]).max() if outer.any() else 0.0, 9),
        }
        ok_all &= (abs(min(heights) - S.CROWN_H) < 1e-6 and abs(max(heights) - S.CROWN_H) < 1e-6 and mono_bad == 0)
    out["crowned_ok"] = bool(ok_all)
    out["crown_max_slope_deg"] = max(out["y_fade_end"]["crown_max_slope_deg"], out["y_tailgate"]["crown_max_slope_deg"])
    ctx["crowns"] = out
    return out


def _sec_domes(F, SU, ctx, rep):
    out = {}
    cen = ctx.get("dome_centers")
    if cen is None:
        cen = np.asarray(F.dome_centers(), float).reshape(-1, 2)
        ctx["dome_centers"] = cen
    ref = _dome_centers_spec()
    out["count"] = int(len(cen))
    out["lattice_sites_spec_rules"] = int(len(ref))
    # each floor plug replaces one dome: domes + floor plug sites must equal the spec lattice
    try:
        fpm = np.asarray(F.fastener_positions().get("main", np.zeros((0, 2))), float).reshape(-1, 2)
        fpf = fpm[np.abs(fpm[:, 0]) <= S.X_FLAT]
    except Exception:
        fpf = np.zeros((0, 2))
    out["floor_plug_sites"] = int(len(fpf))
    allp = np.vstack([cen, fpf]) if len(fpf) else cen
    if len(ref) and len(allp):
        d1 = np.sqrt(((allp[:, None, :] - ref[None, :, :]) ** 2).sum(-1)).min(1) if len(allp) * len(ref) < 4e7 else None
        d2 = np.sqrt(((ref[:, None, :] - allp[None, :, :]) ** 2).sum(-1)).min(1) if d1 is not None else None
        if d1 is not None:
            out["domes_plus_plugs_vs_lattice_max_mismatch_mm"] = _r(max(d1.max(), d2.max()), 6)
            out["domes_plus_plugs_equal_lattice"] = bool(len(allp) == len(ref) and max(d1.max(), d2.max()) < 1e-6)
        if len(fpf):
            dd = np.sqrt(((fpf[:, None, :] - cen[None, :, :]) ** 2).sum(-1)).min(1)
            out["plug_site_to_nearest_dome_centre_mm_min"] = _r(dd.min(), 3)
    lcs = np.round(cen[:, 0], 6)
    land_dev = np.abs(cen[:, 0][:, None] - np.array(_lands())[None, :]).min(1)
    out["centre_off_land_crown_mm_max"] = _r(land_dev.max(), 6)
    out["lands_with_domes"] = int(len(np.unique(lcs)))
    out["skipped_lands"] = list(getattr(S, "DOME_SKIP_LANDS", ()))
    out["y_range"] = [_r(cen[:, 1].min()), _r(cen[:, 1].max())]
    if len(cen):
        out["seam_y_clearance_of_centres_min_mm"] = _r(np.abs(cen[:, 1][:, None] - np.array(S.Y_SEAMS)[None, :]).min(), 3)
    # dome term: features.dome_add if exposed, else spec formula on features.dome_centers()
    if hasattr(F, "dome_add"):
        out["dome_term_source"] = "features.dome_add"

        def dome_term(s_, y_):
            return _f(F.dome_add, s_, y_)
        rng = np.random.default_rng(3)
        k = rng.integers(0, len(cen), 50000)
        ss_ = cen[k, 0] + rng.uniform(-11, 11, len(k))
        yy_ = cen[k, 1] + rng.uniform(-22, 42, len(k))
        out["dome_add_vs_spec_formula_max_abs_mm"] = _r(np.abs(dome_term(ss_, yy_) - _dome_term_spec(ss_, yy_, cen)).max(), 9)
    else:
        out["dome_term_source"] = "spec formula on features.dome_centers() (features exposes no dome-only field)"

        def dome_term(s_, y_):
            return _dome_term_spec(s_, y_, cen)
    wfn = (lambda y: _f(F.channel_width, y)) if hasattr(F, "channel_width") else _w_spec
    # coverage on a fine grid: strips around each land crown (domes are 20 mm wide)
    h = 0.5
    ygrid = np.arange(S.Y_FLOOR0 + 0.5 * h, S.L, h)
    dome_cells = 0
    peak = 0.0
    for lc in np.unique(lcs):
        ss = np.arange(lc - 0.5 * S.DOME_W - 2 + 0.5 * h, lc + 0.5 * S.DOME_W + 2, h)
        for i in range(0, len(ygrid), 4000):
            yy = ygrid[i:i + 4000]
            T = dome_term(ss[None, :], yy[:, None])
            dome_cells += int((T > DOME_EPS).sum())
            peak = max(peak, float(T.max()))
    dome_area = dome_cells * h * h
    yy = np.linspace(S.Y_FLOOR0, S.L, 20001)
    land_area = len(_lands()) * np.trapezoid(S.CH_PITCH - wfn(yy), yy)
    floor_area = 2 * S.X_FLAT * (S.L - S.Y_FLOOR0)
    out["dome_area_mm2"] = _r(dome_area, 1)
    out["dome_area_analytic_r2<1_mm2"] = _r(len(cen) * math.pi * 0.5 * S.DOME_W * 0.5 * (S.DOME_L_NOSE + S.DOME_L_TAIL), 1)
    out["inner_land_area_mm2"] = _r(land_area, 1)
    out["floor_area_mm2"] = _r(floor_area, 1)
    out["coverage_pct_of_inner_land"] = _r(100 * dome_area / land_area, 3)
    out["coverage_pct_of_floor"] = _r(100 * dome_area / floor_area, 3)
    out["coverage_grid_mm"] = h
    out["peak_dome_term_mm"] = _r(peak, 6)
    # local coverage on dome-carrying lands in a seam-free band (row 2 interior, 100 mm from each seam)
    yb0, yb1 = S.ROWS_Y[2 - 1] + 100.0, S.ROWS_Y[2] - 100.0
    yb = np.arange(yb0 + 0.5 * h, yb1, h)
    cells = 0
    larea = 0.0
    for lc in np.unique(lcs):
        ss = np.arange(lc - 0.5 * S.DOME_W - 2 + 0.5 * h, lc + 0.5 * S.DOME_W + 2, h)
        for i in range(0, len(yb), 4000):
            cells += int((dome_term(ss[None, :], yb[i:i + 4000, None]) > DOME_EPS).sum())
        larea += np.trapezoid(S.CH_PITCH - wfn(yb), yb)
    out["coverage_pct_local_dome_lands_y=%.0f..%.0f" % (yb0, yb1)] = _r(100 * cells * h * h / larea, 3)
    out["coverage_pct_local"] = _r(100 * cells * h * h / larea, 3)
    # shape: width / height / length from the dome term around one dome
    lc0, yc0 = cen[len(cen) // 2]
    hs = 0.005
    ss = np.arange(lc0 - 15, lc0 + 15, hs)
    Ts = dome_term(ss, np.full_like(ss, yc0))
    ys_ = np.arange(yc0 - 30, yc0 + 50, hs)
    Ty = dome_term(np.full_like(ys_, lc0), ys_)
    wid = (ss[Ts > 1e-9].max() - ss[Ts > 1e-9].min() + hs) if (Ts > 1e-9).any() else 0.0
    ln = (ys_[Ty > 1e-9].max() - ys_[Ty > 1e-9].min() + hs) if (Ty > 1e-9).any() else 0.0
    hgt = float(Ts.max())
    out["measured_width_mm"] = _r(wid, 3)
    out["measured_height_mm"] = _r(hgt, 4)
    out["measured_length_mm"] = _r(ln, 3)
    out["width_height_ratio"] = _r(wid / hgt if hgt > 0 else float("nan"), 3)
    out["width_height_ratio_spec"] = _r(S.DOME_W / S.DOME_H, 3)
    out["nose_tail"] = [S.DOME_L_NOSE, S.DOME_L_TAIL]
    # domes only on lands: clearance of footprint (r2=1) to channel edges
    wfn1 = wfn
    clr = []
    for lc, yc in cen:
        B = _ellipse_boundary(lc, yc, 72)
        w = wfn1(B[:, 1])
        d = np.min([np.abs(B[:, 0] - c) - 0.5 * w for c in S.CH_CENTERS], 0)
        clr.append(d.min())
    out["footprint_clearance_to_channel_edge_mm_min"] = _r(min(clr), 3)
    # longitudinal seam on the centre land crown (S_SEAMS)
    on_seam = []
    for ss_ in S.S_SEAMS:
        on_seam.append(int((np.abs(cen[:, 0] - ss_) < 0.5 * S.DOME_W + 0.5 * S.SEAM_GAP).sum()))
    out["domes_straddling_longitudinal_seams"] = dict(zip([str(x) for x in S.S_SEAMS], on_seam))
    if sum(on_seam):
        rep["warnings"].append("%d domes straddle a longitudinal straight seam (S_SEAMS; the %.0f mm gap at s=0 runs "
                               "along the centre land crown and cuts them)" % (sum(on_seam), S.SEAM_GAP))
    # clearance of dome footprints to the transverse suture seams
    if SU is not None:
        dmin = float("inf")
        for ys in S.Y_SEAMS:
            cl = np.asarray(SU.seam_centerline(ys, -S.X_FLAT, S.X_FLAT), float)
            near = cen[np.abs(cen[:, 1] - ys) < 200]
            for lc, yc in near:
                B = _ellipse_boundary(lc, yc, 180)
                dmin = min(dmin, float(_pt_poly_dist(B, cl).min()) - 0.5 * S.SEAM_GAP)
        out["footprint_clearance_to_suture_edge_mm_min"] = _r(dmin, 3)
    ctx["domes"] = out
    ctx["dome_term"] = dome_term
    return out


def _sec_thickness(F, ctx):
    out = {}
    sg = np.arange(-S.X_FLAT, S.X_FLAT + 0.1, 0.5)
    mn = 0.0
    mx = 0.0
    for y0 in np.arange(S.Y_FLOOR0, S.L + 1, 400.0):
        yy = np.arange(y0, min(y0 + 400.0, S.L + 0.01), 5.0)
        D = _f(F.floor_disp, sg[None, :], yy[:, None])
        mn = min(mn, float(D.min()))
        mx = max(mx, float(D.max()))
    ya = np.arange(S.Y_FLOOR0, S.L + 0.1, 1.0)
    Dc = _f(F.floor_disp, np.array(S.CH_CENTERS)[:, None], ya[None, :])
    mn = min(mn, float(Dc.min()))
    out["floor_min_D_mm"] = _r(mn, 6)
    out["floor_max_D_mm"] = _r(mx, 6)
    st = _seam_step()
    reach = S.SUT_AMPLITUDE + S.SUT_HEAD_R + 0.5 * S.SEAM_GAP      # tabs reach this far into the next row
    nrow = len(S.ROWS_Y) - 1
    zz = np.arange(S.R, S.H + 0.01, 0.25)
    per_row = {}
    for r in range(1, nrow + 1):
        y0 = max(S.Y_FLOOR0, S.ROWS_Y[r - 1] - (reach if r > 1 else 0.0))
        y1 = min(S.L, S.ROWS_Y[r] + (reach if r < nrow else 0.0))
        ya = np.arange(y0, y1 + 0.01, 1.0)
        mnf = float(_f(F.floor_disp, np.array(S.CH_CENTERS)[:, None], ya[None, :]).min())
        mnw = 0.0
        if hasattr(F, "wall_disp"):
            yw = np.arange(y0, y1 + 0.01, 2.0)
            for i in range(0, len(yw), 200):
                mnw = min(mnw, float(_f(F.wall_disp, zz[None, :], yw[i:i + 200, None]).min()))
        per_row["row%d" % r] = {"y_range": [_r(y0, 1), _r(y1, 1)], "row_offset_mm": -st * r,
                                "uhmwpe_min_under_channels_mm": _r(S.T_FACE + mnf - st * r, 4),
                                "uhmwpe_min_under_wall_grooves_mm": _r(S.T_FACE + mnw - st * r, 4)}
    out["per_row"] = per_row
    out["uhmwpe_min_under_channels_mm"] = min(v["uhmwpe_min_under_channels_mm"] for v in per_row.values())
    out["uhmwpe_min_under_channels_spec_mm"] = S.T_FACE - S.CH_DEPTH - st * nrow
    out["uhmwpe_min_under_wall_grooves_mm"] = min(v["uhmwpe_min_under_wall_grooves_mm"] for v in per_row.values())
    out["uhmwpe_min_under_wall_grooves_spec_mm"] = S.T_FACE - S.WG_DEPTH - st * nrow
    mnh = 0.0
    if hasattr(F, "head_disp"):
        xx = np.arange(-S.X_FLAT, S.X_FLAT + 0.01, 0.25)
        zh = np.arange(S.R, S.H + 0.01, 5.0)
        mnh = float(_f(F.head_disp, xx[None, :], zh[:, None]).min())
    out["head_min_D_mm"] = _r(mnh, 6)
    out["uhmwpe_min_under_headboard_grooves_mm"] = _r(S.T_FACE + mnh, 4)     # headboard: row 0, no step
    out["uhmwpe_min_under_headboard_grooves_spec_mm"] = S.T_FACE - S.HB_CH_DEPTH
    out["uhmwpe_min_overall_mm"] = min(out["uhmwpe_min_under_channels_mm"], out["uhmwpe_min_under_wall_grooves_mm"],
                                       out["uhmwpe_min_under_headboard_grooves_mm"])
    out["seam_step_mm"] = st
    out["steel_carrier_floor_mm"] = S.T_BACK_FLOOR
    out["max_feature_height_floor_mm"] = _r(mx, 4)
    out["note"] = "thickness = T_FACE + D - SEAM_STEP*r (back face fixed on the tray, working face stepped down per row)"
    ctx["thickness"] = out
    return out


def _sec_wall(F, ctx):
    out = {}
    a = math.radians(S.WG_ANGLE)
    h = 0.005
    ys = np.linspace(1000.0, 1800.0, 41)
    # pick the groove passing nearest z=520 at y=1000
    zz = np.arange(300.0, 700.0, h)
    D0 = _f(F.wall_disp, zz, ys[0])
    cs = _local_minima_centres(zz, D0, -0.5 * S.WG_DEPTH)
    if len(cs) == 0:
        raise RuntimeError("no wall groove found at y=1000 in z 300..700")
    zt = [float(cs[np.argmin(np.abs(cs - 520.0))])]
    if len(cs) > 1:
        out["groove_spacing_along_z_mm"] = _r(np.median(np.diff(np.sort(cs))), 4)
        out["groove_pitch_perpendicular_mm"] = _r(np.median(np.diff(np.sort(cs))) * math.cos(a), 4)
    for yv in ys[1:]:
        pred = zt[-1] + (zt[-1] - zt[-2] if len(zt) > 1 else -math.tan(a) * (ys[1] - ys[0]))
        zw = np.arange(pred - 12, pred + 12, h)
        Dw = _f(F.wall_disp, zw, yv)
        c = _local_minima_centres(zw, Dw, -0.5 * S.WG_DEPTH)
        zt.append(float(c[np.argmin(np.abs(c - pred))]) if len(c) else float("nan"))
    zt = np.array(zt)
    ok = np.isfinite(zt)
    k, b = np.polyfit(ys[ok], zt[ok], 1)
    resid = zt[ok] - (k * ys[ok] + b)
    out["track_y_range"] = [float(ys[0]), float(ys[-1])]
    out["dz_dy"] = _r(k, 6)
    out["descent_angle_deg"] = _r(math.degrees(math.atan(-k)), 4)
    out["descends_toward_tailgate"] = bool(k < 0)
    out["spec_angle_deg"] = S.WG_ANGLE
    out["fit_residual_mm_max"] = _r(np.abs(resid).max(), 5)
    # groove width / depth in the perpendicular (zeta) direction at y=1400
    zz = np.arange(300.0, 700.0, 0.01)
    Dz = _f(F.wall_disp, zz, 1400.0)
    m = Dz < -1e-9
    out["depth_mm"] = _r(-Dz.min(), 5)
    runs = np.diff(np.concatenate([[0], m.astype(np.int8), [0]]))
    st, en = np.where(runs == 1)[0], np.where(runs == -1)[0]
    if len(st):
        out["width_perpendicular_mm"] = _r(np.median(en - st) * 0.01 * math.cos(a), 3)
    ctx["wall"] = out
    return out


def _sec_head(F, ctx):
    out = {}
    h = 0.005
    x = np.arange(-S.X_FLAT, S.X_FLAT, h)
    D = _f(F.head_disp, x, 500.0)
    cs = _local_minima_centres(x, D, -0.5 * S.HB_CH_DEPTH)
    out["channel_count_at_z500"] = int(len(cs))
    if len(cs) == len(S.CH_CENTERS):
        out["max_offset_to_floor_channel_centres_mm"] = _r(np.abs(np.sort(cs) - np.array(S.CH_CENTERS)).max(), 6)
    m = D < -1e-9
    runs = np.diff(np.concatenate([[0], m.astype(np.int8), [0]]))
    st, en = np.where(runs == 1)[0], np.where(runs == -1)[0]
    out["width_measured_mm"] = _r(np.median(en - st) * h, 3) if len(st) else 0.0
    out["depth_mm"] = _r(-D.min(), 5)
    wfn = (lambda y: _f(F.channel_width, y)) if hasattr(F, "channel_width") else _w_spec
    out["floor_channel_width_at_head_mm"] = _r(float(wfn(np.array([S.Y_FLOOR0]))[0]), 3)
    zz = np.array([S.R, S.R + 1.0])
    out["D_at_z=R_max_abs_mm"] = _r(np.abs(_f(F.head_disp, x[None, :], zz[:1, None])).max(), 9)
    ctx["head"] = out
    return out


def _sec_continuity(F, ctx):
    """C1 check (no sharp internal corners) + featureless R150 coves."""
    out = {}
    h = 0.01

    def jump(D, hh):
        g = np.diff(D) / hh
        return float(np.abs(np.diff(g)).max())

    def minR(D, hh):
        d2 = np.abs(np.diff(D, 2)) / hh ** 2
        return float(1.0 / d2.max()) if d2.max() > 0 else float("inf")

    s = np.arange(-S.X_FLAT - 5, S.X_FLAT + 5, h)
    for key, yv in (("floor_y=L", S.L), ("floor_y_fade_end", S.Y_FLOOR0 + S.FLOOR_FADE_IN)):
        D = _f(F.main_disp if hasattr(F, "main_disp") else F.floor_disp, s, yv)
        out[key] = {"max_slope_jump_rad": _r(jump(D, h), 6), "min_radius_of_curvature_mm": _r(minR(D, h), 3)}
    cen = ctx.get("dome_centers")
    if cen is not None and len(cen):
        lc, yc = cen[0]
        ss = np.arange(lc - 15, lc + 15, h)
        D = _f(F.floor_disp, ss, yc)
        yy = np.arange(yc - 30, yc + 50, h)
        D2 = _f(F.floor_disp, np.full_like(yy, lc), yy)
        out["dome_cross"] = {"max_slope_jump_rad": _r(max(jump(D, h), jump(D2, h)), 6),
                             "min_radius_of_curvature_mm": _r(min(minR(D, h), minR(D2, h)), 3)}
    yy = np.arange(S.Y_FLOOR0, S.Y_FLOOR0 + 300, h)
    D = _f(F.floor_disp, np.full_like(yy, S.CH_CENTERS[0]), yy)
    out["channel_fade_in_along_y"] = {"max_slope_jump_rad": _r(jump(D, h), 6)}
    if hasattr(F, "wall_disp"):
        zz = np.arange(S.R, S.H, h)
        D = _f(F.wall_disp, zz, 1400.0)
        out["wall_z_line"] = {"max_slope_jump_rad": _r(jump(D, h), 6), "min_radius_of_curvature_mm": _r(minR(D, h), 3)}
    if hasattr(F, "head_disp"):
        xx = np.arange(-S.X_FLAT, S.X_FLAT, h)
        D = _f(F.head_disp, xx, 500.0)
        out["head_x_line"] = {"max_slope_jump_rad": _r(jump(D, h), 6), "min_radius_of_curvature_mm": _r(minR(D, h), 3)}
        zz = np.arange(S.R, S.H, h)
        D = _f(F.head_disp, np.full_like(zz, S.HB_CH_CENTERS[0]), zz)
        out["head_z_line"] = {"max_slope_jump_rad": _r(jump(D, h), 6)}
    worst = max(v["max_slope_jump_rad"] for v in out.values() if isinstance(v, dict))
    out["worst_slope_jump_rad"] = worst
    out["min_radius_of_curvature_mm"] = min(v.get("min_radius_of_curvature_mm", 1e9) for v in out.values()
                                            if isinstance(v, dict))
    # coves featureless (exact R150): main patch cove band, roll patch, patch boundaries
    rng = np.random.default_rng(2)
    n = 100000
    cv = {}
    if hasattr(F, "main_disp"):
        sc = rng.uniform(S.X_FLAT, S.S_WALL0, n) * rng.choice([-1, 1], n)
        cv["main_cove_band_max_abs_D_mm"] = _r(np.abs(_f(F.main_disp, sc, rng.uniform(S.Y_FLOOR0, S.L, n))).max(), 9)
        yb = rng.uniform(S.Y_FLOOR0, S.L, n)
        cv["floor_edge_|s|=X_FLAT_max_abs_D_mm"] = _r(np.abs(_f(F.main_disp, S.X_FLAT * rng.choice([-1, 1], n), yb)).max(), 9)
        cv["wall_bottom_z=R_max_abs_D_mm"] = _r(np.abs(_f(F.main_disp, S.S_WALL0 * rng.choice([-1, 1], n), yb)).max(), 9)
        cv["floor_front_y=Y_FLOOR0_max_abs_D_mm"] = _r(np.abs(_f(F.main_disp, rng.uniform(-S.S_MAX, S.S_MAX, n), S.Y_FLOOR0)).max(), 9)
    if hasattr(F, "roll_disp"):
        cv["roll_max_abs_D_mm"] = _r(np.abs(_f(F.roll_disp, rng.uniform(-S.S_MAX, S.S_MAX, n),
                                               rng.uniform(0, 0.5 * np.pi, n))).max(), 9)
    if hasattr(F, "head_disp"):
        cv["head_bottom_z=R_max_abs_D_mm"] = _r(np.abs(_f(F.head_disp, rng.uniform(-S.X_FLAT, S.X_FLAT, n), S.R)).max(), 9)
    out["coves"] = cv
    out["cove_radius_mm"] = S.R
    out["cove_arc_length_check"] = _r(S.S_WALL0 - S.X_FLAT - math.pi * S.R / 2, 9)
    ctx["continuity"] = out
    return out


def _sec_mass(F, SU, ctx):
    """Analytic mass estimate (no seam gaps, no plug recesses): shells + integral of D."""
    T, R = S.T_FACE, S.R
    Ly = S.L - S.Y_FLOOR0
    shell_q = math.pi / 4 * ((R + T) ** 2 - R ** 2)          # quarter-annulus area (cove cross-section)
    v_main = (2 * S.X_FLAT * T + 2 * shell_q + 2 * (S.H - R) * T) * Ly
    v_roll = shell_q * 2 * S.X_FLAT + 2 * (math.pi / 6) * ((R + T) ** 3 - R ** 3) + 2 * shell_q * (S.H - R)
    v_head = 2 * S.X_FLAT * (S.H - R) * T
    # feature volume: integral of D
    sg = np.arange(-S.X_FLAT + 0.25, S.X_FLAT, 0.5)
    yg = np.arange(S.Y_FLOOR0 + 1.0, S.L, 2.0)
    acc = 0.0
    for i in range(0, len(yg), 100):
        acc += float(_f(F.floor_disp, sg[None, :], yg[i:i + 100, None]).sum())
    i_floor = acc * 0.5 * 2.0
    i_wall = 0.0
    if hasattr(F, "wall_disp"):
        zg = np.arange(R + 0.25, S.H, 0.5)
        acc = 0.0
        for i in range(0, len(yg), 100):
            acc += float(_f(F.wall_disp, zg[None, :], yg[i:i + 100, None]).sum())
        i_wall = 2 * acc * 0.5 * 2.0
    i_head = 0.0
    if hasattr(F, "head_disp"):
        xg = np.arange(-S.X_FLAT + 0.25, S.X_FLAT, 0.5)
        zg = np.arange(R + 1.0, S.H, 2.0)
        i_head = float(_f(F.head_disp, xg[None, :], zg[:, None]).sum()) * 0.5 * 2.0
    # row steps: rows r = 1..4 of the main patch (floor + side, full U arc) sit SEAM_STEP*r lower
    st = _seam_step()
    arc = 2 * S.S_MAX                                            # datum arc length of the U-section
    v_step = sum(st * r * arc * (S.ROWS_Y[r] - S.ROWS_Y[r - 1]) for r in range(1, len(S.ROWS_Y)))
    # seam gaps (UHMWPE removed, PU sealant added), gap x T_FACE x seam length
    if SU is not None:
        cl = np.asarray(SU.seam_centerline(S.Y_SEAMS[0], -S.S_MAX, S.S_MAX), float)
        l_tr = float(np.sqrt((np.diff(cl, axis=0) ** 2).sum(1)).sum())
    else:
        l_tr = 2 * S.S_MAX
    l_seams = {"transverse_suture": len(S.Y_SEAMS) * l_tr, "longitudinal": len(S.S_SEAMS) * (S.L - S.Y_FLOOR0),
               "front_y=Y_FLOOR0": 2 * S.S_MAX, "headboard": 2 * S.X_FLAT + 2 * (S.H - R)}
    l_tot = sum(l_seams.values())
    v_gap = S.SEAM_GAP * T * l_tot
    rho_pu = float(getattr(S, "RHO_PU", RHO_PU_DEFAULT))
    v_uh = v_main + v_roll + v_head + i_floor + i_wall + i_head - v_step - v_gap
    v_st = 2 * S.X_FLAT * Ly * S.T_BACK_FLOOR + 2 * (S.S_MAX - S.X_FLAT) * Ly * S.T_BACK_SIDE \
        + (2 * S.X_FLAT * (S.H - R)) * S.T_BACK_FRONT
    m_uh = v_uh * 1e-9 * S.RHO_UHMWPE
    m_st = v_st * 1e-9 * S.RHO_STEEL
    m_pu = v_gap * 1e-9 * rho_pu
    m_tot = m_uh + m_st + m_pu
    prev_carrier = 2 * S.X_FLAT * Ly * PREV_T_BACK_FLOOR * 1e-9 * S.RHO_STEEL
    out = {
        "uhmwpe_volume_m3": _r(v_uh * 1e-9, 5), "steel_volume_m3": _r(v_st * 1e-9, 5),
        "sealant_volume_m3": _r(v_gap * 1e-9, 5),
        "feature_volume_m3": {"floor": _r(i_floor * 1e-9, 6), "walls": _r(i_wall * 1e-9, 6), "head": _r(i_head * 1e-9, 6),
                              "row_steps": _r(-v_step * 1e-9, 6), "seam_gaps": _r(-v_gap * 1e-9, 6)},
        "seam_length_mm": {k: _r(v, 1) for k, v in l_seams.items()},
        "uhmwpe_kg": _r(m_uh, 1), "steel_kg": _r(m_st, 1), "sealant_pu_kg": _r(m_pu, 1), "total_kg": _r(m_tot, 1),
        "rho_pu": rho_pu,
        "carrier_saving_vs_%.0fmm_AR_floor_kg" % PREV_T_BACK_FLOOR: _r(prev_carrier - m_st, 1),
        "carryback_t_per_cycle": CARRYBACK_T_PER_CYCLE,
        "liner_mass_over_carryback_per_cycle": _r(m_tot / (CARRYBACK_T_PER_CYCLE * 1000), 3),
        "note": "shell volumes exact for the U-section/roll/headboard; seam gaps as gap*T_FACE*length; plug recesses ignored",
    }
    ctx["mass"] = out
    return out


def _sec_seams(SU, ctx):
    out = {"per_seam": {}}
    gaps = []
    for ys in S.Y_SEAMS:
        up = np.asarray(SU.seam_edge(ys, -S.S_MAX, S.S_MAX, "up"), float)
        dn = np.asarray(SU.seam_edge(ys, -S.S_MAX, S.S_MAX, "down"), float)
        cl = np.asarray(SU.seam_centerline(ys, -S.S_MAX, S.S_MAX), float)
        d_ud = _pt_poly_dist(up, dn)
        d_du = _pt_poly_dist(dn, up)
        inner_u = (up[:, 0] > -S.S_MAX + 5) & (up[:, 0] < S.S_MAX - 5)
        inner_d = (dn[:, 0] > -S.S_MAX + 5) & (dn[:, 0] < S.S_MAX - 5)
        d_uc = _pt_poly_dist(up, cl)
        d_dc = _pt_poly_dist(dn, cl)
        # side check at the straight crossings (s = 0, +-100, ...): up edge must be at smaller y
        ix = [np.argmin(np.abs(up[:, 0] - x) + 1e3 * (np.abs(up[:, 1] - ys) > 5)) for x in (0.0, 100.0, -100.0)]
        jx = [np.argmin(np.abs(dn[:, 0] - x) + 1e3 * (np.abs(dn[:, 1] - ys) > 5)) for x in (0.0, 100.0, -100.0)]
        side_ok = all(up[i, 1] < ys < dn[j, 1] for i, j in zip(ix, jx))
        seg = lambda P: float(np.sqrt((np.diff(P, axis=0) ** 2).sum(1)).max())
        rec = {
            "n_up": int(len(up)), "n_down": int(len(dn)), "n_centerline": int(len(cl)),
            "min_gap_mm": _r(min(d_ud.min(), d_du.min()), 4),
            "max_gap_mm": _r(max(d_ud[inner_u].max(), d_du[inner_d].max()), 4),
            "edge_to_centerline_mm": [_r(min(d_uc.min(), d_dc.min()), 4), _r(max(d_uc[inner_u].max(), d_dc[inner_d].max()), 4)],
            "s_range": [_r(min(up[:, 0].min(), dn[:, 0].min()), 3), _r(max(up[:, 0].max(), dn[:, 0].max()), 3)],
            "y_range": [_r(cl[:, 1].min(), 3), _r(cl[:, 1].max(), 3)],
            "max_segment_mm": _r(max(seg(up), seg(dn), seg(cl)), 4),
            "up_edge_on_small_y_side": bool(side_ok),
        }
        out["per_seam"][str(ys)] = rec
        gaps.append(rec["min_gap_mm"])
    out["min_gap_mm"] = min(gaps)
    out["max_gap_mm"] = max(v["max_gap_mm"] for v in out["per_seam"].values())
    out["spec_gap_mm"] = S.SEAM_GAP
    try:
        im = SU.interlock_metrics()
        out["interlock_metrics"] = json.loads(json.dumps(im, default=_json_default))
    except Exception:
        out["interlock_metrics"] = {"error": traceback.format_exc(limit=3)}
    out["undercut_head_r_gt_neck_half"] = bool(S.SUT_HEAD_R > S.SUT_NECK_HALF)
    g2 = 0.5 * S.SEAM_GAP
    male = 2 * (S.SUT_HEAD_R - g2)
    female = 2 * (S.SUT_NECK_HALF + g2)
    out["interlock_condition"] = {"male_head_width_mm": male, "female_throat_width_mm": female,
                                  "margin_mm": male - female, "ok": bool(male > female),
                                  "rule": "2*(SUT_HEAD_R - SEAM_GAP/2) > 2*(SUT_NECK_HALF + SEAM_GAP/2)"}
    im = out["interlock_metrics"] if isinstance(out["interlock_metrics"], dict) else {}
    rad = {}
    for k in ("min_radius_centerline", "min_radius_up", "min_radius_down", "min_radius_polyline_centerline",
              "min_radius_polyline_up", "min_radius_polyline_down"):
        if isinstance(im.get(k), (int, float)):
            rad[k] = im[k]
    ok_r = True
    if "min_radius_centerline" in rad:
        ok_r &= rad["min_radius_centerline"] >= S.SUT_FILLET_R - 1e-6
    for k in ("min_radius_up", "min_radius_down"):
        if k in rad:
            ok_r &= rad[k] >= S.SUT_FILLET_R - g2 - 1e-6
    out["radii"] = {"values_mm": rad, "rule": "centreline >= SUT_FILLET_R, edges >= SUT_FILLET_R - SEAM_GAP/2",
                    "ok": bool(ok_r) if rad else None}
    th = im.get("theta0_deg")
    if isinstance(th, (int, float)):
        out["theta0_deg"] = _r(th, 3)
        out["theta0_in_15_30"] = bool(15.0 <= th <= 30.0)
    ctx["seams"] = out
    return out


def _sec_fasteners(F, SU, ctx):
    out = {}
    fp = F.fastener_positions()
    main = np.asarray(fp.get("main", np.zeros((0, 2))), float).reshape(-1, 2)
    head = np.asarray(fp.get("head", np.zeros((0, 2))), float).reshape(-1, 2)
    r = 0.5 * S.FAST_PLUG_D
    g2 = 0.5 * S.SEAM_GAP
    out["count_main"] = int(len(main))
    out["count_head"] = int(len(head))
    out["count_total"] = int(len(main) + len(head))
    wfn = (lambda y: _f(F.channel_width, y)) if hasattr(F, "channel_width") else _w_spec
    cen = ctx.get("dome_centers")
    if cen is None:
        cen = np.asarray(F.dome_centers(), float).reshape(-1, 2)
    floor = main[np.abs(main[:, 0]) <= S.X_FLAT] if len(main) else main
    wall = main[np.abs(main[:, 0]) >= S.S_WALL0] if len(main) else main
    cove = main[(np.abs(main[:, 0]) > S.X_FLAT) & (np.abs(main[:, 0]) < S.S_WALL0)] if len(main) else main
    out["count_floor"], out["count_wall"], out["count_cove"] = int(len(floor)), int(len(wall)), int(len(cove))
    cls = {}
    if len(floor):
        s, y = floor[:, 0], floor[:, 1]
        w = wfn(y)
        ch = np.min([np.abs(s - c) - 0.5 * w for c in S.CH_CENTERS], 0) - r
        land_dev = np.abs(s[:, None] - np.array(_lands())[None, :]).min(1)
        land_idx = np.abs(s[:, None] - np.array(_lands())[None, :]).argmin(1)
        dd = []
        for si, yi in floor:
            near = cen[(np.abs(cen[:, 0] - si) < 60) & (np.abs(cen[:, 1] - yi) < 120)]
            if len(near) == 0:
                dd.append(1e9)
                continue
            inside = False
            best = 1e9
            for lc, yc in near:
                ly = S.DOME_L_NOSE if yi < yc else S.DOME_L_TAIL
                if ((si - lc) / (0.5 * S.DOME_W)) ** 2 + ((yi - yc) / ly) ** 2 < 1:
                    inside = True
                B = _ellipse_boundary(lc, yc, 720)
                best = min(best, float(np.sqrt(((B - [si, yi]) ** 2).sum(1)).min()))
            dd.append(-best if inside else best)
        dd = np.array(dd) - r
        lon = np.min([np.abs(s - x) for x in S.S_SEAMS], 0) - g2 - r
        front = y - S.Y_FLOOR0 - g2 - r
        tail = S.L - y - r
        cls["channel_edge_mm"] = _r(ch.min(), 3)
        cls["dome_footprint_mm"] = _r(dd.min(), 3)
        cls["longitudinal_seam_mm"] = _r(lon.min(), 3)
        cls["front_seam_mm"] = _r(front.min(), 3)
        cls["tailgate_edge_mm"] = _r(tail.min(), 3)
        out["floor_off_land_crown_mm_max"] = _r(land_dev.max(), 6)
        out["floor_lands_used"] = sorted(int(i) for i in np.unique(land_idx))
        Dc = _f(F.floor_disp, s, y)
        out["floor_D_at_plug_centre_mm"] = [_r(Dc.min(), 4), _r(Dc.max(), 4)]
        # plug footprint flatness (does the plug disc sit on the crown only?)
        th = np.linspace(0, 2 * np.pi, 48, endpoint=False)
        Dr = _f(F.floor_disp, s[:, None] + r * np.cos(th)[None, :], y[:, None] + r * np.sin(th)[None, :])
        out["floor_D_under_plug_rim_mm"] = [_r(Dr.min(), 4), _r(Dr.max(), 4)]
        if len(cen):
            out["floor_y_pitch_median_mm"] = _r(np.median(np.diff(np.sort(y[land_idx == land_idx[0]]))) if (land_idx == land_idx[0]).sum() > 1 else float("nan"), 2)
    if len(wall):
        s, y = wall[:, 0], wall[:, 1]
        a = math.radians(S.WG_ANGLE)
        z = S.R + np.abs(s) - S.S_WALL0
        zeta = z * math.cos(a) + y * math.sin(a)
        u = np.abs(zeta - np.round(zeta / S.WG_PITCH) * S.WG_PITCH)
        cls["wall_groove_edge_mm"] = _r((u - 0.5 * S.WG_W - r).min(), 3)
        cls["wall_top_edge_mm"] = _r((S.S_MAX - np.abs(s) - r).min(), 3)
        cls["wall_bottom_cove_mm"] = _r((np.abs(s) - S.S_WALL0 - r).min(), 3)
    sut = []
    if SU is not None and len(main):
        for ys in S.Y_SEAMS:
            cl = np.asarray(SU.seam_centerline(ys, -S.S_MAX, S.S_MAX), float)
            near = main[np.abs(main[:, 1] - ys) < 250]
            if len(near):
                sut.append(float(_pt_poly_dist(near, cl).min()) - g2 - r)
        cls["suture_seam_mm"] = _r(min(sut), 3) if sut else None
    if len(head):
        x, z = head[:, 0], head[:, 1]
        cls["head_channel_edge_mm"] = _r((np.min([np.abs(x - c) for c in S.HB_CH_CENTERS], 0) - 0.5 * S.HB_CH_W - r).min(), 3)
        cls["head_side_edge_mm"] = _r((S.X_FLAT - g2 - np.abs(x) - r).min(), 3)
        cls["head_bottom_seam_mm"] = _r((z - S.R - g2 - r).min(), 3)
        cls["head_top_edge_mm"] = _r((S.H - z - r).min(), 3)
        out["head_off_land_centre_mm_max"] = _r(np.abs(x[:, None] - np.array(_lands())[None, :]).min(1).max(), 6)
        if hasattr(F, "head_disp"):
            th = np.linspace(0, 2 * np.pi, 48, endpoint=False)
            Dr = _f(F.head_disp, x[:, None] + r * np.cos(th)[None, :], z[:, None] + r * np.sin(th)[None, :])
            out["head_D_under_plug_rim_mm"] = [_r(Dr.min(), 4), _r(Dr.max(), 4)]
    # spec placement rules (plug CENTRE distances)
    rules = {}
    if len(main):
        ym = main[:, 1]
        rules["centre_to_Y_SEAMS_min_mm"] = _r(np.abs(ym[:, None] - np.array(S.Y_SEAMS)[None, :]).min(), 3)
        rules["FAST_SEAM_CLEAR"] = getattr(S, "FAST_SEAM_CLEAR", None)
        rules["centre_to_floor_ends_min_mm"] = _r(np.minimum(ym - S.Y_FLOOR0, S.L - ym).min(), 3)
        rules["FAST_END_CLEAR"] = getattr(S, "FAST_END_CLEAR", None)
        if len(floor):
            rules["centre_to_s_seams_min_mm"] = _r(np.min([np.abs(floor[:, 0] - x) for x in S.S_SEAMS], 0).min(), 3)
            rules["FAST_S_CLEAR"] = getattr(S, "FAST_S_CLEAR", None)
    if len(head):
        rules["head_z_values"] = sorted(set(_r(v, 2) for v in head[:, 1]))
        rules["FAST_HEAD_Z"] = list(getattr(S, "FAST_HEAD_Z", ()))
    ok = True
    if rules.get("FAST_SEAM_CLEAR") is not None:
        ok &= rules["centre_to_Y_SEAMS_min_mm"] >= rules["FAST_SEAM_CLEAR"] - 1e-6
    if rules.get("FAST_END_CLEAR") is not None:
        ok &= rules["centre_to_floor_ends_min_mm"] >= rules["FAST_END_CLEAR"] - 1e-6
    if rules.get("FAST_S_CLEAR") is not None and "centre_to_s_seams_min_mm" in rules:
        ok &= rules["centre_to_s_seams_min_mm"] >= rules["FAST_S_CLEAR"] - 1e-6
    rules["ok"] = bool(ok)
    out["spec_rules"] = rules
    if len(floor):
        out["floor_plugs_per_row"] = {("row%d" % k): int(v) for k, v in
                                      zip(*np.unique(_row_of_y(floor[:, 1]), return_counts=True))}
    out["clearance_min"] = cls
    vals = [v for v in cls.values() if isinstance(v, (int, float))]
    out["min_clearance_mm"] = _r(min(vals), 3) if vals else None
    out["all_clear"] = bool(vals and min(vals) > 0)
    ctx["fasteners"] = out
    return out


# ---------------------------------------------------------------- design-intent checklist
INTENT = {
    1: "Channels parallel to flow (never across it)",
    2: "Channels widen toward the tailgate (50 -> 70 mm); no upward-facing shoulder along a channel",
    3: "cos^2 profiles everywhere: no sharp internal corners",
    4: "Lands crowned so water sheds into the channels",
    5: "Streamlined domes on lands (~29 % land between seams, ~23 % whole floor, W/H = 4)",
    6: "UHMWPE 25 mm working face bolted straight onto the existing AR tray (no carrier)",
    7: "R150 coves on every internal edge/corner",
    8: "Wall grooves descend to tailgate; headboard channels feed floor channel heads",
    9: "Modular panels (< 1.5 m), bone-suture seams, 8 mm PU-sealed gap, each row SEAM_STEP lower",
    10: "Fasteners only on land crowns under flush plugs (plug replaces a dome); channels open at tailgate",
}


def _checklist(rep, ctx):
    items = []

    def add(i, fn):
        try:
            ok, ev = fn()
            st = "PASS" if ok else "FAIL"
        except Exception as e:
            st, ev = "UNTESTED", "not evaluated (%s: %s)" % (type(e).__name__, str(e)[:120])
        items.append({"id": i, "intent": INTENT[i], "status": st, "evidence": ev})

    def c1():
        p = ctx["channels"]["parallel_to_flow"]
        ok = p["centre_drift_mm_max"] < 0.01 and p["floor_depth_variation_along_y_mm"] < 1e-6
        return ok, ("channel-centre drift %.4f mm over y=%.0f..%.0f (%.5f deg); channel-floor depth varies %.2e mm along y"
                    % (p["centre_drift_mm_max"], S.Y_FLOOR0 + S.FLOOR_FADE_IN, S.L, p["centre_drift_angle_deg"],
                       p["floor_depth_variation_along_y_mm"]))

    def c2():
        c = ctx["channels"]
        sh = c["no_upward_shoulder"]
        ok = (abs(c["taper_ratio"] - S.CH_W_REAR / S.CH_W_FRONT) < 1e-6 and c["width_monotonic_increasing"]
              and c["y_tailgate"]["width_measured_mm_max"] > c["y_fade_end"]["width_measured_mm_max"] and sh["ok"])
        return ok, ("w %.1f -> %.1f mm (ratio %.3f; measured %.2f mm at y=%.0f, %.2f mm at y=L; %.3f deg/side); "
                    "channel floors/walls never rise along +y (max dD/dy %.1e; lands beyond fade-in %.1e)"
                    % (c["width_front_mm"], c["width_rear_mm"], c["taper_ratio"],
                       c["y_fade_end"]["width_measured_mm_max"], S.Y_FLOOR0 + S.FLOOR_FADE_IN,
                       c["y_tailgate"]["width_measured_mm_max"], c["wall_draft_deg_each_side"],
                       sh["channel_max_rise_per_mm_along_+y"], sh["land_max_rise_per_mm_along_+y_beyond_fade_in"]))

    def c3():
        c = ctx["continuity"]
        ok = c["worst_slope_jump_rad"] < 0.01
        where = min(((v.get("min_radius_of_curvature_mm", 1e9), k) for k, v in c.items() if isinstance(v, dict)))[1]
        return ok, ("max slope jump between 0.01 mm samples %.2e rad (C1 everywhere); min radius of curvature %.1f mm (%s)"
                    % (c["worst_slope_jump_rad"], c["min_radius_of_curvature_mm"], where))

    def c4():
        c = ctx["crowns"]
        return c["crowned_ok"], ("crown height %.3f mm on all 19 inner lands, monotonic fall to channel edges; max crown slope %.2f deg"
                                 % (c["y_tailgate"]["crown_height_mm_max"], c["crown_max_slope_deg"]))

    def c5():
        d = ctx["domes"]
        ok = (20.0 <= d["coverage_pct_local"] <= 35.0 and 15.0 <= d["coverage_pct_of_inner_land"] <= 30.0 and abs(d["width_height_ratio"] - 4.0) < 0.05
              and d["footprint_clearance_to_channel_edge_mm_min"] > 0
              and d.get("footprint_clearance_to_suture_edge_mm_min", 1.0) > 0
              and sum(d.get("domes_straddling_longitudinal_seams", {}).values()) == 0)
        return ok, ("%d domes; coverage %.1f %% of land between seams, %.1f %% of all inner land, %.2f %% of floor; "
                    "W/H = %.2f/%.3f = %.3f; footprint >= %.1f mm from channel edges, >= %s mm from suture edges"
                    % (d["count"], d["coverage_pct_local"], d["coverage_pct_of_inner_land"], d["coverage_pct_of_floor"],
                       d["measured_width_mm"], d["measured_height_mm"], d["width_height_ratio"],
                       d["footprint_clearance_to_channel_edge_mm_min"], d.get("footprint_clearance_to_suture_edge_mm_min")))

    def c6():
        t = ctx.get("thickness")
        ok = S.T_FACE > 0 and S.T_BACK_FLOOR == 0 and S.T_BACK_SIDE == 0 and S.T_BACK_FRONT == 0 \
            and (t is None or t["uhmwpe_min_overall_mm"] > 0)
        ev = "UHMWPE %.0f mm, no carrier (T_BACK floor/side/front = %g/%g/%g)" % (
            S.T_FACE, S.T_BACK_FLOOR, S.T_BACK_SIDE, S.T_BACK_FRONT)
        if t:
            ev += "; min UHMWPE %.1f mm under channels (row 4), %.1f under wall grooves, %.1f under headboard channels" % (
                t["uhmwpe_min_under_channels_mm"], t["uhmwpe_min_under_wall_grooves_mm"],
                t["uhmwpe_min_under_headboard_grooves_mm"])
        m = ctx.get("mass")
        if m:
            k = [x for x in m if x.startswith("carrier_saving")]
            if k:
                ev += "; saves %.0f kg vs a %.0f mm AR carrier" % (m[k[0]], PREV_T_BACK_FLOOR)
        return ok, ev

    def c7():
        c = ctx["continuity"]
        cv = c["coves"]
        mx = max(v for v in cv.values() if isinstance(v, (int, float)))
        ok = S.R == 150.0 and mx < 1e-9 and abs(c["cove_arc_length_check"]) < 1e-9 and S.Y_FLOOR0 == S.R
        return ok, "R = %.0f mm on floor/wall, floor/headboard and 3-D corner (roll); max |D| on coves and cove borders %.1e mm" % (S.R, mx)

    def c8():
        w = ctx["wall"]
        hd = ctx["head"]
        ok = (w["descends_toward_tailgate"] and abs(w["descent_angle_deg"] - S.WG_ANGLE) < 0.1
              and hd.get("max_offset_to_floor_channel_centres_mm", 1e9) < 0.05
              and hd["width_measured_mm"] <= hd["floor_channel_width_at_head_mm"] + 0.05)
        return ok, ("groove descent %.3f deg toward +y (fit residual %.3f mm); %d headboard channels, max offset to floor channel centres %.4f mm, width %.2f <= %.2f mm"
                    % (w["descent_angle_deg"], w["fit_residual_mm_max"], hd["channel_count_at_z500"],
                       hd.get("max_offset_to_floor_channel_centres_mm", float("nan")), hd["width_measured_mm"],
                       hd["floor_channel_width_at_head_mm"]))

    def c9():
        sm = ctx["seams"]
        ic = sm["interlock_condition"]
        g_ok = abs(sm["min_gap_mm"] - S.SEAM_GAP) < 0.05 and abs(sm["max_gap_mm"] - S.SEAM_GAP) < 0.1
        side_ok = all(v["up_edge_on_small_y_side"] for v in sm["per_seam"].values())
        r_ok = sm["radii"]["ok"] is not False
        rows = [S.ROWS_Y[i + 1] - S.ROWS_Y[i] for i in range(len(S.ROWS_Y) - 1)]
        size_ok = max(rows) < 1500.0 and max(S.X_FLAT, S.S_MAX - S.X_FLAT) < 1500.0
        step_ok = _seam_step() > 0
        ok = g_ok and side_ok and r_ok and ic["ok"] and size_ok and step_ok
        ev = ("gap %.3f..%.3f mm on %d suture seams; interlock 2(Rh-g/2)=%.0f > 2(n+g/2)=%.0f mm; theta0 %s deg; "
              "min radius centreline/edges %s/%s mm; rows %s mm long (nominal), panel width <= %.0f mm; row step %.2f mm down per row"
              % (sm["min_gap_mm"], sm["max_gap_mm"], len(sm["per_seam"]), ic["male_head_width_mm"], ic["female_throat_width_mm"],
                 sm.get("theta0_deg"), _r(sm["radii"]["values_mm"].get("min_radius_centerline"), 2),
                 _r(min([v for k, v in sm["radii"]["values_mm"].items() if k in ("min_radius_up", "min_radius_down")] or [float("nan")]), 2),
                 "/".join("%.0f" % r for r in rows), max(S.X_FLAT, S.S_MAX - S.X_FLAT), _seam_step()))
        return ok, ev

    def c10():
        f = ctx["fasteners"]
        c = ctx["channels"]["tailgate_runout"]
        d = ctx.get("domes", {})
        rep_ok = d.get("domes_plus_plugs_equal_lattice", True)
        ok = (f["all_clear"] and c["open"] and f.get("floor_off_land_crown_mm_max", 0) < 0.5 and f["count_total"] > 0
              and f["spec_rules"]["ok"] and rep_ok)
        return ok, ("%d plugs (%d floor, %d wall, %d head); min plug-edge clearance %.1f mm (channels/domes/seams/edges); "
                    "on crown within %.3f mm; domes+plugs = dome lattice: %s; channel depth at y=L %.3f mm (open)"
                    % (f["count_total"], f["count_floor"], f["count_wall"], f["count_head"],
                       f["min_clearance_mm"] if f["min_clearance_mm"] is not None else float("nan"),
                       f.get("floor_off_land_crown_mm_max", float("nan")), rep_ok, c["depth_at_y=L_min_mm"]))

    for i, fn in ((1, c1), (2, c2), (3, c3), (4, c4), (5, c5), (6, c6), (7, c7), (8, c8), (9, c9), (10, c10)):
        add(i, fn)
    return items


# =====================================================================================  mesh analysis
def _components(n, a, b):
    """Connected components of n nodes with undirected edges (a[i], b[i]). Returns labels 0..k-1."""
    parent = np.arange(n, dtype=np.int64)
    a = np.asarray(a, np.int64)
    b = np.asarray(b, np.int64)
    while len(a):
        while True:
            gp = parent[parent]
            if np.array_equal(gp, parent):
                break
            parent = gp
        ra, rb = parent[a], parent[b]
        d = ra != rb
        if not d.any():
            break
        ra, rb = ra[d], rb[d]
        np.minimum.at(parent, np.maximum(ra, rb), np.minimum(ra, rb))
    _, lab = np.unique(parent, return_inverse=True)
    return lab.reshape(-1)


def _topology_stats(V, E, loop_v, loop_e, pstart, ptotal, pmat, keep_faces=False):
    """Pure-numpy mesh checks. V (n,3) world metres; E (e,2); loops grouped per polygon (Blender layout)."""
    nV, nE, nF, nL = len(V), len(E), len(pstart), len(loop_v)
    res = {"verts": int(nV), "edges": int(nE), "faces": int(nF)}
    face_of_loop = np.repeat(np.arange(nF), ptotal)
    idx = np.arange(nL)
    pos = idx - pstart[face_of_loop]
    nxt = np.where(pos == ptotal[face_of_loop] - 1, pstart[face_of_loop], idx + 1)
    cnt = np.bincount(loop_e, minlength=nE) if nE else np.zeros(0, int)
    res["boundary_edges"] = int((cnt == 1).sum())
    res["wire_edges"] = int((cnt == 0).sum())
    res["multi_face_edges"] = int((cnt > 2).sum())
    res["non_manifold_edges"] = int((cnt != 2).sum())
    # winding consistency on 2-face edges
    order = np.argsort(loop_e, kind="stable")
    es = loop_e[order]
    same = es[1:] == es[:-1]
    l1, l2 = order[:-1][same], order[1:][same]
    two = cnt[es[:-1][same]] == 2
    vf, vt = loop_v, loop_v[nxt]
    bad = (vf[l1[two]] != vt[l2[two]])
    res["inconsistent_winding_edges"] = int(bad.sum())
    used = np.zeros(nV, bool)
    used[loop_v] = True
    res["loose_verts"] = int((~used).sum())
    # areas / normals (Newell)
    P0, P1 = V[vf], V[vt]
    cr = np.cross(P0, P1)
    nvec = np.zeros((nF, 3))
    np.add.at(nvec, face_of_loop, cr)
    nvec *= 0.5
    area = np.linalg.norm(nvec, axis=1)
    res["degenerate_faces"] = int((area < DEGENERATE_AREA_M2).sum())
    res["area_m2"] = float(area.sum())
    # shells: faces joined across shared edges with the same material index
    fa, fb = face_of_loop[l1], face_of_loop[l2]
    sm = pmat[fa] == pmat[fb]
    lab = _components(nF, fa[sm], fb[sm]) if nF else np.zeros(0, int)
    nS = int(lab.max() + 1) if nF else 0
    res["shells"] = nS
    # closed per shell: each (edge, shell) used exactly twice
    if nS:
        key = loop_e.astype(np.int64) * nS + lab[face_of_loop]
        uk, uc = np.unique(key, return_counts=True)
        open_sh = np.unique((uk[uc != 2] % nS))
        closed = np.ones(nS, bool)
        closed[open_sh] = False
        # signed volume via fan triangles (same formula as bmesh calc_volume)
        ref = V.mean(0) if nV else np.zeros(3)
        Q = V - ref
        fan = (pos >= 1) & (pos <= ptotal[face_of_loop] - 2)
        lf = idx[fan]
        f_ = face_of_loop[lf]
        a0 = Q[loop_v[pstart[f_]]]
        a1 = Q[loop_v[lf]]
        a2 = Q[loop_v[lf + 1]]
        tv = np.einsum("ij,ij->i", a0, np.cross(a1, a2)) / 6.0
        vol = np.bincount(lab[f_], weights=tv, minlength=nS)
        smat = np.zeros(nS, np.int64)
        smat[lab] = pmat
        nface = np.bincount(lab, minlength=nS)
        sarea = np.bincount(lab, weights=area, minlength=nS)
    else:
        closed = np.zeros(0, bool)
        vol = np.zeros(0)
        smat = np.zeros(0, np.int64)
        nface = np.zeros(0, int)
        sarea = np.zeros(0)
    res["_shell"] = {"closed": closed, "volume": vol, "mat": smat, "faces": nface, "area": sarea}
    res["shells_closed"] = int(closed.sum())
    res["volume_m3_signed_sum"] = float(vol.sum())
    if keep_faces:
        cent = np.zeros((nF, 3))
        np.add.at(cent, face_of_loop, V[vf])
        cent /= np.maximum(ptotal, 1)[:, None]
        nrm = nvec / np.maximum(area, 1e-30)[:, None]
        res["_faces"] = {"centroid": cent, "normal": nrm, "area": area, "shell": lab}
    return res


def _density_for(name, idx):
    nm = name or ""
    if getattr(S, "MAT_SEAL", "M_SEAL") in nm:
        return "seal", float(getattr(S, "RHO_PU", RHO_PU_DEFAULT))
    if S.MAT_BACK in nm:
        return "steel", S.RHO_STEEL
    if S.MAT_PLUG in nm:
        return "plug", S.RHO_UHMWPE
    if S.MAT_FACE in nm:
        return "uhmwpe", S.RHO_UHMWPE
    if not nm:
        return ("uhmwpe", S.RHO_UHMWPE) if idx == 0 else (("steel", S.RHO_STEEL) if idx == 1 else ("unknown", None))
    return "unknown", None


PANEL_NAMES = (["FRONT_HEAD", "FRONT_COVE"] + ["FLOOR_R%d_%s" % (r, s) for r in range(1, 5) for s in "LR"]
               + ["SIDE_R%d_%s" % (r, s) for r in range(1, 5) for s in "LR"])


def _blender_mesh_arrays(obj, dg):
    me = obj.data
    ev = None
    evaluated = False
    if len(obj.modifiers) and dg is not None:
        try:
            ev = obj.evaluated_get(dg)
            me = ev.to_mesh()
            evaluated = True
        except Exception:
            me, ev = obj.data, None
    nV, nE, nL, nF = len(me.vertices), len(me.edges), len(me.loops), len(me.polygons)
    co = np.empty(nV * 3, np.float32)
    me.vertices.foreach_get("co", co)
    ed = np.empty(nE * 2, np.int32)
    me.edges.foreach_get("vertices", ed)
    lv = np.empty(nL, np.int32)
    me.loops.foreach_get("vertex_index", lv)
    le = np.empty(nL, np.int32)
    me.loops.foreach_get("edge_index", le)
    ps = np.empty(nF, np.int32)
    me.polygons.foreach_get("loop_start", ps)
    pt = np.empty(nF, np.int32)
    me.polygons.foreach_get("loop_total", pt)
    pm = np.empty(nF, np.int32)
    me.polygons.foreach_get("material_index", pm)
    M = np.array(obj.matrix_world, dtype=float)
    V = co.reshape(-1, 3).astype(float) @ M[:3, :3].T + M[:3, 3]
    mats = [(sl.material.name if sl.material else None) for sl in obj.material_slots]
    if evaluated and ev is not None:
        ev.to_mesh_clear()
    return {"V": V, "E": ed.reshape(-1, 2).astype(np.int64), "lv": lv.astype(np.int64), "le": le.astype(np.int64),
            "ps": ps.astype(np.int64), "pt": pt.astype(np.int64), "pm": pm.astype(np.int64), "mats": mats,
            "evaluated": evaluated}


def _walk_colls(c):
    yield c
    for ch in c.children:
        yield from _walk_colls(ch)


def mesh_report(collection="NOVEXIS_Liner", name_prefix="", max_step_mm=SEAM_STEP_MAX, seam_offset_mm=1.0,
                seam_interior_offset_mm=4.0, seam_spacing_mm=10.0):
    """Blender-only mesh QA of every mesh object under `collection` (recursive).

    Seam continuity is sampled twice: seam_offset_mm inside each panel edge (the visible edge-to-edge step;
    PASS/FAIL) and seam_interior_offset_mm inside (brief's 3-5 mm; includes interior tessellation error).
    name_prefix: panels are looked up as name_prefix + "FLOOR_R1_L" etc. (lets QA test on synthetic objects)."""
    import bpy
    import bmesh
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    t0 = time.time()
    _reload_spec()
    rep = {"collection": collection, "objects": {}, "warnings": [], "errors": {}}
    coll = bpy.data.collections.get(collection)
    if coll is None:
        rep["errors"]["collection"] = "collection %r not found" % collection
        return rep
    fast_objs, seal_objs = set(), set()
    for c in _walk_colls(coll):
        if "Fastener" in c.name:
            fast_objs.update(o.name for o in c.all_objects)
        if "Seal" in c.name:
            seal_objs.update(o.name for o in c.all_objects)
    objs = sorted({o.name: o for o in coll.all_objects if o.type == "MESH"}.values(), key=lambda o: o.name)
    seal_objs.update(o.name for o in objs if o.name.startswith(name_prefix + "SEAL_"))
    try:
        dg = bpy.context.evaluated_depsgraph_get()
    except Exception:
        dg = None
    bvh = {}
    plug_faces = []      # (obj name, faces dict, shell ids that are plugs)
    totals = {"uhmwpe": 0.0, "steel": 0.0, "seal": 0.0, "plug": 0.0, "unknown": 0.0}
    bb_min = np.full(3, np.inf)
    bb_max = np.full(3, -np.inf)
    n_bad = 0
    failing = []
    for o in objs:
        try:
            A = _blender_mesh_arrays(o, dg)
            is_fast = o.name in fast_objs
            is_seal = o.name in seal_objs or any(getattr(S, "MAT_SEAL", "M_SEAL") in (m or "") for m in A["mats"])
            st = _topology_stats(A["V"], A["E"], A["lv"], A["le"], A["ps"], A["pt"], A["pm"], keep_faces=is_fast)
            if len(A["V"]):
                bb_min = np.minimum(bb_min, A["V"].min(0))
                bb_max = np.maximum(bb_max, A["V"].max(0))
            sh = st.pop("_shell")
            fc = st.pop("_faces", None)
            # bmesh volume cross-check + BVH (panels only: not plugs, not sealant strips)
            bm = bmesh.new()
            if A["evaluated"]:
                bm.from_object(o, dg)
            else:
                bm.from_mesh(o.data)
            bm.transform(o.matrix_world)
            st["volume_m3_bmesh_signed"] = float(bm.calc_volume(signed=True))
            if not is_fast and not is_seal and len(bm.faces):
                bvh[o.name] = BVHTree.FromBMesh(bm)
            bm.free()
            # per material summary
            per_mat = {}
            plug_shell_ids = []
            for k in range(len(sh["closed"])):
                mi = int(sh["mat"][k])
                mname = A["mats"][mi] if mi < len(A["mats"]) else None
                kind, rho = _density_for(mname, mi)
                if is_fast:
                    kind, rho = "plug", S.RHO_UHMWPE
                    plug_shell_ids.append(k)
                elif is_seal:
                    kind, rho = "seal", float(getattr(S, "RHO_PU", RHO_PU_DEFAULT))
                elif kind == "plug":
                    plug_shell_ids.append(k)
                d = per_mat.setdefault(mname or ("slot%d" % mi), {"kind": kind, "shells": 0, "closed": 0,
                                                                  "volume_m3": 0.0, "mass_kg": 0.0, "open_shells": 0})
                d["shells"] += 1
                v = float(sh["volume"][k])
                if sh["closed"][k]:
                    d["closed"] += 1
                    d["volume_m3"] += abs(v)
                    if rho:
                        d["mass_kg"] += abs(v) * rho
                        totals[kind] += abs(v) * rho
                    else:
                        totals["unknown"] += abs(v)
                    if v < 0:
                        rep["warnings"].append("%s: closed shell %d has negative volume (normals inward)" % (o.name, k))
                else:
                    d["open_shells"] += 1
            for d in per_mat.values():
                d["volume_m3"] = _r(d["volume_m3"], 7)
                d["mass_kg"] = _r(d["mass_kg"], 3)
            st["materials"] = per_mat
            st["slot_materials"] = A["mats"]
            st["area_m2"] = _r(st["area_m2"], 5)
            st["volume_m3_signed_sum"] = _r(st["volume_m3_signed_sum"], 7)
            st["volume_m3_bmesh_signed"] = _r(st["volume_m3_bmesh_signed"], 7)
            st["evaluated_modifiers"] = A["evaluated"]
            st["role"] = "plug" if is_fast else ("seal" if is_seal else "panel")
            st["ok"] = bool(st["boundary_edges"] == 0 and st["non_manifold_edges"] == 0 and st["loose_verts"] == 0
                            and st["degenerate_faces"] == 0 and st["inconsistent_winding_edges"] == 0
                            and st["shells"] == st["shells_closed"] and st["faces"] > 0)
            if not st["ok"]:
                n_bad += 1
                failing.append(o.name)
            rep["objects"][o.name] = st
            if plug_shell_ids and fc is not None:
                plug_faces.append((o.name, fc, plug_shell_ids))
        except Exception:
            rep["errors"][o.name] = traceback.format_exc(limit=6)
    rep["object_count"] = len(objs)
    rep["counts_by_role"] = {r_: sum(1 for v in rep["objects"].values() if v["role"] == r_) for r_ in ("panel", "plug", "seal")}
    rep["objects_failing"] = n_bad
    rep["failing_objects"] = failing[:50]
    rep["all_watertight"] = n_bad == 0 and not any(k for k in rep["errors"] if k != "collection")
    rep["seal_overlap_note"] = ("SEAL_* strips are checked individually (each must be closed/manifold); their mutual "
                                "overlap at seam crossings is expected and not flagged; seal mass double-counts it")
    # ---- panel inventory (INTERFACES: 18 panels, slot 0 = M_UHMWPE)
    found = [n for n in PANEL_NAMES if (name_prefix + n) in rep["objects"]]
    rep["panels"] = {"expected": len(PANEL_NAMES), "found": len(found),
                     "missing": [n for n in PANEL_NAMES if n not in found],
                     "slot0_not_uhmwpe": [n for n in found if not (rep["objects"][name_prefix + n]["slot_materials"][:1]
                                                                  and S.MAT_FACE in (rep["objects"][name_prefix + n]["slot_materials"][0] or ""))]}
    # ---- bbox
    if np.isfinite(bb_min).all():
        mn, mx = bb_min / S.MM, bb_max / S.MM
        tol = 0.05
        xlim = S.W / 2 + S.T_FACE
        rep["bbox_mm"] = {"min": [_r(v, 3) for v in mn], "max": [_r(v, 3) for v in mx],
                          "x_within_+-%.0f" % xlim: bool(mn[0] >= -xlim - tol and mx[0] <= xlim + tol),
                          "y_within_[%.0f,%.0f]" % (-S.T_FACE, S.L): bool(mn[1] >= -S.T_FACE - tol and mx[1] <= S.L + tol),
                          "z_max_<=_%.0f" % S.H: bool(mx[2] <= S.H + tol)}
        rep["bbox_mm"]["ok"] = all(v for k, v in rep["bbox_mm"].items() if isinstance(v, bool))
    # ---- masses
    m_tot = totals["uhmwpe"] + totals["steel"] + totals["seal"]
    rep["mass_kg"] = {"uhmwpe": _r(totals["uhmwpe"], 2), "steel": _r(totals["steel"], 2),
                      "pu_sealant": _r(totals["seal"], 3), "total": _r(m_tot, 2),
                      "plugs_excluded": _r(totals["plug"], 3),
                      "unknown_material_volume_m3": _r(totals["unknown"], 6),
                      "rho_pu": float(getattr(S, "RHO_PU", RHO_PU_DEFAULT)),
                      "carryback_t_per_cycle": CARRYBACK_T_PER_CYCLE,
                      "liner_mass_over_carryback_per_cycle": _r(m_tot / (CARRYBACK_T_PER_CYCLE * 1000.0), 3),
                      "note": "closed shells only; plugs excluded (embedded in the panel volume)"}
    # ---- seam continuity
    F = _imp("features")
    SU = _imp("suture")
    try:
        rep["seam_continuity"] = _mesh_seams(bvh, name_prefix, F, SU, Vector, max_step_mm, seam_offset_mm, seam_spacing_mm)
    except Exception:
        rep["errors"]["seam_continuity"] = traceback.format_exc(limit=6)
    if seam_interior_offset_mm:
        try:
            rep["seam_continuity_interior"] = _mesh_seams(bvh, name_prefix, F, SU, Vector, max_step_mm,
                                                          seam_interior_offset_mm, seam_spacing_mm)
        except Exception:
            rep["errors"]["seam_continuity_interior"] = traceback.format_exc(limit=6)
    # ---- plug flushness
    try:
        rep["plugs"] = _mesh_plugs(plug_faces, bvh, F, Vector)
    except Exception:
        rep["errors"]["plugs"] = traceback.format_exc(limit=6)
    pl = rep.get("plugs", {})
    flush = max([v for v in (pl.get("max_nearest_surface_dist_mm"), pl.get("max_abs_analytic_offset_mm")) if v is not None]
                or [None]) if pl else None
    rep["summary"] = {
        "all_watertight": rep["all_watertight"],
        "bbox_ok": rep.get("bbox_mm", {}).get("ok"),
        "panels_complete": not rep["panels"]["missing"],
        "seam_edge_pass": rep.get("seam_continuity", {}).get("pass"),
        "seam_edge_max_error_mm": rep.get("seam_continuity", {}).get("max_error_mm"),
        "seam_interior_pass": rep.get("seam_continuity_interior", {}).get("pass"),
        "seam_interior_max_error_mm": rep.get("seam_continuity_interior", {}).get("max_error_mm"),
        "plugs": pl.get("count"),
        "plug_flush_max_mm": flush,
        "plug_flush_ok": (flush is not None and flush < SEAM_STEP_MAX) if pl.get("count") else None,
        "mass_total_kg": rep["mass_kg"]["total"],
    }
    rep["seconds"] = round(time.time() - t0, 2)
    return rep


def _seam_sample_defs(F, SU, off, spacing):
    """List of seam sample sets: (label, panel_a, panel_b, Pa(n,3), na, Fa, Pb, nb, Fb, row_a, row_b), mm.
    a = upstream / left / headboard side. F = features field WITHOUT the row step (build adds -SEAM_STEP*row)."""
    g2 = 0.5 * S.SEAM_GAP
    d = g2 + off
    main_D = (lambda s, y: _f(F.main_disp, s, y)) if (F is not None and hasattr(F, "main_disp")) else None
    head_D = (lambda x, z: _f(F.head_disp, x, z)) if (F is not None and hasattr(F, "head_disp")) else None
    zeros = lambda *a: np.zeros(np.broadcast(*[np.asarray(v) for v in a]).shape)
    mD = main_D or zeros
    hD = head_D or zeros
    out = []

    def side_of(s):
        return "L" if s < 0 else "R"

    # transverse suture seams (floor and side panels)
    for i, ys in enumerate(S.Y_SEAMS):
        if SU is not None:
            cl = np.asarray(SU.seam_centerline(ys, -S.S_MAX, S.S_MAX), float)
            seg = np.sqrt((np.diff(cl, axis=0) ** 2).sum(1))
            arc = np.concatenate([[0], np.cumsum(seg)])
            t = np.gradient(cl, axis=0)
            t /= np.maximum(np.linalg.norm(t, axis=1), 1e-12)[:, None]
            nrm = np.stack([-t[:, 1], t[:, 0]], 1)            # +y side (down panel) for a curve running toward +s
            pick = np.searchsorted(arc, np.arange(0, arc[-1], spacing))
            pick = np.unique(np.clip(pick, 0, len(cl) - 1))
            c, nn = cl[pick], nrm[pick]
            pa, pb = c - d * nn, c + d * nn                     # a = up (smaller y), b = down
            keep = (np.abs(_pt_poly_dist(pa, cl) - d) < 0.5) & (np.abs(_pt_poly_dist(pb, cl) - d) < 0.5)
            pa, pb, c = pa[keep], pb[keep], c[keep]
        else:
            sx = np.concatenate([np.arange(-S.X_FLAT + 100, S.X_FLAT, 100.0)])
            c = np.stack([sx, np.full_like(sx, ys)], 1)
            pa, pb = c - [0, d], c + [0, d]
        for grp, lo, hi in (("FLOOR", -S.X_FLAT, 0.0), ("FLOOR", 0.0, S.X_FLAT), ("SIDE", -S.S_MAX, -S.X_FLAT),
                            ("SIDE", S.X_FLAT, S.S_MAX)):
            m = (c[:, 0] > lo + 8) & (c[:, 0] < hi - 8)
            if not m.any():
                continue
            sd = side_of(0.5 * (lo + hi))
            Pa, na = _main_S_n(pa[m, 0], pa[m, 1])
            Pb, nb = _main_S_n(pb[m, 0], pb[m, 1])
            out.append(("Y%.0f %s_%s" % (ys, grp, sd), "%s_R%d_%s" % (grp, i + 1, sd), "%s_R%d_%s" % (grp, i + 2, sd),
                        Pa, na, mD(pa[m, 0], pa[m, 1]), Pb, nb, mD(pb[m, 0], pb[m, 1]), i + 1, i + 2))
    # longitudinal straight seams (s = 0, +-X_FLAT)
    for r_ in range(len(S.ROWS_Y) - 1):
        y = np.arange(S.ROWS_Y[r_] + 60, S.ROWS_Y[r_ + 1] - 60, spacing)
        for s0, A_, B_ in ((0.0, "FLOOR_R%d_L", "FLOOR_R%d_R"), (-S.X_FLAT, "SIDE_R%d_L", "FLOOR_R%d_L"),
                           (S.X_FLAT, "FLOOR_R%d_R", "SIDE_R%d_R")):
            sa, sb = np.full_like(y, s0 - d), np.full_like(y, s0 + d)
            Pa, na = _main_S_n(sa, y)
            Pb, nb = _main_S_n(sb, y)
            out.append(("S%.0f row%d" % (s0, r_ + 1), A_ % (r_ + 1), B_ % (r_ + 1), Pa, na, mD(sa, y), Pb, nb, mD(sb, y),
                        r_ + 1, r_ + 1))
    # front straight seam y = Y_FLOOR0: roll (FRONT_COVE) vs row-1 floor/side panels
    phi_a = d / S.R
    for grp, lo, hi in (("FLOOR", -S.X_FLAT, 0.0), ("FLOOR", 0.0, S.X_FLAT), ("SIDE", -S.S_MAX, -S.X_FLAT),
                        ("SIDE", S.X_FLAT, S.S_MAX)):
        s = np.arange(lo + 10, hi - 9.99, spacing)
        Pa, na = _roll_S_n(s, np.full_like(s, phi_a))
        yb = np.full_like(s, S.Y_FLOOR0 + d)
        Pb, nb = _main_S_n(s, yb)
        sd = "L" if hi <= 0 else "R"
        out.append(("Yfront %s_%s" % (grp, sd), "FRONT_COVE", "%s_R1_%s" % (grp, sd), Pa, na, np.zeros_like(s),
                    Pb, nb, mD(s, yb), 0, 1))
    # headboard / roll seams: bottom (z = R) and the two vertical corner seams (x = +-X_FLAT)
    x = np.arange(-S.X_FLAT + 10, S.X_FLAT - 9.99, spacing)
    Pa, na = _head_S_n(x, np.full_like(x, S.R + d))
    Pb, nb = _roll_S_n(x, np.full_like(x, 0.5 * np.pi - phi_a))
    out.append(("Head bottom", "FRONT_HEAD", "FRONT_COVE", Pa, na, hD(x, np.full_like(x, S.R + d)), Pb, nb, np.zeros_like(x),
                0, 0))
    z = np.arange(S.R + 10, S.H - 9.99, spacing)
    for sg in (-1.0, 1.0):
        xa = np.full_like(z, sg * (S.X_FLAT - d))
        Pa, na = _head_S_n(xa, z)
        sb = sg * (S.S_WALL0 + z - S.R)
        Pb, nb = _roll_S_n(sb, np.full_like(z, 0.5 * np.pi - phi_a))
        out.append(("Head side %s" % ("L" if sg < 0 else "R"), "FRONT_HEAD", "FRONT_COVE", Pa, na, hD(xa, z),
                    Pb, nb, np.zeros_like(z), 0, 0))
    return out, (main_D is not None)


def _mesh_seams(bvh, prefix, F, SU, Vector, max_step, off, spacing):
    """Working-surface step across every seam, sampled `off` mm inside each panel edge.

    step_down = (M_a - M_b) - (F_a - F_b): measured height drop from panel a to panel b with the (smooth,
    shared) feature field removed. Expected: SEAM_STEP*(row_b - row_a) -> 1 mm down going +y across
    transverse seams (incl. front cove -> row 1), 0 across longitudinal and headboard seams."""
    defs, corrected = _seam_sample_defs(F, SU, off, spacing)
    st = _seam_step()
    res = {"offset_from_edge_mm": off, "spacing_mm": spacing, "field_corrected": corrected, "per_seam": [],
           "suture_curve_used": SU is not None, "seam_step_mm": st, "tolerance_mm": max_step}
    MM = S.MM
    worst = 0.0
    tested = 0

    def cast(tree, P, n):
        Dm = np.full(len(P), np.nan)
        for i in range(len(P)):
            o = Vector(((P[i] + 30.0 * n[i]) * MM).tolist())
            hit, _nrm, _idx, _dist = tree.ray_cast(o, Vector((-n[i]).tolist()), 60.0 * MM)
            if hit is not None:
                Dm[i] = float(np.dot(np.array(hit) / MM - P[i], n[i]))
        return Dm

    for label, a, b, Pa, na, Fa, Pb, nb, Fb, ra, rb in defs:
        ta, tb = bvh.get(prefix + a), bvh.get(prefix + b)
        exp = st * (rb - ra)
        rec = {"seam": label, "a": a, "b": b, "samples": int(len(Pa)), "expected_step_down_mm": exp}
        if ta is None or tb is None:
            rec["status"] = "SKIPPED (panel missing: %s)" % ", ".join(x for x, t_ in ((a, ta), (b, tb)) if t_ is None)
            res["per_seam"].append(rec)
            continue
        Ma, Mb = cast(ta, Pa, na), cast(tb, Pb, nb)
        ok = np.isfinite(Ma) & np.isfinite(Mb)
        rec["hits_both"] = int(ok.sum())
        if ok.any():
            sd = ((Ma - Mb) - (Fa - Fb))[ok]
            err = np.abs(sd - exp)
            rec["step_down_mm"] = [_r(sd.min(), 4), _r(sd.mean(), 4), _r(sd.max(), 4)]
            rec["max_error_mm"] = _r(err.max(), 4)
            rec["p95_error_mm"] = _r(np.percentile(err, 95), 4)
            rec["systematic_error_mm"] = _r(abs(sd.mean() - exp), 4)
            rec["steps_up"] = int((sd <= 0).sum()) if exp > 0 else None
            rec["max_dev_from_field_a_mm"] = _r(np.abs(Ma - (Fa - st * ra))[ok].max(), 4)
            rec["max_dev_from_field_b_mm"] = _r(np.abs(Mb - (Fb - st * rb))[ok].max(), 4)
            worst_i = int(np.argmax(err))
            Pw = 0.5 * (Pa[ok][worst_i] + Pb[ok][worst_i])
            rec["worst_at_xyz_mm"] = [_r(v, 1) for v in Pw]
            if rec["max_error_mm"] < max_step and not rec["steps_up"]:
                rec["status"] = "PASS"
            elif (not rec["steps_up"] and rec["systematic_error_mm"] < 0.05
                  and max(rec["max_dev_from_field_a_mm"], rec["max_dev_from_field_b_mm"]) >= 0.4 * rec["max_error_mm"]):
                rec["status"] = "FAIL (tessellation; mean step OK)"
            else:
                rec["status"] = "FAIL"
            if rec["hits_both"] < 0.9 * len(Pa):
                rec["status"] += " (only %d/%d hits)" % (rec["hits_both"], len(Pa))
            worst = max(worst, rec["max_error_mm"])
            tested += 1
        else:
            rec["status"] = "NO HITS"
        res["per_seam"].append(rec)
    res["seams_tested"] = tested
    res["seams_total"] = len(defs)
    res["max_error_mm"] = _r(worst, 4) if tested else None
    res["pass"] = bool(tested and all(r_.get("status", "").startswith("PASS") for r_ in res["per_seam"]
                                      if "max_error_mm" in r_))
    return res


def _mesh_plugs(plug_faces, bvh, F, Vector):
    MM = S.MM
    out = {"count": 0, "per_plug": []}
    if not plug_faces:
        out["status"] = "no plug shells found (objects in a '*Fastener*' collection or material M_PLUG)"
        return out
    trees = list(bvh.items())
    devs, ana = [], []
    for oname, fc, shells in plug_faces:
        for k in shells:
            m = fc["shell"] == k
            cen, nrm, ar = fc["centroid"][m] / MM, fc["normal"][m], fc["area"][m]
            c0 = (cen * ar[:, None]).sum(0) / max(ar.sum(), 1e-30)
            # expected inward normal from the location (body frame)
            x, y, z = c0
            if y < 0.5 * S.R and z > S.R and abs(x) < S.X_FLAT:
                n_in, patch = np.array([0.0, 1.0, 0.0]), "head"
            elif abs(x) > S.W / 2 - 60 and z > S.R:
                n_in, patch = np.array([-np.sign(x), 0.0, 0.0]), "wall"
            elif z < 0.5 * S.R and abs(x) <= S.X_FLAT:
                n_in, patch = np.array([0.0, 0.0, 1.0]), "floor"
            else:
                n_in, patch = None, "other"
            if n_in is None:
                best = None
                for _nm, t in trees:
                    loc, nr, _i, dist = t.find_nearest(Vector((c0 * MM).tolist()))
                    if loc is not None and (best is None or dist < best[0]):
                        best = (dist, np.array(nr))
                n_in = best[1] if best else np.array([0.0, 0.0, 1.0])
            top = (nrm @ n_in) > 0.95
            if not top.any():
                continue
            proj = cen[top] @ n_in
            sel = proj > proj.max() - 0.05
            tc = (cen[top][sel] * ar[top][sel][:, None]).sum(0) / max(ar[top][sel].sum(), 1e-30)
            # nearest working-surface point on any panel
            best = None
            for _nm, t in trees:
                loc, nr, _i, dist = t.find_nearest(Vector((tc * MM).tolist()))
                if loc is not None and (best is None or dist < best[0]):
                    best = (dist, np.array(loc) / MM)
            rec = {"object": oname, "shell": int(k), "patch": patch, "top_centre_mm": [_r(v, 3) for v in tc]}
            if best is not None:
                rec["nearest_surface_dist_mm"] = _r(best[0] / MM, 4)
                rec["signed_mm"] = _r(float(np.dot(tc - best[1], n_in)), 4)
                devs.append(best[0] / MM)
            # analytic: offset of the top centre from the displaced working surface along n_in
            if F is not None:
                try:
                    if patch == "floor":
                        Dt = float(_f(F.floor_disp, np.array([x]), np.array([y]))[0]) + float(_row_offset(y))
                        rec["analytic_offset_mm"] = _r(tc[2] - Dt, 4)
                    elif patch == "head":
                        Dt = float(_f(F.head_disp, np.array([x]), np.array([z]))[0])
                        rec["analytic_offset_mm"] = _r(tc[1] - Dt, 4)
                    elif patch == "wall":
                        sgn = np.sign(x)
                        s_ = sgn * (S.S_WALL0 + z - S.R)
                        Dt = float(_f(F.main_disp, np.array([s_]), np.array([y]))[0]) + float(_row_offset(y))
                        rec["analytic_offset_mm"] = _r((S.W / 2 - sgn * tc[0]) - Dt, 4)
                    if "analytic_offset_mm" in rec:
                        ana.append(abs(rec["analytic_offset_mm"]))
                except Exception as e:
                    rec["analytic_error"] = str(e)[:100]
            out["per_plug"].append(rec)
    out["count"] = len(out["per_plug"])
    out["max_nearest_surface_dist_mm"] = _r(max(devs), 4) if devs else None
    out["max_abs_analytic_offset_mm"] = _r(max(ana), 4) if ana else None
    if len(out["per_plug"]) > 40:
        out["per_plug"] = sorted(out["per_plug"], key=lambda r: -abs(r.get("nearest_surface_dist_mm") or 0))[:40]
        out["per_plug_note"] = "40 worst shown"
    return out


# =====================================================================================  writers
def _json_default(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating,)):
        return _fl(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return str(o)


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items() if not str(k).startswith("_")}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.ndarray):
        return _clean(o.tolist())
    if isinstance(o, (float, np.floating)):
        return _fl(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def _md_table(rows, head):
    lines = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    for r in rows:
        lines.append("| " + " | ".join(_md_cell(v) for v in r) + " |")
    return "\n".join(lines)


def _md_cell(v):
    if v is None:
        return "-"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return ("%.4g" % v) if abs(v) < 1e5 else ("%.0f" % v)
    if isinstance(v, (list, tuple)):
        return ", ".join(_md_cell(x) for x in v) if len(v) else "none"
    return str(v).replace("|", "\\|").replace("\n", " ")


def _flat(d, prefix=""):
    rows = []
    for k, v in d.items():
        if str(k).startswith("_"):
            continue
        key = "%s%s" % (prefix, k)
        if isinstance(v, dict):
            rows += _flat(v, key + ".")
        else:
            rows.append((key, v))
    return rows


def _markdown(rep):
    out = ["# NOVEXIS Hydro-Shed liner -- QA report", ""]
    an = rep.get("analytic")
    if an:
        out += ["## Design-intent checklist", ""]
        out.append(_md_table([(c["id"], c["intent"], "**%s**" % c["status"], c["evidence"]) for c in an["checklist"]],
                             ["#", "Design intent", "Status", "Evidence"]))
        out.append("")
        for w in an.get("warnings", []):
            out.append("> WARNING: %s" % w)
        if an.get("warnings"):
            out.append("")
        if an.get("errors"):
            out += ["### Analytic errors", ""]
            for k, v in an["errors"].items():
                out.append("- `%s`: %s" % (k, v.strip().splitlines()[-1] if isinstance(v, str) else v))
            out.append("")
        key_rows = []
        ch, cr, dm = an.get("channels", {}), an.get("crowns", {}), an.get("domes", {})
        th, wg, hd, sm, fa, ms = (an.get(k, {}) for k in ("thickness", "wall_grooves", "headboard", "seams", "fasteners", "mass_estimate"))
        if ch:
            key_rows += [("Channel wall max slope @ y=%.0f" % ch["y_fade_end"]["y"], ch["y_fade_end"]["wall_max_slope_deg"], "deg"),
                         ("Channel wall max slope @ y=L", ch["y_tailgate"]["wall_max_slope_deg"], "deg"),
                         ("Channel width front -> rear", "%s -> %s" % (ch["width_front_mm"], ch["width_rear_mm"]), "mm"),
                         ("Channel width taper ratio", ch["taper_ratio"], "-"),
                         ("Channel open-area fraction (footprint)", ch["open_area_fraction_footprint"], "-"),
                         ("Channel open-area fraction (D < -0.01 mm)", ch["open_area_fraction_numeric_D<-0.01mm"], "-")]
        if cr:
            key_rows.append(("Land crown max slope", cr["crown_max_slope_deg"], "deg"))
        if dm:
            key_rows += [("Dome count", dm["count"], "-"), ("Dome W/H (measured)", dm["width_height_ratio"], "-"),
                         ("Dome coverage of land between seams (dome lands)", dm.get("coverage_pct_local"), "%"),
                         ("Dome coverage of all inner lands", dm["coverage_pct_of_inner_land"], "%"),
                         ("Dome coverage of floor", dm["coverage_pct_of_floor"], "%")]
        if th:
            key_rows += [("Min UHMWPE under floor channels", th["uhmwpe_min_under_channels_mm"], "mm"),
                         ("Min UHMWPE under wall grooves", th["uhmwpe_min_under_wall_grooves_mm"], "mm"),
                         ("Min UHMWPE under headboard channels", th["uhmwpe_min_under_headboard_grooves_mm"], "mm")]
        if wg:
            key_rows.append(("Wall groove descent angle", wg["descent_angle_deg"], "deg"))
        if sm:
            key_rows.append(("Suture seam gap (min..max)", "%s .. %s" % (sm["min_gap_mm"], sm["max_gap_mm"]), "mm"))
            ic = sm.get("interlock_condition", {})
            key_rows.append(("Interlock: male head vs female throat", "%s > %s" % (ic.get("male_head_width_mm"),
                                                                                  ic.get("female_throat_width_mm")), "mm"))
            key_rows.append(("Interlocking angle theta0", sm.get("theta0_deg"), "deg"))
        if fa:
            key_rows += [("Fastener count", fa["count_total"], "-"), ("Fastener min clearance", fa["min_clearance_mm"], "mm")]
        if ms:
            key_rows += [("Analytic liner mass (UHMWPE / steel / PU / total)",
                          "%s / %s / %s / %s" % (ms["uhmwpe_kg"], ms["steel_kg"], ms.get("sealant_pu_kg"), ms["total_kg"]), "kg"),
                         ("Liner mass / carry-back per cycle (0.4 t)", ms["liner_mass_over_carryback_per_cycle"], "-")]
        out += ["## Key numbers (analytic)", "", _md_table(key_rows, ["Quantity", "Value", "Unit"]), ""]
        if sm.get("per_seam"):
            out += ["## Suture seams", "", _md_table(
                [(k, v["min_gap_mm"], v["max_gap_mm"], v["edge_to_centerline_mm"], v["y_range"], v["max_segment_mm"],
                  v["up_edge_on_small_y_side"]) for k, v in sm["per_seam"].items()],
                ["Seam y", "Min gap", "Max gap", "Edge-centreline", "y range", "Max seg", "Up side ok"]), ""]
            im = sm.get("interlock_metrics")
            if isinstance(im, dict):
                out += ["Interlock metrics:", "", _md_table(_flat(im), ["Metric", "Value"]), ""]
        if fa.get("clearance_min"):
            out += ["## Fastener clearances (plug edge, mm)", "", _md_table(list(fa["clearance_min"].items()), ["To", "Min clearance"]), ""]
        out += ["## All analytic values", ""]
        for sec in ("channels", "crowns", "domes", "thickness", "wall_grooves", "headboard", "continuity",
                    "feature_fidelity", "fasteners", "mass_estimate"):
            if sec in an:
                out += ["### %s" % sec, "", _md_table(_flat(an[sec]), ["Key", "Value"]), ""]
    me = rep.get("mesh")
    if me:
        out += ["## Mesh report (%s)" % me.get("collection"), ""]
        if me.get("errors"):
            for k, v in me["errors"].items():
                out.append("- ERROR `%s`: %s" % (k, v.strip().splitlines()[-1] if isinstance(v, str) else v))
            out.append("")
        summ = [(k, v) for k, v in me.get("summary", {}).items()] + [("Objects", me.get("object_count")), ("By role", me.get("counts_by_role")),
                ("Panels found / expected", "%s / %s" % (me.get("panels", {}).get("found"), me.get("panels", {}).get("expected"))),
                ("Panels missing", me.get("panels", {}).get("missing")),
                ("Panels whose slot 0 is not M_UHMWPE", me.get("panels", {}).get("slot0_not_uhmwpe")),
                ("Objects failing topology", me.get("objects_failing")), ("All watertight", me.get("all_watertight"))]
        out += [_md_table(summ, ["Summary", "Value"]), ""]
        rows = []
        agg = {}
        for nm, st in me.get("objects", {}).items():
            kg = {}
            for d in st["materials"].values():
                kg[d["kind"]] = kg.get(d["kind"], 0.0) + (d["mass_kg"] or 0.0)
            if st.get("role") == "plug":
                a_ = agg.setdefault("plug", {"n": 0, "verts": 0, "faces": 0, "bnd": 0, "nm": 0, "loose": 0, "deg": 0,
                                             "wind": 0, "sc": 0, "sh": 0, "kg": 0.0, "bad": 0})
                a_["n"] += 1
                for k_, s_ in (("verts", "verts"), ("faces", "faces"), ("bnd", "boundary_edges"), ("nm", "non_manifold_edges"),
                               ("loose", "loose_verts"), ("deg", "degenerate_faces"), ("wind", "inconsistent_winding_edges"),
                               ("sc", "shells_closed"), ("sh", "shells")):
                    a_[k_] += st[s_]
                a_["kg"] += sum(kg.values())
                a_["bad"] += 0 if st["ok"] else 1
                continue
            rows.append((nm, st.get("role"), st["verts"], st["faces"], st["boundary_edges"], st["non_manifold_edges"],
                         st["loose_verts"], st["degenerate_faces"], st["inconsistent_winding_edges"],
                         "%d/%d" % (st["shells_closed"], st["shells"]), round(kg.get("uhmwpe", 0.0), 2),
                         round(kg.get("steel", 0.0), 2), round(kg.get("seal", 0.0), 3), "**OK**" if st["ok"] else "**FLAG**"))
        if "plug" in agg:
            a_ = agg["plug"]
            rows.append(("PLUG_* (%d objects)" % a_["n"], "plug", a_["verts"], a_["faces"], a_["bnd"], a_["nm"], a_["loose"],
                         a_["deg"], a_["wind"], "%d/%d" % (a_["sc"], a_["sh"]), round(a_["kg"], 3), 0.0, 0.0,
                         "**OK**" if a_["bad"] == 0 else "**FLAG (%d)**" % a_["bad"]))
        out += [_md_table(rows, ["Object", "Role", "Verts", "Faces", "Boundary", "Non-manifold", "Loose v", "Degenerate",
                                 "Bad winding", "Closed shells", "UHMWPE kg", "Steel kg", "PU kg", "Status"]), ""]
        if me.get("seal_overlap_note"):
            out += ["Note: %s." % me["seal_overlap_note"], ""]
        for w in me.get("warnings", [])[:20]:
            out.append("> WARNING: %s" % w)
        if me.get("warnings"):
            out.append("")
        if me.get("bbox_mm"):
            out += ["### Bounding box vs spec", "", _md_table(_flat(me["bbox_mm"]), ["Check", "Value"]), ""]
        if me.get("mass_kg"):
            out += ["### Mass", "", _md_table(_flat(me["mass_kg"]), ["Quantity", "Value"]), ""]
        if me.get("seam_continuity") or me.get("seam_continuity_interior"):
            for key, title in (("seam_continuity", "edge"), ("seam_continuity_interior", "interior")):
                sc = me.get(key)
                if not sc:
                    continue
                out += ["### Seam continuity, %s: step down a -> b sampled %.0f mm inside each panel edge "
                        "(expected SEAM_STEP x row change, tol %.2f mm)" % (title, sc.get("offset_from_edge_mm", 0),
                                                                           sc.get("tolerance_mm", 0)), "",
                        _md_table([(r["seam"], r["a"], r["b"], r.get("hits_both"), r.get("expected_step_down_mm"),
                                    r.get("step_down_mm"), r.get("systematic_error_mm"), r.get("p95_error_mm"),
                                    r.get("max_error_mm"), r.get("max_dev_from_field_a_mm"), r.get("max_dev_from_field_b_mm"),
                                    r.get("status")) for r in sc["per_seam"]],
                                  ["Seam", "Panel a", "Panel b", "Hits", "Expected", "Step down min/mean/max",
                                   "Systematic err", "p95 err", "Max err", "Dev a (field)", "Dev b (field)", "Status"]), ""]
                out += ["Dev a/b = deviation of each panel's mesh from its analytic working surface at the sample points "
                        "(tessellation). Systematic err = |mean step - expected|.", ""]
        pl = me.get("plugs")
        if pl:
            out += ["### Plug flushness", "", _md_table([(k, v) for k, v in pl.items() if k != "per_plug"], ["Key", "Value"]), ""]
    return "\n".join(out) + "\n"


def write_reports(out_dir=None, mesh=True, collection="NOVEXIS_Liner", name_prefix=""):
    """Write qa_report.json + qa_report.md. mesh=False works outside Blender."""
    out_dir = out_dir or S.PATHS["root"]
    rep = {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "analytic": analytic_report()}
    if mesh:
        try:
            rep["mesh"] = mesh_report(collection, name_prefix=name_prefix)
        except ImportError as e:
            rep["mesh"] = {"errors": {"import": "mesh_report needs Blender (%s)" % e}}
    rep = _clean(rep)
    os.makedirs(out_dir, exist_ok=True)
    jp = os.path.join(out_dir, "qa_report.json")
    mp = os.path.join(out_dir, "qa_report.md")
    with open(jp, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, default=_json_default)
    with open(mp, "w", encoding="utf-8") as fh:
        fh.write(_markdown(rep))
    return jp, mp


if __name__ == "__main__":
    import sys
    paths = write_reports(sys.argv[1] if len(sys.argv) > 1 else None, mesh=False)
    print("\n".join(paths))
