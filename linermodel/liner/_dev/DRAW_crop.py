"""DRAW dev helper: crop a paper-mm region of a sheet PNG.  usage: python DRAW_crop.py sheet.png x0 y0 x1 y1 out.png"""
import sys
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
src, x0, y0, x1, y1, out = sys.argv[1], *map(float, sys.argv[2:6]), sys.argv[6]
im = mpimg.imread(src)
h, w = im.shape[:2]
k = w / 420.0
r0, r1 = int(h - y1 * k), int(h - y0 * k)
c0, c1 = int(x0 * k), int(x1 * k)
plt.imsave(out, im[r0:r1, c0:c1])
