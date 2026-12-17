"""FEAT agent verification of liner/features.py. Run from project root: python liner/_dev/FEAT_verify.py"""
import math
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import liner.spec as spec  # noqa: E402
import liner.features as F  # noqa: E402

OUT = os.path.join(ROOT, "liner", "_dev")
rep = {}


def deg(slope):
    return math.degrees(math.atan(abs(slope)))


# ------------------------------------------------------------------ slopes
def max_slope_s(y, s0, s1, h=1e-3, fn=F.floor_disp):
    s = np.arange(s0, s1, h)
    D = fn(s, np.full_like(s, y))
    return np.max(np.abs(np.diff(D))) / h


y_full = spec.Y_FLOOR0 + spec.FLOOR_FADE_IN
# channel wall slope: channel at c = 50 (no dome/crown inside the channel)
for y in (y_full, spec.L):
    w = float(F.channel_width(y))
    rep[f"channel_wall_slope_deg@y={y:.0f}"] = deg(max_slope_s(y, 50 - w / 2, 50 + w / 2))
    rep[f"channel_wall_slope_analytic_deg@y={y:.0f}"] = deg(spec.CH_DEPTH * math.pi / w)


def crown_only(s, y):
    s, y = np.broadcast_arrays(np.asarray(s, float), np.asarray(y, float))
    D, _ = F._floor_parts(s.ravel(), y.ravel(), want_domes=False)
    return D.reshape(s.shape)


for y in (y_full, spec.L):
    hwl = 0.5 * (spec.CH_PITCH - float(F.channel_width(y)))
    rep[f"crown_slope_deg@y={y:.0f}"] = deg(max_slope_s(y, -hwl, hwl, fn=crown_only))
    rep[f"crown_slope_analytic_deg@y={y:.0f}"] = deg(spec.CROWN_H * math.pi / (2 * hwl))

