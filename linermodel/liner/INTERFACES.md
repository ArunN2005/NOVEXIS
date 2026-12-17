# NOVEXIS Hydro-Shed liner — module contracts

Package root: `C:\Users\arunn\Desktop\linermodel\liner\` (import as `liner.*` with
`C:\Users\arunn\Desktop\linermodel` on `sys.path`). All numbers come from `liner/spec.py`.
Everything is millimetres until the final Blender mesh, which is metres (`spec.MM`).
All functions must be **vectorised numpy** (inputs are arrays of any matching shape) and must not import `bpy`
unless the module is Blender-only (`geometry.py`, `build.py`, `scene.py`, `qa.py` mesh part).

## Patches (owned by geometry.py)

| patch | params | datum surface S | inward normal n_in |
|---|---|---|---|
| `main` | (s, y), y in [Y_FLOOR0, L] | (Cx(s), y, Cz(s)) | from the U-curve |
| `roll` | (s, phi), phi in [0, pi/2] | core3(s) + R*(cos(phi)*m3(s) + sin(phi)*(0,-1,0)) | -(cos(phi)*m3 + sin(phi)*(0,-1,0)) |
| `head` | (x, z), x in [-X_FLAT, X_FLAT], z in [R, H] | (x, 0, z) | (0, 1, 0) |

U-curve (x-z plane), with sg = sign(s), a = |s|:
- floor  a <= X_FLAT:            C = (s, 0),                         core = (s, R),          m = (0, -1)
- cove   X_FLAT < a < S_WALL0:   b = (a-X_FLAT)/R, C = (sg*(X_FLAT+R sin b), R(1-cos b)), core = (sg*X_FLAT, R), m = (sg*sin b, -cos b)
- wall   a >= S_WALL0:           z = R + a - S_WALL0, C = (sg*W/2, z), core = (sg*X_FLAT, z), m = (sg, 0)
- C = core + R*m, n_in = -m (3D: m3 = (m_x, 0, m_z), core3 = (core_x, R, core_z) for the roll patch)

Final working-surface point: `P = S + D * n_in`. Back of UHMWPE: `S - T_FACE * n_in`.
Steel carrier (if t_back > 0): between `S - T_FACE*n_in` and `S - (T_FACE+t_back)*n_in`.

## features.py (displacement + sampling)

```python
channel_width(y) -> w                         # CH_W_FRONT..CH_W_REAR linear
floor_disp(s, y) -> D                         # channels + crowns + domes, |s|<=X_FLAT else 0
wall_disp(z, y) -> D                          # inclined grooves on vertical wall
main_disp(s, y) -> D                          # dispatch: floor | cove (0) | wall (z = R + |s| - S_WALL0)
head_disp(x, z) -> D                          # vertical headboard channels
roll_disp(s, phi) -> D                        # zeros
dome_centers() -> (N,2) array of (s, yc)      # all floor domes after seam-clearance skipping
fastener_positions() -> {"main": (N,2) (s,y), "head": (M,2) (x,z)}  # land crowns only, clear of domes/seams/channels
sample_points_main(s0, s1, y0, y1) -> (N,2)   # adaptive interior samples (floor: per-row adaptive to channel
                                              # taper; cove: RES_COVE_S x RES_COVE_Y; wall: RES_WALL grid)
sample_points_head(x0, x1, z0, z1) -> (N,2)
sample_points_roll(s0, s1, phi0, phi1) -> (N,2)
```

## suture.py (seam curves + panel outlines, param space)

```python
seam_centerline(y_s, s_min, s_max) -> (N,2)          # (s, y) ordered by increasing s, segments <= RES_EDGE
seam_edge(y_s, s_min, s_max, side) -> (N,2)          # side "up" (panel at smaller y) or "down"; offset SEAM_GAP/2
panel_outline_main(left, right, front, rear) -> (N,2) # closed CCW polygon in (s, y), no repeated end point
    # left/right: (s_value, inset: bool)   inset -> moved SEAM_GAP/2 toward the panel interior
    # front/rear: ("line", y_value, inset: bool) | ("suture", y_s)
rect_outline(u0, u1, v0, v1, step) -> (N,2)           # CCW rectangle, segments <= step (for roll/head)
interlock_metrics() -> dict                            # interlocking angle, min radius, tab count, etc.
```

## geometry.py + build.py (Blender)

```python
patch_points(patch, u, v) -> (S (N,3), n_in (N,3))
build_panel(name, patch, outline_uv, sample_uv, disp_fn, t_face, t_back, collection) -> bpy.types.Object
build_all(clear=True) -> dict stats   # in build.py; creates collection tree below and all panels
```

Row step: floor/side panels in row r (1..4) use `disp = features.main_disp(s, y) - SEAM_STEP*r`; front pieces r = 0.
PU sealant strips `SEAL_*` (material `M_SEAL`) fill the 8 mm gaps, built by the lead in child collection `Liner_Seals`.

Collection tree: `NOVEXIS_Liner/` -> `Liner_Floor`, `Liner_Side`, `Liner_Front`, `Liner_Fasteners`, `Liner_Seals`;
illustrative extras (scene.py) go in `Liner_WaterFX` (separate top-level collection, hide-able).

Panel names (18): `FRONT_HEAD`, `FRONT_COVE`, `FLOOR_R{1..4}_{L,R}`, `SIDE_R{1..4}_{L,R}`
(rows counted from the headboard; L = x<0).
Each panel object: origin at its bounding-box centre, material slot 0 = `M_UHMWPE`, slot 1 = `M_AR_STEEL`.
Working (top) faces smooth-shaded, boundary edges marked sharp, skirts/backs flat.

## scene.py (materials, stage, cameras, render) — names it must use

Materials: `M_UHMWPE`, `M_AR_STEEL`, `M_PLUG`, `M_WATER`, `M_SEAL`. Cameras: `CAM_HERO`, `CAM_TOP`, `CAM_SEAM`,
`CAM_FRONT`, `CAM_PROFILE`. Renders to `C:\Users\arunn\Desktop\linermodel\renders\`.

## qa.py

`analytic_report() -> dict`, `mesh_report(collection="NOVEXIS_Liner") -> dict`, `write_reports(out_dir)`
-> `qa_report.md` + `qa_report.json` in the project root.

## Blender etiquette (several agents share ONE live Blender session)

- Load tools with ToolSearch `select:mcp__Blender__execute_blender_code` (plus screenshot/render tools if needed).
- Import pattern inside Blender:
  `import sys, importlib; p=r"C:\Users\arunn\Desktop\linermodel"; sys.path.insert(0,p) if p not in sys.path else None; import liner.spec as spec; importlib.reload(spec)`
- Work ONLY in your own scene (`bpy.data.scenes.new("WIP_<YOURTAG>")`) or own collection. Never delete, rename or
  modify data you did not create. Never change `bpy.context.window.scene` unless your brief says so.
- Prefer the data API / bmesh. Avoid `bpy.ops` that depend on selection or the active object.
- Remove your WIP scene and its data when you finish (unless your brief says to keep it).
