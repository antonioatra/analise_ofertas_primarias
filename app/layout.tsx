import type { Metadata } from "next";
import "./globals.css";
import React from 'react';
import { Sidebar } from '@/src/components/Sidebar';

export const metadata: Metadata = {
  title: "Radar de Decisões de Mercado",
  description: "Plataforma de inteligência financeira com XAI",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="pt-BR">
      <body>
        <div style={{ display: 'flex', minHeight: '100vh' }}>
          <Sidebar />

          {/* Main Content */}
          <main style={{ flex: 1, padding: '40px', overflowY: 'auto' }}>
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
