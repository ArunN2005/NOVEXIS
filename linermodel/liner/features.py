"""
features.py -- surface displacement fields and adaptive sampling for the NOVEXIS Hydro-Shed liner.

Pure numpy (no bpy, no scipy). Every number comes from liner/spec.py; spec attributes are read at
CALL time (``spec.X``), so ``importlib.reload(liner.spec)`` is picked up without reloading this module.

Displacement convention (see spec.py): D > 0 raises the working surface toward the payload,
D < 0 is a groove / channel. Final point P = S + D * n_in.

Public API (INTERFACES.md):
    channel_width(y)                      floor channel width w(y), linear CH_W_FRONT -> CH_W_REAR
    floor_disp(s, y)                      channels + crowns + domes for |s| <= X_FLAT, else 0
    wall_disp(z, y)                       inclined side-wall grooves (z = height above floor datum)
    main_disp(s, y)                       dispatch over the U-section: floor | cove (0) | wall
    head_disp(x, z)                       vertical headboard channels
    roll_disp(s, phi)                     zeros (front cove is plain)
    dome_centers()                        (N,2) (s, yc) of every floor dome after seam skipping and
                                          WITHOUT the fastener sites (each plug replaces one dome)
    fastener_positions()                  {"main": (N,2) (s,y), "head": (M,2) (x,z)}
    sample_points_main(s0, s1, y0, y1)    adaptive interior samples, (N,2) float64
    sample_points_head(x0, x1, z0, z1)
    sample_points_roll(s0, s1, phi0, phi1)
    (sample_* also accept margin=0.0: drop points closer than that to the rectangle edges)
Helpers (also public, used by QA / drawings):
    ramp(t), fade4(v, (v0, v1, v2, v3)), dome_add(s, y), feature_metrics()

Optional spec hooks (used only if present in spec.py, otherwise the defaults shown):
    DOME_SKIP_LANDS = ()        inner-land indices without domes (e.g. (9,): the s = 0 seam land)
    RES_DOME_REFINE = 1         >1 refines sampling inside dome footprints (2 -> mesh error 0.42 -> 0.17 mm)
    FAST_SEAM_CLEAR = 70, FAST_END_CLEAR = 40, FAST_S_CLEAR = 15, FAST_HEAD_Z = (400, 650)
"""
import math

import numpy as np

try:  # normal package import (Blender / python -m liner.features)
    from . import spec
except ImportError:  # executed as a plain script
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import liner.spec as spec  # noqa: E402

_F64 = np.float64

# Fastener placement clearances. Not (yet) in spec.py -> read from spec if present, else these
# defaults (values from the build brief):
#   FAST_SEAM_CLEAR  plug centre to any transverse seam line (tabs reach SUT_AMPLITUDE+SUT_HEAD_R+gap/2 = 68)
#   FAST_END_CLEAR   plug centre to y = Y_FLOOR0 and y = L
#   FAST_S_CLEAR     plug centre to s = 0 and |s| = X_FLAT (longitudinal straight seams)
#   FAST_HEAD_Z      headboard plug heights
_FAST_DEFAULTS = {
    "FAST_SEAM_CLEAR": 70.0,
    "FAST_END_CLEAR": 40.0,
    "FAST_S_CLEAR": 15.0,
    "FAST_HEAD_Z": (400.0, 650.0),
}


def _sp(name):
    """spec value with a documented default for the few fastener clearances not in spec.py."""
    if hasattr(spec, name):
        return getattr(spec, name)
    return _FAST_DEFAULTS[name]


def _arrays(*args):
    """float64 arrays broadcast to a common shape."""
    return np.broadcast_arrays(*[np.asarray(a, dtype=_F64) for a in args])


# =============================================================================== smooth fades
def ramp(t):
    """sin^2(pi/2 * clamp(t, 0, 1)) -- C1 smooth 0 -> 1 (zero slope at both ends)."""
    t = np.clip(np.asarray(t, dtype=_F64), 0.0, 1.0)
    return np.sin(0.5 * np.pi * t) ** 2


def fade4(v, f):
    """4-point fade: 0 below f0, ramp up f0->f1, 1 until f2, ramp down f2->f3, 0 above f3."""
    v0, v1, v2, v3 = (float(a) for a in f)
    v = np.asarray(v, dtype=_F64)
    return ramp((v - v0) / (v1 - v0)) * ramp((v3 - v) / (v3 - v2))


def _floor_ramp(y):
    return ramp((np.asarray(y, dtype=_F64) - spec.Y_FLOOR0) / spec.FLOOR_FADE_IN)


