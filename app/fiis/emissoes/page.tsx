'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Building2, ArrowUpRight, GitCompare, Info } from 'lucide-react';
import type { EmissaoFII } from '@/src/data/mockData';
import { fetchEmissoesFII, isAbortError } from '@/src/lib/api';
import { ErroFonte, propsDoErro } from '@/src/components/ErroFonte';
import { SkeletonTabela, EmptyTabela } from '@/src/components/EstadoTabela';

function fmtMilhoes(n: number | null): string {
  if (n == null) return '—';
  if (n >= 1_000_000_000) return `R$ ${(n / 1_000_000_000).toFixed(2)} bi`;
  if (n >= 1_000_000) return `R$ ${(n / 1_000_000).toFixed(1)} mi`;
  return `R$ ${n.toLocaleString('pt-BR', { maximumFractionDigits: 0 })}`;
}

function fmtPreco(n: number | null): string {
  if (n == null) return '—';
  return `R$ ${n.toFixed(2)}`;
}

function fmtTaxa(n: number | null): string {
  if (n == null) return '—';
  return `${n.toFixed(2)}%a.a.`;
}

export default function EmissoesFIIPage() {
  const router = useRouter();
  const [emissoes, setEmissoes] = useState<EmissaoFII[]>([]);
  const [fonte, setFonte] = useState<'cvm_real' | 'mock_demo'>('cvm_real');
  const [erro, setErro] = useState<ReturnType<typeof propsDoErro> | null>(null);
  const [busca, setBusca] = useState('');
  const [apenasListados, setApenasListados] = useState(false);
  const [loading, setLoading] = useState(true);
  const [selecionadas, setSelecionadas] = useState<string[]>([]);

  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      try {
        // D22-polish.14 — universo real em distribuição é ~160 emissões; antes 100 cortava.
        const r = await fetchEmissoesFII({ limit: 300 }, ctrl.signal);
        setEmissoes(r.emissoes);
        setFonte(r.fonte);
      } catch (err) {
        if (isAbortError(err)) return;
        setErro(propsDoErro(err));
      } finally {
        if (!ctrl.signal.aborted) setLoading(false);
      }
    })();
    return () => ctrl.abort();
  }, []);

  function toggle(id: string) {
    setSelecionadas((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= 2) return [prev[1], id];
      return [...prev, id];
    });
  }

  function comparar() {
    if (selecionadas.length === 2) {
      router.push(`/compare?a=${selecionadas[0]}&b=${selecionadas[1]}&tipo=fii_emissao`);
    }
  }

  const filtradas = emissoes.filter((e) => {
    if (apenasListados && e.vp_cota_atual == null) return false;
    if (!busca) return true;
    const q = busca.toLowerCase();
    return (
      e.nome_fundo.toLowerCase().includes(q) ||
      (e.gestora || '').toLowerCase().includes(q) ||
      (e.administrador || '').toLowerCase().includes(q)
    );
  });

  const totalVolume = filtradas.reduce((acc, e) => acc + (e.volume_total || 0), 0);
  const cvmReal = fonte === 'cvm_real';

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h1 className="flex items-center" style={{ marginBottom: '8px' }}>
          <Building2 style={{ marginRight: '12px', color: 'var(--primary)' }} />
          Emissões Primárias de FII
        </h1>
        <span style={{
          padding: '5px 14px',
          borderRadius: '9999px',
          background: cvmReal ? 'var(--success-soft)' : 'var(--warning-soft)',
          color: cvmReal ? 'var(--success)' : 'var(--warning)',
          border: cvmReal ? '1px solid rgba(26, 127, 79, 0.20)' : '1px solid rgba(184, 111, 0, 0.20)',
          fontFamily: 'var(--font-mono)',
          fontSize: '11px',
          fontWeight: 600,
          letterSpacing: '0.06em',
        }}>
          {cvmReal ? '● CVM R160 REAL' : '○ DEMO MOCK'}
        </span>
      </div>
      <p style={{ marginBottom: '16px' }}>
        Cotas de FII em distribuição (Anexo C da CVM Res. 160), enriquecidas com VP/cota e taxa de
        administração via Informe Mensal Estruturado de FII.
      </p>

      {erro && <ErroFonte {...erro} />}

      {cvmReal && (
        <div style={{
          background: 'var(--success-soft)',
          border: '1px solid rgba(26, 127, 79, 0.25)',
          borderLeft: '3px solid var(--success)',
          borderRadius: '8px',
          padding: '12px 16px',
          marginBottom: '24px',
          fontSize: '13px',
          color: 'var(--text-secondary)',
          lineHeight: 1.6,
        }}>
          <strong style={{ color: 'var(--success)' }}>Fonte primária CVM ao vivo.</strong>{' '}
          Estrutura da emissão (emissor, gestor, administrador, volume, datas) vem do R160. VP/cota e
          taxa de administração para FIIs já listados vêm do Informe Mensal Estruturado (campo
          <code style={{ background: 'var(--surface-3)', padding: '0 4px', borderRadius: 3, margin: '0 2px', fontFamily: 'var(--font-mono)' }}>Taxa_Administracao_Pagar/PL × 12</code>
          como proxy da taxa contratual anualizada). 1ªs emissões saem sem VP/taxa — scoring degrada
          confiança por construção.
        </div>
      )}

      {/* KPIs */}
      <div style={{ display: 'flex', gap: '16px', marginBottom: '24px' }}>
        <div style={{ flex: 1, background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '8px', padding: '16px' }}>
          <div style={{ fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em' }}>EMISSÕES ATIVAS</div>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: '28px', fontWeight: 700, marginTop: '4px' }}>
            {filtradas.length}
          </div>
        </div>
        <div style={{ flex: 1, background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '8px', padding: '16px' }}>
          <div style={{ fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em' }}>VOLUME TOTAL OFERTADO</div>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: '28px', fontWeight: 700, marginTop: '4px' }}>
            {fmtMilhoes(totalVolume)}
          </div>
        </div>
        <div style={{ flex: 1, background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '8px', padding: '16px' }}>
          <div style={{ fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em' }}>JÁ LISTADOS (NOVA SÉRIE)</div>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: '28px', fontWeight: 700, marginTop: '4px' }}>
            {filtradas.filter((e) => e.vp_cota_atual != null).length}
          </div>
        </div>
      </div>

      {/* Filtros */}
      <div style={{ display: 'flex', gap: '12px', marginBottom: '16px', alignItems: 'center', flexWrap: 'wrap' }}>
        <input
          type="text"
          placeholder="Buscar por fundo, gestora ou administrador…"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
          style={{
            flex: 1, minWidth: '280px',
            padding: '10px 14px',
            background: 'var(--surface)',
            border: '1px solid var(--border)',
            borderRadius: '8px',
            color: 'var(--text-primary)',
            fontSize: '14px',
          }}
        />
        <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', color: 'var(--text-secondary)' }}>
          <input
            type="checkbox"
            checked={apenasListados}
            onChange={(e) => setApenasListados(e.target.checked)}
            style={{ width: '16px', height: '16px', accentColor: 'var(--primary)' }}
          />
          Apenas FIIs já listados (com VP)
        </label>
      </div>

      {/* Barra de comparação */}
      {selecionadas.length > 0 && (
        <div style={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px',
          background: 'var(--primary-tint)',
          border: '1px solid rgba(0, 56, 116, 0.20)',
          borderRadius: '8px',
          padding: '10px 16px',
          marginBottom: '16px',
        }}>
          <span style={{ fontSize: '13px', color: 'var(--text-secondary)' }}>
            <GitCompare size={14} style={{ marginRight: 6, verticalAlign: '-2px' }} />
            {selecionadas.length}/2 selecionadas
            {selecionadas.length < 2 && ' — marque mais uma para comparar'}
          </span>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              onClick={() => setSelecionadas([])}
              style={{
                padding: '6px 12px', borderRadius: '6px',
                background: 'transparent', border: '1px solid var(--border)',
                color: 'var(--text-secondary)', fontSize: '13px', cursor: 'pointer',
              }}
            >Limpar</button>
            <button
              onClick={comparar}
              disabled={selecionadas.length !== 2}
              style={{
                padding: '6px 14px', borderRadius: '6px',
                background: selecionadas.length === 2 ? 'var(--primary)' : 'var(--border)',
                color: 'white', border: 'none',
                fontSize: '13px', fontWeight: 600,
                cursor: selecionadas.length === 2 ? 'pointer' : 'not-allowed',
                display: 'inline-flex', alignItems: 'center', gap: '6px',
              }}
            >Comparar <ArrowUpRight size={14} /></button>
          </div>
        </div>
      )}

      {/* Tabela */}
      <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '8px', overflow: 'hidden' }}>
        {loading && emissoes.length === 0 ? (
          <SkeletonTabela linhas={8} colunas={7} />
        ) : filtradas.length === 0 ? (
          <EmptyTabela
            mensagem={emissoes.length === 0
              ? 'Nenhuma emissão de FII retornada pela CVM.'
              : 'Nenhuma emissão corresponde à busca / filtro.'}
            cta={emissoes.length === 0 ? undefined : {
              texto: 'Limpar busca',
              onClick: () => { setBusca(''); setApenasListados(false); },
            }}
          />
        ) : (
        <>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ background: 'var(--surface-hover)' }}>
              <th style={{ width: '36px', padding: '12px 8px' }}></th>
              <th style={{ textAlign: 'left', padding: '12px 16px', fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em' }}>FUNDO</th>
              <th style={{ textAlign: 'left', padding: '12px 16px', fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em' }}>GESTORA</th>
              <th style={{ textAlign: 'center', padding: '12px 16px', fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em' }}>Nº EMISSÃO</th>
              <th style={{ textAlign: 'right', padding: '12px 16px', fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em' }}>VOLUME</th>
              <th style={{ textAlign: 'right', padding: '12px 16px', fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em' }}>PREÇO</th>
              <th style={{ textAlign: 'right', padding: '12px 16px', fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em' }}>VP/COTA</th>
              <th style={{ textAlign: 'right', padding: '12px 16px', fontSize: '11px', color: 'var(--text-muted)', letterSpacing: '0.04em' }}>TAXA ADM</th>
            </tr>
          </thead>
          <tbody>
            {filtradas.slice(0, 50).map((e) => {
              const checada = selecionadas.includes(e.id);
              const naoListado = e.vp_cota_atual == null;
              return (
                <tr
                  key={e.id}
                  style={{
                    borderTop: '1px solid var(--border)',
                    background: checada ? 'var(--primary-tint)' : 'transparent',
                  }}
                >
                  <td style={{ padding: '10px 8px', textAlign: 'center' }}>
                    <input
                      type="checkbox"
                      checked={checada}
                      onChange={() => toggle(e.id)}
                      title="Selecionar para comparar (máx 2)"
                      style={{ width: '16px', height: '16px', cursor: 'pointer', accentColor: 'var(--primary)' }}
                    />
                  </td>
                  <td style={{ padding: '12px 16px', maxWidth: '280px' }}>
                    <div style={{ fontWeight: 500, color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {e.nome_fundo}
                    </div>
                    <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: '2px' }}>
                      {e.administrador || 'Adm. n/d'}
                    </div>
                  </td>
                  <td style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontSize: '13px' }}>
                    {e.gestora}
                  </td>
                  <td style={{ padding: '12px 16px', textAlign: 'center', fontFamily: 'var(--font-mono)', fontSize: '13px' }}>
                    {e.numero_emissao}ª
                    {naoListado && (
                      <span title="1ª emissão — fundo ainda não opera, VP/taxa adm indisponíveis no informe mensal" style={{ marginLeft: 4, verticalAlign: '-2px', display: 'inline-flex' }}>
                        <Info size={11} style={{ color: 'var(--warning)' }} />
                      </span>
                    )}
                  </td>
                  <td style={{ padding: '12px 16px', textAlign: 'right', fontFamily: 'var(--font-mono)', fontSize: '13px' }}>
                    {fmtMilhoes(e.volume_total)}
                  </td>
                  <td style={{ padding: '12px 16px', textAlign: 'right', fontFamily: 'var(--font-mono)', fontSize: '13px' }}>
                    {fmtPreco(e.preco_emissao)}
                  </td>
                  <td style={{ padding: '12px 16px', textAlign: 'right', fontFamily: 'var(--font-mono)', fontSize: '13px', color: naoListado ? 'var(--text-muted)' : 'var(--text-primary)' }}>
                    {fmtPreco(e.vp_cota_atual)}
                  </td>
                  <td style={{ padding: '12px 16px', textAlign: 'right', fontFamily: 'var(--font-mono)', fontSize: '13px', color: naoListado ? 'var(--text-muted)' : 'var(--text-primary)' }}>
                    {fmtTaxa(e.taxa_administracao_pct)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {filtradas.length > 50 && (
          <div style={{ padding: '16px', textAlign: 'center', color: 'var(--text-muted)', fontSize: '13px', borderTop: '1px solid var(--border)' }}>
            Exibindo 50 de {filtradas.length} emissões. Refine pela busca.
          </div>
        )}
        </>
        )}
      </div>

      <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginTop: '12px', textAlign: 'center' }}>
        💡 Marque até 2 emissões para comparar head-to-head com decomposição por critério ponderado (5 critérios FII).
      </p>
    </div>
  );
}
