"""
build.py -- assemble the full NOVEXIS Hydro-Shed liner in a Blender scene.     Owner: GEOM

    row_step(r)      -> extra displacement (mm) of panel row r (0 = front cove/headboard, 1..4 floor/side)
    panel_specs()    -> list of panel definition dicts (reusable, e.g. for PU sealant strips)
    build_all(scene=None, clear=True, names=None) -> stats dict
    clear_tree(scene)  removes a previous NOVEXIS_Liner tree (objects + meshes) from that scene only

Collection tree (INTERFACES.md): NOVEXIS_Liner/ -> Liner_Floor, Liner_Side, Liner_Front,
Liner_Fasteners, Liner_Seals (left empty here: the lead fills it).
"""
import math
import time

import numpy as np
import bpy
from mathutils import Vector

from . import spec
from . import geometry

ROOT = "NOVEXIS_Liner"
SUBS = ("Liner_Floor", "Liner_Side", "Liner_Front", "Liner_Fasteners", "Liner_Seals")
PLUG_MESH = "Liner_PlugMesh"
PLUG_SEGMENTS = 32


# ------------------------------------------------------------------------------------ panel table
def row_step(r):
    """Extra working-surface displacement (mm) for panel row r: -SEAM_STEP*r (front pieces r = 0)."""
    return -float(spec.SEAM_STEP) * int(r)


def _stepped(fn, r):
    off = row_step(r)
    if off == 0.0:
        return fn

    def disp(u, v, _fn=fn, _off=off):
        return np.asarray(_fn(u, v), dtype=np.float64) + _off
    disp.__name__ = f"{getattr(fn, '__name__', 'disp')}_row{r}"
    return disp


def panel_specs():
    """All 18 panel definitions, in build order. Each dict:
        name, patch ("main"|"roll"|"head"), row (0..4), outline (N,2) CCW in patch params,
        bbox (u0, u1, v0, v1) of the outline, disp_fn(u, v) incl. row step, sample_fn() -> (N,2),
        t_face, t_back, collection (canonical child-collection name), kind ("front"|"floor"|"side").
    For the roll patch u = s (mm), v = phi (rad); the outline steps are <= RES_EDGE in arc length."""
    from . import features, suture
    g = 0.5 * spec.SEAM_GAP
    R, XF, SMAX = spec.R, spec.X_FLAT, spec.S_MAX
    out = []

    # front cove (roll patch, row 0)
    phi0, phi1 = math.asin(g / R), math.acos(g / R)
    o = np.array(suture.rect_outline(-SMAX, SMAX, R * phi0, R * phi1, spec.RES_EDGE), dtype=np.float64)
    o[:, 1] /= R
    bb = (-SMAX, SMAX, phi0, phi1)
    out.append(dict(name="FRONT_COVE", patch="roll", row=0, kind="front", outline=o, bbox=bb,
                    disp_fn=_stepped(features.roll_disp, 0),
                    sample_fn=(lambda b=bb: features.sample_points_roll(*b)),
                    t_face=spec.T_FACE, t_back=spec.T_BACK_FRONT, collection="Liner_Front"))
    # headboard (head patch, row 0)
    bb = (-(XF - g), XF - g, R + g, spec.H)
    o = np.array(suture.rect_outline(*bb, spec.RES_EDGE), dtype=np.float64)
    out.append(dict(name="FRONT_HEAD", patch="head", row=0, kind="front", outline=o, bbox=bb,
                    disp_fn=_stepped(features.head_disp, 0),
                    sample_fn=(lambda b=bb: features.sample_points_head(*b)),
                    t_face=spec.T_FACE, t_back=spec.T_BACK_FRONT, collection="Liner_Front"))

    rows = list(spec.ROWS_Y)
    nrow = len(rows) - 1
    cols = [("FLOOR", "L", (-XF, True), (0.0, True), "floor", spec.T_BACK_FLOOR, "Liner_Floor"),
            ("FLOOR", "R", (0.0, True), (XF, True), "floor", spec.T_BACK_FLOOR, "Liner_Floor"),
            ("SIDE", "L", (-SMAX, False), (-XF, True), "side", spec.T_BACK_SIDE, "Liner_Side"),
            ("SIDE", "R", (XF, True), (SMAX, False), "side", spec.T_BACK_SIDE, "Liner_Side")]
    for r in range(1, nrow + 1):
        front = ("line", rows[0], True) if r == 1 else ("suture", rows[r - 1])
        rear = ("line", rows[-1], False) if r == nrow else ("suture", rows[r])
        for pre, side, left, right, kind, tb, coll in cols:
            o = np.array(suture.panel_outline_main(left, right, front, rear), dtype=np.float64)
            bb = (float(o[:, 0].min()), float(o[:, 0].max()), float(o[:, 1].min()), float(o[:, 1].max()))
            out.append(dict(name=f"{pre}_R{r}_{side}", patch="main", row=r, kind=kind, outline=o, bbox=bb,
                            disp_fn=_stepped(features.main_disp, r),
                            sample_fn=(lambda b=bb: features.sample_points_main(*b)),
                            t_face=spec.T_FACE, t_back=tb, collection=coll))
    return out


