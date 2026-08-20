import { TopBar } from "@/components/layout/TopBar";
import { StatusBar } from "@/components/layout/StatusBar";
import { Workspace } from "@/components/workspace/Workspace";
import { CopilotSidepanel } from "@/components/copilot/CopilotSidepanel";

export default function Home() {
  return (
    <div className="flex flex-col h-screen w-screen overflow-hidden bg-background text-foreground font-sans">
      <TopBar />
      
      <div className="flex-1 flex overflow-hidden">
        {/* Main Workspace / Viewport Area */}
        <main className="flex-1 flex flex-col min-w-0 bg-[#0a0a0a] relative">
          <Workspace />
        </main>

        {/* Right LLM Sidepanel Container */}
        <aside className="w-[420px] flex flex-col shrink-0 bg-zinc-950 border-l border-zinc-800">
          <header className="p-3 px-4 border-b border-zinc-800 flex items-center justify-between shadow-sm z-10">
            <h2 className="text-sm font-semibold text-zinc-200 flex items-center gap-2">
              <div className="w-2 h-2 rounded-full bg-indigo-500 animate-pulse" />
              AI Assistant
            </h2>
          </header>

          {/* Sidepanel Content Area */}
          <div className="flex-1 flex flex-col min-h-0 overflow-hidden relative">
            <CopilotSidepanel />
          </div>
        </aside>
      </div>

      <StatusBar />
    </div>
  );
}
