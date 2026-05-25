"""FastAPI — Agente de Ofertas Primárias.

Endpoints REST + SSE consumidos pelo frontend Next.js.
v0: serve do mock_data; conectores reais entram em v1.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from typing import Literal

# Carrega .env (BRAPI_TOKEN, GROQ_API_KEY, etc.) antes de importar módulos
# que usam env. Idempotente — não sobrescreve env já setado pelo shell.
# Ordem: backend/.env (canônico, mora junto do .env.example) → root/.env.local
# → root/.env. Quem chega primeiro vence (override=False).
try:
    from dotenv import load_dotenv
    _root = Path(__file__).resolve().parent.parent.parent
    _backend = _root / "backend"
    for _path in (_backend / ".env", _root / ".env.local", _root / ".env"):
        if _path.exists():
            load_dotenv(_path, override=False)
except ImportError:
    pass

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.api.demo_mode import fonte_mock_demo, is_demo_mode
from backend.core.scoring import comparar_ofertas as comparar_ofertas_v2
from backend.core.relatorio import gerar_relatorio
from backend.core.mock_data import (
    gerar_cenario_macro,
    gerar_curva_di,
    gerar_historico_oferta_stub,
    gerar_ofertas_mercado,
    gerar_ofertas_rv_mock,
    gerar_sintetica_llm,
    gerar_xai_drivers,
)
from backend.core.models import (
    CenarioMacro,
    ComparacaoScore,
    CoordenadorSindicato,
    Distribuidor,
    EmissaoFII,
    FiltrosRelatorio,
    FonteUtilizada,
    Lastro,
    Noticia,
    Oferta,
    OfertaCVM,
    OfertaRV,
    PontoCurvaDI,
    PosicionamentoCurva,
    PrecoSecundario,
    RelatorioAnalitico,
    TipoOferta,
    TituloTesouro,
    XAIDriver,
)
from backend.core.cvm_to_oferta import mapear_lote as mapear_ofertas_cvm
from backend.core.cvm_to_emissao_fii import (
    mapear_lote as mapear_emissoes_fii,
    perfis_gestora_de,
)
from backend.ingestion.connectors.cvm import (
    fetch_emissoes_fii_cvm,
    fetch_ofertas_cvm,
    fetch_ofertas_rv_cvm,
)
from backend.ingestion.connectors.cvm_fii import InfoMensalFII, fetch_informe_mensal_fii
from backend.ingestion.connectors.secundario import fetch_secundario
from backend.ingestion.connectors.tesouro import fetch_titulos_tesouro
from backend.ingestion.macro.bcb import fetch_macro_snapshot
from backend.ingestion.macro.brapi import (
    fetch_cotacoes_acoes,
    fetch_ibovespa,
    search_ticker_by_name,
)
from backend.ingestion.macro.brapi import to_termometro_overrides as ibov_overrides
from backend.ingestion.macro.calendar import fetch_eventos_proximos
from backend.ingestion.news.collector import fetch_noticias, fontes_disponiveis

# ============================================================
# App
# ============================================================

app = FastAPI(
    title="Agente de Ofertas Primárias — API",
    description="Backend de análise e contextualização de ofertas primárias do mercado brasileiro.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _prewarm_caches() -> None:
    """Pré-aquece caches em thread separada — evita cold start de 50s
    na primeira chamada do `/xai` RV (que depende de `_distribuicoes_rv`
    que faz `fetch_ofertas_rv_cvm` 24m). Sem isto, o frontend abortaria
    em 60s nas primeiras visitas ao Raio-X RV após restart do uvicorn.

    Não bloqueia o boot — fica em background pra `--reload` continuar ágil.
    """
    import threading
    def _warm() -> None:
        try:
            _distribuicoes_rv()  # popula _DIST_RV_CACHE
        except Exception as exc:  # noqa: BLE001
            import logging
            logging.getLogger(__name__).warning("prewarm RV falhou: %s", exc)
    threading.Thread(target=_warm, daemon=True, name="prewarm-rv").start()

# Cache em memória das ofertas RF, com duas variantes (D19 — Elevação a CVM real):
#
# - **Modo normal**: consumo da CVM Resolução 160 real via `fetch_ofertas_cvm()`
#   + `mapear_ofertas_cvm()`. Campos estruturais (emissor, tipo, coordenador,
#   datas, volume, flags) são reais; campos dependentes do prospecto (taxa,
#   indexador, prazo) são marcados `taxa_estimada=True` para a UI exibir selo.
# - **Modo demo** (`DEMO_MODE=1` ou `X-Demo-Mode: 1`): fallback explícito para
#   `gerar_ofertas_mercado(seed=42)` para apresentação offline.
#
# O cache CVM é lazy-built no primeiro acesso e renovado a cada CACHE_TTL_S
# segundos. TTL existe para:
# - Pegar mudanças no R160 ao longo do dia (publica várias vezes)
# - Permitir que fixes de schema/limit do conector apareçam sem precisar
#   reiniciar o backend (a primeira reclamação que motivou D22-polish.11).
# Em modo normal, se a CVM ou o BCB (snapshot macro) falharem, o endpoint
# Screener devolve 503 — sem fallback silencioso.
import time
CACHE_TTL_S = 15 * 60  # 15 minutos

_OFERTAS_CACHE_MOCK: list[Oferta] = []
_OFERTAS_CACHE_CVM: list[Oferta] = []
_OFERTAS_CACHE_CVM_AT: float = 0.0


def _ofertas_mock() -> list[Oferta]:
    global _OFERTAS_CACHE_MOCK
    if not _OFERTAS_CACHE_MOCK:
        _OFERTAS_CACHE_MOCK = gerar_ofertas_mercado(seed=42)
    return _OFERTAS_CACHE_MOCK


def _ofertas_cvm() -> list[Oferta]:
    """Lazy-build do cache de ofertas RF a partir da CVM real.

    Retorna `[]` se BCB (snapshot macro) ou CVM indisponíveis — caller
    decide entre 503 e fallback de demo.
    """
    global _OFERTAS_CACHE_CVM, _OFERTAS_CACHE_CVM_AT
    if _OFERTAS_CACHE_CVM and (time.time() - _OFERTAS_CACHE_CVM_AT) < CACHE_TTL_S:
        return _OFERTAS_CACHE_CVM
    try:
        snap = fetch_macro_snapshot()
        if snap is None:
            return []
        cvm_list = fetch_ofertas_cvm(
            apenas_em_distribuicao=True,
            apenas_primaria=True,
            apenas_escopo=True,
            # D22-polish.5: universo real RF em distribuição (no escopo CRI/CRA/
            # Debêntures/LF, sem FIDC) está em ~230 ofertas após filtro por
            # status. Limit=500 comporta com folga; mapper descarta FIDC/NC
            # naturalmente.
            limit=500,
        )
        if not cvm_list:
            return []
        # D22-polish.9 — enriquece cada OfertaCVM com setor via BrasilAPI/CNAE.
        # D22-polish.13 — paralelizado com ThreadPoolExecutor (16 workers) +
        # timeout global de 10s. Primeira run com cache CNPJ vazio era ~80s
        # sequencial (200 ofertas × 0.4s) e estourava o timeout de 15s do
        # frontend no /relatorio. Agora cabe em ~5-10s; o que não responder
        # a tempo fica sem setor (oferta sai sem rótulo, batch não trava).
        # Cache em disco TTL 30d amortiza para chamadas subsequentes.
        from backend.ingestion.connectors.cnpj import fetch_setor
        from concurrent.futures import ThreadPoolExecutor, TimeoutError as _Timeout
        alvos = [o for o in cvm_list if o.cnpj_emissor and o.setor is None]
        if alvos:
            with ThreadPoolExecutor(max_workers=16) as pool:
                futuros = {pool.submit(fetch_setor, o.cnpj_emissor): o for o in alvos}
                deadline = time.time() + 10.0  # budget total
                for fut, o in futuros.items():
                    restante = max(0.5, deadline - time.time())
                    try:
                        setor, desc = fut.result(timeout=restante)
                        if setor or desc:
                            o.setor = setor
                            o.cnae_descricao = desc
                    except (_Timeout, Exception):  # noqa: BLE001
                        # Sem setor → oferta segue normal, sem pílula na UI.
                        pass
        # D22h — Sessão SQLite passada ao mapper: quando há extração 'OK' do
        # prospecto (D22g) para o numero_requerimento, a Oferta sai com taxa
        # real + taxa_estimada=False. Sem registro → estimativa do D19.
        from backend.data.database import sessao
        from backend.data.repos import RepoProspectoExtracao
        try:
            with sessao() as s:
                repo = RepoProspectoExtracao(s)
                mapped = mapear_ofertas_cvm(cvm_list, snap, repo_ext=repo)
        except Exception as exc:  # noqa: BLE001
            # DB indisponível (file lock, schema fora de sync) — degrada para
            # estimativa silenciosamente. Política sem-mock: nunca derruba o
            # screener por causa do pipeline opcional.
            import logging
            logging.getLogger(__name__).warning(
                "cvm_to_oferta: extrações indisponíveis (%s); usando estimativa.", exc,
            )
            mapped = mapear_ofertas_cvm(cvm_list, snap)
        if mapped:
            _OFERTAS_CACHE_CVM = mapped
            _OFERTAS_CACHE_CVM_AT = time.time()
        return mapped
    except Exception as exc:  # noqa: BLE001
        # Connector já loga detalhes; aqui só registramos o efeito.
        import logging
        logging.getLogger(__name__).warning("CVM screener: falhou (%s)", exc)
        return []


def _ofertas(*, demo: bool = False) -> list[Oferta]:
    """Lista de ofertas RF para Screener e endpoints derivados.

    Em modo normal: CVM Resolução 160 real (taxa estimada).
    Em modo demo: fixture curada com taxas realistas.
    """
    if demo:
        return _ofertas_mock()
    return _ofertas_cvm()


def _achar_oferta(oferta_id: str, *, demo: bool = False) -> Oferta:
    for o in _ofertas(demo=demo):
        if o.id == oferta_id:
            return o
    raise HTTPException(status_code=404, detail=f"Oferta '{oferta_id}' não encontrada.")


# ============================================================
# Cache de emissões primárias de FII (CVM R160 Anexo C + Informe Mensal).
#
# Diferente do screener RF, aqui o `_ofertas_fii_cvm` carrega DOIS datasets:
# - R160 (já cacheado em `fetch_emissoes_fii_cvm` via `fetch_ofertas_cvm`),
#   slice de Cotas de FII / Cotas de FIAGRO-FII.
# - Informe Mensal Estruturado (CVM dados abertos) com VP/taxa_adm/segmento
#   para FIIs já listados — usado para enriquecer emissões subsequentes.
#
# Distribuições do scoring (`volume_fii_24m`, `taxa_adm_fii_ativos`,
# `gestora_perfis_36m`) são derivadas localmente em vez de viver no scoring:
# o motor consome o que estiver disponível e marca confiança proporcional ao N.
# ============================================================
_EMISSOES_FII_CACHE_CVM: list[EmissaoFII] = []
_EMISSOES_FII_CACHE_CVM_AT: float = 0.0
_INFO_FII_CACHE: InfoMensalFII | None = None
_INFO_FII_CACHE_AT: float = 0.0


def _info_mensal_fii() -> InfoMensalFII:
    global _INFO_FII_CACHE, _INFO_FII_CACHE_AT
    if _INFO_FII_CACHE is not None and (time.time() - _INFO_FII_CACHE_AT) < CACHE_TTL_S:
        return _INFO_FII_CACHE
    _INFO_FII_CACHE = fetch_informe_mensal_fii()
    _INFO_FII_CACHE_AT = time.time()
    return _INFO_FII_CACHE


def _emissoes_fii_cvm() -> list[EmissaoFII]:
    """Lazy-build do cache de emissões primárias de FII a partir do R160.

    Em caso de falha do R160 retorna `[]`. O informe mensal é best-effort:
    se cair, emissões saem sem VP/taxa adm (scoring degrada `confianca` em
    `_criterio_taxa_adm_fii` e `_criterio_premio_vp_fii` por construção).
    """
    global _EMISSOES_FII_CACHE_CVM, _EMISSOES_FII_CACHE_CVM_AT
    if _EMISSOES_FII_CACHE_CVM and (time.time() - _EMISSOES_FII_CACHE_CVM_AT) < CACHE_TTL_S:
        return _EMISSOES_FII_CACHE_CVM
    try:
        # D22-polish.5: o universo CVM em distribuição é ~200 emissões FII
        # (vs ~30 RF). Limit=100 cortava arbitrariamente. 300 cobre o estado
        # vivo com folga e mantém latência aceitável (R160 é cacheado).
        cvm_list = fetch_emissoes_fii_cvm(apenas_em_distribuicao=True, limit=300)
        if not cvm_list:
            return []
        mapped = mapear_emissoes_fii(cvm_list, info_mensal=_info_mensal_fii())
        if mapped:
            _EMISSOES_FII_CACHE_CVM = mapped
            _EMISSOES_FII_CACHE_CVM_AT = time.time()
        return mapped
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).warning("CVM emissões FII: falhou (%s)", exc)
        return []


def _emissoes_fii(*, demo: bool = False) -> list[EmissaoFII]:
    """Lista de emissões primárias de FII para Screener e compare.

    Sem fixture específica em `mock_data.py` ainda — em modo demo, devolve
    a mesma lista CVM (já é fonte estável). Se preciso, criar
    `gerar_emissoes_fii_mock()` no futuro.
    """
    return _emissoes_fii_cvm()


def _achar_emissao_fii(emissao_id: str, *, demo: bool = False) -> EmissaoFII:
    for e in _emissoes_fii(demo=demo):
        if e.id == emissao_id:
            return e
    raise HTTPException(
        status_code=404, detail=f"Emissão FII '{emissao_id}' não encontrada."
    )


def _distribuicoes_fii(emissoes: list[EmissaoFII], info: InfoMensalFII) -> dict:
    """Distribuições derivadas localmente para alimentar o scoring v2.

    - `volume_fii_24m`: volumes do lote atual do R160 (~últimos meses,
      janela viva — degradação consciente quando N pequeno).
    - `taxa_adm_fii_ativos`: distribuição da taxa de adm do universo FII
      ativo via informe mensal.
    - `gestora_perfis_36m`: perfil agregado por gestora (volume + n_emissões)
      a partir do mesmo lote. Sem dataset histórico 36m no v0 — `confianca`
      cai pra `media`/`baixa` automaticamente em `_criterio_gestora_fii`.
    """
    vol_dist = sorted([e.volume_total for e in emissoes if e.volume_total])
    return {
        "volume_fii_24m": vol_dist,
        "taxa_adm_fii_ativos": info.taxas_adm_anuais(),
        "gestora_perfis_36m": perfis_gestora_de(emissoes),
    }


# ============================================================
# Health
# ============================================================

@app.get("/")
def health_check():
    return {"status": "ok", "service": "agente-ofertas-primarias", "version": app.version}


# ============================================================
# Insights macro (Dashboard)
# ============================================================

class InsightsResponse(BaseModel):
    cenario: CenarioMacro
    curva_di: list[PontoCurvaDI]
    fonte_macro: Literal["bcb_real", "mock_demo"]


@app.get("/api/v1/market/insights", response_model=InsightsResponse, response_model_by_alias=True)
def get_insights(request: Request):
    """Snapshot macro + curva DI para o Dashboard.

    Hidrata o termômetro com fontes reais:
    - BCB SGS: SELIC, IPCA 12m, dólar PTAX, projeções Focus
    - BRAPI: Ibovespa (close + delta) — benchmark de mercado

    Modo normal (DEMO_MODE=0): se BCB falhar, retorna 503.
    Modo demo (DEMO_MODE=1 ou X-Demo-Mode: 1): cai para `gerar_cenario_macro`
    com `fonte_macro="mock_demo"` para a UI sinalizar.
    """
    demo = is_demo_mode(request)
    overrides: dict = {}

    snap = fetch_macro_snapshot()
    if snap is not None:
        overrides.update(snap.to_termometro_overrides())
    elif not demo:
        raise HTTPException(
            status_code=503,
            detail={
                "erro": "BCB SGS indisponível",
                "fonte_indisponivel": "bcb",
                "dica": "Tente novamente em alguns minutos. Para demo offline, ative DEMO_MODE=1.",
            },
        )

    cot_ibov = fetch_ibovespa()
    if cot_ibov is not None:
        overrides.update(ibov_overrides(cot_ibov))

    cenario = gerar_cenario_macro()
    if overrides:
        cenario = cenario.model_copy(
            update={"termometro": cenario.termometro.model_copy(update=overrides)}
        )

    # D9-D10: calendário macro real (COPOM/IPCA/Tesouro). Best-effort, não 503:
    # se as 3 fontes caírem mantemos `eventos_proximos` do mock como contexto.
    if not demo:
        eventos_reais = fetch_eventos_proximos(dias=45)
        if eventos_reais:
            cenario = cenario.model_copy(update={"eventos_proximos": eventos_reais})

    # Resumo do termômetro derivado de curva DI viva + macro real (substitui
    # comentário mock fixo "Curva DI sinaliza expectativa de manutenção...").
    curva_viva = _curva_di_viva()
    if not demo and snap is not None:
        cenario = cenario.model_copy(update={
            "termometro": cenario.termometro.model_copy(update={
                "resumo_ia": _resumo_termometro_dinamico(snap, curva_viva),
            }),
        })

    fonte: Literal["bcb_real", "mock_demo"] = "bcb_real" if snap is not None else "mock_demo"
    return InsightsResponse(cenario=cenario, curva_di=curva_viva, fonte_macro=fonte)


# ============================================================
# Screener
# ============================================================

@app.get("/api/v1/market/screener", response_model=list[Oferta])
def get_screener(
    request: Request,
    tipo: list[TipoOferta] | None = Query(default=None),
    distribuidor: list[Distribuidor] | None = Query(default=None),
    indexador: str | None = Query(default=None),
    prazo_min_meses: int | None = Query(default=None, ge=1),
    prazo_max_meses: int | None = Query(default=None, ge=1),
    apenas_janela_aberta: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
):
    """Lista ofertas primárias RF com filtros.

    **D19 — Elevação a CVM real (18/05/2026)**: em modo normal o endpoint
    consome a **CVM Resolução 160** diretamente (cache 24h via
    `fetch_ofertas_cvm`). Campos estruturais (emissor, tipo, coordenador
    líder, datas, volume, flags `incentivada`/`sustentável`) são reais;
    taxa, indexador e prazo vêm de **heurística tipada** sobre macro real
    (`MacroSnapshotBCB`) e o objeto sai com `taxa_estimada=True` — a UI
    renderiza selo "Taxa estimada — ver prospecto" e o Raio-X degrada a
    confiança final do waterfall para `baixa`.

    Modo normal: **503** se CVM ou BCB indisponíveis (sem fallback silencioso).
    Modo demo (`DEMO_MODE=1` ou `X-Demo-Mode: 1`): cai para
    `gerar_ofertas_mercado(seed=42)` (fixture curada com taxas realistas).

    Diferencial 3 (Janela Inteligente) exposto via `apenas_janela_aberta`
    e ordenação por `urgency_score`.
    """
    from datetime import date as _date

    demo = is_demo_mode(request)
    ofertas_all = _ofertas(demo=demo)
    if not ofertas_all and not demo:
        raise HTTPException(
            status_code=503,
            detail={
                "erro": "CVM Resolução 160 ou BCB indisponíveis — o Screener depende dos dois",
                "fonte_indisponivel": "cvm",
                "dica": "Tente novamente em alguns minutos. Para demo offline, ative DEMO_MODE=1.",
            },
        )

    resultado = list(ofertas_all)

    if tipo:
        resultado = [o for o in resultado if o.tipo in tipo]
    if distribuidor:
        resultado = [
            o for o in resultado if any(d in o.distribuidor for d in distribuidor)
        ]
    if indexador:
        resultado = [o for o in resultado if o.indexador == indexador]
    if prazo_min_meses is not None:
        resultado = [o for o in resultado if o.prazo_meses >= prazo_min_meses]
    if prazo_max_meses is not None:
        resultado = [o for o in resultado if o.prazo_meses <= prazo_max_meses]
    if apenas_janela_aberta:
        hoje = _date.today()
        resultado = [o for o in resultado if o.janela_inicio <= hoje <= o.janela_fim]

    return resultado[:limit]


# ============================================================
# Oferta individual
# ============================================================

@app.get("/api/v1/offer/{oferta_id}", response_model=Oferta)
def get_oferta(oferta_id: str, request: Request):
    """Detalhe de uma oferta primária RF.

    Em modo normal: oferta vem do cache CVM real (taxa estimada — ver `/screener`).
    Em modo demo: fixture curada com `seed=42`.
    """
    return _achar_oferta(oferta_id, demo=is_demo_mode(request))


# ============================================================
# Raio-X — XAI (Diferencial 4)
# ============================================================

class XAIResponse(BaseModel):
    oferta_id: str
    sintetica_llm: str
    drivers: list[XAIDriver]
    historico_12m: list[dict]
    fonte_sintese: Literal["groq", "mock_demo"]
    # D14 — coordenador líder + sindicato exibidos no Raio-X (None se ausente)
    coordenadores: CoordenadorSindicato | None = None
    # R2-pos — posicionamento da oferta na curva DI (substitui histórico stub
    # em ofertas primárias CVM, que não têm secundário ainda).
    posicionamento_curva: PosicionamentoCurva | None = None


PROMPT_SINTESE_RAIOX = """Você é um analista do mercado de capitais brasileiro descrevendo a \
oportunidade de uma oferta primária de renda fixa para um relatório de raio-X.

