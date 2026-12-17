import sys, fitz
src, outdir = sys.argv[1], sys.argv[2]
doc = fitz.open(src)
for i, p in enumerate(doc):
    pix = p.get_pixmap(dpi=110)
    pix.save(f"{outdir}/page_{i+1:02d}.png")
    print(i+1, pix.width, pix.height)
