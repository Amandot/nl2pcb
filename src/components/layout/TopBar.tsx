"use client";

import React, { useState, useRef, useEffect } from 'react';
import { useAppStore, useActiveProject } from '@/lib/store';
import {
  Settings,
  Download,
  Cpu,
  FileJson,
  Image as ImageIcon,
  Plus,
  Trash2,
  Play,
  RotateCcw,
  Sparkles,
  ChevronDown,
  Loader2,
} from 'lucide-react';
import { PipelineStage, StageStatus } from '@/lib/types';
import { exportProject, ExportFormat } from '@/lib/api/mockClient';

const REFERENCE_EXAMPLES = [
  {
    id: 'buck',
    name: '12V-to-5V Buck Converter',
    badge: 'Synchronous DC-DC',
    desc: 'Step-down switching regulator (12V in, 5V out @ 2.5A, 500kHz)',
  },
  {
    id: 'boost',
    name: '5V-to-12V Boost Converter',
    badge: 'Step-Up DC-DC',
    desc: 'Step-up power converter (5V in, 12V out @ 1.2A, 800kHz)',
  },
  {
    id: 'ldo',
    name: '5V-to-3.3V LDO Regulator',
    badge: 'Low-Dropout Linear',
    desc: 'Clean low-noise power rail (5V in, 3.3V out @ 0.8A)',
  },
  {
    id: 'opamp_filter',
    name: 'Op-Amp Sallen-Key Filter',
    badge: 'Active Analog LPF',
    desc: '2nd-order active low-pass filter (fc = 10kHz, Butterworth Q=0.707)',
  },
  {
    id: 'mcu_board',
    name: 'RP2040 MCU Dev Board',
    badge: 'Minimalist Microcontroller',
    desc: 'Dual-core ARM Cortex-M0+ (12MHz crystal, USB-C, decoupling)',
  },
];

function StatusIcon({
  status,
  progress,
}: {
  status: StageStatus;
  progress: number;
}) {
  switch (status) {
    case 'done':
      return (
        <div className="w-2 h-2 rounded-full bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.6)]" />
      );
    case 'running':
      return (
        <div className="flex items-center gap-1">
          <Loader2 className="w-3 h-3 text-amber-400 animate-spin" />
          <span className="text-[10px] font-mono text-amber-400">
            {Math.round(progress * 100)}%
          </span>
        </div>
      );
    case 'error':
      return (
        <div className="w-2 h-2 rounded-full bg-red-500 shadow-[0_0_8px_rgba(239,68,68,0.7)] animate-pulse" />
      );
    default:
      return <div className="w-2 h-2 rounded-full bg-zinc-600" />;
  }
}

function StageIndicator({
  stage,
  label,
  num,
  status,
  isCurrent,
  progress,
  step,
  onRunStage,
}: {
  stage: PipelineStage;
  label: string;
  num: string;
  status: StageStatus;
  isCurrent: boolean;
  progress: number;
  step: string;
  onRunStage: (stage: PipelineStage) => void;
}) {
  const handleStageClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (status !== 'running') {
      onRunStage(stage);
    }
  };

  return (
    <button
      onClick={handleStageClick}
      title={`${label}: ${status.toUpperCase()}${step ? ` (${step})` : ''}. Click to run.`}
      className={`group flex items-center gap-2 px-2.5 py-1 rounded-md text-xs transition-all ${
        isCurrent
          ? 'bg-zinc-800 text-zinc-100 shadow-sm'
          : 'text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800/50'
      } ${status === 'error' ? 'border border-red-500/40 bg-red-950/20' : ''}`}
    >
      <span className="font-mono text-[10px] opacity-60">{num}</span>
      <span className="font-medium whitespace-nowrap">{label}</span>
      <StatusIcon status={status} progress={progress} />
      {status === 'error' && (
        <span className="flex items-center text-[10px] text-red-400 gap-0.5 hover:underline font-mono">
          <RotateCcw className="w-2.5 h-2.5" /> Retry
        </span>
      )}
    </button>
  );
}

