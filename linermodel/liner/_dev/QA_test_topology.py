"""QA dev test: pure-numpy mesh topology checks on synthetic meshes (run from the project root)."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import numpy as np
from liner import qa


def to_arrays(V, faces, mats=None):
    V = np.asarray(V, float)
    edges = {}
    lv, le, ps, pt = [], [], [], []
    for f in faces:
        ps.append(len(lv))
        pt.append(len(f))
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            k = (min(a, b), max(a, b))
            if k not in edges:
                edges[k] = len(edges)
            lv.append(a)
            le.append(edges[k])
    E = np.array(sorted(edges, key=edges.get)).reshape(-1, 2)
    pm = np.zeros(len(faces), int) if mats is None else np.asarray(mats)
    return V, E, np.array(lv), np.array(le), np.array(ps), np.array(pt), pm


def cube(o=(0, 0, 0), a=1.0, off=0):
    x, y, z = o
    V = [(x, y, z), (x + a, y, z), (x + a, y + a, z), (x, y + a, z),
         (x, y, z + a), (x + a, y, z + a), (x + a, y + a, z + a), (x, y + a, z + a)]
    F = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return V, [tuple(i + off for i in f) for f in F]


V, F = cube(a=0.1)
st = qa._topology_stats(*to_arrays(V, F))
sh = st.pop("_shell")
print("closed cube:", st, "vol", sh["volume"], "closed", sh["closed"])
assert st["boundary_edges"] == 0 and st["non_manifold_edges"] == 0 and st["shells_closed"] == 1
assert abs(sh["volume"][0] - 1e-3) < 1e-12

st = qa._topology_stats(*to_arrays(V, F[:-1]))
sh = st.pop("_shell")
print("open cube:", st)
assert st["boundary_edges"] == 4 and st["shells_closed"] == 0

# two cubes in one object, different materials, plus a loose vertex and a degenerate face
V1, F1 = cube(a=0.1)
V2, F2 = cube(o=(0, 0, -0.1), a=0.1, off=8)
V3 = V1 + V2 + [(5, 5, 5)]
Fd = [(0, 1, 1)]   # degenerate (zero area) triangle -> also makes non-manifold edges
st = qa._topology_stats(*to_arrays(V3, F1 + F2, [0] * 6 + [1] * 6))
sh = st.pop("_shell")
print("two-material:", st, "vols", sh["volume"], "mats", sh["mat"])
assert st["shells"] == 2 and st["shells_closed"] == 2 and st["loose_verts"] == 1
# flipped face -> inconsistent winding
F4 = list(F1)
F4[0] = tuple(reversed(F4[0]))
st = qa._topology_stats(*to_arrays(V1, F4))
st.pop("_shell")
print("flipped face:", st)
assert st["inconsistent_winding_edges"] == 4
# degenerate
st = qa._topology_stats(*to_arrays(V1, F1 + Fd))
st.pop("_shell")
print("degenerate:", st)
assert st["degenerate_faces"] == 1
# components helper on a long chain
lab = qa._components(100000, np.arange(99999), np.arange(1, 100000))
assert lab.max() == 0
print("ALL TOPOLOGY TESTS PASSED")
