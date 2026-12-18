"""Genetic algorithm on the box [0, 1]^dim, adapted from the course script ga.py.

Kept: tournament selection, one-point crossover, uniform reset mutation. Changed: the cost is any comparable key (here the two-level
key of the model), every run has its own seed, start solutions can be given, and the best individuals survive unchanged (elite).
"""

from typing import Any, Callable

import numpy as np


def select_parents(population: list[np.ndarray], costs: list[Any], size: int, rng: np.random.Generator) -> list[np.ndarray]:
    return [population[min(rng.choice(len(population), size, replace=False), key=lambda i: costs[i])] for _ in population]


def crossover(a: np.ndarray, b: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    cut = rng.integers(1, len(a))
    return np.concatenate((a[:cut], b[cut:])), np.concatenate((b[:cut], a[cut:]))


def mutate(ind: np.ndarray, rate: float, rng: np.random.Generator) -> np.ndarray:
    return np.where(rng.random(len(ind)) < rate, rng.random(len(ind)), ind)


def run_ga(cost: Callable[[np.ndarray], Any], dim: int, seed: int, population_size: int = 50, num_generations: int = 1000, mutation_rate: float = 0.1,
           tournament_size: int = 3, elite: int = 1, start: list[list[float]] = ()) -> dict:
    """Minimise cost. Returns the best vector, its cost and the cost list of every generation (0 = start population)."""
    rng = np.random.default_rng(seed)
    population = [np.asarray(s, dtype=float) for s in start][:population_size]
    population += [rng.random(dim) for _ in range(population_size - len(population))]
    history = []
    for generation in range(num_generations + 1):
        costs = [cost(ind) for ind in population]
        history.append(costs)
        rank = sorted(range(population_size), key=lambda i: costs[i])
        if generation == 0 or costs[rank[0]] < best_cost:
            best, best_cost, best_generation = population[rank[0]].copy(), costs[rank[0]], generation
        if generation == num_generations:
            break
        parents = select_parents(population, costs, tournament_size, rng)
        children = [mutate(c, mutation_rate, rng) for i in range(0, population_size, 2)
                    for c in crossover(parents[i], parents[(i + 1) % population_size], rng)]
        population = [population[i] for i in rank[:elite]] + children[: population_size - elite]
    return {"best": best, "cost": best_cost, "best_generation": best_generation, "history": history}
