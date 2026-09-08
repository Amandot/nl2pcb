# NL2PCB System Architecture

## Overview
NL2PCB is an AI-driven electronics design pipeline that translates natural language specifications into manufacturable, EMC-optimized Printed Circuit Boards (PCBs).

```mermaid
flowchart TD
    A[Natural Language / Parametric Spec] --> B[Circuit Topologies Generator]
    B --> C[Candidate Placement Engine: Random + Heuristic]
    C --> D1[KiCad .kicad_pcb & Atopile .ato Exporter]
    C --> D2[Multi-Channel 256x256 Layout Rasterizer]
    D2 --> E[Topological Tensors: F.Cu, B.Cu, F.SilkS, Edge.Cuts]
    C --> F[OpenEMS 3D FDTD EM Simulation & Solver]
    F --> G[Ground-Truth Labels: Radiated EMI dBuV/m, Crosstalk S21 dB]
    E --> H[CNN / Vision Surrogate Model Training]
    G --> H
    H --> I[DVC Dataset & Model Checkpoint Registry]
```

---

## 1. Topologies & Circuit Generation (`pipeline/topologies/`)
- **Buck Converter**: High di/dt switching node `SW`, synchronous/asynchronous topologies, bootstrap capacitor, input filter capacitor loop.
- **Boost Converter**: Step-up power stage, inductor energy storage, Schottky catch diode loop to output capacitors.
- **LDO Linear Regulator**: Low-noise voltage regulation, thermal loss dissipation modeling, input/output ESR stability capacitors.
- **Op-Amp Active Filter**: 2nd-order Sallen-Key low-pass filter with sensitive high-impedance `IN+` / `IN-` analog nodes vulnerable to capacitive coupling.
- **MCU Dev Board**: Minimalist microcontroller system (RP2040/STM32 style) with high-speed crystal oscillator clock loop, multi-pin decoupling networks, and differential USB traces.

---

## 2. Candidate Placement Strategies (`pipeline/generators/`)
- **Random Candidate Placement**: Serves as the negative baseline with unconstrained component placement, producing higher loop areas, longer wirelengths, and elevated EMI.
- **Physics-Guided Heuristic Placement**:
  - Critical high $di/dt$ switching loop clustering to minimize magnetic loop area $A_{loop}$.
  - Decoupling capacitors placed $< 2.5\text{mm}$ from corresponding IC power/clock pins.
  - High $dv/dt$ emitter nodes isolated from high-impedance sensitive analog nets.
  - Exported to native KiCad 7/8/9 `.kicad_pcb` files and atopile `.ato` modules.

---

## 3. Standardized Multi-Channel Layout Tensor Format (`pipeline/rendering/`)
- **Resolution**: 256 × 256 pixels
- **Channels**:
  - `Channel 0`: **Copper Top (`F.Cu`)** — Component SMD pads, routed traces, copper fills.
  - `Channel 1`: **Copper Bottom (`B.Cu`)** — Ground reference plane and bottom routing.
  - `Channel 2`: **Silkscreen (`F.SilkS`)** — Component package outlines and pin 1 markers.
  - `Channel 3`: **Board Outline (`Edge.Cuts`)** — Board perimeter boundary.
- **Data format**: Normalized float32 `.npy` arrays with shape `(4, 256, 256)` and RGBA `.png` preview visualizations.

---

## 4. OpenEMS Electromagnetic Simulation (`pipeline/simulation/`)
- **Substrate**: FR4 ($\epsilon_r = 4.4, \tan\delta = 0.02, 1.6\text{mm}$ thickness, $35\mu\text{m}$ copper).
- **Physical Metrics**:
  - Differential loop radiation: $E_{rad} = \frac{\mu_0 \pi f^2 I_{rf} A_{loop}}{r} \sin\theta$ ($dB\mu V/m$ at 3m CISPR distance).
  - Mutual inductance & capacitive crosstalk: $S_{21}$ in dB between emitter and victim nets.
  - Composite `emi_score` $[0, 100]$.

---

## 5. DVC Data Version Control
- **Pipeline definition**: `dvc.yaml` tracking stages `generate_circuits`, `generate_placements`, `render_layouts`, `simulate_emi`.
- **Lockfile**: `dvc.lock` providing deterministic hashing of dependencies and output artifacts.
- **Storage**: Configured with local storage remote (`local_storage`) and Git synchronization.
