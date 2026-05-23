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

  const filtradas = ofertas.filter(o => 
    (filtroProduto === 'Todos' || o.produto === filtroProduto) &&
    (filtroRisco === 'Todos' || o.perfil_risco === filtroRisco)
  );

  const mediaTaxa = filtradas.length > 0 ? (filtradas.reduce((acc, curr) => acc + curr.taxa, 0) / filtradas.length).toFixed(2) : 0;
  const quentes = filtradas.filter(o => o.veredito === 'Quente').length;
  // D19 — detectar quando a lista veio do CVM real (id começa com "CVM-").
  const isCvmReal = ofertas.length > 0 && ofertas[0].id.startsWith('CVM-');

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h1 className="flex items-center" style={{ marginBottom: '8px' }}>
          <Filter style={{ marginRight: '12px', color: 'var(--primary-light)' }} />
          Screener de Mercado
        </h1>
        <span style={{
          padding: '6px 14px',
          borderRadius: '9999px',
          background: fonte === 'api' ? 'rgba(78, 222, 163, 0.12)' : 'rgba(245, 158, 11, 0.12)',
          color: fonte === 'api' ? 'var(--success)' : 'var(--warning)',
          fontFamily: "'Space Grotesk', sans-serif",
          fontSize: '11px',
          fontWeight: 600,
          letterSpacing: '0.04em'
        }}>{fonte === 'api' ? (isCvmReal ? '● CVM R160 REAL' : '● API') : '○ DEMO MOCK'}</span>
      </div>
      <p style={{ marginBottom: '24px' }}>Agente de ofertas primárias — filtros cruzados, lastro e janela de reserva</p>

      {erro && <ErroFonte {...erro} />}

      {/* D19 — banner de transparência quando a lista vem do CVM R160 real */}
      {isCvmReal && (
        <div style={{
          background: 'rgba(245, 158, 11, 0.08)',
          border: '1px solid rgba(245, 158, 11, 0.25)',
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
          <div style={{ fontSize: '28px', color: 'var(--text-primary)', fontFamily: "'Space Grotesk'" }}>{filtradas.length}</div>
        </div>
        <div style={{ flex: 1, background: 'var(--surface)', padding: '20px', borderRadius: '8px', border: '1px solid var(--border)' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.05em' }}>TAXA MÉDIA</div>
          <div style={{ fontSize: '28px', color: 'var(--text-primary)', fontFamily: "'Space Grotesk'" }}>{mediaTaxa}%</div>
        </div>
        <div style={{ flex: 1, background: 'var(--surface)', padding: '20px', borderRadius: '8px', border: '1px solid var(--border)' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.05em' }}>OPORTUNIDADES (QUENTES)</div>
          <div style={{ fontSize: '28px', color: 'var(--success)', fontFamily: "'Space Grotesk'" }}>{quentes}</div>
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
        gap: '24px'
      }}>
        <div style={{ flex: 1 }}>
          <label style={{ display: 'block', marginBottom: '8px', fontSize: '13px', color: 'var(--text-muted)' }}>Produto</label>
          <select value={filtroProduto} onChange={e => setFiltroProduto(e.target.value)} style={{ width: '100%', padding: '10px', background: 'var(--background)', color: 'var(--text-primary)', border: '1px solid var(--border)', borderRadius: '6px' }}>
            {produtos.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
        <div style={{ flex: 1 }}>
          <label style={{ display: 'block', marginBottom: '8px', fontSize: '13px', color: 'var(--text-muted)' }}>Perfil de Risco</label>
          <select value={filtroRisco} onChange={e => setFiltroRisco(e.target.value)} style={{ width: '100%', padding: '10px', background: 'var(--background)', color: 'var(--text-primary)', border: '1px solid var(--border)', borderRadius: '6px' }}>
            {riscos.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
      </div>

      {/* Barra de comparação (sticky) */}
      {selecionadas.length > 0 && (
        <div style={{
          position: 'sticky',
          top: '8px',
          zIndex: 10,
          background: 'linear-gradient(to right, #102034, #1b2b3f)',
          border: '1px solid var(--primary-light)',
          borderRadius: '12px',
          padding: '14px 20px',
          marginBottom: '16px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <GitCompare size={18} color="var(--primary-light)" />
            <span style={{ fontSize: '14px' }}>
              <strong>{selecionadas.length}/2</strong> selecionada{selecionadas.length === 1 ? '' : 's'} para comparar:{' '}
              <span style={{ fontFamily: "'Space Grotesk'", color: 'var(--primary-light)' }}>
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
                color: 'var(--text-muted)',
                border: '1px solid var(--border)',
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
                background: selecionadas.length === 2 ? 'var(--primary)' : 'rgba(255,255,255,0.05)',
                color: selecionadas.length === 2 ? '#fff' : 'var(--text-muted)',
                border: 'none',
                borderRadius: '6px',
                fontSize: '13px',
                fontWeight: 600,
                cursor: selecionadas.length === 2 ? 'pointer' : 'not-allowed',
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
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
              onClick: () => { setFiltroProduto('Todos'); setFiltroRisco('Todos'); },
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
            {filtradas.slice(0, 30).map((o, i) => {
              const checada = selecionadas.includes(o.id);
              return (
                <tr key={i} style={checada ? { background: 'rgba(173, 198, 255, 0.06)' } : {}}>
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
                    <span style={{ fontSize: '11px', color: 'var(--text-muted)', marginLeft: '4px' }}>[{o.rating}]</span>
                    {o.setor && (
                      // D22-polish.9 — Pílula de setor (BrasilAPI/CNAE).
                      <span
                        title={o.cnae_descricao ?? `Setor inferido do CNAE primário (Receita Federal)`}
                        style={{
                          display: 'inline-block', marginLeft: 6, padding: '1px 6px',
                          borderRadius: 9999, fontSize: 10, fontWeight: 600,
                          color: 'var(--text-secondary)', background: 'var(--background)',
                          border: '1px solid var(--border)', cursor: 'help',
                        }}
                      >
                        {o.setor}
                      </span>
                    )}
                  </td>
                  <td>{o.produto}</td>
                  <td style={{ fontFamily: "'Space Grotesk'" }}>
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
                      background: o.veredito === 'Quente' ? 'rgba(78, 222, 163, 0.12)' : o.veredito === 'Morna' ? 'rgba(245, 158, 11, 0.12)' : 'rgba(239, 68, 68, 0.12)',
                      color: o.veredito === 'Quente' ? 'var(--success)' : o.veredito === 'Morna' ? 'var(--warning)' : 'var(--danger)'
                    }}>
                      {o.veredito}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <div style={{ width: '100px', height: '6px', background: 'var(--background)', borderRadius: '3px' }}>
                        <div style={{
                          width: `${o.score_oportunidade}%`, height: '100%', borderRadius: '3px',
                          background: o.score_oportunidade >= 80 ? 'var(--success)' : o.score_oportunidade >= 50 ? 'var(--warning)' : 'var(--danger)'
                        }} />
                      </div>
                      <span style={{ fontSize: '13px', fontFamily: "'Space Grotesk'" }}>{o.score_oportunidade}</span>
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
        {filtradas.length > 30 && (
          <div style={{ padding: '16px', textAlign: 'center', color: 'var(--text-muted)', fontSize: '13px', borderTop: '1px solid var(--border)' }}>
            Exibindo 30 de {filtradas.length} ofertas. Use os filtros para refinar.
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
