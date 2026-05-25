// Cliente da API FastAPI — tipado.
//
// Política sem-mock-silencioso (v4 — 10/05/2026):
// - 503 e falhas de rede lançam `ApiError` em vez de devolver `null`.
//   Cada página decide como reagir (banner ErroFonte + fallback parcial / mock demo).
// - AbortError é silencioso: a página mudou; quem cancelou sabe descartar.
// - Modo demo: quando `getDemoMode()` é true, todo fetch carrega header
//   `X-Demo-Mode: 1` e o backend libera fallback para `mock_data.py`.

import type {
  CenarioMacro,
  ComparacaoScore,
  EmissaoFII,
  Oferta,
  OfertaRV,
  RelatorioAnalitico,
  TipoComparacao,
  XAIDriver,
} from '@/src/data/mockData';
import { getDemoMode } from '@/src/lib/demoMode';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export class ApiError extends Error {
  status: number;
  fonteIndisponivel?: string;
  dica?: string;

  constructor(opts: { status: number; mensagem: string; fonteIndisponivel?: string; dica?: string }) {
    super(opts.mensagem);
    this.name = 'ApiError';
    this.status = opts.status;
    this.fonteIndisponivel = opts.fonteIndisponivel;
    this.dica = opts.dica;
  }
}

export interface InsightsResponse {
  cenario: CenarioMacro;
  curva_di: Array<{
    contrato: string;
    hoje: number;
    '30d_atras': number;
    '90d_atras': number;
  }>;
  fonte_macro: 'bcb_real' | 'mock' | 'mock_demo';
}

export interface PosicionamentoCurva {
  pontos_curva: Array<{ contrato: string; vertice_anos: number; taxa_di: number }>;
  oferta_vertice_anos: number;
  oferta_taxa_nominal: number;
  oferta_taxa_label: string;
  cdi_atual: number;
  ipca_12m: number;
  extrapolado: boolean;
}

export interface XAIResponse {
  oferta_id: string;
  sintetica_llm: string;
  drivers: XAIDriver[];
  historico_12m: Array<{ mes: string; taxa: number }>;
  // D14 — coordenador líder + sindicato exibidos no Raio-X (opcional)
  coordenadores?: {
    lider: string;
    cnpj_lider: string | null;
    demais: string[];
  } | null;
  // R2-pos — substitui o histórico stub em ofertas primárias CVM.
  posicionamento_curva?: PosicionamentoCurva | null;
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

function demoHeaders(): HeadersInit {
  return getDemoMode() ? { 'X-Demo-Mode': '1' } : {};
}

async function parseError(res: Response, path: string): Promise<ApiError> {
  let detail: unknown = null;
  try {
    detail = await res.json();
  } catch {
    /* corpo não-JSON; segue só com status */
  }
  // FastAPI HTTPException(detail={...}) embrulha no campo `detail`.
  const d =
    detail && typeof detail === 'object' && 'detail' in detail
      ? (detail as { detail: unknown }).detail
      : detail;
  if (d && typeof d === 'object') {
    const obj = d as Record<string, unknown>;
    return new ApiError({
      status: res.status,
      mensagem: typeof obj.erro === 'string' ? obj.erro : `API ${path} retornou ${res.status}`,
      fonteIndisponivel: typeof obj.fonte_indisponivel === 'string' ? obj.fonte_indisponivel : undefined,
      dica: typeof obj.dica === 'string' ? obj.dica : undefined,
    });
  }
  return new ApiError({
    status: res.status,
    mensagem: typeof d === 'string' ? d : `API ${path} retornou ${res.status}`,
  });
}

/**
 * Combina o AbortSignal externo (cancelamento por unmount) com um timeout
 * interno. Sem timeout, requests pendurados (ex: /xai esperando o LLM) deixam
 * a UI travada em "Carregando..." indefinidamente.
 */
function withTimeout(externalSignal: AbortSignal | undefined, timeoutMs: number) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(new DOMException('Timeout', 'TimeoutError')), timeoutMs);
  if (externalSignal) {
    if (externalSignal.aborted) ctrl.abort(externalSignal.reason);
    else externalSignal.addEventListener('abort', () => ctrl.abort(externalSignal.reason), { once: true });
  }
  return { signal: ctrl.signal, clear: () => clearTimeout(t) };
}