Escreva 2-3 frases em português brasileiro, técnico mas acessível, sobre por que esta \
oferta merece atenção. Use APENAS os dados abaixo. Não invente números.

# Oferta
Emissor: {emissor}
Indexador: {indexador}
Taxa: {taxa:.2f}{unidade}
Prazo: {prazo}
Rating: {rating}
Veredito do screener: {veredito}
Prêmio sobre secundário: {premio_bps} bps

# Síntese (2-3 frases):"""


# R2-pos — Posicionamento da oferta na curva DI ============================

# Códigos B3 de mês (DI1<letra><ano2dig>) — F=Jan, G=Fev, ..., Z=Dez.
_DI_MES = {"F": 1, "G": 2, "H": 3, "J": 4, "K": 5, "M": 6,
           "N": 7, "Q": 8, "U": 9, "V": 10, "X": 11, "Z": 12}


def _vertice_em_anos(contrato: str, hoje: date) -> float:
    """Converte 'DI1F26' (1° dia útil fev/2026) em vértice em anos a partir de hoje.
    Retorna 0.0 quando o contrato já venceu (será descartado a montante)."""
    if len(contrato) < 6 or not contrato.startswith("DI1"):
        return 0.0
    mes = _DI_MES.get(contrato[3])
    if mes is None:
        return 0.0
    try:
        ano = 2000 + int(contrato[4:6])
    except ValueError:
        return 0.0
    venc = date(ano, mes, 1)
    diff_anos = (venc - hoje).days / 365.25
    return max(0.0, diff_anos)