# full-surface gradient magnitude over a dome-bearing patch (fine grid)
ss, yy = np.meshgrid(np.arange(-160, 160, 0.05), np.arange(2950, 3150, 0.05))
D = F.floor_disp(ss, yy)
gs = np.diff(D, axis=1) / 0.05
gy = np.diff(D, axis=0) / 0.05
g = np.sqrt(gs[:-1, :] ** 2 + gy[:, :-1] ** 2)
rep["max_surface_slope_deg(floor, incl domes)"] = deg(g.max())
# dome-only slope along s and y (dome + crown)
dome_c = F.dome_centers()
sc, ycd = dome_c[len(dome_c) // 2]
s_line = np.arange(sc - 12, sc + 12, 1e-3)
rep["dome+crown lateral slope deg"] = deg(np.max(np.abs(np.diff(F.floor_disp(s_line, ycd)))) / 1e-3)
y_line = np.arange(ycd - 22, ycd + 42, 1e-3)
rep["dome nose/tail slope deg"] = deg(np.max(np.abs(np.diff(F.floor_disp(sc, y_line)))) / 1e-3)

# ------------------------------------------------------------------ domes
rep["dome_count"] = int(dome_c.shape[0])
m = F.feature_metrics()
rep["dome_coverage_inner_land_pct(whole floor)"] = m["dome_coverage_inner_land_pct"]
rep["dome_coverage_floor_pct"] = m["dome_coverage_floor_pct"]
w_mean = 0.5 * (spec.CH_W_FRONT + spec.CH_W_REAR)
rep["dome_local_density_pct(footprint/(pitch*mean land))"] = 100 * m["dome_footprint_mm2"] / (spec.DOME_PITCH * (spec.CH_PITCH - w_mean))
# numeric coverage check on a fine grid over the full floor
ss, yy = np.meshgrid(np.arange(-1000, 1000, 0.5) + 0.25, np.arange(spec.Y_FLOOR0, spec.L, 0.5) + 0.25)
dd = F.dome_add(ss, yy)
cov = (dd > 0).sum() * 0.25
c0, p, n = F._channel_grid()
w = F.channel_width(yy)
u = (ss - c0) / p
j = np.floor(u)
inner = (j >= 0) & (j <= n - 2) & (np.abs(ss - (c0 + (j + 0.5) * p)) < 0.5 * (p - w))
rep["dome_coverage_numeric_inner_land_pct"] = 100 * cov / (inner.sum() * 0.25)
rep["dome_coverage_numeric_floor_pct"] = 100 * cov / (2000 * (spec.L - spec.Y_FLOOR0))
Dfull = F.floor_disp(ss, yy)
rep["floor_disp_min"] = float(Dfull.min())
rep["floor_disp_max"] = float(Dfull.max())
rep["floor_symmetric_max_err"] = float(np.max(np.abs(Dfull - F.floor_disp(-ss, yy))))
# dome footprints vs seam lines (+ half gap) and vs land edges
yc = dome_c[:, 1]
lo, hi = yc - spec.DOME_L_NOSE, yc + spec.DOME_L_TAIL
clear = np.inf
for ysm in spec.Y_SEAMS:
    d = np.where(hi < ysm, ysm - hi, np.where(lo > ysm, lo - ysm, -1.0))
    clear = min(clear, d.min())
rep["dome_footprint_min_clear_to_seam_edge_mm"] = clear - spec.SEAM_GAP / 2
rep["dome_lateral_margin_to_land_edge_mm(min, rear)"] = 0.5 * (spec.CH_PITCH - spec.CH_W_REAR) - spec.DOME_W / 2
rep["dome_y_range"] = (float(yc.min()), float(yc.max()))

# ------------------------------------------------------------------ continuity (C0 / C1)
def joint_jumps(fn, pts_line, h):
    """pts_line: list of (x0, evaluator(x)) joints; returns max value jump and max slope jump."""
    vj, sj = 0.0, 0.0
    for x0, ev in pts_line:
        eps = 1e-9
        vj = max(vj, abs(ev(x0 + eps) - ev(x0 - eps)))
        sl = (ev(x0) - ev(x0 - h)) / h
        sr = (ev(x0 + h) - ev(x0)) / h
        sj = max(sj, abs(sr - sl))
    return vj, sj


def ev_s(y):
    return lambda x: float(F.floor_disp(x, y))


def ev_y(s):
    return lambda x: float(F.floor_disp(s, x))


joints = []
for y in (200.0, 349.0, 1000.0, 2500.0, 5599.0):
    w = float(F.channel_width(y))
    for c in spec.CH_CENTERS:
        joints += [(c - w / 2, ev_s(y)), (c + w / 2, ev_s(y))]
# dome boundaries along s (through dome centres) and along y (nose tip, tail tip, nose/tail switch)
for sc_, yc_ in dome_c[::37]:
    joints += [(sc_ - 10.0, ev_s(yc_)), (sc_ + 10.0, ev_s(yc_))]
    joints += [(yc_ - spec.DOME_L_NOSE, ev_y(sc_)), (yc_ + spec.DOME_L_TAIL, ev_y(sc_)), (yc_, ev_y(sc_))]
    joints += [(yc_ + 5.0, ev_s(yc_ + 5.0))]  # generic interior line
    # off-axis boundary crossing along s at y = yc + 20
    hw = 10.0 * math.sqrt(1 - (20.0 / spec.DOME_L_TAIL) ** 2)
    joints += [(sc_ + hw, ev_s(yc_ + 20.0)), (sc_ - hw, ev_s(yc_ + 20.0))]
# floor fade start/end along y at channel centre and land centre
for s_ in (50.0, 0.0, -350.0):
    joints += [(spec.Y_FLOOR0, ev_y(s_)), (spec.Y_FLOOR0 + spec.FLOOR_FADE_IN, ev_y(s_))]
# outer strip / floor edge
joints += [(1000.0, lambda x: float(F.main_disp(x, 3000.0))), (-1000.0, lambda x: float(F.main_disp(x, 3000.0)))]
for h in (1e-3, 1e-4):
    vj, sj = joint_jumps(None, joints, h)
    rep[f"floor C0 max value jump (eps=1e-9)"] = vj
    rep[f"floor C1 max slope jump at joints, h={h:g}"] = sj
rep["floor joints tested"] = len(joints)

# brute-force fine grid finite differences (whole lines)
for h in (1e-2, 1e-3):
    worst_v, worst_s2 = 0.0, 0.0
    for y in (360.0, 1234.5, 2963.0, 4444.4, 5590.0):
        s = np.arange(-1005, 1005, h)
        D = F.floor_disp(s, np.full_like(s, y))
        dD = np.diff(D)
        worst_v = max(worst_v, np.abs(dD).max())
        worst_s2 = max(worst_s2, np.abs(np.diff(dD / h)).max())
    for s_ in (-200.0, 0.0, 300.0, 51.0):
        y = np.arange(140, 5610, h)
        D = F.floor_disp(np.full_like(y, s_), y)
        dD = np.diff(D)
        worst_v = max(worst_v, np.abs(dD).max())
        worst_s2 = max(worst_s2, np.abs(np.diff(dD / h)).max())
    rep[f"grid h={h:g}: max |dD| per step"] = worst_v
    rep[f"grid h={h:g}: max |d(slope)| per step"] = worst_s2

# wall / head continuity across fades
for h in (1e-3, 1e-4):
    js = []
    for z0 in spec.WG_Z_FADE:
        js.append((z0, lambda x: float(F.wall_disp(x, 3000.0 + 0.3))))
    for yv in (spec.WG_Y_FADE[0], spec.WG_Y_FADE[1]):
        js.append((yv, lambda x: float(F.wall_disp(500.0, x))))
    for z0 in spec.HB_Z_FADE:
        js.append((z0, lambda x: float(F.head_disp(-950.0, x))))
    js += [(-975.0, lambda x: float(F.head_disp(x, 500.0))), (-925.0, lambda x: float(F.head_disp(x, 500.0)))]
    a = math.radians(spec.WG_ANGLE)
    # groove edge in z at fixed y: zeta = 120k +- 20 -> z = (zeta - y sin a)/cos a
    yv = 3000.0
    for kk in (3, 4, 5):
        for e in (-20.0, 20.0):
            js.append(((kk * 120.0 + e - yv * math.sin(a)) / math.cos(a), lambda x: float(F.wall_disp(x, 3000.0))))
    vj, sj = joint_jumps(None, js, h)
    rep[f"wall/head C0 jump"] = vj
    rep[f"wall/head C1 slope jump, h={h:g}"] = sj
# main_disp at cove / wall boundaries
rep["main_disp at |s|=S_WALL0 (wall z=R, should be 0)"] = float(np.abs(F.main_disp([spec.S_WALL0, -spec.S_WALL0], 3000.0)).max())

# ------------------------------------------------------------------ fasteners
fp = F.fastener_positions()
fm, fh = fp["main"], fp["head"]
rep["fasteners_main"] = int(fm.shape[0])
rep["fasteners_head"] = int(fh.shape[0])
rep["fasteners per land"] = {float(v): int((fm[:, 0] == v).sum()) for v in np.unique(fm[:, 0])}
rep["fastener symmetric"] = bool(np.allclose(np.sort(fm[:, 0]), np.sort(-fm[:, 0])) and
                                  all(np.allclose(np.sort(fm[fm[:, 0] == v, 1]), np.sort(fm[fm[:, 0] == -v, 1])) for v in np.unique(fm[:, 0])))
rep["fastener min dist to Y_SEAMS"] = float(np.min(np.abs(fm[:, 1:2] - np.asarray(spec.Y_SEAMS)[None, :])))
rep["fastener min dist to y ends"] = float(min((fm[:, 1] - spec.Y_FLOOR0).min(), (spec.L - fm[:, 1]).min()))
rep["fastener min |s| / min dist to |s|=X_FLAT"] = (float(np.abs(fm[:, 0]).min()), float((spec.X_FLAT - np.abs(fm[:, 0])).min()))
# plug disc vs land + domes
ang = np.linspace(0, 2 * np.pi, 360, endpoint=False)
worst_land, worst_dome = np.inf, 0.0
for sv, yv in fm:
    for rr in (4.0, 8.0, 12.0):
        sx, yy_ = sv + rr * np.cos(ang), yv + rr * np.sin(ang)
        worst_dome = max(worst_dome, float(F.dome_add(sx, yy_).max()))
    wl = spec.CH_PITCH - float(F.channel_width(yv + 12))
    worst_land = min(worst_land, 0.5 * wl - spec.FAST_PLUG_D / 2)
rep["plug disc: max dome height under disc (0 = clear)"] = worst_dome
rep["plug disc: min lateral margin to land edge mm"] = worst_land
rep["no dome at plug sites"] = bool(F.dome_add(fm[:, 0], fm[:, 1]).max() == 0.0)
# gap along y between plug edge and neighbouring dome footprint
gaps = []
for sv, yv in fm:
    o = dome_c[np.abs(dome_c[:, 0] - sv) < 1e-6, 1]
    up = o[o < yv]
    dn = o[o > yv]
    if up.size:
        gaps.append((yv - 12) - (up.max() + spec.DOME_L_TAIL))
    if dn.size:
        gaps.append((dn.min() - spec.DOME_L_NOSE) - (yv + 12))
rep["plug-to-dome-footprint min gap along y mm"] = float(min(gaps))
rep["head plug x"] = sorted(set(fh[:, 0].tolist()))

# ------------------------------------------------------------------ sampling
def chk(pts, u0, u1, v0, v1):
    ok_in = bool(np.all((pts[:, 0] > u0) & (pts[:, 0] < u1) & (pts[:, 1] > v0) & (pts[:, 1] < v1)))
    uniq = np.unique(np.round(pts, 6), axis=0).shape[0] == pts.shape[0]
    return ok_in and uniq and pts.dtype == np.float64 and pts.ndim == 2 and pts.shape[1] == 2


t = time.perf_counter()
pf = F.sample_points_main(-1000.0, 0.0, 1500.0, 2900.0)
tf = time.perf_counter() - t
rep["samples floor panel 1000x1400"] = (int(pf.shape[0]), chk(pf, -1000, 0, 1500, 2900), round(tf, 3))
t = time.perf_counter()
ps = F.sample_points_main(1000.0, spec.S_MAX, 1500.0, 2900.0)
ts = time.perf_counter() - t
rep["samples side panel 885x1400"] = (int(ps.shape[0]), chk(ps, 1000, spec.S_MAX, 1500, 2900), round(ts, 3))
ph = F.sample_points_head(-spec.X_FLAT, spec.X_FLAT, spec.R, spec.H)
rep["samples head 2000x650"] = (int(ph.shape[0]), chk(ph, -spec.X_FLAT, spec.X_FLAT, spec.R, spec.H))
pr = F.sample_points_roll(-spec.S_MAX, spec.S_MAX, 0.0, math.pi / 2)
rep["samples roll"] = (int(pr.shape[0]), chk(pr, -spec.S_MAX, spec.S_MAX, 0, math.pi / 2))
pa = F.sample_points_main(-spec.S_MAX, spec.S_MAX, spec.Y_FLOOR0, spec.L)
rep["samples whole main patch"] = (int(pa.shape[0]), chk(pa, -spec.S_MAX, spec.S_MAX, spec.Y_FLOOR0, spec.L))
# samples across one channel / land on one row
row = pf[np.abs(pf[:, 1] - pf[0, 1]) < 1e-9]
w = float(F.channel_width(pf[0, 1]))
c = -50.0
rep["row samples within one channel incl edges"] = int(np.sum(np.abs(row[:, 0] - c) <= w / 2 + 1e-9))
xs_h = np.unique(ph[:, 0])
rep["head samples across channel at -950 incl edges"] = int(np.sum(np.abs(xs_h + 950.0) <= 25 + 1e-9))

# ------------------------------------------------------------------ timing
rng = np.random.default_rng(1)
s = rng.uniform(-1000, 1000, 1_000_000)
y = rng.uniform(spec.Y_FLOOR0, spec.L, 1_000_000)
F.floor_disp(s[:10], y[:10])
best = 1e9
for _ in range(3):
    t = time.perf_counter()
    F.floor_disp(s, y)
    best = min(best, time.perf_counter() - t)
rep["floor_disp 1e6 pts s"] = best
s2 = rng.uniform(-spec.S_MAX, spec.S_MAX, 1_000_000)
t = time.perf_counter()
F.main_disp(s2, y)
rep["main_disp 1e6 pts s"] = time.perf_counter() - t
t = time.perf_counter()
F._LAYOUT_CACHE.clear()
F.fastener_positions()
rep["layout (domes+fasteners) cold s"] = time.perf_counter() - t

for k, v in rep.items():
    print(f"{k}: {v}")
