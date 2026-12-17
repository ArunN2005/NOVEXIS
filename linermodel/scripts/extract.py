import sys, fitz
src, outdir = sys.argv[1], sys.argv[2]
doc = fitz.open(src)
print("pages:", doc.page_count)
print("metadata:", doc.metadata)
with open(f"{outdir}/text.txt", "w", encoding="utf-8") as f:
    for i, p in enumerate(doc):
        t = p.get_text()
        f.write(f"\n\n===== PAGE {i+1} =====\n{t}")
        print(i+1, len(t), "chars,", len(p.get_images()), "images")
