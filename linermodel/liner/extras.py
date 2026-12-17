"""
Lead-owned extras built on top of build.build_all():

  build_seals(scene)   PU sealant strips filling every 8 mm seam gap (the suture's "collagen layer").
                       Transverse seals sit halfway between the two rows (0.5 mm below the upstream
                       row, 0.5 mm above the downstream row), so payload only ever steps DOWN.
                       Seams parallel to the flow sit SEAL_RECESS below the panels.
                       Headboard/front-cove seals are flush.
  build_plugs(scene)   Replaces build_all's flat plugs with CONFORMAL flush plugs: each plug's top
                       follows the crowned land exactly (+0.05 mm so it renders), so no rim stands
                       proud of the surface.

Both reuse geometry.build_panel, so every piece is a closed manifold solid like the panels.
"""
import math
import time

import numpy as np
import bpy

from . import spec, features, suture, geometry, build

PLUG_LIFT = 0.05      # mm, render separation above the working surface
PLUG_DEPTH = 2.0      # mm, plug depth below the datum-step plane
POLE_EPS = 3e-3       # rad, keeps roll seal strips off the exact sphere pole


def _shift(fn, off):
    def disp(u, v, _fn=fn, _off=float(off)):
        d = np.asarray(_fn(u, v), dtype=np.float64)
        return d + _off
    return disp


def _const(val):
    def disp(u, v, _val=float(val)):
        return np.full(np.broadcast(np.asarray(u), np.asarray(v)).shape, _val, dtype=np.float64)
    return disp


def _rect(u0, u1, v0, v1):
    return np.array(suture.rect_outline(u0, u1, v0, v1, spec.RES_EDGE), dtype=np.float64)


def _roll_rect(s0, s1, phi0, phi1):
    o = _rect(s0, s1, spec.R * phi0, spec.R * phi1)   # arc-length chart, then back to radians
    o[:, 1] /= spec.R
    return o


def _bbox(o):
    return (float(o[:, 0].min()), float(o[:, 0].max()), float(o[:, 1].min()), float(o[:, 1].max()))


def _coll(scene, name):
    root = bpy.data.collections.get(build.ROOT)
    if root is None or root.name not in [c.name for c in scene.collection.children_recursive]:
        raise RuntimeError("run build.build_all(scene) first")
    for c in root.children:
        if c.name == name or c.name.startswith(name + "."):
            return c
    c = bpy.data.collections.new(name)
    root.children.link(c)
    return c


def _clear_coll(c):
    meshes = set()
    for ob in list(c.objects):
        if ob.type == "MESH" and ob.data:
            meshes.add(ob.data)
        bpy.data.objects.remove(ob, do_unlink=True)
    for me in meshes:
        if me.users == 0:
            bpy.data.meshes.remove(me)


def _set_material(obj, mat_name, color):
    mat = geometry.get_material(mat_name, color)
    me = obj.data
    me.materials.clear()
    me.materials.append(mat)
    n = len(me.polygons)
    me.polygons.foreach_set("material_index", np.zeros(n, dtype=np.int32))


# ------------------------------------------------------------------------------------ seals
def seal_specs():
    g = 0.5 * spec.SEAM_GAP
    R, XF, SMAX, H = spec.R, spec.X_FLAT, spec.S_MAX, spec.H
    st = spec.SEAM_STEP
    rows = list(spec.ROWS_Y)
    nrow = len(rows) - 1
    main_samp = features.sample_points_main
    out = []

    # transverse bone-suture seals between row r and r+1, full U width
    for r, ys in enumerate(spec.Y_SEAMS, start=1):
        o = np.array(suture.seal_outline(ys, -SMAX, SMAX), dtype=np.float64)
        out.append(dict(name=f"SEAL_T_R{r}R{r + 1}", patch="main", outline=o,
                        disp=_shift(features.main_disp, -st * (r + 0.5)), samp=main_samp))

    # front seam: front cove (row 0) <-> row 1, split at y = R between the roll and main patches
    o = _rect(-SMAX, SMAX, R, R + g)
    out.append(dict(name="SEAL_F_MAIN", patch="main", outline=o,
                    disp=_shift(features.main_disp, -0.5 * st), samp=main_samp))
    o = _roll_rect(-SMAX, SMAX, 0.0, math.asin(g / R))
    out.append(dict(name="SEAL_F_ROLL", patch="roll", outline=o,
                    disp=_const(-0.5 * st), samp=features.sample_points_roll))

    # headboard <-> front cove seam (both row 0, flush): roll half + head bottom + head sides
    o = _roll_rect(-SMAX, SMAX, math.acos(g / R), 0.5 * math.pi - POLE_EPS)
    out.append(dict(name="SEAL_H_ROLL", patch="roll", outline=o,
                    disp=_const(0.0), samp=features.sample_points_roll))
    o = _rect(-XF, XF, R, R + g)
    out.append(dict(name="SEAL_H_BOTTOM", patch="head", outline=o,
                    disp=features.head_disp, samp=features.sample_points_head))
    for side, (x0, x1) in (("L", (-XF, -XF + g)), ("R", (XF - g, XF))):
        o = _rect(x0, x1, R + g, H)
        out.append(dict(name=f"SEAL_H_SIDE_{side}", patch="head", outline=o,
                        disp=features.head_disp, samp=features.sample_points_head))

    # longitudinal seals (parallel to flow) at s = -XF, 0, +XF in every row, recessed
    for r in range(1, nrow + 1):
        front = ("line", rows[0], True) if r == 1 else ("suture", rows[r - 1])
        rear = ("line", rows[-1], False) if r == nrow else ("suture", rows[r])
        for sc, tag in ((-XF, "SL"), (0.0, "C"), (XF, "SR")):
            o = np.array(suture.seal_outline_longitudinal(sc, front, rear), dtype=np.float64)
            out.append(dict(name=f"SEAL_L_{tag}_R{r}", patch="main", outline=o,
                            disp=_shift(features.main_disp, -st * r - spec.SEAL_RECESS),
                            samp=main_samp))
    return out


