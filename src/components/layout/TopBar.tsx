"use client";

import React from 'react';
import { useAppStore, useActiveProject } from '@/lib/store';
import { Settings, Download, Cpu, FileJson, Image as ImageIcon, Plus, Trash2 } from 'lucide-react';
import { PipelineStage, StageStatus } from '@/lib/types';

export function TopBar() {
  const activeProject = useActiveProject();
  const projects = useAppStore(state => state.projects);
  const setActiveProject = useAppStore(state => state.setActiveProject);
  const createProject = useAppStore(state => state.createProject);
  const deleteProject = useAppStore(state => state.deleteProject);

  const handleCreateProject = () => {
    const name = `Project ${projects.length + 1}`;
    createProject(name);
  };

  const StatusIcon = ({ status }: { status: StageStatus }) => {
    switch (status) {
      case 'done':
        return <div className="w-2.5 h-2.5 rounded-full bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.5)]" />;
      case 'running':
        return <div className="w-2.5 h-2.5 rounded-full bg-amber-500 animate-pulse shadow-[0_0_8px_rgba(245,158,11,0.5)]" />;
      case 'error':
        return <div className="w-2.5 h-2.5 rounded-full bg-red-500 shadow-[0_0_8px_rgba(239,68,68,0.5)]" />;
      default:
        return <div className="w-2.5 h-2.5 rounded-full bg-zinc-700" />;
    }
  };

  const StageIndicator = ({ stage, label, num }: { stage: PipelineStage, label: string, num: string }) => {
    const status = activeProject.stageStatuses[stage];
    const isCurrent = activeProject.currentStage === stage;
    
    return (
      <div className={`flex items-center gap-2 px-3 py-1.5 rounded-md text-sm transition-colors ${isCurrent ? 'bg-zinc-800/80 text-zinc-100' : 'text-zinc-400'}`}>
        <span className="font-mono text-xs opacity-50">{num}</span>
        <span>{label}</span>
        <StatusIcon status={status} />
      </div>
    );
  };

  return (
    <header className="h-14 border-b border-zinc-800 bg-zinc-950 flex items-center justify-between px-4 shrink-0">
      {/* Left: Logo & Project Selector */}
      <div className="flex items-center gap-6">
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center">
            <Cpu className="w-5 h-5 text-white" />
          </div>
          <span className="font-serif font-bold text-lg text-zinc-100 tracking-wide">NL2PCB</span>
        </div>

        <div className="h-6 w-px bg-zinc-800" />

        <div className="flex items-center gap-2">
          <select 
            className="bg-transparent text-sm font-medium text-zinc-200 border-none outline-none cursor-pointer focus:ring-0"
            value={activeProject.id}
            onChange={(e) => setActiveProject(e.target.value)}
          >
            {projects.map(p => (
              <option key={p.id} value={p.id} className="bg-zinc-900">{p.name}</option>
            ))}
          </select>
          <button onClick={handleCreateProject} className="p-1 hover:bg-zinc-800 rounded text-zinc-400 hover:text-zinc-200" title="New Project">
            <Plus className="w-4 h-4" />
          </button>
          <button onClick={() => deleteProject(activeProject.id)} className="p-1 hover:bg-red-500/20 hover:text-red-400 rounded text-zinc-500 transition-colors" title="Delete Project">
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Center: Pipeline Tracker */}
      <div className="flex items-center gap-1 bg-zinc-900/50 p-1 rounded-lg border border-zinc-800/50">
        <StageIndicator stage="nlu" label="NL Understanding" num="01" />
        <div className="w-4 h-px bg-zinc-800" />
        <StageIndicator stage="schematic" label="Schematic Synthesis" num="02" />
        <div className="w-4 h-px bg-zinc-800" />
        <StageIndicator stage="layout" label="Layout Optimization" num="03" />
      </div>

      {/* Right: Export & Settings */}
      <div className="flex items-center gap-3">
        <div className="group relative">
          <button className="flex items-center gap-2 px-3 py-1.5 text-sm bg-zinc-800 hover:bg-zinc-700 text-zinc-200 rounded-md transition-colors border border-zinc-700">
            <Download className="w-4 h-4" />
            <span>Export</span>
          </button>
          
          <div className="absolute right-0 top-full mt-1 w-48 py-1 rounded-md bg-zinc-800 border border-zinc-700 shadow-xl opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all z-50">
            <button className="w-full text-left px-4 py-2 text-sm text-zinc-300 hover:bg-zinc-700 hover:text-white flex items-center gap-2">
              <FileJson className="w-4 h-4" /> .kicad_sch
            </button>
            <button className="w-full text-left px-4 py-2 text-sm text-zinc-300 hover:bg-zinc-700 hover:text-white flex items-center gap-2">
              <FileJson className="w-4 h-4" /> .kicad_pcb
            </button>
            <button className="w-full text-left px-4 py-2 text-sm text-zinc-300 hover:bg-zinc-700 hover:text-white flex items-center gap-2">
              <FileJson className="w-4 h-4" /> spec.json
            </button>
            <button className="w-full text-left px-4 py-2 text-sm text-zinc-300 hover:bg-zinc-700 hover:text-white flex items-center gap-2">
              <ImageIcon className="w-4 h-4" /> snapshot.png
            </button>
          </div>
        </div>

        <div className="w-px h-6 bg-zinc-800" />

        <button className="p-2 text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800 rounded-md transition-colors">
          <Settings className="w-5 h-5" />
        </button>
      </div>
    </header>
  );
}