# =============================================================================== floor
def channel_width(y):
    """Floor channel width w(y): CH_W_FRONT at Y_FLOOR0 -> CH_W_REAR at L (clamped outside)."""
    y = np.asarray(y, dtype=_F64)
    t = np.clip((y - spec.Y_FLOOR0) / (spec.L - spec.Y_FLOOR0), 0.0, 1.0)
    return spec.CH_W_FRONT + (spec.CH_W_REAR - spec.CH_W_FRONT) * t


def _channel_grid():
    """(c0, pitch, n) of the uniform floor channel lattice; validates CH_CENTERS against CH_PITCH."""
    c = np.asarray(spec.CH_CENTERS, dtype=_F64)
    p = float(spec.CH_PITCH)
    if c.size > 1 and not np.allclose(np.diff(c), p):
        raise ValueError("features: CH_CENTERS is not a uniform lattice with pitch CH_PITCH")
    return float(c[0]), p, int(c.size)


_LAYOUT_CACHE = {}

_LAYOUT_KEYS = ("CH_CENTERS", "CH_PITCH", "CH_W_FRONT", "CH_W_REAR", "L", "Y_FLOOR0", "X_FLAT",
                "DOME_W", "DOME_L_NOSE", "DOME_L_TAIL", "DOME_PITCH", "DOME_STAGGER", "DOME_Y_START",
                "DOME_Y_END", "DOME_SEAM_CLEAR", "DOME_H", "Y_SEAMS", "ROWS_Y", "FAST_PLUG_D",
                "FAST_LAND_EVERY", "FAST_PITCH_Y", "FAST_SEAM_CLEAR", "FAST_END_CLEAR", "FAST_S_CLEAR",
                "DOME_SKIP_LANDS", "CROWN_H", "CH_DEPTH", "FLOOR_FADE_IN")


def _layout_key():
    return tuple(repr(getattr(spec, k, None)) for k in _LAYOUT_KEYS)


def _layout():
    """Cached floor layout: dome lattice (with fastener sites removed) and floor fastener sites.
    Recomputed automatically when any relevant spec value changes (e.g. after reload(spec))."""
    key = _layout_key()
    if _LAYOUT_CACHE.get("key") != key:
        y0, valid_base = _base_dome_lattice()
        fast, fast_jk = _pick_floor_fasteners(y0, valid_base)
        valid = valid_base.copy()
        for j, k in fast_jk:
            valid[j, k] = False
        _LAYOUT_CACHE.clear()
        _LAYOUT_CACHE.update(key=key, y0=y0, valid=valid, valid_base=valid_base, fast_main=fast)
    return _LAYOUT_CACHE


def _dome_lattice():
    """(y0, valid): dome lattice of the final model (fastener sites have no dome)."""
    lay = _layout()
    return lay["y0"], lay["valid"]


def _base_dome_lattice():
    """Per inner land j: first lattice centre y0[j] and a validity table valid[j, k] for
    yc = y0[j] + k * DOME_PITCH (False = no dome: past DOME_Y_END, seam-skipped or land skipped).
    Fastener sites are NOT removed here (see _layout)."""
    _, _, n = _channel_grid()
    nl = n - 1
    p = float(spec.DOME_PITCH)
    y0 = np.array([spec.DOME_Y_START + (j % 2) * spec.DOME_STAGGER for j in range(nl)], dtype=_F64)
    counts = np.floor((spec.DOME_Y_END - y0) / p + 1e-9).astype(np.intp) + 1
    counts = np.maximum(counts, 0)
    kmax = int(max(1, counts.max()))
    skip_lands = set(int(j) for j in getattr(spec, "DOME_SKIP_LANDS", ()))
    valid = np.zeros((nl, kmax), dtype=bool)
    seams = np.asarray(spec.Y_SEAMS, dtype=_F64)
    for j in range(nl):
        if j in skip_lands or counts[j] == 0:
            continue
        yc = y0[j] + p * np.arange(counts[j])
        ok = (yc >= spec.DOME_Y_START - 1e-9) & (yc <= spec.DOME_Y_END + 1e-9)
        if seams.size:
            ok &= np.min(np.abs(yc[:, None] - seams[None, :]), axis=1) >= spec.DOME_SEAM_CLEAR
        valid[j, :counts[j]] = ok
    return y0, valid


def dome_centers():
    """(N,2) float64 array of (s, yc) for every floor dome, land-major (left to right), y increasing."""
    c0, p, _ = _channel_grid()
    y0, valid = _dome_lattice()
    jj, kk = np.nonzero(valid)
    s = c0 + (jj + 0.5) * p
    y = y0[jj] + kk * float(spec.DOME_PITCH)
    return np.column_stack([s, y]).astype(_F64)


