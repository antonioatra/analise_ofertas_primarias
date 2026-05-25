// Mock Data — Agente Inteligente de Ofertas Primárias (Case BTG Pactual)
// Espelho do schema Pydantic em backend/core/models.py

// ============================================================
// MACRO
// ============================================================

export interface Trend {
  icone: string;
  categoria: string;
  variacao_48h: number;
  resumo: string;
  sparkline: number[];
}

export interface Anomalia {
  instituicao: string;
  produto: string;
  taxa_display: string;
  descricao: string;
  severidade: 'baixo' | 'medio' | 'alto';
}

export interface EventoMacro {
  data: string;          // ISO YYYY-MM-DD
  nome: string;
  relevancia: 'alta' | 'media' | 'baixa';
}

export interface CenarioMacro {
  termometro: {
    selic_atual: number;
    selic_projecao_12m: number;
    ipca_12m: number;
    ipca_projecao: number;
    dolar: number;
    ibovespa: string;
    ibovespa_delta: number;
    resumo_ia: string;
  };
  trends: Trend[];
  anomalias: Anomalia[];
  eventos_proximos: EventoMacro[];   // Diferencial 6 — Macro Calendar
}

export function gerar_cenario_macro(): CenarioMacro {
  return {
    termometro: {
      selic_atual: 14.75,
      selic_projecao_12m: 13.50,
      ipca_12m: 4.87,
      ipca_projecao: 4.50,
      dolar: 5.68,
      ibovespa: "134.250",
      ibovespa_delta: 1.2,
      resumo_ia: "Curva DI sinaliza expectativa de manutenção da SELIC no próximo COPOM. Janela favorável para debêntures incentivadas longas e CRI/CRA com lastro defensivo. CDB primário pressionado pela captação ampla nas plataformas BTG e XP."
    },
    trends: [
      {
        icone: "🏛️", categoria: "Debêntures Incentivadas", variacao_48h: +0.12,
        resumo: "Onda de emissões IPCA+ pressiona prêmios para cima (Lei 12.431).",
        sparkline: [6.20, 6.25, 6.30, 6.32, 6.35, 6.38, 6.42]
      },
      {
        icone: "🏗️", categoria: "CRI / CRA", variacao_48h: -0.08,
        resumo: "Compressão de spread frente ao secundário; lastros defensivos em alta.",
        sparkline: [6.95, 6.92, 6.88, 6.85, 6.82, 6.80, 6.82]
      },
      {
        icone: "🏦", categoria: "CDB Pré · BTG/XP", variacao_48h: +0.05,
        resumo: "Captação primária estável; spread amplo na ponta longa.",
        sparkline: [12.30, 12.35, 12.40, 12.42, 12.45, 12.45, 12.50]
      },
      {
        icone: "🏠", categoria: "LCI / LCA", variacao_48h: 0.00,
        resumo: "Disponibilidade restrita; isenção mantém demanda firme.",
        sparkline: [9.90, 9.95, 9.95, 10.00, 9.98, 9.95, 9.95]
      }
    ],
    anomalias: [
      {
        instituicao: "Eletrobras (BTG · XP)",
        produto: "Debênture Incentivada · 7y",
        taxa_display: "IPCA+ 6.20%",
        descricao: "-45 bps abaixo do par do setor (campanha de captação)",
        severidade: "alto"
      },
      {
        instituicao: "Suzano (BTG)",
        produto: "CRA · 5y",
        taxa_display: "CDI + 1.8%",
        descricao: "Anomalia de liquidez no secundário puxou spread",
        severidade: "medio"
      },
      {
        instituicao: "Multiplan (XP)",
        produto: "CRI · 8y",
        taxa_display: "IPCA+ 7.30%",
        descricao: "Spread elevado vs setor imobiliário comparável",
        severidade: "alto"
      }
    ],
    eventos_proximos: [
      { data: "2026-05-08", nome: "Kickoff TAPI · Banco BTG Pactual", relevancia: "alta" },
      { data: "2026-05-09", nome: "Divulgação IPCA Abril (IBGE)", relevancia: "alta" },
      { data: "2026-05-12", nome: "COPOM (decisão SELIC)", relevancia: "alta" },
      { data: "2026-05-14", nome: "Leilão LFT/NTN-B (Tesouro)", relevancia: "media" }
    ]
  };
}

// ============================================================
// CURVA DI
// ============================================================

