"use client";

import {
  useAssistantInstructions,
  useAssistantTool,
  type AssistantToolProps,
} from "@assistant-ui/react";
import { z } from "zod";
import { useAppStore, useActiveProject, WorkspaceTab } from "@/lib/store";

function buildWorkspaceContextString(): string {
  const state = useAppStore.getState();
  const project =
    state.projects.find((p) => p.id === state.activeProjectId) || state.projects[0];

  if (!project) {
    return "WORKSPACE STATE: No active project.";
  }

  const lines: string[] = [
    "LIVE WORKSPACE STATE (always visible to you — use this to explain, edit, and control the open PCB/circuit):",
    `- Active Project: "${project.name}" (id: ${project.id})`,
    `- Active Tab: ${state.activeTab}`,
    `- Selected Component: ${state.selectedComponentId ?? "none"}`,
    `- Pipeline Stages: nlu=${project.stageStatuses.nlu}, schematic=${project.stageStatuses.schematic}, layout=${project.stageStatuses.layout}`,
    `- PCB Viewer Settings: viewMode=${state.pcbViewer.viewMode}, F.Cu Traces=${state.pcbViewer.showTraces}, Net Connections=${state.pcbViewer.showRatsnest}, Silkscreen=${state.pcbViewer.showSilkscreen}, EMI Heatmap=${state.pcbViewer.showEmiHeatmap}, Auto-Route=${state.routeStatus}`,
  ];

  if (project.spec) {
    const s = project.spec;
    lines.push(
      `- Circuit Spec: topology=${s.topology}, Vin=${s.vin}, Vout=${s.vout}, Iout=${s.current}, fsw=${s.frequency || "N/A"}, constraints=[${(s.constraints || []).join(", ")}], packages=[${(s.packagePreferences || []).join(", ")}]`
    );
  } else {
    lines.push("- Circuit Spec: Not yet defined.");
  }

  if (project.schematic) {
    const nodesPreview = project.schematic.nodes
      .slice(0, 30)
      .map((n) => `${n.label}(${n.type}${n.value ? `:${n.value}` : ""}${n.footprint ? `,${n.footprint}` : ""})`)
      .join(", ");
    lines.push(
      `- Schematic: ${project.schematic.nodes.length} nodes, ${project.schematic.edges.length} connections. Nodes: ${nodesPreview}${project.schematic.nodes.length > 30 ? " ..." : ""}`
    );
  } else {
    lines.push("- Schematic: Not yet synthesized.");
  }

  const layout = project.optimization?.layout;
  if (layout) {
    const compsPreview = layout.components
      .slice(0, 35)
      .map(
        (c) =>
          `${c.refDes}[${c.footprint} @ X=${c.x}mm,Y=${c.y}mm,Rot=${c.rotation}°,${c.side.toUpperCase()}]`
      )
      .join("; ");
    const nets = Array.from(new Set((layout.ratsnest || []).map((r) => r.netName)));
    lines.push(
      `- PCB Layout: ${layout.width}mm × ${layout.height}mm (${Math.round(layout.width * layout.height)} mm²), ${layout.components.length} placed components, ${layout.ratsnest?.length ?? 0} ratsnest connections across ${nets.length} nets (${nets.slice(0, 15).join(", ")}${nets.length > 15 ? "..." : ""}).`
    );
    lines.push(`- Placed Components: ${compsPreview}${layout.components.length > 35 ? " ..." : ""}`);
  } else {
    lines.push("- PCB Layout: Not yet generated.");
  }

  if (project.optimization?.metrics) {
    const m = project.optimization.metrics;
    lines.push(
      `- Optimization Metrics: EMI reduction=${m.emiReductionPercent}%, Trace length reduction=${m.traceLengthReductionPercent}%, Area reduction=${m.areaReductionPercent ?? "N/A"}%, Pareto candidates=${project.optimization.paretoFront?.length ?? 0}`
    );
  }

  if (state.pipelineErrors.length > 0) {
    const errs = state.pipelineErrors
      .map((e) => `[${e.stage}] ${e.title}: ${e.message}`)
      .join(" | ");
    lines.push(`- Active Pipeline Errors: ${errs}`);
  }

  lines.push(
    "You have direct read, edit, and control tools for this workspace (inspectWorkspace, setWorkspaceTab, selectPcbComponent, controlPcbViewer, editPcbComponent, addPcbComponent, removePcbComponent, resizePcbBoard, updateCircuitSpec, editSchematicComponent, selectParetoCandidate, triggerAutoRoute, runPipelineStage, loadExampleProject, toggleLogsDrawer). When the user asks about the open PCB, schematic, or circuit, explain it directly using the live workspace state (and call inspectWorkspace if you need full netlist/Pareto/log details). When the user asks to edit or control the PCB or UI, call the appropriate tool(s) and confirm the exact change."
  );

  return lines.join("\n");
}

