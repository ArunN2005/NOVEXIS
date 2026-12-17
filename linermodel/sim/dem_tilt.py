"""
DEM tilt test: does the Hydro-Shed surface release wet, sticky ore better than a flat surface?

Mirrors the Stage-3 rig: a 200 x 200 mm floor tile carrying a compacted layer of cohesive particles is
tilted from 0 to 60 deg (tailgate opens at the start of the tilt). We record the fraction of material still
on the tile versus angle, the release angles, and the residual (carry-back) mass.

Model (soft-sphere DEM, numba-parallel CPU):
  * spheres, r = 2 mm +-15 %, density 3500 kg/m^3 (coarse-grained wet iron-ore fines + clay)
  * linear spring-dashpot normal force (restitution 0.3)
  * Coulomb friction, velocity-regularised (no rotation: approximates angular grains)
  * cohesion = liquid-bridge style: constant pull-off force while in contact, decaying linearly to zero over a
    rupture gap of 10 % of the radius. Strength is set as a Bond number Bo = F_cohesion / mean particle weight
    (coarse-graining keeps the bulk cohesion/weight ratio of real fines instead of the real per-grain force)
  * wall = exact liner heightfield from liner/features.py (or flat), contact along the local surface normal
  * tile periodic across x (the channel pattern repeats every 200 mm), headboard plane at y = 0,
    open tailgate edge at y = 200 mm (gate closed during compaction)

Usage:
  python -I sim/dem_tilt.py quick                    # short stability/speed check
  python -I sim/dem_tilt.py run <surface> <moisture> # one case -> sim/results/<surface>_<moisture>.npz
  python -I sim/dem_tilt.py all                      # all 9 cases
"""
import json
import math
import os
import sys
import time

import numpy as np
import numba as nb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "sim", "results")

# ------------------------------------------------------------------ assumptions (all SI)
G = 9.81
R_MEAN, R_SPREAD = 2.0e-3, 0.15
RHO = 3500.0
LX, LY = 0.200, 0.200
TILE_S0, TILE_Y0 = -600.0, 2000.0     # mm, tile origin in liner coords (lands 3..5, row 2, no seams)
FILL_H = 0.025                        # m nominal layer above the datum
KN = 1000.0                           # N/m (overlap stays < ~3 % of r)
E_REST = 0.3
MU_PP = 0.6
V_EPS = 2.0e-4                        # m/s friction regularisation
RUP = 0.10                            # liquid-bridge rupture gap / radius
DT = 4.0e-5                           # 0.15 x sqrt(m_min/KN)

T_COMPACT, G_COMPACT = 0.25, 8.0      # compaction under ~8 g (mimics payload overburden)
T_RELAX = 0.15
TILT_RATE = 30.0                      # deg/s
TILT_MAX = 60.0
T_HOLD = 0.8
REC_EVERY = 0.02                      # s
SNAP_EVERY = 0.05                     # s

SURFACES = {   # name: (geometry, wall friction, wall adhesion factor vs particle-particle cohesion)
    "steel_flat":   ("flat",      0.50, 1.00),
    "uhmwpe_flat":  ("flat",      0.30, 0.60),
    "hydroshed":    ("hydroshed", 0.30, 0.60),
    # shape-variant sweep (all UHMWPE material, only the geometry changes)
    "channels_only":  ("channels_only",  0.30, 0.60),   # tapered channels, flat lands, no domes
    "crowned_channels": ("crowned_channels", 0.30, 0.60),  # channels + crowned lands, no domes
    "domes_only":     ("domes_only",     0.30, 0.60),   # domes on a flat sheet, no channels
    "shallow_hs":     ("shallow_hs",     0.30, 0.60),   # full Hydro-Shed with 5 mm channels (half depth)
    "chevron":        ("chevron",        0.30, 0.60),   # deck-style V grooves, 6 mm deep, 35 deg to flow
}
VARIANTS = ["uhmwpe_flat", "channels_only", "crowned_channels", "domes_only", "shallow_hs", "chevron",
            "hydroshed"]
MOISTURE = {   # name: Bond number of particle-particle cohesion
    "m15": 2.0,
    "m22": 4.0,
    "m30": 6.0,
}