export function gerar_curva_di() {
  return [
    { contrato: "DI1F25", hoje: 14.68, "30d_atras": 14.50, "90d_atras": 13.90 },
    { contrato: "DI1J25", hoje: 14.65, "30d_atras": 14.45, "90d_atras": 13.80 },
    { contrato: "DI1F26", hoje: 14.40, "30d_atras": 14.20, "90d_atras": 13.40 },
    { contrato: "DI1F27", hoje: 13.90, "30d_atras": 13.80, "90d_atras": 12.90 },
    { contrato: "DI1F28", hoje: 13.50, "30d_atras": 13.50, "90d_atras": 12.60 },
    { contrato: "DI1F29", hoje: 13.20, "30d_atras": 13.30, "90d_atras": 12.50 },
    { contrato: "DI1F31", hoje: 12.80, "30d_atras": 13.00, "90d_atras": 12.40 },
    { contrato: "DI1F33", hoje: 12.75, "30d_atras": 12.95, "90d_atras": 12.35 },
  ];
}

// ============================================================
// OFERTA PRIMÁRIA
// ============================================================

export type TipoOferta =
  | 'Debênture'
  | 'Debênture Incentivada'
  | 'CRI'
  | 'CRA'
  | 'CDB'
  | 'LCI'
  | 'LCA'
  | 'LF';

export type Distribuidor = 'BTG' | 'XP' | 'Itaú' | 'Bradesco' | 'Inter';

export interface Lastro {
  // Diferencial 1 — Lastro Decoder (apenas CRI/CRA)
  devedor_principal: string;
  concentracao_pct: number;       // 0–100
  setor: string;
  rating_lastro: string;
  quality_score: number;          // 0–100
  explicacao: string;
}

export type ConfiancaScore = 'baixa' | 'media' | 'alta';

export interface CoordenadorSindicato {
  // D14 — coordenador líder + demais membros do sindicato de distribuição
  lider: string;
  cnpj_lider: string | null;
  demais: string[];
}

export interface Oferta {
  id: string;
  // Identidade
  instituicao: string;            // = emissor (mantido para compat com pages atuais)
  emissor: string;                // mesmo conteúdo de instituicao; alias semântico
  distribuidor: Distribuidor[];   // canais que oferecem (BTG, XP, ...)
  produto: string;                // string display ("CDB Pós", "Debênture Incentivada"...)
  tipo: TipoOferta;               // tipo canônico

  // Taxa
  indexador: 'Prefixado' | 'CDI' | 'IPCA+';
  taxa: number;
  unidade: string;                // "%", "% CDI", etc.

  // Prazo
  prazo_dias: number;
  prazo_label: string;
  prazo_meses: number;

  // Risco e classificação
  perfil_risco: 'Conservador' | 'Moderado' | 'Arrojado';
  rating: string;
  spread_vs_media: number;
  delta_24h: number;
  score_oportunidade: number;     // 0–100
  veredito: 'Quente' | 'Morna' | 'Fria';

  // Diferencial 3 — Janela de Reserva Inteligente
  validade_horas: number;         // mantido para compat
  janela_inicio: string;          // ISO YYYY-MM-DD
  janela_fim: string;             // ISO YYYY-MM-DD
  urgency_score: number;          // 0–100

  // Diferencial 1 — Lastro Decoder (apenas CRI/CRA)
  lastro: Lastro | null;

  // Diferencial 2 — Primário ↔ Secundário
  taxa_secundario: number | null;
  premio_bps: number | null;      // > 0 = ágio na primária; < 0 = desconto

  // D14 — Coordenador líder + sindicato (opcional, vem do CVM R160)
  coordenadores?: CoordenadorSindicato | null;

  // Valor mínimo aplicado
  valor_minimo: number;

  // D19 — Elevação a CVM real. True quando taxa/indexador são heurística por
  // tipo (CVM R160 não expõe prospecto). UI deve renderizar selo "Taxa estimada"
  // e o Raio-X deve degradar a confiança final para "baixa".
  taxa_estimada?: boolean;
  prospecto_url?: string | null;

  // D22h — Citação do prospecto (preenchido quando taxa veio do PDF). Hover do
  // selo "✔ Taxa do prospecto · pg N" no Screener mostra trecho + página.
  taxa_trecho?: string | null;
  taxa_pagina?: number | null;

  // D22-polish.9 — Setor amplo do emissor (Energia / Imobiliário / Agro / etc.)
  // via CNAE da Receita Federal (BrasilAPI). `cnae_descricao` é o texto literal
  // do CNAE primário — útil em tooltip.
  setor?: string | null;
  cnae_descricao?: string | null;

  // D22-polish.10 — Nome canônico do coordenador (BTG Pactual / Itaú BBA / XP /
  // ...). Usar este pra agregações; `distribuidor` (lista) fica como antes.
  coordenador_canonico?: string | null;

