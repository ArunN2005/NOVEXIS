import sys, time
sys.path.insert(0, r"C:\Users\arunn\Desktop\linermodel")
import numpy as np
import liner.features as F
print("PY", sys.version.split()[0], "NP", np.__version__)
rng = np.random.default_rng(0)
s = rng.uniform(-1000, 1000, 1_000_000); y = rng.uniform(150, 5600, 1_000_000)
t = time.perf_counter(); D = F.floor_disp(s, y); print("floor_disp 1e6", round(time.perf_counter() - t, 3), D.min(), D.max())
print("domes", len(F.dome_centers()), "fast", {k: v.shape for k, v in F.fastener_positions().items()})
print("floor panel", F.sample_points_main(-1000, 0, 1500, 2900).shape, "side", F.sample_points_main(1000, F.spec.S_MAX, 1500, 2900).shape)
print("head", F.sample_points_head(-996, 996, 154, 800).shape, "roll", F.sample_points_roll(-F.spec.S_MAX, F.spec.S_MAX, 0, 1.5).shape)
