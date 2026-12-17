"""
geometry.py -- datum patches and closed panel solids (Blender-only).        Owner: GEOM

    patch_points(patch, u, v)  -> (S (...,3) mm, n_in (...,3))
    build_panel(name, patch, outline_uv, sample_uv, disp_fn, t_face, t_back, collection) -> bpy Object
    mesh_check(obj)            -> dict   (manifold / winding / volume / degenerate-face QA of a panel)

Everything is millimetres until the final mesh, which is metres (spec.MM).

Triangulation is done in a 2D EMBEDDING of the parameter space that is (nearly) isometric to the
datum surface, so CDT triangles are well shaped in 3D:
  main  (s, y)  -> (s, y)          (U-section is developable, s is arc length: exact isometry)
  head  (x, z)  -> (x, z)          (plane)
  roll  (s, phi)-> "unrolled U": rho = R*(pi/2 - phi) is the geodesic distance from the headboard
        line; floor cylinder -> (s, -rho), wall cylinders -> (sg*(X_FLAT+rho), |s|-S_WALL0),
        the two sphere octants -> polar sectors (azimuthal-equidistant about the pole). The cylinders
        are exact isometries (= phi scaled by R); the sphere octants have <= pi/2 circumferential
        stretch and, unlike a plain (s, R*phi) chart, do not collapse toward the pole, so the octant
        corners get no slivers/spikes.
"""
import math
import time

import numpy as np
import bpy
from mathutils.geometry import delaunay_2d_cdt
from mathutils.kdtree import KDTree

from . import spec

PATCHES = ("main", "roll", "head")

CDT_EPS = 1e-4            # mm, CDT nearness epsilon
EDGE_MIN_FRAC = 0.25      # outline vertices closer than EDGE_MIN_FRAC*RES_EDGE (embedding) are merged
CORNER_DEG = 25.0         # outline vertices turning more than this are never merged away
SAMPLE_DROP = 0.5         # drop interior samples closer than SAMPLE_DROP * local spacing to the outline
ROLL_THIN = 0.5           # roll samples thinned to >= ROLL_THIN * min(RES_ROLL_S, R*dphi) in the embedding
BACK_SAG_TOL = 0.5        # mm, max chord sag of the coarse hidden back surfaces on curved regions
DENSE_STEP = 0.5          # mm, outline resampling used for distance queries

LAST_STATS = {}           # name -> stats dict of the last build_panel() call for that name


# ------------------------------------------------------------------------------------ patches
def _ucurve(s):
    """U-section pieces for arc-length s: core_x, core_z, m_x, m_z (C = core + R*m, n_in = -m)."""
    R, XF, SW0 = spec.R, spec.X_FLAT, spec.S_WALL0
    s = np.asarray(s, dtype=np.float64)
    sg = np.where(s < 0.0, -1.0, 1.0)
    a = np.abs(s)
    floor = a <= XF
    wall = a >= SW0
    b = np.clip((a - XF) / R, 0.0, 0.5 * math.pi)
    corex = np.where(floor, s, sg * XF)
    corez = np.where(wall, R + a - SW0, R)
    mx = np.where(floor, 0.0, np.where(wall, sg, sg * np.sin(b)))
    mz = np.where(floor, -1.0, np.where(wall, 0.0, -np.cos(b)))
    return corex, corez, mx, mz


def patch_points(patch, u, v):
    """Datum point S and inward normal n_in (unit) of a patch. Vectorised; returns shape (...,3)."""
    u, v = np.broadcast_arrays(np.asarray(u, dtype=np.float64), np.asarray(v, dtype=np.float64))
    R = spec.R
    if patch == "main":
        cx, cz, mx, mz = _ucurve(u)
        S = np.stack([cx + R * mx, v, cz + R * mz], axis=-1)
        n = np.stack([-mx, np.zeros_like(mx), -mz], axis=-1)
    elif patch == "roll":
        cx, cz, mx, mz = _ucurve(u)
        c, sn = np.cos(v), np.sin(v)
        S = np.stack([cx + R * c * mx, R - R * sn, cz + R * c * mz], axis=-1)
        n = np.stack([-c * mx, sn, -c * mz], axis=-1)
    elif patch == "head":
        S = np.stack([u, np.zeros_like(u), v], axis=-1)
        n = np.zeros(u.shape + (3,))
        n[..., 1] = 1.0
    else:
        raise ValueError(f"unknown patch {patch!r}")
    return S, n


