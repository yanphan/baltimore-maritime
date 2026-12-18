"""Exact optimum by dynamic programming over sets of vessels, written apart from the decoder in model.py to check the GA.

shortcut: all 2^n sets are visited, fine up to about 18 vessels; use a MIP solver beyond that.
"""

from src.optimization.model import Problem


def best_orders(p: Problem) -> dict[int, tuple[int, float]]:
    """For each set of waiting vessels (bit mask) that fits the horizon: the lowest (late shipments, late hours) over all its orders."""
    n, front, best = p.n, {0: [(0.0, -1, 0, 0, 0.0)]}, {}  # state: channel free from, frame of the last entry, entries in it, late shipments, late hours

    def dominates(a: tuple, b: tuple) -> bool:
        return a[3] <= b[3] and a[4] <= b[4] + 1e-12 and a[0] <= b[0] + 1e-12 and (a[1] < b[1] or (a[1] == b[1] and a[2] <= b[2]))

    for mask in range(1 << n):  # every subset of a mask has a smaller number
        states = front.pop(mask, None)
        if not states:
            continue
        low = min((s[3], s[4]) for s in states)
        best[mask] = (low[0], round(low[1], 9))
        for i, v in enumerate(p.v):
            if mask >> i & 1:
                continue
            kept = front.setdefault(mask | 1 << i, [])
            for free, last, used, shipments, hours in states:
                t = max(v.a, v.open, free)
                k = min(int(t // p.frame), p.frames - 1)
                count = used if k == last else 0
                while k < p.frames and count >= p.c_bal[k]:
                    k, count = k + 1, 0
                    t = k * p.frame
                if k == p.frames or t + v.p > p.H:
                    continue
                late = t + v.p + p.after_bal - v.d
                late = late if late > 1e-9 else 0.0
                new = (t + v.p, k, count + 1, shipments + (v.w if late else 0), hours + late)
                if not any(dominates(s, new) for s in kept):
                    kept[:] = [s for s in kept if not dominates(new, s)] + [new]
    return best


def total(p: Problem, orders: dict[int, tuple[int, float]], diverted: list[int]) -> tuple[int, float] | None:
    """(late shipments, late hours) of sending these vessels to Virginia and serving the others in their best order; None if not allowed."""
    if len(diverted) > p.cfg["virginia_total_capacity"] or any(p.v[i].draft is None or p.v[i].draft > p.cfg["max_divert_draft_m"] or not 0 <= p.v[i].b <= p.H for i in diverted):
        return None
    frames = [min(int(p.v[i].b // p.frame), p.frames - 1) for i in diverted]
    mask = (1 << p.n) - 1 - sum(1 << i for i in diverted)
    if mask not in orders or any(frames.count(k) > p.c_alt[k] for k in frames):
        return None
    late = {i: p.v[i].b + p.after_va - p.v[i].d for i in diverted}
    late = {i: h for i, h in late.items() if h > 1e-9}
    return orders[mask][0] + sum(p.v[i].w for i in late), round(orders[mask][1] + sum(late.values()), 9)


def solve(p: Problem) -> tuple[tuple[int, float], list[int]] | None:
    """Best value and the vessels it diverts, or None if no plan fits the horizon."""
    orders, best = best_orders(p), None
    for mask in orders:
        diverted = [i for i in range(p.n) if not mask >> i & 1]
        value = total(p, orders, diverted)
        if value is not None and (best is None or value < best[0]):
            best = (value, diverted)
    return best
