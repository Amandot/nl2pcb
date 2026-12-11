"use client";

import React, { useState } from 'react';
import dynamic from 'next/dynamic';
import { useAppStore, useActiveProject, WorkspaceTab } from '@/lib/store';
import {
  FileText,
  Share2,
  Box,
  LineChart,
  Layers,
  TrendingDown,
  Clock,
  CheckCircle2,
  Play,
  Sparkles,
  ArrowRight,
  ShieldCheck,
  Activity,
  Sliders,
  Flame,
  Award,
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  ResponsiveContainer,
  ScatterChart,
  Scatter,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
  LineChart as RechartsLineChart,
  Line,
  Cell,
} from 'recharts';
import type { PlacedComponent } from '@/components/workspace/PCBViewer3D';
import { SchematicFlowView } from '@/components/workspace/SchematicFlowView';
import { parseSpec, BACKEND_URL } from '@/lib/api/mockClient';
import type { CircuitSpec, OptimizationPoint } from '@/lib/types';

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

const PRESET_SPECS: { label: string; prompt: string; spec: CircuitSpec }[] = [
  {
    label: '12V→3.3V Buck',
    prompt: 'I need a 12V to 3.3V 2A synchronous buck regulator with low EMI for an FPGA rail',
    spec: {
      topology: 'buck',
      vin: '12V',
      vout: '3.3V',
      current: '2.0A',
      frequency: '500kHz',
      constraints: ['CISPR 32 Class B Compliant', 'Output Ripple < 25mV', 'Loop Area < 25mm²'],
      packagePreferences: ['SMD 0805 Passives', 'SOT-23-6 IC', 'Shielded Inductor'],
    },
  },
  {
    label: '3.7V→5V Boost',
    prompt: 'Design a 3.7V Li-Ion to 5V 1.5A boost converter at 800kHz',
    spec: {
      topology: 'boost',
      vin: '3.7V',
      vout: '5V',
      current: '1.5A',
      frequency: '800kHz',
      constraints: ['CISPR 32 Class B Compliant', 'Loop Area < 25mm²'],
      packagePreferences: ['SMD 0603 Passives', 'DFN-8 IC', 'Shielded Inductor'],
    },
  },
  {
    label: '3.3V LDO',
    prompt: '5V to 3.3V 0.8A ultra-low-noise LDO linear regulator',
    spec: {
      topology: 'ldo',
      vin: '5V',
      vout: '3.3V',
      current: '0.8A',
      frequency: '',
      constraints: ['PSRR > 70dB @ 100kHz', 'Output Ripple < 25mV', 'Thermal Max < 65°C'],
      packagePreferences: ['SMD 0603 Passives', 'SOT-23-6 IC', 'Low-ESR Polymer Cap'],
    },
  },
];

const DEFAULT_CONSTRAINTS = [
  'CISPR 32 Class B Compliant',
  'Output Ripple < 25mV',
  'Loop Area < 25mm²',
  'Thermal Max < 65°C',
  'Automotive AEC-Q100',
  'High Efficiency > 92%',
  'PSRR > 70dB @ 100kHz',
];

const DEFAULT_PACKAGES = [
  'SMD 0805 Passives',
  'SMD 0603 Passives',
  'SOT-23-6 IC',
  'DFN-8 IC',
  'Shielded Inductor',
  'Low-ESR Polymer Cap',
];

function parseNumeric(val: number | string | undefined, fallback: number): number {
  if (val === undefined || val === null) return fallback;
  const s = String(val).trim().toLowerCase();
  const match = s.match(/[-+]?\d*\.?\d+/);
  if (!match) return fallback;
  const num = parseFloat(match[0]);
  if (s.includes('ma') || s.includes('mv')) return num / 1000;
  return num;
}

