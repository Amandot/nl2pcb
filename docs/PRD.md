# Product Requirements Document (PRD): NL2PCB

## 1. Overview & Vision
**NL2PCB** (Natural Language to Printed Circuit Board) is an AI-driven electronics design platform that converts natural-language circuit specifications into manufacturable, EMC-optimized PCB layouts. It combines an interactive Next.js engineering workspace, a FastAPI orchestration backend, a Gemini-powered NLU parser, and a multi-objective ML pipeline (GNN placement, CNN EMI surrogate, and NSGA-II genetic optimization) with native KiCad and 3D exports.

---

## 2. Target Users & Core Value Proposition
- **Hardware & Embedded Engineers**: Rapidly explore power and mixed-signal PCB topologies without hours of manual initial floorplanning.
- **PCB Layout & EMC Engineers**: Evaluate radiated EMI, trace wirelength (HPWL), and board-area trade-offs on a Pareto frontier before committing to routing.
- **Value Proposition**: Reduces initial schematic-to-optimized-placement iteration from hours to seconds while surfacing CISPR-32-oriented EMI metrics and manufacturable KiCad outputs.

---

## 3. Supported Circuit Topologies
1. **Synchronous Buck Converter (`buck`)** — Step-down DC-DC switching regulator with high-$di/dt$ switching loop (`CIN → IC → L1 → COUT`) and bootstrap network.
2. **Step-Up Boost Converter (`boost`)** — Step-up switching regulator with inductor storage and catch-diode/rectifier loop.
3. **Low-Dropout Linear Regulator (`ldo`)** — Low-noise linear rail with input/output stability capacitors and thermal dissipation considerations.
4. **Op-Amp Active Filter (`opamp_filter`)** — 2nd-order Sallen-Key active filter / buffer with sensitive high-impedance analog nodes.
5. **MCU Dev Board (`mcu_board`)** — Minimalist microcontroller system (RP2040/STM32 class) with crystal oscillator loop, decoupling networks, and USB differential traces.

---

## 4. Functional Requirements

### 4.1 Stage 01 — Natural Language Specification (`Spec View` & AI Assistant)
- **Conversational AI Assistant**: Users describe desired circuits in plain English (e.g., *"5V-to-3.3V Precision Voltage Divider + Buffer Filter"*). The assistant invokes `parseCircuitRequirements` (`/api/nlp/parse`), asks clarifying questions if critical parameters (`topology`, `vin`, `vout`) are ambiguous, and automatically syncs parsed `CircuitSpec` data into the active project and triggers Stage 02 + Stage 03.
- **Interactive Spec View**:
  - Natural-language description bar with **Parse Spec** action and **Quick Presets** (`12V→3.3V Buck`, `3.7V→5V Boost`, `3.3V LDO`).
  - Editable **Electrical Parameters** (`Topology`, `Vin`, `Vout`, `Iout`, `fsw`, `Target Board Standard`).
  - Toggleable **EMC & Physical Constraints** and **Component Package Preferences**.
  - Live **Circuit Calculations** (Output Power in Watts, estimated efficiency, target loop area, IPC-2221 board class, and topology-specific architecture notes) plus a **Synthesize Schematic Netlist →** CTA.

### 4.2 Stage 02 — Schematic Synthesis (`Schematic View`)
- Generates parameterized component netlists (`Node[]`, `Edge[]`) and KiCad S-expression schematics (`.kicad_sch`) via `/api/jobs/schematic`.
- Displays component declarations (`RefDes`, `Value`, `Footprint`, schematic coordinates), topological netlist connections, and raw `.kicad_sch` inspection.

### 4.3 Stage 03 — Layout Optimization & 3D/2D PCB Visualization (`3D PCB` & `Optimization`)
- **ML & Optimization Pipeline (`/api/jobs/layout`)**:
  - **GNN Placement (`pipeline/gnn/`)**: GraphSAGE/PyG placement proposal and placement quality scoring.
  - **CNN EMI Surrogate (`pipeline/cnn/`)**: 4-channel `256×256` layout rasterization (`F.Cu`, `B.Cu`, `F.SilkS`, `Edge.Cuts`) evaluated by `LayoutResNet` (with a physics-informed analytical EMI fallback when trained checkpoints are absent).
  - **NSGA-II Multi-Objective Search (`pipeline/optimization/`)**: Optimizes EMI score, HPWL trace length, board area, and GNN placement quality subject to DRC clearance/boundary penalties.
  - Real-time progress, logs, convergence points, and Pareto front streamed over WebSocket (`/api/jobs/{job_id}/stream`) with HTTP polling fallback.
