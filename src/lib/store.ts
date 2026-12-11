import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import {
  ProjectState,
  PipelineStage,
  StageStatus,
  CircuitSpec,
  SchematicGraph,
  SchematicNode,
  OptimizationData,
  PCBComponent3D,
} from './types';
import {
  spawnStageJob,
  streamJob,
  loadExample as apiLoadExample,
  updateProject as apiUpdateProject,
  createProject as apiCreateProject,
  deleteProject as apiDeleteProject,
  getProject as apiGetProject,
  cancelJob as apiCancelJob,
  BACKEND_URL,
} from './api/mockClient';

function syncProjectToBackend(project: ProjectState | undefined, updates: Partial<ProjectState>) {
  if (!project) return;
  void (async () => {
    try {
      await apiUpdateProject(project.id, updates);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : '';
      if (msg.toLowerCase().includes('not found') || msg.includes('404')) {
        try {
          await apiCreateProject(project.name, project.id);
          await apiUpdateProject(project.id, updates);
        } catch {
          // Backend unreachable or offline
        }
      }
    }
  })();
}

export type WorkspaceTab = 'spec' | 'schematic' | 'pcb' | 'optimization';

export interface PcbViewerState {
  viewMode: '3d' | '2d';
  showTraces: boolean;
  showRatsnest: boolean;
  showSilkscreen: boolean;
  showEmiHeatmap: boolean;
}

export interface OptimizationRunOptions {
  generations: number;
  popSize: number;
  seed: number;
}

export interface PipelineError {
  id: string;
  stage: PipelineStage;
  title: string;
  message: string;
  suggestedFix?: string;
  timestamp: string;
  retryable: boolean;
}

interface AppState {
  // UI State
  activeTab: WorkspaceTab;
  setActiveTab: (tab: WorkspaceTab) => void;
  selectedComponentId: string | null;
  setSelectedComponentId: (id: string | null) => void;
  isLogsOpen: boolean;
  setLogsOpen: (isOpen: boolean) => void;
  pcbViewer: PcbViewerState;
  setPcbViewer: (patch: Partial<PcbViewerState>) => void;
  routeStatus: string;
  setRouteStatus: (status: string) => void;
  startAutoRoute: () => Promise<{ success: boolean; status: string; message: string }>;

  // Real-time Pipeline Progress & Tracking
  stageProgress: Record<PipelineStage, number>;
  stageStep: Record<PipelineStage, string>;
  setStageProgress: (stage: PipelineStage, progress: number, step?: string) => void;
  optimizationOptions: OptimizationRunOptions;
  setOptimizationOptions: (patch: Partial<OptimizationRunOptions>) => void;

  // Error States & Chat-surfaced Notifications
  pipelineErrors: PipelineError[];
  addPipelineError: (error: Omit<PipelineError, 'id' | 'timestamp'>) => void;
  dismissPipelineError: (id: string) => void;
  clearPipelineErrors: () => void;

  // Projects State
  projects: ProjectState[];
  activeProjectId: string | null;

  // Actions
  createProject: (name: string) => string;
  setActiveProject: (id: string) => void;
  deleteProject: (id: string) => void;

  // Active Project Mutations
  renameProject: (name: string) => void;
  setSpec: (spec: CircuitSpec) => void;
  updateSpec: (patch: Partial<CircuitSpec>) => void;
  setSchematic: (schematic: SchematicGraph) => void;
  updateSchematicNode: (
    idOrLabel: string,
    patch: Partial<Pick<SchematicNode, 'label' | 'value' | 'footprint' | 'tolerance' | 'type'>>
  ) => { success: boolean; node?: SchematicNode; error?: string };
  setOptimization: (optimization: OptimizationData) => void;
  updatePcbComponent: (
    refOrId: string,
    patch: Partial<Pick<PCBComponent3D, 'x' | 'y' | 'rotation' | 'side' | 'footprint' | 'type'>>
  ) => { success: boolean; component?: PCBComponent3D; error?: string };
  addPcbComponent: (
    component: Omit<PCBComponent3D, 'id'> & { id?: string }
  ) => { success: boolean; component?: PCBComponent3D; error?: string };
  removePcbComponent: (refOrId: string) => { success: boolean; removedRefDes?: string; error?: string };
  resizePcbBoard: (
    width: number,
    height: number
  ) => { success: boolean; width?: number; height?: number; error?: string };
  selectParetoCandidate: (pointId: string) => { success: boolean; pointId?: string; error?: string };
  setPipelineStage: (stage: PipelineStage) => void;
  setStageStatus: (stage: PipelineStage, status: StageStatus) => void;
  addLog: (message: string) => void;

  // Real Backend Execution & Loading
  runStage: (
    stage: PipelineStage,
    targetProjectId?: string,
    options?: Partial<OptimizationRunOptions>
  ) => Promise<void>;
  cancelStage: (stage: PipelineStage, targetProjectId?: string) => Promise<void>;
  runAllStages: (
    targetProjectId?: string,
    options?: Partial<OptimizationRunOptions>
  ) => Promise<void>;
  loadExampleProject: (exampleId: string) => Promise<void>;
  syncActiveProjectFromBackend: () => Promise<void>;

