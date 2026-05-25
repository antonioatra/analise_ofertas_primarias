'use client';

import React, { useEffect, useState } from 'react';
import { TrendingUp, Search, FileSearch } from 'lucide-react';
import { gerar_ofertas_rv, OfertaRV } from '@/src/data/mockData';
import { fetchOfertasRV, isAbortError } from '@/src/lib/api';
import { getDemoMode } from '@/src/lib/demoMode';
import { ErroFonte, propsDoErro } from '@/src/components/ErroFonte';
import { SkeletonTabela, EmptyTabela } from '@/src/components/EstadoTabela';

const TIPOS: Array<'Todos' | 'IPO' | 'Follow-on' | 'Re-IPO' | 'Listagem BDR'> = [
  'Todos', 'IPO', 'Follow-on', 'Re-IPO', 'Listagem BDR',
];

const STATUS_FILTROS = [
  'Todos',
  'Em distribuição',
  'Em análise',
  'Registro Concedido',
  'Oferta Encerrada',
  'Registro Caducado',
];

function fmtBRL(n: number | null, frac = 2): string {
  if (n == null) return '—';
  return n.toLocaleString('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    minimumFractionDigits: frac,
    maximumFractionDigits: frac,
  });
}

function fmtMilhoes(n: number | null): string {
  if (n == null) return '—';
  if (n >= 1_000_000_000) return `R$ ${(n / 1_000_000_000).toFixed(2)} bi`;
  if (n >= 1_000_000) return `R$ ${(n / 1_000_000).toFixed(2)} mi`;
  return fmtBRL(n);
}

function fmtQtd(n: number | null): string {
  // D22-polish.15 — unidade consistente: pt-BR + 1 decimal sempre. Antes a
  // tabela misturava "5 mil" / "778.6 mi" / "7.5 mi" (ponto + casas variáveis).
  // Agora vira "5,0 mil" / "778,6 mi" / "7,5 mi" — visualmente alinhado.
  if (n == null) return '—';
  const fmt = (v: number, casas = 1) =>
    v.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas });
  if (n >= 1_000_000_000) return `${fmt(n / 1_000_000_000, 2)} bi`;
  if (n >= 1_000_000) return `${fmt(n / 1_000_000)} mi`;
  if (n >= 1_000) return `${fmt(n / 1_000)} mil`;
  return n.toLocaleString('pt-BR');
}

function fmtData(iso: string | null): string {
  if (!iso) return '—';
  const [y, m, d] = iso.slice(0, 10).split('-');
  return d && m && y ? `${d}/${m}/${y.slice(2)}` : iso;
}

