"""Hand-checked day for solar/simulate.py.

    python solar/test_simulate.py

Load is 500 Wh every hour. Solar is 2000 Wh in hours 10 and 11, 0 otherwise.
Battery 2 kWh, 90% round trip on charging.

Hour 10: direct 500, surplus 1500. Charge min(1500, 2000/0.9) = 1500 -> soc 1350. Export 0.
Hour 11: direct 500, surplus 1500. Charge min(1500, 650/0.9 = 722.2) -> soc 2000. Export 777.8.
Hours 12 to 15: battery gives 500 each hour -> soc 0 after hour 15. Grid 0 in 12 to 15.
All other hours: grid 500.
"""
import numpy as np

from simulate import simulate_day

load = np.full((1, 24), 500.0)
pv = np.zeros((1, 24))
pv[0, 10] = 2000
pv[0, 11] = 2000

r = simulate_day(load, pv, 2)
assert np.isclose(r["direct"].sum(), 1000)
assert np.isclose(r["export"][0, 10], 0)
assert np.isclose(r["export"][0, 11], 1500 - 650 / 0.9)
assert np.isclose(r["from_battery"].sum(), 2000)
assert np.allclose(r["from_battery"][0, 12:16], 500)
assert np.allclose(r["grid"][0, 12:16], 0)
assert np.isclose(r["grid"].sum(), 500 * 24 - 1000 - 2000)
# every Wh of load comes from exactly one source
assert np.allclose(r["direct"] + r["from_battery"] + r["grid"], load)

r0 = simulate_day(load, pv, 0)
assert np.isclose(r0["export"].sum(), 3000)
assert np.isclose(r0["grid"].sum(), 500 * 24 - 1000)
print("all checks pass")
