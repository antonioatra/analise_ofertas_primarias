'use client';

import React, { useEffect, useRef, useState } from 'react';
import { Info } from 'lucide-react';

export interface FonteRef {
  /** Ex.: "BCB SGS", "CVM R160", "ANBIMA Mercado Secundário". */
  nome: string;
  /** URL primária. Pode ser sentinela tipo "prospecto_preliminar" (não-clicável). */
  url: string;
  /** Detalhe textual: "Série 11 — SELIC efetiva", "IPCA 12m via SGS 13522". */
  descricao?: string;
  /** ISO YYYY-MM-DD — quando o dado foi puxado da fonte. */
  data_coleta?: string;
  /** ISO YYYY-MM-DD — data a que o dado se refere (≠ coleta). */
  data_referencia?: string;
  /** Tamanho da amostra usada (quando aplicável). */
  amostra?: number;
  /** Selo opcional repetindo a confiança da métrica. */
  confianca?: 'baixa' | 'media' | 'alta' | null;
  /** Texto extra livre (degradação consciente, fallback usado etc). */
  nota?: string;
}

interface Props extends FonteRef {
  /** Texto opcional ao lado do ícone. Default: ícone sozinho. */
  label?: string;
  size?: 'sm' | 'md';
}

function fmtData(iso?: string): string | null {
  if (!iso) return null;
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString('pt-BR');
  } catch {
    return iso;
  }
}

const URL_REGEX = /^https?:\/\//i;

/**
 * D18 — Botão "ver fonte" reutilizável ao lado de qualquer número exibido.
 *
 * Popover com fonte canônica + URL primária + datas de coleta/referência.
 * Click-outside e Esc fecham. Sentinelas como "prospecto_preliminar"
 * (fonte composta do dossiê da oferta) são renderizadas como texto.
 */
export function VerFonte({
  nome,
  url,
  descricao,
  data_coleta,
  data_referencia,
  amostra,
  confianca,
  nota,
  label,
  size = 'sm',
}: Props) {
  const [aberto, setAberto] = useState(false);
  const containerRef = useRef<HTMLSpanElement | null>(null);

  useEffect(() => {
    if (!aberto) return;
    function onDocClick(e: MouseEvent) {
      if (!containerRef.current?.contains(e.target as Node)) setAberto(false);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') setAberto(false);
    }
    document.addEventListener('mousedown', onDocClick);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      document.removeEventListener('keydown', onKey);
    };
  }, [aberto]);

  const dim = size === 'sm' ? 12 : 14;
  const urlClicavel = URL_REGEX.test(url);
  const dColeta = fmtData(data_coleta);
  const dRef = fmtData(data_referencia);

  return (
    <span ref={containerRef} style={{ position: 'relative', display: 'inline-flex', alignItems: 'center' }}>
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setAberto((v) => !v);
        }}
        aria-label={`Ver fonte de ${nome}`}
        aria-expanded={aberto}
        title="Ver fonte"
        className="no-print"
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 4,
          padding: label ? '2px 6px' : 2,
          background: aberto ? 'var(--primary-glow)' : 'transparent',
          border: '1px solid',
          borderColor: aberto ? 'var(--primary)' : 'transparent',
          borderRadius: 6,
          color: aberto ? 'var(--primary)' : 'var(--text-muted)',
          cursor: 'pointer',
          fontSize: 10,
          letterSpacing: '0.04em',
          lineHeight: 1,
          verticalAlign: 'middle',
        }}
      >
        <Info size={dim} />
        {label && <span style={{ fontWeight: 600 }}>{label}</span>}
      </button>

      {aberto && (
        <div
          role="dialog"
          className="no-print"
          style={{
            position: 'absolute',
            top: 'calc(100% + 6px)',
            right: 0,
            zIndex: 20,
            minWidth: 260,
            maxWidth: 340,
            background: 'var(--surface)',
            border: '1px solid var(--border-strong)',
            borderRadius: 8,
            boxShadow: '0 12px 32px -8px rgba(11, 28, 48, 0.20), 0 4px 12px rgba(11, 28, 48, 0.08)',
            padding: '14px 16px',
            color: 'var(--text-primary)',
            fontSize: 12,
            textAlign: 'left',
            fontWeight: 400,
            letterSpacing: 'normal',
          }}
        >
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10, fontWeight: 700, letterSpacing: '0.12em', color: 'var(--primary)', marginBottom: 6, textTransform: 'uppercase' }}>
            Fonte Primária
          </div>
          <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 4, color: 'var(--text-primary)' }}>{nome}</div>

          {descricao && (
            <div style={{ color: 'var(--text-secondary)', marginBottom: 8, lineHeight: 1.45 }}>{descricao}</div>
          )}

          <div style={{ borderTop: '1px solid var(--border)', paddingTop: 8, display: 'grid', gap: 4 }}>
            {urlClicavel ? (
              <a
                href={url}
                target="_blank"
                rel="noreferrer"
                style={{ color: 'var(--primary)', fontSize: 11, wordBreak: 'break-all', fontWeight: 500 }}
              >
                {url}
              </a>
            ) : (
              <span style={{ color: 'var(--text-muted)', fontSize: 11, fontStyle: 'italic' }}>
                {/* Sentinelas tipo "prospecto_preliminar" não têm URL pública. */}
                {url} (sem URL pública)
              </span>
            )}

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 14px', fontSize: 11, color: 'var(--text-muted)' }}>
              {dColeta && <span>Coleta: <strong style={{ color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>{dColeta}</strong></span>}
              {dRef && <span>Referência: <strong style={{ color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>{dRef}</strong></span>}
              {typeof amostra === 'number' && (
                <span>Amostra: <strong style={{ color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>{amostra}</strong></span>
              )}
              {confianca && (
                <span>Confiança: <strong style={{ color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>{confianca.toUpperCase()}</strong></span>
              )}
            </div>

            {nota && (
              <div style={{ marginTop: 6, fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.45 }}>
                {nota}
              </div>
            )}
          </div>
        </div>
      )}
    </span>
  );
}