def _floor_parts(s, y, want_domes=True, table=None):
    """Core floor evaluation on flat float64 arrays. Returns (D_channel+crown, D_dome).
    table: optional (y0, valid) dome lattice (default: final model lattice)."""
    c0, p, n = _channel_grid()
    D = np.zeros(s.shape, dtype=_F64)
    Dd = np.zeros(s.shape, dtype=_F64)
    infl = np.abs(s) <= spec.X_FLAT
    w = channel_width(y)
    rmp = _floor_ramp(y)
    u = (s - c0) / p

    # channels: D = -CH_DEPTH * ramp * cos^2(pi (s-c)/w)
    i = np.clip(np.rint(u), 0, n - 1)
    d = s - (c0 + i * p)
    idx = np.nonzero(infl & (np.abs(d) < 0.5 * w) & (rmp > 0.0))[0]
    if idx.size:
        D[idx] = -spec.CH_DEPTH * rmp[idx] * np.cos(np.pi * d[idx] / w[idx]) ** 2

    # inner lands j = 0..n-2 between channel j and j+1: crown + domes
    j = np.floor(u)
    dl = s - (c0 + (j + 0.5) * p)
    wl = p - w
    land = infl & (j >= 0) & (j <= n - 2) & (np.abs(dl) < 0.5 * wl)
    idx = np.nonzero(land & (rmp > 0.0))[0]
    if idx.size:
        D[idx] = spec.CROWN_H * rmp[idx] * np.cos(np.pi * dl[idx] / wl[idx]) ** 2

    if want_domes:
        hw = 0.5 * spec.DOME_W
        idx = np.nonzero(land & (np.abs(dl) < hw))[0]
        if idx.size:
            y0, valid = _dome_lattice() if table is None else table
            jj = j[idx].astype(np.intp)
            yy = y[idx]
            y0j = y0[jj]
            pd = float(spec.DOME_PITCH)
            # nearest footprint: footprint centre is yc + (L_TAIL - L_NOSE)/2
            k = np.rint((yy - y0j - 0.5 * (spec.DOME_L_TAIL - spec.DOME_L_NOSE)) / pd).astype(np.intp)
            ok = (k >= 0) & (k < valid.shape[1])
            ok &= valid[jj, np.clip(k, 0, valid.shape[1] - 1)]
            dy = yy - (y0j + k * pd)
            ly = np.where(dy < 0.0, spec.DOME_L_NOSE, spec.DOME_L_TAIL)
            r2 = (dl[idx] / hw) ** 2 + (dy / ly) ** 2
            ok &= r2 < 1.0
            sel = idx[ok]
            Dd[sel] = spec.DOME_H * (1.0 - r2[ok]) ** 2
    return D, Dd


def floor_disp(s, y):
    """Floor displacement: tapered cos^2 channels, cos^2 crowns on the 19 inner lands, streamlined
    domes on the crowns. |s| > X_FLAT -> 0. Vectorised, any broadcastable shapes."""
    s, y = _arrays(s, y)
    shp = s.shape
    D, Dd = _floor_parts(s.ravel(), y.ravel())
    return (D + Dd).reshape(shp)


def dome_add(s, y):
    """Dome contribution only (the part added on top of the crowned land)."""
    s, y = _arrays(s, y)
    shp = s.shape
    _, Dd = _floor_parts(s.ravel(), y.ravel())
    return Dd.reshape(shp)


# =============================================================================== walls / headboard
def wall_disp(z, y):
    """Side-wall inclined grooves. z = height above the floor datum (R + |s| - S_WALL0)."""
    z, y = _arrays(z, y)
    a = math.radians(spec.WG_ANGLE)
    zeta = z * math.cos(a) + y * math.sin(a)
    d = zeta - np.rint(zeta / spec.WG_PITCH) * spec.WG_PITCH
    f = fade4(z, spec.WG_Z_FADE) * ramp((y - spec.WG_Y_FADE[0]) / (spec.WG_Y_FADE[1] - spec.WG_Y_FADE[0]))
    D = np.zeros(z.shape, dtype=_F64)
    m = (np.abs(d) < 0.5 * spec.WG_W) & (f > 0.0)
    D[m] = -spec.WG_DEPTH * f[m] * np.cos(np.pi * d[m] / spec.WG_W) ** 2
    return D