const inspectWorkspaceTool: AssistantToolProps<
  { section?: "all" | "spec" | "schematic" | "pcb" | "optimization" | "logs" },
  unknown
> = {
  toolName: "inspectWorkspace",
  description:
    "Inspect full details of the currently opened project in the workspace (spec, schematic nodes/edges, PCB layout components & ratsnest, optimization metrics & Pareto front, viewer state, errors, and logs).",
  parameters: z.object({
    section: z
      .enum(["all", "spec", "schematic", "pcb", "optimization", "logs"])
      .optional()
      .describe("Which section to inspect. Defaults to 'all'."),
  }),
  execute: async ({ section = "all" }) => {
    const state = useAppStore.getState();
    const project =
      state.projects.find((p) => p.id === state.activeProjectId) || state.projects[0];
    if (!project) {
      return { error: "No active project found." };
    }

    const base = {
      projectId: project.id,
      projectName: project.name,
      activeTab: state.activeTab,
      selectedComponentId: state.selectedComponentId,
      stageStatuses: project.stageStatuses,
      pcbViewer: state.pcbViewer,
      routeStatus: state.routeStatus,
      pipelineErrors: state.pipelineErrors,
    };

    if (section === "spec") return { ...base, spec: project.spec };
    if (section === "schematic") return { ...base, schematic: project.schematic };
    if (section === "pcb") {
      return { ...base, layout: project.optimization?.layout ?? null };
    }
    if (section === "optimization") {
      return {
        ...base,
        metrics: project.optimization?.metrics ?? null,
        convergence: project.optimization?.convergence ?? [],
        paretoFront: (project.optimization?.paretoFront ?? []).map((pt) => ({
          id: pt.id,
          emiScore: pt.emiScore,
          boardArea: pt.boardArea,
          traceLength: pt.traceLength,
          fitness: pt.fitness,
          triage_status: pt.triage_status,
        })),
      };
    }
    if (section === "logs") {
      return { ...base, logs: project.logs.slice(-50) };
    }

    return {
      ...base,
      spec: project.spec,
      schematic: project.schematic
        ? {
            nodeCount: project.schematic.nodes.length,
            edgeCount: project.schematic.edges.length,
            nodes: project.schematic.nodes,
            edges: project.schematic.edges,
          }
        : null,
      layout: project.optimization?.layout ?? null,
      metrics: project.optimization?.metrics ?? null,
      paretoFrontCount: project.optimization?.paretoFront?.length ?? 0,
      recentLogs: project.logs.slice(-20),
    };
  },
};

const setWorkspaceTabTool: AssistantToolProps<{ tab: WorkspaceTab }, unknown> = {
  toolName: "setWorkspaceTab",
  description:
    "Switch the active workspace tab: 'spec' (Spec View), 'schematic' (Schematic), 'pcb' (3D PCB), or 'optimization' (Optimization).",
  parameters: z.object({
    tab: z.enum(["spec", "schematic", "pcb", "optimization"]),
  }),
  execute: async ({ tab }) => {
    useAppStore.getState().setActiveTab(tab);
    return { success: true, activeTab: tab };
  },
};

const selectPcbComponentTool: AssistantToolProps<{ refDes: string | null }, unknown> = {
  toolName: "selectPcbComponent",
  description:
    "Select and highlight a component on the 3D PCB viewer and Selected Component inspector by refDes (e.g. 'U1', 'CL1') or id, or pass null to clear selection.",
  parameters: z.object({
    refDes: z.string().nullable(),
  }),
  execute: async ({ refDes }) => {
    const state = useAppStore.getState();
    const project =
      state.projects.find((p) => p.id === state.activeProjectId) || state.projects[0];
    if (!refDes) {
      state.setSelectedComponentId(null);
      return { success: true, selectedComponentId: null };
    }
    const layout = project?.optimization?.layout;
    if (!layout) {
      return { success: false, error: "No PCB layout is currently loaded." };
    }
    const target = refDes.trim().toLowerCase();
    const found = layout.components.find(
      (c) => c.refDes.toLowerCase() === target || c.id.toLowerCase() === target
    );
    if (!found) {
      return { success: false, error: `Component '${refDes}' not found on the PCB.` };
    }
    state.setSelectedComponentId(found.id);
    state.setActiveTab("pcb");
    return { success: true, selectedComponent: found };
  },
};

