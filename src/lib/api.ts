// Cliente da API FastAPI — tipado, com fallback gracioso pra mock se offline.

import type {
  CenarioMacro,
  ComparacaoOfertas,
  Oferta,
  OfertaRV,
  RelatorioAnalitico,
  XAIDriver,
} from '@/src/data/mockData';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export interface InsightsResponse {
  cenario: CenarioMacro;
  curva_di: Array<{
    contrato: string;
    hoje: number;
    '30d_atras': number;
    '90d_atras': number;
  }>;
  fonte_macro: 'bcb_real' | 'mock';
}

export interface XAIResponse {
  oferta_id: string;
  sintetica_llm: string;
  drivers: XAIDriver[];
  historico_12m: Array<{ mes: string; taxa: number }>;
}

export interface PrimarioSecundarioResponse {
  oferta_id: string;
  taxa_primario: number;
  taxa_secundario: number | null;
  premio_bps: number | null;
  interpretacao:
    | 'agio_significativo'
    | 'agio_moderado'
    | 'alinhado'
    | 'desconto_moderado'
    | 'desconto_significativo'
    | 'sem_referencia';
}

export interface ScreenerFilters {
  tipo?: string[];
  distribuidor?: string[];
  indexador?: string;
  prazo_min_meses?: number;
  prazo_max_meses?: number;
  apenas_janela_aberta?: boolean;
  limit?: number;
}

async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T | null> {
  try {
    const res = await fetch(`${API_BASE}${path}`, { signal, cache: 'no-store' });
    if (!res.ok) {
      console.warn(`API ${path} retornou ${res.status}`);
      return null;
    }
    return (await res.json()) as T;
  } catch (err) {
    if ((err as Error).name === 'AbortError') return null;
    console.warn(`API ${path} falhou:`, err);
    return null;
  }
}

async function apiPost<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T | null> {
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch (err) {
    if ((err as Error).name === 'AbortError') return null;
    console.warn(`API ${path} falhou:`, err);
    return null;
  }
}

// ============================================================
// Endpoints
// ============================================================

export const fetchInsights = (signal?: AbortSignal) =>
  apiGet<InsightsResponse>('/api/v1/market/insights', signal);

export function fetchScreener(filters: ScreenerFilters = {}, signal?: AbortSignal) {
  const params = new URLSearchParams();
  filters.tipo?.forEach((t) => params.append('tipo', t));
  filters.distribuidor?.forEach((d) => params.append('distribuidor', d));
  if (filters.indexador) params.set('indexador', filters.indexador);
  if (filters.prazo_min_meses != null) params.set('prazo_min_meses', String(filters.prazo_min_meses));
  if (filters.prazo_max_meses != null) params.set('prazo_max_meses', String(filters.prazo_max_meses));
  if (filters.apenas_janela_aberta) params.set('apenas_janela_aberta', 'true');
  if (filters.limit != null) params.set('limit', String(filters.limit));

  const qs = params.toString();
  const path = `/api/v1/market/screener${qs ? `?${qs}` : ''}`;
  return apiGet<Oferta[]>(path, signal);
}

export const fetchOferta = (id: string, signal?: AbortSignal) =>
  apiGet<Oferta>(`/api/v1/offer/${encodeURIComponent(id)}`, signal);

export const fetchXAI = (id: string, signal?: AbortSignal) =>
  apiGet<XAIResponse>(`/api/v1/offer/${encodeURIComponent(id)}/xai`, signal);

export const fetchPrimarioSecundario = (id: string, signal?: AbortSignal) =>
  apiGet<PrimarioSecundarioResponse>(
    `/api/v1/offer/${encodeURIComponent(id)}/primario-secundario`,
    signal,
  );

export const postChat = (message: string, context?: string, signal?: AbortSignal) =>
  apiPost<{ response: string }>('/api/v1/chat', { message, context }, signal);

export const fetchCompare = (idA: string, idB: string, signal?: AbortSignal) =>
  apiGet<ComparacaoOfertas>(
    `/api/v1/compare?id_a=${encodeURIComponent(idA)}&id_b=${encodeURIComponent(idB)}`,
    signal,
  );

// Renda Variável

export interface OfertasRVResponse {
  ofertas: OfertaRV[];
  total: number;
  fonte: 'cvm_real' | 'mock';
}

export interface RVFilters {
  apenas_em_distribuicao?: boolean;
  coordenador?: string;
  tipo?: 'IPO' | 'Follow-on' | 'Re-IPO' | 'Listagem BDR';
  limit?: number;
}

export function fetchOfertasRV(filters: RVFilters = {}, signal?: AbortSignal) {
  const params = new URLSearchParams();
  if (filters.apenas_em_distribuicao != null)
    params.set('apenas_em_distribuicao', String(filters.apenas_em_distribuicao));
  if (filters.coordenador) params.set('coordenador', filters.coordenador);
  if (filters.tipo) params.set('tipo', filters.tipo);
  if (filters.limit != null) params.set('limit', String(filters.limit));
  const qs = params.toString();
  return apiGet<OfertasRVResponse>(`/api/v1/market/rv${qs ? `?${qs}` : ''}`, signal);
}

// Relatório Analítico

export interface RelatorioFilters {
  tipo?: string[];
  distribuidor?: string[];
  indexador?: string;
  incluir_rv?: boolean;
  incluir_rf?: boolean;
}

export function fetchRelatorio(filters: RelatorioFilters = {}, signal?: AbortSignal) {
  const params = new URLSearchParams();
  filters.tipo?.forEach((t) => params.append('tipo', t));
  filters.distribuidor?.forEach((d) => params.append('distribuidor', d));
  if (filters.indexador) params.set('indexador', filters.indexador);
  if (filters.incluir_rv != null) params.set('incluir_rv', String(filters.incluir_rv));
  if (filters.incluir_rf != null) params.set('incluir_rf', String(filters.incluir_rf));
  const qs = params.toString();
  return apiGet<RelatorioAnalitico>(`/api/v1/relatorio${qs ? `?${qs}` : ''}`, signal);
}
