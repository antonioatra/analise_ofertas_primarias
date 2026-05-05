def converter_cdi_para_tea(taxa_cdi_percentual: float, taxa_cdi_ano_base: float = 10.5) -> float:
    """
    Converte uma taxa expressa em % do CDI para Taxa Efetiva Anual (TEA).
    Ex: 110% do CDI (com CDI a 10.5%) = 11.55% a.a.
    """
    cdi_decimal = taxa_cdi_ano_base / 100.0
    taxa_convertida = cdi_decimal * (taxa_cdi_percentual / 100.0)
    return round(taxa_convertida * 100, 2)

def normalizar_prazo_dias(prazo_dias: int) -> str:
    """
    Agrupa o prazo em dias na carteira padrão de nomenclatura da UI
    """
    if prazo_dias <= 90:
        return "3 Meses"
    elif prazo_dias <= 180:
        return "6 Meses"
    elif prazo_dias <= 360:
        return "1 Ano"
    elif prazo_dias <= 720:
        return "2 Anos"
    else:
        return "+3 Anos"

def calcular_spread(taxa_oferta: float, taxa_media_mercado: float) -> float:
    """
    Retorna o delta da oferta vs mercado. Positivo = oferece mais retorno.
    """
    return round(taxa_oferta - taxa_media_mercado, 2)