  // D22b — Estrutura da oferta vinda do R160 (fonte: CVM Resolução 160).
  // Distinto de `lastro` (Lastro Decoder estruturado, mock-only): aqui é o
  // texto livre do campo correspondente do CSV oficial. UI esconde quando
  // todos null.
  tipo_lastro?: string | null;
  lastro_descricao?: string | null;
  garantias?: string | null;
  rating_agencia?: string | null;
  devedores?: string | null;
  destinacao_recursos?: string | null;
  agente_fiduciario?: string | null;
  custodiante?: string | null;
  escriturador?: string | null;
  site_emissor?: string | null;
}

// Catálogo restrito — foco BTG/XP + benchmark Itaú/Bradesco/Inter
const DISTRIBUIDORES_BASE: Distribuidor[][] = [
  ['BTG'], ['XP'], ['BTG', 'XP'],
  ['Itaú'], ['Bradesco'], ['Inter'],
  ['BTG', 'XP', 'Itaú'], ['BTG', 'Bradesco'],
];

// Emissores reais (mistura de empresas com debêntures/CRIs/CRAs ativos +
// distribuidores como emissores de CDB/LCI/LCA/LF)
const EMISSORES = {
  Debênture: ['Eletrobras', 'Vale', 'Petrobras', 'Sabesp', 'Klabin', 'Ambev'],
  'Debênture Incentivada': ['Eletrobras', 'CCR', 'Engie Brasil', 'Taesa', 'Eneva', 'Equatorial'],
  CRI: ['Multiplan', 'JHSF', 'Iguatemi', 'Cyrela', 'BR Properties', 'Helbor'],
  CRA: ['Suzano', 'JBS', 'Marfrig', 'Raízen', 'BRF', 'Cosan'],
  CDB: ['BTG Pactual', 'XP', 'Itaú Unibanco', 'Bradesco', 'Banco Inter'],
  LCI: ['BTG Pactual', 'XP', 'Itaú Unibanco', 'Bradesco', 'Banco Inter'],
  LCA: ['BTG Pactual', 'XP', 'Itaú Unibanco', 'Bradesco', 'Banco Inter'],
  LF: ['BTG Pactual', 'Itaú Unibanco', 'Bradesco'],
} as const;

const PRODUTOS = [
  { tipo: 'Debênture' as TipoOferta, indexador: 'IPCA+' as const, min: 6.5, max: 8.5, uni: '%' },
  { tipo: 'Debênture' as TipoOferta, indexador: 'CDI' as const, min: 105, max: 130, uni: '% CDI' },
  { tipo: 'Debênture Incentivada' as TipoOferta, indexador: 'IPCA+' as const, min: 5.8, max: 7.5, uni: '%' },
  { tipo: 'CRI' as TipoOferta, indexador: 'IPCA+' as const, min: 6.5, max: 8.0, uni: '%' },
  { tipo: 'CRI' as TipoOferta, indexador: 'CDI' as const, min: 100, max: 125, uni: '% CDI' },
  { tipo: 'CRA' as TipoOferta, indexador: 'IPCA+' as const, min: 6.0, max: 7.8, uni: '%' },
  { tipo: 'CRA' as TipoOferta, indexador: 'CDI' as const, min: 100, max: 122, uni: '% CDI' },
  { tipo: 'CDB' as TipoOferta, indexador: 'Prefixado' as const, min: 12.0, max: 16.5, uni: '%' },
  { tipo: 'CDB' as TipoOferta, indexador: 'CDI' as const, min: 100, max: 130, uni: '% CDI' },
  { tipo: 'CDB' as TipoOferta, indexador: 'IPCA+' as const, min: 5.5, max: 8.5, uni: '%' },
  { tipo: 'LCI' as TipoOferta, indexador: 'CDI' as const, min: 88, max: 102, uni: '% CDI' },
  { tipo: 'LCA' as TipoOferta, indexador: 'CDI' as const, min: 85, max: 100, uni: '% CDI' },
  { tipo: 'LF' as TipoOferta, indexador: 'CDI' as const, min: 95, max: 110, uni: '% CDI' },
];

const SETORES_LASTRO: Record<string, string[]> = {
  CRI: ['Imobiliário Residencial', 'Imobiliário Comercial', 'Shopping Centers', 'Logística'],
  CRA: ['Papel & Celulose', 'Frigoríficos', 'Etanol/Açúcar', 'Grãos', 'Aves & Suínos'],
};