# ------------------------------------------------------------------ heightfield
def heightfield(geom, h=0.5e-3):
    nx = int(round(LX / h))
    ys = np.arange(-0.01, LY + 0.004, h)
    xs = np.arange(nx) * h
    if geom == "flat":
        D = np.zeros((len(ys), nx))
    elif geom == "hydroshed":
        from liner import features
        S, Y = np.meshgrid(TILE_S0 + xs * 1e3, TILE_Y0 + ys * 1e3)
        D = np.asarray(features.main_disp(S, Y), dtype=np.float64) * 1e-3
    elif geom == "chevron":
        X, Y = np.meshgrid(xs * 1e3, ys * 1e3)
        a = math.radians(35.0)
        pitch, width, depth = 60.0, 30.0, 6.0
        zeta = np.abs(X - 100.0) * math.cos(a) - Y * math.sin(a)
        d = zeta - np.rint(zeta / pitch) * pitch
        D = np.where(np.abs(d) < 0.5 * width, -depth * np.cos(np.pi * d / width) ** 2, 0.0) * 1e-3
    else:
        from liner import features
        S, Y = np.meshgrid(TILE_S0 + xs * 1e3, TILE_Y0 + ys * 1e3)
        Dc, Dd = features._floor_parts(S.ravel().astype(np.float64), Y.ravel().astype(np.float64))
        ch, cr = np.minimum(Dc, 0.0), np.maximum(Dc, 0.0)
        D = {"channels_only": ch, "crowned_channels": ch + cr, "domes_only": Dd,
             "shallow_hs": 0.5 * ch + cr + Dd}[geom].reshape(S.shape) * 1e-3
    Dx = (np.roll(D, -1, axis=1) - np.roll(D, 1, axis=1)) / (2 * h)       # periodic in x
    Dy = np.gradient(D, h, axis=0)
    return D, Dx, Dy, h, float(ys[0])


@nb.njit(cache=True)
def hf_eval(D, Dx, Dy, h, y0, x, y):
    ny, nx = D.shape
    fx = x / h
    ix = int(math.floor(fx))
    tx = fx - ix
    ix0 = ix % nx
    ix1 = (ix0 + 1) % nx
    fy = (y - y0) / h
    iy = int(math.floor(fy))
    if iy < 0:
        iy, ty = 0, 0.0
    elif iy >= ny - 1:
        iy, ty = ny - 2, 1.0
    else:
        ty = fy - iy
    w00 = (1 - tx) * (1 - ty); w10 = tx * (1 - ty); w01 = (1 - tx) * ty; w11 = tx * ty
    d = w00 * D[iy, ix0] + w10 * D[iy, ix1] + w01 * D[iy + 1, ix0] + w11 * D[iy + 1, ix1]
    gx = w00 * Dx[iy, ix0] + w10 * Dx[iy, ix1] + w01 * Dx[iy + 1, ix0] + w11 * Dx[iy + 1, ix1]
    gy = w00 * Dy[iy, ix0] + w10 * Dy[iy, ix1] + w01 * Dy[iy + 1, ix0] + w11 * Dy[iy + 1, ix1]
    return d, gx, gy


# ------------------------------------------------------------------ cells
@nb.njit(cache=True)
def build_cells(pos, active, cs, ncx, ncy, ncz, ymin, zmin, cell_start, cell_cnt, cell_idx, pcell):
    n = pos.shape[0]
    ncell = ncx * ncy * ncz
    for c in range(ncell):
        cell_cnt[c] = 0
    csx = LX / ncx
    for i in range(n):
        if not active[i]:
            pcell[i] = -1
            continue
        cx = int(pos[i, 0] / csx) % ncx
        cy = int((pos[i, 1] - ymin) / cs)
        cz = int((pos[i, 2] - zmin) / cs)
        cy = min(max(cy, 0), ncy - 1)
        cz = min(max(cz, 0), ncz - 1)
        c = (cz * ncy + cy) * ncx + cx
        pcell[i] = c
        cell_cnt[c] += 1
    s = 0
    for c in range(ncell):
        cell_start[c] = s
        s += cell_cnt[c]
        cell_cnt[c] = 0
    for i in range(n):
        c = pcell[i]
        if c < 0:
            continue
        cell_idx[cell_start[c] + cell_cnt[c]] = i
        cell_cnt[c] += 1


