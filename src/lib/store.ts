import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { ProjectState, PipelineStage, StageStatus, CircuitSpec, SchematicGraph, OptimizationData } from './types';

export type WorkspaceTab = 'spec' | 'schematic' | 'pcb' | 'optimization';

interface AppState {
  // UI State
  activeTab: WorkspaceTab;
  setActiveTab: (tab: WorkspaceTab) => void;
  selectedComponentId: string | null;
  setSelectedComponentId: (id: string | null) => void;
  isLogsOpen: boolean;
  setLogsOpen: (isOpen: boolean) => void;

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

export const useAppStore = create<AppState>()(
  persist(
    (set, get) => ({
      activeTab: 'spec',
      setActiveTab: (tab) => set({ activeTab: tab }),
      
      selectedComponentId: null,
      setSelectedComponentId: (id) => set({ selectedComponentId: id }),
      
      isLogsOpen: false,
      setLogsOpen: (isOpen) => set({ isLogsOpen: isOpen }),

      projects: [createEmptyProject('default-project', 'Untitled Project')],
      activeProjectId: 'default-project',

      createProject: (name: string) => {
        const id = crypto.randomUUID();
        const newProject = createEmptyProject(id, name);
        set((state) => ({
          projects: [...state.projects, newProject],
          activeProjectId: id,
        }));
        return id;
      },

      setActiveProject: (id: string) => {
        set({ activeProjectId: id });
      },

      deleteProject: (id: string) => {
        set((state) => {
          const newProjects = state.projects.filter(p => p.id !== id);
          if (newProjects.length === 0) {
            const newId = crypto.randomUUID();
            newProjects.push(createEmptyProject(newId, 'Untitled Project'));
          }
          return {
            projects: newProjects,
            activeProjectId: state.activeProjectId === id ? newProjects[0].id : state.activeProjectId
          };
        });
      },

      setSpec: (spec) => set((state) => ({
        projects: state.projects.map(p => 
          p.id === state.activeProjectId ? { ...p, spec } : p
        )
      })),

      setSchematic: (schematic) => set((state) => ({
        projects: state.projects.map(p => 
          p.id === state.activeProjectId ? { ...p, schematic } : p
        )
      })),

      setOptimization: (optimization) => set((state) => ({
        projects: state.projects.map(p => 
          p.id === state.activeProjectId ? { ...p, optimization } : p
        )
      })),

      setPipelineStage: (stage) => set((state) => ({
        projects: state.projects.map(p => 
          p.id === state.activeProjectId ? { ...p, currentStage: stage } : p
        )
      })),

      setStageStatus: (stage, status) => set((state) => ({
        projects: state.projects.map(p => 
          p.id === state.activeProjectId ? { 
            ...p, 
            stageStatuses: { ...p.stageStatuses, [stage]: status } 
          } : p
        )
      })),

      addLog: (message) => set((state) => {
        const timestamp = new Date().toISOString();
        const logEntry = `[${timestamp}] ${message}`;
        return {
          projects: state.projects.map(p => 
            p.id === state.activeProjectId ? { ...p, logs: [...p.logs, logEntry] } : p
          )
        };
      }),
    }),
    {
      name: 'nl2pcb-storage',
    }
  )
);

export const useActiveProject = () => {
  const projects = useAppStore(state => state.projects);
  const activeProjectId = useAppStore(state => state.activeProjectId);
  return projects.find(p => p.id === activeProjectId) || projects[0];
};
