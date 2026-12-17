import sys, fitz
src, outdir = sys.argv[1], sys.argv[2]
doc = fitz.open(src)
# (page_index, x0,y0,x1,y1 as fractions, name)
crops = [
  (5, 0.50, 0.56, 0.98, 0.94, "p6_liner_system"),
  (6, 0.03, 0.55, 0.50, 0.93, "p7_hybrid_liner"),
  (8, 0.66, 0.20, 0.99, 0.56, "p9_cad_liner"),
  (8, 0.02, 0.56, 0.60, 0.98, "p9_dem_cfd_fea"),
  (9, 0.50, 0.17, 0.99, 0.75, "p10_rig"),
  (4, 0.66, 0.24, 0.99, 0.99, "p5_prevent_release"),
]
for pi, a, b, c, d, name in crops:
    p = doc[pi]; r = p.rect
    clip = fitz.Rect(r.x0 + a*r.width, r.y0 + b*r.height, r.x0 + c*r.width, r.y0 + d*r.height)
    pix = p.get_pixmap(dpi=220, clip=clip)
    pix.save(f"{outdir}/{name}.png"); print(name, pix.width, pix.height)