# ------------------------------------------------------------------ forces
@nb.njit(parallel=True, cache=True)
def forces(pos, vel, rad, mass, active, cell_start, cell_cnt, cell_idx, cs, ncx, ncy, ncz, ymin, zmin,
           D, Dx, Dy, hh, hy0, gx, gy, gz, f_coh_pp, f_coh_w, mu_w, gate, gamma_c, frc):
    n = pos.shape[0]
    csx = LX / ncx
    for i in nb.prange(n):
        frc[i, 0] = 0.0; frc[i, 1] = 0.0; frc[i, 2] = 0.0
        if not active[i]:
            continue
        mi = mass[i]
        fx = mi * gx; fy = mi * gy; fz = mi * gz
        ri = rad[i]
        cx = int(pos[i, 0] / csx) % ncx
        cy = min(max(int((pos[i, 1] - ymin) / cs), 0), ncy - 1)
        cz = min(max(int((pos[i, 2] - zmin) / cs), 0), ncz - 1)
        for dz in range(-1, 2):
            zz = cz + dz
            if zz < 0 or zz >= ncz:
                continue
            for dy in range(-1, 2):
                yy = cy + dy
                if yy < 0 or yy >= ncy:
                    continue
                for dx in range(-1, 2):
                    xx = (cx + dx) % ncx
                    c = (zz * ncy + yy) * ncx + xx
                    for k in range(cell_start[c], cell_start[c] + cell_cnt[c]):
                        j = cell_idx[k]
                        if j == i:
                            continue
                        ddx = pos[i, 0] - pos[j, 0]
                        if ddx > 0.5 * LX:
                            ddx -= LX
                        elif ddx < -0.5 * LX:
                            ddx += LX
                        ddy = pos[i, 1] - pos[j, 1]
                        ddz = pos[i, 2] - pos[j, 2]
                        rs = ri + rad[j]
                        srup = RUP * 0.5 * rs
                        d2 = ddx * ddx + ddy * ddy + ddz * ddz
                        lim = rs + srup
                        if d2 >= lim * lim or d2 < 1e-18:
                            continue
                        d = math.sqrt(d2)
                        nx_ = ddx / d; ny_ = ddy / d; nz_ = ddz / d
                        delta = rs - d
                        vx = vel[i, 0] - vel[j, 0]; vy = vel[i, 1] - vel[j, 1]; vz = vel[i, 2] - vel[j, 2]
                        vn = vx * nx_ + vy * ny_ + vz * nz_
                        if delta > 0:
                            meff = mi * mass[j] / (mi + mass[j])
                            fn = KN * delta - gamma_c * math.sqrt(meff * KN) * vn
                            fcoh = f_coh_pp
                        else:
                            fn = 0.0
                            fcoh = f_coh_pp * (1.0 + delta / srup)
                        ftot = fn - fcoh
                        fx += ftot * nx_; fy += ftot * ny_; fz += ftot * nz_
                        if delta > 0:
                            tx = vx - vn * nx_; ty = vy - vn * ny_; tz = vz - vn * nz_
                            vt = math.sqrt(tx * tx + ty * ty + tz * tz)
                            if vt > 1e-12:
                                ft = MU_PP * KN * delta * math.tanh(vt / V_EPS) / vt
                                fx -= ft * tx; fy -= ft * ty; fz -= ft * tz
        # liner surface
        px = pos[i, 0]; py = pos[i, 1]; pz = pos[i, 2]
        if py <= LY:
            d0, sx, sy = hf_eval(D, Dx, Dy, hh, hy0, px, py)
            den = math.sqrt(1.0 + sx * sx + sy * sy)
            nx_ = -sx / den; ny_ = -sy / den; nz_ = 1.0 / den
            dist = (pz - d0) / den
            delta = ri - dist
            srup = RUP * ri
            if delta > -srup:
                vn = vel[i, 0] * nx_ + vel[i, 1] * ny_ + vel[i, 2] * nz_
                if delta > 0:
                    fn = KN * delta - gamma_c * math.sqrt(mi * KN) * vn
                    fcoh = f_coh_w
                else:
                    fn = 0.0
                    fcoh = f_coh_w * (1.0 + delta / srup)
                ftot = fn - fcoh
                fx += ftot * nx_; fy += ftot * ny_; fz += ftot * nz_
                if delta > 0:
                    tx = vel[i, 0] - vn * nx_; ty = vel[i, 1] - vn * ny_; tz = vel[i, 2] - vn * nz_
                    vt = math.sqrt(tx * tx + ty * ty + tz * tz)
                    if vt > 1e-12:
                        ft = mu_w * KN * delta * math.tanh(vt / V_EPS) / vt
                        fx -= ft * tx; fy -= ft * ty; fz -= ft * tz
        # headboard plane y = 0 (no adhesion, low friction)
        delta = ri - py
        if delta > 0:
            fy += KN * delta - gamma_c * math.sqrt(mi * KN) * vel[i, 1]
        # tailgate gate during compaction
        if gate:
            delta = py + ri - LY
            if delta > 0:
                fy -= KN * delta + gamma_c * math.sqrt(mi * KN) * vel[i, 1]
        frc[i, 0] = fx; frc[i, 1] = fy; frc[i, 2] = fz


