import type { Metadata } from "next";
import "./globals.css";
import React from 'react';
import { Sidebar } from '@/src/components/Sidebar';
import { SeloDemo } from '@/src/components/SeloDemo';
import { DisclaimerFooter } from '@/src/components/DisclaimerFooter';
import { DisclaimerModal } from '@/src/components/DisclaimerModal';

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
          <main style={{ flex: 1, display: 'flex', flexDirection: 'column', overflowY: 'auto' }}>
            <SeloDemo />
            <div style={{ padding: '40px', flex: 1 }}>
              {children}
            </div>
            <DisclaimerFooter />
          </main>
        </div>
        <DisclaimerModal />
      </body>
    </html>
  );
}