async function apiGet<T>(path: string, signal?: AbortSignal, timeoutMs = 15_000): Promise<T> {
  const { signal: combined, clear } = withTimeout(signal, timeoutMs);
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { signal: combined, cache: 'no-store', headers: demoHeaders() });
  } catch (err) {
    if ((err as Error).name === 'AbortError') throw err;
    if ((err as Error).name === 'TimeoutError') {
      throw new ApiError({
        status: 504,
        mensagem: `Timeout (${timeoutMs / 1000}s) em ${path}.`,
        fonteIndisponivel: 'api',
        dica: 'Backend lento ou dependência externa pendurada (BCB/Groq). Tente novamente ou ative DEMO_MODE=1.',
      });
    }
    throw new ApiError({
      status: 0,
      mensagem: `Falha de rede ao chamar ${path}: ${(err as Error).message}`,
      fonteIndisponivel: 'api',
      dica: 'O backend FastAPI está rodando? (npm run dev:backend)',
    });
  } finally {
    clear();
  }
  if (!res.ok) throw await parseError(res, path);
  return (await res.json()) as T;
}

async function apiPost<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...demoHeaders() },
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if ((err as Error).name === 'AbortError') throw err;
    throw new ApiError({
      status: 0,
      mensagem: `Falha de rede ao chamar ${path}: ${(err as Error).message}`,
      fonteIndisponivel: 'api',
      dica: 'O backend FastAPI está rodando? (npm run dev:backend)',
    });
  }
  if (!res.ok) throw await parseError(res, path);
  return (await res.json()) as T;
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

// `/xai` chama Groq (síntese textual via LLM hospedado) + BCB (curva DI base).
// Groq normalmente responde em <1s; 20s cobre rate-limit/transientes sem deixar a UI pendurada.
export const fetchXAI = (id: string, signal?: AbortSignal) =>
  apiGet<XAIResponse>(`/api/v1/offer/${encodeURIComponent(id)}/xai`, signal, 20_000);

export const fetchPrimarioSecundario = (id: string, signal?: AbortSignal) =>
  apiGet<PrimarioSecundarioResponse>(
    `/api/v1/offer/${encodeURIComponent(id)}/primario-secundario`,
    signal,
  );

export const postChat = (message: string, context?: string, signal?: AbortSignal) =>
  apiPost<{ response: string }>('/api/v1/chat', { message, context }, signal);

// D16/D20 — multi-tipo: ?tipo=rf|rv|fii_emissao. RV e FII derivam distribuições
// localmente (lote vivo) — critérios com N pequeno saem com confianca=baixa.
export const fetchCompare = (
  idA: string,
  idB: string,
  tipo: TipoComparacao = 'rf',
  signal?: AbortSignal,
) =>
  apiGet<ComparacaoScore>(
    `/api/v1/compare?id_a=${encodeURIComponent(idA)}&id_b=${encodeURIComponent(idB)}&tipo=${tipo}`,
    signal,
  );

// Emissões primárias de FII (CVM R160 Anexo C + Informe Mensal)

export interface EmissoesFIIResponse {
  emissoes: EmissaoFII[];
  total: number;
  fonte: 'cvm_real' | 'mock_demo';
}

export interface EmissoesFIIFilters {
  administrador?: string;
  apenas_listados?: boolean;
  limit?: number;
}

export function fetchEmissoesFII(filters: EmissoesFIIFilters = {}, signal?: AbortSignal) {
  const params = new URLSearchParams();
  if (filters.administrador) params.set('administrador', filters.administrador);
  if (filters.apenas_listados) params.set('apenas_listados', 'true');
  if (filters.limit != null) params.set('limit', String(filters.limit));
  const qs = params.toString();
  return apiGet<EmissoesFIIResponse>(`/api/v1/market/emissoes-fii${qs ? `?${qs}` : ''}`, signal);
}

export const fetchEmissaoFII = (id: string, signal?: AbortSignal) =>
  apiGet<EmissaoFII>(`/api/v1/emissao-fii/${encodeURIComponent(id)}`, signal);

// Renda Variável

export interface OfertasRVResponse {
  ofertas: OfertaRV[];
  total: number;
  fonte: 'cvm_real' | 'mock' | 'mock_demo';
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

// D15 — Raio-X RV (oferta individual + waterfall de atratividade)
export const fetchOfertaRV = (id: string, signal?: AbortSignal) =>
  apiGet<OfertaRV>(`/api/v1/offer-rv/${encodeURIComponent(id)}`, signal);

// 60s aqui: além de Groq + CVM (oferta individual), o XAI RV agora consome
// `_distribuicoes_rv()` no backend que faz `fetch_ofertas_rv_cvm` histórico
// (cold start ~50s na primeira chamada do processo, depois cache 15min).
// Sem timeout estendido o frontend aborta antes do cache esquentar, e a
// próxima request bate no cold start de novo (cache nunca popula via UI).
export const fetchXairv = (id: string, signal?: AbortSignal) =>
  apiGet<XAIResponse>(`/api/v1/offer-rv/${encodeURIComponent(id)}/xai`, signal, 60_000);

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

// Helpers para páginas
export function isAbortError(err: unknown): boolean {
  return err instanceof Error && err.name === 'AbortError';
}
