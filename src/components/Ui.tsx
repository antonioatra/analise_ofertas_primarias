'use client';

import React from 'react';
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, ComposedChart, Line, CartesianGrid } from 'recharts';
import { VerFonte, type FonteRef } from '@/src/components/VerFonte';

// --- Card Components ---

export const InsightCard = ({ label, texto }: { label: string, texto: string }) => (
  <div style={{
    background: 'linear-gradient(135deg, var(--primary-dark) 0%, var(--primary) 100%)',
    borderRadius: 'var(--radius-lg)',
    padding: '24px 28px',
    margin: '12px 0',
    boxShadow: '0 12px 32px -16px rgba(0, 43, 92, 0.45)',
  }}>
    <div style={{
      fontFamily: 'var(--font-mono)',
      fontSize: '10.5px',
      fontWeight: 600,
      letterSpacing: '0.12em',
      textTransform: 'uppercase',
      color: 'rgba(255,255,255,0.7)',
      marginBottom: '12px'
    }}>{label}</div>
    <div style={{
      fontFamily: 'var(--font-serif)',
      fontSize: '17px',
      fontWeight: 400,
      lineHeight: 1.55,
      letterSpacing: '-0.005em',
      color: '#ffffff',
    }}>{texto}</div>
  </div>
);

export const AnomaliaCard = ({ instituicao, produto, taxa, descricao, severidade }: any) => {
  const corMap: Record<string, string> = {
    alto: 'var(--danger)',
    medio: 'var(--warning)',
    baixo: 'var(--success)',
  };
  const corSoftMap: Record<string, string> = {
    alto: 'var(--danger-soft)',
    medio: 'var(--warning-soft)',
    baixo: 'var(--success-soft)',
  };
  const corBorderMap: Record<string, string> = {
    alto: 'rgba(180, 35, 24, 0.20)',
    medio: 'rgba(184, 111, 0, 0.20)',
    baixo: 'rgba(26, 127, 79, 0.20)',
  };
  const cor = corMap[severidade] ?? 'var(--text-muted)';
  const corSoft = corSoftMap[severidade] ?? 'var(--surface-3)';
  const corBorder = corBorderMap[severidade] ?? 'var(--border)';

  return (
    <div style={{
      background: 'var(--surface)',
      borderLeft: `3px solid ${cor}`,
      borderTop: '1px solid var(--border)',
      borderRight: '1px solid var(--border)',
      borderBottom: '1px solid var(--border)',
      borderRadius: '0 var(--radius-lg) var(--radius-lg) 0',
      padding: '16px 20px',
      margin: '8px 0',
      boxShadow: 'var(--shadow-soft)',
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div>
          <div style={{ fontSize: '15px', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '4px' }}>{instituicao}</div>
          <div style={{ fontSize: '13px', color: 'var(--text-muted)' }}>{produto}</div>
        </div>
        <div style={{
          fontFamily: 'var(--font-serif)',
          fontSize: '22px',
          fontWeight: 500,
          color: 'var(--text-primary)',
          letterSpacing: '-0.02em',
        }}>{taxa}</div>
      </div>
      <div style={{ marginTop: '10px' }}>
        <span style={{
          display: 'inline-block',
          padding: '3px 10px',
          borderRadius: '9999px',
          background: corSoft,
          color: cor,
          border: `1px solid ${corBorder}`,
          fontFamily: 'var(--font-mono)',
          fontSize: '10.5px',
          fontWeight: 600,
          letterSpacing: '0.04em',
        }}>{descricao}</span>
      </div>
    </div>
  );
};

export const TrendCard = ({ icone, categoria, variacao_48h, resumo, sparkline }: any) => {
  const variacao = variacao_48h || 0;
  const isPos = variacao > 0;
  const cor = isPos ? 'var(--success)' : (variacao < 0 ? 'var(--danger)' : 'var(--text-muted)');
  const corHex = isPos ? '#1a7f4f' : (variacao < 0 ? '#b42318' : '#677589');
  const seta = isPos ? '↑' : (variacao < 0 ? '↓' : '→');

  const sparklineData = sparkline.map((v: number, i: number) => ({ val: v, i }));

  return (
    <div style={{
      background: 'var(--surface)',
      border: '1px solid var(--border)',
      borderRadius: 'var(--radius-lg)',
      padding: '20px',
      height: '100%',
      display: 'flex',
      flexDirection: 'column',
      justifyContent: 'space-between',
      boxShadow: 'var(--shadow-soft)',
    }}>
      <div>
        <div style={{
          fontFamily: 'var(--font-mono)',
          fontSize: '10.5px',
          fontWeight: 600,
          letterSpacing: '0.10em',
          textTransform: 'uppercase',
          color: 'var(--text-muted)',
          marginBottom: '8px'
        }}>{icone} {categoria}</div>
        <div style={{
          fontFamily: 'var(--font-serif)',
          fontSize: '24px',
          fontWeight: 500,
          letterSpacing: '-0.02em',
          color: cor,
        }}>{seta} {variacao > 0 ? '+' : ''}{variacao.toFixed(2)}%</div>
      </div>
      <div style={{ height: '40px', margin: '12px 0' }}>
        <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
          <AreaChart data={sparklineData}>
            <Area type="monotone" dataKey="val" stroke={corHex} fill={`${corHex}22`} strokeWidth={2} isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <div style={{ fontSize: '12.5px', color: 'var(--text-muted)', lineHeight: 1.5 }}>{resumo}</div>
    </div>
  );
};

export const Metric = ({ label, value, delta, fonte }: { label: string; value: string; delta: string; fonte?: FonteRef }) => {
  const positive = delta.includes('+') || delta.includes('Proj');
  return (
    <div style={{
      background: 'var(--surface)',
      border: '1px solid var(--border)',
      borderRadius: 'var(--radius-lg)',
      padding: '20px 22px',
      boxShadow: 'var(--shadow-soft)',
    }}>
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 6,
        fontFamily: 'var(--font-mono)',
        fontSize: '10.5px',
        fontWeight: 600,
        letterSpacing: '0.10em',
        textTransform: 'uppercase',
        color: 'var(--text-muted)',
      }}>
        <span>{label}</span>
        {fonte && <VerFonte {...fonte} />}
      </div>
      <div style={{
        fontFamily: 'var(--font-serif)',
        fontSize: '30px',
        fontWeight: 500,
        color: 'var(--text-primary)',
        margin: '6px 0 4px',
        letterSpacing: '-0.02em',
        lineHeight: 1.1,
      }}>{value}</div>
      <div style={{ fontSize: '12.5px', color: positive ? 'var(--success)' : 'var(--danger)', fontFamily: 'var(--font-mono)', letterSpacing: '0.02em' }}>
        {delta}
      </div>
    </div>
  );
};