function gerarLastro(tipo: TipoOferta, devedor: string): Lastro | null {
  if (tipo !== 'CRI' && tipo !== 'CRA') return null;
  const setores = SETORES_LASTRO[tipo] || [];
  const setor = setores[Math.floor(Math.random() * setores.length)];
  const concentracao = Math.random() > 0.6 ? 100 : Number((60 + Math.random() * 35).toFixed(0));
  const ratings = ['AAA', 'AA+', 'AA', 'AA-', 'A+', 'A', 'BBB+', 'BB+'];
  const rating_lastro = ratings[Math.floor(Math.random() * ratings.length)];
  const quality_score = Number((50 + Math.random() * 45).toFixed(0));
  return {
    devedor_principal: devedor,
    concentracao_pct: concentracao,
    setor,
    rating_lastro,
    quality_score,
    explicacao:
      concentracao === 100
        ? `Devedor único (${devedor}). Concentração total — risco idiossincrático elevado, compensado pelo rating ${rating_lastro}.`
        : `Pool diversificado liderado por ${devedor} (${concentracao}%). Setor ${setor}.`,
  };
}

function dataIsoFutura(diasAFrente: number): string {
  const d = new Date();
  d.setDate(d.getDate() + diasAFrente);
  return d.toISOString().slice(0, 10);
}

export function gerar_ofertas_mercado(): Oferta[] {
  const ofertas: Oferta[] = [];

  for (let i = 0; i < 280; i++) {
    const p = PRODUTOS[Math.floor(Math.random() * PRODUTOS.length)];
    const emissoresDisponiveis = EMISSORES[p.tipo];
    const emissor = emissoresDisponiveis[Math.floor(Math.random() * emissoresDisponiveis.length)];
    const distribuidor = DISTRIBUIDORES_BASE[Math.floor(Math.random() * DISTRIBUIDORES_BASE.length)];
    const taxa = p.min + Math.random() * (p.max - p.min);

    const isQuente = Math.random() > 0.78;
    const isFria = Math.random() > 0.85;
    const score = isQuente
      ? Math.floor(Math.random() * 15 + 85)
      : isFria
      ? Math.floor(Math.random() * 30 + 20)
      : Math.floor(Math.random() * 35 + 50);

    const prazoOpcoes = [
      { d: 90, lbl: '3 Meses', m: 3 },
      { d: 180, lbl: '6 Meses', m: 6 },
      { d: 360, lbl: '1 Ano', m: 12 },
      { d: 720, lbl: '2 Anos', m: 24 },
      { d: 1080, lbl: '3 Anos', m: 36 },
      { d: 1800, lbl: '5 Anos', m: 60 },
      { d: 2520, lbl: '7 Anos', m: 84 },
    ];
    const prazo = prazoOpcoes[Math.floor(Math.random() * prazoOpcoes.length)];

    // Janela de reserva (Diferencial 3)
    const diasRestantes = Math.floor(Math.random() * 14) + 1;
    const janela_fim = dataIsoFutura(diasRestantes);
    const janela_inicio = dataIsoFutura(-Math.floor(Math.random() * 5));
    // urgency = combina urgência de tempo (≤3d = 80–100) com score
    const urgencia_tempo = Math.max(0, 100 - diasRestantes * 7);
    const urgency_score = Math.min(100, Math.round(urgencia_tempo * 0.5 + score * 0.5));

    // Primário ↔ Secundário (Diferencial 2) — disponível só para Debêntures/CRI/CRA
    const tipoTemSecundario = ['Debênture', 'Debênture Incentivada', 'CRI', 'CRA'].includes(p.tipo);
    const taxa_secundario = tipoTemSecundario
      ? Number((taxa + (Math.random() - 0.5) * 0.8).toFixed(2))
      : null;
    const premio_bps =
      taxa_secundario !== null ? Math.round((taxa - taxa_secundario) * 100) : null;

    const ratings = ['AAA', 'AA+', 'AA', 'AA-', 'A+', 'A', 'BBB+', 'BBB'];

    ofertas.push({
      id: `OF-${1000 + i}`,
      instituicao: emissor,
      emissor,
      distribuidor: [...distribuidor],
      produto: p.tipo === 'Debênture Incentivada' ? 'Debênture Inc.' : p.tipo,
      tipo: p.tipo,
      indexador: p.indexador,
      taxa: Number(taxa.toFixed(2)),
      unidade: p.uni,
      prazo_dias: prazo.d,
      prazo_label: prazo.lbl,
      prazo_meses: prazo.m,
      perfil_risco: score > 80 ? 'Arrojado' : score > 50 ? 'Moderado' : 'Conservador',
      rating: ratings[Math.floor(Math.random() * ratings.length)],
      spread_vs_media: Number((Math.random() * 4 - 2).toFixed(2)),
      delta_24h: Number((Math.random() * 1 - 0.5).toFixed(2)),
      score_oportunidade: score,
      veredito: isQuente ? 'Quente' : isFria ? 'Fria' : 'Morna',
      validade_horas: diasRestantes * 24,
      janela_inicio,
      janela_fim,
      urgency_score,
      lastro: gerarLastro(p.tipo, emissor),
      taxa_secundario,
      premio_bps,
      valor_minimo: [1000, 5000, 10000, 50000][Math.floor(Math.random() * 4)],
    });
  }

  // Garantir destaque na anomalia
  ofertas[0] = {
    ...ofertas[0],
    instituicao: 'Eletrobras',
    emissor: 'Eletrobras',
    distribuidor: ['BTG', 'XP'],
    produto: 'Debênture Inc.',
    tipo: 'Debênture Incentivada',
    indexador: 'IPCA+',
    taxa: 6.20,
    unidade: '%',
    prazo_label: '7 Anos',
    prazo_dias: 2520,
    prazo_meses: 84,
    perfil_risco: 'Moderado',
    rating: 'AA-',
    spread_vs_media: -0.45,
    delta_24h: 0.12,
    score_oportunidade: 95,
    veredito: 'Quente',
    urgency_score: 87,
    janela_inicio: dataIsoFutura(-2),
    janela_fim: dataIsoFutura(3),
    validade_horas: 72,
    lastro: null,
    taxa_secundario: 5.80,
    premio_bps: 40,
    coordenadores: {
      lider: 'BTG Pactual',
      cnpj_lider: '30.306.294/0001-45',
      demais: ['XP Investimentos', 'Itaú BBA', 'Bradesco BBI'],
    },
    valor_minimo: 1000,
  };

  return ofertas.sort((a, b) => b.score_oportunidade - a.score_oportunidade);
}

