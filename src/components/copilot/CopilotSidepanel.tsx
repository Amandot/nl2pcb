"use client";

import React, { useEffect } from "react";
import { AssistantRuntimeProvider, useAuiState } from "@assistant-ui/react";
import {
  useChatRuntime,
  AssistantChatTransport,
} from "@assistant-ui/react-ai-sdk";
import { lastAssistantMessageIsCompleteWithToolCalls } from "ai";
import { Thread } from "@/components/assistant-ui/thread";
import { WorkspaceCopilotBridge } from "@/components/copilot/workspaceTools";
import { useAppStore, PipelineError } from "@/lib/store";
import { CircuitSpec } from "@/lib/types";
import { AlertTriangle, RotateCcw, X, Lightbulb } from "lucide-react";
import { AnimatePresence, motion } from "framer-motion";

function PipelineErrorCard({ error }: { error: PipelineError }) {
  const dismissPipelineError = useAppStore((state) => state.dismissPipelineError);
  const runStage = useAppStore((state) => state.runStage);
  const [isRetrying, setIsRetrying] = React.useState(false);

  const handleRetry = async () => {
    setIsRetrying(true);
    try {
      await runStage(error.stage);
    } finally {
      setIsRetrying(false);
    }
  };

  const getStageBadgeColor = (stage: string) => {
    switch (stage) {
      case "nlu":
        return "bg-amber-500/10 text-amber-400 border-amber-500/30";
      case "schematic":
        return "bg-orange-500/10 text-orange-400 border-orange-500/30";
      case "layout":
        return "bg-rose-500/10 text-rose-400 border-rose-500/30";
      default:
        return "bg-red-500/10 text-red-400 border-red-500/30";
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: -8, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, scale: 0.96 }}
      transition={{ duration: 0.2 }}
      className="mx-3 mt-2.5 p-3 rounded-lg bg-zinc-900/90 border border-red-500/40 shadow-lg text-xs space-y-2 backdrop-blur-sm"
    >
      {/* Header */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <div className="p-1 rounded bg-red-500/20 text-red-400 shrink-0">
            <AlertTriangle className="w-3.5 h-3.5" />
          </div>
          <span className="font-semibold text-zinc-100 truncate">{error.title}</span>
          <span
            className={`px-1.5 py-0.5 rounded text-[10px] uppercase font-mono border ${getStageBadgeColor(
              error.stage
            )}`}
          >
            {error.stage}
          </span>
        </div>
        <button
          onClick={() => dismissPipelineError(error.id)}
          className="text-zinc-500 hover:text-zinc-300 p-0.5 rounded"
          title="Dismiss alert"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Description */}
      <p className="text-zinc-300 leading-relaxed">{error.message}</p>

      {/* Suggested Fix */}
      {error.suggestedFix && (
        <div className="p-2 rounded bg-zinc-950/60 border border-zinc-800 flex items-start gap-2 text-zinc-400 text-[11px]">
          <Lightbulb className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
          <div className="leading-snug">
            <span className="font-medium text-zinc-300">Suggestion: </span>
            {error.suggestedFix}
          </div>
        </div>
      )}

      {/* Action Footer */}
      <div className="flex items-center justify-between pt-1 border-t border-zinc-800/80">
        <span className="text-[10px] text-zinc-500 font-mono">{error.timestamp}</span>
        <div className="flex items-center gap-2">
          <button
            onClick={handleRetry}
            disabled={isRetrying}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-red-500/20 hover:bg-red-500/30 text-red-300 hover:text-red-200 border border-red-500/30 transition-colors font-medium disabled:opacity-50"
          >
            <RotateCcw className={`w-3 h-3 ${isRetrying ? "animate-spin" : ""}`} />
            <span>{isRetrying ? "Retrying..." : `Retry ${error.stage.toUpperCase()}`}</span>
          </button>
        </div>
      </div>
    </motion.div>
  );
}

function PipelineToolSync() {
  const messages = useAuiState((s) => s.thread.messages);

  useEffect(() => {
    const store = useAppStore.getState();

    for (const msg of messages) {
      if (msg.role !== "assistant" || !Array.isArray(msg.content)) continue;

      for (const part of msg.content) {
        if (part.type !== "tool-call" || part.toolName !== "parseCircuitRequirements") {
          continue;
        }
        const toolCallId = part.toolCallId;
        if (!toolCallId || store.hasProcessedToolCall(toolCallId)) {
          continue;
        }

        const result = part.result as
          | { success?: boolean; spec?: CircuitSpec; error?: string; needsClarification?: boolean }
          | undefined;
        if (!result) {
          continue;
        }

        if (result.success === false) {
          store.markToolCallProcessed(toolCallId);
          if (result.error) {
            store.addPipelineError({
              stage: "nlu",
              title: "NLU Stage Failed",
              message: result.error,
              suggestedFix: "Clarify input/output voltages, current, and topology, then retry.",
              retryable: true,
            });
          }
          continue;
        }

        if (!result.success || !result.spec) {
          continue;
        }

        store.markToolCallProcessed(toolCallId);

        const targetProjectId = store.activeProjectId;
        const spec = result.spec;
        store.setSpec(spec);
        store.setStageStatus("nlu", "done");
        store.setStageProgress("nlu", 1.0, "Complete");
        store.setActiveTab("spec");
        store.addLog(
          `NLU Stage completed from chat: ${spec.topology.toUpperCase()} (${spec.vin} -> ${spec.vout} @ ${spec.current})`
        );

        // Automatically run Schematic Synthesis and GNN/NSGA-II PCB Layout
        // bound to the project that initiated the request.
        void (async () => {
          try {
            await useAppStore.getState().runStage("schematic", targetProjectId ?? undefined);
            await useAppStore.getState().runStage("layout", targetProjectId ?? undefined);
          } catch {
            // Errors are surfaced via PipelineErrorCard in the sidepanel
          }
        })();
      }
    }
  }, [messages]);

  return null;
}

export function CopilotSidepanel() {
  const runtime = useChatRuntime({
    sendAutomaticallyWhen: lastAssistantMessageIsCompleteWithToolCalls,
    transport: new AssistantChatTransport({
      api: "/api/chat",
    }),
  });

  const pipelineErrors = useAppStore((state) => state.pipelineErrors);

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <WorkspaceCopilotBridge />
      <PipelineToolSync />
      <div className="h-full w-full flex flex-col overflow-hidden relative">
        {/* Chat-surfaced pipeline error alerts with retry states */}
        <AnimatePresence>
          {pipelineErrors.length > 0 && (
            <div className="shrink-0 flex flex-col gap-1 max-h-64 overflow-y-auto border-b border-red-500/20 bg-red-950/10 pb-2">
              {pipelineErrors.map((err) => (
                <PipelineErrorCard key={err.id} error={err} />
              ))}
            </div>
          )}
        </AnimatePresence>

        <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
          <Thread />
        </div>
      </div>
    </AssistantRuntimeProvider>
  );
}