const controlPcbViewerTool: AssistantToolProps<
  {
    viewMode?: "3d" | "2d";
    showTraces?: boolean;
    showRatsnest?: boolean;
    showSilkscreen?: boolean;
    showEmiHeatmap?: boolean;
    switchToPcbTab?: boolean;
  },
  unknown
> = {
  toolName: "controlPcbViewer",
  description:
    "Control the 3D PCB viewer toggles and view mode: '3d' vs '2d' top-down view, F.Cu Traces (showTraces), Net Connections (showRatsnest), Silkscreen (showSilkscreen), and EMI Near-Field Simulation (showEmiHeatmap).",
  parameters: z.object({
    viewMode: z.enum(["3d", "2d"]).optional(),
    showTraces: z.boolean().optional(),
    showRatsnest: z.boolean().optional(),
    showSilkscreen: z.boolean().optional(),
    showEmiHeatmap: z.boolean().optional(),
    switchToPcbTab: z.boolean().optional(),
  }),
  execute: async ({ switchToPcbTab = true, ...patch }) => {
    const state = useAppStore.getState();
    const cleanPatch = Object.fromEntries(
      Object.entries(patch).filter(([, v]) => v !== undefined)
    );
    state.setPcbViewer(cleanPatch);
    if (switchToPcbTab) {
      state.setActiveTab("pcb");
    }
    return {
      success: true,
      pcbViewer: useAppStore.getState().pcbViewer,
    };
  },
};

const editPcbComponentTool: AssistantToolProps<
  {
    refDes: string;
    x?: number;
    y?: number;
    rotation?: number;
    side?: "top" | "bottom";
    footprint?: string;
    type?: string;
  },
  unknown
> = {
  toolName: "editPcbComponent",
  description:
    "Edit a placed component on the active PCB layout (move x/y in mm, rotate in degrees, flip side 'top'/'bottom', or change footprint/type).",
  parameters: z.object({
    refDes: z.string().describe("Component reference designator, e.g. 'U1', 'CL1', 'J_USB'"),
    x: z.number().optional().describe("New X position in mm"),
    y: z.number().optional().describe("New Y position in mm"),
    rotation: z.number().optional().describe("New rotation angle in degrees"),
    side: z.enum(["top", "bottom"]).optional().describe("Board side: 'top' or 'bottom'"),
    footprint: z.string().optional().describe("New footprint package"),
    type: z.string().optional().describe("Component type"),
  }),
  execute: async ({ refDes, ...patch }) => {
    const cleanPatch = Object.fromEntries(
      Object.entries(patch).filter(([, v]) => v !== undefined)
    );
    const res = useAppStore.getState().updatePcbComponent(refDes, cleanPatch);
    if (res.success) {
      useAppStore.getState().setActiveTab("pcb");
    }
    return res;
  },
};

const addPcbComponentTool: AssistantToolProps<
  {
    refDes: string;
    type: string;
    footprint: string;
    x: number;
    y: number;
    rotation?: number;
    side?: "top" | "bottom";
  },
  unknown
> = {
  toolName: "addPcbComponent",
  description: "Add a new component to the active PCB layout at (x, y) in mm.",
  parameters: z.object({
    refDes: z.string(),
    type: z.string(),
    footprint: z.string(),
    x: z.number(),
    y: z.number(),
    rotation: z.number().optional(),
    side: z.enum(["top", "bottom"]).optional(),
  }),
  execute: async ({ refDes, type, footprint, x, y, rotation = 0, side = "top" }) => {
    const res = useAppStore.getState().addPcbComponent({
      refDes,
      type,
      footprint,
      x,
      y,
      rotation,
      side,
    });
    if (res.success) {
      useAppStore.getState().setActiveTab("pcb");
    }
    return res;
  },
};

const removePcbComponentTool: AssistantToolProps<{ refDes: string }, unknown> = {
  toolName: "removePcbComponent",
  description: "Remove a component from the active PCB layout by its refDes or id.",
  parameters: z.object({
    refDes: z.string(),
  }),
  execute: async ({ refDes }) => {
    const res = useAppStore.getState().removePcbComponent(refDes);
    if (res.success) {
      useAppStore.getState().setActiveTab("pcb");
    }
    return res;
  },
};

