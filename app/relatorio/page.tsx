'use client';

import React, { useEffect, useState } from 'react';
import { FileText, Printer, RefreshCw } from 'lucide-react';
import type { RelatorioAnalitico } from '@/src/data/mockData';
import { fetchRelatorio, isAbortError } from '@/src/lib/api';
import { ErroFonte, propsDoErro } from '@/src/components/ErroFonte';
import { VerFonte, type FonteRef } from '@/src/components/VerFonte';
import { FONTES } from '@/src/lib/fontes';

const TIPOS_RF = [
  'Debênture', 'Debênture Incentivada', 'CRI', 'CRA',
  'CDB', 'LCI', 'LCA', 'LF',
];
const DISTRIBUIDORES = ['BTG', 'XP', 'Itaú', 'Bradesco', 'Inter'];

function fmtBRL(n: number | null | undefined, frac = 2): string {
  if (n == null) return '—';
  return n.toLocaleString('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    minimumFractionDigits: frac,
    maximumFractionDigits: frac,
  });
}

function fmtMilhoes(n: number | null | undefined): string {
  if (n == null) return '—';
  if (n >= 1_000_000_000) return `R$ ${(n / 1_000_000_000).toFixed(2)} bi`;
  if (n >= 1_000_000) return `R$ ${(n / 1_000_000).toFixed(2)} mi`;
  return fmtBRL(n);
}

// Mini parser de markdown leve — só **bold** + parágrafos (split por \n\n)
// e quebras simples (split por \n). LLM (Groq) gera resumos/sínteses em
// markdown leve; sem isto o usuário lê `**RESUMO**` literal no card.
function RichText({ texto }: { texto: string }) {
  if (!texto) return null;
  // Remove markers de bloco padronizados ([RESUMO], [SINTESE], **RESUMO**
  // sozinho na 1ª linha) — são redundantes com o <h2> do card.
  const limpo = texto
    .replace(/^\s*\*?\*?\[?(RESUMO|SINTESE|SÍNTESE)\]?\*?\*?\s*\n+/i, '')
    .trim();
  const paragrafos = limpo.split(/\n{2,}/);
  return (
    <>
      {paragrafos.map((p, i) => (
        <p key={i} style={{ margin: '0 0 12px', lineHeight: 1.6 }}>
          {renderInline(p)}
        </p>
      ))}
    </>
  );
}

// Renderiza inline: **bold** -> <strong>, mantém \n -> <br/>.
function renderInline(texto: string): React.ReactNode[] {
  const linhas = texto.split('\n');
  const out: React.ReactNode[] = [];
  linhas.forEach((linha, li) => {
    // split em segmentos pelo padrão **...**
    const partes = linha.split(/(\*\*[^*]+\*\*)/g);
    partes.forEach((seg, si) => {
      if (seg.startsWith('**') && seg.endsWith('**') && seg.length > 4) {
        out.push(<strong key={`${li}-${si}`}>{seg.slice(2, -2)}</strong>);
      } else if (seg) {
        out.push(<React.Fragment key={`${li}-${si}`}>{seg}</React.Fragment>);
      }
    });
    if (li < linhas.length - 1) out.push(<br key={`br-${li}`} />);
  });
  return out;
}

