'use client';

import React, { useEffect, useState } from 'react';
import { gerar_cenario_macro, gerar_curva_di, CenarioMacro } from '@/src/data/mockData';
import { InsightCard, AnomaliaCard, TrendCard, Metric, CurvaDIChart } from '@/src/components/Ui';
import { fetchInsights } from '@/src/lib/api';
import { Activity, TrendingUp, AlertTriangle } from 'lucide-react';

type FonteMacro = 'bcb_real' | 'mock';

export default function DashboardPage() {
  const [macro, setMacro] = useState<CenarioMacro | null>(null);
  const [curva, setCurva] = useState<any[]>([]);
  const [fonte, setFonte] = useState<FonteMacro>('mock');

  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      const real = await fetchInsights(ctrl.signal);
      if (real) {
        setMacro(real.cenario as unknown as CenarioMacro);
        setCurva(real.curva_di);
        setFonte(real.fonte_macro);
      } else {
        // API offline → fallback ao mock TS
        setMacro(gerar_cenario_macro());
        setCurva(gerar_curva_di());
        setFonte('mock');
      }
    })();
    return () => ctrl.abort();
  }, []);

  if (!macro) return null;

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
      {/* Header */}
      <div className="flex justify-between items-center mb-4">
        <div>
          <h1 style={{ marginBottom: '8px' }}>
            <Activity style={{ display: 'inline', marginRight: '12px', color: 'var(--primary-light)' }} />
            Dashboard Macro
          </h1>
          <p>Cockpit de cenário — visão em tempo real do mercado de crédito</p>
        </div>
        <div style={{ display: 'flex', gap: '8px' }}>
          <span style={{
            display: 'inline-block',
            padding: '6px 16px',
            borderRadius: '9999px',
            background: fonte === 'bcb_real' ? 'rgba(78, 222, 163, 0.12)' : 'rgba(245, 158, 11, 0.12)',
            color: fonte === 'bcb_real' ? 'var(--success)' : 'var(--warning)',
            fontFamily: "'Space Grotesk', sans-serif",
            fontSize: '12px',
            fontWeight: 600,
            letterSpacing: '0.04em'
          }}>{fonte === 'bcb_real' ? '● BCB AO VIVO' : '○ MOCK LOCAL'}</span>
          <span style={{
            display: 'inline-block',
            padding: '6px 16px',
            borderRadius: '9999px',
            background: 'rgba(78, 222, 163, 0.12)',
            color: 'var(--success)',
            fontFamily: "'Space Grotesk', sans-serif",
            fontSize: '12px',
            fontWeight: 600,
            letterSpacing: '0.04em'
          }}>● MERCADO ABERTO</span>
        </div>
      </div>

      <hr style={{ border: 'none', borderTop: '1px solid var(--border)', margin: '24px 0' }} />

      {/* KPIs */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
        <Metric label="SELIC" value={`${macro.termometro.selic_atual}%`} delta={`Projeção 12m: ${macro.termometro.selic_projecao_12m}%`} />
        <Metric label="IPCA 12m" value={`${macro.termometro.ipca_12m}%`} delta={`Projeção: ${macro.termometro.ipca_projecao}%`} />
        <Metric label="Dólar" value={`R$ ${macro.termometro.dolar.toFixed(2).replace('.', ',')}`} delta="-0.32%" />
        <Metric label="Ibovespa" value={macro.termometro.ibovespa} delta={`+${macro.termometro.ibovespa_delta}%`} />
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
            <summary style={{ cursor: 'pointer', fontFamily: "'Inter', sans-serif", fontSize: '14px', fontWeight: 600, color: 'var(--primary-light)' }}>
              📋 Dados da Curva DI
            </summary>
            <div style={{ marginTop: '16px', background: 'var(--surface)', borderRadius: '8px', overflow: 'hidden' }}>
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
                      <td style={{ fontFamily: "'Space Grotesk', sans-serif" }}>{c.contrato}</td>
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
    </div>
  );
}