def main_disp(s, y):
    """Main U-patch: floor for |s| <= X_FLAT, 0 on the coves, wall grooves for |s| >= S_WALL0."""
    s, y = _arrays(s, y)
    a = np.abs(s)
    D = np.zeros(s.shape, dtype=_F64)
    m = a <= spec.X_FLAT
    if np.any(m):
        D[m] = floor_disp(s[m], y[m])
    m = a >= spec.S_WALL0
    if np.any(m):
        D[m] = wall_disp(spec.R + a[m] - spec.S_WALL0, y[m])
    return D


def head_disp(x, z):
    """Headboard vertical channels at HB_CH_CENTERS (width HB_CH_W, depth HB_CH_DEPTH), faded in z."""
    x, z = _arrays(x, z)
    c = np.sort(np.asarray(spec.HB_CH_CENTERS, dtype=_F64))
    i = np.clip(np.searchsorted(c, x), 1, c.size - 1) if c.size > 1 else np.zeros(x.shape, np.intp)
    if c.size > 1:
        left = c[i - 1]
        right = c[i]
        cn = np.where(np.abs(x - left) <= np.abs(x - right), left, right)
    else:
        cn = np.full(x.shape, c[0])
    d = x - cn
    f = fade4(z, spec.HB_Z_FADE)
    D = np.zeros(x.shape, dtype=_F64)
    m = (np.abs(d) < 0.5 * spec.HB_CH_W) & (f > 0.0)
    D[m] = -spec.HB_CH_DEPTH * f[m] * np.cos(np.pi * d[m] / spec.HB_CH_W) ** 2
    return D


def roll_disp(s, phi):
    """Front cove (roll patch): no features."""
    s, phi = _arrays(s, phi)
    return np.zeros(s.shape, dtype=_F64)


# =============================================================================== fasteners
def _fastened_floor_lands():
    """Inner lands to fasten: symmetric about the centre land, never the centre land itself
    (the s = 0 seam runs along it). every=3 -> offsets 2, 5, 8 -> j in {1,4,7,11,14,17}."""
    _, _, n = _channel_grid()
    nl = n - 1
    mid = (nl - 1) / 2.0
    every = int(spec.FAST_LAND_EVERY)
    lands = set()
    o = every - 1 if every > 1 else 1
    while mid - o >= 0:
        for j in (mid - o, mid + o):
            if float(j).is_integer() and 0 <= j < nl:
                lands.add(int(j))
        o += every
    return sorted(lands)


def _select_even(cands, pitch):
    """Pick ~evenly spaced (about `pitch`) values from sorted candidates, keeping both ends."""
    if cands.size == 0:
        return cands
    if cands.size == 1:
        return cands.copy()
    span = cands[-1] - cands[0]
    n = max(1, int(round(span / pitch))) + 1
    targets = np.linspace(cands[0], cands[-1], n)
    pick = np.unique(np.abs(cands[None, :] - targets[:, None]).argmin(axis=1))
    return cands[pick]


def _pick_floor_fasteners(y0, valid_base):
    """Floor plug sites. Each plug REPLACES one dome: candidates are the (seam-filtered) dome sites on
    the fastened lands; a site qualifies if its centre is >= FAST_SEAM_CLEAR from every Y_SEAMS line,
    >= FAST_END_CLEAR from y = Y_FLOOR0 and y = L, the plug disc lies inside the land and does not touch
    the neighbouring dome footprints (with its own dome removed). Per panel row, ~every FAST_PITCH_Y,
    first and last qualifying sites kept. Returns ((N,2) (s, y), [(j, k), ...])."""
    c0, p, n = _channel_grid()
    r_plug = 0.5 * spec.FAST_PLUG_D
    seam_clear = float(_sp("FAST_SEAM_CLEAR"))
    end_clear = float(_sp("FAST_END_CLEAR"))
    s_clear = float(_sp("FAST_S_CLEAR"))
    pd = float(spec.DOME_PITCH)
    seams = np.asarray(spec.Y_SEAMS, dtype=_F64)
    rows = np.asarray(spec.ROWS_Y, dtype=_F64)
    # disc test points: centre + 3 rings (dome-overlap / land-containment checks)
    na = 64
    ang = np.tile(np.linspace(0.0, 2.0 * np.pi, na, endpoint=False), 3)
    rad = np.repeat([r_plug / 3.0, 2.0 * r_plug / 3.0, r_plug], na)
    ox = np.concatenate([[0.0], rad * np.cos(ang)])
    oy = np.concatenate([[0.0], rad * np.sin(ang)])

    sites, jk = [], []
    for j in _fastened_floor_lands():
        lc = c0 + (j + 0.5) * p
        if min(abs(lc), abs(abs(lc) - spec.X_FLAT)) < s_clear:
            continue
        ks = np.nonzero(valid_base[j])[0]
        yc = y0[j] + ks * pd
        ok = (yc >= spec.Y_FLOOR0 + end_clear) & (yc <= spec.L - end_clear)
        if seams.size:
            ok &= np.min(np.abs(yc[:, None] - seams[None, :]), axis=1) >= seam_clear
        good = []
        for k, yv in zip(ks[ok], yc[ok]):
            ss, yy = lc + ox, yv + oy
            wl = spec.CH_PITCH - channel_width(yy)
            if not np.all(np.abs(ss - lc) + 1e-9 <= 0.5 * wl):
                continue
            tab = valid_base.copy()
            tab[j, k] = False
            _, dd = _floor_parts(ss, yy, True, (y0, tab))
            if np.any(dd > 0.0):
                continue
            good.append((int(k), float(yv)))
        if not good:
            continue
        gk = np.array([g[0] for g in good], dtype=np.intp)
        gy = np.array([g[1] for g in good], dtype=_F64)
        for a, b in zip(rows[:-1], rows[1:]):
            m = (gy > a) & (gy < b)
            if not np.any(m):
                continue
            seg_y, seg_k = gy[m], gk[m]
            pick = _select_even(seg_y, spec.FAST_PITCH_Y)
            for yv in pick:
                sites.append((lc, yv))
                jk.append((j, int(seg_k[np.argmin(np.abs(seg_y - yv))])))
    arr = np.asarray(sites, dtype=_F64).reshape(-1, 2)
    if arr.shape[0]:
        order = np.lexsort((arr[:, 1], arr[:, 0]))
        arr = arr[order]
        jk = [jk[i] for i in order]
    return arr, jk


