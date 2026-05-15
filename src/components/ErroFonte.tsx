'use client';

import React from 'react';
import { AlertTriangle, RotateCw } from 'lucide-react';
import { ApiError } from '@/src/lib/api';

interface ErroFonteProps {
  fonte?: string;
  mensagem?: string;
  dica?: string;
  onRetry?: () => void;
}

const FONTES_LABEL: Record<string, string> = {
  bcb: 'Banco Central (BCB)',
  cvm: 'CVM',
  b3: 'B3',
  anbima: 'ANBIMA',
  brapi: 'BRAPI',
  groq: 'Groq (LLM)',
  llm: 'LLM',
  api: 'API local',
};

export function ErroFonte({ fonte, mensagem, dica, onRetry }: ErroFonteProps) {
  const label = fonte ? FONTES_LABEL[fonte] ?? fonte : 'Fonte';
  return (
    <div
      role="alert"
      style={{
        background: 'rgba(245, 158, 11, 0.08)',
        border: '1px solid rgba(245, 158, 11, 0.35)',
        borderLeft: '3px solid var(--warning, #F59E0B)',
        borderRadius: '8px',
        padding: '14px 18px',
        margin: '12px 0',
        display: 'flex',
        gap: '12px',
        alignItems: 'flex-start',
      }}
    >
      <AlertTriangle size={18} style={{ color: 'var(--warning, #F59E0B)', marginTop: '2px', flexShrink: 0 }} />
      <div style={{ flex: 1, fontFamily: "'Inter', sans-serif", fontSize: '13px', lineHeight: 1.5 }}>
        <div style={{ fontWeight: 600, color: 'var(--warning, #F59E0B)', marginBottom: '4px' }}>
          {label} indisponível
        </div>
        {mensagem && <div style={{ color: 'var(--text-secondary, #909097)' }}>{mensagem}</div>}
        {dica && (
          <div style={{ color: 'var(--text-muted, #909097)', marginTop: '4px', fontSize: '12px' }}>{dica}</div>
        )}
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          style={{
            background: 'transparent',
            border: '1px solid rgba(245, 158, 11, 0.35)',
            color: 'var(--warning, #F59E0B)',
            borderRadius: '6px',
            padding: '6px 10px',
            fontSize: '12px',
            fontFamily: "'Space Grotesk', sans-serif",
            fontWeight: 600,
            cursor: 'pointer',
            display: 'flex',
            alignItems: 'center',
            gap: '6px',
          }}
        >
          <RotateCw size={12} /> Tentar novamente
        </button>
      )}
    </div>
  );
}

// Helper: derivar props do ErroFonte a partir de um ApiError ou Error genérico.
export function propsDoErro(err: unknown): ErroFonteProps {
  if (err instanceof ApiError) {
    return {
      fonte: err.fonteIndisponivel,
      mensagem: err.message,
      dica: err.dica ?? (err.status === 503 ? 'Tente novamente em alguns minutos.' : undefined),
    };
  }
  return {
    mensagem: err instanceof Error ? err.message : String(err),
  };
}
