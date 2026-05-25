'use client';

import React, { useState, useEffect } from 'react';
import { usePathname } from 'next/navigation';
import { SeloDemoToggle } from '@/src/components/SeloDemo';

export function Sidebar() {
  const pathname = usePathname();
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  const getLinkStyle = (path: string) => {
    const isActive = pathname === path;
    if (isActive) {
      return {
        color: 'var(--primary)',
        padding: '9px 12px',
        borderRadius: '6px',
        backgroundColor: 'var(--primary-tint)',
        borderLeft: '2px solid var(--primary)',
        paddingLeft: '10px',
        fontSize: '14px',
        fontWeight: 600,
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
        textDecoration: 'none'
      };
    }
    return {
      color: 'var(--text-secondary)',
      padding: '9px 12px',
      borderRadius: '6px',
      fontSize: '14px',
      fontWeight: 500,
      display: 'flex',
      alignItems: 'center',
      gap: '8px',
      textDecoration: 'none',
      borderLeft: '2px solid transparent',
      paddingLeft: '10px'
    };
  };

  if (!mounted) return null; // Avoid hydration mismatch

  return (
    <aside style={{
      width: '244px',
      backgroundColor: 'var(--surface-2)',
      borderRight: '1px solid var(--border)',
      padding: '28px 16px 16px',
      display: 'flex',
      flexDirection: 'column'
    }}>
      <div style={{ padding: '0 6px 28px' }}>
        <div style={{
          fontFamily: 'var(--font-serif)',
          fontSize: '26px',
          fontWeight: 500,
          color: 'var(--primary-dark)',
          letterSpacing: '-0.025em',
          lineHeight: 1,
          marginBottom: '6px'
        }}>Radar</div>
        <div style={{
          fontFamily: 'var(--font-mono)',
          fontSize: '10px',
          color: 'var(--text-muted)',
          letterSpacing: '0.14em',
          textTransform: 'uppercase'
        }}>Decisões de Mercado</div>
      </div>

      <nav style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
        <a href="/" style={getLinkStyle('/')}>📊 Dashboard Macro</a>
        <a href="/screener" style={getLinkStyle('/screener')}>🔍 Screener</a>
        <a href="/renda-variavel" style={getLinkStyle('/renda-variavel')}>📈 Renda Variável</a>
        <a href="/fiis/emissoes" style={getLinkStyle('/fiis/emissoes')}>🏢 Emissões FII</a>
        <a href="/raio-x" style={getLinkStyle('/raio-x')}>🧪 Raio-X XAI</a>
        <a href="/copiloto" style={getLinkStyle('/copiloto')}>💬 Co-Piloto AI</a>
        <a href="/relatorio" style={getLinkStyle('/relatorio')}>📄 Relatório</a>
      </nav>

      <div style={{ marginTop: 'auto', padding: '16px 6px 0', borderTop: '1px solid var(--border)' }}>
        <div style={{
          fontFamily: 'var(--font-mono)',
          fontSize: '10px',
          fontWeight: 600,
          letterSpacing: '0.10em',
          textTransform: 'uppercase',
          color: 'var(--text-muted)',
          marginBottom: '10px'
        }}>Sistema</div>
        <div style={{ fontSize: '12.5px', color: 'var(--text-secondary)', lineHeight: 1.8 }}>
          <div>Fontes: <span style={{ color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>45</span></div>
          <div>Ofertas: <span style={{ color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>342</span> ativas</div>
          <div>Motor XAI: <span style={{ color: 'var(--text-primary)' }}>Ativo</span></div>
          <div style={{ marginTop: '8px', color: 'var(--success)', fontFamily: 'var(--font-mono)', fontSize: '11px', letterSpacing: '0.04em' }}>● CONECTADO</div>
        </div>
        <SeloDemoToggle />
      </div>
    </aside>
  );
}