def fastener_positions():
    """{"main": (N,2) (s, y) floor plug centres, "head": (M,2) (x, z) headboard plug centres}.
    Floor: each plug replaces one dome on every FAST_LAND_EVERY-th inner land (symmetric about s = 0,
    never the centre land); dome_centers()/floor_disp() have no dome at these sites, the plug sits on
    the crowned land. Head: lands between HB channels, every FAST_LAND_EVERY-th, symmetric about x=0,
    at heights FAST_HEAD_Z."""
    r_plug = 0.5 * spec.FAST_PLUG_D
    main = _layout()["fast_main"].copy()

    # headboard: lands between HB channels, every FAST_LAND_EVERY-th, symmetric about x = 0
    c = np.sort(np.asarray(spec.HB_CH_CENTERS, dtype=_F64))
    lcs = 0.5 * (c[:-1] + c[1:])
    nl = lcs.size
    every = int(spec.FAST_LAND_EVERY)
    mid = (nl - 1) / 2.0
    xs = []
    for jj in range(nl):
        off = abs(jj - mid)
        if float(off).is_integer() and int(off) % every == 0:
            xs.append(lcs[jj])
        elif not float(mid).is_integer() and (off - 0.5) % every == 0:
            xs.append(lcs[jj])
    xs = [x for x in xs if abs(x) + r_plug <= spec.X_FLAT - 0.5 * spec.SEAM_GAP]
    head = np.asarray([(x, z) for x in xs for z in _sp("FAST_HEAD_Z")], dtype=_F64).reshape(-1, 2)
    if head.size:
        head = head[np.lexsort((head[:, 1], head[:, 0]))]
    return {"main": main, "head": head}


# =============================================================================== sampling
def _lattice(lo, hi, origin, step):
    """origin + k*step values strictly inside (lo, hi)."""
    if hi <= lo:
        return np.zeros(0, dtype=_F64)
    k0 = int(math.floor((lo - origin) / step))
    k1 = int(math.ceil((hi - origin) / step))
    v = origin + step * np.arange(k0, k1 + 1, dtype=_F64)
    return v[(v > lo) & (v < hi)]


def _even_div(a, b, step):
    """Points a..b (both included) with uniform spacing <= step."""
    n = max(1, int(math.ceil((b - a) / step - 1e-9)))
    return a + (b - a) * np.arange(n + 1, dtype=_F64) / n


def _clip_rect(pts, u0, u1, v0, v1, margin):
    if pts.size == 0:
        return np.zeros((0, 2), dtype=_F64)
    m = ((pts[:, 0] > u0 + margin) & (pts[:, 0] < u1 - margin)
         & (pts[:, 1] > v0 + margin) & (pts[:, 1] < v1 - margin))
    return pts[m]