// ============================================================
// COMPARADOR (Diferencial 7)
// ============================================================

export type VencedorCriterio = 'A' | 'B' | 'empate' | 'n/a';

export interface CriterioComparacao {
  criterio: string;
  valor_a: string;
  valor_b: string;
  vencedor: VencedorCriterio;
  explicacao: string;
  peso: number;
}

export interface ComparacaoOfertas {
  oferta_a_id: string;
  oferta_b_id: string;
  criterios: CriterioComparacao[];
  score_a: number;
  score_b: number;
  vencedor_geral: VencedorCriterio;
  sintese: string;
  recomendacao_conservador: string;
  recomendacao_arrojado: string;
  alerta_compatibilidade: string | null;
}

// ============================================================
// COMPARADOR v2 (D16) — espelho de backend.core.models.ComparacaoScore
// ============================================================

export type TipoComparacao = 'rf' | 'rv' | 'fii_emissao';

export interface CriterioScore {
  criterio: string;
  valor: number | null;
  expressao: string;
  fonte_url: string;
  data_coleta: string;
  amostra: number;
  confianca: ConfiancaScore;
  valor_display: string;
  valor_oferta_a: string | null;
  valor_oferta_b: string | null;
  vencedor: VencedorCriterio;
  peso: number;
  explicacao: string;
  flag_curado: boolean;
}

export interface ComparacaoScore {
  oferta_a_id: string;
  oferta_b_id: string;
  tipo: TipoComparacao;
  criterios: CriterioScore[];
  score_a: number;
  score_b: number;
  vencedor_geral: VencedorCriterio;
  sintese: string;
  alerta_compatibilidade: string | null;
  recomendacao_conservador: string | null;  // só RF
  recomendacao_arrojado: string | null;     // só RF
}

// ============================================================
// EMISSÃO PRIMÁRIA DE FII (D20) — espelho de backend.core.models.EmissaoFII
// ============================================================

export interface EmissaoFII {
  id: string;
  nome_fundo: string;
  ticker: string | null;
  gestora: string;
  cnpj_gestora: string | null;
  administrador: string | null;
  // Estrutura da emissão
  volume_total: number | null;
  preco_emissao: number | null;
  quantidade_cotas: number | null;
  // FII listado emitindo nova série
  vp_cota_atual: number | null;
  cotacao_atual: number | null;
  numero_emissao: number;
  // Taxas/custos (do prospecto)
  taxa_administracao_pct: number | null;
  custo_estruturacao: number | null;
  custo_distribuicao: number | null;
  // Janela
  data_inicio: string | null;
  data_fim: string | null;
  status: string;
  fonte: 'cvm_real' | 'curado' | 'mock';
  // D22c — Estrutura da emissão vinda do R160 (slice FII).
  destinacao_recursos: string | null;
  custodiante: string | null;
  escriturador: string | null;
  grupo_coordenador: string | null;
  publico_alvo: string | null;
  mercado_negociacao: string | null;
  regime_distribuicao: string | null;
  bookbuilding: boolean;
  tipo_requerimento: string | null;
  // Enriquecimento Informe Mensal Estruturado.
  segmento: string | null;
  isin: string | null;
  // D22-polish.8 — Decomposição da carteira (ativo_passivo CSV).
  // Frações sobre Total_Investido; null para FII sem informe publicado.
  pct_tijolo?: number | null;
  pct_papel?: number | null;
  pct_fof?: number | null;
  pct_caixa?: number | null;
  segmento_inferido?: string | null;
}