export function TopBar() {
  const activeProject = useActiveProject();
  const projects = useAppStore((state) => state.projects);
  const setActiveProject = useAppStore((state) => state.setActiveProject);
  const createProject = useAppStore((state) => state.createProject);
  const deleteProject = useAppStore((state) => state.deleteProject);
  const runStage = useAppStore((state) => state.runStage);
  const runAllStages = useAppStore((state) => state.runAllStages);
  const loadExampleProject = useAppStore((state) => state.loadExampleProject);
  const stageProgress = useAppStore((state) => state.stageProgress);
  const stageStep = useAppStore((state) => state.stageStep);

  const [isExampleMenuOpen, setIsExampleMenuOpen] = useState(false);
  const [isExportMenuOpen, setIsExportMenuOpen] = useState(false);
  const [loadingExampleId, setLoadingExampleId] = useState<string | null>(null);
  const [isExporting, setIsExporting] = useState<string | null>(null);

  const exampleMenuRef = useRef<HTMLDivElement>(null);
  const exportMenuRef = useRef<HTMLDivElement>(null);

  // Close dropdowns on outside click
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (
        exampleMenuRef.current &&
        !exampleMenuRef.current.contains(event.target as Node)
      ) {
        setIsExampleMenuOpen(false);
      }
      if (
        exportMenuRef.current &&
        !exportMenuRef.current.contains(event.target as Node)
      ) {
        setIsExportMenuOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleCreateProject = () => {
    const name = `Project ${projects.length + 1}`;
    createProject(name);
  };

  const handleLoadExample = async (exampleId: string) => {
    setLoadingExampleId(exampleId);
    try {
      await loadExampleProject(exampleId);
      setIsExampleMenuOpen(false);
    } finally {
      setLoadingExampleId(null);
    }
  };

  const handleExportDownload = async (format: ExportFormat) => {
    setIsExporting(format);
    try {
      const blob = await exportProject(format, activeProject.id, activeProject);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      const ext =
        format === 'kicad_sch'
          ? 'kicad_sch'
          : format === 'kicad_pcb'
          ? 'kicad_pcb'
          : format === 'png'
          ? 'png'
          : 'json';
      a.download = `${activeProject.name.toLowerCase().replace(/\s+/g, '_')}.${ext}`;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);
      setIsExportMenuOpen(false);
    } catch (err: unknown) {
      console.error('Export download failed:', err);
    } finally {
      setIsExporting(null);
    }
  };

  const isAnyStageRunning = Object.values(activeProject.stageStatuses).some(
    (s) => s === 'running'
  );

  return (
    <header className="min-h-14 border-b border-zinc-800 bg-zinc-950 flex flex-wrap items-center justify-between gap-2 px-3 sm:px-4 py-1.5 shrink-0 select-none z-30">
      {/* Left: Logo & Project Selector */}
      <div className="flex items-center gap-2 sm:gap-3 min-w-0">
        <div className="flex items-center gap-2 shrink-0">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center shadow-md">
            <Cpu className="w-5 h-5 text-white" />
          </div>
          <span className="font-sans font-bold text-base sm:text-lg text-zinc-100 tracking-wide hidden sm:inline">
            NL2PCB
          </span>
        </div>

        <div className="h-5 w-px bg-zinc-800 hidden sm:block shrink-0" />

        {/* Project Selector */}
        <div className="flex items-center gap-1 min-w-0">
          <select
            className="bg-zinc-900 text-xs font-medium text-zinc-200 border border-zinc-800 rounded px-2 py-1.5 outline-none cursor-pointer hover:border-zinc-700 transition-colors max-w-[130px] sm:max-w-[180px] xl:max-w-[220px] truncate"
            value={activeProject.id}
            onChange={(e) => setActiveProject(e.target.value)}
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id} className="bg-zinc-900 text-zinc-200">
                {p.name}
              </option>
            ))}
          </select>
          <button
            onClick={handleCreateProject}
            className="p-1.5 hover:bg-zinc-800 rounded text-zinc-400 hover:text-zinc-200 transition-colors border border-transparent hover:border-zinc-700"
            title="New Project"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={() => deleteProject(activeProject.id)}
            className="p-1.5 hover:bg-red-500/20 hover:text-red-400 rounded text-zinc-500 transition-colors"
            title="Delete Project"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Load Example Menu (Phase 8 Requirement 3) */}
        <div className="relative shrink-0" ref={exampleMenuRef}>
          <button
            onClick={() => setIsExampleMenuOpen(!isExampleMenuOpen)}
            className="flex items-center gap-1.5 px-2 sm:px-2.5 py-1.5 text-xs font-medium bg-zinc-900 hover:bg-zinc-800 text-indigo-300 hover:text-indigo-200 rounded-md border border-indigo-500/30 transition-colors shadow-sm whitespace-nowrap"
          >
            <Sparkles className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
            <span className="hidden md:inline">Load Example</span>
            <span className="md:hidden">Examples</span>
            <ChevronDown className="w-3 h-3 opacity-70 shrink-0" />
          </button>

          {isExampleMenuOpen && (
            <div className="absolute left-0 top-full mt-1.5 w-72 rounded-lg bg-zinc-900 border border-zinc-700/80 shadow-2xl py-1 z-50 divide-y divide-zinc-800">
              <div className="px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Reference Circuits (Validated)
              </div>
              <div className="py-1">
                {REFERENCE_EXAMPLES.map((ex) => {
                  const isSelected = activeProject.name === ex.name;
                  const isLoadingThis = loadingExampleId === ex.id;
                  return (
                    <button
                      key={ex.id}
                      onClick={() => handleLoadExample(ex.id)}
                      disabled={isLoadingThis}
                      className={`w-full text-left px-3 py-2 text-xs flex flex-col gap-0.5 hover:bg-zinc-800 transition-colors ${
                        isSelected ? 'bg-indigo-950/40 text-indigo-200' : 'text-zinc-300'
                      }`}
                    >
                      <div className="flex items-center justify-between w-full">
                        <span className="font-medium flex items-center gap-1.5">
                          {ex.name}
                          {isLoadingThis && (
                            <Loader2 className="w-3 h-3 animate-spin text-indigo-400" />
                          )}
                        </span>
                        <span className="text-[10px] px-1.5 py-0.2 rounded bg-zinc-800 text-zinc-400 font-mono">
                          {ex.badge}
                        </span>
                      </div>
                      <p className="text-[11px] text-zinc-500 leading-snug">
                        {ex.desc}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Center: Live Pipeline Tracker (Phase 8 Requirement 2) */}
      <div className="order-3 xl:order-none w-full xl:w-auto flex items-center justify-center gap-1 sm:gap-1.5 bg-zinc-900/70 p-1 rounded-lg border border-zinc-800/80 shadow-inner overflow-x-auto">
        <StageIndicator
          stage="nlu"
          label="NLU Spec"
          num="01"
          status={activeProject.stageStatuses.nlu}
          isCurrent={activeProject.currentStage === 'nlu'}
          progress={stageProgress.nlu || 0}
          step={stageStep.nlu || ''}
          onRunStage={runStage}
        />
        <div className="w-3 h-px bg-zinc-800" />
        <StageIndicator
          stage="schematic"
          label="Schematic"
          num="02"
          status={activeProject.stageStatuses.schematic}
          isCurrent={activeProject.currentStage === 'schematic'}
          progress={stageProgress.schematic || 0}
          step={stageStep.schematic || ''}
          onRunStage={runStage}
        />
        <div className="w-3 h-px bg-zinc-800" />
        <StageIndicator
          stage="layout"
          label="Layout & EMI"
          num="03"
          status={activeProject.stageStatuses.layout}
          isCurrent={activeProject.currentStage === 'layout'}
          progress={stageProgress.layout || 0}
          step={stageStep.layout || ''}
          onRunStage={runStage}
        />

        <div className="w-px h-5 bg-zinc-800 mx-0.5" />

        <button
          onClick={() => runAllStages()}
          disabled={isAnyStageRunning}
          title="Run Full Pipeline (NLU → Schematic → Layout)"
          className="flex items-center gap-1 px-2.5 py-1 text-xs font-medium bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400 hover:text-emerald-300 border border-emerald-500/30 rounded-md transition-colors disabled:opacity-40"
        >
          {isAnyStageRunning ? (
            <>
              <Loader2 className="w-3 h-3 animate-spin" />
              <span>Running...</span>
            </>
          ) : (
            <>
              <Play className="w-3 h-3 fill-current" />
              <span>Run All</span>
            </>
          )}
        </button>
      </div>

      {/* Right: Export & Settings */}
      <div className="flex items-center gap-2 sm:gap-3 shrink-0">
        <div className="relative" ref={exportMenuRef}>
          <button
            onClick={() => setIsExportMenuOpen(!isExportMenuOpen)}
            className="flex items-center gap-1.5 sm:gap-2 px-2.5 sm:px-3 py-1.5 text-xs font-medium bg-zinc-800 hover:bg-zinc-700 text-zinc-200 rounded-md transition-colors border border-zinc-700 whitespace-nowrap"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Export</span>
            <ChevronDown className="w-3 h-3 opacity-60" />
          </button>

          {isExportMenuOpen && (
            <div className="absolute right-0 top-full mt-1.5 w-48 py-1 rounded-md bg-zinc-900 border border-zinc-700 shadow-xl z-50 divide-y divide-zinc-800">
              <button
                onClick={() => handleExportDownload('kicad_sch')}
                disabled={isExporting !== null}
                className="w-full text-left px-4 py-2 text-xs text-zinc-300 hover:bg-zinc-800 hover:text-white flex items-center justify-between"
              >
                <div className="flex items-center gap-2">
                  <FileJson className="w-3.5 h-3.5 text-indigo-400" />
                  <span>.kicad_sch</span>
                </div>
                {isExporting === 'kicad_sch' && (
                  <Loader2 className="w-3 h-3 animate-spin text-zinc-400" />
                )}
              </button>

              <button
                onClick={() => handleExportDownload('kicad_pcb')}
                disabled={isExporting !== null}
                className="w-full text-left px-4 py-2 text-xs text-zinc-300 hover:bg-zinc-800 hover:text-white flex items-center justify-between"
              >
                <div className="flex items-center gap-2">
                  <FileJson className="w-3.5 h-3.5 text-emerald-400" />
                  <span>.kicad_pcb</span>
                </div>
                {isExporting === 'kicad_pcb' && (
                  <Loader2 className="w-3 h-3 animate-spin text-zinc-400" />
                )}
              </button>

              <button
                onClick={() => handleExportDownload('json')}
                disabled={isExporting !== null}
                className="w-full text-left px-4 py-2 text-xs text-zinc-300 hover:bg-zinc-800 hover:text-white flex items-center justify-between"
              >
                <div className="flex items-center gap-2">
                  <FileJson className="w-3.5 h-3.5 text-amber-400" />
                  <span>spec.json</span>
                </div>
                {isExporting === 'json' && (
                  <Loader2 className="w-3 h-3 animate-spin text-zinc-400" />
                )}
              </button>

              <button
                onClick={() => handleExportDownload('png')}
                disabled={isExporting !== null}
                className="w-full text-left px-4 py-2 text-xs text-zinc-300 hover:bg-zinc-800 hover:text-white flex items-center justify-between"
              >
                <div className="flex items-center gap-2">
                  <ImageIcon className="w-3.5 h-3.5 text-purple-400" />
                  <span>snapshot.png</span>
                </div>
                {isExporting === 'png' && (
                  <Loader2 className="w-3 h-3 animate-spin text-zinc-400" />
                )}
              </button>
            </div>
          )}
        </div>

        <div className="w-px h-5 bg-zinc-800" />

        <button
          className="p-2 text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800 rounded-md transition-colors"
          title="Project Settings"
        >
          <Settings className="w-4 h-4" />
        </button>
      </div>
    </header>
  );
}