def build_seals(scene):
    t0 = time.perf_counter()
    coll = _coll(scene, "Liner_Seals")
    _clear_coll(coll)
    stats = {}
    for ss in seal_specs():
        bb = _bbox(ss["outline"])
        samples = ss["samp"](*bb)
        if ss["patch"] == "main":
            samples = build.refine_samples(ss["outline"], samples)
        obj = geometry.build_panel(ss["name"], ss["patch"], ss["outline"], samples, ss["disp"],
                                   spec.T_FACE, 0.0, coll)
        _set_material(obj, spec.MAT_SEAL, (0.05, 0.05, 0.055, 1.0))
        obj["liner_seal"] = ss["name"]
        stats[ss["name"]] = dict(geometry.LAST_STATS.get(ss["name"], {}))
    return {"count": len(stats), "time": round(time.perf_counter() - t0, 2),
            "faces": int(sum(v.get("faces", 0) for v in stats.values()))}


# ------------------------------------------------------------------------------------ plugs
def _circle(cu, cv, r):
    n = max(24, int(math.ceil(2 * math.pi * r / (0.75 * spec.RES_EDGE))))
    a = np.linspace(0.0, 2 * math.pi, n, endpoint=False)
    return np.stack([cu + r * np.cos(a), cv + r * np.sin(a)], axis=1)


def _disc_samples(cu, cv, r, h=1.2):
    g = np.arange(-r, r + 1e-9, h)
    U, V = np.meshgrid(g, g)
    m = U ** 2 + V ** 2 < (r - 0.6 * h) ** 2
    return np.stack([cu + U[m], cv + V[m]], axis=1)


def build_plugs(scene):
    t0 = time.perf_counter()
    coll = _coll(scene, "Liner_Fasteners")
    _clear_coll(coll)
    old = bpy.data.meshes.get(build.PLUG_MESH)
    if old is not None and old.users == 0:
        bpy.data.meshes.remove(old)

    rp = 0.5 * spec.FAST_PLUG_D
    fp = features.fastener_positions()
    panels = [ps for ps in build.panel_specs()]
    placed, skipped = 0, 0
    for key in ("main", "head"):
        pts = np.asarray(fp.get(key, np.zeros((0, 2))), dtype=np.float64).reshape(-1, 2)
        cand = [ps for ps in panels if ps["patch"] == key]
        for (cu, cv) in pts:
            owner = None
            for ps in cand:
                if bool(np.asarray(suture.outline_contains(np.array([[cu, cv]]), ps["outline"]))[0]):
                    d = float(np.asarray(suture.outline_distance(np.array([[cu, cv]]), ps["outline"],
                                                                 max_dist=rp + 1.0))[0])
                    if d >= rp:
                        owner = ps
                    break
            if owner is None:
                skipped += 1
                continue
            r = owner["row"]
            placed += 1
            name = f"PLUG_{owner['name']}_{placed:03d}"
            obj = geometry.build_panel(name, key, _circle(cu, cv, rp), _disc_samples(cu, cv, rp),
                                       _shift(owner["disp_fn"], PLUG_LIFT),
                                       PLUG_DEPTH + spec.SEAM_STEP * r, 0.0, coll)
            _set_material(obj, spec.MAT_PLUG, (0.08, 0.08, 0.09, 1.0))
            obj["liner_plug"] = owner["name"]
    return {"placed": placed, "skipped": skipped, "time": round(time.perf_counter() - t0, 2)}
