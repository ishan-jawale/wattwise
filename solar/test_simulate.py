import numpy as np

from simulate import simulate_day

load = np.full((1, 24), 500.0)
pv = np.zeros((1, 24))
pv[0, 10] = 2000
pv[0, 11] = 2000

r = simulate_day(load, pv, 2)
assert np.isclose(r["direct"].sum(), 1000)
assert np.isclose(r["export"][0, 10], 0)
# The second sunny hour can store only 650 Wh after charging losses.
assert np.isclose(r["export"][0, 11], 1500 - 650 / 0.9)
assert np.isclose(r["from_battery"].sum(), 2000)
assert np.allclose(r["from_battery"][0, 12:16], 500)
assert np.allclose(r["grid"][0, 12:16], 0)
assert np.isclose(r["grid"].sum(), 500 * 24 - 1000 - 2000)
assert np.allclose(r["direct"] + r["from_battery"] + r["grid"], load)

r0 = simulate_day(load, pv, 0)
assert np.isclose(r0["export"].sum(), 3000)
assert np.isclose(r0["grid"].sum(), 500 * 24 - 1000)
print("all checks pass")
