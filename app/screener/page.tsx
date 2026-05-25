'use client';

import React, { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { gerar_ofertas_mercado, Oferta } from '@/src/data/mockData';
import { fetchScreener, isAbortError } from '@/src/lib/api';
import { getDemoMode } from '@/src/lib/demoMode';
import { ErroFonte, propsDoErro } from '@/src/components/ErroFonte';
import { SkeletonTabela, EmptyTabela } from '@/src/components/EstadoTabela';
import { Filter, AlertCircle, ArrowUpRight, CheckCircle2, GitCompare, Info } from 'lucide-react';

export default function ScreenerPage() {
  const router = useRouter();
  const [ofertas, setOfertas] = useState<Oferta[]>([]);
  const [filtroProduto, setFiltroProduto] = useState('Todos');
  const [filtroRisco, setFiltroRisco] = useState('Todos');
  const [filtroVeredito, setFiltroVeredito] = useState<'Todos' | 'Quente' | 'Morna' | 'Fria'>('Todos');
  const [filtroScoreMin, setFiltroScoreMin] = useState<number>(0);
  const [mostrar, setMostrar] = useState(30);
  const [fonte, setFonte] = useState<'api' | 'mock_demo'>('api');
  const [erro, setErro] = useState<ReturnType<typeof propsDoErro> | null>(null);
  const [loading, setLoading] = useState(true);
  const [selecionadas, setSelecionadas] = useState<string[]>([]);

  function toggleSelecao(id: string) {
    setSelecionadas((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= 2) return [prev[1], id]; // mantém só as 2 últimas
      return [...prev, id];
    });
  }

  function compararSelecionadas() {
    if (selecionadas.length === 2) {
      router.push(`/compare?a=${selecionadas[0]}&b=${selecionadas[1]}`);
    }
  }

  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      try {
        const real = await fetchScreener({ limit: 500 }, ctrl.signal);
        setOfertas(real);
        setFonte('api');
      } catch (err) {
        if (isAbortError(err)) return;
        setErro(propsDoErro(err));
        if (getDemoMode()) {
          setOfertas(gerar_ofertas_mercado());
          setFonte('mock_demo');
        }
      } finally {
        if (!ctrl.signal.aborted) setLoading(false);
      }
    })();
    return () => ctrl.abort();
  }, []);

  const produtos = ['Todos', ...Array.from(new Set(ofertas.map(o => o.produto)))];
  const riscos = ['Todos', 'Conservador', 'Moderado', 'Arrojado'];
  const vereditos: Array<'Todos' | 'Quente' | 'Morna' | 'Fria'> = ['Todos', 'Quente', 'Morna', 'Fria'];

  const filtradas = ofertas
    .filter(o =>
      (filtroProduto === 'Todos' || o.produto === filtroProduto) &&
      (filtroRisco === 'Todos' || o.perfil_risco === filtroRisco) &&
      (filtroVeredito === 'Todos' || o.veredito === filtroVeredito) &&
      (o.score_oportunidade >= filtroScoreMin)
    )
    .sort((a, b) => b.score_oportunidade - a.score_oportunidade);

  // Agrupa por unidade pra evitar mistura de % CDI + IPCA+ + pp na média.
  const taxaPorUnidade = filtradas.reduce<Record<string, number[]>>((acc, o) => {
    const u = (o.unidade || '%').trim();
    (acc[u] ||= []).push(o.taxa);
    return acc;
  }, {});
  const unidadesOrd = Object.entries(taxaPorUnidade).sort((a, b) => b[1].length - a[1].length);
  const unidadeDominante = unidadesOrd[0]?.[0] ?? '%';
  const taxasDom = unidadesOrd[0]?.[1] ?? [];
  const mediaTaxa = taxasDom.length > 0
    ? (taxasDom.reduce((s, t) => s + t, 0) / taxasDom.length).toFixed(2)
    : '0.00';
  const taxaTooltip = unidadesOrd
    .map(([u, ts]) => `${u} ${(ts.reduce((s, t) => s + t, 0) / ts.length).toFixed(2)} (n=${ts.length})`)
    .join(' · ');
  const quentes = filtradas.filter(o => o.veredito === 'Quente').length;
  // D19 — detectar quando a lista veio do CVM real (id começa com "CVM-").
  const isCvmReal = ofertas.length > 0 && ofertas[0].id.startsWith('CVM-');

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h1 className="flex items-center" style={{ marginBottom: '8px' }}>
          <Filter style={{ marginRight: '12px', color: 'var(--primary)' }} />
          Screener de Mercado
        </h1>
        <span style={{
          padding: '5px 14px',
          borderRadius: '9999px',
          background: fonte === 'api' ? 'var(--success-soft)' : 'var(--warning-soft)',
          color: fonte === 'api' ? 'var(--success)' : 'var(--warning)',
          border: fonte === 'api' ? '1px solid rgba(26, 127, 79, 0.20)' : '1px solid rgba(184, 111, 0, 0.20)',
          fontFamily: 'var(--font-mono)',
          fontSize: '11px',
          fontWeight: 600,
          letterSpacing: '0.06em'
        }}>{fonte === 'api' ? (isCvmReal ? '● CVM R160 REAL' : '● API') : '○ DEMO MOCK'}</span>
      </div>
      <p style={{ marginBottom: '24px' }}>Agente de ofertas primárias — filtros cruzados, lastro e janela de reserva</p>

      {erro && <ErroFonte {...erro} />}

      {/* D19 — banner de transparência quando a lista vem do CVM R160 real */}
      {isCvmReal && (
        <div style={{
          background: 'var(--warning-soft)',
          border: '1px solid rgba(184, 111, 0, 0.30)',
          padding: '10px 14px',
          borderRadius: '8px',
          marginBottom: '20px',
          fontSize: '12.5px',
          color: 'var(--text-secondary)',
          display: 'flex',
          alignItems: 'flex-start',
          gap: '10px',
          lineHeight: 1.5,
        }}>
          <Info size={14} style={{ flexShrink: 0, marginTop: 2, color: 'var(--warning)' }} />
          <div>
            <strong>Estrutura via CVM Resolução 160</strong> — emissor, tipo, coordenador líder,
            datas, volume e flags são oficiais e atualizados diariamente.{' '}
            <strong>Taxa e indexador</strong>{' '}
            saem do prospecto quando o pipeline (D22g) extraiu (
            <CheckCircle2 size={11} style={{ verticalAlign: '-1px', color: 'var(--success)' }} />
            {' '}— hover mostra trecho citado + página); para as demais, são estimados pela curva DI ao
            vivo (BCB) e tabela de prêmio crédito (
            <Info size={11} style={{ verticalAlign: '-1px', color: 'var(--warning)' }} />
            ).
          </div>
        </div>
      )}

      {/* KPI Row */}
      <div style={{ display: 'flex', gap: '16px', marginBottom: '32px' }}>
        <div style={{ flex: 1, background: 'var(--surface)', padding: '20px', borderRadius: '8px', border: '1px solid var(--border)' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.05em' }}>OFERTAS ATIVAS</div>
          <div style={{ fontSize: '28px', color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>{filtradas.length}</div>
        </div>
        <div
          title={unidadesOrd.length > 1
            ? `Médias por unidade — não somam:\n${taxaTooltip}`
            : `Média aritmética em ${unidadeDominante}`}
          style={{ flex: 1, background: 'var(--surface)', padding: '20px', borderRadius: '8px', border: '1px solid var(--border)', cursor: unidadesOrd.length > 1 ? 'help' : 'default' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.05em' }}>
            TAXA MÉDIA {unidadeDominante !== '%' && <span style={{ color: 'var(--text-muted)', fontWeight: 500 }}>({unidadeDominante})</span>}
          </div>
          <div style={{ fontSize: '28px', color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>
            {mediaTaxa}{unidadeDominante === '%' ? '%' : ''}
          </div>
          {unidadesOrd.length > 1 && (
            <div style={{ fontSize: '10px', color: 'var(--text-muted)', marginTop: 4, fontFamily: 'var(--font-mono)' }}>
              n={taxasDom.length}/{filtradas.length} · +{unidadesOrd.length - 1} unidade{unidadesOrd.length - 1 > 1 ? 's' : ''}
            </div>
          )}
        </div>
        <div style={{ flex: 1, background: 'var(--surface)', padding: '20px', borderRadius: '8px', border: '1px solid var(--border)' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.05em' }}>OPORTUNIDADES (QUENTES)</div>
          <div style={{ fontSize: '28px', color: 'var(--success)', fontFamily: 'var(--font-mono)' }}>{quentes}</div>
        </div>
      </div>

      {/* Filters */}
      <div style={{
        background: 'var(--surface)',
        padding: '24px',
        borderRadius: '8px',
        border: '1px solid var(--border)',
        marginBottom: '24px',
        display: 'flex',
        gap: '16px',
        flexWrap: 'wrap',
      }}>
        <div style={{ flex: '1 1 200px' }}>
          <label style={{ display: 'block', marginBottom: '8px', fontSize: '13px', color: 'var(--text-muted)' }}>Produto</label>
          <select value={filtroProduto} onChange={e => { setFiltroProduto(e.target.value); setMostrar(30); }} style={{ width: '100%', padding: '10px', background: 'var(--surface)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: '6px' }}>
            {produtos.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
        <div style={{ flex: '1 1 200px' }}>
          <label style={{ display: 'block', marginBottom: '8px', fontSize: '13px', color: 'var(--text-muted)' }}>Perfil de Risco</label>
          <select value={filtroRisco} onChange={e => { setFiltroRisco(e.target.value); setMostrar(30); }} style={{ width: '100%', padding: '10px', background: 'var(--surface)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: '6px' }}>
            {riscos.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
        <div style={{ flex: '1 1 200px' }}>
          <label style={{ display: 'block', marginBottom: '8px', fontSize: '13px', color: 'var(--text-muted)' }}>Veredito</label>
          <select value={filtroVeredito} onChange={e => { setFiltroVeredito(e.target.value as typeof filtroVeredito); setMostrar(30); }} style={{ width: '100%', padding: '10px', background: 'var(--surface)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: '6px' }}>
            {vereditos.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
        </div>
        <div style={{ flex: '1 1 200px' }}>
          <label style={{ display: 'block', marginBottom: '8px', fontSize: '13px', color: 'var(--text-muted)' }}>Score mínimo</label>
          <select value={filtroScoreMin} onChange={e => { setFiltroScoreMin(Number(e.target.value)); setMostrar(30); }} style={{ width: '100%', padding: '10px', background: 'var(--surface)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: '6px' }}>
            <option value={0}>Todos</option>
            <option value={50}>≥ 50 (Morna+)</option>
            <option value={70}>≥ 70</option>
            <option value={80}>≥ 80 (Quente+)</option>
          </select>
        </div>
      </div>

      {/* Barra de comparação (sticky) */}
      {selecionadas.length > 0 && (
        <div style={{
          position: 'sticky',
          top: '8px',
          zIndex: 10,
          background: 'var(--primary-tint)',
          border: '1px solid rgba(0, 56, 116, 0.20)',
          borderRadius: 'var(--radius-lg)',
          padding: '14px 20px',
          marginBottom: '16px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          boxShadow: '0 4px 12px -6px rgba(0, 56, 116, 0.18)',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <GitCompare size={18} color="var(--primary)" />
            <span style={{ fontSize: '14px', color: 'var(--text-primary)' }}>
              <strong>{selecionadas.length}/2</strong> selecionada{selecionadas.length === 1 ? '' : 's'} para comparar:{' '}
              <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--primary)', fontWeight: 600 }}>
                {selecionadas.join(' vs ')}
              </span>
            </span>
          </div>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              onClick={() => setSelecionadas([])}
              style={{
                padding: '8px 14px',
                background: 'transparent',
                color: 'var(--text-secondary)',
                border: '1px solid var(--border-strong)',
                borderRadius: '6px',
                fontSize: '13px',
                cursor: 'pointer',
              }}
            >Limpar</button>
            <button
              onClick={compararSelecionadas}
              disabled={selecionadas.length !== 2}
              style={{
                padding: '8px 16px',
                background: selecionadas.length === 2 ? 'var(--primary)' : 'var(--surface-3)',
                color: selecionadas.length === 2 ? '#fff' : 'var(--text-muted)',
                border: 'none',
                borderRadius: '6px',
                fontSize: '13px',
                fontWeight: 600,
                cursor: selecionadas.length === 2 ? 'pointer' : 'not-allowed',
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
                boxShadow: selecionadas.length === 2 ? '0 4px 12px -6px rgba(0, 56, 116, 0.4)' : 'none',
              }}
            >
              Comparar <ArrowUpRight size={14} />
            </button>
          </div>
        </div>
      )}

      {/* Tabela de Ofertas */}
      <div style={{ background: 'var(--surface)', borderRadius: '8px', overflow: 'hidden', border: '1px solid var(--border)' }}>
        {loading && ofertas.length === 0 ? (
          <SkeletonTabela linhas={8} colunas={8} />
        ) : filtradas.length === 0 ? (
          <EmptyTabela
            mensagem={ofertas.length === 0
              ? 'Nenhuma oferta retornada pelo Screener.'
              : 'Nenhuma oferta corresponde aos filtros aplicados.'}
            cta={ofertas.length === 0 ? undefined : {
              texto: 'Limpar filtros',
              onClick: () => {
                setFiltroProduto('Todos');
                setFiltroRisco('Todos');
                setFiltroVeredito('Todos');
                setFiltroScoreMin(0);
                setMostrar(30);
              },
            }}
          />
        ) : (
        <>
        <table>
          <thead>
            <tr>
              <th style={{ width: '40px' }}></th>
              <th>Instituição</th>
              <th>Produto</th>
              <th>Taxa</th>
              <th>Prazo</th>
              <th>Veredito</th>
              <th>Score XAI</th>
              <th>Ação</th>
            </tr>
          </thead>
          <tbody>
            {filtradas.slice(0, mostrar).map((o, i) => {
              const checada = selecionadas.includes(o.id);
              return (
                <tr key={i} style={checada ? { background: 'var(--primary-tint)' } : {}}>
                  <td style={{ textAlign: 'center' }}>
                    <input
                      type="checkbox"
                      checked={checada}
                      onChange={() => toggleSelecao(o.id)}
                      title="Selecionar para comparar (máx 2)"
                      style={{ cursor: 'pointer', width: '16px', height: '16px', accentColor: 'var(--primary)' }}
                    />
                  </td>
                  <td style={{ fontWeight: 500, color: 'var(--text-primary)' }}>
                    {o.instituicao}
                    {/* B6/polish — rating só aparece quando agência publicou.
                        CVM R160 não distribui rating, então "n/d" = não publicado
                        (não é erro). Esconder a pílula em vez de exibir "[n/d]"
                        evita poluir + remove o bug do `[n/d]Financeiro` colado. */}
                    {o.rating && o.rating !== 'n/d' && (
                      <span
                        title="Rating de agência (S&P, Fitch, Moody's)"
                        style={{
                          display: 'inline-block', marginLeft: 6, padding: '1px 6px',
                          borderRadius: 9999, fontSize: 10, fontWeight: 600,
                          color: 'var(--text-secondary)', background: 'var(--surface-3)',
                          border: '1px solid var(--border)',
                        }}
                      >
                        {o.rating}
                      </span>
                    )}
                    {o.setor && (
                      // D22-polish.9 — Pílula de setor (BrasilAPI/CNAE).
                      <span
                        title={o.cnae_descricao ?? `Setor inferido do CNAE primário (Receita Federal)`}
                        style={{
                          display: 'inline-block', marginLeft: 6, padding: '1px 6px',
                          borderRadius: 9999, fontSize: 10, fontWeight: 600,
                          color: 'var(--text-secondary)', background: 'var(--surface-3)',
                          border: '1px solid var(--border)', cursor: 'help',
                        }}
                      >
                        {o.setor}
                      </span>
                    )}
                    {o.coordenador_canonico && (
                      // B6 — Pílula de coordenador canônico (cobre >80% das ofertas).
                      // Distinto de `distribuidor` (Literal fechado: BTG/XP/Itaú/Bradesco/Inter).
                      // Quando `distribuidor=[]`, o líder não é dos 5 principais distribuidores PF —
                      // mostrar o canônico aqui evita que o usuário pense que falta dado.
                      <span
                        title={
                          (o.distribuidor && o.distribuidor.length > 0)
                            ? `Coordenador líder (canônico)`
                            : `Coordenador líder: ${o.coordenador_canonico}. Fora dos 5 principais distribuidores PF (BTG/XP/Itaú/Bradesco/Inter).`
                        }
                        style={{
                          display: 'inline-block', marginLeft: 6, padding: '1px 6px',
                          borderRadius: 9999, fontSize: 10, fontWeight: 600,
                          color: 'var(--text-secondary)',
                          background: 'var(--primary-tint)',
                          border: '1px solid var(--border)', cursor: 'help',
                        }}
                      >
                        {o.coordenador_canonico}
                      </span>
                    )}
                  </td>
                  <td>{o.produto}</td>
                  <td style={{ fontFamily: 'var(--font-mono)' }}>
                    {o.taxa}{o.unidade}
                    {o.taxa_estimada ? (
                      <span
                        title="Taxa estimada — CVM R160 não publica taxa. Inferida pelo tipo do papel, curva DI ao vivo (BCB) e tabela de prêmio crédito. O valor definitivo está no prospecto."
                        style={{ marginLeft: 6, cursor: 'help', verticalAlign: '-2px', display: 'inline-flex' }}
                      >
                        <Info size={12} style={{ color: 'var(--warning)' }} />
                      </span>
                    ) : (
                      // D22h — taxa real veio do prospecto (D22g). Verde + hover
                      // mostra trecho citado + página + link público pro PDF.
                      <a
                        href={o.prospecto_url ?? undefined}
                        target={o.prospecto_url ? '_blank' : undefined}
                        rel={o.prospecto_url ? 'noreferrer' : undefined}
                        title={
                          (o.taxa_trecho ? `"${o.taxa_trecho}"` : 'Taxa firmada no prospecto.') +
                          (o.taxa_pagina ? `\n— página ${o.taxa_pagina} do prospecto` : '') +
                          (o.prospecto_url ? '\n(clique para abrir)' : '')
                        }
                        style={{
                          marginLeft: 6, cursor: o.prospecto_url ? 'pointer' : 'help',
                          verticalAlign: '-2px', display: 'inline-flex',
                          color: 'var(--success)', textDecoration: 'none',
                        }}
                      >
                        <CheckCircle2 size={12} />
                      </a>
                    )}
                  </td>
                  <td>{o.prazo_label}</td>
                  <td>
                    <span style={{
                      padding: '4px 10px',
                      borderRadius: '9999px',
                      fontSize: '11px',
                      fontWeight: 600,
                      background: o.veredito === 'Quente' ? 'var(--success-soft)' : o.veredito === 'Morna' ? 'var(--warning-soft)' : 'var(--danger-soft)',
                      color: o.veredito === 'Quente' ? 'var(--success)' : o.veredito === 'Morna' ? 'var(--warning)' : 'var(--danger)',
                      border: o.veredito === 'Quente' ? '1px solid rgba(26, 127, 79, 0.20)' : o.veredito === 'Morna' ? '1px solid rgba(184, 111, 0, 0.20)' : '1px solid rgba(180, 35, 24, 0.20)',
                    }}>
                      {o.veredito}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <div style={{ width: '100px', height: '6px', background: 'var(--surface-3)', borderRadius: '3px' }}>
                        <div style={{
                          width: `${o.score_oportunidade}%`, height: '100%', borderRadius: '3px',
                          background: o.score_oportunidade >= 80 ? 'var(--success)' : o.score_oportunidade >= 50 ? 'var(--warning)' : 'var(--danger)'
                        }} />
                      </div>
                      <span style={{ fontSize: '13px', fontFamily: 'var(--font-mono)' }}>{o.score_oportunidade}</span>
                    </div>
                  </td>
                  <td>
                    <a href={`/raio-x?id=${o.id}`} style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', fontSize: '13px', border: '1px solid var(--border)', padding: '6px 12px', borderRadius: '4px' }}>
                      Raio-X <ArrowUpRight size={14} />
                    </a>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {filtradas.length > mostrar && (
          <div style={{ padding: '16px', textAlign: 'center', borderTop: '1px solid var(--border)', display: 'flex', gap: '12px', justifyContent: 'center', alignItems: 'center' }}>
            <span style={{ color: 'var(--text-muted)', fontSize: '13px' }}>
              Exibindo {mostrar} de {filtradas.length} ofertas (ordenadas por score).
            </span>
            <button
              onClick={() => setMostrar(m => m + 30)}
              style={{
                padding: '6px 14px',
                background: 'var(--primary)',
                color: '#fff',
                border: 'none',
                borderRadius: '6px',
                fontSize: '12px',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Mostrar mais 30
            </button>
            {filtradas.length - mostrar > 30 && (
              <button
                onClick={() => setMostrar(filtradas.length)}
                style={{
                  padding: '6px 14px',
                  background: 'transparent',
                  color: 'var(--text-secondary)',
                  border: '1px solid var(--border-strong)',
                  borderRadius: '6px',
                  fontSize: '12px',
                  cursor: 'pointer',
                }}
              >
                Mostrar todas ({filtradas.length})
              </button>
            )}
          </div>
        )}
        </>
        )}
      </div>

      <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginTop: '12px', textAlign: 'center' }}>
        💡 Marque até 2 ofertas para comparar head-to-head com decomposição por critério ponderado.
      </p>
    </div>
  );
}
