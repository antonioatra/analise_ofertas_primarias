'use client';

// D15 — Raio-X variante RV (IPO/Follow-on/BDR).
//
// Diferenças vs RF (file vizinho `page.tsx`):
// - Header mostra tipo de oferta + faixa de preço (em vez de TEA).
// - Waterfall expressa "pontos de atratividade" (0-100) em vez de pp de TEA.
//   Mantém o mesmo shape de `XAIDriver`, só muda a unidade exibida.
// - Sem card de "histórico do produto" (RV não tem taxa rolando).
// - Cards-âncora trocam de lastro/secundário para status + volume + setor.
//
// Política sem-mock-silencioso (v4): `fetchOfertaRV` propaga erro; em modo
// demo, cai pro `gerar_ofertas_rv()` local.

import React, { useEffect, useState } from 'react';
import { ArrowLeft, FileSearch, Info, TrendingUp, Users, Building2 } from 'lucide-react';
import { gerar_ofertas_rv, OfertaRV, XAIDriver, CoordenadorSindicato } from '@/src/data/mockData';
import { ErroFonte, propsDoErro } from '@/src/components/ErroFonte';
import { SeloConfianca } from '@/src/components/SeloConfianca';
import { VerFonte } from '@/src/components/VerFonte';
import { fetchOfertaRV, fetchXairv, isAbortError } from '@/src/lib/api';
import { getDemoMode } from '@/src/lib/demoMode';
import { FONTES } from '@/src/lib/fontes';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell, CartesianGrid } from 'recharts';

// Menor confiança entre drivers ⇒ confiança agregada (mesmo critério do RF).
function menorConfianca(drivers: XAIDriver[]) {
  const ordem: Record<string, number> = { baixa: 0, media: 1, alta: 2 };
  const niveis = drivers.map((d) => d.confianca).filter((c): c is 'baixa' | 'media' | 'alta' => !!c);
  if (niveis.length === 0) return null;
  return niveis.reduce((min, c) => (ordem[c] < ordem[min] ? c : min), niveis[0]);
}

// D18 — driver RV → fonte primária. Mantém a mesma convenção do RF.
function fonteDoDriverRV(fator: string) {
  const f = fator.toLowerCase();
  if (f.includes('múltiplo') || f.includes('multiplo') || f.includes('setor')) {
    return { ...FONTES.BRAPI_QUOTE, descricao: `Driver setorial derivado de cotações listadas (${fator}).` };
  }
  if (f.includes('faixa') || f.includes('preço') || f.includes('preco') || f.includes('âncora') || f.includes('ancora')) {
    return { ...FONTES.CVM_R160, descricao: `Faixa de preço / âncora qualitativa do prospecto (${fator}).` };
  }
  if (f.includes('coordenador')) {
    return { ...FONTES.CVM_R160, descricao: 'Qualidade do coordenador líder via volume YTD agregado por CNPJ no R160.' };
  }
  if (f.includes('sentiment')) {
    return { ...FONTES.CVM_IPE, descricao: 'Score qualitativo Groq aplicado em janela 30d (RSS + CVM IPE).' };
  }
  if (f.includes('tamanho') || f.includes('volume')) {
    return { ...FONTES.CVM_R160, descricao: 'Tamanho normalizado por percentil contra a distribuição do tipo de oferta.' };
  }
  if (f.includes('lockup') || f.includes('lock-up')) {
    return { ...FONTES.PROSPECTO, descricao: 'Lock-up de controladores definido no contrato de distribuição.' };
  }
  return FONTES.PROSPECTO;
}

function fmtBRL(n: number | null): string {
  if (n == null) return '—';
  return n.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL', minimumFractionDigits: 2 });
}

function fmtVolume(n: number | null): string {
  if (n == null) return '—';
  if (n >= 1e9) return `R$ ${(n / 1e9).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} bi`;
  if (n >= 1e6) return `R$ ${(n / 1e6).toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} mi`;
  return fmtBRL(n);
}

