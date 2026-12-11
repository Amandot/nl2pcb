"""
NSGA-II Multi-Objective Optimization Engine for PCB Component Placement (Phase 6).
Implements:
  1. Fast Non-Dominated Sorting across 4 objectives: [CNN EMI, HPWL trace length, Board Area, GNN Score].
  2. Crowding Distance diversity preservation.
  3. GNN-guided population initialization, crossover, and mutation.
  4. Streamed convergence tracking and Pareto front generation matching frontend OptimizationPoint[].
"""

import time
import copy
from typing import Dict, List, Tuple, Any, Optional, Callable
import numpy as np

from pipeline.topologies.base import CircuitSpec
from pipeline.generators.kicad_exporter import export_to_kicad_pcb
from pipeline.gnn.inference import propose_placement
from pipeline.optimization.objectives import FitnessVector, evaluate_population_objectives
from pipeline.optimization.operators import (
    initialize_population,
    crossover_layouts,
    mutate_layout,
    repair_clearances
)


class Individual:
    """An individual candidate layout in the NSGA-II population."""
    def __init__(self, layout: Dict[str, Dict[str, float]], fitness: Optional[FitnessVector] = None):
        self.layout = layout
        self.fitness: FitnessVector = fitness  # Set during evaluation
        self.rank: int = 0
        self.crowding_distance: float = 0.0


def fast_non_dominated_sort(population: List[Individual]) -> List[List[Individual]]:
    """
    Standard NSGA-II non-dominated sorting algorithm (Deb et al., 2002).
    Partitions population into non-dominated Pareto fronts: F0, F1, F2, ...
    """
    fronts: List[List[Individual]] = [[]]
    domination_counts = [0] * len(population)
    dominated_sets: List[List[int]] = [[] for _ in range(len(population))]

    for p_idx, p in enumerate(population):
        for q_idx, q in enumerate(population):
            if p.fitness.dominates(q.fitness):
                dominated_sets[p_idx].append(q_idx)
            elif q.fitness.dominates(p.fitness):
                domination_counts[p_idx] += 1

        if domination_counts[p_idx] == 0:
            p.rank = 0
            fronts[0].append(p)

    current_rank = 0
    while len(fronts[current_rank]) > 0:
        next_front = []
        for p in fronts[current_rank]:
            p_idx = population.index(p)
            for q_idx in dominated_sets[p_idx]:
                domination_counts[q_idx] -= 1
                if domination_counts[q_idx] == 0:
                    q = population[q_idx]
                    q.rank = current_rank + 1
                    next_front.append(q)

        current_rank += 1
        fronts.append(next_front)

    # Remove trailing empty front if present
    if len(fronts[-1]) == 0:
        fronts.pop()

    return fronts


def assign_crowding_distance(front: List[Individual]):
    """
    Assigns crowding distance to individuals within a Pareto front
    to preserve diversity along the trade-off surface.
    """
    n = len(front)
    if n == 0:
        return
    if n <= 2:
        for ind in front:
            ind.crowding_distance = float("inf")
        return

    for ind in front:
        ind.crowding_distance = 0.0

    num_objectives = 4
    for m in range(num_objectives):
        # Sort front by objective m
        front.sort(key=lambda ind: ind.fitness.as_array()[m])

        front[0].crowding_distance = float("inf")
        front[-1].crowding_distance = float("inf")

        f_min = front[0].fitness.as_array()[m]
        f_max = front[-1].fitness.as_array()[m]
        f_range = f_max - f_min
        if f_range < 1e-6:
            continue

        for i in range(1, n - 1):
            if front[i].crowding_distance != float("inf"):
                dist = (front[i + 1].fitness.as_array()[m] - front[i - 1].fitness.as_array()[m]) / f_range
                front[i].crowding_distance += dist


def crowded_comparison(ind1: Individual, ind2: Individual) -> int:
    """
    Crowded comparison operator:
    Returns -1 if ind1 is preferred over ind2, 1 if ind2 preferred, 0 if equal.
    """
    if ind1.rank < ind2.rank:
        return -1
    elif ind1.rank > ind2.rank:
        return 1
    else:
        if ind1.crowding_distance > ind2.crowding_distance:
            return -1
        elif ind1.crowding_distance < ind2.crowding_distance:
            return 1
        return 0


def tournament_selection(population: List[Individual], rng: np.random.Generator) -> Individual:
    """Binary tournament selection using crowded comparison."""
    i1 = population[int(rng.integers(0, len(population)))]
    i2 = population[int(rng.integers(0, len(population)))]
    return i1 if crowded_comparison(i1, i2) <= 0 else i2