# ------------------------------------------------------------------------------------ embedding
def _embed(patch, u, v):
    u = np.asarray(u, dtype=np.float64)
    v = np.asarray(v, dtype=np.float64)
    if patch != "roll":
        return np.column_stack([u.ravel(), v.ravel()])
    R, XF, SW0 = spec.R, spec.X_FLAT, spec.S_WALL0
    sg = np.where(u < 0.0, -1.0, 1.0)
    a = np.abs(u)
    rho = R * (0.5 * math.pi - v)
    b = np.clip((a - XF) / R, 0.0, 0.5 * math.pi)
    floor, wall = a <= XF, a >= SW0
    X = np.where(floor, u, np.where(wall, sg * (XF + rho), sg * (XF + rho * np.sin(b))))
    Y = np.where(floor, -rho, np.where(wall, a - SW0, -rho * np.cos(b)))
    return np.column_stack([X.ravel(), Y.ravel()])


def _unembed(patch, E):
    X, Y = E[:, 0], E[:, 1]
    if patch != "roll":
        return X.copy(), Y.copy()
    R, XF, SW0 = spec.R, spec.X_FLAT, spec.S_WALL0
    sg = np.where(X < 0.0, -1.0, 1.0)
    dx = np.abs(X) - XF
    wall = Y >= 0.0
    floor = (~wall) & (dx <= 0.0)
    rho = np.where(wall, dx, np.where(floor, -Y, np.hypot(np.maximum(dx, 0.0), Y)))
    b = np.arctan2(np.maximum(dx, 0.0), -Y)
    s = np.where(wall, sg * (SW0 + Y), np.where(floor, X, sg * (XF + R * b)))
    return s, 0.5 * math.pi - rho / R


# ------------------------------------------------------------------------------------ 2D helpers
def _signed_area(E):
    x, y = E[:, 0], E[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def _clean_outline(E, dmin):
    """Drop (near-)duplicate outline vertices closer than dmin, never dropping sharp corners."""
    d = np.linalg.norm(np.roll(E, -1, 0) - E, axis=1)
    E = E[d > 1e-9]
    a = E - np.roll(E, 1, 0)
    b = np.roll(E, -1, 0) - E
    cosang = (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))
    corner = cosang < math.cos(math.radians(CORNER_DEG))
    n = len(E)
    start = int(np.argmax(corner)) if corner.any() else 0
    order = np.roll(np.arange(n), -start).tolist()
    P = E.tolist()
    cl = corner.tolist()
    d2 = dmin * dmin
    keep = [order[0]]
    for i in order[1:]:
        j = keep[-1]
        dd = (P[i][0] - P[j][0]) ** 2 + (P[i][1] - P[j][1]) ** 2
        if dd >= d2:
            keep.append(i)
        elif cl[i] and not cl[j] and len(keep) > 1:
            keep[-1] = i
    while len(keep) > 3:
        i, j = keep[-1], keep[0]
        if (P[i][0] - P[j][0]) ** 2 + (P[i][1] - P[j][1]) ** 2 < d2 and not cl[i]:
            keep.pop()
        else:
            break
    return E[keep]


def _densify(E, step):
    """Closed polyline resampled so that every segment <= step (original vertices kept)."""
    A = E
    B = np.roll(E, -1, 0)
    n = np.maximum(1, np.ceil(np.linalg.norm(B - A, axis=1) / step).astype(np.int64))
    idx = np.repeat(np.arange(len(E)), n)
    t = (np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)) / np.repeat(n, n)
    return A[idx] + (B[idx] - A[idx]) * t[:, None]


def _kd(P):
    kd = KDTree(len(P))
    ins = kd.insert
    for i, (x, y) in enumerate(P.tolist()):
        ins((x, y, 0.0), i)
    kd.balance()
    return kd


def _nearest_dist(kd, Q):
    f = kd.find
    return np.fromiter((f((x, y, 0.0))[2] for x, y in Q.tolist()), dtype=np.float64, count=len(Q))


