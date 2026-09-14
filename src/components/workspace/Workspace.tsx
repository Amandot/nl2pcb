"use client";

import React, { useState } from 'react';
import dynamic from 'next/dynamic';
import { useAppStore, useActiveProject, WorkspaceTab } from '@/lib/store';
import {
  FileText,
  Share2,
  Box,
  LineChart,
  Cpu,
  Zap,
  Layers,
  ArrowUpRight,
  TrendingDown,
  Clock,
  CheckCircle2,
  Play,
  RotateCcw,
  Sparkles,
  ArrowRight,
  ShieldCheck,
  Gauge,
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import type { PlacedComponent } from '@/components/workspace/PCBViewer3D';

// Dynamically imported with SSR disabled — Three.js requires browser globals.
// ssr:false is valid here because Workspace.tsx is a Client Component ('use client').
const PCBViewer3D = dynamic(
  () => import('@/components/workspace/PCBViewer3D'),
  {
    ssr: false,
    loading: () => (
      <div className="flex-1 flex items-center justify-center bg-black text-zinc-600 text-xs font-mono">
        Loading 3D viewer…
      </div>
    ),
  }
);

// =========================================================================
// 1. Spec View
// =========================================================================

function SpecView() {
  const activeProject = useActiveProject();
  const runStage = useAppStore((state) => state.runStage);
  const spec = activeProject.spec;

  if (!spec) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-8 text-center text-zinc-500">
        <div className="w-12 h-12 rounded-xl bg-zinc-900 border border-zinc-800 flex items-center justify-center mb-3">
          <FileText className="w-6 h-6 text-zinc-600" />
        </div>
        <h3 className="text-sm font-semibold text-zinc-300 mb-1">No Specification Defined</h3>
        <p className="text-xs text-zinc-500 max-w-sm mb-4 leading-relaxed">
          Ask the AI Assistant to generate a specification, load a reference example from the top menu, or run the NLU stage.
        </p>
        <button
          onClick={() => runStage('nlu')}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium transition-colors shadow-sm"
        >
          <Play className="w-3.5 h-3.5 fill-current" />
          <span>Run NLU Spec Extraction</span>
        </button>
      </div>
    );
  }

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6">
      <div className="flex items-center justify-between pb-4 border-b border-zinc-800">
        <div>
          <span className="text-[11px] font-mono uppercase tracking-wider text-indigo-400">
            Phase 1 / Phase 7 Spec
          </span>
          <h2 className="text-lg font-semibold text-zinc-100 capitalize">
            {spec.topology} Topology Specification
          </h2>
        </div>
        <div className="flex items-center gap-2">
          <span className="px-2.5 py-1 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-xs font-mono">
            Validated
          </span>
        </div>
      </div>

      {/* Electrical Ratings Grid */}
      <div className="grid grid-cols-4 gap-4">
        <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800/80">
          <span className="text-xs text-zinc-500 font-mono">Input Voltage (Vin)</span>
          <div className="text-xl font-bold text-zinc-100 mt-1 font-mono">
            {spec.vin ? `${spec.vin}V` : '—'}
          </div>
        </div>
        <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800/80">
          <span className="text-xs text-zinc-500 font-mono">Output Voltage (Vout)</span>
          <div className="text-xl font-bold text-indigo-400 mt-1 font-mono">
            {spec.vout ? `${spec.vout}V` : '—'}
          </div>
        </div>
        <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800/80">
          <span className="text-xs text-zinc-500 font-mono">Target Current (Iout)</span>
          <div className="text-xl font-bold text-emerald-400 mt-1 font-mono">
            {spec.current ? `${spec.current}A` : '—'}
          </div>
        </div>
        <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800/80">
          <span className="text-xs text-zinc-500 font-mono">Switching Freq (fsw)</span>
          <div className="text-xl font-bold text-amber-400 mt-1 font-mono">
            {spec.frequency ? `${spec.frequency}` : 'DC'}
          </div>
        </div>
      </div>

      {/* Constraints & Package Preferences */}
      <div className="grid grid-cols-2 gap-4">
        <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800/80 space-y-2">
          <h4 className="text-xs font-semibold text-zinc-300 uppercase tracking-wider font-mono flex items-center gap-1.5">
            <Zap className="w-3.5 h-3.5 text-amber-400" /> EMC & Layout Constraints
          </h4>
          <ul className="space-y-1.5">
            {spec.constraints && spec.constraints.length > 0 ? (
              spec.constraints.map((c, i) => (
                <li key={i} className="text-xs text-zinc-400 flex items-start gap-2">
                  <span className="text-zinc-600 mt-0.5">•</span>
                  <span>{c}</span>
                </li>
              ))
            ) : (
              <li className="text-xs text-zinc-500 italic">No custom constraints specified.</li>
            )}
          </ul>
        </div>

        <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800/80 space-y-2">
          <h4 className="text-xs font-semibold text-zinc-300 uppercase tracking-wider font-mono flex items-center gap-1.5">
            <Layers className="w-3.5 h-3.5 text-indigo-400" /> Package Preferences
          </h4>
          <div className="flex flex-wrap gap-1.5 pt-1">
            {spec.packagePreferences && spec.packagePreferences.length > 0 ? (
              spec.packagePreferences.map((pkg, i) => (
                <span
                  key={i}
                  className="px-2 py-0.5 rounded bg-zinc-800 text-zinc-300 text-xs font-mono border border-zinc-700"
                >
                  {pkg}
                </span>
              ))
            ) : (
              <span className="text-xs text-zinc-500 italic">Default standard footprints</span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

// =========================================================================
// 2. Schematic View
// =========================================================================

function SchematicView() {
  const activeProject = useActiveProject();
  const runStage = useAppStore((state) => state.runStage);
  const schematic = activeProject.schematic;
  const [showRaw, setShowRaw] = useState(false);

  if (!schematic) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-8 text-center text-zinc-500">
        <div className="w-12 h-12 rounded-xl bg-zinc-900 border border-zinc-800 flex items-center justify-center mb-3">
          <Share2 className="w-6 h-6 text-zinc-600" />
        </div>
        <h3 className="text-sm font-semibold text-zinc-300 mb-1">No Schematic Synthesized</h3>
        <p className="text-xs text-zinc-500 max-w-sm mb-4 leading-relaxed">
          Synthesize the circuit schematic graph and netlist connections from your specification.
        </p>
        <button
          onClick={() => runStage('schematic')}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium transition-colors shadow-sm"
        >
          <Play className="w-3.5 h-3.5 fill-current" />
          <span>Synthesize Schematic Netlist</span>
        </button>
      </div>
    );
  }

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      {/* Header */}
      <div className="px-6 py-4 border-b border-zinc-800 flex items-center justify-between shrink-0 bg-zinc-950/40">
        <div>
          <span className="text-[11px] font-mono uppercase tracking-wider text-emerald-400">
            Synthesized Netlist Graph
          </span>
          <h2 className="text-base font-semibold text-zinc-100">
            {schematic.nodes.length} Components • {schematic.edges.length} Interconnect Nets
          </h2>
        </div>
        <div className="flex items-center gap-2">
          {schematic.rawKicadSch && (
            <button
              onClick={() => setShowRaw(!showRaw)}
              className="px-2.5 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-zinc-300 text-xs font-mono border border-zinc-800 transition-colors"
            >
              {showRaw ? 'View Graph Nodes' : 'View .kicad_sch'}
            </button>
          )}
        </div>
      </div>

      {showRaw && schematic.rawKicadSch ? (
        <div className="flex-1 p-4 overflow-y-auto bg-zinc-950 font-mono text-xs text-zinc-400">
          <pre className="whitespace-pre leading-relaxed">{schematic.rawKicadSch}</pre>
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {/* Components Table */}
          <div className="rounded-lg border border-zinc-800 overflow-hidden">
            <div className="px-4 py-2 bg-zinc-900/80 border-b border-zinc-800 text-xs font-semibold text-zinc-300 uppercase tracking-wider font-mono">
              Component Symbol Declarations
            </div>
            <table className="w-full text-left text-xs">
              <thead className="bg-zinc-950 text-zinc-500 font-mono border-b border-zinc-800">
                <tr>
                  <th className="px-4 py-2">RefDes</th>
                  <th className="px-4 py-2">Value</th>
                  <th className="px-4 py-2">Footprint</th>
                  <th className="px-4 py-2">Schematic Coordinates</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-800/60 font-mono text-zinc-300">
                {schematic.nodes.map((node) => (
                  <tr key={node.id} className="hover:bg-zinc-900/40">
                    <td className="px-4 py-2 font-semibold text-indigo-400">{node.id}</td>
                    <td className="px-4 py-2 text-zinc-200">{node.value || node.label}</td>
                    <td className="px-4 py-2 text-zinc-400">{node.footprint || node.type}</td>
                    <td className="px-4 py-2 text-zinc-500">
                      ({node.position?.x?.toFixed(1) ?? '—'}, {node.position?.y?.toFixed(1) ?? '—'})
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Interconnect Edges */}
          <div className="rounded-lg border border-zinc-800 overflow-hidden">
            <div className="px-4 py-2 bg-zinc-900/80 border-b border-zinc-800 text-xs font-semibold text-zinc-300 uppercase tracking-wider font-mono">
              Netlist Connections (Topological Edges)
            </div>
            <div className="p-3 bg-zinc-950/60 grid grid-cols-3 gap-2 text-xs font-mono">
              {schematic.edges.slice(0, 18).map((edge, i) => (
                <div
                  key={i}
                  className="p-2 rounded bg-zinc-900/60 border border-zinc-800/80 flex items-center justify-between"
                >
                  <span className="text-zinc-300 font-semibold">{edge.netName || 'NET'}</span>
                  <span className="text-zinc-500 text-[11px]">
                    {edge.source} ↔ {edge.target}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// =========================================================================
// 3. 3D PCB View
// =========================================================================

function PcbView() {
  const activeProject = useActiveProject();
  const runStage = useAppStore((state) => state.runStage);
  const selectedComponentId = useAppStore((state) => state.selectedComponentId);
  const setSelectedComponentId = useAppStore((state) => state.setSelectedComponentId);
  const layout = activeProject.optimization?.layout;

  if (!layout) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-8 text-center text-zinc-500">
        <div className="w-12 h-12 rounded-xl bg-zinc-900 border border-zinc-800 flex items-center justify-center mb-3">
          <Box className="w-6 h-6 text-zinc-600" />
        </div>
        <h3 className="text-sm font-semibold text-zinc-300 mb-1">No PCB Layout Available</h3>
        <p className="text-xs text-zinc-500 max-w-sm mb-4 leading-relaxed">
          Run NSGA-II multi-objective layout optimization to synthesize physical component placement.
        </p>
        <button
          onClick={() => runStage('layout')}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium transition-colors shadow-sm"
        >
          <Play className="w-3.5 h-3.5 fill-current" />
          <span>Run Layout &amp; Placement Optimization</span>
        </button>
      </div>
    );
  }

  // Map PCBComponent3D → PlacedComponent (viewer's shape)
  const placedComponents: PlacedComponent[] = layout.components.map((c) => ({
    id: c.id ?? c.refDes,
    refDes: c.refDes,
    type: c.type,
    x: c.x,
    y: c.y,
    rotation: c.rotation,
    layer: (c.side?.toUpperCase() === 'BOTTOM' ? 'BOTTOM' : 'TOP') as 'TOP' | 'BOTTOM',
    footprint: c.footprint,
  }));

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      {/* Header */}
      <div className="px-6 py-4 border-b border-zinc-800 flex items-center justify-between shrink-0 bg-zinc-950/40">
        <div>
          <span className="text-[11px] font-mono uppercase tracking-wider text-purple-400">
            Physical Board Geometry · 3D View
          </span>
          <h2 className="text-base font-semibold text-zinc-100">
            Board Dimensions: {layout.width} mm × {layout.height} mm ({layout.components.length} Placed Components)
          </h2>
        </div>
        {selectedComponentId && (
          <button
            onClick={() => setSelectedComponentId(null)}
            className="text-xs text-zinc-500 hover:text-zinc-300 font-mono transition-colors"
          >
            ✕ Deselect
          </button>
        )}
      </div>

      {/* 3D Canvas */}
      <div className="w-full h-72 shrink-0 bg-black">
        <PCBViewer3D
          components={placedComponents}
          boardWidthMm={layout.width}
          boardHeightMm={layout.height}
          selectedId={selectedComponentId}
          onSelect={setSelectedComponentId}
        />
      </div>

      {/* Component Table */}
      <div className="flex-1 overflow-y-auto p-6">
        <div className="rounded-lg border border-zinc-800 overflow-hidden">
          <div className="px-4 py-2 bg-zinc-900/80 border-b border-zinc-800 text-xs font-semibold text-zinc-300 uppercase tracking-wider font-mono">
            Optimized Component Placement Coordinates
          </div>
          <table className="w-full text-left text-xs">
            <thead className="bg-zinc-950 text-zinc-500 font-mono border-b border-zinc-800">
              <tr>
                <th className="px-4 py-2">RefDes</th>
                <th className="px-4 py-2">Footprint</th>
                <th className="px-4 py-2">X (mm)</th>
                <th className="px-4 py-2">Y (mm)</th>
                <th className="px-4 py-2">Rotation</th>
                <th className="px-4 py-2">Layer Side</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/60 font-mono text-zinc-300">
              {layout.components.map((c) => {
                const cId = c.id ?? c.refDes;
                const isSelected = selectedComponentId === cId;
                return (
                  <tr
                    key={cId}
                    onClick={() => setSelectedComponentId(isSelected ? null : cId)}
                    className={`cursor-pointer transition-colors ${
                      isSelected
                        ? 'bg-indigo-950/60 ring-1 ring-indigo-500/40'
                        : 'hover:bg-zinc-900/40'
                    }`}
                  >
                    <td className={`px-4 py-2 font-semibold ${isSelected ? 'text-indigo-300' : 'text-indigo-400'}`}>
                      {c.refDes}
                    </td>
                    <td className="px-4 py-2 text-zinc-400">{c.footprint}</td>
                    <td className="px-4 py-2">{c.x.toFixed(2)}</td>
                    <td className="px-4 py-2">{c.y.toFixed(2)}</td>
                    <td className="px-4 py-2">{c.rotation}°</td>
                    <td className="px-4 py-2 uppercase text-zinc-500">{c.side}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}


// =========================================================================
// 4. Optimization Dashboard
// =========================================================================

function OptimizationDashboard() {
  const activeProject = useActiveProject();
  const runStage = useAppStore((state) => state.runStage);
  const opt = activeProject.optimization;

  if (!opt) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-8 text-center text-zinc-500">
        <div className="w-12 h-12 rounded-xl bg-zinc-900 border border-zinc-800 flex items-center justify-center mb-3">
          <LineChart className="w-6 h-6 text-zinc-600" />
        </div>
        <h3 className="text-sm font-semibold text-zinc-300 mb-1">No Optimization Results</h3>
        <p className="text-xs text-zinc-500 max-w-sm mb-4 leading-relaxed">
          Execute the NSGA-II multi-objective genetic algorithm to minimize EMI emissions, wirelength, and board area.
        </p>
        <button
          onClick={() => runStage('layout')}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium transition-colors shadow-sm"
        >
          <Play className="w-3.5 h-3.5 fill-current" />
          <span>Run NSGA-II Optimization</span>
        </button>
      </div>
    );
  }

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6">
      {/* Before / After Layout Comparison Card */}
      {opt.metrics?.beforeAfter ? (
        <div className="p-5 rounded-xl bg-gradient-to-br from-zinc-900/90 via-zinc-900/60 to-zinc-950/80 border border-zinc-800 shadow-lg space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-zinc-800/80">
            <div className="flex items-center gap-2">
              <div className="p-1.5 rounded-lg bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                <Sparkles className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-zinc-100 font-mono flex items-center gap-2">
                  <span>Before vs After Layout Comparison</span>
                  <span className="px-2 py-0.5 rounded text-[10px] font-mono uppercase bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                    Phase 9 Validated
                  </span>
                </h3>
                <p className="text-xs text-zinc-400 mt-0.5">
                  Side-by-side comparison of GNN + NSGA-II optimized placement vs naive unconstrained baseline.
                </p>
              </div>
            </div>
            {opt.metrics.beforeAfter.totalLatency != null && (
              <div className="text-right font-mono">
                <span className="text-[11px] text-zinc-500">Pipeline Latency:</span>
                <span className="ml-1.5 text-xs font-semibold text-indigo-400">
                  {opt.metrics.beforeAfter.totalLatency.toFixed(2)}s
                </span>
              </div>
            )}
          </div>

          <div className="grid grid-cols-3 gap-4">
            {/* EMI Card */}
            <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800/80 space-y-2">
              <span className="text-xs font-semibold text-zinc-400 font-mono uppercase tracking-wider">
                Radiated EMI Score
              </span>
              <div className="flex items-baseline justify-between">
                <div>
                  <span className="text-[10px] text-zinc-500 block uppercase font-mono">Naive Baseline</span>
                  <span className="text-lg font-mono text-zinc-400 line-through decoration-zinc-600">
                    {opt.metrics.beforeAfter.beforeEmi.toFixed(2)}
                  </span>
                </div>
                <ArrowRight className="w-4 h-4 text-zinc-600" />
                <div className="text-right">
                  <span className="text-[10px] text-emerald-500 block uppercase font-mono">Optimized</span>
                  <span className="text-lg font-mono font-bold text-emerald-400">
                    {opt.metrics.beforeAfter.afterEmi.toFixed(2)}
                  </span>
                </div>
              </div>
              <div className="pt-1.5 border-t border-zinc-800/60 flex items-center justify-between text-xs">
                <span className="text-zinc-500">EMI Reduction</span>
                <span className="font-mono font-bold text-emerald-400">
                  -{opt.metrics.beforeAfter.emiReductionPercent.toFixed(1)}%
                </span>
              </div>
            </div>

            {/* Trace Wirelength Card */}
            <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800/80 space-y-2">
              <span className="text-xs font-semibold text-zinc-400 font-mono uppercase tracking-wider">
                Trace Wirelength (HPWL)
              </span>
              <div className="flex items-baseline justify-between">
                <div>
                  <span className="text-[10px] text-zinc-500 block uppercase font-mono">Naive Baseline</span>
                  <span className="text-lg font-mono text-zinc-400 line-through decoration-zinc-600">
                    {opt.metrics.beforeAfter.beforeTraceLength.toFixed(1)} mm
                  </span>
                </div>
                <ArrowRight className="w-4 h-4 text-zinc-600" />
                <div className="text-right">
                  <span className="text-[10px] text-indigo-500 block uppercase font-mono">Optimized</span>
                  <span className="text-lg font-mono font-bold text-indigo-400">
                    {opt.metrics.beforeAfter.afterTraceLength.toFixed(1)} mm
                  </span>
                </div>
              </div>
              <div className="pt-1.5 border-t border-zinc-800/60 flex items-center justify-between text-xs">
                <span className="text-zinc-500">Wirelength Reduction</span>
                <span className="font-mono font-bold text-indigo-400">
                  -{opt.metrics.beforeAfter.traceLengthReductionPercent.toFixed(1)}%
                </span>
              </div>
            </div>

            {/* Footprint Area Card */}
            <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800/80 space-y-2">
              <span className="text-xs font-semibold text-zinc-400 font-mono uppercase tracking-wider">
                Footprint Area
              </span>
              <div className="flex items-baseline justify-between">
                <div>
                  <span className="text-[10px] text-zinc-500 block uppercase font-mono">Naive Baseline</span>
                  <span className="text-lg font-mono text-zinc-400 line-through decoration-zinc-600">
                    {opt.metrics.beforeAfter.beforeArea.toFixed(0)} mm²
                  </span>
                </div>
                <ArrowRight className="w-4 h-4 text-zinc-600" />
                <div className="text-right">
                  <span className="text-[10px] text-amber-500 block uppercase font-mono">Optimized</span>
                  <span className="text-lg font-mono font-bold text-amber-400">
                    {opt.metrics.beforeAfter.afterArea.toFixed(0)} mm²
                  </span>
                </div>
              </div>
              <div className="pt-1.5 border-t border-zinc-800/60 flex items-center justify-between text-xs">
                <span className="text-zinc-500">Area Reduction</span>
                <span className="font-mono font-bold text-amber-400">
                  -{opt.metrics.beforeAfter.areaReductionPercent.toFixed(1)}%
                </span>
              </div>
            </div>
          </div>

          {/* Stage Latency Breakdown Footer */}
          {opt.metrics.beforeAfter.totalLatency != null && (
            <div className="pt-3 border-t border-zinc-800/80 flex items-center justify-between text-xs font-mono text-zinc-400">
              <div className="flex items-center gap-4">
                <span>
                  <span className="text-zinc-500">NLU: </span>
                  <span className="text-zinc-200">{opt.metrics.beforeAfter.nluLatency?.toFixed(2)}s</span>
                </span>
                <span>•</span>
                <span>
                  <span className="text-zinc-500">Schematic: </span>
                  <span className="text-zinc-200">{opt.metrics.beforeAfter.schematicLatency != null ? (opt.metrics.beforeAfter.schematicLatency * 1000).toFixed(0) : '—'}ms</span>
                </span>
                <span>•</span>
                <span>
                  <span className="text-zinc-500">Layout Opt: </span>
                  <span className="text-zinc-200">{opt.metrics.beforeAfter.layoutLatency?.toFixed(2)}s</span>
                </span>
              </div>
              <div className="text-emerald-400 font-semibold flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Design time reduced from ~3 hours to {opt.metrics.beforeAfter.totalLatency.toFixed(1)} seconds</span>
              </div>
            </div>
          )}
        </div>
      ) : null}

      {/* Metric Cards */}
      <div className="grid grid-cols-4 gap-4">
        <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800/80">
          <div className="flex items-center justify-between text-xs text-zinc-500 font-mono">
            <span>EMI Reduction</span>
            <TrendingDown className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-2xl font-bold text-emerald-400 mt-1 font-mono">
            {opt.metrics?.emiReductionPercent != null
              ? `${opt.metrics.emiReductionPercent.toFixed(1)}%`
              : '—'}
          </div>
          <span className="text-[11px] text-zinc-500">vs Random Baseline</span>
        </div>

        <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800/80">
          <div className="flex items-center justify-between text-xs text-zinc-500 font-mono">
            <span>Wirelength Reduction</span>
            <TrendingDown className="w-4 h-4 text-indigo-400" />
          </div>
          <div className="text-2xl font-bold text-indigo-400 mt-1 font-mono">
            {opt.metrics?.traceLengthReductionPercent != null
              ? `${opt.metrics.traceLengthReductionPercent.toFixed(1)}%`
              : '—'}
          </div>
          <span className="text-[11px] text-zinc-500">HPWL Optimization</span>
        </div>

        <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800/80">
          <div className="flex items-center justify-between text-xs text-zinc-500 font-mono">
            <span>Pareto Front Candidates</span>
            <Layers className="w-4 h-4 text-amber-400" />
          </div>
          <div className="text-2xl font-bold text-zinc-100 mt-1 font-mono">
            {opt.paretoFront?.length || 0}
          </div>
          <span className="text-[11px] text-zinc-500">Non-dominated Solutions</span>
        </div>

        <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800/80">
          <div className="flex items-center justify-between text-xs text-zinc-500 font-mono">
            <span>Solve Execution Time</span>
            <Clock className="w-4 h-4 text-zinc-400" />
          </div>
          <div className="text-2xl font-bold text-zinc-200 mt-1 font-mono">
            {opt.metrics?.placementTime != null
              ? `${opt.metrics.placementTime.toFixed(2)}s`
              : '—'}
          </div>
          <span className="text-[11px] text-zinc-500">GNN + NSGA-II GPU/CPU</span>
        </div>
      </div>

      {/* Convergence Curve Table */}
      {opt.convergence && opt.convergence.length > 0 && (
        <div className="rounded-lg border border-zinc-800 overflow-hidden">
          <div className="px-4 py-2 bg-zinc-900/80 border-b border-zinc-800 text-xs font-semibold text-zinc-300 uppercase tracking-wider font-mono flex items-center justify-between">
            <span>Generation Convergence History</span>
            <span className="text-zinc-500 text-[11px]">
              {opt.convergence.length} Generations Evaluated
            </span>
          </div>
          <div className="p-4 bg-zinc-950/60 flex items-center gap-3 overflow-x-auto">
            {opt.convergence.map((pt, idx) => (
              <div
                key={idx}
                className="p-3 rounded bg-zinc-900/70 border border-zinc-800/90 text-center min-w-[90px] font-mono text-xs"
              >
                <div className="text-zinc-500 text-[10px]">Gen {pt.generation}</div>
                <div className="text-sm font-bold text-indigo-300 mt-0.5">
                  {pt.fitness?.toFixed(2)}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Pareto Front Points Table */}
      {opt.paretoFront && opt.paretoFront.length > 0 && (
        <div className="rounded-lg border border-zinc-800 overflow-hidden">
          <div className="px-4 py-2 bg-zinc-900/80 border-b border-zinc-800 text-xs font-semibold text-zinc-300 uppercase tracking-wider font-mono">
            Pareto Front Trade-off Solutions
          </div>
          <table className="w-full text-left text-xs">
            <thead className="bg-zinc-950 text-zinc-500 font-mono border-b border-zinc-800">
              <tr>
                <th className="px-4 py-2">Design Candidate</th>
                <th className="px-4 py-2">EMI Surrogate Score (min)</th>
                <th className="px-4 py-2">Trace Wirelength (mm)</th>
                <th className="px-4 py-2">Board Footprint Area (mm²)</th>
                <th className="px-4 py-2">Overall Fitness</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/60 font-mono text-zinc-300">
              {opt.paretoFront.map((pt, i) => (
                <tr key={pt.id || i} className="hover:bg-zinc-900/40">
                  <td className="px-4 py-2 font-semibold text-indigo-400">
                    Candidate #{i + 1}
                  </td>
                  <td className="px-4 py-2 text-emerald-400">{pt.emiScore?.toFixed(2)}</td>
                  <td className="px-4 py-2 text-zinc-200">{pt.traceLength?.toFixed(1)} mm</td>
                  <td className="px-4 py-2 text-zinc-400">{pt.boardArea?.toFixed(0)} mm²</td>
                  <td className="px-4 py-2 font-bold text-amber-300">{pt.fitness?.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// =========================================================================
// Workspace Main
// =========================================================================

export function Workspace() {
  const activeTab = useAppStore((state) => state.activeTab);
  const setActiveTab = useAppStore((state) => state.setActiveTab);

  const tabs: { id: WorkspaceTab; label: string; icon: React.ReactNode }[] = [
    { id: 'spec', label: 'Spec View', icon: <FileText className="w-4 h-4" /> },
    { id: 'schematic', label: 'Schematic', icon: <Share2 className="w-4 h-4" /> },
    { id: 'pcb', label: '3D PCB', icon: <Box className="w-4 h-4" /> },
    { id: 'optimization', label: 'Optimization', icon: <LineChart className="w-4 h-4" /> },
  ];

  return (
    <div className="flex flex-col h-full w-full">
      {/* Tab Header */}
      <div className="flex items-center gap-2 px-4 py-2 bg-[#0a0a0a] border-b border-zinc-800 shrink-0">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`
              flex items-center gap-2 px-3 py-1.5 rounded-md text-sm font-medium transition-colors relative
              ${
                activeTab === tab.id
                  ? 'text-zinc-100'
                  : 'text-zinc-500 hover:text-zinc-300 hover:bg-zinc-900'
              }
            `}
          >
            {activeTab === tab.id && (
              <motion.div
                layoutId="active-tab-indicator"
                className="absolute inset-0 bg-zinc-800 rounded-md -z-10 border border-zinc-700"
                transition={{ type: 'spring', bounce: 0.2, duration: 0.6 }}
              />
            )}
            {tab.icon}
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      <div className="flex-1 relative overflow-hidden bg-[#0a0a0a]">
        <AnimatePresence mode="wait">
          <motion.div
            key={activeTab}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -10 }}
            transition={{ duration: 0.15 }}
            className="absolute inset-0 flex flex-col"
          >
            {activeTab === 'spec' && <SpecView />}
            {activeTab === 'schematic' && <SchematicView />}
            {activeTab === 'pcb' && <PcbView />}
            {activeTab === 'optimization' && <OptimizationDashboard />}
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}
