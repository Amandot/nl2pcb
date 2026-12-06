import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import {
  ProjectState,
  PipelineStage,
  StageStatus,
  CircuitSpec,
  SchematicGraph,
  OptimizationData,
} from './types';
import {
  spawnStageJob,
  streamJob,
  loadExample as apiLoadExample,
} from './api/mockClient';

export type WorkspaceTab = 'spec' | 'schematic' | 'pcb' | 'optimization';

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

  // Real-time Pipeline Progress & Tracking
  stageProgress: Record<PipelineStage, number>;
  stageStep: Record<PipelineStage, string>;
  setStageProgress: (stage: PipelineStage, progress: number, step?: string) => void;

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
  setSpec: (spec: CircuitSpec) => void;
  setSchematic: (schematic: SchematicGraph) => void;
  setOptimization: (optimization: OptimizationData) => void;
  setPipelineStage: (stage: PipelineStage) => void;
  setStageStatus: (stage: PipelineStage, status: StageStatus) => void;
  addLog: (message: string) => void;

  // Real Backend Execution & Loading
  runStage: (stage: PipelineStage) => Promise<void>;
  runAllStages: () => Promise<void>;
  loadExampleProject: (exampleId: string) => Promise<void>;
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
      return ({
      activeTab: 'spec',
      setActiveTab: (tab) => set({ activeTab: tab }),

      selectedComponentId: null,
      setSelectedComponentId: (id) => set({ selectedComponentId: id }),

      isLogsOpen: false,
      setLogsOpen: (isOpen) => set({ isLogsOpen: isOpen }),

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
        return id;
      },

      setActiveProject: (id: string) => {
        set({ activeProjectId: id, pipelineErrors: [] });
      },

      deleteProject: (id: string) => {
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
      },

      setSpec: (spec) =>
        set((state) => ({
          projects: state.projects.map((p) =>
            p.id === state.activeProjectId ? { ...p, spec } : p
          ),
        })),

      setSchematic: (schematic) =>
        set((state) => ({
          projects: state.projects.map((p) =>
            p.id === state.activeProjectId ? { ...p, schematic } : p
          ),
        })),

      setOptimization: (optimization) =>
        set((state) => ({
          projects: state.projects.map((p) =>
            p.id === state.activeProjectId ? { ...p, optimization } : p
          ),
        })),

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

      runStage: async (stage: PipelineStage) => {
        const state = get();
        const activeProject = state.projects.find(
          (p) => p.id === state.activeProjectId
        );
        if (!activeProject) return;

        const lockKey = `${activeProject.id}:${stage}`;
        if (inFlightStages.has(lockKey)) {
          return;
        }
        inFlightStages.add(lockKey);

        // Dismiss existing error for this stage
        set((s) => ({
          pipelineErrors: s.pipelineErrors.filter((e) => e.stage !== stage),
        }));

        state.setStageStatus(stage, 'running');
        state.setPipelineStage(stage);
        state.setStageProgress(stage, 0.05, 'Starting worker...');
        state.addLog(`Dispatched ${stage.toUpperCase()} job to backend.`);

        try {
          const jobResponse = await spawnStageJob(stage, {
            project_id: activeProject.id,
            spec: activeProject.spec || undefined,
            generations: 8,
            pop_size: 12,
            seed: 42,
          });

          const jobId = jobResponse.job_id;

          await new Promise<void>((resolve, reject) => {
            const cleanup = streamJob(jobId, {
              onStatus: ({ progress, step }) => {
                get().setStageProgress(stage, progress, step);
              },
              onLog: (log) => {
                get().addLog(log);
              },
              onConvergence: (point) => {
                // Update live convergence for optimization
                set((s) => ({
                  projects: s.projects.map((p) => {
                    if (p.id !== s.activeProjectId || !p.optimization) return p;
                    return {
                      ...p,
                      optimization: {
                        ...p.optimization,
                        convergence: [...p.optimization.convergence, point],
                      },
                    };
                  }),
                }));
              },
              onParetoFront: (points) => {
                set((s) => ({
                  projects: s.projects.map((p) => {
                    if (p.id !== s.activeProjectId || !p.optimization) return p;
                    return {
                      ...p,
                      optimization: {
                        ...p.optimization,
                        paretoFront: points,
                      },
                    };
                  }),
                }));
              },
              onComplete: (result) => {
                cleanup();
                const curState = get();
                curState.setStageStatus(stage, 'done');
                curState.setStageProgress(stage, 1.0, 'Complete');

                if (stage === 'nlu' && result && 'spec' in result && result.spec) {
                  curState.setSpec(result.spec);
                  curState.setActiveTab('spec');
                } else if (stage === 'schematic' && result && 'graph' in result && result.graph) {
                  curState.setSchematic(result.graph);
                  curState.setActiveTab('schematic');
                } else if (stage === 'layout' && result && 'layout' in result) {
                  curState.setOptimization(result);
                  curState.setActiveTab('optimization');
                }

                curState.addLog(`${stage.toUpperCase()} stage completed successfully.`);
                resolve();
              },
              onError: (errMessage) => {
                cleanup();
                const curState = get();
                curState.setStageStatus(stage, 'error');
                curState.setStageProgress(stage, 0, 'Failed');

                const parsed = categorizePipelineError(stage, errMessage);
                curState.addPipelineError({
                  stage,
                  title: parsed.title,
                  message: parsed.message,
                  suggestedFix: parsed.suggestedFix,
                  retryable: true,
                });

                curState.addLog(`[ERROR] ${stage.toUpperCase()} failed: ${errMessage}`);
                reject(new Error(errMessage));
              },
            });
          });
        } catch (err: unknown) {
          const curState = get();
          curState.setStageStatus(stage, 'error');
          const msg = err instanceof Error ? err.message : 'Connection error';
          const parsed = categorizePipelineError(stage, msg);
          curState.addPipelineError({
            stage,
            title: parsed.title,
            message: parsed.message,
            suggestedFix: parsed.suggestedFix,
            retryable: true,
          });
        } finally {
          inFlightStages.delete(lockKey);
        }
      },

      runAllStages: async () => {
        const stages: PipelineStage[] = ['nlu', 'schematic', 'layout'];
        for (const stage of stages) {
          try {
            await get().runStage(stage);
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
    });
    },
    {
      name: 'nl2pcb-storage',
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
