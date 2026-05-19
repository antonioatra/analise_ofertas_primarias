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
        color: 'var(--text-primary)',
        padding: '10px 12px',
        borderRadius: '8px',
        backgroundColor: 'rgba(5, 102, 217, 0.1)',
        border: '1px solid rgba(5, 102, 217, 0.3)',
        fontSize: '14px',
        fontWeight: 500,
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
        textDecoration: 'none'
      };
    }
    return {
      color: 'var(--text-secondary)',
      padding: '10px 12px',
      borderRadius: '8px',
      fontSize: '14px',
      fontWeight: 500,
      display: 'flex',
      alignItems: 'center',
      gap: '8px',
      textDecoration: 'none',
      border: '1px solid transparent'
    };
  };

  if (!mounted) return null; // Avoid hydration mismatch

  return (
    <aside style={{
      width: '240px',
      backgroundColor: 'var(--surface)',
      borderRight: '1px solid var(--border)',
      padding: '24px 16px',
      display: 'flex',
      flexDirection: 'column'
    }}>
      <div style={{ textAlign: 'center', marginBottom: '32px' }}>
        <div style={{
          fontFamily: "'Space Grotesk', sans-serif",
          fontSize: '24px',
          fontWeight: 700,
          color: 'var(--text-primary)',
          letterSpacing: '-0.02em',
          marginBottom: '4px'
        }}>📊 RADAR</div>
        <div style={{
          fontSize: '12px',
          color: 'var(--text-muted)',
          letterSpacing: '0.04em'
        }}>Decisões de Mercado</div>
      </div>

      <nav style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <a href="/" style={getLinkStyle('/')}>📊 Dashboard Macro</a>
        <a href="/screener" style={getLinkStyle('/screener')}>🔍 Screener</a>
        <a href="/renda-variavel" style={getLinkStyle('/renda-variavel')}>📈 Renda Variável</a>
        <a href="/fiis/emissoes" style={getLinkStyle('/fiis/emissoes')}>🏢 Emissões FII</a>
        <a href="/raio-x" style={getLinkStyle('/raio-x')}>🧪 Raio-X XAI</a>
        <a href="/copiloto" style={getLinkStyle('/copiloto')}>💬 Co-Piloto AI</a>
        <a href="/relatorio" style={getLinkStyle('/relatorio')}>📄 Relatório</a>
      </nav>

      <div style={{ marginTop: 'auto', padding: '16px 0', borderTop: '1px solid var(--border)' }}>
        <div style={{
          fontFamily: "'Space Grotesk', sans-serif",
          fontSize: '10px',
          fontWeight: 600,
          letterSpacing: '0.05em',
          textTransform: 'uppercase',
          color: 'var(--text-muted)',
          marginBottom: '8px'
        }}>SISTEMA</div>
        <div style={{ fontSize: '12px', color: 'var(--text-secondary)', lineHeight: 1.8 }}>
          <div>📡 Fontes: 45</div>
          <div>📋 Ofertas: 342 ativas</div>
          <div>🧠 Motor XAI: Ativo</div>
          <div style={{ marginTop: '8px', color: 'var(--success)' }}>● Conectado</div>
        </div>
        <SeloDemoToggle />
      </div>
    </aside>
  );
}
