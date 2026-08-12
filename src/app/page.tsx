import Image from "next/image";
import { CopilotSidepanel } from "@/components/copilot/CopilotSidepanel";

export default function Home() {
  return (
    <div className="flex h-screen w-screen overflow-hidden bg-background text-foreground font-sans">
      {/* Main Workspace / Viewport Area */}
      <main className="flex-1 flex flex-col items-center justify-center p-8 border-r border-black/10 dark:border-white/10">
        <div className="flex flex-col items-center justify-center text-center max-w-md gap-4">
          <Image
            className="dark:invert h-6 w-[120px]"
            src="/next.svg"
            alt="Next.js logo"
            width={120}
            height={24}
            priority
          />
          <h1 className="text-2xl font-bold tracking-tight">
            NL2PCB Workspace
          </h1>
          <p className="text-sm text-zinc-500 dark:text-zinc-400">
            Schematic & 3D PCB Viewport Space
          </p>
        </div>
      </main>

      {/* Right LLM Sidepanel Container */}
      <aside className="w-80 md:w-[420px] flex flex-col h-full bg-zinc-950 border-l border-zinc-800">
        <header className="p-3 px-4 border-b border-zinc-800 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-zinc-200">AI Assistant</h2>
        </header>

        {/* Sidepanel Content Area */}
        <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
          <CopilotSidepanel />
        </div>
      </aside>
    </div>
  );
}