def _dedupe(pts, tol=1e-6):
    """Drop duplicate points (rounded to tol), keep first occurrence order-stable."""
    if pts.shape[0] == 0:
        return np.ascontiguousarray(pts, dtype=_F64).reshape(0, 2)
    key = np.round(pts / tol).astype(np.int64)
    _, idx = np.unique(key, axis=0, return_index=True)
    return np.ascontiguousarray(pts[np.sort(idx)], dtype=_F64)


def _land_offsets(hw):
    """Normalised-free lateral sample offsets across a land of half-width hw (R,1) -> (R, n-2),
    edges excluded (they coincide with the channel edges). RES_LAND_SAMPLES samples incl. edges:
    dome zone |d| <= DOME_W/2 gets RES_LAND_SAMPLES-4 uniform samples, each flank one midpoint;
    falls back to uniform when the flank is too narrow."""
    n = int(spec.RES_LAND_SAMPLES)
    a = 0.5 * spec.DOME_W
    uni = hw * np.linspace(-1.0, 1.0, n)[None, 1:-1]
    nd = n - 4
    if nd < 3:
        return uni
    dz = np.broadcast_to(np.linspace(-a, a, nd)[None, :], (hw.shape[0], nd))
    fl = 0.5 * (a + hw)
    foc = np.concatenate([-fl, dz, fl], axis=1)
    use_foc = (hw - a) >= 2.0  # flank at least 2 mm wide
    return np.where(use_foc, foc, uni)


def _floor_samples(y_rows):
    """(N,2) floor samples on the given rows, |s| <= X_FLAT, taper-adaptive per row."""
    if y_rows.size == 0:
        return np.zeros((0, 2), dtype=_F64)
    c0, p, n = _channel_grid()
    c = c0 + p * np.arange(n, dtype=_F64)
    R = y_rows.size
    w = channel_width(y_rows)[:, None]                                   # (R,1)
    u = np.linspace(-0.5, 0.5, int(spec.RES_CH_SAMPLES))
    ch = (c[None, :, None] + w[:, :, None] * u[None, None, :]).reshape(R, -1)
    lc = 0.5 * (c[:-1] + c[1:])
    hw = 0.5 * (p - w)                                                    # (R,1)
    off = _land_offsets(hw)                                               # (R,m)
    la = (lc[None, :, None] + off[:, None, :]).reshape(R, -1)
    # outer flat strips: from the outermost channel edges to +-X_FLAT, ~RES_FLOOR_ROW spacing
    step = float(spec.RES_FLOOR_ROW)
    e_r = c[-1] + 0.5 * w                                                 # (R,1)
    e_l = c[0] - 0.5 * w
    gap_max = max(spec.X_FLAT - (c[-1] + 0.5 * min(spec.CH_W_FRONT, spec.CH_W_REAR)),
                  (c[0] - 0.5 * min(spec.CH_W_FRONT, spec.CH_W_REAR)) + spec.X_FLAT, 0.0)
    nout = max(1, int(math.ceil(gap_max / step)))
    t = np.linspace(0.0, 1.0, nout + 1)[None, 1:]
    right = e_r + (spec.X_FLAT - e_r) * t
    left = e_l + (-spec.X_FLAT - e_l) * t
    S = np.concatenate([ch, la, right, left], axis=1)
    Y = np.broadcast_to(y_rows[:, None], S.shape)
    pts = np.column_stack([S.ravel(), Y.ravel()])
    pts = pts[np.abs(pts[:, 0]) <= spec.X_FLAT + 1e-9]
    return pts


