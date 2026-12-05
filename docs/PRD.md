# Product Requirements Document (PRD): NL2PCB

## 1. Overview & Vision
**NL2PCB** (Natural Language to Printed Circuit Board) is an AI-driven electronics design platform that converts natural-language circuit specifications into manufacturable, EMC-optimized PCB layouts. It combines an interactive Next.js 16 engineering workspace, a FastAPI orchestration backend, a Gemini-powered NLU parser, and a multi-objective ML pipeline (GNN placement, CNN EMI surrogate, and NSGA-II genetic optimization) with native KiCad and 3D exports.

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
- **Conversational AI Assistant (`CopilotSidepanel.tsx`)**:
  - Users describe desired circuits in plain English (e.g., *"5V to 3.3V 0.8A ultra-low-noise LDO linear regulator"*).
  - The assistant invokes `parseCircuitRequirements` (`/api/nlp/parse`), asks a single clarifying question if critical parameters (`topology`, `vin`, `vout`) are missing, and automatically syncs parsed `CircuitSpec` data into `useAppStore` (`PipelineToolSync`) to trigger Stage 02 + Stage 03 end-to-end.
- **Interactive Spec View (`Workspace.tsx`)**:
  - Natural-language description bar with **Parse Spec** action and **Quick Presets** (`12V→3.3V Buck`, `3.7V→5V Boost`, `3.3V LDO`).
  - Editable **Electrical Parameters** (`Topology`, `Vin`, `Vout`, `Iout`, `fsw`, `Target Board Standard`).
  - Toggleable **EMC & Physical Constraints** and **Component Package Preferences**.
  - Live **Circuit Calculations** (Output Power in Watts, estimated efficiency, target loop area, IPC-2221 board class, and topology-specific architecture notes) plus a **Synthesize Schematic Netlist →** CTA.

### 4.2 Stage 02 — Schematic Synthesis (`SchematicFlowView.tsx`)
- Generates parameterized component netlists (`Node[]`, `Edge[]`) and KiCad S-expression schematics (`.kicad_sch`) via `/api/jobs/schematic`.
- **Interactive React Flow Graph (`@xyflow/react`)**:
  - Custom component node cards for **ICs** (with footprint pill), **Connectors/Terminals**, **Passives** (`C`, `R`, `L` color-coded badges, values, tolerances), and **GND (Reference)** node.
  - Signal-flow left-to-right auto-layout with color-coded animated power nets (`VIN`, `VOUT`, `SW`), dashed feedback/sense nets, and clean `GND` connections routed directly to `GND (Reference)`.
  - Draggable nodes, zoom/fit controls, live `MiniMap`, right-hand **Component Inspector** sidebar (showing footprint, tolerance, mounting, and connected nets), and **Netlist Table** / `.kicad_sch` view switcher.

### 4.3 Stage 03 — Layout Optimization & 3D/2D PCB Visualization
- **ML & Optimization Pipeline (`/api/jobs/layout`)**:
  - **GNN Placement (`pipeline/gnn/`)**: GraphSAGE/PyG placement proposal and placement quality scoring.
  - **CNN EMI Surrogate (`pipeline/cnn/`)**: 4-channel `256×256` layout rasterization (`F.Cu`, `B.Cu`, `F.SilkS`, `Edge.Cuts`) evaluated by `LayoutResNet`, with a physics-informed analytical EMI fallback in `pipeline/optimization/objectives.py` when `checkpoints/cnn_surrogate.pt` is absent.
  - **NSGA-II Multi-Objective Search (`pipeline/optimization/`)**: Optimizes EMI score, HPWL trace length, board area, and GNN placement quality subject to DRC clearance/boundary penalties.
  - Real-time progress, logs, convergence points, and Pareto front streamed over WebSocket (`/api/jobs/{job_id}/stream`) with HTTP polling fallback.