def _nn_spacing(kd, Q):
    """Distance from each query point (itself in the tree) to its nearest OTHER tree point."""
    f = kd.find_n
    return np.fromiter((f((x, y, 0.0), 2)[1][2] for x, y in Q.tolist()), dtype=np.float64, count=len(Q))


def _unique_rows(P, tol):
    if len(P) == 0:
        return P
    _, idx = np.unique(np.round(P / tol).astype(np.int64), axis=0, return_index=True)
    return P[np.sort(idx)]


def _thin(P, dmin):
    """Greedy Poisson-style thinning: keep points (input order) that are >= dmin from all kept."""
    if len(P) == 0:
        return P
    grid = {}
    keep = np.zeros(len(P), dtype=bool)
    d2 = dmin * dmin
    for i, (x, y) in enumerate(P.tolist()):
        kx, ky = int(math.floor(x / dmin)), int(math.floor(y / dmin))
        ok = True
        for ix in (kx - 1, kx, kx + 1):
            for iy in (ky - 1, ky, ky + 1):
                for (qx, qy) in grid.get((ix, iy), ()):
                    if (qx - x) ** 2 + (qy - y) ** 2 < d2:
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                break
        if ok:
            keep[i] = True
            grid.setdefault((kx, ky), []).append((x, y))
    return P[keep]


def _cdt(Eb, Ei, need_ids=False):
    """CDT of boundary polygon Eb (CCW, constraint face) + interior points Ei.
    Returns output verts (M,2), tris (K,3) and orig_verts (or None). Triangles inside only."""
    pts = np.vstack([Eb, Ei]) if len(Ei) else Eb
    r = delaunay_2d_cdt(pts.tolist(), [], [list(range(len(Eb)))], 1, CDT_EPS, need_ids)
    V = np.array(r[0], dtype=np.float64).reshape(-1, 2)
    F = np.array(r[2], dtype=np.int64)
    if F.ndim != 2 or F.shape[1] != 3:
        raise RuntimeError("CDT returned non-triangle faces")
    return V, F, (r[3] if need_ids else None)


def _compact(V, F):
    used = np.zeros(len(V), dtype=bool)
    used[F.ravel()] = True
    remap = np.cumsum(used) - 1
    return V[used], remap[F], used, remap


def _directed_boundary(F, nv):
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    key = e[:, 0] * nv + e[:, 1]
    rkey = e[:, 1] * nv + e[:, 0]
    if len(np.unique(key)) != len(key):
        raise RuntimeError("triangulation has a duplicated directed edge (non-manifold)")
    return e[~np.isin(key, rkey)]


def _boundary_loop(F, nv):
    """Single boundary loop of a disc triangulation, in triangle (CCW) traversal order."""
    be = _directed_boundary(F, nv)
    if np.bincount(be[:, 0], minlength=nv).max() > 1:
        raise RuntimeError("pinched boundary vertex in triangulation")
    nxt = np.full(nv, -1, dtype=np.int64)
    nxt[be[:, 0]] = be[:, 1]
    start = int(be[0, 0])
    loop = [start]
    cur = int(nxt[start])
    while cur != start:
        if cur < 0 or len(loop) > len(be):
            raise RuntimeError("open boundary chain")
        loop.append(cur)
        cur = int(nxt[cur])
    if len(loop) != len(be):
        raise RuntimeError(f"triangulation has several boundary loops ({len(be)} edges, first loop {len(loop)})")
    return np.asarray(loop, dtype=np.int64)


# ------------------------------------------------------------------------------------ back grid
def _back_spacing_curved():
    """Interior spacing on curved hidden backs so the diagonal chord sag stays <= BACK_SAG_TOL."""
    h = math.sqrt(8.0 * spec.R * BACK_SAG_TOL) / math.sqrt(2.0)   # smallest radius = R (conservative)
    return min(spec.RES_BACK, 0.9 * h)


