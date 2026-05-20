'use client';

// D21 — estados visuais reutilizáveis para tabelas pesadas (Screener,
// Emissões FII, Renda Variável). Dois modos:
//
//   <SkeletonTabela linhas={8} colunas={7} /> — placeholder enquanto carrega.
//   <EmptyTabela mensagem="..." cta={{texto, onClick}} /> — vazio com CTA.
//
// Por que componente e não inline: as três páginas têm a mesma "promessa"
// (lista de ativos vinda da API, com filtros). Padronizar o vazio + loading
// é o que diferencia "polish" de "stub funcional".

import React from 'react';
import { Inbox } from 'lucide-react';

export function SkeletonTabela({ linhas = 6, colunas = 6 }: { linhas?: number; colunas?: number }) {
  return (
    <div aria-busy="true" aria-label="Carregando dados…">
      {Array.from({ length: linhas }).map((_, i) => (
        <div
          key={i}
          style={{
            display: 'grid',
            gridTemplateColumns: `repeat(${colunas}, 1fr)`,
            gap: '14px',
            padding: '14px 16px',
            borderTop: i === 0 ? 'none' : '1px solid var(--border)',
          }}
        >
          {Array.from({ length: colunas }).map((__, j) => (
            <span
              key={j}
              style={{
                height: '14px',
                background: 'linear-gradient(90deg, rgba(255,255,255,0.04) 0%, rgba(255,255,255,0.10) 50%, rgba(255,255,255,0.04) 100%)',
                backgroundSize: '200% 100%',
                borderRadius: '4px',
                animation: 'skeleton-shimmer 1.4s linear infinite',
              }}
            />
          ))}
        </div>
      ))}
      <style jsx>{`
        @keyframes skeleton-shimmer {
          0% { background-position: 200% 0; }
          100% { background-position: -200% 0; }
        }
      `}</style>
    </div>
  );
}

export function EmptyTabela({
  mensagem,
  cta,
}: {
  mensagem: string;
  cta?: { texto: string; onClick: () => void };
}) {
  return (
    <div
      style={{
        padding: '48px 24px',
        textAlign: 'center',
        color: 'var(--text-muted)',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        gap: '12px',
      }}
    >
      <Inbox size={36} style={{ opacity: 0.4 }} />
      <p style={{ margin: 0, fontSize: '14px' }}>{mensagem}</p>
      {cta && (
        <button
          onClick={cta.onClick}
          style={{
            marginTop: '6px',
            padding: '8px 16px',
            background: 'transparent',
            color: 'var(--primary-light)',
            border: '1px solid var(--primary-light)',
            borderRadius: '6px',
            fontSize: '13px',
            fontWeight: 600,
            cursor: 'pointer',
          }}
        >
          {cta.texto}
        </button>
      )}
    </div>
  );
}