def _taxa_nominal_equivalente(oferta: Oferta, snap) -> float:  # snap: MacroSnapshotBCB
    """Normaliza taxa+unidade+indexador da oferta em taxa nominal anual (% a.a.).

    - `% CDI`: taxa/100 * cdi  (130% CDI em CDI 14.4% → 18.72%)
    - `pp`   : cdi + taxa     (CDI + 1.85pp em CDI 14.4% → 16.25%)
    - `%`    : IPCA+ → ipca + taxa; Prefixado/Selic → taxa direta.
    """
    u = (oferta.unidade or "").strip()
    if u in ("% CDI", "%CDI"):
        return round(snap.cdi_anualizado * oferta.taxa / 100.0, 2)
    if u == "pp":
        return round(snap.cdi_anualizado + oferta.taxa, 2)
    if u == "%" and oferta.indexador == "IPCA+":
        return round(snap.ipca_12m + oferta.taxa, 2)
    return round(float(oferta.taxa), 2)


def _resumo_termometro_dinamico(snap, pontos_curva: list[PontoCurvaDI]) -> str:
    """Gera texto do termômetro a partir de dados reais (sem mock literal).

    Lê o slope da curva DI (curtas vs longas) + IPCA atual vs projeção pra
    classificar o ambiente em uma de 3 narrativas curtas:
      - invertida (queda esperada) → janela favorável a IPCA+ longo / prefixado
      - flat → manutenção precificada
      - inclinada (alta esperada) → preferir CDI / pós-fixados
    """
    if not pontos_curva or snap is None:
        return (
            "Cenário macro em atualização — curva DI ou snapshot BCB indisponível "
            "no momento da geração."
        )
    pts = sorted(pontos_curva, key=lambda p: _vertice_em_anos(p.contrato, date.today()))
    curto = pts[0].hoje
    longo = pts[-1].hoje
    slope_pp = round(longo - curto, 2)

    ipca_proj = snap.ipca_proj_12m if snap.ipca_proj_12m is not None else snap.ipca_12m
    delta_ipca = snap.ipca_12m - ipca_proj
    if abs(delta_ipca) < 0.10:
        ipca_dir = "alinhado à projeção Focus"
    elif delta_ipca < 0:
        ipca_dir = "abaixo da projeção Focus"
    else:
        ipca_dir = "acima da projeção Focus"

    if slope_pp <= -0.30:
        forma = (
            f"Curva DI invertida ({curto:.2f}% no curto → {longo:.2f}% no longo, "
            f"slope {slope_pp:+.2f}pp) — mercado precifica corte da SELIC nos "
            "próximos anos. Janela favorável para travar yields longos via "
            "IPCA+ ou prefixados."
        )
    elif slope_pp >= 0.30:
        forma = (
            f"Curva DI inclinada ({curto:.2f}% no curto → {longo:.2f}% no longo, "
            f"slope {slope_pp:+.2f}pp) — mercado precifica alta da SELIC. "
            "Preferência por pós-fixados (% CDI) na ponta curta."
        )
    else:
        forma = (
            f"Curva DI praticamente flat (slope {slope_pp:+.2f}pp) — mercado precifica "
            "manutenção da SELIC. Diferencial mais relevante vem do prêmio de crédito "
            "do papel que do indexador."
        )
    return f"{forma} IPCA 12m em {snap.ipca_12m:.2f}% ({ipca_dir} de {ipca_proj:.2f}%)."


def _curva_di_viva() -> list[PontoCurvaDI]:
    """Mesma curva fixture, filtrando vértices já vencidos relativos a hoje.

    Usada por /insights e /relatorio pra não exibir DI1F25, DI1J25, DI1F26 etc.
    quando esses contratos já viraram passado. Filtro idêntico ao do
    posicionamento_curva (R2-pos) — mantém coerência visual nas duas telas.
    """
    hoje = date.today()
    return [p for p in gerar_curva_di() if _vertice_em_anos(p.contrato, hoje) > 0]


