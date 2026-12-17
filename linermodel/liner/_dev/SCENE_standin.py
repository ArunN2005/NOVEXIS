"""DEV ONLY (owner: SCENE agent). Rough stand-in liner for framing / look-dev of scene.py.

Builds the real U-section shape (main + roll + head patches, INTERFACES.md formulas) as single grid
surfaces displaced with liner.features, solidified T_FACE, with straight SEAM_GAP gaps filled by flush
M_SEAL strips (real build uses suture jigsaw seams). Row r surfaces are lowered SEAM_STEP*r.
Not part of the deliverable.
"""
import math

import bmesh
import bpy
import numpy as np

from liner import spec, features

MM = spec.MM


def _u_curve(s):
    """(Cx, Cz, n_in_x, n_in_z, core_x, core_z, m_x, m_z) of the U section, all in mm."""
    s = np.asarray(s, dtype=float)
    sg = np.where(s < 0, -1.0, 1.0)
    a = np.abs(s)
    R = spec.R
    cx = np.where(a <= spec.X_FLAT, s, 0.0)
    corex = np.where(a <= spec.X_FLAT, s, sg * spec.X_FLAT)
    corez = np.full_like(s, R)
    mx = np.zeros_like(s)
    mz = -np.ones_like(s)
    cove = (a > spec.X_FLAT) & (a < spec.S_WALL0)
    b = (a - spec.X_FLAT) / R
    mx = np.where(cove, sg * np.sin(b), mx)
    mz = np.where(cove, -np.cos(b), mz)
    wall = a >= spec.S_WALL0
    zw = R + a - spec.S_WALL0
    corez = np.where(wall, zw, corez)
    mx = np.where(wall, sg, mx)
    mz = np.where(wall, 0.0, mz)
    Cx = corex + R * mx
    Cz = corez + R * mz
    return Cx, Cz, -mx, -mz, corex, corez, mx, mz


def _grid_mesh(name, P, mat_names, flip=False):
    """P: (nv, nu, 3) metres -> quad grid mesh object data."""
    nv, nu, _ = P.shape
    me = bpy.data.meshes.new(name)
    me.vertices.add(nv * nu)
    me.vertices.foreach_set("co", P.reshape(-1).astype(np.float32))
    iv, iu = np.meshgrid(np.arange(nv - 1), np.arange(nu - 1), indexing="ij")
    a = (iv * nu + iu).ravel()
    q = np.stack([a, a + 1, a + nu + 1, a + nu], axis=1)
    if flip:
        q = q[:, ::-1]
    nf = len(q)
    me.loops.add(nf * 4)
    me.loops.foreach_set("vertex_index", q.ravel().astype(np.int32))
    me.polygons.add(nf)
    me.polygons.foreach_set("loop_start", (np.arange(nf) * 4).astype(np.int32))
    me.update(calc_edges=True)
    me.shade_smooth()
    for m in mat_names:
        me.materials.append(bpy.data.materials.get(m))
    return me


def _obj(name, me, coll, thick_mm=None):
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if thick_mm:
        md = ob.modifiers.new("solid", "SOLIDIFY")
        md.thickness = thick_mm * MM
        md.offset = -1.0
        md.use_even_offset = True
        md.use_quality_normals = True
    return ob


