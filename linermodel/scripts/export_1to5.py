"""
Export a 1:5 scale floor panel of the NOVEXIS Hydro-Shed liner for CNC routing (UHMWPE / HDPE).

Outputs (in cnc_1to5/):
  <PANEL>_1to5_surface.stl   watertight heightfield block covering the panel + margin (3D roughing/finishing)
  <PANEL>_1to5_outline.dxf   exact panel outline incl. bone-suture edges (2D profile cut), R12 DXF
  <PANEL>_1to5_preview.png   shaded preview with the outline overlaid

Model frame (mm, already at 1:5): origin = lower-left corner of the STL block, X across (s), Y along flow
(y, toward the tailgate), Z up from the underside. Both files share the same origin.

Usage: python -I scripts/export_1to5.py [PANEL] [--res 0.4]
"""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from liner import spec, features, suture

SCALE = 5.0          # real / model
BASE_Z = 9.0         # model mm: height of the floor datum above the underside (total ~10 mm)
MARGIN = 3.0         # model mm of surface beyond the outline so the profile cutter has stock
RES = 0.4            # model mm grid spacing (= 2 mm real)

PANELS = {
    # name: (left, right, front, rear) as in suture.panel_outline_main
    "FLOOR_R2_L": ((-spec.X_FLAT, True), (0.0, True), ("suture", spec.Y_SEAMS[0]), ("suture", spec.Y_SEAMS[1])),
    "FLOOR_R3_L": ((-spec.X_FLAT, True), (0.0, True), ("suture", spec.Y_SEAMS[1]), ("suture", spec.Y_SEAMS[2])),
    "FLOOR_R2_R": ((0.0, True), (spec.X_FLAT, True), ("suture", spec.Y_SEAMS[0]), ("suture", spec.Y_SEAMS[1])),
}


def write_stl(path, V, F):
    tri = V[F]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = n / np.where(ln == 0, 1, ln)
    rec = np.zeros(len(F), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"] = n
    rec["v"] = tri
    with open(path, "wb") as f:
        f.write(b"NOVEXIS Hydro-Shed liner 1:5 panel, units mm".ljust(80, b" "))
        f.write(struct.pack("<I", len(F)))
        rec.tofile(f)


def heightfield_block(xs, ys, Z):
    """Closed triangle mesh of a block whose top is Z (ny, nx) over grid xs, ys and bottom at z=0."""
    nx, ny = len(xs), len(ys)
    X, Y = np.meshgrid(xs, ys)
    top = np.stack([X, Y, Z], axis=-1).reshape(-1, 3)
    bot = np.stack([X, Y, np.zeros_like(Z)], axis=-1).reshape(-1, 3)
    V = np.vstack([top, bot])
    nb = nx * ny
    idx = np.arange(nb).reshape(ny, nx)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, 1:].ravel(), idx[1:, :-1].ravel()
    F = [np.stack([a, b, c], 1), np.stack([a, c, d], 1)]                  # top, CCW seen from +z
    F += [np.stack([a + nb, c + nb, b + nb], 1), np.stack([a + nb, d + nb, c + nb], 1)]   # bottom
    # side walls (outward normals)
    def wall(ring_top, outward_flip):
        t0, t1 = ring_top[:-1], ring_top[1:]
        b0, b1 = t0 + nb, t1 + nb
        f1, f2 = np.stack([t0, b0, b1], 1), np.stack([t0, b1, t1], 1)
        if outward_flip:
            f1, f2 = f1[:, ::-1], f2[:, ::-1]
        return [f1, f2]
    F += wall(idx[0, :], False)          # y min edge, walk +x
    F += wall(idx[-1, :], True)          # y max edge
    F += wall(idx[:, 0], True)           # x min edge, walk +y
    F += wall(idx[:, -1], False)         # x max edge
    return V, np.vstack(F).astype(np.int64)