// --- Chart Components ---

const tooltipStyle = {
  backgroundColor: '#ffffff',
  border: '1px solid var(--border-strong)',
  borderRadius: '6px',
  color: 'var(--text-primary)',
  fontFamily: 'var(--font-sans)',
  boxShadow: '0 8px 24px -8px rgba(11,28,48,0.18)',
};

export const CurvaDIChart = ({ data }: { data: any[] }) => {
  return (
    <div style={{ height: '350px', width: '100%', marginTop: '16px' }}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
        <ComposedChart data={data} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#eef1f5" vertical={false} />
          <XAxis dataKey="contrato" axisLine={false} tickLine={false} tick={{fill: '#677589', fontSize: 11}} dy={10} />
          <YAxis axisLine={false} tickLine={false} tick={{fill: '#677589', fontSize: 11}} dx={-10} domain={['dataMin - 0.5', 'dataMax + 0.5']} />
          <Tooltip contentStyle={tooltipStyle} />
          <Line type="monotone" dataKey="hoje" name="Hoje" stroke="#003874" strokeWidth={3} dot={{r: 4, strokeWidth: 2, fill: '#003874', stroke: '#ffffff'}} />
          <Line type="monotone" dataKey="30d_atras" name="30 dias atrás" stroke="rgba(0, 56, 116, 0.45)" strokeDasharray="5 5" strokeWidth={2} dot={false} />
          <Line type="monotone" dataKey="90d_atras" name="90 dias atrás" stroke="rgba(103, 117, 137, 0.55)" strokeDasharray="3 3" strokeWidth={2} dot={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
};

export const ScoreGauge = ({ score }: { score: number }) => {
  const isGood = score >= 80;
  const isWarn = score >= 50 && score < 80;
  const cor = isGood ? '#1a7f4f' : isWarn ? '#b86f00' : '#b42318';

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
          border: '15px solid #eef1f5',
          borderBottomColor: 'transparent',
          borderRightColor: 'transparent',
          transform: `rotate(${-45 + (score / 100) * 180}deg)`,
          borderTopColor: cor,
          borderLeftColor: cor,
          transition: 'transform 1s ease-out'
        }} />
      </div>
      <div style={{ marginTop: '16px', fontFamily: 'var(--font-serif)', letterSpacing: '-0.02em' }}>
        <span style={{ fontSize: '44px', fontWeight: 500, color: 'var(--text-primary)' }}>{score}</span>
        <span style={{ fontSize: '18px', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>/100</span>
      </div>
    </div>
  );
};
