"use client";

import React from 'react';
import { useAppStore, useActiveProject } from '@/lib/store';
import { Terminal, ChevronUp, ChevronDown, Clock } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

export function StatusBar() {
  const isLogsOpen = useAppStore(state => state.isLogsOpen);
  const setLogsOpen = useAppStore(state => state.setLogsOpen);
  const activeProject = useActiveProject();

  const stageLabels = {
    nlu: 'Natural Language Understanding',
    schematic: 'Schematic Synthesis',
    layout: 'Layout Optimization',
  };

  const currentLabel = stageLabels[activeProject.currentStage];
  const currentStatus = activeProject.stageStatuses[activeProject.currentStage];

  return (
    <div className="flex flex-col border-t border-zinc-800 bg-zinc-950 shrink-0 z-10 relative">
      <AnimatePresence>
        {isLogsOpen && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 250, opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="border-b border-zinc-800 bg-zinc-900 overflow-hidden flex flex-col"
          >
            <div className="flex items-center justify-between px-4 py-2 border-b border-zinc-800/50 bg-zinc-950/50 text-xs text-zinc-400">
              <span className="font-mono flex items-center gap-2">
                <Terminal className="w-3 h-3" /> System Logs
              </span>
              <button 
                onClick={() => setLogsOpen(false)}
                className="hover:text-zinc-200"
              >
                Close
              </button>
            </div>
            <div className="flex-1 p-4 font-mono text-xs text-zinc-400 overflow-y-auto space-y-1">
              {activeProject.logs.length === 0 ? (
                <div className="text-zinc-600 italic">No logs available.</div>
              ) : (
                activeProject.logs.map((log, i) => (
                  <div key={i} className="hover:text-zinc-300 hover:bg-zinc-800/50 px-2 py-0.5 rounded">
                    {log}
                  </div>
                ))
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
                <div className="w-2 h-2 rounded-full bg-amber-500 animate-pulse shadow-[0_0_4px_rgba(245,158,11,0.5)]" />
              )}
              {currentStatus === 'done' && (
                <div className="w-2 h-2 rounded-full bg-emerald-500 shadow-[0_0_4px_rgba(16,185,129,0.5)]" />
              )}
              {currentStatus === 'error' && (
                <div className="w-2 h-2 rounded-full bg-red-500 shadow-[0_0_4px_rgba(239,68,68,0.5)]" />
              )}
              {currentStatus === 'pending' && (
                <div className="w-2 h-2 rounded-full bg-zinc-600" />
              )}
              <span className={currentStatus === 'running' ? 'text-amber-500 font-medium' : ''}>
                {currentLabel} ({currentStatus})
              </span>
            </span>
          </div>

          <div className="w-px h-3 bg-zinc-800" />

          <div className="flex items-center gap-1.5 font-mono">
            <Clock className="w-3 h-3" />
            <span>00:00:00</span> {/* Placeholder for elapsed time */}
          </div>
        </div>

        <button 
          onClick={() => setLogsOpen(!isLogsOpen)}
          className="flex items-center gap-1.5 hover:text-zinc-300 transition-colors bg-zinc-900/50 px-2 py-1 rounded"
        >
          <Terminal className="w-3 h-3" />
          <span>Logs</span>
          {isLogsOpen ? <ChevronDown className="w-3 h-3" /> : <ChevronUp className="w-3 h-3" />}
        </button>
      </div>
    </div>
  );
}