const resizePcbBoardTool: AssistantToolProps<{ width: number; height: number }, unknown> = {
  toolName: "resizePcbBoard",
  description: "Resize the active PCB board outline dimensions (width and height in mm).",
  parameters: z.object({
    width: z.number().min(10).max(500),
    height: z.number().min(10).max(500),
  }),
  execute: async ({ width, height }) => {
    const res = useAppStore.getState().resizePcbBoard(width, height);
    if (res.success) {
      useAppStore.getState().setActiveTab("pcb");
    }
    return res;
  },
};

const updateCircuitSpecTool: AssistantToolProps<
  {
    projectName?: string;
    topology?: string;
    vin?: string;
    vout?: string;
    current?: string;
    frequency?: string;
    constraints?: string[];
    packagePreferences?: string[];
  },
  unknown
> = {
  toolName: "updateCircuitSpec",
  description:
    "Update the active project's circuit specification parameters (topology, vin, vout, current, frequency, constraints, packagePreferences) or project name.",
  parameters: z.object({
    projectName: z.string().optional(),
    topology: z.string().optional(),
    vin: z.string().optional(),
    vout: z.string().optional(),
    current: z.string().optional(),
    frequency: z.string().optional(),
    constraints: z.array(z.string()).optional(),
    packagePreferences: z.array(z.string()).optional(),
  }),
  execute: async ({ projectName, ...specPatch }) => {
    const store = useAppStore.getState();
    if (projectName) {
      store.renameProject(projectName);
    }
    const cleanPatch = Object.fromEntries(
      Object.entries(specPatch).filter(([, v]) => v !== undefined)
    );
    if (Object.keys(cleanPatch).length > 0) {
      store.updateSpec(cleanPatch);
    }
    const active = useAppStore
      .getState()
      .projects.find((p) => p.id === useAppStore.getState().activeProjectId);
    const supportedTopologies = ["buck", "boost", "ldo", "opamp_filter", "mcu_board"];
    const topo = active?.spec?.topology?.toLowerCase();
    const warning =
      topo && !supportedTopologies.includes(topo)
        ? `Topology '${active?.spec?.topology}' is not one of the 5 automated synthesis templates (${supportedTopologies.join(", ")}). Automated schematic/layout synthesis will not generate custom peripherals for it.`
        : undefined;
    return {
      success: true,
      projectName: active?.name,
      spec: active?.spec,
      ...(warning ? { warning } : {}),
    };
  },
};

const editSchematicComponentTool: AssistantToolProps<
  {
    idOrLabel: string;
    value?: string;
    footprint?: string;
    tolerance?: string;
    label?: string;
    type?: string;
  },
  unknown
> = {
  toolName: "editSchematicComponent",
  description:
    "Edit a component node in the active schematic (update value, footprint, tolerance, label, or type).",
  parameters: z.object({
    idOrLabel: z.string(),
    value: z.string().optional(),
    footprint: z.string().optional(),
    tolerance: z.string().optional(),
    label: z.string().optional(),
    type: z.string().optional(),
  }),
  execute: async ({ idOrLabel, ...patch }) => {
    const cleanPatch = Object.fromEntries(
      Object.entries(patch).filter(([, v]) => v !== undefined)
    );
    return useAppStore.getState().updateSchematicNode(idOrLabel, cleanPatch);
  },
};

const selectParetoCandidateTool: AssistantToolProps<{ pointId: string }, unknown> = {
  toolName: "selectParetoCandidate",
  description:
    "Switch the active PCB layout to a specific Pareto optimization front candidate by its pointId.",
  parameters: z.object({
    pointId: z.string(),
  }),
  execute: async ({ pointId }) => {
    const res = useAppStore.getState().selectParetoCandidate(pointId);
    if (res.success) {
      useAppStore.getState().setActiveTab("pcb");
    }
    return res;
  },
};

const triggerAutoRouteTool: AssistantToolProps<Record<string, never>, unknown> = {
  toolName: "triggerAutoRoute",
  description: "Start the backend PCB Auto-Router for the active project and open the 3D PCB tab.",
  parameters: z.object({}),
  execute: async () => {
    useAppStore.getState().setActiveTab("pcb");
    return await useAppStore.getState().startAutoRoute();
  },
};