@nb.njit(parallel=True, cache=True)
def integrate(pos, vel, frc, mass, active, dt):
    n = pos.shape[0]
    for i in nb.prange(n):
        if not active[i]:
            continue
        for k in range(3):
            vel[i, k] += frc[i, k] / mass[i] * dt
            pos[i, k] += vel[i, k] * dt
        if pos[i, 0] >= LX:
            pos[i, 0] -= LX
        elif pos[i, 0] < 0.0:
            pos[i, 0] += LX
        if pos[i, 1] > LY + 0.03 or pos[i, 2] < -0.06:
            active[i] = False


# ------------------------------------------------------------------ setup + run
def initial_packing(D, h, hy0, rng):
    rmax = R_MEAN * (1 + R_SPREAD)
    vol_target = LX * LY * FILL_H * 0.60
    v_mean = 4.0 / 3.0 * math.pi * R_MEAN ** 3 * (1 + 3 * (R_SPREAD ** 2) / 3)
    n = int(vol_target / v_mean)
    a = 2.05 * rmax
    nx, ny = int(LX / a), int((LY - 2 * rmax) / a)
    per_layer = nx * ny
    nl = int(math.ceil(n / per_layer))
    zbase = float(D.max()) + rmax + 1e-4
    ii, jj, kk = np.meshgrid(np.arange(nx), np.arange(ny), np.arange(nl), indexing="ij")
    P = np.stack([(ii + 0.5) * (LX / nx), rmax + (jj + 0.5) * a, zbase + kk * a], axis=-1).reshape(-1, 3)
    P = P[np.argsort(P[:, 2], kind="stable")][:n]
    P[:, :2] += rng.uniform(-0.05, 0.05, (n, 2)) * a
    r = R_MEAN * (1 + rng.uniform(-R_SPREAD, R_SPREAD, n))
    return P, r


