'use client';

import React from 'react';
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, ComposedChart, Line, Bar, BarChart, CartesianGrid, ReferenceLine } from 'recharts';
import { VerFonte, type FonteRef } from '@/src/components/VerFonte';

// --- Card Components ---

export const InsightCard = ({ label, texto }: { label: string, texto: string }) => (
  <div style={{
    background: 'linear-gradient(135deg, #102034 0%, #1b2b3f 100%)',
    borderLeft: '3px solid #0566d9',
    borderRadius: '0 8px 8px 0',
    padding: '20px 24px',
    margin: '12px 0'
  }}>
    <div style={{
      fontFamily: "'Space Grotesk', sans-serif",
      fontSize: '11px',
      fontWeight: 600,
      letterSpacing: '0.05em',
      textTransform: 'uppercase',
      color: '#909097',
      marginBottom: '10px'
    }}>🧠 {label}</div>
    <div style={{
      fontFamily: "'Inter', sans-serif",
      fontSize: '15px',
      lineHeight: 1.65,
      color: '#d3e4fe'
    }}>{texto}</div>
  </div>
);

export const AnomaliaCard = ({ instituicao, produto, taxa, descricao, severidade }: any) => {
  const cores = { alto: '#EF4444', medio: '#F59E0B', baixo: '#10B981' };
  const cor = cores[severidade as keyof typeof cores];

  return (
    <div style={{
      background: 'linear-gradient(135deg, #102034 0%, #1b2b3f 100%)',
      borderLeft: `3px solid ${cor}`,
      borderRadius: '0 8px 8px 0',
      padding: '16px 20px',
      margin: '8px 0',
      border: '1px solid rgba(255,255,255,0.04)'
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div>
          <div style={{ fontSize: '15px', fontWeight: 600, color: '#d3e4fe', marginBottom: '4px' }}>{instituicao}</div>
          <div style={{ fontSize: '13px', color: '#909097' }}>{produto}</div>
        </div>
        <div style={{
          fontFamily: "'Space Grotesk', sans-serif",
          fontSize: '20px',
          fontWeight: 500,
          color: '#d3e4fe'
        }}>{taxa}</div>
      </div>
      <div style={{ marginTop: '10px' }}>
        <span style={{
          display: 'inline-block',
          padding: '3px 10px',
          borderRadius: '9999px',
          background: `${cor}1f`,
          color: cor,
          fontFamily: "'Space Grotesk', sans-serif",
          fontSize: '11px',
          fontWeight: 600
        }}>{descricao}</span>
      </div>
    </div>
  );
};

export const TrendCard = ({ icone, categoria, variacao_48h, resumo, sparkline }: any) => {
  const variacao = variacao_48h || 0;
  const isPos = variacao > 0;
  const cor = isPos ? '#4edea3' : (variacao < 0 ? '#ffb4ab' : '#909097');
  const seta = isPos ? '↑' : (variacao < 0 ? '↓' : '→');
  
  const sparklineData = sparkline.map((v: number, i: number) => ({ val: v, i }));

  return (
    <div style={{
      background: 'linear-gradient(135deg, #102034 0%, #1b2b3f 100%)',
      border: '1px solid rgba(255,255,255,0.04)',
      borderRadius: '8px',
      padding: '20px',
      height: '100%',
      display: 'flex',
      flexDirection: 'column',
      justifyContent: 'space-between'
    }}>
      <div>
        <div style={{
          fontFamily: "'Space Grotesk', sans-serif",
          fontSize: '11px',
          fontWeight: 600,
          letterSpacing: '0.05em',
          textTransform: 'uppercase',
          color: '#909097',
          marginBottom: '8px'
        }}>{icone} {categoria}</div>
        <div style={{
          fontFamily: "'Space Grotesk', sans-serif",
          fontSize: '22px',
          fontWeight: 500,
          color: cor
        }}>{seta} {variacao > 0 ? '+' : ''}{variacao.toFixed(2)}%</div>
      </div>
      <div style={{ height: '40px', margin: '12px 0' }}>
        <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
          <AreaChart data={sparklineData}>
            <Area type="monotone" dataKey="val" stroke={cor} fill={`${cor}22`} strokeWidth={2} isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <div style={{ fontSize: '12px', color: '#909097' }}>{resumo}</div>
    </div>
  );
};

export const Metric = ({ label, value, delta, fonte }: { label: string; value: string; delta: string; fonte?: FonteRef }) => (
  <div style={{
    background: 'linear-gradient(135deg, #102034 0%, #1b2b3f 100%)',
    border: '1px solid rgba(255,255,255,0.06)',
    borderRadius: '8px',
    padding: '16px 20px'
  }}>
    <div style={{
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      gap: 6,
      fontFamily: "'Space Grotesk', sans-serif",
      fontSize: '12px',
      fontWeight: 600,
      letterSpacing: '0.05em',
      textTransform: 'uppercase',
      color: '#909097'
    }}>
      <span>{label}</span>
      {fonte && <VerFonte {...fonte} />}
    </div>
    <div style={{
      fontFamily: "'Space Grotesk', sans-serif",
      fontSize: '28px',
      fontWeight: 500,
      color: '#d3e4fe',
      margin: '4px 0'
    }}>{value}</div>
    <div style={{ fontSize: '13px', color: delta.includes('+') || delta.includes('Proj') ? '#4edea3' : '#ffb4ab' }}>
      {delta}
    </div>
  </div>
);


// --- Chart Components ---

const tooltipStyle = {
  backgroundColor: '#1b2b3f',
  border: '1px solid rgba(255,255,255,0.1)',
  borderRadius: '8px',
  color: '#d3e4fe',
  fontFamily: 'Inter, sans-serif'
};

export const CurvaDIChart = ({ data }: { data: any[] }) => {
  return (
    <div style={{ height: '350px', width: '100%', marginTop: '16px' }}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
        <ComposedChart data={data} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(69, 70, 77, 0.3)" vertical={false} />
          <XAxis dataKey="contrato" axisLine={false} tickLine={false} tick={{fill: '#909097', fontSize: 11}} dy={10} />
          <YAxis axisLine={false} tickLine={false} tick={{fill: '#909097', fontSize: 11}} dx={-10} domain={['dataMin - 0.5', 'dataMax + 0.5']} />
          <Tooltip contentStyle={tooltipStyle} />
          <Line type="monotone" dataKey="hoje" name="Hoje" stroke="#0566d9" strokeWidth={3} dot={{r: 4, strokeWidth: 2, fill: '#0566d9', stroke: '#adc6ff'}} />
          <Line type="monotone" dataKey="30d_atras" name="30 dias atrás" stroke="rgba(173, 198, 255, 0.5)" strokeDasharray="5 5" strokeWidth={2} dot={false} />
          <Line type="monotone" dataKey="90d_atras" name="90 dias atrás" stroke="rgba(144, 144, 151, 0.5)" strokeDasharray="3 3" strokeWidth={2} dot={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
};

export const ScoreGauge = ({ score }: { score: number }) => {
  const isGood = score >= 80;
  const isWarn = score >= 50 && score < 80;
  const cor = isGood ? '#4edea3' : isWarn ? '#F59E0B' : '#EF4444';
  
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '20px 0' }}>
      <div style={{
        position: 'relative',
        width: '160px',
        height: '80px',
        overflow: 'hidden',
        borderBottom: `2px solid ${cor}`
      }}>
        <div style={{
          position: 'absolute',
          top: 0,
          left: 0,
          width: '160px',
          height: '160px',
          borderRadius: '50%',
          border: '15px solid rgba(255,255,255,0.06)',
          borderBottomColor: 'transparent',
          borderRightColor: 'transparent',
          transform: `rotate(${-45 + (score / 100) * 180}deg)`,
          borderTopColor: cor,
          borderLeftColor: cor,
          transition: 'transform 1s ease-out'
        }} />
      </div>
      <div style={{ marginTop: '16px', fontFamily: "'Space Grotesk', sans-serif" }}>
        <span style={{ fontSize: '42px', fontWeight: 600, color: '#d3e4fe' }}>{score}</span>
        <span style={{ fontSize: '18px', color: '#909097' }}>/100</span>
      </div>
    </div>
  );
};