- **Realistic 3D / 2D PCB Viewer (`PCBViewer3D.tsx`)**:
  - Interactive Three.js / React Three Fiber canvas with **Top (2D View)** / **3D Perspective** toggle.
  - Realistic 3D component packages: ICs with metallic lead pins and pin-1 dot, shielded inductors with copper core, ceramic capacitors and SMD resistors with silver end caps, green terminal blocks with brass screw sockets, and gold solder pads.
  - FR4 matte emerald solder mask with gold ENIG beveled perimeter, 4 corner mounting holes with annular rings, upright `refDes` silkscreen labels, raised `F.Cu` copper traces, ratsnest airwires, and a 3D spherical **EMI Near-Field Simulation** dome.
  - Optional GLB rendering via `GET /api/projects/{id}/board.glb` (when `kicad-cli` is available) and background FreeRouting (`POST /api/projects/{id}/route`).
  - Right-hand inspector showing **Board & Layout Info** (`DRC: 0 Errors`, dimensions, area, stackup, part count), **Selected Component** details, and clickable **Placed Components** list.
- **Optimization Dashboard**:
  - 4 KPI cards: EMI Radiation Reduction, HPWL Net Trace Length reduction, CISPR 32 Class B status, and Optimizer Solve Time.
  - Interactive Recharts **Pareto Optimal Frontier** scatter plot (`EMI` vs `Board Area`) and **Convergence History** line chart (`Fitness` vs `Generation`).
  - **Before vs After Layout Comparison** card and **Evaluated Placement Candidates** table (`Select` / `Apply Selected to 3D PCB`).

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

> **Note on `tscircuit`**: `tscircuit` is **not** used in `package.json` or anywhere in the codebase. 3D PCB visualization uses `@react-three/fiber` / `@react-three/drei` / `three`, schematic visualization uses `@xyflow/react`, and KiCad S-expression synthesis is handled by the Python backend.

---

## 6. Deployment & Environment Configuration

### 6.1 Required Environment Variables
- **Backend (`backend/.env`)**:
  - `GEMINI_API_KEY=<your_gemini_api_key>`
- **Frontend (`.env.local`)**:
  - `GEMINI_API_KEY=<your_gemini_api_key>`
  - `GOOGLE_GENERATIVE_AI_API_KEY=<your_gemini_api_key>`
  - `NEXT_PUBLIC_BACKEND_URL=http://localhost:8000` (browser-reachable backend URL)
  - `BACKEND_API_URL=http://backend:8000` (Docker internal SSR API URL; defaults to `http://localhost:8000` locally)

### 6.2 Containerized Deployment (Docker Compose)
- `docker-compose.yml` orchestrates `backend` (`Dockerfile.backend`), `worker`, and `frontend` (`Dockerfile.frontend`) with health checks and shared volumes (`/app/checkpoints`, `/app/backend/data`, `/app/data`, `/app/jobs`).
- `.dockerignore` excludes `node_modules`, `.next`, Python virtualenvs (`venv`, `backend/.venv`), `__pycache__`, and runtime `jobs/` from build contexts.
- Start the full stack with:
  ```bash
  docker-compose up --build
  ```

### 6.3 Local Development
- **Backend**: `.\backend\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000` (from `backend/`)
- **Frontend**: `npm run dev` (from repo root)

---

## 7. Non-Functional Requirements & Resilience
- **Responsiveness**: Asynchronous stage execution with live WebSocket updates and HTTP polling fallback.
- **Graceful Degradation**:
  - Gemini NLU falls back to regex parsing (`backend/nlp_parser.py`) if `GEMINI_API_KEY` is unavailable or rate-limited.
  - 3D viewer falls back to interactive Three.js meshes when `kicad-cli` GLB export is unavailable (HTTP 404).
  - Optimization falls back to physics-informed EMI estimation if trained CNN checkpoints are not pulled locally.
- **Error Visibility**: Pipeline errors surface as actionable retry cards in the AI Assistant sidepanel (`PipelineErrorCard`) and in the bottom Logs drawer.