def _dome_refine_samples(s0, s1, y0, y1):
    """Optional extra samples inside dome footprints (spec.RES_DOME_REFINE = f > 1, default off):
    lateral dome-zone spacing / f and row spacing RES_FLOOR_ROW / f, on lattices that contain the
    base samples (so no near-duplicates). Only points with r2 < 1 are added."""
    f = int(getattr(spec, "RES_DOME_REFINE", 1))
    if f <= 1:
        return np.zeros((0, 2), dtype=_F64)
    dc = dome_centers()
    a = 0.5 * spec.DOME_W
    m = ((dc[:, 0] + a > s0) & (dc[:, 0] - a < s1)
         & (dc[:, 1] + spec.DOME_L_TAIL > y0) & (dc[:, 1] - spec.DOME_L_NOSE < y1))
    dc = dc[m]
    if dc.shape[0] == 0:
        return np.zeros((0, 2), dtype=_F64)
    nd = max(3, int(spec.RES_LAND_SAMPLES) - 4)
    lat = np.linspace(-a, a, (nd - 1) * f + 1)
    step = spec.RES_FLOOR_ROW / f
    # row lattice offsets relative to each dome centre (dome centres need not sit on the lattice)
    k0 = np.floor((dc[:, 1] - spec.DOME_L_NOSE - spec.Y_FLOOR0) / step)
    nrow = int(math.ceil((spec.DOME_L_NOSE + spec.DOME_L_TAIL) / step)) + 2
    rows = spec.Y_FLOOR0 + (k0[:, None] + np.arange(nrow)[None, :]) * step      # (M, nrow)
    S = np.broadcast_to(dc[:, 0][:, None, None] + lat[None, None, :], (dc.shape[0], nrow, lat.size))
    Y = np.broadcast_to(rows[:, :, None], S.shape)
    dy = Y - dc[:, 1][:, None, None]
    ly = np.where(dy < 0.0, spec.DOME_L_NOSE, spec.DOME_L_TAIL)
    r2 = ((S - dc[:, 0][:, None, None]) / a) ** 2 + (dy / ly) ** 2
    ridx = (k0[:, None] + np.arange(nrow)[None, :]).astype(np.int64)                # global row index
    on_base = ((ridx % f) == 0)[:, :, None] & ((np.arange(lat.size) % f) == 0)[None, None, :]
    keep = (r2 < 1.0) & ~on_base   # base samples already exist there (exclude -> no near-duplicates)
    return np.column_stack([S[keep], Y[keep]]).astype(_F64)


def sample_points_main(s0, s1, y0, y1, margin=0.0):
    """Adaptive interior samples of the main (s, y) patch strictly inside (s0,s1) x (y0,y1).
    Floor (|s| <= X_FLAT): rows every RES_FLOOR_ROW (global lattice from Y_FLOOR0); per row
      RES_CH_SAMPLES across each channel and RES_LAND_SAMPLES across each land using that row's w(y);
      outer flat strips at ~RES_FLOOR_ROW.
    Coves: ~RES_COVE_S (uniform division of the arc) x RES_COVE_Y.
    Walls: ~RES_WALL x RES_WALL.
    `margin` (optional) additionally drops points within that distance of the rectangle edges."""
    s0, s1, y0, y1 = float(s0), float(s1), float(y0), float(y1)
    if s1 < s0:
        s0, s1 = s1, s0
    if y1 < y0:
        y0, y1 = y1, y0
    out = []
    XF, SW0, SMAX = float(spec.X_FLAT), float(spec.S_WALL0), float(spec.S_MAX)
    # floor
    if s1 > -XF and s0 < XF:
        rows = _lattice(y0, y1, spec.Y_FLOOR0, spec.RES_FLOOR_ROW)
        out.append(_floor_samples(rows))
        out.append(_dome_refine_samples(s0, s1, y0, y1))
    # coves (both sides), strictly between X_FLAT and S_WALL0
    sc = _even_div(XF, SW0, spec.RES_COVE_S)[1:-1]
    sc = np.concatenate([-sc[::-1], sc])
    sc = sc[(sc > s0) & (sc < s1)]
    if sc.size:
        yc = _lattice(y0, y1, spec.Y_FLOOR0, spec.RES_COVE_Y)
        if yc.size:
            S, Y = np.meshgrid(sc, yc)
            out.append(np.column_stack([S.ravel(), Y.ravel()]))
    # walls (both sides), S_WALL0 <= |s| <= S_MAX (beyond S_MAX: continue the lattice)
    smax = max(SMAX, abs(s0), abs(s1))
    sw = _even_div(SW0, SMAX, spec.RES_WALL)
    if smax > SMAX:
        sw = np.concatenate([sw, SMAX + spec.RES_WALL * np.arange(1, int(math.ceil((smax - SMAX) / spec.RES_WALL)) + 1)])
    sw = np.concatenate([-sw[::-1], sw])
    sw = sw[(sw > s0) & (sw < s1)]
    if sw.size:
        yw = _lattice(y0, y1, spec.Y_FLOOR0, spec.RES_WALL)
        if yw.size:
            S, Y = np.meshgrid(sw, yw)
            out.append(np.column_stack([S.ravel(), Y.ravel()]))
    if not out:
        return np.zeros((0, 2), dtype=_F64)
    pts = np.concatenate(out, axis=0).astype(_F64)
    return _dedupe(_clip_rect(pts, s0, s1, y0, y1, margin))


