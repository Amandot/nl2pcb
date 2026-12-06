"use client";

import React, { useMemo, useState, useCallback } from "react";
import {
  ReactFlow,
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  Handle,
  Position,
  applyNodeChanges,
  applyEdgeChanges,
  type Node as FlowNode,
  type Edge as FlowEdge,
  type NodeProps,
  type NodeChange,
  type EdgeChange,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Cpu, Layers, SlidersHorizontal, ArrowRight } from "lucide-react";
import { useAppStore } from "@/lib/store";
import type { SchematicGraph, SchematicNode } from "@/lib/types";

type ComponentKind = "ic" | "connector" | "gnd" | "capacitor" | "resistor" | "inductor" | "other";

function classifyNode(node: SchematicNode): ComponentKind {
  const id = (node.id || "").toUpperCase();
  const fp = (node.footprint || node.type || "").toUpperCase();
  const label = (node.label || "").toUpperCase();

  if (id === "GND" || label.includes("GROUND")) return "gnd";
  if (id.startsWith("J") || fp.includes("CONN") || fp.includes("TERMINAL") || fp.includes("USB")) {
    return "connector";
  }
  if (
    id.startsWith("U") ||
    fp.includes("SOT") ||
    fp.includes("SOIC") ||
    fp.includes("QFN") ||
    fp.includes("DFN") ||
    fp.includes("IC") ||
    fp.includes("MCU")
  ) {
    return "ic";
  }
  if (id.startsWith("C") || fp.startsWith("C_") || fp.startsWith("C0")) return "capacitor";
  if (id.startsWith("R") || fp.startsWith("R_") || fp.startsWith("R0")) return "resistor";
  if (id.startsWith("L") || fp.includes("IND")) return "inductor";
  return "other";
}

interface CustomNodeData extends Record<string, unknown> {
  refDes: string;
  value: string;
  footprint: string;
  tolerance?: string;
  kind: ComponentKind;
}