- **3D / 2D PCB Viewer (`PCBViewer3D.tsx`)**:
  - Interactive Three.js / React Three Fiber canvas with **Top (2D View)** / **3D Perspective** toggle.
  - Layer/overlay toggles: **F.Cu Traces**, **Net Connections** (ratsnest), **Silkscreen**, and **EMI Near-Field Simulation** heatmap.
  - Optional GLB rendering via `GET /api/projects/{id}/board.glb` (when `kicad-cli` is available) with automatic 3D primitive fallback.
  - Background FreeRouting integration (`POST /api/projects/{id}/route`, `GET /api/projects/{id}/route/status`).
  - Right-hand inspector showing **Board & Layout Info** (dimensions, area, stackup, DRC error count), **Selected Component** details, and clickable **Placed Components** list.
- **Optimization Dashboard**:
  - KPI summary cards: EMI Radiation Reduction, HPWL Net Trace Length reduction, CISPR 32 Class B compliance status, and Optimizer Solve Time.
  - Interactive **Pareto Optimal Frontier** scatter chart (`EMI` vs `Board Area`) and **Convergence History** line chart (`Fitness` vs `Generation`).
  - **Before vs After Layout Comparison** card and **Evaluated Placement Candidates** table allowing users to select any Pareto solution and apply it to the 3D PCB view.

### 4.4 Project Management, Reference Examples & Export
- **Project CRUD**: Create, switch, update, and delete projects (`/api/projects`), persisted in Zustand (`localStorage`) and backend storage.
- **Reference Examples**: 5 pre-validated reference circuits (`/api/examples`, `/api/examples/{id}/load`) for instant inspection.
- **Exports (`/api/export/{format}`)**: Download `.kicad_sch`, `.kicad_pcb`, `.json` (`ProjectState`), and `.png` composite layout preview.
- **System Logs Drawer**: Collapsible bottom drawer displaying timestamped pipeline and backend execution logs.

---

## 5. Technical Architecture
| Layer | Technology Stack |
|---|---|
| **Frontend** | Next.js 16 (App Router, Turbopack), React 19, TypeScript, Tailwind CSS v4, Zustand, `@assistant-ui/react`, Vercel `ai` SDK (`@ai-sdk/google`), Three.js (`@react-three/fiber`, `@react-three/drei`), Recharts, `@xyflow/react` |
| **Backend API** | Python 3.11, FastAPI, Uvicorn, Pydantic v2, WebSockets, `google-genai`, `sexpdata`, Pillow |
| **ML & Simulation** | PyTorch, PyTorch Geometric (`torch-geometric`), OpenCV (`opencv-python-headless`), NumPy, SciPy, custom NSGA-II optimizer, OpenEMS FDTD solver |
| **Data & Models** | DVC (`dvc.yaml`, `dvc.lock`, `checkpoints.dvc`) for reproducible dataset generation and model checkpoints |

> **Note on `tscircuit`**: `tscircuit` is **not** used in `package.json` or anywhere in the codebase. 3D PCB visualization is implemented directly with `@react-three/fiber` / `@react-three/drei` / `three`, and schematic/PCB synthesis & KiCad S-expression exports are handled by the Python backend (`backend/export_service.py` and `pipeline/`).

---

## 6. Non-Functional Requirements
- **Responsiveness**: Asynchronous stage execution with live WebSocket updates and HTTP polling fallback so the UI never blocks during optimization.
- **Graceful Degradation**:
  - Gemini NLU falls back to regex parsing (`backend/nlp_parser.py`) if `GEMINI_API_KEY` is unavailable or rate-limited.
  - 3D viewer falls back to interactive Three.js meshes when `kicad-cli` GLB export is unavailable.
  - Optimization falls back to physics-informed EMI estimation if trained CNN checkpoints are not pulled locally.
- **Error Visibility**: Pipeline errors surface as actionable retry cards in the AI Assistant sidepanel (`PipelineErrorCard`) and in the bottom Logs drawer.