def _montar_posicionamento_curva(oferta: Oferta, snap) -> PosicionamentoCurva | None:
    if not oferta.prazo_meses or oferta.prazo_meses <= 0:
        return None
    hoje = date.today()
    pontos = _curva_di_viva()  # filtra vértices vencidos (v1: B3 ETTJ real)
    pontos_validos = []
    for p in pontos:
        v = _vertice_em_anos(p.contrato, hoje)
        if v <= 0:
            continue  # vencido — descarta
        pontos_validos.append({
            "contrato": p.contrato,
            "vertice_anos": round(v, 2),
            "taxa_di": p.hoje,
        })
    if not pontos_validos:
        return None
    pontos_validos.sort(key=lambda x: x["vertice_anos"])

    vertice_oferta = round(oferta.prazo_meses / 12.0, 2)
    taxa_nominal = _taxa_nominal_equivalente(oferta, snap)
    extrapolado = vertice_oferta > pontos_validos[-1]["vertice_anos"]

    return PosicionamentoCurva(
        pontos_curva=pontos_validos,
        oferta_vertice_anos=vertice_oferta,
        oferta_taxa_nominal=taxa_nominal,
        oferta_taxa_label=f"{oferta.indexador} {oferta.taxa}{oferta.unidade}",
        cdi_atual=round(snap.cdi_anualizado, 2),
        ipca_12m=round(snap.ipca_12m, 2),
        extrapolado=extrapolado,
    )


@app.get("/api/v1/offer/{oferta_id}/xai", response_model=XAIResponse)
def get_xai(oferta_id: str, request: Request):
    """Decomposição waterfall + síntese textual + histórico 12m.

    Drivers numéricos vêm de `xai_explainer.explain_oferta_rf_com_sentiment`:
    curva DI base (BCB), prêmio prazo, prêmio crédito por rating,
    sentiment 30d agregado das notícias do emissor (best-effort via
    Ollama, omitido se ausente) e residual emissor-específico.
    Política v4: nenhum valor numérico vem do LLM.

    Síntese textual (campo `sintetica_llm`) é o output livre do LLM (Groq).

    Modo normal: 503 se BCB **ou** LLM indisponível (macro real
    é insumo dos drivers; síntese livre exige LLM).
    Modo demo: cai para drivers do `mock_data` + síntese determinística
    com `fonte_sintese="mock_demo"`.
    """
    from backend.ml.llm_client import LLMUnavailable, generate as llm_generate
    from backend.ml.xai_explainer import explain_oferta_rf_com_sentiment

    demo = is_demo_mode(request)
    oferta = _achar_oferta(oferta_id, demo=demo)

    snap = fetch_macro_snapshot()
    if snap is None and not demo:
        raise HTTPException(
            status_code=503,
            detail={
                "erro": "BCB SGS indisponível — drivers do XAI requerem curva DI real",
                "fonte_indisponivel": "bcb",
                "dica": "Tente novamente em alguns minutos. Para demo offline, ative DEMO_MODE=1.",
            },
        )

    if snap is not None:
        drivers = explain_oferta_rf_com_sentiment(
            oferta,
            cdi_anual=snap.cdi_anualizado,
            ipca_anual=snap.ipca_12m,
        )
    else:
        drivers = gerar_xai_drivers(oferta.taxa)

    prompt = PROMPT_SINTESE_RAIOX.format(
        emissor=oferta.emissor,
        indexador=oferta.indexador,
        taxa=oferta.taxa,
        unidade=oferta.unidade,
        prazo=oferta.prazo_label,
        rating=oferta.rating,
        veredito=oferta.veredito,
        premio_bps=oferta.premio_bps if oferta.premio_bps is not None else "n/a",
    )

    fonte: Literal["groq", "mock_demo"]
    try:
        sintetica = llm_generate(prompt)
        fonte = "groq"
    except LLMUnavailable as exc:
        if not demo:
            raise HTTPException(
                status_code=503,
                detail={
                    "erro": "LLM (Groq) indisponível — síntese do raio-X exige LLM",
                    "fonte_indisponivel": "groq",
                    "dica": "Verifique GROQ_API_KEY no backend/.env ou ative DEMO_MODE=1.",
                },
            ) from exc
        sintetica = gerar_sintetica_llm(oferta.emissor, oferta.taxa, oferta.veredito)
        fonte = fonte_mock_demo()  # type: ignore[assignment]

    # Oferta primária CVM R160 (id `CVM-*`) acabou de ser registrada — não tem
    # histórico secundário ainda. Mesmo gate da RV (linha 1247). Frontend
    # mostra empty state explicando "histórico disponível após circulação".
    # Demo mock segue gerando série sintética pra ilustrar o componente.
    historico = [] if oferta.id.startswith("CVM-") else gerar_historico_oferta_stub(oferta.taxa, meses=12)

    # R2-pos — posicionamento na curva DI (alternativa ao stub histórico para
    # ofertas primárias CVM). Cada oferta cai num vértice diferente por prazo,
    # gerando visualização única + spread implícito vs DI no vértice equivalente.
    posicionamento = _montar_posicionamento_curva(oferta, snap) if snap is not None else None

    return XAIResponse(
        oferta_id=oferta.id,
        sintetica_llm=sintetica,
        drivers=drivers,
        historico_12m=historico,
        fonte_sintese=fonte,
        coordenadores=oferta.coordenadores,
        posicionamento_curva=posicionamento,
    )


# ============================================================
# Lastro (Diferencial 1) — apenas CRI/CRA
# ============================================================

@app.get("/api/v1/offer/{oferta_id}/lastro", response_model=Lastro)
def get_lastro(oferta_id: str, request: Request):
    oferta = _achar_oferta(oferta_id, demo=is_demo_mode(request))
    if oferta.lastro is None:
        raise HTTPException(
            status_code=404,
            detail=f"Oferta {oferta.tipo} não tem lastro (Lastro Decoder aplicável apenas a CRI/CRA).",
        )
    return oferta.lastro


# ============================================================
# Primário ↔ Secundário (Diferencial 2)
# ============================================================

class PrimarioSecundarioResponse(BaseModel):
    oferta_id: str
    taxa_primario: float
    taxa_secundario: float | None
    premio_bps: int | None
    interpretacao: Literal[
        "agio_significativo", "agio_moderado", "alinhado", "desconto_moderado", "desconto_significativo", "sem_referencia"
    ]


@app.get("/api/v1/offer/{oferta_id}/primario-secundario", response_model=PrimarioSecundarioResponse)
def get_primario_secundario(oferta_id: str, request: Request):
    oferta = _achar_oferta(oferta_id, demo=is_demo_mode(request))
    bps = oferta.premio_bps
    if bps is None:
        interpretacao = "sem_referencia"
    elif bps >= 30:
        interpretacao = "agio_significativo"
    elif bps >= 10:
        interpretacao = "agio_moderado"
    elif bps > -10:
        interpretacao = "alinhado"
    elif bps > -30:
        interpretacao = "desconto_moderado"
    else:
        interpretacao = "desconto_significativo"

    return PrimarioSecundarioResponse(
        oferta_id=oferta.id,
        taxa_primario=oferta.taxa,
        taxa_secundario=oferta.taxa_secundario,
        premio_bps=bps,
        interpretacao=interpretacao,
    )


# ============================================================
# Mercado Secundário (ANBIMA público — Diferencial 2 com dados reais)
# ============================================================

class SecundarioResponse(BaseModel):
    precos: list[PrecoSecundario]
    total: int
    data_referencia: date | None
    fonte: Literal["anbima_publico", "vazio"]


@app.get("/api/v1/market/secundario", response_model=SecundarioResponse)
def get_secundario(
    emissor: str | None = Query(default=None),
    com_taxa_indicativa: bool = Query(default=True),
    limit: int = Query(default=100, ge=1, le=500),
):
    """Cotações do secundário ANBIMA (debêntures, letras, CRA com taxa indicativa).

    Fonte pública (sem auth) — Diferencial 2 (Primário ↔ Secundário) com dados reais.
    Cache de 24h por data; busca retroativa até 7 dias se o dia atual não foi publicado.
    """
    precos, data_ref = fetch_secundario(
        emissor_contains=emissor,
        com_taxa_indicativa=com_taxa_indicativa,
        limit=limit,
    )
    return SecundarioResponse(
        precos=precos,
        total=len(precos),
        data_referencia=data_ref,
        fonte="anbima_publico" if precos else "vazio",
    )


# ============================================================
# CVM — Ofertas Primárias Reais (Resolução 160)
# ============================================================

class OfertasCVMResponse(BaseModel):
    ofertas: list[OfertaCVM]
    total: int
    fonte: Literal["cvm_real", "vazio"]


