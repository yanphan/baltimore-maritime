"""Baltimore wait vs. Virginia divert simulation with pluggable optimization policies."""

from dataclasses import dataclass
from typing import Callable


@dataclass
class VesselOrder:
    mmsi: str
    arrival_hour: float
    deadline_hour: float
    shipments: int
    draft_m: float | None = None


def _is_suitable_for_virginia(v: VesselOrder, max_draft_m: float) -> bool:
    if v.draft_m is None:
        return True
    return v.draft_m <= max_draft_m


def _evaluate_decisions(vessels: list[VesselOrder], diverted_set: set[str], sim_cfg: dict) -> dict:
    wait_h = sim_cfg["baltimore_wait_hours_base"]
    divert_h = sim_cfg["virginia_divert_extra_hours"] + sim_cfg["inland_drayage_hours"]

    rows = []
    delayed_shipments = 0
    total_overdue_hours = 0.0

    for v in vessels:
        diverted = v.mmsi in diverted_set
        decision = "divert_virginia" if diverted else "wait_baltimore"
        completion_hour = v.arrival_hour + (divert_h if diverted else wait_h)
        overdue = max(0.0, completion_hour - v.deadline_hour)
        if overdue > 0:
            delayed_shipments += v.shipments
            total_overdue_hours += overdue
        rows.append(
            {
                "mmsi": v.mmsi,
                "decision": decision,
                "arrival_hour": round(v.arrival_hour, 2),
                "deadline_hour": round(v.deadline_hour, 2),
                "completion_hour": round(completion_hour, 2),
                "overdue_hours": round(overdue, 2),
                "shipments": v.shipments,
                "draft_m": v.draft_m,
            }
        )

    return {
        "diverted_count": len(diverted_set),
        "delayed_shipments": delayed_shipments,
        "total_overdue_hours": round(total_overdue_hours, 2),
        "decisions": rows,
        "assumptions": sim_cfg,
    }


def policy_all_wait(vessels: list[VesselOrder], sim_cfg: dict) -> set[str]:
    return set()


def policy_fcfs_divert(vessels: list[VesselOrder], sim_cfg: dict) -> set[str]:
    cap = int(sim_cfg["virginia_capacity_vessels"])
    max_draft = float(sim_cfg["max_divert_draft_m"])
    chosen = set()
    for v in sorted(vessels, key=lambda x: x.arrival_hour):
        if len(chosen) >= cap:
            break
        if _is_suitable_for_virginia(v, max_draft):
            chosen.add(v.mmsi)
    return chosen


def policy_priority_overdue(vessels: list[VesselOrder], sim_cfg: dict) -> set[str]:
    cap = int(sim_cfg["virginia_capacity_vessels"])
    max_draft = float(sim_cfg["max_divert_draft_m"])
    wait_h = sim_cfg["baltimore_wait_hours_base"]

    def urgency_score(v: VesselOrder) -> tuple[float, int]:
        # Prioritize vessels that would be overdue if waiting at Baltimore, weighted by shipments
        projected_overdue = max(0.0, (v.arrival_hour + wait_h) - v.deadline_hour)
        return (projected_overdue * v.shipments, v.shipments)

    chosen = set()
    for v in sorted(vessels, key=urgency_score, reverse=True):
        if len(chosen) >= cap:
            break
        if _is_suitable_for_virginia(v, max_draft):
            chosen.add(v.mmsi)
    return chosen


POLICY_REGISTRY: dict[str, Callable[[list[VesselOrder], dict], set[str]]] = {
    "all_wait": policy_all_wait,
    "fcfs_divert": policy_fcfs_divert,
    "priority_overdue": policy_priority_overdue,
}


def run_diversion_comparison(vessels: list[VesselOrder], sim_cfg: dict) -> dict:
    results = {}
    for name, fn in POLICY_REGISTRY.items():
        diverted = fn(vessels, sim_cfg)
        results[name] = _evaluate_decisions(vessels, diverted, sim_cfg)
    return results
