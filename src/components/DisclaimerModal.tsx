'use client';

import React, { useEffect, useState, useSyncExternalStore } from 'react';
import { ShieldAlert, X } from 'lucide-react';
import {
  DISCLAIMER_TEXTO,
  getDisclaimerAceite,
  setDisclaimerAceite,
  onDisclaimerAceiteChange,
  onAbrirDisclaimerModal,
} from '@/src/lib/disclaimer';

// SSR-safe: server snapshot = true (assume aceito) para evitar flash do modal
// antes da hidratação. No client, lê o valor real e re-renderiza.
function useDisclaimerAceite(): boolean {
  return useSyncExternalStore(
    (cb) => onDisclaimerAceiteChange(cb),
    () => getDisclaimerAceite(),
    () => true,
  );
}

// Modal de disclaimer regulatório.
// - No primeiro acesso (sem aceite registrado): abre sozinho após hidratar.
// - Pode ser reaberto a qualquer momento via `abrirDisclaimerModal()`
//   (botão "Ver completo" no DisclaimerFooter).
// O texto integral vem do parecer §2.3 (CVM Res. 19/20).
export function DisclaimerModal() {
  const aceito = useDisclaimerAceite();
  const [manualOpen, setManualOpen] = useState(false);
  const aberto = manualOpen || !aceito;

  useEffect(() => onAbrirDisclaimerModal(() => setManualOpen(true)), []);

  function aceitar() {
    setDisclaimerAceite(true);
    setManualOpen(false);
  }

  function fechar() {
    // Só permite fechar sem aceitar se já houver aceite anterior.
    if (aceito) setManualOpen(false);
  }

  if (!aberto) return null;

  return (
    <div
      className="no-print"
      role="dialog"
      aria-modal="true"
      aria-labelledby="disclaimer-modal-title"
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(0, 0, 0, 0.65)',
        backdropFilter: 'blur(4px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 1000,
        padding: '24px',
      }}
      onClick={fechar}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          background: 'linear-gradient(135deg, #102034 0%, #1b2b3f 100%)',
          border: '1px solid var(--border)',
          borderRadius: '12px',
          maxWidth: '560px',
          width: '100%',
          padding: '28px',
          boxShadow: '0 20px 60px rgba(0, 0, 0, 0.5)',
          color: 'var(--text-primary)',
          fontFamily: "'Inter', sans-serif",
          position: 'relative',
        }}
      >
        {aceito && (
          <button
            type="button"
            onClick={fechar}
            aria-label="Fechar"
            style={{
              position: 'absolute',
              top: '12px',
              right: '12px',
              background: 'transparent',
              border: 'none',
              color: 'var(--text-muted)',
              cursor: 'pointer',
              padding: '6px',
              borderRadius: '6px',
            }}
          >
            <X size={18} />
          </button>
        )}

        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '16px' }}>
          <ShieldAlert size={22} style={{ color: 'var(--warning, #F59E0B)' }} />
          <h2
            id="disclaimer-modal-title"
            style={{
              fontFamily: "'Space Grotesk', sans-serif",
              fontSize: '18px',
              fontWeight: 600,
              margin: 0,
              color: 'var(--text-primary)',
            }}
          >
            Aviso regulatório
          </h2>
        </div>

        <p
          style={{
            fontSize: '14px',
            lineHeight: 1.65,
            color: 'var(--text-secondary)',
            margin: '0 0 20px 0',
          }}
        >
          {DISCLAIMER_TEXTO}
        </p>

        <div
          style={{
            fontSize: '11px',
            color: 'var(--text-muted)',
            lineHeight: 1.5,
            marginBottom: '20px',
            paddingTop: '12px',
            borderTop: '1px solid var(--border)',
          }}
        >
          Base normativa: CVM Resolução 19/2021 (consultoria de valores mobiliários) e CVM
          Resolução 20/2021 (análise de valores mobiliários). Este aviso fica registrado em
          cookie por 1 ano.
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
          <button
            type="button"
            onClick={aceitar}
            style={{
              background: 'var(--accent, #0566d9)',
              color: '#ffffff',
              border: 'none',
              borderRadius: '8px',
              padding: '10px 20px',
              fontFamily: "'Space Grotesk', sans-serif",
              fontSize: '13px',
              fontWeight: 600,
              letterSpacing: '0.03em',
              cursor: 'pointer',
            }}
          >
            Li e concordo
          </button>
        </div>
      </div>
    </div>
  );
}