@app.get("/api/v1/market/cvm/ofertas", response_model=OfertasCVMResponse)
def get_ofertas_cvm(
    apenas_em_distribuicao: bool = Query(default=True),
    apenas_primaria: bool = Query(default=True),
    apenas_escopo: bool = Query(default=True),
    distribuidor_lider: str | None = Query(default=None, description="Substring no Nome_Lider (ex: BTG, XP, Itaú)"),
    limit: int = Query(default=50, ge=1, le=500),
):
    """Ofertas primárias **reais** registradas na CVM sob Resolução 160.

    Cobre: Debêntures, CRI, CRA, Cotas de FIDC, Notas Comerciais, Letras Financeiras.
    Dados oficiais e atualizados diariamente. Cache 24h em disco.

    NÃO inclui taxa/indexador (vêm do prospecto, não da CVM). Cruzamento
    com pricing ANBIMA entra em v1.
    """
    ofertas = fetch_ofertas_cvm(
        apenas_em_distribuicao=apenas_em_distribuicao,
        apenas_primaria=apenas_primaria,
        apenas_escopo=apenas_escopo,
        distribuidor_lider=distribuidor_lider,
        limit=limit,
    )
    return OfertasCVMResponse(
        ofertas=ofertas,
        total=len(ofertas),
        fonte="cvm_real" if ofertas else "vazio",
    )


# ============================================================
# Notícias RSS (Diferencial 5, fonte real — sem RAG ainda)
# ============================================================

class NoticiasResponse(BaseModel):
    noticias: list[Noticia]
    total: int
    fontes: list[str]


@app.get("/api/v1/news", response_model=NoticiasResponse)
def get_noticias(
    emissor: str | None = Query(default=None, description="Filtra notícias que mencionam este emissor (substring case-insensitive)"),
    apenas_com_match: bool = Query(default=False, description="Apenas notícias com pelo menos um emissor tracked"),
    com_sentiment: bool = Query(default=False, description="Enriquece cada notícia com score qualitativo de sentiment [-1,+1] via Ollama (best-effort: itens com falha ficam com sentiment=None)"),
    limit: int = Query(default=20, ge=1, le=100),
):
    """Notícias agregadas dos feeds RSS (G1 Economia, InfoMoney, Brazil Journal).

    Diferencial 5 — versão sem RAG. Em v1, indexação em pgvector
    + busca semântica entra aqui.

    `com_sentiment=true` aciona scoring qualitativo via Ollama
    (cache LRU por URL). Off por default porque cold-call de N
    notícias pode levar dezenas de segundos.
    """
    noticias = fetch_noticias(emissor=emissor, apenas_com_match=apenas_com_match, limit=limit)
    if com_sentiment and noticias:
        from backend.ml.sentiment_analyzer import enriquecer_noticias
        noticias = enriquecer_noticias(noticias)
    return NoticiasResponse(noticias=noticias, total=len(noticias), fontes=fontes_disponiveis())


# ============================================================
# Tesouro Direto (fonte real)
# ============================================================

class TesouroResponse(BaseModel):
    titulos: list[TituloTesouro]
    total: int
    fonte: Literal["tesouro_real", "vazio"]


@app.get("/api/v1/macro/tesouro", response_model=TesouroResponse)
def get_tesouro(apenas_em_oferta: bool = Query(default=True)):
    """Lista de títulos do Tesouro Direto com taxas e PUs reais.

    Fonte: Tesouro Transparente (open data, sem auth). Cache 24h em disco.
    Em caso de falha de rede, devolve lista vazia (chamador trata).
    """
    titulos = fetch_titulos_tesouro(apenas_em_oferta=apenas_em_oferta)
    return TesouroResponse(
        titulos=titulos,
        total=len(titulos),
        fonte="tesouro_real" if titulos else "vazio",
    )


# ============================================================
# Renda Variável (escopo: "renda fixa e renda variável")
# ============================================================

class OfertasRVResponse(BaseModel):
    ofertas: list[OfertaRV]
    total: int
    fonte: Literal["cvm_real", "mock_demo"]


def _resolver_tickers_via_search(ofertas: list[OfertaRV]) -> list[OfertaRV]:
    """Resolve ticker por nome do emissor via BRAPI search.

    Histórico: na entrega D22d-rv, esta função era a SOURCE OF TRUTH de
    IPO×Follow-on. D22-polish.10 (BRAPI no paywall pra ilíquidos) moveu a
    classificação para `cad_cia_aberta` (cadastro CVM). Aqui só
    enriquecemos com ticker quando o search responde — `tipo_oferta` já
    veio classificado do mapper, não sobrescrevemos.

    Buscas em paralelo (até 8 workers). Cache TTL 6h amortiza.
    """
    alvos = [
        (i, o) for i, o in enumerate(ofertas)
        if o.ticker is None and o.tipo_oferta != "Listagem BDR"
    ]
    if not alvos:
        return ofertas

    tickers: dict[int, str | None] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futuros = {pool.submit(search_ticker_by_name, o.emissor): i for i, o in alvos}
        for fut in as_completed(futuros):
            tickers[futuros[fut]] = fut.result()

    resolvidas: list[OfertaRV] = []
    for i, o in enumerate(ofertas):
        t = tickers.get(i)
        if t is None:
            resolvidas.append(o)
        else:
            # `listada=True` quando achamos ticker; tipo_oferta preserva.
            resolvidas.append(o.model_copy(update={
                "ticker": t,
                "listada": True,
            }))
    return resolvidas


def _enriquecer_com_cnae(ofertas: list[OfertaRV]) -> list[OfertaRV]:
    """Preenche `setor` + `cnae_descricao` via BrasilAPI/CNAE quando faltam.

    Reusa `connectors/cnpj.fetch_setor` (cache TTL 30d em disco, polish.9).
    Roda paralelo (16 workers, budget 6s); ofertas que não voltarem a tempo
    seguem sem setor — não bloqueia o listing.

    Antes (polish.10) setor RV só aparecia quando BRAPI devolvia ticker +
    payload com setor — cobertura ~50% e zero para ofertas pré-listagem.
    Com CNAE pega ~100% das ofertas que têm CNPJ no R160.
    """
    from backend.ingestion.connectors.cnpj import fetch_setor

    alvos = [
        (i, o) for i, o in enumerate(ofertas)
        if o.cnpj and (o.setor is None or o.cnae_descricao is None)
    ]
    if not alvos:
        return ofertas

    resolvidos: dict[int, tuple[str | None, str | None]] = {}
    with ThreadPoolExecutor(max_workers=16) as pool:
        futuros = {pool.submit(fetch_setor, o.cnpj): i for i, o in alvos}
        deadline = time.time() + 6.0
        for fut in as_completed(futuros):
            i = futuros[fut]
            restante = max(0.2, deadline - time.time())
            try:
                resolvidos[i] = fut.result(timeout=restante)
            except Exception:  # noqa: BLE001 — degradação consciente
                resolvidos[i] = (None, None)

    enriquecidas: list[OfertaRV] = []
    for i, o in enumerate(ofertas):
        setor, desc = resolvidos.get(i, (None, None))
        if setor or desc:
            enriquecidas.append(o.model_copy(update={
                "setor": o.setor or setor,
                "cnae_descricao": o.cnae_descricao or desc,
            }))
        else:
            enriquecidas.append(o)
    return enriquecidas


def _enriquecer_com_prospecto_rv(ofertas: list[OfertaRV]) -> list[OfertaRV]:
    """Funde campos do prospecto RV (D22-polish.15 / §6.1) com a OfertaRV.

    Quando há extração `status='OK'` na DB para o `numero_requerimento`
    (chave embutida no `id` da forma `RV-CVM-<numero_req>`), traz faixa
    indicativa, lock-up, diluição, lote suplementar/adicional, destinação
    dos recursos + citação (página/trecho).

    Degrada silenciosamente: se a DB não existe ou está sem extrações RV,
    devolve a lista de entrada inalterada — o screener não quebra.
    """
    from sqlalchemy import select

    from backend.data.database import sessao
    from backend.data.models_db import ProspectoExtracao

    nums = [o.id.removeprefix("RV-CVM-") for o in ofertas if o.id.startswith("RV-CVM-")]
    if not nums:
        return ofertas

    try:
        with sessao() as s:
            rows = list(s.scalars(
                select(ProspectoExtracao).where(
                    ProspectoExtracao.numero_requerimento.in_(nums),
                    ProspectoExtracao.extraction_status == "OK",
                ).order_by(ProspectoExtracao.extracted_at.desc())
            ))
            por_req: dict[str, ProspectoExtracao] = {}
            for r in rows:
                por_req.setdefault(r.numero_requerimento, r)
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).warning(
            "Prospecto RV: extrações indisponíveis (%s); seguindo sem.", exc,
        )
        return ofertas

    if not por_req:
        return ofertas

    enriquecidas: list[OfertaRV] = []
    for o in ofertas:
        num = o.id.removeprefix("RV-CVM-") if o.id.startswith("RV-CVM-") else None
        ext = por_req.get(num) if num else None
        if ext is None:
            enriquecidas.append(o)
            continue
        update: dict[str, object] = {}
        # Só sobrescreve quando a oferta não tem o campo (vindo do R160).
        if o.preco_minimo is None and ext.preco_minimo is not None:
            update["preco_minimo"] = ext.preco_minimo
        if o.preco_maximo is None and ext.preco_maximo is not None:
            update["preco_maximo"] = ext.preco_maximo
        if o.preco_definido is None and ext.preco_definido is not None:
            update["preco_definido"] = ext.preco_definido
        if o.lockup_meses is None and ext.lockup_meses is not None:
            update["lockup_meses"] = ext.lockup_meses
        if o.qtd_acoes_existentes is None and ext.qtd_acoes_existentes is not None:
            update["qtd_acoes_existentes"] = ext.qtd_acoes_existentes
        # destinação: prospecto é texto curado pelo banco — preferimos sobre o R160 cru.
        if ext.destinacao_recursos_pdf:
            update["destinacao_recursos"] = ext.destinacao_recursos_pdf
        if ext.free_float_pos_pct is not None:
            update["free_float_pos_pct"] = ext.free_float_pos_pct
        if ext.lote_suplementar_pct is not None:
            update["lote_suplementar_pct"] = ext.lote_suplementar_pct
        if ext.lote_adicional_pct is not None:
            update["lote_adicional_pct"] = ext.lote_adicional_pct
        if ext.taxa_trecho:
            update["termos_trecho"] = ext.taxa_trecho
        if ext.taxa_pagina is not None:
            update["termos_pagina"] = ext.taxa_pagina
        if ext.pdf is not None and ext.pdf.url_origem:
            update["prospecto_url"] = ext.pdf.url_origem
        enriquecidas.append(o.model_copy(update=update) if update else o)
    return enriquecidas


