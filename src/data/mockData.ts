// Mock Data for Radar de Decisões de Mercado (TypeScript)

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
      resumo_ia: "Mercado operando com spread favorável para prefixados longos. Projeções indicam controle inflacionário no curto prazo, abrindo janela estatística para alocação em duration moderada."
    },
    trends: [
      {
        icone: "🏦", categoria: "CDBs Prefixados", variacao_48h: +0.45,
        resumo: "Prêmios em alta após dados de emprego focados no setor de serviços.",
        sparkline: [12.0, 12.1, 12.0, 12.2, 12.3, 12.45, 12.45]
      },
      {
        icone: "🌾", categoria: "Agi/LCA", variacao_48h: -0.15,
        resumo: "Oferta abundante comprime spreads no mercado isento.",
        sparkline: [9.5, 9.4, 9.45, 9.3, 9.2, 9.35, 9.35]
      },
      {
        icone: "🏭", categoria: "Debêntures AAA", variacao_48h: +0.20,
        resumo: "Onda de emissões pressiona taxas para prêmios atrativos (IPCA+).",
        sparkline: [6.1, 6.15, 6.2, 6.2, 6.25, 6.3, 6.3]
      },
      {
        icone: "🏠", categoria: "LCI", variacao_48h: 0.05,
        resumo: "Disponibilidade restrita com captações direcionadas e spread estável.",
        sparkline: [10.1, 10.1, 10.2, 10.15, 10.15, 10.1, 10.15]
      }
    ],
    anomalias: [
      { instituicao: "Instituição C", produto: "CDB Pré 2027", taxa_display: "16.1%", descricao: "Taxa 0.8% acima da média dos pares (Campanha agressiva)", severidade: "alto" },
      { instituicao: "Instituição F", produto: "LCI IPCA+", taxa_display: "IPCA + 7.5%", descricao: "Liquidez atípica no secundário puxou spread pra cima", severidade: "medio" },
      { instituicao: "Instituição A", produto: "CRA Pós-Fixado", taxa_display: "128% CDI", descricao: "Oportunidade pontual de emissão corporativa curta", severidade: "baixo" }
    ]
  };
}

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

export interface Oferta {
  id: string;
  instituicao: string;
  produto: string;
  indexador: 'Prefixado' | 'CDI' | 'IPCA+';
  taxa: number;
  unidade: string;
  prazo_dias: number;
  prazo_label: string;
  perfil_risco: "Conservador" | "Moderado" | "Arrojado";
  spread_vs_media: number;
  delta_24h: number;
  score_oportunidade: number;
  veredito: "Quente" | "Morna" | "Fria";
  rating: string;
  validade_horas: number;
}