// ============================================================
// LLM SÍNTESE & XAI
// ============================================================

export function gerar_sintetica_llm(
  instituicao: string,
  produto: string,
  taxa: number,
  veredito: string
) {
  if (veredito === 'Quente') {
    return `Oportunidade atípica gerada por janela de captação da ${instituicao}. A taxa de ${taxa} encontra-se 1.2 desvios-padrão acima da média do segmento. A análise XAI atribui o prêmio principalmente à curva DI base + spread de crédito; a isenção de IR (Lei 12.431, quando aplicável) compensa parcialmente o prêmio de prazo. Sem deterioração de balanço do emissor — caracteriza prêmio de escassez no canal primário.`;
  } else if (veredito === 'Morna') {
    return `Oferta em linha com o mercado. O prêmio atual da ${instituicao} reflete a precificação padrão da curva forward. Não há distorções claras na composição XAI; primário e secundário convergem dentro de ±10 bps. Recomendação neutra.`;
  } else {
    return `Cuidado: custo de oportunidade alto. A taxa ofertada pela ${instituicao} está inferior à curva DI precificada para o mesmo vértice. Comparada ao secundário, esta primária está com ágio relevante. A composição XAI mostra prêmio de prazo subdimensionado.`;
  }
}

export interface XAIDriver {
  fator: string;
  impacto: number;
  tipo: 'base' | 'adicao' | 'subtracao';
  explicacao?: string;
  confianca?: ConfiancaScore | null;  // D14 — tag exibida ao lado de cada número
}

export function gerar_xai_drivers(taxa_final: number): XAIDriver[] {
  const diff = taxa_final - 11.20; // 11.20 = curva base
  const rM = Number((diff * 0.4).toFixed(2));
  const rL = Number((diff * 0.35).toFixed(2));
  const rI = Number((diff * 0.25).toFixed(2));

  return [
    {
      fator: 'Curva Base (DI Vértice)',
      impacto: 11.20,
      tipo: 'base',
      explicacao: 'Taxa de juros risk-free no vértice equivalente da curva DI futura.',
    },
    {
      fator: 'Prêmio Risco Macro',
      impacto: rM,
      tipo: rM > 0 ? 'adicao' : 'subtracao',
      explicacao: 'Prêmio exigido pela incerteza macro (SELIC, inflação, fiscal).',
    },
    {
      fator: 'Prêmio Liquidez',
      impacto: rL,
      tipo: rL > 0 ? 'adicao' : 'subtracao',
      explicacao: 'Compensação por menor liquidez no secundário relativo.',
    },
    {
      fator: 'Spread Institucional',
      impacto: rI,
      tipo: rI > 0 ? 'adicao' : 'subtracao',
      explicacao: 'Spread de crédito específico do emissor ajustado por rating e setor.',
    },
  ];
}

// ============================================================
// RENDA VARIÁVEL (escopo TAPI: "renda fixa e renda variável")
// ============================================================

export type TipoOfertaRV = 'IPO' | 'Follow-on' | 'Re-IPO' | 'Listagem BDR';
export type TipoValorMobiliarioRV = 'Ações' | 'BDR' | 'UNIT';

export interface OfertaRV {
  id: string;
  emissor: string;
  cnpj: string | null;
  ticker: string | null;
  tipo_valor_mobiliario: TipoValorMobiliarioRV;
  tipo_oferta: TipoOfertaRV;
  setor: string | null;
  // D22-polish.15 — CNAE granular (tooltip) + destinação dos recursos (R160).
  cnae_descricao?: string | null;
  destinacao_recursos?: string | null;
  coordenador_lider: string | null;
  coordenador_canonico?: string | null;  // D22-polish.10
  // D22-polish.10 — Natureza do R160 (PRIMARIA / SECUNDARIA / MISTA).
  // Distinto de `tipo_oferta` (regulatório: IPO/Follow-on/Re-IPO/BDR).
  natureza_oferta?: 'primaria' | 'secundaria' | 'mista' | null;
  publico_alvo?: string | null;
  numero_acoes_ofertadas: number | null;
  preco_minimo: number | null;
  preco_maximo: number | null;
  preco_definido: number | null;
  valor_total_ofertado: number | null;
  valor_minimo_aplicacao: number | null;
  // D22-polish.15 / §6.1 — Termos do prospecto preliminar RV.
  lockup_meses?: number | null;
  qtd_acoes_existentes?: number | null;
  free_float_pos_pct?: number | null;
  lote_suplementar_pct?: number | null;
  lote_adicional_pct?: number | null;
  prospecto_url?: string | null;
  termos_trecho?: string | null;
  termos_pagina?: number | null;
  data_inicio: string | null;
  data_fim: string | null;
  data_liquidacao: string | null;
  status: string;
  cotacao_atual: number | null;
  delta_24h_pct: number | null;
  volume_dia: number | null;
  market_cap: number | null;
  minima_dia: number | null;
  maxima_dia: number | null;
  listada: boolean;
  fonte: 'cvm_real' | 'mock';
}

