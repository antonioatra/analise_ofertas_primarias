'use client';

import React from 'react';
import { ShieldAlert } from 'lucide-react';
import { DISCLAIMER_RESUMO, abrirDisclaimerModal } from '@/src/lib/disclaimer';

// Rodapé fino exibido em todas as páginas (exceto print — class `no-print`).
// Texto curto + link "ver completo" que reabre o DisclaimerModal.
// Marcado `.no-print` porque o /relatorio já tem seu próprio bloco
// `.print-disclaimer` dedicado para o PDF.
export function DisclaimerFooter() {
  return (
    <footer
      className="no-print"
      role="contentinfo"
      style={{
        borderTop: '1px solid var(--border)',
        background: 'rgba(8, 14, 26, 0.65)',
        padding: '10px 24px',
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        color: 'var(--text-muted)',
        fontFamily: "'Inter', sans-serif",
        fontSize: '11px',
        lineHeight: 1.5,
      }}
    >
      <ShieldAlert size={14} style={{ flexShrink: 0, color: 'var(--text-secondary)' }} />
      <span style={{ flex: 1 }}>
        <strong style={{ color: 'var(--text-secondary)', fontWeight: 600 }}>Disclaimer:</strong>{' '}
        {DISCLAIMER_RESUMO}
      </span>
      <button
        type="button"
        onClick={abrirDisclaimerModal}
        style={{
          background: 'transparent',
          border: '1px solid var(--border)',
          borderRadius: '6px',
          padding: '4px 10px',
          color: 'var(--text-secondary)',
          fontFamily: "'Space Grotesk', sans-serif",
          fontSize: '11px',
          fontWeight: 600,
          cursor: 'pointer',
          letterSpacing: '0.03em',
        }}
      >
        Ver completo
      </button>
    </footer>
  );
}
