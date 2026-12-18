"""Decoder for the Baltimore wait / Virginia divert problem of optimization_model.md. Numbers in brackets are its equations.

The search algorithm is not known here: it only sends a vector u in [0, 1]^(2n) to Problem.evaluate and compares the returned keys.
"""

import math
from dataclasses import dataclass

EARTH_RADIUS_NM = 3440.065


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_NM * math.asin(math.sqrt(a))


@dataclass
class Vessel:
    mmsi: str
    name: str
    a: float  # hours to the Baltimore waiting area (1)
    b: float  # hours to Virginia (2)
    draft: float | None
    w: int  # equivalent shipments (3)
    p: float  # hours in the restricted channel
    open: float  # channel opening for this draft
    d: float  # delivery deadline


@dataclass
class Result:
    key: tuple  # (0, late shipments, late hours) if feasible, else (1, vessels not scheduled, 0); smaller is better (20)
    x: list[int]  # after repair
    order: list[int]  # Baltimore queue (9)
    start: dict[int, float]  # channel entry of each waiting vessel (11)

    @property
    def feasible(self) -> bool:
        return self.key[0] == 0


class Problem:
    def __init__(self, vessels: list[Vessel], cfg: dict) -> None:
        self.v, self.cfg, self.n = vessels, cfg, len(vessels)
        self.H, self.frame = float(cfg["horizon_hours"]), float(cfg["frame_hours"])
        self.frames = math.ceil(self.H / self.frame)
        # A capacity is one number for every frame or a list with one number per frame.
        self.c_bal, self.c_alt = ([c] * self.frames if isinstance(c, int) else c for c in (cfg["baltimore_frame_capacity"], cfg["virginia_frame_capacity"]))
        if not len(self.c_bal) == len(self.c_alt) == self.frames:
            raise ValueError(f"Capacity lists need {self.frames} frames")
        self.after_bal = cfg["port_hours_baltimore"] + cfg["road_hours_baltimore"]
        self.after_va = cfg["port_hours_virginia"] + cfg["road_hours_virginia"]
        self.r = [max(v.a, v.open) for v in vessels]  # (6)
        self.eligible = [v.draft is not None and v.draft <= cfg["max_divert_draft_m"] and 0 <= v.b <= self.H for v in vessels]  # (4)
        self.g = [v.w * max(0.0, r + v.p + self.after_bal - v.d) for v, r in zip(vessels, self.r)]  # (18)

    def frame_of(self, t: float) -> int:
        return min(int(t / self.frame), self.frames - 1)  # t = H belongs to the last frame

    def decode_vector(self, u) -> tuple[list[int], list[int]]:
        """(8): first half is the port choice, second half the sort keys; ties go to the smaller index."""
        return [int(k >= 0.5) for k in u[: self.n]], sorted(range(self.n), key=lambda i: u[self.n + i])

    def violation(self, x: list[int]) -> int:
        """(17)"""
        used = [0] * self.frames
        for i in range(self.n):
            if x[i] and self.eligible[i]:
                used[self.frame_of(self.v[i].b)] += 1
        return (sum(x[i] and not self.eligible[i] for i in range(self.n)) + sum(max(0, u - c) for u, c in zip(used, self.c_alt))
                + max(0, sum(x) - self.cfg["virginia_total_capacity"]))

    def repair(self, x: list[int]) -> list[int]:
        """Send the least urgent vessels back to Baltimore: first inside each full frame, then over the whole horizon."""
        x = [int(x[i] and self.eligible[i]) for i in range(self.n)]
        groups = [([i for i in range(self.n) if x[i] and self.frame_of(self.v[i].b) == k], c) for k, c in enumerate(self.c_alt)]
        for members, cap in groups:
            for i in sorted(members, key=lambda i: self.g[i])[: max(0, len(members) - cap)]:
                x[i] = 0
        members = [i for i in range(self.n) if x[i]]
        for i in sorted(members, key=lambda i: self.g[i])[: max(0, len(members) - self.cfg["virginia_total_capacity"])]:
            x[i] = 0
        return x

    def simulate(self, x: list[int], pi: list[int]) -> Result:
        """Repair x, then run the channel queue (9)-(11) and score the plan (12), (13), (19)."""
        x = self.repair(x)
        order, start = [i for i in pi if not x[i]], {}
        free, frame, used = 0.0, -1, 0  # channel free from, current frame, entries in it
        for j, i in enumerate(order):
            t = max(self.r[i], free)
            k = self.frame_of(t)
            if k > frame:
                frame, used = k, 0
            while frame < self.frames and used >= self.c_bal[frame]:
                frame, used = frame + 1, 0
                t = frame * self.frame
            if frame >= self.frames or t > self.H - self.v[i].p:
                return Result((1, len(order) - j, 0.0), x, order, start)
            start[i], free, used = t, t + self.v[i].p, used + 1
        late = [max(0.0, self.finish(i, start) - v.d) for i, v in enumerate(self.v)]
        late = [0.0 if h < 1e-9 else h for h in late]  # rounding noise is not a delay
        return Result((0, sum(v.w for v, h in zip(self.v, late) if h), round(sum(late), 9)), x, order, start)

    def finish(self, i: int, start: dict[int, float]) -> float:
        """(12); a vessel without a channel entry goes to Virginia."""
        return start[i] + self.v[i].p + self.after_bal if i in start else self.v[i].b + self.after_va

    def evaluate(self, u) -> Result:
        return self.simulate(*self.decode_vector(u))

    def encode(self, x: list[int], pi: list[int]) -> list[float]:
        """A vector that (8) maps back to (x, pi)."""
        rank = {i: k for k, i in enumerate(pi)}
        return [0.75 if xi else 0.25 for xi in x] + [(rank[i] + 0.5) / self.n for i in range(self.n)]

    def baselines(self) -> dict[str, tuple[list[int], list[int]]]:
        """Reference plans of section 6. Greedy choices take a vessel only while its frame and the total still have room."""
        arrival = sorted(range(self.n), key=lambda i: (self.v[i].a, i))
        urgent = sorted(range(self.n), key=lambda i: (-self.g[i], i))

        def divert(order: list[int]) -> list[int]:
            x = [0] * self.n
            for i in order:
                x[i] = 1
                if self.violation(x):
                    x[i] = 0
            return x

        return {"all_wait": ([0] * self.n, arrival), "fcfs_divert": (divert(arrival), arrival), "priority_g": (divert(urgent), urgent)}