export function gerar_ofertas_mercado(): Oferta[] {
  const bancos_base = ["Banco Alpha", "Instituição Beta", "Gamma Bank", "Delta Invest", "Banco Ômega", "Master Corp", "CrediMax", "Santander", "Itaú", "Bradesco", "Banco Inter", "Nubank", "BTG Pactual", "XP Investimentos", "Safra", "Caixa", "Banco do Brasil"];
  const bancos = Array.from({length: 45}).map((_, i) => bancos_base[i % bancos_base.length] + (i >= bancos_base.length ? ` ${Math.floor(i/bancos_base.length)}` : ''));
  const produtos = [
    { nome: "CDB", indexador: "Prefixado", min: 12.0, max: 16.5, uni: "%" },
    { nome: "CDB", indexador: "CDI", min: 100, max: 130, uni: "% CDI" },
    { nome: "LCI", indexador: "CDI", min: 88, max: 102, uni: "% CDI" },
    { nome: "LCA", indexador: "CDI", min: 85, max: 100, uni: "% CDI" },
    { nome: "CDB", indexador: "IPCA+", min: 5.5, max: 8.5, uni: "%" },
    { nome: "Debênture", indexador: "IPCA+", min: 6.5, max: 9.5, uni: "%" }
  ];

  const ofertas: Oferta[] = [];
  
  for (let i = 0; i < 342; i++) {
    const b = bancos[Math.floor(Math.random() * bancos.length)];
    const p = produtos[Math.floor(Math.random() * produtos.length)];
    const taxa = p.min + Math.random() * (p.max - p.min);
    
    const isQuente = Math.random() > 0.8;
    const isFria = Math.random() > 0.8;
    const score = isQuente ? Math.floor(Math.random() * 15 + 85) : isFria ? Math.floor(Math.random() * 30 + 20) : Math.floor(Math.random() * 35 + 50);

    ofertas.push({
      id: `OF-${1000 + i}`,
      instituicao: b,
      produto: p.nome,
      indexador: p.indexador as 'Prefixado' | 'CDI' | 'IPCA+',
      taxa: Number(taxa.toFixed(2)),
      unidade: p.uni,
      prazo_dias: [90, 180, 360, 720, 1080][Math.floor(Math.random() * 5)],
      prazo_label: ["3 Meses", "6 Meses", "1 Ano", "2 Anos", "3 Anos"][Math.floor(Math.random() * 5)],
      perfil_risco: score > 80 ? "Arrojado" : score > 50 ? "Moderado" : "Conservador",
      spread_vs_media: Number((Math.random() * 4 - 2).toFixed(2)),
      delta_24h: Number((Math.random() * 1 - 0.5).toFixed(2)),
      score_oportunidade: score,
      veredito: isQuente ? "Quente" : isFria ? "Fria" : "Morna",
      rating: ["AA", "A+", "A", "BBB+", "BBB"][Math.floor(Math.random() * 5)],
      validade_horas: Math.floor(Math.random() * 48 + 12)
    });
  }
  
  // Garantir uma oferta anômala
  ofertas[0] = {
    ...ofertas[0],
    instituicao: "Instituição Master",
    produto: "CDB",
    indexador: "Prefixado",
    taxa: 16.20,
    unidade: "%",
    prazo_label: "3 Anos",
    prazo_dias: 1080,
    perfil_risco: "Arrojado",
    spread_vs_media: 1.45,
    delta_24h: 0.80,
    score_oportunidade: 99,
    veredito: "Quente",
    rating: "A",
  };

  return ofertas.sort((a, b) => b.score_oportunidade - a.score_oportunidade);
}

export function gerar_sintetica_llm(instituicao: string, produto: string, taxa: number, veredito: string) {
  if (veredito === "Quente") {
    return `Oportunidade atípica gerada por janela de captação da ${instituicao}. A taxa de ${taxa} encontra-se 1.2 desvios-padrão acima da média do segmento. Nossa análise de liquidez do emissor (Rating A) não indica prêmio de risco adicional por deterioração de balanço, caracterizando puro prêmio de escassez (direcionamento de funding).`;
  } else if (veredito === "Morna") {
    return `Oferta em linha com o mercado. O prêmio atual da ${instituicao} reflete a precificação padrão da curva forward. Não há distorções claras ou oportunidades de arbitragem nesta emissão específica.`;
  } else {
    return `Cuidado: Custo de oportunidade alto. A taxa ofertada pela ${instituicao} está inferior à curva DI precificada para o mesmo vértice. Esta oferta destrói valor estatístico se comparada aos pares com rating semelhante.`;
  }
}

export function gerar_xai_drivers(taxa_final: number) {
  const diff = taxa_final - 11.20; // 11.20 as base curve
  const rM = Number((diff * 0.4).toFixed(2));
  const rL = Number((diff * 0.35).toFixed(2));
  const rI = Number((diff * 0.25).toFixed(2));
  
  return [
    { fator: "Curva Base (DI Vértice)", impacto: 11.20, tipo: "base" },
    { fator: "Prêmio Risco Macro", impacto: rM, tipo: rM > 0 ? "adicao" : "subtracao" },
    { fator: "Prêmio Liquidez", impacto: rL, tipo: rL > 0 ? "adicao" : "subtracao" },
    { fator: "Spread Institucional", impacto: rI, tipo: rI > 0 ? "adicao" : "subtracao" },
  ];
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
      taxa: Number(taxa.toFixed(2))
    });
    taxa += (Math.random() - 0.5) * 0.3; // Vol de voltar
  }
  return dados;
}
