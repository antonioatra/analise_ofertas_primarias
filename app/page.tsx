'use client';

import React, { useEffect, useState } from 'react';
import { gerar_cenario_macro, gerar_curva_di, CenarioMacro } from '@/src/data/mockData';
import { InsightCard, AnomaliaCard, TrendCard, Metric, CurvaDIChart } from '@/src/components/Ui';
import { ErroFonte, propsDoErro } from '@/src/components/ErroFonte';
import { fetchInsights, isAbortError } from '@/src/lib/api';
import { getDemoMode } from '@/src/lib/demoMode';
import { FONTES } from '@/src/lib/fontes';
import { Activity, TrendingUp, AlertTriangle } from 'lucide-react';

type FonteMacro = 'bcb_real' | 'mock' | 'mock_demo';

export default function DashboardPage() {
  const [macro, setMacro] = useState<CenarioMacro | null>(null);
  const [curva, setCurva] = useState<any[]>([]);
  const [fonte, setFonte] = useState<FonteMacro>('bcb_real');
  const [erro, setErro] = useState<ReturnType<typeof propsDoErro> | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      try {
        const real = await fetchInsights(ctrl.signal);
        setMacro(real.cenario as unknown as CenarioMacro);
        setCurva(real.curva_di);
        setFonte(real.fonte_macro);
      } catch (err) {
        if (isAbortError(err)) return;
        setErro(propsDoErro(err));
        if (getDemoMode()) {
          setMacro(gerar_cenario_macro());
          setCurva(gerar_curva_di());
          setFonte('mock_demo');
        }
      }
    })();
    return () => ctrl.abort();
  }, []);

  const fonteLabel =
    fonte === 'bcb_real' ? '● BCB AO VIVO' : fonte === 'mock_demo' ? '○ DEMO MOCK' : '○ MOCK LOCAL';
  const fonteCor = fonte === 'bcb_real' ? 'var(--success)' : 'var(--warning)';
  const fonteBg =
    fonte === 'bcb_real' ? 'var(--success-soft)' : 'var(--warning-soft)';
  const fonteBorder =
    fonte === 'bcb_real' ? 'rgba(26, 127, 79, 0.20)' : 'rgba(184, 111, 0, 0.20)';

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
      {/* Header */}
      <div className="flex justify-between items-center mb-4">
        <div>
          <h1 style={{ marginBottom: '8px' }}>
            <Activity style={{ display: 'inline', marginRight: '12px', color: 'var(--primary)' }} />
            Dashboard Macro
          </h1>
          <p>Cockpit de cenário — visão em tempo real do mercado de crédito</p>
        </div>
        <div style={{ display: 'flex', gap: '8px' }}>
          <span style={{
            display: 'inline-block',
            padding: '5px 14px',
            borderRadius: '9999px',
            background: fonteBg,
            color: fonteCor,
            border: `1px solid ${fonteBorder}`,
            fontFamily: 'var(--font-mono)',
            fontSize: '11px',
            fontWeight: 600,
            letterSpacing: '0.06em'
          }}>{fonteLabel}</span>
          <span style={{
            display: 'inline-block',
            padding: '5px 14px',
            borderRadius: '9999px',
            background: 'var(--success-soft)',
            color: 'var(--success)',
            border: '1px solid rgba(26, 127, 79, 0.20)',
            fontFamily: 'var(--font-mono)',
            fontSize: '11px',
            fontWeight: 600,
            letterSpacing: '0.06em'
          }}>● MERCADO ABERTO</span>
        </div>
      </div>

      {erro && <ErroFonte {...erro} />}

      {!macro ? (
        <div style={{ padding: '60px 0', textAlign: 'center', color: 'var(--text-muted)' }}>
          {erro ? 'Sem dados para exibir.' : 'Carregando cenário macro…'}
        </div>
      ) : (
        <>
          <hr style={{ border: 'none', borderTop: '1px solid var(--border)', margin: '24px 0' }} />

          {/* KPIs — D18: cada número expõe a fonte primária via popover */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
            <Metric
              label="SELIC"
              value={`${macro.termometro.selic_atual}%`}
              delta={`Projeção 12m: ${macro.termometro.selic_projecao_12m}%`}
              fonte={{ ...FONTES.BCB_SGS_SELIC, data_coleta: new Date().toISOString().slice(0, 10) }}
            />
            <Metric
              label="IPCA 12m"
              value={`${macro.termometro.ipca_12m}%`}
              delta={`Projeção: ${macro.termometro.ipca_projecao}%`}
              fonte={{ ...FONTES.BCB_IPCA_12M, data_coleta: new Date().toISOString().slice(0, 10) }}
            />
            <Metric
              label="Dólar"
              value={`R$ ${macro.termometro.dolar.toFixed(2).replace('.', ',')}`}
              delta="-0.32%"
              fonte={{ ...FONTES.BCB_USD, data_coleta: new Date().toISOString().slice(0, 10) }}
            />
            <Metric
              label="Ibovespa"
              value={macro.termometro.ibovespa}
              delta={`+${macro.termometro.ibovespa_delta}%`}
              fonte={{ ...FONTES.BRAPI_QUOTE, data_coleta: new Date().toISOString().slice(0, 10) }}
            />
          </div>

          {/* Termômetro IA */}
          <div style={{ marginTop: '24px' }}>
            <InsightCard label="Termômetro de Mercado • Insights IA" texto={macro.termometro.resumo_ia} />
          </div>

          {/* Trends */}
          <div style={{ marginTop: '40px' }}>
            <h3 className="flex items-center" style={{ marginBottom: '8px' }}>
              <TrendingUp style={{ marginRight: '8px' }} size={20} /> Tendências do Mercado
            </h3>
            <p style={{ marginBottom: '16px' }}>Variações nas últimas 48 horas por segmento</p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
              {macro.trends.map((t, idx) => (
                <TrendCard key={idx} {...t} />
              ))}
            </div>
          </div>

          <hr style={{ border: 'none', borderTop: '1px solid var(--border)', margin: '40px 0' }} />

          {/* Radar de Anomalias & Curva DI */}
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.5fr', gap: '32px' }}>
            <div>
              <h3 className="flex items-center" style={{ marginBottom: '8px', color: 'var(--danger)' }}>
                <AlertTriangle style={{ marginRight: '8px' }} size={20} /> Radar de Anomalias
              </h3>
              <p style={{ marginBottom: '16px' }}>Top ofertas fora da curva detectadas pelo motor de análise</p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                {macro.anomalias.map((a, idx) => (
                  <AnomaliaCard key={idx} {...a} />
                ))}
              </div>
            </div>

            <div>
              <h3 style={{ marginBottom: '8px' }}>📉 Curva de Juros Futuros (DI)</h3>
              <p style={{ marginBottom: '16px' }}>Análise visual de spread dinâmico — Hoje vs 30d vs 90d</p>

              <div style={{
                background: 'var(--surface)',
                border: '1px solid var(--border)',
                borderRadius: '12px',
                padding: '24px 16px'
              }}>
                <CurvaDIChart data={curva} />
              </div>

              <details style={{ marginTop: '16px' }}>
                <summary style={{ cursor: 'pointer', fontFamily: 'var(--font-sans)', fontSize: '14px', fontWeight: 600, color: 'var(--primary)' }}>
                  📋 Dados da Curva DI
                </summary>
                <div style={{ marginTop: '16px', background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '8px', overflow: 'hidden' }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Contrato</th>
                        <th>Hoje (%)</th>
                        <th>30d Atrás (%)</th>
                        <th>90d Atrás (%)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {curva.map((c, i) => (
                        <tr key={i}>
                          <td style={{ fontFamily: 'var(--font-mono)' }}>{c.contrato}</td>
                          <td>{c.hoje.toFixed(2)}</td>
                          <td>{c["30d_atras"].toFixed(2)}</td>
                          <td>{c["90d_atras"].toFixed(2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