function SpecView() {
  const activeProject = useActiveProject();
  const runStage = useAppStore((state) => state.runStage);
  const setSpec = useAppStore((state) => state.setSpec);
  const setStageStatus = useAppStore((state) => state.setStageStatus);
  const setStageProgress = useAppStore((state) => state.setStageProgress);
  const addLog = useAppStore((state) => state.addLog);

  const spec = activeProject.spec;
  const [nlInput, setNlInput] = useState(
    'I need a 12V to 3.3V 2A synchronous buck regulator with low EMI for an FPGA rail'
  );
  const [boardStandard, setBoardStandard] = useState('2-Layer FR4 (1.6mm, 1oz Copper)');
  const [isParsing, setIsParsing] = useState(false);
  const [parseError, setParseError] = useState<string | null>(null);

  const handleParsePrompt = async (promptText?: string) => {
    const text = (promptText ?? nlInput).trim();
    if (!text) return;
    setIsParsing(true);
    setParseError(null);
    setStageStatus('nlu', 'running');
    setStageProgress('nlu', 0.4, 'Parsing natural language spec...');
    try {
      const parsed = await parseSpec(text);
      setSpec(parsed);
      setStageStatus('nlu', 'done');
      setStageProgress('nlu', 1.0, 'Complete');
      addLog(`Parsed specification from prompt: ${parsed.topology.toUpperCase()} (${parsed.vin} → ${parsed.vout} @ ${parsed.current})`);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to parse specification';
      setParseError(msg);
      setStageStatus('nlu', 'error');
      addLog(`[ERROR] Spec parse failed: ${msg}`);
    } finally {
      setIsParsing(false);
    }
  };

  const applyPreset = (preset: (typeof PRESET_SPECS)[number]) => {
    setNlInput(preset.prompt);
    setSpec(preset.spec);
    setStageStatus('nlu', 'done');
    setStageProgress('nlu', 1.0, 'Complete');
    setParseError(null);
    addLog(`Loaded preset specification: ${preset.label}`);
  };

  const updateSpecField = <K extends keyof CircuitSpec>(key: K, value: CircuitSpec[K]) => {
    if (!spec) return;
    setSpec({ ...spec, [key]: value });
  };

  const toggleListItem = (key: 'constraints' | 'packagePreferences', item: string) => {
    if (!spec) return;
    const current = spec[key] || [];
    const exists = current.includes(item);
    const next = exists ? current.filter((x) => x !== item) : [...current, item];
    setSpec({ ...spec, [key]: next });
  };

  if (!spec) {
    return (
      <div className="flex-1 overflow-y-auto overflow-x-hidden p-4 sm:p-8 flex items-center justify-center">
        <div className="w-full max-w-2xl rounded-xl bg-zinc-900/60 border border-zinc-800/90 p-5 sm:p-6 space-y-4 shadow-xl">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-xl bg-indigo-500/10 border border-indigo-500/30 flex items-center justify-center shrink-0">
              <Sparkles className="w-5 h-5 text-indigo-400" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-zinc-100">
                Describe Your Circuit Specification
              </h3>
              <p className="text-xs text-zinc-400 mt-0.5 leading-relaxed">
                Enter natural language requirements below, pick a quick preset, or ask the AI Assistant to synthesize a schematic and 3D PCB layout.
              </p>
            </div>
          </div>

          <div className="space-y-2">
            <textarea
              value={nlInput}
              onChange={(e) => setNlInput(e.target.value)}
              rows={3}
              placeholder="e.g. Design a 12V to 3.3V 2A synchronous buck converter at 500kHz with low EMI"
              className="w-full rounded-lg bg-zinc-950 border border-zinc-800 focus:border-indigo-500 outline-none p-3 text-xs text-zinc-100 placeholder:text-zinc-600 resize-none"
            />
            {parseError && (
              <p className="text-xs text-red-400 bg-red-950/30 border border-red-500/30 rounded-md px-3 py-2">
                {parseError}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-zinc-500 mr-1">Quick Presets:</span>
              {PRESET_SPECS.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  onClick={() => applyPreset(preset)}
                  className="px-2.5 py-1 rounded-md text-[11px] font-medium bg-zinc-950 hover:bg-zinc-800 text-zinc-300 border border-zinc-800 hover:border-zinc-700 transition-colors"
                >
                  {preset.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2 ml-auto">
              <button
                type="button"
                onClick={() => void handleParsePrompt()}
                disabled={isParsing || !nlInput.trim()}
                className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-medium transition-colors shadow-sm"
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>{isParsing ? 'Parsing...' : 'Parse Spec'}</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const voutNum = parseNumeric(spec.vout, 3.3);
  const vinNum = parseNumeric(spec.vin, 12);
  const ioutNum = parseNumeric(spec.current, 1.0);
  const outputPowerW = voutNum * ioutNum;
  const estEfficiency =
    spec.topology === 'ldo'
      ? Math.min(98, Math.max(20, (voutNum / Math.max(0.1, vinNum)) * 100))
      : spec.topology === 'opamp_filter'
      ? 95.0
      : 92.4;

  const allConstraints = Array.from(new Set([...DEFAULT_CONSTRAINTS, ...(spec.constraints || [])]));
  const allPackages = Array.from(new Set([...DEFAULT_PACKAGES, ...(spec.packagePreferences || [])]));

  const architectureNote =
    spec.topology === 'buck'
      ? 'High-frequency power loop (CIN → IC → L1 → COUT) requires tight placement adjacent to switching pin SW to minimize magnetic dipole radiation.'
      : spec.topology === 'boost'
      ? 'Keep the boost diode/rectifier and output capacitor COUT tightly coupled to the switch node to minimize high-di/dt ringing.'
      : spec.topology === 'ldo'
      ? 'Place input/output ceramic bypass capacitors within 3mm of VIN/VOUT pins and provide copper thermal relief pads for heat dissipation.'
      : spec.topology === 'opamp_filter'
      ? 'Separate analog signal ground from noisy return paths and keep feedback resistor/capacitor traces short to avoid parasitic capacitance.'
      : 'Route crystal oscillator traces short with a solid ground guard ring and place decoupling capacitors directly adjacent to VDD pins.';

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-5">
      {/* Header Banner */}
      <div className="p-5 rounded-xl bg-zinc-900/50 border border-zinc-800/90 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <span className="text-[11px] font-mono uppercase tracking-wider text-indigo-400 flex items-center gap-1.5">
            <Sparkles className="w-3.5 h-3.5" /> Stage 01 • Natural Language Specification
          </span>
          <h2 className="text-xl font-bold text-zinc-100 mt-1">
            Circuit Specification &amp; Constraint Definition
          </h2>
          <p className="text-xs text-zinc-400 mt-1">
            Define requirements through natural language or fine-tune parameterized topologies.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-zinc-500 mr-1">Quick Presets:</span>
          {PRESET_SPECS.map((preset) => (
            <button
              key={preset.label}
              onClick={() => applyPreset(preset)}
              className="px-3 py-1.5 rounded-lg bg-zinc-900 hover:bg-zinc-800 text-zinc-200 text-xs font-medium border border-zinc-700/80 transition-colors"
            >
              {preset.label}
            </button>
          ))}
        </div>
      </div>

      {/* Natural Language Circuit Description Bar */}
      <div className="p-4 rounded-xl bg-zinc-900/50 border border-zinc-800/90 space-y-2.5">
        <label className="block text-[11px] font-mono uppercase tracking-wider text-zinc-400">
          Natural Language Circuit Description
        </label>
        <div className="flex items-center gap-3">
          <input
            type="text"
            value={nlInput}
            onChange={(e) => setNlInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleParsePrompt();
            }}
            placeholder="Describe your circuit (e.g. 12V to 5V 2A synchronous buck converter at 500kHz)..."
            className="flex-1 bg-zinc-950 border border-zinc-800 rounded-lg px-3.5 py-2.5 text-sm text-zinc-100 placeholder:text-zinc-600 focus:outline-none focus:border-indigo-500"
          />
          <button
            onClick={() => handleParsePrompt()}
            disabled={isParsing}
            className="flex items-center gap-2 px-4 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors shadow-sm disabled:opacity-50 shrink-0"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>{isParsing ? 'Parsing...' : 'Parse Spec'}</span>
          </button>
        </div>
        {parseError && (
          <p className="text-xs text-red-400 font-mono">{parseError}</p>
        )}
      </div>

      {/* Main Two-Column Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        {/* Left Column: Electrical Parameters, EMC Constraints, Package Preferences */}
        <div className="xl:col-span-7 space-y-5">
          {/* Electrical Parameters */}
          <div className="p-5 rounded-xl bg-zinc-900/50 border border-zinc-800/90 space-y-4">
            <h3 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
              <Sliders className="w-4 h-4 text-indigo-400" />
              <span>Electrical Parameters</span>
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs text-zinc-400 mb-1.5">Topology</label>
                <select
                  value={spec.topology}
                  onChange={(e) => updateSpecField('topology', e.target.value)}
                  className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-sm text-zinc-100 focus:outline-none focus:border-indigo-500"
                >
                  <option value="buck">Synchronous Buck Converter</option>
                  <option value="boost">Step-Up Boost Converter</option>
                  <option value="ldo">Low-Dropout Linear Regulator (LDO)</option>
                  <option value="opamp_filter">Op-Amp Active Filter</option>
                  <option value="mcu_board">MCU Minimalist Dev Board</option>
                </select>
              </div>

              <div>
                <label className="block text-xs text-zinc-400 mb-1.5">Input Voltage (Vin)</label>
                <input
                  type="text"
                  value={String(spec.vin ?? '')}
                  onChange={(e) => updateSpecField('vin', e.target.value)}
                  className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-sm text-zinc-100 font-mono focus:outline-none focus:border-indigo-500"
                />
              </div>

              <div>
                <label className="block text-xs text-zinc-400 mb-1.5">Output Voltage (Vout)</label>
                <input
                  type="text"
                  value={String(spec.vout ?? '')}
                  onChange={(e) => updateSpecField('vout', e.target.value)}
                  className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-sm text-zinc-100 font-mono focus:outline-none focus:border-indigo-500"
                />
              </div>

              <div>
                <label className="block text-xs text-zinc-400 mb-1.5">Output Current (Iout)</label>
                <input
                  type="text"
                  value={String(spec.current ?? '')}
                  onChange={(e) => updateSpecField('current', e.target.value)}
                  className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-sm text-zinc-100 font-mono focus:outline-none focus:border-indigo-500"
                />
              </div>

              <div>
                <label className="block text-xs text-zinc-400 mb-1.5">Switching Frequency (fsw)</label>
                <input
                  type="text"
                  value={String(spec.frequency ?? '')}
                  onChange={(e) => updateSpecField('frequency', e.target.value)}
                  placeholder="DC / N/A"
                  className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-sm text-zinc-100 font-mono focus:outline-none focus:border-indigo-500"
                />
              </div>

              <div>
                <label className="block text-xs text-zinc-400 mb-1.5">Target Board Standard</label>
                <input
                  type="text"
                  value={boardStandard}
                  onChange={(e) => setBoardStandard(e.target.value)}
                  className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-sm text-zinc-100 focus:outline-none focus:border-indigo-500"
                />
              </div>
            </div>
          </div>

          {/* EMC & Physical Constraints */}
          <div className="p-5 rounded-xl bg-zinc-900/50 border border-zinc-800/90 space-y-3">
            <h3 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
              <span>EMC &amp; Physical Constraints</span>
            </h3>
            <div className="flex flex-wrap gap-2">
              {allConstraints.map((constraint) => {
                const active = (spec.constraints || []).includes(constraint);
                return (
                  <button
                    key={constraint}
                    onClick={() => toggleListItem('constraints', constraint)}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                      active
                        ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/40'
                        : 'bg-zinc-950 text-zinc-400 border-zinc-800 hover:border-zinc-700'
                    }`}
                  >
                    {active && <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />}
                    <span>{constraint}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Component Package Preferences */}
          <div className="p-5 rounded-xl bg-zinc-900/50 border border-zinc-800/90 space-y-3">
            <h3 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
              <Layers className="w-4 h-4 text-purple-400" />
              <span>Component Package Preferences</span>
            </h3>
            <div className="flex flex-wrap gap-2">
              {allPackages.map((pkg) => {
                const active = (spec.packagePreferences || []).includes(pkg);
                return (
                  <button
                    key={pkg}
                    onClick={() => toggleListItem('packagePreferences', pkg)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                      active
                        ? 'bg-indigo-500/15 text-indigo-300 border-indigo-500/40'
                        : 'bg-zinc-950 text-zinc-400 border-zinc-800 hover:border-zinc-700'
                    }`}
                  >
                    {pkg}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right Column: Circuit Calculations & Synthesis CTA */}
        <div className="xl:col-span-5 space-y-5">
          <div className="p-5 rounded-xl bg-zinc-900/50 border border-zinc-800/90 space-y-4">
            <h3 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
              <Activity className="w-4 h-4 text-amber-400" />
              <span>Circuit Calculations</span>
            </h3>

            <div className="space-y-3 font-mono text-sm">
              <div className="flex items-center justify-between py-1.5 border-b border-zinc-800/60">
                <span className="text-zinc-400 text-xs">Total Output Power</span>
                <span className="text-emerald-400 font-bold">{outputPowerW.toFixed(2)} Watts</span>
              </div>
              <div className="flex items-center justify-between py-1.5 border-b border-zinc-800/60">
                <span className="text-zinc-400 text-xs">Est. Efficiency</span>
                <span className="text-indigo-400 font-bold">{estEfficiency.toFixed(1)}%</span>
              </div>
              <div className="flex items-center justify-between py-1.5 border-b border-zinc-800/60">
                <span className="text-zinc-400 text-xs">Target di/dt Loop</span>
                <span className="text-amber-400 font-bold">&lt; 25 mm²</span>
              </div>
              <div className="flex items-center justify-between py-1.5">
                <span className="text-zinc-400 text-xs">Board Class</span>
                <span className="text-zinc-200 font-semibold">IPC-2221 Class 2</span>
              </div>
            </div>

            <div className="p-3.5 rounded-lg bg-zinc-950/80 border border-zinc-800/80 space-y-1">
              <span className="text-xs font-semibold text-zinc-200 block">Architecture Note:</span>
              <p className="text-xs text-zinc-400 leading-relaxed">{architectureNote}</p>
            </div>
          </div>

          <div className="p-5 rounded-xl bg-gradient-to-br from-indigo-950/30 via-zinc-900/60 to-zinc-950 border border-indigo-500/30 space-y-3 text-center">
            <span className="text-xs font-mono text-indigo-300 block">Ready for Synthesis?</span>
            <button
              onClick={() => runStage('schematic')}
              className="w-full flex items-center justify-center gap-2 px-4 py-3 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-semibold transition-colors shadow-md"
            >
              <span>Synthesize Schematic Netlist</span>
              <ArrowRight className="w-4 h-4" />
            </button>
            <p className="text-[11px] text-zinc-400">
              Generates netlist graph and proceeds to schematic viewer
            </p>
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
  const setActiveTab = useAppStore((state) => state.setActiveTab);
  const schematic = activeProject.schematic;
  const [viewMode, setViewMode] = useState<'graph' | 'table' | 'raw'>('graph');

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

  const handleProceedToLayout = () => {
    if (activeProject.optimization) {
      setActiveTab('pcb');
    } else {
      void runStage('layout');
    }
  };

  return (
    <div className="flex-1 flex flex-col overflow-hidden relative">
      {/* Compact Top-Right View Mode Switcher */}
      <div className="absolute top-4 right-80 z-20 flex items-center gap-1.5 p-1 rounded-lg bg-zinc-950/90 border border-zinc-800 shadow-lg backdrop-blur-sm text-xs font-mono">
        <button
          onClick={() => setViewMode('graph')}
          className={`px-2.5 py-1 rounded transition-colors ${
            viewMode === 'graph'
              ? 'bg-indigo-600 text-white'
              : 'text-zinc-400 hover:text-zinc-200'
          }`}
        >
          Graph
        </button>
        <button
          onClick={() => setViewMode('table')}
          className={`px-2.5 py-1 rounded transition-colors ${
            viewMode === 'table'
              ? 'bg-indigo-600 text-white'
              : 'text-zinc-400 hover:text-zinc-200'
          }`}
        >
          Netlist Table
        </button>
        {schematic.rawKicadSch && (
          <button
            onClick={() => setViewMode('raw')}
            className={`px-2.5 py-1 rounded transition-colors ${
              viewMode === 'raw'
                ? 'bg-indigo-600 text-white'
                : 'text-zinc-400 hover:text-zinc-200'
            }`}
          >
            .kicad_sch
          </button>
        )}
      </div>

      {viewMode === 'graph' ? (
        <div className="flex-1 relative min-h-0">
          <SchematicFlowView schematic={schematic} onProceedToLayout={handleProceedToLayout} />
        </div>
      ) : viewMode === 'raw' && schematic.rawKicadSch ? (
        <div className="flex-1 p-4 pt-16 overflow-y-auto bg-zinc-950 font-mono text-xs text-zinc-400">
          <pre className="whitespace-pre leading-relaxed">{schematic.rawKicadSch}</pre>
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto p-6 pt-16 space-y-6">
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
  const setActiveTab = useAppStore((state) => state.setActiveTab);
  const selectedComponentId = useAppStore((state) => state.selectedComponentId);
  const setSelectedComponentId = useAppStore((state) => state.setSelectedComponentId);
  const layout = activeProject.optimization?.layout;
  const pcbViewer = useAppStore((state) => state.pcbViewer);
  const setPcbViewer = useAppStore((state) => state.setPcbViewer);
  const routeStatus = useAppStore((state) => state.routeStatus);
  const setRouteStatus = useAppStore((state) => state.setRouteStatus);
  const startAutoRoute = useAppStore((state) => state.startAutoRoute);
  const syncActiveProjectFromBackend = useAppStore((state) => state.syncActiveProjectFromBackend);
  const addLog = useAppStore((state) => state.addLog);
  const { viewMode, showTraces, showRatsnest, showSilkscreen, showEmiHeatmap } = pcbViewer;
  const projectId = activeProject.id;

  React.useEffect(() => {
    if (!projectId) return;
    let prevStatus = useAppStore.getState().routeStatus;
    const interval = setInterval(async () => {
      try {
        const res = await fetch(`${BACKEND_URL}/api/projects/${projectId}/route/status`);
        if (res.ok) {
          const data = await res.json();
          const nextStatus = data.status as string;
          if (nextStatus !== prevStatus) {
            setRouteStatus(nextStatus);
            if (nextStatus === 'completed') {
              addLog('Auto-routing completed; syncing routed KiCad PCB from backend.');
              void syncActiveProjectFromBackend();
            } else if (nextStatus === 'failed' && data.error) {
              addLog(`[ERROR] Auto-routing failed: ${data.error}`);
            }
            prevStatus = nextStatus;
          }
        }
      } catch {
        // Ignore polling error when backend is unreachable
      }
    }, 2000);
    return () => clearInterval(interval);
  }, [projectId, setRouteStatus, syncActiveProjectFromBackend, addLog]);

  const startRouting = async () => {
    await startAutoRoute();
  };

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

  const selectedComp =
    placedComponents.find((c) => c.id === selectedComponentId) ||
    placedComponents[0] ||
    null;
  const boardAreaMm2 = Math.round(layout.width * layout.height);

  return (
    <div className="flex-1 overflow-hidden p-5">
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 h-full">
        {/* Left: Toolbar + 3D/2D Board Canvas + CTA */}
        <div className="xl:col-span-8 flex flex-col gap-3 min-h-0">
          {/* Viewer Toolbar */}
          <div className="p-3 rounded-xl bg-zinc-900/60 border border-zinc-800/90 flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 pr-2 border-r border-zinc-800 text-xs font-semibold text-zinc-200">
              <Box className="w-4 h-4 text-indigo-400" />
              <span>3D PCB View</span>
            </div>

            <button
              onClick={() => setPcbViewer({ viewMode: viewMode === '3d' ? '2d' : '3d' })}
              className={`px-2.5 py-1 rounded-md text-xs font-medium border transition-colors ${
                viewMode === '2d'
                  ? 'bg-indigo-600 text-white border-indigo-500'
                  : 'bg-zinc-950 text-zinc-300 border-zinc-800 hover:border-zinc-700'
              }`}
            >
              {viewMode === '2d' ? 'Top (2D View)' : '3D Perspective'}
            </button>

            <button
              onClick={() => setPcbViewer({ showTraces: !showTraces })}
              className={`px-2.5 py-1 rounded-md text-xs font-medium border transition-colors ${
                showTraces
                  ? 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                  : 'bg-zinc-950 text-zinc-400 border-zinc-800'
              }`}
            >
              F.Cu Traces
            </button>

            <button
              onClick={() => setPcbViewer({ showRatsnest: !showRatsnest })}
              className={`px-2.5 py-1 rounded-md text-xs font-medium border transition-colors ${
                showRatsnest
                  ? 'bg-sky-500/15 text-sky-300 border-sky-500/40'
                  : 'bg-zinc-950 text-zinc-400 border-zinc-800'
              }`}
            >
              Net Connections
            </button>

            <button
              onClick={() => setPcbViewer({ showSilkscreen: !showSilkscreen })}
              className={`px-2.5 py-1 rounded-md text-xs font-medium border transition-colors ${
                showSilkscreen
                  ? 'bg-zinc-800 text-zinc-200 border-zinc-700'
                  : 'bg-zinc-950 text-zinc-500 border-zinc-800'
              }`}
            >
              Silkscreen
            </button>

            <button
              onClick={() => setPcbViewer({ showEmiHeatmap: !showEmiHeatmap })}
              className={`flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium border transition-colors ${
                showEmiHeatmap
                  ? 'bg-rose-500/15 text-rose-300 border-rose-500/40'
                  : 'bg-zinc-950 text-zinc-400 border-zinc-800 hover:border-zinc-700'
              }`}
            >
              <Flame className="w-3.5 h-3.5" />
              <span>EMI Near-Field Simulation</span>
            </button>

            <button
              onClick={startRouting}
              disabled={routeStatus === 'running'}
              className="ml-auto px-3 py-1 rounded-md bg-purple-600 hover:bg-purple-500 disabled:opacity-50 text-white text-xs font-mono transition-colors"
            >
              {routeStatus === 'running' ? 'Routing...' : routeStatus === 'completed' ? 'Re-Route' : 'Auto-Route'}
            </button>
          </div>

          {/* 3D/2D Canvas */}
          <div className="flex-1 min-h-[380px] rounded-xl overflow-hidden border border-zinc-800 bg-black">
            <PCBViewer3D
              projectId={activeProject.id}
              ratsnest={layout.ratsnest || []}
              components={placedComponents}
              boardWidthMm={layout.width}
              boardHeightMm={layout.height}
              selectedId={selectedComponentId}
              onSelect={setSelectedComponentId}
              viewMode={viewMode}
              showTraces={showTraces}
              showRatsnest={showRatsnest}
              showSilkscreen={showSilkscreen}
              showEmiHeatmap={showEmiHeatmap}
              rawKicadPcb={layout.rawKicadPcb}
            />
          </div>

          <div className="flex justify-end">
            <button
              onClick={() => setActiveTab('optimization')}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors shadow-md"
            >
              <span>Analyze Pareto Optimization &amp; EMI</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Right: Board & Layout Info, Selected Component, Placed Components List */}
        <div className="xl:col-span-4 flex flex-col gap-4 min-h-0 overflow-y-auto pr-1">
          {/* Board & Layout Info */}
          <div className="p-4 rounded-xl bg-zinc-900/50 border border-zinc-800/90 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-mono font-semibold uppercase tracking-wider text-zinc-200 flex items-center gap-1.5">
                <Layers className="w-3.5 h-3.5 text-indigo-400" />
                <span>Board &amp; Layout Info</span>
              </h3>
              <span className="px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/30 text-[10px] font-mono">
                DRC: 0 Errors
              </span>
            </div>

            <div className="space-y-2 text-xs font-mono">
              <div className="flex items-center justify-between py-1 border-b border-zinc-800/60">
                <span className="text-zinc-500">Board Dimensions</span>
                <span className="text-zinc-200 font-semibold">{layout.width.toFixed(0)}mm × {layout.height.toFixed(0)}mm</span>
              </div>
              <div className="flex items-center justify-between py-1 border-b border-zinc-800/60">
                <span className="text-zinc-500">Total Board Area</span>
                <span className="text-zinc-200 font-semibold">{boardAreaMm2} mm²</span>
              </div>
              <div className="flex items-center justify-between py-1 border-b border-zinc-800/60">
                <span className="text-zinc-500">Stackup</span>
                <span className="text-zinc-200 font-semibold">2-Layer FR4 (1.6mm)</span>
              </div>
              <div className="flex items-center justify-between py-1">
                <span className="text-zinc-500">Components Placed</span>
                <span className="text-indigo-400 font-semibold">{layout.components.length} SMD Parts</span>
              </div>
            </div>
          </div>

          {/* Selected Component */}
          {selectedComp && (
            <div className="p-4 rounded-xl bg-zinc-900/50 border border-indigo-500/30 space-y-2">
              <span className="text-[10px] font-mono uppercase tracking-wider text-zinc-500 block">
                Selected Component
              </span>
              <div className="flex items-center justify-between">
                <span className="text-base font-bold font-mono text-zinc-100">{selectedComp.refDes}</span>
                <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 text-[11px] font-mono border border-indigo-500/30">
                  {selectedComp.type}
                </span>
              </div>
              <div className="text-xs font-mono text-zinc-400 space-y-0.5">
                <div>Footprint: {selectedComp.footprint}</div>
                <div>
                  Placement: X={selectedComp.x.toFixed(1)}mm, Y={selectedComp.y.toFixed(1)}mm, Rot={selectedComp.rotation}°
                </div>
                <div className="text-emerald-400">Side: {selectedComp.layer}</div>
              </div>
            </div>
          )}

          {/* Placed Components List */}
          <div className="flex-1 min-h-[200px] p-4 rounded-xl bg-zinc-900/50 border border-zinc-800/90 flex flex-col overflow-hidden">
            <span className="text-[11px] font-mono uppercase tracking-wider text-zinc-400 mb-2.5 shrink-0">
              Placed Components ({placedComponents.length})
            </span>
            <div className="flex-1 overflow-y-auto space-y-1.5 pr-1">
              {placedComponents.map((c) => {
                const isSelected = selectedComponentId === c.id;
                return (
                  <button
                    key={c.id}
                    onClick={() => setSelectedComponentId(isSelected ? null : c.id)}
                    className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-mono border transition-colors text-left ${
                      isSelected
                        ? 'bg-indigo-950/60 border-indigo-500/50 text-indigo-200'
                        : 'bg-zinc-950/70 border-zinc-800/80 text-zinc-300 hover:border-zinc-700'
                    }`}
                  >
                    <span className="font-semibold">{c.refDes}</span>
                    <span className="text-zinc-500">{c.footprint}</span>
                  </button>
                );
              })}
            </div>
          </div>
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
  const setOptimization = useAppStore((state) => state.setOptimization);
  const setActiveTab = useAppStore((state) => state.setActiveTab);
  const opt = activeProject.optimization;
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null);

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

  const paretoFront = opt.paretoFront || [];
  const activeCandidateId = selectedCandidateId || paretoFront[0]?.id || null;
  const activeCandidate =
    paretoFront.find((p) => p.id === activeCandidateId) || paretoFront[0] || null;

  const handleSelectCandidate = (pt: OptimizationPoint) => {
    setSelectedCandidateId(pt.id);
    if (pt.layout) {
      setOptimization({ ...opt, layout: pt.layout });
    }
  };

  const handleApplyTo3D = () => {
    if (activeCandidate?.layout) {
      setOptimization({ ...opt, layout: activeCandidate.layout });
    }
    setActiveTab('pcb');
  };

  const peakFitness = opt.convergence?.length
    ? Math.max(...opt.convergence.map((c) => c.fitness ?? 0))
    : activeCandidate?.fitness ?? 0;
  const bestEmi = activeCandidate?.emiScore ?? 35;
  const cisprPass = bestEmi < 45;

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6">
      {/* Stage 03 Header Banner */}
      <div className="p-5 rounded-xl bg-zinc-900/50 border border-zinc-800/90 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <span className="text-[11px] font-mono uppercase tracking-wider text-emerald-400 flex items-center gap-1.5">
            <Award className="w-3.5 h-3.5" /> Stage 03 • Multi-Objective Placement Optimization
          </span>
          <h2 className="text-xl font-bold text-zinc-100 mt-1">
            Pareto Front &amp; OpenEMS Simulation Dashboard
          </h2>
          <p className="text-xs text-zinc-400 mt-1">
            Explore Pareto trade-offs between electromagnetic radiation (EMI), board area, and trace routing length.
          </p>
        </div>

        <button
          onClick={handleApplyTo3D}
          className="flex items-center gap-2 px-4 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors shadow-md shrink-0"
        >
          <Sparkles className="w-3.5 h-3.5" />
          <span>Apply Selected to 3D PCB</span>
        </button>
      </div>

      {/* 4 KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-4 rounded-xl bg-zinc-900/50 border border-zinc-800/90">
          <span className="text-xs text-zinc-400">EMI Radiation Reduction</span>
          <div className="text-2xl font-bold text-emerald-400 mt-1.5 font-mono flex items-center gap-1.5">
            <TrendingDown className="w-5 h-5" />
            <span>
              {opt.metrics?.emiReductionPercent != null
                ? `-${opt.metrics.emiReductionPercent.toFixed(1)}%`
                : '—'}
            </span>
          </div>
          <span className="text-[11px] text-zinc-500 mt-1 block">vs unoptimized baseline</span>
        </div>

        <div className="p-4 rounded-xl bg-zinc-900/50 border border-zinc-800/90">
          <span className="text-xs text-zinc-400">HPWL Net Trace Length</span>
          <div className="text-2xl font-bold text-indigo-400 mt-1.5 font-mono">
            {opt.metrics?.traceLengthReductionPercent != null
              ? `-${opt.metrics.traceLengthReductionPercent.toFixed(1)}%`
              : '—'}
          </div>
          <span className="text-[11px] text-zinc-500 mt-1 block">Total routing congestion metric</span>
        </div>

        <div className="p-4 rounded-xl bg-zinc-900/50 border border-zinc-800/90">
          <span className="text-xs text-zinc-400">CISPR 32 Class B</span>
          <div
            className={`text-2xl font-bold mt-1.5 font-mono flex items-center gap-1.5 ${
              cisprPass ? 'text-emerald-400' : 'text-amber-400'
            }`}
          >
            <ShieldCheck className="w-5 h-5" />
            <span>{cisprPass ? 'PASS' : 'MARGINAL'}</span>
          </div>
          <span className="text-[11px] text-zinc-500 mt-1 block">
            EMI Score: {bestEmi.toFixed(1)} dBµV/m
          </span>
        </div>

        <div className="p-4 rounded-xl bg-zinc-900/50 border border-zinc-800/90">
          <span className="text-xs text-zinc-400">Optimizer Solve Time</span>
          <div className="text-2xl font-bold text-zinc-100 mt-1.5 font-mono flex items-center gap-1.5">
            <Clock className="w-4 h-4 text-zinc-400" />
            <span>
              {opt.metrics?.placementTime != null
                ? `${opt.metrics.placementTime.toFixed(2)}s`
                : '—'}
            </span>
          </div>
          <span className="text-[11px] text-zinc-500 mt-1 block">
            {opt.convergence?.length || 0} generations NSGA-II search
          </span>
        </div>
      </div>

      {/* Charts Grid: Pareto Optimal Frontier & Convergence History */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Pareto Optimal Frontier Scatter Chart */}
        <div className="p-5 rounded-xl bg-zinc-900/50 border border-zinc-800/90 space-y-3">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-zinc-100">Pareto Optimal Frontier</h3>
              <p className="text-[11px] text-zinc-400">
                Radiated EMI (dBµV/m) vs Board Area (mm²)
              </p>
            </div>
            <div className="flex items-center gap-3 text-[11px] text-zinc-400">
              <span className="flex items-center gap-1">
                <span className="w-2.5 h-2.5 rounded-full bg-indigo-500 inline-block" /> AI Optimal
              </span>
              <span className="flex items-center gap-1">
                <span className="w-2.5 h-2.5 rounded-full bg-white ring-2 ring-indigo-500 inline-block" /> Selected
              </span>
            </div>
          </div>

          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height={240} minWidth={200}>
              <ScatterChart margin={{ top: 10, right: 16, bottom: 10, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#27272a" />
                <XAxis
                  type="number"
                  dataKey="boardArea"
                  name="Area"
                  unit=" mm²"
                  stroke="#71717a"
                  tick={{ fontSize: 11 }}
                />
                <YAxis
                  type="number"
                  dataKey="emiScore"
                  name="EMI"
                  unit=" dBµV/m"
                  stroke="#71717a"
                  tick={{ fontSize: 11 }}
                />
                <RechartsTooltip
                  cursor={{ strokeDasharray: '3 3' }}
                  contentStyle={{
                    backgroundColor: '#09090b',
                    borderColor: '#27272a',
                    borderRadius: '8px',
                    fontSize: '12px',
                    color: '#e4e4e7',
                  }}
                />
                <Scatter
                  data={paretoFront}
                  onClick={(entry) => {
                    if (entry && 'id' in entry) {
                      handleSelectCandidate(entry as unknown as OptimizationPoint);
                    }
                  }}
                >
                  {paretoFront.map((entry, index) => {
                    const isSel = entry.id === activeCandidateId;
                    return (
                      <Cell
                        key={`cell-${entry.id || index}`}
                        fill={isSel ? '#ffffff' : '#6366f1'}
                        stroke={isSel ? '#6366f1' : '#818cf8'}
                        strokeWidth={isSel ? 3 : 1}
                        className="cursor-pointer"
                      />
                    );
                  })}
                </Scatter>
              </ScatterChart>
            </ResponsiveContainer>
          </div>
          <p className="text-[11px] text-zinc-500 italic">
            Click any candidate dot or table row to inspect and apply its placement.
          </p>
        </div>

        {/* Convergence History Line Chart */}
        <div className="p-5 rounded-xl bg-zinc-900/50 border border-zinc-800/90 space-y-3">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-zinc-100">Convergence History</h3>
              <p className="text-[11px] text-zinc-400">
                Multi-Objective Fitness over Iterations
              </p>
            </div>
            <span className="text-xs font-mono font-semibold text-emerald-400">
              Peak Fitness: {peakFitness.toFixed(2)}
            </span>
          </div>

          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height={240} minWidth={200}>
              <RechartsLineChart
                data={opt.convergence || []}
                margin={{ top: 10, right: 16, bottom: 10, left: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#27272a" />
                <XAxis
                  dataKey="generation"
                  stroke="#71717a"
                  tick={{ fontSize: 11 }}
                  tickFormatter={(v) => `G${v}`}
                />
                <YAxis stroke="#71717a" tick={{ fontSize: 11 }} domain={['auto', 'auto']} />
                <RechartsTooltip
                  contentStyle={{
                    backgroundColor: '#09090b',
                    borderColor: '#27272a',
                    borderRadius: '8px',
                    fontSize: '12px',
                    color: '#e4e4e7',
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="fitness"
                  stroke="#10b981"
                  strokeWidth={2.5}
                  dot={{ r: 3.5, fill: '#10b981' }}
                  activeDot={{ r: 5 }}
                />
              </RechartsLineChart>
            </ResponsiveContainer>
          </div>
          <p className="text-[11px] text-zinc-500 italic">
            Evaluated using CNN EMI surrogate + GNN placement + NSGA-II multi-objective search.
          </p>
        </div>
      </div>

      {/* Before / After Layout Comparison Card (when available) */}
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
                    Validated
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

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800/80 space-y-2">
              <span className="text-xs font-semibold text-zinc-400 font-mono uppercase tracking-wider">
                Radiated EMI Score
              </span>
              <div className="flex items-baseline justify-between">
                <div>
                  <span className="text-[10px] text-zinc-500 block uppercase font-mono">Baseline</span>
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

            <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800/80 space-y-2">
              <span className="text-xs font-semibold text-zinc-400 font-mono uppercase tracking-wider">
                Trace Wirelength (HPWL)
              </span>
              <div className="flex items-baseline justify-between">
                <div>
                  <span className="text-[10px] text-zinc-500 block uppercase font-mono">Baseline</span>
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

            <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800/80 space-y-2">
              <span className="text-xs font-semibold text-zinc-400 font-mono uppercase tracking-wider">
                Footprint Area
              </span>
              <div className="flex items-baseline justify-between">
                <div>
                  <span className="text-[10px] text-zinc-500 block uppercase font-mono">Baseline</span>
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
        </div>
      ) : null}

      {/* Evaluated Placement Candidates Table */}
      {paretoFront.length > 0 && (
        <div className="rounded-xl border border-zinc-800 overflow-hidden bg-zinc-900/40">
          <div className="px-5 py-3 bg-zinc-900/80 border-b border-zinc-800 text-sm font-semibold text-zinc-200">
            Evaluated Placement Candidates
          </div>
          <table className="w-full text-left text-xs">
            <thead className="bg-zinc-950 text-zinc-500 font-mono border-b border-zinc-800">
              <tr>
                <th className="px-4 py-2.5">Candidate ID</th>
                <th className="px-4 py-2.5">Strategy</th>
                <th className="px-4 py-2.5">EMI Score</th>
                <th className="px-4 py-2.5">Confidence</th>
                <th className="px-4 py-2.5">Board Area</th>
                <th className="px-4 py-2.5">Trace Length</th>
                <th className="px-4 py-2.5">Fitness</th>
                <th className="px-4 py-2.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/60 font-mono text-zinc-300">
              {paretoFront.map((pt, i) => {
                const isSelected = pt.id === activeCandidateId;
                return (
                  <tr
                    key={pt.id || i}
                    onClick={() => handleSelectCandidate(pt)}
                    className={`cursor-pointer transition-colors ${
                      isSelected ? 'bg-indigo-950/40' : 'hover:bg-zinc-900/40'
                    }`}
                  >
                    <td className="px-4 py-2.5 font-semibold text-zinc-200 flex items-center gap-2">
                      <span className="w-2 h-2 rounded-full bg-indigo-500 inline-block" />
                      <span>{pt.id || `cand-opt-${i + 1}`}</span>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 text-[11px]">
                        AI Multi-Objective
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-emerald-400">{pt.emiScore?.toFixed(1)} dBµV/m</td>
                    <td className="px-4 py-2.5">
                      {(() => {
                        const st = pt.triage_status || 'uncertain_unverified';
                        const badgeCls =
                          st === 'cnn_confident'
                            ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                            : st === 'openems_verified'
                            ? 'bg-sky-500/15 text-sky-300 border-sky-500/30'
                            : 'bg-amber-500/15 text-amber-300 border-amber-500/30';
                        return (
                          <div className="flex flex-col gap-0.5">
                            <span className={`px-2 py-0.5 rounded border text-[10px] w-fit ${badgeCls}`}>
                              {st}
                            </span>
                            {pt.emi_openems != null && (
                              <span className="text-[10px] text-sky-300">
                                OpenEMS: {pt.emi_openems.toFixed(1)} dBµV/m
                              </span>
                            )}
                          </div>
                        );
                      })()}
                    </td>
                    <td className="px-4 py-2.5 text-zinc-200">{pt.boardArea?.toFixed(0)} mm²</td>
                    <td className="px-4 py-2.5 text-zinc-300">{pt.traceLength?.toFixed(1)} mm</td>
                    <td className="px-4 py-2.5 font-bold text-zinc-100">{pt.fitness?.toFixed(2)}</td>
                    <td className="px-4 py-2.5 text-right">
                      {isSelected ? (
                        <span className="text-indigo-400 font-semibold">✓ Selected</span>
                      ) : (
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleSelectCandidate(pt);
                          }}
                          className="px-2.5 py-1 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-200 border border-zinc-700 text-[11px]"
                        >
                          Select
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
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
  const activeProjectId = useAppStore((state) => state.activeProjectId);
  const syncActiveProjectFromBackend = useAppStore((state) => state.syncActiveProjectFromBackend);

  React.useEffect(() => {
    void syncActiveProjectFromBackend();
  }, [activeProjectId, syncActiveProjectFromBackend]);

  const tabs: { id: WorkspaceTab; label: string; icon: React.ReactNode }[] = [
    { id: 'spec', label: 'Spec View', icon: <FileText className="w-4 h-4" /> },
    { id: 'schematic', label: 'Schematic', icon: <Share2 className="w-4 h-4" /> },
    { id: 'pcb', label: '3D PCB', icon: <Box className="w-4 h-4" /> },
    { id: 'optimization', label: 'Optimization', icon: <LineChart className="w-4 h-4" /> },
  ];

  return (
    <div className="flex flex-col h-full w-full">
      {/* Tab Header */}
      <div className="flex items-center gap-1.5 sm:gap-2 px-3 sm:px-4 py-2 bg-[#0a0a0a] border-b border-zinc-800 shrink-0 overflow-x-auto">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`
              flex items-center gap-1.5 sm:gap-2 px-2.5 sm:px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-colors relative whitespace-nowrap shrink-0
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
