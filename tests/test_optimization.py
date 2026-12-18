"""Checks of the wait/divert decoder against hand-worked cases and brute force. The GA check needs numpy (app image)."""

import itertools
import random
import unittest

from src.optimization.exact import solve
from src.optimization.model import Problem, Vessel

try:
    from src.optimization.ga import run_ga
except ImportError:
    run_ga = None

CFG = {"horizon_hours": 24, "frame_hours": 6, "baltimore_frame_capacity": 1, "virginia_frame_capacity": 1, "virginia_total_capacity": 2, "max_divert_draft_m": 15.0,
       "port_hours_baltimore": 1.0, "road_hours_baltimore": 1.0, "port_hours_virginia": 2.0, "road_hours_virginia": 6.0}


def ship(i: int, **kw) -> Vessel:
    return Vessel(**{"mmsi": str(i), "name": str(i), "a": 0.0, "b": 5.0, "draft": 10.0, "w": 10, "p": 1.0, "open": 0.0, "d": 10.0, **kw})


def random_problem(seed: int, n: int = 5) -> Problem:
    rnd = random.Random(seed)
    return Problem([ship(i, a=rnd.uniform(0, 8), b=rnd.uniform(1, 12), w=rnd.randint(1, 30), p=rnd.choice([1.0, 2.0]), open=rnd.choice([0.0, 6.0]), d=rnd.uniform(6, 18),
                         draft=rnd.choice([9.0, 12.0, 16.0, None])) for i in range(n)], CFG)


class TestOptimizationModel(unittest.TestCase):
    def test_queue_waits_for_channel_and_for_next_frame(self) -> None:
        p = Problem([ship(0, a=2.0), ship(1), ship(2, d=12.5)], CFG)
        res = p.simulate([0, 0, 0], [0, 1, 2])
        self.assertEqual(res.start, {0: 2.0, 1: 6.0, 2: 12.0})  # one entry per 6-hour frame
        self.assertEqual(res.key, (0, 10, 2.5))  # delivered at 5, 9 and 15; only the last one is late
        two = Problem([ship(0, a=2.0), ship(1)], {**CFG, "baltimore_frame_capacity": 2})
        self.assertEqual(two.simulate([0, 0], [0, 1]).start, {0: 2.0, 1: 3.0})  # same frame, after the first has left

    def test_vessel_must_leave_channel_before_horizon(self) -> None:
        p = Problem([ship(0, a=3.0, p=2.0), ship(1)], {**CFG, "horizon_hours": 4, "frame_hours": 4})
        self.assertEqual(p.simulate([0, 0], [0, 1]).key, (1, 2, 0.0))  # the example in section 4: 3 > 4 - 2

    def test_repair_only_drops_from_the_full_frame(self) -> None:
        # 0 and 1 share a frame; 2 has the lowest urgency but its own frame has room. 3 has no draft, 4 is too deep.
        p = Problem([ship(0, w=20, d=1.0), ship(1, w=30, d=1.0), ship(2, b=7.0, w=1, d=1.0), ship(3, draft=None), ship(4, draft=15.1)], CFG)
        self.assertEqual(p.violation([1, 1, 1, 1, 1]), 2 + 1 + 3)
        self.assertEqual(p.repair([1, 1, 1, 1, 1]), [0, 1, 1, 0, 0])

    def test_random_plans_respect_every_constraint(self) -> None:
        rnd = random.Random(1)
        for seed in range(200):
            p = random_problem(seed, 6)
            res = p.evaluate([rnd.random() for _ in range(12)])
            self.assertEqual(p.violation(res.x), 0)
            self.assertEqual(sorted(res.order), [i for i in range(6) if not res.x[i]])
            entries = [res.start[i] for i in res.order if i in res.start]
            for i, nxt in zip(res.order, entries[1:]):
                self.assertGreaterEqual(nxt, res.start[i] + p.v[i].p)
            for i, s in res.start.items():
                self.assertTrue(p.r[i] <= s <= p.H - p.v[i].p)
            frames = [p.frame_of(s) for s in entries]
            self.assertTrue(all(frames.count(k) <= 1 for k in frames))

    def test_encode_round_trip(self) -> None:
        p = random_problem(3)
        self.assertEqual(p.decode_vector(p.encode([1, 0, 0, 1, 0], [4, 2, 0, 1, 3])), ([1, 0, 0, 1, 0], [4, 2, 0, 1, 3]))

    def test_exact_solver_matches_brute_force(self) -> None:
        for seed in range(25):
            p = random_problem(seed)
            key = min(p.simulate(list(x), list(pi)).key for x in itertools.product((0, 1), repeat=p.n) for pi in itertools.permutations(range(p.n)))
            got = solve(p)
            self.assertEqual(got is None, key[0] == 1)
            if got:
                self.assertEqual(got[0][0], key[1])
                self.assertAlmostEqual(got[0][1], key[2], places=6)  # hours are summed in another order

    @unittest.skipUnless(run_ga, "needs numpy")
    def test_ga_finds_brute_force_optimum_and_is_repeatable(self) -> None:
        for seed in range(3):
            p = random_problem(seed)
            exact = min(p.simulate(list(x), list(pi)).key for x in itertools.product((0, 1), repeat=p.n) for pi in itertools.permutations(range(p.n)))
            got = [run_ga(lambda u: p.evaluate(u).key, 2 * p.n, 7, num_generations=60) for _ in range(2)]
            self.assertEqual(got[0]["cost"], exact)
            self.assertEqual(got[0]["history"], got[1]["history"])


if __name__ == "__main__":
    unittest.main()