def _enriquecer_com_brapi(ofertas: list[OfertaRV]) -> list[OfertaRV]:
    """Resolve ticker via search + busca cotação atual via BRAPI.

    BRAPI é fonte de **benchmark/cotação** apenas — não regulatório.
    Tier free 250 req/dia + cache TTL 5min (cotação) / 6h (search) protege o limite.
    """
    ofertas = _resolver_tickers_via_search(ofertas)

    tickers = [o.ticker for o in ofertas if o.ticker]
    if not tickers:
        return ofertas

    cotacoes = fetch_cotacoes_acoes(tickers)
    if not cotacoes:
        return ofertas

    enriquecidas: list[OfertaRV] = []
    for o in ofertas:
        if o.ticker and o.ticker in cotacoes:
            c = cotacoes[o.ticker]
            enriquecidas.append(o.model_copy(update={
                "cotacao_atual": c.preco_atual,
                "delta_24h_pct": c.delta_dia_pct,
                "volume_dia": c.volume,
                "market_cap": c.market_cap,
                "minima_dia": c.minima_dia,
                "maxima_dia": c.maxima_dia,
                "listada": True,
            }))
        else:
            enriquecidas.append(o)
    return enriquecidas


@app.get("/api/v1/market/rv", response_model=OfertasRVResponse)
def get_ofertas_rv(
    request: Request,
    apenas_em_distribuicao: bool = Query(default=True),
    coordenador: str | None = Query(default=None, description="Substring case-insens no coordenador líder"),
    tipo: str | None = Query(default=None, description="IPO, Follow-on, Re-IPO, Listagem BDR"),
    limit: int = Query(default=30, ge=1, le=200),
):
    """Ofertas primárias de Renda Variável (IPO, Follow-on, BDR).

    Fonte estrutural: CVM Resolução 160 (mesmo dataset de RF).
    Cotação atual: BRAPI (benchmark de mercado, não regulatório).

    Modo normal: 503 se CVM indisponível.
    Modo demo: cai para `gerar_ofertas_rv_mock()` com `fonte="mock_demo"`.
    """
    demo = is_demo_mode(request)
    ofertas = fetch_ofertas_rv_cvm(apenas_em_distribuicao=apenas_em_distribuicao, limit=limit)
    fonte: Literal["cvm_real", "mock_demo"] = "cvm_real"

    if not ofertas:
        if not demo:
            raise HTTPException(
                status_code=503,
                detail={
                    "erro": "CVM Resolução 160 (RV) indisponível",
                    "fonte_indisponivel": "cvm",
                    "dica": "Tente novamente em alguns minutos. Para demo offline, ative DEMO_MODE=1.",
                },
            )
        ofertas = gerar_ofertas_rv_mock()
        fonte = fonte_mock_demo()  # type: ignore[assignment]

    if coordenador:
        c_lower = coordenador.lower()
        ofertas = [o for o in ofertas if o.coordenador_lider and c_lower in o.coordenador_lider.lower()]
    if tipo:
        ofertas = [o for o in ofertas if o.tipo_oferta == tipo]

    # Listagem só precisa resolver ticker (para classificar IPO×Follow-on).
    # Cotação é cara e sequencial — fica reservada para o Raio-X individual.
    ofertas = _resolver_tickers_via_search(ofertas)
    # D22-polish.15 — setor via CNAE (BrasilAPI) para todas as ofertas com
    # CNPJ. Antes só vinha de BRAPI (ticker-dependente, ~50% cobertura).
    if fonte == "cvm_real":
        ofertas = _enriquecer_com_cnae(ofertas)
        # 6.1 — funde faixa/lock-up/diluição/destinação do prospecto (D22g RV).
        ofertas = _enriquecer_com_prospecto_rv(ofertas)
    return OfertasRVResponse(ofertas=ofertas[:limit], total=len(ofertas), fonte=fonte)


# ============================================================
# Oferta RV individual + Raio-X RV (D15)
# ============================================================


# ============================================================
# Cache: distribuições R160 RV para alimentar drivers do XAI.
# Antes: get_xai_rv chamava explain_oferta_rv_com_sentiment(distribuicoes=None) →
# drivers tamanho/coordenador degradavam para 0.0 e o residual fechava em
# IPO=55/Follow-on=60 sempre. Toda Follow-on saía com 60 pts, idêntica.
# ============================================================
_DIST_RV_CACHE: dict[str, object] | None = None
_DIST_RV_CACHE_AT: float = 0.0


def _distribuicoes_rv() -> dict[str, object]:
    """Monta distribuições R160 para alimentar `explain_oferta_rv`.

    - `volume_ofertas_24m`: lista de `valor_total_ofertado` das ofertas RV
      registradas nos últimos 24 meses (percentilização do driver tamanho).
    - `volume_coordenador_ytd`: dict `{chave_coord: soma_volume}` dos últimos
      12 meses, onde chave é `cnpj_coordenador_lider` (preferido) ou
      `coordenador_lider` (fallback). Bate com a chave usada em
      `_driver_coordenador_rv` (xai_explainer.py:343).

    Cache TTL 15min (mesmo dos outros caches CVM). Best-effort: se a CVM
    cair, retorna dict vazio — drivers degradam pra neutro com confianca=baixa
    (decisão D12), sem 503.
    """
    global _DIST_RV_CACHE, _DIST_RV_CACHE_AT
    if _DIST_RV_CACHE is not None and (time.time() - _DIST_RV_CACHE_AT) < CACHE_TTL_S:
        return _DIST_RV_CACHE
    try:
        hist = fetch_ofertas_rv_cvm(apenas_em_distribuicao=False, limit=500)
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).warning("dist RV: fetch falhou (%s)", exc)
        return {"volume_ofertas_24m": [], "volume_coordenador_ytd": {}}

    from datetime import date as _date, timedelta as _td
    hoje = _date.today()
    janela_24m = hoje - _td(days=730)
    janela_12m = hoje - _td(days=365)

    volumes_24m: list[float] = []
    volumes_ytd_por_coord: dict[str, float] = {}
    for o in hist:
        data = o.data_inicio
        if data is None or o.valor_total_ofertado is None or o.valor_total_ofertado <= 0:
            continue
        if data >= janela_24m:
            volumes_24m.append(float(o.valor_total_ofertado))
        if data >= janela_12m:
            chave = o.cnpj_coordenador_lider or o.coordenador_lider
            if chave:
                volumes_ytd_por_coord[chave] = (
                    volumes_ytd_por_coord.get(chave, 0.0) + float(o.valor_total_ofertado)
                )

    _DIST_RV_CACHE = {
        "volume_ofertas_24m": volumes_24m,
        "volume_coordenador_ytd": volumes_ytd_por_coord,
    }
    _DIST_RV_CACHE_AT = time.time()
    return _DIST_RV_CACHE


def _achar_oferta_rv(oferta_id: str, *, demo: bool) -> OfertaRV:
    """Busca uma OfertaRV por id na CVM R160 ao vivo. Em demo, cai pro mock.

    Diferente do RF (mock curado in-process), RV é fetched on-demand.
    A lista vem da CVM, então fica em cache HTTP no conector. Tamanho
    pequeno (dezenas/ano) — varrer a lista pra um único id é OK.
    """
    ofertas = fetch_ofertas_rv_cvm(apenas_em_distribuicao=False, limit=200)
    if not ofertas:
        if demo:
            ofertas = gerar_ofertas_rv_mock()
        else:
            raise HTTPException(
                status_code=503,
                detail={
                    "erro": "CVM Resolução 160 (RV) indisponível",
                    "fonte_indisponivel": "cvm",
                    "dica": "Tente novamente em alguns minutos. Para demo offline, ative DEMO_MODE=1.",
                },
            )
    ofertas = _enriquecer_com_brapi(ofertas)
    ofertas = _enriquecer_com_cnae(ofertas)
    ofertas = _enriquecer_com_prospecto_rv(ofertas)
    for o in ofertas:
        if o.id == oferta_id:
            return o
    raise HTTPException(status_code=404, detail=f"Oferta RV {oferta_id} não encontrada.")


