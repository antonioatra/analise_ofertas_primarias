'use client';

import React, { Suspense, useState, useEffect } from 'react';
import { useSearchParams } from 'next/navigation';
import { FileSearch, ArrowLeft, Info, CheckCircle2, TrendingUp, Users } from 'lucide-react';
import {
  gerar_ofertas_mercado,
  gerar_sintetica_llm,
  gerar_xai_drivers,
  gerar_historico_oferta,
  Oferta,
  CoordenadorSindicato,
  XAIDriver
} from '@/src/data/mockData';
import { ScoreGauge } from '@/src/components/Ui';
import { ErroFonte, propsDoErro } from '@/src/components/ErroFonte';
import { SeloConfianca } from '@/src/components/SeloConfianca';
import { VerFonte } from '@/src/components/VerFonte';
import { fetchOferta, fetchScreener, fetchXAI, isAbortError } from '@/src/lib/api';
import { getDemoMode } from '@/src/lib/demoMode';
import { FONTES } from '@/src/lib/fontes';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell, CartesianGrid, LineChart, Line } from 'recharts';
import RaioXRV from './_RaioXRV';

// D14 — confiança agregada do waterfall = pior dos drivers (residual costuma puxar pra baixa).
// Reflete o conservadorismo do D12: nenhum número derivado é mais confiável que sua âncora mais fraca.
function menorConfianca(drivers: XAIDriver[]) {
  const ordem: Record<string, number> = { baixa: 0, media: 1, alta: 2 };
  const niveis = drivers.map((d) => d.confianca).filter((c): c is 'baixa' | 'media' | 'alta' => !!c);
  if (niveis.length === 0) return null;
  return niveis.reduce((min, c) => (ordem[c] < ordem[min] ? c : min), niveis[0]);
}

// D19 — Elevação a CVM real: quando a taxa de entrada é estimada (oferta veio da
// CVM R160 sem prospecto lido), a confiança do waterfall é degradada para "baixa"
// por construção — nenhuma decomposição é mais confiável que seu input.
function confiancaAgregada(drivers: XAIDriver[], taxaEstimada?: boolean) {
  if (taxaEstimada) return 'baixa' as const;
  return menorConfianca(drivers);
}

// D18 — mapeia o nome do driver (vindo do backend `xai_explainer.explain_oferta_rf`)
// para a fonte primária que o sustenta. Casos "sem URL pública" (heurística capada,
// residual de fechamento) caem na sentinela com nota explicativa.
function fonteDoDriver(fator: string) {
  const f = fator.toLowerCase();
  if (f.includes('curva') || f.includes('di vértice') || f.includes('di base')) {
    return { ...FONTES.BCB_CURVA_DI, descricao: 'Vértice equivalente da curva DI futura (CDI diário SGS 12).' };
  }
  if (f.includes('prêmio prazo') || f.includes('premio prazo')) {
    return {
      nome: 'Heurística de prêmio de prazo',
      url: 'heuristica_calibrada',
      descricao: 'Tabela curada/capada por prazo (D11). Sem URL pública.',
      nota: 'Heurística determinística com clamp; confiança média por construção.',
    };
  }
  if (f.includes('prêmio crédito') || f.includes('premio credito') || f.includes('spread institucional')) {
    return {
      ...FONTES.ANBIMA_SECUNDARIO,
      descricao: 'Tabela por rating calibrada contra ANBIMA secundário. Sentinela quando rating é "n/d".',
    };
  }
  if (f.includes('sentiment')) {
    return {
      ...FONTES.CVM_IPE,
      descricao: 'Score qualitativo Groq aplicado em janela 30d (RSS + CVM IPE). Único output numérico permitido ao LLM.',
    };
  }
  if (f.includes('residual')) {
    return {
      nome: 'Residual de fechamento',
      url: 'residual_emissor',
      descricao: 'Diferença entre TEA observada no prospecto e a soma dos drivers ancorados. Por construção, confiança baixa.',
    };
  }
  if (f.includes('prêmio risco macro') || f.includes('premio risco macro') || f.includes('liquidez')) {
    return { ...FONTES.BCB_SGS_SELIC, descricao: `Driver derivado do contexto macro (${fator}).` };
  }
  // Fallback: prospecto (TEA observada).
  return FONTES.PROSPECTO;
}

