"""D22a.1 — Spike: cobertura do IPE para documentos de oferta.

Pergunta-gate histórica do plano D22 (resultado: 1% — pivot para scraping):

  "Quantas ofertas R160 em distribuição têm pelo menos 1 documento de oferta
   (Anúncio de Início / Prospecto Definitivo / ...) no IPE da CVM?"

Critério: ≥ 60% → segue o plano IPE; < 60% → pivota para scraping de
`sistemas.cvm.gov.br/?ofertasdist` (custa 1 dia a mais).

Uso:
    python -m scripts.spike_ipe_coverage [--limite 100] [--janela-dias 60]

Rodar a partir da raiz do projeto. Não muda nada no DB — só lê CVM + IPE
e imprime um relatório no stdout.
"""
from __future__ import annotations

import argparse
import logging
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

# Permite rodar tanto como módulo (`python -m scripts.spike_ipe_coverage`)
# quanto como script direto.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
import pandas as pd  # noqa: E402

from backend.ingestion.connectors.cvm import fetch_ofertas_cvm, fetch_emissoes_fii_cvm  # noqa: E402

# Nota: `news/ipe.py` aponta para o endpoint antigo `.csv` que devolve 404
# desde que a CVM passou a distribuir o IPE como `.zip` (verificado 20/05).
# O conserto do conector é tarefa do D22b; aqui o spike traz o helper local.
IPE_ZIP_URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_{ano}.zip"
IPE_CACHE = Path("backend/data/cache")


def _baixar_ipe_zip(ano: int) -> Path:
    IPE_CACHE.mkdir(parents=True, exist_ok=True)
    destino = IPE_CACHE / f"ipe_cia_aberta_{ano}.zip"
    if destino.exists() and destino.stat().st_size > 0:
        return destino
    url = IPE_ZIP_URL.format(ano=ano)
    print(f"      Baixando {url}")
    with httpx.stream("GET", url, timeout=120, follow_redirects=True) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for chunk in r.iter_bytes(chunk_size=64 * 1024):
                f.write(chunk)
    return destino


def _ler_ipe(ano: int) -> pd.DataFrame:
    zip_path = _baixar_ipe_zip(ano)
    with zipfile.ZipFile(zip_path) as z:
        csvs = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if not csvs:
            raise RuntimeError(f"Nenhum CSV em {zip_path}")
        frames = []
        for name in csvs:
            with z.open(name) as f:
                frames.append(pd.read_csv(f, sep=";", encoding="latin-1", dtype=str, low_memory=False))
        return pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("spike_ipe")


def _normalizar_cnpj(s: object) -> str:
    """Mantém apenas dígitos do CNPJ — diferenças de formatação entre datasets."""
    if s is None or pd.isna(s):
        return ""
    return "".join(ch for ch in str(s) if ch.isdigit())


def _categorias_de_oferta(df: pd.DataFrame) -> set[str]:
    """Heurística: categorias do IPE que mencionam termos de oferta pública.

    O nome exato varia ao longo do tempo. Pegamos pelo padrão, e listamos
    no relatório o que apareceu de fato para confirmar visualmente.
    """
    if "Categoria" not in df.columns:
        return set()
    termos = ("oferta pública", "oferta publica", "distribui", "prospecto", "anúncio de início", "anuncio de inicio")
    cats = set()
    for cat in df["Categoria"].dropna().unique():
        low = str(cat).lower()
        if any(t in low for t in termos):
            cats.add(str(cat))
    return cats


def _data_referencia(df: pd.DataFrame) -> pd.Series:
    """Escolhe a melhor coluna de data disponível, normalizada para datetime."""
    col = "Data_Entrega" if "Data_Entrega" in df.columns else "Data_Referencia"
    s = pd.to_datetime(df[col], errors="coerce", format="mixed")
    return s


