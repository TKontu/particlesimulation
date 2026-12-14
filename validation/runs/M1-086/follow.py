"""Follow single particles through the stored states, which hold no id (premise 1 of RULES.md). LLM-built.
States list the slots in use in slot order. Between two states a slot can drop out (drained, excluded) or come in (returned oil), so the lists are aligned in order:
the cheapest alignment, where a pair costs its distance from the place expected from the mean of both velocities and a slot without partner costs a fixed amount."""
import numpy as np
from numba import njit

BAND, ALONE, UNIT = 600, 2.0, 0.006                                                    # slots, cost, m


@njit(cache=True)
def _align(a, b, dt):
    n, m, w = len(a), len(b), 2 * BAND + 1
    lo = min(0, m - n) - BAND // 2                                                    # offset j - i runs from lo to lo + w - 1
    cost, came = np.full(w + 1, 1e18), np.zeros((n + 1, w), np.uint8)                  # 0 pair, 1 a alone, 2 b alone
    for k in range(w):
        j = lo + k
        if j >= 0:
            cost[k], came[0, k] = ALONE * j, 2
    for i in range(1, n + 1):
        new = np.full(w + 1, 1e18)
        for k in range(w):
            j = i + lo + k
            if j < 0 or j > m:
                continue
            best, how = cost[k + 1] + ALONE, 1
            if j > 0:
                s = 0.0
                for q in range(3):
                    d = b[j - 1, q] - a[i - 1, q] - 0.5 * dt * (a[i - 1, 3 + q] + b[j - 1, 3 + q])
                    s += d * d
                c = cost[k] + np.sqrt(s) / UNIT
                if c < best:
                    best, how = c, 0
                if k > 0 and new[k - 1] + ALONE < best:
                    best, how = new[k - 1] + ALONE, 2
            new[k], came[i, k] = best, how
        cost = new
    to, i, k = np.full(n, -1, np.int64), n, m - n - lo
    while i > 0:
        how = came[i, k]
        if how == 0:
            to[i - 1] = i + lo + k - 1
            i -= 1
        elif how == 1:
            i -= 1
            k += 1
        else:
            k -= 1
    return to


def partner(a, b, dt):
    """For each particle of state a its row in state b, or -1."""
    if len(a) == len(b):
        d = b[:, :3] - a[:, :3] - 0.5 * dt * (a[:, 3:6] + b[:, 3:6])
        if np.linalg.norm(d, axis=1).max() < ALONE * UNIT:
            return np.arange(len(a))
    return _align(a, b, dt)