// D15 — Next 16 exige que useSearchParams esteja sob Suspense pra permitir
// prerender estático do shell da página. Router fino + variantes (RF/RV)
// como filhos.
export default function RaioXPage() {
  return (
    <Suspense fallback={<div style={{ maxWidth: '800px', margin: '0 auto', padding: '40px 0' }}>Carregando…</div>}>
      <RaioXRouter />
    </Suspense>
  );
}

function RaioXRouter() {
  const searchParams = useSearchParams();
  const idParam = searchParams.get('id');
  const tipo = (searchParams.get('tipo') || 'rf').toLowerCase();
  if (tipo === 'rv') return <RaioXRV idParam={idParam} />;
  return <RaioXRF idParam={idParam} />;
}

function RaioXRF({ idParam }: { idParam: string | null }) {
  const [oferta, setOferta] = useState<Oferta | null>(null);
  const [sintetica, setSintetica] = useState('');
  const [xaiDrivers, setXaiDrivers] = useState<XAIDriver[]>([]);
  const [coordenadores, setCoordenadores] = useState<CoordenadorSindicato | null>(null);
  const [historico, setHistorico] = useState<any[]>([]);
  const [erro, setErro] = useState<ReturnType<typeof propsDoErro> | null>(null);
  const [erroXai, setErroXai] = useState<ReturnType<typeof propsDoErro> | null>(null);
  const [xaiLoading, setXaiLoading] = useState(true);

  // Etapa 1 — buscar a oferta (rápido). Renderiza o cabeçalho assim que chegar
  // para o usuário não ficar olhando "Carregando motor XAI..." enquanto o LLM
  // arrasta. Etapa 2 (efeito abaixo) carrega o XAI em segundo plano.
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
        const oApi = await fetchOferta(alvoId, ctrl.signal);
        setOferta(oApi);
        setCoordenadores(oApi.coordenadores ?? null);
      } catch (err) {
        if (isAbortError(err)) return;
        setErro(propsDoErro(err));
        if (getDemoMode()) {
          const todasOfertas = gerar_ofertas_mercado();
          const quente = todasOfertas.find((o) => o.veredito === 'Quente') || todasOfertas[0];
          setOferta(quente);
          setCoordenadores(quente.coordenadores ?? null);
        }
      }
    })();
    return () => ctrl.abort();
  }, [idParam]);

  // Etapa 2 — buscar XAI separadamente (depende de Groq + BCB). fetchXAI tem
  // timeout de 20s; se estourar (rate-limit, BCB lento), a página mostra
  // ErroFonte e renderiza o resto. Em modo demo, cai pro mock determinístico.
  useEffect(() => {
    if (!oferta) return;
    const ctrl = new AbortController();
    setXaiLoading(true);
    (async () => {
      try {
        const xApi = await fetchXAI(oferta.id, ctrl.signal);
        setSintetica(xApi.sintetica_llm);
        setXaiDrivers(xApi.drivers);
        setHistorico(xApi.historico_12m);
        if (xApi.coordenadores) setCoordenadores(xApi.coordenadores);
        setErroXai(null);
      } catch (err) {
        if (isAbortError(err)) return;
        setErroXai(propsDoErro(err));
        if (getDemoMode()) {
          setSintetica(gerar_sintetica_llm(oferta.instituicao, oferta.produto, oferta.taxa, oferta.veredito));
          setXaiDrivers(gerar_xai_drivers(oferta.taxa));
          setHistorico(gerar_historico_oferta(oferta.taxa, 12));
        }
      } finally {
        setXaiLoading(false);
      }
    })();
    return () => ctrl.abort();
  }, [oferta]);

  if (!oferta) {
    return (
      <div style={{ maxWidth: '800px', margin: '0 auto', padding: '40px 0' }}>
        {erro ? <ErroFonte {...erro} /> : <div style={{ padding: '40px' }}>Carregando dados da oferta…</div>}
      </div>
    );
  }

  const hasXai = xaiDrivers.length > 0;

  // Formatação para gráfico Waterfall simples via BarChart manipulado
  const baseValue = 11.20; // do mockData
  let currentVal = baseValue;
  const waterfallData = xaiDrivers.map((driver) => {
    if (driver.tipo === 'base') {
      return { name: driver.fator, base: 0, val: driver.impacto, total: driver.impacto, color: '#0566d9', confianca: driver.confianca, explicacao: driver.explicacao };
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
        isPositive,
        confianca: driver.confianca,
        explicacao: driver.explicacao,
      };
    }
  }).concat([{ name: 'Taxa Final', base: 0, val: currentVal, total: currentVal, color: '#d3e4fe', confianca: undefined, explicacao: undefined }]);

  const CustomTooltip = ({ active, payload, label }: any) => {
    if (active && payload && payload.length) {
      const { val, color, isPositive, base, confianca, explicacao } = payload[0].payload;
      return (
        <div style={{ background: '#1b2b3f', padding: '12px', border: '1px solid rgba(255,255,255,0.1)', borderRadius: '8px', color: '#d3e4fe', maxWidth: 320 }}>
          <p style={{ fontWeight: 600, marginBottom: '8px', display: 'flex', alignItems: 'center', gap: 6 }}>
            {label} {confianca && <SeloConfianca nivel={confianca} />}
          </p>
          {base === 0 ? (
            <p>Valor Final: <strong style={{ color }}>{val.toFixed(2)}%</strong></p>
          ) : (
            <p>Impacto: <strong style={{ color }}>{isPositive ? '+' : '-'}{val.toFixed(2)}%</strong></p>
          )}
          {explicacao && <p style={{ marginTop: 6, fontSize: 12, color: 'var(--text-muted)' }}>{explicacao}</p>}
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
          <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px', fontWeight: 600, display: 'flex', alignItems: 'center', gap: '6px', justifyContent: 'flex-end' }}>
            {oferta.taxa_estimada ? 'TAXA FINAL ESTIMADA' : 'TAXA DO PROSPECTO'}
            {/* D14 — confiança da decomposição = mínima entre os drivers (residual costuma ser 'baixa') */}
            <SeloConfianca nivel={confiancaAgregada(xaiDrivers, oferta.taxa_estimada)} />
            {/* D22h — VerFonte distinta por origem: trecho citado do PDF quando real, ficha CVM quando estimada. */}
            {oferta.taxa_estimada || !oferta.taxa_trecho ? (
              <VerFonte {...FONTES.CVM_R160} descricao={`Cadastro da oferta ${oferta.id} no Sistema de Ofertas (R160). TEA do prospecto preliminar.`} />
            ) : (
              <VerFonte
                nome="Prospecto da oferta (CVM R160)"
                url={oferta.prospecto_url ?? 'cvm_r160_prospecto'}
                descricao={
                  `"${oferta.taxa_trecho}"` +
                  (oferta.taxa_pagina ? ` — página ${oferta.taxa_pagina} do prospecto.` : ' — citação extraída do prospecto definitivo.')
                }
                nota="Extração estruturada via LLM com validação §4.4 (D22g). Trecho citado é cópia literal do PDF."
              />
            )}
          </div>
          <div style={{ fontSize: '32px', fontWeight: 700, color: 'var(--primary-light)', fontFamily: "'Space Grotesk'" }}>{oferta.taxa}{oferta.unidade}</div>
        </div>
      </div>

      {/* D19 — banner de transparência quando a taxa de entrada é estimada (oferta da CVM R160 sem prospecto lido) */}
      {oferta.taxa_estimada && (
        <div style={{
          background: 'rgba(245, 158, 11, 0.08)',
          border: '1px solid rgba(245, 158, 11, 0.25)',
          borderRadius: '10px',
          padding: '12px 16px',
          marginBottom: '24px',
          display: 'flex',
          alignItems: 'flex-start',
          gap: '10px',
          fontSize: '13px',
          color: 'var(--text-secondary)',
          lineHeight: 1.5,
        }}>
          <Info size={14} style={{ flexShrink: 0, marginTop: 2, color: 'var(--warning)' }} />
          <div>
            <strong>Decomposição sobre taxa estimada.</strong> Esta oferta vem da{' '}
            <strong>CVM Resolução 160</strong> (estrutura real — emissor, tipo, coordenador, datas, volume),
            mas o prospecto não foi lido. A taxa de chegada do waterfall foi inferida pelo tipo do papel,
            curva DI ao vivo (BCB) e tabela de prêmio crédito calibrada. A confiança final foi degradada
            para <strong>baixa</strong> por construção — nenhuma decomposição é mais confiável que seu input.
            O número definitivo só sai no prospecto.
          </div>
        </div>
      )}

      {/* D14 — Coordenador líder + sindicato */}
      {coordenadores && (
        <div style={{
          background: 'var(--surface)', padding: '20px 24px', borderRadius: '12px',
          border: '1px solid var(--border)', marginBottom: '32px',
        }}>
          <div className="flex items-center" style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-muted)', marginBottom: '12px', letterSpacing: '0.05em' }}>
            <Users size={16} style={{ marginRight: '8px', color: 'var(--primary-light)' }} />
            COORDENADOR LÍDER + SINDICATO
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '24px', alignItems: 'center' }}>
            <div>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '2px' }}>LÍDER</div>
              <div style={{ fontSize: '18px', fontWeight: 600, color: 'var(--primary-light)' }}>
                {coordenadores.lider}
              </div>
              {coordenadores.cnpj_lider && (
                <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: '2px' }}>CNPJ {coordenadores.cnpj_lider}</div>
              )}
            </div>
            {coordenadores.demais.length > 0 && (
              <div style={{ flex: 1, minWidth: 240 }}>
                <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                  DEMAIS DO SINDICATO ({coordenadores.demais.length})
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                  {coordenadores.demais.map((nome) => (
                    <span key={nome} style={{
                      fontSize: '13px', padding: '4px 10px', borderRadius: '9999px',
                      background: 'rgba(255,255,255,0.05)', border: '1px solid var(--border)',
                    }}>{nome}</span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* D22b — Estrutura da oferta vinda do R160 (lastro, garantias, devedores, rating, etc.) */}
      <EstruturaR160 oferta={oferta} />

      <div style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr', gap: '32px' }}>
        {/* Esquerda: Explicação */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '32px' }}>
          
          {/* Sintese LLM */}
          <div style={{ background: 'linear-gradient(to right, #102034, #1b2b3f)', padding: '24px', borderRadius: '12px', borderLeft: '4px solid var(--primary)' }}>
            <div className="flex items-center" style={{ fontSize: '12px', fontWeight: 600, color: 'var(--primary-light)', marginBottom: '16px', letterSpacing: '0.05em' }}>
              <Info size={16} style={{ marginRight: '8px' }} /> SÍNTESE DO AGENTE LLM
            </div>
            <div style={{ fontSize: '16px', lineHeight: 1.7, color: '#d3e4fe' }}>
              {xaiLoading
                ? <span style={{ color: 'var(--text-muted)', fontStyle: 'italic' }}>Síntese sendo gerada pelo Groq…</span>
                : sintetica || <span style={{ color: 'var(--text-muted)', fontStyle: 'italic' }}>Síntese indisponível.</span>}
            </div>
          </div>

          {erroXai && <ErroFonte {...erroXai} />}

          {/* Gráfico Cascata / Waterfall */}
          <div style={{ background: 'var(--surface)', padding: '24px', borderRadius: '12px', border: '1px solid var(--border)' }}>
            <h3 style={{ marginBottom: '8px' }}>Decomposição XAI (Waterfall)</h3>
            <p style={{ color: 'var(--text-muted)', fontSize: '14px', marginBottom: '24px' }}>Entenda exatamente o que compõe a taxa desta oferta, fator por fator.</p>

            {!hasXai ? (
              <div style={{ height: '350px', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)', fontStyle: 'italic' }}>
                {xaiLoading ? 'Carregando decomposição…' : 'Decomposição indisponível (Groq/BCB fora do ar).'}
              </div>
            ) : (
            <>
            <div style={{ height: '350px', width: '100%' }}>
              <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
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

            {/* D14 — lista de drivers com selo de confiança ao lado de cada número */}
            <div style={{ marginTop: '16px', borderTop: '1px solid var(--border)', paddingTop: '16px' }}>
              <div style={{ fontSize: '11px', fontWeight: 600, letterSpacing: '0.05em', color: 'var(--text-muted)', marginBottom: '10px' }}>
                DRIVERS — CONFIANÇA POR FATOR
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr auto auto auto', gap: '6px 14px', alignItems: 'center', fontSize: '13px' }}>
                {xaiDrivers.map((d) => {
                  const sinal = d.tipo === 'subtracao' ? '−' : d.tipo === 'adicao' ? '+' : '';
                  const cor = d.tipo === 'base' ? 'var(--primary-light)' : d.tipo === 'subtracao' ? '#ffb4ab' : '#4edea3';
                  const fonte = fonteDoDriver(d.fator);
                  return (
                    <React.Fragment key={d.fator}>
                      <span style={{ color: 'var(--text-muted)' }}>{d.fator}</span>
                      <span style={{ color: cor, fontFamily: "'Space Grotesk'", fontWeight: 600, whiteSpace: 'nowrap' }}>
                        {sinal}{d.impacto.toFixed(2)}pp
                      </span>
                      <SeloConfianca nivel={d.confianca} />
                      {/* D18 — fonte por driver: BCB, ANBIMA, heurística, residual etc. */}
                      <VerFonte {...fonte} confianca={d.confianca ?? null} />
                    </React.Fragment>
                  );
                })}
              </div>
            </div>
            </>
            )}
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
              <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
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

// D22b — Estrutura da oferta (lastro/garantias/devedores/rating/destinação)
// extraída do CSV R160 da CVM. Componente esconde sozinho quando todos os
// campos vêm vazios; UI é puramente leitura, sem score derivado (fonte
// declara confiança "alta" porque vem direto do filing).
function EstruturaR160({ oferta }: { oferta: Oferta }) {
  const linhas: { label: string; valor: string | null | undefined }[] = [
    { label: 'Tipo de lastro', valor: oferta.tipo_lastro },
    { label: 'Lastro (descrição)', valor: oferta.lastro_descricao },
    { label: 'Garantias', valor: oferta.garantias },
    { label: 'Devedores / coobrigados', valor: oferta.devedores },
    { label: 'Destinação dos recursos', valor: oferta.destinacao_recursos },
    { label: 'Agência de rating', valor: oferta.rating_agencia },
    { label: 'Agente fiduciário', valor: oferta.agente_fiduciario },
    { label: 'Custodiante', valor: oferta.custodiante },
    { label: 'Escriturador', valor: oferta.escriturador },
  ];
  const preenchidas = linhas.filter((l) => !!l.valor);
  if (preenchidas.length === 0) return null;

  return (
    <div style={{
      background: 'var(--surface)', padding: '20px 24px', borderRadius: '12px',
      border: '1px solid var(--border)', marginBottom: '32px',
    }}>
      <div className="flex items-center justify-between" style={{ marginBottom: '14px' }}>
        <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-muted)', letterSpacing: '0.05em' }}>
          ESTRUTURA DA OFERTA — CVM R160
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <SeloConfianca nivel="alta" />
          <VerFonte
            {...FONTES.CVM_R160}
            descricao={`Campos estruturais do filing da oferta ${oferta.id} (R160 Anexo C).`}
            confianca="alta"
          />
        </div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '8px 16px', fontSize: '13px' }}>
        {preenchidas.map((l) => (
          <React.Fragment key={l.label}>
            <span style={{ color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>{l.label}</span>
            <span style={{ color: 'var(--text)', lineHeight: 1.5 }}>{l.valor}</span>
          </React.Fragment>
        ))}
        {oferta.site_emissor && (
          <React.Fragment key="site_emissor">
            <span style={{ color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>Site do emissor</span>
            <a
              href={oferta.site_emissor.startsWith('http') ? oferta.site_emissor : `https://${oferta.site_emissor}`}
              target="_blank"
              rel="noopener noreferrer"
              style={{ color: 'var(--primary-light)', wordBreak: 'break-all' }}
            >
              {oferta.site_emissor}
            </a>
          </React.Fragment>
        )}
      </div>
    </div>
  );
}