def check_closed(F):
    e = np.sort(np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    _, cnt = np.unique(e, axis=0, return_counts=True)
    return int((cnt != 2).sum())


def write_dxf_r12(path, loops):
    L = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", "4", "9", "$MEASUREMENT", "70", "1",
         "0", "ENDSEC", "0", "SECTION", "2", "TABLES", "0", "TABLE", "2", "LAYER", "70", "1",
         "0", "LAYER", "2", "OUTLINE", "70", "0", "62", "1", "6", "CONTINUOUS", "0", "ENDTAB", "0", "ENDSEC",
         "0", "SECTION", "2", "ENTITIES"]
    for P in loops:
        L += ["0", "POLYLINE", "8", "OUTLINE", "66", "1", "70", "1", "10", "0.0", "20", "0.0", "30", "0.0"]
        for x, y in P:
            L += ["0", "VERTEX", "8", "OUTLINE", "10", f"{x:.4f}", "20", f"{y:.4f}", "30", "0.0"]
        L += ["0", "SEQEND", "8", "OUTLINE"]
    L += ["0", "ENDSEC", "0", "EOF"]
    with open(path, "w", newline="\r\n") as f:
        f.write("\n".join(L) + "\n")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    name = args[0] if args else "FLOOR_R2_L"
    res = float(sys.argv[sys.argv.index("--res") + 1]) if "--res" in sys.argv else RES
    left, right, front, rear = PANELS[name]
    out = os.path.join(ROOT, "cnc_1to5")
    os.makedirs(out, exist_ok=True)

    O = np.asarray(suture.panel_outline_main(left, right, front, rear), dtype=np.float64)   # real mm (s, y)
    s0, y0 = O[:, 0].min() - MARGIN * SCALE, O[:, 1].min() - MARGIN * SCALE
    s1, y1 = O[:, 0].max() + MARGIN * SCALE, O[:, 1].max() + MARGIN * SCALE

    xs = np.arange(0.0, (s1 - s0) / SCALE + 1e-9, res)
    ys = np.arange(0.0, (y1 - y0) / SCALE + 1e-9, res)
    S, Yr = np.meshgrid(s0 + xs * SCALE, y0 + ys * SCALE)
    D = np.asarray(features.main_disp(S, Yr), dtype=np.float64)            # real mm, row step omitted (constant)
    Z = BASE_Z + D / SCALE

    V, F = heightfield_block(xs, ys, Z)
    bad = check_closed(F)
    stl = os.path.join(out, f"{name}_1to5_surface.stl")
    write_stl(stl, V.astype(np.float32), F)

    loop = np.column_stack([(O[:, 0] - s0) / SCALE, (O[:, 1] - y0) / SCALE])
    dxf = os.path.join(out, f"{name}_1to5_outline.dxf")
    write_dxf_r12(dxf, [loop])

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LightSource
    ls = LightSource(azdeg=315, altdeg=35)
    rgb = ls.shade(Z, cmap=plt.cm.Greys_r, vert_exag=6, blend_mode="soft")
    fig, ax = plt.subplots(figsize=(7, 9.5), dpi=150)
    ax.imshow(rgb, origin="lower", extent=[xs[0], xs[-1], ys[0], ys[-1]])
    ax.plot(np.r_[loop[:, 0], loop[0, 0]], np.r_[loop[:, 1], loop[0, 1]], color="crimson", lw=0.8)
    ax.set_title(f"{name} at 1:5 (mm). Red = DXF profile cut; shading = STL surface")
    ax.set_xlabel("X (mm)")
    ax.set_ylabel("Y (mm), flow toward tailgate = +Y")
    fig.tight_layout()
    png = os.path.join(out, f"{name}_1to5_preview.png")
    fig.savefig(png)

    stats = {
        "panel": name,
        "block_mm": (round(xs[-1], 2), round(ys[-1], 2), round(float(Z.max()), 3)),
        "outline_bbox_mm": (round(loop[:, 0].ptp() if hasattr(loop[:, 0], "ptp") else float(np.ptp(loop[:, 0])), 2),
                            round(float(np.ptp(loop[:, 1])), 2)),
        "z_range_mm": (round(float(Z.min()), 3), round(float(Z.max()), 3)),
        "grid": (len(xs), len(ys)), "triangles": len(F), "open_edges": bad,
        "outline_points": len(loop),
        "stl_MB": round(os.path.getsize(stl) / 1e6, 1),
        "files": [stl, dxf, png],
    }
    for k, v in stats.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
