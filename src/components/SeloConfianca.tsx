'use client';

import React from 'react';
import type { ConfiancaScore } from '@/src/data/mockData';

const CORES: Record<ConfiancaScore, { bg: string; fg: string; border: string }> = {
  alta:  { bg: 'rgba(26, 127, 79, 0.10)',  fg: '#1a7f4f', border: 'rgba(26, 127, 79, 0.25)' },
  media: { bg: 'rgba(184, 111, 0, 0.10)',  fg: '#b86f00', border: 'rgba(184, 111, 0, 0.25)' },
  baixa: { bg: 'rgba(180, 35, 24, 0.10)',  fg: '#b42318', border: 'rgba(180, 35, 24, 0.25)' },
};

const TOOLTIPS: Record<ConfiancaScore, string> = {
  alta:  'Confiança alta — fonte primária canônica (BCB, R160, prospecto) ou N≥20 observações.',
  media: 'Confiança média — heurística calibrada / tabela estática ou 5 ≤ N < 20.',
  baixa: 'Confiança baixa — residual, dado curado, N<5 ou janela <90d. Indicativa, não acionável.',
};

interface Props {
  nivel: ConfiancaScore | null | undefined;
  /** Tamanho compacto para ficar inline ao lado de números grandes. */
  size?: 'sm' | 'md';
  /** Quando true, exibe apenas a inicial (A/M/B) para economizar espaço. */
  compact?: boolean;
}

/**
 * D14 — Selo visual de confiança ao lado de números.
 *
 * Cobre a decisão D12: cada métrica carrega `confianca` no payload
 * (`CriterioScore.confianca` / `XAIDriver.confianca`); a UI propaga isso
 * visualmente para o assessor saber em que ancora a recomendação.
 */
export function SeloConfianca({ nivel, size = 'sm', compact = false }: Props) {
  if (!nivel) return null;
  const { bg, fg, border } = CORES[nivel];
  const padding = size === 'sm' ? '2px 6px' : '4px 10px';
  const fontSize = size === 'sm' ? 10 : 12;
  const label = compact ? nivel[0].toUpperCase() : nivel.toUpperCase();
  return (
    <span
      title={TOOLTIPS[nivel]}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '4px',
        padding,
        borderRadius: '9999px',
        background: bg,
        color: fg,
        border: `1px solid ${border}`,
        fontSize,
        fontWeight: 600,
        letterSpacing: '0.05em',
        verticalAlign: 'middle',
        cursor: 'help',
        whiteSpace: 'nowrap',
      }}
    >
      <span
        aria-hidden
        style={{
          width: 6,
          height: 6,
          borderRadius: '50%',
          background: fg,
          display: 'inline-block',
        }}
      />
      {label}
    </span>
  );
}