@app.get("/api/v1/offer-rv/{oferta_id}", response_model=OfertaRV)
def get_oferta_rv(oferta_id: str, request: Request):
    """Detalhe de uma oferta primária RV (IPO/Follow-on/BDR).

    Modo normal: 503 se CVM indisponível.
    Modo demo: cai pra `gerar_ofertas_rv_mock()`.
    """
    return _achar_oferta_rv(oferta_id, demo=is_demo_mode(request))


PROMPT_SINTESE_RAIOX_RV = """Você é um analista do mercado de capitais brasileiro descrevendo a \
oportunidade de uma oferta primária de renda variável para um relatório de raio-X.

Escreva 2-3 frases em português brasileiro, técnico mas acessível, sobre por que esta \
oferta merece atenção. Use APENAS os dados abaixo. Não invente números.

# Oferta
Emissor: {emissor}
Tipo: {tipo_oferta}
Setor: {setor}
Faixa indicativa: {faixa}
Volume ofertado: {volume}
Coordenador líder: {coordenador}
Status: {status}

# Síntese (2-3 frases):"""


@app.get("/api/v1/offer-rv/{oferta_id}/xai", response_model=XAIResponse)
def get_xai_rv(oferta_id: str, request: Request):
    """Decomposição waterfall de atratividade RV + síntese textual.

    Drivers numéricos vêm de `xai_explainer.explain_oferta_rv_com_sentiment`:
    base 50 (mediana setorial) + tamanho percentilizado + qualidade
    coordenador + amplitude da faixa + excess return setor + sentiment
    30d (best-effort) + residual emissor. Política v4: nenhum valor
    numérico vem do LLM.

    Modo normal: 503 se CVM (oferta) ou LLM (síntese) indisponível.
    Modo demo: drivers neutros + síntese determinística.
    """
    from backend.ml.llm_client import LLMUnavailable, generate as llm_generate
    from backend.ml.xai_explainer import explain_oferta_rv_com_sentiment

    demo = is_demo_mode(request)
    oferta = _achar_oferta_rv(oferta_id, demo=demo)

    # Agregador R160 24m (plugado pós-demo polish): `volume_ofertas_24m` +
    # `volume_coordenador_ytd` derivados de `fetch_ofertas_rv_cvm` histórico,
    # cache 15min. Drivers 'tamanho' e 'coordenador' saem do neutro 0.0;
    # excess_return setor/IBOV continuam neutros (dependem de série de cotação
    # histórica — backlog v1, BRAPI free não cobre ilíquidos).
    drivers = explain_oferta_rv_com_sentiment(oferta, distribuicoes=_distribuicoes_rv())

    faixa = "—"
    if oferta.preco_minimo is not None and oferta.preco_maximo is not None:
        faixa = f"R$ {oferta.preco_minimo:.2f}–{oferta.preco_maximo:.2f}"
    volume = "—"
    if oferta.valor_total_ofertado:
        volume = (
            f"R$ {oferta.valor_total_ofertado/1e9:.2f} bi"
            if oferta.valor_total_ofertado >= 1e9
            else f"R$ {oferta.valor_total_ofertado/1e6:.0f} mi"
        )

    prompt = PROMPT_SINTESE_RAIOX_RV.format(
        emissor=oferta.emissor,
        tipo_oferta=oferta.tipo_oferta,
        setor=oferta.setor or "n/d",
        faixa=faixa,
        volume=volume,
        coordenador=oferta.coordenador_lider or "n/d",
        status=oferta.status,
    )

    fonte: Literal["groq", "mock_demo"]
    try:
        sintetica = llm_generate(prompt)
        fonte = "groq"
    except LLMUnavailable as exc:
        if not demo:
            raise HTTPException(
                status_code=503,
                detail={
                    "erro": "LLM (Groq) indisponível — síntese do raio-X exige LLM",
                    "fonte_indisponivel": "groq",
                    "dica": "Verifique GROQ_API_KEY no backend/.env ou ative DEMO_MODE=1.",
                },
            ) from exc
        sintetica = (
            f"{oferta.emissor} ({oferta.tipo_oferta}) — síntese determinística "
            "indisponível no modo demo. Reative o LLM para o texto completo."
        )
        fonte = fonte_mock_demo()  # type: ignore[assignment]

    return XAIResponse(
        oferta_id=oferta.id,
        sintetica_llm=sintetica,
        drivers=drivers,
        historico_12m=[],  # RV não tem "histórico da oferta" — gráfico desabilitado no frontend
        fonte_sintese=fonte,
        coordenadores=oferta.coordenadores,
    )


# ============================================================
# Emissões primárias de FII — listagem + lookup
# ============================================================

class EmissoesFIIResponse(BaseModel):
    emissoes: list[EmissaoFII]
    total: int
    fonte: Literal["cvm_real", "mock_demo"]


@app.get("/api/v1/market/emissoes-fii", response_model=EmissoesFIIResponse)
def get_emissoes_fii(
    request: Request,
    administrador: str | None = Query(default=None, description="Substring de administrador"),
    apenas_listados: bool = Query(
        default=False, description="Apenas FIIs já listados (com VP no informe mensal)"
    ),
    # D22-polish.14: cap subido de 200→300 pra acompanhar `_emissoes_fii_cvm`
    # (que traz universo real de ~160 emissões em distribuição).
    limit: int = Query(default=50, ge=1, le=300),
):
    """Lista emissões primárias de cotas de FII (CVM R160 Anexo C).

    Em modo normal consome a CVM Resolução 160 (slice "Cotas de FII" /
    "Cotas de FIAGRO - FII") cruzada com o Informe Mensal Estruturado de
    FII para enriquecimento de VP da cota, taxa de administração e segmento
    de atuação.

    Modo normal: **503** se o R160 cair (não há fallback silencioso).
    Modo demo: cai para o mesmo dataset CVM (não há fixture específica;
    `gerar_emissoes_fii_mock` é v1 se necessário) com `fonte=mock_demo`.
    """
    demo = is_demo_mode(request)
    emissoes = _emissoes_fii(demo=demo)
    if not emissoes and not demo:
        raise HTTPException(
            status_code=503,
            detail={
                "erro": "CVM Resolução 160 indisponível — listagem de emissões FII depende dela",
                "fonte_indisponivel": "cvm",
                "dica": "Tente novamente em alguns minutos. Para demo offline, ative DEMO_MODE=1.",
            },
        )

    resultado = list(emissoes)
    if administrador:
        adm_low = administrador.lower()
        resultado = [
            e for e in resultado if e.administrador and adm_low in e.administrador.lower()
        ]
    if apenas_listados:
        resultado = [e for e in resultado if e.vp_cota_atual is not None]

    fonte: Literal["cvm_real", "mock_demo"] = "mock_demo" if demo else "cvm_real"
    return EmissoesFIIResponse(emissoes=resultado[:limit], total=len(resultado), fonte=fonte)


@app.get("/api/v1/emissao-fii/{emissao_id}", response_model=EmissaoFII)
def get_emissao_fii(emissao_id: str, request: Request):
    """Detalhe de uma emissão primária de FII."""
    return _achar_emissao_fii(emissao_id, demo=is_demo_mode(request))


# ============================================================
# Comparador head-to-head (Diferencial 7)
# ============================================================

