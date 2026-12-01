import type { Metadata } from "next";
import { Inter } from "next/font/google";

import { AppShell } from "@/components/layout/app-shell";
import { AmbientProvider } from "@/components/providers/ambient-provider";
import "./globals.css";

const inter = Inter({ subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Ambient Home Automation Maestro",
  description: "AI-powered Multi-Agent Smart Home Operating System & IoT Control Center",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className={inter.className}>
        <AmbientProvider>
          <AppShell>{children}</AppShell>
        </AmbientProvider>
      </body>
    </html>
  );
}
