import type { Metadata } from "next";

import { AppShell } from "@/components/layout/app-shell";
import { AlertCenterProvider } from "@/providers/alert-center-provider";
import { PaperEventsProvider } from "@/providers/paper-events-provider";
import { QueryProvider } from "@/providers/query-provider";
import { SettingsProvider } from "@/providers/settings-provider";

import "./globals.css";

export const metadata: Metadata = {
  title: "Meridian",
  description: "Prediction market options terminal"
};

export default function RootLayout({
  children
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>
        <SettingsProvider>
          <QueryProvider>
            <AlertCenterProvider>
              <PaperEventsProvider>
                <AppShell>{children}</AppShell>
              </PaperEventsProvider>
            </AlertCenterProvider>
          </QueryProvider>
        </SettingsProvider>
      </body>
    </html>
  );
}
