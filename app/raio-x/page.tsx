'use client';

import React, { useState, useEffect } from 'react';
import { useSearchParams } from 'next/navigation';
import { FileSearch, ArrowLeft, Info, CheckCircle2, TrendingUp } from 'lucide-react';
import {
  gerar_ofertas_mercado,
  gerar_sintetica_llm,
  gerar_xai_drivers,
  gerar_historico_oferta,
  Oferta
} from '@/src/data/mockData';
import { ScoreGauge } from '@/src/components/Ui';
import { ErroFonte, propsDoErro } from '@/src/components/ErroFonte';
import { fetchOferta, fetchScreener, fetchXAI, isAbortError } from '@/src/lib/api';
import { getDemoMode } from '@/src/lib/demoMode';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell, CartesianGrid, LineChart, Line } from 'recharts';

export default function RaioXPage() {
  const searchParams = useSearchParams();
  const idParam = searchParams.get('id');

  const [oferta, setOferta] = useState<Oferta | null>(null);
  const [sintetica, setSintetica] = useState('');
  const [xaiDrivers, setXaiDrivers] = useState<any[]>([]);
  const [historico, setHistorico] = useState<any[]>([]);
  const [erro, setErro] = useState<ReturnType<typeof propsDoErro> | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      try {
        let alvoId = idParam;
        if (!alvoId) {
          const lista = await fetchScreener({ limit: 50 }, ctrl.signal);
          const quenteApi = lista.find((o) => o.veredito === 'Quente') || lista[0];
          alvoId = quenteApi?.id ?? null;
        }
        if (!alvoId) {
          setErro({ mensagem: 'Nenhuma oferta disponível para análise.' });
          return;
        }
        const [oApi, xApi] = await Promise.all([
          fetchOferta(alvoId, ctrl.signal),
          fetchXAI(alvoId, ctrl.signal),
        ]);
        setOferta(oApi);
        setSintetica(xApi.sintetica_llm);
        setXaiDrivers(xApi.drivers);
        setHistorico(xApi.historico_12m);
      } catch (err) {
        if (isAbortError(err)) return;
        setErro(propsDoErro(err));
        if (getDemoMode()) {
          const todasOfertas = gerar_ofertas_mercado();
          const quente = todasOfertas.find((o) => o.veredito === 'Quente') || todasOfertas[0];
          setOferta(quente);
          setSintetica(gerar_sintetica_llm(quente.instituicao, quente.produto, quente.taxa, quente.veredito));
          setXaiDrivers(gerar_xai_drivers(quente.taxa));
          setHistorico(gerar_historico_oferta(quente.taxa, 12));
        }
      }
    })();
    return () => ctrl.abort();
  }, [idParam]);

  if (!oferta) {
    return (
      <div style={{ maxWidth: '800px', margin: '0 auto', padding: '40px 0' }}>
        {erro ? <ErroFonte {...erro} /> : <div style={{ padding: '40px' }}>Carregando motor XAI...</div>}
      </div>
    );
  }

  // Formatação para gráfico Waterfall simples via BarChart manipulado
  const baseValue = 11.20; // do mockData
  let currentVal = baseValue;
  const waterfallData = xaiDrivers.map((driver, index) => {
    if (driver.tipo === 'base') {
      return { name: driver.fator, base: 0, val: driver.impacto, total: driver.impacto, color: '#0566d9' };
    } else {
      const prevVal = currentVal;
      currentVal += (driver.tipo === 'adicao' ? driver.impacto : -driver.impacto);
      const isPositive = driver.tipo === 'adicao';
      return { 
        name: driver.fator, 
        base: isPositive ? prevVal : currentVal, 
        val: driver.impacto, 
        total: currentVal, 
        color: isPositive ? '#4edea3' : '#ffb4ab',
        isPositive 
      };
    }
  }).concat([{ name: 'Taxa Final', base: 0, val: currentVal, total: currentVal, color: '#d3e4fe' }]);

  const CustomTooltip = ({ active, payload, label }: any) => {
    if (active && payload && payload.length) {
      const { val, color, isPositive, base } = payload[0].payload;
      return (
        <div style={{ background: '#1b2b3f', padding: '12px', border: '1px solid rgba(255,255,255,0.1)', borderRadius: '8px', color: '#d3e4fe' }}>
          <p style={{ fontWeight: 600, marginBottom: '8px' }}>{label}</p>
          {base === 0 ? (
            <p>Valor Final: <strong style={{ color }}>{val.toFixed(2)}%</strong></p>
          ) : (
            <p>Impacto: <strong style={{ color }}>{isPositive ? '+' : '-'}{val.toFixed(2)}%</strong></p>
          )}
        </div>
      );
    }
    return null;
  };

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
      <a href="/screener" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', color: 'var(--text-muted)', marginBottom: '24px', fontSize: '14px', textDecoration: 'none' }}>
        <ArrowLeft size={16} /> Voltar para o Screener
      </a>

      {/* Header */}
      <h1 className="flex items-center" style={{ marginBottom: '8px' }}>
        <FileSearch style={{ marginRight: '12px', color: 'var(--primary-light)' }} />
        Raio-X da Oferta (XAI)
      </h1>
      <p style={{ marginBottom: '32px' }}>Análise profunda de precificação por Inteligência Artificial Explicável (Explainable AI)</p>

      {erro && <ErroFonte {...erro} />}

      {/* Oferta Info Bar */}
      <div style={{ 
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        background: 'var(--surface)', padding: '24px', borderRadius: '12px', border: '1px solid var(--border)', marginBottom: '32px'
      }}>
        <div style={{ display: 'flex', gap: '40px' }}>
          <div>
            <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px', fontWeight: 600 }}>INSTITUIÇÃO</div>
            <div style={{ fontSize: '20px', fontWeight: 500 }}>{oferta.instituicao} <span style={{ fontSize: '13px', color: 'var(--text-muted)', background: 'rgba(255,255,255,0.05)', padding: '2px 6px', borderRadius: '4px' }}>{oferta.rating}</span></div>
          </div>
          <div>
            <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px', fontWeight: 600 }}>PRODUTO</div>
            <div style={{ fontSize: '20px', fontWeight: 500 }}>{oferta.produto} {oferta.indexador}</div>
          </div>
          <div>
            <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px', fontWeight: 600 }}>PRAZO</div>
            <div style={{ fontSize: '20px', fontWeight: 500 }}>{oferta.prazo_label}</div>
          </div>
        </div>
        
        <div style={{ textAlign: 'right' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px', fontWeight: 600 }}>TAXA FINAL ESTIMADA</div>
          <div style={{ fontSize: '32px', fontWeight: 700, color: 'var(--primary-light)', fontFamily: "'Space Grotesk'" }}>{oferta.taxa}{oferta.unidade}</div>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr', gap: '32px' }}>
        {/* Esquerda: Explicação */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '32px' }}>
          
          {/* Sintese LLM */}
          <div style={{ background: 'linear-gradient(to right, #102034, #1b2b3f)', padding: '24px', borderRadius: '12px', borderLeft: '4px solid var(--primary)' }}>
            <div className="flex items-center" style={{ fontSize: '12px', fontWeight: 600, color: 'var(--primary-light)', marginBottom: '16px', letterSpacing: '0.05em' }}>
              <Info size={16} style={{ marginRight: '8px' }} /> SÍNTESE DO AGENTE LLM
            </div>
            <div style={{ fontSize: '16px', lineHeight: 1.7, color: '#d3e4fe' }}>
              {sintetica}
            </div>
          </div>

          {/* Gráfico Cascata / Waterfall */}
          <div style={{ background: 'var(--surface)', padding: '24px', borderRadius: '12px', border: '1px solid var(--border)' }}>
            <h3 style={{ marginBottom: '8px' }}>Decomposição XAI (Waterfall)</h3>
            <p style={{ color: 'var(--text-muted)', fontSize: '14px', marginBottom: '24px' }}>Entenda exatamente o que compõe a taxa desta oferta, fator por fator.</p>
            
            <div style={{ height: '350px', width: '100%' }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={waterfallData} margin={{ top: 20, right: 30, left: 10, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="rgba(255,255,255,0.05)" />
                  <XAxis dataKey="name" tick={{ fill: '#909097', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <YAxis domain={['dataMin - 1', 'dataMax + 1']} tick={{ fill: '#909097', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <Tooltip content={<CustomTooltip />} cursor={{ fill: 'rgba(255,255,255,0.02)' }} />
                  {/* Barra transparente para dar o efeito de cascata flutuante */}
                  <Bar dataKey="base" stackId="a" fill="transparent" isAnimationActive={false} />
                  <Bar dataKey="val" stackId="a" isAnimationActive={false}>
                    {waterfallData.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={entry.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

        </div>

        {/* Direita: Score e Historico */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '32px' }}>
          
          <div style={{ background: 'var(--surface)', padding: '24px', borderRadius: '12px', border: '1px solid var(--border)' }}>
            <h3 style={{ textAlign: 'center', marginBottom: '8px' }}>Veredito do Modelo</h3>
            <div style={{ textAlign: 'center', marginBottom: '24px' }}>
              <span style={{
                padding: '6px 16px',
                borderRadius: '9999px',
                fontSize: '14px',
                fontWeight: 600,
                background: oferta.veredito === 'Quente' ? 'rgba(78, 222, 163, 0.12)' : oferta.veredito === 'Morna' ? 'rgba(245, 158, 11, 0.12)' : 'rgba(239, 68, 68, 0.12)',
                color: oferta.veredito === 'Quente' ? 'var(--success)' : oferta.veredito === 'Morna' ? 'var(--warning)' : 'var(--danger)',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '6px'
              }}>
                <CheckCircle2 size={16} /> OPORTUNIDADE {oferta.veredito.toUpperCase()}
              </span>
            </div>
            
            <ScoreGauge score={oferta.score_oportunidade} />
            <p style={{ textAlign: 'center', color: 'var(--text-muted)', fontSize: '13px', marginTop: '16px' }}>
              Score calculado via Machine Learning ponderando prazo, risco do emissor e liquidez.
            </p>
          </div>

          <div style={{ background: 'var(--surface)', padding: '24px', borderRadius: '12px', border: '1px solid var(--border)' }}>
            <h3 className="flex items-center" style={{ marginBottom: '8px' }}><TrendingUp size={18} style={{ marginRight: '8px' }} /> Histórico do Produto</h3>
            <p style={{ color: 'var(--text-muted)', fontSize: '14px', marginBottom: '24px' }}>Comportamento da taxa desta oferta nos últimos 12 meses.</p>
            
            <div style={{ height: '220px', width: '100%' }}>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={historico} margin={{ top: 5, right: 5, left: -20, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="rgba(255,255,255,0.05)" />
                  <XAxis dataKey="mes" tick={{ fill: '#909097', fontSize: 10 }} axisLine={false} tickLine={false} />
                  <YAxis domain={['dataMin - 0.5', 'dataMax + 0.5']} tick={{ fill: '#909097', fontSize: 10 }} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={{ backgroundColor: '#1b2b3f', border: '1px solid rgba(255,255,255,0.1)', borderRadius: '8px', color: '#d3e4fe' }} />
                  <Line type="monotone" dataKey="taxa" stroke="var(--primary-light)" strokeWidth={2} dot={{ r: 3, fill: 'var(--primary-light)', strokeWidth: 0 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

        </div>
      </div>
    </div>
  );
}
