'use client';

import React, { Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { GitCompare, ArrowLeft, Trophy, Equal, AlertTriangle, ChevronRight, ShieldAlert, CheckCircle2 } from 'lucide-react';
import { fetchCompare, fetchEmissaoFII, fetchOferta, fetchOfertaRV, isAbortError } from '@/src/lib/api';
import { ErroFonte, propsDoErro } from '@/src/components/ErroFonte';
import { SeloConfianca } from '@/src/components/SeloConfianca';
import { VerFonte } from '@/src/components/VerFonte';
import { FONTES, fonteDaUrl } from '@/src/lib/fontes';
import type { ComparacaoScore, EmissaoFII, Oferta, OfertaRV } from '@/src/data/mockData';

type TipoCompare = 'rf' | 'rv' | 'fii_emissao';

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

interface CardData {
  id: string;
  titulo: string;
  subtitulo: string;
  // D22h — Selo "✔ prospecto" no card (RF). FII também ganha quando o pipeline FII estiver curado em batch.
  taxaProspecto?: {
    pagina: number | null;
    trecho: string | null;
    url: string | null;
  };
}

function toCard(o: Oferta | OfertaRV | EmissaoFII, tipo: TipoCompare): CardData {
  if (tipo === 'rv') {
    const rv = o as OfertaRV;
    const faixa =
      rv.preco_minimo != null && rv.preco_maximo != null
        ? `R$ ${rv.preco_minimo.toFixed(2)}–${rv.preco_maximo.toFixed(2)}`
        : '—';
    return {
      id: rv.id,
      titulo: rv.emissor,
      subtitulo: `${rv.tipo_oferta}${rv.setor ? ` · ${rv.setor}` : ''} · ${faixa}`,
    };
  }
  if (tipo === 'fii_emissao') {
    const fii = o as EmissaoFII;
    const vol = fii.volume_total != null
      ? `R$ ${(fii.volume_total / 1_000_000).toFixed(1)} mi`
      : '—';
    const preco = fii.preco_emissao != null ? `R$ ${fii.preco_emissao.toFixed(2)}/cota` : '—';
    return {
      id: fii.id,
      titulo: fii.nome_fundo,
      subtitulo: `${fii.numero_emissao}ª emissão · ${fii.gestora} · ${vol} · ${preco}`,
    };
  }
  const rf = o as Oferta;
  return {
    id: rf.id,
    titulo: rf.emissor,
    subtitulo: `${rf.tipo} · ${rf.indexador} ${rf.taxa}${rf.unidade} · ${rf.prazo_label}`,
    taxaProspecto: rf.taxa_estimada === false
      ? { pagina: rf.taxa_pagina ?? null, trecho: rf.taxa_trecho ?? null, url: rf.prospecto_url ?? null }
      : undefined,
  };
}

function ComparePageContent() {
  const params = useSearchParams();
  const idA = params.get('a');
  const idB = params.get('b');
  const tipoParam = (params.get('tipo') || 'rf').toLowerCase();
  const tipo: TipoCompare = tipoParam === 'rv' ? 'rv' : tipoParam === 'fii_emissao' ? 'fii_emissao' : 'rf';

  // Validação derivada — não vai pra state pra não cascatear renders no effect.
  const erroValidacao: string | null =
    !idA || !idB
      ? 'IDs de oferta não informados. Use /compare?a=...&b=...&tipo=rf|rv.'
      : idA === idB
        ? 'Os dois IDs precisam ser diferentes.'
        : null;

  const [comp, setComp] = useState<ComparacaoScore | null>(null);
  const [a, setA] = useState<CardData | null>(null);
  const [b, setB] = useState<CardData | null>(null);
  // D22b — guardamos a Oferta crua (RF) pra render o painel comparativo de
  // estrutura (lastro/garantias/devedores) abaixo da tabela. D22c espelha
  // o mesmo padrão para EmissaoFII com campos específicos do slice FII.
  const [ofertaA, setOfertaA] = useState<Oferta | null>(null);
  const [ofertaB, setOfertaB] = useState<Oferta | null>(null);
  const [emissaoA, setEmissaoA] = useState<EmissaoFII | null>(null);
  const [emissaoB, setEmissaoB] = useState<EmissaoFII | null>(null);
  const [erroFonte, setErroFonte] = useState<ReturnType<typeof propsDoErro> | null>(null);

  useEffect(() => {
    if (erroValidacao || !idA || !idB) return;
    const ctrl = new AbortController();
    (async () => {
      try {
        if (tipo === 'rv') {
          const [c, oa, ob] = await Promise.all([
            fetchCompare(idA, idB, 'rv', ctrl.signal),
            fetchOfertaRV(idA, ctrl.signal),
            fetchOfertaRV(idB, ctrl.signal),
          ]);
          setComp(c);
          setA(toCard(oa, 'rv'));
          setB(toCard(ob, 'rv'));
        } else if (tipo === 'fii_emissao') {
          const [c, oa, ob] = await Promise.all([
            fetchCompare(idA, idB, 'fii_emissao', ctrl.signal),
            fetchEmissaoFII(idA, ctrl.signal),
            fetchEmissaoFII(idB, ctrl.signal),
          ]);
          setComp(c);
          setA(toCard(oa, 'fii_emissao'));
          setB(toCard(ob, 'fii_emissao'));
          setEmissaoA(oa);
          setEmissaoB(ob);
        } else {
          const [c, oa, ob] = await Promise.all([
            fetchCompare(idA, idB, 'rf', ctrl.signal),
            fetchOferta(idA, ctrl.signal),
            fetchOferta(idB, ctrl.signal),
          ]);
          setComp(c);
          setA(toCard(oa, 'rf'));
          setB(toCard(ob, 'rf'));
          setOfertaA(oa);
          setOfertaB(ob);
        }
      } catch (err) {
        if (isAbortError(err)) return;
        setErroFonte(propsDoErro(err));
      }
    })();
    return () => ctrl.abort();
  }, [idA, idB, tipo, erroValidacao]);

  if (erroValidacao) {
    return (
      <div style={{ maxWidth: '800px', margin: '0 auto', padding: '40px 0' }}>
        <Link href="/screener" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', color: 'var(--text-muted)', marginBottom: '24px', fontSize: '14px' }}>
          <ArrowLeft size={16} /> Voltar
        </Link>
        <div style={{ background: 'var(--surface)', border: '1px solid var(--danger)', borderRadius: '12px', padding: '32px' }}>
          <h2 style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '12px' }}>
            <AlertTriangle color="var(--danger)" /> Erro
          </h2>
          <p style={{ color: 'var(--text-secondary)' }}>{erroValidacao}</p>
        </div>
      </div>
    );
  }

  if (!comp || !a || !b) {
    return (
      <div style={{ maxWidth: '800px', margin: '0 auto', padding: '40px 0' }}>
        <Link href={tipo === 'rv' ? '/renda-variavel' : '/screener'} style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', color: 'var(--text-muted)', marginBottom: '24px', fontSize: '14px' }}>
          <ArrowLeft size={16} /> Voltar
        </Link>
        {erroFonte ? <ErroFonte {...erroFonte} /> : <div style={{ padding: '40px' }}>Carregando comparação…</div>}
      </div>
    );
  }

  const vencedor = comp.vencedor_geral;
  const aVence = vencedor === 'A';
  const bVence = vencedor === 'B';
  const empate = vencedor === 'empate';
  const voltarHref =
    tipo === 'rv' ? '/renda-variavel' : tipo === 'fii_emissao' ? '/fiis/emissoes' : '/screener';
  // Raio-X de FII ainda não existe (v1) — só mostra link para RF/RV.
  const raioXHref = (id: string) =>
    tipo === 'rv' ? `/raio-x?id=${id}&tipo=rv` : tipo === 'fii_emissao' ? null : `/raio-x?id=${id}`;

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
      <Link href={voltarHref} style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', color: 'var(--text-muted)', marginBottom: '24px', fontSize: '14px', textDecoration: 'none' }}>
        <ArrowLeft size={16} /> Voltar
      </Link>

      <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '8px' }}>
        <h1 className="flex items-center" style={{ margin: 0 }}>
          <GitCompare style={{ marginRight: '12px', color: 'var(--primary-light)' }} />
          Comparador Head-to-Head
        </h1>
        {(() => {
          const badge =
            tipo === 'rv'
              ? { label: 'RV — IPO/FOLLOW-ON', color: '#a78bfa', alpha: 'rgba(167, 139, 250,' }
              : tipo === 'fii_emissao'
                ? { label: 'FII — EMISSÃO PRIMÁRIA', color: '#fbbf77', alpha: 'rgba(251, 191, 119,' }
                : { label: 'RF — OFERTAS PRIMÁRIAS', color: '#60a5fa', alpha: 'rgba(96, 165, 250,' };
          return (
            <span style={{
              fontFamily: "'Space Grotesk'",
              fontSize: '11px',
              fontWeight: 700,
              letterSpacing: '0.08em',
              padding: '4px 10px',
              borderRadius: '6px',
              background: `${badge.alpha} 0.15)`,
              color: badge.color,
              border: `1px solid ${badge.alpha} 0.35)`,
            }}>{badge.label}</span>
          );
        })()}
      </div>
      <p style={{ marginBottom: '32px' }}>
        Decomposição por critério ponderado ({comp.criterios.length} critérios). {empate ? 'Resultado: empate técnico.' : `Vencedor: oferta ${vencedor}.`}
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
        <OfertaCard label="A" card={a} score={comp.score_a} vence={aVence} />
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '0 8px' }}>
          {empate ? <Equal size={32} color="var(--warning)" /> : <Trophy size={32} color="var(--success)" />}
          <div style={{ fontFamily: "'Space Grotesk'", fontSize: '13px', color: 'var(--text-muted)', marginTop: '8px', textAlign: 'center' }}>
            margem<br />
            <span style={{ color: 'var(--text-primary)', fontSize: '18px' }}>
              {Math.abs(comp.score_a - comp.score_b).toFixed(1)} pts
            </span>
          </div>
        </div>
        <OfertaCard label="B" card={b} score={comp.score_b} vence={bVence} />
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
              <th style={{ padding: '12px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>A — {a.titulo}</th>
              <th style={{ padding: '12px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>B — {b.titulo}</th>
              <th style={{ padding: '12px 16px', textAlign: 'center', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>VENCE</th>
              <th style={{ padding: '12px 16px', textAlign: 'right', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>PESO</th>
            </tr>
          </thead>
          <tbody>
            {comp.criterios.map((crit, i) => {
              const pill = pillVencedor(crit.vencedor);
              // valor_oferta_a/b prioritário; fallback para valor_display
              const valA = crit.valor_oferta_a ?? crit.valor_display ?? '—';
              const valB = crit.valor_oferta_b ?? crit.valor_display ?? '—';
              return (
                <tr key={i} style={{ borderTop: '1px solid var(--border)' }}>
                  <td style={{ padding: '14px 16px', verticalAlign: 'top' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <span style={{ fontWeight: 500, color: 'var(--text-primary)' }}>{crit.criterio}</span>
                      <SeloConfianca nivel={crit.confianca} compact />
                      {/* D18 — fonte por critério vem direto do payload CriterioScore (D13) */}
                      <VerFonte
                        {...fonteDaUrl(crit.fonte_url, {
                          data_coleta: crit.data_coleta,
                          amostra: crit.amostra,
                          confianca: crit.confianca,
                          nota: crit.flag_curado
                            ? 'Valor neutro por falta de dado na janela viva (degradação consciente, D12).'
                            : undefined,
                        })}
                      />
                      {crit.flag_curado && (
                        <span title="Valor neutro por falta de dado na janela viva (degradação consciente)" style={{
                          display: 'inline-flex', alignItems: 'center', gap: '4px',
                          fontSize: '10px', color: 'var(--warning)',
                          background: 'rgba(245, 158, 11, 0.10)',
                          border: '1px solid rgba(245, 158, 11, 0.30)',
                          padding: '1px 6px', borderRadius: '4px', letterSpacing: '0.04em',
                        }}>
                          <ShieldAlert size={10} /> CURADO
                        </span>
                      )}
                    </div>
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
                    {valA}
                  </td>
                  <td style={{
                    padding: '14px 16px',
                    fontFamily: "'Space Grotesk'",
                    fontSize: '14px',
                    color: crit.vencedor === 'B' ? 'var(--success)' : 'var(--text-primary)',
                    fontWeight: crit.vencedor === 'B' ? 600 : 400,
                  }}>
                    {valB}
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

      {/* D22b — Estrutura comparada (CVM R160), só RF. Hidden quando ambos vazios. */}
      {tipo === 'rf' && ofertaA && ofertaB && <EstruturaR160Comparada a={ofertaA} b={ofertaB} />}

      {/* D22c — Estrutura comparada para FII (campos diferentes do RF). */}
      {tipo === 'fii_emissao' && emissaoA && emissaoB && (
        <EstruturaR160ComparadaFII a={emissaoA} b={emissaoB} />
      )}

      {/* Recomendações por perfil — só RF (RV/FII não geram) */}
      {comp.recomendacao_conservador && comp.recomendacao_arrojado && (
        <>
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
        </>
      )}

      <div style={{ display: 'flex', gap: '12px' }}>
        {raioXHref(a.id) && (
          <Link href={raioXHref(a.id) as string} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '10px 16px', borderRadius: '8px', border: '1px solid var(--border)', color: 'var(--text-primary)', textDecoration: 'none', fontSize: '14px' }}>
            Raio-X de A <ChevronRight size={14} />
          </Link>
        )}
        {raioXHref(b.id) && (
          <Link href={raioXHref(b.id) as string} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '10px 16px', borderRadius: '8px', border: '1px solid var(--border)', color: 'var(--text-primary)', textDecoration: 'none', fontSize: '14px' }}>
            Raio-X de B <ChevronRight size={14} />
          </Link>
        )}
      </div>
    </div>
  );
}

// D22b — Painel comparativo de estrutura A vs B (CVM R160). Não pontua,
// só expõe lado a lado lastro/garantias/devedores/etc quando ao menos um
// dos lados tem o campo preenchido. Esconde linhas em que ambos são null
// e o bloco inteiro quando todas estão vazias.
function EstruturaR160Comparada({ a, b }: { a: Oferta; b: Oferta }) {
  const linhas: { label: string; a: string | null | undefined; b: string | null | undefined }[] = [
    { label: 'Setor do emissor', a: a.setor, b: b.setor },  // D22-polish.9
    { label: 'CNAE primário', a: a.cnae_descricao, b: b.cnae_descricao },
    { label: 'Tipo de lastro', a: a.tipo_lastro, b: b.tipo_lastro },
    { label: 'Lastro (descrição)', a: a.lastro_descricao, b: b.lastro_descricao },
    { label: 'Garantias', a: a.garantias, b: b.garantias },
    { label: 'Devedores / coobrigados', a: a.devedores, b: b.devedores },
    { label: 'Destinação dos recursos', a: a.destinacao_recursos, b: b.destinacao_recursos },
    { label: 'Agência de rating', a: a.rating_agencia, b: b.rating_agencia },
    { label: 'Agente fiduciário', a: a.agente_fiduciario, b: b.agente_fiduciario },
    { label: 'Custodiante', a: a.custodiante, b: b.custodiante },
    { label: 'Escriturador', a: a.escriturador, b: b.escriturador },
  ];
  const visiveis = linhas.filter((l) => l.a || l.b);
  if (visiveis.length === 0) return null;

  return (
    <div style={{ marginBottom: '32px' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
        <h3 style={{ margin: 0 }}>Estrutura da oferta (CVM R160)</h3>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <SeloConfianca nivel="alta" compact />
          <VerFonte
            {...FONTES.CVM_R160}
            descricao="Campos estruturais publicados no R160 (Anexo C). Texto livre — sem score, exposição comparativa."
            confianca="alta"
          />
        </div>
      </div>
      <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '12px', overflow: 'hidden' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ background: 'var(--surface-hover)' }}>
              <th style={{ padding: '10px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>CAMPO</th>
              <th style={{ padding: '10px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>A</th>
              <th style={{ padding: '10px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>B</th>
            </tr>
          </thead>
          <tbody>
            {visiveis.map((l) => (
              <tr key={l.label} style={{ borderTop: '1px solid var(--border)' }}>
                <td style={{ padding: '12px 16px', verticalAlign: 'top', color: 'var(--text-muted)', fontSize: '13px', whiteSpace: 'nowrap' }}>{l.label}</td>
                <td style={{ padding: '12px 16px', verticalAlign: 'top', fontSize: '13px', lineHeight: 1.5, color: l.a ? 'var(--text-primary)' : 'var(--text-muted)' }}>{l.a || '—'}</td>
                <td style={{ padding: '12px 16px', verticalAlign: 'top', fontSize: '13px', lineHeight: 1.5, color: l.b ? 'var(--text-primary)' : 'var(--text-muted)' }}>{l.b || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// D22c — Painel comparativo de estrutura A vs B para emissões de FII.
// Os campos do R160 são distintos do slice RF (cobertura empírica em FII:
// destinacao_recursos 99%, custodiante 99%, escriturador 100%, grupo
// coordenador 89%, publico_alvo / mercado_negociacao / regime_distribuicao
// 97-100%). Esconde linhas em que ambos lados são null e o bloco inteiro
// quando todas estão vazias.
function EstruturaR160ComparadaFII({ a, b }: { a: EmissaoFII; b: EmissaoFII }) {
  const linhas: { label: string; a: string | null | undefined; b: string | null | undefined }[] = [
    { label: 'Segmento (informe)', a: a.segmento, b: b.segmento },
    { label: 'Destinação dos recursos', a: a.destinacao_recursos, b: b.destinacao_recursos },
    { label: 'Custodiante', a: a.custodiante, b: b.custodiante },
    { label: 'Escriturador', a: a.escriturador, b: b.escriturador },
    { label: 'Grupo do coordenador', a: a.grupo_coordenador, b: b.grupo_coordenador },
    { label: 'Público-alvo', a: a.publico_alvo, b: b.publico_alvo },
    { label: 'Mercado de negociação', a: a.mercado_negociacao, b: b.mercado_negociacao },
    { label: 'Regime de distribuição', a: a.regime_distribuicao, b: b.regime_distribuicao },
    { label: 'Rito (tipo de requerimento)', a: a.tipo_requerimento, b: b.tipo_requerimento },
    { label: 'Bookbuilding', a: a.bookbuilding ? 'Sim' : 'Não', b: b.bookbuilding ? 'Sim' : 'Não' },
    { label: 'ISIN (informe)', a: a.isin, b: b.isin },
  ];
  const visiveis = linhas.filter((l) => l.a || l.b);
  if (visiveis.length === 0) return null;

  return (
    <div style={{ marginBottom: '32px' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
        <h3 style={{ margin: 0 }}>Estrutura da emissão (CVM R160 — Anexo C FII)</h3>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <SeloConfianca nivel="alta" compact />
          <VerFonte
            {...FONTES.CVM_R160}
            descricao="Campos estruturais publicados no R160 (Anexo C, cotas de FII). Segmento e ISIN vêm do Informe Mensal Estruturado quando o fundo já é listado."
            confianca="alta"
          />
        </div>
      </div>
      <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '12px', overflow: 'hidden' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ background: 'var(--surface-hover)' }}>
              <th style={{ padding: '10px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>CAMPO</th>
              <th style={{ padding: '10px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>A</th>
              <th style={{ padding: '10px 16px', textAlign: 'left', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>B</th>
            </tr>
          </thead>
          <tbody>
            {visiveis.map((l) => (
              <tr key={l.label} style={{ borderTop: '1px solid var(--border)' }}>
                <td style={{ padding: '12px 16px', verticalAlign: 'top', color: 'var(--text-muted)', fontSize: '13px', whiteSpace: 'nowrap' }}>{l.label}</td>
                <td style={{ padding: '12px 16px', verticalAlign: 'top', fontSize: '13px', lineHeight: 1.5, color: l.a ? 'var(--text-primary)' : 'var(--text-muted)' }}>{l.a || '—'}</td>
                <td style={{ padding: '12px 16px', verticalAlign: 'top', fontSize: '13px', lineHeight: 1.5, color: l.b ? 'var(--text-primary)' : 'var(--text-muted)' }}>{l.b || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function OfertaCard({ label, card, score, vence }: { label: 'A' | 'B'; card: CardData; score: number; vence: boolean }) {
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
      <div style={{ fontSize: '20px', fontWeight: 600, marginBottom: '4px' }}>{card.titulo}</div>
      <div style={{ color: 'var(--text-muted)', fontSize: '13px', marginBottom: '12px' }}>
        {card.subtitulo}
      </div>
      {card.taxaProspecto && (
        // D22h — Selo "✔ prospecto" só aparece quando a taxa veio do PDF (D22g + D22h wire no mapper).
        <a
          href={card.taxaProspecto.url ?? undefined}
          target={card.taxaProspecto.url ? '_blank' : undefined}
          rel={card.taxaProspecto.url ? 'noreferrer' : undefined}
          title={
            (card.taxaProspecto.trecho ? `"${card.taxaProspecto.trecho}"` : 'Taxa firmada no prospecto.') +
            (card.taxaProspecto.pagina ? `\n— página ${card.taxaProspecto.pagina} do prospecto` : '') +
            (card.taxaProspecto.url ? '\n(clique para abrir)' : '')
          }
          style={{
            display: 'inline-flex', alignItems: 'center', gap: '4px',
            padding: '3px 8px', borderRadius: '9999px', marginBottom: '12px',
            background: 'rgba(78, 222, 163, 0.10)', color: 'var(--success)',
            fontSize: '11px', fontWeight: 600, textDecoration: 'none',
            cursor: card.taxaProspecto.url ? 'pointer' : 'help',
          }}
        >
          <CheckCircle2 size={12} />
          ✔ prospecto{card.taxaProspecto.pagina ? ` · pg ${card.taxaProspecto.pagina}` : ''}
        </a>
      )}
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
