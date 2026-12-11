import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "NL2PCB - Natural Language to PCB Copilot",
  description: "AI-powered schematic and 3D PCB design studio",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full antialiased dark">
      <body
        suppressHydrationWarning
        className="min-h-screen flex flex-col font-sans bg-background text-foreground"
      >
        {children}
      </body>
    </html>
  );
}
