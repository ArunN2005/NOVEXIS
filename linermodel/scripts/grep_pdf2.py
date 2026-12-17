import sys, re, fitz
doc = fitz.open(sys.argv[1])
text = "\n".join(p.get_text() for p in doc)
for kw in [r"5\.4\.2\.", "Sliding resistance is a monotonically", "temperature, electric"]:
    m = re.search(kw, text)
    if m: print(f"\n[{kw}]", text[max(0,m.start()-500): m.end()+1100].replace("\n"," "))
