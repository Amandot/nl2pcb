# NL2PCB System Architecture & Data Flow Pipeline

## 1. Executive Summary

**NL2PCB** is an end-to-end, AI-driven electronic design automation (EDA) system that translates high-level natural language circuit specifications into manufacturable, electromagnetic-compatibility (EMC) optimized Printed Circuit Boards (PCBs). 

By coupling Graph Neural Networks (GNNs) for physical floorplanning guidance, a deep convolutional neural network (CNN) surrogate model for real-time electromagnetic radiation evaluation, and an NSGA-II multi-objective genetic optimization engine, NL2PCB reduces layout turnaround time from **hours to seconds** while systematically minimizing radiated EMI, trace wirelength, and board footprint.

---

## 2. End-to-End System Architecture

The overall system architecture and data flow across stages are illustrated below:

```mermaid
flowchart TD
    subgraph UI ["Frontend User Interface (Next.js 16 / React 19)"]
        UI_Prompt["Prompt Input / AI Copilot"]
        UI_Tabs["Workspace Tabs (Spec, Schematic, 3D PCB, Optimization)"]
        UI_Card["Before/After Comparison Card"]
    end

    subgraph API ["Orchestration Layer (FastAPI)"]
        NLU_Worker["NLU Parser"]
        Synth_Worker["Schematic Synthesis Engine"]
        Opt_Worker["Optimization Service & Worker"]
        WS_Server["WebSocket Streamer (/api/jobs/{id}/stream)"]
    end

    subgraph Core ["EDA & AI Compute Core (PyTorch / PyG)"]
        GNN["GNN Placement Proposer (GraphSAGE)"]
        Rasterizer["4-Channel 256x256 Layout Rasterizer"]
        CNN["CNN EMI Surrogate (LayoutResNet)"]
        OpenEMS["OpenEMS 3D FDTD EM Solver (Ground Truth)"]
        NSGA2["NSGA-II Multi-Objective Optimizer"]
    end

    subgraph Artifacts ["Generated Outputs"]
        KicadSch[".kicad_sch Schematic"]
        KicadPcb[".kicad_pcb Layout"]
        ProjJSON[".json Project State"]
        RenderPNG[".png Composite Preview"]
    end

    UI_Prompt -->|User Prompt| NLU_Worker
    NLU_Worker -->|CircuitSpec| Synth_Worker
    Synth_Worker -->|SchematicGraph| UI_Tabs
    Synth_Worker -->|Netlist & Components| Opt_Worker
    Opt_Worker --> GNN
    GNN -->|Initial Proposal| NSGA2
    NSGA2 -->|Candidate Layouts| Rasterizer
    Rasterizer -->|Tensors (4, 256, 256)| CNN
    CNN -->|EMI Scores| NSGA2
    NSGA2 -->|Generation Progress| WS_Server
    WS_Server -->|Real-time Convergence| UI_Tabs
    NSGA2 -->|Pareto Optimal Layout| Artifacts
    OpenEMS -.->|Periodic Drift Check| CNN
    Artifacts --> UI_Card
```

---

## 3. Detailed Data Flow per Stage

### Stage 1: Natural Language Understanding (NLU)
- **Input:** Unstructured prompt text (e.g., `"Design a 12V to 5V 2.5A synchronous buck converter switching at 500kHz"`).
- **Processing:** Regular expression pattern matching, electrical entity extraction, and parametric validation in `backend/nlp_parser.py`.
  - Validates physical rules (e.g., $V_{out} < V_{in}$ for Buck converters; $V_{out} > V_{in}$ for Boost converters).
  - Detects under-confident or missing specifications and triggers interactive clarification dialogs.
- **Output:** Structured `CircuitSpec` object containing:
  - `topology`: Circuit family (`buck`, `boost`, `ldo`, `opamp_filter`, `mcu_board`).
  - `vin`, `vout`, `current`, `frequency`: Electrical ratings.
  - `constraints`: Physics rules (e.g., minimize high $di/dt$ switching loop area).

---

### Stage 2: Schematic Synthesis & Netlist Generation
- **Input:** Validated `CircuitSpec`.
- **Processing:** `backend/export_service.py` queries `pipeline/topologies/` to sample and size passive component values ($L, C, R$) based on switching frequency, ripple factor, and load requirements:
  - Selects industry-standard footprints (e.g., `0603`, `0805`, `1206`, `SOT-23-6`, `QFN-32`).
  - Resolves net connectivity and generates schematic coordinates for 2D diagram visualization.
