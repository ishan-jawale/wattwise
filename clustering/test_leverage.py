"""python clustering/test_leverage.py"""
import numpy as np

from kmeans_reference import leverage

rng = np.random.default_rng(0)
wh = rng.uniform(1000, 20000, 500)
peak = rng.uniform(0, 0.5, 500)

one = leverage(wh, peak, np.zeros(500, dtype=int))
assert np.isclose(one.leverage.iloc[0], 1.0)

many = leverage(wh, peak, rng.integers(0, 5, 500))
assert np.isclose(many.share_of_use.sum(), 1.0)
assert np.isclose(many.share_of_peak.sum(), 1.0)

two = leverage(np.array([100.0, 100.0]), np.array([0.3, 0.1]), np.array([0, 1]))
assert np.allclose(two.leverage, [1.5, 0.5])
print("leverage tests pass")