const runPipelineStageTool: AssistantToolProps<
  {
    stage: "nlu" | "schematic" | "layout" | "all";
    generations?: number;
    popSize?: number;
    seed?: number;
  },
  unknown
> = {
  toolName: "runPipelineStage",
  description:
    "Run a synthesis/optimization pipeline stage ('nlu', 'schematic', 'layout') or 'all' stages on the active project, with optional NSGA-II generations, popSize, and seed.",
  parameters: z.object({
    stage: z.enum(["nlu", "schematic", "layout", "all"]),
    generations: z.number().int().min(1).max(200).optional(),
    popSize: z.number().int().min(4).max(200).optional(),
    seed: z.number().int().optional(),
  }),
  execute: async ({ stage, generations, popSize, seed }) => {
    const store = useAppStore.getState();
    const targetProjectId = store.activeProjectId ?? undefined;
    const opts = {
      ...(generations !== undefined ? { generations } : {}),
      ...(popSize !== undefined ? { popSize } : {}),
      ...(seed !== undefined ? { seed } : {}),
    };
    if (stage === "all") {
      await store.runAllStages(targetProjectId, opts);
    } else {
      await store.runStage(stage, targetProjectId, opts);
    }
    const afterState = useAppStore.getState();
    const active = afterState.projects.find(
      (p) => p.id === afterState.activeProjectId
    );
    const layout = active?.optimization?.layout;
    return {
      success: afterState.pipelineErrors.length === 0,
      stage,
      stageStatuses: active?.stageStatuses,
      spec: active?.spec,
      boardDimensions: layout ? `${layout.width}mm x ${layout.height}mm` : null,
      componentCount: layout?.components.length ?? 0,
      placedRefDes: layout?.components.map((c) => c.refDes) ?? [],
      pipelineErrors: afterState.pipelineErrors,
    };
  },
};

const loadExampleProjectTool: AssistantToolProps<
  { exampleId: "buck" | "boost" | "ldo" | "opamp_filter" | "mcu_board" },
  unknown
> = {
  toolName: "loadExampleProject",
  description:
    "Load one of the built-in reference PCB example projects: 'buck', 'boost', 'ldo', 'opamp_filter', or 'mcu_board'.",
  parameters: z.object({
    exampleId: z.enum(["buck", "boost", "ldo", "opamp_filter", "mcu_board"]),
  }),
  execute: async ({ exampleId }) => {
    await useAppStore.getState().loadExampleProject(exampleId);
    const active = useAppStore
      .getState()
      .projects.find((p) => p.id === useAppStore.getState().activeProjectId);
    return {
      success: true,
      loadedProject: active?.name,
      spec: active?.spec,
    };
  },
};

const toggleLogsDrawerTool: AssistantToolProps<{ open: boolean }, unknown> = {
  toolName: "toggleLogsDrawer",
  description: "Open or close the bottom system logs drawer.",
  parameters: z.object({
    open: z.boolean(),
  }),
  execute: async ({ open }) => {
    useAppStore.getState().setLogsOpen(open);
    return { success: true, isLogsOpen: open };
  },
};

export function WorkspaceCopilotBridge() {
  // Subscribe to relevant store slices so instructions stay fresh on any workspace change
  useActiveProject();
  useAppStore((s) => s.activeTab);
  useAppStore((s) => s.selectedComponentId);
  useAppStore((s) => s.pcbViewer);
  useAppStore((s) => s.routeStatus);
  useAppStore((s) => s.pipelineErrors);

  useAssistantInstructions(buildWorkspaceContextString());

  useAssistantTool(inspectWorkspaceTool);
  useAssistantTool(setWorkspaceTabTool);
  useAssistantTool(selectPcbComponentTool);
  useAssistantTool(controlPcbViewerTool);
  useAssistantTool(editPcbComponentTool);
  useAssistantTool(addPcbComponentTool);
  useAssistantTool(removePcbComponentTool);
  useAssistantTool(resizePcbBoardTool);
  useAssistantTool(updateCircuitSpecTool);
  useAssistantTool(editSchematicComponentTool);
  useAssistantTool(selectParetoCandidateTool);
  useAssistantTool(triggerAutoRouteTool);
  useAssistantTool(runPipelineStageTool);
  useAssistantTool(loadExampleProjectTool);
  useAssistantTool(toggleLogsDrawerTool);

  return null;
}