def _ticks(lo, hi, breaks):
    """Piecewise-uniform 1D ticks over [lo, hi]; breaks = [(a, b, step), ...] covering the line."""
    out = [np.array([lo, hi])]
    for a, b, st in breaks:
        a, b = max(a, lo), min(b, hi)
        if b <= a:
            continue
        n = max(1, int(math.ceil((b - a) / st - 1e-9)))
        out.append(a + (b - a) * np.arange(n + 1) / n)
    return np.unique(np.round(np.concatenate(out), 9))


def _back_grid(patch, EL):
    """Coarse interior points (embedding) + their local spacing for the hidden back surface."""
    X0, Y0 = EL.min(0)
    X1, Y1 = EL.max(0)
    hb, hc = float(spec.RES_BACK), _back_spacing_curved()
    if patch == "main":
        XF, SW0 = spec.X_FLAT, spec.S_WALL0
        big = 1e9
        brk = [(-big, -SW0, hb), (-SW0, -XF, hc), (-XF, XF, hb), (XF, SW0, hc), (SW0, big, hb)]
        xs = _ticks(X0, X1, brk)
        ys = _ticks(Y0, Y1, [(Y0, Y1, hb)])
        Xg, Yg = np.meshgrid(xs, ys)
        G = np.column_stack([Xg.ravel(), Yg.ravel()])
        a = np.abs(G[:, 0])
        h = np.where((a > XF) & (a < SW0), hc, hb)
    elif patch == "roll":
        xs = _ticks(X0, X1, [(X0, X1, hc)])
        ys = _ticks(Y0, Y1, [(Y0, Y1, hc)])
        Xg, Yg = np.meshgrid(xs, ys)
        G = np.column_stack([Xg.ravel(), Yg.ravel()])
        h = np.full(len(G), hc)
    else:
        xs = _ticks(X0, X1, [(X0, X1, hb)])
        ys = _ticks(Y0, Y1, [(Y0, Y1, hb)])
        Xg, Yg = np.meshgrid(xs, ys)
        G = np.column_stack([Xg.ravel(), Yg.ravel()])
        h = np.full(len(G), hb)
    return G, h


# ------------------------------------------------------------------------------------ materials
def get_material(name, color=(0.8, 0.8, 0.8, 1.0)):
    """Get-or-create a material by name. Never touches an existing material."""
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        m.diffuse_color = color
    return m


# ------------------------------------------------------------------------------------ shells
def _shell_faces(top_F, top_ring, bot_F, bot_ring, flip):
    """Faces of a closed shell made of a 'top' disc (outward +n_in), a 'bottom' disc (outward -n_in)
    and a skirt of quads. top_F/bot_F are CCW-in-embedding triangles; *_ring are the boundary loops
    (same correspondence, CCW order). Returns (tris (K,3), quads (Q,4))."""
    if flip:
        tF, bF = top_F[:, ::-1], bot_F
        tr, br = top_ring[::-1], bot_ring[::-1]
    else:
        tF, bF = top_F, bot_F[:, ::-1]
        tr, br = top_ring, bot_ring
    a, b = tr, np.roll(tr, -1)
    A, B = br, np.roll(br, -1)
    quads = np.column_stack([b, a, A, B])
    return np.vstack([tF, bF]), quads, tF.shape[0]