def run_case(surface, moisture, t_tilt_max=TILT_MAX, hold=T_HOLD, snaps=False, seed=7, verbose=True, vib=None):
    """vib: dict(theta, pre, f, A, dur, post) -> tilt to theta, hold `pre` s, then shake the tray normal to the
    bed at f Hz with peak acceleration A*g for `dur` s (f=0 -> no shaking, control), then hold `post` s."""
    if vib is not None:
        t_tilt_max = vib["theta"]
        hold = vib["pre"] + vib["dur"] + vib["post"]
    geom, mu_w, wfac = SURFACES[surface]
    bo = MOISTURE[moisture]
    rng = np.random.default_rng(seed)
    D, Dx, Dy, h, hy0 = heightfield(geom)
    pos, rad = initial_packing(D, h, hy0, rng)
    n = len(pos)
    mass = RHO * 4.0 / 3.0 * math.pi * rad ** 3
    vel = np.zeros_like(pos)
    active = np.ones(n, dtype=np.bool_)
    frc = np.zeros_like(pos)
    w_mean = float(mass.mean()) * G
    f_pp = bo * w_mean
    f_w = bo * wfac * w_mean
    lne = math.log(E_REST)
    gamma_c = 2.0 * (-lne) / math.sqrt(math.pi ** 2 + lne ** 2)

    rmax = float(rad.max())
    cs = 2 * rmax * (1 + RUP) + 1e-5
    ncx = max(3, int(LX / cs))
    ymin, ymax, zmin, zmax = -0.01, LY + 0.04, -0.07, 0.16
    ncy, ncz = int((ymax - ymin) / cs) + 1, int((zmax - zmin) / cs) + 1
    ncell = ncx * ncy * ncz
    cell_start = np.zeros(ncell, np.int64); cell_cnt = np.zeros(ncell, np.int64)
    cell_idx = np.zeros(n, np.int64); pcell = np.zeros(n, np.int64)

    t_tilt = t_tilt_max / TILT_RATE
    t_end = T_COMPACT + T_RELAX + t_tilt + hold
    nsteps = int(t_end / DT)
    rec_k = int(REC_EVERY / DT); snap_k = int(SNAP_EVERY / DT)
    rec_t, rec_th, rec_ret, rec_ke = [], [], [], []
    snap_t, snap_th, snap_pos = [], [], []
    t0 = time.time()
    for step in range(nsteps):
        t = step * DT
        if t < T_COMPACT:
            th, gmul, gate = 0.0, G_COMPACT, True
        elif t < T_COMPACT + T_RELAX:
            th, gmul, gate = 0.0, 1.0, True
        else:
            th, gmul, gate = min(t_tilt_max, (t - T_COMPACT - T_RELAX) * TILT_RATE), 1.0, False
        thr = math.radians(th)
        gx, gy, gz = 0.0, G * gmul * math.sin(thr), -G * gmul * math.cos(thr)
        if vib is not None and vib["f"] > 0:
            tv = t - (T_COMPACT + T_RELAX + t_tilt) - vib["pre"]
            if 0.0 <= tv < vib["dur"]:
                gz += vib["A"] * G * math.sin(2.0 * math.pi * vib["f"] * tv)
        build_cells(pos, active, cs, ncx, ncy, ncz, ymin, zmin, cell_start, cell_cnt, cell_idx, pcell)
        forces(pos, vel, rad, mass, active, cell_start, cell_cnt, cell_idx, cs, ncx, ncy, ncz, ymin, zmin,
               D, Dx, Dy, h, hy0, gx, gy, gz, f_pp, f_w, mu_w, gate, gamma_c, frc)
        integrate(pos, vel, frc, mass, active, DT)
        if step % rec_k == 0:
            on = active & (pos[:, 1] < LY)
            rec_t.append(t); rec_th.append(th)
            rec_ret.append(float(mass[on].sum() / mass.sum()))
            rec_ke.append(float(0.5 * (mass[active, None] * vel[active] ** 2).sum()))
        if snaps and step % snap_k == 0:
            snap_t.append(t); snap_th.append(th)
            p = pos.copy(); p[~active] = np.nan
            snap_pos.append(p.astype(np.float32))
        if verbose and step % (rec_k * 25) == 0:
            print(f"  t={t:5.2f}s th={th:5.1f} retained={rec_ret[-1]:.3f} "
                  f"wall={time.time() - t0:6.1f}s", flush=True)
    res = dict(surface=surface, moisture=moisture, bond=bo, vib=json.dumps(vib), n=n, t=np.array(rec_t), theta=np.array(rec_th),
               retained=np.array(rec_ret), ke=np.array(rec_ke), wall_s=time.time() - t0,
               params=json.dumps(dict(R_MEAN=R_MEAN, RHO=RHO, KN=KN, MU_PP=MU_PP, mu_w=mu_w, wfac=wfac,
                                      bond=bo, DT=DT, TILT_RATE=TILT_RATE, G_COMPACT=G_COMPACT,
                                      tile_s0=TILE_S0, tile_y0=TILE_Y0)))
    if snaps:
        res.update(snap_t=np.array(snap_t), snap_theta=np.array(snap_th), snap_pos=np.array(snap_pos),
                   rad=rad.astype(np.float32))
    return res


def summarize(res):
    th, ret, t = res["theta"], res["retained"], res["t"]
    tilting = t >= T_COMPACT + T_RELAX
    r0 = ret[tilting][0]

    def cross(level):
        idx = np.nonzero(tilting & (ret < level * r0))[0]
        return float(th[idx[0]]) if len(idx) else None

    return dict(surface=res["surface"], moisture=res["moisture"], n=int(res["n"]),
                start_fraction=round(float(r0), 4),
                angle_10pct_released=cross(0.9), angle_50pct_released=cross(0.5),
                angle_90pct_released=cross(0.1),
                carryback_fraction_end=round(float(ret[-1] / r0), 4),
                wall_seconds=round(float(res["wall_s"]), 1))