// D22-polish.15 — mesma escala/unidade da tabela /renda-variavel (pt-BR comma,
// 1 decimal). Usado no contexto "X mi de ações" do AncoraCard.
function fmtAcoes(n: number | null): string {
  if (n == null) return '—';
  const fmt = (v: number, casas = 1) =>
    v.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas });
  if (n >= 1e9) return `${fmt(n / 1e9, 2)} bi`;
  if (n >= 1e6) return `${fmt(n / 1e6)} mi`;
  if (n >= 1e3) return `${fmt(n / 1e3)} mil`;
  return n.toLocaleString('pt-BR');
}

function PropostoField({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <div style={{ fontSize: 11, color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.04em', marginBottom: 4 }}>
        {label}
      </div>
      <div style={{ fontSize: 18, color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>
        {value}
      </div>
      {hint && (
        <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>{hint}</div>
      )}
    </div>
  );
}

export default function RaioXRV({ idParam }: { idParam: string | null }) {
  const [oferta, setOferta] = useState<OfertaRV | null>(null);
  const [sintetica, setSintetica] = useState('');
  const [xaiDrivers, setXaiDrivers] = useState<XAIDriver[]>([]);
  const [coordenadores, setCoordenadores] = useState<CoordenadorSindicato | null>(null);
  const [erro, setErro] = useState<ReturnType<typeof propsDoErro> | null>(null);
  const [erroXai, setErroXai] = useState<ReturnType<typeof propsDoErro> | null>(null);
  const [xaiLoading, setXaiLoading] = useState(true);

  // Etapa 1 — buscar a oferta (rápido); cabeçalho renderiza assim que chega.
  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      try {
        if (!idParam) {
          setErro({ mensagem: 'ID de oferta RV não informado. Acesse via /renda-variavel.' });
          return;
        }
        const oApi = await fetchOfertaRV(idParam, ctrl.signal);
        setOferta(oApi);
      } catch (err) {
        if (isAbortError(err)) return;
        setErro(propsDoErro(err));
        if (getDemoMode()) {
          const todas = gerar_ofertas_rv();
          const alvo = (idParam && todas.find((o) => o.id === idParam)) || todas[0];
          setOferta(alvo);
        }
      }
    })();
    return () => ctrl.abort();
  }, [idParam]);

  // Etapa 2 — XAI desacoplado (depende de Groq + CVM).
  useEffect(() => {
    if (!oferta) return;
    const ctrl = new AbortController();
    setXaiLoading(true);
    (async () => {
      try {
        const xApi = await fetchXairv(oferta.id, ctrl.signal);
        setSintetica(xApi.sintetica_llm);
        setXaiDrivers(xApi.drivers);
        if (xApi.coordenadores) setCoordenadores(xApi.coordenadores);
        setErroXai(null);
      } catch (err) {
        if (isAbortError(err)) return;
        setErroXai(propsDoErro(err));
        // Em demo, exibimos o que dá sem inventar dados.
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
  const faixa =
    oferta.preco_minimo != null && oferta.preco_maximo != null
      ? `${fmtBRL(oferta.preco_minimo)} – ${fmtBRL(oferta.preco_maximo)}`
      : oferta.preco_definido != null
      ? `Bookbuilding: ${fmtBRL(oferta.preco_definido)}`
      : '—';

  // Soma os drivers (com sinais) para descobrir o ponto-âncora — mostrado
  // no header como "atratividade estimada" pra dar referência ao usuário.
  const atratividade = xaiDrivers.reduce(
    (acc, d) => acc + (d.tipo === 'subtracao' ? -d.impacto : d.impacto),
    0,
  );

  // Waterfall: base = primeiro driver (50 pts), depois cada delta acumula.
  const baseValue = xaiDrivers[0]?.impacto ?? 50;
  let currentVal = baseValue;
  const waterfallData = xaiDrivers.map((driver, idx) => {
    if (idx === 0 && driver.tipo === 'base') {
      return {
        name: driver.fator,
        base: 0,
        val: driver.impacto,
        total: driver.impacto,
        color: '#003874',
        confianca: driver.confianca,
        explicacao: driver.explicacao,
      };
    }
    const prevVal = currentVal;
    const isAdicao = driver.tipo === 'adicao';
    currentVal += isAdicao ? driver.impacto : -driver.impacto;
    return {
      name: driver.fator,
      base: isAdicao ? prevVal : currentVal,
      val: driver.impacto,
      total: currentVal,
      color: isAdicao ? '#1a7f4f' : '#b42318',
      isPositive: isAdicao,
      confianca: driver.confianca,
      explicacao: driver.explicacao,
    };
  }).concat([{
    name: 'Atratividade Final',
    base: 0,
    val: currentVal,
    total: currentVal,
    color: '#1f5fbf',
    confianca: undefined as any,
    explicacao: undefined as any,
  }]);

  const CustomTooltip = ({ active, payload, label }: any) => {
    if (active && payload && payload.length) {
      const { val, color, isPositive, base, confianca, explicacao } = payload[0].payload;
      return (
        <div style={{ background: 'var(--surface)', padding: '12px', border: '1px solid var(--border-strong)', borderRadius: '6px', color: 'var(--text-primary)', maxWidth: 320, boxShadow: '0 8px 24px -8px rgba(11,28,48,0.18)' }}>
          <p style={{ fontWeight: 600, marginBottom: '8px', display: 'flex', alignItems: 'center', gap: 6 }}>
            {label} {confianca && <SeloConfianca nivel={confianca} />}
          </p>
          {base === 0 ? (
            <p>Pontos: <strong style={{ color }}>{val.toFixed(1)} pts</strong></p>
          ) : (
            <p>Impacto: <strong style={{ color }}>{isPositive ? '+' : '-'}{val.toFixed(1)} pts</strong></p>
          )}
          {explicacao && <p style={{ marginTop: 6, fontSize: 12, color: 'var(--text-muted)' }}>{explicacao}</p>}
        </div>
      );
    }
    return null;
  };

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
      <a href="/renda-variavel" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', color: 'var(--text-muted)', marginBottom: '24px', fontSize: '14px', textDecoration: 'none' }}>
        <ArrowLeft size={16} /> Voltar para Renda Variável
      </a>

      <h1 className="flex items-center" style={{ marginBottom: '8px' }}>
        <FileSearch style={{ marginRight: '12px', color: 'var(--primary)' }} />
        Raio-X da Oferta — Renda Variável
      </h1>
      <p style={{ marginBottom: '32px' }}>
        Decomposição auditável da atratividade (0–100 pts) de uma oferta primária RV.
      </p>

      {erro && <ErroFonte {...erro} />}

      {/* Header: tipo + faixa (em vez de TAXA FINAL do RF) */}
      <div style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        background: 'var(--surface)', padding: '24px', borderRadius: '12px',
        border: '1px solid var(--border)', marginBottom: '32px',
      }}>
        <div style={{ display: 'flex', gap: '40px', flexWrap: 'wrap' }}>
          <div>
            <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px', fontWeight: 600 }}>EMISSOR</div>
            <div style={{ fontSize: '20px', fontWeight: 500 }}>
              {oferta.emissor}
              {oferta.ticker && (
                <span style={{ fontSize: '13px', color: 'var(--text-muted)', marginLeft: 8, background: 'var(--surface-3)', padding: '2px 6px', borderRadius: '4px' }}>
                  {oferta.ticker}
                </span>
              )}
            </div>
          </div>
          <div>
            <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px', fontWeight: 600 }}>TIPO DE OFERTA</div>
            <div style={{ fontSize: '20px', fontWeight: 500 }}>{oferta.tipo_oferta}</div>
          </div>
          <div>
            <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px', fontWeight: 600 }}>FAIXA DE PREÇO</div>
            <div style={{ fontSize: '20px', fontWeight: 500, fontFamily: 'var(--font-mono)' }}>{faixa}</div>
          </div>
        </div>

        <div style={{ textAlign: 'right' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px', fontWeight: 600, display: 'flex', alignItems: 'center', gap: '6px', justifyContent: 'flex-end' }}>
            ATRATIVIDADE ESTIMADA
            <SeloConfianca nivel={menorConfianca(xaiDrivers)} />
            {/* D18 — faixa/atratividade ancorada no prospecto (R160 + dossiê) */}
            <VerFonte {...FONTES.CVM_R160} descricao={`Oferta RV ${oferta.id} no Sistema de Ofertas (R160). Faixa e atributos do prospecto preliminar.`} />
          </div>
          <div style={{ fontSize: '34px', fontWeight: 500, color: 'var(--primary)', fontFamily: 'var(--font-serif)', letterSpacing: '-0.02em' }}>
            {hasXai ? `${atratividade.toFixed(0)} pts` : '—'}
          </div>
        </div>
      </div>

      {/* Cards-âncora (substituem lastro/secundário do RF) */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '16px', marginBottom: '32px' }}>
        <AncoraCard
          icone={<TrendingUp size={16} />}
          label="VOLUME OFERTADO"
          valor={fmtVolume(oferta.valor_total_ofertado)}
          contexto={oferta.numero_acoes_ofertadas
            ? `${fmtAcoes(oferta.numero_acoes_ofertadas)} de ações`
            : null}
        />
        <AncoraCard
          icone={<Building2 size={16} />}
          label="SETOR"
          valor={oferta.setor || '—'}
          contexto={oferta.cotacao_atual != null ? `Cotação D-1: ${fmtBRL(oferta.cotacao_atual)}` : null}
        />
        <AncoraCard
          icone={<Info size={16} />}
          label="STATUS"
          valor={oferta.status}
          contexto={oferta.data_fim ? `Encerramento previsto ${new Date(oferta.data_fim).toLocaleDateString('pt-BR')}` : null}
        />
      </div>

      {/* Coordenador líder + sindicato (mesmo componente do RF) */}
      {coordenadores && (
        <div style={{
          background: 'var(--surface)', padding: '20px 24px', borderRadius: '12px',
          border: '1px solid var(--border)', marginBottom: '32px',
        }}>
          <div className="flex items-center" style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-muted)', marginBottom: '12px', letterSpacing: '0.05em' }}>
            <Users size={16} style={{ marginRight: '8px', color: 'var(--primary)' }} />
            COORDENADOR LÍDER + SINDICATO
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '24px', alignItems: 'center' }}>
            <div>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '2px' }}>LÍDER</div>
              <div style={{ fontSize: '18px', fontWeight: 600, color: 'var(--primary)' }}>{coordenadores.lider}</div>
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
                      background: 'var(--surface-3)', border: '1px solid var(--border)',
                    }}>{nome}</span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* 6.1 — Dados do Prospecto (faixa, lock-up, diluição, lote, destinação).
          Mostrado quando o pipeline D22g RV já gravou extração 'OK' para esta
          oferta. Citação (trecho/página) vem do PDF; link abre o prospecto. */}
      {(oferta.lockup_meses != null
        || oferta.qtd_acoes_existentes != null
        || oferta.free_float_pos_pct != null
        || oferta.lote_suplementar_pct != null
        || oferta.lote_adicional_pct != null
        || oferta.destinacao_recursos
        || oferta.termos_trecho) && (
        <div style={{
          background: 'var(--surface)', padding: '20px 24px', borderRadius: '12px',
          border: '1px solid var(--border)', marginBottom: '32px',
        }}>
          <div className="flex items-center" style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-muted)', marginBottom: '14px', letterSpacing: '0.05em' }}>
            <FileSearch size={16} style={{ marginRight: '8px', color: 'var(--success)' }} />
            DADOS DO PROSPECTO
            <span style={{
              marginLeft: 10, padding: '2px 8px', borderRadius: 9999,
              background: 'var(--success-soft)', color: 'var(--success)',
              border: '1px solid rgba(26, 127, 79, 0.20)',
              fontSize: 10, fontWeight: 600, letterSpacing: '0.04em',
            }}>
              ✔ extraído via LLM (Groq 70B + instructor)
            </span>
            {oferta.termos_pagina != null && (
              <span style={{ marginLeft: 6, fontSize: 10, color: 'var(--text-muted)', fontWeight: 400 }}>
                · pg {oferta.termos_pagina}
              </span>
            )}
            {oferta.prospecto_url && (
              <a
                href={oferta.prospecto_url} target="_blank" rel="noopener noreferrer"
                style={{ marginLeft: 'auto', fontSize: 11, color: 'var(--primary)', textDecoration: 'none', fontWeight: 600 }}
              >
                Abrir PDF →
              </a>
            )}
          </div>

          <div style={{
            display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))',
            gap: '12px', marginBottom: oferta.destinacao_recursos || oferta.termos_trecho ? '16px' : 0,
          }}>
            {oferta.lockup_meses != null && (
              <PropostoField label="Lock-up controlador" value={`${oferta.lockup_meses} meses`} />
            )}
            {oferta.free_float_pos_pct != null && (
              <PropostoField label="Free float pós-oferta" value={`${oferta.free_float_pos_pct.toFixed(1)}%`} />
            )}
            {oferta.qtd_acoes_existentes != null && oferta.numero_acoes_ofertadas != null && (
              <PropostoField
                label="Diluição"
                value={`${((oferta.numero_acoes_ofertadas / (oferta.qtd_acoes_existentes + oferta.numero_acoes_ofertadas)) * 100).toFixed(1)}%`}
                hint={`${fmtAcoes(oferta.numero_acoes_ofertadas)} / ${fmtAcoes(oferta.qtd_acoes_existentes + oferta.numero_acoes_ofertadas)}`}
              />
            )}
            {oferta.lote_suplementar_pct != null && (
              <PropostoField label="Lote suplementar" value={`até ${oferta.lote_suplementar_pct.toFixed(0)}%`} hint="greenshoe" />
            )}
            {oferta.lote_adicional_pct != null && (
              <PropostoField label="Lote adicional" value={`até ${oferta.lote_adicional_pct.toFixed(0)}%`} hint="hot issue" />
            )}
          </div>

          {oferta.destinacao_recursos && (
            <div style={{ marginTop: '8px' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '4px', fontWeight: 600, letterSpacing: '0.04em' }}>
                DESTINAÇÃO DOS RECURSOS
              </div>
              <div style={{ fontSize: '14px', lineHeight: 1.6, color: 'var(--text-secondary)' }}>
                {oferta.destinacao_recursos}
              </div>
            </div>
          )}

          {oferta.termos_trecho && (
            <div style={{
              marginTop: '14px', padding: '10px 14px', borderRadius: '6px',
              background: 'var(--surface-2)', borderLeft: '3px solid var(--success)',
              fontFamily: 'var(--font-serif)',
              fontSize: '13.5px', fontStyle: 'italic', color: 'var(--text-primary)',
              lineHeight: 1.55,
            }}>
              “{oferta.termos_trecho}”
              {oferta.termos_pagina != null && (
                <span style={{ marginLeft: 6, fontStyle: 'normal', color: 'var(--text-muted)' }}>
                  — pg {oferta.termos_pagina}
                </span>
              )}
            </div>
          )}
        </div>
      )}

      {/* Síntese LLM — editorial navy block, único momento invertido da página */}
      <div style={{
        background: 'linear-gradient(135deg, var(--primary-dark) 0%, var(--primary) 100%)', padding: '28px',
        borderRadius: 'var(--radius-lg)', marginBottom: '32px',
        boxShadow: '0 12px 32px -16px rgba(0, 43, 92, 0.45)',
      }}>
        <div className="flex items-center" style={{ fontFamily: 'var(--font-mono)', fontSize: '10.5px', fontWeight: 600, color: 'rgba(255,255,255,0.7)', marginBottom: '18px', letterSpacing: '0.12em', textTransform: 'uppercase' }}>
          <Info size={14} style={{ marginRight: '8px' }} /> Síntese do Agente LLM
        </div>
        <div style={{ fontFamily: 'var(--font-serif)', fontSize: '18px', lineHeight: 1.55, color: '#ffffff', fontWeight: 400, letterSpacing: '-0.005em' }}>
          {xaiLoading
            ? <span style={{ color: 'rgba(255,255,255,0.55)', fontStyle: 'italic' }}>Síntese sendo gerada pelo Groq…</span>
            : sintetica || <span style={{ color: 'rgba(255,255,255,0.55)', fontStyle: 'italic' }}>Síntese indisponível.</span>}
        </div>
      </div>

      {erroXai && <ErroFonte {...erroXai} />}

      {/* Waterfall (pontos de atratividade) */}
      <div style={{ background: 'var(--surface)', padding: '24px', borderRadius: '12px', border: '1px solid var(--border)' }}>
        <h3 style={{ marginBottom: '8px' }}>Decomposição XAI — Atratividade (Waterfall)</h3>
        <p style={{ color: 'var(--text-muted)', fontSize: '14px', marginBottom: '24px' }}>
          Cada driver desloca a atratividade ±X pontos a partir da mediana 50. Soma fecha
          numa âncora qualitativa (IPO=55 / Follow-on=60) enquanto o agregador R160 24m
          não é plugado.
        </p>

        {!hasXai ? (
          <div style={{ height: '350px', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)', fontStyle: 'italic' }}>
            {xaiLoading ? 'Carregando decomposição…' : 'Decomposição indisponível (Groq/CVM fora do ar).'}
          </div>
        ) : (
          <>
            <div style={{ height: '380px', width: '100%' }}>
              <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
                <BarChart data={waterfallData} margin={{ top: 20, right: 30, left: 10, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#eef1f5" />
                  <XAxis dataKey="name" tick={{ fill: '#677589', fontSize: 11 }} axisLine={false} tickLine={false} interval={0} angle={-12} textAnchor="end" height={70} />
                  <YAxis domain={[0, 100]} tick={{ fill: '#677589', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <Tooltip content={<CustomTooltip />} cursor={{ fill: 'rgba(0, 56, 116, 0.04)' }} />
                  <Bar dataKey="base" stackId="a" fill="transparent" isAnimationActive={false} />
                  <Bar dataKey="val" stackId="a" isAnimationActive={false}>
                    {waterfallData.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={entry.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div style={{ marginTop: '16px', borderTop: '1px solid var(--border)', paddingTop: '16px' }}>
              <div style={{ fontSize: '11px', fontWeight: 600, letterSpacing: '0.05em', color: 'var(--text-muted)', marginBottom: '10px' }}>
                DRIVERS — CONFIANÇA POR FATOR
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr auto auto auto', gap: '6px 14px', alignItems: 'center', fontSize: '13px' }}>
                {xaiDrivers.map((d) => {
                  const sinal = d.tipo === 'subtracao' ? '−' : d.tipo === 'adicao' ? '+' : '';
                  const cor = d.tipo === 'base' ? 'var(--primary)' : d.tipo === 'subtracao' ? 'var(--danger)' : 'var(--success)';
                  const fonte = fonteDoDriverRV(d.fator);
                  return (
                    <React.Fragment key={d.fator}>
                      <span style={{ color: 'var(--text-secondary)' }}>{d.fator}</span>
                      <span style={{ color: cor, fontFamily: 'var(--font-mono)', fontWeight: 600, whiteSpace: 'nowrap' }}>
                        {sinal}{d.impacto.toFixed(1)} pts
                      </span>
                      <SeloConfianca nivel={d.confianca} />
                      {/* D18 — fonte por driver RV (R160, BRAPI, prospecto, etc.) */}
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
  );
}

function AncoraCard({ icone, label, valor, contexto }: {
  icone: React.ReactNode;
  label: string;
  valor: string;
  contexto: string | null;
}) {
  return (
    <div style={{ background: 'var(--surface)', padding: '20px', borderRadius: '12px', border: '1px solid var(--border)' }}>
      <div className="flex items-center" style={{ fontSize: '11px', fontWeight: 600, color: 'var(--text-muted)', letterSpacing: '0.05em', marginBottom: '8px' }}>
        <span style={{ marginRight: '8px', color: 'var(--primary)' }}>{icone}</span>
        {label}
      </div>
      <div style={{ fontSize: '20px', fontFamily: 'var(--font-mono)', fontWeight: 500 }}>{valor}</div>
      {contexto && (
        <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '4px' }}>{contexto}</div>
      )}
    </div>
  );
}
