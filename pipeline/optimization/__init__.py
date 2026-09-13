"""
NSGA-II Multi-Objective Optimization Package for NL2PCB (Phase 6).
Exposes NSGA2Optimizer, fitness evaluation, genetic operators, and PCB formatting.
"""

from pipeline.optimization.objectives import (
    FitnessVector,
    evaluate_population_objectives,
)
from pipeline.optimization.operators import (
    initialize_population,
    crossover_layouts,
    mutate_layout,
    repair_clearances,
    identify_functional_clusters,
)
from pipeline.optimization.nsga2 import (
    NSGA2Optimizer,
    Individual,
    fast_non_dominated_sort,
    assign_crowding_distance,
    layout_to_pcb_format,
)

__all__ = [
    "NSGA2Optimizer",
    "FitnessVector",
    "evaluate_population_objectives",
    "initialize_population",
    "crossover_layouts",
    "mutate_layout",
    "repair_clearances",
    "identify_functional_clusters",
    "Individual",
    "fast_non_dominated_sort",
    "assign_crowding_distance",
    "layout_to_pcb_format",
]
