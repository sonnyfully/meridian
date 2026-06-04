"use client";

import { TopNav } from "@/components/layout/top-nav";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="app-shell">
      <TopNav />
      <main className="app-shell__main">{children}</main>
    </div>
  );
}