def rodar(limite: int = 100, janela_dias: int = 60, incluir_fii: bool = True) -> int:
    print("\n=== D22a.1 — Spike cobertura IPE ===\n")

    # 1. Carrega IPE do ano corrente
    ano = date.today().year
    print(f"[1/4] Carregando IPE {ano} (zip)...")
    df_ipe = _ler_ipe(ano)
    print(f"      IPE {ano}: {len(df_ipe)} linhas")

    # 2. Identifica categorias de oferta no IPE
    print("\n[2/4] Categorias do IPE com termos de oferta:")
    cats_oferta = _categorias_de_oferta(df_ipe)
    if not cats_oferta:
        print("      ⚠ Nenhuma categoria de oferta encontrada — abortando.")
        return 1
    contagens = df_ipe["Categoria"].value_counts()
    for cat in sorted(cats_oferta):
        print(f"      {contagens.get(cat, 0):>6}  {cat}")

    df_oferta = df_ipe[df_ipe["Categoria"].isin(cats_oferta)].copy()
    df_oferta["_data"] = _data_referencia(df_oferta)
    df_oferta["_cnpj_norm"] = df_oferta["CNPJ_Companhia"].map(_normalizar_cnpj)
    df_oferta = df_oferta.dropna(subset=["_data"])
    print(f"\n      Total docs de oferta no IPE {ano}: {len(df_oferta)}")

    # 3. Carrega R160 em distribuição (RF + FII para ver as duas pontas)
    print(f"\n[3/4] Carregando ofertas R160 em distribuição (limite={limite})...")
    ofertas_rf = fetch_ofertas_cvm(apenas_em_distribuicao=True, limit=limite)
    ofertas_fii = fetch_emissoes_fii_cvm(apenas_em_distribuicao=True, limit=limite) if incluir_fii else []
    print(f"      RF/crédito: {len(ofertas_rf)} ofertas")
    print(f"      FII:        {len(ofertas_fii)} emissões")

    # 4. Join por CNPJ + janela de datas (±janela_dias da data_registro)
    print(f"\n[4/4] Join (CNPJ normalizado + janela ±{janela_dias}d):\n")

    def _checar(ofertas, rotulo: str) -> tuple[int, int, list]:
        total = len(ofertas)
        com_match = 0
        sem_cnpj = 0
        amostra_match = []
        amostra_sem = []
        for of in ofertas:
            cnpj_norm = _normalizar_cnpj(of.cnpj_emissor)
            ref = of.data_registro or of.data_requerimento
            if not cnpj_norm:
                sem_cnpj += 1
                continue
            if ref is None:
                # Sem âncora temporal: aceita match com qualquer doc do mesmo CNPJ
                df_match = df_oferta[df_oferta["_cnpj_norm"] == cnpj_norm]
            else:
                dt_min = pd.Timestamp(ref - timedelta(days=janela_dias))
                dt_max = pd.Timestamp(ref + timedelta(days=janela_dias))
                df_match = df_oferta[
                    (df_oferta["_cnpj_norm"] == cnpj_norm)
                    & (df_oferta["_data"] >= dt_min)
                    & (df_oferta["_data"] <= dt_max)
                ]
            if not df_match.empty:
                com_match += 1
                if len(amostra_match) < 3:
                    primeira = df_match.iloc[0]
                    amostra_match.append((of.nome_emissor, of.valor_mobiliario, str(primeira.get("Categoria", "")), str(primeira.get("Assunto", ""))[:80]))
            else:
                if len(amostra_sem) < 3:
                    amostra_sem.append((of.nome_emissor, of.valor_mobiliario))

        pct = (100 * com_match / total) if total else 0.0
        print(f"    {rotulo}:")
        print(f"      total ............. {total}")
        print(f"      com_match_IPE ..... {com_match}  ({pct:.1f}%)")
        print(f"      sem_cnpj_no_R160 .. {sem_cnpj}")
        if amostra_match:
            print(f"      exemplos com match:")
            for nome, vm, cat, ass in amostra_match:
                print(f"        - {nome} ({vm}) → [{cat}] {ass}")
        if amostra_sem:
            print(f"      exemplos sem match:")
            for nome, vm in amostra_sem:
                print(f"        - {nome} ({vm})")
        return total, com_match, amostra_match

    total_rf, match_rf, _ = _checar(ofertas_rf, "RF/crédito")
    total_fii, match_fii, _ = _checar(ofertas_fii, "FII") if ofertas_fii else (0, 0, [])

    # Decisão
    total = total_rf + total_fii
    matches = match_rf + match_fii
    pct = (100 * matches / total) if total else 0.0
    print(f"\n--- CONSOLIDADO ---")
    print(f"  Cobertura geral: {matches}/{total} = {pct:.1f}%")
    if pct >= 60:
        print("  ✔ ≥ 60% — seguir plano IPE (D22b em diante).")
        return 0
    elif pct >= 40:
        print("  ⚠ entre 40-60% — seguir IPE para listados; declarar limitação para SPVs.")
        return 0
    else:
        print("  ✗ < 40% — pivotar para scraping `sistemas.cvm.gov.br/?ofertasdist`.")
        return 2


def main() -> int:
    p = argparse.ArgumentParser(description="Spike: cobertura IPE para R160")
    p.add_argument("--limite", type=int, default=100, help="máx ofertas por escopo (default 100)")
    p.add_argument("--janela-dias", type=int, default=60, help="janela temporal em dias (default ±60)")
    p.add_argument("--sem-fii", action="store_true", help="pula emissões FII no spike")
    args = p.parse_args()
    return rodar(limite=args.limite, janela_dias=args.janela_dias, incluir_fii=not args.sem_fii)


if __name__ == "__main__":
    raise SystemExit(main())