def build_panel(name, patch, outline_uv, sample_uv, disp_fn, t_face, t_back, collection):
    """Build one closed liner panel (UHMWPE shell, + AR steel shell if t_back > 0). See module doc."""
    if patch not in PATCHES:
        raise ValueError(f"unknown patch {patch!r}")
    T0 = time.perf_counter()
    tm = {}
    st = {"name": name, "patch": patch}

    # 1. outline + samples in the embedding ------------------------------------------------
    outline_uv = np.asarray(outline_uv, dtype=np.float64).reshape(-1, 2)
    Eo = _embed(patch, outline_uv[:, 0], outline_uv[:, 1])
    Eo = Eo[np.linalg.norm(np.roll(Eo, -1, 0) - Eo, axis=1) > 1e-9]
    if _signed_area(Eo) < 0:
        Eo = Eo[::-1].copy()
    Eo = _clean_outline(Eo, EDGE_MIN_FRAC * spec.RES_EDGE)

    if sample_uv is None or len(sample_uv) == 0:
        Es = np.zeros((0, 2))
    else:
        sample_uv = np.asarray(sample_uv, dtype=np.float64).reshape(-1, 2)
        Es = _unique_rows(_embed(patch, sample_uv[:, 0], sample_uv[:, 1]), 0.02)
    n_in_samples = len(Es)
    if patch == "roll" and len(Es):
        Es = _thin(Es, ROLL_THIN * min(spec.RES_ROLL_S, spec.R * math.radians(spec.RES_ROLL_PHI_DEG)))
    # drop samples outside the outline bbox (cheap) and those too close to the outline
    lo, hi = Eo.min(0), Eo.max(0)
    Es = Es[np.all((Es > lo) & (Es < hi), axis=1)]
    kdB = _kd(_densify(Eo, DENSE_STEP))
    if len(Es):
        db = _nearest_dist(kdB, Es)
        cand = db < SAMPLE_DROP * spec.RES_BACK
        if cand.any():
            kdS = _kd(Es)
            h = _nn_spacing(kdS, Es[cand])
            drop = np.zeros(len(Es), dtype=bool)
            drop[cand] = db[cand] < SAMPLE_DROP * h
            Es = Es[~drop]
    tm["prep"] = time.perf_counter() - T0

    # 2. top surface CDT -------------------------------------------------------------------
    t = time.perf_counter()
    V2, F, _ = _cdt(Eo, Es)
    V2, F, _, _ = _compact(V2, F)
    loop = _boundary_loop(F, len(V2))
    tm["cdt_top"] = time.perf_counter() - t
    area_tri = 0.5 * np.abs(np.cross(V2[F[:, 1]] - V2[F[:, 0]], V2[F[:, 2]] - V2[F[:, 0]])).sum()
    st["area_mismatch_mm2"] = float(area_tri - _signed_area(Eo))

    t = time.perf_counter()
    u, v = _unembed(patch, V2)
    S, n = patch_points(patch, u, v)
    D = np.asarray(disp_fn(u, v), dtype=np.float64).reshape(-1)
    P = S + D[:, None] * n
    tm["disp"] = time.perf_counter() - t

    # orientation of the embedding w.r.t. n_in (3D normals of CCW triangles)
    nrm = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    dots = (nrm * n[F].sum(1)).sum(1)
    npos, nneg = int((dots > 0).sum()), int((dots < 0).sum())
    flip = nneg > npos
    st["top_flipped"] = int(min(npos, nneg) + (dots == 0).sum())

    # 3. coarse back triangulation (same boundary vertices) -------------------------------
    t = time.perf_counter()
    EL = V2[loop]
    nL = len(loop)
    G, hG = _back_grid(patch, EL)
    inside = np.all((G > EL.min(0)) & (G < EL.max(0)), axis=1)
    G, hG = G[inside], hG[inside]
    if len(G):
        kdL = _kd(_densify(EL, DENSE_STEP))
        dG = _nearest_dist(kdL, G)
        keep = dG >= SAMPLE_DROP * hG
        G = G[keep]
    Vb, Fb, orig = _cdt(EL, G, need_ids=True)
    newidx = np.full(len(Vb), -1, dtype=np.int64)
    hit = np.zeros(nL, dtype=bool)
    for j, o in enumerate(orig):
        bl = [k for k in o if k < nL]
        if bl:
            if len(bl) > 1:
                raise RuntimeError(f"{name}: back CDT merged boundary vertices {bl}")
            newidx[j] = bl[0]
            hit[bl[0]] = True
    if not hit.all():
        raise RuntimeError(f"{name}: back CDT lost {int((~hit).sum())} boundary vertices")
    used = np.zeros(len(Vb), dtype=bool)
    used[Fb.ravel()] = True
    interior = used & (newidx < 0)
    newidx[interior] = nL + np.arange(int(interior.sum()))
    Fb = newidx[Fb]
    VbE = np.vstack([EL, Vb[interior]])
    # the back must have exactly the loop as its boundary
    be = _directed_boundary(Fb, len(VbE))
    if len(be) != nL or not np.all(be[:, 1] == (be[:, 0] + 1) % nL):
        raise RuntimeError(f"{name}: back boundary does not match the top boundary loop")
    ub, vb = _unembed(patch, VbE)
    ub[:nL], vb[:nL] = u[loop], v[loop]          # bit-identical boundary params
    Sb, nb = patch_points(patch, ub, vb)
    tm["back"] = time.perf_counter() - t

    # 4. assemble shells -------------------------------------------------------------------
    t = time.perf_counter()
    nT, nB = len(P), len(VbE)
    ring_b = np.arange(nL, dtype=np.int64)
    blocksV = [P, Sb - t_face * nb]
    tris0, quads0, ntop = _shell_faces(F, loop, Fb + nT, ring_b + nT, flip)
    tris_l, quads_l, tri_mat, quad_mat = [tris0], [quads0], [np.zeros(len(tris0), np.int32)], [np.zeros(len(quads0), np.int32)]
    if t_back and t_back > 0:
        o1, o2 = nT + nB, nT + 2 * nB
        blocksV += [Sb - t_face * nb, Sb - (t_face + t_back) * nb]
        tris1, quads1, _ = _shell_faces(Fb + o1, ring_b + o1, Fb + o2, ring_b + o2, flip)
        tris_l.append(tris1)
        quads_l.append(quads1)
        tri_mat.append(np.ones(len(tris1), np.int32))
        quad_mat.append(np.ones(len(quads1), np.int32))
    Vmm = np.vstack(blocksV)
    tris = np.vstack(tris_l)
    quads = np.vstack(quads_l)
    nt, nq = len(tris), len(quads)
    mat = np.concatenate(tri_mat + quad_mat)
    smooth = np.zeros(nt + nq, dtype=bool)
    smooth[:ntop] = True                          # first ntop triangles = working surface

    lo3, hi3 = Vmm.min(0), Vmm.max(0)
    ctr = 0.5 * (lo3 + hi3)
    Vm = ((Vmm - ctr) * spec.MM).astype(np.float32)

    me = bpy.data.meshes.new(name)
    me.vertices.add(len(Vm))
    me.vertices.foreach_set("co", Vm.ravel())
    loops = np.concatenate([tris.ravel(), quads.ravel()]).astype(np.int32)
    me.loops.add(len(loops))
    me.loops.foreach_set("vertex_index", loops)
    starts = np.concatenate([3 * np.arange(nt), 3 * nt + 4 * np.arange(nq)]).astype(np.int32)
    totals = np.concatenate([np.full(nt, 3), np.full(nq, 4)]).astype(np.int32)
    me.polygons.add(nt + nq)
    me.polygons.foreach_set("loop_start", starts)
    me.polygons.foreach_set("loop_total", totals)
    me.update(calc_edges=True)
    me.polygons.foreach_set("material_index", mat)
    me.polygons.foreach_set("use_smooth", smooth)
    # sharp boundary edges of the working surface
    ev = np.empty(2 * len(me.edges), dtype=np.int32)
    me.edges.foreach_get("vertices", ev)
    ev = ev.reshape(-1, 2).astype(np.int64)
    nv = len(Vm)
    ekey = np.minimum(ev[:, 0], ev[:, 1]) * nv + np.maximum(ev[:, 0], ev[:, 1])
    la, lb = loop, np.roll(loop, -1)
    bkey = np.minimum(la, lb) * nv + np.maximum(la, lb)
    sharp = np.isin(ekey, bkey)
    attr = me.attributes.get("sharp_edge") or me.attributes.new("sharp_edge", "BOOLEAN", "EDGE")
    attr.data.foreach_set("value", sharp)
    me.materials.append(get_material(spec.MAT_FACE, (0.85, 0.85, 0.8, 1.0)))
    me.materials.append(get_material(spec.MAT_BACK, (0.25, 0.25, 0.27, 1.0)))
    me.update()

    obj = bpy.data.objects.new(name, me)
    obj.location = tuple(float(c) for c in ctr * spec.MM)
    obj["liner_panel"] = name
    obj["liner_patch"] = patch
    if collection is not None:
        collection.objects.link(obj)
    tm["mesh"] = time.perf_counter() - t

    st.update({
        "verts": int(len(Vm)), "faces": int(nt + nq), "top_tris": int(ntop),
        "top_verts": int(nT), "back_verts": int(nB), "boundary_verts": int(nL),
        "samples_in": int(n_in_samples), "samples_used": int(len(Es)),
        "t_face": float(t_face), "t_back": float(t_back or 0.0), "flip": bool(flip),
        "D_min": float(D.min()), "D_max": float(D.max()),
        "time": time.perf_counter() - T0, "timing": {k: round(x, 3) for k, x in tm.items()},
        "object": obj.name,
    })
    LAST_STATS[name] = st
    return obj