function fmtDataHora(iso: string): string {
  try {
    return new Date(iso).toLocaleString('pt-BR', {
      day: '2-digit', month: '2-digit', year: 'numeric',
      hour: '2-digit', minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

export default function RelatorioPage() {
  const [relatorio, setRelatorio] = useState<RelatorioAnalitico | null>(null);
  const [loading, setLoading] = useState(true);
  const [erro, setErro] = useState<ReturnType<typeof propsDoErro> | null>(null);
  const [tipoSel, setTipoSel] = useState<string[]>([]);
  const [distSel, setDistSel] = useState<string[]>([]);
  const [incluirRV, setIncluirRV] = useState(true);
  const [incluirRF, setIncluirRF] = useState(true);

  const carregar = React.useCallback(async () => {
    setLoading(true);
    setErro(null);
    try {
      const r = await fetchRelatorio({
        tipo: tipoSel.length ? tipoSel : undefined,
        distribuidor: distSel.length ? distSel : undefined,
        incluir_rv: incluirRV,
        incluir_rf: incluirRF,
      });
      setRelatorio(r);
    } catch (err) {
      if (!isAbortError(err)) setErro(propsDoErro(err));
    } finally {
      setLoading(false);
    }
  }, [tipoSel, distSel, incluirRV, incluirRF]);

  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      try {
        const r = await fetchRelatorio({}, ctrl.signal);
        if (!ctrl.signal.aborted) setRelatorio(r);
      } catch (err) {
        if (!isAbortError(err) && !ctrl.signal.aborted) setErro(propsDoErro(err));
      } finally {
        if (!ctrl.signal.aborted) setLoading(false);
      }
    })();
    return () => ctrl.abort();
  }, []);

  function toggle(arr: string[], setArr: (v: string[]) => void, item: string) {
    setArr(arr.includes(item) ? arr.filter((x) => x !== item) : [...arr, item]);
  }

  return (
    <div style={{ maxWidth: '900px', margin: '0 auto' }}>
      {/* Cabeçalho — escondido na impressão */}
      <div className="no-print" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h1 className="flex items-center" style={{ marginBottom: '8px' }}>
          <FileText style={{ marginRight: '12px', color: 'var(--primary)' }} />
          Relatório Analítico
        </h1>
        <div style={{ display: 'flex', gap: '8px' }}>
          <button onClick={carregar} disabled={loading} style={btnGhost}>
            <RefreshCw size={14} style={{ marginRight: '6px' }} />
            {loading ? 'Gerando...' : 'Atualizar'}
          </button>
          <button onClick={() => window.print()} disabled={!relatorio || loading} style={btnPrimary}>
            <Printer size={14} style={{ marginRight: '6px' }} />
            Exportar PDF
          </button>
        </div>
      </div>
      <p className="no-print" style={{ marginBottom: '24px' }}>
        Síntese executiva consolidando macro, ofertas RF, ofertas RV, anomalias e contexto de notícias —
        gerada via LLM com fallback determinístico.
      </p>

      {/* Filtros — escondidos na impressão */}
      <div
        className="no-print"
        style={{
          background: 'var(--surface)',
          padding: '20px',
          borderRadius: '8px',
          border: '1px solid var(--border)',
          marginBottom: '24px',
          display: 'flex',
          flexDirection: 'column',
          gap: '16px',
        }}
      >
        <div>
          <div style={labelStyle}>Tipo de Renda Fixa</div>
          <div style={chipRow}>
            {TIPOS_RF.map((t) => (
              <button
                key={t}
                onClick={() => toggle(tipoSel, setTipoSel, t)}
                style={chip(tipoSel.includes(t))}
              >
                {t}
              </button>
            ))}
          </div>
        </div>
        <div>
          <div style={labelStyle}>Distribuidor</div>
          <div style={chipRow}>
            {DISTRIBUIDORES.map((d) => (
              <button
                key={d}
                onClick={() => toggle(distSel, setDistSel, d)}
                style={chip(distSel.includes(d))}
              >
                {d}
              </button>
            ))}
          </div>
        </div>
        <div style={{ display: 'flex', gap: '24px' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px' }}>
            <input type="checkbox" checked={incluirRF} onChange={(e) => setIncluirRF(e.target.checked)} />
            Incluir Renda Fixa
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px' }}>
            <input type="checkbox" checked={incluirRV} onChange={(e) => setIncluirRV(e.target.checked)} />
            Incluir Renda Variável
          </label>
          <button onClick={carregar} style={{ ...btnPrimary, marginLeft: 'auto' }} disabled={loading}>
            {loading ? 'Gerando...' : 'Aplicar e regenerar'}
          </button>
        </div>
      </div>

      {/* Conteúdo do relatório */}
      {loading && !relatorio && (
        <div style={{ ...cardStyle, textAlign: 'center', color: 'var(--text-muted)' }}>
          Gerando relatório... <span style={{ fontSize: '11px' }}>(pode levar 5-10s na primeira chamada)</span>
        </div>
      )}

      {erro && !loading && (
        <ErroFonte {...erro} onRetry={carregar} />
      )}

      {relatorio && (
        <article>
          {/* Cabeçalho do relatório (visível na impressão) */}
          <header data-print-card className="print-card" style={cardStyle}>
            <h1 style={{ marginBottom: '4px' }}>Relatório Analítico de Ofertas Primárias</h1>
            <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
              ID: <strong>{relatorio.id}</strong> · Gerado em {fmtDataHora(relatorio.gerado_em)} ·
              {' '}Síntese: {relatorio.sintese_fonte === 'groq' ? 'LLM (Groq)' : 'Determinística (LLM offline)'}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: '8px' }}>
              Filtros: {[
                relatorio.filtros.tipo_oferta?.join(', ') || 'todos os tipos',
                relatorio.filtros.distribuidor?.join(', ') || 'todos distribuidores',
                relatorio.filtros.incluir_rf ? 'RF' : null,
                relatorio.filtros.incluir_rv ? 'RV' : null,
              ].filter(Boolean).join(' · ')}
            </div>
          </header>

          {/* Resumo Executivo (TL;DR — abre o relatório) */}
          {relatorio.resumo_executivo && (
            <section
              data-print-card
              className="print-card"
              style={{
                ...cardStyle,
                borderLeft: '3px solid var(--primary)',
              }}
            >
              <h2>Resumo Executivo</h2>
              <div style={{ marginTop: '8px', fontSize: '14px', lineHeight: 1.6, color: 'var(--text-primary)' }}>
                <RichText texto={relatorio.resumo_executivo} />
              </div>
            </section>
          )}

          {/* §1 Panorama Macro */}
          <section data-print-card className="print-card" style={cardStyle}>
            <h2>§1. Panorama Macro</h2>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '12px', marginTop: '12px' }}>
              <Indicador label="SELIC" value={`${relatorio.termometro.selic_atual}%`} sub={`Proj 12m: ${relatorio.termometro.selic_projecao_12m}%`} fonte={FONTES.BCB_SGS_SELIC} />
              <Indicador label="IPCA 12m" value={`${relatorio.termometro.ipca_12m}%`} sub={`Proj: ${relatorio.termometro.ipca_projecao}%`} fonte={FONTES.BCB_IPCA_12M} />
              <Indicador label="USD/BRL" value={fmtBRL(relatorio.termometro.dolar)} fonte={FONTES.BCB_USD} />
              <Indicador label="Ibovespa" value={String(relatorio.termometro.ibovespa)} sub={`${relatorio.termometro.ibovespa_delta >= 0 ? '+' : ''}${relatorio.termometro.ibovespa_delta.toFixed(2)}%`} fonte={FONTES.BRAPI_QUOTE} />
            </div>
            <p style={{ marginTop: '12px', fontStyle: 'italic', color: 'var(--text-secondary)' }}>
              {relatorio.termometro.resumo_ia}
            </p>

            {relatorio.curva_di && relatorio.curva_di.length > 0 && (
              <>
                <h3 style={{ marginTop: '16px' }}>Curva DI futuro</h3>
                <table style={{ marginTop: '8px' }}>
                  <thead>
                    <tr>
                      <th>Contrato</th>
                      <th>Hoje</th>
                      <th>30d atrás</th>
                      <th>90d atrás</th>
                      <th>Δ 90d</th>
                    </tr>
                  </thead>
                  <tbody>
                    {relatorio.curva_di.map((p) => {
                      const delta = p.hoje - p['90d_atras'];
                      return (
                        <tr key={p.contrato}>
                          <td style={{ fontFamily: 'var(--font-mono)' }}>{p.contrato}</td>
                          <td style={{ fontFamily: 'var(--font-mono)' }}>{p.hoje.toFixed(2)}%</td>
                          <td style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-muted)' }}>{p['30d_atras'].toFixed(2)}%</td>
                          <td style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-muted)' }}>{p['90d_atras'].toFixed(2)}%</td>
                          <td style={{ fontFamily: 'var(--font-mono)', color: delta >= 0 ? 'var(--danger)' : 'var(--success)' }}>
                            {delta >= 0 ? '+' : ''}{delta.toFixed(2)} pp
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </>
            )}

            {relatorio.eventos_proximos.length > 0 && (
              <>
                <h3 style={{ marginTop: '16px' }}>Eventos próximos</h3>
                <ul style={{ marginTop: '8px', paddingLeft: '18px' }}>
                  {relatorio.eventos_proximos.map((e, i) => (
                    <li key={i} style={{ fontSize: '13px', marginBottom: '4px' }}>
                      <strong>{new Date(e.data).toLocaleDateString('pt-BR')}</strong> — {e.nome}{' '}
                      <span style={{ fontSize: '10px', color: 'var(--text-muted)' }}>
                        ({e.relevancia})
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>

          {/* §2 Top Ofertas RF */}
          {relatorio.top_ofertas_rf.length > 0 && (
            <section data-print-card className="print-card" style={cardStyle}>
              <h2>§2. Destaques de Renda Fixa</h2>
              <p style={{ fontSize: '12px', marginBottom: '8px' }}>
                Top {relatorio.top_ofertas_rf.length} ofertas ordenadas por score de oportunidade.
              </p>
              <table>
                <thead>
                  <tr>
                    <th>Emissor</th>
                    <th>Tipo</th>
                    <th>Indexador</th>
                    <th>Taxa</th>
                    <th>Prazo</th>
                    <th>Rating</th>
                    <th>Score</th>
                    <th>Veredito</th>
                  </tr>
                </thead>
                <tbody>
                  {relatorio.top_ofertas_rf.map((o) => (
                    <tr key={o.id}>
                      <td><strong>{o.emissor}</strong></td>
                      <td>{o.tipo}</td>
                      <td>{o.indexador}</td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>
                        {o.taxa}{o.unidade}
                        {o.taxa_estimada && (
                          <span
                            title="Taxa estimada — CVM R160 não publica taxa nominal; valor inferido pela heurística por tipo (spread médio do papel sobre o indexador)."
                            style={{ marginLeft: 4, color: 'var(--warning)', cursor: 'help', fontSize: 11 }}
                          >ⓘ</span>
                        )}
                      </td>
                      <td>{o.prazo_label}</td>
                      <td title={o.rating === 'n/d' ? 'Sem rating publicado por agência de risco.' : undefined} style={o.rating === 'n/d' ? { color: 'var(--text-muted)' } : undefined}>
                        {o.rating && o.rating !== 'n/d' ? o.rating : '—'}
                      </td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>{o.score_oportunidade}</td>
                      <td>{o.veredito}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}

          {/* §3 Top Ofertas RV */}
          {relatorio.top_ofertas_rv.length > 0 && (
            <section data-print-card className="print-card" style={cardStyle}>
              <h2>§3. Destaques de Renda Variável</h2>
              <table>
                <thead>
                  <tr>
                    <th>Emissor</th>
                    <th>Ticker</th>
                    <th>Tipo</th>
                    <th>Faixa</th>
                    <th>Cotação</th>
                    <th>Volume</th>
                    <th>Coordenador</th>
                  </tr>
                </thead>
                <tbody>
                  {relatorio.top_ofertas_rv.map((o) => (
                    <tr key={o.id}>
                      <td><strong>{o.emissor}</strong></td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>{o.ticker || 'pré-IPO'}</td>
                      <td>{o.tipo_oferta}</td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>
                        {o.preco_minimo != null && o.preco_maximo != null
                          ? `${fmtBRL(o.preco_minimo)} – ${fmtBRL(o.preco_maximo)}`
                          : '—'}
                      </td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>
                        {o.cotacao_atual != null ? fmtBRL(o.cotacao_atual) : '—'}
                        {o.delta_24h_pct != null && (
                          <span style={{ fontSize: '10px', marginLeft: '4px', color: o.delta_24h_pct >= 0 ? 'var(--success)' : 'var(--danger)' }}>
                            ({o.delta_24h_pct >= 0 ? '+' : ''}{o.delta_24h_pct.toFixed(2)}%)
                          </span>
                        )}
                      </td>
                      <td>{fmtMilhoes(o.volume_dia)}</td>
                      <td style={{ fontSize: '12px' }}>{o.coordenador_lider || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}

          {/* §4 Anomalias — só renderiza se houver flag real (lista vazia em
              modo CVM real hoje: detector pede `spread_vs_media`, `premio_bps`
              e drivers XAI por oferta, que dependem de ANBIMA secundário + XAI
              em lote — declarados v1). Em modo demo, cenário ilustrativo. */}
          {relatorio.anomalias.length > 0 ? (
            <section data-print-card className="print-card" style={cardStyle}>
              <h2>§4. Anomalias Detectadas</h2>
              <ul style={{ marginTop: '8px', paddingLeft: '18px' }}>
                {relatorio.anomalias.map((a, i) => (
                  <li key={i} style={{ marginBottom: '8px', fontSize: '13px' }}>
                    <strong>{a.instituicao}</strong> · {a.produto} · {a.taxa_display}
                    <br />
                    <span style={{ color: 'var(--text-muted)' }}>{a.descricao}</span>{' '}
                    <span style={severityPill(a.severidade)}>{a.severidade}</span>
                  </li>
                ))}
              </ul>
            </section>
          ) : (
            <section data-print-card className="print-card" style={{ ...cardStyle, background: 'var(--surface-2)' }}>
              <h2 style={{ color: 'var(--text-secondary)' }}>§4. Anomalias Detectadas</h2>
              <p style={{ fontSize: '13px', color: 'var(--text-muted)', lineHeight: 1.6, marginTop: 8 }}>
                <em>Sem anomalias detectadas com as fontes disponíveis hoje.</em>{' '}
                O detector (`spread_vs_tipo` + `residual_emissor` + `prêmio_secundário_top_decil`)
                exige <strong>ANBIMA secundário</strong> e execução de XAI em lote —
                declarados pra v1. Em <code>?demo=1</code> a seção mostra um cenário ilustrativo
                pra exercitar o pipeline de síntese.
              </p>
            </section>
          )}

          {/* §5 Notícias */}
          {relatorio.noticias_destaque.length > 0 && (
            <section data-print-card className="print-card" style={cardStyle}>
              <h2>§5. Contexto Informacional</h2>
              <ul style={{ marginTop: '8px', paddingLeft: '18px' }}>
                {relatorio.noticias_destaque.map((n, i) => (
                  <li key={i} style={{ marginBottom: '10px', fontSize: '13px' }}>
                    <a href={n.url} target="_blank" rel="noreferrer">
                      <strong>{n.titulo}</strong>
                    </a>
                    <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                      [{n.fonte}] · {new Date(n.publicada_em).toLocaleDateString('pt-BR')}
                      {n.emissores_match.length > 0 && (
                        <> · Emissores: {n.emissores_match.join(', ')}</>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* §6 Síntese Interpretativa */}
          <section data-print-card className="print-card" style={cardStyle}>
            <h2>§6. Síntese Interpretativa</h2>
            <div style={{ marginTop: '8px', fontSize: '14px', lineHeight: 1.6 }}>
              <RichText texto={relatorio.sintese_executiva} />
            </div>
          </section>

          {/* Fontes */}
          <section data-print-card className="print-card" style={cardStyle}>
            <h2>Fontes Utilizadas</h2>
            <ul style={{ marginTop: '8px', paddingLeft: '18px' }}>
              {relatorio.fontes_utilizadas.map((f, i) => (
                <li key={i} style={{ fontSize: '12px', marginBottom: '4px' }}>
                  <strong>{f.nome}</strong> — {f.descricao}
                  <br />
                  <a href={f.url} target="_blank" rel="noreferrer" style={{ fontSize: '11px' }}>
                    {f.url}
                  </a>
                  <span style={{ marginLeft: '6px', fontSize: '10px', color: 'var(--text-muted)' }}>
                    Coleta: {f.data_coleta}
                  </span>
                </li>
              ))}
            </ul>
          </section>

          {/* Disclaimer */}
          <footer className="print-disclaimer" style={{ ...cardStyle, fontSize: '11px', color: 'var(--text-muted)' }}>
            <strong>Disclaimer:</strong> {relatorio.disclaimer}
          </footer>
        </article>
      )}
    </div>
  );
}

const cardStyle: React.CSSProperties = {
  background: 'var(--surface)',
  padding: '20px',
  borderRadius: '8px',
  border: '1px solid var(--border)',
  marginBottom: '16px',
};

const labelStyle: React.CSSProperties = {
  fontSize: '11px',
  color: 'var(--text-muted)',
  fontWeight: 600,
  letterSpacing: '0.05em',
  marginBottom: '8px',
  textTransform: 'uppercase',
};

const chipRow: React.CSSProperties = {
  display: 'flex',
  flexWrap: 'wrap',
  gap: '6px',
};

function chip(active: boolean): React.CSSProperties {
  return {
    padding: '6px 12px',
    borderRadius: '9999px',
    fontSize: '12px',
    fontWeight: 500,
    border: `1px solid ${active ? 'var(--primary)' : 'var(--border)'}`,
    background: active ? 'var(--primary-glow)' : 'transparent',
    color: active ? 'var(--primary)' : 'var(--text-secondary)',
    cursor: 'pointer',
  };
}

const btnPrimary: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  padding: '8px 16px',
  borderRadius: '6px',
  background: 'var(--primary)',
  color: '#fff',
  border: 'none',
  fontSize: '13px',
  fontWeight: 600,
  cursor: 'pointer',
};

const btnGhost: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  padding: '8px 14px',
  borderRadius: '6px',
  background: 'transparent',
  color: 'var(--text-secondary)',
  border: '1px solid var(--border)',
  fontSize: '13px',
  cursor: 'pointer',
};

function Indicador({ label, value, sub, fonte }: { label: string; value: string; sub?: string; fonte?: FonteRef }) {
  return (
    <div style={{ background: 'var(--surface-2)', padding: '12px', borderRadius: '6px', border: '1px solid var(--border)' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
        <span style={{ fontSize: '10px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em' }}>
          {label.toUpperCase()}
        </span>
        {fonte && <VerFonte {...fonte} />}
      </div>
      <div style={{ fontSize: '20px', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>
        {value}
      </div>
      {sub && <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>{sub}</div>}
    </div>
  );
}

function severityPill(sev: string): React.CSSProperties {
  const map: Record<string, [string, string, string]> = {
    alto: ['var(--danger-soft)', 'var(--danger)', 'rgba(180, 35, 24, 0.20)'],
    medio: ['var(--warning-soft)', 'var(--warning)', 'rgba(184, 111, 0, 0.20)'],
    baixo: ['var(--success-soft)', 'var(--success)', 'rgba(26, 127, 79, 0.20)'],
  };
  const [bg, color, border] = map[sev] || ['var(--surface-3)', 'var(--text-muted)', 'var(--border)'];
  return {
    display: 'inline-block',
    padding: '2px 8px',
    borderRadius: '9999px',
    fontSize: '10px',
    fontWeight: 600,
    background: bg,
    color,
    border: `1px solid ${border}`,
    marginLeft: '4px',
  };
}