def _head_x_values(x0, x1):
    """Sorted 1D x samples: >= max(11, ceil(HB_CH_W/RES_HEAD)+1) across each channel (edges incl.),
    ~RES_HEAD elsewhere."""
    c = np.sort(np.asarray(spec.HB_CH_CENTERS, dtype=_F64))
    hw = 0.5 * spec.HB_CH_W
    step = float(spec.RES_HEAD)
    nch = max(11, int(math.ceil(spec.HB_CH_W / step - 1e-9)) + 1)
    lo = min(x0, -spec.X_FLAT, c[0] - hw) - step
    hi = max(x1, spec.X_FLAT, c[-1] + hw) + step
    vals = []
    prev = lo
    for ci in c:
        a, b = ci - hw, ci + hw
        if a > prev:
            vals.append(_even_div(prev, a, step))
        vals.append(np.linspace(a, b, nch))
        prev = b
    if hi > prev:
        vals.append(_even_div(prev, hi, step))
    v = np.unique(np.round(np.concatenate(vals), 9))
    return v


def sample_points_head(x0, x1, z0, z1, margin=0.0):
    """Headboard (x, z) samples strictly inside (x0,x1) x (z0,z1): RES_HEAD grid, >= 11 across each
    channel."""
    x0, x1, z0, z1 = float(x0), float(x1), float(z0), float(z1)
    if x1 < x0:
        x0, x1 = x1, x0
    if z1 < z0:
        z0, z1 = z1, z0
    xs = _head_x_values(x0, x1)
    xs = xs[(xs > x0) & (xs < x1)]
    zs = _lattice(z0, z1, spec.R, spec.RES_HEAD)
    if xs.size == 0 or zs.size == 0:
        return np.zeros((0, 2), dtype=_F64)
    X, Z = np.meshgrid(xs, zs)
    pts = np.column_stack([X.ravel(), Z.ravel()]).astype(_F64)
    return _dedupe(_clip_rect(pts, x0, x1, z0, z1, margin))


def sample_points_roll(s0, s1, phi0, phi1, margin=0.0):
    """Front-cove (s, phi) samples strictly inside: RES_ROLL_S in s (lattice from s = 0) and
    RES_ROLL_PHI_DEG (in radians) in phi (lattice from phi = 0). `margin` applies to both axes in
    their own units (mm / rad)."""
    s0, s1, phi0, phi1 = float(s0), float(s1), float(phi0), float(phi1)
    if s1 < s0:
        s0, s1 = s1, s0
    if phi1 < phi0:
        phi0, phi1 = phi1, phi0
    ss = _lattice(s0, s1, 0.0, spec.RES_ROLL_S)
    ps = _lattice(phi0, phi1, 0.0, math.radians(spec.RES_ROLL_PHI_DEG))
    if ss.size == 0 or ps.size == 0:
        return np.zeros((0, 2), dtype=_F64)
    S, P = np.meshgrid(ss, ps)
    pts = np.column_stack([S.ravel(), P.ravel()]).astype(_F64)
    return _dedupe(_clip_rect(pts, s0, s1, phi0, phi1, margin))


# =============================================================================== metrics
def feature_metrics():
    """Analytic / numeric summary of the feature fields (for QA and drawings)."""
    c0, p, n = _channel_grid()
    domes = dome_centers()
    y_full = spec.Y_FLOOR0 + spec.FLOOR_FADE_IN
    w_full, w_rear = float(channel_width(y_full)), float(channel_width(spec.L))
    wl_front, wl_rear = p - float(channel_width(spec.Y_FLOOR0)), p - w_rear
    ch_slope = lambda w: math.degrees(math.atan(spec.CH_DEPTH * math.pi / w))
    cr_slope = lambda wl: math.degrees(math.atan(spec.CROWN_H * math.pi / wl))
    dome_area = 0.5 * math.pi * (0.5 * spec.DOME_W) * (spec.DOME_L_NOSE + spec.DOME_L_TAIL)
    span = spec.L - spec.Y_FLOOR0
    w_mean = 0.5 * (spec.CH_W_FRONT + spec.CH_W_REAR)
    land_area = (n - 1) * (p - w_mean) * span
    floor_area = 2.0 * spec.X_FLAT * span
    fp = fastener_positions()
    return {
        "channel_wall_slope_deg_full_depth_front": ch_slope(w_full),
        "channel_wall_slope_deg_rear": ch_slope(w_rear),
        "crown_slope_deg_max": cr_slope(min(wl_front, wl_rear)),
        "dome_count": int(domes.shape[0]),
        "dome_footprint_mm2": dome_area,
        "dome_coverage_inner_land_pct": 100.0 * domes.shape[0] * dome_area / land_area,
        "dome_coverage_floor_pct": 100.0 * domes.shape[0] * dome_area / floor_area,
        "fasteners_main": int(fp["main"].shape[0]),
        "fasteners_head": int(fp["head"].shape[0]),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(feature_metrics(), indent=2))