# ------------------------------------------------------------------------------------ edge refinement (lead)
EDGE_BAND = (0.8, 1.8, 3.0)   # mm: inward offsets of extra sample rows along every main-patch outline
EDGE_BAND_STEP = 1.0          # mm: spacing of those rows along the outline


def refine_samples(outline, samples, offsets=EDGE_BAND, step=EDGE_BAND_STEP):
    """Replace interior samples within ~max(offsets) of the outline by dense rows parallel to it, so the
    triangles touching a seam edge are small and follow channel walls / grooves within ~0.05 mm.
    Main patch only (s, y in mm). outline is CCW, so the interior is on the left of each edge."""
    from . import suture
    O = np.asarray(outline, dtype=np.float64)
    A, B = O, np.roll(O, -1, axis=0)
    d = B - A
    L = np.linalg.norm(d, axis=1)
    ok = L > 1e-9
    A, d, L = A[ok], d[ok], L[ok]
    k = np.maximum(1, np.ceil(L / step).astype(int))
    idx = np.repeat(np.arange(len(A)), k)
    start = np.repeat(np.cumsum(k) - k, k)
    t = (np.arange(int(k.sum())) - start) / np.repeat(k, k)
    P0 = A[idx] + t[:, None] * d[idx]
    nrm = np.stack([-d[:, 1], d[:, 0]], axis=1) / L[:, None]
    N0 = nrm[idx]
    rows = []
    for off in offsets:
        P = P0 + off * N0
        inside = np.asarray(suture.outline_contains(P, O), dtype=bool)
        P = P[inside]
        dist = np.asarray(suture.outline_distance(P, O, max_dist=off + 1.0))
        rows.append(P[dist >= 0.85 * off])
    band = np.vstack(rows) if rows else np.zeros((0, 2))
    band = geometry._thin(band, 0.45 * step)
    S = np.asarray(samples, dtype=np.float64).reshape(-1, 2)
    dS = np.asarray(suture.outline_distance(S, O, max_dist=max(offsets) + 1.0))
    S = S[dS >= max(offsets) + 0.6]
    return np.vstack([S, band])


# ------------------------------------------------------------------------------------ collections
def _remove_tree(root):
    objs = list(root.all_objects)
    meshes = {o.data for o in objs if o.type == "MESH" and o.data is not None}
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)
    for m in meshes:
        if m.users == 0:
            bpy.data.meshes.remove(m)
    for c in reversed(list(root.children_recursive)):
        if c.name in bpy.data.collections:
            bpy.data.collections.remove(c)
    bpy.data.collections.remove(root)


def clear_tree(scene):
    """Remove a previous NOVEXIS_Liner tree (its objects and meshes) linked to `scene` only."""
    n = 0
    for c in list(scene.collection.children):
        if c.name == ROOT or c.name.startswith(ROOT + "."):
            _remove_tree(c)
            n += 1
    return n


def _make_tree(scene):
    root = bpy.data.collections.new(ROOT)
    scene.collection.children.link(root)
    colls = {"root": root}
    for n in SUBS:
        c = bpy.data.collections.new(n)
        root.children.link(c)
        colls[n] = c
    return colls


# ------------------------------------------------------------------------------------ fasteners
def _plug_mesh():
    """Shared flush plug: cylinder FAST_PLUG_D x FAST_PLUG_T, top face at local z = 0, axis +Z."""
    r = 0.5 * spec.FAST_PLUG_D * spec.MM
    h = spec.FAST_PLUG_T * spec.MM
    n = PLUG_SEGMENTS
    a = 2.0 * math.pi * np.arange(n) / n
    top = [(r * math.cos(t), r * math.sin(t), 0.0) for t in a]
    bot = [(x, y, -h) for x, y, _ in top]
    faces = [list(range(n)), list(range(2 * n - 1, n - 1, -1))]
    faces += [[i, n + i, n + (i + 1) % n, (i + 1) % n] for i in range(n)]
    me = bpy.data.meshes.new(PLUG_MESH)
    me.from_pydata(top + bot, [], faces)
    me.update(calc_edges=True)
    sm = np.array([False, False] + [True] * n)
    me.polygons.foreach_set("use_smooth", sm)
    ev = np.empty(2 * len(me.edges), dtype=np.int32)
    me.edges.foreach_get("vertices", ev)
    ev = ev.reshape(-1, 2)
    rim = (ev[:, 0] < n) == (ev[:, 1] < n)          # edges within the top ring or within the bottom ring
    attr = me.attributes.get("sharp_edge") or me.attributes.new("sharp_edge", "BOOLEAN", "EDGE")
    attr.data.foreach_set("value", rim)
    me.materials.append(geometry.get_material(spec.MAT_PLUG, (0.15, 0.15, 0.15, 1.0)))
    me.update()
    return me