def layout_to_pcb_format(circuit_spec: CircuitSpec, layout: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Formats candidate layout to match TypeScript PCBLayout definition."""
    components = []
    for ref, pos in layout.items():
        comp_info = circuit_spec.components.get(ref, None)
        ctype = comp_info.footprint if comp_info else "SMD"
        components.append({
            "id": ref,
            "refDes": ref,
            "type": ref[0],
            "x": float(pos["x"]),
            "y": float(pos["y"]),
            "rotation": float(pos["rotation"]),
            "side": "top",
            "footprint": comp_info.footprint if comp_info else "SMD"
        })

    import math
    ratsnest = []
    for net_name, net in circuit_spec.nets.items():
        if len(net.pin_refs) < 2 or net_name in ("", "GND"):
            continue
        
        coords = []
        for ref, pnum in net.pin_refs:
            if ref in layout:
                pos = layout[ref]
                comp_info = circuit_spec.components.get(ref)
                if comp_info:
                    for pin in comp_info.pins:
                        if pin.num == pnum:
                            rot_rad = math.radians(pos["rotation"])
                            px = pos["x"] + (pin.dx_mm * math.cos(rot_rad) - pin.dy_mm * math.sin(rot_rad))
                            py = pos["y"] + (pin.dx_mm * math.sin(rot_rad) + pin.dy_mm * math.cos(rot_rad))
                            coords.append({"ref": ref, "x": float(px), "y": float(py)})
                            
        if len(coords) > 1:
            for i in range(len(coords) - 1):
                ratsnest.append({
                    "netName": net_name,
                    "fromRefDes": coords[i]["ref"],
                    "fromPadXY": [coords[i]["x"], coords[i]["y"]],
                    "toRefDes": coords[i+1]["ref"],
                    "toPadXY": [coords[i+1]["x"], coords[i+1]["y"]]
                })

    return {
        "width": float(circuit_spec.board_width_mm),
        "height": float(circuit_spec.board_height_mm),
        "components": components,
        "ratsnest": ratsnest
    }


class NSGA2Optimizer:
    """
    End-to-End NSGA-II Multi-Objective PCB Placement Optimizer.
    """
    def __init__(
        self,
        circuit_spec: CircuitSpec,
        pop_size: int = 32,
        generations: int = 15,
        crossover_rate: float = 0.8,
        mutation_rate: float = 0.35,
        seed: int = 42
    ):
        self.circuit_spec = circuit_spec
        self.pop_size = pop_size
        self.generations = generations
        self.crossover_rate = crossover_rate
        self.mutation_rate = mutation_rate
        self.seed = seed
        self.rng = np.random.default_rng(seed)

    def optimize(
        self,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> Dict[str, Any]:
        """
        Executes the optimization loop across generations.
        Invokes progress_callback on each generation with streamed data.
        """
        t_start = time.time()
        print(f"[*] Starting NSGA-II Optimization (pop={self.pop_size}, gen={self.generations})...")

        # 1. Warm-Start Population Initialization
        initial_layouts = initialize_population(
            circuit_spec=self.circuit_spec,
            pop_size=self.pop_size,
            seed=self.seed
        )
        gnn_guidance = initial_layouts[0]  # First individual is the pure GNN proposal

        # Evaluate initial population
        initial_fitnesses = evaluate_population_objectives(self.circuit_spec, initial_layouts)
        population: List[Individual] = [
            Individual(layout=l, fitness=f) for l, f in zip(initial_layouts, initial_fitnesses)
        ]

        # Initial Sort
        fronts = fast_non_dominated_sort(population)
        for front in fronts:
            assign_crowding_distance(front)

        convergence_history: List[Dict[str, Any]] = []

        # Baseline stats from unoptimized initial population average
        pop_count = max(1, len(population))
        base_best_fitness = sum(ind.fitness.composite_fitness for ind in population) / pop_count
        base_best_emi = sum(ind.fitness.emi_score for ind in population) / pop_count
        base_best_trace = sum(ind.fitness.trace_length_mm for ind in population) / pop_count
        base_best_area = sum(ind.fitness.board_area_mm2 for ind in population) / pop_count

        for gen in range(1, self.generations + 1):
            t_gen_start = time.time()

            # 2. Variation: Crossover & GNN-Informed Mutation
            offspring_layouts = []
            while len(offspring_layouts) < self.pop_size:
                p1 = tournament_selection(population, self.rng)
                p2 = tournament_selection(population, self.rng)

                if self.rng.random() < self.crossover_rate:
                    c1, c2 = crossover_layouts(p1.layout, p2.layout, self.circuit_spec, self.rng)
                else:
                    c1, c2 = copy.deepcopy(p1.layout), copy.deepcopy(p2.layout)

                c1 = mutate_layout(c1, self.circuit_spec, gnn_guidance=gnn_guidance, mutation_rate=self.mutation_rate, rng=self.rng)
                c2 = mutate_layout(c2, self.circuit_spec, gnn_guidance=gnn_guidance, mutation_rate=self.mutation_rate, rng=self.rng)

                offspring_layouts.append(c1)
                if len(offspring_layouts) < self.pop_size:
                    offspring_layouts.append(c2)

            offspring_layouts = offspring_layouts[:self.pop_size]

            # 3. Evaluate Offspring in Batches
            offspring_fitnesses = evaluate_population_objectives(self.circuit_spec, offspring_layouts)
            offspring: List[Individual] = [
                Individual(layout=l, fitness=f) for l, f in zip(offspring_layouts, offspring_fitnesses)
            ]

            # 4. Combine Parent and Offspring (2N)
            combined_population = population + offspring
            fronts = fast_non_dominated_sort(combined_population)

            # 5. Selection for Next Generation (N)
            next_population: List[Individual] = []
            for front in fronts:
                assign_crowding_distance(front)
                if len(next_population) + len(front) <= self.pop_size:
                    next_population.extend(front)
                else:
                    # Sort front by crowding distance descending
                    front.sort(key=lambda ind: ind.crowding_distance, reverse=True)
                    needed = self.pop_size - len(next_population)
                    next_population.extend(front[:needed])
                    break

            population = next_population

            # 6. Generation Tracking
            best_ind = max(population, key=lambda ind: ind.fitness.composite_fitness)
            current_best_fitness = round(float(best_ind.fitness.composite_fitness), 2)
            convergence_history.append({
                "generation": gen,
                "fitness": current_best_fitness
            })

            # Extract Pareto Front (Rank 0 individuals)
            pareto_front_inds = [ind for ind in population if ind.rank == 0]
            pareto_front_points = [
                {
                    "id": f"gen{gen}_opt{idx}",
                    "emiScore": round(float(ind.fitness.emi_score), 2),
                    "boardArea": round(float(ind.fitness.board_area_mm2), 2),
                    "traceLength": round(float(ind.fitness.trace_length_mm), 2),
                    "fitness": round(float(ind.fitness.composite_fitness), 2),
                    "layout": layout_to_pcb_format(self.circuit_spec, ind.layout)
                }
                for idx, ind in enumerate(pareto_front_inds)
            ]

            gen_time = time.time() - t_gen_start
            print(f"  Gen {gen:02d}/{self.generations:02d} | Best Fitness: {current_best_fitness:.2f} | EMI: {best_ind.fitness.emi_score:.2f} | HPWL: {best_ind.fitness.trace_length_mm:.1f}mm | Front Size: {len(pareto_front_points)} ({gen_time:.2f}s)")

            # Stream Progress Update
            if progress_callback:
                progress_callback({
                    "type": "progress",
                    "generation": gen,
                    "maxGenerations": self.generations,
                    "bestFitness": current_best_fitness,
                    "convergence": convergence_history,
                    "paretoFront": pareto_front_points,
                    "currentBestLayout": layout_to_pcb_format(self.circuit_spec, best_ind.layout)
                })

        # 7. Final Results & Metrics
        total_time = time.time() - t_start
        best_overall = max(population, key=lambda ind: ind.fitness.composite_fitness)
        final_pareto_inds = [ind for ind in population if ind.rank == 0]

        # Post-optimization Confidence Triage (outside the NSGA-II loop)
        from pipeline.cnn.inference import DEFAULT_CNN_CHECKPOINT, predict_emi_mc_batch
        from pipeline.rendering.rasterizer import LayoutRasterizer
        from pipeline.topologies.base import Component as TopoComponent
        import json as _json
        from pathlib import Path as _Path

        calib_path = _Path(__file__).resolve().parent.parent.parent / "checkpoints" / "triage_calibration.json"
        tau = None
        if calib_path.exists():
            try:
                with open(calib_path, "r", encoding="utf-8") as cf:
                    calib_data = _json.load(cf)
                if calib_data.get("status") == "ok" and calib_data.get("tau") is not None:
                    tau = float(calib_data["tau"])
            except Exception as exc:
                print(f"[!] WARNING: Failed to read triage calibration {calib_path}: {exc}")

        cnn_available = DEFAULT_CNN_CHECKPOINT.exists()
        triage_results: List[Dict[str, Any]] = []
        if cnn_available:
            rast = LayoutRasterizer(image_size=256)
            imgs = []
            for ind in final_pareto_inds:
                t_spec = copy.deepcopy(self.circuit_spec)
                for ref, pos in ind.layout.items():
                    if ref in t_spec.components:
                        t_spec.components[ref].x = pos["x"]
                        t_spec.components[ref].y = pos["y"]
                        t_spec.components[ref].rotation = pos["rotation"]
                img_np, _ = rast.render(t_spec, return_image=False)
                imgs.append(img_np)
            mc_preds = predict_emi_mc_batch(np.stack(imgs, axis=0), num_mc_samples=20)
            for mean_emi, std_emi in mc_preds:
                status = "cnn_confident" if (tau is not None and std_emi <= tau) else "uncertain_unverified"
                triage_results.append({
                    "emi_cnn": mean_emi,
                    "emi_std": std_emi,
                    "triage_status": status,
                    "emi_openems": None,
                    "emi_source": "cnn_surrogate",
                })
        else:
            print("[!] WARNING: CNN checkpoint missing — triage marking all Pareto candidates as uncertain_unverified (emi_source=analytical_fallback).")
            for _ in final_pareto_inds:
                triage_results.append({
                    "emi_cnn": None,
                    "emi_std": None,
                    "triage_status": "uncertain_unverified",
                    "emi_openems": None,
                    "emi_source": "analytical_fallback",
                })

        final_pareto_points = [
            {
                "id": f"final_opt{idx}",
                "emiScore": round(float(ind.fitness.emi_score), 2),
                "boardArea": round(float(ind.fitness.board_area_mm2), 2),
                "traceLength": round(float(ind.fitness.trace_length_mm), 2),
                "fitness": round(float(ind.fitness.composite_fitness), 2),
                "layout": layout_to_pcb_format(self.circuit_spec, ind.layout),
                **triage_results[idx],
            }
            for idx, ind in enumerate(final_pareto_inds)
        ]

        # Calculate percentage reductions compared to baseline
        final_emi = best_overall.fitness.emi_score
        final_trace = best_overall.fitness.trace_length_mm
        final_area = best_overall.fitness.board_area_mm2
        emi_reduction = max(0.0, round(((base_best_emi - final_emi) / max(base_best_emi, 1.0)) * 100.0, 1))
        trace_reduction = max(0.0, round(((base_best_trace - final_trace) / max(base_best_trace, 1.0)) * 100.0, 1))
        area_reduction = max(0.0, round(((base_best_area - final_area) / max(base_best_area, 1.0)) * 100.0, 1))

        # Generate KiCad raw PCB text
        temp_spec = copy.deepcopy(self.circuit_spec)
        for ref, pos in best_overall.layout.items():
            if ref in temp_spec.components:
                temp_spec.components[ref].x = pos["x"]
                temp_spec.components[ref].y = pos["y"]
                temp_spec.components[ref].rotation = pos["rotation"]

        raw_kicad = export_to_kicad_pcb(temp_spec)
        best_layout_dict = layout_to_pcb_format(self.circuit_spec, best_overall.layout)
        best_layout_dict["rawKicadPcb"] = raw_kicad

        before_after_data = {
            "beforeEmi": round(float(base_best_emi), 2),
            "afterEmi": round(float(final_emi), 2),
            "emiReductionPercent": emi_reduction,
            "beforeTraceLength": round(float(base_best_trace), 2),
            "afterTraceLength": round(float(final_trace), 2),
            "traceLengthReductionPercent": trace_reduction,
            "beforeArea": round(float(base_best_area), 2),
            "afterArea": round(float(final_area), 2),
            "areaReductionPercent": area_reduction,
            "layoutLatency": round(total_time, 2),
            "totalLatency": round(total_time, 2)
        }

        optimization_result = {
            "layout": best_layout_dict,
            "paretoFront": final_pareto_points,
            "convergence": convergence_history,
            "metrics": {
                "bestFitness": round(float(best_overall.fitness.composite_fitness), 2),
                "emiReductionPercent": emi_reduction,
                "traceLengthReductionPercent": trace_reduction,
                "placementTime": round(total_time, 2),
                "areaReductionPercent": area_reduction,
                "beforeAfter": before_after_data
            }
        }

        print(f"[+] Optimization completed in {total_time:.2f}s!")
        print(f"[+] Final Best Fitness: {best_overall.fitness.composite_fitness:.2f}")
        print(f"[+] EMI Reduction: {emi_reduction}% | Trace Length Reduction: {trace_reduction}%")

        if progress_callback:
            progress_callback({
                "type": "complete",
                "result": optimization_result
            })

        return optimization_result