export default function RendaVariavelPage() {
  const [ofertas, setOfertas] = useState<OfertaRV[]>([]);
  const [fonte, setFonte] = useState<'cvm_real' | 'mock' | 'mock_demo'>('cvm_real');
  const [filtroTipo, setFiltroTipo] = useState<typeof TIPOS[number]>('Todos');
  const [filtroStatus, setFiltroStatus] = useState<string>('Todos');
  const [busca, setBusca] = useState('');
  const [erro, setErro] = useState<ReturnType<typeof propsDoErro> | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      try {
        // CVM R160 tem ~33 ofertas RV, hoje dominadas por status histórico
        // (Encerrada/Caducada). Buscamos o universo inteiro e deixamos o
        // dropdown de Status filtrar — senão a página ficaria com 0–2 linhas.
        const real = await fetchOfertasRV({ apenas_em_distribuicao: false, limit: 50 }, ctrl.signal);
        setOfertas(real.ofertas);
        setFonte(real.fonte);
      } catch (err) {
        if (isAbortError(err)) return;
        setErro(propsDoErro(err));
        if (getDemoMode()) {
          setOfertas(gerar_ofertas_rv());
          setFonte('mock_demo');
        }
      } finally {
        if (!ctrl.signal.aborted) setLoading(false);
      }
    })();
    return () => ctrl.abort();
  }, []);

  const filtradas = ofertas.filter((o) => {
    if (filtroTipo !== 'Todos' && o.tipo_oferta !== filtroTipo) return false;
    if (filtroStatus !== 'Todos' && o.status !== filtroStatus) return false;
    if (busca && !o.emissor.toLowerCase().includes(busca.toLowerCase()) &&
        !(o.ticker || '').toLowerCase().includes(busca.toLowerCase())) return false;
    return true;
  });

  const STATUS_ATIVOS = new Set(['Em distribuição', 'Em análise', 'Registro Concedido']);
  const emDistribuicao = filtradas.filter((o) => STATUS_ATIVOS.has(o.status)).length;
  const totalOfertado = filtradas.reduce((acc, o) => acc + (o.valor_total_ofertado || 0), 0);

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h1 className="flex items-center" style={{ marginBottom: '8px' }}>
          <TrendingUp style={{ marginRight: '12px', color: 'var(--primary)' }} />
          Renda Variável
        </h1>
        <span
          style={{
            padding: '6px 14px',
            borderRadius: '9999px',
            background: fonte === 'cvm_real' ? 'var(--success-soft)' : 'var(--warning-soft)',
            color: fonte === 'cvm_real' ? 'var(--success)' : 'var(--warning)',
            border: fonte === 'cvm_real' ? '1px solid rgba(26, 127, 79, 0.20)' : '1px solid rgba(184, 111, 0, 0.20)',
            fontFamily: 'var(--font-mono)',
            fontSize: '11px',
            fontWeight: 600,
            letterSpacing: '0.04em',
          }}
        >
          {fonte === 'cvm_real' ? '● CVM REAL' : fonte === 'mock_demo' ? '○ DEMO MOCK' : '○ MOCK'}
        </span>
      </div>
      <p style={{ marginBottom: '24px' }}>
        IPOs, Follow-ons e listagens BDR — fonte estrutural CVM Resolução 160; cotação BRAPI
      </p>

      {erro && <ErroFonte {...erro} />}

      {/* KPIs */}
      <div style={{ display: 'flex', gap: '16px', marginBottom: '32px' }}>
        <KpiCard label="OFERTAS LISTADAS" value={String(filtradas.length)} />
        <KpiCard label="EM DISTRIBUIÇÃO" value={String(emDistribuicao)} accent="var(--success)" />
        <KpiCard label="VOLUME OFERTADO" value={fmtMilhoes(totalOfertado)} />
      </div>

      {/* Filtros */}
      <div
        style={{
          background: 'var(--surface)',
          padding: '24px',
          borderRadius: '8px',
          border: '1px solid var(--border)',
          marginBottom: '24px',
          display: 'grid',
          gridTemplateColumns: '1fr 1fr 1fr',
          gap: '16px',
        }}
      >
        <div>
          <label style={{ display: 'block', marginBottom: '8px', fontSize: '13px', color: 'var(--text-muted)' }}>
            Tipo de Oferta
          </label>
          <select
            value={filtroTipo}
            onChange={(e) => setFiltroTipo(e.target.value as typeof filtroTipo)}
            style={selectStyle}
          >
            {TIPOS.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </div>
        <div>
          <label style={{ display: 'block', marginBottom: '8px', fontSize: '13px', color: 'var(--text-muted)' }}>
            Status
          </label>
          <select
            value={filtroStatus}
            onChange={(e) => setFiltroStatus(e.target.value)}
            style={selectStyle}
          >
            {STATUS_FILTROS.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        <div>
          <label style={{ display: 'block', marginBottom: '8px', fontSize: '13px', color: 'var(--text-muted)' }}>
            Busca por emissor / ticker
          </label>
          <div style={{ position: 'relative' }}>
            <Search size={14} style={{ position: 'absolute', left: '10px', top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
            <input
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
              placeholder="Ex: PETR4, Cosan..."
              style={{ ...selectStyle, paddingLeft: '32px' }}
            />
          </div>
        </div>
      </div>

      {/* Tabela */}
      <div style={{ background: 'var(--surface)', borderRadius: '8px', overflow: 'hidden', border: '1px solid var(--border)' }}>
        {loading && ofertas.length === 0 ? (
          <SkeletonTabela linhas={8} colunas={9} />
        ) : filtradas.length === 0 ? (
          <EmptyTabela
            mensagem={ofertas.length === 0
              ? 'Nenhuma oferta RV retornada pela CVM.'
              : 'Nenhuma oferta corresponde aos filtros aplicados.'}
            cta={ofertas.length === 0 ? undefined : {
              texto: 'Limpar filtros',
              onClick: () => { setFiltroTipo('Todos'); setFiltroStatus('Todos'); setBusca(''); },
            }}
          />
        ) : (
        <>
        <table>
          <thead>
            <tr>
              <th>Emissor</th>
              <th>Ticker</th>
              <th>Tipo</th>
              <th>Valor Ofertado</th>
              <th>Qtd Ações</th>
              <th>Coordenador</th>
              <th>Data Registro</th>
              <th>Status</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {filtradas.slice(0, 30).map((o) => {
              // D22-polish.10 — status visual: caducada/revogada/encerrada ficam
              // cinza/dim pra não competirem no scan visual com ofertas vivas.
              const STATUS_MORTO = new Set(['Registro Caducado', 'Oferta Revogada', 'Oferta Encerrada', 'Requerimento Expirado']);
              const morta = STATUS_MORTO.has(o.status);
              const rowStyle: React.CSSProperties = morta ? { opacity: 0.55 } : {};
              // Label do ticker: "pré-IPO" só faz sentido quando é IPO real.
              const tickerLabel = o.ticker
                ? o.ticker
                : o.tipo_oferta === 'IPO' ? <span style={{ color: 'var(--text-muted)' }}>pré-IPO</span>
                : o.tipo_oferta === 'Re-IPO' ? <span style={{ color: 'var(--text-muted)' }} title="Empresa que foi deslistada e está retornando à bolsa">deslistada</span>
                : <span style={{ color: 'var(--text-muted)' }}>—</span>;
              return (
              <tr key={o.id} style={rowStyle}>
                <td style={{ fontWeight: 500, color: 'var(--text-primary)' }}>
                  {o.emissor}
                  {o.setor && (
                    <span
                      title={o.cnae_descricao ?? 'Setor inferido via CNAE (BrasilAPI)'}
                      style={{ fontSize: 10, color: 'var(--primary)', marginLeft: 6, padding: '1px 6px', borderRadius: 9999, background: 'var(--primary-glow)', border: '1px solid rgba(0, 56, 116, 0.20)', cursor: 'help' }}
                    >
                      {o.setor}
                    </span>
                  )}
                </td>
                <td style={{ fontFamily: 'var(--font-mono)', fontWeight: 600 }}>
                  {tickerLabel}
                </td>
                <td>
                  <span style={tipoPill(o.tipo_oferta)}>{o.tipo_oferta}</span>
                  {o.natureza_oferta && (
                    <span title="Natureza R160" style={{ fontSize: 10, color: 'var(--text-muted)', marginLeft: 6, padding: '1px 6px', borderRadius: 9999, background: 'var(--surface-3)', border: '1px solid var(--border)' }}>
                      {o.natureza_oferta === 'primaria' ? 'primária' : o.natureza_oferta === 'secundaria' ? 'secundária' : 'mista'}
                    </span>
                  )}
                  {o.publico_alvo && (
                    <span title="Público-alvo do prospecto" style={{ fontSize: 10, color: 'var(--text-muted)', marginLeft: 4, padding: '1px 6px', borderRadius: 9999, background: 'var(--surface-3)', border: '1px solid var(--border)' }}>
                      {o.publico_alvo}
                    </span>
                  )}
                </td>
                <td style={{ fontFamily: 'var(--font-mono)' }}>{fmtMilhoes(o.valor_total_ofertado)}</td>
                <td style={{ fontFamily: 'var(--font-mono)', fontSize: '12px' }}>{fmtQtd(o.numero_acoes_ofertadas)}</td>
                <td style={{ fontSize: '12px' }} title={o.coordenador_lider ?? ''}>{o.coordenador_canonico || o.coordenador_lider || '—'}</td>
                <td style={{ fontSize: '12px', fontFamily: 'var(--font-mono)' }}>{fmtData(o.data_inicio)}</td>
                <td>
                  <span style={statusPill(o.status)}>{o.status}</span>
                </td>
                <td>
                  <a
                    href={`/raio-x?id=${encodeURIComponent(o.id)}&tipo=rv`}
                    style={{
                      display: 'inline-flex', alignItems: 'center', gap: '4px',
                      fontSize: '12px', color: 'var(--primary)', fontWeight: 600,
                      textDecoration: 'none', whiteSpace: 'nowrap',
                    }}
                    title="Abrir Raio-X (decomposição XAI da atratividade)"
                  >
                    <FileSearch size={14} /> Raio-X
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

      <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '12px', textAlign: 'right' }}>
        Fontes: CVM Resolução 160 (estrutura) · BRAPI (cotação) · Disclaimer regulatório no relatório.
      </p>
    </div>
  );
}

const selectStyle: React.CSSProperties = {
  width: '100%',
  padding: '10px',
  background: 'var(--surface)',
  color: 'var(--text-primary)',
  border: '1px solid var(--border-strong)',
  borderRadius: '6px',
};

function KpiCard({ label, value, accent }: { label: string; value: string; accent?: string }) {
  return (
    <div style={{ flex: 1, background: 'var(--surface)', padding: '20px', borderRadius: '8px', border: '1px solid var(--border)' }}>
      <div style={{ fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: '0.05em' }}>{label}</div>
      <div style={{ fontSize: '28px', color: accent || 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>{value}</div>
    </div>
  );
}

function tipoPill(tipo: string): React.CSSProperties {
  const map: Record<string, [string, string, string]> = {
    IPO: ['var(--primary-glow)', 'var(--primary)', 'rgba(0, 56, 116, 0.20)'],
    'Follow-on': ['var(--success-soft)', 'var(--success)', 'rgba(26, 127, 79, 0.20)'],
    'Re-IPO': ['var(--warning-soft)', 'var(--warning)', 'rgba(184, 111, 0, 0.20)'],
    'Listagem BDR': ['rgba(91, 52, 168, 0.08)', '#5b34a8', 'rgba(91, 52, 168, 0.22)'],
  };
  const [bg, color, border] = map[tipo] || ['var(--surface-3)', 'var(--text-secondary)', 'var(--border)'];
  return {
    padding: '4px 10px',
    borderRadius: '9999px',
    fontSize: '11px',
    fontWeight: 600,
    background: bg,
    color,
    border: `1px solid ${border}`,
  };
}

function statusPill(status: string): React.CSSProperties {
  const isAtivo = status === 'Em distribuição' || status === 'Registro Concedido';
  const isBook = status.includes('Bookbuilding') || status.includes('análise');
  const bg = isAtivo
    ? 'var(--success-soft)'
    : isBook
    ? 'var(--warning-soft)'
    : 'var(--surface-3)';
  const color = isAtivo
    ? 'var(--success)'
    : isBook
    ? 'var(--warning)'
    : 'var(--text-muted)';
  const border = isAtivo
    ? 'rgba(26, 127, 79, 0.20)'
    : isBook
    ? 'rgba(184, 111, 0, 0.20)'
    : 'var(--border)';
  return {
    padding: '4px 10px',
    borderRadius: '9999px',
    fontSize: '11px',
    fontWeight: 600,
    background: bg,
    color,
    border: `1px solid ${border}`,
  };
}
