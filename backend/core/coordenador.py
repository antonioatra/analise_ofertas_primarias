"""Normalização de nome de coordenador líder (D22-polish.10).

O R160 publica `Nome_Lider` como razão social completa, e a mesma instituição
aparece em N variantes:

  - "BANCO BTG PACTUAL S/A"
  - "BTG PACTUAL SERVIÇOS FINANCEIROS S/A DTVM"
  - "BTG PACTUAL INVESTMENT BANKING LTDA"

Sem normalização, agregações por coordenador (D12, scoring de líder) tratam
cada variante como entidade diferente — BTG vira 3 entidades, Itaú vira 2,
score por CNPJ vira ruído.

API:
- `canonicalizar(nome, cnpj=None) -> str | None`
  Devolve o nome canônico ("BTG Pactual", "Itaú BBA", "XP") ou None se
  não casar com nenhum.
"""
from __future__ import annotations

import re

# Padrões ordenados — primeiro match vence. O nome canônico é o segundo
# elemento; padrão regex (case-insensitive) é o primeiro.
#
# Cobre top 20 coordenadores ativos no R160 brasileiro 2024-2026 (cobertura
# >80% das ofertas pelo volume agregado).
_PADROES: tuple[tuple[re.Pattern, str], ...] = (
    # Bancos grandes / casas de RF
    (re.compile(r"\b(btg|btg\s*pactual)\b", re.I), "BTG Pactual"),
    (re.compile(r"\bita[uú]\s*bba\b", re.I), "Itaú BBA"),
    (re.compile(r"\bita[uú]\b", re.I), "Itaú"),
    (re.compile(r"\bxp\s+(investimentos|inc|corretora)\b", re.I), "XP"),
    (re.compile(r"^xp\b", re.I), "XP"),
    (re.compile(r"\bbradesco\s*bbi\b", re.I), "Bradesco BBI"),
    (re.compile(r"\bbradesco\b", re.I), "Bradesco"),
    (re.compile(r"\bsantander\b", re.I), "Santander"),
    (re.compile(r"\bsafra\b", re.I), "Safra"),
    (re.compile(r"\bbanco\s+inter\b|\binter\s+(invest|distribuidora|dtvm)\b", re.I), "Inter"),
    (re.compile(r"\b(citi\s*bank|citibank)\b", re.I), "Citi"),
    (re.compile(r"\b(jp\s*morgan|jpmorgan)\b", re.I), "JP Morgan"),
    (re.compile(r"\bmorgan\s+stanley\b", re.I), "Morgan Stanley"),
    (re.compile(r"\bgoldman\s+sachs\b", re.I), "Goldman Sachs"),
    (re.compile(r"\bubs\s+bb\b", re.I), "UBS BB"),
    (re.compile(r"\bubs\b", re.I), "UBS"),
    (re.compile(r"\b(bank\s+of\s+america|bofa|merrill\s+lynch)\b", re.I), "BofA"),
    (re.compile(r"\b(credit\s+suisse|cs\s+brasil)\b", re.I), "Credit Suisse"),
    (re.compile(r"\bbnp\s+paribas\b", re.I), "BNP Paribas"),
    (re.compile(r"\b(daycoval|banco\s+daycoval)\b", re.I), "Daycoval"),
    # Securitizadoras / DTVMs estruturadoras
    (re.compile(r"\b(singulare|singular)\b", re.I), "Singulare"),
    (re.compile(r"\bbrl\s*trust\b", re.I), "BRL Trust"),
    (re.compile(r"\b(opea|polo\s*capital)\b", re.I), "Opea"),
    (re.compile(r"\b(id\s+(corretora|dtvm|ctvm))\b|^id\s", re.I), "ID Corretora"),
    (re.compile(r"\bplanner\b", re.I), "Planner"),
    (re.compile(r"\bterra\s+invest", re.I), "Terra Investimentos"),
    (re.compile(r"\b(trustee|truste)\b", re.I), "Trustee DTVM"),
    (re.compile(r"\bcm\s+capital\b", re.I), "CM Capital"),
    (re.compile(r"\bvert\b", re.I), "Vert"),
    (re.compile(r"\bvirgo\b", re.I), "Virgo"),
    (re.compile(r"\bgenial\b", re.I), "Genial"),
    (re.compile(r"\boliveira\s+trust\b", re.I), "Oliveira Trust"),
    (re.compile(r"\bguide\s+(investimentos|inv)\b", re.I), "Guide"),
    (re.compile(r"\bórama|\borama\b", re.I), "Órama"),
    (re.compile(r"\bagora\s+(invest|corretora|ctvm)\b", re.I), "Ágora"),
    (re.compile(r"\bnu\s*invest\b", re.I), "Nubank"),
    (re.compile(r"\bbtg\s*do\s*brasil\b", re.I), "BTG Pactual"),
    # Securitizadoras/DTVMs com volume alto no R160 (cobre 28%→50% após adicionar)
    (re.compile(r"^qi\s+corretora\b|\bqi\s+(corretora|ctvm|dtvm)\b", re.I), "QI Corretora"),
    (re.compile(r"\bhemera\b", re.I), "Hemera DTVM"),
    (re.compile(r"\bvortx\b", re.I), "Vórtx"),
    (re.compile(r"\blimine\s+trust\b|\blimine\b", re.I), "Limine Trust"),
    (re.compile(r"\bleverage\s+(companhia|securitizadora)\b|^leverage\b", re.I), "Leverage"),
    (re.compile(r"\bgalapagos\b", re.I), "Galápagos"),
    (re.compile(r"\bactual\s+(distribuidora|dtvm)\b", re.I), "Actual DTVM"),
    (re.compile(r"\briza\b", re.I), "Riza"),
    (re.compile(r"\bcanal\s+(companhia|securitiza)\b", re.I), "Canal Securitização"),
    (re.compile(r"\btravessia\b", re.I), "Travessia"),
    (re.compile(r"\bceres\s+(securitizadora|companhia)\b", re.I), "Ceres"),
    (re.compile(r"\btrinus\s+capital\b", re.I), "Trinus"),
    (re.compile(r"\boslo\s+capital\b", re.I), "Oslo Capital"),
    (re.compile(r"\bhabitasec\b", re.I), "Habitasec"),
    (re.compile(r"\bisec\s+securitiz\b|^isec\b", re.I), "ISEC"),
    (re.compile(r"\bgaia\b", re.I), "Gaia"),
    (re.compile(r"\bbarigui\b", re.I), "Barigui"),
    (re.compile(r"\bpolaris\s+companhia\b", re.I), "Polaris"),
    (re.compile(r"\bmaster\s+(distribuidora|dtvm)\b", re.I), "Master"),
    (re.compile(r"\bnecton\b", re.I), "Necton"),
    (re.compile(r"\bmodal\b", re.I), "Modal"),
    # B6 — bancos/casas grandes que apareciam no top 10 de "sem canônico"
    (re.compile(r"\bcaixa\s+econ[ôo]mica\b", re.I), "Caixa"),
    (re.compile(r"\bbanco\s+votorantim\b|\bbv\s+financeira\b", re.I), "Votorantim"),
    (re.compile(r"\bbr\s+partners\b", re.I), "BR Partners"),
    (re.compile(r"\bhedge\s+investments\b", re.I), "Hedge Investments"),
    (re.compile(r"\bprovincia\b|\bprovíncia\b", re.I), "Cia Província"),
    (re.compile(r"\babc\s+brasil\b", re.I), "ABC Brasil"),
    (re.compile(r"\bbamboo\s+securitizadora\b", re.I), "Bamboo"),
)


def canonicalizar(nome: str | None, cnpj: str | None = None) -> str | None:
    """Devolve o nome canônico do coordenador a partir da razão social.

    `cnpj` está aceito por simetria com o resto do código (`CNPJ_Lider` do
    R160) mas não é usado hoje — todos os top 30 distribuidores brasileiros
    têm marca clara no nome. Em v1, mapear via CNPJ desambigua holdings.

    Retorna None se nenhum padrão casar. UI mostra `nome_lider` original
    nesse caso (com nota visual "outros" quando agregado).
    """
    if not nome:
        return None
    n = nome.strip()
    if not n:
        return None
    for padrao, canonico in _PADROES:
        if padrao.search(n):
            return canonico
    return None