  // Idempotent chat tool tracking (session-level)
  hasProcessedToolCall: (toolCallId: string) => boolean;
  markToolCallProcessed: (toolCallId: string) => void;
}

const createEmptyProject = (id: string, name: string): ProjectState => ({
  id,
  name,
  spec: null,
  schematic: null,
  optimization: null,
  currentStage: 'nlu',
  stageStatuses: {
    nlu: 'pending',
    schematic: 'pending',
    layout: 'pending',
  },
  logs: [],
});

function categorizePipelineError(
  stage: PipelineStage,
  rawError: string
): { title: string; message: string; suggestedFix?: string } {
  const err = rawError.toLowerCase();

  if (err.includes('ambiguous') || err.includes('under-confident') || err.includes('confidence')) {
    return {
      title: 'NLP Ambiguity Detected',
      message:
        'The natural language prompt lacks critical operating parameters. Key parameters like input voltage, output voltage, or target current could not be inferred with confidence.',
      suggestedFix:
        'Try specifying explicit ratings, e.g.: "Design a 12V to 5V 2A buck converter switching at 500kHz".',
    };
  }

  if (err.includes('synthesis template missing') || err.includes('template') || err.includes('unknown topology')) {
    return {
      title: 'Synthesis Template Missing',
      message: `Schematic synthesis template could not be located for this circuit topology. The requested topology does not exist in backend/templates.`,
      suggestedFix:
        'Select or specify one of the supported reference topologies: Buck, Boost, LDO, Op-Amp Filter, or MCU Dev Board.',
    };
  }

  if (err.includes('diverged') || err.includes('clearance') || err.includes('overlap') || err.includes('drc')) {
    return {
      title: 'Optimization Diverged',
      message:
        'NSGA-II multi-objective optimizer failed to resolve physical clearances or diverged due to extreme component crowding within board margins.',
      suggestedFix:
        'Increase target board dimensions or run with relaxed clearance constraints.',
    };
  }

  return {
    title: `${stage.toUpperCase()} Stage Failed`,
    message: rawError || 'An unexpected error occurred during pipeline execution.',
    suggestedFix: 'Review the system logs drawer below or retry the stage.',
  };
}