def build(scene, coll_name="SCENE_StandIn"):
    coll = bpy.data.collections.new(coll_name)
    scene.collection.children.link(coll)
    # ---- s samples for the main / roll patch
    s_floor = np.arange(-spec.X_FLAT, spec.X_FLAT + 1e-6, 4.0)
    s_cove = np.linspace(spec.X_FLAT, spec.S_WALL0, 31)[1:]
    s_wall = np.linspace(spec.S_WALL0, spec.S_MAX, 66)[1:]
    s_pos = np.concatenate([s_cove, s_wall])
    s_all = np.concatenate([-s_pos[::-1], s_floor, s_pos])
    Cx, Cz, nx, nz, corex, corez, mx, mz = _u_curve(s_all)
    g = 0.5 * spec.SEAM_GAP
    rows = spec.ROWS_Y
    objs = []
    for r in range(1, 5):
        y0 = rows[r - 1] + g
        y1 = rows[r] - (g if r < 4 else 0.0)
        ys = np.arange(y0, y1, 10.0)
        fine = ((ys > 2500) & (ys < 3300)) | (ys > spec.L - 700)
        extra = []
        for yy in ys[fine]:
            extra += [yy + 2.5, yy + 5.0, yy + 7.5]
        ys = np.unique(np.clip(np.concatenate([ys, extra, [y0, y1]]), y0, y1))
        S, Y = np.meshgrid(s_all, ys)
        D = features.main_disp(S, Y) - spec.SEAM_STEP * r
        P = np.stack([Cx[None, :] + D * nx[None, :], Y, Cz[None, :] + D * nz[None, :]], axis=-1) * MM
        me = _grid_mesh(f"SI_ROW{r}", P, ["M_UHMWPE"], flip=False)
        objs.append(_obj(f"SI_ROW{r}", me, coll, spec.T_FACE))
    # ---- seal strips (flat, flush with the downstream-row datum, 8 mm wide) at the 3 seams + front seam
    for k, ys in enumerate([spec.Y_FLOOR0] + spec.Y_SEAMS):
        r = k  # upstream row index
        Yv = np.array([ys - g, ys + g])
        S, Y = np.meshgrid(s_all, Yv)
        Dz = -spec.SEAM_STEP * (r + 0.5)
        P = np.stack([Cx[None, :] + Dz * nx[None, :] + 0 * Y, Y, Cz[None, :] + Dz * nz[None, :] + 0 * Y], axis=-1) * MM
        me = _grid_mesh(f"SI_SEAL{k}", P, ["M_SEAL"], flip=False)
        objs.append(_obj(f"SI_SEAL{k}", me, coll, spec.T_FACE - 1.0))
    # ---- roll patch (front cove), phi 0..pi/2
    phi = np.radians(np.arange(0, 90.0001, 3.0))
    PH, SS = np.meshgrid(phi, s_all, indexing="ij")
    cx = np.broadcast_to(corex, SS.shape)
    cz = np.broadcast_to(corez, SS.shape)
    m_x = np.broadcast_to(mx, SS.shape)
    m_z = np.broadcast_to(mz, SS.shape)
    R = spec.R
    X = cx + R * np.cos(PH) * m_x
    Yr = R - R * np.sin(PH)
    Z = cz + R * np.cos(PH) * m_z
    P = np.stack([X, Yr, Z], axis=-1)
    # pull back from the front seam: phi 0 is at y = R; shift y by -g (tiny visual gap)
    P[..., 1] -= g * np.cos(PH)
    me = _grid_mesh("SI_ROLL", P * MM, ["M_UHMWPE"], flip=True)
    objs.append(_obj("SI_ROLL", me, coll, spec.T_FACE))
    # ---- head patch
    xs = np.arange(-spec.X_FLAT, spec.X_FLAT + 1e-6, 4.0)
    zs = np.arange(spec.R, spec.H + 1e-6, 10.0)
    XX, ZZ = np.meshgrid(xs, zs)
    D = features.head_disp(XX, ZZ)
    P = np.stack([XX, D, ZZ], axis=-1) * MM
    me = _grid_mesh("SI_HEAD", P, ["M_UHMWPE"], flip=True)
    objs.append(_obj("SI_HEAD", me, coll, spec.T_FACE))
    # ---- plugs (flush discs) at fastener positions
    fp = features.fastener_positions()["main"]
    for i, (s, y) in enumerate(fp):
        r = 1 + int(np.sum(y > np.asarray(spec.Y_SEAMS)))
        z = float(features.floor_disp(s, y)) - spec.SEAM_STEP * r
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=spec.FAST_PLUG_D / 2 * MM,
                              radius2=spec.FAST_PLUG_D / 2 * MM, depth=spec.FAST_PLUG_T * MM)
        me = bpy.data.meshes.new(f"SI_PLUG{i}")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(bpy.data.materials.get("M_PLUG"))
        ob = bpy.data.objects.new(f"SI_PLUG{i}", me)
        ob.location = (s * MM, y * MM, (z - spec.FAST_PLUG_T / 2 + 0.05) * MM)
        coll.objects.link(ob)
        objs.append(ob)
    return coll, objs


def destroy(coll_name="SCENE_StandIn"):
    coll = bpy.data.collections.get(coll_name)
    if coll is None:
        return 0
    n = 0
    for ob in list(coll.objects):
        me = ob.data
        bpy.data.objects.remove(ob)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
        n += 1
    bpy.data.collections.remove(coll)
    return n
