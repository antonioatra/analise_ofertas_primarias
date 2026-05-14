'use client';

import React, { useSyncExternalStore } from 'react';
import { FlaskConical } from 'lucide-react';
import { getDemoMode, onDemoModeChange, setDemoMode } from '@/src/lib/demoMode';

// Hook SSR-safe: lê localStorage só no client e re-renderiza quando muda.
function useDemoMode(): boolean {
  return useSyncExternalStore(
    (cb) => onDemoModeChange(cb),
    () => getDemoMode(),
    () => false, // server snapshot — sempre false na SSR para evitar mismatch
  );
}

// Faixa fina no topo da área principal — visível em todas as páginas
// quando o modo demo está ativo.
export function SeloDemo() {
  const ativo = useDemoMode();
  if (!ativo) return null;

  return (
    <div
      role="status"
      style={{
        background: 'linear-gradient(90deg, rgba(245, 158, 11, 0.18), rgba(239, 68, 68, 0.10))',
        borderBottom: '1px solid rgba(245, 158, 11, 0.45)',
        padding: '8px 24px',
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        color: 'var(--warning, #F59E0B)',
        fontFamily: "'Space Grotesk', sans-serif",
        fontSize: '12px',
        fontWeight: 700,
        letterSpacing: '0.06em',
        textTransform: 'uppercase',
      }}
    >
      <FlaskConical size={14} />
      <span>DEMO MODE — dados sintéticos (não usar para decisão real)</span>
    </div>
  );
}

// Toggle compacto pro Sidebar — liga/desliga o modo demo.
export function SeloDemoToggle() {
  const ativo = useDemoMode();

  function toggle() {
    setDemoMode(!ativo);
    // Recarrega para refazer todos os fetches com o header novo.
    if (typeof window !== 'undefined') window.location.reload();
  }

  return (
    <button
      onClick={toggle}
      title={ativo ? 'Modo demo ativo — clique para desligar' : 'Ativar modo demo (dados sintéticos)'}
      style={{
        marginTop: '12px',
        width: '100%',
        background: ativo ? 'rgba(245, 158, 11, 0.12)' : 'transparent',
        border: `1px solid ${ativo ? 'rgba(245, 158, 11, 0.45)' : 'var(--border)'}`,
        borderRadius: '6px',
        padding: '8px 10px',
        cursor: 'pointer',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        color: ativo ? 'var(--warning, #F59E0B)' : 'var(--text-secondary)',
        fontFamily: "'Space Grotesk', sans-serif",
        fontSize: '11px',
        fontWeight: 600,
        letterSpacing: '0.04em',
      }}
    >
      <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
        <FlaskConical size={12} /> DEMO MODE
      </span>
      <span
        style={{
          width: '28px',
          height: '14px',
          borderRadius: '9999px',
          background: ativo ? 'var(--warning, #F59E0B)' : 'rgba(255,255,255,0.10)',
          position: 'relative',
          transition: 'background 0.2s',
        }}
      >
        <span
          style={{
            position: 'absolute',
            top: '1px',
            left: ativo ? '15px' : '1px',
            width: '12px',
            height: '12px',
            borderRadius: '50%',
            background: '#fff',
            transition: 'left 0.2s',
          }}
        />
      </span>
    </button>
  );
}
