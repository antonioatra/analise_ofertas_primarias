'use client';

import React, { Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { GitCompare, ArrowLeft, Trophy, Equal, AlertTriangle, ChevronRight } from 'lucide-react';
import { fetchCompare, fetchOferta, isAbortError } from '@/src/lib/api';
import { ErroFonte, propsDoErro } from '@/src/components/ErroFonte';
import type { ComparacaoOfertas, Oferta } from '@/src/data/mockData';

const COR = {
  vencedor: 'rgba(78, 222, 163, 0.18)',
  vencedorTxt: 'var(--success)',
  perdedor: 'rgba(239, 68, 68, 0.10)',
  perdedorTxt: 'var(--danger)',
  empate: 'rgba(245, 158, 11, 0.12)',
  empateTxt: 'var(--warning)',
  na: 'rgba(255,255,255,0.04)',
  naTxt: 'var(--text-muted)',
};

function pillVencedor(v: string) {
  if (v === 'A') return { bg: COR.vencedor, color: COR.vencedorTxt, label: 'A' };
  if (v === 'B') return { bg: COR.vencedor, color: COR.vencedorTxt, label: 'B' };
  if (v === 'empate') return { bg: COR.empate, color: COR.empateTxt, label: '=' };
  return { bg: COR.na, color: COR.naTxt, label: 'n/a' };
}

// D15 — Next 16 exige Suspense ao redor de useSearchParams (prerender-safe).
export default function ComparePage() {
  return (
    <Suspense fallback={<div style={{ maxWidth: '800px', margin: '0 auto', padding: '40px 0' }}>Carregando…</div>}>
      <ComparePageContent />
    </Suspense>
  );
}

function ComparePageContent() {
  const params = useSearchParams();
  const idA = params.get('a');
  const idB = params.get('b');

  const [comp, setComp] = useState<ComparacaoOfertas | null>(null);
  const [a, setA] = useState<Oferta | null>(null);
  const [b, setB] = useState<Oferta | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [erroFonte, setErroFonte] = useState<ReturnType<typeof propsDoErro> | null>(null);

  useEffect(() => {
    if (!idA || !idB) {
      setErro('IDs de oferta não informados. Use /compare?a=OF-XXXX&b=OF-YYYY.');
      return;
    }
    if (idA === idB) {
      setErro('Os dois IDs precisam ser diferentes.');
      return;
    }
    const ctrl = new AbortController();
    (async () => {
      try {
        const [c, oa, ob] = await Promise.all([
          fetchCompare(idA, idB, ctrl.signal),
          fetchOferta(idA, ctrl.signal),
          fetchOferta(idB, ctrl.signal),
        ]);
        setComp(c);
        setA(oa);
        setB(ob);
      } catch (err) {
        if (isAbortError(err)) return;
        setErroFonte(propsDoErro(err));
      }
    })();
    return () => ctrl.abort();
  }, [idA, idB]);

  if (erro) {
    return (
      <div style={{ maxWidth: '800px', margin: '0 auto', padding: '40px 0' }}>
        <Link href="/screener" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', color: 'var(--text-muted)', marginBottom: '24px', fontSize: '14px' }}>
          <ArrowLeft size={16} /> Voltar para o Screener
        </Link>
        <div style={{ background: 'var(--surface)', border: '1px solid var(--danger)', borderRadius: '12px', padding: '32px' }}>
          <h2 style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '12px' }}>
            <AlertTriangle color="var(--danger)" /> Erro
          </h2>
          <p style={{ color: 'var(--text-secondary)' }}>{erro}</p>
        </div>
      </div>
    );
  }

  if (!comp || !a || !b) {
    return (
      <div style={{ maxWidth: '800px', margin: '0 auto', padding: '40px 0' }}>
        <Link href="/screener" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', color: 'var(--text-muted)', marginBottom: '24px', fontSize: '14px' }}>
          <ArrowLeft size={16} /> Voltar para o Screener
        </Link>
        {erroFonte ? <ErroFonte {...erroFonte} /> : <div style={{ padding: '40px' }}>Carregando comparação…</div>}
      </div>
    );
  }

  const vencedor = comp.vencedor_geral;
  const aVence = vencedor === 'A';
  const bVence = vencedor === 'B';
  const empate = vencedor === 'empate';

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
      <Link href="/screener" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', color: 'var(--text-muted)', marginBottom: '24px', fontSize: '14px', textDecoration: 'none' }}>
        <ArrowLeft size={16} /> Voltar para o Screener
      </Link>

      <h1 className="flex items-center" style={{ marginBottom: '8px' }}>
        <GitCompare style={{ marginRight: '12px', color: 'var(--primary-light)' }} />
        Comparador Head-to-Head
      </h1>
      <p style={{ marginBottom: '32px' }}>
        Decomposição por critério ponderado. {empate ? 'Resultado: empate técnico.' : `Vencedor: oferta ${vencedor}.`}
      </p>

      {comp.alerta_compatibilidade && (
        <div style={{
          background: 'rgba(245, 158, 11, 0.08)',
          border: '1px solid rgba(245, 158, 11, 0.3)',
          borderLeft: '4px solid var(--warning)',
          borderRadius: '8px',
          padding: '12px 16px',
          marginBottom: '24px',
          color: 'var(--warning)',
          fontSize: '14px',
          display: 'flex',
          alignItems: 'center',
          gap: '12px',
        }}>
          <AlertTriangle size={18} />
          <span>{comp.alerta_compatibilidade}</span>
        </div>
      )}

      {/* Cards lado a lado com score + vencedor */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr auto 1fr', gap: '24px', marginBottom: '32px', alignItems: 'stretch' }}>
        <OfertaCard label="A" oferta={a} score={comp.score_a} vence={aVence} />
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '0 8px' }}>
          {empate ? <Equal size={32} color="var(--warning)" /> : <Trophy size={32} color="var(--success)" />}
          <div style={{ fontFamily: "'Space Grotesk'", fontSize: '13px', color: 'var(--text-muted)', marginTop: '8px', textAlign: 'center' }}>
            margem<br />
            <span style={{ color: 'var(--text-primary)', fontSize: '18px' }}>
              {Math.abs(comp.score_a - comp.score_b).toFixed(1)} pts
            </span>
          </div>
        </div>
        <OfertaCard label="B" oferta={b} score={comp.score_b} vence={bVence} />
      </div>

      {/* Síntese */}
      <div style={{
        background: 'linear-gradient(to right, #102034, #1b2b3f)',
        borderLeft: '4px solid var(--primary)',
        borderRadius: '12px',
        padding: '24px',
        marginBottom: '32px',
      }}>
        <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--primary-light)', letterSpacing: '0.05em', marginBottom: '12px' }}>
          🧠 SÍNTESE DA COMPARAÇÃO
        </div>
        <p style={{ fontSize: '15px', lineHeight: 1.7, color: 'var(--text-primary)' }}>
          {comp.sintese}
        </p>
      </div>

      {/* Tabela de critérios */}
      <h3 style={{ marginBottom: '16px' }}>Decomposição por critério</h3>
      <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '12px', overflow: 'hidden', marginBottom: '32px' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ background: 'var(--surface-hover)' }}>
              <th style={{ padding: '12px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>CRITÉRIO</th>
              <th style={{ padding: '12px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>A — {a.emissor}</th>
              <th style={{ padding: '12px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>B — {b.emissor}</th>
              <th style={{ padding: '12px 16px', textAlign: 'center', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>VENCE</th>
              <th style={{ padding: '12px 16px', textAlign: 'right', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>PESO</th>
            </tr>
          </thead>
          <tbody>
            {comp.criterios.map((crit, i) => {
              const pill = pillVencedor(crit.vencedor);
              return (
                <tr key={i} style={{ borderTop: '1px solid var(--border)' }}>
                  <td style={{ padding: '14px 16px', verticalAlign: 'top' }}>
                    <div style={{ fontWeight: 500, color: 'var(--text-primary)' }}>{crit.criterio}</div>
                    <div style={{ fontSize: '13px', color: 'var(--text-muted)', marginTop: '4px', lineHeight: 1.5 }}>
                      {crit.explicacao}
                    </div>
                  </td>
                  <td style={{
                    padding: '14px 16px',
                    fontFamily: "'Space Grotesk'",
                    fontSize: '14px',
                    color: crit.vencedor === 'A' ? 'var(--success)' : 'var(--text-primary)',
                    fontWeight: crit.vencedor === 'A' ? 600 : 400,
                  }}>
                    {crit.valor_a}
                  </td>
                  <td style={{
                    padding: '14px 16px',
                    fontFamily: "'Space Grotesk'",
                    fontSize: '14px',
                    color: crit.vencedor === 'B' ? 'var(--success)' : 'var(--text-primary)',
                    fontWeight: crit.vencedor === 'B' ? 600 : 400,
                  }}>
                    {crit.valor_b}
                  </td>
                  <td style={{ padding: '14px 16px', textAlign: 'center' }}>
                    <span style={{
                      display: 'inline-block',
                      minWidth: '40px',
                      padding: '4px 12px',
                      borderRadius: '9999px',
                      background: pill.bg,
                      color: pill.color,
                      fontFamily: "'Space Grotesk'",
                      fontSize: '13px',
                      fontWeight: 600,
                    }}>{pill.label}</span>
                  </td>
                  <td style={{ padding: '14px 16px', textAlign: 'right', color: 'var(--text-muted)', fontFamily: "'Space Grotesk'", fontSize: '13px' }}>
                    {(crit.peso * 100).toFixed(0)}%
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Recomendações por perfil */}
      <h3 style={{ marginBottom: '16px' }}>Recomendações por perfil</h3>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '16px', marginBottom: '32px' }}>
        <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '12px', padding: '20px', borderLeft: '3px solid var(--success)' }}>
          <div style={{ fontSize: '11px', fontWeight: 600, color: 'var(--success)', letterSpacing: '0.05em', marginBottom: '12px' }}>
            🛡 CONSERVADOR
          </div>
          <p style={{ fontSize: '14px', lineHeight: 1.6, color: 'var(--text-primary)' }} dangerouslySetInnerHTML={{ __html: comp.recomendacao_conservador.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>') }} />
        </div>
        <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '12px', padding: '20px', borderLeft: '3px solid var(--warning)' }}>
          <div style={{ fontSize: '11px', fontWeight: 600, color: 'var(--warning)', letterSpacing: '0.05em', marginBottom: '12px' }}>
            ⚡ ARROJADO
          </div>
          <p style={{ fontSize: '14px', lineHeight: 1.6, color: 'var(--text-primary)' }} dangerouslySetInnerHTML={{ __html: comp.recomendacao_arrojado.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>') }} />
        </div>
      </div>

      <div style={{ display: 'flex', gap: '12px' }}>
        <Link href={`/raio-x?id=${a.id}`} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '10px 16px', borderRadius: '8px', border: '1px solid var(--border)', color: 'var(--text-primary)', textDecoration: 'none', fontSize: '14px' }}>
          Raio-X de A <ChevronRight size={14} />
        </Link>
        <Link href={`/raio-x?id=${b.id}`} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '10px 16px', borderRadius: '8px', border: '1px solid var(--border)', color: 'var(--text-primary)', textDecoration: 'none', fontSize: '14px' }}>
          Raio-X de B <ChevronRight size={14} />
        </Link>
      </div>
    </div>
  );
}

function OfertaCard({ label, oferta, score, vence }: { label: 'A' | 'B'; oferta: Oferta; score: number; vence: boolean }) {
  return (
    <div style={{
      background: vence ? 'linear-gradient(to bottom, rgba(78, 222, 163, 0.06), var(--surface))' : 'var(--surface)',
      border: vence ? '1px solid rgba(78, 222, 163, 0.4)' : '1px solid var(--border)',
      borderRadius: '12px',
      padding: '24px',
      position: 'relative',
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
        <span style={{
          fontFamily: "'Space Grotesk'",
          fontSize: '32px',
          fontWeight: 700,
          color: vence ? 'var(--success)' : 'var(--text-muted)',
        }}>{label}</span>
        {vence && <Trophy size={20} color="var(--success)" />}
      </div>
      <div style={{ fontSize: '20px', fontWeight: 600, marginBottom: '4px' }}>{oferta.emissor}</div>
      <div style={{ color: 'var(--text-muted)', fontSize: '13px', marginBottom: '12px' }}>
        {oferta.tipo} · {oferta.indexador} {oferta.taxa}{oferta.unidade} · {oferta.prazo_label}
      </div>
      <div style={{ fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em', marginBottom: '4px' }}>
        SCORE PONDERADO
      </div>
      <div style={{
        fontFamily: "'Space Grotesk'",
        fontSize: '36px',
        fontWeight: 700,
        color: vence ? 'var(--success)' : 'var(--text-primary)',
        lineHeight: 1,
      }}>
        {score.toFixed(1)}<span style={{ fontSize: '18px', color: 'var(--text-muted)' }}>/100</span>
      </div>
      <div style={{ marginTop: '12px', height: '6px', background: 'var(--background)', borderRadius: '3px', overflow: 'hidden' }}>
        <div style={{
          width: `${score}%`,
          height: '100%',
          background: vence ? 'var(--success)' : 'var(--primary)',
          transition: 'width 600ms ease-out',
        }} />
      </div>
    </div>
  );
}
