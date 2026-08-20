"use client";

import React from 'react';
import { useAppStore, WorkspaceTab } from '@/lib/store';
import { FileText, Share2, Box, LineChart } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

// Placeholder components for the tabs
const SpecViewPlaceholder = () => (
  <div className="flex-1 flex items-center justify-center text-zinc-500">Spec View (Coming Soon)</div>
);
const SchematicViewPlaceholder = () => (
  <div className="flex-1 flex items-center justify-center text-zinc-500">Schematic View (Coming Soon)</div>
);
const PcbViewerPlaceholder = () => (
  <div className="flex-1 flex items-center justify-center text-zinc-500">3D PCB Viewer (Coming Soon)</div>
);
const OptimizationPlaceholder = () => (
  <div className="flex-1 flex items-center justify-center text-zinc-500">Optimization Dashboard (Coming Soon)</div>
);

export function Workspace() {
  const activeTab = useAppStore(state => state.activeTab);
  const setActiveTab = useAppStore(state => state.setActiveTab);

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
        {tabs.map(tab => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`
              flex items-center gap-2 px-3 py-1.5 rounded-md text-sm font-medium transition-colors relative
              ${activeTab === tab.id ? 'text-zinc-100' : 'text-zinc-500 hover:text-zinc-300 hover:bg-zinc-900'}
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
            {activeTab === 'spec' && <SpecViewPlaceholder />}
            {activeTab === 'schematic' && <SchematicViewPlaceholder />}
            {activeTab === 'pcb' && <PcbViewerPlaceholder />}
            {activeTab === 'optimization' && <OptimizationPlaceholder />}
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}