def _place_fasteners(built, coll):
    """Plugs at features.fastener_positions() that fall fully inside a built panel; top flush with
    that panel's (row-stepped) working surface, axis along n_in."""
    from . import features, suture
    t0 = time.perf_counter()
    fp = features.fastener_positions()
    rp = 0.5 * spec.FAST_PLUG_D
    me = None
    placed, skipped = {}, 0
    for key in ("main", "head"):
        pts = np.asarray(fp.get(key, np.zeros((0, 2))), dtype=np.float64).reshape(-1, 2)
        if not len(pts):
            continue
        owner = np.full(len(pts), -1)
        cand = [(nm, ps) for nm, (ps, _) in built.items() if ps["patch"] == key]
        for j, (nm, ps) in enumerate(cand):
            inside = np.asarray(suture.outline_contains(pts, ps["outline"]), dtype=bool)
            if not inside.any():
                continue
            d = np.asarray(suture.outline_distance(pts, ps["outline"], max_dist=rp + 1.0))
            owner[inside & (d >= rp) & (owner < 0)] = j
        skipped += int((owner < 0).sum())
        for j, (nm, ps) in enumerate(cand):
            sel = np.nonzero(owner == j)[0]
            if not len(sel):
                continue
            u, v = pts[sel, 0], pts[sel, 1]
            S, n = geometry.patch_points(key, u, v)
            D = np.asarray(ps["disp_fn"](u, v), dtype=np.float64).reshape(-1)
            P = (S + D[:, None] * n) * spec.MM
            if me is None:
                me = _plug_mesh()
            for k in range(len(sel)):
                ob = bpy.data.objects.new(f"PLUG_{nm}_{k + 1:02d}", me)
                ob.location = tuple(float(c) for c in P[k])
                ob.rotation_mode = "QUATERNION"
                ob.rotation_quaternion = Vector((0.0, 0.0, 1.0)).rotation_difference(Vector(n[k].tolist()))
                ob["liner_plug"] = nm
                coll.objects.link(ob)
            placed[nm] = int(len(sel))
    return {"placed": int(sum(placed.values())), "per_panel": placed, "skipped_outside": skipped,
            "time": round(time.perf_counter() - t0, 3)}


# ------------------------------------------------------------------------------------ build
def build_all(scene=None, clear=True, names=None):
    """Build the full liner into `scene` (default: context scene). `names` optionally limits the
    panels built (testing). Returns stats: per-panel counts/timings, fasteners, total time."""
    T0 = time.perf_counter()
    if isinstance(scene, bool):            # tolerate the INTERFACES.md form build_all(True/False)
        scene, clear = None, scene
    scene = scene or bpy.context.scene
    removed = clear_tree(scene) if clear else 0
    colls = _make_tree(scene)
    specs = panel_specs()
    stats = {"scene": scene.name, "root": colls["root"].name, "removed_trees": removed, "panels": {}}
    built = {}
    tot_v = tot_f = 0
    for ps in specs:
        nm = ps["name"]
        if names and nm not in names:
            continue
        t = time.perf_counter()
        samples = ps["sample_fn"]()
        if ps["patch"] == "main":
            samples = refine_samples(ps["outline"], samples)
        ts = time.perf_counter() - t
        obj = geometry.build_panel(nm, ps["patch"], ps["outline"], samples, ps["disp_fn"],
                                   ps["t_face"], ps["t_back"], colls[ps["collection"]])
        obj["liner_row"] = ps["row"]
        st = dict(geometry.LAST_STATS[nm])
        st["sample_time"] = round(ts, 3)
        st["time"] = round(st["time"] + ts, 3)
        stats["panels"][nm] = st
        built[nm] = (ps, obj)
        tot_v += st["verts"]
        tot_f += st["faces"]
    stats["fasteners"] = _place_fasteners(built, colls["Liner_Fasteners"])
    stats["total_verts"] = tot_v
    stats["total_faces"] = tot_f
    stats["time"] = round(time.perf_counter() - T0, 3)
    return stats