export function gerar_ofertas_rv(): OfertaRV[] {
  return [
    {
      id: 'RV-001',
      emissor: 'CSN Mineração S.A.',
      cnpj: '08.902.291/0001-15',
      ticker: 'CMIN3',
      tipo_valor_mobiliario: 'Ações',
      tipo_oferta: 'Follow-on',
      setor: 'Mineração',
      coordenador_lider: 'BTG Pactual',
      numero_acoes_ofertadas: 250_000_000,
      preco_minimo: 5.20,
      preco_maximo: 6.40,
      preco_definido: null,
      valor_total_ofertado: 1_450_000_000,
      valor_minimo_aplicacao: 1000,
      data_inicio: dataIsoFutura(-3),
      data_fim: dataIsoFutura(7),
      data_liquidacao: dataIsoFutura(11),
      status: 'Em distribuição',
      cotacao_atual: 5.78,
      delta_24h_pct: 1.4,
      volume_dia: 18_420_000,
      market_cap: 31_500_000_000,
      minima_dia: 5.65,
      maxima_dia: 5.84,
      listada: true,
      fonte: 'mock',
    },
    {
      id: 'RV-002',
      emissor: 'Raízen Energia S.A.',
      cnpj: '08.070.508/0001-78',
      ticker: 'RAIZ4',
      tipo_valor_mobiliario: 'Ações',
      tipo_oferta: 'Follow-on',
      setor: 'Energia (Bioenergia)',
      coordenador_lider: 'Itaú BBA',
      numero_acoes_ofertadas: 180_000_000,
      preco_minimo: 2.40,
      preco_maximo: 3.10,
      preco_definido: 2.85,
      valor_total_ofertado: 513_000_000,
      valor_minimo_aplicacao: 3000,
      data_inicio: dataIsoFutura(-5),
      data_fim: dataIsoFutura(2),
      data_liquidacao: dataIsoFutura(6),
      status: 'Em distribuição',
      cotacao_atual: 2.91,
      delta_24h_pct: -0.7,
      volume_dia: 12_300_000,
      market_cap: 9_800_000_000,
      minima_dia: 2.86,
      maxima_dia: 2.95,
      listada: true,
      fonte: 'mock',
    },
    {
      id: 'RV-003',
      emissor: 'Hapvida Participações',
      cnpj: '05.197.443/0001-38',
      ticker: 'HAPV3',
      tipo_valor_mobiliario: 'Ações',
      tipo_oferta: 'Follow-on',
      setor: 'Saúde',
      coordenador_lider: 'XP Investimentos',
      numero_acoes_ofertadas: 320_000_000,
      preco_minimo: 3.10,
      preco_maximo: 3.80,
      preco_definido: null,
      valor_total_ofertado: 1_104_000_000,
      valor_minimo_aplicacao: 1000,
      data_inicio: dataIsoFutura(0),
      data_fim: dataIsoFutura(10),
      data_liquidacao: dataIsoFutura(14),
      status: 'Em distribuição',
      cotacao_atual: 3.52,
      delta_24h_pct: 0.3,
      volume_dia: 45_700_000,
      market_cap: 24_200_000_000,
      minima_dia: 3.48,
      maxima_dia: 3.59,
      listada: true,
      fonte: 'mock',
    },
    {
      id: 'RV-004',
      emissor: 'Cosan Logística S.A.',
      cnpj: '17.346.997/0001-39',
      ticker: null,
      tipo_valor_mobiliario: 'Ações',
      tipo_oferta: 'IPO',
      setor: 'Logística',
      coordenador_lider: 'BTG Pactual',
      numero_acoes_ofertadas: 100_000_000,
      preco_minimo: 18.00,
      preco_maximo: 23.00,
      preco_definido: null,
      valor_total_ofertado: 2_050_000_000,
      valor_minimo_aplicacao: 5000,
      data_inicio: dataIsoFutura(2),
      data_fim: dataIsoFutura(12),
      data_liquidacao: dataIsoFutura(16),
      status: 'Em análise (Bookbuilding)',
      cotacao_atual: null,
      delta_24h_pct: null,
      volume_dia: null,
      market_cap: null,
      minima_dia: null,
      maxima_dia: null,
      listada: false,
      fonte: 'mock',
    },
    {
      id: 'RV-005',
      emissor: 'Rede D\'Or São Luiz',
      cnpj: '06.047.087/0001-39',
      ticker: 'RDOR3',
      tipo_valor_mobiliario: 'Ações',
      tipo_oferta: 'Follow-on',
      setor: 'Saúde',
      coordenador_lider: 'Bradesco BBI',
      numero_acoes_ofertadas: 80_000_000,
      preco_minimo: 28.00,
      preco_maximo: 32.00,
      preco_definido: 30.00,
      valor_total_ofertado: 2_400_000_000,
      valor_minimo_aplicacao: 1000,
      data_inicio: dataIsoFutura(-7),
      data_fim: dataIsoFutura(-1),
      data_liquidacao: dataIsoFutura(3),
      status: 'Encerrada',
      cotacao_atual: 30.45,
      delta_24h_pct: 1.5,
      volume_dia: 8_900_000,
      market_cap: 67_000_000_000,
      minima_dia: 30.10,
      maxima_dia: 30.78,
      listada: true,
      fonte: 'mock',
    },
    {
      id: 'RV-006',
      emissor: 'NuBank Holdings (BDR)',
      cnpj: '18.236.120/0001-58',
      ticker: 'NUBR33',
      tipo_valor_mobiliario: 'BDR',
      tipo_oferta: 'Listagem BDR',
      setor: 'Serviços Financeiros',
      coordenador_lider: 'BTG Pactual',
      numero_acoes_ofertadas: 50_000_000,
      preco_minimo: 7.50,
      preco_maximo: 9.20,
      preco_definido: null,
      valor_total_ofertado: 420_000_000,
      valor_minimo_aplicacao: 1000,
      data_inicio: dataIsoFutura(-1),
      data_fim: dataIsoFutura(8),
      data_liquidacao: dataIsoFutura(12),
      status: 'Em distribuição',
      cotacao_atual: 8.40,
      delta_24h_pct: 2.1,
      volume_dia: 32_000_000,
      market_cap: 39_500_000_000,
      minima_dia: 8.22,
      maxima_dia: 8.51,
      listada: true,
      fonte: 'mock',
    },
  ];
}

