"use client";

import React, { useRef, useEffect } from 'react';
import { useAppStore, useActiveProject } from '@/lib/store';
import { Terminal, ChevronUp, ChevronDown, Clock, Activity } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

export function StatusBar() {
  const isLogsOpen = useAppStore((state) => state.isLogsOpen);
  const setLogsOpen = useAppStore((state) => state.setLogsOpen);
  const activeProject = useActiveProject();
  const currentStep = useAppStore((state) => state.stageStep[activeProject.currentStage]);
  const currentProgress = useAppStore((state) => state.stageProgress[activeProject.currentStage]);
  const logsContainerRef = useRef<HTMLDivElement>(null);

  const stageLabels = {
    nlu: 'Natural Language Understanding',
    schematic: 'Schematic Synthesis',
    layout: 'Layout Optimization',
  };

  const currentLabel = stageLabels[activeProject.currentStage];
  const currentStatus = activeProject.stageStatuses[activeProject.currentStage];

  // Auto-scroll logs when drawer is open
  useEffect(() => {
    if (isLogsOpen && logsContainerRef.current) {
      logsContainerRef.current.scrollTop = logsContainerRef.current.scrollHeight;
    }
  }, [activeProject.logs, isLogsOpen]);

  return (
    <div className="flex flex-col border-t border-zinc-800 bg-zinc-950 shrink-0 z-10 relative select-none">
      <AnimatePresence>
        {isLogsOpen && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 260, opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="border-b border-zinc-800 bg-zinc-900/95 overflow-hidden flex flex-col backdrop-blur-md"
          >
            <div className="flex items-center justify-between px-4 py-2 border-b border-zinc-800/80 bg-zinc-950/70 text-xs text-zinc-400">
              <span className="font-mono flex items-center gap-2 text-zinc-300">
                <Terminal className="w-3.5 h-3.5 text-indigo-400" />
                <span>Backend Orchestration System Logs</span>
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400">
                  {activeProject.logs.length} entries
                </span>
              </span>
              <button
                onClick={() => setLogsOpen(false)}
                className="hover:text-zinc-200 text-xs"
              >
                Close
              </button>
            </div>
            <div
              ref={logsContainerRef}
              className="flex-1 p-4 font-mono text-[11px] text-zinc-400 overflow-y-auto space-y-1 scroll-smooth"
            >
              {activeProject.logs.length === 0 ? (
                <div className="text-zinc-600 italic">No execution logs available.</div>
              ) : (
                activeProject.logs.map((log, i) => {
                  const isError = log.includes('[ERROR]');
                  const isSuccess = log.includes('[INFO]') || log.includes('completed');
                  return (
                    <div
                      key={i}
                      className={`px-2 py-0.5 rounded hover:bg-zinc-800/60 leading-relaxed font-mono ${
                        isError
                          ? 'text-red-400 bg-red-950/20'
                          : isSuccess
                          ? 'text-emerald-300/90'
                          : 'hover:text-zinc-200'
                      }`}
                    >
                      {log}
                    </div>
                  );
                })
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="h-8 px-4 flex items-center justify-between text-xs text-zinc-500">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <span className="flex items-center gap-1.5">
              {currentStatus === 'running' && (
                <div className="w-2 h-2 rounded-full bg-amber-500 animate-pulse shadow-[0_0_6px_rgba(245,158,11,0.6)]" />
              )}
              {currentStatus === 'done' && (
                <div className="w-2 h-2 rounded-full bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.6)]" />
              )}
              {currentStatus === 'error' && (
                <div className="w-2 h-2 rounded-full bg-red-500 shadow-[0_0_6px_rgba(239,68,68,0.7)] animate-pulse" />
              )}
              {currentStatus === 'pending' && (
                <div className="w-2 h-2 rounded-full bg-zinc-600" />
              )}
              <span className={currentStatus === 'running' ? 'text-amber-400 font-medium' : ''}>
                {currentLabel} ({currentStatus})
              </span>
              {currentStatus === 'running' && currentStep && (
                <span className="text-zinc-400 font-mono text-[11px]">
                  — {currentStep} ({Math.round(currentProgress * 100)}%)
                </span>
              )}
            </span>
          </div>

          <div className="w-px h-3 bg-zinc-800" />

          <div className="flex items-center gap-1.5 font-mono text-zinc-500 text-[11px]">
            <Activity className="w-3 h-3 text-zinc-600" />
            <span>Backend: Ready</span>
          </div>
        </div>

        <button
          onClick={() => setLogsOpen(!isLogsOpen)}
          className="flex items-center gap-1.5 hover:text-zinc-300 transition-colors bg-zinc-900/50 hover:bg-zinc-800 px-2.5 py-1 rounded text-xs border border-transparent hover:border-zinc-700"
        >
          <Terminal className="w-3 h-3 text-indigo-400" />
          <span>Logs ({activeProject.logs.length})</span>
          {isLogsOpen ? <ChevronDown className="w-3 h-3" /> : <ChevronUp className="w-3 h-3" />}
        </button>
      </div>
    </div>
  );
}
