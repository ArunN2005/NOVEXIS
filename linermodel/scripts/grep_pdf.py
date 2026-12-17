import sys, re, fitz
doc = fitz.open(sys.argv[1])
if doc.needs_pass: print("auth:", doc.authenticate(""))
text = "\n".join(p.get_text() for p in doc)
print("pages", doc.page_count, "chars", len(text))
for kw in ["plastic limit", "maximum adhesion", "moisture content", "normal pressure", "dump truck", "contact angle", "ridge"]:
    for m in list(re.finditer(kw, text, re.I))[:3]:
        s = text[max(0, m.start()-300): m.end()+300].replace("\n", " ")
        print(f"\n[{kw}] ...{s}...")