// ============================================================
// RELATÓRIO ANALÍTICO (TAPI: "relatórios analíticos com suporte
// quantitativo e interpretativo")
// ============================================================

export interface FiltrosRelatorio {
  tipo_oferta?: string[];
  distribuidor?: string[];
  indexador?: string;
  incluir_rv?: boolean;
  incluir_rf?: boolean;
}

export interface FonteUtilizada {
  nome: string;
  url: string;
  descricao: string;
  data_coleta: string;
}

export interface PontoCurvaDI {
  contrato: string;
  hoje: number;
  '30d_atras': number;
  '90d_atras': number;
}

// `ConfiancaScore` já é declarado acima (linha 155) — não redeclarar.

export interface AnomalyFlag {
  criterio: string;
  valor: number;
  z_score: number;
  magnitude: 'moderada' | 'forte' | 'extrema';
  confianca: ConfiancaScore;
  explicacao: string;
}

export interface Oportunidade {
  oferta_id: string;
  emissor: string;
  tipo_oferta: string;
  flag: AnomalyFlag;
  score_qualidade: number;
  mediana_tipo: number;
  motivo: 'score_acima_da_mediana' | 'residual_anomalo_explicavel' | 'ambos';
  acionavel: boolean;
  explicacao: string;
}

export interface RelatorioAnalitico {
  id: string;
  gerado_em: string;
  filtros: FiltrosRelatorio;
  resumo_executivo: string;
  termometro: CenarioMacro['termometro'];
  curva_di: PontoCurvaDI[];
  eventos_proximos: EventoMacro[];
  top_ofertas_rf: Oferta[];
  top_ofertas_rv: OfertaRV[];
  anomalias: Anomalia[];
  oportunidades?: Oportunidade[];
  noticias_destaque: Array<{
    titulo: string;
    fonte: string;
    publicada_em: string;
    url: string;
    resumo: string;
    emissores_match: string[];
  }>;
  sintese_executiva: string;
  sintese_fonte: 'groq' | 'deterministico';
  fontes_utilizadas: FonteUtilizada[];
  disclaimer: string;
}

export function gerar_historico_oferta(taxa_atual: number, meses: number = 12) {
  const dados = [];
  let taxa = taxa_atual;
  for (let i = 0; i < meses; i++) {
    const mes = new Date();
    mes.setMonth(mes.getMonth() - (meses - 1) + i);
    const nomeMes = mes.toLocaleString('default', { month: 'short' });
    dados.push({
      mes: `${nomeMes}/${mes.getFullYear().toString().slice(2)}`,
      taxa: Number(taxa.toFixed(2)),
    });
    taxa += (Math.random() - 0.5) * 0.3;
  }
  return dados;
}