# ------------------------------------------------------------------------------------ QA
def mesh_check(obj):
    """Manifold / winding / volume / degeneracy check of a built panel (numpy over mesh data).
    Shells are identified by material index (0 = UHMWPE, 1 = steel)."""
    me = obj.data
    nv, ne, nf, nl = len(me.vertices), len(me.edges), len(me.polygons), len(me.loops)
    co = np.empty(3 * nv, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3).astype(np.float64) / spec.MM          # back to mm (local)
    lv = np.empty(nl, np.int32)
    me.loops.foreach_get("vertex_index", lv)
    le = np.empty(nl, np.int32)
    me.loops.foreach_get("edge_index", le)
    ls = np.empty(nf, np.int32)
    me.polygons.foreach_get("loop_start", ls)
    lt = np.empty(nf, np.int32)
    me.polygons.foreach_get("loop_total", lt)
    mi = np.empty(nf, np.int32)
    me.polygons.foreach_get("material_index", mi)
    ecount = np.bincount(le, minlength=ne)
    # directed edges: loop i -> next loop in same polygon
    pid = np.repeat(np.arange(nf), lt)
    nxt = np.arange(nl) + 1
    last = ls + lt - 1
    nxt[last] = ls
    a, b = lv.astype(np.int64), lv[nxt].astype(np.int64)
    key = a * nv + b
    rkey = b * nv + a
    dup_dir = len(key) - len(np.unique(key))
    no_rev = int((~np.isin(key, rkey)).sum())
    # triangulate (fan) for volume / area
    tri_list, tri_mat = [], []
    for k in (3, 4):
        sel = np.nonzero(lt == k)[0]
        if not len(sel):
            continue
        idx = ls[sel][:, None] + np.arange(k)[None, :]
        vv = lv[idx]
        for j in range(1, k - 1):
            tri_list.append(vv[:, [0, j, j + 1]])
            tri_mat.append(mi[sel])
    T = np.vstack(tri_list)
    Tm = np.concatenate(tri_mat)
    p0, p1, p2 = co[T[:, 0]], co[T[:, 1]], co[T[:, 2]]
    cr = np.cross(p1 - p0, p2 - p0)
    area = 0.5 * np.linalg.norm(cr, axis=1)
    vol = (p0 * np.cross(p1, p2)).sum(1) / 6.0
    vols = {int(m): float(vol[Tm == m].sum()) for m in np.unique(Tm)}
    # min angle (deg) over triangles
    def ang(pa, pb, pc):
        u_, v_ = pb - pa, pc - pa
        c = (u_ * v_).sum(1) / np.maximum(np.linalg.norm(u_, axis=1) * np.linalg.norm(v_, axis=1), 1e-300)
        return np.degrees(np.arccos(np.clip(c, -1, 1)))
    amin = np.minimum(np.minimum(ang(p0, p1, p2), ang(p1, p2, p0)), ang(p2, p0, p1))
    return {
        "verts": nv, "edges": ne, "faces": nf,
        "boundary_edges": int((ecount == 1).sum()),
        "nonmanifold_edges": int((ecount > 2).sum()),
        "loose_edges": int((ecount == 0).sum()),
        "dup_directed_edges": int(dup_dir),
        "unpaired_directed_edges": no_rev,
        "volume_mm3_by_mat": vols,
        "min_area_mm2": float(area.min()),
        "n_area_lt_1e-4": int((area < 1e-4).sum()),
        "min_angle_deg": float(amin.min()),
        "n_angle_lt_1deg": int((amin < 1.0).sum()),
        "ok": bool((ecount == 2).all() and dup_dir == 0 and no_rev == 0 and all(x > 0 for x in vols.values())),
    }