def save(res, tag=None):
    os.makedirs(OUT, exist_ok=True)
    tag = tag or f"{res['surface']}_{res['moisture']}"
    np.savez_compressed(os.path.join(OUT, tag + ".npz"), **res)
    s = summarize(res)
    with open(os.path.join(OUT, tag + ".json"), "w") as f:
        json.dump(s, f, indent=2)
    return s


VIB_THETA, VIB_MOIST = 35.0, "m30"     # partial tip, stickiest ore: material is hung up on every surface
VIB_FREQS = [0, 40, 55, 70]            # Hz; 0 = no shaking (control, same total time)
VIB_A = 3.0                            # peak tray acceleration, g (bed-normal)
VIB_PRE, VIB_DUR, VIB_POST = 0.6, 4.0, 0.3


def save_vib(res, v, tag):
    os.makedirs(OUT, exist_ok=True)
    np.savez_compressed(os.path.join(OUT, tag + ".npz"), **res)
    t, ret = res["t"], res["retained"]
    t_v0 = T_COMPACT + T_RELAX + v["theta"] / TILT_RATE + v["pre"]
    r_start = float(ret[np.nonzero(t >= T_COMPACT + T_RELAX)[0][0]])
    r_before = float(ret[np.nonzero(t >= t_v0)[0][0]])
    r_end = float(ret[-1])
    s = dict(surface=res["surface"], moisture=res["moisture"], freq_hz=v["f"], accel_g=v["A"],
             theta=v["theta"], duration_s=v["dur"],
             retained_before_shake=round(r_before / r_start, 4), retained_end=round(r_end / r_start, 4),
             released_by_shake=round((r_before - r_end) / r_start, 4),
             wall_seconds=round(float(res["wall_s"]), 1))
    with open(os.path.join(OUT, tag + ".json"), "w") as f:
        json.dump(s, f, indent=2)
    return s


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "quick"
    if cmd == "quick":
        r = run_case("hydroshed", "m22", t_tilt_max=10.0, hold=0.0)
        print(json.dumps(summarize(r), indent=2))
        print("steps/s:", round(len(r["t"]) * REC_EVERY / DT / r["wall_s"], 1))
    elif cmd == "run":
        surf, moist = sys.argv[2], sys.argv[3]
        snaps = "--snaps" in sys.argv
        r = run_case(surf, moist, snaps=snaps)
        print(json.dumps(save(r), indent=2))
    elif cmd == "shapes":
        for m in MOISTURE:
            for s in VARIANTS:
                if os.path.exists(os.path.join(OUT, f"{s}_{m}.json")):
                    continue
                print(f"== {s} {m}", flush=True)
                r = run_case(s, m, verbose=False)
                print(json.dumps(save(r)), flush=True)
    elif cmd == "vibe":
        theta, moist = VIB_THETA, VIB_MOIST
        freqs = VIB_FREQS
        if len(sys.argv) > 2:              # e.g. `vibe 25` -> low-angle hang-up test, control + 55 Hz
            theta, freqs = float(sys.argv[2]), [0, 55]
        sfx = "" if theta == VIB_THETA else f"_{int(theta)}deg"
        for s in ["steel_flat", "uhmwpe_flat", "hydroshed"]:
            for f in freqs:
                tag = f"vib_{s}_{moist}_{f}hz{sfx}"
                if os.path.exists(os.path.join(OUT, tag + ".json")):
                    continue
                print(f"== {tag}", flush=True)
                v = dict(theta=theta, pre=VIB_PRE, f=f, A=VIB_A, dur=VIB_DUR, post=VIB_POST)
                r = run_case(s, moist, vib=v, verbose=False)
                print(json.dumps(save_vib(r, v, tag)), flush=True)
    elif cmd == "all":
        for m in MOISTURE:
            for s in SURFACES:
                print(f"== {s} {m}", flush=True)
                r = run_case(s, m, snaps=(m == "m22"))
                print(json.dumps(save(r), indent=2), flush=True)