function SchematicComponentNode({ data, selected }: NodeProps<FlowNode<CustomNodeData>>) {
  const { refDes, value, footprint, tolerance, kind } = data;

  if (kind === "gnd") {
    return (
      <div
        className={`px-4 py-2.5 rounded-lg bg-zinc-900 border text-center shadow-md min-w-[180px] transition-all ${
          selected ? "border-indigo-400 ring-2 ring-indigo-500/30" : "border-zinc-700"
        }`}
      >
        <Handle type="target" position={Position.Top} id="top" className="!bg-zinc-400 !w-2.5 !h-2.5" />
        <div className="text-xs font-mono font-semibold text-zinc-200">{refDes} (Reference)</div>
        <div className="text-[10px] font-mono text-zinc-400 mt-0.5">0V System Ground</div>
      </div>
    );
  }

  if (kind === "connector") {
    return (
      <div
        className={`px-4 py-2.5 rounded-lg bg-indigo-950/70 border shadow-md min-w-[155px] transition-all ${
          selected ? "border-indigo-400 ring-2 ring-indigo-500/40" : "border-indigo-500/40 hover:border-indigo-400"
        }`}
      >
        <Handle type="target" position={Position.Left} className="!bg-indigo-400 !w-2 !h-2" />
        <Handle type="source" position={Position.Right} className="!bg-indigo-400 !w-2 !h-2" />
        <Handle type="source" position={Position.Bottom} id="gnd" className="!bg-zinc-500 !w-2 !h-2" />
        <div className="text-xs font-mono font-bold text-indigo-200">{refDes}</div>
        <div className="text-[11px] font-mono text-indigo-300/80 mt-0.5">{value || footprint}</div>
      </div>
    );
  }

  if (kind === "ic") {
    return (
      <div
        className={`px-4 py-3 rounded-xl bg-zinc-950 border-2 shadow-[0_0_20px_rgba(99,102,241,0.18)] min-w-[185px] transition-all ${
          selected ? "border-indigo-400 ring-2 ring-indigo-500/30" : "border-indigo-500/70 hover:border-indigo-400"
        }`}
      >
        <Handle type="target" position={Position.Left} className="!bg-indigo-400 !w-2.5 !h-2.5" />
        <Handle type="source" position={Position.Right} className="!bg-indigo-400 !w-2.5 !h-2.5" />
        <Handle type="source" position={Position.Bottom} id="gnd" className="!bg-zinc-500 !w-2 !h-2" />
        <div className="flex items-center gap-2 text-xs font-mono font-bold text-zinc-100">
          <Cpu className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
          <span>{refDes}</span>
        </div>
        <div className="text-[11px] font-mono text-zinc-400 mt-1">{value || "Active IC"}</div>
        {footprint && (
          <div className="mt-2 inline-block px-2 py-0.5 rounded bg-zinc-900 border border-zinc-700 text-[10px] font-mono text-zinc-300">
            {footprint}
          </div>
        )}
      </div>
    );
  }

  const badgeStyles: Record<ComponentKind, { letter: string; cls: string }> = {
    capacitor: { letter: "C", cls: "bg-amber-500/20 text-amber-300 border-amber-500/40" },
    resistor: { letter: "R", cls: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40" },
    inductor: { letter: "L", cls: "bg-cyan-500/20 text-cyan-300 border-cyan-500/40" },
    other: { letter: "P", cls: "bg-zinc-700/40 text-zinc-300 border-zinc-600" },
    ic: { letter: "U", cls: "bg-indigo-500/20 text-indigo-300 border-indigo-500/40" },
    connector: { letter: "J", cls: "bg-sky-500/20 text-sky-300 border-sky-500/40" },
    gnd: { letter: "G", cls: "bg-zinc-800 text-zinc-300 border-zinc-700" },
  };
  const badge = badgeStyles[kind];

  return (
    <div
      className={`px-3.5 py-2.5 rounded-lg bg-zinc-900 border shadow-md min-w-[165px] transition-all ${
        selected ? "border-indigo-400 ring-2 ring-indigo-500/30" : "border-zinc-700/80 hover:border-zinc-500"
      }`}
    >
      <Handle type="target" position={Position.Left} className="!bg-zinc-400 !w-2 !h-2" />
      <Handle type="source" position={Position.Right} className="!bg-zinc-400 !w-2 !h-2" />
      <Handle type="source" position={Position.Bottom} id="gnd" className="!bg-zinc-500 !w-2 !h-2" />
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-mono font-bold text-zinc-100">{refDes}</span>
        <span className={`px-1.5 py-0.5 rounded text-[10px] font-mono font-bold border ${badge.cls}`}>
          {badge.letter}
        </span>
      </div>
      <div className="text-xs font-mono text-zinc-300 mt-1">{value || "—"}</div>
      <div className="text-[10px] font-mono text-zinc-500 mt-0.5">
        {tolerance ? `${tolerance} • ` : ""}
        {footprint}
      </div>
    </div>
  );
}

const NODE_TYPES = {
  schematicNode: SchematicComponentNode,
};

function computeSignalFlowLayout(schematic: SchematicGraph): {
  nodes: FlowNode<CustomNodeData>[];
  edges: FlowEdge[];
} {
  const inputConnectors: SchematicNode[] = [];
  const outputConnectors: SchematicNode[] = [];
  const ics: SchematicNode[] = [];
  const feedbackParts: SchematicNode[] = [];
  const passivesLeft: SchematicNode[] = [];
  const passivesRight: SchematicNode[] = [];
  let gndNode: SchematicNode | null = null;

  for (const n of schematic.nodes) {
    const kind = classifyNode(n);
    const idUpper = n.id.toUpperCase();
    if (kind === "gnd") {
      gndNode = n;
    } else if (kind === "connector") {
      if (idUpper.includes("OUT") || idUpper === "J2") {
        outputConnectors.push(n);
      } else {
        inputConnectors.push(n);
      }
    } else if (kind === "ic") {
      ics.push(n);
    } else if (
      idUpper.includes("FB") ||
      idUpper.includes("TOP") ||
      idUpper.includes("BOT") ||
      idUpper === "RF" ||
      idUpper === "RG" ||
      idUpper === "R1" ||
      idUpper === "R2"
    ) {
      feedbackParts.push(n);
    } else if (idUpper.includes("IN") || idUpper.includes("BOOT") || idUpper.includes("DEC")) {
      passivesLeft.push(n);
    } else {
      passivesRight.push(n);
    }
  }

  const placed: FlowNode<CustomNodeData>[] = [];
  const pushNode = (n: SchematicNode, x: number, y: number) => {
    placed.push({
      id: n.id,
      type: "schematicNode",
      position: { x, y },
      data: {
        refDes: n.id,
        value: n.value || n.label,
        footprint: n.footprint || n.type || "",
        tolerance: n.tolerance,
        kind: classifyNode(n),
      },
    });
  };

  inputConnectors.forEach((n, i) => pushNode(n, 40, 140 + i * 120));
  passivesLeft.forEach((n, i) => pushNode(n, 260, 60 + i * 125));
  ics.forEach((n, i) => pushNode(n, 500, 165 + i * 140));
  passivesRight.forEach((n, i) => pushNode(n, 760 + (i % 2) * 210, 110 + Math.floor(i / 2) * 125));
  feedbackParts.forEach((n, i) => pushNode(n, 560 + (i % 2) * 210, 330 + Math.floor(i / 2) * 110));
  outputConnectors.forEach((n, i) => pushNode(n, 1180, 140 + i * 120));

  const hasGndEdges = schematic.edges.some((e) =>
    (e.netName || "").toUpperCase().includes("GND")
  );
  if (gndNode) {
    pushNode(gndNode, 500, 520);
  } else if (hasGndEdges) {
    placed.push({
      id: "GND",
      type: "schematicNode",
      position: { x: 500, y: 520 },
      data: {
        refDes: "GND",
        value: "0V System Ground",
        footprint: "GND",
        kind: "gnd",
      },
    });
  }

  const nodeIds = new Set(placed.map((p) => p.id));
  const flowEdges: FlowEdge[] = [];
  const gndConnectedComps = new Set<string>();

  schematic.edges.forEach((e, idx) => {
    const net = (e.netName || "NET").toUpperCase();
    const isGnd = net === "GND" || net.startsWith("GND_") || e.source.toUpperCase() === "GND" || e.target.toUpperCase() === "GND";

    if (isGnd) {
      // Route each component on the GND net directly down to the GND Reference node
      if (e.source.toUpperCase() !== "GND" && nodeIds.has(e.source)) {
        gndConnectedComps.add(e.source);
      }
      if (e.target.toUpperCase() !== "GND" && nodeIds.has(e.target)) {
        gndConnectedComps.add(e.target);
      }
      return;
    }

    if (!nodeIds.has(e.source) || !nodeIds.has(e.target)) return;

    const isSw = net.includes("SW") || net.includes("BOOT");
    const isVin = net.includes("VIN") || net.includes("VBAT") || net.includes("5V") || net.includes("12V");
    const isVout = net.includes("VOUT") || net.includes("3V3");
    const isFeedback = net.includes("FB") || net.includes("SENSE") || net.includes("ADJ");

    const stroke = isSw
      ? "#f59e0b"
      : isVin
      ? "#ef4444"
      : isVout
      ? "#10b981"
      : isFeedback
      ? "#38bdf8"
      : "#6366f1";

    flowEdges.push({
      id: `${e.id || 'edge'}-${idx}`,
      source: e.source,
      target: e.target,
      label: e.netName || undefined,
      animated: isSw || isVin || isVout,
      style: {
        stroke,
        strokeWidth: 2,
        strokeDasharray: isFeedback ? "5 4" : undefined,
      },
      labelStyle: {
        fill: "#d4d4d8",
        fontSize: 10,
        fontFamily: "monospace",
        fontWeight: 600,
      },
      labelBgStyle: {
        fill: "#18181b",
        fillOpacity: 0.92,
        stroke: "#27272a",
        strokeWidth: 1,
      },
      labelBgPadding: [4, 2] as [number, number],
      labelBgBorderRadius: 4,
    });
  });

  if (nodeIds.has("GND")) {
    Array.from(gndConnectedComps).forEach((compId) => {
      flowEdges.push({
        id: `gnd-${compId}`,
        source: compId,
        sourceHandle: "gnd",
        target: "GND",
        targetHandle: "top",
        label: "GND",
        style: {
          stroke: "#71717a",
          strokeWidth: 1.4,
        },
        labelStyle: {
          fill: "#a1a1aa",
          fontSize: 9,
          fontFamily: "monospace",
          fontWeight: 600,
        },
        labelBgStyle: {
          fill: "#18181b",
          fillOpacity: 0.85,
          stroke: "#27272a",
          strokeWidth: 1,
        },
        labelBgPadding: [3, 1] as [number, number],
        labelBgBorderRadius: 4,
      });
    });
  }

  return { nodes: placed, edges: flowEdges };
}

export function SchematicFlowView({
  schematic,
  onProceedToLayout,
}: {
  schematic: SchematicGraph;
  onProceedToLayout?: () => void;
}) {
  const selectedComponentId = useAppStore((s) => s.selectedComponentId);
  const setSelectedComponentId = useAppStore((s) => s.setSelectedComponentId);

  const { nodes: initialNodes, edges: initialEdges } = useMemo(
    () => computeSignalFlowLayout(schematic),
    [schematic]
  );

  const [prevSchematic, setPrevSchematic] = useState(schematic);
  const [nodes, setNodes] = useState<FlowNode<CustomNodeData>[]>(initialNodes);
  const [edges, setEdges] = useState<FlowEdge[]>(initialEdges);

  if (prevSchematic !== schematic) {
    setPrevSchematic(schematic);
    setNodes(initialNodes);
    setEdges(initialEdges);
  }

  const onNodesChange = useCallback(
    (changes: NodeChange<FlowNode<CustomNodeData>>[]) =>
      setNodes((nds) => applyNodeChanges(changes, nds)),
    []
  );

  const onEdgesChange = useCallback(
    (changes: EdgeChange[]) => setEdges((eds) => applyEdgeChanges(changes, eds)),
    []
  );

  const selectedNode = useMemo(() => {
    if (!selectedComponentId) return null;
    return (
      schematic.nodes.find((n) => n.id.toLowerCase() === selectedComponentId.toLowerCase()) ||
      null
    );
  }, [schematic.nodes, selectedComponentId]);

  const connectedNets = useMemo(() => {
    if (!selectedNode) return [];
    return schematic.edges
      .filter((e) => e.source === selectedNode.id || e.target === selectedNode.id)
      .map((e) => ({
        net: e.netName || "NET",
        otherEnd: e.source === selectedNode.id ? e.target : e.source,
      }));
  }, [schematic.edges, selectedNode]);

  return (
    <div className="flex-1 flex h-full w-full overflow-hidden bg-[#060608]">
      {/* Left: Interactive React Flow Canvas */}
      <div className="flex-1 h-full relative">
        {/* Floating Top-Left Summary Pill */}
        <div className="absolute top-4 left-4 z-10 flex items-center gap-2.5 px-3.5 py-2 rounded-xl bg-zinc-900/85 border border-zinc-800 shadow-lg backdrop-blur-sm text-xs font-mono">
          <Layers className="w-3.5 h-3.5 text-indigo-400" />
          <span className="font-semibold text-zinc-100">Schematic Synthesis (KiCad Netlist)</span>
          <span className="text-zinc-600">|</span>
          <span className="text-zinc-400">{schematic.nodes.length} Components</span>
          <span className="text-zinc-600">|</span>
          <span className="text-zinc-400">{schematic.edges.length} Nets</span>
        </div>

        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onNodeClick={(_, node) => setSelectedComponentId(node.id)}
          nodeTypes={NODE_TYPES}
          fitView
          fitViewOptions={{ padding: 0.2 }}
          minZoom={0.3}
          maxZoom={2}
          proOptions={{ hideAttribution: true }}
        >
          <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="#27272a" />
          <Controls className="!bg-zinc-900 !border-zinc-800 !text-zinc-200 [&>button]:!bg-zinc-900 [&>button]:!border-zinc-800 [&>button]:!text-zinc-300 hover:[&>button]:!bg-zinc-800" />
          <MiniMap
            nodeColor={(n) => {
              const kind = (n.data as CustomNodeData | undefined)?.kind;
              if (kind === "ic") return "#6366f1";
              if (kind === "connector") return "#38bdf8";
              if (kind === "gnd") return "#71717a";
              return "#10b981";
            }}
            maskColor="rgba(9, 9, 11, 0.72)"
            className="!bg-zinc-900/90 !border !border-zinc-800 !rounded-lg"
          />
        </ReactFlow>

        {onProceedToLayout && (
          <button
            onClick={onProceedToLayout}
            className="absolute bottom-6 right-56 z-20 flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-500 hover:to-purple-500 text-white text-xs font-semibold shadow-xl transition-all"
          >
            <span>Proceed to 3D Layout Optimization</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        )}
      </div>

      {/* Right: Component Inspector Sidebar */}
      <div className="w-72 border-l border-zinc-800 bg-zinc-950 flex flex-col shrink-0 p-4 space-y-4 overflow-y-auto">
        <div className="flex items-center justify-between pb-3 border-b border-zinc-800">
          <h3 className="text-xs font-semibold text-zinc-300 uppercase tracking-wider flex items-center gap-1.5">
            <SlidersHorizontal className="w-3.5 h-3.5 text-indigo-400" />
            <span>Component Inspector</span>
          </h3>
          {selectedNode && (
            <button
              onClick={() => setSelectedComponentId(null)}
              className="text-[11px] text-zinc-500 hover:text-zinc-300"
            >
              Deselect
            </button>
          )}
        </div>

        {selectedNode ? (
          <div className="space-y-4">
            <div className="p-3 bg-zinc-900/80 rounded-lg border border-zinc-800 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-sm font-mono font-bold text-white">{selectedNode.id}</span>
                <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                  {selectedNode.type}
                </span>
              </div>
              <div className="text-xs text-zinc-300 font-mono">{selectedNode.value || selectedNode.label}</div>
            </div>

            <div className="space-y-2 text-xs font-mono">
              <div className="flex justify-between py-1.5 border-b border-zinc-800/80">
                <span className="text-zinc-500">Footprint</span>
                <span className="text-zinc-300">{selectedNode.footprint || "Default"}</span>
              </div>
              <div className="flex justify-between py-1.5 border-b border-zinc-800/80">
                <span className="text-zinc-500">Tolerance</span>
                <span className="text-zinc-300">{selectedNode.tolerance || "Standard"}</span>
              </div>
              <div className="flex justify-between py-1.5 border-b border-zinc-800/80">
                <span className="text-zinc-500">Mounting</span>
                <span className="text-zinc-300">Surface Mount (SMD)</span>
              </div>
            </div>

            <div className="space-y-2">
              <label className="text-[11px] uppercase font-semibold text-zinc-400 block">
                Connected Nets ({connectedNets.length})
              </label>
              <div className="space-y-1.5">
                {connectedNets.map((cn, i) => (
                  <div
                    key={i}
                    className="flex items-center justify-between px-2.5 py-1.5 rounded bg-zinc-900/70 border border-zinc-800/80 text-xs font-mono"
                  >
                    <span className="text-indigo-300 font-semibold">{cn.net}</span>
                    <span className="text-zinc-500">→ {cn.otherEnd}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : (
          <div className="flex-1 flex flex-col items-center justify-center text-center text-zinc-500 text-xs px-2">
            <p className="leading-relaxed">
              Click any component node in the schematic graph to inspect its footprint, value, and connected nets.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