export const useAppStore = create<AppState>()(
  persist(
    (set, get) => {
      const inFlightStages = new Set<string>();
      const processedToolCalls = new Set<string>();
      const activeJobCleanups = new Map<string, { jobId: string; cleanup: () => void; cancelResolve?: () => void }>();
      return ({
      activeTab: 'spec',
      setActiveTab: (tab) => set({ activeTab: tab }),

      selectedComponentId: null,
      setSelectedComponentId: (id) => set({ selectedComponentId: id }),

      isLogsOpen: false,
      setLogsOpen: (isOpen) => set({ isLogsOpen: isOpen }),

      pcbViewer: {
        viewMode: '3d',
        showTraces: true,
        showRatsnest: true,
        showSilkscreen: true,
        showEmiHeatmap: false,
      },
      setPcbViewer: (patch) =>
        set((state) => ({
          pcbViewer: { ...state.pcbViewer, ...patch },
        })),

      routeStatus: 'none',
      setRouteStatus: (status) => set({ routeStatus: status }),

      startAutoRoute: async () => {
        const state = get();
        const projectId = state.activeProjectId;
        if (!projectId) {
          return { success: false, status: 'error', message: 'No active project.' };
        }
        try {
          set({ routeStatus: 'running' });
          state.addLog(`Started backend auto-routing for project ${projectId}...`);
          const res = await fetch(`${BACKEND_URL}/api/projects/${projectId}/route`, { method: 'POST' });
          if (!res.ok) {
            const text = await res.text();
            set({ routeStatus: 'failed' });
            state.addLog(`[ERROR] Auto-route failed: ${text || res.statusText}`);
            return { success: false, status: 'failed', message: text || res.statusText };
          }
          return { success: true, status: 'running', message: 'Auto-routing started.' };
        } catch (err: unknown) {
          const message = err instanceof Error ? err.message : 'Backend unreachable';
          set({ routeStatus: 'failed' });
          state.addLog(`[ERROR] Auto-route failed: ${message}`);
          return { success: false, status: 'failed', message };
        }
      },

      stageProgress: {
        nlu: 0,
        schematic: 0,
        layout: 0,
      },
      stageStep: {
        nlu: 'Ready',
        schematic: 'Ready',
        layout: 'Ready',
      },

      setStageProgress: (stage, progress, step) =>
        set((state) => ({
          stageProgress: { ...state.stageProgress, [stage]: progress },
          stageStep: step
            ? { ...state.stageStep, [stage]: step }
            : state.stageStep,
        })),

      optimizationOptions: {
        generations: 10,
        popSize: 16,
        seed: 42,
      },
      setOptimizationOptions: (patch) =>
        set((state) => ({
          optimizationOptions: {
            generations:
              patch.generations !== undefined
                ? Math.max(1, Math.min(200, Math.round(patch.generations)))
                : state.optimizationOptions.generations,
            popSize:
              patch.popSize !== undefined
                ? Math.max(4, Math.min(200, Math.round(patch.popSize)))
                : state.optimizationOptions.popSize,
            seed:
              patch.seed !== undefined && Number.isFinite(patch.seed)
                ? Math.round(patch.seed)
                : state.optimizationOptions.seed,
          },
        })),

      pipelineErrors: [],
      addPipelineError: (error) =>
        set((state) => ({
          pipelineErrors: [
            ...state.pipelineErrors,
            {
              ...error,
              id: crypto.randomUUID(),
              timestamp: new Date().toLocaleTimeString(),
            },
          ],
        })),
      dismissPipelineError: (id) =>
        set((state) => ({
          pipelineErrors: state.pipelineErrors.filter((e) => e.id !== id),
        })),
      clearPipelineErrors: () => set({ pipelineErrors: [] }),

      projects: [createEmptyProject('default-project', 'Untitled Project')],
      activeProjectId: 'default-project',

      createProject: (name: string) => {
        const id = crypto.randomUUID();
        const newProject = createEmptyProject(id, name);
        set((state) => ({
          projects: [...state.projects, newProject],
          activeProjectId: id,
          pipelineErrors: [],
          stageProgress: { nlu: 0, schematic: 0, layout: 0 },
          stageStep: { nlu: 'Ready', schematic: 'Ready', layout: 'Ready' },
        }));
        void apiCreateProject(name, id).catch(() => {});
        return id;
      },

      setActiveProject: (id: string) => {
        set({ activeProjectId: id, pipelineErrors: [], routeStatus: 'none' });
      },

      deleteProject: (id: string) => {
        (['nlu', 'schematic', 'layout'] as PipelineStage[]).forEach((st) => {
          const key = `${id}:${st}`;
          const entry = activeJobCleanups.get(key);
          if (entry) {
            entry.cleanup();
            entry.cancelResolve?.();
            activeJobCleanups.delete(key);
            inFlightStages.delete(key);
            void apiCancelJob(entry.jobId).catch(() => {});
          }
        });
        set((state) => {
          const newProjects = state.projects.filter((p) => p.id !== id);
          if (newProjects.length === 0) {
            const newId = crypto.randomUUID();
            newProjects.push(createEmptyProject(newId, 'Untitled Project'));
          }
          return {
            projects: newProjects,
            activeProjectId:
              state.activeProjectId === id
                ? newProjects[0].id
                : state.activeProjectId,
            pipelineErrors: [],
          };
        });
        void apiDeleteProject(id).catch(() => {});
      },

      renameProject: (name) => {
        set((state) => ({
          projects: state.projects.map((p) =>
            p.id === state.activeProjectId ? { ...p, name } : p
          ),
        }));
        const active = get().projects.find((p) => p.id === get().activeProjectId);
        syncProjectToBackend(active, { name });
      },

      setSpec: (spec) => {
        set((state) => ({
          projects: state.projects.map((p) =>
            p.id === state.activeProjectId ? { ...p, spec } : p
          ),
        }));
        const active = get().projects.find((p) => p.id === get().activeProjectId);
        syncProjectToBackend(active, { spec });
      },

      updateSpec: (patch) => {
        set((state) => ({
          projects: state.projects.map((p) => {
            if (p.id !== state.activeProjectId) return p;
            const currentSpec: CircuitSpec = p.spec ?? {
              topology: 'buck',
              vin: '',
              vout: '',
              current: '',
              frequency: '',
              constraints: [],
              packagePreferences: [],
            };
            return { ...p, spec: { ...currentSpec, ...patch } };
          }),
        }));
        const active = get().projects.find((p) => p.id === get().activeProjectId);
        if (active?.spec) {
          syncProjectToBackend(active, { spec: active.spec });
        }
      },

      setSchematic: (schematic) => {
        set((state) => ({
          projects: state.projects.map((p) =>
            p.id === state.activeProjectId ? { ...p, schematic } : p
          ),
        }));
        const active = get().projects.find((p) => p.id === get().activeProjectId);
        syncProjectToBackend(active, { schematic });
      },

      updateSchematicNode: (idOrLabel, patch) => {
        const state = get();
        const active = state.projects.find((p) => p.id === state.activeProjectId);
        if (!active?.schematic) {
          return { success: false, error: 'No schematic is currently loaded.' };
        }
        const target = idOrLabel.trim().toLowerCase();
        const idx = active.schematic.nodes.findIndex(
          (n) => n.id.toLowerCase() === target || n.label.toLowerCase() === target
        );
        if (idx === -1) {
          return { success: false, error: `Schematic node '${idOrLabel}' not found.` };
        }
        const updatedNode: SchematicNode = { ...active.schematic.nodes[idx], ...patch };
        const updatedNodes = [...active.schematic.nodes];
        updatedNodes[idx] = updatedNode;
        set((s) => ({
          projects: s.projects.map((p) =>
            p.id === s.activeProjectId && p.schematic
              ? { ...p, schematic: { ...p.schematic, nodes: updatedNodes } }
              : p
          ),
        }));
        state.addLog(`Edited schematic component ${updatedNode.label} (${updatedNode.id}).`);
        const updatedProject = get().projects.find((p) => p.id === get().activeProjectId);
        if (updatedProject?.schematic) {
          syncProjectToBackend(updatedProject, { schematic: updatedProject.schematic });
        }
        return { success: true, node: updatedNode };
      },

      setOptimization: (optimization) => {
        set((state) => ({
          routeStatus: 'none',
          projects: state.projects.map((p) =>
            p.id === state.activeProjectId ? { ...p, optimization } : p
          ),
        }));
        const active = get().projects.find((p) => p.id === get().activeProjectId);
        syncProjectToBackend(active, { optimization });
      },

      updatePcbComponent: (refOrId, patch) => {
        const state = get();
        const active = state.projects.find((p) => p.id === state.activeProjectId);
        const layout = active?.optimization?.layout;
        if (!active?.optimization || !layout) {
          return { success: false, error: 'No PCB layout is currently loaded.' };
        }
        const target = refOrId.trim().toLowerCase();
        const idx = layout.components.findIndex(
          (c) => c.id.toLowerCase() === target || c.refDes.toLowerCase() === target
        );
        if (idx === -1) {
          return { success: false, error: `PCB component '${refOrId}' not found.` };
        }
        const existing = layout.components[idx];
        const nextX = patch.x !== undefined ? Math.max(0, Math.min(layout.width, patch.x)) : existing.x;
        const nextY = patch.y !== undefined ? Math.max(0, Math.min(layout.height, patch.y)) : existing.y;
        const nextRot = patch.rotation !== undefined ? ((patch.rotation % 360) + 360) % 360 : existing.rotation;
        const updatedComp: PCBComponent3D = {
          ...existing,
          ...patch,
          x: nextX,
          y: nextY,
          rotation: nextRot,
        };
        const updatedComponents = [...layout.components];
        updatedComponents[idx] = updatedComp;
        set((s) => ({
          selectedComponentId: updatedComp.id,
          routeStatus: 'none',
          projects: s.projects.map((p) =>
            p.id === s.activeProjectId && p.optimization
              ? {
                  ...p,
                  optimization: {
                    ...p.optimization,
                    layout: { ...p.optimization.layout, components: updatedComponents, rawKicadPcb: undefined },
                  },
                }
              : p
          ),
        }));
        state.addLog(
          `Updated PCB component ${updatedComp.refDes}: X=${updatedComp.x}mm, Y=${updatedComp.y}mm, Rot=${updatedComp.rotation}°, Side=${updatedComp.side}`
        );
        const updatedProject = get().projects.find((p) => p.id === get().activeProjectId);
        if (updatedProject?.optimization) {
          syncProjectToBackend(updatedProject, { optimization: updatedProject.optimization });
        }
        return { success: true, component: updatedComp };
      },

      addPcbComponent: (component) => {
        const state = get();
        const active = state.projects.find((p) => p.id === state.activeProjectId);
        const layout = active?.optimization?.layout;
        if (!active?.optimization || !layout) {
          return { success: false, error: 'No PCB layout is currently loaded.' };
        }
        const duplicate = layout.components.some(
          (c) => c.refDes.toLowerCase() === component.refDes.toLowerCase()
        );
        if (duplicate) {
          return { success: false, error: `Component '${component.refDes}' already exists on the board.` };
        }
        const newComp: PCBComponent3D = {
          ...component,
          id: component.id || component.refDes,
          x: Math.max(0, Math.min(layout.width, component.x)),
          y: Math.max(0, Math.min(layout.height, component.y)),
          rotation: ((component.rotation % 360) + 360) % 360,
        };
        set((s) => ({
          selectedComponentId: newComp.id,
          routeStatus: 'none',
          projects: s.projects.map((p) =>
            p.id === s.activeProjectId && p.optimization
              ? {
                  ...p,
                  optimization: {
                    ...p.optimization,
                    layout: {
                      ...p.optimization.layout,
                      components: [...p.optimization.layout.components, newComp],
                      rawKicadPcb: undefined,
                    },
                  },
                }
              : p
          ),
        }));
        state.addLog(`Added PCB component ${newComp.refDes} (${newComp.footprint}) at (${newComp.x}, ${newComp.y})mm.`);
        const updatedProject = get().projects.find((p) => p.id === get().activeProjectId);
        if (updatedProject?.optimization) {
          syncProjectToBackend(updatedProject, { optimization: updatedProject.optimization });
        }
        return { success: true, component: newComp };
      },

      removePcbComponent: (refOrId) => {
        const state = get();
        const active = state.projects.find((p) => p.id === state.activeProjectId);
        const layout = active?.optimization?.layout;
        if (!active?.optimization || !layout) {
          return { success: false, error: 'No PCB layout is currently loaded.' };
        }
        const target = refOrId.trim().toLowerCase();
        const found = layout.components.find(
          (c) => c.id.toLowerCase() === target || c.refDes.toLowerCase() === target
        );
        if (!found) {
          return { success: false, error: `PCB component '${refOrId}' not found.` };
        }
        set((s) => ({
          selectedComponentId: s.selectedComponentId === found.id ? null : s.selectedComponentId,
          routeStatus: 'none',
          projects: s.projects.map((p) =>
            p.id === s.activeProjectId && p.optimization
              ? {
                  ...p,
                  optimization: {
                    ...p.optimization,
                    layout: {
                      ...p.optimization.layout,
                      components: p.optimization.layout.components.filter((c) => c.id !== found.id),
                      ratsnest: p.optimization.layout.ratsnest?.filter(
                        (r) =>
                          r.fromRefDes.toLowerCase() !== found.refDes.toLowerCase() &&
                          r.toRefDes.toLowerCase() !== found.refDes.toLowerCase()
                      ),
                      rawKicadPcb: undefined,
                    },
                  },
                }
              : p
          ),
        }));
        state.addLog(`Removed PCB component ${found.refDes} from board.`);
        const updatedProject = get().projects.find((p) => p.id === get().activeProjectId);
        if (updatedProject?.optimization) {
          syncProjectToBackend(updatedProject, { optimization: updatedProject.optimization });
        }
        return { success: true, removedRefDes: found.refDes };
      },

      resizePcbBoard: (width, height) => {
        const state = get();
        const active = state.projects.find((p) => p.id === state.activeProjectId);
        const layout = active?.optimization?.layout;
        if (!active?.optimization || !layout) {
          return { success: false, error: 'No PCB layout is currently loaded.' };
        }
        if (width < 10 || height < 10 || width > 500 || height > 500) {
          return { success: false, error: 'Board dimensions must be between 10mm and 500mm.' };
        }
        set((s) => ({
          routeStatus: 'none',
          projects: s.projects.map((p) =>
            p.id === s.activeProjectId && p.optimization
              ? {
                  ...p,
                  optimization: {
                    ...p.optimization,
                    layout: { ...p.optimization.layout, width, height, rawKicadPcb: undefined },
                  },
                }
              : p
          ),
        }));
        state.addLog(`Resized PCB board to ${width}mm × ${height}mm.`);
        const updatedProject = get().projects.find((p) => p.id === get().activeProjectId);
        if (updatedProject?.optimization) {
          syncProjectToBackend(updatedProject, { optimization: updatedProject.optimization });
        }
        return { success: true, width, height };
      },

      selectParetoCandidate: (pointId) => {
        const state = get();
        const active = state.projects.find((p) => p.id === state.activeProjectId);
        const opt = active?.optimization;
        if (!opt || !opt.paretoFront?.length) {
          return { success: false, error: 'No Pareto optimization candidates available.' };
        }
        const point = opt.paretoFront.find((pt) => pt.id === pointId);
        if (!point) {
          return { success: false, error: `Pareto candidate '${pointId}' not found.` };
        }
        set((s) => ({
          routeStatus: 'none',
          projects: s.projects.map((p) =>
            p.id === s.activeProjectId && p.optimization
              ? {
                  ...p,
                  optimization: {
                    ...p.optimization,
                    layout: { ...point.layout, rawKicadPcb: undefined },
                  },
                }
              : p
          ),
        }));
        state.addLog(`Switched active PCB layout to Pareto candidate ${pointId}.`);
        const updatedProject = get().projects.find((p) => p.id === get().activeProjectId);
        if (updatedProject?.optimization) {
          syncProjectToBackend(updatedProject, { optimization: updatedProject.optimization });
        }
        return { success: true, pointId };
      },

      setPipelineStage: (stage) =>
        set((state) => ({
          projects: state.projects.map((p) =>
            p.id === state.activeProjectId
              ? { ...p, currentStage: stage }
              : p
          ),
        })),

      setStageStatus: (stage, status) =>
        set((state) => ({
          projects: state.projects.map((p) =>
            p.id === state.activeProjectId
              ? {
                  ...p,
                  stageStatuses: { ...p.stageStatuses, [stage]: status },
                }
              : p
          ),
        })),

      addLog: (message) =>
        set((state) => {
          const timestamp = new Date().toISOString();
          const logEntry = `[${timestamp}] ${message}`;
          return {
            projects: state.projects.map((p) =>
              p.id === state.activeProjectId
                ? { ...p, logs: [...p.logs, logEntry] }
                : p
            ),
          };
        }),

      // =====================================================================
      // Real Job Execution with WebSocket Streaming & Fallback Polling
      // =====================================================================

      runStage: async (
        stage: PipelineStage,
        targetProjectId?: string,
        options?: Partial<OptimizationRunOptions>
      ) => {
        const state = get();
        const projectId = targetProjectId ?? state.activeProjectId;
        const targetProject = state.projects.find((p) => p.id === projectId);
        if (!targetProject || !projectId) return;

        const lockKey = `${projectId}:${stage}`;
        if (inFlightStages.has(lockKey)) {
          return;
        }
        inFlightStages.add(lockKey);

        const previousStage = targetProject.currentStage;
        const previousStatus = targetProject.stageStatuses[stage];
        const runOpts: OptimizationRunOptions = {
          generations: options?.generations ?? state.optimizationOptions.generations,
          popSize: options?.popSize ?? state.optimizationOptions.popSize,
          seed: options?.seed ?? state.optimizationOptions.seed,
        };

        const updateTargetProject = (updater: (p: ProjectState) => ProjectState) => {
          set((s) => ({
            projects: s.projects.map((p) => (p.id === projectId ? updater(p) : p)),
          }));
        };

        // Dismiss existing error for this stage
        set((s) => ({
          pipelineErrors: s.pipelineErrors.filter((e) => e.stage !== stage),
        }));

        updateTargetProject((p) => ({
          ...p,
          currentStage: stage,
          stageStatuses: { ...p.stageStatuses, [stage]: 'running' },
          logs: [...p.logs, `[${new Date().toISOString()}] Dispatched ${stage.toUpperCase()} job to backend.`],
        }));
        if (state.activeProjectId === projectId) {
          state.setStageProgress(stage, 0.05, 'Starting worker...');
        }

        try {
          const jobResponse = await spawnStageJob(stage, {
            project_id: projectId,
            spec: targetProject.spec || undefined,
            generations: runOpts.generations,
            pop_size: runOpts.popSize,
            seed: runOpts.seed,
          });

          const jobId = jobResponse.job_id;

          await new Promise<void>((resolve, reject) => {
            const handleCancelled = () => {
              activeJobCleanups.delete(lockKey);
              updateTargetProject((p) => ({
                ...p,
                currentStage: previousStage,
                stageStatuses: { ...p.stageStatuses, [stage]: previousStatus },
                logs: [...p.logs, `[${new Date().toISOString()}] ${stage.toUpperCase()} stage cancelled.`],
              }));
              if (get().activeProjectId === projectId) {
                get().setStageProgress(stage, 0, 'Cancelled');
              }
              resolve();
            };

            const cleanup = streamJob(jobId, {
              onStatus: ({ progress, step }) => {
                if (get().activeProjectId === projectId) {
                  get().setStageProgress(stage, progress, step);
                }
              },
              onLog: (log) => {
                updateTargetProject((p) => ({
                  ...p,
                  logs: [...p.logs, `[${new Date().toISOString()}] ${log}`],
                }));
              },
              onConvergence: (point) => {
                updateTargetProject((p) =>
                  p.optimization
                    ? {
                        ...p,
                        optimization: {
                          ...p.optimization,
                          convergence: [...p.optimization.convergence, point],
                        },
                      }
                    : p
                );
              },
              onParetoFront: (points) => {
                updateTargetProject((p) => {
                  if (!p.optimization) return p;
                  const existingById = new Map(
                    (p.optimization.paretoFront || []).map((pt) => [pt.id, pt])
                  );
                  const merged = points.map((pt) => ({
                    ...pt,
                    layout: pt.layout ?? existingById.get(pt.id)?.layout ?? p.optimization!.layout,
                  }));
                  return {
                    ...p,
                    optimization: {
                      ...p.optimization,
                      paretoFront: merged,
                    },
                  };
                });
              },
              onComplete: (result) => {
                cleanup();
                const curState = get();
                const isStillActive = curState.activeProjectId === projectId;
                if (isStillActive) {
                  curState.setStageProgress(stage, 1.0, 'Complete');
                }

                updateTargetProject((p) => {
                  let next = {
                    ...p,
                    stageStatuses: { ...p.stageStatuses, [stage]: 'done' as StageStatus },
                    logs: [...p.logs, `[${new Date().toISOString()}] ${stage.toUpperCase()} stage completed successfully.`],
                  };
                  if (stage === 'nlu' && result && 'spec' in result && result.spec) {
                    next = { ...next, spec: result.spec };
                  } else if (stage === 'schematic' && result && 'graph' in result && result.graph) {
                    next = { ...next, schematic: result.graph };
                  } else if (stage === 'layout' && result && 'layout' in result) {
                    next = { ...next, optimization: result };
                  }
                  return next;
                });

                if (isStillActive) {
                  if (stage === 'nlu' && result && 'spec' in result && result.spec) {
                    curState.setActiveTab('spec');
                  } else if (stage === 'schematic' && result && 'graph' in result && result.graph) {
                    curState.setActiveTab('schematic');
                  } else if (stage === 'layout' && result && 'layout' in result) {
                    set({ routeStatus: 'none' });
                    curState.setActiveTab('optimization');
                  }
                }
                resolve();
              },
              onError: (errMessage) => {
                cleanup();
                activeJobCleanups.delete(lockKey);
                const curState = get();
                updateTargetProject((p) => ({
                  ...p,
                  currentStage: previousStage,
                  stageStatuses: { ...p.stageStatuses, [stage]: 'error' as StageStatus },
                  logs: [...p.logs, `[${new Date().toISOString()}] [ERROR] ${stage.toUpperCase()} failed: ${errMessage}`],
                }));
                if (curState.activeProjectId === projectId) {
                  curState.setStageProgress(stage, 0, 'Failed');
                  const parsed = categorizePipelineError(stage, errMessage);
                  curState.addPipelineError({
                    stage,
                    title: parsed.title,
                    message: parsed.message,
                    suggestedFix: parsed.suggestedFix,
                    retryable: true,
                  });
                }
                reject(new Error(errMessage));
              },
              onCancelled: () => {
                cleanup();
                handleCancelled();
              },
            });

            activeJobCleanups.set(lockKey, {
              jobId,
              cleanup,
              cancelResolve: handleCancelled,
            });
          });
        } catch (err: unknown) {
          const curState = get();
          updateTargetProject((p) => ({
            ...p,
            currentStage: previousStage,
            stageStatuses: { ...p.stageStatuses, [stage]: 'error' as StageStatus },
          }));
          if (curState.activeProjectId === projectId) {
            curState.setStageProgress(stage, 0, 'Failed');
            const msg = err instanceof Error ? err.message : 'Connection error';
            const parsed = categorizePipelineError(stage, msg);
            curState.addPipelineError({
              stage,
              title: parsed.title,
              message: parsed.message,
              suggestedFix: parsed.suggestedFix,
              retryable: true,
            });
          }
          throw err;
        } finally {
          activeJobCleanups.delete(lockKey);
          inFlightStages.delete(lockKey);
        }
      },

      cancelStage: async (stage: PipelineStage, targetProjectId?: string) => {
        const projectId = targetProjectId ?? get().activeProjectId;
        if (!projectId) return;
        const lockKey = `${projectId}:${stage}`;
        const entry = activeJobCleanups.get(lockKey);
        if (entry) {
          entry.cleanup();
          entry.cancelResolve?.();
          activeJobCleanups.delete(lockKey);
          inFlightStages.delete(lockKey);
          try {
            await apiCancelJob(entry.jobId);
          } catch {
            // Backend job may have already completed
          }
        }
      },

      runAllStages: async (
        targetProjectId?: string,
        options?: Partial<OptimizationRunOptions>
      ) => {
        const state = get();
        const projectId = targetProjectId ?? state.activeProjectId ?? undefined;
        const activeProject = state.projects.find((p) => p.id === projectId);
        const hasConfiguredSpec = Boolean(
          activeProject?.spec &&
            activeProject.spec.topology &&
            activeProject.stageStatuses.nlu === 'done'
        );
        const stages: PipelineStage[] = hasConfiguredSpec
          ? ['schematic', 'layout']
          : ['nlu', 'schematic', 'layout'];
        for (const stage of stages) {
          try {
            await get().runStage(stage, projectId, options);
          } catch {
            // Stop pipeline on error
            break;
          }
        }
      },

      // =====================================================================
      // 5 Reference Circuits Loading
      // =====================================================================

      loadExampleProject: async (exampleId: string) => {
        const state = get();
        const activeId = state.activeProjectId;
        try {
          state.addLog(`Loading validated reference circuit '${exampleId}' from backend...`);
          const loadedProject = await apiLoadExample(exampleId, activeId || undefined);

          set((s) => ({
            routeStatus: 'none',
            projects: s.projects.map((p) =>
              p.id === loadedProject.id ? loadedProject : p
            ),
            activeProjectId: loadedProject.id,
            pipelineErrors: [],
            stageProgress: { nlu: 1, schematic: 1, layout: 1 },
            stageStep: { nlu: 'Complete', schematic: 'Complete', layout: 'Complete' },
            activeTab: 'optimization',
          }));

          get().addLog(`Successfully loaded reference circuit: ${loadedProject.name}`);
        } catch (err: unknown) {
          const msg = err instanceof Error ? err.message : `Could not fetch reference circuit '${exampleId}' from backend.`;
          get().addLog(`[ERROR] Failed to load example '${exampleId}': ${msg}`);
          get().addPipelineError({
            stage: 'layout',
            title: 'Failed to Load Example',
            message: msg,
            retryable: true,
          });
        }
      },

      syncActiveProjectFromBackend: async () => {
        const state = get();
        const activeId = state.activeProjectId;
        if (!activeId) return;
        try {
          const remote = await apiGetProject(activeId);
          set((s) => ({
            projects: s.projects.map((p) => (p.id === activeId ? { ...p, ...remote } : p)),
          }));
        } catch (err: unknown) {
          const msg = err instanceof Error ? err.message : '';
          if (msg.toLowerCase().includes('not found') || msg.includes('404')) {
            const local = get().projects.find((p) => p.id === activeId);
            if (local) {
              syncProjectToBackend(local, {
                name: local.name,
                spec: local.spec ?? undefined,
                schematic: local.schematic ?? undefined,
                optimization: local.optimization ?? undefined,
                currentStage: local.currentStage,
                stageStatuses: local.stageStatuses,
                logs: local.logs,
              });
            }
          }
        }
      },

      hasProcessedToolCall: (toolCallId: string) => processedToolCalls.has(toolCallId),
      markToolCallProcessed: (toolCallId: string) => {
        processedToolCalls.add(toolCallId);
      },
    });
    },
    {
      name: 'nl2pcb-storage',
      version: 2,
      migrate: (persistedState: unknown): Record<string, unknown> => {
        const raw =
          persistedState && typeof persistedState === 'object'
            ? (persistedState as Record<string, unknown>)
            : {};

        const rawProjects = Array.isArray(raw.projects) ? raw.projects : [];
        const validProjects: ProjectState[] = rawProjects
          .filter((p): p is Record<string, unknown> => Boolean(p && typeof p === 'object' && typeof (p as Record<string, unknown>).id === 'string'))
          .map((p) => {
            const statuses =
              p.stageStatuses && typeof p.stageStatuses === 'object'
                ? (p.stageStatuses as Record<string, StageStatus>)
                : {};
            return {
              id: String(p.id),
              name: typeof p.name === 'string' && p.name ? p.name : 'Untitled Project',
              spec: (p.spec as CircuitSpec | null) ?? null,
              schematic: (p.schematic as SchematicGraph | null) ?? null,
              optimization: (p.optimization as OptimizationData | null) ?? null,
              currentStage:
                p.currentStage === 'nlu' || p.currentStage === 'schematic' || p.currentStage === 'layout'
                  ? p.currentStage
                  : 'nlu',
              stageStatuses: {
                nlu: statuses.nlu === 'done' || statuses.nlu === 'error' ? statuses.nlu : 'pending',
                schematic: statuses.schematic === 'done' || statuses.schematic === 'error' ? statuses.schematic : 'pending',
                layout: statuses.layout === 'done' || statuses.layout === 'error' ? statuses.layout : 'pending',
              },
              logs: Array.isArray(p.logs) ? p.logs.filter((l): l is string => typeof l === 'string') : [],
            };
          });

        if (validProjects.length === 0) {
          validProjects.push(createEmptyProject('default-project', 'Untitled Project'));
        }

        const activeId =
          typeof raw.activeProjectId === 'string' &&
          validProjects.some((p) => p.id === raw.activeProjectId)
            ? raw.activeProjectId
            : validProjects[0].id;

        const rawViewer =
          raw.pcbViewer && typeof raw.pcbViewer === 'object'
            ? (raw.pcbViewer as Record<string, unknown>)
            : {};

        const rawOpts =
          raw.optimizationOptions && typeof raw.optimizationOptions === 'object'
            ? (raw.optimizationOptions as Record<string, unknown>)
            : {};

        return {
          ...raw,
          projects: validProjects,
          activeProjectId: activeId,
          activeTab:
            raw.activeTab === 'spec' ||
            raw.activeTab === 'schematic' ||
            raw.activeTab === 'pcb' ||
            raw.activeTab === 'optimization'
              ? raw.activeTab
              : 'spec',
          pcbViewer: {
            viewMode: rawViewer.viewMode === '2d' ? '2d' : '3d',
            showTraces: typeof rawViewer.showTraces === 'boolean' ? rawViewer.showTraces : true,
            showRatsnest: typeof rawViewer.showRatsnest === 'boolean' ? rawViewer.showRatsnest : true,
            showSilkscreen: typeof rawViewer.showSilkscreen === 'boolean' ? rawViewer.showSilkscreen : true,
            showEmiHeatmap: typeof rawViewer.showEmiHeatmap === 'boolean' ? rawViewer.showEmiHeatmap : false,
          },
          optimizationOptions: {
            generations: typeof rawOpts.generations === 'number' && rawOpts.generations >= 1 ? rawOpts.generations : 10,
            popSize: typeof rawOpts.popSize === 'number' && rawOpts.popSize >= 4 ? rawOpts.popSize : 16,
            seed: typeof rawOpts.seed === 'number' && Number.isFinite(rawOpts.seed) ? rawOpts.seed : 42,
          },
        };
      },
      onRehydrateStorage: () => (state) => {
        if (!state) return;
        state.projects = state.projects.map((p) => {
          const statuses = { ...p.stageStatuses };
          let changed = false;
          (['nlu', 'schematic', 'layout'] as PipelineStage[]).forEach((st) => {
            if (statuses[st] === 'running') {
              statuses[st] = 'pending';
              changed = true;
            }
          });
          return changed ? { ...p, stageStatuses: statuses } : p;
        });
      },
    }
  )
);

export const useActiveProject = () => {
  const projects = useAppStore((state) => state.projects);
  const activeProjectId = useAppStore((state) => state.activeProjectId);
  return projects.find((p) => p.id === activeProjectId) || projects[0];
};