- **Output:**
  - `SchematicGraph`: Nodes and edges for UI schematic canvas visualization.
  - Native KiCad 7/8/9 `.kicad_sch` S-expression schematic file.

---

### Stage 3: Graph Representation & Initial Placement Proposal (GNN)
- **Input:** Synthesized netlist and component metadata.
- **Processing:** `pipeline/gnn/graph_builder.py` constructs a PyTorch Geometric (PyG) heterogeneous bidirectional graph:
  - **Node Features ($D_v = 27$):** One-hot component type, footprint width/height/area, pin counts, pin power/signal roles, and candidate coordinates.
  - **Edge Features ($D_e = 12$):** Multi-hot net type (power, ground, high $di/dt$ switch node, sensitive analog), shared net count, estimated current $I_{est}$, and frequency $f_{sw}$.
- **GNN Model (`pipeline/gnn/models.py`):**
  - Multi-layer `CircuitGraphSAGE` with residual connections and layer normalization.
  - `PlacementProposerHead`: Predicts continuous candidate relative coordinates $(\hat{x}_i, \hat{y}_i, \hat{\theta}_i)$.
  - `PlacementQualityScorerHead`: Evaluates overall floorplan quality (sub-millisecond throughput: **>1,200 layouts/sec on CPU**).
- **Output:** Physics-informed initial layout candidate seeding the genetic optimizer.

---

### Stage 4: Multi-Channel Layout Tensor Rasterization
- **Input:** Candidate component placement $(x, y, \theta)$ on board dimensions $(W \times H\text{ mm})$.
- **Processing:** `pipeline/rendering/rasterizer.py` renders geometry into standardized 256×256 floating-point pixel matrices across 4 dedicated physical channels:
  - **Channel 0 (`F.Cu`):** Top copper layer (SMD pads, high-current routing, copper fills).
  - **Channel 1 (`B.Cu`):** Bottom copper layer (ground reference return plane, signals).
  - **Channel 2 (`F.SilkS`):** Silkscreen component package boundaries and pin 1 indicators.
  - **Channel 3 (`Edge.Cuts`):** Board outline boundary lines.
- **Output:** Normalized tensor tensor $\mathbf{X} \in \mathbb{R}^{4 \times 256 \times 256}$ and 32-bit RGBA `.png` preview image.

---

### Stage 5: CNN Surrogate EMI & Crosstalk Scoring
- **Input:** Multi-channel layout tensor $\mathbf{X}$.
- **Processing:** Compact ResNet architecture (`LayoutResNet` in `pipeline/cnn/models.py`):
  - 4 residual downsampling stages with bottleneck blocks (1.33M parameters).
  - Primary regression head predicts composite `emi_score` $\in [0, 100]$ (where 0 = compliant low noise, 100 = severe EMI penalty).
  - Auxiliary heads predict radiated electric field $E_{rad}$ ($dB\mu V/m$ at 3m CISPR distance) and mutual crosstalk coefficient $S_{21}$ ($dB$).
  - Monte Carlo Dropout evaluates epistemic prediction uncertainty ($\sigma_{MC}$) to flag out-of-distribution layouts.
- **Speed:** ~30ms per layout tensor on CPU / <2ms on GPU.

---

### Stage 6: Multi-Objective Genetic Optimization Loop (NSGA-II)
- **Input:** Initial population seeded with GNN placement + heuristic physics placements + exploratory mutations.
- **Processing:** `pipeline/optimization/nsga2.py` optimizes 4 simultaneous objectives:
  $$\min \mathbf{f}(\mathbf{x}) = \begin{bmatrix} f_1(\mathbf{x}): \text{CNN Radiated EMI Score} \\ f_2(\mathbf{x}): \text{Half-Perimeter Wire Length (HPWL in mm)} \\ f_3(\mathbf{x}): \text{Component Footprint Area Utilization (mm}^2\text{)} \\ f_4(\mathbf{x}): \text{Inverted GNN Quality Score } (100 - \text{GNN}) \end{bmatrix}$$
  - **Genetic Operators:**
    - Sub-circuit functional block crossover (swaps cohesive functional stages).
    - GNN attraction mutation & net-spring clearance clamping.
    - Spring-repulsion overlap repair enforcing hard DRC bounding box clearances.
  - **Non-Dominated Sorting & Crowding Distance:** Maintains diverse Pareto fronts $F_0, F_1, \dots$.
