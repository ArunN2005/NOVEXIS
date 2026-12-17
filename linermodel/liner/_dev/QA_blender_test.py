"""QA dev test (Blender only): synthetic objects in scene WIP_QA -> mesh_report.

build()   creates scene WIP_QA + collection QA_TEST_Liner (children ..._Fasteners, ..._Seals) with:
  QA_TEST_cube_closed     closed 100 mm cube, slot 0 QA_TEST_M_UHMWPE          -> must PASS
  QA_TEST_cube_open       same cube minus one face                              -> must be FLAGGED
  QA_TEST_SEAL_strip      closed 8 x 20 x 300 mm box, QA_TEST_M_SEAL (PU)       -> PASS, PU mass
  QA_TEST_FLOOR_R1_R/R2_R top-surface grids, D = floor_disp - SEAM_STEP*r       -> seam Y1500 FLOOR_R PASS (1 mm step)
  QA_TEST_FLOOR_R1_L/R2_L both at row-1 level (missing step)                    -> seam Y1500 FLOOR_L FAIL
  QA_TEST_PLUG_1          plug cylinder 0.3 mm proud on FLOOR_R1_R               -> flushness 0.3 mm
cleanup() removes everything above.
"""
import sys
import importlib

P = r"C:\Users\arunn\Desktop\linermodel"
if P not in sys.path:
    sys.path.insert(0, P)

import numpy as np
import bpy

import liner.spec as spec
importlib.reload(spec)
import liner.features as features
importlib.reload(features)
import liner.qa as qa
importlib.reload(qa)

PFX = "QA_TEST_"
SCENE = "WIP_QA"


def _mat(name):
    m = bpy.data.materials.get(name)
    return m if m is not None else bpy.data.materials.new(name)


def _obj(name, V, F, coll, mats):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in V], [], [tuple(f) for f in F])
    me.update(calc_edges=True)
    for m in mats:
        me.materials.append(_mat(m))
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def _box(x0, x1, y0, y1, z0, z1):
    V = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    F = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return V, F


def _grid(s0, s1, y0, y1, h, row):
    s = np.arange(s0, s1 + 1e-9, h)
    y = np.arange(y0, y1 + 1e-9, h)
    S_, Y_ = np.meshgrid(s, y)
    D = features.floor_disp(S_, Y_) - spec.SEAM_STEP * row
    V = np.stack([S_, Y_, D], -1).reshape(-1, 3) * spec.MM
    ns, ny = len(s), len(y)
    i = np.arange(ny - 1)[:, None] * ns + np.arange(ns - 1)[None, :]
    F = np.stack([i, i + 1, i + 1 + ns, i + ns], -1).reshape(-1, 4)
    return V, F


def build():
    cleanup()
    sc = bpy.data.scenes.new(SCENE)
    root = bpy.data.collections.new(PFX + "Liner")
    sc.collection.children.link(root)
    cf = bpy.data.collections.new(PFX + "Liner_Fasteners")
    cs = bpy.data.collections.new(PFX + "Liner_Seals")
    root.children.link(cf)
    root.children.link(cs)
    mm = spec.MM
    V, F = _box(0, 100 * mm, 0, 100 * mm, 0, 100 * mm)
    ob = _obj(PFX + "cube_closed", V, F, root, [PFX + "M_UHMWPE"])
    ob.location = (3.0, 3.0, 0.0)                      # outside the liner bbox on purpose? no: keep inside test bbox
    ob.location = (0.5, 1.0, 0.2)
    ob = _obj(PFX + "cube_open", V, F[:-1], root, [PFX + "M_UHMWPE"])
    ob.location = (0.7, 1.0, 0.2)
    V, F = _box(-4 * mm, 4 * mm, 500 * mm, 800 * mm, -25 * mm, 0)
    _obj(PFX + "SEAL_strip", V, F, cs, [PFX + "M_SEAL"])
    # seam panels (top surfaces only; open on purpose)
    for side, s0, s1, ok in (("R", 0.0, 300.0, True), ("L", -300.0, 0.0, False)):
        V, F = _grid(s0, s1, 1380.0, 1580.0, 2.0, 1)
        _obj(PFX + "FLOOR_R1_" + side, V, F, root, [PFX + "M_UHMWPE"])
        V, F = _grid(s0, s1, 1420.0, 1620.0, 2.0, 2 if ok else 1)
        _obj(PFX + "FLOOR_R2_" + side, V, F, root, [PFX + "M_UHMWPE"])
    # plug: 24 x 2 mm cylinder, top 0.3 mm proud of the row-1 surface at (200, 1400)
    s_p, y_p = 200.0, 1400.0
    ztop = float(features.floor_disp(np.array([s_p]), np.array([y_p]))[0]) - spec.SEAM_STEP * 1 + 0.3
    n = 32
    a = 2 * np.pi * np.arange(n) / n
    r = 0.5 * spec.FAST_PLUG_D
    top = [((s_p + r * np.cos(t)) * mm, (y_p + r * np.sin(t)) * mm, ztop * mm) for t in a]
    bot = [(x, y, (ztop - spec.FAST_PLUG_T) * mm) for x, y, _ in top]
    F = [list(range(n)), list(range(2 * n - 1, n - 1, -1))] + [[i, n + i, n + (i + 1) % n, (i + 1) % n] for i in range(n)]
    _obj(PFX + "PLUG_1", top + bot, F, cf, [PFX + "M_PLUG"])
    return {"scene": sc.name, "objects": [o.name for o in root.all_objects]}


def cleanup():
    root = bpy.data.collections.get(PFX + "Liner")
    if root is not None:
        objs = list(root.all_objects)
        meshes = [o.data for o in objs]
        for o in objs:
            bpy.data.objects.remove(o, do_unlink=True)
        for m in meshes:
            if m is not None and m.users == 0:
                bpy.data.meshes.remove(m)
        for c in list(root.children_recursive):
            bpy.data.collections.remove(c)
        bpy.data.collections.remove(root)
    for nm in ("M_UHMWPE", "M_SEAL", "M_PLUG"):
        m = bpy.data.materials.get(PFX + nm)
        if m is not None and m.users == 0:
            bpy.data.materials.remove(m)
    sc = bpy.data.scenes.get(SCENE)
    if sc is not None:
        bpy.data.scenes.remove(sc)


def run():
    info = build()
    rep = qa.mesh_report(PFX + "Liner", name_prefix=PFX)
    return info, rep