@app.get("/api/v1/compare", response_model=ComparacaoScore)
def get_compare(
    request: Request,
    id_a: str = Query(..., description="ID da oferta A"),
    id_b: str = Query(..., description="ID da oferta B"),
    tipo: Literal["rf", "rv", "fii_emissao"] = Query(
        "rf",
        description="rf=ofertas RF; rv=ofertas primárias RV; fii_emissao=emissões primárias de cotas de FII",
    ),
):
    """Compara duas ofertas primárias usando o scoring v2 (Camada 1).

    - `tipo=rf` (default): 8 critérios do comparator legado (TEA, rating,
      lastro, prêmio, urgência, score, ticket mínimo, incentivo fiscal) +
      recomendações conservador/arrojado.
    - `tipo=rv`: 6 critérios da variante RV (tamanho, coordenador, amplitude
      da faixa, lock-up, excess return setor, desconto+diluição em FO).
      Sem agregador R160 plugado ainda → distribuições vazias → confianças
      degradam para "baixa" (decisão D12 de degradação consciente).
    - `tipo=fii_emissao`: 5 critérios da variante FII (tamanho, score gestora,
      taxa adm, prêmio/desconto sobre VP, custos). Distribuições derivadas
      localmente a partir do R160 (lote vivo) + Informe Mensal Estruturado
      (taxa adm do universo ativo).

    Diferencial 7: explicabilidade do "porque A é melhor que B" via
    payload `CriterioScore` auditável (valor, expressão, fonte, confiança).
    """
    if id_a == id_b:
        raise HTTPException(status_code=400, detail="IDs A e B precisam ser diferentes.")

    demo = is_demo_mode(request)

    if tipo == "rv":
        a_rv = _achar_oferta_rv(id_a, demo=demo)
        b_rv = _achar_oferta_rv(id_b, demo=demo)
        # D16: agregador R160 ainda não plugado (planejado v1). Distribuições
        # vazias → degradação consciente (confianca=baixa em todos os critérios
        # derivados). Quando o agregador chegar, passar aqui as séries reais.
        return comparar_ofertas_v2(a_rv, b_rv, tipo="rv", distribuicoes={})

    if tipo == "fii_emissao":
        a_fii = _achar_emissao_fii(id_a, demo=demo)
        b_fii = _achar_emissao_fii(id_b, demo=demo)
        emissoes = _emissoes_fii(demo=demo)
        info = _info_mensal_fii()
        distribs = _distribuicoes_fii(emissoes, info)
        return comparar_ofertas_v2(
            a_fii, b_fii, tipo="fii_emissao", distribuicoes=distribs
        )

    a = _achar_oferta(id_a, demo=demo)
    b = _achar_oferta(id_b, demo=demo)
    cenario = gerar_cenario_macro()
    return comparar_ofertas_v2(
        a, b,
        tipo="rf",
        cdi_anual=cenario.termometro.selic_atual * 0.998,  # CDI ≈ SELIC - 0.02pp
        ipca_anual=cenario.termometro.ipca_12m,
    )


# ============================================================
# Relatório Analítico (entrega "relatórios analíticos com suporte
# quantitativo e interpretativo") — consumido pela página /relatorio
# ============================================================

@app.get("/api/v1/relatorio", response_model=RelatorioAnalitico)
def get_relatorio(
    request: Request,
    tipo: list[TipoOferta] | None = Query(default=None, description="Filtra RF por tipo"),
    distribuidor: list[Distribuidor] | None = Query(default=None),
    indexador: str | None = Query(default=None),
    incluir_rv: bool = Query(default=True),
    incluir_rf: bool = Query(default=True),
):
    """Gera relatório analítico consolidado (RF + RV + macro + notícias + síntese).

    Modo normal: 503 se BCB indisponível ou se CVM RV indisponível (quando
    incluir_rv=True). Notícias falham silenciosamente (são contexto best-effort).

    Modo demo: cai para mocks com cada bloco marcado.
    """
    demo = is_demo_mode(request)
    filtros = FiltrosRelatorio(
        tipo_oferta=[str(t) for t in tipo] if tipo else None,
        distribuidor=[str(d) for d in distribuidor] if distribuidor else None,
        indexador=indexador,
        incluir_rv=incluir_rv,
        incluir_rf=incluir_rf,
    )

    # Macro hidratado (mesma lógica do /insights)
    overrides: dict = {}
    snap = fetch_macro_snapshot()
    if snap is not None:
        overrides.update(snap.to_termometro_overrides())
    elif not demo:
        raise HTTPException(
            status_code=503,
            detail={
                "erro": "BCB SGS indisponível — relatório requer macro real",
                "fonte_indisponivel": "bcb",
            },
        )
    cot_ibov = fetch_ibovespa()
    if cot_ibov is not None:
        overrides.update(ibov_overrides(cot_ibov))

    cenario = gerar_cenario_macro()
    if overrides:
        cenario = cenario.model_copy(
            update={"termometro": cenario.termometro.model_copy(update=overrides)}
        )

    # D9-D10: mesma sobrescrita de calendário do /insights (best-effort).
    if not demo:
        eventos_reais = fetch_eventos_proximos(dias=45)
        if eventos_reais:
            cenario = cenario.model_copy(update={"eventos_proximos": eventos_reais})

    # Resumo dinâmico do termômetro (curva DI viva + macro real). Em demo,
    # mantém o texto literal de gerar_cenario_macro() (ilustrativo).
    curva_viva_rel = _curva_di_viva()
    if not demo and snap is not None:
        cenario = cenario.model_copy(update={
            "termometro": cenario.termometro.model_copy(update={
                "resumo_ia": _resumo_termometro_dinamico(snap, curva_viva_rel),
            }),
        })

    # RV: tenta CVM; lista vazia hoje é estado real (RV brasileiro tem volume
    # baixo, pode não ter nenhuma oferta em distribuição num dado dia). Em
    # demo cai pro mock. Não levantamos 503 mais por "vazio" (D22-polish.11
    # — feedback do assessor: relatório quebrava sempre que não havia IPO
    # acontecendo, que é a regra no mercado BR).
    ofertas_rv: list[OfertaRV] = []
    if incluir_rv:
        ofertas_rv = fetch_ofertas_rv_cvm(apenas_em_distribuicao=True, limit=20)
        if not ofertas_rv and demo:
            ofertas_rv = gerar_ofertas_rv_mock()
        if ofertas_rv:
            ofertas_rv = _enriquecer_com_brapi(ofertas_rv)

    # Notícias: best-effort (contexto, não bloqueia)
    noticias = fetch_noticias(apenas_com_match=False, limit=10)

    from backend.ml.llm_client import LLMUnavailable

    # Anomalias: em modo real, hoje passamos lista vazia. O detector real
    # (anomaly.py) precisa de `spread_vs_media`, `premio_bps` e drivers XAI
    # por oferta — campos hoje None/0.0 (declarados v1: ANBIMA secundário
    # + execução de XAI em lote). cenario.anomalias é mock só pra demo.
    anomalias_rel = cenario.anomalias if demo else []

    try:
        return gerar_relatorio(
            filtros=filtros,
            termometro=cenario.termometro,
            curva_di=curva_viva_rel,
            eventos_proximos=cenario.eventos_proximos,
            todas_ofertas_rf=_ofertas(demo=demo) if incluir_rf else [],
            todas_ofertas_rv=ofertas_rv,
            anomalias=anomalias_rel,
            noticias=noticias,
            demo_mode=demo,
        )
    except LLMUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "erro": "LLM (Groq) indisponível — síntese executiva exige LLM",
                "fonte_indisponivel": "groq",
                "dica": "Verifique GROQ_API_KEY no backend/.env ou ative DEMO_MODE=1.",
            },
        ) from exc


# ============================================================
# Co-piloto (chat) — stub para v0
# ============================================================

class ChatRequest(BaseModel):
    message: str
    context: str | None = None


class ChatResponse(BaseModel):
    response: str


@app.post("/api/v1/admin/clear-cache")
def admin_clear_cache():
    """Força reset de todos os caches em RAM (RF, FII, info mensal, snapshot BCB).

    Caches em disco (ZIP CVM, CSV IPE, JSON CNPJ) NÃO são tocados — esses
    têm TTL próprio e são authoritative para o conteúdo bruto. Esse endpoint
    serve pra quando um fix de schema/limit do conector entrou mas o backend
    está com o cache do código antigo (D22-polish.11).
    """
    global _OFERTAS_CACHE_CVM, _OFERTAS_CACHE_CVM_AT
    global _EMISSOES_FII_CACHE_CVM, _EMISSOES_FII_CACHE_CVM_AT
    global _INFO_FII_CACHE, _INFO_FII_CACHE_AT
    _OFERTAS_CACHE_CVM = []
    _OFERTAS_CACHE_CVM_AT = 0.0
    _EMISSOES_FII_CACHE_CVM = []
    _EMISSOES_FII_CACHE_CVM_AT = 0.0
    _INFO_FII_CACHE = None
    _INFO_FII_CACHE_AT = 0.0
    fetch_macro_snapshot.cache_clear()  # type: ignore[attr-defined]
    return {"status": "ok", "cleared": ["ofertas_rf", "emissoes_fii", "info_mensal_fii", "macro_snapshot"]}


@app.post("/api/v1/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, request: Request):
    """Co-piloto via LangGraph: router → (screener|macro|compare) → synthesizer.

    Synthesizer usa Groq via `backend.ml.llm_client`.

    Modo normal: 503 se LLM indisponível (política sem-mock).
    Modo demo: devolve template determinístico marcado.
    """
    from backend.agents.graph import gerar_template_demo, processar_pergunta
    from backend.ml.llm_client import LLMUnavailable

    demo = is_demo_mode(request)
    try:
        resposta = processar_pergunta(payload.message, payload.context)
    except LLMUnavailable as exc:
        if not demo:
            raise HTTPException(
                status_code=503,
                detail={
                    "erro": "LLM (Groq) indisponível — copiloto exige LLM",
                    "fonte_indisponivel": "groq",
                    "dica": "Verifique GROQ_API_KEY no backend/.env ou ative DEMO_MODE=1.",
                },
            ) from exc
        resposta = gerar_template_demo(payload.message)
    return ChatResponse(response=resposta)


# ============================================================
# Entry point
# ============================================================

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.api.main:app", host="0.0.0.0", port=8000, reload=True)