- **Output:**
  - Non-dominated Pareto trade-off solutions (`OptimizationPoint[]`).
  - Best overall layout formatted into standard KiCad `.kicad_pcb` board format.

---

### Stage 7: Orchestration, Real-Time Streaming & Multi-Format Export
- **Backend Service:** FastAPI server (`backend/main.py`) coordinates asynchronous stage workers:
  - WebSocket endpoint `WS /api/jobs/{id}/stream` broadcasts real-time convergence points and Pareto front updates directly to the frontend.
  - Export service (`backend/export_service.py`) serializes:
    - `.kicad_sch` (KiCad Schematic)
    - `.kicad_pcb` (KiCad PCB Board)
    - `.json` (Full Project State)
    - `.png` (High-Resolution Layout Visualizer)

---

## 4. Hardware Acceleration & GPU Passthrough (CUDA)

The pipeline runs efficiently on standard CPUs, but compute-intensive stages (GNN training, batched CNN surrogate inference, and large NSGA-II populations) can be accelerated using NVIDIA CUDA GPUs.

### CUDA Container Architecture
```
Host OS (Linux / Windows WSL2)
  └── NVIDIA GPU Driver
        └── NVIDIA Container Toolkit (nvidia-docker2 / CDI)
              ├── Container: nl2pcb-backend (CUDA 12.1 PyTorch runtime)
              └── Container: nl2pcb-worker  (GPU-accelerated optimization loop)
```

### Enabling GPU Passthrough with Docker Compose

1. **Prerequisites:**
   - Install NVIDIA Container Toolkit on host:
     ```bash
     # Ubuntu / Debian
     sudo apt-get update
     sudo apt-get install -y nvidia-container-toolkit
     sudo nvidia-ctk runtime configure --runtime=docker
     sudo systemctl restart docker
     ```
   - On Windows: Ensure Docker Desktop has "Use the WSL 2 based engine" and NVIDIA GPU passthrough enabled.

2. **Run with GPU Compose Override:**
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.override.gpu.yml up --build
   ```

3. **Verify GPU Utilization Inside Container:**
   ```bash
   docker exec -it nl2pcb-backend python -c "import torch; print('CUDA Available:', torch.cuda.is_available(), '| Device:', torch.cuda.get_device_name(0))"
   ```

---

## 5. Empirical Validation & Performance Summary

Based on Phase 9 end-to-end benchmark runs across all 5 reference topologies:

| Reference Topology | Naive EMI | Optimized EMI | EMI Reduction | Trace Length Reduction | Area Reduction | Pipeline Latency | Human Manual Time | Speedup Factor |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Buck Converter** | 96.81 | **90.95** | **-6.1%** | **-61.7%** | **-63.6%** | **17.07s** | 3.0 hours | **633x** |
| **Boost Converter** | 96.91 | **91.26** | **-5.8%** | **-59.8%** | **-65.0%** | **12.57s** | 3.0 hours | **859x** |
| **LDO Regulator** | 77.30 | **72.97** | **-5.6%** | **-55.0%** | **-67.4%** | **11.43s** | 2.0 hours | **630x** |
| **OpAmp Filter** | 78.82 | **74.22** | **-5.8%** | **-57.8%** | **-59.1%** | **11.40s** | 2.5 hours | **789x** |
| **MCU Dev Board** | 96.59 | **90.23** | **-6.6%** | **-63.6%** | **-62.4%** | **15.51s** | 5.0 hours | **1,160x** |
| **TOTAL / CUMULATIVE** | — | — | — | — | — | **67.98s** (~1.1 min) | **15.5 hours** | **821x** |

- **Surrogate Calibration Agreement:** Evaluated against fresh OpenEMS 3D FDTD electromagnetic simulations with **MAE = 1.22 points**, Pearson correlation **$r = 0.9857$**, and **zero drift detected**.
- **Design Time Acceleration:** Design turnaround time reduced from **15.5 human engineering hours down to 68 seconds** (>99.8% reduction in turnaround time).
