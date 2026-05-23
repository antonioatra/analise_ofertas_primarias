// D18 — Catálogo central de fontes primárias.
//
// Espelha as URLs canônicas usadas pelo backend (`backend/core/scoring.py`
// e `_FONTE_RF_POR_CRITERIO`). Mantido em um único lugar para que o
// popover "Ver fonte" exiba sempre o mesmo URL em todas as páginas.

import type { FonteRef } from '@/src/components/VerFonte';

export const FONTES = {
  BCB_SGS_SELIC: {
    nome: 'BCB SGS — série 4189',
    url: 'https://api.bcb.gov.br/dados/serie/bcdata.sgs.4189/dados',
    descricao: 'SELIC meta (% a.a.) — série diária do Sistema Gerador de Séries Temporais do Banco Central.',
  },
  BCB_SGS_SELIC_EFETIVA: {
    nome: 'BCB SGS — série 11',
    url: 'https://api.bcb.gov.br/dados/serie/bcdata.sgs.11/dados',
    descricao: 'SELIC efetiva diária (taxa over).',
  },
  BCB_OLINDA_IPCA: {
    nome: 'BCB Olinda — Expectativas IPCA',
    url: 'https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativasMercadoTop5Anuais',
    descricao: 'Mediana das projeções Focus para IPCA (12m e ano corrente). Substitui a série 4188 com problema histórico (correção do parecer sênior).',
  },
  BCB_IPCA_12M: {
    // D22-polish.4 — Trocado de SGS 4427 para 13522 (4427 descontinuada em 2014;
    // continua respondendo 200 mas devolve número-índice em vez de variação %).
    // Fallback de composição manual sobre a série 433 (IPCA mensal) preservado.
    nome: 'BCB SGS — série 13522',
    url: 'https://api.bcb.gov.br/dados/serie/bcdata.sgs.13522/dados',
    descricao: 'IPCA — variação % acumulada em 12 meses (série consolidada pelo BCB). Fallback automático para composição sobre SGS 433 (IPCA mensal) quando a 13522 cai ou devolve valor fora da banda razoável.',
  },
  BCB_USD: {
    nome: 'BCB PTAX — USD/BRL',
    url: 'https://www4.bcb.gov.br/Download/fechamento/M.20210101.csv',
    descricao: 'Cotação PTAX de fechamento USD/BRL.',
  },
  BCB_CURVA_DI: {
    nome: 'BCB SGS — DI futuro',
    url: 'https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados',
    descricao: 'Taxa CDI diária. Combinada com o vértice equivalente da curva DI futura do BCB.',
  },
  BRAPI_QUOTE: {
    nome: 'BRAPI — quote/Ibovespa',
    url: 'https://brapi.dev/api/quote',
    descricao: 'Benchmark/cotação (não-regulatório): cotação de ações em follow-on e índice Ibov. Tier free 250 req/dia + cache TTL 5min.',
  },
  CVM_R160: {
    nome: 'CVM — Sistema de Ofertas (R160)',
    url: 'https://dados.cvm.gov.br/dataset/oferta-distrib',
    descricao: 'Cadastro de ofertas primárias RF + RV registradas na CVM (R160). Fonte regulatória primária do projeto.',
  },
  CVM_IPE: {
    nome: 'CVM IPE — Fato Relevante',
    url: 'https://dados.cvm.gov.br/dataset/cia_aberta-doc-ipe',
    descricao: 'Feed de Fato Relevante / Comunicado ao Mercado. Atualização diária.',
  },
  ANBIMA_SECUNDARIO: {
    nome: 'ANBIMA — Debêntures secundário',
    url: 'https://www.anbima.com.br/informacoes/merc-sec-debentures',
    descricao: 'Mercado secundário de debêntures (benchmark, não-oferta). Usado para apurar prêmio primário↔secundário.',
  },
  TESOURO_TRANSPARENTE: {
    nome: 'Tesouro Transparente',
    url: 'https://www.tesourotransparente.gov.br',
    descricao: 'Curva de juros do Tesouro Direto (benchmark de prazo).',
  },
  IBGE_CALENDARIO: {
    nome: 'IBGE — Calendário IPCA',
    url: 'https://servicodados.ibge.gov.br/api/v3/calendario?produto=9258',
    descricao: 'Calendário oficial de divulgação do IPCA (cheio + IPCA-15).',
  },
  COPOM: {
    nome: 'BCB — Calendário do COPOM',
    url: 'https://www.bcb.gov.br/api/conteudo/app/copom/calendariocopom',
    descricao: 'Calendário das reuniões do Comitê de Política Monetária.',
  },
  PROSPECTO: {
    nome: 'Prospecto preliminar da oferta',
    url: 'prospecto_preliminar',
    descricao: 'Fonte composta: dossiê regulatório da oferta primária (prospecto + suplemento). Sem URL pública unificada — consultar a página de IPO no site do coordenador líder ou no Sistema de Ofertas da CVM.',
  },
} satisfies Record<string, FonteRef>;

export type FonteKey = keyof typeof FONTES;

/**
 * Resolve um `fonte_url` (string vinda do backend) para um `FonteRef` rico.
 * Faz match por URL canônica primeiro; se não encontrar, devolve a URL crua
 * embrulhada num shape mínimo. Isso evita travar a UI quando o backend
 * adicionar uma nova fonte antes do mapa ser atualizado.
 */
export function fonteDaUrl(
  fonteUrl: string,
  extra?: Partial<FonteRef>,
): FonteRef {
  const match = Object.values(FONTES).find((f) => f.url === fonteUrl);
  if (match) return { ...match, ...extra };
  return {
    nome: 'Fonte',
    url: fonteUrl,
    ...extra,
  };
}
